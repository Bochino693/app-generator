"""A compilação do motor do Godot (o que dá para conferir sem compilar de verdade)."""
import os
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path

from ajuda import CHAVE, OUTRA_CHAVE, CasoComPasta, instalar_template_falso

from lsgerador.chaves import digital_da_chave, pool_de
from lsgerador.compilar import (BLINDAGEM, MARCA_OK, REMENDOS, blindar_fonte, compilar_pool, compilar_template,
                                limpar_o_que_depende_da_chave, remendar_fonte)
from lsgerador.verificar import MARCA_BLINDAGEM, motor_blindado, motor_tem_a_chave
from lsgerador.ferramentas import GODOT, Ferramentas
from lsgerador.util import ErroGerador

POSIX = os.name == "posix"
RAIZ = Path(__file__).resolve().parents[1]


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


def fonte_do_godot(fonte, motor):
    """Os trechos do código do Godot em que a blindagem mexe, como vêm no código oficial."""
    for relativo in sorted({r for r, _a, _n in BLINDAGEM[motor]}):
        arquivo = fonte / relativo
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        trechos = [antigo for r, antigo, _n in BLINDAGEM[motor] if r == relativo]
        arquivo.write_text("// codigo do Godot\n" + "".join(f"\t{trecho}\n\t\tfaz_algo();\n" for trecho in trechos),
                           encoding="utf-8")


class TestBlindagem(CasoComPasta):
    def test_a_marca_e_a_mesma_dos_motores_de_teste(self):
        import pacotes
        self.assertEqual(MARCA_BLINDAGEM.encode("ascii"), pacotes.MARCA_BLINDAGEM)

    def test_cada_trecho_e_trocado_uma_vez_so(self):
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                fonte = self.tmp / f"fonte-{motor}"
                fonte_do_godot(fonte, motor)
                self.assertEqual(blindar_fonte(fonte, motor, self.log), len(BLINDAGEM[motor]))
                for relativo, antigo, novo in BLINDAGEM[motor]:
                    texto = (fonte / relativo).read_text(encoding="utf-8")
                    self.assertEqual(texto.count(novo), 1, relativo)
                    if antigo not in novo:
                        self.assertNotIn(antigo, texto)
                self.assertTrue(any("blindado" in linha for linha in self.logs))
                # de novo: nada muda (a blindagem é reaplicada a cada compilação)
                antes = {r: (fonte / r).read_text(encoding="utf-8") for r, _a, _n in BLINDAGEM[motor]}
                self.assertEqual(blindar_fonte(fonte, motor, self.log), 0)
                self.assertEqual(antes, {r: (fonte / r).read_text(encoding="utf-8") for r, _a, _n in BLINDAGEM[motor]})

    def test_o_motor_blindado_nao_le_override_e_carrega_a_marca(self):
        for motor, relativo in (("3.6", "core/project_settings.cpp"), ("4.6.1", "core/config/project_settings.cpp")):
            fonte = self.tmp / f"fonte-{motor}"
            fonte_do_godot(fonte, motor)
            blindar_fonte(fonte, motor)
            texto = (fonte / relativo).read_text(encoding="utf-8")
            # a ordem importa: primeiro manda ignorar o override, depois carrega as configurações
            self.assertLess(texto.index("p_ignore_override = true;"), texto.index("Error err = _setup("))
            self.assertIn(f'print("{MARCA_BLINDAGEM}\\n");', texto)
        principal = (self.tmp / "fonte-3.6" / "main/main.cpp").read_text(encoding="utf-8")
        for opcao in ("--main-pack", "--path", "--remote-fs", "--remote-debug", "-s", "--script"):
            self.assertNotIn(f'== "{opcao}"', principal, opcao)   # nenhuma delas é mais reconhecida

    def test_codigo_diferente_do_esperado_nao_passa_em_silencio(self):
        # arquivo faltando
        with self.assertRaises(ErroGerador) as erro:
            blindar_fonte(self.tmp / "nada", "3.6")
        self.assertIn("Não achei", str(erro.exception))
        # um trecho que o Godot mudou (não está nem como antes nem como depois)
        fonte = self.tmp / "fonte"
        fonte_do_godot(fonte, "3.6")
        principal = fonte / "main/main.cpp"
        principal.write_text(principal.read_text(encoding="utf-8").replace('"--main-pack"', '"--pacote"'),
                             encoding="utf-8")
        with self.assertRaises(ErroGerador) as erro:
            blindar_fonte(fonte, "3.6")
        self.assertIn("não consegui blindar", str(erro.exception))
        self.assertIn("Nada foi compilado", str(erro.exception))
        # o mesmo trecho duas vezes: também não é o código que eu conheço
        fonte_do_godot(fonte, "3.6")
        with open(principal, "a", encoding="utf-8") as f:
            f.write('\t} else if (I->get() == "--path") {\n')
        with self.assertRaises(ErroGerador):
            blindar_fonte(fonte, "3.6")
        with self.assertRaises(ErroGerador):
            blindar_fonte(fonte, "9.9")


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
# o template de verdade é um APK com o motor em lib/<arquitetura>/, e o motor carrega a chave
"$PYTHON_DO_TESTE" - "${CHAVE_NO_MOTOR:-$SCRIPT_AES256_ENCRYPTION_KEY}" <<'PY'
import os, pathlib, sys, zipfile
chave = bytes.fromhex(sys.argv[1])
# o motor carrega o que está escrito no código que foi compilado (a marca da blindagem, se houver)
codigo = b"".join(p.read_bytes() for p in pathlib.Path("../../..").glob("core/**/project_settings.cpp"))
inicio = codigo.find(b'print("LSGERADOR')
marca = codigo[inicio + 7:codigo.index(bytes([92]), inicio)] if inicio >= 0 else b""
if os.environ.get("MOTOR_DE_ANTES_DA_BLINDAGEM"):
    marca = b""
