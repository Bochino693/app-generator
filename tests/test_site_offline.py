"""Sem internet: o site.py tem que avisar direito (SemInternet) e a sonda
de conexão (alcancavel) tem que dizer a verdade. Roda sem Tkinter."""
import io
import unittest
import urllib.error

import ajuda  # noqa: F401  (põe o lsgerador no sys.path)

from lsgerador.site import ErroSite, SemInternet, Site


class _Resp:
    """Resposta de mentira que serve de context manager."""
    headers = {}

    def __init__(self, corpo=b"{}"):
        self._corpo = corpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._corpo


def _http_error(code=503):
    return urllib.error.HTTPError("https://x/", code, "erro", {}, io.BytesIO(b"{}"))


class TestOffline(unittest.TestCase):
    def test_sem_internet_vira_SemInternet(self):
        def abrir(req, timeout=0):
            raise urllib.error.URLError("Network is unreachable")

        site = Site("https://www.lazersport.com.br", "tok", abrir=abrir)
        with self.assertRaises(SemInternet) as c:
            site.eu()
        # SemInternet é um ErroSite (quem já tratava ErroSite continua pegando)
        self.assertIsInstance(c.exception, ErroSite)
        # status 0 => NÃO é 401, então o app não desloga
        self.assertEqual(c.exception.status, 0)

    def test_timeout_tambem_vira_SemInternet(self):
        def abrir(req, timeout=0):
            raise TimeoutError("demorou")

        site = Site("https://www.lazersport.com.br", "tok", abrir=abrir)
        with self.assertRaises(SemInternet):
            site.jogos()

    def test_alcancavel_true_quando_responde(self):
        site = Site("https://www.lazersport.com.br", abrir=lambda req, timeout=0: _Resp())
        self.assertTrue(site.alcancavel())

    def test_alcancavel_true_mesmo_com_http_error(self):
        def abrir(req, timeout=0):
            raise _http_error(500)

        site = Site("https://www.lazersport.com.br", abrir=abrir)
        self.assertTrue(site.alcancavel())  # respondeu (mesmo erro) => há internet

    def test_alcancavel_false_sem_rede(self):
        def abrir(req, timeout=0):
            raise urllib.error.URLError("sem rota")

        site = Site("https://www.lazersport.com.br", abrir=abrir)
        self.assertFalse(site.alcancavel())


if __name__ == "__main__":
    unittest.main()
