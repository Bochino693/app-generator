"""A prancha de montagem NO PADRÃO DA CASA, para o jogo que ainda não traz a dele.

Os jogos guardam no repositório desenhos feitos à mão (Strike Kids, Olho no
Lance, Slam Arena...). Todos seguem o mesmo padrão: fundo branco, título azul
com a faixa colorida embaixo, a placa no meio, um cartão colorido por peça com
"sinal -> pino", um fio da cor do cartão, a TABELA DE PINOS e os quadros de
recados. Este módulo desenha a MESMA prancha para o que ainda não tem desenho:

  * prancha_da_placa(...)      de um programa de placa (.ino): os pinos são
                               exatamente os do programa;
  * prancha_zero_delay(...)    da placa de botões: os bornes são os que o
                               próprio jogo declara (a tabela da configuração).

Nada aqui é inventado: só entra no desenho o que está escrito no código do
jogo. O que o código não diz (qual sensor, que fonte, que resistor) o desenho
manda procurar no Leia-me do jogo, em vez de chutar.

O resultado é um SVG sem nada de fora (nem fonte, nem imagem, nem script):
abre igual dentro do Gerador, no navegador e na impressão.
"""
from __future__ import annotations

import math
import re
import unicodedata
from xml.sax.saxutils import escape as _escape

#: Muda quando o traço muda: o Gerador refaz os desenhos guardados.
VERSAO_DO_TRACO = "1"

W = 2400
SANS = "DejaVu Sans, Verdana, Arial, sans-serif"
TXT = "#1b2a41"
CINZA = "#5d6d7e"
AZUL = "#1c3f94"
ARDOSIA = "#34495e"
PALETA = ["#8e44ad", "#1f6fb2", "#1e8a4c", "#c27c0e", "#c2185b", "#0097a7", "#e64a19", "#3949ab",
          "#6d4c41", "#00897b", "#2e7d32", "#f57c00", "#7b1fa2", "#00838f", "#ad1457", "#546e7a"]
FAIXA = ["#8e44ad", "#1f6fb2", "#1e8a4c", "#c27c0e", "#c2185b", "#0097a7", "#e64a19"]

NANO_CIMA = ["TX1", "RX0", "RST", "GND", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11", "D12"]
NANO_BAIXO = ["VIN", "GND", "RST", "5V", "A7", "A6", "A5", "A4", "A3", "A2", "A1", "A0", "AREF", "3V3", "D13"]
_APELIDO_NANO = {"D0": "RX0", "D1": "TX1"}


def esc(texto) -> str:
    return _escape(str(texto), {'"': "&quot;"})


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


# ====================================================================== medir e cortar texto
def largura(texto: str, tam: float, negrito: bool = False) -> float:
    """Quanto o texto ocupa, por cima (a fonte é larga: Verdana / DejaVu Sans)."""
    total = 0.0
    for c in str(texto):
        if c == " ":
            total += 0.36
        elif c in "il.,:;|!'":
            total += 0.31
        elif c in "jtfr()[]-/":
            total += 0.44
        elif c in "mwMW":
            total += 1.0
        elif c in "→←·•":
            total += 0.9 if c in "→←" else 0.42
        elif c.isupper():
            total += 0.73
        elif c.isdigit():
            total += 0.65
        else:
            total += 0.62
    return total * tam * (1.12 if negrito else 1.0)


def cortar(texto: str, tam: float, cabe: float, negrito: bool = False) -> str:
    texto = " ".join(str(texto).split())
    if largura(texto, tam, negrito) <= cabe:
        return texto
    while len(texto) > 1 and largura(texto + "…", tam, negrito) > cabe:
        texto = texto[:-1].rstrip()
    return texto + "…"


def quebrar(texto: str, tam: float, cabe: float, negrito: bool = False, linhas: int = 0) -> list:
    """Parágrafo em linhas que cabem; `linhas` > 0 corta com reticências."""
    saida, atual = [], ""
    for palavra in " ".join(str(texto).split()).split(" "):
        tentativa = (atual + " " + palavra).strip()
        if atual and largura(tentativa, tam, negrito) > cabe:
            saida.append(atual)
            atual = palavra
        else:
            atual = tentativa
    if atual:
        saida.append(atual)
    if linhas and len(saida) > linhas:
        saida = saida[:linhas]
        saida[-1] = cortar(saida[-1] + " …", tam, cabe, negrito)
    return [cortar(linha, tam, cabe, negrito) for linha in saida]


# ====================================================================== cores
def _rgb(cor: str):
    cor = cor.lstrip("#")
    if len(cor) == 3:
        cor = "".join(c * 2 for c in cor)
    return tuple(int(cor[i:i + 2], 16) for i in (0, 2, 4))


def _mistura(a: str, b: str, t: float) -> str:
    x, y = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(int(round(p + (q - p) * t)) for p, q in zip(x, y))


def clarear(cor: str, t: float = 0.3) -> str:
    return _mistura(cor, "#ffffff", t)


def escurecer(cor: str, t: float = 0.3) -> str:
    return _mistura(cor, "#000000", t)


def cor_valida(cor: str, padrao: str = AZUL) -> str:
    return cor if re.fullmatch(r"#[0-9a-fA-F]{6}", str(cor or "")) else padrao


# ====================================================================== a folha
class Folha:
    """Onde o desenho é escrito. Tudo em unidades da prancha (2400 de largura)."""

    def __init__(self):
        self.partes = []
        self._degrades = {}

    def add(self, trecho: str):
        self.partes.append(trecho)

    def degrade(self, de: str, ate: str, deitado: bool = False) -> str:
        chave = (de, ate, deitado)
        if chave not in self._degrades:
            self._degrades[chave] = "d%d" % len(self._degrades)
        return "url(#%s)" % self._degrades[chave]

    def texto(self, x, y, texto, tam=24, cor=TXT, peso=400, ancora="start", cabe=None, extra=""):
        texto = str(texto)
        negrito = peso >= 600
        ajuste = ""
        if cabe:
            texto = cortar(texto, tam, cabe * 1.22, negrito)
            if largura(texto, tam, negrito) > cabe:   # aperta um pouco em vez de cortar a palavra
                ajuste = ' textLength="%d" lengthAdjust="spacingAndGlyphs"' % int(cabe)
        self.add('<text x="%.1f" y="%.1f" font-size="%g" font-weight="%d" fill="%s" text-anchor="%s"%s%s>%s</text>'
                 % (x, y, tam, peso, cor, ancora, ajuste, (" " + extra) if extra else "", esc(texto)))

    def caixa(self, x, y, w, h, raio=14, fundo="#ffffff", borda=None, traco=3, sombra=False, extra=""):
        self.add('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%g" fill="%s"%s%s%s/>'
                 % (x, y, w, h, raio, fundo,
                    (' stroke="%s" stroke-width="%g"' % (borda, traco)) if borda else "",
                    ' filter="url(#sombra)"' if sombra else "", (" " + extra) if extra else ""))

    def faixa_de_cima(self, x, y, w, h, raio, cor):
        """Cabeçalho de cartão: só os cantos de cima são redondos."""
        self.add('<path d="M%.1f %.1f v%.1f a%g %g 0 0 1 %g -%g h%.1f a%g %g 0 0 1 %g %g v%.1f z" fill="%s"/>'
                 % (x, y + h, -(h - raio), raio, raio, raio, raio, w - 2 * raio, raio, raio, raio, raio,
                    h - raio, cor))

    def pilula(self, cx, cy, texto, fundo="#262626", cor="#ffffff", tam=17, folga=13):
        w = largura(texto, tam, True) + 2 * folga
        self.caixa(cx - w / 2, cy - tam * 0.8, w, tam * 1.6, raio=tam * 0.5, fundo=fundo)
        self.texto(cx, cy + tam * 0.36, texto, tam, cor, 700, "middle")
        return w

    def svg(self, altura: float) -> str:
        defs = ['<filter id="sombra" x="-10%" y="-10%" width="120%" height="130%">'
                '<feDropShadow dx="0" dy="6" stdDeviation="7" flood-color="#0b1f45" flood-opacity="0.16"/></filter>']
        for (de, ate, deitado), nome in self._degrades.items():
            defs.append('<linearGradient id="%s" x1="0" y1="0" x2="%d" y2="%d"><stop offset="0" stop-color="%s"/>'
                        '<stop offset="1" stop-color="%s"/></linearGradient>'
                        % (nome, 1 if deitado else 0, 0 if deitado else 1, de, ate))
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" '
                'font-family="%s"><defs>%s</defs><rect width="%d" height="%d" fill="#ffffff"/>%s</svg>'
                % (W, altura, W, altura, SANS, "".join(defs), W, altura, "".join(self.partes)))


