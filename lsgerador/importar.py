"""Os recursos do jogo (imagens, sons, modelos) já estão importados pelo Godot?

O Godot não usa o .png nem o .wav do projeto: antes ele CONVERTE cada um e guarda o resultado na
pasta `.import` (Godot 3) ou `.godot/imported` (Godot 4). É a parte mais demorada da primeira
montagem de um jogo -- uma imagem de 4096x4096 comprimida para a TV Box leva minutos num PC comum.

Até a versão 2.1.8 o Gerador só olhava se a pasta EXISTIA, e isso tinha dois defeitos:

  * a tela dizia "Importando os recursos" e mais nada, por muitos minutos: parecia travado;
  * quem cansava de esperar e cancelava deixava a pasta pela metade. Na tentativa seguinte ela
    "existia", o passo era pulado, e o Godot tinha que se virar com o que faltava.

Aqui a resposta vem dos próprios arquivos: cada recurso tem ao lado um `.import` que diz quais
arquivos convertidos ele gera (`dest_files`). Se todos existem, está pronto; se não, sabe-se
quantos faltam -- é daí que sai o avanço que a tela mostra.

O EXE do Windows não usa as imagens no formato da TV Box (ETC), e é esse formato que demora: com os
dois, o Strike Kids passa de dez minutos num PC de 4 núcleos; só com o do Windows (S3TC), meio minuto.
Por isso a montagem do EXE pede ao Godot só o formato do Windows (`so_para_windows`).

Nem no APK precisa demorar tanto: acima de 0,85 de qualidade o Godot 3 testa muito mais combinações
por pedacinho da imagem. Medido num atlas do Strike Kids: 8 vezes o tempo para ganhar 0,14 dB, que
ninguém enxerga. O Gerador usa no máximo 0,8 (`limitar_qualidade`), só na cópia deste PC.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

#: O que o Godot converte. Um arquivo destes SEM o `.import` do lado ainda vai ser convertido.
CONVERTE = {
    ".png", ".jpg", ".jpeg", ".webp", ".svg", ".svgz", ".bmp", ".tga", ".hdr", ".exr",
    ".wav", ".ogg", ".mp3", ".glb", ".gltf", ".dae", ".fbx", ".obj", ".blend",
}
_DESTINOS = re.compile(r"^dest_files\s*=\s*\[(.*?)\]", re.MULTILINE | re.DOTALL)
_TEXTO = re.compile(r'"((?:[^"\\]|\\.)*)"')
_IMPORTADOR = re.compile(r'^importer\s*=\s*"([^"]*)"', re.MULTILINE)
_INVALIDO = re.compile(r"^valid\s*=\s*false", re.MULTILINE)
_NO_VIDEO = re.compile(r"^compress/mode\s*=\s*2\b", re.MULTILINE)
_FORMATOS = re.compile(r'"imported_formats"\s*:\s*\[(.*?)\]', re.DOTALL)
_EH_DE_VIDEO = re.compile(r'"vram_texture"\s*:\s*true')
#: Os formatos de imagem do Godot 3 e se vêm ligados quando o projeto não diz nada.
FORMATOS_GODOT3 = {"s3tc": True, "etc": False, "etc2": True, "pvrtc": False}
_LIGA_FORMATO = "vram_compression/import_{}"
#: A maior qualidade de compressão usada (acima disso o Godot 3 demora ~8x mais, sem diferença visível).
QUALIDADE_MAXIMA = 0.8
_QUALIDADE = re.compile(r"^(compress/lossy_quality\s*=\s*)([0-9.]+)", re.MULTILINE)
#: Pastas que não têm recurso do jogo (a do próprio Godot, a do git, a do Gerador).
_FORA = {".import", ".godot", ".git", ".github"}


class Recurso:
    """Um arquivo que o Godot converte."""

    def __init__(self, arquivo: Path, destinos: list | None, peso: int, falhou: bool = False,
                 formatos: set | None = None):
        self.arquivo = arquivo
        self.formatos = formatos        # imagem comprimida para o vídeo: os formatos já feitos (None = não é)
        self.destinos = destinos        # os convertidos (None = ainda não se sabe: falta o .import)
        self.peso = peso                # quanto trabalho dá, mais ou menos (para a barra andar por igual)
        self.falhou = falhou            # o Godot tentou e não conseguiu (arquivo com defeito)

    def pronto(self, precisa=()) -> bool:
        """Já convertido? `precisa`: os formatos de imagem ligados no projeto (se falta um, o Godot refaz)."""
        if self.falhou:
            return True
        if self.destinos is None or not all(d.exists() for d in self.destinos):
            return False
        return self.formatos is None or set(precisa) <= self.formatos


def _tamanho_da_imagem(arquivo: Path) -> int:
    """Quantos pontos tem um PNG (0 = não é PNG, ou não deu para ler)."""
    try:
        with open(arquivo, "rb") as f:
            inicio = f.read(24)
    except OSError:
        return 0
    if len(inicio) < 24 or inicio[:8] != b"\x89PNG\r\n\x1a\n":
        return 0
    return int.from_bytes(inicio[16:20], "big") * int.from_bytes(inicio[20:24], "big")


def _peso(arquivo: Path, texto: str) -> int:
    """O trabalho de converter: a imagem comprimida para o vídeo custa muito mais do que o resto."""
    if _NO_VIDEO.search(texto):
        return 20 + _tamanho_da_imagem(arquivo) // 20_000
    return 1


def recursos(projeto: Path) -> list:
    """Todos os recursos do projeto que o Godot converte."""
    projeto = Path(projeto)
    achados = []
    for pasta, subpastas, nomes in os.walk(projeto):
        if ".gdignore" in nomes:        # o Godot não entra nesta pasta
            subpastas[:] = []
            continue
        subpastas[:] = [s for s in subpastas if s not in _FORA]
        tem = set(nomes)
        for nome in nomes:
            arquivo = Path(pasta) / nome
            if nome.endswith(".import"):
                original = nome[:-len(".import")]
                if original not in tem:
                    continue            # sobrou de um recurso apagado: o Godot ignora
                try:
                    texto = arquivo.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    texto = ""
                importador = _IMPORTADOR.search(texto)
                if importador and importador.group(1) in ("keep", "skip"):
                    continue            # "manter o arquivo como está": não há conversão
                lista = _DESTINOS.search(texto)
                destinos = [projeto / d.replace("res://", "", 1) for d in _TEXTO.findall(lista.group(1))] \
                    if lista else None
                feitos = _FORMATOS.search(texto)
                formatos = set(_TEXTO.findall(feitos.group(1))) if feitos and _EH_DE_VIDEO.search(texto) else None
                achados.append(Recurso(arquivo.with_name(original), destinos,
                                       _peso(arquivo.with_name(original), texto), bool(_INVALIDO.search(texto)),
                                       formatos))
            elif Path(nome).suffix.lower() in CONVERTE and nome + ".import" not in tem:
                achados.append(Recurso(arquivo, None, 1))
    return achados


def limitar_qualidade(projeto: Path) -> int:
    """Baixa para 0,8 a qualidade das imagens comprimidas para o vídeo que pedem mais (Godot 3).

    Mexe só na cópia deste PC, e uma vez: o que o Godot já converteu continua valendo, porque o
    `.import` fica como estava na hora da conversão. Devolve quantas imagens mudaram."""
    mudou = 0
    for r in recursos(projeto):
        if r.pronto():
            continue
        arquivo = r.arquivo.with_name(r.arquivo.name + ".import")
        try:
            texto = arquivo.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        achou = _QUALIDADE.search(texto)
        if not achou or not _NO_VIDEO.search(texto) or float(achou.group(2)) <= QUALIDADE_MAXIMA:
            continue
        arquivo.write_bytes(_QUALIDADE.sub(rf"\g<1>{QUALIDADE_MAXIMA}", texto, count=1).encode("utf-8"))
        mudou += 1
    return mudou


def formatos_ligados(projeto: Path, motor: str) -> set:
    """Os formatos de imagem que o project.godot manda fazer (só no Godot 3; no 4 devolve vazio)."""
    if not motor.startswith("3."):
        return set()
    try:
        texto = (Path(projeto) / "project.godot").read_text(encoding="utf-8", errors="replace")
    except OSError:
        texto = ""
    ligados = set()
    for formato, padrao in FORMATOS_GODOT3.items():
        achou = re.search(rf"^{re.escape(_LIGA_FORMATO.format(formato))}\s*=\s*(\w+)", _secao(texto), re.MULTILINE)
        if (achou.group(1) == "true") if achou else padrao:
            ligados.add(formato)
    return ligados


def _secao(texto: str, nome: str = "rendering") -> str:
    """O miolo de uma seção do project.godot."""
    achou = re.search(rf"^\[{nome}\]\s*$(.*?)(?=^\[|\Z)", texto, re.MULTILINE | re.DOTALL)
    return achou.group(1) if achou else ""


def so_para_windows(projeto: Path) -> str | None:
    """O project.godot que pede as imagens SÓ no formato do Windows (Godot 3), ou None se não é preciso mexer.

    O formato da TV Box continua ligado quando ele já está feito: desligar não economiza nada e faria
    o Godot refazer tudo na próxima montagem do APK."""
    projeto = Path(projeto)
    ligados = formatos_ligados(projeto, "3.")
    feitos = [r.formatos for r in recursos(projeto) if r.formatos is not None and r.pronto()]
    faltam = [r for r in recursos(projeto) if r.formatos is not None and not r.pronto()]
    prontos = set.intersection(*feitos) if feitos and not faltam else set()
    quer = {"s3tc"} | (ligados & prontos)
    if quer == ligados:
        return None
    texto = (projeto / "project.godot").read_bytes().decode("utf-8")    # (read_text trocaria os \r\n)
    fim = "\r\n" if "\r\n" in texto else "\n"
    linhas = [f"{_LIGA_FORMATO.format(f)}={'true' if f in quer else 'false'}" for f in FORMATOS_GODOT3]
    texto = re.sub(r"^vram_compression/import_(?:s3tc|etc2?|pvrtc)\s*=.*(?:\r?\n|\Z)", "", texto, flags=re.MULTILINE)
    cabeca = re.search(r"^\[rendering\][ \t]*(?:\r?\n|\Z)", texto, re.MULTILINE)
    if cabeca:
        inicio = texto[:cabeca.end()].rstrip("\r\n") + fim
        return inicio + "".join(linha + fim for linha in linhas) + texto[cabeca.end():]
    return texto.rstrip() + fim + fim + "[rendering]" + fim + fim + fim.join(linhas) + fim


def pendentes(projeto: Path, precisa=()) -> list:
    """Os recursos que ainda não foram convertidos (vazio = está tudo pronto)."""
    return [r for r in recursos(projeto) if not r.pronto(precisa)]


class Acompanhar:
    """Mede, enquanto o Godot trabalha, quanto já foi convertido (para a barra andar de verdade)."""

    def __init__(self, projeto: Path, precisa=()):
        self.projeto = Path(projeto)
        self.precisa = set(precisa)
        self.feitos = None
        self.atualizar()

    def atualizar(self) -> bool:
        """Olha a pasta de novo. True se algo ficou pronto desde a última olhada."""
        antes = self.feitos
        todos = recursos(self.projeto)
        faltam = [r for r in todos if not r.pronto(self.precisa)]
        self.total, self.feitos = len(todos), len(todos) - len(faltam)
        self.peso_total = sum(r.peso for r in todos)
        self.peso_feito = self.peso_total - sum(r.peso for r in faltam)
        # o que falta de mais pesado: é nele que o Godot está gastando o tempo
        self.maior = max(faltam, key=lambda r: r.peso).arquivo.name if faltam else ""
        return antes is not None and self.feitos > antes

    @property
    def terminou(self) -> bool:
        return self.feitos >= self.total


def fora_do_arquivo(projeto: Path, nomes) -> list:
    """Os recursos do jogo que o APK/EXE promete e não leva: o `.import` foi, o convertido não.

    `nomes`: os caminhos dentro do pacote, sem o "res://" nem o "assets/". Um jogo assim abre com
    imagem ou som faltando -- e antes disso saía daqui como "pronto"."""
    projeto = Path(projeto)
    nomes = set(nomes)
    faltam = []
    for r in recursos(projeto):
        relativo = r.arquivo.relative_to(projeto).as_posix()
        if r.falhou or not r.destinos or relativo + ".import" not in nomes:
            continue
        if not any(d.relative_to(projeto).as_posix() in nomes for d in r.destinos):
            faltam.append(relativo)
    return faltam


# ------------------------------------------------------------------ aproveitar o que não mudou
# Cada commit do jogo é uma pasta nova. Sem isto, trocar uma linha de um script fazia o PC converter de
# novo TODAS as imagens e sons. A "digital" de cada recurso (o arquivo + o .import, como vieram do GitHub)
# é anotada na extração: no commit seguinte, o que tem a mesma digital é copiado já convertido.

_BASE_DO_CONVERTIDO = re.compile(r"^(.*-[0-9a-f]{32})\.")


def _digital(recurso: Recurso) -> str:
    h = hashlib.sha1()
    for arquivo in (recurso.arquivo, recurso.arquivo.with_name(recurso.arquivo.name + ".import")):
        try:
            h.update(hashlib.sha1(arquivo.read_bytes()).digest())
        except OSError:
            h.update(b"-")
    return h.hexdigest()


def _projetos(obra: Path) -> list:
    """As pastas com project.godot dentro do código extraído (um repositório pode ter mais de um jogo)."""
    achados = []
    for pasta, subpastas, nomes in os.walk(obra):
        subpastas[:] = [s for s in subpastas if s not in _FORA]
        if "project.godot" in nomes:
            achados.append(Path(pasta))
            subpastas[:] = []
    return achados


def _anotacao(obra: Path) -> Path:
    # fora da pasta do jogo: nada disto pode ir parar dentro do APK
    return obra.parent / ".recursos" / (obra.name + ".json")


def anotar(obra: Path) -> None:
    """Guarda a digital de cada recurso, como veio do GitHub (chamado logo depois de extrair)."""
    obra = Path(obra)
    digitais = {}
    for projeto in _projetos(obra):
        for r in recursos(projeto):
            digitais[r.arquivo.relative_to(obra).as_posix()] = _digital(r)
    destino = _anotacao(obra)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(digitais), encoding="utf-8")
    for velha in destino.parent.glob("*.json"):     # a pasta do jogo já foi apagada: a anotação vai junto
        if velha != destino and not (obra.parent / velha.stem).exists():
            velha.unlink(missing_ok=True)


def _ler_anotacao(obra: Path) -> dict:
    try:
        lido = json.loads(_anotacao(obra).read_text(encoding="utf-8"))
        return lido if isinstance(lido, dict) else {}
    except (OSError, ValueError):
        return {}


def aproveitar(nova: Path, antigas) -> int:
    """Copia para a pasta nova o que já foi convertido nas de commits anteriores e não mudou.

    Chame depois de anotar(nova). Devolve quantos recursos já ficaram prontos."""
    nova = Path(nova)
    digitais = _ler_anotacao(nova)
    projetos = _projetos(nova)
    copiados = 0
    for antiga in antigas:
        antiga = Path(antiga)
        de_antes = _ler_anotacao(antiga)
        if not de_antes:
            continue
        for projeto in projetos:
            velho = antiga / projeto.relative_to(nova)
            if not (velho / "project.godot").exists():
                continue
            prontos = {r.arquivo.relative_to(antiga).as_posix(): r for r in recursos(velho)
                       if r.destinos and not r.falhou and r.pronto()}
            for r in recursos(projeto):
                caminho = r.arquivo.relative_to(nova).as_posix()
                igual = prontos.get(caminho)
                if igual is None or r.pronto() or not digitais.get(caminho) \
                        or digitais[caminho] != de_antes.get(caminho):
                    continue
                if _copiar_convertido(igual, velho, projeto, r):
                    copiados += 1
    return copiados


def _copiar_convertido(igual: Recurso, velho: Path, projeto: Path, r: Recurso) -> bool:
    base = _BASE_DO_CONVERTIDO.match(igual.destinos[0].name)
    if not base:
        return False
    conferencia = igual.destinos[0].with_name(base.group(1) + ".md5")   # sem ela o Godot converte de novo
    if not conferencia.exists():
        return False
    try:
        for arquivo in (*igual.destinos, conferencia):
            destino = projeto / arquivo.relative_to(velho)
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(arquivo, destino)
        # por último o .import: é ele que diz ao Godot (e a nós) que os convertidos valem
        shutil.copyfile(igual.arquivo.with_name(igual.arquivo.name + ".import"),
                        r.arquivo.with_name(r.arquivo.name + ".import"))
    except (OSError, ValueError):
        return False
    return True
