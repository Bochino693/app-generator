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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from lsgerador import util
from lsgerador.util import Cancelado, ErroGerador, baixar, eh_windows, rodar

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

    def test_programa_travado_e_parado_e_o_erro_diz(self):
        # calado e sem usar o processador: travou (foi o que a tela mostrava como "carregando" sem fim)
        inicio = time.monotonic()
        with self.assertRaisesRegex(ErroGerador, "parou de responder"):
            rodar([PY, "-c", "import time; time.sleep(60)"], parado=2)
        self.assertLess(time.monotonic() - inicio, 20)

    def test_programa_calado_que_trabalha_nao_e_parado(self):
        # (gasta o processador sem escrever nada, como o Godot convertendo uma imagem grande)
        programa = "import time\nf = time.monotonic() + 5\nwhile time.monotonic() < f: pass\nprint('fim')"
        self.assertEqual(rodar([PY, "-c", programa], saida=self.linhas.append, parado=2.5), 0)
        self.assertEqual(self.linhas, ["fim"])

    def test_programa_calado_com_o_pulso_andando_nao_e_parado(self):
        self.assertEqual(rodar([PY, "-c", "import time; time.sleep(5)"], pulso=lambda: True, parado=2), 0)

    @unittest.skipUnless(eh_windows(), "caixa de aviso é do Windows")
    def test_caixa_de_aviso_do_windows_e_fechada_e_o_texto_aparece(self):
        programa = "import ctypes; ctypes.windll.user32.MessageBoxW(0, 'Sem OpenGL aqui', 'Aviso', 0)"
        inicio = time.monotonic()
        rodar([PY, "-c", programa], saida=self.linhas.append, timeout=60)
        self.assertLess(time.monotonic() - inicio, 30)
        self.assertTrue(any(x.startswith("ALERT:") and "Sem OpenGL aqui" in x for x in self.linhas), self.linhas)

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


class _Servidor(BaseHTTPRequestHandler):
    """Um servidor de arquivos com os defeitos da internet de verdade (cada teste liga o seu)."""
    protocol_version = "HTTP/1.1"
    dados = b""
    continua = True          # aceita continuar do meio (Range)?
    diz_tamanho = True
    cortar_em = []           # em cada pedido, quantos bytes manda antes de derrubar a conexão (vazio = manda tudo)
    pingar = False           # manda 1 byte de vez em quando, para sempre
    pedidos = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        cls = type(self)
        inicio = 0
        faixa = self.headers.get("Range")
        cls.pedidos.append(faixa)
        if faixa and cls.continua and self.headers.get("If-Range") == '"v1"':
            inicio = int(faixa.split("=")[1].rstrip("-"))
        corpo = cls.dados[inicio:]
        self.send_response(206 if inicio else 200)
        if cls.diz_tamanho:
            self.send_header("Content-Length", str(len(corpo)))
        if cls.continua:
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", '"v1"')
        if inicio:
            self.send_header("Content-Range", f"bytes {inicio}-{len(cls.dados) - 1}/{len(cls.dados)}")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            if cls.pingar:
                while True:
                    self.wfile.write(b".")
                    self.wfile.flush()
                    time.sleep(0.02)
            self.wfile.write(corpo[:cls.cortar_em.pop(0)] if cls.cortar_em else corpo)
        except OSError:
            pass


