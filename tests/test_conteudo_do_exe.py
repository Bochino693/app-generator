"""ferramentas_dev/conteudo_do_exe.py: o build confere o que o .exe desempacota a cada abertura."""
import contextlib
import io
import struct
import sys
import unittest
from pathlib import Path

from ajuda import CasoComPasta

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "ferramentas_dev"))

import conteudo_do_exe  # noqa: E402


def exe_de_mentira(itens, antes=b"MZ" + b"\x90" * 300) -> bytes:
    """Um arquivo com o pacote do PyInstaller no fim, só com o índice: [(nome, tamanho, tipo)]."""
    corpo, indice = b"conteudo-compactado" * 3, b""
    for nome, cheio, tipo in itens:
        nome_b = nome.encode("utf-8") + b"\0"
        total = struct.calcsize("!iIIIBc") + len(nome_b)
        sobra = (16 - total % 16) % 16              # o PyInstaller alinha cada item em 16 bytes
        indice += struct.pack("!iIIIBc", total + sobra, 0, 0, cheio, 1, tipo.encode()) + nome_b + b"\0" * sobra
    rodape = struct.pack("!8sIIii64s", b"MEI\014\013\012\013\016", len(corpo) + len(indice) + 88, len(corpo),
                         len(indice), 312, b"python312.dll")
    return antes + corpo + indice + rodape


LEVE = [("python312.dll", 6_950_000, "b"), ("lsgerador\\web\\app.js", 90_000, "x"),
        ("webview/lib/WebView2Loader.dll", 150_000, "b"), ("PYZ-00.pyz", 4_800_000, "z"),
        ("pyiboot01_bootstrap", 900, "s"), ("struct", 300, "m")]
COM_TK = LEVE + [("_tcl_data\\auto.tcl", 20_000, "x"), ("_tcl_data/encoding/cp1252.enc", 1_000, "x"),
                 ("tcl86t.dll", 1_840_000, "b"), ("_tk_data/button.tcl", 20_000, "x")]


class TestConteudoDoExe(CasoComPasta):
    def test_le_o_indice_e_separa_o_que_vai_para_o_disco(self):
        todos = conteudo_do_exe.itens(exe_de_mentira(LEVE))
        self.assertEqual([n for n, _, _ in todos], ["python312.dll", "lsgerador/web/app.js",
                                                    "webview/lib/WebView2Loader.dll", "PYZ-00.pyz",
                                                    "pyiboot01_bootstrap", "struct"])
        gravados = conteudo_do_exe.no_disco(todos)
        # o arquivo dos módulos (.pyz) e os scripts ficam na memória: não contam
        self.assertEqual(gravados, [("python312.dll", 6_950_000), ("lsgerador/web/app.js", 90_000),
                                    ("webview/lib/WebView2Loader.dll", 150_000)])

    def test_acusa_o_tk_de_volta_e_arquivo_demais(self):
        gravados = conteudo_do_exe.no_disco(conteudo_do_exe.itens(exe_de_mentira(COM_TK)))
        self.assertEqual(conteudo_do_exe.problemas(gravados, maximo=10), [])
        ruins = conteudo_do_exe.problemas(gravados, maximo=5, proibidos=("tcl", "_tk_data"))
        self.assertEqual(len(ruins), 3)
        self.assertIn("7 arquivos", ruins[0])
        self.assertIn("“tcl”: 4 arquivos", ruins[1])       # os dados, a biblioteca e o .tcl do Tk
        self.assertIn("“_tk_data”: 1 arquivos", ruins[2])

    def test_o_resumo_junta_por_pasta(self):
        gravados = conteudo_do_exe.no_disco(conteudo_do_exe.itens(exe_de_mentira(COM_TK)))
        linhas = conteudo_do_exe.resumo(gravados)
        self.assertTrue(linhas[0].endswith("python312.dll"))
        self.assertTrue(any(l.endswith("_tcl_data") and "   2 arq" in l for l in linhas), linhas)

    def test_pela_linha_de_comando(self):
        leve, pesado, nada = self.tmp / "leve.exe", self.tmp / "pesado.exe", self.tmp / "nada.exe"
        leve.write_bytes(exe_de_mentira(LEVE))
        pesado.write_bytes(exe_de_mentira(COM_TK))
        nada.write_bytes(b"MZ" + b"\0" * 500)
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            self.assertEqual(conteudo_do_exe.main([str(leve), "--maximo", "250", "--sem", "tcl"]), 0)
            self.assertEqual(conteudo_do_exe.main([str(pesado), "--maximo", "250", "--sem", "tcl"]), 1)
            self.assertEqual(conteudo_do_exe.main([str(nada)]), 2)
            self.assertEqual(conteudo_do_exe.main([str(self.tmp / "nao-existe.exe")]), 2)
        self.assertIn("desempacota 3 arquivos", saida.getvalue())
        self.assertIn("voltou a levar “tcl”", erro.getvalue())
        self.assertIn("não achei o pacote", erro.getvalue())

    def test_indice_cortado_nao_derruba(self):
        inteiro = exe_de_mentira(LEVE)
        torto = inteiro[:-88] + struct.pack("!8sIIii64s", b"MEI\014\013\012\013\016", 10 ** 9, 0, 50, 312, b"x")
        with self.assertRaises(conteudo_do_exe.ExeEstranho):
            conteudo_do_exe.itens(torto)


if __name__ == "__main__":
    unittest.main()
