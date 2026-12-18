"""A janela do Gerador.

A tela é feita em HTML/CSS (pasta web/) e aparece numa janela PRÓPRIA do
programa, sem barra de endereço nem cara de navegador. Tenta, nesta ordem:

  1. "webview"   — janela nativa com o motor do Edge (WebView2), que já vem
                   no Windows 10/11. É o normal.
  2. "edge"      — o Edge (ou o Chrome) em modo aplicativo.
  3. "navegador" — o navegador padrão (último recurso; o programa fecha
                   sozinho quando a aba é fechada).

LSGERADOR_JANELA (ou --janela=) força um deles; "nenhuma" só deixa o
servidor no ar (testes e desenvolvimento).
"""
from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

from . import NOME
from .util import eh_windows

LARGURA, ALTURA = 1240, 800      # o tamanho para o qual a tela foi desenhada
MINIMO = (1040, 680)
CABE_EM = (1000, 600)            # com menos que isso de área útil a tela não fica bem enquadrada
FUNDO = "#050b1f"
_GUID_WEBVIEW2 = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def tem_webview2() -> bool:
    """O motor do Edge para programas (WebView2 Runtime) está instalado?"""
    if not eh_windows():
        return False
    try:
        import winreg
    except ImportError:
        return False
    caminhos = [
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{_GUID_WEBVIEW2}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{_GUID_WEBVIEW2}"),
        (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{_GUID_WEBVIEW2}"),
    ]
    for raiz, caminho in caminhos:
        try:
            with winreg.OpenKey(raiz, caminho) as chave:
                versao, _ = winreg.QueryValueEx(chave, "pv")
                if versao and versao != "0.0.0.0":
                    return True
        except OSError:
            continue
    return False


def area_de_trabalho():
    """(largura, altura) da área livre do monitor principal, em pontos lógicos
    (os mesmos em que a janela é pedida). None se não der para saber."""
    if not eh_windows():
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        area = wintypes.RECT()
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
            return None
        escala = 1.0
        try:
            escala = max(1.0, user32.GetDpiForSystem() / 96.0)
        except Exception:
            pass
        return int((area.right - area.left) / escala), int((area.bottom - area.top) / escala)
    except Exception:
        return None


def tamanho_inicial(area=None):
    """Com que tamanho abrir: (largura, altura, maximizada).

    A tela é proporcional, então a janela acompanha o monitor: ocupa uma boa
    parte dele (nem um cartãozinho perdido num monitor grande, nem maior que a
    tela num notebook). Se o monitor for pequeno demais, abre maximizada.
    """
    if not area:
        return LARGURA, ALTURA, False
    largura_livre, altura_livre = area
    fator = min(largura_livre * 0.82 / LARGURA, altura_livre * 0.86 / ALTURA)
    if fator < 0.9:
        return min(LARGURA, largura_livre), min(ALTURA, altura_livre), True
    fator = min(fator, 1.3)
    return int(LARGURA * fator), int(ALTURA * fator), False


def pintar_barra_de_titulo(hwnd, cor=FUNDO) -> bool:
    """Deixa a barra de título do Windows escura, na cor do app (em vez de branca).

    Windows 10 (2004+) ganha a barra escura; o Windows 11 aceita a cor exata.
    Em Windows mais antigo não faz nada. Devolve True se algo foi aplicado.
    """
    if not eh_windows() or not hwnd:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        janela = wintypes.HWND(hwnd)

        def _aplicar(atributo, valor):
            dado = ctypes.c_int(valor)
            return dwm.DwmSetWindowAttribute(janela, atributo, ctypes.byref(dado), ctypes.sizeof(dado)) == 0

        aplicou = _aplicar(20, 1) or _aplicar(19, 1)      # DWMWA_USE_IMMERSIVE_DARK_MODE
        r, g, b = int(cor[1:3], 16), int(cor[3:5], 16), int(cor[5:7], 16)
        cor_windows = r | (g << 8) | (b << 16)             # COLORREF é 0x00BBGGRR
        aplicou = _aplicar(35, cor_windows) or aplicou      # DWMWA_CAPTION_COLOR (Windows 11)
        _aplicar(34, cor_windows)                           # DWMWA_BORDER_COLOR
        _aplicar(36, 0x00F6ECE6)                            # DWMWA_TEXT_COLOR: o branco-azulado do app
        # redesenha a moldura para a cor valer já (0x27 = sem mover, sem redimensionar, sem trocar a ordem + moldura)
        ctypes.windll.user32.SetWindowPos(janela, None, 0, 0, 0, 0, 0x0027)
        return aplicou
    except Exception:
        return False


def _alca_da_janela(janela) -> int:
    """O identificador (HWND) da janela do pywebview; 0 se não der para saber."""
    try:
        return int(janela.native.Handle.ToInt64())
    except Exception:
        pass
    try:
        import ctypes
        return int(ctypes.windll.user32.FindWindowW(None, NOME) or 0)
    except Exception:
        return 0


def tela_apertada(medida) -> bool:
    """A tela avisou as medidas dela: ficou pequena demais (ou passou da janela)?"""
    try:
        largura, altura = float(medida.get("largura") or 0), float(medida.get("altura") or 0)
        sobra = float(medida.get("sobra_largura") or 0)
    except (AttributeError, TypeError, ValueError):
        return False
    if largura <= 0 or altura <= 0:
        return False
    return largura < CABE_EM[0] or altura < CABE_EM[1] or sobra > 0


def achar_navegador_app() -> Path | None:
    """O Edge (de preferência) ou o Chrome, para abrir em modo aplicativo."""
    candidatos = []
    for var in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            candidatos.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            candidatos.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    for caminho in candidatos:
        if caminho.exists():
            return caminho
    for nome in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        achado = shutil.which(nome)
        if achado:
            return Path(achado)
    return None


TITULO_DA_PASTA = "Onde salvar os jogos montados"


def pasta_do_windows(inicial: str = "", titulo: str = TITULO_DA_PASTA) -> str:
    """O "escolher pasta" do próprio Windows, chamado direto: "" se a pessoa desistiu.

    Este reserva usava o Tk que vem no Python. Por causa dele o .exe carregava o Tcl/Tk inteiro:
    926 dos 1.046 arquivos que o programa desempacota numa pasta temporária A CADA ABERTURA.
    Chamando o Windows direto, o programa abre mais leve -- e a versão nova de uma atualização
    responde mais cedo a quem a abriu (atualizar.py espera esse sinal para concluir a troca).
    """
    import ctypes
    from ctypes import wintypes

    so_pastas, estilo_novo = 0x0001, 0x0040                 # BIF_RETURNONLYFSDIRS, BIF_NEWDIALOGSTYLE
    abriu, selecionar = 1, 0x0400 + 103                     # BFFM_INITIALIZED, BFFM_SETSELECTIONW
    retorno = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.UINT, wintypes.LPARAM, wintypes.LPARAM)

    class _Pedido(ctypes.Structure):                        # BROWSEINFOW
        _fields_ = [("hwndOwner", wintypes.HWND), ("pidlRoot", ctypes.c_void_p),
                    ("pszDisplayName", wintypes.LPWSTR), ("lpszTitle", wintypes.LPCWSTR),
                    ("ulFlags", wintypes.UINT), ("lpfn", retorno), ("lParam", wintypes.LPARAM),
                    ("iImage", ctypes.c_int)]

    # bibliotecas abertas só para esta chamada: os tipos declarados aqui não mexem nos de mais ninguém
    shell32, ole32, user32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32"), ctypes.WinDLL("user32")
    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(_Pedido)]
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHGetPathFromIDListEx.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD, ctypes.c_int]
    shell32.SHGetPathFromIDListEx.restype = wintypes.BOOL
    ole32.OleInitialize.argtypes = [ctypes.c_void_p]
    ole32.OleInitialize.restype = ctypes.c_long
    ole32.OleUninitialize.argtypes = []
    ole32.OleUninitialize.restype = None
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = wintypes.LPARAM
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]

    comeco = ctypes.create_unicode_buffer(str(inicial)) if inicial and os.path.isdir(inicial) else None

    def _ao_abrir(alca, mensagem, _valor, _dados):
        if mensagem == abriu:                               # a caixa acabou de abrir: já mostra a pasta em uso
            if comeco is not None:
                user32.SendMessageW(alca, selecionar, 1, ctypes.addressof(comeco))
            user32.SetForegroundWindow(alca)
        return 0

    chamada = retorno(_ao_abrir)                            # tem de continuar viva enquanto a caixa está aberta
    # a caixa no estilo novo (redimensionável, com "Nova pasta") só existe com o OLE ligado nesta
    # thread; se ela já está em outro modo, vale a caixa no estilo antigo
    com_ole = ole32.OleInitialize(None) in (0, 1)           # S_OK ou S_FALSE (já estava ligado aqui)
    try:
        nome = ctypes.create_unicode_buffer(260)
        pedido = _Pedido(None, None, ctypes.cast(nome, wintypes.LPWSTR), str(titulo),
                         so_pastas | (estilo_novo if com_ole else 0), chamada, 0, 0)
        escolhida = shell32.SHBrowseForFolderW(ctypes.byref(pedido))
        if not escolhida:
            return ""
        try:
            caminho = ctypes.create_unicode_buffer(32768)
            return caminho.value if shell32.SHGetPathFromIDListEx(escolhida, caminho, len(caminho), 0) else ""
        finally:
            ole32.CoTaskMemFree(escolhida)
    finally:
        if com_ole:
            ole32.OleUninitialize()


