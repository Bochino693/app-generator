"""O núcleo com o MOTOR PRONTO: o retrato que a tela lê, o GERAR e o "Completar as chaves" sem compilar."""
import json
import sys
import unittest
from unittest import mock

import test_nucleo as base
from ajuda import CHAVE, GODOT_FALSO, digital_da_chave, instalar_template_falso, pool_de, publicar_motor_pronto
from lsgerador import motores
from lsgerador import nucleo as modulo_nucleo
from lsgerador.ferramentas import Ferramentas
from lsgerador.nucleo import Nucleo
from lsgerador.verificar import motor_blindado, motor_tem_a_chave

PEDIDO = {"jogo": "grid-blast", "variante": "grid-blast", "nova": True, "estabelecimento": "Bar do Zé",
          "apelido": "Pista 1"}


class TestQuemUsaOMotorPronto(base.CasoNucleo):
    def _criar(self, **kw):
        n = Nucleo(self.pastas, self.conf, auto_sincronizar=False, vigiar_conexao=False,
                   fabrica_site=lambda base_="", token="": base.SiteDeTeste(self.mundo, base_, token), **kw)
        self.addCleanup(n.encerrar)
        return n

    def test_o_programa_de_verdade_usa_e_os_de_mentira_nao(self):
        self.assertIs(self._criar()._motores, motores)
        self.assertIsNone(self._criar(godot_cmd=[sys.executable, str(GODOT_FALSO)])._motores)
        self.assertIsNone(self._criar(compilar_fn=self._compilar_falso)._motores)
        self.assertIsNone(self._criar(motores=None)._motores)
        self.assertIsNone(self.nucleo()._motores)                       # o núcleo dos testes: nada de download

    def test_o_retrato_diz_onde_ha_motor_pronto(self):
        n = self.logado(motores=motores)
        publicar_motor_pronto(self, n.ferramentas(quieto=True), "3.6", "android", guardar=False)
        e = n.estado()
        self.assertIs(e["jogos"][0]["variantes"][0]["motor_pronto"], True)
        prontos = {(p["motor"], p["plataforma"]): p["motor_pronto"] for p in e["pc"]["pool"]}
        self.assertEqual(prontos, {("3.6", "android"): True, ("3.6", "windows"): False,
                                   ("4.6.1", "android"): False, ("4.6.1", "windows"): False})
        json.dumps(e)

    def test_sem_o_modulo_o_retrato_diz_que_nao_ha(self):
        n = self.logado()
        publicar_motor_pronto(self, n.ferramentas(quieto=True), "3.6", "android", guardar=False)
        e = n.estado()
        self.assertIs(e["jogos"][0]["variantes"][0]["motor_pronto"], False)
        self.assertEqual({p["motor_pronto"] for p in e["pc"]["pool"]}, {False})


class TestGerarComMotorPronto(base.CasoNucleo):
    def test_gera_de_ponta_a_ponta_sem_compilar(self):
        n = self.logado(motores=motores)
        publicar_motor_pronto(self, n.ferramentas(quieto=True), "3.6", "android")
        fila = n.assinar()
        self.assertEqual(n.gerar(PEDIDO), {"ok": True})
        fim, eventos = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertEqual(self.compilados, [])
        etapas = [d["etapa"] for t, d in eventos if t == "progresso"]
        for etapa in etapas:
            self.assertNotIn("primeira vez", etapa)
            self.assertNotIn("Compilando", etapa)
        self.assertIn("Preparando a criptografia do Godot 3.6 para Android", etapas)
        passos = list(dict.fromkeys(d["passo"] for t, d in eventos if t == "progresso" and d.get("passo")))
        self.assertEqual(passos, ["pc", "cripto", "codigo", "serial", "montar", "conferir"])
        r = n.resultado
        self.assertTrue(r["criptografado"])
        esperada = pool_de(CHAVE, 8)[3]                                  # a vaga deste serial no pool inteiro
        self.assertIs(motor_tem_a_chave(r["arquivo"], esperada[1]), True)
        self.assertEqual(n.estado()["jogos"][0]["variantes"][0]["pool"], 2)   # a primeira chave e a da máquina

    def test_chave_unica_tambem_nao_compila(self):
        n = self.logado(motores=motores)
        publicar_motor_pronto(self, n.ferramentas(quieto=True), "3.6", "android")
        fila = n.assinar()
        self.assertEqual(n.gerar({**PEDIDO, "modo_chave": "unica"}), {"ok": True})
        fim, _ = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertEqual(self.compilados, [])


