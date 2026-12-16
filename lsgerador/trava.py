"""A trava de licença PADRÃO: é ela que vai em TODO jogo montado pelo Gerador.

Os jogos antigos carregam uma cópia da trava dentro do repositório (autoload
"Licenca" + licenca_local.gd), posta à mão em cada um; jogo novo chega só com
o código. Nos dois casos a trava que vai para a máquina é a daqui -- o MESMO
arquivo em todos, mudando só o nome do jogo. A cópia do repositório não é
usada: se ela fosse, bastaria alguém escrever um atalho nela (já aconteceu:
uma marca de exportação que abria o jogo sem serial) para sair um arquivo sem
proteção. Então, na hora de montar, o Gerador:

  1. grava autoload/Licenca.gd (modelo de lsgerador/modelos/, Godot 3 ou 4);
  2. registra o autoload "Licenca" no project.godot, em PRIMEIRO lugar (ele
     congela o jogo antes de qualquer outro script rodar);
  3. deixa o resto (licenca_local.gd, com o hash do serial) com o montar.py.

Tudo isso é feito na CÓPIA de trabalho e desfeito no fim (TravaPosta.desfazer),
como o serial e a chave: o código baixado volta a ser o do GitHub.

A montagem SEM TRAVA (opção avançada do Gerador, desligada por padrão e pedida
de propósito a cada vez) faz o contrário, com `tirar`: sai do projeto a trava
que o jogo trouxer e nenhuma entra no lugar. O modelo da trava continua sem
atalho nenhum -- "sem trava" é não pôr a trava, nunca uma trava que se desliga.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from .util import ErroGerador

AUTOLOAD = "Licenca"
CAMINHO = "autoload/Licenca.gd"
LINHA_AUTOLOAD = f'{AUTOLOAD}="*res://{CAMINHO}"'
MARCA_NOME = "__JOGO__"

_SECAO = re.compile(r"^\[([^\]]+)\]\s*$")
_LINHA_NOSSA = re.compile(r'(?m)^Licenca\s*=\s*"\*res://autoload/Licenca\.gd"')
_QUALQUER_LICENCA = re.compile(r"(?m)^Licenca\s*=")


def pasta_modelos() -> Path:
    """Onde estão os modelos: ao lado deste arquivo, ou dentro do .exe (PyInstaller)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "lsgerador" / "modelos"
    return Path(__file__).resolve().parent / "modelos"


def situacao(projeto: Path) -> str:
    """Como o jogo está de trava: "propria" (traz a dele), "nenhuma" ou "incompleta".

    "incompleta" é jogo que tem um pedaço da trava e não o resto (o autoload sem
    o arquivo, o arquivo sem o autoload...). Aí o Gerador NÃO adivinha: para e
    avisa, em vez de escrever por cima de algo que alguém fez à mão.
    """
    projeto = Path(projeto)
    try:
        texto = (projeto / "project.godot").read_text(encoding="utf-8", errors="replace")
    except OSError:
        texto = ""
    registrada = bool(_LINHA_NOSSA.search(texto))
    outra = bool(_QUALQUER_LICENCA.search(texto)) and not registrada
    script = (projeto / CAMINHO).exists()
    embutido = (projeto / "licenca_local.gd").exists()
    if registrada and script and embutido:
        return "propria"
    if not registrada and not outra and not script:
        return "nenhuma"
    return "incompleta"


def texto_da_trava(motor: str, titulo: str) -> str:
    """O autoload/Licenca.gd pronto para este jogo (modelo do Godot 3 ou do 4)."""
    nome = "Licenca_godot3.gd" if motor.startswith("3.") else "Licenca_godot4.gd"
    try:
        modelo = (pasta_modelos() / nome).read_text(encoding="utf-8")
    except OSError as exc:
        raise ErroGerador(f"O Gerador está sem o modelo da trava de licença ({nome}). "
                          "Baixe o programa de novo.") from exc
    if MARCA_NOME not in modelo:
        raise ErroGerador(f"O modelo da trava de licença ({nome}) está estragado. Baixe o programa de novo.")
    # o nome vai dentro de um texto do GDScript: sem aspas, barras nem quebra de linha
    limpo = " ".join(re.sub(r'[\\"\r\n\t]+', " ", titulo or "").split()) or "Jogo"
    return modelo.replace(MARCA_NOME, limpo[:80])


