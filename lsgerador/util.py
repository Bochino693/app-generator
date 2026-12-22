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


#: Quanto tempo (s) se espera outro programa soltar um arquivo. O antivírus do Windows abre todo
#: arquivo que acaba de ser gravado, e enquanto olha ninguém troca o nome dele nem o apaga.
ESPERA_DO_ARQUIVO = 15.0


def trocar_de_lugar(origem: Path, destino: Path) -> None:
    """os.replace que espera quem estiver com o arquivo na mão (o antivírus) soltar, em vez de falhar na hora."""
    fim, pausa = time.monotonic() + ESPERA_DO_ARQUIVO, 0.1
    while True:
        try:
            os.replace(origem, destino)
            return
        except PermissionError:
            if time.monotonic() >= fim:
                raise
        time.sleep(pausa)
        pausa = min(pausa * 2, 1.0)


def apagar_arquivo(arquivo: Path) -> bool:
    """Apaga um arquivo que sobrou, esperando o antivírus soltar. Devolve se ele não está mais lá
    (não conseguir nunca é motivo para perder uma montagem)."""
    fim, pausa = time.monotonic() + ESPERA_DO_ARQUIVO, 0.1
    while True:
        try:
            Path(arquivo).unlink(missing_ok=True)
            return True
        except PermissionError:
            if time.monotonic() >= fim:
                return False
        except OSError:
            return False
        time.sleep(pausa)
        pausa = min(pausa * 2, 1.0)


def _checar_cancelar(cancelar):
    if cancelar is not None and cancelar.is_set():
        raise Cancelado()


#: Um download que recebe menos que isto (bytes) em JANELA_DO_DOWNLOAD segundos está parado. O
#: tempo-limite da conexão só vale quando não chega NADA: uma conexão que pinga uns bytes de vez em
#: quando ficava "baixando" para sempre.
MINIMO_NA_JANELA = 48 * 1024
JANELA_DO_DOWNLOAD = 60.0
ESPERA_DA_CONEXAO = 30.0


def _continuacao(resp, feito: int) -> bool:
    """O servidor aceitou continuar de `feito` (206 com o trecho pedido)?"""
    return getattr(resp, "status", 200) == 206 and \
        str(resp.headers.get("Content-Range") or "").startswith(f"bytes {feito}-")