def _pasta_por_tk(inicial: str) -> str:
    """(fora do Windows, no desenvolvimento) O "escolher pasta" do Tk que vem no Python."""
    # o nome vai montado de propósito: escrito inteiro, o empacotador do .exe levaria o Tk junto
    nome = "tk" + "inter"
    tkinter = importlib.import_module(nome)
    filedialog = importlib.import_module(nome + ".filedialog")
    raiz = tkinter.Tk()
    try:
        raiz.withdraw()
        raiz.attributes("-topmost", True)
        return filedialog.askdirectory(parent=raiz, initialdir=inicial or str(Path.home()),
                                       title=TITULO_DA_PASTA) or ""
    finally:
        raiz.destroy()


def pasta_fora_da_janela(inicial: str) -> str:
    """O "escolher pasta" do sistema, para quando a janela do programa não tem o dela (ou ele falhou)."""
    if eh_windows():
        return pasta_do_windows(inicial)
    return _pasta_por_tk(inicial)


def _esperar_tela_fechar(servidor, parar: threading.Event, folga=8.0, sem_tela_inicial=90.0):
    """Sem janela nossa para vigiar: o programa acaba quando a tela some por um tempo."""
    inicio = time.monotonic()
    while not parar.wait(1.0):
        if servidor.teve_tela:
            if servidor.segundos_sem_tela() > folga:
                return
        elif time.monotonic() - inicio > sem_tela_inicial:
            return


