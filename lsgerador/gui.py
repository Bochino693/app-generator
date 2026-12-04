"""A tela do Gerador Lazer & Sport.

Nada aparece sem login: o programa abre na tela de entrar e só monta o
resto depois que o site aceita a conta (com a permissão do Gerador). A
identidade visual (cores, logo, botões) está em brand.py.

Páginas, depois de logado:
  Gerar          — monta o APK (TV Box) ou o EXE (Windows) de uma máquina.
  Máquinas       — a TABELA de seriais, vinda do site (todas as máquinas).
  Preparar PC    — baixa o necessário e compila a criptografia (1 vez).
  Histórico      — o que este PC já montou.
"""
from __future__ import annotations

import os
import queue
import subprocess
import threading
import traceback
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

from . import NOME, VERSAO
from . import brand as B
from .compilar import compilar_pool
from .config import Config, Pastas, caminho_problematico, pasta_raiz
from .ferramentas import Ferramentas
from .fonte import preparar_fonte
from .montar import Montador, Pedido, ler_historico
from .site import ErroSite, SemInternet, Site, versao_ok
from .util import Cancelado, ErroGerador, eh_windows, tamanho_legivel

COMBINACOES = [("3.6", "android"), ("3.6", "windows"), ("4.6.1", "android"), ("4.6.1", "windows")]


def _rotulo_plataforma(plataforma):
    return "APK · TV Box Android" if plataforma == "android" else "EXE · Windows"


def _curto(plataforma):
    return "APK" if plataforma == "android" else "EXE"


