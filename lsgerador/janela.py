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

import os
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

from . import NOME
from .util import eh_windows

LARGURA, ALTURA = 1240, 800
MINIMO = (1040, 680)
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


def pasta_por_tk(inicial: str) -> str:
    """O "escolher pasta" do Windows, sem depender da janela (usa o Tk que vem no Python)."""
    import tkinter
    from tkinter import filedialog

    raiz = tkinter.Tk()
    try:
        raiz.withdraw()
        raiz.attributes("-topmost", True)
        return filedialog.askdirectory(parent=raiz, initialdir=inicial or str(Path.home()),
                                       title="Onde salvar os jogos montados") or ""
    finally:
        raiz.destroy()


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
    janela = webview.create_window(NOME, url, width=LARGURA, height=ALTURA, min_size=MINIMO,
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
            return pasta_por_tk(inicial)
        if not escolha:
            return ""
        return str(escolha[0] if isinstance(escolha, (list, tuple)) else escolha)

    try:
        janela.events.closing += _fechando
        janela.events.shown += lambda: estado.__setitem__("mostrou", True)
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
    cmd = [str(navegador), f"--app={url}", f"--user-data-dir={pasta_perfil}", "--no-first-run",
           "--no-default-browser-check", "--disable-sync", "--disable-extensions", "--disable-translate",
           "--disable-features=Translate,msEdgeSidebarV2,msHubApps", f"--window-size={LARGURA},{ALTURA}"]
    try:
        proc = subprocess.Popen(cmd)
    except OSError as exc:
        log(f"Janela: não consegui abrir {navegador.name} ({exc}).")
        return False
    nucleo.dialogo_pasta = pasta_por_tk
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
    nucleo.dialogo_pasta = pasta_por_tk
    parar = threading.Event()
    servidor.ao_pedir_fechar = parar.set
    _esperar_tela_fechar(servidor, parar)
    return servidor.teve_tela


def abrir(nucleo, servidor, modo="", log=print) -> str:
    """Mostra a tela e só volta quando ela fecha. Devolve qual jeito funcionou ("" = nenhum)."""
    modo = (modo or os.environ.get("LSGERADOR_JANELA", "")).strip().lower()
    url = servidor.url_de_entrada()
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
    for jeito in tentativas:
        nucleo.janela = jeito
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
