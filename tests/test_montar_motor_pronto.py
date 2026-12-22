"""Montar com o MOTOR PRONTO: nada de compilar o Godot no PC -- baixa (uma vez) e troca a chave."""
import json
import unittest
from unittest import mock

import test_montar as base
from ajuda import (CHAVE, chave_pool, digital_da_chave, indice_pool, instalar_template_falso,
                   publicar_motor_pronto)
from lsgerador import motores
from lsgerador.chaves import chave_do_serial
from lsgerador.util import ErroGerador
from lsgerador.verificar import motor_blindado, motor_tem_a_chave

LUGAR = motores.CHAVE_DE_LUGAR
SERIAIS = {"ABCD-EFGH-JKLM-NPQR": 3, "WXYZ-2345-6789-BCDF": 2, "QQQQ-RRRR-SSSS-TTTT": 5}   # serial -> vaga no pool de 8
DEMORA = ("Compilando", "primeira vez", "pode demorar", "30 min")


class MotoresEspiao:
    """O módulo motores de verdade, anotando o que foi pedido (e podendo falhar de propósito)."""

    def __init__(self, ordem, falha_ao_baixar=None):
        self.ordem = ordem
        self.falha_ao_baixar = falha_ao_baixar

    def publicado(self, motor, plataforma):
        return motores.publicado(motor, plataforma)

    def garantir(self, fer, motor, plataforma, site=None):
        self.ordem.append("motor pronto")
        if self.falha_ao_baixar:
            raise self.falha_ao_baixar
        return motores.garantir(fer, motor, plataforma, site=site,
                                baixar_fn=mock.Mock(side_effect=AssertionError("não era para baixar")))

    def instalar(self, fer, motor, plataforma, chave, pronto):
        self.ordem.append("troca da chave")
        return motores.instalar(fer, motor, plataforma, chave, pronto)