# =====================================================================  App
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{NOME} — {VERSAO}")
        self.geometry("1120x760")
        self.minsize(1000, 680)
        self.configure(bg=B.FUNDO)
        try:
            self.iconphoto(True, B.logo(self, "pequeno"))
        except tk.TclError:
            pass
        self.pastas = Pastas(pasta_raiz()).criar()
        self.conf = Config(self.pastas.config)
        self.site = Site(self.conf["site"], self.conf["token"])
        self.eu = None
        self.jogos = []
        self.fila = queue.Queue()
        self.cancelar = threading.Event()
        self.ocupado = False
        self.auto_carregar = True          # os testes desligam para não ir à rede
        self._buffer_log = []
        self._durante = None
        self.tela_login = None
        self.tela_app = None
        self.online = None                 # None = ainda não sei; True/False = última vez
        self.modo_offline = False          # abriu com os dados salvos (sem internet)
        self._offline_na_falha = False
        self.trava_fonte = threading.Lock()   # um download/extração de código por vez
        self._cancelar_sync = threading.Event()
        self._sync_thread = None

        estilo = ttk.Style(self)
        B.estilizar_ttk(estilo)
        self.option_add("*TCombobox*Listbox.background", B.ENTRADA)
        self.option_add("*TCombobox*Listbox.foreground", B.TEXTO)
        self.option_add("*TCombobox*Listbox.selectBackground", B.AZUL)
        self.option_add("*TCombobox*Listbox.selectForeground", B.BRANCO)

        self.container = tk.Frame(self, bg=B.FUNDO)
        self.container.pack(fill="both", expand=True)
        self.mostrar_login()

        self.after(100, self._ler_fila)
        self.after(350, self._inicio)

    # ---------------------------------------------------------- troca de telas
    def _limpar_container(self):
        for w in self.container.winfo_children():
            w.destroy()
        # os destinos de log/status somem junto com a tela
        self._status = None
        self._prog = None
        self._log = None
        self._btn_cancelar = None

    def mostrar_login(self):
        self._limpar_container()
        self.tela_app = None
        self.tela_login = TelaLogin(self.container, self)
        self.tela_login.pack(fill="both", expand=True)

    def mostrar_app(self):
        self._limpar_container()
        self.tela_login = None
        self.tela_app = TelaApp(self.container, self)
        self.tela_app.pack(fill="both", expand=True)
        if self._buffer_log:  # mostra o que já aconteceu, sem re-enfileirar
            self.tela_app.log.configure(state="normal")
            self.tela_app.log.insert("end", "\n".join(self._buffer_log[-200:]) + "\n")
            self.tela_app.log.see("end")
            self.tela_app.log.configure(state="disabled")

    def _inicio(self):
        problema = caminho_problematico(self.pastas.raiz)
        if problema:
            self.log(f"Aviso: a pasta do Gerador {problema}. A compilação pode falhar.")
        if not eh_windows():
            self.log("Aviso: este programa é para Windows; aqui só a parte do site funciona.")
        self.log(f"Pasta do Gerador: {self.pastas.raiz}")
        if self.conf["token"]:
            self.executar("Reconectando ao site", self._carregar_sessao, self._sessao_ok,
                          ao_falhar=self._sessao_falhou)

    # ---------------------------------------------------------- destinos de log/status
    def registrar_barra(self, status, prog, log, botao_cancelar):
        self._status = status
        self._prog = prog
        self._log = log
        self._btn_cancelar = botao_cancelar

    def log(self, texto):
        self.fila.put(("log", str(texto)))

    def progresso(self, etapa, feito=0, total=0):
        self.fila.put(("prog", etapa, feito, total))

    def _ler_fila(self):
        try:
            while True:
                msg = self.fila.get_nowait()
                if msg[0] == "log":
                    self._escrever_log(msg[1])
                elif msg[0] == "prog":
                    self._mostrar_prog(*msg[1:])
                elif msg[0] == "fim":
                    self._terminou(msg[1])
        except queue.Empty:
            pass
        self.after(100, self._ler_fila)

    def _escrever_log(self, texto):
        self._buffer_log.append(texto)
        if len(self._buffer_log) > 2000:
            self._buffer_log = self._buffer_log[-1500:]
        if getattr(self, "_log", None) is not None and self._log.winfo_exists():
            self._log.configure(state="normal")
            self._log.insert("end", texto + "\n")
            self._log.see("end")
            self._log.configure(state="disabled")

    def _mostrar_prog(self, etapa, feito, total):
        if getattr(self, "_status", None) is not None and self._status.winfo_exists():
            extra = ""
            if total and total > 10000:
                extra = f"  ·  {tamanho_legivel(feito)} de {tamanho_legivel(total)}"
            self._status.configure(text=etapa + extra)
        p = getattr(self, "_prog", None)
        if p is None or not p.winfo_exists():
            return
        if total:
            p.stop()
            p.configure(mode="determinate", maximum=total, value=feito)
        else:
            p.configure(mode="indeterminate")
            p.start(12)

    def definir_status(self, texto):
        if getattr(self, "_status", None) is not None and self._status.winfo_exists():
            self._status.configure(text=texto)

    # ---------------------------------------------------------- rodar em segundo plano
    def executar(self, titulo, func, ao_terminar=None, ao_falhar=None, durante=None):
        if self.ocupado:
            messagebox.showinfo(NOME, "Espere terminar o que está rodando (ou clique em Cancelar).")
            return
        self.ocupado = True
        self.cancelar.clear()
        self._durante = durante
        if durante:
            durante(True)
        if getattr(self, "_btn_cancelar", None) is not None and self._btn_cancelar.winfo_exists():
            self._btn_cancelar.ativar(True)
        self.progresso(titulo)
        self.log(f"=== {titulo} ===")

        def _rodar():
            fim = {"ok": ao_terminar, "falha": ao_falhar, "res": None, "erro": None,
                   "expirou": False, "offline": False}
            try:
                fim["res"] = func()
            except Cancelado:
                fim["erro"] = "Cancelado."
            except SemInternet as exc:
                fim["erro"] = str(exc)
                fim["offline"] = True
            except ErroSite as exc:
                fim["erro"] = str(exc)
                fim["expirou"] = exc.status == 401
            except ErroGerador as exc:
                fim["erro"] = str(exc)
            except Exception as exc:
                self.log(traceback.format_exc())
                fim["erro"] = f"Erro inesperado: {exc}"
            self.fila.put(("fim", fim))

        threading.Thread(target=_rodar, daemon=True).start()

    def _terminou(self, fim):
        self.ocupado = False
        if self._durante:
            try:
                self._durante(False)
            except tk.TclError:
                pass
        self._durante = None
        if getattr(self, "_btn_cancelar", None) is not None and self._btn_cancelar.winfo_exists():
            self._btn_cancelar.ativar(False)
        p = getattr(self, "_prog", None)
        if p is not None and p.winfo_exists():
            p.stop()
            p.configure(mode="determinate", value=0)
        erro = fim["erro"]
        self._offline_na_falha = bool(fim.get("offline"))
        if erro:
            if fim.get("offline"):
                self._definir_online(False)
            self.definir_status("Sem internet." if fim.get("offline") else "Parou.")
            self.log("✖ " + erro)
            if fim["expirou"]:
                self._esquecer_login()
            if fim["falha"]:
                fim["falha"](erro)
            elif erro != "Cancelado.":
                messagebox.showerror(NOME, erro)
            if fim["expirou"] and self.tela_login is None:
                self.mostrar_login()
        else:
            self._definir_online(True)
            self.definir_status("Pronto.")
            if fim["ok"]:
                fim["ok"](fim["res"])

    def cancelar_tarefa(self):
        if self.ocupado:
            self.cancelar.set()
            self.log("Cancelando...")

    def ferramentas(self):
        return Ferramentas(self.pastas, self.conf, log=self.log, progresso=self.progresso, cancelar=self.cancelar)

    # ---------------------------------------------------------- conta / login
    def _carregar_sessao(self):
        return self.site.eu(), self.site.jogos()

    def fazer_login(self, site_url, usuario, senha, durante=None, ao_falhar=None):
        def _entrar():
            site = Site(site_url)
            site.entrar(usuario, senha)
            try:
                eu = site.eu()
                jogos = site.jogos()
            except ErroSite:
                site.token = ""
                raise
            return site, eu, jogos, site_url, usuario

        def _ok(dados):
            site, eu, jogos, url, user = dados
            self.site = site
            self.conf["site"] = url
            self.conf["usuario"] = user
            self.conf["token"] = site.token
            self.conf.salvar()
            self._sessao_ok((eu, jogos))

        self.executar("Entrando no site", _entrar, _ok, ao_falhar=ao_falhar, durante=durante)

    def _sessao_ok(self, dados):
        eu, jogos = dados
        # Por enquanto SÓ superusuário entra (o site também exige isso).
        if not (eu or {}).get("superusuario"):
            self._esquecer_login()
            if self.tela_login is None:
                self.mostrar_login()
            if self.tela_login is not None:
                self.tela_login.mostrar_erro("Por enquanto só o superadministrador pode entrar no Gerador.")
            else:
                messagebox.showerror(NOME, "Por enquanto só o superadministrador pode entrar no Gerador.")
            return
        self.eu, self.jogos = eu, jogos
        self.online = True
        self.modo_offline = False
        # guarda pro app conseguir abrir offline da próxima vez
        try:
            self.conf["cache_eu"] = self.eu or {}
            self.conf["cache_jogos"] = self.jogos or []
            self.conf.salvar()
        except OSError:
            pass
        if self.tela_app is None:
            self.mostrar_app()
        else:
            self.tela_app.conta_mudou()
        self._definir_online(True)
        if not versao_ok(self.eu.get("versao_minima_app", "0")):
            if messagebox.askyesno(NOME, "Saiu uma versão nova do Gerador e esta não funciona mais com o "
                                         "site. Abrir a página para baixar?"):
                webbrowser.open(self.eu.get("link_app") or self.conf["site"])
        if not self.eu.get("chave_configurada"):
            self.log("Aviso: o site ainda não tem a chave da criptografia (GERADOR_CHAVE_CRIPTO).")
        if not self.eu.get("github_configurado"):
            self.log("Aviso: o site não tem o token do GitHub: só repositório público vai baixar.")
        self.tela_app.pronto()
        self.sincronizar_jogos()

    def _sessao_falhou(self, erro):
        # Sem internet NÃO é motivo para deslogar: o login continua valendo.
        if self._offline_na_falha:
            self._definir_online(False)
            if self.conf["token"] and self.conf["cache_eu"]:
                self.log("Sem internet: abrindo com os dados salvos (modo offline).")
                self._abrir_offline()
            else:
                if self.tela_login is None:
                    self.mostrar_login()
                if self.tela_login is not None:
                    self.tela_login.mostrar_erro("Sem internet. Conecte e tente entrar.")
            return
        # erro de verdade (login expirado/inválido): aí sim esquece
        if self.site.token:
            messagebox.showwarning(NOME, f"Não consegui falar com o site agora:\n\n{erro}\n\n"
                                         "Confira a internet e entre de novo.")
        self._esquecer_login()
        if self.tela_login is None:
            self.mostrar_login()

    def _abrir_offline(self):
        """Abre o app usando a conta e os jogos salvos (sem rede)."""
        cache = dict(self.conf["cache_eu"] or {})
        if not cache.get("superusuario"):  # só superusuário entra, mesmo pelo cache
            if self.tela_login is None:
                self.mostrar_login()
            if self.tela_login is not None:
                self.tela_login.mostrar_erro("Sem internet. O login do Gerador precisa de conexão.")
            return
        self.eu = cache
        self.jogos = list(self.conf["cache_jogos"] or [])
        self.modo_offline = True
        self.online = False
        if self.tela_app is None:
            self.mostrar_app()
        else:
            self.tela_app.conta_mudou()
        self.tela_app.pronto()
        self._definir_online(False)

    # ---------------------------------------------------------- sincronização automática dos jogos
    def sincronizar_jogos(self):
        """Baixa/atualiza o código de todas as variantes em segundo plano.

        Roda sozinha ao entrar (e a cada reconexão) para os jogos nunca
        ficarem desatualizados. O cache é por commit: o que já está atual
        não baixa nada. Não trava a tela (não usa 'ocupado') e cede a vez
        ao montar pela trava_fonte.
        """
        if not self.auto_carregar or self.modo_offline or not self.site.token:
            return
        if self._sync_thread is not None and self._sync_thread.is_alive():
            return
        variantes = [v for j in (self.jogos or []) for v in j.get("variantes", [])]
        if not variantes:
            return
        self._cancelar_sync.clear()

        def _trabalho():
            self.log("Sincronizando os jogos em segundo plano (para nunca ficarem desatualizados)…")
            feitos = 0
            for v in variantes:
                if self._cancelar_sync.is_set():
                    return
                try:
                    with self.trava_fonte:
                        if self._cancelar_sync.is_set():
                            return
                        preparar_fonte(self.site, v, self.pastas, self.log, cancelar=self._cancelar_sync)
                    feitos += 1
                except Cancelado:
                    return
                except SemInternet:
                    self.log("Sincronização pausada: sem internet. Tento de novo na próxima conexão.")
                    return
                except Exception as exc:  # um jogo com problema não pode parar os outros
                    self.log(f"Sincronização de “{v.get('nome', v.get('id', '?'))}” falhou: {exc}")
            self.log(f"Jogos sincronizados ({feitos}/{len(variantes)}).")

        self._sync_thread = threading.Thread(target=_trabalho, daemon=True)
        self._sync_thread.start()

    def parar_sincronizacao(self):
        self._cancelar_sync.set()

    def reconectar(self):
        """Tenta falar com o site de novo (botão da faixa 'sem internet')."""
        if not self.conf["token"]:
            self.mostrar_login()
            return
        self.executar("Reconectando ao site", self._carregar_sessao, self._sessao_ok,
                      ao_falhar=self._sessao_falhou)

    def _definir_online(self, ligado: bool):
        self.online = bool(ligado)
        if ligado:
            self.modo_offline = False
        for tela in (self.tela_app, self.tela_login):
            if tela is not None and hasattr(tela, "definir_online"):
                try:
                    tela.definir_online(bool(ligado))
                except tk.TclError:
                    pass

    def _esquecer_login(self):
        self.parar_sincronizacao()
        self.site.token = ""
        self.conf["token"] = ""
        self.conf.salvar()
        self.eu, self.jogos = None, []
        self.modo_offline = False

    def sair(self):
        if not messagebox.askyesno(NOME, "Sair da conta neste PC?"):
            return
        try:
            self.site.sair()
        except ErroSite:
            pass
        self._esquecer_login()
        self.mostrar_login()

    # ---------------------------------------------------------- utilidades
    def abrir_pasta(self, pasta, selecionar=None):
        try:
            if eh_windows():
                if selecionar and Path(selecionar).exists():
                    subprocess.Popen(["explorer", "/select,", str(selecionar)])
                else:
                    os.startfile(str(pasta))  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", str(pasta)])
        except OSError as exc:
            messagebox.showerror(NOME, f"Não consegui abrir a pasta: {exc}")