# ====================================================================== peças (o ícone de cada cartão)
def tipo_de_peca(nome: str) -> str:
    """Que desenho combina com o nome que o programa deu ao pino."""
    n = _sem_acento(nome).lower()
    if re.search(r"ficha|coin|moed|credit|noteiro", n):
        return "moeda"
    if re.search(r"\bleds?\b|fita|neopixel|ws28|\bdin\b|luz", n):
        return "led"
    if re.search(r"rele|trava|solenoide|cancela", n):
        return "rele"
    if re.search(r"motor|ponte|servo|pwm|\bin[1-4]\b|\ben[ab]?\b|sobe|desce|espelho", n):
        return "motor"
    if re.search(r"start|select|config|botao|reset|operador", n):
        return "botao"
    if re.search(r"sensor|feixe|toque|\bfc\b|fim|alvo|cesta|jogada|esquerd|direit|centro|meio|strike|extrema"
                 r"|\b[ad]o\b|\b[ad]0\b", n):
        return "sensor"
    if re.search(r"\bsda\b|\bscl\b|i2c|\btx\b|\brx\b|saida", n):
        return "dados"
    return "peca"


def _peca(f: Folha, tipo: str, cx: float, cy: float, cor: str):
    a = f.add
    if tipo == "sensor":
        a('<rect x="%.1f" y="%.1f" width="92" height="50" rx="10" fill="%s" stroke="#0d1013" stroke-width="2"/>'
          % (cx - 46, cy - 25, f.degrade("#4a545e", "#161a1e")))
        a('<circle cx="%.1f" cy="%.1f" r="12" fill="#c0392b" stroke="#6f1b12" stroke-width="2"/>' % (cx - 20, cy))
        a('<circle cx="%.1f" cy="%.1f" r="4" fill="#ffc2b8"/>' % (cx - 24, cy - 4))
        a('<circle cx="%.1f" cy="%.1f" r="12" fill="#2c3e50" stroke="#0f161c" stroke-width="2"/>' % (cx + 20, cy))
        a('<circle cx="%.1f" cy="%.1f" r="4" fill="#9db4c6"/>' % (cx + 16, cy - 4))
    elif tipo == "botao":
        a('<circle cx="%.1f" cy="%.1f" r="33" fill="%s" stroke="#0d1013" stroke-width="2"/>'
          % (cx, cy, f.degrade("#5a646e", "#15191d")))
        a('<circle cx="%.1f" cy="%.1f" r="24" fill="%s" stroke="%s" stroke-width="2"/>'
          % (cx, cy, f.degrade(clarear(cor, 0.35), escurecer(cor, 0.2)), escurecer(cor, 0.4)))
        a('<ellipse cx="%.1f" cy="%.1f" rx="11" ry="6" fill="#ffffff" opacity="0.55"/>' % (cx - 6, cy - 11))
    elif tipo == "moeda":
        a('<rect x="%.1f" y="%.1f" width="62" height="70" rx="8" fill="%s" stroke="#7f8c8d" stroke-width="2"/>'
          % (cx - 31, cy - 35, f.degrade("#f4f6f7", "#c5cdd2")))
        a('<rect x="%.1f" y="%.1f" width="26" height="6" rx="3" fill="#2b3036"/>' % (cx - 13, cy - 27))
        a('<circle cx="%.1f" cy="%.1f" r="16" fill="%s" stroke="#8c6a00" stroke-width="2"/>'
          % (cx, cy + 6, f.degrade("#ffe680", "#e0a800")))
        f.texto(cx, cy + 12, "R$", 15, "#6b4f00", 700, "middle")
    elif tipo == "led":
        a('<rect x="%.1f" y="%.1f" width="120" height="34" rx="6" fill="#1b1f24" stroke="#000000" '
          'stroke-width="2"/>' % (cx - 60, cy - 17))
        for i, c in enumerate(["#ff5252", "#ffd740", "#69f0ae", "#40c4ff", "#e040fb"]):
            a('<rect x="%.1f" y="%.1f" width="16" height="16" rx="3" fill="#f5f5f5"/>' % (cx - 54 + i * 23, cy - 8))
            a('<circle cx="%.1f" cy="%.1f" r="5.5" fill="%s"/>' % (cx - 46 + i * 23, cy, c))
    elif tipo == "rele":
        a('<rect x="%.1f" y="%.1f" width="104" height="60" rx="8" fill="%s" stroke="#0e2f47" stroke-width="2"/>'
          % (cx - 52, cy - 30, f.degrade("#2471a3", "#154360")))
        a('<rect x="%.1f" y="%.1f" width="54" height="34" rx="5" fill="%s" stroke="#1b4f72" stroke-width="2"/>'
          % (cx - 40, cy - 17, f.degrade("#5dade2", "#2e86c1")))
        f.texto(cx - 13, cy + 6, "relé", 16, "#ffffff", 700, "middle")
        for dy in (-14, 0, 14):
            a('<rect x="%.1f" y="%.1f" width="16" height="10" rx="2" fill="#27ae60" stroke="#145a32" '
              'stroke-width="1.5"/>' % (cx + 26, cy + dy - 5))
    elif tipo == "motor":
        a('<rect x="%.1f" y="%.1f" width="76" height="52" rx="10" fill="%s" stroke="#5f6a72" stroke-width="2"/>'
          % (cx - 50, cy - 26, f.degrade("#eef1f3", "#aab3ba")))
        a('<rect x="%.1f" y="%.1f" width="30" height="12" rx="3" fill="%s" stroke="#5f6a72" stroke-width="2"/>'
          % (cx + 26, cy - 6, f.degrade("#f8fafb", "#aab3ba")))
        a('<circle cx="%.1f" cy="%.1f" r="9" fill="#2b3036"/>' % (cx - 12, cy))
        a('<rect x="%.1f" y="%.1f" width="8" height="30" rx="2" fill="#7f8c8d"/>' % (cx - 44, cy - 15))
    elif tipo == "dados":
        a('<rect x="%.1f" y="%.1f" width="100" height="44" rx="6" fill="%s" stroke="#0d1013" stroke-width="2"/>'
          % (cx - 50, cy - 22, f.degrade("#3b444d", "#161a1e")))
        for i in range(4):
            a('<rect x="%.1f" y="%.1f" width="12" height="20" rx="2" fill="%s" stroke="#8c6a00" stroke-width="1.5"/>'
              % (cx - 41 + i * 23, cy - 10, f.degrade("#fff3b0", "#e0a800")))
    else:
        a('<rect x="%.1f" y="%.1f" width="92" height="46" rx="6" fill="%s" stroke="#145a32" stroke-width="2"/>'
          % (cx - 46, cy - 23, f.degrade("#3fbf6f", "#1e8449")))
        for dx in (-22, 22):
            a('<circle cx="%.1f" cy="%.1f" r="11" fill="%s" stroke="#5f6a72" stroke-width="2"/>'
              % (cx + dx, cy, f.degrade("#f8fafb", "#aab3ba")))
            a('<path d="M%.1f %.1f h14" stroke="#5f6a72" stroke-width="3" stroke-linecap="round"/>'
              % (cx + dx - 7, cy))


