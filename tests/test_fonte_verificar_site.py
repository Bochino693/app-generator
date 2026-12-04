import io
import json
import os
import struct
import time
import unittest
import urllib.error
import zipfile

from ajuda import SHA, CasoComPasta, SiteFalso, arquivos_de_jogo, zip_github
from lsgerador.fonte import _limpar_antigos, preparar_fonte
from lsgerador.site import ErroSite, Site, versao_ok
from lsgerador.util import ErroGerador, extrair_zip
from lsgerador.verificar import verificar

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


def _apk(caminho, arquivos):
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("AndroidManifest.xml", b"\x03\x00" + b"x" * 100)
        z.writestr("lib/arm64-v8a/libgodot_android.so", b"\x7fELF" + b"\0" * 100)
        z.writestr("META-INF/CERT.SF", "ok")
        for nome, dados in arquivos.items():
            z.writestr(nome, dados)
    return caminho


def _exe(caminho, conteudo_pck=b"", flags=0, versao=3, embutido=True):
    pck = b"GDPC" + struct.pack("<IIIII", versao, 4, 6, 1, flags) + b"\0" * 16 + conteudo_pck
    with open(caminho, "wb") as f:
        f.write(b"MZ" + b"\0" * 2000)
        if embutido:
            f.write(pck + struct.pack("<Q", len(pck)) + b"GDPC")
    return caminho


H = "ab" * 32
S = "cd" * 16


class TestVerificar(CasoComPasta):
    def test_apk_godot3_criptografado_ok(self):
        apk = _apk(self.tmp / "a.apk", {"assets/licenca_local.gde": os.urandom(200),
                                         "assets/main.gde": os.urandom(50)})
        rel = verificar(apk, "android", "3.6", True, H, S)
        self.assertTrue(rel.ok, rel.texto())

    def test_apk_godot3_hash_aberto_reprova(self):
        texto = f'extends Reference\nfunc hash_serial() -> String: return "{H}"\nfunc salt() -> String: return "{S}"\n'
        apk = _apk(self.tmp / "a.apk", {"assets/licenca_local.gde": texto})
        rel = verificar(apk, "android", "3.6", True, H, S)
        self.assertFalse(rel.ok)
        self.assertTrue(any("texto aberto" in e for e in rel.erros))

    def test_apk_hash_em_utf32_tambem_e_achado(self):
        apk = _apk(self.tmp / "a.apk", {"assets/licenca_local.gde": os.urandom(10),
                                         "assets/project.binary": H.encode("utf-32-le")})
        self.assertFalse(verificar(apk, "android", "3.6", True, H, S).ok)

    def test_apk_godot3_sem_gde_reprova(self):
        apk = _apk(self.tmp / "a.apk", {"assets/licenca_local.gdc": os.urandom(100)})
        self.assertFalse(verificar(apk, "android", "3.6", True, H, S).ok)

    def test_apk_sem_licenca_reprova(self):
        apk = _apk(self.tmp / "a.apk", {"assets/main.gde": os.urandom(100)})
        rel = verificar(apk, "android", "3.6", True, H, S)
        self.assertTrue(any("NÃO está dentro" in e for e in rel.erros))

    def test_apk_godot4(self):
        ok = _apk(self.tmp / "ok.apk", {"assets/licenca_local.gd": b"GDEC" + os.urandom(100),
                                         "assets/licenca_local.gd.remap": '[remap]\npath="res://licenca_local.gdc"\n'})
        self.assertTrue(verificar(ok, "android", "4.6.1", True, H, S).ok)
        aberto = _apk(self.tmp / "ab.apk", {"assets/licenca_local.gdc": b"GDSC" + os.urandom(100)})
        self.assertFalse(verificar(aberto, "android", "4.6.1", True, H, S).ok)

    def test_apk_sem_cripto_so_avisa(self):
        texto = f'"{H}" "{S}"'
        apk = _apk(self.tmp / "a.apk", {"assets/licenca_local.gdc": texto})
        rel = verificar(apk, "android", "3.6", False, H, S)
        self.assertTrue(rel.ok)
        self.assertTrue(rel.avisos)

    def test_apk_corrompido(self):
        ruim = self.tmp / "r.apk"
        ruim.write_bytes(b"isto nao e zip")
        self.assertFalse(verificar(ruim, "android", "3.6", True, H, S).ok)

    def test_exe_godot4(self):
        self.assertTrue(verificar(_exe(self.tmp / "a.exe", os.urandom(300), flags=1), "windows", "4.6.1", True, H, S).ok)
        rel = verificar(_exe(self.tmp / "b.exe", b"res://licenca_local.gd", flags=0), "windows", "4.6.1", True, H, S)
        self.assertFalse(rel.ok)
        vaza = verificar(_exe(self.tmp / "c.exe", H.encode(), flags=1), "windows", "4.6.1", True, H, S)
        self.assertFalse(vaza.ok)

    def test_exe_godot3(self):
        ok = _exe(self.tmp / "a.exe", b"res://licenca_local.gde" + os.urandom(100), versao=1)
        self.assertTrue(verificar(ok, "windows", "3.6", True, H, S).ok)
        ruim = _exe(self.tmp / "b.exe", b"res://licenca_local.gdc" + os.urandom(100), versao=1)
        self.assertFalse(verificar(ruim, "windows", "3.6", True, H, S).ok)

    def test_exe_invalido_e_sem_pacote(self):
        p = self.tmp / "x.exe"
        p.write_bytes(b"ELF" + b"\0" * 100)
        self.assertFalse(verificar(p, "windows", "4.6.1", True, H, S).ok)
        sem = verificar(_exe(self.tmp / "s.exe", embutido=False), "windows", "4.6.1", False, H, S)
        self.assertTrue(any("embutido" in a for a in sem.avisos))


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