# =====================================================================  Login
class TelaLogin(tk.Frame):
    def __init__(self, pai, app: App):
        super().__init__(pai, bg=B.FUNDO)
        self.app = app
        # faixa lateral decorada à esquerda, formulário à direita
        faixa = tk.Frame(self, bg=B.NAVY, width=420)
        faixa.pack(side="left", fill="y")
        faixa.pack_propagate(False)
        miolo = tk.Frame(faixa, bg=B.NAVY)
        miolo.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(miolo, image=B.logo(self, "grande"), bg=B.NAVY).pack()
        tk.Label(miolo, text="Gerador", bg=B.NAVY, fg=B.BRANCO, font=B.fonte(30, "bold")).pack(pady=(14, 0))
        tk.Label(miolo, text="Lazer & Sport", bg=B.NAVY, fg=B.CIANO, font=B.fonte(15, "bold")).pack()
        tk.Label(miolo, text="Monta o APK (TV Box) e o EXE (Windows)\nde cada máquina, com serial e criptografia.",
                 bg=B.NAVY, fg="#cfe0ff", font=B.fonte(10), justify="center").pack(pady=(16, 0))

        direita = tk.Frame(self, bg=B.FUNDO)
        direita.pack(side="left", fill="both", expand=True)
        caixa = tk.Frame(direita, bg=B.FUNDO)
        caixa.place(relx=0.5, rely=0.5, anchor="center", width=380)
        tk.Label(caixa, text="Entrar", bg=B.FUNDO, fg=B.TEXTO, font=B.fonte(22, "bold")).pack(anchor="w")
        tk.Label(caixa, text="Use o seu login do site da Lazer & Sport.", bg=B.FUNDO, fg=B.SUAVE,
                 font=B.fonte(10)).pack(anchor="w", pady=(2, 18))

        self.campos = {}
        for rotulo, chave, oculto, valor in [
            ("Site", "site", False, self.app.conf["site"]),
            ("Usuário ou e-mail", "usuario", False, self.app.conf["usuario"]),
            ("Senha", "senha", True, ""),
        ]:
            tk.Label(caixa, text=rotulo.upper(), bg=B.FUNDO, fg=B.APAGADO,
                     font=B.fonte(8, "bold")).pack(anchor="w", pady=(10, 3))
            ent = ttk.Entry(caixa, style="LS.TEntry", show="•" if oculto else "", font=B.fonte(11))
            ent.insert(0, valor)
            ent.pack(fill="x", ipady=3)
            ent.bind("<Return>", lambda e: self._entrar())
            self.campos[chave] = ent

        self.lbl_erro = tk.Label(caixa, text="", bg=B.FUNDO, fg=B.VERMELHO, font=B.fonte(9),
                                 wraplength=360, justify="left")
        self.lbl_erro.pack(anchor="w", pady=(12, 0))
        self.btn = B.BotaoPill(caixa, "Entrar", comando=self._entrar, tipo="primario", largura=360, altura=46,
                               fundo=B.FUNDO)
        self.btn.pack(fill="x", pady=(10, 0))
        tk.Label(caixa, text="Precisa ser o dono ou ter a permissão “Pode usar o Gerador de APK”.",
                 bg=B.FUNDO, fg=B.APAGADO, font=B.fonte(8), wraplength=360, justify="left").pack(anchor="w", pady=(14, 0))

        # a barra invisível só para o App ter onde escrever status/progresso durante o login
        self.lbl_status = tk.Label(caixa, text="", bg=B.FUNDO, fg=B.SUAVE, font=B.fonte(9))
        self.lbl_status.pack(anchor="w", pady=(10, 0))
        self.lbl_conn = tk.Label(caixa, text="", bg=B.FUNDO, fg=B.VERMELHO, font=B.fonte(9, "bold"))
        self.lbl_conn.pack(anchor="w")
        self.prog = ttk.Progressbar(caixa, style="LS.Horizontal.TProgressbar", mode="determinate")
        self.prog.pack(fill="x", pady=(6, 0))
        self.app.registrar_barra(self.lbl_status, self.prog, None, None)

        (self.campos["usuario"] if not self.campos["usuario"].get() else self.campos["senha"]).focus_set()

    def _entrar(self):
        site = self.campos["site"].get().strip() or self.app.conf["site"]
        usuario = self.campos["usuario"].get().strip()
        senha = self.campos["senha"].get()
        self.lbl_erro.configure(text="")
        if not usuario or not senha:
            self.lbl_erro.configure(text="Preencha usuário e senha.")
            return
        self.app.fazer_login(site, usuario, senha, ao_falhar=self._falhou,
                             durante=lambda ocupado: self.btn.ativar(not ocupado))

    def _falhou(self, erro):
        if self.app._offline_na_falha:
            self.mostrar_erro("O login precisa de internet. Conecte e tente de novo.")
        else:
            self.mostrar_erro(erro)

    def mostrar_erro(self, texto):
        if self.lbl_erro.winfo_exists():
            self.lbl_erro.configure(text=texto)

    def definir_online(self, ligado):
        if self.lbl_conn.winfo_exists():
            self.lbl_conn.configure(text="" if ligado else "● Sem internet",
                                    fg=B.VERMELHO)


# =====================================================================  App logado
NAV = [("gerar", "Gerar"), ("maquinas", "Máquinas"), ("preparar", "Preparar este PC"), ("historico", "Histórico")]


