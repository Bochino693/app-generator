"""A trava padrão que o Gerador coloca em todo jogo, e o preset que ele cria quando o jogo não traz."""
import re
import unittest

from ajuda import CasoComPasta, fixture
from lsgerador import trava
from lsgerador.presets import (PRESET_AUTOMATICO, Presets, aplicar_montagem, garantir_preset,
                               pacote_android)
from lsgerador.util import ErroGerador

LINHA = 'Licenca="*res://autoload/Licenca.gd"'


class TestAutoload(unittest.TestCase):
    def test_sem_secao_autoload_cria_no_fim(self):
        novo = trava.com_autoload('config_version=4\n\n[application]\n\nconfig/name="X"\n')
        self.assertTrue(novo.endswith(f"[autoload]\n\n{LINHA}\n"))
        self.assertIn('config/name="X"\n\n[autoload]', novo)

    def test_com_autoloads_entra_em_primeiro(self):
        texto = '[application]\n\nx=1\n\n[autoload]\n\nGame="*res://game.gd"\nSom="*res://som.gd"\n\n[display]\n\ny=2\n'
        novo = trava.com_autoload(texto)
        self.assertIn(f'[autoload]\n\n{LINHA}\nGame="*res://game.gd"\nSom="*res://som.gd"\n\n[display]', novo)
        self.assertEqual(novo.replace(LINHA + "\n", ""), texto)  # só essa linha entrou

    def test_secao_autoload_vazia_no_fim(self):
        novo = trava.com_autoload("[application]\n\nx=1\n\n[autoload]\n")
        self.assertIn(f"[autoload]\n\n{LINHA}", novo.replace("[autoload]\n" + LINHA, "[autoload]\n\n" + LINHA))
        self.assertEqual(novo.count(LINHA), 1)

    def test_quebra_de_linha_do_windows_e_mantida(self):
        novo = trava.com_autoload('[application]\r\n\r\nx=1\r\n\r\n[autoload]\r\n\r\nGame="*res://g.gd"\r\n')
        self.assertIn(f'[autoload]\r\n\r\n{LINHA}\r\nGame=', novo)
        self.assertNotRegex(novo, r"(?<!\r)\n")

    def test_ja_registrada_nao_mexe(self):
        texto = f"[autoload]\n\n{LINHA}\n"
        self.assertEqual(trava.com_autoload(texto), texto)


class TestModelos(unittest.TestCase):
    def test_os_dois_modelos_existem_e_levam_o_nome_do_jogo(self):
        for motor, marca in (("3.6", "PAUSE_MODE_PROCESS"), ("4.6.1", "PROCESS_MODE_ALWAYS")):
            with self.subTest(motor=motor):
                texto = trava.texto_da_trava(motor, "Galáxia X")
                self.assertTrue(texto.startswith("extends Node"))
                self.assertIn('const JOGO := "Galáxia X"', texto)
                self.assertNotIn("__JOGO__", texto)
                self.assertIn(marca, texto)                       # é o modelo do motor certo
                self.assertIn('"res://licenca_local.gd"', texto)   # lê o hash que o Gerador grava
                self.assertIn("HASH_SHA256", texto)
                self.assertNotRegex(texto, r"https?://")           # 100% offline: nenhuma chamada de rede
                self.assertNotIn("HTTPRequest", texto)

    def test_a_trava_padrao_nao_tem_atalho_nenhum(self):
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                texto = trava.texto_da_trava(motor, "Jogo")
                codigo = "\n".join(l for l in texto.splitlines() if not l.strip().startswith("#"))
                # nem "se for o editor", nem marca de exportação, nem argumento de linha de comando:
                # uma marca escrita no preset ("editor") se passaria pelo editor dentro do jogo pronto
                for proibido in ("has_feature", "is_debug_build", "get_cmdline", "sem_ativador"):
                    self.assertFalse(proibido in codigo, f"o modelo da trava usa {proibido}")
                # só dois caminhos soltam o jogo: o comprovante DESTE aparelho e o serial certo
                self.assertEqual(len(re.findall(r"(?m)^\s+_liberar\(\)$", codigo)), 2)
                self.assertEqual(codigo.count("paused = false"), 1)       # e só o _liberar despausa
                self.assertIn("get_tree().paused = true", codigo)

    def test_nome_esquisito_nao_quebra_o_script(self):
        texto = trava.texto_da_trava("3.6", 'Jogo "Top"\\\n\tdo Zé' + "x" * 200)
        linha = re.search(r'(?m)^const JOGO := "(.*)"$', texto).group(1)
        self.assertEqual(linha, ("Jogo Top do Zé" + "x" * 200)[:80])
        self.assertIn('const JOGO := "Jogo"', trava.texto_da_trava("4.6.1", ' "" '))


