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
import re
import shutil
import time
from pathlib import Path

from .chaves import chave_valida, digital_da_chave, pool_de
from .ferramentas import GODOT, versoes_gradle
from .util import Cancelado, ErroGerador, apagar_pasta, baixar, extrair_zip, rodar
from .verificar import MARCA_BLINDAGEM, motor_blindado, motor_tem_a_chave

#: Quantas linhas uma compilação COMPLETA imprime (por arquitetura), para a barra
#: de progresso andar de verdade (medido na validação real, no GitHub). A barra nunca passa de 98%
#: sozinha, e uma recompilação (só religar) termina bem antes.
LINHAS_ESPERADAS = {
    ("3.6", "android"): 1650,
    ("3.6", "windows"): 1650,
    ("4.6.1", "android"): 2500,
    ("4.6.1", "windows"): 2500,
}

URL_FONTE_GODOT = "https://github.com/godotengine/godot/archive/refs/tags/{tag}.zip"
MARCA_OK = ".lsgerador_extraido"

#: Consertos no código-fonte do Godot, sem os quais ele não compila com o
#: compilador que o Gerador usa. Cada um: (arquivo, texto antigo, texto novo).
#: São reaplicados a cada compilação (quem já tem o conserto é pulado).
REMENDOS = {
    # Godot 3.6 + mingw novo: o driver de áudio define PKEY_Device_FriendlyName, que o
    # mingw também define -> "duplicate symbol" na hora de ligar o .exe. O Godot 4
    # resolveu trocando o nome; aqui é o mesmo conserto.
    "3.6": [
        ("drivers/wasapi/audio_driver_wasapi.cpp", "PKEY_Device_FriendlyName", "PKEY_Device_FriendlyNameGodot"),
    ],
}


#: A BLINDAGEM do motor: trechos do código do Godot trocados antes de compilar, para o jogo pronto não
#: poder ser destravado por fora. Cada um: (arquivo, texto original, texto novo). Diferente dos REMENDOS,
#: aqui não existe "se não achar, segue": motor que não ficou blindado não é instalado.
#:
#: O que fecha:
#:   * override.cfg -- o Godot lê esse arquivo ao lado do EXE (ou dentro do APK) DEPOIS das configurações
#:     do jogo; com uma linha ele tira a trava da lista de inicialização ou põe um script de fora para
#:     rodar. O motor blindado nunca lê.
#:   * Godot 3.6: as opções de linha de comando que trocam o pacote do jogo (--main-pack), a pasta do
#:     projeto (--path), carregam o jogo pela rede (--remote-fs), ligam o depurador remoto
#:     (--remote-debug) ou rodam um script no lugar do jogo (-s/--script). No Godot 4.6.1 o motor de
#:     exportação já vem sem elas.
#: As opções do próprio jogo (as que ele lê com OS.get_cmdline_args) continuam valendo.
_SETUP = "Error err = _setup(p_path, p_main_pack, p_upwards, p_ignore_override);"
_SETUP_BLINDADO = ("p_ignore_override = true; // LSGERADOR: o motor exportado nao le override.cfg\n"
                   "\tif (OS::get_singleton()->is_stdout_verbose()) {\n"
                   f"\t\tOS::get_singleton()->print(\"{MARCA_BLINDAGEM}\\n\");\n"
                   "\t}\n"
                   "\t" + _SETUP)
BLINDAGEM = {
    "3.6": [
        ("core/project_settings.cpp", _SETUP, _SETUP_BLINDADO),
        ("core/project_settings.cpp", 'if (custom_settings != "") {',
         'if (!p_ignore_override && custom_settings != "") {'),
        ("main/main.cpp", '} else if (I->get() == "--main-pack") {',
         '} else if (false) { // LSGERADOR: sem --main-pack no motor exportado'),
        ("main/main.cpp", '} else if (I->get() == "--path") {',
         '} else if (false) { // LSGERADOR: sem --path no motor exportado'),
        ("main/main.cpp", '} else if (I->get() == "--remote-fs") {',
         '} else if (false) { // LSGERADOR: sem --remote-fs no motor exportado'),
        ("main/main.cpp", '} else if (I->get() == "--remote-debug") {',
         '} else if (false) { // LSGERADOR: sem --remote-debug no motor exportado'),
        ("main/main.cpp", 'if (args[i] == "-s" || args[i] == "--script") {',
         'if (false) { // LSGERADOR: sem -s/--script no motor exportado'),
    ],
    "4.6.1": [
        ("core/config/project_settings.cpp", _SETUP, _SETUP_BLINDADO),
    ],
}