with zipfile.ZipFile("../../../bin/android_release.apk", "w") as z:
    for arquitetura in ("armeabi-v7a", "arm64-v8a"):
        z.writestr(f"lib/{arquitetura}/libgodot_android.so", b"\x7fELF" + bytes(300) + chave + bytes(300) + marca)
PY
echo "BUILD SUCCESSFUL in 1s"
"""

    def setUp(self):
        super().setUp()
        self.fer = FerramentasDeTeste(self.pastas, self.conf, log=self.log)
        self.registro = self.tmp / "registro.txt"
        os.environ["REGISTRO"] = str(self.registro)
        self.addCleanup(os.environ.pop, "REGISTRO", None)
        os.environ["PYTHON_DO_TESTE"] = sys.executable
        self.addCleanup(os.environ.pop, "PYTHON_DO_TESTE", None)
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
        fonte_do_godot(fonte, motor)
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
        self.assertIs(motor_tem_a_chave(destino, CHAVE), True)
        self.assertIs(motor_tem_a_chave(destino, OUTRA_CHAVE), False)
        self.assertIs(motor_blindado(destino), True)
        self.assertIn(MARCA_BLINDAGEM, destino.with_suffix(destino.suffix + ".json").read_text(encoding="utf-8"))
        self.assertIn("p_ignore_override = true;", (fonte / "core/project_settings.cpp").read_text(encoding="utf-8"))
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
        destino = compilar_template(self.fer, "4.6.1", "android", CHAVE)
        self.assertIs(motor_blindado(destino), True)
        scons = [linha for linha in self._linhas() if linha.startswith("scons:") and "platform=" in linha]
        self.assertEqual(len(scons), 2)
        self.assertIn("platform=android target=template_release arch=arm32", scons[0])
        self.assertIn("arch=arm64", scons[1])

    def test_o_que_foi_feito_com_a_chave_anterior_sai_antes_de_compilar(self):
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                fonte = self._fonte(motor)
                velhos = ["core/script_encryption_key.gen.cpp", "core/script_encryption_key.gen.android.opt.armv7.o",
                          "core/libcore.android.opt.armv7.a", "bin/obj/core/script_encryption_key.gen.android.o",
                          "bin/obj/core/libcore.android.template_release.arm64.a",
                          "bin/libgodot.android.template_release.arm64.so", "bin/android_release.apk"]
                ficam = ["core/os/os.cpp", "bin/obj/core/os/os.android.o", "bin/godot.windows.opt.64.exe"]
                for relativo in velhos + ficam:
                    (fonte / relativo).parent.mkdir(parents=True, exist_ok=True)
                    (fonte / relativo).write_text("da chave anterior", encoding="utf-8")
                # o scons de mentira não refaz nada: o que sumiu continua sumido depois da compilação
                compilar_template(self.fer, motor, "android", CHAVE)
                for relativo in velhos[:-1]:
                    self.assertFalse((fonte / relativo).exists(), relativo)
                for relativo in ficam:   # o que não depende da chave (e o motor de outra plataforma) fica
                    self.assertTrue((fonte / relativo).exists(), relativo)
                self.assertEqual(limpar_o_que_depende_da_chave(fonte, "windows"), 1)
                self.assertFalse((fonte / "bin/godot.windows.opt.64.exe").exists())
                shutil.rmtree(fonte)

    def test_motor_que_saiu_com_outra_chave_nao_e_instalado(self):
        # o caso real: o scons "reaproveita" o motor da chave anterior e entrega como se fosse o novo
        self._fonte("4.6.1")
        os.environ["CHAVE_NO_MOTOR"] = OUTRA_CHAVE
        self.addCleanup(os.environ.pop, "CHAVE_NO_MOTOR", None)
        with self.assertRaises(ErroGerador) as erro:
            compilar_template(self.fer, "4.6.1", "android", CHAVE)
        self.assertIn("NÃO ficou com a chave desta máquina", str(erro.exception))
        self.assertIn("Nada foi instalado", str(erro.exception))
        self.assertFalse(self.fer.tem_template("4.6.1", "android", digital_da_chave(CHAVE)))

    def test_motor_que_saiu_sem_a_blindagem_nao_e_instalado(self):
        # o scons "reaproveita" o motor de antes da blindagem e entrega como se fosse o novo
        self._fonte("3.6")
        os.environ["MOTOR_DE_ANTES_DA_BLINDAGEM"] = "1"
        self.addCleanup(os.environ.pop, "MOTOR_DE_ANTES_DA_BLINDAGEM", None)
        with self.assertRaises(ErroGerador) as erro:
            compilar_template(self.fer, "3.6", "android", CHAVE)
        self.assertIn("NÃO saiu blindado", str(erro.exception))
        self.assertIn("Nada foi instalado", str(erro.exception))
        self.assertFalse(self.fer.tem_template("3.6", "android", digital_da_chave(CHAVE)))

    def test_codigo_do_godot_que_nao_da_para_blindar_nao_e_compilado(self):
        fonte = self._fonte("3.6")
        (fonte / "main/main.cpp").write_text("// outro Godot\n", encoding="utf-8")
        with self.assertRaises(ErroGerador) as erro:
            compilar_template(self.fer, "3.6", "android", CHAVE)
        self.assertIn("não consegui blindar", str(erro.exception))
        self.assertEqual([l for l in self._linhas() if l.startswith("scons:")], [])   # nem chegou a compilar
        self.assertFalse(self.fer.tem_template("3.6", "android", digital_da_chave(CHAVE)))

    def test_o_pool_refaz_o_motor_de_antes_da_blindagem(self):
        self._fonte("3.6")
        pool = pool_de(CHAVE, 2)
        instalar_template_falso(self.fer, "3.6", "android", pool[0][2], pool[0][1])
        antigo = instalar_template_falso(self.fer, "3.6", "android", pool[1][2], pool[1][1], blindado=False)
        self.assertIs(motor_blindado(antigo), False)
        self.assertIs(motor_tem_a_chave(antigo, pool[1][1]), True)
        self.assertEqual(compilar_pool(self.fer, "3.6", "android", CHAVE, 2), [1])
        self.assertIs(motor_blindado(antigo), True)
        self.assertIs(motor_tem_a_chave(antigo, pool[1][1]), True)
        self.assertTrue(any("antes da blindagem" in linha for linha in self.logs))
        self.assertEqual(compilar_pool(self.fer, "3.6", "android", CHAVE, 2), [])

    def test_o_pool_refaz_o_motor_guardado_com_a_chave_errada(self):
        self._fonte("4.6.1")
        pool = pool_de(CHAVE, 2)
        # a chave 1 está certa; a 2 foi "compilada" por uma versão antiga e ficou com a chave da 1
        instalar_template_falso(self.fer, "4.6.1", "android", pool[0][2], pool[0][1])
        errado = instalar_template_falso(self.fer, "4.6.1", "android", pool[1][2], pool[0][1])
        self.assertIs(motor_tem_a_chave(errado, pool[1][1]), False)
        feitos = compilar_pool(self.fer, "4.6.1", "android", CHAVE, 2)
        self.assertEqual(feitos, [1])
        self.assertIs(motor_tem_a_chave(errado, pool[1][1]), True)
        self.assertTrue(any("está com a chave errada" in linha for linha in self.logs))
        self.assertEqual(compilar_pool(self.fer, "4.6.1", "android", CHAVE, 2), [])   # agora está tudo certo

    def test_o_pool_com_motor_pronto_nao_compila(self):
        pool = pool_de(CHAVE, 3)
        instalar_template_falso(self.fer, "3.6", "android", pool[0][2], pool[0][1])   # a 1ª já está no PC
        pedidas, avancos = [], []
        self.fer.progresso = lambda etapa, feito, total: avancos.append((etapa, feito, total))

        def instalar(chave):
            pedidas.append(chave)
            instalar_template_falso(self.fer, "3.6", "android", digital_da_chave(chave), chave)
            return True

        self.assertEqual(compilar_pool(self.fer, "3.6", "android", CHAVE, 3, instalar_fn=instalar), [1, 2])
        self.assertEqual(pedidas, [pool[1][1], pool[2][1]])
        self.assertEqual(self._linhas(), [])                                # nem scons nem Gradle rodaram
        self.assertEqual(avancos, [("Preparando as chaves do Godot 3.6 (APK)", 1, 3),
                                   ("Preparando as chaves do Godot 3.6 (APK)", 2, 3)])
        self.assertEqual(compilar_pool(self.fer, "3.6", "android", CHAVE, 3, instalar_fn=instalar), [])

    def test_o_pool_compila_a_chave_que_o_motor_pronto_nao_conseguiu(self):
        self._fonte("3.6")
        pool = pool_de(CHAVE, 2)
        tentadas = []
        feitos = compilar_pool(self.fer, "3.6", "android", CHAVE, 2,
                               instalar_fn=lambda chave: tentadas.append(chave) and False)
        self.assertEqual(feitos, [0, 1])
        self.assertEqual(tentadas, [pool[0][1], pool[1][1]])
        self.assertEqual(len([l for l in self._linhas() if l.startswith("tarefa:")]), 2)   # compilou as duas
        for _, chave, digital in pool:
            self.assertIs(motor_tem_a_chave(self.fer.template_por_digital("3.6", "android", digital), chave), True)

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


class TestTirarSimbolos(CasoComPasta):
    """O motor de Windows do Godot 3 sai do compilador com a tabela de símbolos: ~250 MB em vez de ~40."""

    def setUp(self):
        super().setUp()
        self.fer = FerramentasDeTeste(self.pastas, self.conf, log=self.log)
        self.llvm = self.tmp / "llvm-mingw"
        (self.llvm / "bin").mkdir(parents=True)
        self.exe = self.tmp / "bin" / "godot.windows.opt.64.exe"
        self.exe.parent.mkdir()
        self.motor = b"MZ" + b"codigo" * 400_000          # o que o jogo usa
        self.exe.write_bytes(self.motor + b"simbolos" * 900_000)
        self.chamadas = []

    def ferramenta(self, nome="x86_64-w64-mingw32-strip"):
        caminho = self.llvm / "bin" / (nome + (".exe" if os.name == "nt" else ""))
        caminho.write_bytes(b"")
        return caminho

    def strip_falso(self, codigo=0, deixa=None):
        def rodar_fn(cmd, **kw):
            self.chamadas.append(cmd)
            if deixa is not None:
                Path(cmd[-1]).write_bytes(deixa)
            return codigo
        return rodar_fn

    def test_tira_os_simbolos_com_a_ferramenta_do_compilador(self):
        from lsgerador.compilar import tirar_simbolos
        ferramenta = self.ferramenta()
        self.assertTrue(tirar_simbolos(self.fer, self.llvm, self.exe, rodar_fn=self.strip_falso(deixa=self.motor)))
        self.assertEqual(self.chamadas, [[str(ferramenta), "--strip-all", str(self.exe)]])
        self.assertEqual(self.exe.read_bytes(), self.motor)
        self.assertEqual([a.name for a in self.exe.parent.iterdir()], [self.exe.name])    # sem cópia sobrando
        self.assertTrue(any("sem a tabela de símbolos" in linha and "→" in linha for linha in self.logs), self.logs)

    def test_aceita_o_outro_nome_da_ferramenta(self):
        from lsgerador.compilar import tirar_simbolos
        ferramenta = self.ferramenta("llvm-strip")
        self.assertTrue(tirar_simbolos(self.fer, self.llvm, self.exe, rodar_fn=self.strip_falso(deixa=self.motor)))
        self.assertEqual(self.chamadas[0][0], str(ferramenta))

    def test_sem_a_ferramenta_o_motor_fica_como_saiu(self):
        from lsgerador.compilar import tirar_simbolos
        antes = self.exe.read_bytes()
        self.assertFalse(tirar_simbolos(self.fer, self.llvm, self.exe, rodar_fn=self.strip_falso()))
        self.assertEqual(self.chamadas, [])
        self.assertEqual(self.exe.read_bytes(), antes)

    def test_se_a_ferramenta_falha_ou_estraga_o_motor_volta_o_original(self):
        from lsgerador.compilar import tirar_simbolos
        self.ferramenta()
        antes = self.exe.read_bytes()
        for nome, falso in (("código de erro", self.strip_falso(codigo=1, deixa=b"pela metade" * 200_000)),
                            ("arquivo minúsculo", self.strip_falso(deixa=b"MZ")),
                            ("arquivo maior", self.strip_falso(deixa=antes + b"x")),
                            ("não mexeu e deu erro", self.strip_falso(codigo=3))):
            with self.subTest(nome):
                self.assertFalse(tirar_simbolos(self.fer, self.llvm, self.exe, rodar_fn=falso))
                self.assertEqual(self.exe.read_bytes(), antes)
                self.assertEqual([a.name for a in self.exe.parent.iterdir()], [self.exe.name])

    def test_so_o_godot_3_de_windows_passa_por_aqui(self):
        codigo = (RAIZ / "lsgerador" / "compilar.py").read_text(encoding="utf-8")
        self.assertEqual(codigo.count("tirar_simbolos(fer, llvm, saida, log_arquivo)"), 1)
        trecho = codigo[codigo.index('"godot.windows.opt.64*.exe"'):codigo.index('"godot.windows.template_release')]
        self.assertIn("tirar_simbolos(", trecho)


if __name__ == "__main__":
    unittest.main()
