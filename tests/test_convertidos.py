"""O código Java já convertido, guardado para a próxima montagem: só anda mais rápido, nunca atrapalha."""
import os
import unittest
from unittest import mock

from ajuda import CasoComPasta
from lsgerador import convertidos

DEX = [("classes.dex", b"dex\n035\x00" + bytes(500)), ("classes2.dex", b"o segundo")]


class TestConvertidos(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.guardados = self.tmp / "convertidos"

    def test_guarda_e_devolve_na_ordem(self):
        self.assertIsNone(convertidos.ler(self.guardados, "a"))
        convertidos.guardar(self.guardados, "a", DEX)
        self.assertEqual(convertidos.ler(self.guardados, "a"), DEX)
        self.assertEqual([p.name for p in self.guardados.iterdir()], ["a.zip"])     # nada pela metade ao lado

    def test_o_nome_vem_do_conteudo_inteiro(self):
        nome = convertidos.nome_de("quiosque", 19, b"ab", b"c")
        self.assertEqual(nome, convertidos.nome_de("quiosque", 19, b"ab", b"c"))
        outros = {convertidos.nome_de(*e) for e in (("quiosque", 21, b"ab", b"c"), ("quiosque", 19, b"a", b"bc"),
                                                    ("quiosque", 19, b"c", b"ab"), ("quiosque", 19, b"abc"),
                                                    ("pecas", 19, b"ab", b"c"))}
        self.assertEqual(len(outros | {nome}), 6)

    def test_estragado_ou_vazio_nao_serve(self):
        convertidos.guardar(self.guardados, "a", DEX)
        arquivo = self.guardados / "a.zip"
        inteiro = arquivo.read_bytes()
        trocado = bytearray(inteiro)
        trocado[inteiro.index(b"o segundo")] ^= 1
        for dados in (b"", inteiro[:200], bytes(trocado)):
            arquivo.write_bytes(dados)
            self.assertIsNone(convertidos.ler(self.guardados, "a"))
            self.assertFalse(arquivo.exists())

    def test_so_ficam_os_mais_usados(self):
        for i in range(convertidos.QUANTOS + 3):
            convertidos.guardar(self.guardados, f"n{i}", DEX)
            os.utime(self.guardados / f"n{i}.zip", (1000 + i, 1000 + i))
            if i == 5:
                convertidos.ler(self.guardados, "n0")       # usar de novo rejuvenesce
        nomes = {p.stem for p in self.guardados.iterdir()}
        self.assertEqual(len(nomes), convertidos.QUANTOS)
        self.assertIn("n0", nomes)
        self.assertNotIn("n1", nomes)

    def test_sem_espaco_no_disco_nao_para_a_montagem(self):
        with mock.patch.object(convertidos.zipfile, "ZipFile", side_effect=OSError(28, "No space left on device")):
            convertidos.guardar(self.guardados, "a", DEX)
        self.assertIsNone(convertidos.ler(self.guardados, "a"))
        self.assertEqual(list(self.guardados.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