def blindar_fonte(fonte: Path, motor: str, log=None) -> int:
    """Aplica a BLINDAGEM do `motor` em `fonte`. Devolve quantos trechos mudou agora.

    Levanta ErroGerador se algum trecho não está lá nem antes nem depois da troca: compilar assim
    daria um motor sem a proteção, e isso não pode passar em silêncio."""
    trocas = BLINDAGEM.get(motor)
    if not trocas:
        raise ErroGerador(f"Não sei blindar o motor do Godot {motor}.")
    mudados = 0
    for relativo, antigo, novo in trocas:
        arquivo = fonte / relativo
        try:
            texto = arquivo.read_text(encoding="utf-8", errors="surrogateescape")
        except OSError:
            raise ErroGerador(f"Não achei {relativo} no código do Godot {motor} para blindar o motor. "
                              "Apague a pasta “compilacao” do Gerador e tente de novo.") from None
        if novo in texto:
            continue
        if texto.count(antigo) != 1:
            raise ErroGerador(f"O código do Godot {motor} não está como eu esperava em {relativo}: não consegui "
                              "blindar o motor (ele sairia sem a proteção contra o “override.cfg”). Nada foi "
                              "compilado. Apague a pasta “compilacao” do Gerador e tente de novo; se repetir, "
                              "mande o log da pasta “logs”.")
        arquivo.write_text(texto.replace(antigo, novo), encoding="utf-8", errors="surrogateescape", newline="")
        mudados += 1
    if mudados and log:
        log(f"Motor do Godot {motor} blindado (não lê override.cfg): {mudados} trecho(s) do código trocados.")
    return mudados


def remendar_fonte(fonte: Path, motor: str, log=None) -> int:
    """Aplica os consertos do `motor` em `fonte`. Devolve quantos arquivos mudou."""
    mudados = 0
    for relativo, antigo, novo in REMENDOS.get(motor, []):
        arquivo = fonte / relativo
        if not arquivo.exists():
            continue
        texto = arquivo.read_text(encoding="utf-8", errors="surrogateescape")
        consertado = re.sub(re.escape(antigo) + r"(?![A-Za-z0-9_])", novo, texto)
        if consertado != texto:
            arquivo.write_text(consertado, encoding="utf-8", errors="surrogateescape", newline="")
            mudados += 1
            if log:
                log(f"Conserto aplicado no código do Godot {motor}: {relativo}")
    return mudados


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


def _scons(fer, py, fonte, args, env, log_arquivo, etapa="", esperado=0):
    """Roda o scons. `esperado` = quantas linhas uma compilação completa imprime (para a barra)."""
    jobs = max(1, os.cpu_count() or 2)
    cmd = [py, "-m", "SCons", *args, f"-j{jobs}"]
    fer.log("> scons " + " ".join(args))
    inicio = time.monotonic()
    linhas = {"n": 0}
    ultimas = []  # as últimas linhas com cara de erro, para a mensagem dizer o motivo

    def _saida(linha):
        log_arquivo.write(linha + "\n")
        linhas["n"] += 1
        # a compilação imprime milhares de linhas: mostra só erros e um "sinal de vida"
        baixa = linha.lower()
        if "error" in baixa or "erro" in baixa or "warning: " in baixa and "deprecated" not in baixa:
            fer.log(linha[:300])
            if "error" in baixa or "erro" in baixa:
                ultimas.append(linha.strip()[:200])
                del ultimas[:-3]
        elif linhas["n"] % 400 == 0:
            fer.log(f"   ... compilando ({linhas['n']} passos, {int((time.monotonic() - inicio) // 60)} min)")
        if fer.progresso and etapa and linhas["n"] % 20 == 0:
            # nunca chega a 100% sozinho: quem fecha a barra é o fim do scons
            fer.progresso(etapa, min(linhas["n"], int(esperado * 0.98)) if esperado else 0, esperado)

    codigo = rodar(cmd, cwd=fonte, env=env, saida=_saida, cancelar=fer.cancelar, timeout=4 * 3600)
    fer.log(f"   scons terminou: {linhas['n']} linhas em {(time.monotonic() - inicio) / 60:.1f} min")
    if codigo != 0:
        motivo = (" Motivo: " + " | ".join(ultimas)) if ultimas else ""
        raise ErroGerador(f"A compilação do Godot falhou (scons {' '.join(args[:3])}).{motivo} "
                          f"O log completo está em {log_arquivo.name} (pasta “logs”).")