def baixar(url: str, destino: Path, progresso=None, cancelar=None, tentativas: int = 4, cabecalhos=None,
           limite: int = 0) -> Path:
    """Baixa `url` para `destino` (via .parte, para não deixar arquivo pela metade).

    Se a conexão cai ou PARA no meio, tenta de novo -- continuando de onde parou quando o servidor
    deixa (o do GitHub e o do Java deixam; o zip do código de um jogo, não). Nunca fica pendurado:
    ou anda, ou desiste dizendo o motivo.

    `limite` (bytes): para de baixar se o arquivo passar disso (0 = sem teto).
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    parte = destino.with_name(destino.name + ".parte")
    parte.unlink(missing_ok=True)
    ultimo_erro = None
    feito, total, marca = 0, 0, ""      # marca: a identidade do arquivo no servidor (só com ela dá para continuar)
    for tentativa in range(1, tentativas + 1):
        _checar_cancelar(cancelar)
        try:
            pedido = {"User-Agent": USER_AGENT, **(cabecalhos or {})}
            if feito and marca:
                pedido.update({"Range": f"bytes={feito}-", "If-Range": marca})
            req = urllib.request.Request(url, headers=pedido)
            with urllib.request.urlopen(req, timeout=ESPERA_DA_CONEXAO) as resp:
                if not (feito and marca and _continuacao(resp, feito)):
                    feito = 0
                    total = int(resp.headers.get("Content-Length") or 0)
                    aceita = (resp.headers.get("Accept-Ranges") or "").strip().lower() == "bytes"
                    etiqueta = resp.headers.get("ETag") or ""
                    marca = etiqueta if aceita and total and etiqueta and not etiqueta.startswith("W/") else ""
                if limite and total > limite:
                    raise ErroGerador(f"O arquivo é grande demais ({tamanho_legivel(total)}).")
                ultimo_aviso = 0.0
                janela, na_janela = time.monotonic(), 0
                with open(parte, "ab" if feito else "wb") as saida:
                    while True:
                        _checar_cancelar(cancelar)
                        # read1: entrega o que chegou, sem esperar encher -- o Cancelar e a tela respondem na hora
                        bloco = resp.read1(1024 * 256)
                        if not bloco:
                            break
                        saida.write(bloco)
                        feito += len(bloco)
                        na_janela += len(bloco)
                        if limite and feito > limite:
                            raise ErroGerador("O arquivo é grande demais.")
                        agora = time.monotonic()
                        if agora - janela >= JANELA_DO_DOWNLOAD:
                            if na_janela < MINIMO_NA_JANELA:
                                raise IOError(f"a internet parou no meio do download (só {tamanho_legivel(na_janela)} "
                                              f"em {int(agora - janela)} s)")
                            janela, na_janela = agora, 0
                        if progresso and (agora - ultimo_aviso > 0.3):
                            progresso(feito, total)
                            ultimo_aviso = agora
                if progresso:
                    progresso(feito, total)
            if total and feito != total:
                raise IOError(f"download incompleto ({feito} de {total} bytes)")
            trocar_de_lugar(parte, destino)
            return destino
        except Cancelado:
            parte.unlink(missing_ok=True)
            raise
        except ErroGerador:  # passou do teto: tentar de novo não muda nada
            parte.unlink(missing_ok=True)
            raise
        except Exception as exc:  # rede caiu, servidor lento...
            ultimo_erro = exc
            if not marca:           # este servidor não continua do meio: começa de novo
                feito = 0
                parte.unlink(missing_ok=True)
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()  # a resposta de erro segura a conexão: o código (exc.code) continua valendo
                if exc.code in (401, 403, 404, 410):
                    break  # o servidor respondeu que não tem (ou não entrega): insistir não muda nada
            if tentativa < tentativas:
                _esperar(2 * tentativa, cancelar, parte)
    parte.unlink(missing_ok=True)
    # a causa vai junto: quem chama consegue distinguir "o arquivo não existe" de "a internet caiu"
    raise ErroGerador(f"Não consegui baixar {url.split('?')[0]}: {ultimo_erro}") from ultimo_erro


def esperar(segundos: float, cancelar=None):
    """A pausa entre duas tentativas, sem segurar o Cancelar."""
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        _checar_cancelar(cancelar)
        time.sleep(0.1)


def _esperar(segundos: float, cancelar, parte: Path):
    try:
        esperar(segundos, cancelar)
    except Cancelado:
        parte.unlink(missing_ok=True)
        raise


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


def _processador_usado(proc) -> float | None:
    """Quantos segundos de processador o programa já gastou (None = não dá para saber)."""
    try:
        if eh_windows():
            import ctypes
            from ctypes import wintypes
            tempos = [wintypes.FILETIME() for _ in range(4)]
            if not ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(proc._handle)),
                                                          *[ctypes.byref(x) for x in tempos]):
                return None
            return sum((x.dwHighDateTime << 32) + x.dwLowDateTime for x in tempos[2:]) / 1e7
        campos = Path(f"/proc/{proc.pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(campos[11]) + int(campos[12])) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def _fechar_avisos(pid: int) -> list:
    """Fecha as caixas de aviso ("OK") que o programa abriu e devolve o texto de cada uma (só no Windows).

    O Godot avisa certos erros -- o PC sem OpenGL, por exemplo -- com uma caixa do Windows e fica
    esperando alguém clicar em OK. Aqui ninguém vai clicar: a caixa costuma abrir atrás do Gerador,
    e a montagem ficava "pensando" até o tempo-limite."""
    if not eh_windows():
        return []
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    retorno = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _texto(janela) -> str:
        nome = ctypes.create_unicode_buffer(2048)
        user32.GetWindowTextW(wintypes.HWND(janela), nome, 2048)
        return nome.value.strip()

    def _classe(janela) -> str:
        nome = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(janela), nome, 64)
        return nome.value

    caixas = []

    def _janela(janela, _):
        dono = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(janela), ctypes.byref(dono))
        if dono.value == pid and user32.IsWindowVisible(wintypes.HWND(janela)) and _classe(janela) == "#32770":
            caixas.append(janela)
        return True

    user32.EnumWindows(retorno(_janela), 0)
    avisos = []
    for caixa in caixas:
        partes = [_texto(caixa)]

        def _filho(janela, _, partes=partes):
            if _classe(janela) == "Static" and _texto(janela):
                partes.append(_texto(janela))
            return True

        user32.EnumChildWindows(wintypes.HWND(caixa), retorno(_filho), 0)
        avisos.append(" — ".join(p.replace("\r", " ").replace("\n", " ") for p in partes if p))
        user32.PostMessageW(wintypes.HWND(caixa), 0x0111, 1, 0)      # WM_COMMAND, IDOK: o clique no OK
        user32.PostMessageW(wintypes.HWND(caixa), 0x0010, 0, 0)      # WM_CLOSE: e fecha, se não tinha OK
    return avisos


def rodar(cmd, cwd=None, env=None, saida=None, cancelar=None, timeout=None, entrada: str | None = None,
          pulso=None, parado: float = 0) -> int:
    """Roda um programa, mandando cada linha da saída para `saida(linha)`.

    Devolve o código de saída. Para no `timeout` (segundos) ou se `cancelar`
    for acionado (mata o programa com os filhos dele e levanta Cancelado).

    `pulso()` é chamado mais ou menos uma vez por segundo enquanto o programa
    roda; devolve True se viu o trabalho andar. `parado` (segundos, 0 = não
    olha): sem escrever nada, sem usar o processador e sem o pulso ver avanço
    por esse tempo, o programa travou -- é parado, e o erro diz isso.
    Caixa de aviso do Windows que o programa abrir é fechada na hora, e o texto
    dela chega em `saida` como "ALERT: ...".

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
    estado = {"resto": b"", "motivo": "",  # motivo: "" | "cancelado" | "tempo" | "parado"
              "sinal": inicio, "cpu": None, "olhada": inicio, "caixas": 0}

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
        elif time.monotonic() - estado["olhada"] >= 1:
            _sinais_de_vida()
        if estado["motivo"]:
            _matar_arvore(proc)

    def _sinais_de_vida():
        agora = estado["olhada"] = time.monotonic()
        for aviso in _fechar_avisos(proc.pid):
            estado["caixas"] += 1
            if saida:
                saida("ALERT: " + aviso)
        if pulso and pulso():
            estado["sinal"] = agora
        cpu, antes = _processador_usado(proc), estado["cpu"]
        # menos de 2% de um núcleo é só o programa esperando: não conta como trabalho
        if cpu is not None and antes is not None and cpu - antes[1] > 0.02 * (agora - antes[0]):
            estado["sinal"] = agora
        estado["cpu"] = None if cpu is None else (agora, cpu)
        if parado and agora - estado["sinal"] > parado or estado["caixas"] > 20:
            estado["motivo"] = "parado"

    terminou_em = None
    while True:
        try:
            pedaco = pedacos.get(timeout=0.2)
        except queue.Empty:
            pedaco = b""
        if pedaco is None:
            break
        if pedaco:
            estado["sinal"] = time.monotonic()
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
    if estado["motivo"] == "parado":
        raise ErroGerador(f"{Path(str(cmd[0])).name} parou de responder (nenhum sinal de trabalho por "
                          f"{max(1, int(parado // 60))} min) e foi fechado. Tente de novo.")
    return codigo


def tamanho_legivel(n: int) -> str:
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return f"{n:.0f} {unidade}" if unidade == "B" else f"{n:.1f} {unidade}"
        n /= 1024
    return f"{n:.1f} GB"
