"""Os diagramas de montagem da eletrônica (Arduino, ESP32, placa de botões) de cada jogo.

Nada aqui é desenhado pelo Gerador nem vem do site: sai do CÓDIGO que ele já
baixou (pasta obras/). Cada jogo guarda no próprio repositório os desenhos de
ligação (png/svg/pdf), os programas da placa (.ino) e as instruções. Este
módulo acha esses arquivos e, de cada programa, tira o MAPA DE PINOS (qual
fio vai em qual pino), que é o que mais se consulta na bancada.

Por isso:
  * funciona sem internet (é o código já sincronizado);
  * jogo novo que trouxer a pasta arduino/ aparece sozinho, sem mexer no Gerador;
  * o diagrama é sempre o do código que será montado -- nunca um desenho velho.

A tela só recebe um id por arquivo. O id vale para o que a varredura achou e
mais nada: o pedido da tela nunca vira caminho de arquivo.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
from pathlib import Path

from .fonte import MARCA_OK, _nome_repo

#: O que a tela mostra direto (imagem) e com que tipo o servidor entrega.
IMAGENS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
           ".svg": "image/svg+xml"}
#: Na ordem de preferência para mostrar (o PNG aparece igual em qualquer PC).
ORDEM_IMAGEM = [".png", ".jpg", ".jpeg", ".webp", ".svg"]
#: O que só abre fora do Gerador (no programa padrão do Windows) e como chamar.
ABRIR_FORA = {".pdf": "PDF", ".html": "Página", ".htm": "Página", ".mp4": "Vídeo", ".txt": "Texto", ".md": "Texto"}

PASTAS_FORA = {".git", ".import", ".godot", ".gradle", "node_modules", "__pycache__", "hit-music-operacao"}
_PASTA_DE_ELETRONICA = re.compile(r"(?i)arduino|esp32|esp8266|eletr[oô]nica|hardware|firmware|diagrama|ligac|ligaç")
_NOME_DE_DESENHO = re.compile(r"(?i)ligac|ligaç|diagrama|montagem|esquema|pinagem|zero[ _-]?delay|wiring|fiac|fiaç")

LIMITE_ARQUIVOS = 80_000          # repositório maior que isto: para de procurar (não trava a tela)
LIMITE_IMAGEM = 40 * 1024 * 1024
LIMITE_SKETCH = 2 * 1024 * 1024
LIMITE_TEXTO = 512 * 1024

_ACENTOS = {
    "ligacao": "ligação", "ligacoes": "ligações", "rele": "relé", "unica": "única", "botao": "botão",
    "botoes": "botões", "led": "LED", "leds": "LEDs", "arduino": "Arduino", "esp32": "ESP32", "usb": "USB",
    "h": "H", "pc": "PC", "ir": "IR", "fiacao": "fiação", "eletronica": "eletrônica", "visao": "visão",
    "alimentacao": "alimentação", "conexao": "conexão", "conexoes": "conexões", "mecanica": "mecânica",
    "nano": "Nano", "uno": "Uno", "mega": "Mega", "lm393": "LM393", "video": "vídeo", "codigo": "código",
    "saida": "saída", "saidas": "saídas", "credito": "crédito", "configuracao": "configuração",
    "fim": "fim", "esq": "esquerda", "dir": "direita",
}


def titulo_legivel(nome: str) -> str:
    """"ligacao_arduino_rele" -> "Ligação Arduino relé"; "MONTAGEM_3_MECANICA" -> "Montagem 3 mecânica"."""
    palavras = [p for p in re.split(r"[\s_\-.]+", nome) if p]
    gritando = nome.upper() == nome     # nome todo em maiúsculas: não há sigla para preservar
    saida = []
    for p in palavras:
        baixo = p.lower()
        if baixo in _ACENTOS:
            saida.append(_ACENTOS[baixo])
        elif gritando or (p.isupper() and len(p) > 3):
            saida.append(baixo)
        else:
            saida.append(p if any(c.isupper() for c in p[1:]) else baixo)
    texto = re.sub(r"(?i)\bleia me\b", "Leia-me", " ".join(saida).strip())
    return texto[:1].upper() + texto[1:] if texto else nome


def _ordem_natural(texto: str):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", texto)]


# ====================================================================== o mapa de pinos de um sketch
_VALOR_PINO = r"(A\d{1,2}|\d{1,2})"
_DEFINE = re.compile(rf"^\s*#\s*define\s+([A-Za-z_]\w*)\s+\(?\s*{_VALOR_PINO}\s*\)?\s*(?://(.*)|/\*(.*?)\*/.*)?$")
_CONST = re.compile(r"^\s*(?:static\s+)?(?:const|constexpr)\s+(?:static\s+)?(?:unsigned\s+)?"
                    r"(?:uint8_t|int8_t|uint16_t|int|byte|char|short|long|gpio_num_t)\s+(.+?);\s*(?://(.*)|/\*(.*?)\*/.*)?$")
_UMA_CONST = re.compile(rf"^\s*([A-Za-z_]\w*)\s*=\s*{_VALOR_PINO}\s*$")
_VETOR = re.compile(r"^\s*([A-Za-z_]\w*)\s*\[[^\]]*\]\s*=\s*\{([^}]*)\}\s*$")
_CONDICAO = re.compile(r"^\s*#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)$")
_INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]')
_SERIAL = re.compile(r"\bSerial\.begin\s*\(\s*(\d{3,7})\s*\)")
_FIRMWARE = re.compile(r'^\s*#\s*define\s+(?:VERSAO|VERSION|FIRMWARE|FW_VERSION|VERSAO_FIRMWARE)\s+"([^"]{1,40})"')
_PECA_DE_PINO = re.compile(r"^(?:PIN|PINO|PINS|PINOS|GPIO|IN[1-4]|EN[AB]?|[RL]PWM|SDA|SCL|DIN)$")
_NOMES_DE_PINO = {"LED_STATUS", "LED_PLACA", "LED_BUILTIN"}
_BIBLIOTECAS_DE_CASA = {"arduino.h", "stdlib.h", "stdio.h", "string.h", "stdarg.h", "stdint.h", "math.h",
                        "esp_random.h"}
_PLACAS = [
    (re.compile(r"ATmega2560|ATmega1280"), "Arduino Mega"),
    (re.compile(r"ATmega328"), "Arduino Uno/Nano"),
    (re.compile(r"ATmega32U4"), "Arduino Leonardo/Micro"),
    (re.compile(r"ESP32"), "ESP32"),
    (re.compile(r"ESP8266"), "ESP8266"),
]


def _eh_nome_de_pino(nome: str) -> bool:
    if nome.upper() in _NOMES_DE_PINO:
        return True
    return any(_PECA_DE_PINO.match(p) for p in nome.upper().split("_"))


def _nome_amigavel(nome: str) -> str:
    """PINO_FITA_1 -> "Fita 1"; FC_ABERTA_PINO -> "FC aberta"; PONTE_IN1 -> "Ponte IN1"."""
    pecas = []
    for p in nome.split("_"):
        if not p or p.upper() in ("PIN", "PINO", "PINS", "PINOS", "GPIO"):
            continue
        m = re.fullmatch(r"([A-Za-z]{4,})(\d+)", p)   # FITA1 -> "Fita 1" (IN1, D0 e A0 ficam inteiros)
        pecas += [m.group(1), m.group(2)] if m else [p]
    if not pecas:
        return nome
    saida = []
    for p in pecas:
        baixo = p.lower()
        if baixo in _ACENTOS:
            saida.append(_ACENTOS[baixo])
        elif p.isdigit() or len(p) <= 3:
            saida.append(p.upper())          # siglas: FC, IN1, SDA, D0, A0, ESQ
        else:
            saida.append(baixo)
    texto = " ".join(saida)
    return texto[:1].upper() + texto[1:]


def _rotulo_do_pino(valor: str, esp: bool) -> str:
    if valor.upper().startswith("A"):
        return valor.upper()
    return f"GPIO {int(valor)}" if esp else f"D{int(valor)}"


def _placa_da_condicao(texto: str):
    """Só condição de PLACA vira rótulo ("Arduino Mega"); liga/desliga de recurso não."""
    for padrao, nome in _PLACAS:
        if padrao.search(texto):
            return nome
    return None


def ler_sketch(texto: str, caminho: str = "") -> dict:
    """O que dá para saber de um programa de placa sem abri-lo na IDE.

    Devolve: placa, velocidade da serial, firmware, bibliotecas e os pinos
    (na ordem em que aparecem no programa, que é a ordem que o autor pensou).
    """
    esp = bool(re.search(r"(?i)esp32|esp8266", caminho)) or bool(re.search(r"\bESP32\b|WiFi\.h|ESP8266", texto))
    pinos, bibliotecas, vistos = [], [], set()
    serial = firmware = ""
    pilha = []  # rótulo de placa de cada #if aberto (None = não é condição de placa)

    def placa_atual():
        for rotulo in reversed(pilha):
            if rotulo:
                return rotulo
        return ""

    def anotar(nome, valor, obs, sufixo=""):
        if valor.isdigit() and int(valor) > 53:
            return
        chave = (nome, sufixo, valor.upper(), placa_atual())
        if chave in vistos:
            return
        vistos.add(chave)
        pinos.append({"pino": _rotulo_do_pino(valor, esp), "nome": (_nome_amigavel(nome) + sufixo).strip(),
                      "codigo": nome, "obs": (obs or "").strip(" \t-—:"), "placa": placa_atual()})

    em_bloco = False
    for linha in texto.splitlines():
        # comentário de bloco de várias linhas: pula (é onde ficam os manuais dentro do sketch)
        if em_bloco:
            if "*/" in linha:
                em_bloco = False
            continue
        limpa = linha.strip()
        if limpa.startswith("/*") and "*/" not in limpa:
            em_bloco = True
            continue
        if not limpa or limpa.startswith("//"):
            continue

        m = _CONDICAO.match(linha)
        if m:
            tipo, resto = m.group(1), m.group(2)
            if tipo in ("if", "ifdef", "ifndef"):
                rotulo = _placa_da_condicao(resto)
                if rotulo and (tipo == "ifndef" or re.search(r"!\s*defined", resto)):
                    rotulo = None  # "se NÃO for tal placa": não dá para dar nome
                pilha.append(rotulo)
            elif tipo == "elif" and pilha:
                pilha[-1] = _placa_da_condicao(resto)
            elif tipo == "else" and pilha:
                pilha[-1] = "Outras placas" if pilha[-1] else None
            elif tipo == "endif" and pilha:
                pilha.pop()
            continue

        m = _INCLUDE.match(linha)
        if m:
            nome = m.group(1).strip()
            if nome.lower() not in _BIBLIOTECAS_DE_CASA and not nome.lower().startswith(("avr/", "util/")):
                limpo = re.sub(r"\.h$", "", nome)
                if limpo not in bibliotecas:
                    bibliotecas.append(limpo)
            continue

        m = _FIRMWARE.match(linha)
        if m and not firmware:
            firmware = m.group(1).split(":")[-1].strip()
            continue

        m = _SERIAL.search(linha)
        if m and not serial:
            serial = m.group(1)

        m = _DEFINE.match(linha)
        if m:
            if _eh_nome_de_pino(m.group(1)):
                anotar(m.group(1), m.group(2), m.group(3) or m.group(4))
            continue

        m = _CONST.match(linha)
        if m:
            corpo, obs = m.group(1), m.group(2) or m.group(3)
            v = _VETOR.match(corpo)
            if v:
                if _eh_nome_de_pino(v.group(1)):
                    valores = [x.strip() for x in v.group(2).split(",") if x.strip()]
                    if valores and all(re.fullmatch(_VALOR_PINO, x) for x in valores):
                        for i, valor in enumerate(valores, 1):
                            anotar(v.group(1), valor, obs if i == 1 else "", sufixo=f" {i}")
                continue
            for parte in corpo.split(","):
                u = _UMA_CONST.match(parte)
                if u and _eh_nome_de_pino(u.group(1)):
                    anotar(u.group(1), u.group(2), obs)
    return {"placa": "ESP32" if esp else "Arduino", "serial": serial, "firmware": firmware,
            "bibliotecas": bibliotecas, "pinos": pinos}


# ====================================================================== achar os arquivos de um jogo
def _pular_pasta(nome: str, pai: str) -> bool:
    baixo = nome.lower()
    return (baixo in PASTAS_FORA or nome.startswith(".") or baixo.startswith("backup_")
            or (baixo == "build" and pai.lower() == "android"))


def varrer(raiz: Path) -> dict:
    """O que há de eletrônica dentro de UMA pasta de código.

    Devolve caminhos (ainda sem id):
      desenhos: [{"titulo", "local", "imagem": Path, "extras": [(rotulo, Path)]}]
      sketches: [{"nome", "local", "arquivo": Path, "teste": bool, + o que ler_sketch devolve}]
      outros:   [{"titulo", "local", "tipo", "arquivo": Path}]
    """
    raiz = Path(raiz)
    grupos = {}     # (pasta relativa, nome sem extensão) -> {extensão: Path}
    sketches = []
    vistos = 0
    for atual, pastas, arquivos in os.walk(raiz):
        pai = os.path.basename(atual)
        pastas[:] = sorted(p for p in pastas if not _pular_pasta(p, pai))
        rel_pasta = Path(atual).relative_to(raiz)
        na_eletronica = any(_PASTA_DE_ELETRONICA.search(p) for p in rel_pasta.parts)
        for nome in sorted(arquivos):
            vistos += 1
            if vistos > LIMITE_ARQUIVOS:
                break
            base, ext = os.path.splitext(nome)
            ext = ext.lower()
            caminho = Path(atual) / nome
            if ext == ".ino":
                sketches.append(caminho)
                continue
            if ext not in IMAGENS and ext not in ABRIR_FORA:
                continue
            tem_nome = bool(_NOME_DE_DESENHO.search(base))
            if ext in (".txt", ".md"):
                if not na_eletronica:      # README do jogo não é instrução de montagem
                    continue
            elif not (na_eletronica or tem_nome):
                continue
            grupos.setdefault((rel_pasta.as_posix(), base.lower()), {})[ext] = caminho
        if vistos > LIMITE_ARQUIVOS:
            break

    def tamanho(p):
        try:
            return p.stat().st_size
        except OSError:
            return -1

    desenhos, outros = [], []
    for (pasta, _base), formatos in sorted(grupos.items(), key=lambda kv: (kv[0][0], _ordem_natural(kv[0][1]))):
        imagem = next((formatos[e] for e in ORDEM_IMAGEM
                       if e in formatos and 0 < tamanho(formatos[e]) <= LIMITE_IMAGEM), None)
        local = "" if pasta == "." else pasta
        if imagem is not None:
            extras = [(ABRIR_FORA[e], formatos[e]) for e in (".pdf", ".html", ".htm", ".mp4") if e in formatos]
            desenhos.append({"titulo": titulo_legivel(imagem.stem), "local": local, "imagem": imagem,
                             "extras": extras})
            continue
        for ext, caminho in sorted(formatos.items()):
            if ext in ABRIR_FORA and 0 < tamanho(caminho) and (ext not in (".txt", ".md")
                                                              or tamanho(caminho) <= LIMITE_TEXTO):
                outros.append({"titulo": titulo_legivel(caminho.stem), "local": local, "tipo": ABRIR_FORA[ext],
                               "arquivo": caminho})

    por_nome = {}
    for d in desenhos:
        por_nome.setdefault(d["imagem"].stem.lower(), []).append(d)
    soltos = []
    for o in outros:
        donos = por_nome.get(o["arquivo"].stem.lower(), [])
        if len(donos) == 1 and o["tipo"] in ("Página", "PDF") and all(r != o["tipo"] for r, _ in donos[0]["extras"]):
            donos[0]["extras"].append((o["tipo"], o["arquivo"]))
        else:
            soltos.append(o)
    outros = soltos

    lidos = []
    for caminho in sorted(sketches, key=lambda p: _ordem_natural(p.relative_to(raiz).as_posix())):
        if not 0 < tamanho(caminho) <= LIMITE_SKETCH:
            continue
        try:
            texto = caminho.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = caminho.relative_to(raiz)
        dados = ler_sketch(texto, rel.as_posix())
        local = rel.parent.as_posix()
        dados.update({"nome": titulo_legivel(caminho.stem), "local": "" if local == "." else local,
                      "arquivo": caminho, "teste": bool(re.search(r"(?i)teste|test_|_test|exemplo|demo", caminho.stem))})
        lidos.append(dados)
    lidos.sort(key=lambda s: (s["teste"], _ordem_natural(s["local"] + "/" + s["nome"])))
    return {"desenhos": desenhos, "sketches": lidos, "outros": outros}


# ====================================================================== o catálogo que a tela mostra
def _digital(caminho: Path) -> str:
    """Identidade do CONTEÚDO (dois jogos com o mesmo arquivo mostram um só)."""
    h = hashlib.sha1()
    try:
        with open(caminho, "rb") as f:
            for bloco in iter(lambda: f.read(1024 * 1024), b""):
                h.update(bloco)
    except OSError:
        return ""
    return h.hexdigest()


def _programas(sketches: list) -> int:
    """Quantos programas de placa o jogo tem de verdade (os de bancada só contam se forem os únicos)."""
    return sum(1 for s in sketches if not s.get("teste")) or len(sketches)


class Diagramas:
    """O que há de eletrônica em cada jogo do catálogo, com um id para cada arquivo."""

    def __init__(self, pastas):
        self.pastas = pastas
        self._trava = threading.Lock()
        self._varridas = {}    # (pasta em obras/, escopo) -> resultado de varrer(), com id em cada arquivo
        self._arquivos = {}    # id -> Path: a lista FECHADA do que a tela pode pedir

    # ---------------------------------------------------------------- pastas
    def obra_de(self, repo: str):
        """A pasta extraída mais nova deste repositório (None se ainda não baixou)."""
        base = _nome_repo(repo or "")
        if not base:
            return None
        exato = re.compile(rf"^{re.escape(base)}-[0-9a-f]{{12}}$")
        try:
            candidatas = [p for p in self.pastas.obras.iterdir()
                          if p.is_dir() and exato.match(p.name) and (p / MARCA_OK).exists()]
        except OSError:
            return None
        if not candidatas:
            return None
        return max(candidatas, key=lambda p: (p / MARCA_OK).stat().st_mtime)

    @staticmethod
    def escopo_de(variante: dict) -> str:
        """Onde procurar dentro do repositório: ele todo, ou a pasta do jogo quando o
        repositório guarda várias coisas ("grid_blast/godot" -> procura em "grid_blast")."""
        pasta = (variante.get("pasta") or "").strip("/")
        return pasta.split("/")[0] if pasta else ""

    # ---------------------------------------------------------------- ids
    def _registrar(self, caminho: Path) -> str:
        try:
            est = caminho.stat()
            marca = f"{caminho}|{est.st_size}|{est.st_mtime_ns}"
        except OSError:
            marca = str(caminho)
        ident = hashlib.sha256(marca.encode("utf-8", "replace")).hexdigest()[:24]
        self._arquivos[ident] = caminho
        return ident

    def caminho(self, ident: str):
        """O arquivo de um id (None se a varredura não o conhece ou ele saiu de obras/)."""
        with self._trava:
            caminho = self._arquivos.get(str(ident or ""))
        if caminho is None:
            return None
        try:
            real = caminho.resolve()
            real.relative_to(self.pastas.obras.resolve())
        except (OSError, ValueError):
            return None
        return real if real.is_file() else None

    def imagem(self, ident: str):
        """(Path, tipo) de um desenho que a tela pode mostrar; None para o resto."""
        caminho = self.caminho(ident)
        if caminho is None or caminho.suffix.lower() not in IMAGENS:
            return None
        try:
            if caminho.stat().st_size > LIMITE_IMAGEM:
                return None
        except OSError:
            return None
        return caminho, IMAGENS[caminho.suffix.lower()]

    # ---------------------------------------------------------------- varredura (com memória)
    def _da_obra(self, obra: Path, escopo: str) -> dict:
        chave = (obra.name, escopo)
        pronto = self._varridas.get(chave)
        if pronto is not None:
            return pronto
        raiz = obra / escopo if escopo else obra
        bruto = varrer(raiz) if raiz.is_dir() else {"desenhos": [], "sketches": [], "outros": []}
        resultado = {"desenhos": [], "sketches": [], "outros": []}
        for d in bruto["desenhos"]:
            resultado["desenhos"].append({
                "id": self._registrar(d["imagem"]), "titulo": d["titulo"], "local": d["local"],
                "digital": _digital(d["imagem"]),
                "extras": [{"id": self._registrar(c), "rotulo": r} for r, c in d["extras"]]})
        for s in bruto["sketches"]:
            item = {k: v for k, v in s.items() if k != "arquivo"}
            item.update({"id": self._registrar(s["arquivo"]), "arquivo": s["arquivo"].name,
                         "digital": _digital(s["arquivo"])})
            resultado["sketches"].append(item)
        for o in bruto["outros"]:
            resultado["outros"].append({"id": self._registrar(o["arquivo"]), "titulo": o["titulo"],
                                        "local": o["local"], "tipo": o["tipo"], "arquivo": o["arquivo"].name,
                                        "digital": _digital(o["arquivo"])})
        self._varridas[chave] = resultado
        return resultado

    def _limpar_memoria(self, em_uso: set):
        """Commit antigo que saiu do cache: esquece a varredura e os ids dele."""
        for chave in [c for c in self._varridas if c not in em_uso]:
            del self._varridas[chave]
        try:
            raiz = self.pastas.obras.resolve()
        except OSError:
            return
        vivas = {raiz / nome for nome, _ in em_uso}
        for ident, caminho in list(self._arquivos.items()):
            if not any(pasta in caminho.parents for pasta in vivas) and not any(
                    pasta in caminho.resolve().parents for pasta in vivas):
                del self._arquivos[ident]

    # ---------------------------------------------------------------- o que a tela recebe
    def montar(self, jogos: list) -> dict:
        """O catálogo, jogo a jogo. `jogos` é a lista do site (com as variantes)."""
        with self._trava:
            saida, em_uso = [], set()
            for jogo in jogos or []:
                variantes = jogo.get("variantes") or []
                fontes = {}  # (repo, escopo) -> [nomes dos aparelhos]
                for v in variantes:
                    repo = v.get("repo") or ""
                    if repo:
                        fontes.setdefault((repo, self.escopo_de(v)), []).append(
                            v.get("aparelho") or v.get("nome") or v.get("id") or "")
                item = {"slug": jogo.get("slug", ""), "titulo": jogo.get("titulo", ""),
                        "cor": jogo.get("cor") or "#2f8bff", "baixado": False,
                        "desenhos": [], "sketches": [], "outros": []}
                achados = {"desenhos": {}, "sketches": {}, "outros": {}}
                for (repo, escopo), aparelhos in fontes.items():
                    obra = self.obra_de(repo)
                    if obra is None:
                        continue
                    item["baixado"] = True
                    em_uso.add((obra.name, escopo))
                    resultado = self._da_obra(obra, escopo)
                    for tipo in achados:
                        for x in resultado[tipo]:
                            # o mesmo arquivo em dois repositórios (TV Box e Windows) aparece uma vez só
                            chave = (x.get("arquivo") or x["titulo"], x["digital"] or x["id"])
                            if chave in achados[tipo]:
                                achados[tipo][chave]["de"].extend(aparelhos)
                            else:
                                achados[tipo][chave] = {**x, "de": list(aparelhos)}
                varias = len(fontes) > 1
                for tipo, itens in achados.items():
                    for x in itens.values():
                        x.pop("digital", None)
                        todos = sum(len(a) for a in fontes.values())
                        x["de"] = sorted(set(x["de"])) if varias and len(x["de"]) < todos else []
                        item[tipo].append(x)
                item["tem"] = bool(item["desenhos"] or item["sketches"] or item["outros"])
                saida.append(item)
            self._limpar_memoria(em_uso)
        return {
            "jogos": saida,
            "resumo": {"com": sum(1 for j in saida if j["tem"]),
                       "desenhos": sum(len(j["desenhos"]) for j in saida),
                       # os de teste (bancada) não contam: a tela mostra à parte
                       "sketches": sum(_programas(j["sketches"]) for j in saida),
                       "faltam": sum(1 for j in saida if not j["baixado"])},
        }
