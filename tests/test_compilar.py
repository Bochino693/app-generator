"""A compilação do motor do Godot (o que dá para conferir sem compilar de verdade)."""
import os
import stat
import subprocess
import unittest

from ajuda import CHAVE, CasoComPasta

from lsgerador.chaves import digital_da_chave
from lsgerador.compilar import MARCA_OK, REMENDOS, compilar_template, remendar_fonte
from lsgerador.ferramentas import GODOT, Ferramentas
from lsgerador.util import ErroGerador

POSIX = os.name == "posix"


def _script(caminho, texto):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8", newline="")
    caminho.chmod(caminho.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return caminho


class TestRemendos(CasoComPasta):
    def test_godot_36_ganha_o_conserto_do_audio(self):
        relativo, antigo, novo = REMENDOS["3.6"][0]
        arquivo = self.tmp / "fonte" / relativo
        arquivo.parent.mkdir(parents=True)
        arquivo.write_text(f"DEFINE_PROPERTYKEY({antigo}, 0xa45c254e);\nuso({antigo});\n"
                           f"outro({antigo}Extra);\n", encoding="utf-8")
        self.assertEqual(remendar_fonte(self.tmp / "fonte", "3.6", self.log), 1)
        texto = arquivo.read_text(encoding="utf-8")
        self.assertIn(f"DEFINE_PROPERTYKEY({novo}, 0xa45c254e);", texto)
        self.assertIn(f"uso({novo});", texto)
        self.assertIn(f"outro({antigo}Extra);", texto)  # só o nome inteiro é trocado
        self.assertTrue(any("Conserto aplicado" in linha for linha in self.logs))
        # aplicar de novo não muda mais nada
        self.assertEqual(remendar_fonte(self.tmp / "fonte", "3.6", self.log), 0)
        self.assertEqual(arquivo.read_text(encoding="utf-8"), texto)

    def test_outros_motores_e_arquivo_faltando_nao_quebram(self):
        self.assertEqual(remendar_fonte(self.tmp / "nada", "3.6"), 0)
        self.assertEqual(remendar_fonte(self.tmp / "nada", "4.6.1"), 0)


class TestAtalhoDoScons(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.fer = Ferramentas(self.pastas, self.conf, log=self.log)

    def test_o_atalho_fica_onde_o_gradle_procura(self):
        pasta = self.fer.atalho_scons()
        nomes = sorted(p.name for p in pasta.iterdir())
        # o Gradle do Godot procura scons.bat/.cmd/.ps1/.exe no Windows e "scons" nos outros
        self.assertEqual(nomes, ["scons.bat"] if os.name == "nt" else ["scons"])
        texto = (pasta / nomes[0]).read_text(encoding="ascii")
        self.assertIn("-m SCons", texto)
        self.assertNotIn(str(self.tmp), texto)  # caminho relativo: a pasta do Gerador pode mudar de lugar
        self.assertEqual(self.fer.atalho_scons(), pasta)  # chamar de novo não atrapalha

    @unittest.skipUnless(POSIX, "o atalho de teste é um script de shell")
    def test_o_atalho_chama_o_scons_do_gerador(self):
        _script(self.fer.pasta_python / "tools" / "python", '#!/bin/sh\necho "python do gerador: $*"\n')
        pasta = self.fer.atalho_scons()
        saida = subprocess.run([str(pasta / "scons"), "platform=android", "-j4"], capture_output=True,
                               text=True, check=True).stdout
        self.assertEqual(saida.strip(), "python do gerador: -m SCons platform=android -j4")


class FerramentasDeTeste(Ferramentas):
    """Nada é baixado: o Python, o Java e o SDK são de mentira."""

    def garantir_python_scons(self):
        return self.python()

    def garantir_jdk(self):
        return None

    def garantir_sdk(self, pacotes=None):
        self.pacotes_pedidos = list(pacotes or [])


@unittest.skipUnless(POSIX, "usa scripts de shell no lugar do scons e do gradlew")
class TestCompilarAndroid(CasoComPasta):
    """O caminho inteiro do Android, com um scons e um Gradle de mentira."""

    GRADLEW = """#!/bin/sh
# igual ao Gradle do Godot: desiste se o "scons" não estiver no PATH
if ! command -v scons >/dev/null 2>&1; then
  echo "FAILURE: Build failed with an exception."
  echo ""
  echo "* What went wrong:"
  echo "A problem occurred configuring project ':lib'."
  echo "> org.gradle.api.GradleException: Unable to find executable path for the 'scons' command."
  exit 1
fi
scons conferido-pelo-gradle
echo "tarefa: $*" >> "$REGISTRO"
echo "chave no gradle: $SCRIPT_AES256_ENCRYPTION_KEY" >> "$REGISTRO"
mkdir -p ../../../bin
printf 'apk com a chave %s' "$SCRIPT_AES256_ENCRYPTION_KEY" > ../../../bin/android_release.apk
echo "BUILD SUCCESSFUL in 1s"
"""

    def setUp(self):
        super().setUp()
        self.fer = FerramentasDeTeste(self.pastas, self.conf, log=self.log)
        self.registro = self.tmp / "registro.txt"
        os.environ["REGISTRO"] = str(self.registro)
        self.addCleanup(os.environ.pop, "REGISTRO", None)
        # o "python" do Gerador: anota como o scons foi chamado
        _script(self.fer.pasta_python / "tools" / "python",
                '#!/bin/sh\necho "scons: $* chave=$SCRIPT_AES256_ENCRYPTION_KEY ndk=$ANDROID_NDK_ROOT" >> "$REGISTRO"\n')

    def _fonte(self, motor, gradlew=None):
        fonte = self.pastas.compilacao / f"godot-{GODOT[motor]['tag']}"
        java = fonte / "platform" / "android" / "java"
        (java / "app").mkdir(parents=True)
        (java / "app" / "config.gradle").write_text(
            "ext.versions = [\n    compileSdk : 34,\n    buildTools : '34.0.0',\n"
            "    ndkVersion : '23.2.8568313'\n]\n", encoding="utf-8")
        (fonte / MARCA_OK).write_text("teste", encoding="utf-8")
        _script(java / "gradlew", gradlew or self.GRADLEW)
        # sobra de uma compilação anterior (outra chave): tem de sumir
        (java / "lib" / "libs" / "release").mkdir(parents=True)
        (java / "lib" / "libs" / "release" / "velho.so").write_text("x", encoding="utf-8")
        return fonte

    def _linhas(self):
        return self.registro.read_text(encoding="utf-8").splitlines() if self.registro.exists() else []

    def test_godot_36_compila_e_o_gradle_acha_o_scons(self):
        fonte = self._fonte("3.6")
        destino = compilar_template(self.fer, "3.6", "android", CHAVE)
        digital = digital_da_chave(CHAVE)
        self.assertEqual(destino, self.fer.template_por_digital("3.6", "android", digital))
        self.assertEqual(destino.read_text(encoding="utf-8"), f"apk com a chave {CHAVE}")
        self.assertTrue(self.fer.tem_template("3.6", "android", digital))
        linhas = self._linhas()
        scons = [linha for linha in linhas if linha.startswith("scons:") and "platform=" in linha]
        self.assertEqual(len(scons), 2)
        self.assertIn("platform=android target=release android_arch=armv7", scons[0])
        self.assertIn("android_arch=arm64v8", scons[1])
        for linha in scons:
            self.assertIn(f"chave={CHAVE}", linha)
            self.assertIn("ndk=" + str(self.fer.sdk / "ndk" / "23.2.8568313"), linha)
        # o "scons" que o Gradle achou é o do Gerador (e não um outro qualquer do PC)
        self.assertEqual(len([l for l in linhas if l.startswith("scons: -m SCons conferido-pelo-gradle")]), 1)
        self.assertIn("tarefa: generateGodotTemplates --no-daemon", linhas)
        self.assertIn(f"chave no gradle: {CHAVE}", linhas)
        self.assertEqual(self.fer.pacotes_pedidos, ["platform-tools", "build-tools;34.0.0",
                                                    "platforms;android-34", "ndk;23.2.8568313"])
        self.assertFalse((fonte / "platform/android/java/lib/libs").exists())
        # a chave não fica escrita em lugar nenhum além do próprio template
        for arquivo in self.pastas.logs.glob("compilar-*.log"):
            self.assertNotIn(CHAVE, arquivo.read_text(encoding="utf-8"))
        self.assertFalse(any(CHAVE in linha for linha in self.logs))

    def test_godot_4_usa_os_nomes_novos(self):
        self._fonte("4.6.1")
        compilar_template(self.fer, "4.6.1", "android", CHAVE)
        scons = [linha for linha in self._linhas() if linha.startswith("scons:") and "platform=" in linha]
        self.assertEqual(len(scons), 2)
        self.assertIn("platform=android target=template_release arch=arm32", scons[0])
        self.assertIn("arch=arm64", scons[1])

    def test_quando_o_gradle_falha_o_erro_diz_o_motivo(self):
        self._fonte("3.6", gradlew="""#!/bin/sh
echo "FAILURE: Build failed with an exception."
echo ""
echo "* What went wrong:"
echo "Execution failed for task ':app:mergeReleaseResources'."
echo "> Sem espaço em disco"
exit 1
""")
        with self.assertRaises(ErroGerador) as erro:
            compilar_template(self.fer, "3.6", "android", CHAVE)
        texto = str(erro.exception)
        self.assertIn("O Gradle falhou", texto)
        self.assertIn("mergeReleaseResources", texto)
        self.assertIn("Sem espaço em disco", texto)
        self.assertIn("pasta “logs”", texto)
        self.assertFalse(self.fer.tem_template("3.6", "android", digital_da_chave(CHAVE)))


if __name__ == "__main__":
    unittest.main()