def tirar_simbolos(fer, llvm: Path, exe: Path, log_arquivo=None, rodar_fn=rodar) -> bool:
    """Tira do motor de Windows a tabela de símbolos (nomes de funções, que o jogo não usa).

    O Godot 3 compilado com o MinGW sai com ela inteira: o .exe fica com uns 250 MB, contra uns 40 do
    modelo oficial (que é distribuído sem ela) -- e cada jogo montado carregava esse peso. O Godot 4 já
    sai sem. Devolve se tirou; sem a ferramenta, ou se ela falhar, o motor fica como saiu (funciona igual).
    """
    sufixo = ".exe" if os.name == "nt" else ""
    ferramenta = next((c for c in (llvm / "bin" / f"x86_64-w64-mingw32-strip{sufixo}", llvm / "bin" / f"llvm-strip{sufixo}")
                       if c.exists()), None)
    if ferramenta is None:
        fer.log("   (o compilador deste PC veio sem o “strip”: o motor fica com a tabela de símbolos)")
        return False
    antes = exe.stat().st_size
    copia = exe.with_name(exe.name + ".com-simbolos")
    shutil.copy2(exe, copia)

    def _saida(linha):
        if log_arquivo is not None:
            log_arquivo.write(linha + "\n")

    try:
        codigo = rodar_fn([str(ferramenta), "--strip-all", str(exe)], cwd=exe.parent, env=fer.env(), saida=_saida,
                          cancelar=fer.cancelar, timeout=600)
        depois = exe.stat().st_size if exe.exists() else 0
        if codigo != 0 or depois < 1_000_000 or depois > antes:
            # não deu: volta o motor como o compilador deixou (ele funciona; só é maior)
            os.replace(copia, exe)
            fer.log(f"   (não consegui tirar a tabela de símbolos do motor -- código {codigo}; ele fica como saiu)")
            return False
    finally:
        copia.unlink(missing_ok=True)
    fer.log(f"   motor sem a tabela de símbolos: {antes / 1e6:.0f} MB → {depois / 1e6:.0f} MB")
    return True


def _achar_saida(pasta: Path, padrao: str) -> Path:
    candidatos = [p for p in pasta.glob(padrao) if ".console." not in p.name]
    if not candidatos:
        raise ErroGerador(f"A compilação terminou mas não achei {padrao} em {pasta}.")
    return max(candidatos, key=lambda p: p.stat().st_mtime)


#: O que, dentro do código do Godot, é feito A PARTIR DA CHAVE (o arquivo que a carrega, o que foi
#: compilado dele, a biblioteca onde ele entra e o motor pronto). Sai tudo antes de compilar com outra
#: chave: o que não existe o scons é obrigado a refazer -- não sobra motor "pronto" com a chave anterior.
DEPENDE_DA_CHAVE = ("core/script_encryption_key.gen.*", "bin/obj/core/script_encryption_key.gen.*",
                    "core/libcore.*", "bin/obj/core/libcore.*",
                    # a biblioteca onde entra o main.cpp (a blindagem mexe nele): refeita sempre, para um
                    # motor de antes da blindagem não ser "reaproveitado" pela metade
                    "main/libmain.*", "bin/obj/main/libmain.*")
