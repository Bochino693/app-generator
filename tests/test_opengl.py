"""PC sem OpenGL: o Gerador percebe, põe o OpenGL por software no Godot dele e monta."""
import hashlib
import json
import unittest
import zipfile
from unittest import mock

from ajuda import CasoComPasta
from test_montar import CasoMontar
from lsgerador import opengl
from lsgerador.ferramentas import Ferramentas
from lsgerador.util import ErroGerador

CONTEUDO = {"opengl32.dll": b"MZ opengl", "libgallium_wgl.dll": b"MZ gallium" * 50}


def ficha_de_teste():
    return {"versao": "1", "arquivo": "opengl-por-software-1.zip", "tamanho": 4000,
            "dentro": {n: hashlib.sha256(d).hexdigest() for n, d in CONTEUDO.items()}}


def pacote(destino, conteudo=None):
    with zipfile.ZipFile(destino, "w") as z:
        for nome, dados in (conteudo or CONTEUDO).items():
            z.writestr(nome, dados)
    return destino


class TestPacote(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.fer = Ferramentas(self.pastas, self.conf, log=self.log)
        self.godot = self.fer.pasta_godot("3.6")
        self.godot.mkdir(parents=True)
        self.baixados = []
        self.enterContext(mock.patch.object(opengl, "ficha", ficha_de_teste))

    def _baixar(self, url, destino, **_kw):
        self.baixados.append(url)
        return pacote(destino)

    def test_a_ficha_do_programa_esta_completa(self):
        ficha = json.loads((opengl.pasta_modelos() / "opengl.json").read_text(encoding="utf-8"))
        self.assertEqual(set(ficha["dentro"]), {"opengl32.dll", "libgallium_wgl.dll"})
        self.assertTrue(all(len(s) == 64 for s in ficha["dentro"].values()))
        self.assertRegex(ficha["arquivo"], r"^opengl-por-software-[\d.]+\.zip$")

    def test_baixa_uma_vez_e_poe_na_pasta_do_godot(self):
        self.assertFalse(opengl.ligado(self.godot))
        self.assertEqual(opengl.ambiente(self.godot, {"A": "1"}), {"A": "1"})
        opengl.ligar(self.fer, self.godot, baixar_fn=self._baixar)
        self.assertTrue(opengl.ligado(self.godot))
        self.assertEqual({p.name: p.read_bytes() for p in self.godot.iterdir()}, CONTEUDO)
        self.assertEqual(opengl.ambiente(self.godot, {"A": "1"}), {"A": "1", "GALLIUM_DRIVER": "llvmpipe"})
        (self.godot / "opengl32.dll").unlink()
        opengl.ligar(self.fer, self.godot, baixar_fn=self._baixar)
        self.assertEqual(len(self.baixados), 1)
        self.assertTrue(self.baixados[0].endswith("/releases/download/motores/opengl-por-software-1.zip"))

    def test_o_que_nao_confere_nao_e_usado_nem_guardado(self):
        def trocado(_url, destino, **_kw):
            return pacote(destino, {**CONTEUDO, "libgallium_wgl.dll": b"MZ outra coisa"})
        with self.assertRaisesRegex(ErroGerador, "Não vou usá-lo"):
            opengl.ligar(self.fer, self.godot, baixar_fn=trocado)
        self.assertFalse(opengl.ligado(self.godot))
        self.assertEqual(list((self.fer.base / "motores").iterdir()), [])

    def test_sem_internet_diz_o_que_fazer(self):
        def cai(*_a, **_kw):
            raise ErroGerador("Sem internet.")
        with self.assertRaisesRegex(ErroGerador, "precisa de OpenGL.*Sem internet.*driver de vídeo"):
            opengl.ligar(self.fer, self.godot, baixar_fn=cai)
        self.assertEqual(list((self.fer.base / "motores").iterdir()), [])

    def test_o_que_e_ser_derrubado_pelo_windows(self):
        for codigo in (0xC0000005, 0xC000041D, 0xC0000005 - (1 << 32)):
            self.assertTrue(opengl.quebrou(codigo), codigo)
        for codigo in (0, 1, 255, 3):
            self.assertFalse(opengl.quebrou(codigo), codigo)

    def test_so_no_windows_e_no_godot_3(self):
        with mock.patch.object(opengl.os, "name", "nt"):
            self.assertTrue(opengl.serve("3.6"))
            self.assertFalse(opengl.serve("4.6.1"))
        with mock.patch.object(opengl.os, "name", "posix"):
            self.assertFalse(opengl.serve("3.6"))


class TestMontagemSemOpenGL(CasoMontar):
    def _ligar(self, fer, pasta_godot, _site):
        self.ligou += 1
        pasta_godot.mkdir(parents=True, exist_ok=True)
        for nome, dados in CONTEUDO.items():
            (pasta_godot / nome).write_bytes(dados)

    def _montar(self, ligar):
        self.ligou = 0
        with mock.patch.object(opengl, "serve", lambda motor: motor.startswith("3.")), \
                mock.patch.object(opengl, "ligar", ligar):
            return self.montador.montar(self.pedido())

    def test_monta_de_novo_com_o_opengl_por_software(self):
        self.preparar("3.6-windows", modo="sem_video")
        self._montar(self._ligar)
        self.assertEqual(self.ligou, 1)
        self.assertEqual(len([x for x in self.vistos() if x["tipo"] == "exportar"]), 2)
        self.assertEqual(len(self.site.registrados), 1)
        self.conferir_projeto_limpo()

    def test_godot_que_cai_ao_abrir_tambem_tenta_por_software(self):
        self.preparar("3.6-windows")
        de_verdade, vezes = self.montador._exportar, []

        def cai_na_primeira(*a, **kw):
            vezes.append(1)
            return 0xC0000005 if len(vezes) == 1 else de_verdade(*a, **kw)
        with mock.patch.object(self.montador, "_exportar", cai_na_primeira):
            self._montar(self._ligar)
        self.assertEqual((self.ligou, len(vezes)), (1, 2))
        self.assertEqual(len(self.site.registrados), 1)
        self.conferir_projeto_limpo()

    def test_erro_comum_do_godot_nao_troca_o_video(self):
        self.preparar("3.6-windows", modo="falha")
        with self.assertRaises(ErroGerador):
            self._montar(self._ligar)
        self.assertEqual(self.ligou, 0)

    def test_da_segunda_vez_ja_sai_direto(self):
        self.preparar("3.6-android", modo="sem_video")
        self.ligou = 0
        self._ligar(None, self.fer.pasta_godot("3.6"), None)
        self._montar(self._ligar)
        self.assertEqual(self.ligou, 0)
        self.assertEqual(len([x for x in self.vistos() if x["tipo"] == "exportar"]), 1)

    def test_se_nem_assim_der_diz_o_motivo_e_nao_repete(self):
        self.preparar("3.6-windows", modo="sem_video")

        def nada(*_a):
            self.ligou += 1
        with self.assertRaisesRegex(ErroGerador, "precisa de OpenGL"):
            self._montar(nada)
        self.assertEqual(self.ligou, 1)
        self.assertEqual(len([x for x in self.vistos() if x["tipo"] == "exportar"]), 2)
        self.conferir_projeto_limpo()


del CasoMontar      # (senão o unittest acharia aqui também os testes do palco)

if __name__ == "__main__":
    unittest.main()
