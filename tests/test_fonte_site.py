import io
import json
import os
import time
import unittest
import urllib.error
import zipfile

from ajuda import SHA, CasoComPasta, SiteFalso, arquivos_de_jogo, zip_github
from lsgerador.fonte import _limpar_antigos, preparar_fonte
from lsgerador.site import ErroSite, Site, versao_ok
from lsgerador.util import ErroGerador, extrair_zip

VARIANTE = {"id": "grid-blast", "nome": "GRID BLAST", "repo": "Bochino693/grid-blast", "ref": "main",
            "pasta": "", "motor": "3.6", "preset": "Android (TV Box)", "plataforma": "android"}


class TestFonte(CasoComPasta):
    def test_baixa_extrai_e_usa_o_cache(self):
        z = zip_github(self.tmp / "fonte.zip", arquivos_de_jogo())
        site = SiteFalso(z)
        projeto, sha = preparar_fonte(site, VARIANTE, self.pastas, self.log)
        self.assertEqual(sha, SHA)
        self.assertTrue((projeto / "project.godot").exists())
        self.assertTrue((projeto / "export_presets.cfg").exists())
        self.assertEqual(projeto.name, f"bochino693-grid-blast-{SHA[:12]}")
        # 2ª vez: nem baixa nem extrai de novo
        z.unlink()
        projeto2, _ = preparar_fonte(site, VARIANTE, self.pastas, self.log)
        self.assertEqual(projeto2, projeto)
        self.assertTrue(any("já extraído" in l for l in self.logs))

    def test_jogo_numa_subpasta(self):
        z = zip_github(self.tmp / "fonte.zip", arquivos_de_jogo(pasta="strike-kids-gles2"))
        v = dict(VARIANTE, pasta="strike-kids-gles2")
        projeto, _ = preparar_fonte(SiteFalso(z), v, self.pastas, self.log)
        self.assertEqual(projeto.name, "strike-kids-gles2")
        with self.assertRaisesRegex(ErroGerador, "project.godot"):
            preparar_fonte(SiteFalso(z), dict(VARIANTE, pasta="outra"), self.pastas, self.log)

    def test_link_invalido_do_site(self):
        class SiteRuim(SiteFalso):
            def fonte(self, variante_id):
                return {"sha": "nao-e-sha", "url": "https://x"}
        with self.assertRaises(ErroGerador):
            preparar_fonte(SiteRuim(self.tmp / "x.zip"), VARIANTE, self.pastas, self.log)

    def test_zip_malicioso_nao_escreve_fora(self):
        ruim = self.tmp / "ruim.zip"
        with zipfile.ZipFile(ruim, "w") as z:
            z.writestr("../../fora.txt", "x")
        with self.assertRaises(ErroGerador):
            extrair_zip(ruim, self.tmp / "dest" / "a")
        self.assertFalse((self.tmp / "fora.txt").exists())

    def test_limpeza_nao_confunde_beta_com_beta7(self):
        obras = self.pastas.obras
        nomes = ["bochino693-beta-aaaaaaaaaaaa", "bochino693-beta-bbbbbbbbbbbb", "bochino693-beta-cccccccccccc",
                 "bochino693-beta7-dddddddddddd", "bochino693-beta700-eeeeeeeeeeee"]
        agora = time.time()
        for i, n in enumerate(nomes):
            (obras / n).mkdir()
            os.utime(obras / n, (agora - 100 * i, agora - 100 * i))
        _limpar_antigos(self.pastas, "bochino693-beta", "ffffffffffff", self.log)
        sobram = sorted(p.name for p in obras.iterdir())
        # fica o mais novo dos antigos; os outros dois do "beta" saem; beta7/beta700 intocados
        self.assertEqual(sobram, ["bochino693-beta-aaaaaaaaaaaa", "bochino693-beta7-dddddddddddd",
                                  "bochino693-beta700-eeeeeeeeeeee"])


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class TestSite(unittest.TestCase):
    def _site(self, respostas, token=""):
        self.pedidos = []

        def abrir(req, timeout=None):
            self.pedidos.append(req)
            r = respostas.pop(0)
            if isinstance(r, Exception):
                raise r
            return _Resposta(json.dumps(r).encode())
        return Site("https://exemplo.test/", token, abrir=abrir)

    def test_login_guarda_token_e_manda_nos_pedidos(self):
        site = self._site([{"token": "tok123"}, {"usuario": "ana"}])
        site.entrar("ana", "segredo")
        self.assertEqual(site.token, "tok123")
        login = self.pedidos[0]
        self.assertEqual(login.full_url, "https://exemplo.test/api/v1/auth/login/")
        self.assertEqual(json.loads(login.data), {"login": "ana", "senha": "segredo"})
        self.assertIsNone(login.get_header("Authorization"))
        site.eu()
        self.assertEqual(self.pedidos[1].get_header("Authorization"), "Token tok123")
        self.assertEqual(self.pedidos[1].full_url, "https://exemplo.test/api/v1/gerador/eu/")

    def test_conferir_agora_vai_marcado_para_o_site(self):
        """`na_hora` (o botão "Conferir agora") pede ao site para perguntar de novo ao GitHub; o resto, não."""
        site = self._site([{"versao_app": "2.1.2"}, {"versao_app": "2.1.3"}], token="t")
        self.assertEqual(site.eu()["versao_app"], "2.1.2")
        self.assertEqual(site.eu(na_hora=True)["versao_app"], "2.1.3")
        self.assertEqual(self.pedidos[0].full_url, "https://exemplo.test/api/v1/gerador/eu/")
        self.assertEqual(self.pedidos[1].full_url, "https://exemplo.test/api/v1/gerador/eu/?atualizar=1")

    def test_o_link_do_motor_pronto_e_pedido_pelo_nome_do_arquivo(self):
        resposta = {"arquivo": "motor-3.6-android-0123456789ab.apk", "url": "https://objetos.exemplo.test/x"}
        site = self._site([resposta], token="t")
        self.assertEqual(site.motor("motor-3.6-android-0123456789ab.apk"), resposta)
        pedido = self.pedidos[0]
        self.assertEqual(pedido.full_url,
                         "https://exemplo.test/api/v1/gerador/motor/?arquivo=motor-3.6-android-0123456789ab.apk")
        self.assertEqual(pedido.get_method(), "GET")
        self.assertEqual(pedido.get_header("Authorization"), "Token t")

    def test_site_que_nao_conhece_o_motor_responde_404(self):
        nao_tem = urllib.error.HTTPError("u", 404, "x", {}, io.BytesIO(b"{}"))
        with self.assertRaises(ErroSite) as ctx:
            self._site([nao_tem], token="t").motor("motor-3.6-android-0123456789ab.apk")
        self.assertEqual(ctx.exception.status, 404)

    def test_buscar_vai_na_query(self):
        site = self._site([{"serial": "X"}], token="t")
        site.buscar_licenca(" 0007 ")
        self.assertEqual(self.pedidos[0].full_url, "https://exemplo.test/api/v1/gerador/licencas/buscar/?q=0007")

    def test_erros_viram_mensagem(self):
        erro = urllib.error.HTTPError("u", 403, "x", {}, io.BytesIO(b'{"detail": "Sem permissao."}'))
        site = self._site([erro], token="t")
        with self.assertRaisesRegex(ErroSite, "Sem permissao") as ctx:
            site.chave()
        self.assertEqual(ctx.exception.status, 403)
        expirou = urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b"{}"))
        with self.assertRaisesRegex(ErroSite, "Entre de novo"):
            self._site([expirou], token="t").eu()
        with self.assertRaisesRegex(ErroSite, "conexão"):
            self._site([urllib.error.URLError("offline")]).eu()

    def test_versao_minima(self):
        self.assertTrue(versao_ok("1.0.0", "1.0.0"))
        self.assertTrue(versao_ok("1.0", "1.2.0"))
        self.assertFalse(versao_ok("1.10.0", "1.9.9"))


if __name__ == "__main__":
    unittest.main()
