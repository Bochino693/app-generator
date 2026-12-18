"""O MOTOR PRONTO (lsgerador/motores.py): baixar uma vez, conferir, trocar a chave e instalar."""
import functools
import hashlib
import http.server
import json
import threading
import unittest
import urllib.error
import zipfile
from unittest import mock

import pacotes
from ajuda import CHAVE, OUTRA_CHAVE, CasoComPasta
from lsgerador import motores
from lsgerador.chaves import digital_da_chave
from lsgerador.ferramentas import Ferramentas
from lsgerador.util import Cancelado, ErroGerador
from lsgerador.verificar import motor_blindado, motor_tem_a_chave

LUGAR = motores.CHAVE_DE_LUGAR


def ficha(dados: bytes, motor="3.6", plataforma="windows") -> dict:
    sha = hashlib.sha256(dados).hexdigest()
    return {"arquivo": motores.nome_publicado(motor, plataforma, sha), "sha256": sha, "tamanho": len(dados)}


class CasoMotores(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.avancos = []
        self.fer = Ferramentas(self.pastas, self.conf, log=self.log,
                               progresso=lambda etapa, feito, total: self.avancos.append((etapa, feito, total)))

    def publicar(self, dados: bytes, motor="3.6", plataforma="windows") -> dict:
        """Faz de conta que este programa saiu com `dados` como motor pronto de (motor, plataforma)."""
        info = ficha(dados, motor, plataforma)
        remendo = mock.patch.dict(motores.PRONTOS, {(motor, plataforma): info})
        remendo.start()
        self.addCleanup(remendo.stop)
        return info

    def exe_pronto(self, blindado=True, chave=LUGAR) -> bytes:
        return pacotes.motor_falso(chave, blindado=blindado)

    def apk_pronto(self, blindado=True, chave=LUGAR) -> bytes:
        caminho = self.tmp / "pronto.apk"
        pacotes.modelo_apk(caminho, chave, blindado=blindado)
        return caminho.read_bytes()


class TestChaveDeLugar(unittest.TestCase):
    def test_e_uma_chave_valida_e_nao_e_nenhuma_das_de_teste(self):
        self.assertRegex(LUGAR, r"^[0-9a-f]{64}$")
        self.assertNotIn(LUGAR, (CHAVE, OUTRA_CHAVE))

    def test_o_nome_publicado_leva_o_comeco_do_sha(self):
        self.assertEqual(motores.nome_publicado("3.6", "android", "ab" * 32), "motor-3.6-android-abababababab.apk")
        self.assertEqual(motores.nome_publicado("4.6.1", "windows", "cd" * 32), "motor-4.6.1-windows-cdcdcdcdcdcd.exe")

    def test_ficha_incompleta_e_como_nao_ter_motor_pronto(self):
        with mock.patch.dict(motores.PRONTOS, {("3.6", "windows"): {"arquivo": "x.exe", "sha256": "curto"}}):
            self.assertIsNone(motores.publicado("3.6", "windows"))
        self.assertIsNone(motores.publicado("9.9", "windows"))

    def test_o_que_o_programa_traz_fixado_esta_bem_formado(self):
        for (motor, plataforma), info in motores.PRONTOS.items():
            with self.subTest(motor=motor, plataforma=plataforma):
                self.assertIn(plataforma, motores.EXTENSAO)
                self.assertRegex(info["sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(info["arquivo"], motores.nome_publicado(motor, plataforma, info["sha256"]))
                self.assertGreater(int(info["tamanho"]), 1_000_000)


class TestTrocarChave(CasoMotores):
    def test_no_exe_troca_a_chave_e_mais_nada(self):
        origem, destino = self.tmp / "pronto.exe", self.tmp / "saida" / "motor.exe"
        origem.write_bytes(self.exe_pronto())
        self.assertEqual(motores.trocar_chave(origem, destino, LUGAR, CHAVE), 1)
        self.assertIs(motor_tem_a_chave(destino, CHAVE), True)
        self.assertIs(motor_tem_a_chave(destino, LUGAR), False)
        self.assertIs(motor_blindado(destino), True)
        antes, depois = origem.read_bytes(), destino.read_bytes()
        self.assertEqual(len(antes), len(depois))
        self.assertEqual(depois, antes.replace(bytes.fromhex(LUGAR), bytes.fromhex(CHAVE)))
        self.assertEqual(origem.read_bytes(), self.exe_pronto())            # o motor pronto fica como veio

    def test_no_apk_troca_em_todas_as_arquiteturas_e_o_resto_fica_igual(self):
        origem, destino = self.tmp / "pronto.apk", self.tmp / "motor.apk"
        origem.write_bytes(self.apk_pronto())
        self.assertEqual(motores.trocar_chave(origem, destino, LUGAR, CHAVE), 2)
        self.assertIs(motor_tem_a_chave(destino, CHAVE), True)
        self.assertIs(motor_tem_a_chave(destino, LUGAR), False)
        self.assertIs(motor_blindado(destino), True)
        with zipfile.ZipFile(origem) as a, zipfile.ZipFile(destino) as d:
            self.assertEqual(a.namelist(), d.namelist())
            self.assertIsNone(d.testzip())
            for item in a.infolist():
                novo = d.getinfo(item.filename)
                self.assertEqual(novo.compress_type, item.compress_type, item.filename)
                if item.filename.startswith("lib/"):
                    self.assertEqual(d.read(item.filename),
                                     a.read(item.filename).replace(bytes.fromhex(LUGAR), bytes.fromhex(CHAVE)))
                else:
                    self.assertEqual(d.read(item.filename), a.read(item.filename), item.filename)

    def test_apk_guarda_as_bibliotecas_sem_compactar_quando_o_original_guarda_assim(self):
        origem, destino = self.tmp / "pronto.apk", self.tmp / "motor.apk"
        with zipfile.ZipFile(origem, "w") as z:
            for nome, dados in pacotes.bibliotecas_falsas(LUGAR).items():
                z.writestr(nome, dados, compress_type=zipfile.ZIP_STORED)
            z.writestr("classes.dex", b"dex\n" + b"\0" * 400, compress_type=zipfile.ZIP_DEFLATED)
        motores.trocar_chave(origem, destino, LUGAR, CHAVE)
        with zipfile.ZipFile(destino) as z:
            tipos = {i.filename: i.compress_type for i in z.infolist()}
        self.assertEqual(tipos["classes.dex"], zipfile.ZIP_DEFLATED)
        self.assertEqual({t for n, t in tipos.items() if n.startswith("lib/")}, {zipfile.ZIP_STORED})

    def test_apk_com_uma_arquitetura_sem_a_chave_nao_sai(self):
        origem, destino = self.tmp / "pronto.apk", self.tmp / "motor.apk"
        libs = pacotes.bibliotecas_falsas(LUGAR)
        libs["lib/arm64-v8a/libgodot_android.so"] = b"\x7fELF" + b"\1" * 3000     # esta veio sem a chave
        with zipfile.ZipFile(origem, "w") as z:
            for nome, dados in libs.items():
                z.writestr(nome, dados)
        with self.assertRaisesRegex(ErroGerador, "arm64-v8a"):
            motores.trocar_chave(origem, destino, LUGAR, CHAVE)
        self.assertFalse(destino.exists())

    def test_apk_sem_motor_dentro_nao_sai(self):
        origem, destino = self.tmp / "pronto.apk", self.tmp / "motor.apk"
        with zipfile.ZipFile(origem, "w") as z:
            z.writestr("AndroidManifest.xml", b"nada")
        with self.assertRaisesRegex(ErroGerador, "não achei o motor"):
            motores.trocar_chave(origem, destino, LUGAR, CHAVE)
        self.assertFalse(destino.exists())

    def test_exe_sem_a_chave_de_lugar_nao_sai(self):
        origem, destino = self.tmp / "pronto.exe", self.tmp / "motor.exe"
        origem.write_bytes(self.exe_pronto(chave=OUTRA_CHAVE))
        with self.assertRaisesRegex(ErroGerador, "não tem a chave de lugar"):
            motores.trocar_chave(origem, destino, LUGAR, CHAVE)
        self.assertFalse(destino.exists())

    def test_chave_invalida_e_recusada(self):
        origem = self.tmp / "pronto.exe"
        origem.write_bytes(self.exe_pronto())
        for de, para in ((LUGAR, "curta"), ("xyz", CHAVE), (LUGAR, "")):
            with self.assertRaises(ErroGerador):
                motores.trocar_chave(origem, self.tmp / "motor.exe", de, para)
        self.assertFalse((self.tmp / "motor.exe").exists())

    def test_arquivo_que_sumiu_vira_erro_de_gente(self):
        with self.assertRaisesRegex(ErroGerador, "Não consegui preparar o motor"):
            motores.trocar_chave(self.tmp / "nao-existe.exe", self.tmp / "motor.exe", LUGAR, CHAVE)


class TestInstalar(CasoMotores):
    def instalar(self, dados: bytes, motor="3.6", plataforma="windows", chave=CHAVE):
        pronto = self.tmp / ("pronto" + motores.EXTENSAO[plataforma])
        pronto.write_bytes(dados)
        return motores.instalar(self.fer, motor, plataforma, chave, pronto)

    def test_instala_o_exe_com_a_chave_da_maquina(self):
        destino = self.instalar(self.exe_pronto())
        digital = digital_da_chave(CHAVE)
        self.assertEqual(destino, self.fer.template_por_digital("3.6", "windows", digital))
        self.assertTrue(self.fer.tem_template("3.6", "windows", digital))
        self.assertIs(motor_tem_a_chave(destino, CHAVE), True)
        self.assertIs(motor_tem_a_chave(destino, LUGAR), False)
        self.assertIs(motor_blindado(destino), True)
        meta = json.loads(destino.with_suffix(destino.suffix + ".json").read_text(encoding="utf-8"))
        self.assertEqual((meta["motor"], meta["plataforma"], meta["digital"], meta["origem"]),
                         ("3.6", "windows", digital, "motor pronto"))
        self.assertNotIn(CHAVE, json.dumps(meta))                       # a chave não fica escrita em texto
        self.assertEqual([p.name for p in destino.parent.iterdir() if p.name.endswith(".novo")], [])

    def test_instala_o_apk_nos_dois_motores(self):
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                destino = self.instalar(self.apk_pronto(), motor, "android", chave=OUTRA_CHAVE)
                self.assertTrue(zipfile.is_zipfile(destino))
                self.assertIs(motor_tem_a_chave(destino, OUTRA_CHAVE), True)
                self.assertIs(motor_tem_a_chave(destino, LUGAR), False)
                self.assertEqual(self.fer.digitais_compiladas(motor, "android"), [digital_da_chave(OUTRA_CHAVE)])

    def test_cada_chave_ganha_o_seu_motor(self):
        um = self.instalar(self.exe_pronto(), chave=CHAVE)
        outro = self.instalar(self.exe_pronto(), chave=OUTRA_CHAVE)
        self.assertNotEqual(um, outro)
        self.assertIs(motor_tem_a_chave(um, CHAVE), True)
        self.assertIs(motor_tem_a_chave(outro, OUTRA_CHAVE), True)
        self.assertIs(motor_tem_a_chave(um, OUTRA_CHAVE), False)

    def test_motor_pronto_sem_a_blindagem_nao_e_instalado(self):
        with self.assertRaisesRegex(ErroGerador, "não é o blindado"):
            self.instalar(self.exe_pronto(blindado=False))
        self.assertEqual(self.fer.digitais_compiladas("3.6", "windows"), [])
        pasta = self.fer.template_por_digital("3.6", "windows", digital_da_chave(CHAVE)).parent
        self.assertEqual(list(pasta.iterdir()) if pasta.exists() else [], [])

    def test_motor_pronto_de_outra_chave_nao_e_instalado(self):
        with self.assertRaisesRegex(ErroGerador, "não tem a chave de lugar"):
            self.instalar(self.exe_pronto(chave=OUTRA_CHAVE))
        self.assertEqual(self.fer.digitais_compiladas("3.6", "windows"), [])

    def test_o_motor_que_ja_estava_instalado_fica_quando_o_novo_nao_serve(self):
        bom = self.instalar(self.exe_pronto())
        antes = bom.read_bytes()
        with self.assertRaises(ErroGerador):
            self.instalar(self.exe_pronto(blindado=False))
        self.assertEqual(bom.read_bytes(), antes)

    def test_a_chave_de_lugar_nunca_vira_chave_de_maquina(self):
        with self.assertRaisesRegex(ErroGerador, "chave de lugar"):
            self.instalar(self.exe_pronto(), chave=LUGAR)
        with self.assertRaisesRegex(ErroGerador, "inválida"):
            self.instalar(self.exe_pronto(), chave="123")
        self.assertEqual(self.fer.digitais_compiladas("3.6", "windows"), [])

    def test_aceita_a_chave_em_maiusculas(self):
        destino = self.instalar(self.exe_pronto(), chave=CHAVE.upper())
        self.assertIs(motor_tem_a_chave(destino, CHAVE), True)


class Baixador:
    """Faz o papel de util.baixar: entrega o que foi combinado para cada endereço."""

    def __init__(self, respostas):
        self.respostas = respostas      # {pedaço do endereço: bytes | Exception}
        self.pedidos = []
        self.limites = []

    def __call__(self, url, destino, progresso=None, cancelar=None, limite=0):
        self.pedidos.append(url)
        self.limites.append(limite)
        for pedaco, resposta in self.respostas.items():
            if pedaco in url:
                if isinstance(resposta, Exception):
                    raise resposta
                destino.write_bytes(resposta)
                if progresso:
                    progresso(len(resposta), len(resposta))
                return destino
        raise AssertionError(f"endereço que o teste não esperava: {url}")


def erro_de_download(causa) -> ErroGerador:
    """O ErroGerador que util.baixar levanta, com a causa junto (como `raise ... from causa`)."""
    exc = ErroGerador(f"Não consegui baixar: {causa}")
    exc.__cause__ = causa
    return exc


def http_erro(codigo) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://exemplo.invalid/x", codigo, "erro", None, None)


class TestGarantir(CasoMotores):
    def test_sem_motor_publicado_nao_baixa_nada(self):
        baixador = Baixador({})
        with mock.patch.dict(motores.PRONTOS, {}, clear=True):
            self.assertIsNone(motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador))
        self.assertEqual(baixador.pedidos, [])

    def test_baixa_uma_vez_confere_e_guarda(self):
        dados = self.exe_pronto()
        info = self.publicar(dados)
        baixador = Baixador({"github.com": dados})
        local = motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador)
        self.assertEqual(local, self.fer.base / "motores" / info["arquivo"])
        self.assertEqual(local.read_bytes(), dados)
        self.assertEqual(baixador.pedidos, [f"https://github.com/Bochino693/app-generator/releases/download/"
                                            f"motores/{info['arquivo']}"])
        self.assertEqual(baixador.limites, [len(dados)])               # nunca baixa mais do que o esperado
        self.assertTrue(any("Baixando o motor do Godot 3.6 para Windows" in etapa for etapa, _, _ in self.avancos))
        # da segunda vez já está no PC
        self.assertEqual(motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador), local)
        self.assertEqual(len(baixador.pedidos), 1)
        self.assertEqual(sorted(p.name for p in local.parent.iterdir()), [info["arquivo"]])

    def test_o_que_esta_guardado_estragado_e_baixado_de_novo(self):
        dados = self.exe_pronto()
        info = self.publicar(dados)
        local = self.fer.base / "motores" / info["arquivo"]
        local.parent.mkdir(parents=True)
        local.write_bytes(dados[:-10] + b"estragado!")
        baixador = Baixador({"github.com": dados})
        self.assertEqual(motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador), local)
        self.assertEqual(local.read_bytes(), dados)
        self.assertEqual(len(baixador.pedidos), 1)

    def test_arquivo_que_nao_confere_nao_e_usado(self):
        dados = self.exe_pronto()
        info = self.publicar(dados)
        trocado = dados[:-1] + b"X"                                    # mesmo tamanho, outro conteúdo
        baixador = Baixador({"github.com": trocado})
        self.assertIsNone(motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador))
        pasta = self.fer.base / "motores"
        self.assertEqual(list(pasta.iterdir()), [])
        self.assertTrue(any("NÃO confere" in linha for linha in self.logs))
        self.assertFalse((pasta / info["arquivo"]).exists())

    def test_arquivo_que_nao_esta_publicado_manda_compilar(self):
        self.publicar(self.exe_pronto())
        for causa in (http_erro(404), http_erro(410)):
            with self.subTest(codigo=causa.code):
                baixador = Baixador({"github.com": erro_de_download(causa)})
                self.assertIsNone(motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador))
        self.assertTrue(any("o caminho é compilar" in linha for linha in self.logs))

    def test_arquivo_maior_que_o_esperado_manda_compilar(self):
        self.publicar(self.exe_pronto())
        baixador = Baixador({"github.com": ErroGerador("O arquivo é grande demais.")})    # sem causa: foi o teto
        self.assertIsNone(motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador))

    def test_sem_internet_e_erro_e_nao_uma_hora_compilando(self):
        self.publicar(self.exe_pronto())
        for causa in (urllib.error.URLError("sem rede"), TimeoutError("demorou"), http_erro(503), http_erro(403)):
            with self.subTest(causa=repr(causa)):
                baixador = Baixador({"github.com": erro_de_download(causa)})
                with self.assertRaisesRegex(ErroGerador, "Não consegui baixar o motor do Godot 3.6 para Windows"):
                    motores.garantir(self.fer, "3.6", "windows", baixar_fn=baixador)
        self.assertEqual(list((self.fer.base / "motores").iterdir()), [])

    def test_cancelar_no_meio_do_download_cancela(self):
        self.publicar(self.exe_pronto())
        with self.assertRaises(Cancelado):
            motores.garantir(self.fer, "3.6", "windows", baixar_fn=Baixador({"github.com": Cancelado()}))

    def test_o_link_do_site_vem_primeiro(self):
        dados = self.apk_pronto()
        info = self.publicar(dados, "4.6.1", "android")
        site = mock.Mock()
        site.motor.return_value = {"arquivo": info["arquivo"], "url": "https://objetos.exemplo.invalid/motor?x=1"}
        baixador = Baixador({"objetos.exemplo.invalid": dados})
        local = motores.garantir(self.fer, "4.6.1", "android", site=site, baixar_fn=baixador)
        self.assertEqual(local.read_bytes(), dados)
        site.motor.assert_called_once_with(info["arquivo"])
        self.assertEqual(baixador.pedidos, ["https://objetos.exemplo.invalid/motor?x=1"])
        self.assertTrue(any("para Android" in etapa for etapa, _, _ in self.avancos))

    def test_link_do_site_que_falha_cai_no_endereco_publico(self):
        dados = self.exe_pronto()
        self.publicar(dados)
        site = mock.Mock()
        site.motor.return_value = {"url": "https://objetos.exemplo.invalid/motor"}
        baixador = Baixador({"objetos.exemplo.invalid": erro_de_download(http_erro(404)), "github.com": dados})
        self.assertIsNotNone(motores.garantir(self.fer, "3.6", "windows", site=site, baixar_fn=baixador))
        self.assertEqual(len(baixador.pedidos), 2)

    def test_site_que_nao_conhece_o_pedido_ou_devolve_bobagem_nao_atrapalha(self):
        dados = self.exe_pronto()
        self.publicar(dados)
        for resposta in (Exception("404"), {"url": "http://sem-s.invalid/x"}, {"url": ""}, None, {}):
            with self.subTest(resposta=repr(resposta)):
                pasta = self.fer.base / "motores"
                for velho in (pasta.iterdir() if pasta.exists() else []):
                    velho.unlink()
                site = mock.Mock()
                site.motor.side_effect = resposta if isinstance(resposta, Exception) else None
                site.motor.return_value = resposta
                baixador = Baixador({"github.com": dados})
                self.assertIsNotNone(motores.garantir(self.fer, "3.6", "windows", site=site, baixar_fn=baixador))
                self.assertEqual(len(baixador.pedidos), 1)
                self.assertIn("github.com", baixador.pedidos[0])

    def test_site_sem_a_funcao_do_motor_nao_atrapalha(self):
        dados = self.exe_pronto()
        self.publicar(dados)
        self.assertIsNotNone(motores.garantir(self.fer, "3.6", "windows", site=object(),
                                              baixar_fn=Baixador({"github.com": dados})))


