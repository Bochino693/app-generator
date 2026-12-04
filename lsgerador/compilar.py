"""Compila os templates do Godot COM a chave da criptografia (uma vez por PC).

O Godot só abre scripts criptografados se o "motor" dentro do APK/EXE (o
template de exportação) foi compilado com a MESMA chave. Os templates que
vêm prontos do site do Godot não têm chave nenhuma -- com eles o jogo
criptografado não abre. Por isso este passo existe.

Aqui: baixa o código-fonte oficial do Godot (a mesma versão do editor),
compila com a chave na variável SCRIPT_AES256_ENCRYPTION_KEY e instala o
resultado na pasta templates/ do Gerador, junto com a DIGITAL da chave.
Antes de montar, o Gerador confere essa digital com a do site: se a chave
mudar, ele avisa que precisa compilar de novo, em vez de entregar um APK
que não abre.

Android: só ARM (armeabi-v7a e arm64-v8a, o que TV Box usa).
Windows: x86_64, com o llvm-mingw (não precisa do Visual Studio).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .chaves import chave_valida, digital_da_chave, pool_de
from .ferramentas import GODOT, versoes_gradle
from .util import Cancelado, ErroGerador, apagar_pasta, baixar, extrair_zip, rodar

URL_FONTE_GODOT = "https://github.com/godotengine/godot/archive/refs/tags/{tag}.zip"
MARCA_OK = ".lsgerador_extraido"


def _codigo_godot(fer, motor: str) -> Path:
    tag = GODOT[motor]["tag"]
    destino = fer.p.compilacao / f"godot-{tag}"
    if (destino / MARCA_OK).exists():
        return destino
    zip_local = fer.p.downloads / f"godot-fonte-{tag}.zip"
    if not zip_local.exists():
        fer.log(f"Baixando o código-fonte do Godot {motor} (~60 MB)...")
        baixar(URL_FONTE_GODOT.format(tag=tag), zip_local, progresso=fer._prog(f"Baixando o Godot {motor} (fonte)"),
               cancelar=fer.cancelar)
    if destino.exists():
        apagar_pasta(destino)
    fer.log("Extraindo o código-fonte do Godot...")
    extrair_zip(zip_local, destino, tirar_pasta_de_cima=True, progresso=fer._prog("Extraindo o Godot"),
                cancelar=fer.cancelar)
    (destino / MARCA_OK).write_text(tag, encoding="utf-8")
    zip_local.unlink(missing_ok=True)
    return destino


def _scons(fer, py, fonte, args, env, log_arquivo):
    jobs = max(1, os.cpu_count() or 2)
    cmd = [py, "-m", "SCons", *args, f"-j{jobs}"]
    fer.log("> scons " + " ".join(args))
    inicio = time.monotonic()
    linhas = {"n": 0}

    def _saida(linha):
        log_arquivo.write(linha + "\n")
        linhas["n"] += 1
        # a compilação imprime milhares de linhas: mostra só erros e um "sinal de vida"
        baixa = linha.lower()
        if "error" in baixa or "erro" in baixa or "warning: " in baixa and "deprecated" not in baixa:
            fer.log(linha[:300])
        elif linhas["n"] % 400 == 0:
            fer.log(f"   ... compilando ({linhas['n']} passos, {int((time.monotonic() - inicio) // 60)} min)")

    codigo = rodar(cmd, cwd=fonte, env=env, saida=_saida, cancelar=fer.cancelar, timeout=4 * 3600)
    if codigo != 0:
        raise ErroGerador(f"A compilação do Godot falhou (scons {' '.join(args[:3])}). "
                          f"Veja o log completo em {log_arquivo.name}.")


def _achar_saida(pasta: Path, padrao: str) -> Path:
    candidatos = [p for p in pasta.glob(padrao) if ".console." not in p.name]
    if not candidatos:
        raise ErroGerador(f"A compilação terminou mas não achei {padrao} em {pasta}.")
    return max(candidatos, key=lambda p: p.stat().st_mtime)


def compilar_template(fer, motor: str, plataforma: str, chave: str) -> Path:
    """Compila e instala UM template criptografado com `chave` (derivada da mestra)."""
    if motor not in GODOT or plataforma not in ("android", "windows"):
        raise ErroGerador(f"Não sei compilar {motor}/{plataforma}.")
    chave = (chave or "").lower()
    if not chave_valida(chave):
        raise ErroGerador("A chave da criptografia é inválida (precisa de 64 caracteres 0-9 a-f).")
    digital = digital_da_chave(chave)

    godot3 = motor.startswith("3.")
    py = fer.garantir_python_scons()
    fonte = _codigo_godot(fer, motor)
    env = fer.env()
    env["SCRIPT_AES256_ENCRYPTION_KEY"] = chave
    fer.p.logs.mkdir(parents=True, exist_ok=True)
    nome_log = fer.p.logs / f"compilar-{motor}-{plataforma}-{time.strftime('%Y%m%d-%H%M%S')}.log"

    with open(nome_log, "w", encoding="utf-8", errors="replace") as log_arquivo:
        if plataforma == "android":
            fer.garantir_jdk()
            v = versoes_gradle((fonte / "platform/android/java/app/config.gradle").read_text(encoding="utf-8"))
            fer.garantir_sdk(["platform-tools", f"build-tools;{v['buildTools']}",
                              f"platforms;android-{v['compileSdk']}", f"ndk;{v['ndk']}"])
            env = fer.env()
            env["SCRIPT_AES256_ENCRYPTION_KEY"] = chave
            env["ANDROID_NDK_ROOT"] = str(fer.sdk / "ndk" / v["ndk"])
            # bibliotecas de uma compilação anterior (outra chave) não podem ir junto
            apagar_pasta(fonte / "platform/android/java/lib/libs")
            (fonte / "bin" / "android_release.apk").unlink(missing_ok=True)
            if godot3:
                for arch in ("armv7", "arm64v8"):
                    _scons(fer, py, fonte, ["platform=android", "target=release", f"android_arch={arch}"], env, log_arquivo)
            else:
                for arch in ("arm32", "arm64"):
                    _scons(fer, py, fonte, ["platform=android", "target=template_release", f"arch={arch}"], env, log_arquivo)
            java = fonte / "platform/android/java"
            gradlew = java / ("gradlew.bat" if os.name == "nt" else "gradlew")
            fer.log("> gradlew generateGodotTemplates (o Gradle baixa o que precisa na 1ª vez)")

            def _saida_gradle(linha):
                log_arquivo.write(linha + "\n")
                if "FAIL" in linha or "error" in linha.lower() or "BUILD" in linha:
                    fer.log(linha[:300])

            codigo = rodar([gradlew, "generateGodotTemplates", "--no-daemon"], cwd=java, env=env,
                           saida=_saida_gradle, cancelar=fer.cancelar, timeout=2 * 3600)
            if codigo != 0:
                raise ErroGerador(f"O Gradle falhou ao montar o template Android. Veja {nome_log.name}.")
            saida = fonte / "bin" / "android_release.apk"
            if not saida.exists():
                raise ErroGerador("O Gradle terminou mas o android_release.apk não apareceu.")
        else:
            llvm = fer.garantir_llvm_mingw()
            env["PATH"] = str(llvm / "bin") + os.pathsep + env.get("PATH", "")
            if godot3:
                env["MINGW64_PREFIX"] = str(llvm / "bin" / "x86_64-w64-mingw32-")
                _scons(fer, py, fonte, ["platform=windows", "tools=no", "target=release", "bits=64",
                                        "use_mingw=yes", "use_llvm=yes"], env, log_arquivo)
                saida = _achar_saida(fonte / "bin", "godot.windows.opt.64*.exe")
            else:
                _scons(fer, py, fonte, ["platform=windows", "target=template_release", "arch=x86_64",
                                        "use_mingw=yes", "use_llvm=yes", f"mingw_prefix={llvm}", "d3d12=no"],
                       env, log_arquivo)
                saida = _achar_saida(fonte / "bin", "godot.windows.template_release.x86_64*.exe")

    fer.instalar_template(saida, motor, plataforma, digital)
    destino = fer.template_por_digital(motor, plataforma, digital)
    meta = destino.with_suffix(destino.suffix + ".json")
    meta.write_text(json.dumps({"motor": motor, "plataforma": plataforma, "digital": digital,
                                "compilado_em": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=2), encoding="utf-8")
    return destino


def compilar_pool(fer, motor: str, plataforma: str, mestra: str, tamanho: int) -> list:
    """Compila os templates do POOL que ainda faltam (um por chave). Devolve os índices feitos."""
    feitos = []
    for indice, chave, digital in pool_de(mestra, tamanho):
        if fer.tem_template(motor, plataforma, digital):
            continue
        if fer.cancelar is not None and fer.cancelar.is_set():
            raise Cancelado()
        fer.log(f"### Pool {indice + 1}/{tamanho} — Godot {motor} {plataforma}")
        compilar_template(fer, motor, plataforma, chave)
        feitos.append(indice)
    return feitos