MOTOR_PRONTO = {"windows": ("bin/godot.windows.*",), "android": ("bin/libgodot.android.*", "bin/android_release.apk")}


def limpar_o_que_depende_da_chave(fonte: Path, plataforma: str) -> int:
    """Apaga o que foi compilado com a chave anterior. Devolve quantos arquivos saíram."""
    apagados = 0
    for padrao in DEPENDE_DA_CHAVE + MOTOR_PRONTO.get(plataforma, ()):
        for arquivo in fonte.glob(padrao):
            if arquivo.is_file():
                arquivo.unlink(missing_ok=True)
                apagados += 1
    return apagados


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
    remendar_fonte(fonte, motor, fer.log)
    blindar_fonte(fonte, motor, fer.log)
    env = fer.env()
    env["SCRIPT_AES256_ENCRYPTION_KEY"] = chave
    # o que sobrou de uma compilação com OUTRA chave não pode ser reaproveitado
    limpar_o_que_depende_da_chave(fonte, plataforma)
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
                for n, arch in enumerate(("armv7", "arm64v8"), 1):
                    _scons(fer, py, fonte, ["platform=android", "target=release", f"android_arch={arch}"], env,
                           log_arquivo, f"Compilando o motor do Godot {motor} (parte {n} de 2)",
                           LINHAS_ESPERADAS[(motor, plataforma)])
            else:
                for n, arch in enumerate(("arm32", "arm64"), 1):
                    _scons(fer, py, fonte, ["platform=android", "target=template_release", f"arch={arch}"], env,
                           log_arquivo, f"Compilando o motor do Godot {motor} (parte {n} de 2)",
                           LINHAS_ESPERADAS[(motor, plataforma)])
            java = fonte / "platform/android/java"
            gradlew = java / ("gradlew.bat" if os.name == "nt" else "gradlew")
            # o Gradle do Godot exige achar o "scons" no PATH (ver Ferramentas.atalho_scons)
            env["PATH"] = str(fer.atalho_scons()) + os.pathsep + env.get("PATH", "")
            fer.log("> gradlew generateGodotTemplates (o Gradle baixa o que precisa na 1ª vez)")
            if fer.progresso:  # sem isto a tela ficava parada em "parte 2 de 2 — 98%" por uns 10 minutos
                fer.progresso(f"Fechando o motor do Godot {motor} para Android (Gradle: uns 10 min na 1ª vez)", 0, 0)

            motivos = {"lendo": 0, "linhas": []}

            def _saida_gradle(linha):
                log_arquivo.write(linha + "\n")
                if "FAIL" in linha or "error" in linha.lower() or "BUILD" in linha:
                    fer.log(linha[:300])
                # o Gradle explica a falha nas linhas depois de "* What went wrong:"
                if linha.startswith("* What went wrong"):
                    motivos["lendo"] = 3
                elif motivos["lendo"] and linha.strip():
                    motivos["lendo"] -= 1
                    motivos["linhas"].append(linha.strip()[:220])
                    fer.log("   " + linha.strip()[:300])

            codigo = rodar([gradlew, "generateGodotTemplates", "--no-daemon"], cwd=java, env=env,
                           saida=_saida_gradle, cancelar=fer.cancelar, timeout=2 * 3600)
            if codigo != 0:
                motivo = (" Motivo: " + " | ".join(motivos["linhas"][:4])) if motivos["linhas"] else ""
                raise ErroGerador(f"O Gradle falhou ao montar o template Android.{motivo} "
                                  f"O log completo está em {nome_log.name} (pasta “logs”).")
            saida = fonte / "bin" / "android_release.apk"
            if not saida.exists():
                raise ErroGerador("O Gradle terminou mas o android_release.apk não apareceu.")
        else:
            llvm = fer.garantir_llvm_mingw()
            env["PATH"] = str(llvm / "bin") + os.pathsep + env.get("PATH", "")
            if godot3:
                env["MINGW64_PREFIX"] = str(llvm / "bin" / "x86_64-w64-mingw32-")
                _scons(fer, py, fonte, ["platform=windows", "tools=no", "target=release", "bits=64",
                                        "use_mingw=yes", "use_llvm=yes"], env, log_arquivo,
                       f"Compilando o motor do Godot {motor}", LINHAS_ESPERADAS[(motor, plataforma)])
                saida = _achar_saida(fonte / "bin", "godot.windows.opt.64*.exe")
                tirar_simbolos(fer, llvm, saida, log_arquivo)
            else:
                _scons(fer, py, fonte, ["platform=windows", "target=template_release", "arch=x86_64",
                                        "use_mingw=yes", "use_llvm=yes", f"mingw_prefix={llvm}", "d3d12=no"],
                       env, log_arquivo, f"Compilando o motor do Godot {motor}",
                       LINHAS_ESPERADAS[(motor, plataforma)])
                saida = _achar_saida(fonte / "bin", "godot.windows.template_release.x86_64*.exe")

    # a prova: o motor que saiu carrega ESTA chave? (sem ela o jogo montado não abre)
    if motor_tem_a_chave(saida, chave) is not True:
        raise ErroGerador(f"O motor do Godot {motor} foi compilado, mas NÃO ficou com a chave desta máquina "
                          "(um jogo montado com ele não abriria). Nada foi instalado. Tente de novo; se repetir, "
                          f"mande o log {nome_log.name} (pasta “logs”).")
    # e a outra prova: ele é o blindado? (o scons pode ter reaproveitado um motor de antes da blindagem)
    if motor_blindado(saida) is not True:
        raise ErroGerador(f"O motor do Godot {motor} foi compilado, mas NÃO saiu blindado (ele ainda leria um "
                          "“override.cfg” ao lado do jogo). Nada foi instalado. Tente de novo; se repetir, "
                          f"mande o log {nome_log.name} (pasta “logs”).")
    fer.instalar_template(saida, motor, plataforma, digital)
    destino = fer.template_por_digital(motor, plataforma, digital)
    meta = destino.with_suffix(destino.suffix + ".json")
    meta.write_text(json.dumps({"motor": motor, "plataforma": plataforma, "digital": digital,
                                "blindagem": MARCA_BLINDAGEM,
                                "compilado_em": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=2), encoding="utf-8")
    return destino


def compilar_pool(fer, motor: str, plataforma: str, mestra: str, tamanho: int, instalar_fn=None) -> list:
    """Deixa prontos os templates do POOL que ainda faltam (um por chave). Devolve os índices feitos.

    `instalar_fn(chave)`: quem tem o MOTOR PRONTO instala cada chave em segundos (motores.instalar);
    sem ele -- ou se ele devolver False --, a chave é compilada aqui.
    """
    feitos = []
    for indice, chave, digital in pool_de(mestra, tamanho):
        if fer.tem_template(motor, plataforma, digital):
            guardado = fer.template_por_digital(motor, plataforma, digital)
            if motor_tem_a_chave(guardado, chave) is False:
                fer.log(f"O motor guardado para a chave {indice + 1} do pool está com a chave errada: refazendo.")
            elif motor_blindado(guardado) is False:
                fer.log(f"O motor guardado para a chave {indice + 1} do pool é de antes da blindagem: refazendo.")
            else:
                continue
        if fer.cancelar is not None and fer.cancelar.is_set():
            raise Cancelado()
        fer.log(f"### Pool {indice + 1}/{tamanho} — Godot {motor} {plataforma}")
        if instalar_fn is not None and fer.progresso:
            fer.progresso(f"Preparando as chaves do Godot {motor} ({'APK' if plataforma == 'android' else 'EXE'})",
                          indice, tamanho)
        if not (instalar_fn is not None and instalar_fn(chave)):
            compilar_template(fer, motor, plataforma, chave)
        feitos.append(indice)
    return feitos
