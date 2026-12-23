"""O ponto de entrada (app.py): as opções e a parte dele na troca de versão."""
import json
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

from ajuda import CasoComPasta

from lsgerador import VERSAO, app, atualizar


class TestOpcoes(unittest.TestCase):
    def test_uso_normal_nao_tem_opcao(self):
        o = app._opcoes([])
        self.assertEqual((o.demo, o.janela, o.porta, o.autoteste, o.atualizado_de, o.esperar_pid, o.sinal_de_vida),
                         (False, "", 0, "", "", 0, ""))

    def test_as_opcoes_da_troca_de_versao(self):
        o = app._opcoes(["--atualizado-de=2.0.1", "--esperar-pid=4321", "--sinal-de-vida=C:\\x\\abriu.sinal",
                         "--janela=edge"])
        self.assertEqual((o.atualizado_de, o.esperar_pid, o.sinal_de_vida, o.janela),
                         ("2.0.1", 4321, "C:\\x\\abriu.sinal", "edge"))

    def test_opcao_desconhecida_nao_impede_de_abrir(self):
        o = app._opcoes(["--de-uma-versao-futura=1", "--demo"])
        self.assertTrue(o.demo)

    def test_o_que_a_versao_antiga_manda_a_nova_entende(self):
        argv = atualizar.argumentos_de_reinicio(["--janela=webview"], VERSAO, 77, "/tmp/abriu.sinal")
        o = app._opcoes(argv)
        self.assertEqual((o.atualizado_de, o.esperar_pid, o.sinal_de_vida, o.janela),
                         (VERSAO, 77, "/tmp/abriu.sinal", "webview"))


class TestAbrirSemPerguntar(CasoComPasta):
    """O "Deseja executar este arquivo?" do Windows não volta a cada abertura."""

    def test_tira_so_a_marca_deste_programa(self):
        exe, outro = self.tmp / "GeradorLazerSport.exe", self.tmp / "outro.exe"
        for arquivo in (exe, outro):
            arquivo.write_bytes(b"MZ")
            Path(f"{arquivo}:Zone.Identifier").write_text("[ZoneTransfer]\r\nZoneId=3\r\n", encoding="utf-8")
        with mock.patch.object(atualizar, "exe_atual", return_value=exe):
            app._abrir_sem_perguntar()
            self.assertFalse(os.path.exists(f"{exe}:Zone.Identifier"))
            app._abrir_sem_perguntar()      # já sem a marca: não reclama
        self.assertEqual(exe.read_bytes(), b"MZ")
        self.assertTrue(os.path.exists(f"{outro}:Zone.Identifier"))

    def test_arquivo_onde_nao_da_para_mexer_abre_do_mesmo_jeito(self):
        with mock.patch.object(atualizar, "exe_atual", return_value=self.tmp / "Gerador.exe"), \
                mock.patch.object(app.os, "remove", side_effect=PermissionError("só leitura")) as remover:
            app._abrir_sem_perguntar()
        remover.assert_called_once()

    def test_rodando_do_codigo_fonte_nao_mexe_em_nada(self):
        with mock.patch.object(app.os, "remove") as remover:
            app._abrir_sem_perguntar()
        remover.assert_not_called()

    def test_e_feito_ao_abrir(self):
        with mock.patch.object(app, "_abrir_sem_perguntar") as tirar, mock.patch.object(app, "_rodar", return_value=0):
            self.assertEqual(app.main(["--demo"]), 0)
        tirar.assert_called_once_with()


