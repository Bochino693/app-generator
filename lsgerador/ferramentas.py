"""Tudo que o PC precisa ter, baixado e guardado DENTRO da pasta do Gerador.

Nada é instalado no Windows (nem no PATH, nem no registro): o Gerador baixa
o Java 17, o Android SDK, os editores do Godot (3.6 e 4.6.1, em modo
"autocontido", com as configurações deles numa pasta só deles) e, para
compilar a criptografia, o Python + SCons, o compilador de Windows
(llvm-mingw) e o NDK. Assim não mexe no Godot que você usa para editar os
jogos e qualquer PC fica igual.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from .presets import Presets
from .util import ErroGerador, apagar_pasta, baixar, extrair_zip, rodar, trocar_de_lugar

URL_JDK = "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse?project=jdk"
URL_CMDLINE_TOOLS = "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip"
URL_PYTHON = "https://www.nuget.org/api/v2/package/python/3.11.9"
VERSAO_SCONS = "4.8.1"
URL_LLVM_MINGW = "https://github.com/mstorsjo/llvm-mingw/releases/download/20241119/llvm-mingw-20241119-ucrt-x86_64.zip"

#: O que montar um APK/EXE precisa do Android SDK (o apksigner do build-tools).
PACOTES_SDK_BASICOS = ["platform-tools", "build-tools;35.0.1"]

ALIAS_ASSINATURA = "lazersport"

_BASE_GODOT = "https://github.com/godotengine/godot-builds/releases/download"
GODOT = {
    # O "3.6" do catálogo é a linha 3.6; a versão usada é a 3.6.3, a mesma dos roteiros de APK dos jogos:
    # as peças Android que eles trazem prontas (USB do Arduino, câmera) são feitas para o Java dela.
    "3.6": {
        "versao": "3.6.3",
        "tag": "3.6.3-stable",
        "zip": f"{_BASE_GODOT}/3.6.3-stable/Godot_v3.6.3-stable_win64.exe.zip",
        "exes": ["Godot_v3.6.3-stable_win64.exe"],
        "settings": "editor_settings-3.tres",
        "formato": 2,
        "oficiais": ("templates", "3.6.3.stable"),
    },
    "4.6.1": {
        "tag": "4.6.1-stable",
        "zip": f"{_BASE_GODOT}/4.6.1-stable/Godot_v4.6.1-stable_win64.exe.zip",
        # o _console mostra a saída do Godot no log do Gerador
        "exes": ["Godot_v4.6.1-stable_win64_console.exe", "Godot_v4.6.1-stable_win64.exe"],
        "settings": "editor_settings-4.6.tres",
        "formato": 3,
        "oficiais": ("export_templates", "4.6.1.stable"),
    },
}

#: Nome do template de release (o "motor" que vai dentro do APK/EXE).
NOME_TEMPLATE = {
    ("3.6", "android"): "android_release.apk",
    ("3.6", "windows"): "windows_64_release.exe",
    ("4.6.1", "android"): "android_release.apk",
    ("4.6.1", "windows"): "windows_release_x86_64.exe",
}


class Ferramentas:
    def __init__(self, pastas, config, log=print, progresso=None, cancelar=None):
        self.p = pastas
        self.config = config
        self.log = log
        self.progresso = progresso
        self.cancelar = cancelar
        self.base = pastas.ferramentas

    # ------------------------------------------------------------ caminhos
    @property
    def pasta_jdk(self):
        return self.base / "jdk17"

    def jdk(self) -> Path | None:
        for exe in ("java.exe", "java"):
            if (self.pasta_jdk / "bin" / exe).exists():
                return self.pasta_jdk
        return None

    @property
    def sdk(self):
        return self.base / "android-sdk"

    def sdkmanager(self) -> Path:
        bat = self.sdk / "cmdline-tools" / "latest" / "bin" / ("sdkmanager.bat" if os.name == "nt" else "sdkmanager")
        return bat

    def tem_build_tools(self) -> bool:
        pasta = self.sdk / "build-tools"
        if not pasta.exists():
            return False
        nome = "apksigner.bat" if os.name == "nt" else "apksigner"
        return any((v / nome).exists() for v in pasta.iterdir())

    def java(self) -> Path | None:
        """O java do Gerador (para rodar as ferramentas do Android que são feitas em Java)."""
        jdk = self.jdk()
        for exe in ("java.exe", "java"):
            if jdk and (jdk / "bin" / exe).exists():
                return jdk / "bin" / exe
        return None

    def build_tools(self, *precisa: str) -> Path | None:
        """A pasta do build-tools mais novo do Android SDK que tem todos os arquivos de `precisa`
        (caminhos a partir dela, ex.: "lib/d8.jar"). None se nenhuma versão tem."""
        pasta = self.sdk / "build-tools"
        if not pasta.exists():
            return None

        def ordem(versao: Path):
            return [int(n) for n in re.findall(r"\d+", versao.name)]

        for versao in sorted((v for v in pasta.iterdir() if v.is_dir()), key=ordem, reverse=True):
            if all((versao / arquivo).exists() for arquivo in precisa):
                return versao
        return None

    def pasta_godot(self, motor: str) -> Path:
        return self.base / f"godot-{motor}"

    def godot(self, motor: str) -> Path | None:
        for exe in GODOT[motor]["exes"]:
            caminho = self.pasta_godot(motor) / exe
            if caminho.exists():
                return caminho
        return None

    @property
    def keystore(self):
        return self.base / "assinatura-lazersport.keystore"

    @property
    def pasta_llvm(self):
        return self.base / "llvm-mingw"

    def llvm_mingw(self) -> Path | None:
        return self.pasta_llvm if (self.pasta_llvm / "bin").exists() else None

    @property
    def pasta_python(self):
        return self.base / "python"

    def python(self) -> Path | None:
        for cand in (self.pasta_python / "tools" / "python.exe", self.pasta_python / "tools" / "python"):
            if cand.exists():
                return cand
        return None

    def tem_scons(self) -> bool:
        py = self.python()
        return bool(py) and any((py.parent / "Lib" / "site-packages").glob("SCons*"))

    def atalho_scons(self) -> Path:
        """Uma pasta com um "scons" para pôr no PATH do Gradle.

        O Gradle do Godot (3.x e 4.x) procura o comando "scons" no PATH logo ao
        abrir o projeto Android -- mesmo sem usá-lo, porque o motor já foi
        compilado antes -- e desiste se não achar. O SCons do Gerador mora dentro
        do Python dele, fora do PATH; este atalho aponta para lá (por caminho
        relativo: continua valendo se a pasta do Gerador mudar de lugar).
        """
        pasta = self.pasta_python / "atalhos"
        pasta.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            (pasta / "scons.bat").write_text('@echo off\r\n"%~dp0..\\tools\\python.exe" -m SCons %*\r\n',
                                             encoding="ascii", newline="")
        else:
            atalho = pasta / "scons"
            atalho.write_text('#!/bin/sh\nexec "$(dirname "$0")/../tools/python" -m SCons "$@"\n',
                              encoding="ascii", newline="")
            atalho.chmod(0o755)
        return pasta

    def pasta_cripto(self, motor: str, plataforma: str) -> Path:
        """Onde ficam os templates criptografados de (motor, plataforma), um por digital.

        A pasta é da VERSÃO exata: o motor de uma versão anterior, guardado neste PC, não serve para a nova."""
        return self.p.templates / GODOT[motor].get("versao", motor) / plataforma

    def template_por_digital(self, motor: str, plataforma: str, digital: str) -> Path:
        return self.pasta_cripto(motor, plataforma) / digital / NOME_TEMPLATE[(motor, plataforma)]

    def tem_template(self, motor: str, plataforma: str, digital: str) -> bool:
        return bool(digital) and self.template_por_digital(motor, plataforma, digital).exists()

    def digitais_compiladas(self, motor: str, plataforma: str) -> list:
        """As digitais das chaves que já têm template compilado neste PC."""
        base = self.pasta_cripto(motor, plataforma)
        if not base.exists():
            return []
        nome = NOME_TEMPLATE[(motor, plataforma)]
        return sorted(d.name for d in base.iterdir() if d.is_dir() and (d / nome).exists())

    def template_oficial(self, motor: str, plataforma: str) -> Path | None:
        """O template padrão do Godot instalado no PC (sem criptografia), se houver."""
        appdata = os.environ.get("APPDATA")
        if not appdata:
            return None
        pasta, versao = GODOT[motor]["oficiais"]
        caminho = Path(appdata) / "Godot" / pasta / versao / NOME_TEMPLATE[(motor, plataforma)]
        return caminho if caminho.exists() else None

    # ------------------------------------------------------------ ambiente
    def env(self) -> dict:
        env = dict(os.environ)
        jdk = self.jdk()
        if jdk:
            env["JAVA_HOME"] = str(jdk)
            env["PATH"] = str(jdk / "bin") + os.pathsep + env.get("PATH", "")
        env["ANDROID_HOME"] = str(self.sdk)
        env["ANDROID_SDK_ROOT"] = str(self.sdk)
        # nunca herdar uma chave de outro lugar por engano
        for nome in ("SCRIPT_AES256_ENCRYPTION_KEY", "GODOT_SCRIPT_ENCRYPTION_KEY"):
            env.pop(nome, None)
        return env

    def estado(self) -> dict:
        """O que já está pronto neste PC (para a tela 'Preparar este PC')."""
        return {
            "Java 17": bool(self.jdk()),
            "Android SDK": self.sdkmanager().exists() and self.tem_build_tools(),
            "Godot 3.6": bool(self.godot("3.6")),
            "Godot 4.6.1": bool(self.godot("4.6.1")),
            "Chave de assinatura": self.keystore.exists(),
            "Python + SCons (compilar)": self.tem_scons(),
            "Compilador Windows (compilar)": bool(self.llvm_mingw()),
        }

    def pronto_para_montar(self, motor: str, plataforma: str) -> list:
        """O que falta para montar (lista vazia = pronto)."""
        falta = []
        if not self.godot(motor):
            falta.append(f"Godot {motor}")
        if plataforma == "android":
            if not self.jdk():
                falta.append("Java 17")
            if not (self.sdkmanager().exists() and self.tem_build_tools()):
                falta.append("Android SDK")
            if not self.keystore.exists():
                falta.append("Chave de assinatura")
        return falta

    # ------------------------------------------------------------ instalação
    def _prog(self, etapa):
        def _f(feito, total):
            if self.progresso:
                self.progresso(etapa, feito, total)
        return _f

    def _baixar_e_extrair(self, url, nome_zip, destino, tirar_pasta_de_cima, etapa):
        zip_local = self.p.downloads / nome_zip
        if not zip_local.exists():
            self.log(f"Baixando {etapa}...")
            baixar(url, zip_local, progresso=self._prog(f"Baixando {etapa}"), cancelar=self.cancelar)
        self.log(f"Extraindo {etapa}...")
        if destino.exists():
            apagar_pasta(destino)
        try:
            extrair_zip(zip_local, destino, tirar_pasta_de_cima=tirar_pasta_de_cima,
                        progresso=self._prog(f"Extraindo {etapa}"), cancelar=self.cancelar)
        except Exception:
            zip_local.unlink(missing_ok=True)
            apagar_pasta(destino)
            raise
        zip_local.unlink(missing_ok=True)  # não precisa mais: economiza espaço

    def garantir_jdk(self):
        if self.jdk():
            return
        self._baixar_e_extrair(URL_JDK, "jdk17.zip", self.pasta_jdk, True, "o Java 17 (~190 MB)")
        if not self.jdk():
            raise ErroGerador("O Java 17 foi baixado mas não achei o java.exe dentro dele.")

    def garantir_sdk(self, pacotes=None):
        self.garantir_jdk()
        if not self.sdkmanager().exists():
            destino = self.sdk / "cmdline-tools" / "latest"
            self._baixar_e_extrair(URL_CMDLINE_TOOLS, "cmdline-tools.zip", destino, True, "o Android SDK (~150 MB)")
        pacotes = list(pacotes or PACOTES_SDK_BASICOS)
        faltando = [p for p in pacotes if not (self.sdk / p.replace(";", os.sep)).exists()]
        if not faltando:
            return
        self.log("Aceitando as licenças do Android SDK...")
        rodar([self.sdkmanager(), f"--sdk_root={self.sdk}", "--licenses"], env=self.env(),
              saida=None, cancelar=self.cancelar, timeout=600, entrada="y\n" * 40)
        self.log(f"Instalando no Android SDK: {', '.join(faltando)} (pode demorar)...")
        etapa = "Instalando o Android SDK (" + ", ".join(nome_do_pacote(p) for p in faltando) + ")"
        if self.progresso:
            self.progresso(etapa, 0, 0)

        def _saida(linha):
            # o sdkmanager redesenha uma barra ("[===   ] 25% Downloading ...") sem parar: ela vira a
            # barra da tela, em vez de encher o registro
            porcento = porcento_do_sdkmanager(linha)
            if porcento is not None:
                if self.progresso:
                    self.progresso(etapa, porcento, 100)
                return
            self.log(linha)

        codigo = rodar([self.sdkmanager(), f"--sdk_root={self.sdk}", *faltando], env=self.env(),
                       saida=_saida, cancelar=self.cancelar, timeout=3600, entrada="y\n" * 40)
        if codigo != 0:
            raise ErroGerador(f"O sdkmanager falhou (código {codigo}). Veja o log.")

    def garantir_godot(self, motor: str):
        if self.godot(motor):
            return
        info = GODOT[motor]
        self._baixar_e_extrair(info["zip"], f"godot-{motor}.zip", self.pasta_godot(motor), False, f"o Godot {motor}")
        if not self.godot(motor):
            raise ErroGerador(f"O Godot {motor} foi baixado mas o executável não está lá.")

    def garantir_keystore(self):
        if self.keystore.exists():
            return
        self.garantir_jdk()
        keytool = self.jdk() / "bin" / ("keytool.exe" if os.name == "nt" else "keytool")
        senha = self.config.senha_da_assinatura()
        self.log("Criando a chave que assina os APKs deste PC...")
        codigo = rodar([
            keytool, "-genkeypair", "-noprompt", "-keystore", self.keystore, "-storetype", "PKCS12",
            "-storepass", senha, "-keypass", senha, "-alias", ALIAS_ASSINATURA,
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
            "-dname", "CN=Lazer Sport, O=Lazer Sport, C=BR",
        ], env=self.env(), saida=self.log, cancelar=self.cancelar, timeout=120)
        if codigo != 0 or not self.keystore.exists():
            raise ErroGerador("Não consegui criar a chave de assinatura (keytool).")

    def preparar_para_montar(self):
        """Tudo que montar APK/EXE precisa (~1 GB, uma vez só)."""
        self.p.criar()
        self.garantir_jdk()
        self.garantir_sdk()
        self.garantir_godot("3.6")
        self.garantir_godot("4.6.1")
        self.garantir_keystore()
        self.log("PC pronto para montar APK e EXE.")

    def preparar_para(self, motor: str, plataforma: str):
        """Só o que ESTA montagem precisa (o GERAR chama quando falta algo)."""
        self.p.criar()
        self.garantir_godot(motor)
        if plataforma == "android":
            self.garantir_jdk()
            self.garantir_sdk()
            self.garantir_keystore()

    def garantir_python_scons(self):
        if not self.python():
            self._baixar_e_extrair(URL_PYTHON, "python.nupkg", self.pasta_python, False, "o Python (~15 MB)")
            if not self.python():
                raise ErroGerador("O Python foi baixado mas não achei o python.exe.")
        if not self.tem_scons():
            self.log("Instalando o SCons (o montador do Godot)...")
            py = self.python()
            rodar([py, "-m", "ensurepip", "--upgrade"], saida=self.log, cancelar=self.cancelar, timeout=600)
            codigo = rodar([py, "-m", "pip", "install", "--no-warn-script-location", f"scons=={VERSAO_SCONS}"],
                           saida=self.log, cancelar=self.cancelar, timeout=900)
            if codigo != 0 or not self.tem_scons():
                raise ErroGerador("Não consegui instalar o SCons.")
        return self.python()

    def garantir_llvm_mingw(self):
        if not self.llvm_mingw():
            self._baixar_e_extrair(URL_LLVM_MINGW, "llvm-mingw.zip", self.pasta_llvm, True,
                                   "o compilador de Windows (llvm-mingw, ~150 MB)")
            if not self.llvm_mingw():
                raise ErroGerador("O llvm-mingw foi baixado mas a pasta bin não está lá.")
        return self.llvm_mingw()

    # ------------------------------------------------------------ Godot
    def configurar_editor(self, motor: str):
        """Modo autocontido + as configurações de exportação (SDK, Java, chave)."""
        pasta = self.pasta_godot(motor)
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "_sc_").write_text("", encoding="utf-8")  # editor usa editor_data/ ao lado do .exe
        dados = pasta / "editor_data"
        dados.mkdir(exist_ok=True)
        arquivo = dados / GODOT[motor]["settings"]
        if arquivo.exists():
            texto = arquivo.read_text(encoding="utf-8")
        else:
            texto = f'[gd_resource type="EditorSettings" format={GODOT[motor]["formato"]}]\n\n[resource]\n'
        conf = Presets(texto)
        if "resource" not in conf.secoes():
            conf.garantir_secao("resource")
        valores = {
            "export/android/android_sdk_path": self.sdk.as_posix(),
            "export/android/shutdown_adb_on_exit": True,
        }
        if self.jdk():
            valores["export/android/java_sdk_path"] = self.jdk().as_posix()
        if self.keystore.exists():
            valores["export/android/debug_keystore"] = self.keystore.as_posix()
            valores["export/android/debug_keystore_user"] = ALIAS_ASSINATURA
            valores["export/android/debug_keystore_pass"] = self.config.senha_da_assinatura()
        for chave, valor in valores.items():
            conf.definir("resource", chave, valor)
        arquivo.write_text(conf.texto(), encoding="utf-8")

    def instalar_template(self, origem: Path, motor: str, plataforma: str, digital: str):
        destino = self.template_por_digital(motor, plataforma, digital)
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(destino.suffix + ".novo")
        shutil.copy2(origem, tmp)
        trocar_de_lugar(tmp, destino)
        self.log(f"Template criptografado instalado ({digital}): {destino}")


_PORCENTO = re.compile(r"^\s*\[[=\s]*\]\s*(\d{1,3})%")
_NOMES_DO_SDK = {"platform-tools": "ferramentas da plataforma", "build-tools": "ferramentas de montagem",
                 "platforms": "plataforma", "ndk": "NDK, ~1 GB"}


def porcento_do_sdkmanager(linha: str) -> int | None:
    """O avanço que o sdkmanager desenha ("[=====      ] 25% Downloading x.zip"), ou None se a linha é outra coisa."""
    achou = _PORCENTO.match(linha or "")
    if not achou:
        return None
    return max(0, min(100, int(achou.group(1))))


def nome_do_pacote(pacote: str) -> str:
    """Um nome de gente para um pacote do Android SDK ("ndk;23.2.8568313" -> "NDK, ~1 GB")."""
    return _NOMES_DO_SDK.get(pacote.split(";")[0], pacote.split(";")[0])


def versoes_gradle(texto: str) -> dict:
    """compileSdk, buildTools e ndkVersion do platform/android/java/app/config.gradle do Godot."""
    def _achar(padrao):
        m = re.search(padrao, texto)
        if not m:
            raise ErroGerador(f"Não achei {padrao!r} no config.gradle do Godot.")
        return m.group(1)
    return {
        "compileSdk": _achar(r"compileSdk\s*:\s*(\d+)"),
        "buildTools": _achar(r"buildTools\s*:\s*'([^']+)'"),
        "ndk": _achar(r"ndkVersion\s*:\s*'([^']+)'"),
    }