# ====================================================================== pedaços comuns das pranchas
def _cabecalho(f: Folha, titulo: str, sub: str, selo: str, legenda: list) -> float:
    """Título azul, a linha de baixo, o selo da versão, a legenda e a faixa colorida."""
    larg_leg = 0
    if legenda:
        larg_leg = max(largura(t, 20) for _, t in legenda) + 130
        x0 = W - 40 - larg_leg
        f.caixa(x0, 26, larg_leg, 30 + 36 * len(legenda), raio=10, fundo="#ffffff", borda="#c9d1d9", traco=2,
                sombra=True)
        for i, (tipo, texto) in enumerate(legenda):
            y = 62 + 36 * i
            if tipo == "fio":
                f.add('<path d="M%.1f %.1f h70" stroke="#3d4852" stroke-width="7" stroke-linecap="round"/>'
                      % (x0 + 22, y - 7))
            elif tipo == "tracejado":
                f.add('<path d="M%.1f %.1f h70" stroke="#3d4852" stroke-width="7" stroke-linecap="round" '
                      'stroke-dasharray="16 12"/>' % (x0 + 22, y - 7))
            else:
                f.pilula(x0 + 58, y - 7, tipo, tam=16)
            f.texto(x0 + 112, y, texto, 20, TXT)
    cabe = W - 80 - (larg_leg + 40 if legenda else 0)
    larg_selo = (largura(selo, 26, True) + 56) if selo else 0
    cabe_titulo = cabe - (larg_selo + 36 if selo else 0)
    tam = 62
    while tam > 34 and largura(titulo, tam, True) > cabe_titulo:
        tam -= 2
    f.texto(40, 84, titulo, tam, AZUL, 700, cabe=cabe_titulo)
    if selo:
        x = 40 + min(largura(titulo, tam, True), cabe_titulo) + 36
        f.caixa(x, 36, larg_selo, 62, raio=12, fundo=f.degrade("#3f5f7f", "#27415c"), borda="#1c2f44", traco=2,
                sombra=True)
        f.texto(x + larg_selo / 2, 77, selo, 26, "#ffffff", 700, "middle")
    f.texto(42, 130, sub, 23, CINZA, cabe=cabe)
    passo = W / len(FAIXA)
    for i, cor in enumerate(FAIXA):
        f.add('<rect x="%.1f" y="158" width="%.1f" height="7" fill="%s"/>' % (i * passo, passo + 1, cor))
    return 165.0


def _quadro(f: Folha, x, y, w, h, titulo, cor):
    """Quadro de recados: borda e cabeçalho da cor, texto dentro."""
    f.caixa(x, y, w, h, raio=12, fundo="#ffffff", borda=cor, traco=3, sombra=True)
    f.faixa_de_cima(x, y, w, 46, 12, cor)
    f.texto(x + 20, y + 32, titulo, 22, "#ffffff", 700, cabe=w - 40)


def _linhas_do_quadro(itens: list, cabe: float, tam: float = 20) -> list:
    """[(negrito, texto)] -> linhas já quebradas [(negrito, linha)], com respiro entre os itens."""
    saida = []
    for i, (negrito, texto) in enumerate(itens):
        if i:
            saida.append((False, ""))
        for linha in quebrar(texto, tam, cabe, negrito):
            saida.append((negrito, linha))
    return saida


def _altura_das_linhas(linhas: list, passo: float = 29) -> float:
    return sum(passo if texto else passo * 0.45 for _, texto in linhas)


def _escrever_linhas(f: Folha, x, y, linhas, tam=20, passo=29):
    for negrito, texto in linhas:
        if not texto:
            y += passo * 0.45
            continue
        f.texto(x, y, texto, tam, TXT, 700 if negrito else 400)
        y += passo
    return y


def _computador(f: Folha, x, y, w, h, titulo: str, linhas: list):
    """A caixa preta da TV Box / PC, como nos desenhos dos jogos."""
    f.caixa(x, y, w, h, raio=16, fundo=f.degrade("#2a313a", "#0f1317"), borda="#05070a", traco=3, sombra=True)
    f.caixa(x + 14, y + 14, w - 28, h - 28, raio=10, fundo="none", borda="#3b4654", traco=1.5)
    f.texto(x + w / 2, y + 62, titulo, 30, "#ffd54a", 700, "middle", cabe=w - 50)
    yy = y + 100
    for i, linha in enumerate(linhas):
        f.texto(x + w / 2, yy, linha, 19, "#ffffff" if i == 0 else "#c3ccd6", 700 if i == 0 else 400, "middle",
                cabe=w - 46)
        yy += 30


def _rodape(f: Folha, y: float, texto: str):
    f.add('<path d="M40 %.1f H%d" stroke="#d5dbe1" stroke-width="2"/>' % (y, W - 40))
    f.texto(40, y + 34, texto, 18, CINZA, cabe=W - 80)
    f.texto(W - 40, y + 34, "Lazer & Sport · desenho do Gerador", 18, CINZA, ancora="end")


