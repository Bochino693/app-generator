"""O Gerador se atualiza sozinho (sem baixar de novo pelo site).

O site diz qual versão está publicada (gerador/eu/ -> "versao_app") e entrega
um link temporário do .exe, com o tamanho e o SHA-256 (gerador/app/). Quando
a publicada é MAIOR que a deste programa:

  1. o .exe novo é baixado para <pasta do Gerador>/downloads/atualizacao/ e
     conferido: tamanho, SHA-256, se é mesmo um programa do Windows e se a
     versão gravada dentro dele é a anunciada;
  2. a troca: o Windows não deixa apagar nem sobrescrever um programa aberto,
     mas deixa RENOMEAR. Então o programa em uso vira "<nome>.antigo", o novo
     entra no lugar com o mesmo nome (o atalho do usuário continua valendo) e
     é aberto;
  3. o novo avisa que abriu de verdade (o "sinal de vida"), espera o antigo
     fechar, apaga o ".antigo" e conta na tela que atualizou.

Se o novo não der o sinal de vida (antivírus barrou, arquivo ruim...), a
troca é DESFEITA: o antigo volta para o lugar e continua funcionando; a
tela diz o motivo. Uma atualização que deu errado nunca deixa o usuário sem
programa.

Só o .exe do Windows se troca sozinho. Rodando do código-fonte (ou em outro
sistema) o programa só avisa que saiu versão nova.

Nada aqui fala com a rede nem com a tela: quem baixa e decide a hora é o
núcleo (nucleo.py); quem aplica uma troca pendente ao abrir é o app.py.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import VERSAO
from .site import _versao_tupla
from .util import ErroGerador, eh_windows, sha256_arquivo, tamanho_legivel

PASTA = "atualizacao"                 # dentro de downloads/
ARQUIVO_PENDENTE = "pronto.json"      # o que está baixado e conferido, esperando a troca

#: Quantas vezes o programa tenta SOZINHO a troca para a mesma versão. Passou
#: disso, para de insistir (a tela mostra o motivo e um botão para tentar).
MAX_TENTATIVAS = 2
#: Um .exe do Gerador tem dezenas de MB: menos que isto é página de erro; mais, é engano.
TAMANHO_MINIMO = 1024 * 1024
TAMANHO_MAXIMO = 400 * 1024 * 1024
#: Quanto o programa em uso espera o novo dizer que abriu. Eram 45 s, e passar disso DESFAZIA a
#: troca -- mesmo de um programa novo que só estava demorando. E ele demora: a primeira abertura de
#: um .exe que o Windows nunca viu é conferida pelo antivírus arquivo por arquivo, e num disco lento
#: isso passa fácil de um minuto. Agora a espera é longa enquanto o novo está VIVO; se ele fechar
#: sem dar o sinal, acaba na hora (_esperar_sinal). O limite sobra só para o que ficou travado.
ESPERA_DO_SINAL = 180.0
#: Quanto o novo espera o antigo fechar.
ESPERA_DO_ANTIGO = 30.0

_VERSAO = re.compile(r"^\d+(\.\d+){1,3}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
#: As opções que só existem durante a troca (não passam de um programa para o outro).
_SO_DA_TROCA = ("--atualizado-de", "--esperar-pid", "--sinal-de-vida")
#: A versão que o build grava dentro do .exe (Propriedades > Detalhes > Versão do produto).
_CHAVE_PV = "ProductVersion".encode("utf-16-le")
_VALOR_PV = re.compile(re.escape(_CHAVE_PV) + rb"(?:\x00){2,6}((?:[0-9.]\x00){1,24})")
_LER_PARA_VERSAO = 16 * 1024 * 1024

_parar_limpeza = threading.Event()


# ------------------------------------------------------------------ versões
def versao_valida(versao) -> bool:
    return bool(_VERSAO.match(str(versao or "")))


def _tupla(versao) -> tuple:
    partes = list(_versao_tupla(str(versao or "0")))
    return tuple((partes + [0, 0, 0, 0])[:4])


def eh_mais_nova(versao, base: str = VERSAO) -> bool:
    """True só se `versao` é uma versão de verdade e MAIOR que `base` (a deste programa)."""
    return versao_valida(versao) and _tupla(versao) > _tupla(base)


def exe_atual() -> Path | None:
    """O .exe em uso, se este programa é o .exe do Windows (o único que se troca sozinho)."""
    if getattr(sys, "frozen", False) and eh_windows():
        return Path(sys.executable)
    return None


def versao_do_exe(arquivo) -> str:
    """A versão gravada dentro de um .exe do Gerador ("" se não achei)."""
    try:
        with open(arquivo, "rb") as f:
            dados = f.read(_LER_PARA_VERSAO)
    except OSError:
        return ""
    achou = _VALOR_PV.search(dados)
    if not achou:
        return ""
    return achou.group(1).decode("utf-16-le", errors="ignore").strip(".")


# ------------------------------------------------------------------ o arquivo baixado
def pasta_de(pastas) -> Path:
    return Path(pastas.downloads) / PASTA


def nome_do_arquivo(versao: str) -> str:
    if not versao_valida(versao):
        raise ErroGerador("Versão do Gerador em formato inesperado.")
    return f"GeradorLazerSport-{versao}.exe"


def conferir(arquivo, versao: str, tamanho=0, sha256: str = "") -> str:
    """Confere o .exe baixado. Devolve o SHA-256 dele; ErroGerador diz o que não bateu."""
    arquivo = Path(arquivo)
    try:
        real = arquivo.stat().st_size
        with open(arquivo, "rb") as f:
            inicio = f.read(2)
    except OSError as exc:
        raise ErroGerador(f"Não consegui ler o arquivo da versão nova ({_motivo(exc)}).") from exc
    try:
        anunciado = int(tamanho or 0)
    except (TypeError, ValueError):
        anunciado = 0
    if anunciado and real != anunciado:
        raise ErroGerador(f"O download da versão nova veio com {tamanho_legivel(real)}, "
                          f"e o site anunciou {tamanho_legivel(anunciado)}.")
    if real < TAMANHO_MINIMO:
        raise ErroGerador("O arquivo da versão nova veio pequeno demais para ser o programa.")
    if inicio != b"MZ":
        raise ErroGerador("O arquivo da versão nova não é um programa do Windows.")
    digital = sha256_arquivo(arquivo)
    esperada = str(sha256 or "").strip().lower()
    if esperada and digital != esperada:
        raise ErroGerador("O arquivo da versão nova não confere com o que o site anunciou "
                          "(SHA-256 diferente). Não instalei.")
    dentro = versao_do_exe(arquivo)
    if dentro and _tupla(dentro) != _tupla(versao):
        raise ErroGerador(f"O site anunciou a versão {versao}, mas o arquivo publicado é a {dentro}. Não instalei.")
    return digital


def ler_pendente(pastas) -> dict | None:
    """A versão baixada e conferida que espera a troca, ou None.

    Só vale se é mais nova que este programa e o arquivo está lá. O caminho
    do arquivo sai da VERSÃO, nunca de um texto guardado no pronto.json.
    """
    try:
        dados = json.loads((pasta_de(pastas) / ARQUIVO_PENDENTE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(dados, dict):
        return None
    versao = str(dados.get("versao") or "")
    sha = str(dados.get("sha256") or "").lower()
    if not eh_mais_nova(versao) or not _SHA256.match(sha):
        return None
    arquivo = pasta_de(pastas) / nome_do_arquivo(versao)
    if not arquivo.is_file():
        return None
    try:
        tentativas = max(0, int(dados.get("tentativas") or 0))
    except (TypeError, ValueError):
        tentativas = 0
    return {"versao": versao, "arquivo": arquivo, "sha256": sha, "tentativas": tentativas,
            "erro": str(dados.get("erro") or "")[:600]}


def gravar_pendente(pastas, versao: str, sha256: str, tentativas: int = 0, erro: str = "") -> None:
    pasta = pasta_de(pastas)
    pasta.mkdir(parents=True, exist_ok=True)
    dados = {"versao": versao, "arquivo": nome_do_arquivo(versao), "sha256": sha256.lower(),
             "tentativas": int(tentativas), "erro": str(erro or "")[:600],
             "quando": time.strftime("%Y-%m-%d %H:%M:%S")}
    tmp = pasta / (ARQUIVO_PENDENTE + ".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, pasta / ARQUIVO_PENDENTE)


def anotar_tentativa(pastas, pendente: dict, erro: str = "") -> None:
    """Sem `erro`: conta mais uma tentativa de troca (é o que impede de insistir para sempre).
    Com `erro`: guarda o motivo de a última não ter dado certo."""
    if erro:
        pendente["erro"] = str(erro)
    else:
        pendente["tentativas"] = int(pendente.get("tentativas") or 0) + 1
    try:
        gravar_pendente(pastas, pendente["versao"], pendente["sha256"], pendente["tentativas"],
                        pendente.get("erro", ""))
    except OSError:
        pass


# ------------------------------------------------------------------ pecinhas
def _motivo(exc) -> str:
    if isinstance(exc, PermissionError):
        return "sem permissão ou arquivo em uso"
    texto = getattr(exc, "strerror", None) or str(exc)
    return str(texto).strip().rstrip(".") or exc.__class__.__name__


def _apagar(arquivo) -> bool:
    arquivo = Path(arquivo)
    for tentativa in (1, 2):
        try:
            arquivo.unlink()
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if tentativa == 2:
                return False
            try:  # arquivo "somente leitura" o Windows não apaga: tira a marca e tenta de novo
                os.chmod(arquivo, 0o666)
            except OSError:
                return False
        except OSError:
            return False
    return False


def ambiente_limpo(env=None) -> dict:
    """O ambiente para abrir OUTRO .exe do Gerador a partir deste.

    O .exe (PyInstaller) deixa recados no ambiente para os processos filhos
    reaproveitarem os arquivos que ele desempacotou. O programa novo não pode
    reaproveitar nada do antigo (são arquivos de outra versão, e somem quando
    o antigo fecha): PYINSTALLER_RESET_ENVIRONMENT=1 manda ele começar do zero.
    """
    env = dict(os.environ if env is None else env)
    for nome in list(env):
        if nome.upper().startswith(("_PYI_", "_MEIPASS")):
            del env[nome]
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def argumentos_de_reinicio(argv, de: str, pid: int, sinal="") -> list:
    """As opções com que o programa novo abre: as mesmas deste, mais as da troca."""
    limpos, pular = [], False
    for item in argv or []:
        if pular:
            pular = False
            continue
        if str(item).split("=", 1)[0] in _SO_DA_TROCA:
            pular = "=" not in str(item)
            continue
        limpos.append(str(item))
    extras = [f"--atualizado-de={de}", f"--esperar-pid={int(pid)}"]
    if sinal:
        extras.append(f"--sinal-de-vida={sinal}")
    return limpos + extras


def _dll_do_programa(caminho) -> None:
    """(Windows) Onde este processo -- e os que ele abrir -- procura DLL. None = o normal do Windows."""
    try:
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(caminho)
    except Exception:
        pass


def abrir(alvo, argumentos, executar=None):
    """Abre o .exe `alvo` solto deste processo (ele continua vivo quando este fechar)."""
    executar = executar or subprocess.Popen
    opcoes = {"env": ambiente_limpo(), "cwd": str(Path(alvo).parent), "close_fds": True,
              "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if not eh_windows():
        return executar([str(alvo), *argumentos], **opcoes)
    opcoes["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                               | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200))
    # o .exe aponta a busca de DLL para a pasta desempacotada DELE, e os filhos herdam isso:
    # o programa novo tem de nascer com a busca normal (senão carrega DLL da versão antiga)
    meu = getattr(sys, "_MEIPASS", None)
    _dll_do_programa(None)
    try:
        return executar([str(alvo), *argumentos], **opcoes)
    finally:
        if meu:
            _dll_do_programa(meu)


def dar_sinal(caminho) -> None:
    """(programa novo) Avisa a quem me abriu que eu abri de verdade."""
    try:
        arquivo = Path(caminho)
        if arquivo.suffix == ".sinal" and arquivo.parent.is_dir():
            arquivo.write_text(VERSAO, encoding="utf-8")
    except OSError:
        pass


def esperar_processo(pid: int, limite: float = ESPERA_DO_ANTIGO) -> bool:
    """Espera o processo `pid` terminar. True se terminou (ou já não existe)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return True
    if pid <= 0 or pid == os.getpid():
        return True
    if eh_windows():
        try:
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k.OpenProcess.restype = wintypes.HANDLE
            k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k.WaitForSingleObject.restype = wintypes.DWORD
            k.CloseHandle.argtypes = [wintypes.HANDLE]
            alca = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if not alca:
                return True  # já terminou
            try:
                return k.WaitForSingleObject(alca, int(max(0.0, limite) * 1000)) == 0
            finally:
                k.CloseHandle(alca)
        except Exception:
            time.sleep(min(limite, 3.0))
            return True
    fim = time.monotonic() + limite
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except OSError:
            return True  # existe mas não é meu: não há o que esperar
        if time.monotonic() >= fim:
            return False
        time.sleep(0.1)


