"""Pecinhas usadas pelo resto: baixar, extrair zip, rodar programa, hash de arquivo."""
from __future__ import annotations

import hashlib
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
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
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()  # a resposta de erro segura a conexão: o código (exc.code) continua valendo
                if exc.code in (401, 403, 404, 410):
                    break  # o servidor respondeu que não tem (ou não entrega): insistir não muda nada
            if tentativa < tentativas:
                time.sleep(2 * tentativa)
    # a causa vai junto: quem chama consegue distinguir "o arquivo não existe" de "a internet caiu"
    raise ErroGerador(f"Não consegui baixar {url.split('?')[0]}: {ultimo_erro}") from ultimo_erro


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


#: Depois que o programa termina, quanto tempo (s) ainda se espera a saída dele secar. Um programa que
#: deixa um filho rodando (o servidor do adb que o Godot liga, um ajudante do Gradle) deixa também a
#: saída aberta nas mãos dele: sem este limite o Gerador ficava esperando, para sempre, um programa
#: que já tinha acabado -- e o tempo-limite nem valia, porque o programa principal não existia mais.
SOBRA_DA_SAIDA = 3.0
_QUEBRA = re.compile(rb"[\r\n]")
_LINHA_MAXIMA = 1024 * 1024


def _matar_arvore(proc):
    """Mata o programa E os filhos dele.

    O sdkmanager e o Gradle são um ".bat": quem trabalha é o java que ele abre. Matar só o .bat
    deixava o java rodando (e segurando a saída): o Cancelar e o tempo-limite não paravam nada.
    """
    if eh_windows():
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)  # o programa foi aberto num grupo só dele
        except (OSError, AttributeError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


def rodar(cmd, cwd=None, env=None, saida=None, cancelar=None, timeout=None, entrada: str | None = None) -> int:
    """Roda um programa, mandando cada linha da saída para `saida(linha)`.

    Devolve o código de saída. Para no `timeout` (segundos) ou se `cancelar`
    for acionado (mata o programa com os filhos dele e levanta Cancelado).

    A saída é lida por fora (numa linha de execução só dela): quem chama nunca
    fica preso esperando texto. Barra de progresso que se redesenha na mesma
    linha (com "\r", como a do sdkmanager) chega pedaço por pedaço.
    """
    flags = 0
    extras = {}
    if eh_windows():
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        extras["start_new_session"] = True  # um grupo só dele: dá para matar o programa com os filhos
    proc = subprocess.Popen(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        env=env,
        stdin=subprocess.PIPE if entrada is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=flags,
        **extras,
    )
    pedacos = queue.Queue()

    def _ler():
        try:
            while True:
                pedaco = proc.stdout.read1(65536)
                if not pedaco:
                    break
                pedacos.put(pedaco)
        except (OSError, ValueError):
            pass
        finally:
            pedacos.put(None)  # a saída acabou
            try:
                proc.stdout.close()
            except OSError:
                pass

    threading.Thread(target=_ler, daemon=True, name="ls-saida").start()
    if entrada is not None:
        try:
            proc.stdin.write(entrada.encode())
            proc.stdin.close()
        except OSError:
            pass

    inicio = time.monotonic()
    estado = {"resto": b"", "motivo": ""}  # motivo: "" | "cancelado" | "tempo"

    def _entregar(dados: bytes, fim: bool = False):
        *linhas, resto = _QUEBRA.split(estado["resto"] + dados)
        if fim or len(resto) > _LINHA_MAXIMA:
            linhas.append(resto)
            resto = b""
        estado["resto"] = resto
        for bruto in linhas:
            linha = bruto.decode("utf-8", errors="replace").rstrip()
            if saida and linha:
                saida(linha)

    def _vigiar():
        """Cancelaram? Passou do tempo? Mata tudo (uma vez só)."""
        if estado["motivo"] or proc.poll() is not None:  # já terminou sozinho: não há o que parar
            return
        if cancelar is not None and cancelar.is_set():
            estado["motivo"] = "cancelado"
        elif timeout and time.monotonic() - inicio > timeout:
            estado["motivo"] = "tempo"
        if estado["motivo"]:
            _matar_arvore(proc)

    terminou_em = None
    while True:
        try:
            pedaco = pedacos.get(timeout=0.2)
        except queue.Empty:
            pedaco = b""
        if pedaco is None:
            break
        if pedaco:
            _entregar(pedaco)
        _vigiar()
        if proc.poll() is not None:
            agora = time.monotonic()
            if terminou_em is None:
                terminou_em = agora
            elif agora - terminou_em > SOBRA_DA_SAIDA:
                break  # o programa acabou e um filho dele ficou segurando a saída: não espero por ele
    _entregar(b"", fim=True)
    while proc.poll() is None:  # fechou a própria saída e continuou rodando: o limite continua valendo
        _vigiar()
        time.sleep(0.2)
    codigo = proc.wait()
    if cancelar is not None and cancelar.is_set():
        raise Cancelado()
    if estado["motivo"] == "tempo":
        raise ErroGerador(f"{Path(str(cmd[0])).name} passou do tempo limite ({int(timeout // 60)} min) e foi parado.")
    return codigo


def tamanho_legivel(n: int) -> str:
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return f"{n:.0f} {unidade}" if unidade == "B" else f"{n:.1f} {unidade}"
        n /= 1024
    return f"{n:.1f} GB"
