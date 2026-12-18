"""A página Diagramas: achar os desenhos e os programas de placa no código dos jogos e ler os pinos.

Tudo em pastas temporárias, com arquivos de mentira no formato dos repositórios de verdade.
"""
import os
import random
import time
import unittest
import xml.dom.minidom
from pathlib import Path
from unittest import mock

from ajuda import CasoComPasta

from lsgerador import desenho
from lsgerador import diagramas as modulo_diagramas
from lsgerador.config import Pastas
from lsgerador.diagramas import (CREDITO, LIVRE, Diagramas, eh_programa_python, ler_controles, ler_programa_python,
                                 ler_sketch, tem_cancela, titulo_legivel, varrer)
from lsgerador.fonte import MARCA_OK

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
VAZIO = {"desenhos": [], "sketches": [], "outros": [], "portas": [], "modulos": []}
BOTOES = """## Os comandos do jogo vêm da PLACA ZERO DELAY.
const OUTRA = [1, 2]
## A sequência do assistente: ação, nome na tela.
const SEQUENCIA: Array = [
\t["input_start", "STR  ·  START"],
\t["input_z", "QUADRADO  ·  JOGADA ESQUERDA"],   # comentário no meio não atrapalha
\t["input_credit", "SELECT  ·  CRÉDITO"],
\t["input_teste", "R2  ·  CONFIGURAÇÃO"],
]
const DEPOIS = ["input_x", "NÃO É DA TABELA"]
"""
RELE = "#define SENSOR_1_PINO 2\n#define RELE_PINO 8  // relé da cancela\n#define FICHA_PINO A2\n"
PONTE = "#define SENSOR_1_PINO 2\n#define PONTE_IN1 10\n#define FICHA_PINO A2\n"
LEDS = "#include <Adafruit_NeoPixel.h>\n#define LED_PINO 6\n#define START_PINO 2\nvoid setup(){Serial.begin(9600);}\n"
# O controle dos jogos Kids: Raspberry Pi Pico com CircuitPython (volante no potenciômetro, botão e moedeiro).
PICO = """# code.py - controle do jogo (Raspberry Pi Pico + CircuitPython)
#   pot = analogio.AnalogIn(board.GP27)     <- explicação antiga, dentro de comentário
import struct
import time

import analogio
import board
import digitalio
import usb_hid
from adafruit_hid.keyboard import Keyboard
from adafruit_hid.keycode import Keycode

INVERTER = False      # True = troca esquerda e direita
teclado = Keyboard(usb_hid.devices)

pot = analogio.AnalogIn(board.GP26)
botao = digitalio.DigitalInOut(board.GP15)
botao.switch_to_input(pull=digitalio.Pull.UP)
moeda = digitalio.DigitalInOut(board.GP9)   # pelo optoacoplador
moeda.switch_to_input(pull=digitalio.Pull.UP)
led = digitalio.DigitalInOut(board.LED)
led.switch_to_output()

while True:
    time.sleep(0.004)
"""
INSTRUCOES = """# Speed Kids — montagem do **controle**

Duas opções de placa.

## Opção 1: Raspberry Pi Pico

![Montagem](montagem/MONTAGEM.png)

| De | Para o Pico |
|---|---|
| Botão | **GP15** (pino 20) |

## Opção 2: Zero Delay

![Zero Delay](montagem/MONTAGEM_ZERO_DELAY.png "a placa de botões")
![de fora](https://exemplo.com/foto.png)
![não existe](montagem/SUMIU.png)
![fora do jogo](../segredo.png)
![não é imagem](montagem/pico/code.py)
"""
#: Um jogo Kids como vem do GitHub: as duas montagens, o programa da Pico e as instruções na raiz.
KIDS = {
    "project.godot": "x", "README.md": "o jogo", "LICENCAS.txt": "licenças", "MONTAGEM.md": INSTRUCOES,
    "montagem/MONTAGEM.png": PNG, "montagem/MONTAGEM_ZERO_DELAY.png": PNG + b"zd",
    "montagem/pico/code.py": PICO, "montagem/pico/boot.py": "import usb_hid\n",
    "tools/main.py": "import os\nprint(os.getcwd())\n",          # ferramenta do jogo: não é programa de placa
}


def criar(raiz: Path, arquivos: dict) -> Path:
    """Escreve os arquivos (texto ou bytes) debaixo de `raiz`."""
    for nome, conteudo in arquivos.items():
        destino = raiz / nome
        destino.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(conteudo, bytes):
            destino.write_bytes(conteudo)
        else:
            destino.write_text(conteudo, encoding="utf-8")
    return raiz


def pinos_de(texto, caminho=""):
    return [(p["pino"], p["nome"]) for p in ler_sketch(texto, caminho)["pinos"]]


class TestTitulo(unittest.TestCase):
    def test_nomes_de_arquivo_viram_titulo_com_acento(self):
        self.assertEqual(titulo_legivel("ligacao_arduino_rele"), "Ligação Arduino relé")
        self.assertEqual(titulo_legivel("MONTAGEM_3_MECANICA"), "Montagem 3 mecânica")
        self.assertEqual(titulo_legivel("LEIA_ME"), "Leia-me")
        self.assertEqual(titulo_legivel("ligacao-mesa-3x3"), "Ligação mesa 3x3")
        self.assertEqual(titulo_legivel("MONTAGEM_ZERO_DELAY"), "Montagem Zero Delay")     # é nome de placa
        self.assertEqual(titulo_legivel("ligacao_pico"), "Ligação Pico")

    def test_nome_vazio_nao_quebra(self):
        self.assertEqual(titulo_legivel(""), "")
        self.assertEqual(titulo_legivel("___"), "___")


class TestLerSketch(unittest.TestCase):
    def test_define_com_comentario(self):
        r = ler_sketch("#define PINO_FITA_1 2   // fita de LED da tabela\n#define PINO_SENSOR A0 /* feixe */\n")
        self.assertEqual(r["placa"], "Arduino")
        self.assertEqual([(p["pino"], p["nome"], p["obs"], p["codigo"]) for p in r["pinos"]],
                         [("D2", "Fita 1", "fita de LED da tabela", "PINO_FITA_1"),
                          ("A0", "Sensor", "feixe", "PINO_SENSOR")])

    def test_constantes_e_varias_na_mesma_linha(self):
        texto = ("const int PINO_START = 4;  // botão verde\n"
                 "static const uint8_t PIN_FICHA = 7, PIN_LED = 13;\n"
                 "constexpr byte LED_STATUS = (13);\n")
        self.assertEqual(pinos_de(texto), [("D4", "Start"), ("D7", "Ficha"), ("D13", "LED")])

    def test_vetor_de_pinos_vira_um_por_linha(self):
        texto = "const uint8_t PINOS_LED[7] = {3, 5, 6, 9, 10, 11, 12};  // os sete alvos\n"
        r = ler_sketch(texto)
        self.assertEqual([p["pino"] for p in r["pinos"]], ["D3", "D5", "D6", "D9", "D10", "D11", "D12"])
        self.assertEqual(r["pinos"][0]["nome"], "LED 1")
        self.assertEqual(r["pinos"][6]["nome"], "LED 7")
        self.assertEqual(r["pinos"][0]["obs"], "os sete alvos")   # a explicação fica só no primeiro
        self.assertEqual(r["pinos"][1]["obs"], "")

    def test_o_que_nao_e_pino_fica_de_fora(self):
        texto = ("#define TEMPO_PARTIDA 30\n"          # número, mas o nome não é de pino
                 "#define PINO_FANTASMA 99\n"          # nome de pino, mas não existe pino 99
                 "#define NUM_LEDS 12\n"
                 "const int VELOCIDADE = 9;\n"
                 "const int PINOS_MISTOS[] = {2, OUTRO};\n"
                 "int pino_variavel = 5;\n")
        self.assertEqual(pinos_de(texto), [])

    def test_manual_dentro_de_comentario_de_bloco_nao_conta(self):
        texto = ("/*\n  Ligação antiga:\n  #define PINO_MOTOR 11\n*/\n"
                 "// #define PINO_VELHO 12\n"
                 "#define PINO_MOTOR 9\n")
        self.assertEqual(pinos_de(texto), [("D9", "Motor")])

    def test_pino_que_muda_conforme_a_placa(self):
        texto = ("#if defined(__AVR_ATmega2560__)\n"
                 "  #define PINO_RELE 22\n"
                 "#else\n"
                 "  #define PINO_RELE 8\n"
                 "#endif\n"
                 "#define PINO_SENSOR 2\n")
        r = ler_sketch(texto)
        self.assertEqual([(p["pino"], p["nome"], p["placa"]) for p in r["pinos"]],
                         [("D22", "Relé", "Arduino Mega"), ("D8", "Relé", "Outras placas"), ("D2", "Sensor", "")])

    def test_liga_desliga_de_recurso_nao_vira_nome_de_placa(self):
        texto = ("#ifdef USAR_SOM\n#define PINO_BUZZER 6\n#else\n#define PINO_BUZZER 7\n#endif\n"
                 "#ifndef __AVR_ATmega328P__\n#define PINO_EXTRA 30\n#endif\n")
        self.assertEqual([p["placa"] for p in ler_sketch(texto)["pinos"]], ["", "", ""])

    def test_esp32_pelo_caminho_ou_pelo_programa(self):
        texto = "#define PINO_SDA 21\n#define PINO_SAIDA_1 25\n"
        self.assertEqual(pinos_de(texto, "esp32/mesa/mesa.ino"), [("GPIO 21", "SDA"), ("GPIO 25", "Saída 1")])
        r = ler_sketch("#include <WiFi.h>\n#define PINO_SDA 21\n", "placa/placa.ino")
        self.assertEqual((r["placa"], r["pinos"][0]["pino"]), ("ESP32", "GPIO 21"))

    def test_serial_firmware_e_bibliotecas(self):
        texto = ('#include <Arduino.h>\n#include <Adafruit_NeoPixel.h>\n#include "FastLED.h"\n'
                 '#include <avr/wdt.h>\n#include <Adafruit_NeoPixel.h>\n'
                 '#define VERSAO "21"\n'
                 "void setup() { Serial.begin(115200); }\nvoid loop() { Serial.begin(9600); }\n")
        r = ler_sketch(texto)
        self.assertEqual(r["serial"], "115200")
        self.assertEqual(r["firmware"], "21")
        self.assertEqual(r["bibliotecas"], ["Adafruit_NeoPixel", "FastLED"])

    def test_o_mesmo_pino_duas_vezes_aparece_uma(self):
        self.assertEqual(pinos_de("#define PINO_LED 13\n#define PINO_LED 13\n"), [("D13", "LED")])

    def test_programa_vazio_ou_estranho_nao_quebra(self):
        for texto in ("", "\n\n", "#endif\n#else\n#elif X\n", "#define\n", "const int = ;\n", "\x00\x01\x02"):
            self.assertEqual(ler_sketch(texto)["pinos"], [], repr(texto))