def _matar(processo) -> None:
    """Fecha à força o programa novo que não respondeu (ele e o que ele abriu)."""
    if processo is None:
        return
    try:
        if processo.poll() is not None:
            return
        if eh_windows():
            subprocess.run(["taskkill", "/PID", str(processo.pid), "/T", "/F"], capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))
        else:
            processo.kill()
        processo.wait(timeout=10)
    except Exception:
        pass


# ------------------------------------------------------------------ a troca
def _nome_para_o_antigo(alvo: Path) -> Path:
    """Um nome livre, ao lado do programa, para guardar o que está em uso."""
    for n in range(6):
        candidato = alvo.with_name(alvo.name + (".antigo" if n == 0 else f".antigo{n}"))
        if _apagar(candidato):
            return candidato
    return alvo.with_name(f"{alvo.name}.antigo{int(time.time())}")


def trocar(alvo, novo, sha256: str = "") -> Path:
    """Põe `novo` no lugar de `alvo` (que pode estar aberto). Devolve onde ficou o antigo.

    Primeiro copia o novo para a mesma pasta (é aqui que falta de permissão
    ou de espaço aparece, sem ter mexido em nada); só então renomeia o que
    está em uso e põe o novo no nome dele. Se qualquer passo falhar, o
    programa antigo fica (ou volta) exatamente onde estava.
    """
    _parar_limpeza.set()
    alvo, novo = Path(alvo), Path(novo)
    pasta = alvo.parent
    provisorio = alvo.with_name(alvo.name + ".novo")
    try:
        shutil.copyfile(novo, provisorio)
    except OSError as exc:
        _apagar(provisorio)
        raise ErroGerador(f"Não consegui gravar a versão nova em {pasta} ({_motivo(exc)}).") from exc
    esperada = str(sha256 or "").lower()
    if esperada and sha256_arquivo(provisorio) != esperada:
        _apagar(provisorio)
        raise ErroGerador("A cópia da versão nova saiu diferente do arquivo conferido. Não troquei nada.")
    try:
        shutil.copymode(alvo, provisorio)  # o novo herda as permissões do que ele substitui
    except OSError:
        pass
    antigo = _nome_para_o_antigo(alvo)
    try:
        os.replace(alvo, antigo)
    except OSError as exc:
        _apagar(provisorio)
        raise ErroGerador(f"O Windows não deixou trocar o programa em {pasta} ({_motivo(exc)}).") from exc
    try:
        os.replace(provisorio, alvo)
    except OSError as exc:
        try:
            os.replace(antigo, alvo)  # devolve o que estava
        except OSError:
            pass
        _apagar(provisorio)
        raise ErroGerador(f"Não consegui pôr a versão nova no lugar em {pasta} ({_motivo(exc)}).") from exc
    return antigo


