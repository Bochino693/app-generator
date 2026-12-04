"""Abre a tela (só onde há Tkinter e tela: no Windows do GitHub Actions roda).

Confere que:
 - o programa abre TRAVADO na tela de login (nada do app aparece antes);
 - depois de um login de mentira, o app monta com as 4 páginas;
 - trocar jogo/versão muda o botão GERAR entre APK e EXE;
 - navegar entre as páginas não vai à rede (as Máquinas só carregam do site
   quando há login de verdade e auto_carregar ligado).
"""
import os
import tempfile
import unittest
from unittest import mock

import ajuda  # noqa: F401

try:
    import tkinter
except ImportError:  # Python sem Tkinter
    tkinter = None

EU_FALSO = {
    "usuario": "teste", "nome": "Fulano de Teste", "superusuario": True,
    "chave_configurada": True, "digital_chave": "", "github_configurado": True,
    "versao_minima_app": "1.0.0", "link_app": "", "motores": ["3.6", "4.6.1"],
}
EU_NAO_SUPER = {**EU_FALSO, "superusuario": False}
JOGOS_FALSOS = [{"slug": "grid-blast", "titulo": "GRID BLAST", "variantes": [
    {"id": "grid-blast", "nome": "GRID BLAST (TV Box)", "motor": "3.6", "plataforma": "android",
     "repo": "Bochino693/grid-blast", "ref": "main", "aparelho": "TV Box"},
    {"id": "grid-blast-windows", "nome": "GRID BLAST (Windows)", "motor": "4.6.1",
     "plataforma": "windows", "repo": "Bochino693/grid-blast", "ref": "main", "aparelho": "PC"},
]}]


@unittest.skipIf(tkinter is None, "Python sem Tkinter")
class TestTela(unittest.TestCase):
    def test_login_destrava_e_paginas(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"LSGERADOR_RAIZ": tmp}):
            from lsgerador import gui
            # nenhum diálogo deve travar no CI sem ninguém para clicar
            with mock.patch.object(gui, "messagebox", mock.MagicMock()):
                try:
                    app = gui.App()
                except tkinter.TclError as exc:  # sem tela (servidor Linux)
                    self.skipTest(f"sem tela: {exc}")
                try:
                    app.auto_carregar = False      # não ir ao site
                    app.update()
                    self.assertIn("Gerador", app.title())

                    # 1) abre TRAVADO no login
                    self.assertIsNotNone(app.tela_login)
                    self.assertIsNone(app.tela_app)

                    # 2) login de mentira monta o app
                    app._sessao_ok((EU_FALSO, JOGOS_FALSOS))
                    app.update()
                    self.assertIsNone(app.tela_login)
                    self.assertIsNotNone(app.tela_app)

                    # 3) o botão GERAR acompanha APK/EXE
                    gerar = app.tela_app._paginas["gerar"]
                    self.assertEqual(gerar.btn_gerar._texto, "GERAR APK")
                    gerar.cb_variante.current(1)
                    gerar._escolheu_variante()
                    self.assertEqual(gerar.btn_gerar._texto, "GERAR EXE")
                    gerar.seg.selecionar("existe")
                    self.assertTrue(hasattr(gerar, "ent_busca"))
                    gerar.seg.selecionar("nova")
                    self.assertTrue(hasattr(gerar, "ent_estab"))

                    # 4) todas as páginas montam, sem rede
                    for chave in ("maquinas", "preparar", "historico", "gerar"):
                        app.tela_app.ir_para(chave)
                        app.update()
                    self.assertEqual(set(app.tela_app._paginas), {"gerar", "maquinas", "preparar", "historico"})

                    # 5) dá para voltar ao login (trava de novo)
                    app.mostrar_login()
                    app.update()
                    self.assertIsNotNone(app.tela_login)
                    self.assertIsNone(app.tela_app)
                finally:
                    app.destroy()

    def test_nao_superusuario_nao_entra(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"LSGERADOR_RAIZ": tmp}):
            from lsgerador import gui
            with mock.patch.object(gui, "messagebox", mock.MagicMock()):
                try:
                    app = gui.App()
                except tkinter.TclError as exc:
                    self.skipTest(f"sem tela: {exc}")
                try:
                    app.auto_carregar = False
                    app.update()
                    # tentar entrar com conta comum (não superusuário) é barrado
                    app._sessao_ok((EU_NAO_SUPER, JOGOS_FALSOS))
                    app.update()
                    self.assertIsNone(app.tela_app)          # NÃO montou o app
                    self.assertIsNotNone(app.tela_login)     # ficou no login
                    self.assertFalse(app.conf["token"])      # e não guardou login
                finally:
                    app.destroy()

    def test_abre_offline_com_cache_de_superusuario(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"LSGERADOR_RAIZ": tmp}):
            from lsgerador import gui
            with mock.patch.object(gui, "messagebox", mock.MagicMock()):
                try:
                    app = gui.App()
                except tkinter.TclError as exc:
                    self.skipTest(f"sem tela: {exc}")
                try:
                    app.auto_carregar = False
                    app.conf["token"] = "tok-salvo"
                    app.conf["cache_eu"] = EU_FALSO
                    app.conf["cache_jogos"] = JOGOS_FALSOS
                    app._abrir_offline()
                    app.update()
                    self.assertIsNotNone(app.tela_app)       # abriu com os dados salvos
                    self.assertTrue(app.modo_offline)
                    self.assertFalse(app.online)
                    self.assertTrue(app.conf["token"])       # NÃO deslogou
                finally:
                    app.destroy()


if __name__ == "__main__":
    unittest.main()