class TelaApp(tk.Frame):
    def __init__(self, pai, app: App):
        super().__init__(pai, bg=B.FUNDO)
        self.app = app
        self._paginas = {}
        self._itens_nav = {}
        self.pagina_atual = None

        self._barra_lateral()
        direita = tk.Frame(self, bg=B.FUNDO)
        direita.pack(side="left", fill="both", expand=True)

        # faixa "sem internet" (fica escondida; definir_online mostra/esconde)
        self.banner = tk.Frame(direita, bg="#3a1d1d")
        tk.Label(self.banner, text="●", bg="#3a1d1d", fg=B.VERMELHO, font=B.fonte(10, "bold")).pack(side="left", padx=(16, 6), pady=6)
        tk.Label(self.banner, text="Sem internet — mostrando o que está salvo. Gerar e baixar precisam de conexão.",
                 bg="#3a1d1d", fg="#ffd9d9", font=B.fonte(9)).pack(side="left", pady=6)
        B.BotaoPill(self.banner, "Tentar reconectar", comando=self.app.reconectar, tipo="secundario",
                    altura=30, fundo="#3a1d1d").pack(side="right", padx=12, pady=5)

        self.topo = tk.Frame(direita, bg=B.FUNDO, height=70)
        self.topo.pack(fill="x")
        self.topo.pack_propagate(False)
        self.lbl_titulo = tk.Label(self.topo, text="", bg=B.FUNDO, fg=B.TEXTO, font=B.fonte(18, "bold"))
        self.lbl_titulo.pack(side="left", padx=28, pady=(16, 0), anchor="w")

        self.area = tk.Frame(direita, bg=B.FUNDO)
        self.area.pack(fill="both", expand=True, padx=20)
        self._barra_inferior(direita)

        self.ir_para("gerar")

    # ---- barra lateral ----
    def _barra_lateral(self):
        lado = tk.Frame(self, bg=B.PAINEL, width=236)
        lado.pack(side="left", fill="y")
        lado.pack_propagate(False)
        topo = tk.Frame(lado, bg=B.PAINEL)
        topo.pack(fill="x", padx=18, pady=(20, 18))
        tk.Label(topo, image=B.logo(self, "medio"), bg=B.PAINEL).pack(side="left")
        txt = tk.Frame(topo, bg=B.PAINEL)
        txt.pack(side="left", padx=10)
        tk.Label(txt, text="Gerador", bg=B.PAINEL, fg=B.TEXTO, font=B.fonte(13, "bold")).pack(anchor="w")
        tk.Label(txt, text="Lazer & Sport", bg=B.PAINEL, fg=B.CIANO, font=B.fonte(9, "bold")).pack(anchor="w")

        tk.Frame(lado, bg=B.BORDA, height=1).pack(fill="x", padx=14, pady=(0, 8))
        for chave, rotulo in NAV:
            self._item_nav(lado, chave, rotulo)

        rodape = tk.Frame(lado, bg=B.PAINEL)
        rodape.pack(side="bottom", fill="x", padx=14, pady=14)
        self.lbl_conn = tk.Label(rodape, text="● Online", bg=B.PAINEL, fg=B.VERDE, font=B.fonte(9, "bold"))
        self.lbl_conn.pack(anchor="w", pady=(0, 6))
        self.lbl_conta = tk.Label(rodape, text="", bg=B.PAINEL, fg=B.SUAVE, font=B.fonte(9),
                                  wraplength=200, justify="left")
        self.lbl_conta.pack(anchor="w", pady=(0, 8))
        B.BotaoPill(rodape, "Sair", comando=self.app.sair, tipo="secundario", largura=200, altura=38,
                    fundo=B.PAINEL).pack()
        tk.Label(rodape, text=f"versão {VERSAO}", bg=B.PAINEL, fg=B.APAGADO, font=B.fonte(8)).pack(anchor="w", pady=(10, 0))

    def _item_nav(self, pai, chave, rotulo):
        linha = tk.Frame(pai, bg=B.PAINEL, cursor="hand2")
        linha.pack(fill="x")
        barra = tk.Frame(linha, bg=B.PAINEL, width=3)
        barra.pack(side="left", fill="y")
        lab = tk.Label(linha, text=rotulo, bg=B.PAINEL, fg=B.SUAVE, font=B.fonte(11, "bold"),
                       anchor="w", padx=16, pady=12)
        lab.pack(side="left", fill="x", expand=True)
        for w in (linha, lab, barra):
            w.bind("<Button-1>", lambda e, c=chave: self.ir_para(c))
            w.bind("<Enter>", lambda e, c=chave: self._hover_nav(c, True))
            w.bind("<Leave>", lambda e, c=chave: self._hover_nav(c, False))
        self._itens_nav[chave] = (linha, lab, barra)

    def _hover_nav(self, chave, dentro):
        if chave == self.pagina_atual:
            return
        linha, lab, barra = self._itens_nav[chave]
        cor = B.CARTAO if dentro else B.PAINEL
        linha.configure(bg=cor)
        lab.configure(bg=cor, fg=B.TEXTO if dentro else B.SUAVE)

    def _pintar_nav(self):
        for chave, (linha, lab, barra) in self._itens_nav.items():
            ativo = chave == self.pagina_atual
            linha.configure(bg=B.CARTAO if ativo else B.PAINEL)
            lab.configure(bg=B.CARTAO if ativo else B.PAINEL, fg=B.BRANCO if ativo else B.SUAVE)
            barra.configure(bg=B.AZUL if ativo else B.PAINEL)

    # ---- barra inferior (status + progresso + log) ----
    def _barra_inferior(self, pai):
        barra = tk.Frame(pai, bg=B.PAINEL)
        barra.pack(fill="x", side="bottom")
        linha = tk.Frame(barra, bg=B.PAINEL)
        linha.pack(fill="x", padx=20, pady=8)
        self.lbl_status = tk.Label(linha, text="Pronto.", bg=B.PAINEL, fg=B.SUAVE, font=B.fonte(9))
        self.lbl_status.pack(side="left")
        self.btn_cancelar = B.BotaoPill(linha, "Cancelar", comando=self.app.cancelar_tarefa, tipo="perigo",
                                        largura=110, altura=32, fundo=B.PAINEL)
        self.btn_cancelar.ativar(False)
        self.btn_cancelar.pack(side="right")
        self.btn_detalhes = tk.Label(linha, text="Ver detalhes ▾", bg=B.PAINEL, fg=B.SUAVE,
                                     font=B.fonte(9), cursor="hand2")
        self.btn_detalhes.pack(side="right", padx=12)
        self.btn_detalhes.bind("<Button-1>", lambda e: self._alternar_log())
        self.prog = ttk.Progressbar(barra, style="LS.Horizontal.TProgressbar", mode="determinate")
        self.prog.pack(fill="x", padx=20, pady=(0, 2))
        self.quadro_log = tk.Frame(barra, bg=B.PAINEL)
        self.log = tk.Text(self.quadro_log, height=8, bg="#060d22", fg="#aebbd6", relief="flat", bd=0,
                           font=(B.MONO, 9), wrap="word", insertbackground=B.BRANCO)
        self.log.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        self.log.configure(state="disabled")
        self._log_aberto = False
        self.app.registrar_barra(self.lbl_status, self.prog, self.log, self.btn_cancelar)

    def _alternar_log(self):
        self._log_aberto = not self._log_aberto
        if self._log_aberto:
            self.quadro_log.pack(fill="both")
            self.btn_detalhes.configure(text="Esconder detalhes ▴")
        else:
            self.quadro_log.pack_forget()
            self.btn_detalhes.configure(text="Ver detalhes ▾")

    # ---- navegação entre páginas ----
    def ir_para(self, chave):
        if self.pagina_atual == chave and chave in self._paginas:
            return
        self.pagina_atual = chave
        self._pintar_nav()
        for pag in self._paginas.values():
            pag.frame.pack_forget()
        if chave not in self._paginas:
            classe = {"gerar": PaginaGerar, "maquinas": PaginaMaquinas,
                      "preparar": PaginaPreparar, "historico": PaginaHistorico}[chave]
            self._paginas[chave] = classe(self.area, self.app, self)
        pag = self._paginas[chave]
        pag.frame.pack(fill="both", expand=True)
        self.lbl_titulo.configure(text=pag.titulo)
        pag.ao_mostrar()

    def conta_mudou(self):
        nome = (self.app.eu or {}).get("nome") or (self.app.eu or {}).get("usuario") or ""
        self.lbl_conta.configure(text=f"Conectado como\n{nome}")

    def pronto(self):
        self.conta_mudou()
        if "gerar" in self._paginas:
            self._paginas["gerar"].preencher_jogos()
        else:
            self.ir_para("gerar")

    def definir_online(self, ligado):
        if self.lbl_conn.winfo_exists():
            self.lbl_conn.configure(text="● Online" if ligado else "● Sem internet",
                                    fg=B.VERDE if ligado else B.VERMELHO)
        if not self.banner.winfo_exists():
            return
        if ligado:
            self.banner.pack_forget()
        else:
            self.banner.pack(fill="x", before=self.topo)