def desfazer(alvo, antigo) -> bool:
    """Devolve o programa antigo ao lugar (a versão nova não abriu). True se voltou."""
    alvo, antigo = Path(alvo), Path(antigo)
    if not antigo.is_file():
        return False
    estragado = alvo.with_name(alvo.name + ".falhou")
    try:
        _apagar(estragado)
        if alvo.exists():
            os.replace(alvo, estragado)
        os.replace(antigo, alvo)
    except OSError:
        return False
    _apagar(estragado)
    return True


def _por_extenso(segundos: float) -> str:
    segundos = max(1, int(round(segundos)))
    return f"{segundos} s" if segundos < 90 else f"{round(segundos / 60)} min"


def _esperar_sinal(sinal: Path, processo, limite: float) -> str:
    """Espera o programa novo dizer que abriu. Devolve "" se disse; senão, o motivo (vai para a tela).

    Os dois motivos são coisas diferentes, e a tela diz qual foi: "fechou sozinha" é o programa novo
    que nem chegou a abrir (o antivírus fechou, faltou algo nele); "não respondeu" é o que ficou
    vivo e mudo até o limite.
    """
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        if sinal.exists():
            return ""
        if processo is not None and processo.poll() is not None:
            return "" if sinal.exists() else "ela fechou sozinha antes de abrir"
        time.sleep(0.15)
    return "" if sinal.exists() else f"ela não respondeu em {_por_extenso(limite)}"