# ---------------------------------------------------------------- os três jeitos
def _abrir_webview(url, nucleo, servidor, log) -> bool:
    if not tem_webview2():
        log("Janela: o WebView2 não está instalado neste Windows; vou usar o Edge.")
        return False
    try:
        import webview
    except Exception as exc:
        log(f"Janela: não consegui carregar o pywebview ({exc!r}); vou usar o Edge.")
        return False

    estado = {"forcar": False, "mostrou": False}
    area = area_de_trabalho()
    largura, altura, maximizada = tamanho_inicial(area)
    minimo = (min(MINIMO[0], largura), min(MINIMO[1], altura))
    try:
        janela = webview.create_window(NOME, url, width=largura, height=altura, min_size=minimo,
                                       background_color=FUNDO, text_select=True, maximized=maximizada)
    except TypeError:  # pywebview antigo, sem "maximized"
        janela = webview.create_window(NOME, url, width=largura, height=altura, min_size=minimo,
                                       background_color=FUNDO, text_select=True)

    def _fechando():
        if nucleo.tarefa and not estado["forcar"]:
            try:  # a tela pergunta, com o visual dela, se é para cancelar e fechar
                janela.evaluate_js("window.LS && LS.pedirFechar && LS.pedirFechar()")
            except Exception:
                return True
            return False
        return True

    def _fechar_de_verdade():
        estado["forcar"] = True
        try:
            janela.destroy()
        except Exception:
            pass

    def _pasta(inicial):
        try:
            escolha = janela.create_file_dialog(webview.FOLDER_DIALOG, directory=inicial or "")
        except Exception:
            return pasta_fora_da_janela(inicial)
        if not escolha:
            return ""
        return str(escolha[0] if isinstance(escolha, (list, tuple)) else escolha)

    def _mostrou(*_a):
        estado["mostrou"] = True
        pintar_barra_de_titulo(_alca_da_janela(janela))

    def _medir(medida):
        # rede de segurança: se, neste monitor/escala, a janela saiu pequena para a tela, maximiza
        if not maximizada and tela_apertada(medida):
            log(f"Janela: área útil de {medida.get('largura')}×{medida.get('altura')}; maximizando.")
            janela.maximize()

    servidor.ao_medir_tela = _medir

    try:
        janela.events.closing += _fechando
        janela.events.shown += _mostrou
    except Exception:
        pass
    servidor.ao_pedir_fechar = _fechar_de_verdade
    nucleo.dialogo_pasta = _pasta
    try:
        webview.start(gui="edgechromium", private_mode=True)
    except Exception as exc:
        log(f"Janela: o pywebview falhou ({exc!r}).")
        return estado["mostrou"]  # se chegou a mostrar, a pessoa já usou e fechou
    return True


