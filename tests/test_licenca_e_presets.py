import hashlib
import re
import unittest

import ajuda  # noqa: F401  (põe o lsgerador no caminho)
from ajuda import CHAVE, fixture
from lsgerador.compilar import compilar_template, digital_da_chave
from lsgerador.ferramentas import versoes_gradle
from lsgerador.licenca import conteudo_licenca_local, eh_placeholder, hash_serial, normalizar, novo_sal, validar
from lsgerador.presets import FILTROS_GODOT4, Presets, aplicar_montagem
from lsgerador.util import ErroGerador


class TestLicenca(unittest.TestCase):
    def test_normalizar_e_validar(self):
        self.assertEqual(normalizar("  abcd-efgh jklm-npqr "), "ABCDEFGHJKLMNPQR")
        self.assertEqual(validar("abcd-efgh-jklm-npqr"), "ABCDEFGHJKLMNPQR")
        for ruim in ("", "ABC", "ABCD-EFGH-JKLM-NPQ!", "ABCD-EFGH-JKLM-NPQRS"):
            with self.assertRaises(ErroGerador):
                validar(ruim)

    def test_hash_igual_ao_do_jogo(self):
        # Licenca.gd: sha256(sal + ":" + serial normalizado), hex minúsculo
        sal = "00112233445566778899aabbccddeeff"
        esperado = hashlib.sha256(f"{sal}:ABCDEFGHJKLMNPQR".encode()).hexdigest()
        self.assertEqual(hash_serial("abcd-efgh-jklm-npqr", sal), esperado)
        self.assertEqual(hash_serial("ABCDEFGHJKLMNPQR", sal), esperado)
        self.assertNotEqual(hash_serial("ABCDEFGHJKLMNPQR", "f" * 32), esperado)

    def test_sal_novo_a_cada_vez(self):
        a, b = novo_sal(), novo_sal()
        self.assertNotEqual(a, b)
        self.assertRegex(a, r"^[0-9a-f]{32}$")

    def test_arquivo_licenca_local(self):
        sal = novo_sal()
        h = hash_serial("ABCDEFGHJKLMNPQR", sal)
        g3 = conteudo_licenca_local("3.6", h, sal)
        g4 = conteudo_licenca_local("4.6.1", h, sal)
        self.assertTrue(g3.startswith("extends Reference\n"))
        self.assertTrue(g4.startswith("extends RefCounted\n"))
        for texto in (g3, g4):
            self.assertIn(f'func hash_serial() -> String: return "{h}"', texto)
            self.assertIn(f'func salt() -> String: return "{sal}"', texto)
            self.assertNotIn("ABCDEFGHJKLMNPQR", texto)  # o serial nunca entra no jogo
            self.assertFalse(eh_placeholder(texto))
        with self.assertRaises(ValueError):
            conteudo_licenca_local("4.6.1", "xyz", sal)

    def test_os_jogos_tem_placeholder(self):
        self.assertTrue(eh_placeholder(fixture("licenca_local_36.gd")))
        self.assertTrue(eh_placeholder(fixture("licenca_local_461.gd")))


class TestChave(unittest.TestCase):
    def test_digital(self):
        d = digital_da_chave(CHAVE)
        self.assertEqual(d, hashlib.sha256(("lazer-sport-gerador:" + CHAVE).encode()).hexdigest()[:16])
        self.assertEqual(d, digital_da_chave(CHAVE.upper()))

    def test_compilar_recusa_chave_ruim_antes_de_baixar_qualquer_coisa(self):
        for ruim in ("", "abc", "g" * 64):
            with self.assertRaises(ErroGerador):
                compilar_template(None, "3.6", "android", ruim)
        with self.assertRaises(ErroGerador):
            compilar_template(None, "9.9", "android", CHAVE)

    def test_versoes_gradle(self):
        g3 = ("ext.versions = [\n    androidGradlePlugin: '8.2.0',\n    compileSdk         : 34,\n"
              "    minSdk             : 19,\n    targetSdk          : 34,\n    buildTools         : '34.0.0',\n"
              "    kotlinVersion      : '1.9.20',\n    ndkVersion         : '23.2.8568313',\n]\n")
        self.assertEqual(versoes_gradle(g3), {"compileSdk": "34", "buildTools": "34.0.0", "ndk": "23.2.8568313"})
        g4 = ("ext.versions = [\n    compileSdk         : 35,\n    buildTools         : '35.0.1',\n"
              "    ndkVersion         : '28.1.13356709',\n]\n")
        self.assertEqual(versoes_gradle(g4), {"compileSdk": "35", "buildTools": "35.0.1", "ndk": "28.1.13356709"})
        with self.assertRaises(ErroGerador):
            versoes_gradle("nada aqui")