class TestLerProgramaPython(unittest.TestCase):
    """O programa de uma placa com Python (a Raspberry Pi Pico dos jogos Kids)."""

    def pinos(self, texto, caminho=""):
        return [(p["pino"], p["nome"], p["obs"]) for p in ler_programa_python(texto, caminho)["pinos"]]

    def test_circuitpython_da_pico(self):
        r = ler_programa_python(PICO, "montagem/pico/code.py")
        self.assertEqual((r["placa"], r["linguagem"], r["serial"], r["firmware"]),
                         ("Raspberry Pi Pico", "CircuitPython", "", ""))
        self.assertEqual(r["bibliotecas"], ["adafruit_hid"])          # só o que precisa copiar para a pasta lib
        self.assertEqual([(p["pino"], p["nome"], p["codigo"], p["obs"], p["placa"]) for p in r["pinos"]], [
            ("GP26", "Potenciômetro", "pot", "pino 31 · entrada analógica", ""),
            ("GP15", "Botão", "botao", "pino 20 · fecha no GND", ""),
            ("GP9", "Moeda", "moeda", "pino 12 · fecha no GND · pelo optoacoplador", "")])

    def test_o_led_da_propria_placa_e_o_comentario_nao_sao_fio(self):
        pinos = [p["pino"] for p in ler_programa_python(PICO)["pinos"]]
        self.assertNotIn("LED", pinos)
        self.assertNotIn("GP27", pinos)                               # estava só no comentário do começo

    def test_micropython_da_pico(self):
        texto = ("from machine import Pin, ADC, PWM\nimport utime\nimport ssd1306\n"
                 "botao = Pin(15, Pin.IN, Pin.PULL_UP)  # turbo\n"
                 "pot = ADC(26)\n"
                 "pedal = ADC(Pin(27))\n"
                 "led = Pin(25, Pin.OUT)\n"                           # o LED da própria Pico
                 "led_w = Pin('LED', Pin.OUT)\n"
                 "motor = PWM(Pin(16))\n"
                 "rele = machine.Pin(14, machine.Pin.OUT)\n"
                 "sensor_fim_esq = Pin(2, Pin.IN, Pin.PULL_DOWN)\n"
                 "fantasma = Pin(40)\n")                              # a Pico não tem GP40
        r = ler_programa_python(texto, "pico/main.py")
        self.assertEqual((r["placa"], r["linguagem"], r["bibliotecas"]),
                         ("Raspberry Pi Pico", "MicroPython", ["ssd1306"]))
        self.assertEqual(self.pinos(texto), [
            ("GP15", "Botão", "pino 20 · fecha no GND · turbo"),
            ("GP26", "Potenciômetro", "pino 31 · entrada analógica"),
            ("GP27", "Pedal", "pino 32 · entrada analógica"),
            ("GP16", "Motor", "pino 21 · saída PWM"),
            ("GP14", "Relé", "pino 19 · saída"),
            ("GP2", "Sensor fim esquerda", "pino 4 · fecha no 3V3")])

    def test_dois_pinos_na_mesma_linha(self):
        texto = ("import board\nimport rotaryio\n"
                 "volante = rotaryio.IncrementalEncoder(board.GP2, board.GP3)  # encoder do eixo\n")
        self.assertEqual(self.pinos(texto), [("GP2", "Volante 1", "pino 4 · encoder do eixo"),
                                             ("GP3", "Volante 2", "pino 5")])

    def test_saida_e_resistor_dito_depois(self):
        texto = ("import board\nimport digitalio\n"
                 "rele = digitalio.DigitalInOut(board.GP14)\nrele.direction = digitalio.Direction.OUTPUT\n"
                 "fim = digitalio.DigitalInOut(board.GP3)\nfim.pull = digitalio.Pull.DOWN\n"
                 "solto = digitalio.DigitalInOut(board.GP4)\n"
                 "outro.switch_to_output()\n")                        # variável que não é pino: não quebra
        self.assertEqual(self.pinos(texto), [("GP14", "Relé", "pino 19 · saída"),
                                             ("GP3", "Fim", "pino 5 · fecha no 3V3"), ("GP4", "Solto", "pino 6")])

    def test_outra_placa_com_python_nao_ganha_numero_de_perna_da_pico(self):
        texto = "import board\nimport digitalio\nbotao = digitalio.DigitalInOut(board.D5)\n"
        r = ler_programa_python(texto, "feather/code.py")
        self.assertEqual(r["placa"], "Placa com Python")
        self.assertEqual(self.pinos(texto, "feather/code.py"), [("D5", "Botão", "")])

    def test_o_mesmo_pino_duas_vezes_aparece_uma(self):
        texto = "import board\nimport analogio\npot = analogio.AnalogIn(board.GP26)\npot = analogio.AnalogIn(board.GP26)\n"
        self.assertEqual(len(ler_programa_python(texto)["pinos"]), 1)

    def test_programa_vazio_ou_estranho_nao_quebra(self):
        for texto in ("", None, "\x00\x01 lixo", "import board\n", "x = (\n", "pot = = board.GP1("):
            r = ler_programa_python(texto)
            self.assertEqual(r["pinos"], [], texto)

    def test_so_o_programa_que_fala_com_a_placa_conta(self):
        self.assertTrue(eh_programa_python("code.py", PICO))
        self.assertTrue(eh_programa_python("MAIN.PY", "from machine import Pin\n"))
        self.assertFalse(eh_programa_python("main.py", "import os\nprint(1)\n"))     # ferramenta do jogo
        self.assertFalse(eh_programa_python("main.py", "# import board\n"))
        self.assertFalse(eh_programa_python("boot.py", PICO))                         # vai junto, não é o programa
        self.assertFalse(eh_programa_python("code.py", ""))
        self.assertFalse(eh_programa_python("code.py", None))


