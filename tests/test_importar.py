"""As imagens e os sons do jogo: o que falta converter, o avanço e o que se aproveita de uma versão para a outra."""
import tempfile
import unittest
from pathlib import Path

import ajuda  # noqa: F401  (põe o Gerador no caminho dos módulos)
from lsgerador import importar

CABECALHO = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR"


def png(lado: int, resto: bytes = b"") -> bytes:
    return CABECALHO + lado.to_bytes(4, "big") * 2 + b"\x08\x06\0\0\0" + resto


def texto_import(nome: str, *, video=True, qualidade="1.0", feitos=("s3tc", "etc"), pasta="arte"):
    base = f"res://.import/{nome}-{'a' * 32}"
    if not video:
        return (f'[remap]\n\nimporter="wav"\ntype="AudioStreamSample"\npath="{base}.sample"\n\n[deps]\n\n'
                f'source_file="res://{pasta}/{nome}"\ndest_files=[ "{base}.sample" ]\n\n[params]\n\nforce/mono=false\n')
    lista = ", ".join(f'"{base}.{f}.stex"' for f in feitos)
    formatos = ", ".join(f'"{f}"' for f in feitos)
    return (f'[remap]\n\nimporter="texture"\ntype="StreamTexture"\n'
            + "".join(f'path.{f}="{base}.{f}.stex"\n' for f in feitos)
            + f'metadata={{\n"imported_formats": [ {formatos} ],\n"vram_texture": true\n}}\n\n[deps]\n\n'
              f'source_file="res://{pasta}/{nome}"\ndest_files=[ {lista} ]\n\n[params]\n\n'
              f'compress/mode=2\ncompress/lossy_quality={qualidade}\n')