def com_autoload(texto: str) -> str:
    """O project.godot com o autoload "Licenca" em PRIMEIRO lugar na seção [autoload]."""
    if _LINHA_NOSSA.search(texto):
        return texto
    nl = "\r\n" if "\r\n" in texto else "\n"
    linhas = texto.replace("\r\n", "\n").split("\n")
    for i, linha in enumerate(linhas):
        m = _SECAO.match(linha)
        if m and m.group(1).strip() == "autoload":
            # logo abaixo do título da seção (pula uma linha em branco, se houver)
            pos = i + 1
            if pos < len(linhas) and not linhas[pos].strip():
                pos += 1
            linhas[pos:pos] = [LINHA_AUTOLOAD]
            return nl.join(linhas)
    while linhas and not linhas[-1].strip():
        linhas.pop()
    linhas += ["", "[autoload]", "", LINHA_AUTOLOAD, ""]
    return nl.join(linhas)


def sem_autoload(texto: str) -> str:
    """O project.godot SEM o autoload "Licenca" (aponte ele para onde apontar)."""
    if not _QUALQUER_LICENCA.search(texto):
        return texto
    nl = "\r\n" if "\r\n" in texto else "\n"
    linhas = texto.replace("\r\n", "\n").split("\n")
    saida, secao = [], ""
    for linha in linhas:
        m = _SECAO.match(linha)
        if m:
            secao = m.group(1).strip()
        elif secao == "autoload" and _QUALQUER_LICENCA.match(linha):
            continue
        saida.append(linha)
    return nl.join(saida)


class TravaPosta:
    """O que foi mexido para pôr (ou tirar) a trava -- e como voltar ao que era."""

    def __init__(self, projeto: Path):
        self.projeto = Path(projeto)
        self._originais = {}    # caminho -> bytes de antes (None = não existia)
        self._pastas_novas = []

    def _guardar(self, caminho: Path):
        if caminho not in self._originais:
            self._originais[caminho] = caminho.read_bytes() if caminho.exists() else None

    def escrever(self, caminho: Path, conteudo: bytes):
        self._guardar(caminho)
        pasta = caminho.parent
        if not pasta.exists():
            pasta.mkdir(parents=True)
            self._pastas_novas.append(pasta)
        caminho.write_bytes(conteudo)

    def apagar(self, caminho: Path):
        """Tira um arquivo do projeto (ele volta no desfazer). O ".uid" do Godot 4 vai junto."""
        for alvo in (caminho, caminho.with_name(caminho.name + ".uid")):
            if alvo.is_file():
                self._guardar(alvo)
                alvo.unlink()

    def desfazer(self):
        for caminho, original in self._originais.items():
            try:
                if original is None:
                    caminho.unlink(missing_ok=True)
                    # o Godot 4 cria um ".uid" ao lado de cada script novo
                    caminho.with_name(caminho.name + ".uid").unlink(missing_ok=True)
                else:
                    caminho.parent.mkdir(parents=True, exist_ok=True)
                    caminho.write_bytes(original)
            except OSError:
                pass
        for pasta in reversed(self._pastas_novas):
            try:
                pasta.rmdir()  # só sai se ficou vazia
            except OSError:
                pass
        self._originais.clear()
        self._pastas_novas.clear()


def por(projeto: Path, motor: str, titulo: str) -> TravaPosta:
    """Coloca a trava padrão no projeto (por cima da que o jogo trouxer).

    Devolve o que desfaz (chame .desfazer() no fim): o código volta a ser o do GitHub."""
    projeto = Path(projeto)
    arq_projeto = projeto / "project.godot"
    posta = TravaPosta(projeto)
    try:
        bruto = arq_projeto.read_bytes()
        texto = bruto.decode("utf-8")
        posta.escrever(projeto / CAMINHO, texto_da_trava(motor, titulo).encode("utf-8"))
        posta.escrever(arq_projeto, com_autoload(texto).encode("utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        posta.desfazer()
        raise ErroGerador(f"Não consegui colocar a trava de licença no jogo: {exc}") from exc
    except Exception:
        posta.desfazer()
        raise
    return posta


def tirar(projeto: Path) -> TravaPosta:
    """Deixa o projeto SEM trava de licença nesta montagem (a que o jogo trouxer sai).

    Sai o registro do autoload "Licenca", o autoload/Licenca.gd e o licenca_local.gd.
    Devolve o que desfaz (chame .desfazer() no fim): o código volta a ser o do GitHub."""
    projeto = Path(projeto)
    arq_projeto = projeto / "project.godot"
    posta = TravaPosta(projeto)
    try:
        texto = arq_projeto.read_bytes().decode("utf-8")
        novo = sem_autoload(texto)
        if novo != texto:
            posta.escrever(arq_projeto, novo.encode("utf-8"))
        posta.apagar(projeto / CAMINHO)
        posta.apagar(projeto / "licenca_local.gd")
    except (OSError, UnicodeDecodeError) as exc:
        posta.desfazer()
        raise ErroGerador(f"Não consegui tirar a trava de licença do jogo: {exc}") from exc
    except Exception:
        posta.desfazer()
        raise
    return posta
