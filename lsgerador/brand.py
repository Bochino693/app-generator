"""Identidade visual da Lazer & Sport e as peças da interface do Gerador.

Feito só com Tkinter (vem no Python) para o .exe continuar pequeno e simples.
As cores são as do site (azul escuro + azul neon, verde de "deu certo", em
fundo escuro). O logo vem embutido aqui embaixo (base64), então o programa
não depende de nenhum arquivo solto.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont

# ----------------------------------------------------------------- cores
FUNDO = "#050b1f"        # fundo do app (azul quase preto, como o site)
PAINEL = "#0a1430"       # faixa lateral / barras
CARTAO = "#0e1c3f"       # cartão
CARTAO_CLARO = "#13254e"  # cartão em destaque / campo de texto
ENTRADA = "#0a1838"      # fundo de campo
BORDA = "#1e315f"        # linha fina
BORDA_CLARA = "#2b457f"
NAVY = "#004aad"         # azul da marca
AZUL = "#2f8bff"         # azul neon (destaque / primário)
AZUL_FORTE = "#1a63cc"
CIANO = "#3fd0ff"
VERDE = "#2ee59d"        # deu certo
AMARELO = "#ffd23f"      # atenção
VERMELHO = "#ff5a6a"     # erro
TEXTO = "#eaf2ff"
SUAVE = "#9fb2d4"        # texto secundário
APAGADO = "#64769b"
BRANCO = "#ffffff"

FAMILIA = "Segoe UI"     # no Windows; em outro sistema o Tk troca sozinho
MONO = "Consolas"


def fonte(tamanho=10, peso="normal", familia=FAMILIA):
    return tkfont.Font(family=familia, size=tamanho, weight=peso)


# ----------------------------------------------------------------- logo
_LOGO_CACHE = {}


def logo(root, tamanho="grande"):
    """PhotoImage do logo (guardada em cache para o Tk não descartar)."""
    chave = (id(root.winfo_toplevel()), tamanho)
    if chave not in _LOGO_CACHE:
        dados = {"grande": LOGO_140, "medio": LOGO_44, "pequeno": LOGO_32}[tamanho]
        _LOGO_CACHE[chave] = tk.PhotoImage(master=root, data=dados)
    return _LOGO_CACHE[chave]


# ----------------------------------------------------------------- utilidades de desenho
def _arredondado(canvas, x1, y1, x2, y2, r, **kw):
    r = min(r, (x2 - x1) // 2, (y2 - y1) // 2)
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
        x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class BotaoPill(tk.Canvas):
    """Botão arredondado com cara de app (o Tk comum não faz isto)."""

    CORES = {
        "primario": (AZUL, "#4aa0ff", BRANCO),
        "sucesso": (VERDE, "#54f0b4", "#06281c"),
        "secundario": (CARTAO_CLARO, "#1b3568", TEXTO),
        "perigo": (VERMELHO, "#ff7986", BRANCO),
    }

    def __init__(self, pai, texto, comando=None, tipo="primario", largura=0, altura=44,
                 fundo=None, **kw):
        fundo = fundo if fundo is not None else pai.cget("bg")
        super().__init__(pai, height=altura, highlightthickness=0, bd=0, bg=fundo, **kw)
        self.comando = comando
        self.tipo = tipo
        self.altura = altura
        self._texto = texto
        self._ativo = True
        self._hover = False
        self.fonte = fonte(11, "bold")
        self._largura_min = largura
        self._medir()
        self.bind("<Configure>", lambda e: self._desenhar())
        self.bind("<Enter>", self._entrou)
        self.bind("<Leave>", self._saiu)
        self.bind("<Button-1>", self._clique)

    def _medir(self):
        larg = self.fonte.measure(self._texto) + 44
        self.configure(width=max(self._largura_min, larg))

    def _desenhar(self):
        self.delete("all")
        w = self.winfo_width() or int(self["width"])
        h = self.altura
        base, hover, texto_cor = self.CORES[self.tipo]
        if not self._ativo:
            cor = BORDA
            texto_cor = APAGADO
        else:
            cor = hover if self._hover else base
        _arredondado(self, 1, 1, w - 1, h - 1, h // 2, fill=cor, outline="")
        self.create_text(w // 2, h // 2, text=self._texto, fill=texto_cor, font=self.fonte)

    def _entrou(self, _e):
        self._hover = True
        if self._ativo:
            self.configure(cursor="hand2")
        self._desenhar()

    def _saiu(self, _e):
        self._hover = False
        self._desenhar()

    def _clique(self, _e):
        if self._ativo and self.comando:
            self.comando()

    def definir_texto(self, texto):
        self._texto = texto
        self._medir()
        self._desenhar()

    def ativar(self, ligado=True):
        self._ativo = bool(ligado)
        self.configure(cursor="hand2" if ligado else "arrow")
        self._desenhar()


class Alternador(tk.Canvas):
    """Interruptor liga/desliga (para 'criptografar')."""

    def __init__(self, pai, ligado=True, comando=None, fundo=None):
        fundo = fundo if fundo is not None else pai.cget("bg")
        super().__init__(pai, width=52, height=28, highlightthickness=0, bd=0, bg=fundo)
        self.comando = comando
        self._ligado = bool(ligado)
        self.bind("<Button-1>", self._clique)
        self.configure(cursor="hand2")
        self._desenhar()

    def _desenhar(self):
        self.delete("all")
        cor = VERDE if self._ligado else BORDA_CLARA
        _arredondado(self, 2, 4, 50, 24, 10, fill=cor, outline="")
        x = 38 if self._ligado else 14
        self.create_oval(x - 9, 5, x + 9, 23, fill=BRANCO, outline="")

    def _clique(self, _e):
        self._ligado = not self._ligado
        self._desenhar()
        if self.comando:
            self.comando(self._ligado)

    def valor(self):
        return self._ligado

    def definir(self, ligado):
        self._ligado = bool(ligado)
        self._desenhar()


class Segmentado(tk.Frame):
    """Escolha em botões lado a lado (ex.: Máquina nova | Já existe)."""

    def __init__(self, pai, opcoes, comando=None, valor=None, fundo=None):
        fundo = fundo if fundo is not None else ENTRADA
        super().__init__(pai, bg=fundo, highlightthickness=1, highlightbackground=BORDA, bd=0)
        self.comando = comando
        self.valor = valor or opcoes[0][0]
        self._botoes = {}
        self._fonte = fonte(10, "bold")
        for chave, rotulo in opcoes:
            lab = tk.Label(self, text=rotulo, font=self._fonte, padx=18, pady=9, cursor="hand2")
            lab.pack(side="left", fill="both", expand=True)
            lab.bind("<Button-1>", lambda e, c=chave: self.selecionar(c))
            self._botoes[chave] = lab
        self._pintar()

    def _pintar(self):
        for chave, lab in self._botoes.items():
            if chave == self.valor:
                lab.configure(bg=AZUL, fg=BRANCO)
            else:
                lab.configure(bg=ENTRADA, fg=SUAVE)

    def selecionar(self, chave, avisar=True):
        self.valor = chave
        self._pintar()
        if avisar and self.comando:
            self.comando(chave)


class Cartao(tk.Frame):
    """Um cartão com título (fundo mais claro, linha fina em volta)."""

    def __init__(self, pai, titulo="", subtitulo="", **kw):
        super().__init__(pai, bg=CARTAO, highlightthickness=1, highlightbackground=BORDA, bd=0, **kw)
        self.corpo = self
        if titulo:
            topo = tk.Frame(self, bg=CARTAO)
            topo.pack(fill="x", padx=18, pady=(15, 0))
            tk.Label(topo, text=titulo, bg=CARTAO, fg=TEXTO, font=fonte(12, "bold")).pack(anchor="w")
            if subtitulo:
                tk.Label(topo, text=subtitulo, bg=CARTAO, fg=SUAVE, font=fonte(9)).pack(anchor="w", pady=(2, 0))


def estilizar_ttk(estilo):
    """Deixa Combobox, Treeview, Entry e a barra de progresso no tema escuro."""
    try:
        estilo.theme_use("clam")
    except tk.TclError:
        pass
    estilo.configure("LS.TCombobox", fieldbackground=ENTRADA, background=ENTRADA, foreground=TEXTO,
                     arrowcolor=TEXTO, bordercolor=BORDA, lightcolor=BORDA, darkcolor=BORDA,
                     selectbackground=AZUL, selectforeground=BRANCO, padding=8)
    estilo.map("LS.TCombobox", fieldbackground=[("readonly", ENTRADA)], foreground=[("readonly", TEXTO)])
    estilo.configure("LS.TEntry", fieldbackground=ENTRADA, foreground=TEXTO, insertcolor=TEXTO,
                     bordercolor=BORDA, lightcolor=BORDA, darkcolor=BORDA, padding=8)
    estilo.configure("LS.Horizontal.TProgressbar", troughcolor=PAINEL, background=AZUL,
                     bordercolor=PAINEL, lightcolor=AZUL, darkcolor=AZUL)
    estilo.configure("LS.Treeview", background=ENTRADA, fieldbackground=ENTRADA, foreground=TEXTO,
                     rowheight=30, borderwidth=0)
    estilo.map("LS.Treeview", background=[("selected", AZUL)], foreground=[("selected", BRANCO)])
    estilo.configure("LS.Treeview.Heading", background=PAINEL, foreground=SUAVE, relief="flat",
                     font=(FAMILIA, 9, "bold"), padding=8)
    estilo.map("LS.Treeview.Heading", background=[("active", CARTAO_CLARO)])


# ---------------------------------------------- logo embutido (base64 PNG)
LOGO_140 = (
    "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"
)

LOGO_44 = (
    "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"
    "RU5ErkJggg=="
)

LOGO_32 = (
    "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"
)