class CasoImportar(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.obras = Path(self._tmp.name)
        self.obra = self.jogo("jogo-" + "a" * 12)

    def jogo(self, nome):
        p = self.obras / nome
        (p / "arte").mkdir(parents=True)
        (p / "project.godot").write_text("config_version=4\n\n[rendering]\n\nvram_compression/import_etc=true\n"
                                         "vram_compression/import_etc2=false\n", encoding="utf-8")
        (p / "arte/fundo.png").write_bytes(png(4096))
        (p / "arte/fundo.png.import").write_text(texto_import("fundo.png"), encoding="utf-8")
        (p / "arte/som.wav").write_bytes(b"RIFF" + b"\0" * 60)
        (p / "arte/som.wav.import").write_text(texto_import("som.wav", video=False), encoding="utf-8")
        return p

    @staticmethod
    def converter(projeto, *so):
        """Faz o que o Godot faz: escreve os convertidos e a conferência (.md5) ao lado."""
        (projeto / ".import").mkdir(exist_ok=True)
        for r in importar.recursos(projeto):
            if so and r.arquivo.name not in so:
                continue
            for d in r.destinos:
                d.write_bytes(b"convertido de " + r.arquivo.read_bytes()[-8:])
            (projeto / ".import" / f"{r.arquivo.name}-{'a' * 32}.md5").write_text("source_md5=\"x\"\n")


class TestPendentes(CasoImportar):
    def test_pasta_nova_falta_tudo_e_depois_de_converter_nada(self):
        self.assertEqual(sorted(r.arquivo.name for r in importar.pendentes(self.obra)), ["fundo.png", "som.wav"])
        self.converter(self.obra)
        self.assertEqual(importar.pendentes(self.obra), [])

    def test_conversao_interrompida_nao_conta_como_pronta(self):
        # a pasta .import já existe (era só isso que se olhava até a 2.1.8), mas falta quase tudo
        self.converter(self.obra, "som.wav")
        self.assertEqual([r.arquivo.name for r in importar.pendentes(self.obra)], ["fundo.png"])

    def test_formato_ligado_que_falta_na_imagem_conta_como_pendente(self):
        (self.obra / "arte/fundo.png.import").write_text(texto_import("fundo.png", feitos=("s3tc",)))
        self.converter(self.obra)
        self.assertEqual(importar.pendentes(self.obra, {"s3tc"}), [])
        self.assertEqual([r.arquivo.name for r in importar.pendentes(self.obra, {"s3tc", "etc"})], ["fundo.png"])

    def test_o_que_o_godot_ignora_nao_entra_na_conta(self):
        (self.obra / "ferramentas").mkdir()
        (self.obra / "ferramentas/.gdignore").write_text("")
        (self.obra / "ferramentas/rascunho.png").write_bytes(png(64))
        (self.obra / "arte/apagado.png.import").write_text(texto_import("apagado.png"))
        (self.obra / "arte/fica.png").write_bytes(png(64))
        (self.obra / "arte/fica.png.import").write_text('[remap]\n\nimporter="keep"\n')
        self.assertEqual(sorted(r.arquivo.name for r in importar.recursos(self.obra)), ["fundo.png", "som.wav"])

    def test_recurso_novo_sem_import_tambem_conta(self):
        (self.obra / "arte/novo.png").write_bytes(png(64))
        self.assertIn("novo.png", [r.arquivo.name for r in importar.pendentes(self.obra)])

    def test_o_avanco_anda_pelo_peso_e_termina(self):
        olho = importar.Acompanhar(self.obra)
        self.assertEqual((olho.feitos, olho.total, olho.terminou), (0, 2, False))
        self.assertEqual(olho.maior, "fundo.png")
        self.converter(self.obra, "som.wav")
        self.assertTrue(olho.atualizar())
        self.assertLess(olho.peso_feito, olho.peso_total / 10)      # o som não é metade do trabalho
        self.assertFalse(olho.atualizar())
        self.converter(self.obra)
        self.assertTrue(olho.atualizar())
        self.assertTrue(olho.terminou)
        self.assertEqual(olho.peso_feito, olho.peso_total)


class TestFormatos(CasoImportar):
    def test_formatos_que_o_projeto_liga(self):
        self.assertEqual(importar.formatos_ligados(self.obra, "3.6"), {"s3tc", "etc"})
        self.assertEqual(importar.formatos_ligados(self.obra, "4.6.1"), set())
        (self.obra / "project.godot").write_text("config_version=4\n")
        self.assertEqual(importar.formatos_ligados(self.obra, "3.6"), {"s3tc", "etc2"})     # o padrão do Godot

    def _aplicar(self, texto):
        (self.obra / "project.godot").write_bytes(texto)
        novo = importar.so_para_windows(self.obra)
        (self.obra / "project.godot").write_bytes(novo.encode("utf-8"))
        self.assertEqual(importar.formatos_ligados(self.obra, "3.6"), {"s3tc"})
        self.assertIsNone(importar.so_para_windows(self.obra))      # já está como deve
        return novo

    def test_o_exe_pede_so_o_formato_do_windows(self):
        antes = b"config_version=4\n\n[rendering]\n\nvram_compression/import_etc=true\nquality/a=1\n\n[z]\n\nb=2\n"
        novo = self._aplicar(antes)
        self.assertIn("quality/a=1", novo)
        self.assertIn("[z]\n\nb=2", novo)
        self.assertEqual(novo.count("import_etc="), 1)

    def test_project_godot_do_windows_e_sem_a_secao(self):
        novo = self._aplicar(b"config_version=4\r\n\r\n[rendering]\r\n\r\nvram_compression/import_etc=true\r\n")
        self.assertNotIn("\n", novo.replace("\r\n", ""))
        self._aplicar(b"config_version=4\n\n[application]\n\nconfig/name=\"X\"\n")

    def test_formato_da_tv_box_ja_pronto_continua_ligado(self):
        self.converter(self.obra)
        self.assertIsNone(importar.so_para_windows(self.obra))

    def test_qualidade_no_maximo_0_8_so_no_que_falta_converter(self):
        arq = self.obra / "arte/fundo.png.import"
        self.assertEqual(importar.limitar_qualidade(self.obra), 1)
        self.assertIn("compress/lossy_quality=0.8\n", arq.read_text())
        self.assertEqual(importar.limitar_qualidade(self.obra), 0)
        for texto in (texto_import("fundo.png", qualidade="0.7"),
                      texto_import("fundo.png").replace("compress/mode=2", "compress/mode=0")):
            arq.write_text(texto)
            self.assertEqual(importar.limitar_qualidade(self.obra), 0)
            self.assertEqual(arq.read_text(), texto)
        arq.write_text(texto_import("fundo.png"))
        self.converter(self.obra)
        self.assertEqual(importar.limitar_qualidade(self.obra), 0)      # já convertido: não refaz


class TestDentroDoArquivo(CasoImportar):
    def test_recurso_prometido_que_nao_foi_no_pacote(self):
        nomes = ["arte/fundo.png.import", "arte/som.wav.import", f".import/som.wav-{'a' * 32}.sample"]
        self.assertEqual(importar.fora_do_arquivo(self.obra, nomes), ["arte/fundo.png"])
        self.assertEqual(importar.fora_do_arquivo(self.obra, nomes + [f".import/fundo.png-{'a' * 32}.etc.stex"]), [])

    def test_o_que_o_jogo_deixa_de_fora_nao_e_falta(self):
        self.assertEqual(importar.fora_do_arquivo(self.obra, ["project.binary"]), [])


class TestAproveitar(CasoImportar):
    def test_so_o_que_mudou_e_convertido_de_novo(self):
        importar.anotar(self.obra)
        self.converter(self.obra)
        nova = self.jogo("jogo-" + "b" * 12)
        (nova / "arte/som.wav").write_bytes(b"RIFF" + b"\1" * 60)       # este mudou
        importar.anotar(nova)
        self.assertEqual(importar.aproveitar(nova, [self.obra]), 1)
        self.assertEqual([r.arquivo.name for r in importar.pendentes(nova)], ["som.wav"])
        self.assertTrue((nova / f".import/fundo.png-{'a' * 32}.md5").exists())

    def test_import_que_mudou_nao_aproveita(self):
        importar.anotar(self.obra)
        self.converter(self.obra)
        nova = self.jogo("jogo-" + "b" * 12)
        (nova / "arte/fundo.png.import").write_text(texto_import("fundo.png", qualidade="0.5"))
        importar.anotar(nova)
        importar.aproveitar(nova, [self.obra])
        self.assertIn("fundo.png", [r.arquivo.name for r in importar.pendentes(nova)])

    def test_a_qualidade_mexida_pelo_gerador_nao_atrapalha(self):
        importar.anotar(self.obra)
        importar.limitar_qualidade(self.obra)
        self.converter(self.obra)
        nova = self.jogo("jogo-" + "b" * 12)
        importar.anotar(nova)
        self.assertEqual(importar.aproveitar(nova, [self.obra]), 2)

    def test_sem_anotacao_ou_convertido_pela_metade_nada_e_aproveitado(self):
        self.converter(self.obra)
        nova = self.jogo("jogo-" + "b" * 12)
        importar.anotar(nova)
        self.assertEqual(importar.aproveitar(nova, [self.obra]), 0)
        importar.anotar(self.obra)
        (self.obra / f".import/fundo.png-{'a' * 32}.etc.stex").unlink()
        self.assertEqual(importar.aproveitar(nova, [self.obra]), 1)

    def test_a_anotacao_nao_fica_dentro_do_jogo_e_some_com_ele(self):
        importar.anotar(self.obra)
        self.assertEqual([p for p in self.obra.rglob("*.json")], [])
        nova = self.jogo("jogo-" + "b" * 12)
        import shutil
        shutil.rmtree(self.obra)
        importar.anotar(nova)
        self.assertEqual([p.stem for p in (self.obras / ".recursos").glob("*.json")], [nova.name])


if __name__ == "__main__":
    unittest.main()