# =====================================================================  Páginas
class _Pagina:
    titulo = ""

    def __init__(self, area, app: App, tela: TelaApp):
        self.app = app
        self.tela = tela
        self.frame = tk.Frame(area, bg=B.FUNDO)
        self.construir()

    def construir(self):
        ...

    def ao_mostrar(self):
        ...

    def rolagem(self):
        """Uma área rolável (para páginas altas). Devolve o frame de conteúdo."""
        canvas = tk.Canvas(self.frame, bg=B.FUNDO, highlightthickness=0)
        barra = ttk.Scrollbar(self.frame, orient="vertical", command=canvas.yview)
        interno = tk.Frame(canvas, bg=B.FUNDO)
        interno.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        jan = canvas.create_window((0, 0), window=interno, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(jan, width=e.width))
        canvas.configure(yscrollcommand=barra.set)
        canvas.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))
        return interno


# ----------------------------------------------------------------- Gerar
class PaginaGerar(_Pagina):
    titulo = "Gerar o jogo de uma máquina"

    def construir(self):
        corpo = self.rolagem()
        corpo.configure(padx=4)

        c1 = B.Cartao(corpo, "Jogo e versão", "Escolha o jogo e se é APK (TV Box) ou EXE (Windows).")
        c1.pack(fill="x", pady=(8, 0))
        interno = tk.Frame(c1, bg=B.CARTAO)
        interno.pack(fill="x", padx=18, pady=14)
        interno.columnconfigure(1, weight=1)
        tk.Label(interno, text="Jogo", bg=B.CARTAO, fg=B.SUAVE, font=B.fonte(9)).grid(row=0, column=0, sticky="w")
        self.cb_jogo = ttk.Combobox(interno, state="readonly", style="LS.TCombobox", font=B.fonte(10))
        self.cb_jogo.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=4)
        self.cb_jogo.bind("<<ComboboxSelected>>", lambda e: self._escolheu_jogo())
        tk.Label(interno, text="Versão", bg=B.CARTAO, fg=B.SUAVE, font=B.fonte(9)).grid(row=1, column=0, sticky="w")
        self.cb_variante = ttk.Combobox(interno, state="readonly", style="LS.TCombobox", font=B.fonte(10))
        self.cb_variante.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=4)
        self.cb_variante.bind("<<ComboboxSelected>>", lambda e: self._escolheu_variante())
        self.lbl_info = tk.Label(interno, text="", bg=B.CARTAO, fg=B.CIANO, font=B.fonte(9), anchor="w")
        self.lbl_info.grid(row=2, column=1, sticky="w", padx=(12, 0), pady=(4, 0))

        c2 = B.Cartao(corpo, "Qual máquina")
        c2.pack(fill="x", pady=(12, 0))
        wrap2 = tk.Frame(c2, bg=B.CARTAO)
        wrap2.pack(fill="x", padx=18, pady=14)
        self.seg = B.Segmentado(wrap2, [("nova", "Máquina NOVA"), ("existe", "Já existe")],
                                comando=self._mudou_modo, valor="nova")
        self.seg.pack(fill="x")
        self.area_campos = tk.Frame(wrap2, bg=B.CARTAO)
        self.area_campos.pack(fill="x", pady=(12, 0))
        self._campos_nova()

        c3 = B.Cartao(corpo, "Opções")
        c3.pack(fill="x", pady=(12, 0))
        wrap3 = tk.Frame(c3, bg=B.CARTAO)
        wrap3.pack(fill="x", padx=18, pady=14)
        linha_cripto = tk.Frame(wrap3, bg=B.CARTAO)
        linha_cripto.pack(fill="x")
        self.alt_cripto = B.Alternador(linha_cripto, ligado=True, comando=lambda v: self._atualizar_cripto(),
                                       fundo=B.CARTAO)
        self.alt_cripto.pack(side="left")
        texto_c = tk.Frame(linha_cripto, bg=B.CARTAO)
        texto_c.pack(side="left", padx=12)
        tk.Label(texto_c, text="Criptografar o jogo", bg=B.CARTAO, fg=B.TEXTO,
                 font=B.fonte(10, "bold")).pack(anchor="w")
        self.lbl_cripto = tk.Label(texto_c, text="", bg=B.CARTAO, fg=B.SUAVE, font=B.fonte(9),
                                   wraplength=560, justify="left")
        self.lbl_cripto.pack(anchor="w")

        linha_modo = tk.Frame(wrap3, bg=B.CARTAO)
        linha_modo.pack(fill="x", pady=(14, 0))
        tk.Label(linha_modo, text="Chave de criptografia", bg=B.CARTAO, fg=B.SUAVE,
                 font=B.fonte(9)).pack(anchor="w")
        modo_ini = self.app.conf["modo_chave"] if self.app.conf["modo_chave"] in ("pool", "unica") else "pool"
        self.seg_modo = B.Segmentado(linha_modo, [("pool", "Rápida (pool)"), ("unica", "Única (recompila)")],
                                     comando=lambda c: self._atualizar_cripto(), valor=modo_ini)
        self.seg_modo.pack(fill="x", pady=(4, 0))

        linha_saida = tk.Frame(wrap3, bg=B.CARTAO)
        linha_saida.pack(fill="x", pady=(14, 0))
        tk.Label(linha_saida, text="Salvar em", bg=B.CARTAO, fg=B.SUAVE, font=B.fonte(9)).pack(side="left")
        self.ent_saida = ttk.Entry(linha_saida, style="LS.TEntry", font=B.fonte(10))
        self.ent_saida.insert(0, str(self.app.conf.pasta_de_saida()))
        self.ent_saida.pack(side="left", fill="x", expand=True, padx=10)
        B.BotaoPill(linha_saida, "Escolher", comando=self._escolher_saida, tipo="secundario",
                    altura=36, fundo=B.CARTAO).pack(side="left")

        rodape = tk.Frame(corpo, bg=B.FUNDO)
        rodape.pack(fill="x", pady=16)
        self.btn_gerar = B.BotaoPill(rodape, "GERAR", comando=self._gerar, tipo="sucesso", largura=220, altura=52)
        self.btn_gerar.pack(side="left")
        self.cartao_result = tk.Frame(rodape, bg=B.CARTAO, highlightthickness=1, highlightbackground=B.VERDE)
        self.lbl_result = tk.Label(self.cartao_result, text="", bg=B.CARTAO, fg=B.TEXTO,
                                   font=B.fonte(10), justify="left")
        self.lbl_result.pack(side="left", padx=14, pady=10)
        self.botoes_result = tk.Frame(self.cartao_result, bg=B.CARTAO)
        self.botoes_result.pack(side="left", padx=(0, 12))

        self._jogos_v = []
        self.ultimo = None

    def _campos_nova(self):
        for w in self.area_campos.winfo_children():
            w.destroy()
        self.area_campos.columnconfigure(1, weight=1)
        tk.Label(self.area_campos, text="Estabelecimento", bg=B.CARTAO, fg=B.SUAVE,
                 font=B.fonte(9)).grid(row=0, column=0, sticky="w", pady=4)
        self.ent_estab = ttk.Entry(self.area_campos, style="LS.TEntry", font=B.fonte(10))
        self.ent_estab.insert(0, self.app.conf["ultimo_estabelecimento"])
        self.ent_estab.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=4)
        tk.Label(self.area_campos, text="Apelido (opcional)", bg=B.CARTAO, fg=B.SUAVE,
                 font=B.fonte(9)).grid(row=1, column=0, sticky="w", pady=4)
        self.ent_apelido = ttk.Entry(self.area_campos, style="LS.TEntry", font=B.fonte(10))
        self.ent_apelido.grid(row=1, column=1, sticky="ew", padx=(12, 0), pady=4)

    def _campos_existe(self):
        for w in self.area_campos.winfo_children():
            w.destroy()
        self.area_campos.columnconfigure(1, weight=1)
        tk.Label(self.area_campos, text="Serial ou Nº da máquina", bg=B.CARTAO, fg=B.SUAVE,
                 font=B.fonte(9)).grid(row=0, column=0, sticky="w", pady=4)
        self.ent_busca = ttk.Entry(self.area_campos, style="LS.TEntry", font=B.fonte(11, "bold"))
        self.ent_busca.grid(row=0, column=1, sticky="ew", padx=(12, 0), pady=4)

    def _mudou_modo(self, chave):
        if chave == "nova":
            self._campos_nova()
        else:
            self._campos_existe()

    # dados
    def preencher_jogos(self):
        self._jogos_v = [j for j in self.app.jogos if j.get("variantes")]
        self.cb_jogo.configure(values=[j["titulo"] for j in self._jogos_v])
        if not self._jogos_v:
            return
        alvo = next((i for i, j in enumerate(self._jogos_v) if j["slug"] == self.app.conf["ultimo_jogo"]), 0)
        self.cb_jogo.current(alvo)
        self._escolheu_jogo()

    def _jogo(self):
        i = self.cb_jogo.current()
        return self._jogos_v[i] if 0 <= i < len(self._jogos_v) else None

    def _variante(self):
        jogo = self._jogo()
        i = self.cb_variante.current()
        return jogo["variantes"][i] if jogo and 0 <= i < len(jogo["variantes"]) else None

    def _escolheu_jogo(self):
        jogo = self._jogo()
        if not jogo:
            return
        self.cb_variante.configure(values=[f"[{_curto(v['plataforma'])}]  {v['nome']}" for v in jogo["variantes"]])
        alvo = next((i for i, v in enumerate(jogo["variantes"]) if v["id"] == self.app.conf["ultima_variante"]), 0)
        self.cb_variante.current(alvo)
        self._escolheu_variante()

    def _escolheu_variante(self):
        v = self._variante()
        if not v:
            return
        self.lbl_info.configure(text=f"Godot {v['motor']} · {_rotulo_plataforma(v['plataforma'])} · "
                                     f"{v.get('aparelho', '')} · código: {v['repo']}")
        self.btn_gerar.definir_texto(f"GERAR {_curto(v['plataforma'])}")
        self._atualizar_cripto()

    def _atualizar_cripto(self):
        v = self._variante()
        if not v:
            return
        if not self.alt_cripto.valor():
            self.lbl_cripto.configure(text="⚠ Sem criptografia o código do jogo pode ser lido por quem abrir o arquivo.",
                                      fg=B.AMARELO)
            return
        if self.seg_modo.valor == "unica":
            self.lbl_cripto.configure(text="🔒 Chave ÚNICA desta máquina: o motor é recompilado nesta montagem "
                                           "(mais seguro, demora alguns minutos).", fg=B.CIANO)
            return
        fer = Ferramentas(self.app.pastas, self.app.conf)
        n = len(fer.digitais_compiladas(v["motor"], v["plataforma"]))
        if n == 0:
            self.lbl_cripto.configure(text=f"✖ Falta compilar o pool de criptografia do Godot {v['motor']} — "
                                           f"{_curto(v['plataforma'])} (aba Preparar este PC).", fg=B.VERMELHO)
        else:
            self.lbl_cripto.configure(text=f"✔ Pool pronto ({n} chave(s)). Cada máquina usa uma chave diferente.",
                                      fg=B.VERDE)

    def _escolher_saida(self):
        pasta = filedialog.askdirectory(initialdir=self.ent_saida.get() or str(Path.home()))
        if pasta:
            self.ent_saida.delete(0, "end")
            self.ent_saida.insert(0, pasta)

    def ao_mostrar(self):
        if self._jogos_v:
            self._atualizar_cripto()

    def _gerar(self):
        if not self.app.site.token:
            self.app.mostrar_login()
            return
        if self.app.online is False:
            if messagebox.askyesno(NOME, "Sem internet.\n\nPara montar, o app precisa registrar o serial e "
                                         "baixar o código do jogo — isso precisa de conexão.\n\n"
                                         "Tentar reconectar agora?"):
                self.app.reconectar()
            return
        jogo, v = self._jogo(), self._variante()
        if not jogo or not v:
            messagebox.showwarning(NOME, "Escolha o jogo e a versão.")
            return
        nova = self.seg.valor == "nova"
        estab = self.ent_estab.get().strip() if nova else ""
        busca = "" if nova else self.ent_busca.get().strip()
        if nova and not estab:
            messagebox.showwarning(NOME, "Digite o nome do estabelecimento.")
            return
        if not nova and not busca:
            messagebox.showwarning(NOME, "Digite o serial ou o Nº da máquina.")
            return
        cripto = self.alt_cripto.valor()
        modo_chave = self.seg_modo.valor
        if not cripto and not messagebox.askyesno(NOME, "Montar SEM criptografia? O código do jogo fica legível. "
                                                        "Use só em emergência."):
            return
        if cripto and modo_chave == "unica" and not messagebox.askyesno(
                NOME, "Chave ÚNICA desta máquina: o motor do Godot será RECOMPILADO só para ela "
                      "(mais seguro, mas leva alguns minutos). Continuar?"):
            return
        if nova and not messagebox.askyesno(NOME, f"Criar máquina NOVA de “{jogo['titulo']}” em “{estab}” e montar o "
                                                  f"{_curto(v['plataforma'])}?"):
            return
        self.app.conf["ultimo_jogo"] = jogo["slug"]
        self.app.conf["ultima_variante"] = v["id"]
        self.app.conf["modo_chave"] = modo_chave
        if nova:
            self.app.conf["ultimo_estabelecimento"] = estab
        self.app.conf["pasta_saida"] = self.ent_saida.get().strip()
        self.app.conf.salvar()
        pedido = Pedido(variante=v, jogo=jogo["slug"], nova=nova, estabelecimento=estab,
                        apelido=self.ent_apelido.get().strip() if nova else "", busca=busca, criptografar=cripto,
                        modo_chave=modo_chave,
                        pasta_saida=Path(self.ent_saida.get().strip()) if self.ent_saida.get().strip() else None)
        self._mostrar_result(None)

        def _tarefa():
            montador = Montador(self.app.site, self.app.ferramentas(), self.app.pastas, self.app.conf,
                                log=self.app.log, progresso=self.app.progresso, cancelar=self.app.cancelar,
                                trava_fonte=self.app.trava_fonte)
            return montador.montar(pedido)

        self.app.executar(f"Montando {v['nome']}", _tarefa, self._mostrar_result,
                          durante=lambda ocupado: self.btn_gerar.ativar(not ocupado))

    def _mostrar_result(self, res):
        self.ultimo = res
        for w in self.botoes_result.winfo_children():
            w.destroy()
        if not res:
            self.cartao_result.pack_forget()
            return
        num = f"Nº {int(res.numero):04d}" if res.numero else "sem Nº"
        cadeado = "🔒 criptografado" if res.criptografado else "⚠ SEM criptografia"
        self.lbl_result.configure(text=f"✔ {num}  ·  {res.serial}  ·  {cadeado}\n{res.arquivo.name}")
        B.BotaoPill(self.botoes_result, "Abrir pasta", comando=lambda: self.app.abrir_pasta(
            res.arquivo.parent, res.arquivo), tipo="secundario", altura=34, fundo=B.CARTAO).pack(side="top", pady=2)
        B.BotaoPill(self.botoes_result, "Copiar serial", comando=lambda: self._copiar(res.serial),
                    tipo="secundario", altura=34, fundo=B.CARTAO).pack(side="top", pady=2)
        self.cartao_result.pack(side="left", fill="x", expand=True, padx=(16, 0))
        for aviso in res.avisos:
            self.app.log("⚠ " + aviso)
        if "maquinas" in self.tela._paginas:
            self.tela._paginas["maquinas"].marcar_para_recarregar()
        messagebox.showinfo(NOME, f"Pronto!\n\n{num} — serial {res.serial}\n{res.arquivo}\n\n"
                                  f"ESCREVA o {num} dentro da máquina.")

    def _copiar(self, serial):
        self.app.clipboard_clear()
        self.app.clipboard_append(serial)
        self.app.definir_status("Serial copiado.")


