"""Baixa o código do jogo do GitHub (pelo link temporário que o site dá).

O site entrega o commit atual da branch e um link de download do zip
DESSE commit. Aqui fica um cache por commit: o zip (fontes/) e o código
extraído (obras/). Montar de novo o mesmo commit não baixa nada, e a pasta
extraída guarda o cache de importação do Godot (.import / .godot), o que
deixa a segunda montagem bem mais rápida.
"""
from __future__ import annotations

import re
from pathlib import Path

from .util import ErroGerador, apagar_pasta, baixar, extrair_zip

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

            def _prog(feito, total):
                if progresso:
                    progresso("Baixando o código", feito, total)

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
        except Exception:
            zip_local.unlink(missing_ok=True)  # zip estragado: baixa de novo na próxima
            raise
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