# ====================================================================== prancha de um programa de placa
def _pinos_para_desenhar(pinos: list):
    """Um grupo por pino físico, na ordem do programa. O que só vale em OUTRA placa
    (ex.: "no Arduino Mega") fica só na tabela: o desenho é o da placa comum."""
    grupos, ordem = {}, []
    for p in pinos:
        placa = p.get("placa") or ""
        if placa and placa != "Outras placas" and "Nano" not in placa:
            continue
        if p["pino"] not in grupos:
            grupos[p["pino"]] = []
            ordem.append(p["pino"])
        grupos[p["pino"]].append(p)
    return [(pino, grupos[pino]) for pino in ordem]


def _rotas(pontos: list, perto: float, longe: float) -> list:
    """Altura do trecho deitado de cada fio para nenhum cruzar outro.

    pontos = [(x do pino, x do cartão)] em ordem de pino; devolve, para cada um,
    um valor entre `perto` (colado na placa) e `longe` (colado nos cartões).
    Fio que vai para a esquerda: quanto mais à direita o pino, mais longe da
    placa ele vira; para a direita, o contrário.
    """
    esquerda = [i for i, (px, cx) in enumerate(pontos) if cx < px - 1]
    direita = [i for i, (px, cx) in enumerate(pontos) if cx > px + 1]
    niveis = max(len(esquerda), len(direita), 1)
    sentido = 1.0 if longe >= perto else -1.0
    passo = sentido * min(26.0, abs(longe - perto) / niveis) if niveis > 1 else 0.0
    base = perto + ((longe - perto) - passo * (niveis - 1)) / 2
    alturas = [None] * len(pontos)
    for nivel, i in enumerate(sorted(esquerda, key=lambda k: pontos[k][0])):
        alturas[i] = base + nivel * passo
    for nivel, i in enumerate(sorted(direita, key=lambda k: -pontos[k][0])):
        alturas[i] = base + nivel * passo
    return alturas


def _fio(f: Folha, pontos: list, cor: str, tracejado: bool = False):
    caminho = "M" + " L".join("%.1f %.1f" % p for p in pontos)
    risco = ' stroke-dasharray="20 13"' if tracejado else ""
    f.add('<path d="%s" fill="none" stroke="%s" stroke-width="12" stroke-linejoin="round" stroke-linecap="round"%s/>'
          % (caminho, escurecer(cor, 0.35), risco))
    f.add('<path d="%s" fill="none" stroke="%s" stroke-width="7.5" stroke-linejoin="round" stroke-linecap="round"%s/>'
          % (caminho, cor, risco))
    f.add('<path d="%s" fill="none" stroke="#ffffff" stroke-width="1.6" stroke-linejoin="round" '
          'stroke-linecap="round" opacity="0.45" transform="translate(-1.6 -1.6)"%s/>' % (caminho, risco))


def _furo(f: Folha, x, y, cor=None):
    if cor:
        f.add('<circle cx="%.1f" cy="%.1f" r="19" fill="%s" stroke="%s" stroke-width="2"/>'
              % (x, y, clarear(cor, 0.15), escurecer(cor, 0.35)))
    f.add('<circle cx="%.1f" cy="%.1f" r="13" fill="%s" stroke="#7a5c00" stroke-width="2"/>'
          % (x, y, f.degrade("#fff6c4", "#d9a400")))
    f.add('<circle cx="%.1f" cy="%.1f" r="5.5" fill="#2a2110"/>' % (x, y))


def _cartao_de_pino(f: Folha, x, y, w, h, cor, pino, grupo, em_cima: bool):
    titulo = grupo[0]["nome"].upper()
    f.caixa(x, y, w, h, raio=12, fundo="#ffffff", borda=cor, traco=3.5, sombra=True)
    f.faixa_de_cima(x, y, w, 46, 12, cor)
    f.texto(x + w / 2, y + 32, titulo, 21, "#ffffff", 700, "middle", cabe=w - 22)
    _peca(f, tipo_de_peca(grupo[0]["nome"] + " " + grupo[0].get("codigo", "")), x + w / 2, y + 94, cor)
    f.texto(x + w / 2, y + 160, "sinal → " + pino, 23, cor, 700, "middle", cabe=w - 18)
    resto = [g["nome"] for g in grupo[1:]]
    obs = ("e também: " + ", ".join(resto)) if resto else (grupo[0].get("obs") or "")
    if obs:
        f.texto(x + w / 2, y + 186, cortar(obs, 15, (w - 18) * 1.2), 15, CINZA, 400, "middle", cabe=w - 18)
    # o GND de cada peça: sempre junto com todos os outros (não desenhado fio a fio)
    f.pilula(x + w - 36, (y + h + 20) if em_cima else (y - 20), "GND", tam=15, folga=10)


def _placa_nano(f: Folha, x0, y0, bw, bh, usados: dict, titulo: str, sub: str):
    """A placa azul vista de cima. usados = {rótulo do pino: cor do fio}. Devolve {rótulo: (x, y)}."""
    f.caixa(x0, y0, bw, bh, raio=18, fundo=f.degrade("#2c6fd1", "#17479b"), borda="#0e2f6b", traco=4, sombra=True)
    f.add('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="12" fill="none" stroke="#5f97e6" '
          'stroke-width="1.5" opacity="0.6"/>' % (x0 + 10, y0 + 10, bw - 20, bh - 20))
    for dx, dy in ((26, 26), (bw - 26, 26), (26, bh - 26), (bw - 26, bh - 26)):
        f.add('<circle cx="%.1f" cy="%.1f" r="11" fill="#eef2f6" stroke="#8b98a5" stroke-width="2"/>'
              % (x0 + dx, y0 + dy))
    passo = (bw - 236) / 14.0
    onde = {}
    for fila, y_furo, y_nome in ((NANO_CIMA, y0 + 40, y0 + 80), (NANO_BAIXO, y0 + bh - 40, y0 + bh - 66)):
        for i, nome in enumerate(fila):
            x = x0 + 118 + i * passo
            cor = usados.get(nome)
            _furo(f, x, y_furo, cor)
            f.texto(x, y_nome, nome, 19 if cor else 17, "#ffffff" if cor else "#a9c4f0", 700 if cor else 400,
                    "middle")
            if nome not in onde or cor:      # GND e RST aparecem duas vezes: vale o primeiro
                onde.setdefault(nome, (x, y_furo))
    meio = y0 + bh / 2
    f.caixa(x0 + bw * 0.44, meio - 30, 74, 60, raio=6, fundo="#16191d", borda="#000000", traco=2)
    f.texto(x0 + bw * 0.44 + 37, meio - 2, "ATMEGA", 12, "#cfd8e3", 700, "middle")
    f.texto(x0 + bw * 0.44 + 37, meio + 15, "328P", 12, "#cfd8e3", 700, "middle")
    f.caixa(x0 + bw * 0.31, meio - 14, 86, 28, raio=14, fundo=f.degrade("#f8fafb", "#b6bec5"), borda="#6c7780",
            traco=2)
    f.caixa(x0 + bw * 0.20, meio - 22, 44, 44, raio=8, fundo=f.degrade("#f4f6f7", "#c5cdd2"), borda="#6c7780",
            traco=2)
    f.add('<circle cx="%.1f" cy="%.1f" r="12" fill="#22272d"/>' % (x0 + bw * 0.20 + 22, meio))
    f.texto(x0 + bw * 0.62, meio - 2, titulo, 30, "#ffffff", 700, "start", cabe=bw * 0.30)
    f.texto(x0 + bw * 0.62, meio + 26, sub, 17, "#cfe0fb", 400, "start", cabe=bw * 0.30)
    # a tomada USB, na ponta direita
    f.caixa(x0 + bw - 46, meio - 44, 92, 88, raio=8, fundo=f.degrade("#f4f6f7", "#aab3ba"), borda="#5f6a72",
            traco=3)
    f.caixa(x0 + bw - 22, meio - 22, 44, 44, raio=4, fundo="#22272d")
    f.texto(x0 + bw - 58, meio + 6, "USB", 17, "#ffffff", 700, "end")
    return onde