# ----------------------------------------------------------------- Máquinas (tabela)
class PaginaMaquinas(_Pagina):
    titulo = "Máquinas e seriais"

    def construir(self):
        topo = tk.Frame(self.frame, bg=B.FUNDO)
        topo.pack(fill="x", pady=(10, 8))
        tk.Label(topo, text="Todas as máquinas registradas no site. Cada máquina tem um serial único.",
                 bg=B.FUNDO, fg=B.SUAVE, font=B.fonte(9)).pack(side="left")
        B.BotaoPill(topo, "Atualizar", comando=self.carregar, tipo="secundario", altura=34).pack(side="right")
        self.ent_busca = ttk.Entry(topo, style="LS.TEntry", font=B.fonte(10), width=26)
        self.ent_busca.pack(side="right", padx=10)
        self.ent_busca.bind("<Return>", lambda e: self.carregar())
        tk.Label(topo, text="Buscar", bg=B.FUNDO, fg=B.SUAVE, font=B.fonte(9)).pack(side="right")

        quadro = tk.Frame(self.frame, bg=B.ENTRADA, highlightthickness=1, highlightbackground=B.BORDA)
        quadro.pack(fill="both", expand=True, pady=(0, 12))
        cols = ("numero", "serial", "jogo", "estabelecimento", "apelido", "apk", "criado")
        titulos = ("Nº", "Serial", "Jogo", "Estabelecimento", "Apelido", "APK/EXE", "Criado")
        larg = (60, 170, 180, 180, 130, 130, 110)
        self.tree = ttk.Treeview(quadro, columns=cols, show="headings", style="LS.Treeview")
        for c, t, w in zip(cols, titulos, larg):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=(c in ("jogo", "estabelecimento")))
        barra = ttk.Scrollbar(quadro, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=barra.set)
        self.tree.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        self.tree.tag_configure("par", background="#0a1838")
        self.tree.tag_configure("impar", background=B.ENTRADA)
        self.tree.bind("<Double-1>", self._copiar_serial)

        self.lbl_rodape = tk.Label(self.frame, text="", bg=B.FUNDO, fg=B.APAGADO, font=B.fonte(9))
        self.lbl_rodape.pack(anchor="w", pady=(0, 8))
        self._carregado = False
        self._serial_por_item = {}

    def marcar_para_recarregar(self):
        self._carregado = False

    def ao_mostrar(self):
        if not self._carregado and self.app.auto_carregar and self.app.site.token:
            self.carregar()

    def carregar(self):
        if not self.app.site.token:
            return
        q = self.ent_busca.get().strip()

        def _fim(dados):
            self._carregado = True
            self.tree.delete(*self.tree.get_children())
            self._serial_por_item.clear()
            for i, lic in enumerate(dados.get("licencas", [])):
                num = f"{int(lic['numero_maquina']):04d}" if lic.get("numero_maquina") else "—"
                if lic.get("ultimo_apk"):
                    apk = ("🔒 " if lic.get("ultimo_apk_criptografado") else "⚠ ") + lic["ultimo_apk"][:10]
                else:
                    apk = "—"
                criado = (lic.get("criado") or "")[:10]
                item = self.tree.insert("", "end", values=(
                    num, lic.get("serial", ""), lic.get("jogo_titulo", ""), lic.get("estabelecimento", ""),
                    lic.get("apelido", ""), apk, criado), tags=("par" if i % 2 else "impar",))
                self._serial_por_item[item] = lic.get("serial", "")
            total = dados.get("total", 0)
            mostrando = dados.get("mostrando", len(self._serial_por_item))
            extra = f" (mostrando os {mostrando} mais novos)" if total > mostrando else ""
            self.lbl_rodape.configure(text=f"{total} máquina(s){extra}. Dois cliques numa linha copia o serial.")

        self.app.executar("Carregando as máquinas", lambda: self.app.site.listar_licencas(q=q), _fim,
                          ao_falhar=lambda e: self.lbl_rodape.configure(text=f"Não consegui carregar: {e}"))

    def _copiar_serial(self, _e):
        item = self.tree.focus()
        serial = self._serial_por_item.get(item)
        if serial:
            self.app.clipboard_clear()
            self.app.clipboard_append(serial)
            self.app.definir_status(f"Serial {serial} copiado.")


