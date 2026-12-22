"""As PEÇAS ANDROID dos jogos (Arduino pelo USB, câmera): nativos.py, a tabela de recursos (arsc.py),
o XML do Android escrito pelo Gerador (axml.py) e a montagem que as põe no APK (montar.py)."""
import hashlib
import json
import unittest
import urllib.error
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pacotes
import test_montar as base
from ajuda import FIXTURES, CasoComPasta
from lsgerador import nativos
from lsgerador.arsc import ErroArsc, Tabela
from lsgerador.axml import Axml, ErroAxml, Referencia
from lsgerador.trava import pasta_modelos
from lsgerador.util import ErroGerador
from lsgerador.verificar import PECAS_FALTANDO, PECAS_OK

MANIFESTO = (FIXTURES / "AndroidManifest_godot36_modelo.bin").read_bytes()
RECURSOS = (FIXTURES / "resources_godot363.arsc").read_bytes()
#: O código Java "do motor" (dá um .dex de verdade, com a classe dos complementos citada nele).
CODIGO_DO_MOTOR = (pasta_modelos() / "quiosque.dex").read_bytes()
CODIGO_FEITO = (pasta_modelos() / "tela_cheia.dex").read_bytes()
SETAS = b"motor" + nativos._SETAS + b"fim"

MANIFESTO_DA_PECA = b"""<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="com.lazer.usb">
  <uses-permission android:name="android.permission.CAMERA"/>
  <uses-feature android:name="android.hardware.usb.host" android:required="false"/>
  <application>
    <activity android:name=".Ligou" android:exported="true" android:theme="@android:style/Theme.NoDisplay">
      <intent-filter><action android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED"/></intent-filter>
      <meta-data android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED" android:resource="@xml/placas"/>
    </activity>
    <meta-data android:name="org.godotengine.plugin.v1.LazerUsb" android:value="com.lazer.usb.Peca"/>
  </application>
</manifest>"""
PLACAS = b"""<?xml version="1.0" encoding="utf-8"?>
<resources><usb-device vendor-id="9025" product-id="67"/></resources>"""

PRESETS = """[preset.0]
name="Android"
platform="Android"

[preset.0.options]
package/unique_name="com.lazer.jogo"
plugins/LazerUsb=true
plugins/Outra=false
"""


def zip_de(destino: Path, arquivos: dict) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dados in arquivos.items():
            z.writestr(nome, dados)
    return destino


def classe(nome: str) -> bytes:
    return nativos._classe_r(nome, {"um": 1})


def peca_aar(destino: Path, extra: bytes = b"") -> Path:
    jar = zip_de(destino.with_suffix(".jar.tmp"), {"com/lazer/usb/Peca.class": classe("com/lazer/usb/Peca"),
                                                   "com/lazer/usb/Ligou.class": classe("com/lazer/usb/Ligou") + extra})
    zip_de(destino, {"AndroidManifest.xml": MANIFESTO_DA_PECA, "classes.jar": jar.read_bytes(),
                     "res/xml/placas.xml": PLACAS, "jni/arm64-v8a/libusb.so": b"usb de 64",
                     "jni/armeabi-v7a/libusb.so": b"usb de 32", "jni/x86/libusb.so": b"usb de PC"})
    jar.unlink()
    return destino


def modelo(destino: Path, setas=False) -> Path:
    libs = {n: SETAS if setas else d for n, d in pacotes.bibliotecas_falsas("").items()}
    return zip_de(destino, {"AndroidManifest.xml": MANIFESTO, "resources.arsc": RECURSOS,
                            "classes.dex": CODIGO_DO_MOTOR, **libs})


def d8_falso(comando, cwd=None, env=None, saida=None, **_):
    destino = Path(comando[comando.index("--output") + 1])
    (destino / "classes.dex").write_bytes(CODIGO_FEITO)
    with zipfile.ZipFile(comando[-1]) as z:
        d8_falso.recebeu = sorted(z.namelist())
    return 0