class TestVarrer(CasoComPasta):
    def jogo(self, arquivos):
        return criar(self.tmp / "jogo", arquivos)

    def test_jogo_kids_pico_e_zero_delay(self):
        r = varrer(self.jogo(KIDS))
        self.assertEqual([(m["chave"], m["titulo"], m["raiz"]) for m in r["modulos"]],
                         [("placa:pico", "Raspberry Pi Pico", "montagem")])
        self.assertEqual([(d["titulo"], d["local"], d["modulo"]) for d in r["desenhos"]], [
            ("Montagem", "montagem", "placa:pico"), ("Montagem Zero Delay", "montagem", "zero-delay")])
        self.assertEqual(len(r["sketches"]), 1)                       # o tools/main.py não é programa de placa
        s = r["sketches"][0]
        self.assertEqual((s["nome"], s["local"], s["arquivo"].name, s["modulo"], s["teste"], s["junto"]),
                         ("Programa da Pico", "montagem/pico", "code.py", "placa:pico", False, ["boot.py"]))
        self.assertEqual((s["placa"], s["linguagem"], [p["pino"] for p in s["pinos"]]),
                         ("Raspberry Pi Pico", "CircuitPython", ["GP26", "GP15", "GP9"]))
        # as instruções ficam na raiz do jogo: entram pelo nome, com o título que está escrito nelas
        self.assertEqual([(o["titulo"], o["tipo"], o["local"], o["arquivo"].name, o["modulo"]) for o in r["outros"]],
                         [("Speed Kids — montagem do controle", "Texto", "", "MONTAGEM.md", "geral")])

    def test_texto_entra_pelo_nome_e_o_leia_me_do_jogo_continua_de_fora(self):
        raiz = self.jogo({"README.md": "# O jogo", "LICENCAS.txt": "x", "docs/CHANGELOG.md": "# Mudanças",
                          "docs/esquema_de_cores.txt": "vermelho = 5 V", "LIGACAO.md": "sem título, só texto",
                          "docs/PINAGEM.md": "\n## Pinagem do *moedeiro* `COIN` ##\n"})
        self.assertEqual(sorted((o["titulo"], o["local"]) for o in varrer(raiz)["outros"]),
                         [("Esquema de cores", "docs"), ("Ligação", ""), ("Pinagem do moedeiro COIN", "docs")])

    def test_programa_python_de_bancada_e_dois_programas(self):
        raiz = self.jogo({"pico/controle/code.py": PICO, "pico/teste_botao/code.py": PICO,
                          "pico/painel/main.py": "from machine import Pin\nluz = Pin(3, Pin.OUT)\n"})
        r = varrer(raiz)
        self.assertEqual([(s["local"], s["teste"], s["nome"]) for s in r["sketches"]], [
            ("pico/controle", False, "Programa da Pico"), ("pico/painel", False, "Programa da Pico"),
            ("pico/teste_botao", True, "Programa da Pico")])
        self.assertEqual([(m["chave"], m["titulo"]) for m in r["modulos"]], [
            ("placa:controle", "Raspberry Pi Pico · Controle"), ("placa:painel", "Raspberry Pi Pico · Painel")])

    def test_programa_python_na_raiz_ou_em_pastas_de_mesmo_nome(self):
        r = varrer(self.jogo({"code.py": PICO}))
        self.assertEqual([(m["chave"], m["titulo"], m["raiz"]) for m in r["modulos"]],
                         [("placa:pico", "Raspberry Pi Pico", "")])
        r = varrer(criar(self.tmp / "outro", {"a/pico/code.py": PICO, "b/pico/code.py": PICO}))
        self.assertEqual([m["chave"] for m in r["modulos"]], ["placa:pico", "placa:pico-2"])

    def test_acha_desenhos_programas_e_instrucoes(self):
        raiz = self.jogo({
            "project.godot": "x",
            "README.md": "o jogo",                                 # leia-me do jogo: não é montagem
            "assets/fundo.png": PNG,                               # arte do jogo: não é diagrama
            "arduino/1_principal/ligacao_arduino_rele.png": PNG,
            "arduino/1_principal/ligacao_arduino_rele.pdf": b"%PDF-1.4",
            "arduino/1_principal/LEIA_ME.txt": "como montar",
            "arduino/1_principal/principal/principal.ino": "#define PINO_RELE 8\n",
            "arduino/2_teste/teste_rele/teste_rele.ino": "#define PINO_RELE 8\n",
            "docs/MONTAGEM_1_MAPA.png": PNG,
            "docs/MONTAGEM_1_MAPA.html": "<html>",
            "docs/manual.pdf": b"%PDF-1.4",                        # fora da pasta de eletrônica e sem nome de desenho
        })
        r = varrer(raiz)
        self.assertEqual([(d["titulo"], d["local"], [x[0] for x in d["extras"]]) for d in r["desenhos"]],
                         [("Ligação Arduino relé", "arduino/1_principal", ["PDF"]),
                          ("Montagem 1 mapa", "docs", ["Página"])])
        self.assertEqual([(s["nome"], s["local"], s["teste"]) for s in r["sketches"]],
                         [("Principal", "arduino/1_principal/principal", False),
                          ("Teste relé", "arduino/2_teste/teste_rele", True)])
        self.assertEqual(r["sketches"][0]["pinos"][0]["pino"], "D8")
        self.assertEqual([(o["titulo"], o["tipo"], o["local"]) for o in r["outros"]],
                         [("Leia-me", "Texto", "arduino/1_principal")])

    def test_prefere_o_png_e_guarda_os_outros_formatos(self):
        raiz = self.jogo({"arduino/ligacao.svg": "<svg/>", "arduino/ligacao.png": PNG, "arduino/ligacao.mp4": b"v"})
        r = varrer(raiz)
        self.assertEqual(len(r["desenhos"]), 1)
        self.assertEqual(r["desenhos"][0]["imagem"].name, "ligacao.png")
        self.assertEqual([x[0] for x in r["desenhos"][0]["extras"]], ["Vídeo"])

    def test_pagina_com_o_nome_do_desenho_em_outra_pasta_vira_botao_dele(self):
        raiz = self.jogo({"docs/diagrama_botoes.png": PNG, "arduino/diagrama_botoes.html": "<html>",
                          "arduino/esquema_geral.html": "<html>"})
        r = varrer(raiz)
        self.assertEqual([x[0] for x in r["desenhos"][0]["extras"]], ["Página"])
        self.assertEqual([o["titulo"] for o in r["outros"]], ["Esquema geral"])

    def test_pastas_que_nao_sao_do_jogo_ficam_de_fora(self):
        raiz = self.jogo({
            ".git/arduino/ligacao.png": PNG, ".godot/imported/ligacao.png": PNG, ".import/diagrama.png": PNG,
            "backup_2024/arduino/ligacao.png": PNG, "android/build/arduino/ligacao.png": PNG,
            "node_modules/x/diagrama.png": PNG, "backup_2024/velho/velho.ino": "#define PINO_X 2\n",
        })
        self.assertEqual(varrer(raiz), VAZIO)

    def test_arquivo_vazio_nao_aparece(self):
        raiz = self.jogo({"arduino/ligacao.png": b"", "arduino/placa/placa.ino": "", "arduino/LEIA.txt": ""})
        self.assertEqual(varrer(raiz), VAZIO)

    def test_ordem_natural_dos_desenhos(self):
        raiz = self.jogo({f"docs/MONTAGEM_{n}.png": PNG for n in (10, 2, 1)})
        self.assertEqual([d["titulo"] for d in varrer(raiz)["desenhos"]], ["Montagem 1", "Montagem 2", "Montagem 10"])

    def test_pasta_sem_nada_ou_que_nao_existe(self):
        self.assertEqual(varrer(self.jogo({"main.gd": "x"})), VAZIO)
        self.assertEqual(varrer(self.tmp / "nao-existe"), VAZIO)

    def test_tabela_de_botoes_do_jogo(self):
        raiz = self.jogo({"autoload/ArcadeControls.gd": BOTOES, "addons/x/outro.gd": BOTOES.replace("STR", "ADDON"),
                          "scripts/segundo.gd": BOTOES.replace("STR", "SEGUNDO")})
        portas = varrer(raiz)["portas"]
        self.assertEqual(len(portas), 1)                          # a do autoload/ vale; addons/ nem é lido
        self.assertEqual((portas[0]["arquivo"].name, portas[0]["local"]), ("ArcadeControls.gd", "autoload"))
        self.assertEqual(portas[0]["itens"][0]["porta"], "STR")

    def test_cada_arquivo_cai_no_modulo_dele(self):
        raiz = self.jogo({
            "arduino/LEIA-ME.txt": "qual escolher",
            "arduino/1_RELE_principal/ligacao_arduino_rele.png": PNG,
            "arduino/1_RELE_principal/strike_kids_rele/strike_kids_rele.ino": RELE,
            "arduino/2_PONTE_H/LEIA-ME_PONTE_H.txt": "passo a passo",
            "arduino/2_PONTE_H/strike_kids_ponte_h/strike_kids_ponte_h.ino": PONTE,
            "arduino/2_PONTE_H/teste_motor/teste_motor.ino": "#define PINO_X 3\n",
            "docs/ZERO_DELAY_BOLICHE.png": PNG, "docs/foto_da_montagem.png": PNG})
        r = varrer(raiz)
        self.assertEqual([(m["chave"], m["titulo"], m["raiz"]) for m in r["modulos"]], [
            ("placa:strike_kids_rele", "Arduino · Relé principal", "arduino/1_RELE_principal"),
            ("placa:strike_kids_ponte_h", "Arduino · Ponte H", "arduino/2_PONTE_H")])
        self.assertEqual({d["titulo"]: d["modulo"] for d in r["desenhos"]}, {
            "Ligação Arduino relé": "placa:strike_kids_rele", "Zero Delay boliche": "zero-delay",
            "Foto da montagem": "geral"})
        self.assertEqual({o["titulo"]: o["modulo"] for o in r["outros"]},
                         {"Leia-me": "geral", "Leia-me ponte H": "placa:strike_kids_ponte_h"})
        self.assertEqual({s["nome"]: s["modulo"] for s in r["sketches"]}, {
            "Strike kids relé": "placa:strike_kids_rele", "Strike kids ponte H": "placa:strike_kids_ponte_h",
            "Teste motor": "placa:strike_kids_ponte_h"})

    def test_um_programa_so_o_modulo_e_a_pasta_de_cima(self):
        raiz = self.jogo({"esp32/mesa/mesa.ino": "#define PINO_SDA 21\n", "esp32/mesa_teste/mesa_teste.ino": "x",
                          "esp32/mesa_teste/ligacao.png": PNG})
        r = varrer(raiz)
        self.assertEqual([(m["chave"], m["titulo"], m["raiz"]) for m in r["modulos"]],
                         [("placa:mesa", "ESP32 · Mesa", "esp32")])
        self.assertEqual((r["desenhos"][0]["modulo"], r["desenhos"][0]["de_teste"]), ("placa:mesa", True))