# ----------------------------------------------------------------- Preparar este PC
class PaginaPreparar(_Pagina):
    titulo = "Preparar este PC"

    def construir(self):
        corpo = self.rolagem()

        c1 = B.Cartao(corpo, "1. Para montar (uma vez só, ~1,2 GB)",
                      "Baixa Java, Android SDK e os editores Godot para a pasta do Gerador. "
                      "Não instala nada no Windows nem mexe no seu Godot.")
        c1.pack(fill="x", pady=(8, 0))
        wrap = tk.Frame(c1, bg=B.CARTAO)
        wrap.pack(fill="x", padx=18, pady=14)
        self.tree_estado = ttk.Treeview(wrap, columns=("sit",), show="tree headings", style="LS.Treeview", height=7)
        self.tree_estado.heading("#0", text="Item")
        self.tree_estado.heading("sit", text="Situação")
        self.tree_estado.column("#0", width=320)
        self.tree_estado.column("sit", width=220)
        self.tree_estado.pack(fill="x")
        linha = tk.Frame(wrap, bg=B.CARTAO)
        linha.pack(fill="x", pady=(10, 0))
        self.btn_preparar = B.BotaoPill(linha, "Preparar para montar", comando=self._preparar, tipo="primario",
                                        fundo=B.CARTAO)
        self.btn_preparar.pack(side="left")
        B.BotaoPill(linha, "Sincronizar jogos agora", comando=self._sincronizar, tipo="secundario",
                    fundo=B.CARTAO).pack(side="left", padx=8)
        B.BotaoPill(linha, "Abrir pasta do Gerador", comando=lambda: self.app.abrir_pasta(self.app.pastas.raiz),
                    tipo="secundario", fundo=B.CARTAO).pack(side="left")
        B.BotaoPill(linha, "Atualizar", comando=self.atualizar, tipo="secundario", fundo=B.CARTAO).pack(side="left", padx=8)
        tk.Label(wrap, text="Os jogos são sincronizados sozinhos ao entrar, para nunca ficarem desatualizados "
                            "(já baixado é pulado). O botão força agora.", bg=B.CARTAO, fg=B.APAGADO,
                 font=B.fonte(8), wraplength=620, justify="left").pack(anchor="w", pady=(8, 0))

        c2 = B.Cartao(corpo, "2. Criptografia — o POOL de chaves (compilar uma vez por PC)",
                      "Compila um conjunto de motores do Godot, cada um com uma chave diferente (derivadas da "
                      "chave-mestra do site; a mestra nunca fica no código). No dia a dia cada máquina usa uma "
                      "dessas chaves — rápido. Cada motor: 20 min a 1 h, ~15 GB livres. Se a chave-mestra do site "
                      "mudar, compile de novo.")
        c2.pack(fill="x", pady=(12, 12))
        wrap2 = tk.Frame(c2, bg=B.CARTAO)
        wrap2.pack(fill="x", padx=18, pady=14)
        self.marcar = {}
        self.lbl_comb = {}
        for motor, plat in COMBINACOES:
            linha = tk.Frame(wrap2, bg=B.CARTAO)
            linha.pack(fill="x", pady=3)
            var = tk.BooleanVar(value=True)
            self.marcar[(motor, plat)] = var
            alt = B.Alternador(linha, ligado=True, comando=lambda v, mp=(motor, plat): self.marcar[mp].set(v),
                               fundo=B.CARTAO)
            alt.pack(side="left")
            tk.Label(linha, text=f"Godot {motor} — {_rotulo_plataforma(plat)}", bg=B.CARTAO, fg=B.TEXTO,
                     font=B.fonte(10)).pack(side="left", padx=12)
            lbl = tk.Label(linha, text="", bg=B.CARTAO, fg=B.SUAVE, font=B.fonte(9))
            lbl.pack(side="left", padx=8)
            self.lbl_comb[(motor, plat)] = lbl
        self.btn_compilar = B.BotaoPill(wrap2, "Compilar o pool marcado", comando=self._compilar,
                                        tipo="primario", fundo=B.CARTAO)
        self.btn_compilar.pack(anchor="w", pady=(12, 0))

    def ao_mostrar(self):
        self.atualizar()

    def atualizar(self):
        fer = Ferramentas(self.app.pastas, self.app.conf)
        n_pool = int(self.app.conf["tamanho_pool"])
        self.tree_estado.delete(*self.tree_estado.get_children())
        for item, ok in fer.estado().items():
            self.tree_estado.insert("", "end", text=item, values=("✔ pronto" if ok else "— falta",))
        for (motor, plat), lbl in self.lbl_comb.items():
            n = len(fer.digitais_compiladas(motor, plat))
            if n == 0:
                lbl.configure(text="— falta compilar", fg=B.SUAVE)
            elif n < n_pool:
                lbl.configure(text=f"● {n}/{n_pool} chaves", fg=B.AMARELO)
            else:
                lbl.configure(text=f"✔ {n}/{n_pool} chaves", fg=B.VERDE)

    def _preparar(self):
        if not eh_windows():
            messagebox.showerror(NOME, "Esta parte só funciona no Windows.")
            return
        self.app.executar("Preparando o PC para montar", lambda: self.app.ferramentas().preparar_para_montar(),
                          ao_terminar=lambda _r: self.atualizar(),
                          durante=lambda o: self.btn_preparar.ativar(not o))

    def _sincronizar(self):
        if not self.app.site.token:
            self.app.mostrar_login()
            return
        if self.app.online is False or self.app.modo_offline:
            messagebox.showinfo(NOME, "Sem internet. A sincronização dos jogos precisa de conexão.")
            return
        self.app.sincronizar_jogos()
        messagebox.showinfo(NOME, "Sincronizando os jogos em segundo plano. Dá para continuar usando o "
                                  "programa; acompanhe em “Ver detalhes”.")

    def _compilar(self):
        if not eh_windows():
            messagebox.showerror(NOME, "Esta parte só funciona no Windows.")
            return
        if not self.app.site.token:
            self.app.mostrar_login()
            return
        escolhidas = [c for c, var in self.marcar.items() if var.get()]
        if not escolhidas:
            messagebox.showwarning(NOME, "Marque pelo menos um item.")
            return
        n_pool = int(self.app.conf["tamanho_pool"])
        if not messagebox.askyesno(NOME, f"Compilar o pool ({n_pool} chaves) de {len(escolhidas)} item(ns)? "
                                         f"São até {n_pool * len(escolhidas)} motores — pode levar muitas horas. "
                                         "O PC precisa ficar ligado e com internet. (Já feito é pulado.)"):
            return

        def _tarefa():
            resp = self.app.site.chave()
            fer = self.app.ferramentas()
            fer.preparar_para_montar()
            feitos = []
            for motor, plat in escolhidas:
                self.app.log(f"### Pool de criptografia: Godot {motor} — {_rotulo_plataforma(plat)}")
                compilar_pool(fer, motor, plat, resp["chave"], n_pool)
                feitos.append(f"Godot {motor} — {_rotulo_plataforma(plat)}")
            return feitos

        self.app.executar("Compilando o pool de criptografia", _tarefa,
                          ao_terminar=lambda feitos: (self.atualizar(),
                                                      messagebox.showinfo(NOME, "Pool pronto:\n\n" + "\n".join(feitos))),
                          durante=lambda o: self.btn_compilar.ativar(not o))


