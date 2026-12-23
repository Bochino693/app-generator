"""O ponto de entrada do Gerador (é o que o GeradorLazerSport.exe roda).

Liga as três partes: o núcleo (faz o trabalho), o servidor local (só este PC
enxerga) e a janela (mostra a tela).

Opções, todas para desenvolvimento e teste — o uso normal é sem nenhuma:
  --demo              tela com dados de exemplo; não fala com o site nem gera nada
  --rapido            (com --demo) as tarefas de faz de conta andam rápido
  --janela=JEITO      webview | edge | navegador | nenhuma
  --porta=N           porta fixa do servidor local (o normal é uma livre qualquer)
  --autoteste=ARQ     abre, espera a tela carregar, grava o resultado em ARQ e fecha
  --autoteste-espera=S   segundos com a tela aberta antes de fechar (padrão 3)
  --autoteste-entrar  (com --demo) já abre logado, na tela principal

E três que o próprio programa usa ao se atualizar (ver atualizar.py): a versão
nova é aberta pela antiga com --atualizado-de=VERSÃO --esperar-pid=N
--sinal-de-vida=ARQ.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from . import NOME, VERSAO
from .config import Config, Pastas, pasta_raiz
from .util import eh_windows

ID_DO_APP = "LazerSport.Gerador"
NOME_DO_MUTEX = "Local\\LazerSportGerador"
_mutex = None  # precisa continuar vivo enquanto o programa roda


# ------------------------------------------------------------------ coisas do Windows
def _preparar_windows():
    """Ícone próprio na barra de tarefas e textos nítidos em telas de alta resolução."""
    if not eh_windows():
        return
    import ctypes
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ID_DO_APP)
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _abrir_sem_perguntar():
    """O Windows só pergunta "Deseja executar este arquivo?" uma vez, e não a cada abertura.

    O navegador deixa no .exe a marca "veio da internet" (Zone.Identifier) e, enquanto ela está lá, o
    Windows pergunta de novo sempre que o programa é aberto. Quem chegou aqui já respondeu "Executar":
    a marca deste arquivo, e só dele, sai -- o mesmo que Propriedades > Desbloquear."""
    from .atualizar import exe_atual
    exe = exe_atual()
    if exe is None:
        return
    try:
        os.remove(f"{exe}:Zone.Identifier")
    except OSError:     # já não tem a marca, ou o arquivo está onde não dá para mexer: abre do mesmo jeito
        pass


def _ja_esta_aberto() -> bool:
    """True se outro Gerador já está rodando (e traz a janela dele para a frente)."""
    global _mutex
    if not eh_windows():
        return False
    import ctypes
    try:
        kernel32 = ctypes.windll.kernel32
        _mutex = kernel32.CreateMutexW(None, False, NOME_DO_MUTEX)
        if kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            return False
        user32 = ctypes.windll.user32
        janela = user32.FindWindowW(None, NOME)
        if janela:
            user32.ShowWindow(janela, 9)  # SW_RESTORE
            user32.SetForegroundWindow(janela)
        return True
    except Exception:
        return False


def _caixa_de_erro(texto: str):
    if eh_windows():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, texto, NOME, 0x10)  # MB_ICONERROR
            return
        except Exception:
            pass
    print(texto, file=sys.stderr)


def _registrar_falha(pasta_logs: Path | None, texto: str) -> str:
    """Guarda o erro num arquivo (o .exe não tem console). Devolve onde ficou."""
    for pasta in (pasta_logs, Path(tempfile.gettempdir())):
        if pasta is None:
            continue
        try:
            pasta.mkdir(parents=True, exist_ok=True)
            arquivo = pasta / "erro-ao-abrir.log"
            arquivo.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} — {NOME} {VERSAO}\n\n{texto}\n", encoding="utf-8")
            return str(arquivo)
        except OSError:
            continue
    return ""


# ------------------------------------------------------------------ opções
def _opcoes(argv=None):
    p = argparse.ArgumentParser(prog="GeradorLazerSport", add_help=True, allow_abbrev=False)
    p.add_argument("--demo", action="store_true")
    p.add_argument("--rapido", action="store_true")
    p.add_argument("--janela", default="")
    p.add_argument("--porta", type=int, default=0)
    p.add_argument("--autoteste", default="")
    p.add_argument("--autoteste-espera", type=float, default=3.0, dest="autoteste_espera")
    p.add_argument("--autoteste-entrar", action="store_true", dest="autoteste_entrar")
    p.add_argument("--atualizado-de", default="", dest="atualizado_de")
    p.add_argument("--esperar-pid", type=int, default=0, dest="esperar_pid")
    p.add_argument("--sinal-de-vida", default="", dest="sinal_de_vida")
    opcoes, _resto = p.parse_known_args(argv)
    return opcoes


# ------------------------------------------------------------------ o programa
def _abre_zstandard() -> bool:
    """O programa consegue abrir o que o Godot 3 compacta em Zstandard (cenas e recursos binários)?

    É com isso que o Gerador olha dentro de uma cena compactada atrás de código embutido."""
    try:
        from .verificar import abrir_compactado
        # um recurso compactado de verdade, bem pequeno: "RSCC", Zstandard, blocos de 4096, 4 letras
        bloco = bytes.fromhex("28b52ffd2004210000 52535243".replace(" ", ""))
        dados = b"RSCC" + (2).to_bytes(4, "little") + (4096).to_bytes(4, "little") + (4).to_bytes(4, "little") \
            + len(bloco).to_bytes(4, "little") + bloco
        return abrir_compactado(dados) == b"RSRC"
    except Exception:
        return False


def _modelos_no_pacote() -> int:
    """Quantos modelos da trava de licença vieram com o programa (o .exe tem de trazer os dois)."""
    try:
        from .trava import pasta_modelos
        return len(list(pasta_modelos().glob("Licenca_godot*.gd")))
    except Exception:
        return 0


def _quiosque_no_pacote() -> bool:
    """O complemento do modo quiosque veio com o programa (o .exe tem de trazer)?"""
    try:
        from .quiosque import DEX, CLASSE, INICIO, _classe_no_dex
        dados = DEX.read_bytes()
        return dados[:4] == b"dex\n" and _classe_no_dex(CLASSE) in dados and _classe_no_dex(INICIO) in dados
    except Exception:
        return False


def _pecas_no_pacote() -> bool:
    """O que põe as peças Android dos jogos no APK veio com o programa (o .exe tem de trazer)?"""
    try:
        from .axml import publico
        from .nativos import TELA_CHEIA, _conhecidas, classes_do_dex
        return bool(_conhecidas()) and bool(publico()) and any("TelaCheia" in c for c in
                                                               classes_do_dex(TELA_CHEIA.read_bytes()))
    except Exception:
        return False


def _opengl_no_pacote() -> bool:
    """A ficha do OpenGL por software (para PC sem OpenGL) veio com o programa?"""
    try:
        from . import opengl
        return len(opengl.ficha()["dentro"]) == 2
    except Exception:
        return False


class _Autoteste:
    """Abre, confere que a tela carregou de verdade, grava o resultado e fecha."""

    def __init__(self, arquivo, espera, nucleo, servidor, limite=75.0):
        self.arquivo = Path(arquivo)
        self.espera = espera
        self.nucleo = nucleo
        self.servidor = servidor
        self.ok = False
        self._feito = threading.Event()
        servidor.ao_ui_pronta = self._pronta
        threading.Thread(target=self._vigiar, args=(limite,), daemon=True, name="ls-autoteste").start()

    def _gravar(self, dados):
        dados = {"app": NOME, "versao": VERSAO, "janela": getattr(self.nucleo, "janela", ""),
                 "atualizado_de": getattr(self.nucleo, "atualizado_de", ""),
                 "modelos": _modelos_no_pacote(), "quiosque": _quiosque_no_pacote(),
                 "pecas": _pecas_no_pacote(),
                 "opengl": _opengl_no_pacote(),
                 "zstd": _abre_zstandard(), **dados}
        try:
            self.arquivo.parent.mkdir(parents=True, exist_ok=True)
            self.arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _fechar(self):
        if self.servidor.ao_pedir_fechar:
            self.servidor.ao_pedir_fechar()

    def _pronta(self, dados):
        if self._feito.is_set():
            return
        self._feito.set()
        self.ok = True
        self._gravar({"ok": True, "tela": dados})
        threading.Timer(max(0.0, self.espera), self._fechar).start()

    def _vigiar(self, limite):
        if self._feito.wait(limite):
            return
        self._feito.set()
        self._gravar({"ok": False, "erro": f"a tela não carregou em {int(limite)} s", "log": self._log()})
        self._fechar()

    def _log(self):
        try:
            return list(self.nucleo.linhas_do_log())[-25:]
        except Exception:
            return []

    def encerrar(self, jeito):
        """A janela fechou. Se a tela nunca chegou a carregar, deixa registrado o porquê."""
        if self._feito.is_set():
            return
        self._feito.set()
        self._gravar({"ok": False, "erro": "a janela não abriu" if not jeito else "a janela fechou antes de a tela carregar",
                      "log": self._log()})


# ------------------------------------------------------------------ a atualização do próprio programa
def _chegada_da_versao_nova(opcoes) -> bool:
    """Este é o programa NOVO, que o antigo acabou de abrir no meio de uma atualização.

    Carrega o programa inteiro e só então dá o sinal de vida: é o que o antigo
    espera para fechar (sem o sinal, ele desfaz a troca e continua valendo).
    Depois espera o antigo terminar, para os dois não ficarem abertos juntos.
    False = não carregou; aí é melhor sair calado e deixar o antigo no lugar.
    """
    from . import atualizar
    if opcoes.sinal_de_vida:
        try:
            for parte in ("nucleo", "servidor", "janela"):
                importlib.import_module(f"{__package__}.{parte}")
        except Exception:
            return False
        atualizar.dar_sinal(opcoes.sinal_de_vida)
    if opcoes.esperar_pid:
        atualizar.esperar_processo(opcoes.esperar_pid)
    return True


def _trocar_ao_abrir(pastas, argv) -> bool:
    """Se já há uma versão nova baixada e conferida, troca antes de mostrar a tela.
    True = a versão nova abriu; este processo só precisa fechar."""
    from . import atualizar
    try:
        return atualizar.aplicar_ao_abrir(pastas, list(sys.argv[1:] if argv is None else argv))
    except Exception:  # atualização nunca pode impedir o programa de abrir
        return False


def _limpar_restos_da_troca(pastas):
    from . import atualizar
    try:
        atualizar.insistir_na_limpeza(atualizar.limpar(pastas))
    except Exception:
        pass


def _fechar_para_a_versao_nova(servidor):
    """A versão nova já está no lugar e aberta, esperando esta fechar."""
    if servidor.ao_pedir_fechar:
        threading.Timer(1.5, servidor.ao_pedir_fechar).start()  # a tela mostra "abrindo a versão nova"
    garantia = threading.Timer(15.0, os._exit, [0])             # a janela não fechou: fecha assim mesmo
    garantia.daemon = True
    garantia.start()


def _rodar(opcoes, argv=None) -> int:
    if opcoes.demo:
        from .demo import NucleoDemo
        pastas = Pastas(Path(tempfile.mkdtemp(prefix="lsgerador-demo-"))).criar()
        nucleo = NucleoDemo(pastas, Config(pastas.config), rapido=opcoes.rapido)
    else:
        from .nucleo import Nucleo
        pastas = Pastas(pasta_raiz()).criar()
        if not opcoes.atualizado_de and _trocar_ao_abrir(pastas, argv):
            return 0
        _limpar_restos_da_troca(pastas)
        nucleo = Nucleo(pastas, Config(pastas.config), atualizado_de=opcoes.atualizado_de)

    from . import janela
    from .servidor import Servidor

    servidor = Servidor(nucleo, porta=opcoes.porta).iniciar()
    nucleo.ao_reiniciar = lambda: _fechar_para_a_versao_nova(servidor)
    autoteste = _Autoteste(opcoes.autoteste, opcoes.autoteste_espera, nucleo, servidor) if opcoes.autoteste else None
    modo = (opcoes.janela or os.environ.get("LSGERADOR_JANELA", "")).strip().lower()
    if modo == "nenhuma":
        print(f"{NOME} no ar em {servidor.url_de_entrada()}", flush=True)
    nucleo.iniciar()
    if opcoes.demo and opcoes.autoteste_entrar:
        nucleo.entrar("demo", "demo")
    try:
        jeito = janela.abrir(nucleo, servidor, modo, log=nucleo.log)
    finally:
        nucleo.encerrar()
        servidor.parar()
    if autoteste:
        autoteste.encerrar(jeito)
        return 0 if autoteste.ok else 1
    if not jeito:
        _caixa_de_erro("Não consegui abrir a janela do Gerador.\n\n"
                       "Instale o Microsoft Edge (ou o “WebView2 Runtime”) e abra de novo.")
        return 1
    return 0


def main(argv=None) -> int:
    opcoes = _opcoes(argv)
    _preparar_windows()
    _abrir_sem_perguntar()
    if (opcoes.sinal_de_vida or opcoes.esperar_pid) and not _chegada_da_versao_nova(opcoes):
        return 1
    if not (opcoes.demo or opcoes.autoteste) and _ja_esta_aberto():
        return 0
    try:
        return _rodar(opcoes, argv)
    except KeyboardInterrupt:
        return 0
    except Exception:
        texto = traceback.format_exc()
        try:
            pasta_logs = Pastas(pasta_raiz()).logs
        except Exception:
            pasta_logs = None
        onde = _registrar_falha(pasta_logs, texto)
        _caixa_de_erro("O Gerador não conseguiu abrir.\n\n" + texto.strip().splitlines()[-1][:300]
                       + (f"\n\nOs detalhes ficaram em:\n{onde}" if onde else ""))
        return 1


if __name__ == "__main__":
    sys.exit(main())