def _placa_generica(f: Folha, x0, y0, bw, bh, cima: list, baixo: list, usados: dict, titulo: str, sub: str,
                    escura: bool):
    """Placa em que a posição dos pinos muda de modelo para modelo (ESP32, Mega): só os
    pinos usados, com o nome de cada um. Devolve {rótulo: (x, y)}."""
    if escura:
        f.caixa(x0, y0, bw, bh, raio=18, fundo=f.degrade("#3a424c", "#14181c"), borda="#05070a", traco=4, sombra=True)
        cor_nome = "#ffffff"
    else:
        f.caixa(x0, y0, bw, bh, raio=18, fundo=f.degrade("#2c6fd1", "#17479b"), borda="#0e2f6b", traco=4, sombra=True)
        cor_nome = "#ffffff"
    meio = y0 + bh / 2
    onde = {}
    for fila, y_furo, y_nome in ((cima, y0 + 40, y0 + 82), (baixo, y0 + bh - 40, y0 + bh - 68)):
        if not fila:
            continue
        passo = min(150.0, (bw - 420) / max(len(fila), 1))
        inicio = x0 + 110 + ((bw - 420) - passo * len(fila)) / 2 + passo / 2
        for i, nome in enumerate(fila):
            x = inicio + i * passo
            _furo(f, x, y_furo, usados.get(nome))
            f.texto(x, y_nome, nome, 19, cor_nome, 700, "middle", cabe=passo - 8)
            onde[nome] = (x, y_furo)
    if escura:
        f.caixa(x0 + bw - 350, meio - 46, 200, 92, raio=8, fundo=f.degrade("#eef1f3", "#aab3ba"), borda="#5f6a72",
                traco=3)
        f.texto(x0 + bw - 250, meio + 10, titulo, 30, "#22272d", 700, "middle", cabe=180)
    else:
        f.texto(x0 + bw - 250, meio + 4, titulo, 30, "#ffffff", 700, "middle", cabe=220)
    f.texto(x0 + bw - 250, meio + (72 if escura else 34), sub, 16, "#cfd8e3", 400, "middle", cabe=330)
    f.caixa(x0 + bw - 46, meio - 44, 92, 88, raio=8, fundo=f.degrade("#f4f6f7", "#aab3ba"), borda="#5f6a72", traco=3)
    f.caixa(x0 + bw - 22, meio - 22, 44, 44, raio=4, fundo="#22272d")
    f.texto(x0 + bw - 58, meio + 6, "USB", 17, "#ffffff", 700, "end")
    return onde