# ----------------------------------------------------------------- Histórico
class PaginaHistorico(_Pagina):
    titulo = "O que este PC já montou"

    def construir(self):
        topo = tk.Frame(self.frame, bg=B.FUNDO)
        topo.pack(fill="x", pady=(10, 8))
        tk.Label(topo, text="Histórico deste computador. O histórico completo (todos os PCs) fica no painel do site.",
                 bg=B.FUNDO, fg=B.SUAVE, font=B.fonte(9)).pack(side="left")
        B.BotaoPill(topo, "Atualizar", comando=self.atualizar, tipo="secundario", altura=34).pack(side="right")

        quadro = tk.Frame(self.frame, bg=B.ENTRADA, highlightthickness=1, highlightbackground=B.BORDA)
        quadro.pack(fill="both", expand=True, pady=(0, 12))
        cols = ("data", "numero", "serial", "jogo", "tipo", "cripto", "estab", "arquivo")
        titulos = ("Data", "Nº", "Serial", "Jogo", "Tipo", "Cripto", "Estabelecimento", "Arquivo")
        larg = (120, 55, 160, 200, 55, 60, 160, 260)
        self.tree = ttk.Treeview(quadro, columns=cols, show="headings", style="LS.Treeview")
        for c, t, w in zip(cols, titulos, larg):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, stretch=(c in ("jogo", "arquivo")))
        barra = ttk.Scrollbar(quadro, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=barra.set)
        self.tree.pack(side="left", fill="both", expand=True)
        barra.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self._abrir)
        self._arquivo_por_item = {}

    def ao_mostrar(self):
        self.atualizar()

    def atualizar(self):
        self.tree.delete(*self.tree.get_children())
        self._arquivo_por_item.clear()
        for linha in ler_historico(self.app.pastas):
            item = self.tree.insert("", "end", values=(
                linha.get("data", ""), linha.get("numero", ""), linha.get("serial", ""), linha.get("jogo", ""),
                linha.get("plataforma", ""), linha.get("criptografado", ""), linha.get("estabelecimento", ""),
                linha.get("arquivo", "")))
            self._arquivo_por_item[item] = linha.get("arquivo", "")

    def _abrir(self, _e):
        arquivo = self._arquivo_por_item.get(self.tree.focus())
        if arquivo:
            p = Path(arquivo)
            self.app.abrir_pasta(p.parent, p)


def main():
    if eh_windows():
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().mainloop()
