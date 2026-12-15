"""Pecinhas usadas pelo resto: baixar, extrair zip, rodar programa, hash de arquivo."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

USER_AGENT = "GeradorLazerSport/1.0 (+https://www.lazersport.com.br)"


class Cancelado(Exception):
    """O usuário clicou em Cancelar."""


class ErroGerador(Exception):
    """Erro com mensagem já pronta para mostrar ao usuário."""


def eh_windows() -> bool:
    return os.name == "nt"


def _checar_cancelar(cancelar):
    if cancelar is not None and cancelar.is_set():
        raise Cancelado()


def baixar(url: str, destino: Path, progresso=None, cancelar=None, tentativas: int = 3, cabecalhos=None,
           limite: int = 0) -> Path:
    """Baixa `url` para `destino` (via .parte, para não deixar arquivo pela metade).

    `limite` (bytes): para de baixar se o arquivo passar disso (0 = sem teto).
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parte = destino.with_name(destino.name + ".parte")
    ultimo_erro = None
    for tentativa in range(1, tentativas + 1):
        _checar_cancelar(cancelar)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(cabecalhos or {})})
            with urllib.request.urlopen(req, timeout=60) as resp, open(parte, "wb") as saida:
                total = int(resp.headers.get("Content-Length") or 0)
                if limite and total > limite:
                    raise ErroGerador(f"O arquivo é grande demais ({tamanho_legivel(total)}).")
                feito = 0
                ultimo_aviso = 0.0
                while True:
                    _checar_cancelar(cancelar)
                    bloco = resp.read(1024 * 256)
                    if not bloco:
                        break
                    saida.write(bloco)
                    feito += len(bloco)
                    if limite and feito > limite:
                        raise ErroGerador("O arquivo é grande demais.")
                    agora = time.monotonic()
                    if progresso and (agora - ultimo_aviso > 0.3):
                        progresso(feito, total)
                        ultimo_aviso = agora
                if progresso:
                    progresso(feito, total)
            if total and parte.stat().st_size != total:
                raise IOError(f"download incompleto ({parte.stat().st_size} de {total} bytes)")
            os.replace(parte, destino)
            return destino
        except Cancelado:
            parte.unlink(missing_ok=True)
            raise
        except ErroGerador:  # passou do teto: tentar de novo não muda nada
            parte.unlink(missing_ok=True)
            raise
        except Exception as exc:  # rede caiu, servidor lento...
            ultimo_erro = exc
            parte.unlink(missing_ok=True)
            if tentativa < tentativas:
                time.sleep(2 * tentativa)
    raise ErroGerador(f"Não consegui baixar {url.split('?')[0]}: {ultimo_erro}")


def _destino_seguro(base: Path, nome: str) -> Path:
    alvo = (base / nome).resolve()
    if alvo != base and base not in alvo.parents:
        raise ErroGerador(f"Arquivo suspeito dentro do zip (fora da pasta): {nome}")
    return alvo


def extrair_zip(arquivo: Path, destino: Path, tirar_pasta_de_cima: bool = False, progresso=None, cancelar=None) -> Path:
    """Extrai o zip com proteção contra caminhos maliciosos ("../").

    `tirar_pasta_de_cima`: zips do GitHub vêm com uma pasta "dono-repo-sha/"
    em volta de tudo; com True o conteúdo dela vai direto para `destino`.
    """
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    base = destino.resolve()
    with zipfile.ZipFile(arquivo) as zf:
        nomes = [i for i in zf.infolist() if i.filename]
        prefixo = ""
        if tirar_pasta_de_cima:
            primeiros = {i.filename.split("/", 1)[0] for i in nomes}
            if len(primeiros) == 1:
                prefixo = primeiros.pop() + "/"
        total = len(nomes)
        for n, info in enumerate(nomes, 1):
            if n % 200 == 0:
                _checar_cancelar(cancelar)
                if progresso:
                    progresso(n, total)
            nome = info.filename
            if prefixo:
                if not nome.startswith(prefixo):
                    continue
                nome = nome[len(prefixo):]
            if not nome:
                continue
            alvo = _destino_seguro(base, nome)
            if info.is_dir() or nome.endswith("/"):
                alvo.mkdir(parents=True, exist_ok=True)
                continue
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as origem, open(alvo, "wb") as saida:
                shutil.copyfileobj(origem, saida, 1024 * 1024)
        if progresso:
            progresso(total, total)
    return destino


def apagar_pasta(pasta: Path):
    """Apaga uma pasta inteira (tira o 'somente leitura' que o git/Windows põe)."""
    pasta = Path(pasta)
    if not pasta.exists():
        return

    def _forcar(func, caminho, _info):
        try:
            os.chmod(caminho, 0o700)
            func(caminho)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(pasta, onexc=_forcar)
    else:  # pragma: no cover - Python antigo
        shutil.rmtree(pasta, onerror=_forcar)


def sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def rodar(cmd, cwd=None, env=None, saida=None, cancelar=None, timeout=None, entrada: str | None = None) -> int:
    """Roda um programa, mandando cada linha da saída para `saida(linha)`.

    Devolve o código de saída. Para no `timeout` (segundos) ou se `cancelar`
    for acionado (mata o processo e levanta Cancelado).
    """
    flags = 0
    if eh_windows():
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        env=env,
        stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )
    estourou = {"tempo": False}

    def _vigia():
        inicio = time.monotonic()
        while proc.poll() is None:
            if cancelar is not None and cancelar.is_set():
                proc.kill()
                return
            if timeout and time.monotonic() - inicio > timeout:
                estourou["tempo"] = True
                proc.kill()
                return
            time.sleep(0.3)

    vigia = threading.Thread(target=_vigia, daemon=True)
    vigia.start()
    if entrada is not None:
        try:
            proc.stdin.write(entrada.encode())
            proc.stdin.close()
        except OSError:
            pass
    for bruto in iter(proc.stdout.readline, b""):
        linha = bruto.decode("utf-8", errors="replace").rstrip()
        if saida and linha:
            saida(linha)
    proc.stdout.close()
    codigo = proc.wait()
    vigia.join(timeout=2)
    if cancelar is not None and cancelar.is_set():
        raise Cancelado()
    if estourou["tempo"]:
        raise ErroGerador(f"{Path(str(cmd[0])).name} passou do tempo limite ({int(timeout // 60)} min) e foi parado.")
    return codigo


def tamanho_legivel(n: int) -> str:
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return f"{n:.0f} {unidade}" if unidade == "B" else f"{n:.1f} {unidade}"
        n /= 1024
    return f"{n:.1f} GB"