class TestTabelaDeRecursos(unittest.TestCase):
    def test_abrir_e_gravar_nao_muda_nada(self):
        self.assertEqual(Tabela(RECURSOS).bytes(), RECURSOS)

    def test_acrescenta_sem_mudar_o_numero_de_ninguem(self):
        t = Tabela(RECURSOS)
        antes = t.todos()
        self.assertGreater(len(antes), 20)
        novo = t.por("xml", "placas", "res/xml/placas.xml")
        depois = Tabela(t.bytes())
        self.assertEqual(depois.achar("xml", "placas"), novo)
        self.assertEqual({k: v for k, v in depois.todos().items() if k in antes}, antes)
        self.assertEqual(set(depois.todos()) - set(antes), {("xml", "placas")})

    def test_tipo_que_o_motor_nao_tem(self):
        t = Tabela(RECURSOS)
        self.assertNotIn("raw", {tipo for tipo, _ in t.todos()})
        t.por("raw", "som", "res/raw/som.ogg")
        self.assertIsNotNone(Tabela(t.bytes()).achar("raw", "som"))

    def test_tabela_cortada_e_recusada(self):
        for ruim in (b"", RECURSOS[:40], RECURSOS[:9000], MANIFESTO):
            with self.subTest(tamanho=len(ruim)), self.assertRaises(ErroArsc):
                Tabela(ruim)


class TestXmlDoAndroid(unittest.TestCase):
    def test_xml_de_texto_vira_binario(self):
        x = Axml(Axml.de_texto(PLACAS).bytes())
        placa = x.filhos(x.raiz(), "usb-device")[0]
        self.assertEqual(x.atributo(placa, "vendor-id", android=False), "9025")

    def test_manifesto_da_peca_entra_no_do_motor(self):
        x = Axml(MANIFESTO)
        nativos.juntar_manifesto(x, MANIFESTO_DA_PECA, lambda tipo, nome: Referencia(0x7F0E0001), "com.lazer.jogo")
        x = Axml(x.bytes())
        app = x.filhos(x.raiz(), "application")[0]
        tela = [i for i in x.filhos(app, "activity") if x.atributo(i, "name") == "com.lazer.usb.Ligou"]
        self.assertEqual(len(tela), 1)
        self.assertEqual(int(x.atributo(x.filhos(tela[0], "meta-data")[0], "resource")), 0x7F0E0001)
        self.assertIn("org.godotengine.plugin.v1.LazerUsb", [x.atributo(i, "name") for i in x.filhos(app, "meta-data")])
        self.assertIn("android.permission.CAMERA",
                      [x.atributo(i, "name") for i in x.filhos(x.raiz(), "uses-permission")])

    def test_atributo_desconhecido_para_a_montagem(self):
        ruim = MANIFESTO_DA_PECA.replace(b"android:exported", b"android:inventado")
        with self.assertRaises(ErroAxml):
            nativos.juntar_manifesto(Axml(MANIFESTO), ruim, lambda *a: Referencia(1), "com.lazer.jogo")


