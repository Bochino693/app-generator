"""A foto de cada jogo, tirada do código que o Gerador já baixou (lsgerador/capas.py)."""
import os
import re
import struct
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

from ajuda import CasoComPasta
from test_diagramas import criar

from lsgerador import capas
from lsgerador.capas import Capas, achar, capas_do_programa, icone_padrao_do_godot, medidas
from lsgerador.fonte import MARCA_OK


# ------------------------------------------------------------------ imagens de mentira (com as medidas de verdade)
def png(largura, altura) -> bytes:
    """Um PNG válido (uma cor só) com estas medidas."""
    def pedaco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados) & 0xFFFFFFFF)
    linhas = (b"\x00" + b"\x20\x60\xc0" * largura) * altura
    return (b"\x89PNG\r\n\x1a\n" + pedaco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0))
            + pedaco(b"IDAT", zlib.compress(linhas, 9)) + pedaco(b"IEND", b""))


def jpeg(largura, altura) -> bytes:
    """O começo de um JPEG: um bloco de aplicativo e, depois, o bloco que diz as medidas."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, altura, largura, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


def webp(largura, altura, tipo="VP8X") -> bytes:
    if tipo == "VP8X":
        corpo = (b"VP8X" + struct.pack("<I", 10) + b"\x00\x00\x00\x00"
                 + (largura - 1).to_bytes(3, "little") + (altura - 1).to_bytes(3, "little"))
    elif tipo == "VP8 ":
        corpo = b"VP8 " + struct.pack("<I", 10) + b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", largura, altura)
    else:
        bits = (largura - 1) | ((altura - 1) << 14)
        corpo = b"VP8L" + struct.pack("<I", 12) + b"\x2f" + bits.to_bytes(4, "little") + b"\x00" * 7   # + o desenho
    return b"RIFF" + struct.pack("<I", 4 + len(corpo)) + b"WEBP" + corpo


def svg(atributos='width="512" height="512"') -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" {atributos}><rect width="10" height="10" stroke-width="4"/></svg>'


ICONE_PADRAO_DO_GODOT = ('<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128"><rect width="124" height="124" '
                         'x="2" y="2" fill="#363d52" stroke="#212532" stroke-width="4" rx="14"/><g fill="#fff">'
                         '<path d="M105 673v33q407 354 814 0v-33z"/></g></svg>')


def projeto_godot(icone="") -> str:
    linha = f'config/icon="res://{icone}"\n' if icone else ""
    return f'config_version=4\n\n[application]\n\nconfig/name="Jogo"\n{linha}'


class TestMedidas(CasoComPasta):
    def de(self, nome, conteudo):
        criar(self.tmp, {nome: conteudo})
        return medidas(self.tmp / nome)

    def test_png(self):
        self.assertEqual(self.de("a.png", png(960, 540)), (960, 540))

    def test_jpeg_com_bloco_antes_das_medidas(self):
        self.assertEqual(self.de("a.jpg", jpeg(640, 480)), (640, 480))
        self.assertEqual(self.de("b.jpeg", jpeg(300, 300)), (300, 300))

    def test_webp_nos_tres_jeitos(self):
        for tipo in ("VP8X", "VP8 ", "VP8L"):
            self.assertEqual(self.de(f"{tipo.strip()}.webp", webp(480, 195, tipo)), (480, 195), tipo)

    def test_svg_pela_largura_e_altura_ou_pela_caixa(self):
        self.assertEqual(self.de("a.svg", svg()), (512, 512))
        self.assertEqual(self.de("b.svg", svg('viewBox="0 0 1024 768"')), (1024, 768))
        self.assertEqual(self.de("c.svg", svg('width="100%" height="100%" viewBox="0 0 300 200"')), (300, 200))
        self.assertEqual(self.de("d.svg", svg('width="64px" height="48px"')), (64, 48))

    def test_svg_sem_medida_estica_para_onde_for(self):
        self.assertEqual(self.de("a.svg", svg("")), (0, 0))

    def test_largura_do_traco_nao_e_a_largura_do_desenho(self):
        self.assertEqual(self.de("a.svg", '<svg stroke-width="9" viewBox="0 0 40 20"></svg>'), (40, 20))

    def test_o_que_nao_e_imagem(self):
        self.assertIsNone(self.de("texto.png", "não sou um png"))          # extensão de imagem, conteúdo não
        self.assertIsNone(self.de("cortado.png", png(64, 64)[:20]))
        self.assertIsNone(self.de("cortado.jpg", b"\xff\xd8\xff\xe0"))
        self.assertIsNone(self.de("cortado.webp", b"RIFF\x00\x00\x00\x00WEBPVP8X"))
        self.assertIsNone(self.de("vazio.svg", "<html></html>"))
        self.assertIsNone(self.de("foto.bmp", b"BM" + b"\x00" * 64))       # formato que a tela não mostra
        self.assertIsNone(medidas(self.tmp / "nao-existe.png"))

    def test_icone_padrao_do_godot(self):
        criar(self.tmp, {"icon.svg": ICONE_PADRAO_DO_GODOT, "meu.svg": svg(), "icon.png": png(128, 128)})
        self.assertTrue(icone_padrao_do_godot(self.tmp / "icon.svg"))
        self.assertFalse(icone_padrao_do_godot(self.tmp / "meu.svg"))
        self.assertFalse(icone_padrao_do_godot(self.tmp / "icon.png"))
        self.assertFalse(icone_padrao_do_godot(self.tmp / "sumiu.svg"))


class TestAchar(CasoComPasta):
    """Qual arquivo do jogo é a foto."""

    def jogo(self, arquivos):
        """Um projeto novo a cada chamada (um teste pode montar mais de um jogo)."""
        self._jogos = getattr(self, "_jogos", 0) + 1
        return criar(self.tmp / f"jogo{self._jogos}", arquivos)

    def foto(self, arquivos):
        raiz = self.jogo(arquivos)
        ficha = achar(raiz)
        if ficha is None:
            return None
        return ficha["arquivo"].relative_to(raiz.resolve()).as_posix(), ficha["origem"]

    def test_os_kids_capa_larga_e_icone_quadrado_vence_o_icone(self):
        ficha = achar(self.jogo({"project.godot": projeto_godot("icon.png"), "capa.png": png(960, 540),
                                 "icon.png": png(256, 256), "icone_192.png": png(192, 192)}))
        self.assertEqual((ficha["arquivo"].name, ficha["origem"], ficha["tipo"]), ("icon.png", "icone", "image/png"))
        self.assertEqual((ficha["largura"], ficha["altura"], ficha["quadrada"]), (256, 256, True))
        self.assertEqual(ficha["tamanho"], len(png(256, 256)))

    def test_capa_quadrada_vem_antes_do_icone(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot("icon.png"), "capa.png": png(600, 600),
                                    "icon.png": png(256, 256)}), ("capa.png", "capa"))
        # 4:3 ainda cabe no cartão quadrado
        self.assertEqual(self.foto({"project.godot": projeto_godot("icon.png"), "capa.jpg": jpeg(800, 600),
                                    "icon.png": png(256, 256)}), ("capa.jpg", "capa"))

    def test_a_escolhida_a_mao_vence_tudo(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot("icon.png"), "capa.png": png(600, 600),
                                    "icon.png": png(256, 256), "capa_gerador.png": png(1280, 720)}),
                         ("capa_gerador.png", "escolhida"))

    def test_capa_larga_quando_o_icone_e_o_padrao_do_godot(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot("icon.svg"), "icon.svg": ICONE_PADRAO_DO_GODOT,
                                    "capa.png": png(960, 540)}), ("capa.png", "capa"))

    def test_capa_larga_quando_nao_ha_icone(self):
        ficha = achar(self.jogo({"project.godot": projeto_godot(), "vitrine.webp": webp(1280, 720)}))
        self.assertEqual((ficha["arquivo"].name, ficha["quadrada"], ficha["tipo"]), ("vitrine.webp", False, "image/webp"))

    def test_icone_que_o_projeto_aponta_em_outra_pasta(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot("ui/arte/rosto.png"), "ui/arte/rosto.png": png(432, 432),
                                    "icon.png": png(128, 128)}), ("ui/arte/rosto.png", "icone"))

    def test_icone_em_svg_vale(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot("icon.svg"), "icon.svg": svg('viewBox="0 0 128 128"')}),
                         ("icon.svg", "icone"))

    def test_sem_icone_declarado_usa_o_icon_da_raiz(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot(), "icon.png": png(512, 512)}), ("icon.png", "icone"))
        self.assertEqual(self.foto({"project.godot": projeto_godot("sumiu.png"), "imagens/icone.png": png(432, 432)}),
                         ("imagens/icone.png", "icone"))

    def test_icone_apontado_para_fora_do_jogo_nao_vale(self):
        criar(self.tmp, {"fora.png": png(512, 512)})
        self.assertIsNone(self.foto({"project.godot": projeto_godot("../fora.png")}))
        self.assertEqual(self.foto({"project.godot": projeto_godot("../fora.png"), "icon.png": png(256, 256)}),
                         ("icon.png", "icone"))

    def test_imagem_miuda_nao_e_foto(self):
        # 64x64 é o tamanho do ícone que o Godot 3 põe em todo projeto novo
        self.assertIsNone(self.foto({"project.godot": projeto_godot("icon.png"), "icon.png": png(64, 64)}))
        self.assertIsNone(self.foto({"project.godot": projeto_godot(), "capa.png": png(90, 50)}))

    def test_so_o_icone_padrao_do_godot_fica_sem_foto(self):
        self.assertIsNone(self.foto({"project.godot": projeto_godot("icon.svg"), "icon.svg": ICONE_PADRAO_DO_GODOT}))

    def test_jogo_sem_imagem_nenhuma(self):
        self.assertIsNone(self.foto({"project.godot": projeto_godot(), "main.gd": "extends Node\n"}))
        self.assertIsNone(achar(self.tmp / "nao-existe"))

    def test_nome_em_maiusculas_e_pasta_de_arte(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot(), "Capa.PNG": png(500, 500)}), ("Capa.PNG", "capa"))
        self.assertEqual(self.foto({"project.godot": projeto_godot(), "arte/capa.png": png(500, 500)}),
                         ("arte/capa.png", "capa"))

    def test_png_antes_dos_outros_formatos(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot(), "capa.svg": svg(), "capa.png": png(400, 400),
                                    "capa.jpg": jpeg(400, 400)}), ("capa.png", "capa"))

    def test_arquivo_trocado_nao_vira_foto(self):
        self.assertEqual(self.foto({"project.godot": projeto_godot("icon.png"), "capa.png": "isto é um texto",
                                    "icon.png": png(256, 256)}), ("icon.png", "icone"))

    def test_foto_grande_demais_fica_de_fora(self):
        arquivos = {"project.godot": projeto_godot("icon.png"), "capa_gerador.png": png(700, 700), "icon.png": png(128, 128)}
        with mock.patch.object(capas, "LIMITE_ARQUIVO", len(png(128, 128)) + 10):
            self.assertEqual(self.foto(arquivos), ("icon.png", "icone"))

    def test_atalho_para_fora_do_codigo_baixado_nao_vale(self):
        criar(self.tmp, {"segredo/foto.png": png(512, 512)})
        raiz = self.jogo({"project.godot": projeto_godot()})
        try:
            os.symlink(self.tmp / "segredo" / "foto.png", raiz / "capa.png")
        except (OSError, NotImplementedError):
            self.skipTest("este sistema não deixa criar atalho")
        self.assertIsNone(achar(raiz))


class TestCatalogo(CasoComPasta):
    """As fotos dos jogos do catálogo, olhando a pasta obras/ do Gerador."""

    def setUp(self):
        super().setUp()
        self.capas = Capas(self.pastas)
        self._relogio = time.time() - 1000

    def obra(self, repo_em_disco, sha, arquivos, marca=True):
        pasta = criar(self.pastas.obras / f"{repo_em_disco}-{sha}", arquivos)
        if marca:
            marcador = pasta / MARCA_OK
            marcador.write_text("x", encoding="utf-8")
            self._relogio += 10       # cada obra nova fica "mais recente" que a anterior
            os.utime(marcador, (self._relogio, self._relogio))
        return pasta

    @staticmethod
    def jogo(slug="speed-kids", titulo="Speed Kids", repo="Bochino693/car-beta", pasta=""):
        return {"slug": slug, "titulo": titulo, "variantes": [
            {"id": slug, "repo": repo, "pasta": pasta, "plataforma": "android"},
            {"id": slug + "-windows", "repo": repo, "pasta": pasta, "plataforma": "windows"}]}

    KIDS = {"project.godot": projeto_godot("icon.png"), "capa.png": png(960, 540), "icon.png": png(256, 256)}

    def test_jogo_baixado_tem_foto(self):
        self.obra("bochino693-car-beta", "a" * 12, self.KIDS)
        achadas = self.capas.do_catalogo([self.jogo()])
        self.assertEqual(list(achadas), ["speed-kids"])
        ficha = achadas["speed-kids"]
        self.assertEqual((ficha["arquivo"].name, ficha["tipo"]), ("icon.png", "image/png"))
        self.assertRegex(ficha["marca"], r"^[0-9a-f]{16}$")
        arquivo, tipo = self.capas.de([self.jogo()], "speed-kids")
        self.assertEqual((arquivo, tipo), (ficha["arquivo"], "image/png"))

    def test_jogo_que_ainda_nao_baixou_nao_tem_foto(self):
        self.assertEqual(self.capas.do_catalogo([self.jogo()]), {})
        self.assertIsNone(self.capas.de([self.jogo()], "speed-kids"))
        # baixando (sem a marca de "extraído inteiro") também não
        self.obra("bochino693-car-beta", "a" * 12, self.KIDS, marca=False)
        self.assertEqual(self.capas.do_catalogo([self.jogo()]), {})

    def test_a_foto_e_a_do_commit_mais_novo_e_a_marca_muda_com_ele(self):
        self.obra("bochino693-car-beta", "a" * 12, self.KIDS)
        antes = self.capas.do_catalogo([self.jogo()])["speed-kids"]
        self.assertEqual(self.capas.do_catalogo([self.jogo()])["speed-kids"]["marca"], antes["marca"])   # estável
        self.obra("bochino693-car-beta", "b" * 12, dict(self.KIDS, **{"icon.png": png(512, 512)}))
        depois = self.capas.do_catalogo([self.jogo()])["speed-kids"]
        self.assertIn("b" * 12, str(depois["arquivo"]))
        self.assertEqual(depois["largura"], 512)
        self.assertNotEqual(depois["marca"], antes["marca"])

    def test_repositorio_de_nome_parecido_nao_empresta_a_foto(self):
        self.obra("bochino693-beta7", "a" * 12, self.KIDS)
        self.assertEqual(self.capas.do_catalogo([self.jogo("jogo", "Jogo", "Bochino693/beta")]), {})
        self.assertEqual(list(self.capas.do_catalogo([self.jogo("gol", "Gol", "Bochino693/beta7")])), ["gol"])

    def test_jogo_numa_pasta_do_repositorio(self):
        self.obra("bochino693-beta700", "c" * 12, {"grid_blast/godot/project.godot": projeto_godot("icon.png"),
                                                    "grid_blast/godot/icon.png": png(512, 512),
                                                    "icon.png": png(300, 300)})
        ficha = self.capas.do_catalogo([self.jogo("grid-blast", "GRID BLAST", "Bochino693/beta700", "grid_blast/godot")])
        self.assertEqual(ficha["grid-blast"]["largura"], 512)       # o ícone do JOGO, não o da raiz do repositório

    def test_pasta_que_sai_do_codigo_baixado_nao_vale(self):
        self.obra("bochino693-beta700", "c" * 12, {"project.godot": projeto_godot()})
        criar(self.pastas.obras, {"icon.png": png(512, 512), "project.godot": projeto_godot("icon.png")})
        self.assertEqual(self.capas.do_catalogo([self.jogo("x", "X", "Bochino693/beta700", "..")]), {})

    def test_cada_jogo_com_a_sua(self):
        self.obra("bochino693-car-beta", "a" * 12, self.KIDS)
        self.obra("bochino693-beta900", "d" * 12, {"project.godot": projeto_godot("icon.svg"), "icon.svg": svg()})
        self.obra("bochino693-sem-arte", "e" * 12, {"project.godot": projeto_godot()})
        jogos = [self.jogo(), self.jogo("galaxia-x", "Galáxia X", "Bochino693/beta900"),
                 self.jogo("sem-arte", "Sem Arte", "Bochino693/sem-arte"),
                 {"slug": "sem-versao", "titulo": "Sem versão", "variantes": []}]
        achadas = self.capas.do_catalogo(jogos)
        self.assertEqual(sorted(achadas), ["galaxia-x", "speed-kids"])
        self.assertEqual(achadas["galaxia-x"]["tipo"], "image/svg+xml")
        self.assertNotEqual(achadas["galaxia-x"]["marca"], achadas["speed-kids"]["marca"])

    def test_quem_ficou_sem_foto(self):
        self.obra("bochino693-car-beta", "a" * 12, self.KIDS)
        self.obra("bochino693-sem-arte", "e" * 12, {"project.godot": projeto_godot()})
        self.obra("bochino693-da-casa", "f" * 12, {"project.godot": projeto_godot()})
        jogos = [self.jogo(), self.jogo("sem-arte", "Sem Arte", "Bochino693/sem-arte"),
                 self.jogo("ainda-nao-baixou", "Ainda não baixou", "Bochino693/outro"),
                 self.jogo("strike-kids", "Strike Kids", "Bochino693/da-casa")]
        # com foto não entra; o que ainda não baixou não entra; o que tem capa dentro do programa não entra
        self.assertEqual(self.capas.sem_foto(jogos), ["Sem Arte"])

    def test_slug_estranho_nao_ganha_endereco(self):
        self.obra("bochino693-car-beta", "a" * 12, self.KIDS)
        for slug in ("../x", "Speed Kids", "", "a" * 81, "ção", "-speed", "speed.kids"):
            self.assertEqual(self.capas.do_catalogo([self.jogo(slug)]), {}, slug)
            self.assertIsNone(self.capas.de([self.jogo(slug)], slug), slug)
        self.assertIsNone(self.capas.de([self.jogo()], "outro-jogo"))
        self.assertIsNone(self.capas.de([self.jogo()], None))
        # slug do jeito que o site faz (minúsculas, números, hífen e sublinhado) vale
        self.assertEqual(list(self.capas.do_catalogo([self.jogo("_jogo_2-b")])), ["_jogo_2-b"])

    def test_codigo_que_saiu_do_pc_leva_a_foto_junto(self):
        obra = self.obra("bochino693-car-beta", "a" * 12, self.KIDS)
        self.assertIn("speed-kids", self.capas.do_catalogo([self.jogo()]))
        __import__("shutil").rmtree(obra)
        self.assertEqual(self.capas.do_catalogo([self.jogo()]), {})
        self.assertIsNone(self.capas.de([self.jogo()], "speed-kids"))
        self.assertEqual(self.capas._achadas, {})                    # a memória não guarda commit que saiu

    def test_pasta_obras_que_nao_existe(self):
        __import__("shutil").rmtree(self.pastas.obras)
        self.assertEqual(self.capas.do_catalogo([self.jogo()]), {})
        self.assertEqual(self.capas.sem_foto([self.jogo()]), [])


class TestCapasDoPrograma(unittest.TestCase):
    def test_as_capas_que_vem_no_programa(self):
        slugs = capas_do_programa()
        self.assertIn("strike-kids", slugs)
        self.assertIn("hit-music", slugs)
        self.assertNotIn("speed-kids", slugs)      # jogo que entrou pelo GitHub: a foto vem do código dele

    def test_a_tela_e_o_programa_falam_das_mesmas_capas(self):
        """A lista de capas da tela (app.js) é a dos arquivos que vêm no programa: nem a mais, nem a menos.

        (Se a tela achasse que um jogo tem capa no programa e o arquivo não existisse, ele ficaria sem foto.)"""
        script = (Path(capas.__file__).resolve().parent / "web" / "app.js").read_text(encoding="utf-8")
        lista = re.search(r"const CAPAS = new Set\(\[(.*?)\]\)", script, re.S)
        self.assertIsNotNone(lista)
        self.assertEqual(set(re.findall(r'"([a-z0-9-]+)"', lista.group(1))), capas_do_programa())


if __name__ == "__main__":
    unittest.main()