class _Entrega(http.server.BaseHTTPRequestHandler):
    """Um servidor de arquivos de verdade, para o util.baixar de verdade."""
    arquivos = {}

    def do_GET(self):
        dados = self.arquivos.get(self.path)
        if dados is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def log_message(self, *args):
        pass


class TestGarantirComDownloadDeVerdade(CasoMotores):
    """O mesmo caminho com o util.baixar real: o que ele levanta é o que o motores.py espera."""

    def setUp(self):
        super().setUp()
        self.arquivos = {}
        entrega = functools.partial(_Entrega)
        _Entrega.arquivos = self.arquivos
        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), entrega)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        porta = self.servidor.server_address[1]
        remendo = mock.patch.object(motores, "ENDERECO", f"http://127.0.0.1:{porta}/{{tag}}/{{arquivo}}")
        remendo.start()
        self.addCleanup(remendo.stop)

    def test_baixa_confere_e_instala(self):
        dados = self.exe_pronto()
        info = self.publicar(dados)
        self.arquivos[f"/motores/{info['arquivo']}"] = dados
        local = motores.garantir(self.fer, "3.6", "windows")
        self.assertEqual(local.read_bytes(), dados)
        destino = motores.instalar(self.fer, "3.6", "windows", CHAVE, local)
        self.assertIs(motor_tem_a_chave(destino, CHAVE), True)
        self.assertEqual(sorted(p.name for p in local.parent.iterdir()), [info["arquivo"]])

    def test_arquivo_que_nao_existe_manda_compilar_sem_insistir(self):
        self.publicar(self.exe_pronto())
        with mock.patch("lsgerador.util.time.sleep") as dormir:
            self.assertIsNone(motores.garantir(self.fer, "3.6", "windows"))
        dormir.assert_not_called()                       # 404 não melhora tentando de novo
        self.assertEqual(list((self.fer.base / "motores").iterdir()), [])

    def test_arquivo_maior_que_o_fixado_nao_e_baixado(self):
        dados = self.exe_pronto()
        info = self.publicar(dados)
        self.arquivos[f"/motores/{info['arquivo']}"] = dados + b"\0" * 5000
        self.assertIsNone(motores.garantir(self.fer, "3.6", "windows"))
        self.assertEqual(list((self.fer.base / "motores").iterdir()), [])

    def test_servidor_fora_do_ar_e_erro_de_internet(self):
        self.publicar(self.exe_pronto())
        self.servidor.shutdown()
        self.servidor.server_close()
        with mock.patch("lsgerador.util.time.sleep"):
            with self.assertRaisesRegex(ErroGerador, "Não consegui baixar o motor"):
                motores.garantir(self.fer, "3.6", "windows")


if __name__ == "__main__":
    unittest.main()
