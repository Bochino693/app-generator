"""A janela: o "escolher pasta" reserva chama o Windows direto (o .exe não leva mais o Tk)."""
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lsgerador import janela

RAIZ = Path(__file__).resolve().parents[1]


class TestEscolherPastaReserva(unittest.TestCase):
    def test_no_windows_chama_o_windows(self):
        with mock.patch.object(janela, "eh_windows", return_value=True), \
                mock.patch.object(janela, "pasta_do_windows", return_value=r"C:\Jogos") as do_windows, \
                mock.patch.object(janela, "_pasta_por_tk", side_effect=AssertionError("não era para usar o Tk")):
            self.assertEqual(janela.pasta_fora_da_janela(r"C:\Antes"), r"C:\Jogos")
        do_windows.assert_called_once_with(r"C:\Antes")

    def test_fora_do_windows_usa_o_tk(self):
        with mock.patch.object(janela, "eh_windows", return_value=False), \
                mock.patch.object(janela, "pasta_do_windows", side_effect=AssertionError("só existe no Windows")), \
                mock.patch.object(janela, "_pasta_por_tk", return_value="/home/x/jogos") as tk:
            self.assertEqual(janela.pasta_fora_da_janela("/home/x"), "/home/x/jogos")
        tk.assert_called_once_with("/home/x")

    def test_o_programa_nao_importa_o_tk_por_escrito(self):
        # escrito como "import tkinter", o empacotador leva o Tcl/Tk para dentro do .exe: eram 926 dos
        # 1.046 arquivos desempacotados a cada abertura (o build também confere, no .exe pronto)
        escrito = re.compile(r"^\s*(import|from)\s+_?tkinter\b", re.MULTILINE)
        for arquivo in sorted((RAIZ / "lsgerador").rglob("*.py")) + [RAIZ / "GeradorLazerSport.py"]:
            self.assertIsNone(escrito.search(arquivo.read_text(encoding="utf-8")), f"{arquivo.name} importa o Tk")


@unittest.skipUnless(os.name == "nt", "abre a caixa de verdade do Windows")
class TestCaixaDoWindows(unittest.TestCase):
    """A caixa "Procurar pasta" de verdade, aberta fora da thread principal (como no programa)."""

    def setUp(self):
        import ctypes
        from ctypes import wintypes
        self.user32 = ctypes.WinDLL("user32")
        self.user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        # uma pasta à vista (a temporária do Windows fica dentro de pasta oculta, que a caixa não mostra)
        self.pasta = tempfile.mkdtemp(prefix="escolher-", dir=str(RAIZ))
        self.addCleanup(lambda: os.path.isdir(self.pasta) and os.rmdir(self.pasta))

    def _caixas(self):
        import ctypes
        from ctypes import wintypes
        achadas = []
        visita = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _ver(alca, _):
            dono = wintypes.DWORD()
            self.user32.GetWindowThreadProcessId(alca, ctypes.byref(dono))
            classe = ctypes.create_unicode_buffer(64)
            self.user32.GetClassNameW(alca, classe, 64)
            if dono.value == os.getpid() and classe.value == "#32770" and self.user32.IsWindowVisible(alca):
                achadas.append(alca)
            return True

        self.user32.EnumWindows(visita(_ver), 0)
        return achadas

    def _abrir(self):
        resultado = {}

        def _trabalho():
            try:
                resultado["pasta"] = janela.pasta_do_windows(self.pasta)
            except Exception as exc:  # o teste mostra o erro em vez de ficar esperando
                resultado["erro"] = repr(exc)

        tarefa = threading.Thread(target=_trabalho, daemon=True)
        tarefa.start()
        caixa, fim = None, time.monotonic() + 40
        while caixa is None and tarefa.is_alive() and time.monotonic() < fim:
            achadas = self._caixas()
            caixa = achadas[0] if achadas else None
            time.sleep(0.2)
        self.assertIsNotNone(caixa, f"a caixa de escolher pasta não abriu ({resultado})")
        time.sleep(3.0)     # a árvore de pastas termina de chegar na pasta pedida
        return tarefa, resultado, caixa

    def _esperar(self, tarefa, resultado):
        tarefa.join(40)
        self.assertFalse(tarefa.is_alive(), "a caixa não fechou")
        self.assertNotIn("erro", resultado)
        return resultado["pasta"]

    def test_fechar_a_caixa_devolve_vazio(self):
        tarefa, resultado, caixa = self._abrir()
        self.user32.PostMessageW(caixa, 0x0010, 0, 0)        # WM_CLOSE: a pessoa fechou no X
        self.assertEqual(self._esperar(tarefa, resultado), "")

    def test_confirmar_devolve_a_pasta_que_ja_vinha_marcada(self):
        tarefa, resultado, caixa = self._abrir()
        self.user32.PostMessageW(caixa, 0x0111, 1, 0)        # WM_COMMAND, IDOK: a pessoa clicou em OK
        escolhida = self._esperar(tarefa, resultado)
        self.assertEqual(os.path.normcase(os.path.realpath(escolhida)), os.path.normcase(os.path.realpath(self.pasta)))


if __name__ == "__main__":
    unittest.main()