def _abrir_modo_app(url, nucleo, servidor, log, pasta_perfil: Path) -> bool:
    navegador = achar_navegador_app()
    if navegador is None:
        return False
    pasta_perfil.mkdir(parents=True, exist_ok=True)
    area = area_de_trabalho()
    largura, altura, maximizada = tamanho_inicial(area)
    cmd = [str(navegador), f"--app={url}", f"--user-data-dir={pasta_perfil}", "--no-first-run",
           "--no-default-browser-check", "--disable-sync", "--disable-extensions", "--disable-translate",
           "--disable-features=Translate,msEdgeSidebarV2,msHubApps", f"--window-size={largura},{altura}"]
    if maximizada and area:
        # monitor pequeno: ocupa a área livre inteira (o "--start-maximized" sozinho nem sempre vale)
        cmd[-1] = f"--window-size={area[0]},{area[1]}"
        cmd += ["--window-position=0,0", "--start-maximized"]
    elif area:
        cmd.append(f"--window-position={max(0, (area[0] - largura) // 2)},{max(0, (area[1] - altura) // 2)}")
    try:
        proc = subprocess.Popen(cmd)
    except OSError as exc:
        log(f"Janela: não consegui abrir {navegador.name} ({exc}).")
        return False
    nucleo.dialogo_pasta = pasta_fora_da_janela
    parar = threading.Event()

    def _fechar():
        parar.set()
        try:
            proc.terminate()
        except OSError:
            pass

    servidor.ao_pedir_fechar = _fechar
    # o processo pode devolver na hora (repassa para um Edge já aberto): quem manda é a tela
    vigia = threading.Thread(target=_esperar_tela_fechar, args=(servidor, parar), daemon=True)
    vigia.start()
    while vigia.is_alive():
        vigia.join(0.5)
    if proc.poll() is None and not parar.is_set():
        try:
            proc.terminate()
        except OSError:
            pass
    return servidor.teve_tela


def _abrir_navegador(url, nucleo, servidor, log) -> bool:
    try:
        if not webbrowser.open(url):
            return False
    except Exception as exc:
        log(f"Janela: não consegui abrir o navegador ({exc}).")
        return False
    nucleo.dialogo_pasta = pasta_fora_da_janela
    parar = threading.Event()
    servidor.ao_pedir_fechar = parar.set
    _esperar_tela_fechar(servidor, parar)
    return servidor.teve_tela


def abrir(nucleo, servidor, modo="", log=print) -> str:
    """Mostra a tela e só volta quando ela fecha. Devolve qual jeito funcionou ("" = nenhum)."""
    modo = (modo or os.environ.get("LSGERADOR_JANELA", "")).strip().lower()
    if modo == "nenhuma":
        nucleo.janela = "nenhuma"
        parar = threading.Event()
        servidor.ao_pedir_fechar = parar.set
        try:
            parar.wait()
        except KeyboardInterrupt:
            pass
        return "nenhuma"
    tentativas = [modo] if modo in ("webview", "edge", "navegador") else ["webview", "edge", "navegador"]
    for vez, jeito in enumerate(tentativas):
        nucleo.janela = jeito
        # o endereço de entrada vale uma vez só: cada tentativa recebe um novo
        url = servidor.url_de_entrada() if vez == 0 else servidor.nova_entrada()
        if jeito == "webview":
            ok = _abrir_webview(url, nucleo, servidor, log)
        elif jeito == "edge":
            ok = _abrir_modo_app(url, nucleo, servidor, log, nucleo.pastas.raiz / "janela")
        else:
            ok = _abrir_navegador(url, nucleo, servidor, log)
        if ok:
            return jeito
        log(f"Janela: “{jeito}” não abriu; tentando o próximo jeito.")
    return ""
