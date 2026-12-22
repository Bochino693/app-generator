"""AS PEÇAS ANDROID DE CADA JOGO: o Arduino pelo USB, a câmera, o "abre sozinho ao ligar" -- dentro do APK.

O Godot sozinho não fala com uma placa de Arduino pelo USB nem com uma câmera:
quem faz isso são peças em Java que cada jogo traz no próprio repositório. No PC
do programador elas entram pelo Gradle (que baixa mais de 1 GB e recompila tudo a
cada APK) ou por um roteiro do jogo. O Gerador não usa nenhum dos dois: ele põe
as peças no MOTOR do Android, antes de o Godot exportar, e o APK sai com elas.
Até a 2.1.8 o Gerador montava esses jogos SEM as peças.

De onde elas vêm (`procurar`), na ordem:
  * android/modelo_android/extras.zip -- as peças já prontas para o motor do
    Godot 3.6.3: é só trocar os arquivos (Slam Arena, Strike Kids, Dragon Bowling);
  * android/plugins/*.gdap (Godot 3) ou addons/*/ (Godot 4) -- complementos no
    formato do Android (.aar), ligados no preset ou no projeto do jogo. O Gerador
    faz com eles o que o Gradle faria: junta o código Java (d8), o manifesto e os
    recursos (axml.py, arsc.py), e as bibliotecas de fora que eles usam;
  * android_camera/*.jar + "camera/nativa" no project.godot -- a foto do jogador
    do Lazer Shot; e "tela/seta_nula" -- a seta do mouse que some de verdade.

As bibliotecas de fora vêm do endereço oficial de cada uma, uma vez por PC. As que
os jogos já usam estão em modelos/bibliotecas.json, com o sha256 conferido aqui.

`preparar` faz tudo o que pode dar errado ANTES do serial; `por_no_motor` só junta
o resultado ao motor da máquina; `faltas_no_apk` confere o APK pronto.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import struct
import urllib.error
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import convertidos
from .arsc import DENSIDADES, ErroArsc, Tabela
from .axml import ANDROID, Axml, ErroAxml, Referencia, atributos_do_xml
from .presets import Presets
from .trava import pasta_modelos
from .util import ErroGerador, apagar_pasta, baixar, rodar, sha256_arquivo

_ANDROID = "{" + ANDROID + "}"
_FERRAMENTAS = "{http://schemas.android.com/tools}"
_MANIFESTO, _RECURSOS = "AndroidManifest.xml", "resources.arsc"
_DEX = re.compile(r"classes(\d*)\.dex")
_MOTOR_ANDROID = re.compile(r"lib/([\w-]+)/libgodot_android\.so")
#: As telas em que os APKs do Gerador abrem (o motor compilado por ele só tem estas duas).
ARQUITETURAS = ("arm64-v8a", "armeabi-v7a")
#: As setas do mouse que o Godot 3 pede ao Android, na ordem dele. Todas viram 0, o "nenhuma" do Android.
_SETAS = struct.pack("<17i", 1000, 1008, 1002, 1007, 1004, 1004, 1021, 1021, 1000, 1015, 1014, 1017, 1016, 1020,
                     1015, 1014, 1003)
#: Onde ficam as bibliotecas do Android, fora as que o complemento indicar.
_REPOSITORIOS = ("https://repo.maven.apache.org/maven2", "https://dl.google.com/dl/android/maven2")
_COORDENADA = re.compile(r"[\w.\-]+:[\w.\-]+:[\w.\-]+(@aar|@jar)?")
#: Cópia das bibliotecas já conhecidas, para o dia em que o endereço oficial não responder.
_COPIA = "https://github.com/Bochino693/app-generator/releases/download/motores/{arquivo}"
_LIMITE_DA_BIBLIOTECA = 60 * 1024 * 1024
#: A tela cheia para TV Box que alguns jogos pedem no roteiro deles (feita por ferramentas_dev/compilar_quiosque.py).
TELA_CHEIA = pasta_modelos() / "tela_cheia.dex"
_HOME, _PADRAO = "android.intent.category.HOME", "android.intent.category.DEFAULT"
#: A porta por onde o jogo atende a tecla Home (um apelido da tela dele).
TELA_INICIAL = "br.com.lazersport.ligar.Inicio"
_META_TELA_CHEIA = ("org.godotengine.plugin.v1.LazerTelaCheia", "br.com.lazersport.kids.TelaCheia")


class FaltaBiblioteca(ErroGerador):
    """Uma biblioteca de fora não pôde ser baixada."""


@dataclass
class Complemento:
    """Um complemento do Android ligado no jogo."""
    nome: str
    arquivo: Path
    locais: list = field(default_factory=list)         # outros .aar/.jar do próprio jogo
    remotas: list = field(default_factory=list)        # "grupo:nome:versão"
    repositorios: list = field(default_factory=list)


@dataclass
class Pecas:
    """O que ESTE jogo traz de Android (vazio = nada: o motor vai como está)."""
    prontas: Path | None = None                        # o extras.zip
    complementos: list = field(default_factory=list)
    codigo: list = field(default_factory=list)         # .jar soltos (a câmera do Lazer Shot)
    seta_nula: bool = False
    tela_cheia: bool = False
    categorias: list = field(default_factory=list)     # a mais, na tela que abre o jogo
    aparelhos: list = field(default_factory=list)      # [(nome, obrigatório)] dos <uses-feature>
    ajustes: dict = field(default_factory=dict)        # o que muda no project.godot só nesta montagem
    pacote: str = ""

    def __bool__(self):
        return bool(self.prontas or self.complementos or self.codigo or self.seta_nula)

    def nomes(self) -> str:
        nomes = [c.nome for c in self.complementos]
        if self.prontas:
            nomes.append("peças Android do próprio jogo")
        if self.codigo:
            nomes.append("câmera")
        if self.seta_nula:
            nomes.append("seta do mouse escondida")
        return ", ".join(nomes)


@dataclass
class Preparadas:
    """As peças prontas para entrar no motor: {caminho no APK: conteúdo}."""
    arquivos: dict = field(default_factory=dict)
    seta_nula: bool = False
    avisos: list = field(default_factory=list)
    ajustes: dict = field(default_factory=dict)


# ================================================================== o que o jogo traz
def _ler(arquivo: Path) -> str:
    try:
        return arquivo.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def _lista(texto: str) -> list:
    return re.findall(r'"([^"]*)"', texto or "")


def _da_gdap(arquivo: Path) -> Complemento | None:
    """O complemento descrito num .gdap (o formato do Godot 3)."""
    campos = dict(re.findall(r'(?m)^\s*(\w+)\s*=\s*(\[[^\]]*\]|"[^"]*")', _ler(arquivo)))
    nome, binario = (_lista(campos.get("name", "")) or [""])[0], (_lista(campos.get("binary", "")) or [""])[0]
    if not nome or not binario:
        return None
    remoto = (_lista(campos.get("binary_type", "")) or ["local"])[0] == "remote"
    c = Complemento(nome, arquivo.parent / ("" if remoto else binario),
                    [arquivo.parent / x for x in _lista(campos.get("local", ""))],
                    _lista(campos.get("remote", "")), _lista(campos.get("custom_maven_repos", "")))
    if remoto:
        c.arquivo, c.remotas = None, [binario] + c.remotas
    return c


def _dos_addons(projeto: Path) -> list:
    """Os complementos do Android dos addons LIGADOS no projeto (Godot 4)."""
    achados = []
    ligados = re.search(r"(?ms)^\[editor_plugins\].*?^enabled=(?:PackedStringArray|PoolStringArray)?\(?([^)\n]*)",
                        _ler(projeto / "project.godot"))
    for caminho in _lista(ligados.group(1)) if ligados else []:
        pasta = projeto / caminho.replace("res://", "").rsplit("/", 1)[0]
        aars, remotas, repositorios, nome = [], [], [], pasta.name
        for script in sorted(pasta.rglob("*.gd")):
            texto = re.sub(r"(?m)#.*$", "", _ler(script))
            if "EditorExportPlugin" not in texto:
                continue
            citados = _lista(texto)
            binarios = [x for x in citados if x.lower().endswith((".aar", ".jar"))]
            if any("release" in x.lower() for x in binarios):
                binarios = [x for x in binarios if "debug" not in x.lower()]
            aars += [x for x in binarios if x not in aars]
            remotas += [x for x in citados if _COORDENADA.fullmatch(x)]
            if "_get_android_dependencies_maven_repos" in texto:
                repositorios += [x for x in citados if x.startswith("https://")]
        if aars or remotas:     # (os caminhos são a partir da pasta addons)
            arquivos = [projeto / x.replace("res://", "") if x.startswith("res://") else projeto / "addons" / x
                        for x in aars]
            achados.append(Complemento(nome, arquivos[0] if arquivos else None, arquivos[1:], remotas, repositorios))
    return achados


def _do_roteiro(projeto: Path, pecas: Pecas):
    """O que o roteiro de APK do jogo escreve no manifesto do modelo Android (o que o plugin não traz).

    O Super Boxing e o Swish Arena têm o mesmo roteiro: dois textos prontos, `$Categorias` e `$Recursos`,
    e a tela que abre o jogo reescrita para ocupar a TV inteira."""
    texto = "\n".join(_ler(x) for onde in (projeto.glob("GERAR_APK*.ps1"), (projeto / "tools").rglob("GERAR_APK*.ps1"))
                      for x in sorted(onde))
    for nome, onde in (("Categorias", pecas.categorias), ("Recursos", pecas.aparelhos)):
        for bloco in re.findall(r"(?s)\$" + nome + r"\s*=\s*@'(.*?)\n'@", texto):
            if nome == "Categorias":
                onde += [x for x in re.findall(r'<category android:name="([\w.]+)"', bloco) if x not in onde]
            else:
                onde += re.findall(r'<uses-feature android:name="([\w.]+)" android:required="(\w+)"', bloco)
    pecas.tela_cheia = "FLAG_LAYOUT_IN_OVERSCAN" in texto


def procurar(projeto: Path, motor: str, texto_dos_presets: str = "", preset: str = "") -> Pecas:
    """As peças Android que o jogo em `projeto` traz (olha só os arquivos dele)."""
    projeto, pecas = Path(projeto), Pecas()
    godot3 = motor.startswith("3.")
    ligados = set()
    if texto_dos_presets and preset:
        p = Presets(texto_dos_presets)
        try:
            secao = f"preset.{p.achar_preset(preset)[0]}.options"
        except ErroGerador:
            secao = ""
        for chave in p.chaves(secao) if secao else []:
            if chave.startswith("plugins/") and (p.valor(secao, chave) or "").strip() == "true":
                ligados.add(chave.split("/", 1)[1])
        pecas.pacote = (p.valor(secao, "package/unique_name") or "").strip().strip('"') if secao else ""
    prontas = projeto / "android" / "modelo_android" / "extras.zip"
    config = _ler(projeto / "project.godot")
    if godot3 and prontas.is_file():
        pecas.prontas = prontas     # já traz os complementos do jogo dentro
        giro = re.search(r"(?m)^tela/giro=(-?\d)\s*$", config)
        abertura = re.search(r'(?m)^boot_splash/image="res://(.*/)splash\.png"', config)
        if giro and abertura:       # a imagem de abertura já girada como a tela do jogo
            girada = f"{abertura.group(1)}splash_giro_{giro.group(1).replace('-', 'm')}.png"
            if (projeto / girada).is_file():
                pecas.ajustes["boot_splash/image"] = f'"res://{girada}"'
        return pecas
    if godot3:
        for arquivo in sorted((projeto / "android" / "plugins").rglob("*.gdap")):
            c = _da_gdap(arquivo)
            if c and c.nome in ligados:
                pecas.complementos.append(c)
        if pecas.complementos:
            _do_roteiro(projeto, pecas)
        if re.search(r"(?m)^tela/seta_nula=", config):
            pecas.seta_nula, pecas.ajustes["tela/seta_nula"] = True, "true"
        if re.search(r"(?m)^camera/nativa=", config):
            pecas.codigo = sorted((projeto / "android_camera").glob("*.jar"))
            if pecas.codigo:
                pecas.ajustes["camera/nativa"] = "true"
    else:
        pecas.complementos = _dos_addons(projeto)
    return pecas


def ajustar_projeto(dados: bytes, ajustes: dict) -> bytes:
    """O project.godot com os `ajustes` ({chave: valor}); só mexe em chave que já existe."""
    for chave, valor in ajustes.items():
        dados = re.sub(rb"(?m)^" + re.escape(chave.encode()) + rb"=[^\r\n]*",
                       lambda _: chave.encode() + b"=" + valor.encode("utf-8"), dados, count=1)
    return dados


# ================================================================== o código Java
def _constantes(b: bytes) -> tuple:
    """(textos, classes, nomes+tipos, campos) da tabela de constantes de um .class."""
    if b[:4] != b"\xca\xfe\xba\xbe":
        raise ValueError("não é um .class")
    quantas, p, i = struct.unpack(">H", b[8:10])[0], 10, 1
    textos, classes, pares, campos = {}, {}, {}, []
    while i < quantas:
        t = b[p]
        if t == 1:
            n = struct.unpack(">H", b[p + 1:p + 3])[0]
            textos[i] = b[p + 3:p + 3 + n].decode("utf-8", "replace")
            p += 3 + n
        elif t == 7:
            classes[i] = struct.unpack(">H", b[p + 1:p + 3])[0]
            p += 3
        elif t in (8, 16, 19, 20):
            p += 3
        elif t == 15:
            p += 4
        elif t in (5, 6):       # (estes ocupam dois lugares na tabela)
            p += 9
            i += 1
        elif t in (3, 4, 9, 10, 11, 12, 17, 18):
            if t in (9, 12):
                par = struct.unpack(">HH", b[p + 1:p + 5])
                if t == 12:
                    pares[i] = par
                else:
                    campos.append(par)
            p += 5
        else:
            raise ValueError(f"constante de tipo {t}")
        i += 1
    return textos, classes, pares, campos


def _o_que_usa(b: bytes) -> tuple:
    """(classes citadas, {(classe R, campo)}) de um .class."""
    textos, classes, pares, campos = _constantes(b)
    citadas = set()
    for n in classes.values():
        nome = textos.get(n, "").lstrip("[")
        citadas.add(nome[1:-1] if nome.startswith("L") and nome.endswith(";") else nome)
    for _, tipo in pares.values():
        citadas.update(re.findall(r"L([^;<]+);", textos.get(tipo, "")))
    recursos = set()
    for classe, par in campos:
        dono = textos.get(classes.get(classe, 0), "")
        if re.search(r"/R\$\w+$", dono) and par in pares:
            recursos.add((dono, textos.get(pares[par][0], "")))
    return citadas, recursos


def _classe_r(nome: str, campos: dict) -> bytes:
    """O .class da classe R (`nome` = "pacote/R$xml") com os números dos recursos."""
    constantes = [b"\x01" + struct.pack(">H", len(t)) + t for t in (nome.encode(), b"java/lang/Object", b"I",
                                                                    b"ConstantValue")]
    constantes += [b"\x07" + struct.pack(">H", 1), b"\x07" + struct.pack(">H", 2)]      # 5 e 6: as classes
    corpo = b""
    for campo, numero in sorted(campos.items()):
        texto = campo.encode("utf-8")
        constantes += [b"\x01" + struct.pack(">H", len(texto)) + texto, b"\x03" + struct.pack(">I", int(numero))]
        n = len(constantes)
        corpo += struct.pack(">HHHHHIH", 0x0019, n - 1, 3, 1, 4, 2, n)      # public static final int
    return (struct.pack(">IHHH", 0xCAFEBABE, 0, 50, len(constantes) + 1) + b"".join(constantes)
            + struct.pack(">HHHHH", 0x0031, 5, 6, 0, len(campos)) + corpo + struct.pack(">HH", 0, 0))


def classes_do_dex(b: bytes) -> set:
    """Os nomes ("pacote/Classe") das classes que um .dex traz."""
    if b[:4] != b"dex\n":
        raise ErroGerador("O código Java do motor não está no formato que conheço.")
    palavras, tipos = struct.unpack_from("<I", b, 60)[0], struct.unpack_from("<I", b, 68)[0]
    quantas, onde = struct.unpack_from("<II", b, 96)
    nomes = set()
    for i in range(quantas):
        tipo = struct.unpack_from("<I", b, onde + 32 * i)[0]
        p = struct.unpack_from("<I", b, palavras + 4 * struct.unpack_from("<I", b, tipos + 4 * tipo)[0])[0]
        while b[p] & 0x80:
            p += 1
        nomes.add(b[p + 1:b.index(0, p + 1)].decode("utf-8", "replace")[1:-1])
    return nomes


class _Pacote:
    """Um .aar ou .jar aberto."""

    def __init__(self, arquivo: Path):
        self.nome = arquivo.name
        self.classes, self.bibliotecas, self.recursos, self.outros = {}, {}, {}, {}
        self.manifesto = None
        try:
            with zipfile.ZipFile(arquivo) as zf:
                if arquivo.suffix.lower() == ".jar":
                    self._codigo(zf)
                    return
                for nome in zf.namelist():
                    if nome.endswith("/"):
                        continue
                    if nome == _MANIFESTO:
                        self.manifesto = zf.read(nome)
                    elif nome == "classes.jar" or re.fullmatch(r"libs/[^/]+\.jar", nome):
                        with zipfile.ZipFile(io.BytesIO(zf.read(nome))) as jar:
                            self._codigo(jar)
                    elif nome.startswith("jni/") and nome.endswith(".so"):
                        self.bibliotecas["lib/" + nome[4:]] = zf.read(nome)
                    elif nome.startswith("res/"):
                        self.recursos[nome] = zf.read(nome)
                    elif nome.startswith("assets/"):
                        self.outros[nome] = zf.read(nome)
        except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
            raise ErroGerador(f"A peça Android {arquivo.name} não abre ({exc}).") from None

    def _codigo(self, zf: zipfile.ZipFile):
        for nome in zf.namelist():
            if nome.endswith(".class") and not nome.startswith("META-INF/") and nome != "module-info.class":
                self.classes.setdefault(nome[:-6], zf.read(nome))


# ================================================================== as bibliotecas de fora
def _conhecidas() -> dict:
    return json.loads((pasta_modelos() / "bibliotecas.json").read_text(encoding="utf-8"))


class Bibliotecas:
    """Baixa as bibliotecas do Android que os complementos usam (uma vez por PC)."""

    def __init__(self, pasta: Path, log=print, progresso=None, cancelar=None, baixar_fn=baixar, conhecidas=None):
        self.pasta, self.log, self.progresso, self.cancelar = Path(pasta), log, progresso, cancelar
        self._baixar = baixar_fn
        self._conhecidas = _conhecidas() if conhecidas is None else conhecidas

    def _buscar(self, urls: list, destino: Path) -> Path | None:
        """Baixa da primeira que tiver. None = nenhuma tem (404); sem internet = erro."""
        sem_rede = None
        for url in urls:
            try:
                return self._baixar(url, destino, None, self.cancelar, tentativas=3, limite=_LIMITE_DA_BIBLIOTECA)
            except ErroGerador as exc:
                causa = exc.__cause__
                if not (isinstance(causa, urllib.error.HTTPError) and causa.code in (401, 403, 404, 410)):
                    sem_rede = sem_rede or exc
        if sem_rede:
            raise FaltaBiblioteca(f"Este jogo usa uma biblioteca do Android que não consegui baixar "
                                  f"({destino.name}): {sem_rede} Confira a internet e gere de novo.") from sem_rede
        return None

    def baixar(self, coordenada: str, repositorios: list) -> Path | None:
        """O arquivo da biblioteca "grupo:nome:versão" neste PC (None = ela não existe nos endereços)."""
        coordenada, _, tipo = coordenada.partition("@")
        grupo, nome, versao = coordenada.split(":")[:3]
        ficha = self._conhecidas.get(coordenada)
        if ficha:
            destino = self.pasta / ficha["arquivo"]
            if destino.is_file() and sha256_arquivo(destino) == ficha["sha256"]:
                return destino
            self.log(f"Baixando a biblioteca {nome} {versao} (uma vez só).")
            for url in (ficha["url"], _COPIA.format(arquivo=ficha["arquivo"])):
                try:
                    if self._buscar([url], destino) and sha256_arquivo(destino) == ficha["sha256"]:
                        return destino
                except FaltaBiblioteca as exc:
                    self.log(f"   {exc}")
                destino.unlink(missing_ok=True)
            raise FaltaBiblioteca(f"Este jogo usa a biblioteca {nome} {versao} do Android e não consegui baixá-la. "
                                  "Confira a internet e gere de novo.")
        base = f"{grupo.replace('.', '/')}/{nome}/{versao}/{nome}-{versao}"
        for extensao in ([tipo] if tipo else ["aar", "jar"]):
            destino = self.pasta / f"{grupo}.{nome}-{versao}.{extensao}"
            if destino.is_file() and zipfile.is_zipfile(destino):
                return destino
            self.log(f"Procurando a biblioteca {nome} {versao} ({extensao}).")
            if self._buscar([f"{r.rstrip('/')}/{base}.{extensao}" for r in self._ordem(grupo, repositorios)], destino):
                return destino
        return None

    @staticmethod
    def _ordem(grupo: str, repositorios: list) -> list:
        extras = [r for r in repositorios if r.startswith("https://")]
        return extras + list(_REPOSITORIOS) if grupo.startswith("com.github.") else list(_REPOSITORIOS) + extras

    def precisa_de(self, coordenada: str, repositorios: list) -> list:
        """As bibliotecas que esta usa, da mais parecida com ela para a menos (é a ordem de procurar)."""
        coordenada = coordenada.partition("@")[0]
        ficha = self._conhecidas.get(coordenada)
        if ficha:
            return list(ficha["precisa"])
        grupo, nome, versao = coordenada.split(":")[:3]
        base = f"{grupo.replace('.', '/')}/{nome}/{versao}/{nome}-{versao}.pom"
        destino = self.pasta / f"{grupo}.{nome}-{versao}.pom"
        if not destino.is_file() and not self._buscar([f"{r.rstrip('/')}/{base}"
                                                       for r in self._ordem(grupo, repositorios)], destino):
            return []
        try:
            raiz = ET.fromstring(re.sub(rb'\sxmlns="[^"]+"', b"", destino.read_bytes(), count=1))
        except (ET.ParseError, OSError):
            return []
        valores = {"project.version": versao, "project.groupId": grupo}
        valores.update({p.tag: (p.text or "").strip() for p in raiz.findall("properties/*") if isinstance(p.tag, str)})
        achadas = []
        for d in raiz.findall("dependencies/dependency"):
            campo = {f.tag: re.sub(r"\$\{([^}]+)\}", lambda m: valores.get(m.group(1), m.group(0)),
                                   (f.text or "").strip()) for f in d if isinstance(f.tag, str)}
            completa = ":".join(campo.get(x, "") for x in ("groupId", "artifactId", "version"))
            if campo.get("scope", "compile") in ("compile", "runtime") and campo.get("optional") != "true" \
                    and _COORDENADA.fullmatch(completa):
                achadas.append(completa)
        return sorted(achadas, key=lambda c: c.split(":")[0] != grupo)


def _juntar_codigo(pecas: Pecas, do_motor: set, bibliotecas: Bibliotecas) -> tuple:
    """(pacotes na ordem, classes {nome: bytes}, campos R usados, o que falta) -- só com as bibliotecas que o
    código do jogo alcança: as que o Gradle traria sem serem usadas (telas, animações...) ficam de fora."""
    pacotes, classes, repositorios = [], {}, []
    for c in pecas.complementos:
        repositorios += [r for r in c.repositorios if r not in repositorios]
        for arquivo in ([c.arquivo] if c.arquivo else []) + c.locais:
            if not arquivo.is_file():
                raise ErroGerador(f"O jogo liga o complemento {c.nome}, mas o arquivo dele não está no código "
                                  f"({arquivo.name}). Envie o arquivo para o GitHub e gere de novo. Nada foi gerado.")
            pacotes.append(_Pacote(arquivo))
    pacotes += [_Pacote(arquivo) for arquivo in pecas.codigo]
    for pacote in pacotes:
        for nome, dados in pacote.classes.items():
            classes.setdefault(nome, dados)
    usadas, faltam, campos = set(), set(), set()
    fila = list(classes)

    def andar():
        while fila:
            nome = fila.pop()
            if nome in usadas:
                continue
            usadas.add(nome)
            citadas, recursos = _o_que_usa(classes[nome])
            campos.update(recursos)
            for outra in citadas:
                if outra in classes:
                    faltam.discard(outra)
                    if outra not in usadas:
                        fila.append(outra)
                elif outra not in do_motor and not _do_sistema(outra):
                    faltam.add(outra)

    def entrar(pacote: _Pacote):
        pacotes.append(pacote)
        for nome, dados in pacote.classes.items():
            if nome not in classes and nome not in do_motor:
                classes[nome] = dados
        fila.extend(n for n in list(faltam) if n in classes)
        faltam.difference_update(classes)
        andar()

    andar()
    vistas, a_ver = set(), []
    for c in pecas.complementos:
        for coordenada in c.remotas:
            chave = coordenada.partition("@")[0].rsplit(":", 1)[0]
            if chave in vistas:
                continue
            vistas.add(chave)
            arquivo = bibliotecas.baixar(coordenada, repositorios)
            if arquivo is None:
                raise FaltaBiblioteca(f"O complemento {c.nome} usa a biblioteca {coordenada}, que não existe nos "
                                      "endereços que ele indica. Nada foi gerado.")
            entrar(_Pacote(arquivo))
            a_ver.append(coordenada)
    while a_ver and any(not re.search(r"/R(\$\w+)?$", n) for n in faltam):
        for coordenada in bibliotecas.precisa_de(a_ver.pop(0), repositorios):
            chave = coordenada.partition("@")[0].rsplit(":", 1)[0]
            if chave in vistas or not any(not re.search(r"/R(\$\w+)?$", n) for n in faltam):
                continue
            vistas.add(chave)
            a_ver.append(coordenada)
            arquivo = bibliotecas.baixar(coordenada, repositorios)
            pacote = _Pacote(arquivo) if arquivo else None
            if pacote and any(n in pacote.classes for n in faltam):
                entrar(pacote)
    return pacotes, classes, campos, {n for n in faltam if not re.search(r"/R(\$\w+)?$", n)}


def _do_sistema(nome: str) -> bool:
    """A classe é do próprio Android (ou um tipo simples)?"""
    if len(nome) <= 1 or nome.startswith(("java/", "javax/", "dalvik/", "sun/", "org/json/", "org/w3c/", "org/xml/",
                                          "org/xmlpull/", "org/apache/http/")):
        return True
    return nome.startswith("android/") and not nome.startswith("android/support/")


# ================================================================== o manifesto e os recursos
class _Recursos:
    """Põe na tabela do APK os recursos que as peças usam, e diz o número deles."""

    def __init__(self, tabela: Tabela, pacotes: list, arquivos: dict):
        self.tabela, self.pacotes, self.arquivos = tabela, pacotes, arquivos
        self._andamento = {}

    def numero(self, tipo: str, nome: str):
        existente = self.tabela.achar(tipo, nome)
        if existente is not None:
            return Referencia(existente)
        padrao = re.compile(r"res/" + re.escape(tipo) + r"(?:-([\w-]+))?/" + re.escape(nome) + r"\.([\w.]+)")
        for pacote in self.pacotes:
            numero = None
            for caminho, dados in sorted(pacote.recursos.items()):
                achado = padrao.fullmatch(caminho)
                if not achado:
                    continue
                variacao = re.sub(r"-?v\d+$", "", achado.group(1) or "")
                if variacao and variacao not in DENSIDADES or achado.group(2) == "9.png":
                    continue        # (idioma, posição da tela, imagem elástica: nenhum jogo usa)
                numero = Referencia(self.tabela.por(tipo, nome, caminho, DENSIDADES.get(variacao, 0)))
                if achado.group(2) == "xml" and tipo != "raw":
                    dados = Axml.de_texto(dados, self.numero).bytes()
                self.arquivos[caminho] = dados
            if numero is not None:
                return numero
        for pacote in self.pacotes:         # um texto ou sim/não simples: vai o próprio valor
            for caminho, dados in pacote.recursos.items():
                if not re.fullmatch(r"res/values/[^/]+\.xml", caminho):
                    continue
                for item in ET.fromstring(dados):
                    if item.tag == tipo and item.get("name") == nome and tipo in ("string", "bool", "integer") \
                            and not len(item):
                        texto = (item.text or "").strip()
                        return texto == "true" if tipo == "bool" else int(texto) if tipo == "integer" else texto
        raise ErroAxml(f"não achei o recurso @{tipo}/{nome} nas peças do jogo")


_COM_NOME = ("activity", "activity-alias", "service", "receiver", "provider", "meta-data", "uses-library", "property",
             "uses-permission", "uses-permission-sdk-23", "uses-feature", "permission", "permission-group",
             "permission-tree", "instrumentation", "action", "category")


def _igual_no_manifesto(x: Axml, dentro_de: int, elemento: ET.Element):
    """A posição do elemento de mesmo tipo e nome que já está em `dentro_de` (None = não tem)."""
    nome = elemento.get(_ANDROID + "name")
    if nome is None or elemento.tag not in _COM_NOME:
        return None
    return next((i for i in x.filhos(dentro_de, elemento.tag) if x.atributo(i, "name") == nome), None)


def _arrumar_nomes(raiz: ET.Element, pacote_do_jogo: str):
    """Completa os nomes de classe curtos (".Tela") e troca ${applicationId} pelo pacote do jogo."""
    dono = raiz.get("package") or ""
    for e in raiz.iter():
        if not isinstance(e.tag, str):
            continue
        for chave, valor in list(e.attrib.items()):
            if "${applicationId}" in valor:
                if not pacote_do_jogo or "$" in pacote_do_jogo:
                    raise ErroAxml("o complemento precisa do nome do pacote do jogo, que o preset não diz")
                e.set(chave, valor.replace("${applicationId}", pacote_do_jogo))
            elif "${" in valor:
                raise ErroAxml(f"não sei preencher {valor}")
        if e.tag in ("activity", "activity-alias", "service", "receiver", "provider", "application"):
            for chave in ("name", "targetActivity", "backupAgent"):
                valor = e.get(_ANDROID + chave)
                if valor and dono and (valor.startswith(".") or "." not in valor):
                    e.set(_ANDROID + chave, dono + "." + valor.lstrip("."))


def _fundir(x: Axml, dentro_de: int, elemento: ET.Element, recurso):
    """Põe `elemento` em `dentro_de`; se já tem um igual, só completa o que falta nele."""
    igual = _igual_no_manifesto(x, dentro_de, elemento)
    if igual is None:
        x.por_xml(dentro_de, elemento, recurso)
        return
    if elemento.tag in ("uses-permission", "uses-permission-sdk-23", "uses-feature", "action", "category"):
        return
    for nome, valor in atributos_do_xml(elemento, recurso)[0].items():
        if x.atributo(igual, nome) is None:
            x.por_atributo(igual, nome, valor)
    for filho in elemento:
        if isinstance(filho.tag, str):
            _fundir(x, igual, filho, recurso)


def juntar_manifesto(x: Axml, texto: bytes, recurso, pacote_do_jogo: str = "") -> None:
    """Junta ao manifesto do motor (`x`) o manifesto de texto de um complemento."""
    try:
        raiz = ET.fromstring(texto)
    except ET.ParseError as exc:
        raise ErroAxml(f"o manifesto do complemento não abre ({exc})") from None
    _arrumar_nomes(raiz, pacote_do_jogo)
    topo = x.raiz()
    for filho in raiz:
        if not isinstance(filho.tag, str):
            continue
        if filho.tag == "uses-sdk":
            minimo = filho.get(_ANDROID + "minSdkVersion") or ""
            for i in x.filhos(topo, "uses-sdk"):
                if minimo.isdigit() and int(minimo) > int(x.atributo(i, "minSdkVersion") or 1):
                    x.por_atributo(i, "minSdkVersion", int(minimo))
        elif filho.tag == "application":
            app = x.filhos(topo, "application")[0]
            for nome, valor in atributos_do_xml(filho, recurso)[0].items():
                if x.atributo(app, nome) is None:
                    x.por_atributo(app, nome, valor)
            for item in filho:
                if isinstance(item.tag, str):
                    _fundir(x, x.filhos(topo, "application")[0], item, recurso)
        else:
            _fundir(x, topo, filho, recurso)


def _tela_do_jogo(x: Axml, app: int):
    for tela in x.filhos(app, "activity"):
        for filtro in x.filhos(tela, "intent-filter"):
            if "android.intent.category.LAUNCHER" in {x.atributo(i, "name") for i in x.filhos(filtro, "category")}:
                return filtro
    return None


# ================================================================== preparar
def o_que_falta(pecas: Pecas, fer) -> list:
    """O que falta NESTE PC para juntar as peças (só quem traz código Java precisa de ferramenta)."""
    if not pecas.complementos and not pecas.codigo:
        return []
    faltas = []
    if fer.java() is None:
        faltas.append("Java 17")
    if fer.build_tools("lib/d8.jar") is None:
        faltas.append("Android SDK (d8)")
    return faltas


def _dex(classes: dict, minimo: int, fer, trabalho: Path, log, cancelar, rodar_fn) -> list:
    """Passa as classes Java para o formato do Android (d8). Devolve os .dex, na ordem.

    As mesmas classes já convertidas neste PC não passam de novo (convertidos.py)."""
    d8 = fer.build_tools("lib/d8.jar") / "lib" / "d8.jar"
    ordenadas = sorted(classes.items())
    guardados = fer.base / "convertidos"
    nome = convertidos.nome_de("peças", sha256_arquivo(d8), minimo, *(parte for item in ordenadas for parte in item))
    prontos = convertidos.ler(guardados, nome)
    if prontos:
        return [dados for _nome, dados in prontos]
    entrada, saida = trabalho / "pecas.jar", trabalho / "dex"
    apagar_pasta(saida)
    saida.mkdir(parents=True)
    with zipfile.ZipFile(entrada, "w", zipfile.ZIP_STORED) as zf:
        for classe, dados in ordenadas:
            zf.writestr(classe + ".class", dados)
    ultimas = []

    def ouvir(linha):
        # o d8 não recebe as classes do próprio Android: cada "não achei a java.lang.Runnable" é só um lembrete
        if linha.startswith(("Picked up ", "Warning", "Info")) or "was not found" in linha:
            return
        ultimas.append(linha.strip()[:300])
        del ultimas[:-6]

    codigo = (rodar_fn or rodar)(
        [fer.java(), "-cp", d8, "com.android.tools.r8.D8", "--release", "--min-api", str(minimo),
         "--output", saida, entrada],
        cwd=trabalho, env=fer.env(), saida=ouvir, cancelar=cancelar, timeout=900)
    feitos = sorted((p for p in saida.iterdir() if _DEX.fullmatch(p.name)), key=lambda p: (len(p.name), p.name))
    if codigo != 0 or not feitos:
        raise ErroGerador(f"Não consegui preparar as peças Android do jogo: o d8 falhou (código {codigo}). "
                          + " | ".join(ultimas))
    prontos = [(p.name, p.read_bytes()) for p in feitos]
    convertidos.guardar(guardados, nome, prontos)
    return [dados for _nome, dados in prontos]


def _das_prontas(pecas: Pecas, modelo: zipfile.ZipFile, feitas: Preparadas):
    try:
        with zipfile.ZipFile(pecas.prontas) as zf:
            for info in zf.infolist():
                nome = info.filename
                # as bibliotecas do motor ficam: são as que têm a chave da máquina
                if not info.is_dir() and not nome.startswith(("lib/", "META-INF/")) and ".." not in nome.split("/"):
                    feitas.arquivos[nome] = zf.read(info)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ErroGerador(f"As peças Android do jogo (android/modelo_android/extras.zip) não abrem ({exc}). "
                          "Nada foi gerado.") from None
    # as peças trocam a tabela de recursos: os números que o código do motor usa têm que ser os mesmos nela
    if _RECURSOS in feitas.arquivos and "classes.dex" not in feitas.arquivos:
        novos = Tabela(feitas.arquivos[_RECURSOS]).todos()
        trocados = [nome for (tipo, nome), n in Tabela(modelo.read(_RECURSOS)).todos().items()
                    if novos.get((tipo, nome), n) != n]
        if trocados:
            raise ErroGerador("As peças Android deste jogo (android/modelo_android/extras.zip) foram feitas para outro "
                              f"motor do Godot ({len(trocados)} recursos trocados: {', '.join(trocados[:3])}...). O jogo "
                              "fecharia ao abrir. Nada foi gerado.")
    versoes = [_versao_do_motor(dados) for dados in (feitas.arquivos.get(_MANIFESTO), modelo.read(_MANIFESTO)) if dados]
    if len(set(versoes)) > 1:
        feitas.avisos.append(f"As peças Android deste jogo foram feitas para o Godot {versoes[0]} e o motor é o "
                             f"{versoes[1]}: teste o APK no aparelho antes de entregar.")


def _versao_do_motor(manifesto: bytes) -> str:
    x = Axml(manifesto)
    for app in x.filhos(x.raiz(), "application"):
        for i in x.filhos(app, "meta-data"):
            if x.atributo(i, "name") == "org.godotengine.library.version":
                return str(x.atributo(i, "value"))
    return ""


def preparar(pecas: Pecas, modelo: Path, fer, log=print, cancelar=None, progresso=None, rodar_fn=None,
             bibliotecas: Bibliotecas | None = None) -> Preparadas:
    """Deixa as peças do jogo prontas para entrar em qualquer motor igual ao `modelo` (muda só a chave)."""
    feitas = Preparadas(seta_nula=pecas.seta_nula, ajustes=pecas.ajustes)
    trabalho = fer.p.downloads / f"pecas-{os.getpid()}"
    apagar_pasta(trabalho)
    trabalho.mkdir(parents=True)
    try:
        with zipfile.ZipFile(modelo) as zf:
            if pecas.seta_nula:
                for nome in zf.namelist():
                    if _MOTOR_ANDROID.fullmatch(nome) and zf.read(nome).count(_SETAS) != 1:
                        raise ErroGerador("Este motor do Godot não guarda as setas do mouse onde o Gerador conhece: "
                                          "não consigo esconder a seta deste jogo. Nada foi gerado.")
            if pecas.prontas:
                _das_prontas(pecas, zf, feitas)
                return feitas
            if not pecas.complementos and not pecas.codigo:
                return feitas
            codigos = sorted((n for n in zf.namelist() if _DEX.fullmatch(n)), key=lambda n: (len(n), n))
            do_motor = set().union(*(classes_do_dex(zf.read(n)) for n in codigos))
            x, tabela = Axml(zf.read(_MANIFESTO)), Tabela(zf.read(_RECURSOS))
        pacotes, classes, campos, faltam = _juntar_codigo(
            pecas, do_motor, bibliotecas or Bibliotecas(fer.base / "bibliotecas", log, progresso, cancelar))
        if faltam:
            log(f"   {len(faltam)} classe(s) citada(s) que nenhuma biblioteca traz: "
                + ", ".join(sorted(faltam)[:5]))
        recursos = _Recursos(tabela, pacotes, feitas.arquivos)
        # o manifesto: primeiro o dos complementos do jogo, depois o das bibliotecas
        for pacote in pacotes:
            if pacote.manifesto:
                juntar_manifesto(x, pacote.manifesto, recursos.numero, pecas.pacote)
        _do_jogo_no_manifesto(x, pecas)
        # as classes R: os números dos recursos que o código Java usa
        numeros = {}
        for classe, campo in sorted(campos):
            if classe in classes or classe in do_motor:
                continue
            try:
                valor = recursos.numero(classe.rsplit("$", 1)[1], campo)
                if isinstance(valor, Referencia):
                    numeros.setdefault(classe, {})[campo] = valor
            except (ErroAxml, ErroArsc) as exc:
                feitas.avisos.append(f"Uma peça Android do jogo usa um recurso que não consegui colocar ({exc}).")
        for classe, valores in numeros.items():
            classes[classe] = _classe_r(classe, valores)
        topo = x.raiz()
        minimo = max([21] + [int(x.atributo(i, "minSdkVersion") or 0) for i in x.filhos(topo, "uses-sdk")])
        ultimo = max(int(_DEX.fullmatch(n).group(1) or 1) for n in codigos)
        novos = _dex(classes, minimo, fer, trabalho, log, cancelar, rodar_fn)
        if pecas.tela_cheia and TELA_CHEIA.is_file():
            novos.append(TELA_CHEIA.read_bytes())
        for i, dados in enumerate(novos, ultimo + 1):
            feitas.arquivos[f"classes{i}.dex"] = dados
        for pacote in pacotes:
            feitas.arquivos.update(pacote.outros)
            feitas.arquivos.update({n: d for n, d in pacote.bibliotecas.items() if n.split("/")[1] in ARQUITETURAS})
        feitas.arquivos[_MANIFESTO], feitas.arquivos[_RECURSOS] = x.bytes(), tabela.bytes()
        return feitas
    except (ErroAxml, ErroArsc, ET.ParseError, ValueError, KeyError, struct.error, zipfile.BadZipFile) as exc:
        raise ErroGerador(f"Não consegui juntar as peças Android do jogo ({pecas.nomes()}): {exc}. "
                          "Nada foi gerado.") from None
    finally:
        apagar_pasta(trabalho)


def _do_jogo_no_manifesto(x: Axml, pecas: Pecas):
    """O que o roteiro do jogo pede além dos complementos: aparecer no início da TV, a tela cheia."""
    topo = x.raiz()
    for nome, obrigatorio in pecas.aparelhos:
        if nome not in {x.atributo(i, "name") for i in x.filhos(topo, "uses-feature")}:
            x.por_elemento(topo, "uses-feature", {"name": nome, "required": obrigatorio == "true"})
    app = x.filhos(topo, "application")[0]
    filtro = _tela_do_jogo(x, app)
    for nome in pecas.categorias if filtro is not None else []:
        if nome in (_HOME, _PADRAO) and _HOME in pecas.categorias:
            continue
        if nome not in {x.atributo(i, "name") for i in x.filhos(filtro, "category")}:
            x.por_elemento(filtro, "category", {"name": nome})
    if filtro is not None and _HOME in pecas.categorias:
        # O jogo que se oferece como tela inicial da TV: por uma porta à parte, que fica fechada até a
        # ativação (ligar.py). Na tela do próprio jogo, o Android perguntaria antes do serial.
        tela = next(t for t in x.filhos(app, "activity") if filtro in x.filhos(t, "intent-filter"))
        porta = x.por_elemento(app, "activity-alias", {"name": TELA_INICIAL, "enabled": True, "exported": True,
                                                       "targetActivity": x.atributo(tela, "name")})
        filtro = x.por_elemento(porta, "intent-filter")
        x.por_elemento(filtro, "action", {"name": "android.intent.action.MAIN"})
        for nome in (_HOME, _PADRAO):
            x.por_elemento(filtro, "category", {"name": nome})
    if pecas.tela_cheia and TELA_CHEIA.is_file():
        x.por_elemento(app, "meta-data", {"name": _META_TELA_CHEIA[0], "value": _META_TELA_CHEIA[1]})


# ================================================================== pôr no motor e conferir
def por_no_motor(feitas: Preparadas, motor: Path, destino: Path) -> Path:
    """Copia o `motor` para `destino` com as peças dentro."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(motor, destino)
    with zipfile.ZipFile(destino, "a") as zf:
        antigos = {i.filename: i for i in zf.infolist()}
        novos = dict(feitas.arquivos)
        if feitas.seta_nula:
            for nome in antigos:
                if _MOTOR_ANDROID.fullmatch(nome):
                    novos[nome] = zf.read(nome).replace(_SETAS, b"\x00" * len(_SETAS))
        do_motor = next((i.compress_type for n, i in antigos.items() if n.endswith(".so")), zipfile.ZIP_DEFLATED)
        for nome, dados in sorted(novos.items()):
            antigo = antigos.get(nome)
            if antigo is not None:      # sai do índice do arquivo; o Godot só copia o que está nele
                zf.filelist.remove(antigo)
                del zf.NameToInfo[nome]
            info = zipfile.ZipInfo(nome, (1981, 1, 1, 1, 1, 2))
            if antigo is not None:
                info.compress_type = antigo.compress_type
            elif nome.endswith(".so"):
                info.compress_type = do_motor
            elif nome.lower().endswith((".png", ".jpg", ".webp", ".ogg", ".mp3", ".wav")):
                info.compress_type = zipfile.ZIP_STORED
            else:
                info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, dados)
    return destino