class BaixarTeste(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.destino = Path(self.tmp.name) / "arquivo.zip"
        self.dados = bytes(range(256)) * 4000        # ~1 MB
        self.servidor = type("Servidor", (_Servidor,), {"dados": self.dados, "pedidos": [], "cortar_em": []})
        http = ThreadingHTTPServer(("127.0.0.1", 0), self.servidor)
        http.daemon_threads = True
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        self.url = f"http://127.0.0.1:{http.server_address[1]}/arquivo.zip"
        pausa = mock.patch.object(util, "_esperar", lambda *a: None)
        pausa.start()
        self.addCleanup(pausa.stop)

    def test_conexao_que_cai_no_meio_continua_de_onde_parou(self):
        self.servidor.cortar_em = [300_000, 300_000]
        avancos = []
        baixar(self.url, self.destino, progresso=lambda f, t: avancos.append((f, t)))
        self.assertEqual(self.destino.read_bytes(), self.dados)
        self.assertEqual(self.servidor.pedidos, [None, "bytes=300000-", "bytes=600000-"])
        self.assertEqual(avancos[-1], (len(self.dados), len(self.dados)))

    def test_servidor_que_nao_continua_comeca_de_novo_e_nao_embola_o_arquivo(self):
        self.servidor.continua = False
        self.servidor.cortar_em = [300_000]
        baixar(self.url, self.destino)
        self.assertEqual(self.destino.read_bytes(), self.dados)
        self.assertEqual(self.servidor.pedidos, [None, None])

    def test_download_que_so_pinga_nao_fica_para_sempre(self):
        self.servidor.pingar = True
        self.servidor.diz_tamanho = False
        inicio = time.monotonic()
        with mock.patch.object(util, "JANELA_DO_DOWNLOAD", 0.4), self.assertRaises(ErroGerador) as e:
            baixar(self.url, self.destino, tentativas=2)
        self.assertLess(time.monotonic() - inicio, 8)
        self.assertIn("a internet parou no meio do download", str(e.exception))
        self.assertEqual(len(self.servidor.pedidos), 2)
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_cancelar_no_meio_de_um_download_lento_e_na_hora(self):
        self.servidor.pingar = True
        cancelar = threading.Event()
        threading.Timer(0.3, cancelar.set).start()
        inicio = time.monotonic()
        with self.assertRaises(Cancelado):
            baixar(self.url, self.destino, cancelar=cancelar)
        self.assertLess(time.monotonic() - inicio, 3)
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_o_teto_de_tamanho_continua_valendo(self):
        with self.assertRaises(ErroGerador):
            baixar(self.url, self.destino, limite=1000)
        self.assertEqual(len(self.servidor.pedidos), 1)


class TestArquivoPreso(unittest.TestCase):
    """O antivírus do Windows abre o arquivo que acaba de ser gravado: trocar o nome ou apagar tem que esperar."""

    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.origem, self.destino = self.pasta / "novo", self.pasta / "pronto"
        self.origem.write_bytes(b"novo")
        self.destino.write_bytes(b"velho")
        self.enterContext(mock.patch.object(util.time, "sleep", lambda _s: None))

    def _preso(self, vezes, verdadeiro):
        self.tentou = 0

        def tentar(*a, **k):
            self.tentou += 1
            if self.tentou <= vezes:
                raise PermissionError(13, "o antivírus está com ele")
            return verdadeiro(*a, **k)
        return tentar

    def test_troca_quando_solta(self):
        with mock.patch.object(util.os, "replace", self._preso(3, util.os.replace)):
            util.trocar_de_lugar(self.origem, self.destino)
        self.assertEqual((self.destino.read_bytes(), self.origem.exists(), self.tentou), (b"novo", False, 4))

    def test_apaga_quando_solta(self):
        with mock.patch.object(Path, "unlink", self._preso(2, Path.unlink)):
            self.assertTrue(util.apagar_arquivo(self.origem))
        self.assertFalse(self.origem.exists())
        self.assertTrue(util.apagar_arquivo(self.origem))       # o que não existe já está apagado

    def test_nunca_solta(self):
        with mock.patch.object(util, "ESPERA_DO_ARQUIVO", 0), \
                mock.patch.object(util.os, "replace", self._preso(99, None)), \
                mock.patch.object(Path, "unlink", self._preso(99, None)):
            with self.assertRaises(PermissionError):
                util.trocar_de_lugar(self.origem, self.destino)
            self.assertFalse(util.apagar_arquivo(self.origem))
        self.assertEqual((self.origem.read_bytes(), self.destino.read_bytes()), (b"novo", b"velho"))

    def test_outro_erro_nao_espera(self):
        with self.assertRaises(FileNotFoundError):
            util.trocar_de_lugar(self.pasta / "nao-existe", self.destino)


if __name__ == "__main__":
    unittest.main()