class TestMontarComMotorPronto(base.CasoMontar):
    def preparar_pronto(self, variante="3.6-android", blindado=True, publicado=True, falha_ao_baixar=None, **kw):
        """Como CasoMontar.preparar, num PC que já tem o motor pronto baixado (e nenhum motor compilado)."""
        self.ordem = []
        espiao = MotoresEspiao(self.ordem, falha_ao_baixar)
        kw.setdefault("sem_template", True)
        self.preparar(variante, motores=espiao, **kw)
        v = self.v
        if publicado:
            publicar_motor_pronto(self, self.fer, v["motor"], v["plataforma"], blindado=blindado)
        else:
            remendo = mock.patch.dict(motores.PRONTOS, {}, clear=True)
            remendo.start()
            self.addCleanup(remendo.stop)
        criar = self.site.criar_licenca
        self.site.criar_licenca = lambda *a, **k: (self.ordem.append("serial"), criar(*a, **k))[1]
        return v["motor"], v["plataforma"]

    def conferir_sem_demora(self):
        self.assertEqual(self.compilados, [])
        for etapa in self.etapas:
            for palavra in DEMORA:
                self.assertNotIn(palavra, etapa)

    # ------------------------------------------------------------ o caminho de todo dia
    def test_primeira_vez_no_pc_nao_compila_nos_quatro_tipos(self):
        for variante in base.VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                motor, plataforma = self.preparar_pronto(variante)
                res = self.montador.montar(self.pedido())
                self.assertTrue(res.arquivo.exists())
                self.assertTrue(res.criptografado)
                self.conferir_sem_demora()
                # a máquina saiu com a chave da vaga DELA no pool inteiro
                self.assertEqual(self.site.registrados[0]["digital_chave"], self.digital_esperado)
                tpl = self.fer.template_por_digital(motor, plataforma, self.digital_esperado)
                self.assertIs(motor_tem_a_chave(tpl, self.chave_esperada), True)
                self.assertIs(motor_tem_a_chave(tpl, LUGAR), False)
                self.assertIs(motor_blindado(tpl), True)
                self.assertIs(motor_tem_a_chave(res.arquivo, self.chave_esperada), True)
                self.assertIs(motor_tem_a_chave(res.arquivo, LUGAR), False)
                self.conferir_projeto_limpo()
                self.doCleanups()

    def test_o_motor_vem_antes_do_serial(self):
        self.preparar_pronto()
        self.montador.montar(self.pedido())
        self.assertEqual(self.ordem[0], "motor pronto")
        self.assertLess(self.ordem.index("motor pronto"), self.ordem.index("serial"))
        self.assertEqual(self.ordem.count("motor pronto"), 1)            # pergunta uma vez por montagem
        # antes do serial já tinha uma chave instalada: o que pode falhar, falha sem gastar máquina
        self.assertLess(self.ordem.index("troca da chave"), self.ordem.index("serial"))

    def test_cada_maquina_usa_a_vaga_dela_no_pool(self):
        digitais = []
        for serial, vaga in SERIAIS.items():
            self.setUp()
            motor, plataforma = self.preparar_pronto()
            self.site.serial = serial
            self.assertEqual(indice_pool(serial, self.tamanho_pool), vaga)
            self.montador.montar(self.pedido())
            esperada = chave_pool(CHAVE, vaga)
            self.assertEqual(self.site.registrados[0]["digital_chave"], digital_da_chave(esperada))
            # neste PC ficaram só a primeira chave e a desta máquina
            self.assertEqual(sorted(self.fer.digitais_compiladas(motor, plataforma)),
                             sorted({digital_da_chave(chave_pool(CHAVE, 0)), digital_da_chave(esperada)}))
            self.conferir_sem_demora()
            digitais.append(digital_da_chave(esperada))
            self.doCleanups()
        self.assertEqual(len(set(digitais)), 3)                         # três máquinas, três chaves

    def test_a_segunda_maquina_da_mesma_vaga_nao_refaz_nada(self):
        self.preparar_pronto()
        self.montador.montar(self.pedido())
        self.assertEqual(self.ordem.count("troca da chave"), 2)          # a primeira chave e a da máquina
        self.ordem.clear()
        self.montador.montar(self.pedido(nova=False, busca="7"))
        self.assertNotIn("troca da chave", self.ordem)
        self.conferir_sem_demora()

    def test_chave_unica_sai_sem_compilar(self):
        motor, plataforma = self.preparar_pronto(modo_chave="unica")
        res = self.montador.montar(self.pedido())
        self.conferir_sem_demora()
        unica = chave_do_serial(CHAVE, self.serial)
        self.assertEqual(self.fer.digitais_compiladas(motor, plataforma), [digital_da_chave(unica)])
        self.assertIs(motor_tem_a_chave(res.arquivo, unica), True)
        self.assertEqual(self.ordem, ["motor pronto", "serial", "troca da chave"])
        self.assertIn("Preparando o motor com a chave só desta máquina", self.etapas)

    def test_sem_trava_usa_a_primeira_chave_sem_compilar(self):
        motor, plataforma = self.preparar_pronto()
        res = self.montador.montar(self.pedido(sem_trava=True))
        self.assertTrue(res.sem_trava)
        self.conferir_sem_demora()
        primeira = chave_pool(CHAVE, 0)
        self.assertEqual(self.fer.digitais_compiladas(motor, plataforma), [digital_da_chave(primeira)])
        self.assertIs(motor_tem_a_chave(res.arquivo, primeira), True)
        self.assertNotIn("serial", self.ordem)

    # ------------------------------------------------------------ o que o PC já tinha
    def test_pool_que_o_pc_ja_tinha_compilado_continua_valendo(self):
        motor, plataforma = self.preparar_pronto(sem_template=False)     # as 8 chaves já estão no PC
        tpl = self.fer.template_por_digital(motor, plataforma, self.digital_esperado)
        antes = tpl.read_bytes()
        self.montador.montar(self.pedido())
        self.assertNotIn("troca da chave", self.ordem)
        self.assertEqual(tpl.read_bytes(), antes)
        self.conferir_sem_demora()

    def test_motor_de_antes_da_blindagem_e_refeito_do_motor_pronto(self):
        motor, plataforma = self.preparar_pronto()
        for _, chave, digital in [(0, chave_pool(CHAVE, 0), digital_da_chave(chave_pool(CHAVE, 0))),
                                  (3, self.chave_esperada, self.digital_esperado)]:
            instalar_template_falso(self.fer, motor, plataforma, digital, chave, blindado=False)
        tpl = self.fer.template_por_digital(motor, plataforma, self.digital_esperado)
        self.assertIs(motor_blindado(tpl), False)
        res = self.montador.montar(self.pedido())
        self.assertIs(motor_blindado(tpl), True)
        self.assertIs(motor_blindado(res.arquivo), True)
        self.assertIn("Atualizando a proteção do motor guardado neste PC", self.etapas)
        self.conferir_sem_demora()

    def test_motor_guardado_com_outra_chave_e_refeito_do_motor_pronto(self):
        motor, plataforma = self.preparar_pronto()
        instalar_template_falso(self.fer, motor, plataforma, digital_da_chave(chave_pool(CHAVE, 0)), chave_pool(CHAVE, 0))
        instalar_template_falso(self.fer, motor, plataforma, self.digital_esperado, chave_pool(CHAVE, 6))  # trocado
        res = self.montador.montar(self.pedido())
        self.assertIs(motor_tem_a_chave(res.arquivo, self.chave_esperada), True)
        self.conferir_sem_demora()

    # ------------------------------------------------------------ quando o motor pronto não serve
    def test_motor_pronto_que_nao_serve_cai_na_compilacao_antes_do_serial(self):
        motor, plataforma = self.preparar_pronto(blindado=False)
        ordem = self.ordem
        compilar = self.montador._compilar_fn
        self.montador._compilar_fn = lambda *a: (ordem.append("compilou"), compilar(*a))[1]
        res = self.montador.montar(self.pedido())
        self.assertTrue(res.arquivo.exists())
        self.assertEqual(self.compilados, [(motor, plataforma, chave_pool(CHAVE, 0))])
        self.assertLess(ordem.index("compilou"), ordem.index("serial"))
        self.assertTrue(any("O motor pronto não serviu" in linha for linha in self.logs))
        self.assertEqual(ordem.count("troca da chave"), 1)               # tentou uma vez; depois, só o compilado
        self.assertIs(motor_blindado(res.arquivo), True)
        self.assertTrue(any("primeira vez" in etapa for etapa in self.etapas))

    def test_sem_motor_publicado_compila_como_antes(self):
        motor, plataforma = self.preparar_pronto(publicado=False)
        self.montador.montar(self.pedido())
        self.assertEqual(self.compilados, [(motor, plataforma, chave_pool(CHAVE, 0))])
        self.assertNotIn("troca da chave", self.ordem)
        self.assertEqual(self.site.registrados[0]["digital_chave"], digital_da_chave(chave_pool(CHAVE, 0)))

    def test_sem_internet_para_o_motor_nao_cria_maquina_nem_compila(self):
        for modo in ("pool", "unica"):
            with self.subTest(modo=modo):
                self.setUp()
                self.preparar_pronto(modo_chave=modo,
                                     falha_ao_baixar=ErroGerador("Não consegui baixar o motor do Godot."))
                with self.assertRaisesRegex(ErroGerador, "Não consegui baixar o motor"):
                    self.montador.montar(self.pedido())
                self.assertEqual(self.site.criadas, [])
                self.assertEqual(self.compilados, [])
                self.assertEqual(self.ordem, ["motor pronto"])
                self.doCleanups()

    # ------------------------------------------------------------ "Criptografar o jogo" desligado
    def test_sem_criptografia_sai_do_motor_pronto_nos_quatro_tipos(self):
        """Pedia o template oficial, que só existe em PC com o editor do Godot e os modelos instalados à mão."""
        for variante in base.VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                motor, plataforma = self.preparar_pronto(variante)
                self.site.chave = mock.Mock(side_effect=AssertionError("sem criptografia não há chave a pedir"))
                with mock.patch.object(self.fer, "template_oficial", return_value=None):
                    res = self.montador.montar(self.pedido(criptografar=False))
                self.assertTrue(res.arquivo.exists())
                self.assertFalse(res.criptografado)
                self.assertEqual(self.ordem, ["motor pronto", "serial"])     # nem troca de chave, nem compilação
                self.conferir_sem_demora()
                self.assertIs(motor_blindado(res.arquivo), True)            # a trava continua sem atalho
                self.assertEqual(self.fer.digitais_compiladas(motor, plataforma), [])
                self.assertFalse(self.site.registrados[0]["criptografado"])
                self.assertEqual(self.site.registrados[0]["digital_chave"], "")
                self.assertFalse(any("ligando a criptografia" in etapa for etapa in self.etapas))
                self.conferir_projeto_limpo()
                self.doCleanups()

    def test_sem_criptografia_e_sem_motor_pronto_vale_o_oficial(self):
        self.preparar_pronto(variante="3.6-windows", publicado=False)
        oficial = self.fer.p.raiz / "oficial.exe"
        with mock.patch.object(self.fer, "template_oficial", return_value=oficial):
            self.assertEqual(self.montador._motor_sem_cripto("3.6", "windows"), (oficial, False))
        with mock.patch.object(self.fer, "template_oficial", return_value=None):
            with self.assertRaisesRegex(ErroGerador, "Ligue “Criptografar o jogo”"):
                self.montador.montar(self.pedido(criptografar=False))
        self.assertNotIn("serial", self.ordem)                               # nenhuma máquina criada à toa


class TestMontadorSemMotores(base.CasoMontar):
    def test_sem_o_modulo_o_montador_compila(self):
        self.preparar("3.6-android", sem_template=True)
        self.assertIsNone(self.montador._motor_pronto("3.6", "android"))
        self.montador.montar(self.pedido())
        self.assertEqual(len(self.compilados), 1)

    def test_o_historico_nao_guarda_chave(self):
        self.preparar("3.6-android")
        self.montador.montar(self.pedido())
        texto = json.dumps(self.site.registrados)
        self.assertNotIn(LUGAR, texto)
        self.assertNotIn(self.chave_esperada, texto)


if __name__ == "__main__":
    unittest.main()
