"""A FOTO de cada jogo na tela do Gerador.

Os jogos da casa trazem a capa DENTRO do programa (web/img/capas/). Jogo que
entra depois -- sozinho, pelo GitHub -- não tem capa no programa, e ficava só
com um cartão de iniciais. A foto dele sai do CÓDIGO que o Gerador já baixou
(pasta obras/), do mesmo jeito que os diagramas. Por isso:

  * jogo novo aparece COM foto sozinho, sem versão nova do programa e sem
    mexer no site;
  * funciona sem internet (é o código já sincronizado);
  * a foto é a do commit que será montado -- mudou a arte no GitHub, muda aqui.

Qual arquivo é "a foto", olhando a pasta do projeto (onde está o project.godot):

  1. capa_gerador.(png|webp|jpg|jpeg|svg) -- para quem quiser escolher à mão;
  2. uma capa (capa, vitrine, cover, poster, banner...) QUADRADA;
  3. o ÍCONE DO PROJETO (application/config/icon do project.godot): é a arte
     quadrada que o próprio jogo escolheu como rosto, em geral com o nome dele;
  4. uma capa larga (a tela mostra o meio dela).

O cartão do jogo na tela é quadrado: por isso a arte quadrada vem antes da capa
larga. O ícone padrão do Godot não é foto de jogo nenhum, e imagem miúda não é
foto: os dois são ignorados (o jogo fica com o cartão de iniciais).

A tela só pede "a foto do jogo <slug>": caminho de arquivo nunca vem do pedido.
"""
from __future__ import annotations

import hashlib
import re
import struct
import sys
import threading
from pathlib import Path

from .fonte import MARCA_OK, _nome_repo

#: O que a tela sabe mostrar e com que tipo o servidor entrega.
IMAGENS = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
           ".svg": "image/svg+xml"}
#: Entre dois arquivos de mesmo nome, qual vem primeiro.
ORDEM_IMAGEM = [".png", ".webp", ".jpg", ".jpeg", ".svg"]

NOMES_ESCOLHIDOS = ("capa_gerador", "capa-gerador")
NOMES_DE_CAPA = ("capa", "vitrine", "cover", "poster", "banner", "thumbnail", "thumb")
NOMES_DE_ICONE = ("icon", "icone")      # só quando o project.godot não diz qual é o ícone
#: Onde procurar (a raiz do projeto e as pastas de arte de um nível só): não varre o repositório inteiro.
PASTAS_DE_ARTE = ("", "arte", "art", "imagens", "images", "img", "assets", "sprites", "ui", "vitrine", "capa")

LIMITE_ARQUIVO = 12 * 1024 * 1024   # foto maior que isto não vai para a tela
LADO_MINIMO = 96                    # menor que isto é ícone miúdo (o padrão do Godot 3 tem 64), não foto
QUASE_QUADRADA = 1.34               # até 4:3 cabe no cartão quadrado sem perder o que importa
_LEITURA = 256 * 1024               # o começo do arquivo basta para saber as medidas

SLUG = re.compile(r"[a-z0-9_][a-z0-9_-]{0,79}")   # o que o site usa como slug; nunca vira caminho de arquivo
_OBRA = re.compile(r"^(?P<repo>.+)-[0-9a-f]{12}$")
_ICONE_DO_PROJETO = re.compile(r'(?m)^\s*config/icon\s*=\s*"res://([^"\r\n]+)"')
_TAG_SVG = re.compile(r"(?is)<svg\b[^>]*>")
_NUMERO = r"([0-9]*\.?[0-9]+)"
#: A boca do robô do ícone padrão do Godot 4 (icon.svg que todo projeto novo ganha).
_ICONE_PADRAO_GODOT = "M105 673v33q407 354 814 0v-33z"
_SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def capas_do_programa() -> set:
    """Os jogos cuja capa vem DENTRO do programa (web/img/capas/<slug>.webp): esses já têm foto."""
    base = getattr(sys, "_MEIPASS", None)       # dentro do .exe (PyInstaller)
    raiz = Path(base) / "lsgerador" if base else Path(__file__).resolve().parent
    try:
        return {p.stem for p in (raiz / "web" / "img" / "capas").glob("*.webp")}
    except OSError:
        return set()


