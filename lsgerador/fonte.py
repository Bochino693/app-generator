"""Baixa o código do jogo do GitHub (pelo link temporário que o site dá).

O site entrega o commit atual da branch e um link de download do zip
DESSE commit. Aqui fica um cache por commit: o zip (fontes/) e o código
extraído (obras/). Montar de novo o mesmo commit não baixa nada, e a pasta
extraída guarda o cache de importação do Godot (.import / .godot), o que
deixa a segunda montagem bem mais rápida.
"""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from pathlib import Path

from . import importar
from .util import Cancelado, ErroGerador, apagar_pasta, baixar, extrair_zip

MARCA_OK = ".lsgerador_extraido"
GUARDAR_POR_REPO = 2  # quantos commits antigos de cada repositório ficam no cache


def _nome_repo(repo: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", repo.lower()).strip("-")


def nome_da_obra(repo: str, sha: str) -> str:
    """O nome da pasta (em obras/) onde fica o código de um commit deste repositório."""
    return f"{_nome_repo(repo)}-{(sha or '').lower()[:12]}"


def obra_pronta(pastas, variante: dict, sha: str) -> bool:
    """O código DESTE commit já está neste PC, extraído e inteiro?

    É o que deixa a conferência barata: sabendo o commit atual de cada jogo,
    quem já está em dia não precisa baixar nem pedir link nenhum.
    """
    if not re.fullmatch(r"[0-9a-f]{40}", (sha or "").lower()):
        return False
    obra = pastas.obras / nome_da_obra(variante.get("repo") or "", sha)
    if not (obra / MARCA_OK).exists():
        return False
    pasta = (variante.get("pasta") or "").strip("/")
    return ((obra / pasta) if pasta else obra).joinpath("project.godot").exists()


def obras_do_repo(pastas, repo: str) -> set:
    """Os nomes das pastas (commits) deste repositório que já estão extraídas."""
    base = _nome_repo(repo or "")
    if not base:
        return set()
    exato = re.compile(rf"^{re.escape(base)}-[0-9a-f]{{12}}$")
    try:
        return {p.name for p in pastas.obras.iterdir() if exato.match(p.name) and (p / MARCA_OK).exists()}
    except OSError:
        return set()


class Cedeu(Exception):
    """O download em segundo plano parou para dar a vez ao GERAR (continua depois, sozinho)."""


class _Parar:
    """O "pare" de um download em segundo plano: alguém cancelou a conferência, OU o GERAR pediu a vez."""

    def __init__(self, cancelar):
        self.cancelar = cancelar
        self.ceder = threading.Event()

    def is_set(self) -> bool:
        return self.ceder.is_set() or bool(self.cancelar is not None and self.cancelar.is_set())


class FilaDoCodigo:
    """Quem pode mexer no código dos jogos agora: o GERAR ou a conferência em segundo plano.

    O GERAR tem PREFERÊNCIA e nunca espera por outro jogo. Até a versão 2.1.8 os dois disputavam uma
    trava só: quem clicava em GERAR com a conferência baixando (na primeira vez do PC são centenas de
    MB) ficava olhando "Baixando o código do jogo", sem avanço e sem o Cancelar funcionar, à espera
    do download de um jogo que não tinha nada a ver -- mesmo que o dele já estivesse no PC.

      * preferir(repo): começou uma tarefa. O download de outro jogo para na hora e nenhum outro começa.
        Se o que está baixando é o MESMO repositório, ele continua: é o que o GERAR vai usar.
      * liberar(): a tarefa acabou.
      * em_segundo_plano(repo): a conferência baixando um repositório (levanta Cedeu se não é a vez dela).
      * do_gerar(repo): o GERAR usando um repositório; só espera se for este mesmo, mostrando o avanço.
    """

    def __init__(self):
        self._mudou = threading.Condition()
        self._preferem = 0
        self._atual = ""            # o repositório que a conferência está baixando agora
        self._parar = None
        self._avanco = (0, 0)

    def ocupada(self) -> bool:
        with self._mudou:
            return self._preferem > 0

    def preferir(self, repo: str = ""):
        with self._mudou:
            self._preferem += 1
            if self._parar is not None and self._atual != (repo or "").lower():
                self._parar.ceder.set()

    def liberar(self):
        with self._mudou:
            self._preferem = max(0, self._preferem - 1)

    @contextmanager
    def em_segundo_plano(self, repo: str, cancelar=None):
        with self._mudou:
            if self._preferem:
                raise Cedeu()
            parar = self._parar = _Parar(cancelar)
            self._atual, self._avanco = (repo or "").lower(), (0, 0)
        try:
            yield parar
        except Cancelado:
            if parar.ceder.is_set():
                raise Cedeu() from None
            raise
        finally:
            with self._mudou:
                self._atual, self._parar = "", None
                self._mudou.notify_all()

    def avancou(self, _etapa, feito=0, total=0):
        """O avanço do download em segundo plano (para o GERAR mostrar, se for o jogo que ele espera)."""
        self._avanco = (feito, total)

    @contextmanager
    def do_gerar(self, repo: str, log=None, progresso=None, cancelar=None):
        avisou = False
        while True:
            with self._mudou:
                if self._atual != (repo or "").lower() or not self._atual:
                    break
                if not avisou and log:
                    log("O código deste jogo já estava sendo baixado: aproveitando o mesmo download.")
                avisou = True
                self._mudou.wait(0.3)
            if cancelar is not None and cancelar.is_set():
                raise Cancelado()
            if progresso:
                progresso("Baixando o código", *self._avanco)
        yield


def _limpar_antigos(pastas, base: str, manter: str, log):
    """Apaga zips e pastas extraídas de commits antigos do mesmo repositório."""
    # "bochino693-beta" não pode pegar "bochino693-beta7-...": confere o nome inteiro
    exato = re.compile(rf"^{re.escape(base)}-[0-9a-f]{{12}}(\.zip)?$")
    for raiz in (pastas.obras, pastas.fontes):
        itens = [p for p in raiz.iterdir() if exato.match(p.name)] if raiz.exists() else []
        itens.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        guardados = 0
        for item in itens:
            if manter in item.name:
                continue
            guardados += 1
            if guardados >= GUARDAR_POR_REPO:
                log(f"Limpando cache antigo: {item.name}")
                if item.is_dir():
                    apagar_pasta(item)
                else:
                    item.unlink(missing_ok=True)


def descartar_obra(projeto) -> bool:
    """Marca o código extraído onde está `projeto` para ser extraído DE NOVO na próxima montagem.

    Serve para quando a montagem não conseguiu devolver algum arquivo ao que era (o serial ou a chave
    poderiam ter ficado na cópia de trabalho): sem a marca, a pasta é apagada e refeita a partir do zip."""
    pasta = Path(projeto)
    for candidata in (pasta, *pasta.parents[:6]):
        marca = candidata / MARCA_OK
        if marca.exists():
            try:
                marca.unlink()
                return True
            except OSError:
                return False
    return False


def _tamanho_da_ultima_vez(pastas, base: str) -> int:
    """Quanto pesou o último zip deste repositório neste PC (o GitHub não diz o tamanho ao mandar)."""
    exato = re.compile(rf"^{re.escape(base)}-[0-9a-f]{{12}}\.zip$")
    try:
        zips = [p for p in pastas.fontes.iterdir() if exato.match(p.name)]
        return max(zips, key=lambda p: p.stat().st_mtime).stat().st_size if zips else 0
    except OSError:
        return 0


def preparar_fonte(site, variante: dict, pastas, log, progresso=None, cancelar=None):
    """Garante o código do jogo extraído. Devolve (pasta_do_projeto_godot, commit)."""
    log(f"Pedindo ao site o link do código ({variante['repo']}, branch {variante['ref']})...")
    fonte = site.fonte(variante["id"])
    sha = (fonte.get("sha") or "").lower()
    url = fonte.get("url") or ""
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or not url.startswith(("https://", "file:")):
        raise ErroGerador("O site devolveu um link de código inválido.")
    curto = sha[:12]
    base = _nome_repo(variante["repo"])
    zip_local = pastas.fontes / f"{base}-{curto}.zip"
    obra = pastas.obras / f"{base}-{curto}"

    if not (obra / MARCA_OK).exists():
        if not zip_local.exists():
            log(f"Baixando o código do jogo (commit {sha[:7]})...")

            estimado = _tamanho_da_ultima_vez(pastas, base)

            def _prog(feito, total):
                if progresso:       # sem o tamanho, vale o da última vez (até onde ele serve)
                    progresso("Baixando o código", feito, total or (estimado if feito < estimado else 0))

            baixar(url, zip_local, progresso=_prog, cancelar=cancelar)
        else:
            log(f"Código do commit {sha[:7]} já estava baixado.")
        if obra.exists():
            apagar_pasta(obra)  # extração anterior pela metade
        log("Extraindo o código...")

        def _prog_ext(feito, total):
            if progresso:
                progresso("Extraindo", feito, total)

        try:
            extrair_zip(zip_local, obra, tirar_pasta_de_cima=True, progresso=_prog_ext, cancelar=cancelar)
        except Cancelado:
            raise                              # o zip está bom: na próxima não baixa de novo
        except Exception:
            zip_local.unlink(missing_ok=True)  # zip estragado: baixa de novo na próxima
            raise
        try:
            importar.anotar(obra)
            antigas = sorted((p for p in pastas.obras.iterdir() if p != obra and (p / MARCA_OK).exists()
                              and re.fullmatch(rf"{re.escape(base)}-[0-9a-f]{{12}}", p.name)),
                             key=lambda p: p.stat().st_mtime, reverse=True)
            copiados = importar.aproveitar(obra, antigas)
            if copiados:
                log(f"{copiados} imagens e sons não mudaram desde a versão anterior: já estão prontos.")
        except OSError as exc:                 # é só economia de tempo: sem ela o Godot converte tudo
            log(f"Não consegui aproveitar as imagens da versão anterior ({exc.__class__.__name__}).")
        (obra / MARCA_OK).write_text(sha, encoding="utf-8")
    else:
        log(f"Usando o código já extraído do commit {sha[:7]}.")

    try:
        _limpar_antigos(pastas, base, curto, log)
    except OSError:
        pass  # cache velho preso (arquivo aberto): tenta de novo na próxima

    pasta = (variante.get("pasta") or fonte.get("pasta") or "").strip("/")
    projeto = (obra / pasta) if pasta else obra
    if not (projeto / "project.godot").exists():
        raise ErroGerador(f"Não achei o project.godot em “{pasta or 'raiz'}” do repositório {variante['repo']}.")
    return projeto, sha