class TestSituacaoEDesfazer(CasoComPasta):
    def projeto(self, **arquivos):
        proj = self.tmp / "proj"
        proj.mkdir(exist_ok=True)
        for nome, conteudo in arquivos.items():
            alvo = proj / nome
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_text(conteudo, encoding="utf-8", newline="")
        return proj

    def test_situacoes(self):
        com = f"[autoload]\n\n{LINHA}\n"
        casos = [
            ("nenhuma", {"project.godot": "config_version=4\n"}),
            ("nenhuma", {"project.godot": "config_version=4\n", "licenca_local.gd": "x"}),
            ("propria", {"project.godot": com, "autoload/Licenca.gd": "extends Node\n", "licenca_local.gd": "x"}),
            ("incompleta", {"project.godot": com}),                                         # só o registro
            ("incompleta", {"project.godot": com, "autoload/Licenca.gd": "extends Node\n"}),  # falta o embutido
            ("incompleta", {"project.godot": "config_version=4\n", "autoload/Licenca.gd": "extends Node\n"}),
            ("incompleta", {"project.godot": '[autoload]\n\nLicenca="*res://outra/Trava.gd"\n'}),  # outra "Licenca"
        ]
        for i, (esperado, arquivos) in enumerate(casos):
            with self.subTest(caso=i):
                self.tmp = self.tmp / f"c{i}"
                self.tmp.mkdir()
                self.assertEqual(trava.situacao(self.projeto(**arquivos)), esperado)
                self.tmp = self.tmp.parent

    def test_por_e_desfazer_deixa_o_projeto_como_veio(self):
        original = 'config_version=5\r\n\r\n[autoload]\r\n\r\nGame="*res://g.gd"\r\n'
        proj = self.projeto(**{"project.godot": original, "g.gd": "extends Node\n"})
        posta = trava.por(proj, "4.6.1", "Galáxia X")
        self.assertEqual(trava.situacao(proj), "incompleta")  # falta só o licenca_local.gd, que é do montar.py
        self.assertIn('const JOGO := "Galáxia X"', (proj / "autoload" / "Licenca.gd").read_text(encoding="utf-8"))
        self.assertIn(LINHA, (proj / "project.godot").read_text(encoding="utf-8"))
        (proj / "autoload" / "Licenca.gd.uid").write_text("uid://abc\n")   # o Godot 4 cria isto ao exportar
        posta.desfazer()
        self.assertEqual((proj / "project.godot").read_bytes(), original.encode())
        self.assertFalse((proj / "autoload").exists())
        self.assertEqual(sorted(p.name for p in proj.iterdir()), ["g.gd", "project.godot"])
        posta.desfazer()  # de novo não estraga nada
        self.assertEqual(trava.situacao(proj), "nenhuma")

    # ------------------------------------------------------------ tirar (montagem SEM TRAVA)
    def test_sem_autoload_tira_so_a_licenca(self):
        texto = 'config_version=4\r\n\r\n[autoload]\r\n\r\n' + LINHA + '\r\nSom="*res://som.gd"\r\n\r\n[input]\r\n'
        novo = trava.sem_autoload(texto)
        self.assertEqual(novo, 'config_version=4\r\n\r\n[autoload]\r\n\r\nSom="*res://som.gd"\r\n\r\n[input]\r\n')
        self.assertEqual(trava.sem_autoload(novo), novo)
        # qualquer autoload chamado "Licenca" sai, aponte para onde apontar; fora da seção ninguém mexe
        outro = '[application]\n\nLicenca="x"\n\n[autoload]\n\nLicenca="*res://outra/Trava.gd"\n'
        self.assertEqual(trava.sem_autoload(outro), '[application]\n\nLicenca="x"\n\n[autoload]\n\n')
        self.assertEqual(trava.sem_autoload("config_version=4\n"), "config_version=4\n")

    def test_tirar_e_desfazer_deixa_o_projeto_como_veio(self):
        original = f'config_version=5\n\n[autoload]\n\n{LINHA}\nGame="*res://g.gd"\n'
        arquivos = {"project.godot": original, "g.gd": "extends Node\n", "autoload/Licenca.gd": "extends Node\n# a do jogo\n",
                    "autoload/Licenca.gd.uid": "uid://trava\n", "licenca_local.gd": "extends RefCounted\n",
                    "licenca_local.gd.uid": "uid://lic\n"}
        proj = self.projeto(**arquivos)
        self.assertEqual(trava.situacao(proj), "propria")
        posta = trava.tirar(proj)
        self.assertEqual(trava.situacao(proj), "nenhuma")
        self.assertNotIn("Licenca", (proj / "project.godot").read_text(encoding="utf-8"))
        self.assertIn('Game="*res://g.gd"', (proj / "project.godot").read_text(encoding="utf-8"))
        self.assertEqual(sorted(p.name for p in proj.rglob("*") if p.is_file()), ["g.gd", "project.godot"])
        posta.desfazer()
        for nome, conteudo in arquivos.items():
            self.assertEqual((proj / nome).read_text(encoding="utf-8"), conteudo, nome)
        self.assertEqual(trava.situacao(proj), "propria")
        posta.desfazer()  # de novo não estraga nada
        self.assertEqual(trava.situacao(proj), "propria")

    def test_tirar_em_jogo_sem_trava_nao_mexe_em_nada(self):
        proj = self.projeto(**{"project.godot": "config_version=4\n", "g.gd": "extends Node\n"})
        antes = (proj / "project.godot").stat().st_mtime_ns
        posta = trava.tirar(proj)
        self.assertEqual((proj / "project.godot").stat().st_mtime_ns, antes)
        posta.desfazer()
        self.assertEqual(sorted(p.name for p in proj.iterdir()), ["g.gd", "project.godot"])

    def test_tirar_sem_project_godot_da_erro_claro(self):
        proj = self.projeto(**{"g.gd": "extends Node\n"})
        with self.assertRaisesRegex(ErroGerador, "tirar a trava"):
            trava.tirar(proj)

    def test_desfazer_nao_apaga_pasta_autoload_que_ja_era_do_jogo(self):
        proj = self.projeto(**{"project.godot": "config_version=4\n", "autoload/Som.gd": "extends Node\n"})
        posta = trava.por(proj, "3.6", "Jogo")
        posta.desfazer()
        self.assertEqual([p.name for p in (proj / "autoload").iterdir()], ["Som.gd"])

    def test_project_godot_ilegivel_da_erro_claro_e_nao_deixa_resto(self):
        proj = self.projeto(**{"g.gd": "extends Node\n"})
        with self.assertRaisesRegex(ErroGerador, "trava de licença"):
            trava.por(proj, "3.6", "Jogo")
        self.assertFalse((proj / "autoload").exists())