def prancha_da_placa(jogo: str, programa: dict, selo: str = "", detalhe: str = "") -> str:
    """O desenho de montagem de UM programa de placa, no padrão da casa.

    programa: o que diagramas.ler_sketch devolve, mais "nome" e "arquivo".
    selo: o que vai no selo ao lado do título (ex.: "MÁQUINA DE CRÉDITO").
    detalhe: de onde veio (ex.: "arduino/leds_boliche · commit 1a2b3c4").
    """
    f = Folha()
    pinos = programa.get("pinos") or []
    grupos = _pinos_para_desenhar(pinos)
    esp = (programa.get("placa") or "").upper().startswith("ESP")
    arquivo = programa.get("arquivo") or (programa.get("nome", "programa") + ".ino")
    bibliotecas = programa.get("bibliotecas") or []
    serial = programa.get("serial") or ""
    firmware = programa.get("firmware") or ""
    rede = any(re.search(r"(?i)wifi|ethernet|espnow", b) for b in bibliotecas)

    rotulos = [_APELIDO_NANO.get(p, p) for p, _ in grupos]
    nano = not esp and all(r in NANO_CIMA or r in NANO_BAIXO for r in rotulos)
    if nano:
        em_cima = [(p, g) for (p, g), r in zip(grupos, rotulos) if r in NANO_CIMA]
        em_baixo = [(p, g) for (p, g), r in zip(grupos, rotulos) if r in NANO_BAIXO]
        em_cima.sort(key=lambda pg: NANO_CIMA.index(_APELIDO_NANO.get(pg[0], pg[0])))
        em_baixo.sort(key=lambda pg: NANO_BAIXO.index(pg[0]))
        nome_placa, sub_placa = "ARDUINO NANO", "no Uno e no Mega: os mesmos nomes"
    else:
        metade = len(grupos) if len(grupos) <= 9 else math.ceil(len(grupos) / 2)
        em_cima, em_baixo = grupos[:metade], grupos[metade:]
        nome_placa = "ESP32" if esp else "ARDUINO"
        sub_placa = "siga o NOME impresso na placa"
    cores = {}
    for i, (pino, _g) in enumerate(em_cima + em_baixo):
        cores[pino] = PALETA[i % len(PALETA)]

    partes_sub = ["%s visto de cima" % ("ESP32" if esp else "Arduino Nano" if nano else "Arduino"),
                  "programa %s" % arquivo]
    if firmware:
        partes_sub.append("firmware %s" % firmware)
    if nano:
        partes_sub.append("no Uno e no Mega: os mesmos nomes de pinos")
    else:
        partes_sub.append("a posição dos pinos muda de modelo para modelo: siga o NOME")
    titulo = "%s · MONTAGEM %s" % (jogo.upper(), "DO ESP32" if esp else "DO ARDUINO")
    _cabecalho(f, titulo, " · ".join(partes_sub), selo.upper(),
               [("fio", "fio de sinal: da peça até o pino"), ("GND", "= no GND comum (todos juntos)")])

    bw, bh = 1500.0, 250.0
    x0 = (W - bw) / 2
    larg_cartao = lambda n: min(214.0, (W - 80 - (n - 1) * 14) / max(n, 1))   # noqa: E731
    ch = 200.0

    def linha_de_cartoes(itens, alvo_x):
        """x de cada cartão: o grupo fica centrado sobre os pinos dele, sem sair da folha."""
        n = len(itens)
        cw = larg_cartao(n)
        total = n * cw + (n - 1) * 14
        inicio = min(max(alvo_x - total / 2, 40), W - 40 - total)
        return cw, [inicio + i * (cw + 14) for i in range(n)]

    y = 196.0
    y_cartoes_cima = y + 34
    zona = 70 + 26 * max(len(em_cima), 4)
    y_placa = (y_cartoes_cima + ch + 42 + zona) if em_cima else y + 70
    y_baixo = y_placa + bh + 42 + (70 + 26 * max(len(em_baixo), 4))

    # a placa primeiro só para saber onde fica cada pino (ela é desenhada POR CIMA dos fios)
    rascunho = Folha()
    if nano:
        onde = _placa_nano(rascunho, x0, y_placa, bw, bh, {}, "", "")
    else:
        onde = _placa_generica(rascunho, x0, y_placa, bw, bh, [p for p, _ in em_cima], [p for p, _ in em_baixo],
                               {}, "", "", esp)

    def x_do(pino):
        return onde[_APELIDO_NANO.get(pino, pino) if nano else pino]

    desenhar_depois = []
    for itens, cima in ((em_cima, True), (em_baixo, False)):
        if not itens:
            continue
        alvo = sum(x_do(p)[0] for p, _ in itens) / len(itens)
        cw, xs = linha_de_cartoes(itens, alvo)
        yc = y_cartoes_cima if cima else y_baixo
        f.texto(xs[0], (yc - 14) if cima else (yc + ch + 52),
                "LIGADO NOS PINOS DE %s DA PLACA" % ("CIMA" if cima else "BAIXO"), 22, TXT, 700)
        pontos = [(x_do(p)[0], xs[i] + cw / 2) for i, (p, _) in enumerate(itens)]
        if cima:
            alturas = _rotas(pontos, y_placa - 46, yc + ch + 62)
        else:
            alturas = _rotas(pontos, y_placa + bh + 46, yc - 62)
        for i, (pino, grupo) in enumerate(itens):
            px, py = x_do(pino)
            cx = xs[i] + cw / 2
            borda = (yc + ch) if cima else yc
            if alturas[i] is None:
                trajeto = [(px, py), (px, borda)]
            else:
                trajeto = [(px, py), (px, alturas[i]), (cx, alturas[i]), (cx, borda)]
            _fio(f, trajeto, cores[pino])
            desenhar_depois.append((xs[i], yc, cw, pino, grupo, cima))

    usados = {(_APELIDO_NANO.get(p, p) if nano else p): c for p, c in cores.items()}
    if nano:
        _placa_nano(f, x0, y_placa, bw, bh, usados, nome_placa, sub_placa)
    else:
        _placa_generica(f, x0, y_placa, bw, bh, [p for p, _ in em_cima], [p for p, _ in em_baixo], usados,
                        nome_placa, sub_placa, esp)
    for x, yc, cw, pino, grupo, cima in desenhar_depois:
        _cartao_de_pino(f, x, yc, cw, ch, cores[pino], pino, grupo, cima)
        f.add('<circle cx="%.1f" cy="%.1f" r="8" fill="%s" stroke="#ffffff" stroke-width="2.5"/>'
              % (x + cw / 2, (yc + ch) if cima else yc, cores[pino]))

    # à esquerda da placa: o programa; à direita: o computador do jogo
    meio = y_placa + bh / 2
    lx, lw = 40.0, x0 - 80
    f.caixa(lx, y_placa + 4, lw, bh - 8, raio=12, fundo="#ffffff", borda=ARDOSIA, traco=3, sombra=True)
    f.faixa_de_cima(lx, y_placa + 4, lw, 46, 12, ARDOSIA)
    f.texto(lx + 18, y_placa + 36, "PROGRAMA DA PLACA", 21, "#ffffff", 700, cabe=lw - 36)
    f.texto(lx + 18, y_placa + 88, arquivo, 21, TXT, 700, cabe=lw - 36)
    linhas = []
    if firmware:
        linhas.append("firmware %s" % firmware)
    if serial:
        linhas.append("serial a %s" % serial)
    if bibliotecas:
        linhas += quebrar("bibliotecas: " + ", ".join(bibliotecas), 18, lw - 36, linhas=3)
    else:
        linhas.append("sem biblioteca para instalar")
    for i, linha in enumerate(linhas[:5]):
        f.texto(lx + 18, y_placa + 122 + i * 27, linha, 18, CINZA, cabe=lw - 36)

    rx = x0 + bw + 76
    rw = W - 40 - rx
    f.add('<path d="M%.1f %.1f H%.1f" stroke="#7f8c8d" stroke-width="16" stroke-linecap="round"/>'
          % (x0 + bw + 46, meio, rx))
    f.add('<path d="M%.1f %.1f H%.1f" stroke="#d5dbe1" stroke-width="5" stroke-linecap="round"/>'
          % (x0 + bw + 46, meio - 3, rx))
    if rede:
        _computador(f, rx, y_placa + 4, rw, bh - 8, "REDE (Wi-Fi)",
                    ["o jogo fala pela rede", "o cabo USB grava o programa", "e alimenta a placa"])
    else:
        _computador(f, rx, y_placa + 4, rw, bh - 8, "TV BOX ou PC",
                    ["pelo cabo USB", "grava o programa", "e alimenta a placa"]
                    + (["serial a %s" % serial] if serial else []))

    # embaixo: a tabela de pinos e os recados
    y = (y_baixo + ch + 84) if em_baixo else (y_placa + bh + 70)
    colunas = 2 if len(pinos) > 9 else 1
    por_coluna = math.ceil(len(pinos) / colunas) if pinos else 1
    tw = 1010.0 if colunas == 2 else 620.0
    th = 46 + 22 + por_coluna * 34 + 18
    recados = [
        ("PRIMEIRA VEZ (passo a passo)", "#1565c0", [
            (True, "1. Abra %s na IDE do Arduino." % arquivo),
            (False, ("Instale antes as bibliotecas: %s." % ", ".join(bibliotecas)) if bibliotecas
             else "Este programa não pede biblioteca nenhuma."),
            (True, "2. Escolha a placa e a porta e grave."),
            (False, ("Monitor Serial a %s: é a velocidade que o programa usa." % serial) if serial
             else "Este programa não usa o Monitor Serial."),
            (True, "3. Ligue um fio de cada vez, conferindo com a tabela de pinos."),
        ]),
        ("CUIDADOS", "#c62828", [
            (True, "Todos os GND juntos:"),
            (False, "placa, fontes e peças no mesmo GND."),
            (True, "Nunca 12 V num pino da placa."),
            (False, "Meça cada fio de sinal antes de ligar."),
            (True, "Desligue tudo da tomada para mexer nos fios."),
        ]),
        ("DE ONDE VEM ESTE DESENHO", "#2e7d32", [
            (True, "Feito pelo Gerador a partir do programa."),
            (False, "Os pinos são exatamente os de %s: mudou o programa, muda o desenho." % arquivo),
            (False, "Que peça usar em cada pino, a fonte e os resistores estão no Leia-me do jogo."),
        ]),
    ]
    rxq = 40 + tw + 24
    rwq = (W - 40 - rxq - 2 * 20) / 3
    prontos = [(t, c, _linhas_do_quadro(itens, rwq - 40)) for t, c, itens in recados]
    altura = max(th, max(46 + 26 + _altura_das_linhas(l) + 14 for _, _, l in prontos))
    f.caixa(40, y, tw, altura, raio=12, fundo="#ffffff", borda=ARDOSIA, traco=3, sombra=True)
    f.faixa_de_cima(40, y, tw, 46, 12, ARDOSIA)
    f.texto(60, y + 32, "TABELA DE PINOS", 22, "#ffffff", 700)
    larg_col = (tw - 40) / colunas
    x_nome = 24 + max([largura(p["pino"], 20, True) for p in pinos] or [60]) + 22
    for i, p in enumerate(pinos):
        col, lin = divmod(i, por_coluna)
        px = 60 + col * larg_col
        py = y + 46 + 40 + lin * 34
        if lin % 2 == 0:
            f.caixa(px - 10, py - 24, larg_col - 4, 34, raio=6, fundo="#f3f6f9")
        cor = cores.get(p["pino"], "#9aa5b1")
        desenhado = not ((p.get("placa") or "") and p["placa"] != "Outras placas" and "Nano" not in p["placa"])
        f.add('<circle cx="%.1f" cy="%.1f" r="8" fill="%s" stroke="%s" stroke-width="2"/>'
              % (px + 4, py - 7, cor if desenhado else "#ffffff", escurecer(cor, 0.3)))
        f.texto(px + 24, py, p["pino"], 20, TXT, 700)
        nome = p["nome"] + ((" (no %s)" % p["placa"].replace("Arduino ", "")) if not desenhado else "")
        larg_nome = min(largura(nome, 20), larg_col * 0.46)
        f.texto(px + x_nome, py, nome, 20, TXT, cabe=larg_col * 0.46)
        if p.get("obs"):
            f.texto(px + x_nome + larg_nome + 16, py, p["obs"], 17, CINZA,
                    cabe=max(larg_col - x_nome - 32 - larg_nome, 60))
    for i, (titulo_q, cor, linhas_q) in enumerate(prontos):
        qx = rxq + i * (rwq + 20)
        _quadro(f, qx, y, rwq, altura, titulo_q, cor)
        _escrever_linhas(f, qx + 20, y + 46 + 36, linhas_q)
    y += altura + 36
    _rodape(f, y, "Tirado do código do jogo: %s" % (detalhe or arquivo))
    return f.svg(y + 62)


