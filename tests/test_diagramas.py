"""A página Diagramas: achar os desenhos e os programas de placa no código dos jogos e ler os pinos.

Tudo em pastas temporárias, com arquivos de mentira no formato dos repositórios de verdade.
"""
import os
import time
import unittest
from pathlib import Path

from ajuda import CasoComPasta

from lsgerador.diagramas import Diagramas, ler_sketch, titulo_legivel, varrer
from lsgerador.fonte import MARCA_OK

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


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


class TestVarrer(CasoComPasta):
    def jogo(self, arquivos):
        return criar(self.tmp / "jogo", arquivos)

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
        self.assertEqual(varrer(raiz), {"desenhos": [], "sketches": [], "outros": []})

    def test_arquivo_vazio_nao_aparece(self):
        raiz = self.jogo({"arduino/ligacao.png": b"", "arduino/placa/placa.ino": "", "arduino/LEIA.txt": ""})
        self.assertEqual(varrer(raiz), {"desenhos": [], "sketches": [], "outros": []})

    def test_ordem_natural_dos_desenhos(self):
        raiz = self.jogo({f"docs/MONTAGEM_{n}.png": PNG for n in (10, 2, 1)})
        self.assertEqual([d["titulo"] for d in varrer(raiz)["desenhos"]], ["Montagem 1", "Montagem 2", "Montagem 10"])

    def test_pasta_sem_nada_ou_que_nao_existe(self):
        self.assertEqual(varrer(self.jogo({"main.gd": "x"})), {"desenhos": [], "sketches": [], "outros": []})
        self.assertEqual(varrer(self.tmp / "nao-existe"), {"desenhos": [], "sketches": [], "outros": []})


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
        self.assertEqual(r["resumo"], {"com": 0, "desenhos": 0, "sketches": 0, "faltam": 1})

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
        self.assertEqual(r["resumo"], {"com": 1, "desenhos": 1, "sketches": 1, "faltam": 0})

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
        self.assertEqual(j["desenhos"], [])

    def test_mesmo_arquivo_em_dois_repositorios_aparece_uma_vez(self):
        comum = {"arduino/leds/leds.ino": "#define PINO_LED 6\n", "arduino/ligacao.png": PNG}
        self.obra("bochino693-tvbox", "a" * 12, {**comum, "arduino/zero_delay.png": PNG + b"tv"})
        self.obra("bochino693-pc", "a" * 12, comum)
        j = self.d.montar([self.jogo(variantes=(("Bochino693/tvbox", "", "TV Box"), ("Bochino693/pc", "", "PC")))])
        j = j["jogos"][0]
        self.assertEqual([(d["titulo"], d["de"]) for d in j["desenhos"]],
                         [("Ligação", []), ("Zero delay", ["TV Box"])])     # o que é de um só diz de qual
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


if __name__ == "__main__":
    unittest.main()
