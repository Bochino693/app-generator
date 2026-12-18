"""util.rodar: o Gerador nunca fica esperando para sempre um programa auxiliar.

Os programas daqui são pedacinhos de Python de verdade (filho, neto), porque o
defeito era do mundo real: um programa que termina e deixa um filho segurando
a saída (o servidor do adb que o Godot liga; o java atrás do .bat do sdkmanager
e do Gradle).
"""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lsgerador import util
from lsgerador.util import Cancelado, ErroGerador, rodar

PY = sys.executable

#: Um "neto" que fica vivo, batendo um arquivo a cada 0,1 s (para o teste saber se ele morreu). Ele se
#: desliga sozinho quando o teste cria o arquivo "parar" (ou depois de 2 minutos, se o teste morrer).
NETO = ("import os, sys, time\n"
        "fim = time.time() + 120\n"
        "while time.time() < fim and not os.path.exists(sys.argv[2]):\n"
        "    open(sys.argv[1], 'a').write('.')\n"
        "    time.sleep(0.1)\n")


def filho_que_deixa_neto(batida: Path, depois: str) -> str:
    """Um programa que abre o neto (que herda a saída) e depois faz `depois`."""
    parar = batida.with_name("parar")
    return ("import subprocess, sys, time\n"
            f"subprocess.Popen([sys.executable, '-c', {NETO!r}, {str(batida)!r}, {str(parar)!r}])\n"
            "print('filho no ar', flush=True)\n" + depois)


def ainda_bate(batida: Path, espera: float = 0.6) -> bool:
    """O neto continua vivo? (o arquivo dele continua crescendo)"""
    antes = batida.stat().st_size if batida.exists() else 0
    time.sleep(espera)
    return (batida.stat().st_size if batida.exists() else 0) > antes


class RodarTeste(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pasta = Path(self.tmp.name)
        self.batida = self.pasta / "batida.txt"
        self.linhas = []
        sobra = mock.patch.object(util, "SOBRA_DA_SAIDA", 0.6)
        sobra.start()
        self.addCleanup(sobra.stop)

    def _esperar_neto(self):
        limite = time.monotonic() + 10
        while not self.batida.exists() and time.monotonic() < limite:
            time.sleep(0.05)

    def test_entrega_as_linhas_e_o_codigo_de_saida(self):
        codigo = rodar([PY, "-c", "import sys; print('um'); print('dois'); sys.exit(7)"], saida=self.linhas.append)
        self.assertEqual(codigo, 7)
        self.assertEqual(self.linhas, ["um", "dois"])

    def test_texto_sem_quebra_no_fim_tambem_chega(self):
        rodar([PY, "-c", "import sys; sys.stdout.write('sem quebra'); sys.stdout.flush()"], saida=self.linhas.append)
        self.assertEqual(self.linhas, ["sem quebra"])

    def test_barra_que_se_redesenha_na_mesma_linha_chega_pedaco_por_pedaco(self):
        # o sdkmanager escreve "10%\r20%\r30%" na mesma linha: antes só chegava tudo junto, no fim
        programa = ("import sys, time\n"
                    "for p in (10, 20, 30):\n"
                    "    sys.stdout.write(f'[=== ] {p}% Baixando\\r'); sys.stdout.flush(); time.sleep(0.05)\n"
                    "print('pronto')\n")
        rodar([PY, "-c", programa], saida=self.linhas.append)
        self.assertEqual(self.linhas, ["[=== ] 10% Baixando", "[=== ] 20% Baixando", "[=== ] 30% Baixando", "pronto"])

    def test_a_entrada_chega_ao_programa(self):
        rodar([PY, "-c", "print(input().upper())"], saida=self.linhas.append, entrada="sim\n")
        self.assertEqual(self.linhas, ["SIM"])

    def test_programa_que_termina_e_deixa_um_filho_segurando_a_saida_nao_trava(self):
        # ERA O DEFEITO: o programa acabava em 1 s e o Gerador ficava esperando o filho dele
        # (que nunca termina) soltar a saída. A tela ficava "carregando" para sempre.
        programa = filho_que_deixa_neto(self.batida, "sys.exit(3)\n")
        self.addCleanup(self._parar_neto)
        inicio = time.monotonic()
        codigo = rodar([PY, "-c", programa], saida=self.linhas.append, timeout=120)
        passou = time.monotonic() - inicio
        self.assertEqual(codigo, 3)
        self.assertEqual(self.linhas, ["filho no ar"])
        self.assertLess(passou, 15, f"esperou {passou:.1f} s por um programa que já tinha terminado")

    def test_tempo_limite_para_o_programa_e_os_filhos_dele(self):
        programa = filho_que_deixa_neto(self.batida, "time.sleep(300)\n")
        self.addCleanup(self._parar_neto)
        inicio = time.monotonic()
        with self.assertRaises(ErroGerador) as erro:
            rodar([PY, "-c", programa], saida=self.linhas.append, timeout=1.5)
        self.assertIn("passou do tempo limite", str(erro.exception))
        self.assertLess(time.monotonic() - inicio, 20)
        self._esperar_neto()
        self.assertFalse(ainda_bate(self.batida), "o filho do programa continuou rodando depois do tempo-limite")

    def test_cancelar_para_o_programa_e_os_filhos_dele(self):
        programa = filho_que_deixa_neto(self.batida, "time.sleep(300)\n")
        self.addCleanup(self._parar_neto)
        cancelar = threading.Event()
        threading.Timer(1.0, cancelar.set).start()
        inicio = time.monotonic()
        with self.assertRaises(Cancelado):
            rodar([PY, "-c", programa], saida=self.linhas.append, cancelar=cancelar, timeout=300)
        self.assertLess(time.monotonic() - inicio, 20)
        self._esperar_neto()
        self.assertFalse(ainda_bate(self.batida), "o filho do programa continuou rodando depois do Cancelar")

    def test_programa_que_fecha_a_saida_e_continua_rodando_respeita_o_tempo_limite(self):
        programa = "import os, time\nos.close(1); os.close(2)\ntime.sleep(300)\n"
        inicio = time.monotonic()
        with self.assertRaises(ErroGerador):
            rodar([PY, "-c", programa], saida=self.linhas.append, timeout=1.0)
        self.assertLess(time.monotonic() - inicio, 20)

    def test_terminar_perto_do_tempo_limite_nao_e_estouro(self):
        # o programa terminou sozinho, dentro do prazo; a espera pela saída não conta como estouro
        programa = filho_que_deixa_neto(self.batida, "")
        self.addCleanup(self._parar_neto)
        with mock.patch.object(util, "SOBRA_DA_SAIDA", 2.0):
            codigo = rodar([PY, "-c", programa], saida=self.linhas.append, timeout=1.0)
        self.assertEqual(codigo, 0)

    def _parar_neto(self):
        """Desliga o neto que o teste deixou vivo de propósito (e espera ele soltar os arquivos)."""
        (self.pasta / "parar").write_text("", encoding="utf-8")
        time.sleep(0.4)


if __name__ == "__main__":
    unittest.main()