# ====================================================================== prancha da placa Zero Delay
_CREDITO = re.compile(r"(?i)cr[eé]dito|ficha|moed|coin|noteiro")


def prancha_zero_delay(jogo: str, portas: list, selo: str = "", detalhe: str = "", sem_credito: bool = False) -> str:
    """O desenho da placa de botões (Zero Delay) com a função de cada borne.

    portas: [{"porta": "QUADRADO", "funcao": "JOGADA ESQUERDA", "opcional": False, "obs": ""}], na ordem
            em que o jogo pede na configuração dos botões.
    sem_credito: a máquina é sempre livre -> o borne do crédito sai tracejado ("só com moedeiro").
    """
    f = Folha()
    n = len(portas)
    com_nome = any(p.get("porta") for p in portas)
    sub = "função de cada borne, tirada do código do jogo"
    if sem_credito:
        sub = "máquina sempre livre: botões e sensores direto na placa, sem cancela · " + sub
    _cabecalho(f, "%s · PLACA ZERO DELAY" % jogo.upper(), sub, selo.upper(),
               [("fio", "cada borne = 2 fios: SINAL e GND"), ("tracejado", "tracejado: opcional")])

    passo = 122.0
    y_topo = 232.0
    y1 = y_topo + 176          # centro da primeira linha
    bx, bw = 930.0, 610.0
    bh = 176 + (n - 1) * passo + 38 + 104
    cx0, cw, ch = 40.0, 740.0, 98.0

    cores = [PALETA[i % len(PALETA)] for i in range(n)]
    opcional = [bool(p.get("opcional")) or (sem_credito and bool(_CREDITO.search(p.get("funcao", "")))) for p in portas]

    f.texto(cx0, y_topo + 6, "NA MÁQUINA", 24, CINZA, 700, extra='letter-spacing="3"')
    # fios (por baixo de tudo)
    for i in range(n):
        cy = y1 + i * passo
        risco = ' stroke-dasharray="20 13"' if opcional[i] else ""
        f.add('<path d="M%.1f %.1f H%.1f" stroke="%s" stroke-width="12" stroke-linecap="round"%s/>'
              % (cx0 + cw, cy - 9, bx + 46, escurecer(cores[i], 0.35), risco))
        f.add('<path d="M%.1f %.1f H%.1f" stroke="%s" stroke-width="7.5" stroke-linecap="round"%s/>'
              % (cx0 + cw, cy - 9, bx + 46, cores[i], risco))
        f.add('<path d="M%.1f %.1f H%.1f" stroke="#3d4852" stroke-width="7.5" stroke-linecap="round"%s/>'
              % (cx0 + cw, cy + 9, bx + 46, risco))

    # a placa verde
    f.caixa(bx, y_topo, bw, bh, raio=22, fundo=f.degrade("#1f7a45", "#145c33"), borda="#0c3a20", traco=5, sombra=True)
    for dx, dy in ((30, 30), (bw - 30, 30), (30, bh - 30), (bw - 30, bh - 30)):
        f.add('<circle cx="%.1f" cy="%.1f" r="10" fill="#e0b83a" stroke="#7a5c00" stroke-width="2"/>'
              % (bx + dx, y_topo + dy))
    f.texto(bx + bw / 2, y_topo + 62, "PLACA ZERO DELAY", 34, "#ffffff", 700, "middle")
    f.texto(bx + bw / 2, y_topo + 94, "encoder USB · os bornes, pelo nome", 19, "#cfe9d8", 400, "middle")
    for i, p in enumerate(portas):
        cy = y1 + i * passo
        f.caixa(bx + 26, cy - 38, bw - 52, 76, raio=10, fundo="#f6f8f7", borda="#0c3a20", traco=1.5)
        f.caixa(bx + 34, cy - 28, 40, 56, raio=6, fundo="#ffffff", borda=cores[i], traco=3)
        f.add('<circle cx="%.1f" cy="%.1f" r="6" fill="%s"/>' % (bx + 54, cy - 10, cores[i]))
        f.add('<circle cx="%.1f" cy="%.1f" r="6" fill="#3d4852"/>' % (bx + 54, cy + 10))
        porta, funcao = (p.get("porta") or "").upper(), (p.get("funcao") or "").upper()
        f.add('<circle cx="%.1f" cy="%.1f" r="17" fill="%s"/>' % (bx + 108, cy, cores[i]))
        f.texto(bx + 108, cy + 7, str(i + 1), 20, "#ffffff", 700, "middle")
        rotulo = ("%s → %s" % (porta, funcao)) if porta else funcao
        f.texto(bx + 140, cy + 9, rotulo, 24, TXT, 700, cabe=bw - 52 - 132)
    rodape_placa = ("a ordem dos bornes na sua placa pode ser outra:", "siga o NOME impresso ao lado de cada um") \
        if com_nome else ("o jogo aprende qual borne é de cada função:", "na configuração, aperte um de cada vez")
    f.texto(bx + bw / 2, y_topo + bh - 52, rodape_placa[0], 18, "#cfe9d8", 400, "middle", cabe=bw - 60)
    f.texto(bx + bw / 2, y_topo + bh - 26, rodape_placa[1], 18, "#cfe9d8", 400, "middle", cabe=bw - 60)

    # os cartões das peças
    for i, p in enumerate(portas):
        cy = y1 + i * passo
        cor = cores[i]
        funcao = (p.get("funcao") or "").upper()
        f.caixa(cx0, cy - ch / 2, cw, ch, raio=14, fundo="#ffffff", borda=cor, traco=3.5, sombra=True,
                extra='stroke-dasharray="18 10"' if opcional[i] else "")
        f.caixa(cx0, cy - ch / 2, 14, ch, raio=7, fundo=cor)
        _peca(f, tipo_de_peca(funcao), cx0 + 92, cy, cor)
        f.texto(cx0 + 176, cy - 6, funcao, 27, TXT, 700, cabe=cw - 200)
        if opcional[i] and sem_credito and _CREDITO.search(funcao):
            dica = "só com moedeiro: na máquina sempre livre não se liga"
        elif opcional[i]:
            dica = "opcional" + ((": " + p["obs"]) if p.get("obs") and "opcional" not in p["obs"].lower() else "")
        else:
            dica = p.get("obs") or ("um fio no borne %s, o outro no GND do mesmo borne" % (p.get("porta") or "dela"))
        f.texto(cx0 + 176, cy + 26, dica, 19, CINZA, cabe=cw - 200)

    # à direita: o aparelho do jogo e a ordem que o jogo pede
    rx = bx + bw + 110
    rw = W - 40 - rx
    _computador(f, rx, y_topo, rw, 200, "TV BOX ou PC",
                ["a placa entra pelo cabo USB", "o jogo a enxerga como um controle USB"])
    usb_y = y_topo + 100
    f.add('<path d="M%.1f %.1f H%.1f" stroke="#3d4852" stroke-width="14" stroke-linecap="round"/>'
          % (bx + bw + 4, usb_y, rx - 4))
    f.add('<path d="M%.1f %.1f H%.1f" stroke="#aab3ba" stroke-width="4" stroke-linecap="round"/>'
          % (bx + bw + 4, usb_y - 3, rx - 4))
    f.texto((bx + bw + rx) / 2, usb_y - 20, "cabo USB", 17, TXT, 700, "middle")

    oy = y_topo + 250
    linhas_ordem = math.ceil(n / 2)
    oh = 46 + 30 + linhas_ordem * 44 + 124
    f.caixa(rx, oy, rw, oh, raio=12, fundo="#ffffff", borda="#f57c00", traco=3, sombra=True)
    f.faixa_de_cima(rx, oy, rw, 46, 12, "#f57c00")
    f.texto(rx + 20, oy + 32, "A ORDEM QUE O JOGO PEDE", 22, "#ffffff", 700, cabe=rw - 40)
    for i, p in enumerate(portas):
        col, lin = divmod(i, linhas_ordem)
        ox = rx + 24 + col * (rw - 48) / 2
        yy = oy + 46 + 44 + lin * 44
        f.add('<circle cx="%.1f" cy="%.1f" r="15" fill="%s"/>' % (ox + 15, yy - 8, cores[i]))
        f.texto(ox + 15, yy - 1, str(i + 1), 18, "#ffffff", 700, "middle")
        f.texto(ox + 42, yy, (p.get("porta") or p.get("funcao") or "").upper(), 21, TXT, 700,
                cabe=(rw - 48) / 2 - 50)
    yy = oy + 46 + 30 + linhas_ordem * 44 + 30
    for linha in quebrar("Na configuração dos botões da placa, o jogo pede um borne de cada vez, nesta ordem, "
                         "e grava. Serve também para testar cada fio.", 19, rw - 44, linhas=3):
        f.texto(rx + 22, yy, linha, 19, CINZA)
        yy += 27

    # embaixo: importante
    y = max(y_topo + bh, oy + oh) + 44
    recados = [
        "Cada borne da Zero Delay tem 2 fios: o SINAL e o GND. O comando vale quando o sinal fecha no GND.",
        "Nunca ligue tensão nos bornes. Sensor de 12 V ou 24 V: só por relé ou optoacoplador.",
        "Comando no lugar errado? No jogo, abra a configuração dos botões da placa: ele pede um de cada vez "
        "e grava de novo.",
        ("Esta é a montagem da máquina sempre livre (sem cancela). Máquina de crédito, com moedeiro e "
         "cancela: use a montagem do Arduino.") if sem_credito else
        "Botão de fliperama: use os contatos COM e NA do micro. Sensor: contato seco (fecha no GND).",
    ]
    larg_col = (W - 80 - 60 - 40) / 2
    prontos = [quebrar(t, 21, larg_col - 60) for t in recados]
    alt_linha = [max(len(prontos[i]), len(prontos[i + 1]) if i + 1 < len(prontos) else 0) for i in (0, 2)]
    altura = 70 + sum(a * 30 + 26 for a in alt_linha) + 10
    f.caixa(40, y, W - 80, altura, raio=14, fundo="#f6f8fa", borda="#d5dbe1", traco=2)
    f.texto(70, y + 46, "IMPORTANTE", 24, "#f57c00", 700, extra='letter-spacing="3"')
    yy = y + 92
    for linha_i, par in enumerate((0, 2)):
        for col in (0, 1):
            k = par + col
            if k >= len(prontos):
                continue
            qx = 70 + col * (larg_col + 40)
            f.add('<circle cx="%.1f" cy="%.1f" r="17" fill="#f57c00"/>' % (qx + 17, yy - 8))
            f.texto(qx + 17, yy - 1, str(k + 1), 19, "#ffffff", 700, "middle")
            for j, linha in enumerate(prontos[k]):
                f.texto(qx + 52, yy + j * 30, linha, 21, TXT)
        yy += alt_linha[linha_i] * 30 + 26
    y += altura + 36
    _rodape(f, y, "Tirado do código do jogo: %s" % (detalhe or "tabela da configuração dos botões"))
    return f.svg(y + 62)