class CasoPecas(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.jogo = self.tmp / "jogo"
        self.jogo.mkdir()
        self.d8 = self.tmp / "bt" / "lib" / "d8.jar"
        self.d8.parent.mkdir(parents=True)
        self.d8.write_bytes(b"o conversor")
        self.fer = SimpleNamespace(p=self.pastas, base=self.tmp / "ferramentas", env=dict,
                                   java=lambda: Path("java"), build_tools=lambda *a: self.tmp / "bt")

    def escrever(self, nome, texto):
        alvo = self.jogo / nome
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(texto, encoding="utf-8", newline="\n")

    def com_plugin(self, remotas=""):
        self.escrever("project.godot", "[application]\n")
        self.escrever("android/plugins/LazerUsb.gdap",
                      f'[config]\nname="LazerUsb"\nbinary_type="local"\nbinary="LazerUsb.aar"\n'
                      f'[dependencies]\nremote=[{remotas}]\n')
        self.escrever("android/plugins/Outra.gdap", '[config]\nname="Outra"\nbinary_type="local"\nbinary="Outra.aar"\n')
        peca_aar(self.jogo / "android/plugins/LazerUsb.aar")

    def procurar(self, motor="3.6"):
        return nativos.procurar(self.jogo, motor, PRESETS, "Android")

    def preparar(self, pecas, mod, **kw):
        return nativos.preparar(pecas, mod, self.fer, self.log, rodar_fn=d8_falso, **kw)


class TestProcurar(CasoPecas):
    def test_jogo_sem_nada(self):
        self.escrever("project.godot", "[application]\n")
        self.assertFalse(self.procurar())
        self.assertFalse(self.procurar("4.6.1"))

    def test_so_o_plugin_ligado_no_preset(self):
        self.com_plugin()
        pecas = self.procurar()
        self.assertEqual([c.nome for c in pecas.complementos], ["LazerUsb"])
        self.assertEqual(pecas.pacote, "com.lazer.jogo")
        self.assertFalse(pecas.tela_cheia)

    def test_o_roteiro_do_jogo_e_seguido(self):
        self.com_plugin()
        self.escrever("tools/gerar_apk/GERAR_APK_COMPLETO.ps1", "\n".join([
            "$Categorias = @'", '<category android:name="android.intent.category.LEANBACK_LAUNCHER"/>', "'@",
            "$Recursos = @'", '<uses-feature android:name="android.software.leanback" android:required="false"/>', "'@",
            "FLAG_LAYOUT_IN_OVERSCAN"]))
        pecas = self.procurar()
        self.assertEqual(pecas.categorias, ["android.intent.category.LEANBACK_LAUNCHER"])
        self.assertEqual(pecas.aparelhos, [("android.software.leanback", "false")])
        self.assertTrue(pecas.tela_cheia)

    def test_a_tela_inicial_da_tv_e_uma_porta_a_parte(self):
        """O Swish Arena se oferece como tela inicial NA tela do jogo: o Android perguntaria antes do serial."""
        x = Axml(MANIFESTO)
        nativos._do_jogo_no_manifesto(x, nativos.Pecas(categorias=[
            "android.intent.category.LEANBACK_LAUNCHER", "android.intent.category.HOME", "android.intent.category.DEFAULT"]))
        x = Axml(x.bytes())
        app = x.filhos(x.raiz(), "application")[0]

        def categorias(i):
            return {x.atributo(c, "name").rsplit(".", 1)[1] for f in x.filhos(i, "intent-filter")
                    for c in x.filhos(f, "category")}
        jogo, porta = x.filhos(app, "activity")[0], x.filhos(app, "activity-alias")[0]
        self.assertIn("LEANBACK_LAUNCHER", categorias(jogo))
        self.assertFalse({"HOME", "DEFAULT"} & categorias(jogo))
        self.assertEqual(categorias(porta), {"HOME", "DEFAULT"})
        self.assertEqual((x.atributo(porta, "name"), x.atributo(porta, "targetActivity")),
                         (nativos.TELA_INICIAL, x.atributo(jogo, "name")))

    def test_addon_do_godot_4_so_se_estiver_ligado(self):
        self.escrever("addons/Usb/export_plugin.gd", 'extends EditorExportPlugin\nfunc _get_android_libraries(p, d):\n'
                      '\treturn PackedStringArray(["Usb/bin/Usb.aar"])\n')
        self.escrever("project.godot", "[application]\n")
        self.assertFalse(self.procurar("4.6.1"))
        self.escrever("project.godot", '[editor_plugins]\n\nenabled=PackedStringArray("res://addons/Usb/plugin.cfg")\n')
        self.assertEqual(self.procurar("4.6.1").complementos[0].arquivo, self.jogo / "addons/Usb/bin/Usb.aar")

    def test_camera_e_seta_ligam_no_projeto_so_nesta_montagem(self):
        (self.jogo / "project.godot").write_bytes(b"tela/seta_nula=false\r\ncamera/nativa=false\r\nresto=1\r\n")
        zip_de(self.jogo / "android_camera/camera.jar", {"a.class": classe("a")})
        pecas = self.procurar()
        self.assertTrue(pecas.seta_nula)
        self.assertEqual(len(pecas.codigo), 1)
        dados = (self.jogo / "project.godot").read_bytes()
        self.assertEqual(nativos.ajustar_projeto(dados, pecas.ajustes),
                         b"tela/seta_nula=true\r\ncamera/nativa=true\r\nresto=1\r\n")


class TestPreparar(CasoPecas):
    def test_a_peca_entra_inteira_no_motor(self):
        self.com_plugin()
        mod = modelo(self.tmp / "motor.apk")
        original = mod.read_bytes()
        feitas = self.preparar(self.procurar(), mod)
        self.assertEqual(d8_falso.recebeu, ["com/lazer/usb/Ligou.class", "com/lazer/usb/Peca.class"])
        self.assertEqual({n for n in feitas.arquivos if n.startswith("lib/")},
                         {"lib/arm64-v8a/libusb.so", "lib/armeabi-v7a/libusb.so"})       # nada de motor de PC
        pronto = nativos.por_no_motor(feitas, mod, self.tmp / "saida" / "com.apk")
        self.assertEqual(mod.read_bytes(), original)            # o motor guardado no PC não é tocado
        with zipfile.ZipFile(pronto) as z:
            nomes = z.namelist()
            self.assertEqual(len(nomes), len(set(nomes)))
            self.assertIsNone(z.testzip())
            self.assertEqual(nativos.faltas_no_apk(z, feitas), [])
            self.assertEqual(z.read("classes.dex"), CODIGO_DO_MOTOR)
            self.assertEqual(z.read("classes2.dex"), CODIGO_FEITO)
            t, x = Tabela(z.read("resources.arsc")), Axml(z.read("AndroidManifest.xml"))
            self.assertIn("res/xml/placas.xml", nomes)
        app = x.filhos(x.raiz(), "application")[0]
        tela = next(i for i in x.filhos(app, "activity") if x.atributo(i, "name") == "com.lazer.usb.Ligou")
        self.assertEqual(int(x.atributo(x.filhos(tela, "meta-data")[0], "resource")), t.achar("xml", "placas"))
        self.assertEqual(list(self.pastas.downloads.glob("pecas-*")), [])

    def test_apk_sem_as_pecas_e_apontado(self):
        self.com_plugin()
        mod = modelo(self.tmp / "motor.apk")
        feitas = self.preparar(self.procurar(), mod)
        with zipfile.ZipFile(mod) as z:
            faltas = " | ".join(nativos.faltas_no_apk(z, feitas))
        for esperado in ("LazerUsb", "com.lazer.usb.Ligou", "libusb.so", "placas.xml", "classe(s) Java", "recursos"):
            self.assertIn(esperado, faltas)

    def test_seta_do_mouse(self):
        self.escrever("project.godot", "tela/seta_nula=false\n")
        mod = modelo(self.tmp / "motor.apk", setas=True)
        feitas = self.preparar(self.procurar(), mod)
        with zipfile.ZipFile(mod) as z:
            self.assertTrue(nativos.faltas_no_apk(z, feitas))
        with zipfile.ZipFile(nativos.por_no_motor(feitas, mod, self.tmp / "com.apk")) as z:
            self.assertEqual(nativos.faltas_no_apk(z, feitas), [])
        with self.assertRaisesRegex(ErroGerador, "seta"):
            self.preparar(self.procurar(), modelo(self.tmp / "outro.apk"))

    def test_pecas_prontas_nao_trocam_o_motor(self):
        self.escrever("project.godot", "")
        zip_de(self.jogo / "android/modelo_android/extras.zip",
               {"classes2.dex": CODIGO_FEITO, "AndroidManifest.xml": MANIFESTO, "resources.arsc": RECURSOS,
                "lib/arm64-v8a/libgodot_android.so": b"motor velho", "META-INF/X.SF": b"assinatura"})
        feitas = self.preparar(self.procurar(), modelo(self.tmp / "motor.apk"))
        self.assertEqual(set(feitas.arquivos), {"classes2.dex", "AndroidManifest.xml", "resources.arsc"})
        self.assertEqual(feitas.avisos, [])

    def test_pecas_prontas_de_outro_motor_sao_recusadas(self):
        self.escrever("project.godot", "")
        zip_de(self.jogo / "android/modelo_android/extras.zip", {"resources.arsc": RECURSOS})
        with mock.patch.object(Tabela, "todos", side_effect=[{("xml", "a"): 5}, {("xml", "a"): 6}]), \
                self.assertRaisesRegex(ErroGerador, "outro motor"):
            self.preparar(self.procurar(), modelo(self.tmp / "motor.apk"))
        (self.jogo / "android/modelo_android/extras.zip").write_bytes(b"cortado")
        with self.assertRaisesRegex(ErroGerador, "não abrem"):
            self.preparar(self.procurar(), modelo(self.tmp / "motor.apk"))

    def test_d8_que_falha_diz_o_motivo(self):
        self.com_plugin()

        def falha(comando, saida=None, **_):
            saida("Error in pecas.jar: classe ruim")
            return 1
        with self.assertRaisesRegex(ErroGerador, "classe ruim"):
            nativos.preparar(self.procurar(), modelo(self.tmp / "motor.apk"), self.fer, self.log, rodar_fn=falha)

    def test_na_segunda_montagem_nao_converte_de_novo(self):
        self.com_plugin()
        vezes = []

        def d8(comando, **kw):
            vezes.append(1)
            return d8_falso(comando, **kw)

        def preparar():
            return nativos.preparar(self.procurar(), modelo(self.tmp / "motor.apk"), self.fer, self.log,
                                    rodar_fn=d8).arquivos
        primeira = preparar()
        self.assertEqual(preparar(), primeira)
        self.assertEqual(len(vezes), 1)                      # o mesmo código: o que já está convertido serve
        self.d8.write_bytes(b"o conversor, mais novo")
        self.assertEqual(preparar(), primeira)
        self.assertEqual(len(vezes), 2)                      # outra ferramenta: converte de novo
        peca_aar(self.jogo / "android/plugins/LazerUsb.aar", extra=b"de outra versao")
        preparar()
        self.assertEqual(len(vezes), 3)                      # o jogo mudou a peça: converte de novo
        for guardado in (self.fer.base / "convertidos").iterdir():
            guardado.write_bytes(b"cortado")
        preparar()
        self.assertEqual(len(vezes), 4)                      # guardado estragado não entra em jogo nenhum

    def test_conversao_que_falha_nao_fica_guardada(self):
        self.com_plugin()
        with self.assertRaises(ErroGerador):
            nativos.preparar(self.procurar(), modelo(self.tmp / "motor.apk"), self.fer, self.log, rodar_fn=lambda *a, **k: 1)
        self.assertFalse((self.fer.base / "convertidos").exists())

    def test_ferramenta_que_falta(self):
        self.com_plugin()
        self.fer.java = self.fer.build_tools = lambda *a: None
        self.assertEqual(nativos.o_que_falta(self.procurar(), self.fer), ["Java 17", "Android SDK (d8)"])


class TestBibliotecas(CasoPecas):
    DADOS = b"PK uma biblioteca"

    def bibliotecas(self, respostas):
        """`respostas`: {pedaço do endereço: bytes ou erro}; o que não está é 404."""
        self.pedidos = []

        def baixar(url, destino, *a, **k):
            self.pedidos.append(url)
            for pedaco, dados in respostas.items():
                if pedaco in url:
                    if isinstance(dados, Exception):
                        raise dados
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_bytes(dados)
                    return destino
            raise ErroGerador("404") from urllib.error.HTTPError(url, 404, "não tem", {}, None)
        return nativos.Bibliotecas(self.tmp / "bib", self.log, baixar_fn=baixar, conhecidas={
            "g:usb:1": {"arquivo": "biblioteca-usb-1.aar", "url": "https://jitpack.io/usb.aar", "precisa": [],
                        "sha256": hashlib.sha256(self.DADOS).hexdigest()}})

    def test_uma_vez_so(self):
        b = self.bibliotecas({"jitpack": self.DADOS})
        self.assertEqual(b.baixar("g:usb:1", []).read_bytes(), self.DADOS)
        b.baixar("g:usb:1", [])
        self.assertEqual(len(self.pedidos), 1)

    def test_arquivo_trocado_no_endereco_vai_na_copia(self):
        b = self.bibliotecas({"jitpack": b"outra coisa", "app-generator": self.DADOS})
        self.assertEqual(b.baixar("g:usb:1", []).read_bytes(), self.DADOS)
        self.assertEqual(len(self.pedidos), 2)

    def test_nunca_usa_arquivo_que_nao_e_o_conferido(self):
        b = self.bibliotecas({"jitpack": b"outra coisa", "app-generator": b"outra ainda"})
        with self.assertRaisesRegex(ErroGerador, "não consegui baixá-la"):
            b.baixar("g:usb:1", [])
        self.assertFalse((self.tmp / "bib" / "biblioteca-usb-1.aar").exists())

    def test_sem_internet(self):
        with self.assertRaisesRegex(ErroGerador, "internet"):
            self.bibliotecas({"": ErroGerador("sem rede")}).baixar("outra:coisa:2", [])

    def test_lista_que_vai_no_programa(self):
        lista = json.loads((pasta_modelos() / "bibliotecas.json").read_text(encoding="utf-8"))
        self.assertEqual(len({f["arquivo"] for f in lista.values()}), len(lista))
        for coordenada, ficha in lista.items():
            with self.subTest(coordenada):
                self.assertRegex(ficha["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(ficha["url"].startswith("https://"))
                self.assertTrue(set(ficha["precisa"]) <= set(lista))


class TestMontarComPecas(base.CasoMontar):
    """O GERAR inteiro: as peças vão para o motor daquela montagem e são conferidas no APK."""

    def preparar_jogo(self, **kw):
        self.preparar("3.6-android", **kw)
        self.feitas = nativos.Preparadas({"lib/arm64-v8a/libusb.so": b"usb"})
        self.pecas = nativos.Pecas(complementos=[nativos.Complemento("LazerUsb", None)])
        self.ordem = []
        criar = self.site.criar_licenca
        self.site.criar_licenca = lambda *a, **k: (self.ordem.append("serial"), criar(*a, **k))[1]
        for nome, feito in (("procurar", self.pecas), ("o_que_falta", []), ("preparar", self.feitas)):
            def fazer(*a, _nome=nome, _feito=feito, **k):
                self.ordem.append(_nome)
                return _feito
            remendo = mock.patch.object(nativos, nome, side_effect=fazer)
            setattr(self, nome, remendo.start())
            self.addCleanup(remendo.stop)

    def test_o_apk_sai_com_as_pecas(self):
        self.preparar_jogo()
        res = self.montador.montar(self.pedido())
        self.assertIn(PECAS_OK, res.relatorio)
        with zipfile.ZipFile(res.arquivo) as z:
            self.assertEqual(z.read("lib/arm64-v8a/libusb.so"), b"usb")
        self.assertLess(self.ordem.index("preparar"), self.ordem.index("serial"))
        self.assertEqual(self.ordem.count("preparar"), 1)
        self.assertEqual(list(self.pastas.downloads.glob("motor-com-pecas-*")), [])
        self.conferir_projeto_limpo()

    def test_motor_temporario_preso_nao_impede_a_limpeza_do_serial(self):
        self.preparar_jogo()
        apagar = Path.unlink

        def preso(caminho, *a, **k):
            if caminho.name.startswith("motor-com-pecas-"):
                raise PermissionError("o antivírus está usando")
            return apagar(caminho, *a, **k)
        with mock.patch.object(Path, "unlink", preso):
            res = self.montador.montar(self.pedido())
        self.assertTrue(res.arquivo.exists())
        self.conferir_projeto_limpo()

    def test_apk_sem_as_pecas_nunca_e_entregue(self):
        self.preparar_jogo()
        with mock.patch.object(nativos, "por_no_motor", side_effect=lambda feitas, motor, destino: motor), \
                self.assertRaisesRegex(ErroGerador, PECAS_FALTANDO.split("{")[0][:40].replace("(", r"\(")):
            self.montador.montar(self.pedido())

    def test_ferramenta_que_falta_para_antes_do_serial(self):
        self.preparar_jogo()
        self.o_que_falta.side_effect = lambda *a: ["Java 17"]
        with self.assertRaisesRegex(ErroGerador, "Java 17"):
            self.montador.montar(self.pedido())
        self.assertNotIn("serial", self.ordem)




if __name__ == "__main__":
    unittest.main()