def trocar_e_abrir(alvo, novo, sha256: str = "", argv=None, de: str = VERSAO, executar=None,
                   espera: float = ESPERA_DO_SINAL) -> None:
    """Troca o programa em uso pelo novo, abre o novo e espera ele dizer que abriu.

    Volta sem erro: a versão nova está no lugar e ABERTA, esperando este
    processo fechar. ErroGerador: nada mudou (o programa antigo está no lugar).
    """
    alvo, novo = Path(alvo), Path(novo)
    sinal = novo.parent / f"abriu-{os.getpid()}-{int(time.time() * 1000)}.sinal"
    _apagar(sinal)
    antigo = trocar(alvo, novo, sha256)
    processo = None
    try:
        processo = abrir(alvo, argumentos_de_reinicio(argv, de, os.getpid(), sinal), executar)
        motivo = _esperar_sinal(sinal, processo, espera)
    except OSError as exc:
        motivo = f"o Windows não deixou abrir: {_motivo(exc)}"
    _apagar(sinal)
    if not motivo:
        return
    _matar(processo)
    if desfazer(alvo, antigo):
        raise ErroGerador(f"A versão nova não abriu neste PC ({motivo}). Continuo na versão atual.")
    raise ErroGerador(f"A versão nova não abriu neste PC ({motivo}) e não consegui devolver o programa "
                      f"antigo: ele ficou como “{antigo.name}” em {alvo.parent}.")