class TestChegadaDaVersaoNova(CasoComPasta):
    def test_da_o_sinal_de_vida_e_espera_o_antigo_fechar(self):
        sinal = self.tmp / "abriu.sinal"
        antigo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.4)"])
        threading.Thread(target=antigo.wait, daemon=True).start()
        o = app._opcoes([f"--sinal-de-vida={sinal}", f"--esperar-pid={antigo.pid}"])
        self.assertTrue(app._chegada_da_versao_nova(o))
        self.assertEqual(sinal.read_text(encoding="utf-8"), VERSAO)
        self.assertIsNotNone(antigo.poll())  # só seguiu depois de o antigo terminar

    def test_programa_que_nao_carrega_nao_da_sinal(self):
        sinal = self.tmp / "abriu.sinal"
        o = app._opcoes([f"--sinal-de-vida={sinal}"])
        with mock.patch.dict(sys.modules, {"lsgerador.janela": None}):  # importar falha
            self.assertFalse(app._chegada_da_versao_nova(o))
        self.assertFalse(sinal.exists())

    def test_main_sai_calado_se_a_versao_nova_nao_carregou(self):
        with mock.patch.object(app, "_chegada_da_versao_nova", return_value=False), \
                mock.patch.object(app, "_rodar") as rodar, mock.patch.object(app, "_caixa_de_erro") as caixa:
            self.assertEqual(app.main([f"--sinal-de-vida={self.tmp / 'x.sinal'}"]), 1)
        rodar.assert_not_called()
        caixa.assert_not_called()  # quem avisa é a versão antiga, que continua aberta


class TestTrocaAoAbrir(CasoComPasta):
    def test_passa_as_opcoes_com_que_o_programa_foi_aberto(self):
        with mock.patch.object(atualizar, "aplicar_ao_abrir", return_value=True) as aplicar:
            self.assertTrue(app._trocar_ao_abrir(self.pastas, ["--janela=edge"]))
        aplicar.assert_called_once_with(self.pastas, ["--janela=edge"])

    def test_erro_na_troca_nunca_impede_o_programa_de_abrir(self):
        with mock.patch.object(atualizar, "aplicar_ao_abrir", side_effect=RuntimeError("disco cheio")):
            self.assertFalse(app._trocar_ao_abrir(self.pastas, []))

    def test_rodando_do_codigo_fonte_nao_troca(self):
        self.assertFalse(app._trocar_ao_abrir(self.pastas, []))

    def test_limpeza_com_problema_nao_derruba(self):
        with mock.patch.object(atualizar, "limpar", side_effect=OSError("pasta sumiu")):
            app._limpar_restos_da_troca(self.pastas)  # não levanta

    def test_fechar_para_a_versao_nova_fecha_a_janela_e_garante_a_saida(self):
        servidor = mock.Mock()
        relogios = []

        class Relogio:
            def __init__(self, espera, func, args=()):
                self.espera, self.func, self.args, self.daemon = espera, func, args, False
                relogios.append(self)

            def start(self):
                pass

        with mock.patch.object(app.threading, "Timer", Relogio):
            app._fechar_para_a_versao_nova(servidor)
        self.assertEqual(relogios[0].func, servidor.ao_pedir_fechar)
        self.assertEqual((relogios[1].func, relogios[1].args, relogios[1].daemon), (os._exit, [0], True))
        self.assertLess(relogios[0].espera, relogios[1].espera)


class TestAutoteste(CasoComPasta):
    def test_o_resultado_diz_a_versao_e_de_qual_veio(self):
        nucleo = mock.Mock(janela="webview", atualizado_de="2.0.1")
        servidor = mock.Mock(ao_pedir_fechar=None)
        arquivo = self.tmp / "resultado.json"
        with mock.patch.object(app.threading, "Thread"), mock.patch.object(app.threading, "Timer"):
            teste = app._Autoteste(arquivo, 0, nucleo, servidor)
            teste._pronta({"fase": "login"})
        dados = json.loads(Path(arquivo).read_text(encoding="utf-8"))
        self.assertEqual((dados["ok"], dados["versao"], dados["atualizado_de"], dados["tela"]),
                         (True, VERSAO, "2.0.1", {"fase": "login"}))


if __name__ == "__main__":
    unittest.main()