# ---------------------------------------------------------------------------------------------- medidas
def _medidas_png(d: bytes):
    if d[:8] != b"\x89PNG\r\n\x1a\n" or d[12:16] != b"IHDR" or len(d) < 24:
        return None
    return struct.unpack(">II", d[16:24])


def _medidas_jpeg(d: bytes):
    if d[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 <= len(d):
        if d[i] != 0xFF:
            i += 1
            continue
        marca = d[i + 1]
        if marca == 0xFF:               # enchimento
            i += 1
            continue
        if marca in (0x01, 0xD8) or 0xD0 <= marca <= 0xD7:   # sem tamanho
            i += 2
            continue
        tamanho = struct.unpack(">H", d[i + 2:i + 4])[0]
        if marca in _SOF:
            altura, largura = struct.unpack(">HH", d[i + 5:i + 9])
            return largura, altura
        if tamanho < 2:
            return None
        i += 2 + tamanho
    return None


def _medidas_webp(d: bytes):
    if d[:4] != b"RIFF" or d[8:12] != b"WEBP" or len(d) < 30:
        return None
    tipo = d[12:16]
    if tipo == b"VP8X":
        return int.from_bytes(d[24:27], "little") + 1, int.from_bytes(d[27:30], "little") + 1
    if tipo == b"VP8 " and d[23:26] == b"\x9d\x01\x2a":
        largura, altura = struct.unpack("<HH", d[26:30])
        return largura & 0x3FFF, altura & 0x3FFF
    if tipo == b"VP8L" and d[20] == 0x2F:
        bits = int.from_bytes(d[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    return None


def _medidas_svg(d: bytes):
    texto = d.decode("utf-8", "replace")
    tag = _TAG_SVG.search(texto)
    if not tag:
        return None
    caixa = re.search(rf'(?i)\bviewBox\s*=\s*["\']\s*{_NUMERO}[\s,]+{_NUMERO}[\s,]+{_NUMERO}[\s,]+{_NUMERO}', tag.group(0))
    lados = []
    for nome in ("width", "height"):
        achado = re.search(rf'(?i)(?<![\w-]){nome}\s*=\s*["\']\s*{_NUMERO}\s*(px)?\s*["\']', tag.group(0))
        lados.append(float(achado.group(1)) if achado else 0.0)
    if not (lados[0] > 0 and lados[1] > 0) and caixa:
        lados = [float(caixa.group(3)), float(caixa.group(4))]
    if lados[0] > 0 and lados[1] > 0:
        return int(round(lados[0])), int(round(lados[1]))
    return 0, 0     # desenho sem medida declarada: estica para onde for (conta como quadrado)


_LEITORES = {".png": _medidas_png, ".jpg": _medidas_jpeg, ".jpeg": _medidas_jpeg, ".webp": _medidas_webp,
             ".svg": _medidas_svg}


def medidas(caminho: Path):
    """(largura, altura) de um PNG, JPEG, WebP ou SVG, lendo só o começo do arquivo.

    None = não é uma imagem que a tela saiba mostrar (extensão errada, arquivo estragado ou trocado)."""
    leitor = _LEITORES.get(Path(caminho).suffix.lower())
    if leitor is None:
        return None
    try:
        with open(caminho, "rb") as f:
            cabeca = f.read(_LEITURA)
    except OSError:
        return None
    try:
        achado = leitor(cabeca)
    except (struct.error, IndexError, ValueError):
        return None
    if achado is None:
        return None
    largura, altura = int(achado[0]), int(achado[1])
    if largura < 0 or altura < 0 or (largura == 0) != (altura == 0):
        return None
    return largura, altura


def icone_padrao_do_godot(caminho: Path) -> bool:
    """É o icon.svg que o Godot 4 põe em todo projeto novo? (não é a cara de jogo nenhum)"""
    if Path(caminho).suffix.lower() != ".svg":
        return False
    try:
        with open(caminho, "rb") as f:
            return _ICONE_PADRAO_GODOT in f.read(8 * 1024).decode("utf-8", "replace")
    except OSError:
        return False


# ---------------------------------------------------------------------------------------------- a escolha
def _candidata(caminho: Path, raiz: Path, origem: str):
    """A ficha de um arquivo que pode ser a foto, ou None (não é imagem boa, ou está fora do jogo)."""
    try:
        real = caminho.resolve()
        real.relative_to(raiz.resolve())          # atalho apontando para fora do código baixado não vale
        if not real.is_file():
            return None
        tamanho = real.stat().st_size
    except (OSError, ValueError):
        return None
    if tamanho <= 0 or tamanho > LIMITE_ARQUIVO or real.suffix.lower() not in IMAGENS:
        return None
    lados = medidas(real)
    if lados is None or icone_padrao_do_godot(real):
        return None
    largura, altura = lados
    vetor = real.suffix.lower() == ".svg"
    if not vetor and min(largura, altura) < LADO_MINIMO:
        return None
    if largura and altura:
        proporcao = max(largura, altura) / min(largura, altura)
    else:
        proporcao = 1.0
    return {"arquivo": real, "tipo": IMAGENS[real.suffix.lower()], "largura": largura, "altura": altura,
            "quadrada": proporcao <= QUASE_QUADRADA, "origem": origem, "tamanho": tamanho}


def _com_estes_nomes(pasta: Path, nomes) -> list:
    """Os arquivos de imagem de `pasta` cujo nome (sem extensão) é um de `nomes`, na ordem de `nomes`."""
    try:
        arquivos = {p.name.lower(): p for p in pasta.iterdir() if p.suffix.lower() in IMAGENS}
    except OSError:
        return []
    return [arquivos[nome + ext] for nome in nomes for ext in ORDEM_IMAGEM if nome + ext in arquivos]


def _icone_do_projeto(projeto: Path):
    """O arquivo que o project.godot aponta como ícone do jogo (None se não aponta ou aponta para fora)."""
    try:
        texto = (projeto / "project.godot").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    achado = _ICONE_DO_PROJETO.search(texto)
    if not achado:
        return None
    partes = [p for p in achado.group(1).replace("\\", "/").split("/") if p not in ("", ".")]
    if not partes or ".." in partes:
        return None
    return projeto.joinpath(*partes)


def achar(projeto: Path, raiz: Path | None = None):
    """A foto do jogo cujo project.godot está em `projeto`. None = o jogo não traz imagem que sirva.

    `raiz` é até onde o arquivo pode estar (o código baixado deste jogo); sem ela, o próprio projeto.
    Devolve {"arquivo", "tipo", "largura", "altura", "quadrada", "origem", "tamanho"}."""
    projeto = Path(projeto)
    raiz = Path(raiz) if raiz is not None else projeto
    if not projeto.is_dir():
        return None
    pastas = [projeto / nome if nome else projeto for nome in PASTAS_DE_ARTE]

    for pasta in pastas:                                   # 1. a escolhida à mão
        for arquivo in _com_estes_nomes(pasta, NOMES_ESCOLHIDOS):
            ficha = _candidata(arquivo, raiz, "escolhida")
            if ficha:
                return ficha

    capas = []
    for pasta in pastas:
        for arquivo in _com_estes_nomes(pasta, NOMES_DE_CAPA):
            ficha = _candidata(arquivo, raiz, "capa")
            if ficha:
                capas.append(ficha)
    for ficha in capas:                                    # 2. capa que já cabe no cartão quadrado
        if ficha["quadrada"]:
            return ficha

    apontado = _icone_do_projeto(projeto)                  # 3. o rosto que o jogo escolheu
    icones = [apontado] if apontado is not None else []
    icones += [a for pasta in pastas for a in _com_estes_nomes(pasta, NOMES_DE_ICONE)]
    for arquivo in icones:
        ficha = _candidata(arquivo, raiz, "icone")
        if ficha:
            return ficha

    return capas[0] if capas else None                     # 4. capa larga: a tela mostra o meio


# ---------------------------------------------------------------------------------------------- o catálogo
class Capas:
    """A foto de cada jogo do catálogo, com memória (o código de um commit não muda)."""

    def __init__(self, pastas):
        self.pastas = pastas
        self._trava = threading.Lock()
        self._achadas = {}     # (pasta em obras/, pasta do projeto) -> ficha da foto, ou None

    def _obras(self) -> dict:
        """{nome do repositório: a pasta extraída mais nova dele} -- uma olhada só na pasta obras/."""
        novas = {}
        try:
            itens = list(self.pastas.obras.iterdir())
        except OSError:
            return {}
        for item in itens:
            achado = _OBRA.match(item.name)
            if not achado:
                continue
            try:
                quando = (item / MARCA_OK).stat().st_mtime
            except OSError:
                continue            # ainda baixando, ou extração pela metade
            repo = achado.group("repo")
            if repo not in novas or quando > novas[repo][0]:
                novas[repo] = (quando, item)
        return {repo: item for repo, (_, item) in novas.items()}

    def _da_obra(self, obra: Path, pasta: str):
        chave = (obra.name, pasta)
        if chave in self._achadas:
            return self._achadas[chave]
        projeto = obra / pasta if pasta else obra
        ficha = None
        try:
            projeto.resolve().relative_to(obra.resolve())      # "pasta" vem do site: não sai do código baixado
            ficha = achar(projeto, obra)
        except (OSError, ValueError):
            ficha = None
        if ficha:
            try:
                relativo = ficha["arquivo"].relative_to(obra.resolve()).as_posix()
            except ValueError:
                relativo = ficha["arquivo"].name
            marca = f"{obra.name}|{relativo}|{ficha['tamanho']}"
            ficha = dict(ficha, marca=hashlib.sha256(marca.encode("utf-8", "replace")).hexdigest()[:16])
        self._achadas[chave] = ficha
        return ficha

    def do_catalogo(self, jogos) -> dict:
        """{slug: ficha da foto} dos jogos que trazem foto no código já baixado.

        A ficha tem "marca": muda quando a foto muda (commit novo, outro arquivo), para a tela trocar."""
        saida = {}
        with self._trava:
            obras = self._obras()
            for jogo in jogos or []:
                slug = str(jogo.get("slug") or "")
                if not SLUG.fullmatch(slug):
                    continue
                for v in jogo.get("variantes") or []:
                    obra = obras.get(_nome_repo(v.get("repo") or ""))
                    if obra is None:
                        continue
                    ficha = self._da_obra(obra, (v.get("pasta") or "").strip("/"))
                    if ficha:
                        saida[slug] = ficha
                        break
            em_uso = {obra.name for obra in obras.values()}
            for chave in [c for c in self._achadas if c[0] not in em_uso]:
                del self._achadas[chave]        # commit antigo que já saiu do PC
        return saida

    def sem_foto(self, jogos) -> list:
        """Os títulos dos jogos que JÁ têm o código neste PC e mesmo assim ficaram sem foto.

        (Jogo cujo código ainda não baixou não entra: a foto dele ainda pode chegar.)"""
        achadas = self.do_catalogo(jogos)
        do_programa = capas_do_programa()
        with self._trava:
            obras = self._obras()
        faltam = []
        for jogo in jogos or []:
            slug = str(jogo.get("slug") or "")
            if slug in achadas or slug in do_programa:
                continue
            if any(_nome_repo(v.get("repo") or "") in obras for v in jogo.get("variantes") or []):
                faltam.append(str(jogo.get("titulo") or slug or "?"))
        return faltam

    def de(self, jogos, slug: str):
        """(arquivo, tipo) da foto de um jogo do catálogo, para o servidor entregar; None se não há."""
        if not SLUG.fullmatch(str(slug or "")):
            return None
        ficha = self.do_catalogo([j for j in (jogos or []) if j.get("slug") == slug]).get(slug)
        if not ficha:
            return None
        arquivo = ficha["arquivo"]
        try:
            arquivo.relative_to(self.pastas.obras.resolve())
            if not arquivo.is_file() or arquivo.stat().st_size > LIMITE_ARQUIVO:
                return None
        except (OSError, ValueError):
            return None
        return arquivo, ficha["tipo"]