def _linhas_mudadas(antes, depois):
    a = set(antes.splitlines())
    b = set(depois.splitlines())
    return a - b, b - a


class TestPresets(unittest.TestCase):
    FIXTURES = ("presets_grid_blast_36.cfg", "presets_slam_36.cfg", "presets_beta7_461.cfg", "presets_hit_461.cfg")

    def test_ler_e_escrever_sem_mudar_nada(self):
        for nome in self.FIXTURES:
            texto = fixture(nome)
            self.assertEqual(Presets(texto).texto(), texto, nome)
            crlf = texto.replace("\n", "\r\n")
            self.assertEqual(Presets(crlf).texto(), crlf, nome)

    def test_lista_os_presets(self):
        self.assertEqual(Presets(fixture("presets_slam_36.cfg")).presets(),
                         [(0, "Android TV Box", "Android"), (1, "Linux/X11", "Linux/X11"),
                          (2, "Windows Desktop", "Windows Desktop")])
        self.assertEqual([p[1] for p in Presets(fixture("presets_beta7_461.cfg")).presets()],
                         ["Olho no Lance - Windows", "Android TV Box"])

    def test_texto_de_varias_linhas_nao_vira_chave(self):
        p = Presets(fixture("presets_hit_461.cfg"))
        script = p.valor("preset.0.options", "ssh_remote_deploy/run_script")
        self.assertIn("Expand-Archive", script)
        self.assertGreater(script.count("\n"), 2)
        # nenhuma "chave" inventada a partir de linha de dentro do texto
        chaves = [k for s, k, _, _ in p._entradas() if k]
        self.assertFalse(any(k.startswith(("$", "Register", "Start", "Remove")) for k in chaves))

    def test_godot3_android_criptografado(self):
        antes = fixture("presets_grid_blast_36.cfg")
        depois = aplicar_montagem(antes, preset="Android (TV Box)", motor="3.6", plataforma="android", cripto=True,
                                  chave=CHAVE, template="C:/LazerSport/gerador/templates/3.6/android_release.apk",
                                  template_so_arm=True, keystore="C:/LazerSport/gerador/ferramentas/a.keystore",
                                  keystore_usuario="lazersport", keystore_senha='s3nh"a')
        p = Presets(depois)
        self.assertEqual(p.valor("preset.0", "script_export_mode"), "2")
        self.assertEqual(p.valor("preset.0", "script_encryption_key"), f'"{CHAVE}"')
        o = "preset.0.options"
        self.assertEqual(p.valor(o, "custom_template/release"), '"C:/LazerSport/gerador/templates/3.6/android_release.apk"')
        self.assertEqual(p.valor(o, "custom_template/debug"), '""')
        self.assertEqual(p.valor(o, "keystore/release_user"), '"lazersport"')
        self.assertEqual(p.valor(o, "keystore/release_password"), '"s3nh\\"a"')
        self.assertEqual(p.valor(o, "architectures/x86"), "false")
        self.assertEqual(p.valor(o, "architectures/arm64-v8a"), "true")
        self.assertEqual(p.valor(o, "custom_build/use_custom_build"), "false")
        # só mudou o que precisava (mesma quantidade de linhas: tudo foi troca)
        sairam, entraram = _linhas_mudadas(antes, depois)
        self.assertEqual(len(antes.splitlines()), len(depois.splitlines()))
        self.assertTrue(all(re.match(r"(script_|custom_template/release|keystore/release)", s) for s in sairam), sairam)
        self.assertEqual(len(sairam), len(entraram))

    def test_godot3_sem_cripto_nao_liga_o_modo_2(self):
        depois = aplicar_montagem(fixture("presets_grid_blast_36.cfg"), preset="Android (TV Box)", motor="3.6",
                                  plataforma="android", cripto=False, template="x/android_release.apk")
        p = Presets(depois)
        self.assertEqual(p.valor("preset.0", "script_export_mode"), "1")
        self.assertEqual(p.valor("preset.0", "script_encryption_key"), '""')

    def test_godot3_windows(self):
        depois = aplicar_montagem(fixture("presets_slam_36.cfg"), preset="Windows Desktop", motor="3.6",
                                  plataforma="windows", cripto=True, chave=CHAVE, template="t/windows_64_release.exe")
        p = Presets(depois)
        self.assertEqual(p.valor("preset.2", "script_export_mode"), "2")
        self.assertEqual(p.valor("preset.2.options", "binary_format/embed_pck"), "true")
        self.assertEqual(p.valor("preset.2.options", "binary_format/64_bits"), "true")
        self.assertEqual(p.valor("preset.2.options", "custom_template/release"), '"t/windows_64_release.exe"')
        # os outros presets ficam como estavam
        self.assertEqual(p.valor("preset.0", "script_export_mode"), "1")
        self.assertEqual(p.valor("preset.1.options", "custom_template/release"), '""')

    def test_godot4_windows_chave_nunca_no_arquivo(self):
        antes = fixture("presets_hit_461.cfg")
        depois = aplicar_montagem(antes, preset="Windows Desktop", motor="4.6.1", plataforma="windows", cripto=True,
                                  chave=CHAVE, template="C:/t/windows_release_x86_64.exe")
        self.assertNotIn(CHAVE, depois)
        p = Presets(depois)
        self.assertEqual(p.valor("preset.0", "encrypt_pck"), "true")
        self.assertEqual(p.valor("preset.0", "encrypt_directory"), "true")
        self.assertEqual(p.valor("preset.0", "encryption_include_filters"), f'"{FILTROS_GODOT4}"')
        self.assertEqual(p.valor("preset.0", "script_export_mode"), "1")  # no Godot 4 não é criptografia
        self.assertEqual(p.valor("preset.0.options", "binary_format/architecture"), '"x86_64"')
        self.assertEqual(p.valor("preset.0.options", "codesign/enable"), "false")
        # o script de várias linhas continua inteiro
        self.assertEqual(Presets(depois).valor("preset.0.options", "ssh_remote_deploy/run_script"),
                         Presets(antes).valor("preset.0.options", "ssh_remote_deploy/run_script"))

    def test_godot4_android(self):
        depois = aplicar_montagem(fixture("presets_beta7_461.cfg"), preset="Android TV Box", motor="4.6.1",
                                  plataforma="android", cripto=True, chave=CHAVE, template="t/android_release.apk",
                                  template_so_arm=True, keystore="k.keystore", keystore_senha="x")
        self.assertNotIn(CHAVE, depois)
        p = Presets(depois)
        self.assertEqual(p.valor("preset.1", "encrypt_pck"), "true")
        self.assertEqual(p.valor("preset.1.options", "gradle_build/use_gradle_build"), "false")
        self.assertIsNone(p.valor("preset.1.options", "keystore/release"))  # Godot 4: vai por variável de ambiente
        self.assertEqual(p.valor("preset.0", "encrypt_pck"), "false")  # o preset de Windows não muda

    def test_chave_repetida_fica_uma_so(self):
        texto = '[preset.0]\n\nname="A"\nplatform="Android"\nscript_export_mode=1\nscript_export_mode=0\n\n[preset.0.options]\n\nx=1\n'
        depois = aplicar_montagem(texto, preset="A", motor="3.6", plataforma="android", cripto=True, chave=CHAVE,
                                  template="t.apk")
        self.assertEqual(depois.count("script_export_mode="), 1)
        self.assertIn("script_export_mode=2", depois)
        self.assertIn(f'script_encryption_key="{CHAVE}"', depois)
        self.assertIn('custom_template/release="t.apk"', depois)

    def test_secao_de_opcoes_que_falta_e_criada(self):
        texto = '[preset.0]\n\nname="A"\nplatform="Windows Desktop"\n'
        depois = aplicar_montagem(texto, preset="A", motor="4.6.1", plataforma="windows", cripto=False,
                                  template="t.exe")
        p = Presets(depois)
        self.assertIn("preset.0.options", p.secoes())
        self.assertEqual(p.valor("preset.0.options", "custom_template/release"), '"t.exe"')

    def test_erros_claros(self):
        texto = fixture("presets_grid_blast_36.cfg")
        with self.assertRaisesRegex(ErroGerador, "não existe"):
            aplicar_montagem(texto, preset="Nao existe", motor="3.6", plataforma="android", cripto=False, template="t")
        with self.assertRaisesRegex(ErroGerador, "Windows Desktop"):
            aplicar_montagem(texto, preset="Android (TV Box)", motor="3.6", plataforma="windows", cripto=False,
                             template="t")
        with self.assertRaisesRegex(ErroGerador, "inválida"):
            aplicar_montagem(texto, preset="Android (TV Box)", motor="3.6", plataforma="android", cripto=True,
                             chave="curta", template="t")


if __name__ == "__main__":
    unittest.main()
