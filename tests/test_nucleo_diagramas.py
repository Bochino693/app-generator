"""O núcleo entregando os diagramas para a tela: só com login, só o que saiu do código baixado."""
from unittest import mock

from test_diagramas import PNG, criar
from test_nucleo import SHA, CasoNucleo

from lsgerador import nucleo as modulo_nucleo
from lsgerador.fonte import MARCA_OK, nome_da_obra


class TestDiagramasNoNucleo(CasoNucleo):
    def obra(self, arquivos):
        pasta = criar(self.pastas.obras / nome_da_obra("Bochino693/grid-blast", SHA), arquivos)
        (pasta / MARCA_OK).write_text("x", encoding="utf-8")
        return pasta

    def com_placa(self):
        self.obra({"arduino/ligacao.png": PNG, "arduino/ligacao.pdf": b"%PDF",
                   "arduino/mesa/mesa.ino": "#define PINO_SENSOR 4\n"})
        n = self.logado()
        jogo = next(j for j in n.diagramas()["jogos"] if j["slug"] == "grid-blast")
        return n, jogo

    def test_sem_login_nada_aparece(self):
        self.obra({"arduino/ligacao.png": PNG})
        n = self.nucleo()
        n.iniciar()
        self.assertEqual(n.diagramas(), {"ok": False, "erro": "Entre na sua conta.", "jogos": []})
        self.assertIsNone(n.imagem_de_diagrama("a" * 24))
        self.assertEqual(n.abrir_diagrama("a" * 24), {"ok": False, "erro": "Entre na sua conta."})
        self.assertEqual(n.texto_do_diagrama("a" * 24), {"ok": False, "erro": "Entre na sua conta."})
        self.assertEqual(n.codigo_do_diagrama("a" * 24), {"ok": False, "erro": "Entre na sua conta."})

    def test_lista_o_que_o_codigo_baixado_traz(self):
        n, jogo = self.com_placa()
        r = n.diagramas()
        self.assertEqual((r["ok"], r["sincronizando"]), (True, False))
        self.assertEqual((jogo["baixado"], jogo["tem"]), (True, True))
        self.assertEqual([d["titulo"] for d in jogo["desenhos"]], ["Ligação"])
        self.assertEqual(jogo["sketches"][0]["pinos"][0]["pino"], "D4")
        sem = next(j for j in r["jogos"] if j["slug"] == "sem-nada")
        self.assertEqual((sem["baixado"], sem["tem"]), (False, False))

    def test_jogo_ainda_nao_baixado(self):
        n = self.logado()
        jogo = next(j for j in n.diagramas()["jogos"] if j["slug"] == "grid-blast")
        self.assertEqual((jogo["baixado"], jogo["tem"]), (False, False))

    def test_a_imagem_sai_pelo_id(self):
        n, jogo = self.com_placa()
        arquivo, tipo = n.imagem_de_diagrama(jogo["desenhos"][0]["id"])
        self.assertEqual((arquivo.name, tipo), ("ligacao.png", "image/png"))
        self.assertIsNone(n.imagem_de_diagrama(jogo["sketches"][0]["id"]))   # programa de placa não é imagem
        self.assertIsNone(n.imagem_de_diagrama("0" * 24))

    def test_depois_de_sair_os_ids_nao_valem(self):
        n, jogo = self.com_placa()
        ident = jogo["desenhos"][0]["id"]
        self.assertTrue(n.sair()["ok"])
        self.assertIsNone(n.imagem_de_diagrama(ident))
        self.assertFalse(n.abrir_diagrama(ident)["ok"])

    def test_abrir_fora_documento_abre_e_programa_mostra_na_pasta(self):
        n, jogo = self.com_placa()
        pdf = jogo["desenhos"][0]["extras"][0]["id"]
        ino = jogo["sketches"][0]["id"]
        with mock.patch.object(modulo_nucleo, "eh_windows", return_value=False), \
                mock.patch.object(modulo_nucleo.subprocess, "Popen") as abrir:
            self.assertEqual(n.abrir_diagrama(pdf), {"ok": True})
            self.assertEqual(n.abrir_diagrama(ino), {"ok": True})
            self.assertEqual(n.abrir_diagrama(pdf, pasta=True), {"ok": True})
        alvos = [c.args[0][1] for c in abrir.call_args_list]
        self.assertTrue(alvos[0].endswith("ligacao.pdf"))      # documento: abre o arquivo
        self.assertTrue(alvos[1].endswith("mesa"))             # programa da placa: mostra a pasta
        self.assertTrue(alvos[2].endswith("arduino"))          # pediu a pasta: mostra a pasta

    def test_abrir_o_que_nao_existe(self):
        n, _ = self.com_placa()
        with mock.patch.object(modulo_nucleo.subprocess, "Popen") as abrir:
            for chute in ("0" * 24, "", None, "../config.json"):
                r = n.abrir_diagrama(chute)
                self.assertFalse(r["ok"], chute)
                self.assertIn("Não achei mais este arquivo", r["erro"])
        abrir.assert_not_called()

    def test_instrucoes_lidas_dentro_do_gerador(self):
        self.obra({"MONTAGEM.md": "# Montagem do controle\n\n![Montagem](montagem/MONTAGEM.png)\n",
                   "montagem/MONTAGEM.png": PNG, "montagem/pico/code.py": "import board\n"})
        n = self.logado()
        jogo = next(j for j in n.diagramas()["jogos"] if j["slug"] == "grid-blast")
        texto = jogo["outros"][0]
        self.assertEqual((texto["titulo"], texto["tipo"]), ("Montagem do controle", "Texto"))
        r = n.texto_do_diagrama(texto["id"])
        self.assertEqual((r["ok"], r["arquivo"], r["markdown"]), (True, "MONTAGEM.md", True))
        self.assertIn("# Montagem do controle", r["texto"])
        arquivo, tipo = n.imagem_de_diagrama(r["imagens"]["montagem/MONTAGEM.png"])
        self.assertEqual((arquivo.name, tipo), ("MONTAGEM.png", "image/png"))
        self.assertNotIn(str(self.tmp), repr(r))

    def test_instrucoes_so_com_login_e_so_do_que_e_texto(self):
        n, jogo = self.com_placa()
        for chute in (jogo["desenhos"][0]["id"], jogo["sketches"][0]["id"], "0" * 24, "", None, "../config.json"):
            r = n.texto_do_diagrama(chute)
            self.assertFalse(r["ok"], chute)
            self.assertIn("Não achei mais este arquivo", r["erro"])
        self.assertTrue(n.sair()["ok"])
        self.assertEqual(n.texto_do_diagrama(jogo["desenhos"][0]["id"]), {"ok": False, "erro": "Entre na sua conta."})

    def test_leitura_que_tropeca_vira_aviso_e_nao_derruba_a_tela(self):
        n, jogo = self.com_placa()
        with mock.patch.object(n._diagramas, "texto", side_effect=RuntimeError("disco ruim")):
            r = n.texto_do_diagrama("a" * 24)
        self.assertEqual((r["ok"], "Não achei mais este arquivo" in r["erro"]), (False, True))

    def test_programa_da_placa_lido_dentro_do_gerador(self):
        n, jogo = self.com_placa()
        programa = jogo["sketches"][0]
        self.assertEqual(programa["partes"], [{"id": programa["id"], "arquivo": "mesa.ino"}])
        r = n.codigo_do_diagrama(programa["id"])
        self.assertEqual(r, {"ok": True, "arquivo": "mesa.ino", "linguagem": "arduino",
                             "texto": "#define PINO_SENSOR 4\n", "linhas": 1})
        self.assertNotIn(str(self.tmp), repr(r))

    def test_codigo_so_com_login_e_so_do_que_e_programa_de_placa(self):
        n, jogo = self.com_placa()
        pdf = jogo["desenhos"][0]["extras"][0]["id"]
        for chute in (jogo["desenhos"][0]["id"], pdf, "0" * 24, "", None, "../config.json"):
            r = n.codigo_do_diagrama(chute)
            self.assertFalse(r["ok"], chute)
            self.assertIn("Não achei mais este programa", r["erro"])
        ident = jogo["sketches"][0]["id"]
        self.assertTrue(n.sair()["ok"])
        self.assertEqual(n.codigo_do_diagrama(ident), {"ok": False, "erro": "Entre na sua conta."})

    def test_programa_que_nao_da_para_ler_vira_aviso_e_nao_derruba_a_tela(self):
        n, jogo = self.com_placa()
        with mock.patch.object(n._diagramas, "codigo", side_effect=RuntimeError("disco ruim")):
            r = n.codigo_do_diagrama(jogo["sketches"][0]["id"])
        self.assertEqual((r["ok"], "Não achei mais este programa" in r["erro"]), (False, True))
        self.assertTrue(any("programa da placa" in linha for linha in n.linhas_do_log()))

    def test_sistema_que_nao_consegue_abrir(self):
        n, jogo = self.com_placa()
        with mock.patch.object(modulo_nucleo, "eh_windows", return_value=False), \
                mock.patch.object(modulo_nucleo.subprocess, "Popen", side_effect=OSError("sem programa")):
            r = n.abrir_diagrama(jogo["desenhos"][0]["id"])
        self.assertEqual(r, {"ok": False, "erro": "Não consegui abrir: sem programa"})
