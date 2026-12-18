"""Os diagramas de montagem da eletrônica (Arduino, ESP32, placa de botões) de cada jogo.

Nada aqui vem do site: sai do CÓDIGO que o Gerador já baixou (pasta obras/).
Cada jogo guarda no próprio repositório os desenhos de ligação (png/svg/pdf),
os programas da placa (.ino) e as instruções. Este módulo acha esses arquivos
e tira do código o que mais se consulta na bancada:

  * de cada programa de placa, o MAPA DE PINOS (qual fio vai em qual pino):
    o .ino do Arduino/ESP32 e o code.py/main.py da Raspberry Pi Pico;
  * da configuração dos botões do jogo, a função de cada BORNE da placa
    Zero Delay.

A montagem de um jogo é separada em MÓDULOS (a placa Zero Delay, cada versão
do Arduino, os LEDs...), porque a mesma máquina pode ser montada de mais de
um jeito: máquina sempre livre (só a placa de botões) ou máquina de crédito
(Arduino com moedeiro e cancela).

O desenho feito à mão que o jogo traz vem sempre primeiro. Para o módulo que
ainda não tem desenho, o Gerador desenha a prancha no MESMO padrão (desenho.py),
só com o que está escrito no código.

Por isso:
  * funciona sem internet (é o código já sincronizado);
  * jogo novo que trouxer a pasta arduino/ aparece sozinho, sem mexer no Gerador;
  * o diagrama é sempre o do código que será montado -- nunca um desenho velho.

A tela só recebe um id por arquivo. O id vale para o que a varredura achou e
mais nada: o pedido da tela nunca vira caminho de arquivo.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from pathlib import Path

from . import VERSAO, desenho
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

#: O texto que o Gerador mostra dentro dele mesmo (as instruções de montagem).
TEXTOS = {".md", ".txt"}
#: O programa que uma placa com Python roda sozinha ao ligar (CircuitPython: code.py; MicroPython: main.py).
PROGRAMAS_PYTHON = {"code.py", "main.py"}
# o que a tela pode mostrar como código de placa: o programa e as abas dele
CODIGOS = {".ino": "arduino", ".h": "arduino", ".hpp": "arduino", ".cpp": "arduino", ".c": "arduino",
           ".py": "python"}
ABAS_DO_SKETCH = {".h", ".hpp", ".cpp", ".c"}     # a IDE do Arduino compila junto com o .ino da pasta

LIMITE_ARQUIVOS = 80_000          # repositório maior que isto: para de procurar (não trava a tela)
LIMITE_IMAGEM = 40 * 1024 * 1024
LIMITE_SKETCH = 2 * 1024 * 1024
LIMITE_TEXTO = 512 * 1024
LIMITE_SCRIPT = 1024 * 1024

_ACENTOS = {
    "ligacao": "ligação", "ligacoes": "ligações", "rele": "relé", "unica": "única", "botao": "botão",
    "botoes": "botões", "led": "LED", "leds": "LEDs", "arduino": "Arduino", "esp32": "ESP32", "usb": "USB",
    "h": "H", "pc": "PC", "ir": "IR", "fiacao": "fiação", "eletronica": "eletrônica", "visao": "visão",
    "alimentacao": "alimentação", "conexao": "conexão", "conexoes": "conexões", "mecanica": "mecânica",
    "nano": "Nano", "uno": "Uno", "mega": "Mega", "lm393": "LM393", "video": "vídeo", "codigo": "código",
    "saida": "saída", "saidas": "saídas", "credito": "crédito", "configuracao": "configuração",
    "fim": "fim", "esq": "esquerda", "dir": "direita",
    "zero": "Zero", "delay": "Delay", "pico": "Pico", "pot": "potenciômetro",
    "potenciometro": "potenciômetro", "btn": "botão",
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


# ====================================================================== o programa de uma placa com Python (Pico)
PLACA_PICO = "Raspberry Pi Pico"
_PY_DE_PLACA = re.compile(r"^\s*(?:import\s+(?:board|machine)\b|from\s+(?:board|machine)\s+import\b)", re.M)
_PY_IMPORT = re.compile(r"^\s*(?:import\s+([A-Za-z_][\w.]*(?:\s*,\s*[A-Za-z_][\w.]*)*)|from\s+([A-Za-z_][\w.]*)\s+import\b)")
# CircuitPython:  pot = analogio.AnalogIn(board.GP26)      botao = digitalio.DigitalInOut(board.GP15)
_PY_CIRCUIT = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*([A-Za-z_][\w.]*)\s*\(\s*board\.([A-Z][A-Z0-9_]*)\b(.*)$")
# MicroPython:    botao = Pin(15, Pin.IN, Pin.PULL_UP)     pot = ADC(26)     pot = ADC(Pin(26))
_PY_MICRO = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*(?:machine\.)?(Pin|ADC|PWM)\s*\(\s*(?:(?:machine\.)?Pin\s*\(\s*)?"
                       r"(\d{1,2})\b(.*)$")
_PY_MAIS_PINOS = re.compile(r"\bboard\.([A-Z][A-Z0-9_]*)\b")
_PY_USO = re.compile(r"^\s*([A-Za-z_]\w*)\.(switch_to_input|switch_to_output|direction|pull)\b(.*)$")
#: O que já vem na placa (não precisa copiar para a pasta lib).
_PY_DE_CASA = {
    "board", "machine", "digitalio", "analogio", "pwmio", "busio", "bitbangio", "usb_hid", "usb_cdc", "usb_midi",
    "microcontroller", "supervisor", "storage", "rotaryio", "keypad", "countio", "pulseio", "rtc", "alarm", "rp2",
    "time", "utime", "struct", "ustruct", "math", "random", "os", "uos", "sys", "gc", "json", "ujson", "array",
    "binascii", "collections", "errno", "io", "re", "select", "micropython", "_thread", "neopixel_write",
}
#: O pino físico (a perna numerada da placa) de cada GP da Raspberry Pi Pico.
_PERNA_DA_PICO = {0: 1, 1: 2, 2: 4, 3: 5, 4: 6, 5: 7, 6: 9, 7: 10, 8: 11, 9: 12, 10: 14, 11: 15, 12: 16, 13: 17,
                  14: 19, 15: 20, 16: 21, 17: 22, 18: 24, 19: 25, 20: 26, 21: 27, 22: 29, 26: 31, 27: 32, 28: 34}


def eh_programa_python(nome: str, texto: str) -> bool:
    """code.py/main.py que fala com os pinos da placa (ferramenta em Python do jogo não é programa de placa)."""
    return nome.lower() in PROGRAMAS_PYTHON and bool(_PY_DE_PLACA.search(texto or ""))


def _nome_de_variavel(nome: str) -> str:
    """botao -> "Botão"; pot -> "Potenciômetro"; sensor_fim_esq -> "Sensor fim esquerda"."""
    pecas = [p for p in nome.split("_") if p and p.lower() not in ("pin", "pino", "gpio")]
    if not pecas:
        return nome
    texto = " ".join(_ACENTOS.get(p.lower(), p.lower()) for p in pecas)
    return texto[:1].upper() + texto[1:]


def ler_programa_python(texto: str, caminho: str = "") -> dict:
    """O mesmo que ler_sketch, para o programa em Python de uma placa (Raspberry Pi Pico).

    Entende o CircuitPython (board.GP15) e o MicroPython (Pin(15)). O LED da
    própria placa fica de fora: não é fio para ligar.
    """
    texto = texto or ""
    circuit = bool(re.search(r"^\s*(?:import\s+board\b|from\s+board\s+import\b)", texto, re.M))
    pinos, bibliotecas, por_variavel = [], [], {}

    def anotar(variavel, pino, tipo, obs, ordem=0):
        if any(p["pino"] == pino and p["codigo"] == variavel for p in pinos):
            return
        nome = _nome_de_variavel(variavel) + (" %d" % ordem if ordem else "")
        item = {"pino": pino, "nome": nome, "codigo": variavel, "obs": "", "placa": "",
                "_tipo": tipo, "_obs": (obs or "").strip(" \t-—:")}
        pinos.append(item)
        por_variavel.setdefault(variavel, []).append(item)

    for linha in texto.splitlines():
        codigo, _, comentario = linha.partition("#")
        if not codigo.strip():
            continue
        m = _PY_IMPORT.match(codigo)
        if m:
            for nome in (m.group(1) or m.group(2) or "").split(","):
                raiz = nome.strip().split(".")[0]
                if raiz and raiz not in _PY_DE_CASA and raiz not in bibliotecas:
                    bibliotecas.append(raiz)
            continue
        m = _PY_CIRCUIT.match(codigo)
        if m:
            variavel, classe, pino, resto = m.groups()
            # o encoder do volante usa dois pinos na mesma linha: IncrementalEncoder(board.GP2, board.GP3)
            todos = [x for x in [pino] + _PY_MAIS_PINOS.findall(resto) if not x.startswith(("LED", "NEOPIXEL"))]
            classe = classe.split(".")[-1]
            tipo = ("analogica" if classe == "AnalogIn" else "pwm" if classe == "PWMOut" else
                    "saida" if "OUTPUT" in resto else "")
            for n, um in enumerate(todos, 1):
                anotar(variavel, um, tipo, comentario if n == 1 else "", n if len(todos) > 1 else 0)
            continue
        m = _PY_MICRO.match(codigo)
        if m:
            variavel, classe, numero, resto = m.groups()
            if int(numero) > 28 or int(numero) == 25:      # 25 é o LED da própria Pico
                continue
            tipo = ("analogica" if classe == "ADC" else "pwm" if classe == "PWM" else
                    "saida" if "Pin.OUT" in resto else
                    "sobe" if "PULL_UP" in resto else "desce" if "PULL_DOWN" in resto else
                    "entrada" if "Pin.IN" in resto else "")
            anotar(variavel, "GP%d" % int(numero), tipo, comentario)
            continue
        m = _PY_USO.match(codigo)
        for item in por_variavel.get(m.group(1), []) if m else []:
            como, resto = m.group(2), m.group(3)
            if item["_tipo"] in ("analogica", "pwm"):
                continue
            if como == "switch_to_output" or "OUTPUT" in resto:
                item["_tipo"] = "saida"
            elif "Pull.UP" in resto:
                item["_tipo"] = "sobe"
            elif "Pull.DOWN" in resto:
                item["_tipo"] = "desce"
            elif como == "switch_to_input" or "INPUT" in resto:
                item["_tipo"] = item["_tipo"] or "entrada"

    pico = bool(re.search(r"(?i)\bpico\b|rp2040", texto + " " + caminho)) or any(
        re.fullmatch(r"GP\d{1,2}", p["pino"]) for p in pinos)
    como_liga = {"analogica": "entrada analógica", "pwm": "saída PWM", "saida": "saída",
                 "sobe": "fecha no GND", "desce": "fecha no 3V3", "entrada": "entrada"}
    for p in pinos:
        # o que mais se procura na bancada vem primeiro (a tela corta o fim da linha)
        partes = []
        m = re.fullmatch(r"GP(\d{1,2})", p["pino"])
        if pico and m and int(m.group(1)) in _PERNA_DA_PICO:
            partes.append("pino %d" % _PERNA_DA_PICO[int(m.group(1))])
        partes += [como_liga.get(p.pop("_tipo"), ""), p.pop("_obs")]
        p["obs"] = " · ".join(x for x in partes if x)
    return {"placa": PLACA_PICO if pico else "Placa com Python", "serial": "", "firmware": "",
            "linguagem": "CircuitPython" if circuit else "MicroPython", "bibliotecas": bibliotecas, "pinos": pinos}


# ====================================================================== os bornes da placa de botões
_SEQUENCIA = re.compile(r"^const\s+SEQUENCIA\b[^=\n]*=\s*\[(.*?)^\]", re.S | re.M)
_PASSO = re.compile(r'\[\s*"([A-Za-z_]\w*)"\s*,\s*"((?:[^"\\]|\\.)*)"\s*(?:,\s*(true|false)\s*)?,?\s*\]')
_ZERO_DELAY = re.compile(r"(?i)zero[ _-]?delay")


def ler_controles(texto: str) -> list:
    """A tabela que o próprio jogo usa na configuração dos botões da placa.

    Os jogos declaram a sequência do assistente assim:
        const SEQUENCIA = [["input_start", "STR  ·  START"], ["input_credito", "FICHA\n(opcional)", false]]
    Devolve, na ordem do jogo: [{"acao", "porta", "funcao", "obs", "opcional"}]
    ("porta" fica vazia quando o jogo não diz o nome do borne: ele aprende na hora).
    """
    m = _SEQUENCIA.search(texto or "")
    if not m:
        return []
    portas = []
    for acao, rotulo, obrigatorio in _PASSO.findall(m.group(1)):
        linhas = [x.strip() for x in rotulo.replace("\\n", "\n").replace('\\"', '"').split("\n") if x.strip()]
        principal = linhas[0] if linhas else ""
        obs = " ".join(linhas[1:]).strip("() ")
        if "·" in principal:
            porta, funcao = [x.strip() for x in principal.split("·", 1)]
        else:
            porta, funcao = "", principal
        if not funcao:
            continue
        portas.append({"acao": acao, "porta": porta, "funcao": funcao, "obs": obs,
                       "opcional": obrigatorio == "false" or "opcional" in obs.lower()})
    return portas if len(portas) >= 2 else []


# ====================================================================== os módulos da montagem
MODULO_ZERO_DELAY = "zero-delay"
MODULO_GERAL = "geral"
_ATUADOR = re.compile(r"(?i)rel[eé]|servo|cancela|trava|ponte")
_MOEDA = re.compile(r"(?i)ficha|coin|moed|cr[eé]dit|noteiro")


def tem_cancela(sketch: dict) -> bool:
    """O programa cuida de moedeiro E de cancela (relé, servo, ponte H)? É a montagem da máquina de crédito."""
    nomes = " ".join("%s %s" % (p.get("nome", ""), p.get("codigo", "")) for p in sketch.get("pinos") or [])
    return bool(_ATUADOR.search(nomes) and _MOEDA.search(nomes))


def _raizes_dos_programas(pastas: list) -> dict:
    """A pasta-raiz do módulo de cada programa principal.

    pastas = a pasta (em partes) de cada programa. Um programa só: a raiz é a
    primeira pasta ("arduino"). Vários: a menor pasta que é só dele
    ("arduino/1_RELE_principal" e "arduino/2_PONTE_H").
    """
    unicas = sorted(set(pastas))
    raizes = {}
    for pasta in unicas:
        outras = [o for o in unicas if o != pasta]
        if not outras:
            raizes[pasta] = pasta[:1]
            continue
        raiz = pasta
        for corte in range(1, len(pasta) + 1):
            if not any(o[:corte] == pasta[:corte] for o in outras):
                raiz = pasta[:corte]
                break
        raizes[pasta] = raiz
    return raizes


def _titulo_do_modulo(raiz: tuple, sketch: dict) -> str:
    """"arduino/1_RELE_principal" -> "Arduino · Relé principal"; pasta única -> o nome do programa."""
    placa = sketch.get("placa") or "Arduino"
    # o programa em Python chama-se sempre code.py/main.py: o nome do arquivo não diz nada
    nome = "" if sketch.get("linguagem") else sketch.get("nome") or ""
    if len(raiz) > 1:
        nome = titulo_legivel(re.sub(r"^\d+[\s_\-]*", "", raiz[-1])) or nome
    return "%s · %s" % (placa, nome) if nome else placa


# ====================================================================== achar os arquivos de um jogo
def _pular_pasta(nome: str, pai: str) -> bool:
    baixo = nome.lower()
    return (baixo in PASTAS_FORA or nome.startswith(".") or baixo.startswith("backup_")
            or (baixo == "build" and pai.lower() == "android"))


def _ler_texto(caminho: Path, limite: int = LIMITE_TEXTO) -> str:
    """O texto de um arquivo de instruções ("" se não deu). Bloco de notas antigo grava em ANSI."""
    try:
        if caminho.stat().st_size > limite:
            return ""
        bruto = caminho.read_bytes()
    except OSError:
        return ""
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("cp1252", errors="replace")
    return texto.replace("\r\n", "\n").replace("\r", "\n")     # arquivo salvo no Windows: a quebra é uma só


def _titulo_do_texto(caminho: Path) -> str:
    """O primeiro título de um .md ("# Speed Kids — montagem do controle"); "" se não tem."""
    for linha in _ler_texto(caminho).splitlines()[:40]:
        m = re.match(r"^#{1,3}\s+(.+?)\s*#*\s*$", linha)
        if m:
            titulo = re.sub(r"[*_`]", "", m.group(1)).strip()
            return titulo[:90]
    return ""


def varrer(raiz: Path) -> dict:
    """O que há de eletrônica dentro de UMA pasta de código.

    Devolve caminhos (ainda sem id):
      desenhos: [{"titulo", "local", "imagem": Path, "extras": [(rotulo, Path)], "modulo", "de_teste"}]
      sketches: [{"nome", "local", "arquivo": Path, "teste": bool, "modulo", + o que ler_sketch devolve}]
                (o programa em Python de uma Pico entra aqui também, com "linguagem" e "junto":
                 os outros .py da pasta, que vão para a placa com ele)
                "partes": [Path] é o código para ler na tela: o programa e o que vai com ele
                (os outros .py da Pico; as abas .h/.cpp do sketch do Arduino)
      outros:   [{"titulo", "local", "tipo", "arquivo": Path, "modulo"}]
      portas:   [{"arquivo": Path, "local", "itens": [o que ler_controles devolve]}]  (nenhuma ou uma)
      modulos:  [{"chave", "titulo", "tipo": "placa", "raiz"}]  (um por programa principal)
    """
    raiz = Path(raiz)
    grupos = {}     # (pasta relativa, nome sem extensão) -> {extensão: Path}
    sketches = []
    scripts = []    # .gd que podem trazer a tabela dos botões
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
            if ext == ".py":
                if nome.lower() in PROGRAMAS_PYTHON:
                    sketches.append(caminho)
                continue
            if ext == ".gd":
                if "addons" not in rel_pasta.parts:
                    scripts.append(caminho)
                continue
            if ext not in IMAGENS and ext not in ABRIR_FORA:
                continue
            tem_nome = bool(_NOME_DE_DESENHO.search(base))
            # README do jogo não é instrução de montagem; MONTAGEM.md (pelo nome) é, onde estiver
            if not (na_eletronica or tem_nome):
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
            if ext in ABRIR_FORA and 0 < tamanho(caminho) and (ext not in TEXTOS
                                                              or tamanho(caminho) <= LIMITE_TEXTO):
                titulo = (_titulo_do_texto(caminho) if ext == ".md" else "") or titulo_legivel(caminho.stem)
                outros.append({"titulo": titulo, "local": local, "tipo": ABRIR_FORA[ext], "arquivo": caminho})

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
        local = rel.parent.as_posix()
        if caminho.suffix.lower() == ".py":
            if not eh_programa_python(caminho.name, texto):
                continue        # ferramenta em Python do jogo: não é programa de placa
            dados = ler_programa_python(texto, rel.as_posix())
            try:                # o que vai para a placa junto com ele (o boot.py)
                junto = sorted(x.name for x in caminho.parent.iterdir()
                               if x.is_file() and x.suffix.lower() == ".py" and x.name != caminho.name)[:8]
            except OSError:
                junto = []
            em_teste = rel.parent.as_posix() + "/"
            dados.update({"nome": "Programa da Pico" if dados["placa"] == PLACA_PICO else "Programa da placa",
                          "junto": junto, "teste": bool(re.search(r"(?i)teste|test_|_test|exemplo|demo", em_teste))})
            com_ele = [caminho.parent / nome for nome in junto]
        else:
            dados = ler_sketch(texto, rel.as_posix())
            dados.update({"nome": titulo_legivel(caminho.stem),
                          "teste": bool(re.search(r"(?i)teste|test_|_test|exemplo|demo", caminho.stem))})
            try:                # as abas do sketch: sem elas o .ino não compila
                com_ele = sorted((x for x in caminho.parent.iterdir()
                                  if x.is_file() and x.suffix.lower() in ABAS_DO_SKETCH),
                                 key=lambda x: x.name.lower())[:8]
            except OSError:
                com_ele = []
        partes = [caminho] + [x for x in com_ele if 0 < tamanho(x) <= LIMITE_SKETCH]
        dados.update({"local": "" if local == "." else local, "arquivo": caminho, "partes": partes})
        lidos.append(dados)
    lidos.sort(key=lambda s: (s["teste"], _ordem_natural(s["local"] + "/" + s["nome"])))

    # a tabela dos botões da placa (o primeiro script que a declarar; autoload/ antes)
    portas = []
    scripts.sort(key=lambda p: ("autoload" not in p.relative_to(raiz).parts, _ordem_natural(p.relative_to(raiz).as_posix())))
    for caminho in scripts:
        if not 0 < tamanho(caminho) <= LIMITE_SCRIPT:
            continue
        try:
            bruto = caminho.read_bytes()
        except OSError:
            continue
        if b"SEQUENCIA" not in bruto:
            continue
        itens = ler_controles(bruto.decode("utf-8", errors="replace"))
        if itens:
            local = caminho.relative_to(raiz).parent.as_posix()
            portas.append({"arquivo": caminho, "local": "" if local == "." else local, "itens": itens})
            break

    # ---- em que módulo da montagem cada arquivo entra
    def partes(local: str) -> tuple:
        return tuple(p for p in local.split("/") if p)

    principais = [s for s in lidos if not s["teste"]] or lidos
    raizes = _raizes_dos_programas([partes(s["local"]) for s in principais])
    modulos, chave_da_raiz = [], {}
    for s in principais:
        r = raizes[partes(s["local"])]
        if r in chave_da_raiz:
            continue
        # o .ino tem o nome do programa; o code.py não: quem dá o nome é a pasta ("pico")
        base = (partes(s["local"]) or ("pico",))[-1] if s.get("linguagem") else s["arquivo"].stem
        chave, n = "placa:" + base.lower(), 2
        while chave in chave_da_raiz.values():
            chave, n = "placa:%s-%d" % (base.lower(), n), n + 1
        chave_da_raiz[r] = chave
        modulos.append({"chave": chave_da_raiz[r], "titulo": _titulo_do_modulo(r, s), "tipo": "placa",
                        "raiz": "/".join(r)})

    def modulo_de(local: str, nome: str) -> str:
        onde = partes(local)
        if _ZERO_DELAY.search(nome) or any(_ZERO_DELAY.search(p) for p in onde):
            return MODULO_ZERO_DELAY
        melhor = None
        for r in chave_da_raiz:
            if onde[:len(r)] == r and (melhor is None or len(r) > len(melhor)):
                melhor = r
        return chave_da_raiz[melhor] if melhor is not None else MODULO_GERAL

    pastas_de_teste = {s["local"] for s in lidos if s["teste"]}
    for d in desenhos:
        d["modulo"] = modulo_de(d["local"], d["imagem"].stem)
        d["de_teste"] = d["local"] in pastas_de_teste
    for o in outros:
        o["modulo"] = modulo_de(o["local"], o["arquivo"].stem)
    for s in lidos:
        s["modulo"] = modulo_de(s["local"], "")
    return {"desenhos": desenhos, "sketches": lidos, "outros": outros, "portas": portas, "modulos": modulos}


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


#: ![legenda](caminho "título")  ->  o caminho
_FIGURA = re.compile(r"!\[[^\]\n]*\]\(\s*(<[^>\n]+>|[^)\s]+)")
LIVRE = "Máquina sempre livre"
CREDITO = "Máquina de crédito"
_NOME_DE_ARQUIVO = re.compile(r"[^a-z0-9]+")


class Diagramas:
    """O que há de eletrônica em cada jogo do catálogo, com um id para cada arquivo."""

    def __init__(self, pastas):
        self.pastas = pastas
        self.desenhos = Path(pastas.raiz) / "diagramas"    # as pranchas que o Gerador desenha
        self._trava = threading.Lock()
        self._varridas = {}    # (pasta em obras/, escopo) -> resultado de varrer(), com id em cada arquivo
        self._arquivos = {}    # id -> Path: a lista FECHADA do que a tela pode pedir
        self._programas = set()   # os ids que são programa de placa: só estes saem como código
        self._pranchas = {}    # receita da prancha -> (id, Path)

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

    def _id_conhecido(self, real: Path):
        """O id que a página já usa para este arquivo (None se a varredura não o listou).

        A varredura guarda o caminho como andou por ele; `real` vem resolvido.
        No Windows os dois escritos diferem (nome curto "RUNNER~1", atalho de
        pasta), por isso a comparação é pelo caminho resolvido.
        """
        for ident, caminho in self._arquivos.items():
            if caminho == real:
                return ident
        for ident, caminho in self._arquivos.items():
            if caminho.name.lower() != real.name.lower():
                continue
            try:
                if caminho.resolve() == real:
                    return ident
            except OSError:
                continue
        return None

    def caminho(self, ident: str):
        """O arquivo de um id (None se a varredura não o conhece ou ele saiu das pastas do Gerador)."""
        with self._trava:
            caminho = self._arquivos.get(str(ident or ""))
        if caminho is None:
            return None
        try:
            real = caminho.resolve()
        except OSError:
            return None
        for base in (self.pastas.obras, self.desenhos):   # código baixado, ou prancha desenhada aqui
            try:
                real.relative_to(base.resolve())
            except (OSError, ValueError):
                continue
            return real if real.is_file() else None
        return None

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

    def texto(self, ident: str):
        """As instruções de montagem (.md/.txt) para ler DENTRO do Gerador; None para o resto.

        Devolve {"arquivo", "markdown", "texto", "imagens"}. "imagens" liga cada
        figura que o texto cita (![Montagem](montagem/MONTAGEM.png)) ao id dela,
        e só vale para imagem que está dentro do código baixado daquele jogo.
        """
        caminho = self.caminho(ident)
        if caminho is None or caminho.suffix.lower() not in TEXTOS:
            return None
        texto = _ler_texto(caminho)
        if not texto.strip():
            return None
        markdown = caminho.suffix.lower() == ".md"
        imagens = {}
        if markdown:
            try:
                obras = self.pastas.obras.resolve()
                obra = obras / caminho.relative_to(obras).parts[0]
            except (OSError, ValueError, IndexError):
                obra = None
            for citada in _FIGURA.findall(texto)[:40] if obra is not None else []:
                alvo = citada.strip().strip("<>").split("#")[0].split("?")[0]
                if not alvo or alvo in imagens or re.match(r"(?i)^[a-z][a-z0-9+.-]*:|^//", alvo):
                    continue     # endereço da internet: o Gerador não busca nada fora do PC
                try:
                    real = (caminho.parent / alvo).resolve()
                    real.relative_to(obra)
                    cabe = real.is_file() and 0 < real.stat().st_size <= LIMITE_IMAGEM
                except (OSError, ValueError):
                    continue
                if cabe and real.suffix.lower() in IMAGENS:
                    with self._trava:
                        imagens[alvo] = self._id_conhecido(real) or self._registrar(real)
        return {"arquivo": caminho.name, "markdown": markdown, "texto": texto, "imagens": imagens}

    def codigo(self, ident: str):
        """O programa de uma placa (o .ino do Arduino, o code.py da Pico) para ler DENTRO do Gerador.

        Devolve {"arquivo", "linguagem": "arduino" | "python", "texto", "linhas"}; None para o resto.
        Só vale para o que a varredura listou como programa de placa (e o que vai com ele):
        o código do jogo em si nunca sai por aqui.
        """
        with self._trava:
            de_placa = str(ident or "") in self._programas
        caminho = self.caminho(ident) if de_placa else None
        if caminho is None or caminho.suffix.lower() not in CODIGOS:
            return None
        texto = _ler_texto(caminho, LIMITE_SKETCH)
        if not texto.strip():
            return None
        return {"arquivo": caminho.name, "linguagem": CODIGOS[caminho.suffix.lower()], "texto": texto,
                "linhas": len(texto.rstrip("\n").split("\n"))}

    # ---------------------------------------------------------------- varredura (com memória)
    def _da_obra(self, obra: Path, escopo: str) -> dict:
        chave = (obra.name, escopo)
        pronto = self._varridas.get(chave)
        if pronto is not None:
            return pronto
        raiz = obra / escopo if escopo else obra
        vazio = {"desenhos": [], "sketches": [], "outros": [], "portas": [], "modulos": []}
        bruto = varrer(raiz) if raiz.is_dir() else vazio
        resultado = {"desenhos": [], "sketches": [], "outros": [], "portas": [], "modulos": bruto["modulos"]}
        for d in bruto["desenhos"]:
            resultado["desenhos"].append({
                "id": self._registrar(d["imagem"]), "titulo": d["titulo"], "local": d["local"],
                "modulo": d["modulo"], "de_teste": d["de_teste"], "digital": _digital(d["imagem"]),
                "extras": [{"id": self._registrar(c), "rotulo": r} for r, c in d["extras"]]})
        for s in bruto["sketches"]:
            item = {k: v for k, v in s.items() if k not in ("arquivo", "partes")}
            partes = [{"id": self._registrar(parte), "arquivo": parte.name}
                      for parte in s.get("partes") or [s["arquivo"]]]
            self._programas.update(parte["id"] for parte in partes)
            item.update({"id": partes[0]["id"], "arquivo": s["arquivo"].name,
                         "digital": _digital(s["arquivo"]), "partes": partes})
            resultado["sketches"].append(item)
        for o in bruto["outros"]:
            resultado["outros"].append({"id": self._registrar(o["arquivo"]), "titulo": o["titulo"],
                                        "local": o["local"], "tipo": o["tipo"], "arquivo": o["arquivo"].name,
                                        "modulo": o["modulo"], "digital": _digital(o["arquivo"])})
        for t in bruto["portas"]:
            resultado["portas"].append({
                "id": self._registrar(t["arquivo"]), "arquivo": t["arquivo"].name, "local": t["local"],
                "itens": t["itens"], "modulo": MODULO_ZERO_DELAY,
                "digital": hashlib.sha1(json.dumps(t["itens"], sort_keys=True).encode("utf-8")).hexdigest()})
        self._varridas[chave] = resultado
        return resultado

    def _limpar_memoria(self, em_uso: set, pranchas_em_uso: set):
        """Commit antigo que saiu do cache: esquece a varredura, os ids e as pranchas dele."""
        for chave in [c for c in self._varridas if c not in em_uso]:
            del self._varridas[chave]
        for receita in [r for r, (_i, c) in self._pranchas.items() if c not in pranchas_em_uso]:
            del self._pranchas[receita]
        try:
            raiz = self.pastas.obras.resolve()
        except OSError:
            return
        vivas = {raiz / nome for nome, _ in em_uso}
        for ident, caminho in list(self._arquivos.items()):
            if caminho in pranchas_em_uso:
                continue
            if not any(pasta in caminho.parents for pasta in vivas) and not any(
                    pasta in caminho.resolve().parents for pasta in vivas):
                del self._arquivos[ident]
        self._programas.intersection_update(self._arquivos)
        try:   # prancha de código que mudou: o arquivo antigo sai da pasta
            for velho in self.desenhos.glob("*-[0-9a-f]*.svg"):
                if velho not in pranchas_em_uso and re.search(r"-[0-9a-f]{10}\.svg$", velho.name):
                    velho.unlink()
        except OSError:
            pass

    # ---------------------------------------------------------------- as pranchas que o Gerador desenha
    def _prancha(self, nome: str, receita: dict, desenhar):
        """Desenha (uma vez por conteúdo) e guarda em diagramas/. Devolve (id, Path) ou None."""
        # a versão do Gerador entra na receita: programa novo redesenha tudo com o traço novo
        chave = json.dumps({"traco": desenho.VERSAO_DO_TRACO, "gerador": VERSAO, **receita}, sort_keys=True,
                           ensure_ascii=False)
        pronta = self._pranchas.get(chave)
        if pronta is not None and pronta[1].is_file():
            return pronta
        try:
            svg = desenhar()
            marca = hashlib.sha1(chave.encode("utf-8")).hexdigest()[:10]
            limpo = _NOME_DE_ARQUIVO.sub("-", desenho._sem_acento(nome).lower()).strip("-")[:70] or "montagem"
            caminho = self.desenhos / f"{limpo}-{marca}.svg"
            self.desenhos.mkdir(parents=True, exist_ok=True)
            if not caminho.is_file():
                provisorio = caminho.with_suffix(".tmp")
                provisorio.write_text(svg, encoding="utf-8")
                os.replace(provisorio, caminho)
        except Exception:      # desenho é enfeite: nunca derruba a página
            return None
        pronta = (self._registrar(caminho), caminho)
        self._pranchas[chave] = pronta
        return pronta

    # ---------------------------------------------------------------- o que a tela recebe
    def montar(self, jogos: list) -> dict:
        """O catálogo, jogo a jogo. `jogos` é a lista do site (com as variantes)."""
        with self._trava:
            saida, em_uso, pranchas_em_uso = [], set(), set()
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
                        "desenhos": [], "sketches": [], "outros": [], "portas": [], "modulos": []}
                achados = {"desenhos": {}, "sketches": {}, "outros": {}, "portas": {}}
                modulos, versao = {}, ""
                for (repo, escopo), aparelhos in fontes.items():
                    obra = self.obra_de(repo)
                    if obra is None:
                        continue
                    item["baixado"] = True
                    versao = versao or obra.name[-12:][:7]
                    em_uso.add((obra.name, escopo))
                    resultado = self._da_obra(obra, escopo)
                    for m in resultado["modulos"]:
                        modulos.setdefault(m["chave"], dict(m))
                    for tipo in achados:
                        for x in resultado[tipo]:
                            # o mesmo arquivo em dois repositórios (TV Box e Windows) aparece uma vez só
                            chave = (x.get("arquivo") or x["titulo"], x["digital"] or x["id"])
                            if chave in achados[tipo]:
                                achados[tipo][chave]["de"].extend(aparelhos)
                            else:
                                achados[tipo][chave] = {**x, "de": list(aparelhos)}
                varias = len(fontes) > 1
                todos = sum(len(a) for a in fontes.values())
                for tipo, itens in achados.items():
                    for x in itens.values():
                        x.pop("digital", None)
                        x["de"] = sorted(set(x["de"])) if varias and len(x["de"]) < todos else []
                        item[tipo].append(x)
                self._modulos_do_jogo(item, modulos, versao, pranchas_em_uso)
                item["tem"] = bool(item["desenhos"] or item["sketches"] or item["outros"] or item["portas"])
                saida.append(item)
            self._limpar_memoria(em_uso, pranchas_em_uso)
        return {
            "jogos": saida,
            "resumo": {"com": sum(1 for j in saida if j["tem"]),
                       "desenhos": sum(len(j["desenhos"]) for j in saida),
                       "gerados": sum(1 for j in saida for d in j["desenhos"] if d.get("gerado")),
                       # os de teste (bancada) não contam: a tela mostra à parte
                       "sketches": sum(_programas(j["sketches"]) for j in saida),
                       "faltam": sum(1 for j in saida if not j["baixado"])},
        }

    def _modulos_do_jogo(self, item: dict, placas: dict, versao: str, pranchas_em_uso: set):
        """Separa a montagem em módulos, dá a etiqueta de cada um (sempre livre / crédito) e
        desenha a prancha do módulo que não trouxe desenho."""
        titulo_jogo = item["titulo"] or item["slug"]
        usados = {x["modulo"] for tipo in ("desenhos", "sketches", "outros", "portas") for x in item[tipo]}
        principais = [s for s in item["sketches"] if not s.get("teste")] or item["sketches"]
        com_cancela = {s["modulo"] for s in principais if tem_cancela(s)}
        tem_zero_delay = MODULO_ZERO_DELAY in usados
        # a mesma máquina de dois jeitos: placa de botões (sempre livre) OU Arduino com cancela (crédito)
        dois_jeitos = tem_zero_delay and bool(com_cancela)

        # ---- a prancha no padrão, onde o jogo não trouxe desenho
        a_mao = [d for d in item["desenhos"] if not d.get("de_teste")]
        geral_tem = any(d["modulo"] == MODULO_GERAL for d in a_mao)
        novos = []
        if item["portas"] and not geral_tem and not any(d["modulo"] == MODULO_ZERO_DELAY for d in a_mao):
            for t in item["portas"]:
                onde = (t["local"] + "/" if t["local"] else "") + t["arquivo"]
                detalhe = onde + (" · código %s" % versao if versao else "")
                selo = LIVRE if dois_jeitos else ""
                pronta = self._prancha(
                    "%s-zero-delay" % item["slug"],
                    {"tipo": "zero-delay", "jogo": titulo_jogo, "itens": t["itens"], "selo": selo, "detalhe": detalhe},
                    lambda t=t, selo=selo, detalhe=detalhe: desenho.prancha_zero_delay(
                        titulo_jogo, t["itens"], selo, detalhe, sem_credito=dois_jeitos))
                if pronta:
                    novos.append({"id": pronta[0], "titulo": "Zero Delay: os bornes", "local": "",
                                  "modulo": MODULO_ZERO_DELAY, "extras": [], "de": t["de"], "gerado": True})
                    pranchas_em_uso.add(pronta[1])
        if not geral_tem:
            for s in principais:
                if not s.get("pinos") or s["modulo"] == MODULO_ZERO_DELAY:
                    continue
                if s.get("linguagem"):
                    continue    # a prancha no padrão é a do Arduino/ESP32: da Pico vale o desenho do jogo
                if any(d["modulo"] == s["modulo"] for d in a_mao):
                    continue
                onde = (s["local"] + "/" if s["local"] else "") + s["arquivo"]
                detalhe = onde + (" · código %s" % versao if versao else "")
                selo = CREDITO if (dois_jeitos and s["modulo"] in com_cancela) else ""
                programa = {k: s.get(k) for k in ("nome", "arquivo", "placa", "serial", "firmware", "bibliotecas",
                                                  "pinos")}
                pronta = self._prancha(
                    "%s-%s" % (item["slug"], s["arquivo"].rsplit(".", 1)[0]),
                    {"tipo": "placa", "jogo": titulo_jogo, "programa": programa, "selo": selo, "detalhe": detalhe},
                    lambda programa=programa, selo=selo, detalhe=detalhe: desenho.prancha_da_placa(
                        titulo_jogo, programa, selo, detalhe))
                if pronta:
                    novos.append({"id": pronta[0], "titulo": "Montagem: %s" % s["nome"], "local": "",
                                  "modulo": s["modulo"], "extras": [], "de": s.get("de") or [], "gerado": True})
                    pranchas_em_uso.add(pronta[1])
        item["desenhos"].extend(novos)
        for d in item["desenhos"]:
            d.pop("de_teste", None)
            d.setdefault("gerado", False)

        # ---- os módulos, na ordem em que a tela mostra
        partes = [m for m in placas.values() if m["chave"] in usados]
        partes.sort(key=lambda m: _ordem_natural(m.get("raiz") or m["titulo"]))
        if len(partes) + (1 if tem_zero_delay else 0) <= 1:
            # montagem de um jeito só: a tela mostra tudo junto, sem divisão
            for tipo in ("desenhos", "sketches", "outros", "portas"):
                for x in item[tipo]:
                    x["modulo"] = ""
            item["modulos"] = []
            return
        lista = []
        if MODULO_GERAL in usados:
            lista.append({"chave": MODULO_GERAL, "titulo": "Vale para todas as montagens", "tipo": "geral",
                          "etiqueta": "", "resumo": "O que serve para a máquina toda, seja qual for a placa."})
        if tem_zero_delay:
            lista.append({"chave": MODULO_ZERO_DELAY, "titulo": "Placa Zero Delay", "tipo": "zero-delay",
                          "etiqueta": LIVRE if dois_jeitos else "",
                          "resumo": ("Botões e sensores direto na placa de botões (USB). Sem cancela: é a montagem "
                                     "da máquina sempre livre.") if dois_jeitos else
                                    "Os botões e sensores que o jogo lê pela placa de botões (USB)."})
        for m in partes:
            cancela = m["chave"] in com_cancela
            nomes = []
            for s in principais:
                if s["modulo"] == m["chave"]:
                    nomes += [p["nome"] for p in s.get("pinos") or [] if p["nome"] not in nomes]
            if dois_jeitos and cancela:
                resumo = "Arduino com moedeiro e cancela: é a montagem da máquina de crédito."
            elif nomes:
                resumo = "Liga: " + ", ".join(nomes[:7]) + ("…" if len(nomes) > 7 else ".")
            else:
                resumo = ""
            lista.append({"chave": m["chave"], "titulo": m["titulo"], "tipo": "placa",
                          "etiqueta": CREDITO if (dois_jeitos and cancela) else "", "resumo": resumo})
        item["modulos"] = lista