class TestCompletarAsChaves(base.CasoNucleo):
    def setUp(self):
        super().setUp()
        for alvo, troca in ((modulo_nucleo, {"eh_windows": mock.Mock(return_value=True)}),):
            for nome, valor in troca.items():
                remendo = mock.patch.object(alvo, nome, valor)
                remendo.start()
                self.addCleanup(remendo.stop)
        remendo = mock.patch.object(Ferramentas, "preparar_para")     # as ferramentas "já estão no PC"
        self.preparou = remendo.start()
        self.addCleanup(remendo.stop)
        self.compilou = []
        remendo = mock.patch("lsgerador.compilar.compilar_template", side_effect=self._compilar_de_mentira)
        remendo.start()
        self.addCleanup(remendo.stop)

    def _compilar_de_mentira(self, fer, motor, plataforma, chave):
        self.compilou.append((motor, plataforma, chave))
        return instalar_template_falso(fer, motor, plataforma, digital_da_chave(chave), chave)

    def test_com_motor_pronto_as_oito_chaves_saem_sem_compilar(self):
        n = self.logado(motores=motores)
        fer = n.ferramentas(quieto=True)
        publicar_motor_pronto(self, fer, "3.6", "android")
        fila = n.assinar()
        self.assertEqual(n.compilar([["3.6", "android"]]), {"ok": True})
        self.assertEqual(n.estado()["tarefa"]["titulo"], "Preparando as chaves de criptografia")
        fim, eventos = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertEqual(self.compilou, [])
        self.assertEqual(len(fer.digitais_compiladas("3.6", "android")), 8)
        for _, chave, digital in pool_de(CHAVE, 8):
            tpl = fer.template_por_digital("3.6", "android", digital)
            self.assertIs(motor_tem_a_chave(tpl, chave), True)
            self.assertIs(motor_blindado(tpl), True)
        e = n.estado()
        self.assertEqual([p["compiladas"] for p in e["pc"]["pool"] if (p["motor"], p["plataforma"]) == ("3.6", "android")],
                         [8])
        # a barra anda de chave em chave (o núcleo junta os avisos que chegam colados)
        avancos = [(d["etapa"], d["total"]) for t, d in eventos if t == "progresso"]
        self.assertIn(("Preparando as chaves do Godot 3.6 (APK)", 8), avancos)

    def test_motor_pronto_que_nao_serve_cai_na_compilacao_e_tenta_uma_vez_so(self):
        n = self.logado(motores=motores)
        fer = n.ferramentas(quieto=True)
        publicar_motor_pronto(self, fer, "3.6", "windows", blindado=False)
        fila = n.assinar()
        with mock.patch.object(motores, "instalar", wraps=motores.instalar) as instalar:
            self.assertEqual(n.compilar([["3.6", "windows"]]), {"ok": True})
            fim, _ = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertEqual(instalar.call_count, 1)
        self.assertEqual([c[:2] for c in self.compilou], [("3.6", "windows")] * 8)
        self.assertEqual(len(fer.digitais_compiladas("3.6", "windows")), 8)

    def test_sem_motor_publicado_compila_como_antes(self):
        n = self.logado(motores=motores)
        with mock.patch.dict(motores.PRONTOS, {}, clear=True):
            fila = n.assinar()
            self.assertEqual(n.compilar([["4.6.1", "windows"]]), {"ok": True})
            fim, _ = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertEqual(len(self.compilou), 8)


class TestFimNoRetrato(base.CasoNucleo):
    """A tela lê o fim da tarefa no retrato quando perdeu o aviso ao vivo."""

    def test_o_fim_de_cada_tarefa_fica_no_retrato_e_e_numerado(self):
        n = self.logado()
        self.assertIsNone(n.estado()["fim"])
        fila = n.assinar()
        self.assertEqual(n.gerar(PEDIDO), {"ok": True})
        fim, _ = self.esperar_fim(fila)
        e = n.estado()
        self.assertEqual((e["fim"]["n"], e["fim"]["tipo"], e["fim"]["ok"]), (1, "gerar", True))
        self.assertEqual(fim["n"], 1)                                    # o mesmo número vai no aviso ao vivo
        self.assertIsNone(e["tarefa"])
        json.dumps(e)

        self.mundo["erro_fonte"] = {"grid-blast": "O GitHub não respondeu."}
        self.assertEqual(n.gerar({**PEDIDO, "nova": False, "busca": "7"}), {"ok": True})
        fim, _ = self.esperar_fim(fila)
        e = n.estado()
        self.assertEqual((e["fim"]["n"], e["fim"]["ok"]), (2, False))
        self.assertIn("GitHub", e["fim"]["erro"])
        json.dumps(e)


if __name__ == "__main__":
    unittest.main()