class TestPresetAutomatico(unittest.TestCase):
    def test_pacote_android(self):
        self.assertEqual(pacote_android("galaxia-x"), "com.lazersport.galaxiax")
        self.assertEqual(pacote_android("Turbo Turminha!"), "com.lazersport.turboturminha")
        self.assertEqual(pacote_android("3d-pinball"), "com.lazersport.jogo3dpinball")  # não pode começar com número
        self.assertEqual(pacote_android("---"), "com.lazersport.jogo")

    def test_cria_do_zero_para_cada_motor_e_plataforma(self):
        for motor in ("3.6", "4.6.1"):
            for plataforma, no_godot in (("android", "Android"), ("windows", "Windows Desktop")):
                with self.subTest(motor=motor, plataforma=plataforma):
                    nome = PRESET_AUTOMATICO[plataforma]
                    texto = garantir_preset("", nome=nome, motor=motor, plataforma=plataforma,
                                            pacote=pacote_android("galaxia-x"))
                    self.assertEqual(Presets(texto).presets(), [(0, nome, no_godot)])
                    self.assertEqual(garantir_preset(None, nome=nome, motor=motor, plataforma=plataforma,
                                                     pacote=pacote_android("galaxia-x")), texto)
                    if plataforma == "android":
                        self.assertIn('package/unique_name="com.lazersport.galaxiax"', texto)
                        self.assertIn("architectures/arm64-v8a=true", texto)
                    else:
                        self.assertIn("binary_format/embed_pck=true", texto)  # um arquivo só: o .exe
                    # e a montagem consegue ligar a criptografia nele
                    montado = aplicar_montagem(texto, preset=nome, motor=motor, plataforma=plataforma, cripto=True,
                                               chave="ab" * 32, template=__import__("pathlib").Path("/t/tpl"))
                    self.assertIn('custom_template/release="/t/tpl"', montado)

    def test_acrescenta_sem_mexer_nos_presets_do_jogo(self):
        original = fixture("presets_beta7_461.cfg")
        antes = Presets(original).presets()
        texto = garantir_preset(original, nome="Gerador - Windows", motor="4.6.1", plataforma="windows")
        self.assertTrue(texto.startswith(original.rstrip("\n")))
        depois = Presets(texto).presets()
        self.assertEqual(depois[:-1], antes)
        self.assertEqual(depois[-1], (max(i for i, _, _ in antes) + 1, "Gerador - Windows", "Windows Desktop"))
        # pedir de novo não duplica
        self.assertEqual(garantir_preset(texto, nome="Gerador - Windows", motor="4.6.1", plataforma="windows"), texto)

    def test_plataforma_desconhecida(self):
        with self.assertRaisesRegex(ErroGerador, "Plataforma desconhecida"):
            garantir_preset("", nome="X", motor="3.6", plataforma="linux")


if __name__ == "__main__":
    unittest.main()