def _registros(x: Axml) -> set:
    """O que o manifesto registra: {(tipo, nome)} das telas, serviços, avisos, complementos e permissões."""
    topo = x.raiz()
    achados = {(x.nome(i), x.atributo(i, "name")) for i in x.filhos(topo) if x.nome(i) in _COM_NOME}
    for app in x.filhos(topo, "application"):
        achados |= {(x.nome(i), x.atributo(i, "name")) for i in x.filhos(app) if x.nome(i) in _COM_NOME}
        achados.add(("application", x.atributo(app, "name")))
    filtro = _tela_do_jogo(x, x.filhos(topo, "application")[0])
    if filtro is not None:
        achados |= {("category", x.atributo(i, "name")) for i in x.filhos(filtro, "category")}
    return {(t, n) for t, n in achados if isinstance(n, str) and not n.startswith("xr_")}


def faltas_no_apk(zf: zipfile.ZipFile, feitas: Preparadas) -> list:
    """O que falta para as peças estarem INTEIRAS no APK aberto em `zf` (lista vazia = estão)."""
    faltas, nomes = [], set(zf.namelist())
    codigo = None
    for nome, dados in feitas.arquivos.items():
        if nome == _MANIFESTO:
            faltam = _registros(Axml(dados)) - _registros(Axml(zf.read(_MANIFESTO)))
            faltas += [f"o manifesto não tem {tipo} {qual}" for tipo, qual in sorted(faltam)]
        elif nome == _RECURSOS:
            antes, agora = Tabela(dados), Tabela(zf.read(_RECURSOS))
            if (antes.tipos.textos, antes.nomes.textos) != (agora.tipos.textos, agora.nomes.textos):
                faltas.append("a tabela de recursos não é a das peças do jogo")
        elif _DEX.fullmatch(nome):
            if codigo is None:      # (o quiosque junta os .dex num só: vale a classe estar em algum deles)
                codigo = set()
                for n in sorted(n for n in nomes if _DEX.fullmatch(n)):
                    try:
                        codigo |= classes_do_dex(zf.read(n))
                    except (ErroGerador, struct.error, IndexError, ValueError):
                        faltas.append(f"o código Java {n} está estragado")
            faltam = classes_do_dex(dados) - codigo
            if faltam:
                faltas.append(f"{len(faltam)} classe(s) Java das peças do jogo não entraram ({min(faltam)}...)")
        elif nome not in nomes:
            faltas.append(f"não entrou {nome}")
        elif nome.startswith("lib/") and zf.read(nome) != dados:
            faltas.append(f"{nome} não é o das peças do jogo")
    if feitas.seta_nula and any(_SETAS in zf.read(n) for n in nomes if _MOTOR_ANDROID.fullmatch(n)):
        faltas.append("a seta do mouse não foi escondida no motor")
    return faltas