class CasoDiagramas(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.d = Diagramas(self.pastas)
        self._relogio = time.time() - 1000

    def obra(self, repo_em_disco, sha, arquivos, marca=True):
        """Uma pasta de código extraído, como o Gerador deixa em obras/."""
        pasta = criar(self.pastas.obras / f"{repo_em_disco}-{sha}", arquivos)
        if marca:
            marcador = pasta / MARCA_OK
            marcador.write_text("x", encoding="utf-8")
            self._relogio += 10       # cada obra nova fica "mais recente" que a anterior
            os.utime(marcador, (self._relogio, self._relogio))
        return pasta

    @staticmethod
    def jogo(slug="jogo", titulo="Jogo", variantes=(("Bochino693/jogo", "", "TV Box"),)):
        return {"slug": slug, "titulo": titulo, "cor": "#123456", "variantes": [
            {"id": f"{slug}-{i}", "nome": f"{titulo} {ap}", "repo": repo, "pasta": pasta, "aparelho": ap}
            for i, (repo, pasta, ap) in enumerate(variantes)]}


class TestCatalogo(CasoDiagramas):
    def test_jogo_ainda_nao_baixado(self):
        r = self.d.montar([self.jogo()])
        self.assertEqual(r["jogos"][0]["baixado"], False)
        self.assertEqual(r["jogos"][0]["tem"], False)
        self.assertEqual(r["resumo"], {"com": 0, "desenhos": 0, "gerados": 0, "sketches": 0, "faltam": 1})

    def test_jogo_baixado_sem_placa(self):
        self.obra("bochino693-jogo", "a" * 12, {"project.godot": "x"})
        j = self.d.montar([self.jogo()])["jogos"][0]
        self.assertEqual((j["baixado"], j["tem"]), (True, False))

    def test_o_que_a_tela_recebe(self):
        self.obra("bochino693-jogo", "a" * 12, {
            "arduino/ligacao.png": PNG, "arduino/ligacao.pdf": b"%PDF",
            "arduino/placa/placa.ino": "#define PINO_SENSOR 4\n", "arduino/LEIA_ME.txt": "leia"})
        r = self.d.montar([self.jogo()])
        j = r["jogos"][0]
        self.assertEqual((j["slug"], j["titulo"], j["cor"], j["baixado"], j["tem"]),
                         ("jogo", "Jogo", "#123456", True, True))
        desenho, sketch, outro = j["desenhos"][0], j["sketches"][0], j["outros"][0]
        self.assertEqual((desenho["titulo"], desenho["local"], desenho["de"]), ("Ligação", "arduino", []))
        self.assertEqual([x["rotulo"] for x in desenho["extras"]], ["PDF"])
        self.assertEqual((sketch["nome"], sketch["arquivo"], sketch["placa"]), ("Placa", "placa.ino", "Arduino"))
        self.assertEqual(sketch["pinos"][0]["pino"], "D4")
        self.assertEqual((outro["titulo"], outro["tipo"], outro["arquivo"]), ("Leia-me", "Texto", "LEIA_ME.txt"))
        for item in (desenho, sketch, outro, desenho["extras"][0]):
            self.assertRegex(item["id"], r"^[0-9a-f]{24}$")
            self.assertNotIn("digital", item)
        self.assertNotIn(str(self.tmp), repr(r))        # nenhum caminho do disco vai para a tela
        self.assertEqual(r["resumo"], {"com": 1, "desenhos": 1, "gerados": 0, "sketches": 1, "faltam": 0})
        self.assertEqual((j["modulos"], j["portas"], desenho["modulo"], desenho["gerado"]), ([], [], "", False))

    def test_programa_de_bancada_nao_conta_como_programa_do_jogo(self):
        self.obra("bochino693-jogo", "a" * 12, {
            "arduino/jogo/jogo.ino": "#define PINO_X 2\n", "arduino/teste_led/teste_led.ino": "#define PINO_X 2\n",
            "arduino/teste_motor/teste_motor.ino": "#define PINO_Y 3\n"})
        self.obra("bochino693-outro", "a" * 12, {"arduino/teste_so/teste_so.ino": "#define PINO_X 2\n"})
        r = self.d.montar([self.jogo(), self.jogo("outro", "Outro", (("Bochino693/outro", "", "PC"),))])
        self.assertEqual(len(r["jogos"][0]["sketches"]), 3)
        self.assertEqual(r["resumo"]["sketches"], 2)        # 1 do jogo + o único (de teste) do outro

    def test_usa_o_codigo_mais_novo_e_ignora_extracao_pela_metade(self):
        self.obra("bochino693-jogo", "a" * 12, {"arduino/ligacao_velha.png": PNG})
        self.obra("bochino693-jogo", "b" * 12, {"arduino/ligacao_nova.png": PNG})
        self.obra("bochino693-jogo", "c" * 12, {"arduino/ligacao_quebrada.png": PNG}, marca=False)
        j = self.d.montar([self.jogo()])["jogos"][0]
        self.assertEqual([d["titulo"] for d in j["desenhos"]], ["Ligação nova"])

    def test_nao_confunde_repositorios_de_nome_parecido(self):
        self.obra("bochino693-beta7", "a" * 12, {"arduino/ligacao_do_sete.png": PNG})
        self.obra("bochino693-beta-advanced", "a" * 12, {"arduino/ligacao_do_outro.png": PNG})
        j = self.d.montar([self.jogo(variantes=(("Bochino693/beta", "", "TV Box"),))])["jogos"][0]
        self.assertEqual(j["baixado"], False)
        self.assertIsNone(self.d.obra_de(""))
        self.assertEqual(self.d.obra_de("Bochino693/beta7").name, "bochino693-beta7-" + "a" * 12)

    def test_repositorio_com_varias_coisas_olha_so_a_pasta_do_jogo(self):
        self.obra("bochino693-beta700", "a" * 12, {
            "grid_blast/godot/project.godot": "x", "grid_blast/esp32/mesa/mesa.ino": "#define PINO_SDA 21\n",
            "outro_jogo/arduino/ligacao.png": PNG})
        j = self.d.montar([self.jogo(variantes=(("Bochino693/beta700", "grid_blast/godot", "TV Box"),))])["jogos"][0]
        self.assertEqual([s["nome"] for s in j["sketches"]], ["Mesa"])
        self.assertEqual(j["sketches"][0]["pinos"][0]["pino"], "GPIO 21")
        self.assertEqual([(d["titulo"], d["gerado"]) for d in j["desenhos"]], [("Montagem: Mesa", True)])

    def test_mesmo_arquivo_em_dois_repositorios_aparece_uma_vez(self):
        comum = {"arduino/leds/leds.ino": "#define PINO_LED 6\n", "arduino/ligacao.png": PNG}
        self.obra("bochino693-tvbox", "a" * 12, {**comum, "arduino/zero_delay.png": PNG + b"tv"})
        self.obra("bochino693-pc", "a" * 12, comum)
        j = self.d.montar([self.jogo(variantes=(("Bochino693/tvbox", "", "TV Box"), ("Bochino693/pc", "", "PC")))])
        j = j["jogos"][0]
        self.assertEqual([(d["titulo"], d["de"]) for d in j["desenhos"]],
                         [("Ligação", []), ("Zero Delay", ["TV Box"])])     # o que é de um só diz de qual
        self.assertEqual([(s["nome"], s["de"]) for s in j["sketches"]], [("LEDs", [])])

    def test_arquivo_de_mesmo_nome_mas_conteudo_diferente_aparece_duas_vezes(self):
        self.obra("bochino693-tvbox", "a" * 12, {"arduino/jogo/jogo.ino": "#define PINO_LED 6\n"})
        self.obra("bochino693-pc", "a" * 12, {"arduino/jogo/jogo.ino": "#define PINO_LED 7\n"})
        j = self.d.montar([self.jogo(variantes=(("Bochino693/tvbox", "", "TV Box"), ("Bochino693/pc", "", "PC")))])
        self.assertEqual(sorted((s["pinos"][0]["pino"], tuple(s["de"])) for s in j["jogos"][0]["sketches"]),
                         [("D6", ("TV Box",)), ("D7", ("PC",))])

    def test_lista_vazia_ou_jogo_sem_versao(self):
        self.assertEqual(self.d.montar([])["jogos"], [])
        self.assertEqual(self.d.montar(None)["jogos"], [])
        j = self.d.montar([{"slug": "x", "titulo": "X", "variantes": []}])["jogos"][0]
        self.assertEqual((j["baixado"], j["tem"]), (False, False))


class TestLerControles(unittest.TestCase):
    def test_borne_e_funcao_na_ordem_do_jogo(self):
        self.assertEqual([(p["acao"], p["porta"], p["funcao"], p["opcional"]) for p in ler_controles(BOTOES)], [
            ("input_start", "STR", "START", False), ("input_z", "QUADRADO", "JOGADA ESQUERDA", False),
            ("input_credit", "SELECT", "CRÉDITO", False), ("input_teste", "R2", "CONFIGURAÇÃO", False)])

    def test_jogo_que_aprende_o_borne_e_passo_opcional(self):
        texto = ('const SEQUENCIA := [\n\t["input_start", "START", true],\n'
                 '\t["input_cesta", "SENSOR DA CESTA\\n(jogue uma bola na cesta)", true],\n'
                 '\t["input_credito", "FICHA / MOEDEIRO\\n(opcional)", false],\n]\n')
        self.assertEqual([(p["porta"], p["funcao"], p["obs"], p["opcional"]) for p in ler_controles(texto)], [
            ("", "START", "", False), ("", "SENSOR DA CESTA", "jogue uma bola na cesta", False),
            ("", "FICHA / MOEDEIRO", "opcional", True)])

    def test_o_que_nao_e_tabela_de_botoes(self):
        for texto in ("", "var SEQUENCIA = 3", 'const SEQUENCIA = [\n\t["input_so_um", "A"],\n]\n',
                      'const SEQUENCIA = [1, 2, 3]\n', 'const SEQUENCIA = [\n\t["a", "b"], ["c", "d"]\n'):
            self.assertEqual(ler_controles(texto), [], texto)

    def test_programa_de_maquina_de_credito(self):
        self.assertTrue(tem_cancela(ler_sketch(RELE)))
        self.assertTrue(tem_cancela(ler_sketch(PONTE)))
        self.assertFalse(tem_cancela(ler_sketch(LEDS)))                                   # sem cancela
        self.assertFalse(tem_cancela(ler_sketch("#define RELE_PINO 8\n")))                # cancela sem moedeiro
        self.assertFalse(tem_cancela({}))


class TestDesenho(unittest.TestCase):
    PROGRAMA = {"nome": "Placa", "arquivo": "placa.ino", "placa": "Arduino", "serial": "9600", "firmware": "3",
                "bibliotecas": ["Adafruit_NeoPixel"], "pinos": ler_sketch(RELE + "#define LED_PINO 6\n")["pinos"]}

    def conferir(self, svg):
        """É um SVG bem formado e sem nada de fora (script, link, imagem, fonte)."""
        xml.dom.minidom.parseString(svg)
        self.assertTrue(svg.startswith("<svg "))
        for proibido in ("<script", "href", "<image", "@font-face", "<foreignObject", "url(http", "javascript:"):
            self.assertNotIn(proibido, svg)
        return svg

    def test_prancha_da_placa_traz_os_pinos_do_programa(self):
        svg = self.conferir(desenho.prancha_da_placa("Jogo & Cia <1>", self.PROGRAMA, "Máquina de crédito",
                                                     "arduino/placa/placa.ino"))
        for trecho in ("JOGO &amp; CIA &lt;1&gt; · MONTAGEM DO ARDUINO", "MÁQUINA DE CRÉDITO", "ARDUINO NANO",
                       "TABELA DE PINOS", "sinal → D2", "sinal → D8", "sinal → A2", "sinal → D6", "placa.ino",
                       "Adafruit_NeoPixel", "serial a 9600", "firmware 3"):
            self.assertIn(trecho, svg)

    def test_esp32_e_pino_fora_do_nano_usam_a_placa_pelo_nome(self):
        esp = {**self.PROGRAMA, "placa": "ESP32", "pinos": ler_sketch("#define PINO_SDA 21\n", "esp32/x.ino")["pinos"]}
        svg = self.conferir(desenho.prancha_da_placa("Jogo", esp))
        self.assertIn("MONTAGEM DO ESP32", svg)
        self.assertIn("sinal → GPIO 21", svg)
        self.assertNotIn("ARDUINO NANO", svg)
        mega = {**self.PROGRAMA, "pinos": ler_sketch("#define PINO_MOTOR 44\n")["pinos"]}
        svg = self.conferir(desenho.prancha_da_placa("Jogo", mega))
        self.assertIn("sinal → D44", svg)
        self.assertNotIn("ARDUINO NANO", svg)

    def test_pino_que_so_vale_em_outra_placa_fica_so_na_tabela(self):
        texto = "#if defined(__AVR_ATmega2560__)\n#define SERVO_PINO 11\n#else\n#define SERVO_PINO 9\n#endif\n"
        svg = self.conferir(desenho.prancha_da_placa("Jogo", {**self.PROGRAMA, "pinos": ler_sketch(texto)["pinos"]}))
        self.assertIn("sinal → D9", svg)
        self.assertNotIn("sinal → D11", svg)
        self.assertIn("Servo (no Mega)", svg)

    def test_programa_sem_pino_e_com_muitos_pinos_nao_quebram(self):
        self.conferir(desenho.prancha_da_placa("Jogo", {"nome": "x", "pinos": []}))
        muitos = "".join(f"#define PINO_SENSOR_{i} {i}\n" for i in range(2, 14)) + \
                 "".join(f"#define PINO_BOTAO_{i} A{i}\n" for i in range(8))
        svg = self.conferir(desenho.prancha_da_placa("Jogo", {**self.PROGRAMA, "pinos": ler_sketch(muitos)["pinos"]}))
        self.assertEqual(svg.count("sinal → "), 20)

    def test_prancha_da_zero_delay(self):
        portas = ler_controles(BOTOES)
        svg = self.conferir(desenho.prancha_zero_delay("Strike Kids", portas, LIVRE, "autoload/ArcadeControls.gd",
                                                       sem_credito=True))
        for trecho in ("STRIKE KIDS · PLACA ZERO DELAY", "MÁQUINA SEMPRE LIVRE", "QUADRADO → JOGADA ESQUERDA",
                       "SELECT → CRÉDITO", "só com moedeiro", "A ORDEM QUE O JOGO PEDE", "IMPORTANTE",
                       "autoload/ArcadeControls.gd"):
            self.assertIn(trecho, svg)
        comum = self.conferir(desenho.prancha_zero_delay("Slam", [{"porta": "", "funcao": "START"},
                                                                  {"porta": "", "funcao": "FICHA", "opcional": True}]))
        self.assertNotIn("só com moedeiro", comum)
        self.assertIn("o jogo aprende qual borne", comum)

    def test_os_fios_nunca_se_cruzam(self):
        """Cada fio: sobe do pino, anda deitado e sobe até o cartão. Nenhum trecho encosta em outro fio."""
        sorteio = random.Random(7)
        for _ in range(300):
            n = sorteio.randint(1, 11)
            pinos = sorted(sorteio.sample(range(400, 2000, 20), n))
            passo = sorteio.choice([110, 160, 228])
            inicio = sorteio.randint(40, max(40, 2360 - passo * n))
            pontos = [(float(px), float(inicio + i * passo + 100)) for i, px in enumerate(pinos)]
            alturas = desenho._rotas(pontos, 100.0, 0.0)
            for i, (px, cx) in enumerate(pontos):
                self.assertTrue(alturas[i] is None or 0.0 <= alturas[i] <= 100.0)
                for k, (qx, dx) in enumerate(pontos):
                    if k == i or alturas[k] is None:
                        continue
                    esq, dire = min(qx, dx), max(qx, dx)
                    hi = alturas[i] if alturas[i] is not None else 0.0
                    # o trecho em pé do pino i (de 100 até a altura dele) e o do cartão i (dela até 0)
                    self.assertFalse(esq < px < dire and min(hi, 100.0) < alturas[k] < 100.0, (pontos, alturas))
                    self.assertFalse(esq < cx < dire and 0.0 < alturas[k] < hi, (pontos, alturas))
                    if alturas[i] is not None and k > i and abs(alturas[i] - alturas[k]) < 0.01:
                        self.assertTrue(max(px, cx) < esq or dire < min(px, cx), (pontos, alturas))

    def test_texto_comprido_e_cortado(self):
        self.assertEqual(desenho.cortar("curto", 20, 500), "curto")
        cortado = desenho.cortar("um texto bem comprido que não cabe", 20, 150)
        self.assertTrue(cortado.endswith("…") and desenho.largura(cortado, 20) <= 150)
        linhas = desenho.quebrar("palavra " * 30, 20, 300, linhas=3)
        self.assertEqual(len(linhas), 3)
        self.assertTrue(all(desenho.largura(x, 20) <= 300 for x in linhas))
        self.assertEqual(desenho.cor_valida("javascript:x"), desenho.AZUL)


class TestModulos(CasoDiagramas):
    BOLICHE = {
        "autoload/ArcadeControls.gd": BOTOES, "arduino/LEIA-ME.txt": "qual escolher",
        "arduino/1_RELE_principal/ligacao_arduino_rele.png": PNG,
        "arduino/1_RELE_principal/strike_kids_rele/strike_kids_rele.ino": RELE,
        "arduino/2_PONTE_H/ligacao_arduino_ponte_h.png": PNG,
        "arduino/2_PONTE_H/strike_kids_ponte_h/strike_kids_ponte_h.ino": PONTE}

    def boliche(self, extra=None):
        self.obra("bochino693-jogo", "a" * 12, {**self.BOLICHE, **(extra or {})})
        return self.d.montar([self.jogo(titulo="Boliche")])["jogos"][0]

    def test_boliche_sempre_livre_na_zero_delay_e_credito_no_arduino_com_cancela(self):
        j = self.boliche()
        self.assertEqual([(m["chave"], m["titulo"], m["etiqueta"]) for m in j["modulos"]], [
            ("geral", "Vale para todas as montagens", ""),
            ("zero-delay", "Placa Zero Delay", LIVRE),
            ("placa:strike_kids_rele", "Arduino · Relé principal", CREDITO),
            ("placa:strike_kids_ponte_h", "Arduino · Ponte H", CREDITO)])
        self.assertTrue(all(m["resumo"] for m in j["modulos"]))
        self.assertEqual([(t["arquivo"], t["modulo"], len(t["itens"])) for t in j["portas"]],
                         [("ArcadeControls.gd", "zero-delay", 4)])
        self.assertEqual(j["tem"], True)

    def test_zero_delay_sem_desenho_ganha_a_prancha_no_padrao(self):
        j = self.boliche()
        gerados = [d for d in j["desenhos"] if d["gerado"]]
        self.assertEqual([(d["titulo"], d["modulo"]) for d in gerados],
                         [("Zero Delay: os bornes", "zero-delay")])
        self.assertEqual([d["gerado"] for d in j["desenhos"]], [False, False, True])     # o feito à mão vem primeiro
        caminho, tipo = self.d.imagem(gerados[0]["id"])
        self.assertEqual((tipo, caminho.parent), ("image/svg+xml", (self.pastas.raiz / "diagramas").resolve()))
        svg = caminho.read_text(encoding="utf-8")
        xml.dom.minidom.parseString(svg)
        for trecho in ("BOLICHE · PLACA ZERO DELAY", "MÁQUINA SEMPRE LIVRE", "QUADRADO → JOGADA ESQUERDA",
                       "só com moedeiro", "autoload/ArcadeControls.gd · código aaaaaaa"):
            self.assertIn(trecho, svg)
        self.assertNotIn(str(self.tmp), svg)                         # nenhum caminho do disco no desenho

    def test_jogo_que_ja_traz_o_desenho_da_zero_delay_nao_ganha_outro(self):
        j = self.boliche({"docs/ZERO_DELAY_BOLICHE.png": PNG})
        self.assertEqual([(d["titulo"], d["gerado"]) for d in j["desenhos"] if d["modulo"] == "zero-delay"],
                         [("Zero Delay boliche", False)])

    def test_desenho_geral_do_jogo_vale_por_todos(self):
        """Slam Arena: um desenho só, da máquina inteira -> o Gerador não desenha nada por cima."""
        self.obra("bochino693-jogo", "a" * 12, {
            "autoload/Controles.gd": BOTOES, "docs/diagrama_montagem.png": PNG, "arduino/leds/leds.ino": LEDS})
        j = self.d.montar([self.jogo()])["jogos"][0]
        self.assertEqual([d["gerado"] for d in j["desenhos"]], [False])
        self.assertEqual([(m["chave"], m["etiqueta"]) for m in j["modulos"]],
                         [("geral", ""), ("zero-delay", ""), ("placa:leds", "")])     # sem cancela: sem etiqueta
        self.assertEqual(j["modulos"][2]["resumo"], "Liga: LED, Start.")

    def test_programa_sem_desenho_ganha_a_prancha_e_o_de_teste_nao_conta(self):
        self.obra("bochino693-jogo", "a" * 12, {
            "esp32/mesa/mesa.ino": "#define PINO_SDA 21\n#include <WiFi.h>\n",
            "esp32/mesa_teste/mesa_teste.ino": "#define PINO_TOQUE 4\n", "esp32/mesa_teste/ligacao_teste.png": PNG})
        r = self.d.montar([self.jogo(titulo="Mesa")])
        j = r["jogos"][0]
        self.assertEqual(j["modulos"], [])                           # montagem de um jeito só: tudo junto
        self.assertEqual([(d["titulo"], d["gerado"], d["modulo"]) for d in j["desenhos"]],
                         [("Ligação teste", False, ""), ("Montagem: Mesa", True, "")])
        self.assertEqual((r["resumo"]["desenhos"], r["resumo"]["gerados"]), (2, 1))
        svg = self.d.imagem(j["desenhos"][1]["id"])[0].read_text(encoding="utf-8")
        self.assertIn("sinal → GPIO 21", svg)
        self.assertIn("REDE (Wi-Fi)", svg)

    def test_programa_sem_pino_declarado_nao_ganha_desenho_vazio(self):
        self.obra("bochino693-jogo", "a" * 12, {"arduino/x/x.ino": "void setup(){}\n"})
        self.assertEqual(self.d.montar([self.jogo()])["jogos"][0]["desenhos"], [])

    def test_codigo_novo_refaz_a_prancha_e_a_velha_sai_da_pasta(self):
        self.obra("bochino693-jogo", "a" * 12, {"arduino/x/x.ino": "#define PINO_SENSOR 4\n"})
        antes = self.d.montar([self.jogo()])["jogos"][0]["desenhos"][0]
        de_novo = self.d.montar([self.jogo()])["jogos"][0]["desenhos"][0]
        self.assertEqual(antes["id"], de_novo["id"])                 # não redesenha a cada pedido
        pasta = self.pastas.raiz / "diagramas"
        self.assertEqual(len(list(pasta.glob("*.svg"))), 1)
        self.obra("bochino693-jogo", "b" * 12, {"arduino/x/x.ino": "#define PINO_SENSOR 5\n"})
        depois = self.d.montar([self.jogo()])["jogos"][0]["desenhos"][0]
        self.assertNotEqual(depois["id"], antes["id"])
        self.assertIsNone(self.d.caminho(antes["id"]))
        self.assertEqual(len(list(pasta.glob("*.svg"))), 1)
        self.assertIn("sinal → D5", self.d.imagem(depois["id"])[0].read_text(encoding="utf-8"))

    def test_prancha_apagada_da_pasta_e_refeita(self):
        self.obra("bochino693-jogo", "a" * 12, {"arduino/x/x.ino": "#define PINO_SENSOR 4\n"})
        d = self.d.montar([self.jogo()])["jogos"][0]["desenhos"][0]
        self.d.imagem(d["id"])[0].unlink()
        d = self.d.montar([self.jogo()])["jogos"][0]["desenhos"][0]
        self.assertIsNotNone(self.d.imagem(d["id"]))

    def test_arquivo_estranho_na_pasta_das_pranchas_nao_e_apagado(self):
        pasta = self.pastas.raiz / "diagramas"
        pasta.mkdir(parents=True)
        (pasta / "meu-desenho.svg").write_text("<svg/>", encoding="utf-8")
        self.obra("bochino693-jogo", "a" * 12, {"arduino/x/x.ino": "#define PINO_SENSOR 4\n"})
        self.d.montar([self.jogo()])
        self.assertTrue((pasta / "meu-desenho.svg").exists())

    def test_jogo_kids_mostra_a_zero_delay_e_a_pico_cada_uma_com_o_nome_dela(self):
        self.obra("bochino693-jogo", "a" * 12, KIDS)
        r = self.d.montar([self.jogo(titulo="Speed Kids")])
        j = r["jogos"][0]
        self.assertEqual([(m["chave"], m["titulo"], m["etiqueta"]) for m in j["modulos"]], [
            ("geral", "Vale para todas as montagens", ""),
            ("zero-delay", "Placa Zero Delay", ""),          # sem cancela no jogo: ninguém é "livre" ou "crédito"
            ("placa:pico", "Raspberry Pi Pico", "")])
        self.assertEqual(j["modulos"][2]["resumo"], "Liga: Potenciômetro, Botão, Moeda.")
        # os dois desenhos são os do jogo: a Pico não ganha a prancha do Arduino por cima
        self.assertEqual([(d["titulo"], d["modulo"], d["gerado"]) for d in j["desenhos"]], [
            ("Montagem", "placa:pico", False), ("Montagem Zero Delay", "zero-delay", False)])
        s = j["sketches"][0]
        self.assertEqual((s["nome"], s["arquivo"], s["local"], s["modulo"], s["linguagem"], s["junto"]),
                         ("Programa da Pico", "code.py", "montagem/pico", "placa:pico", "CircuitPython", ["boot.py"]))
        self.assertEqual(self.d.caminho(s["id"]).name, "code.py")
        self.assertEqual([(o["titulo"], o["tipo"], o["arquivo"], o["modulo"]) for o in j["outros"]],
                         [("Speed Kids — montagem do controle", "Texto", "MONTAGEM.md", "geral")])
        self.assertEqual(r["resumo"], {"com": 1, "desenhos": 2, "gerados": 0, "sketches": 1, "faltam": 0})
        self.assertNotIn(str(self.tmp), repr(r))                     # nenhum caminho do disco vai para a tela

    def test_pico_sem_desenho_no_jogo_nao_ganha_prancha_de_arduino(self):
        self.obra("bochino693-jogo", "a" * 12, {"pico/code.py": PICO})
        j = self.d.montar([self.jogo()])["jogos"][0]
        self.assertEqual((j["desenhos"], j["modulos"], j["tem"]), ([], [], True))
        self.assertEqual([p["pino"] for p in j["sketches"][0]["pinos"]], ["GP26", "GP15", "GP9"])

    def test_tabela_diferente_em_cada_aparelho_diz_de_qual_e(self):
        self.obra("bochino693-tvbox", "a" * 12, {"autoload/ArcadeControls.gd": BOTOES})
        self.obra("bochino693-pc", "a" * 12, {"autoload/ArcadeControls.gd": BOTOES.replace("R2", "L3")})
        j = self.d.montar([self.jogo(variantes=(("Bochino693/tvbox", "", "TV Box"), ("Bochino693/pc", "", "PC")))])
        j = j["jogos"][0]
        self.assertEqual(sorted((t["itens"][3]["porta"], tuple(t["de"])) for t in j["portas"]),
                         [("L3", ("PC",)), ("R2", ("TV Box",))])
        self.assertEqual(sorted(tuple(d["de"]) for d in j["desenhos"]), [("PC",), ("TV Box",)])
        self.assertEqual(j["modulos"], [])                           # só a placa de botões: sem divisão


class TestIds(CasoDiagramas):
    def preparar(self):
        self.pasta = self.obra("bochino693-jogo", "a" * 12, {
            "arduino/ligacao.png": PNG, "arduino/ligacao.pdf": b"%PDF", "arduino/placa/placa.ino": "#define PINO_X 2\n"})
        j = self.d.montar([self.jogo()])["jogos"][0]
        return j["desenhos"][0], j["sketches"][0]

    def test_id_leva_ao_arquivo_certo(self):
        desenho, sketch = self.preparar()
        caminho, tipo = self.d.imagem(desenho["id"])
        self.assertEqual((caminho.name, tipo), ("ligacao.png", "image/png"))
        self.assertEqual(self.d.caminho(sketch["id"]).name, "placa.ino")
        self.assertEqual(self.d.caminho(desenho["extras"][0]["id"]).name, "ligacao.pdf")

    def test_so_imagem_e_entregue_como_imagem(self):
        desenho, sketch = self.preparar()
        self.assertIsNone(self.d.imagem(sketch["id"]))
        self.assertIsNone(self.d.imagem(desenho["extras"][0]["id"]))

    def test_o_que_a_varredura_nao_achou_nao_existe(self):
        self.preparar()
        for chute in ("", None, "0" * 24, "../../config.json", str(self.pastas.config), "arduino/ligacao.png", 7):
            self.assertIsNone(self.d.caminho(chute), chute)
            self.assertIsNone(self.d.imagem(chute), chute)

    def test_arquivo_que_sumiu(self):
        desenho, _ = self.preparar()
        (self.pasta / "arduino/ligacao.png").unlink()
        self.assertIsNone(self.d.imagem(desenho["id"]))

    def test_atalho_que_aponta_para_fora_da_pasta_dos_jogos_nao_e_seguido(self):
        desenho, _ = self.preparar()
        segredo = self.tmp / "segredo.png"
        segredo.write_bytes(PNG)
        alvo = self.pasta / "arduino/ligacao.png"
        alvo.unlink()
        try:
            alvo.symlink_to(segredo)
        except (OSError, NotImplementedError):
            self.skipTest("este sistema não deixa criar atalho")
        self.assertIsNone(self.d.caminho(desenho["id"]))
        self.assertIsNone(self.d.imagem(desenho["id"]))

    def test_codigo_novo_aposenta_os_ids_do_antigo(self):
        desenho, _ = self.preparar()
        self.obra("bochino693-jogo", "b" * 12, {"arduino/ligacao.png": PNG + b"nova"})
        novo = self.d.montar([self.jogo()])["jogos"][0]["desenhos"][0]
        self.assertNotEqual(novo["id"], desenho["id"])
        self.assertIsNone(self.d.caminho(desenho["id"]))
        self.assertEqual(self.d.imagem(novo["id"])[0].read_bytes(), PNG + b"nova")

    def test_varredura_e_guardada_e_o_id_nao_muda_entre_pedidos(self):
        desenho, _ = self.preparar()
        (self.pasta / "arduino/ligacao_2.png").write_bytes(PNG)     # mexer na pasta já varrida não aparece...
        de_novo = self.d.montar([self.jogo()])["jogos"][0]["desenhos"]
        self.assertEqual([d["id"] for d in de_novo], [desenho["id"]])
        outro = Diagramas(self.pastas)                              # ...até abrir o programa de novo
        self.assertEqual(len(outro.montar([self.jogo()])["jogos"][0]["desenhos"]), 2)


class TestTexto(CasoDiagramas):
    """As instruções de montagem (.md/.txt) lidas dentro do Gerador."""

    def kids(self, extra=None, sem=()):
        arquivos = {nome: conteudo for nome, conteudo in {**KIDS, **(extra or {})}.items() if nome not in sem}
        self.pasta = self.obra("bochino693-jogo", "a" * 12, arquivos)
        return self.d.montar([self.jogo()])["jogos"][0]

    def test_instrucoes_com_as_figuras_do_proprio_jogo(self):
        j = self.kids()
        r = self.d.texto(j["outros"][0]["id"])
        self.assertEqual((r["arquivo"], r["markdown"], r["texto"]), ("MONTAGEM.md", True, INSTRUCOES))
        # cada figura citada aponta para o MESMO id que a página já usa para o desenho
        self.assertEqual(r["imagens"], {"montagem/MONTAGEM.png": j["desenhos"][0]["id"],
                                        "montagem/MONTAGEM_ZERO_DELAY.png": j["desenhos"][1]["id"]})
        for ident in r["imagens"].values():
            self.assertIsNotNone(self.d.imagem(ident))
        self.assertNotIn(str(self.tmp), repr(r))

    def test_figura_que_a_pagina_nao_listava_ganha_id_e_so_vale_dentro_do_jogo(self):
        (self.pastas.raiz / "segredo.png").write_bytes(PNG)
        self.obra("bochino693-outro", "b" * 12, {"assets/capa.png": PNG})
        texto = ("![foto](assets/foto_da_maquina.jpg)\n"                    # do jogo, mas a página não listava
                 "![de novo](<assets/foto_da_maquina.jpg>)\n"
                 "![fora do Gerador](../../segredo.png)\n"
                 "![de outro jogo](../bochino693-outro-bbbbbbbbbbbb/assets/capa.png)\n"
                 "![da internet](https://exemplo.com/a.png) ![sem protocolo](//exemplo.com/a.png)\n"
                 "![do disco](C:/Windows/win.png) ![do disco](/etc/passwd.png)\n"
                 "![programa](montagem/pico/code.py) ![sumiu](assets/nao_existe.png) ![vazia](assets/vazia.png)\n")
        j = self.kids({"MONTAGEM.md": texto, "assets/foto_da_maquina.jpg": b"\xff\xd8jpg", "assets/vazia.png": b""})
        r = self.d.texto(j["outros"][0]["id"])
        self.assertEqual(list(r["imagens"]), ["assets/foto_da_maquina.jpg"])
        caminho, tipo = self.d.imagem(r["imagens"]["assets/foto_da_maquina.jpg"])
        self.assertEqual((caminho.name, tipo), ("foto_da_maquina.jpg", "image/jpeg"))
        de_novo = self.d.texto(j["outros"][0]["id"])                 # pedir de novo não inventa outro id
        self.assertEqual(de_novo["imagens"], r["imagens"])

    def test_txt_e_texto_puro_e_arquivo_antigo_em_ansi_nao_quebra(self):
        j = self.kids({"montagem/LIGACAO.txt": "x"}, sem=("MONTAGEM.md",))
        (self.pasta / "montagem/LIGACAO.txt").write_bytes("Ligação do botão: ![x](MONTAGEM.png)".encode("cp1252"))
        r = self.d.texto(j["outros"][0]["id"])
        self.assertEqual((r["arquivo"], r["markdown"], r["imagens"]), ("LIGACAO.txt", False, {}))
        self.assertEqual(r["texto"], "Ligação do botão: ![x](MONTAGEM.png)")

    def test_pasta_do_gerador_alcancada_por_outro_caminho_usa_os_mesmos_ids(self):
        """No Windows a pasta chega com nome curto (RUNNER~1) ou por atalho: a figura é a mesma da página."""
        de_verdade = self.tmp / "gerador-de-verdade"
        de_verdade.mkdir()
        atalho = self.tmp / "gerador-atalho"
        try:
            atalho.symlink_to(de_verdade, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("este sistema não deixa criar atalho")
        self.pastas = Pastas(atalho).criar()
        self.d = Diagramas(self.pastas)
        j = self.kids()
        r = self.d.texto(j["outros"][0]["id"])
        self.assertEqual(r["imagens"], {"montagem/MONTAGEM.png": j["desenhos"][0]["id"],
                                        "montagem/MONTAGEM_ZERO_DELAY.png": j["desenhos"][1]["id"]})

    def test_quebra_de_linha_do_windows_chega_como_uma_so(self):
        j = self.kids()
        (self.pasta / "MONTAGEM.md").write_bytes(b"\xef\xbb\xbf# T\xc3\xadtulo\r\n\r\n| a | b |\r\n|---|---|\r\nfim\rvelho")
        r = self.d.texto(j["outros"][0]["id"])
        self.assertEqual(r["texto"], "# Título\n\n| a | b |\n|---|---|\nfim\nvelho")      # sem a marca do começo

    def test_so_texto_que_a_varredura_achou(self):
        j = self.kids({"montagem/esquema_eletrico.pdf": b"%PDF-1.4"})
        pdf = next(o for o in j["outros"] if o["tipo"] == "PDF")
        for ident in (j["desenhos"][0]["id"], j["sketches"][0]["id"], pdf["id"], "0" * 24, "", None, 7,
                      "../MONTAGEM.md", str(self.pasta / "MONTAGEM.md"), str(self.pastas.config)):
            self.assertIsNone(self.d.texto(ident), ident)

    def test_texto_que_sumiu_ou_ficou_em_branco(self):
        j = self.kids()
        ident = j["outros"][0]["id"]
        (self.pasta / "MONTAGEM.md").write_text("  \n\n", encoding="utf-8")
        self.assertIsNone(self.d.texto(ident))
        (self.pasta / "MONTAGEM.md").unlink()
        self.assertIsNone(self.d.texto(ident))

    def test_atalho_que_aponta_para_fora_nao_e_lido(self):
        j = self.kids()
        segredo = self.tmp / "segredo.md"
        segredo.write_text("# a senha", encoding="utf-8")
        alvo = self.pasta / "MONTAGEM.md"
        alvo.unlink()
        try:
            alvo.symlink_to(segredo)
        except (OSError, NotImplementedError):
            self.skipTest("este sistema não deixa criar atalho")
        self.assertIsNone(self.d.texto(j["outros"][0]["id"]))

    def test_codigo_novo_aposenta_o_texto_e_as_figuras_do_antigo(self):
        j = self.kids({"MONTAGEM.md": "![foto](assets/foto.png)", "assets/foto.png": PNG})
        ident = j["outros"][0]["id"]
        figura = self.d.texto(ident)["imagens"]["assets/foto.png"]
        self.obra("bochino693-jogo", "b" * 12, {**KIDS, "MONTAGEM.md": "# Montagem nova"})
        novo = self.d.montar([self.jogo()])["jogos"][0]["outros"][0]
        self.assertEqual(self.d.texto(novo["id"])["texto"], "# Montagem nova")
        self.assertIsNone(self.d.texto(ident))
        self.assertIsNone(self.d.imagem(figura))


class TestCodigo(CasoDiagramas):
    """O programa da placa (o .ino do Arduino, o code.py da Pico) lido dentro do Gerador."""

    SKETCH = ("// Mesa do jogo\n#include <Servo.h>\n#define PINO_SENSOR 4   // sensor da bola\n\n"
              "void setup() {\n  Serial.begin(9600);\n  if (a < b && c > d) Serial.println(\"<ok>\");\n}\n")

    def arduino(self, extra=None):
        self.pasta = self.obra("bochino693-jogo", "a" * 12, {
            "arduino/ligacao.png": PNG, "arduino/LEIA-ME.txt": "como ligar", "autoload/ArcadeControls.gd": BOTOES,
            "arduino/mesa/mesa.ino": self.SKETCH, **(extra or {})})
        return self.d.montar([self.jogo()])["jogos"][0]

    def kids(self):
        self.pasta = self.obra("bochino693-jogo", "a" * 12, KIDS)
        return self.d.montar([self.jogo()])["jogos"][0]

    def test_programa_do_arduino_sai_inteiro_como_esta_no_arquivo(self):
        j = self.arduino()
        s = j["sketches"][0]
        self.assertEqual(s["partes"], [{"id": s["id"], "arquivo": "mesa.ino"}])
        r = self.d.codigo(s["id"])
        self.assertEqual(r, {"arquivo": "mesa.ino", "linguagem": "arduino", "texto": self.SKETCH, "linhas": 8})
        self.assertNotIn(str(self.tmp), repr(r))
        self.assertNotIn(str(self.tmp), repr(j))                     # a página não recebe caminho do disco

    def test_pico_traz_o_programa_e_o_que_vai_para_a_placa_com_ele(self):
        j = self.kids()
        s = j["sketches"][0]
        self.assertEqual([p["arquivo"] for p in s["partes"]], ["code.py", "boot.py"])
        self.assertEqual(s["partes"][0]["id"], s["id"])
        principal, junto = (self.d.codigo(p["id"]) for p in s["partes"])
        self.assertEqual((principal["arquivo"], principal["linguagem"], principal["texto"]), ("code.py", "python", PICO))
        self.assertEqual((junto["arquivo"], junto["linguagem"], junto["texto"], junto["linhas"]),
                         ("boot.py", "python", "import usb_hid\n", 1))
        # a ferramenta em Python do jogo (tools/main.py) não é programa de placa: não tem id nenhum
        self.assertEqual([c.name for c in self.d._arquivos.values() if c.suffix == ".py"], ["code.py", "boot.py"])

    def test_abas_do_sketch_vem_junto(self):
        """O .h e o .cpp da pasta do sketch: sem eles o programa não compila na IDE do Arduino."""
        j = self.arduino({"arduino/mesa/pinos.h": "#define PINO_LED 6\n", "arduino/mesa/Motor.cpp": "void girar() {}\n",
                          "arduino/mesa/vazio.h": "", "arduino/mesa/notas.txt": "lembrar", "arduino/mesa/foto.png": PNG,
                          "arduino/outro.h": "// de outra pasta\n"})
        s = j["sketches"][0]
        self.assertEqual([p["arquivo"] for p in s["partes"]], ["mesa.ino", "Motor.cpp", "pinos.h"])
        r = self.d.codigo(s["partes"][2]["id"])
        self.assertEqual((r["arquivo"], r["linguagem"], r["texto"]), ("pinos.h", "arduino", "#define PINO_LED 6\n"))

    def test_so_programa_de_placa_sai_como_codigo(self):
        """Nem o script do jogo (de onde saiu a tabela dos botões), nem desenho, nem instrução."""
        j = self.arduino({"arduino/esquema.pdf": b"%PDF-1.4"})
        tabela = j["portas"][0]
        self.assertEqual(self.d.caminho(tabela["id"]).name, "ArcadeControls.gd")     # o id existe (Mostrar na pasta)
        pdf = next(o for o in j["outros"] if o["tipo"] == "PDF")
        texto = next(o for o in j["outros"] if o["tipo"] == "Texto")
        for ident in (tabela["id"], j["desenhos"][0]["id"], pdf["id"], texto["id"], "0" * 24, "", None, 7,
                      "../arduino/mesa/mesa.ino", str(self.pasta / "arduino/mesa/mesa.ino"), str(self.pastas.config)):
            self.assertIsNone(self.d.codigo(ident), ident)
        self.assertIsNone(self.d.texto(j["sketches"][0]["id"]))       # e o programa não sai como instrução

    def test_arquivo_salvo_no_windows_e_em_ansi(self):
        j = self.arduino()
        (self.pasta / "arduino/mesa/mesa.ino").write_bytes("// ligação do botão\r\n#define PINO 2\r\n".encode("cp1252"))
        r = self.d.codigo(j["sketches"][0]["id"])
        self.assertEqual((r["texto"], r["linhas"]), ("// ligação do botão\n#define PINO 2\n", 2))
        (self.pasta / "arduino/mesa/mesa.ino").write_bytes(b"\xef\xbb\xbf// in\xc3\xadcio\nint a;")   # sem quebra no fim
        r = self.d.codigo(j["sketches"][0]["id"])
        self.assertEqual((r["texto"], r["linhas"]), ("// início\nint a;", 2))

    def test_programa_que_sumiu_ficou_em_branco_ou_grande_demais(self):
        j = self.arduino()
        ident = j["sketches"][0]["id"]
        with mock.patch.object(modulo_diagramas, "LIMITE_SKETCH", 20):
            self.assertIsNone(self.d.codigo(ident))
        self.assertEqual(self.d.codigo(ident)["arquivo"], "mesa.ino")
        (self.pasta / "arduino/mesa/mesa.ino").write_text(" \n\n", encoding="utf-8")
        self.assertIsNone(self.d.codigo(ident))
        (self.pasta / "arduino/mesa/mesa.ino").unlink()
        self.assertIsNone(self.d.codigo(ident))

    def test_programa_maior_que_as_instrucoes_ainda_abre(self):
        """O limite é o do programa de placa (2 MB), não o das instruções (512 KB)."""
        grande = "// linha de comentário para encher\n" * 20000          # ~700 KB
        j = self.arduino({"arduino/mesa/mesa.ino": "#define PINO_SENSOR 4\n" + grande})
        r = self.d.codigo(j["sketches"][0]["id"])
        self.assertEqual((r["linhas"], len(r["texto"]) > modulo_diagramas.LIMITE_TEXTO), (20001, True))

    def test_atalho_que_aponta_para_fora_nao_e_lido(self):
        j = self.arduino()
        segredo = self.tmp / "segredo.ino"
        segredo.write_text("// a senha", encoding="utf-8")
        alvo = self.pasta / "arduino/mesa/mesa.ino"
        alvo.unlink()
        try:
            alvo.symlink_to(segredo)
        except (OSError, NotImplementedError):
            self.skipTest("este sistema não deixa criar atalho")
        self.assertIsNone(self.d.codigo(j["sketches"][0]["id"]))

    def test_codigo_novo_aposenta_o_programa_antigo(self):
        j = self.arduino()
        antigo = j["sketches"][0]["id"]
        self.obra("bochino693-jogo", "b" * 12, {"arduino/mesa/mesa.ino": "#define PINO_SENSOR 7\n"})
        novo = self.d.montar([self.jogo()])["jogos"][0]["sketches"][0]
        self.assertEqual(self.d.codigo(novo["id"])["texto"], "#define PINO_SENSOR 7\n")
        self.assertIsNone(self.d.codigo(antigo))
        self.assertEqual(self.d._programas, {novo["id"]})                # a memória não guarda o que saiu

    def test_outro_gerador_aberto_so_conhece_o_que_ele_mesmo_listou(self):
        j = self.arduino()
        outro = Diagramas(self.pastas)
        self.assertIsNone(outro.codigo(j["sketches"][0]["id"]))
        outro.montar([self.jogo()])
        self.assertEqual(outro.codigo(j["sketches"][0]["id"])["arquivo"], "mesa.ino")


if __name__ == "__main__":
    unittest.main()