def aplicar_ao_abrir(pastas, argv=None, exe=None, executar=None, espera: float = ESPERA_DO_SINAL) -> bool:
    """Ao abrir o programa: se já há uma versão nova baixada e conferida, troca antes de mostrar a tela.

    True = a versão nova está aberta e este processo deve só fechar.
    Qualquer problema = False, e o programa abre normalmente na versão atual.
    """
    exe = exe if exe is not None else exe_atual()
    if exe is None:
        return False
    pendente = ler_pendente(pastas)
    if not pendente or pendente["tentativas"] >= MAX_TENTATIVAS:
        return False
    anotar_tentativa(pastas, pendente)
    try:
        if sha256_arquivo(pendente["arquivo"]) != pendente["sha256"]:
            raise ErroGerador("O arquivo da versão nova mudou depois de conferido. Baixo de novo.")
        trocar_e_abrir(exe, pendente["arquivo"], pendente["sha256"], argv, executar=executar, espera=espera)
    except ErroGerador as exc:
        anotar_tentativa(pastas, pendente, str(exc))
        return False
    except OSError as exc:
        anotar_tentativa(pastas, pendente, _motivo(exc))
        return False
    return True


# ------------------------------------------------------------------ limpeza
def limpar(pastas, exe=None) -> list:
    """Joga fora o que sobrou de uma troca. Devolve o que não deu para apagar AGORA.

    Ao lado do .exe: o programa antigo (.antigo), cópia pela metade (.novo) e
    versão que não abriu (.falhou). Na pasta de downloads: tudo que não é a
    versão pendente (a que acabou de ser instalada, download pela metade...).
    """
    restos = []
    exe = exe if exe is not None else exe_atual()
    if exe is not None:
        try:
            vizinhos = list(Path(exe).parent.iterdir())
        except OSError:
            vizinhos = []
        for arquivo in vizinhos:
            if (arquivo.name.startswith(Path(exe).name + ".")
                    and arquivo.name[len(Path(exe).name):].startswith((".antigo", ".novo", ".falhou"))
                    and arquivo.is_file() and not _apagar(arquivo)):
                restos.append(arquivo)
    pasta = pasta_de(pastas)
    if pasta.is_dir():
        pendente = ler_pendente(pastas)
        manter = {pendente["arquivo"].name, ARQUIVO_PENDENTE} if pendente else set()
        try:
            arquivos = list(pasta.iterdir())
        except OSError:
            arquivos = []
        for arquivo in arquivos:
            if arquivo.is_file() and arquivo.name not in manter and not _apagar(arquivo):
                restos.append(arquivo)
    return restos


def insistir_na_limpeza(restos, limite: float = 25.0, intervalo: float = 1.0) -> None:
    """O programa antigo ainda está fechando e segura o arquivo dele: tenta de novo por um tempo.

    Só mexe nos arquivos que sobraram da limpeza ao abrir, e para se outra
    troca começar (para nunca apagar o que a troca nova acabou de criar).
    """
    _parar_limpeza.clear()

    def _trabalho():
        faltam = [Path(r) for r in restos]
        fim = time.monotonic() + limite
        while faltam and time.monotonic() < fim and not _parar_limpeza.wait(intervalo):
            faltam = [r for r in faltam if not _apagar(r)]

    if restos:
        threading.Thread(target=_trabalho, daemon=True, name="ls-limpar-atualizacao").start()
