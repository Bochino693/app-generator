"""O núcleo entregando a foto de cada jogo para a tela: só com login, só o que saiu do código baixado."""
from ajuda import arquivos_de_jogo, fixture, zip_github
from test_capas import projeto_godot, png
from test_diagramas import criar
from test_nucleo import SHA, CasoNucleo

from lsgerador.fonte import MARCA_OK, nome_da_obra

AVISO = "não traz foto para a tela do Gerador"


class TestFotoDoJogoNoNucleo(CasoNucleo):
    def obra(self, arquivos, sha=SHA):
        pasta = criar(self.pastas.obras / nome_da_obra("Bochino693/grid-blast", sha), arquivos)
        (pasta / MARCA_OK).write_text("x", encoding="utf-8")
        return pasta

    def com_icone(self):
        return self.obra({"project.godot": projeto_godot("icon.png"), "icon.png": png(256, 256),
                          "capa.png": png(960, 540)})

    @staticmethod
    def do_estado(n, slug="grid-blast"):
        return next(j for j in n.estado()["jogos"] if j["slug"] == slug)["capa"]

    def test_sem_login_nao_ha_foto(self):
        self.com_icone()
        n = self.nucleo()
        n.iniciar()
        self.assertEqual(n.estado()["jogos"], [])
        self.assertIsNone(n.capa_do_jogo("grid-blast"))

    def test_jogo_que_ainda_nao_baixou_fica_com_as_iniciais(self):
        n = self.logado()
        self.assertEqual(self.do_estado(n), "")
        self.assertIsNone(n.capa_do_jogo("grid-blast"))

    def test_jogo_baixado_leva_a_foto_para_a_tela(self):
        self.com_icone()
        n = self.logado()
        self.assertRegex(self.do_estado(n), r"^[0-9a-f]{16}$")
        self.assertEqual(self.do_estado(n, "sem-nada"), "")          # jogo sem versão cadastrada: sem foto
        arquivo, tipo = n.capa_do_jogo("grid-blast")
        self.assertEqual((arquivo.name, tipo), ("icon.png", "image/png"))
        self.assertEqual(arquivo.read_bytes(), png(256, 256))
        for chute in ("sem-nada", "outro", "../config.json", "", None):
            self.assertIsNone(n.capa_do_jogo(chute), chute)

    def test_depois_de_sair_a_foto_nao_e_mais_entregue(self):
        self.com_icone()
        n = self.logado()
        self.assertIsNotNone(n.capa_do_jogo("grid-blast"))
        self.assertTrue(n.sair()["ok"])
        self.assertIsNone(n.capa_do_jogo("grid-blast"))


class TestFotoChegaNaConferencia(CasoNucleo):
    """A foto vem junto com o código: baixou o jogo, a tela ganha a foto; mudou no GitHub, muda aqui."""

    def setUp(self):
        super().setUp()
        self.mundo["commits"] = "auto"

    def publicar(self, extras, sha=None):
        arquivos = arquivos_de_jogo(motor="3.6")
        arquivos["export_presets.cfg"] = fixture("presets_grid_blast_36.cfg")
        arquivos["project.godot"] = arquivos["project.godot"] + '\n[application]\n\nconfig/icon="res://icon.png"\n'
        arquivos.update(extras)
        self.mundo["zip"] = zip_github(self.tmp / f"fonte-{len(extras)}-{sha or 'a'}.zip", arquivos)
        for site in self.mundo["sites"]:
            site.zip_fonte = self.mundo["zip"]
        if sha:
            self.mundo["sha"] = sha

    def conferir(self, n):
        antes = n.sync["n"]
        self.assertTrue(n.sincronizar(forcar=True)["ok"])
        self.esperar(lambda: not n.sync["ativo"] and n.sync["n"] > antes, o_que="a conferência terminar")

    @staticmethod
    def do_estado(n):
        return next(j for j in n.estado()["jogos"] if j["slug"] == "grid-blast")["capa"]

    def avisos(self, n):
        return [linha for linha in n.linhas_do_log() if AVISO in linha]

    def test_a_foto_aparece_quando_o_codigo_chega_e_troca_com_o_commit(self):
        self.publicar({"icon.png": png(256, 256)})
        n = self.logado()
        self.assertEqual(self.do_estado(n), "")
        self.conferir(n)
        primeira = self.do_estado(n)
        self.assertRegex(primeira, r"^[0-9a-f]{16}$")
        self.assertEqual(n.capa_do_jogo("grid-blast")[0].read_bytes(), png(256, 256))
        self.assertEqual(self.avisos(n), [])
        # arte nova no GitHub: a tela recebe outra marca e a foto nova
        self.publicar({"icon.png": png(512, 512)}, sha="b" * 40)
        self.conferir(n)
        self.assertNotEqual(self.do_estado(n), primeira)
        self.assertEqual(n.capa_do_jogo("grid-blast")[0].read_bytes(), png(512, 512))

    def test_a_procura_da_foto_acontece_antes_de_a_conferencia_terminar(self):
        """Depois de "ativo=False" não pode sobrar trabalho: quem pede outra conferência em seguida é atendido.

        (No Windows, olhar a pasta dos jogos depois de encerrar fazia o pedido seguinte cair no "já estou
        conferindo" sem conferir nada.)"""
        n = self.logado()
        visto = []
        original = n._capas.sem_foto

        def espiar(jogos):
            visto.append(n.sync["ativo"])
            return original(jogos)

        n._capas.sem_foto = espiar
        self.conferir(n)
        self.assertEqual(visto, [True])

    def test_problema_na_foto_nao_para_a_conferencia_nem_a_tela(self):
        n = self.logado()

        def quebra(_jogos):
            raise RuntimeError("disco esquisito")

        n._capas.sem_foto = quebra
        n._capas.do_catalogo = quebra
        self.conferir(n)                                    # termina normalmente
        self.assertEqual(n.sync["baixados"], ["GRID BLAST"])
        self.assertEqual(self.do_estado(n), "")             # a tela continua de pé, com as iniciais
        self.do_estado(n)
        falhas = [linha for linha in n.linhas_do_log() if "Não consegui procurar as fotos" in linha]
        self.assertEqual(len(falhas), 1)                    # avisa uma vez, não a cada desenho da tela
        self.assertIn("disco esquisito", falhas[0])

    def test_jogo_sem_arte_avisa_uma_vez_como_dar_foto_a_ele(self):
        n = self.logado()                       # o jogo de teste não traz imagem nenhuma
        self.conferir(n)
        self.assertEqual(self.do_estado(n), "")
        avisos = self.avisos(n)
        self.assertEqual(len(avisos), 1)
        self.assertIn("“GRID BLAST”", avisos[0])
        self.assertIn("capa.png", avisos[0])
        self.conferir(n)
        self.assertEqual(len(self.avisos(n)), 1)            # não repete a cada conferência
        # o dono pôs a arte no repositório: a foto aparece sozinha na conferência seguinte
        self.publicar({"capa.png": png(600, 600)}, sha="c" * 40)
        self.conferir(n)
        self.assertRegex(self.do_estado(n), r"^[0-9a-f]{16}$")
        self.assertEqual(n.capa_do_jogo("grid-blast")[0].name, "capa.png")
