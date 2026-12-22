"""O MODO QUIOSQUE: o manifesto binário do APK (axml.py), o complemento pronto (quiosque.dex),
o passo depois da exportação (quiosque.py) e a montagem que o chama (montar.py)."""
import os
import struct
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from ajuda import (FIXTURES, GODOT_FALSO, CasoComPasta, SiteFalso, arquivos_de_jogo, fixture,
                   instalar_pool_falso, ler_dex, zip_github)
from lsgerador import quiosque
from lsgerador.axml import ANDROID, ATRIBUTOS, Axml, ErroAxml, Referencia
from lsgerador.ferramentas import ALIAS_ASSINATURA, Ferramentas
from lsgerador.montar import Montador, Pedido
from lsgerador.util import ErroGerador
from lsgerador.verificar import QUIOSQUE_OK, verificar_apk

#: O manifesto que o Godot 3.6 de verdade exporta (Speed Kids) e o do modelo oficial dele.
EXPORTADO = (FIXTURES / "AndroidManifest_godot36_exportado.bin").read_bytes()
MODELO = (FIXTURES / "AndroidManifest_godot36_modelo.bin").read_bytes()

JOGO_COM_QUIOSQUE = """extends Node

var qk = null

func _ready():
\tif OS.get_name() == "Android" and Engine.has_singleton("LazerQuiosque"):
\t\tqk = Engine.get_singleton("LazerQuiosque")
\t\tqk.definir(true)
"""

#: O código Java de um APK do Godot 3 (de mentira): basta ter a classe dos complementos lá dentro.
DEX_DO_MOTOR = b"dex\n035\x00" + b"\x00" * 64 + b"Lorg/godotengine/godot/plugin/GodotPlugin;" + b"\x00" * 32


def retrato(x: Axml) -> list:
    """Tudo que o manifesto diz, em texto: [(fundura, elemento, {atributo: valor})], na ordem."""
    linhas, fundura = [], 0
    for i, no in enumerate(x.nos):
        if no.tipo == 0x0102:
            atributos = {}
            for at in no.atributos:
                nome = x.palavras[at.nome]
                android = at.ns != 0xFFFFFFFF and x.palavras[at.ns] == ANDROID
                atributos[("android:" if android else "") + nome] = x.atributo(i, nome, android=android)
            linhas.append((fundura, x.nome(i), atributos))
            fundura += 1
        elif no.tipo == 0x0103:
            fundura -= 1
    return linhas


def acrescimos(caso, antes: list, depois: list) -> list:
    """O que entrou em `depois`; falha se algo de `antes` sumiu, mudou ou trocou de lugar."""
    novos, i = [], 0
    for linha in depois:
        if i < len(antes) and linha == antes[i]:
            i += 1
        else:
            novos.append(linha)
    caso.assertEqual(i, len(antes), f"o manifesto perdeu ou mudou: {antes[i] if i < len(antes) else ''}")
    return novos


class TestAxml(unittest.TestCase):
    def test_ler_e_gravar_o_modelo_do_godot_devolve_os_mesmos_bytes(self):
        self.assertEqual(Axml(MODELO).bytes(), MODELO)

    def test_o_manifesto_exportado_so_perde_o_enchimento_do_godot(self):
        # o Godot grava 4 zeros a mais no fim da tabela de palavras; o resto sai byte a byte igual
        x = Axml(EXPORTADO)
        novo = x.bytes()
        self.assertEqual(len(novo), len(EXPORTADO) - 4)
        tabela = struct.unpack_from("<I", EXPORTADO, 12)[0]
        self.assertEqual(novo[8 + tabela - 4:], EXPORTADO[8 + tabela:])
        self.assertEqual(novo[16:8 + tabela - 4], EXPORTADO[16:8 + tabela - 4])
        self.assertEqual(retrato(Axml(novo)), retrato(x))
        self.assertEqual(Axml(novo).bytes(), novo)

    def test_le_o_que_o_manifesto_diz(self):
        x = Axml(EXPORTADO)
        raiz = x.raiz()
        self.assertEqual(x.nome(raiz), "manifest")
        self.assertEqual(x.atributo(raiz, "package", android=False), "br.com.lazersport.speedkids")
        self.assertIsNone(x.atributo(raiz, "package"))   # "package" não é um atributo do Android
        sdk = x.filhos(raiz, "uses-sdk")[0]
        self.assertEqual(x.atributo(sdk, "minSdkVersion"), 19)
        app = x.filhos(raiz, "application")[0]
        telas = x.filhos(app, "activity")
        self.assertEqual([x.atributo(t, "name") for t in telas],
                         ["com.godot.game.GodotApp", "org.godotengine.godot.utils.ProcessPhoenix"])
        self.assertIs(x.atributo(telas[0], "exported"), True)
        self.assertIs(x.atributo(telas[1], "exported"), False)
        self.assertIsInstance(x.atributo(telas[0], "theme"), Referencia)
        self.assertIsNone(x.atributo(telas[0], "noHistory"))
        # filhos() é só o primeiro andar: as categorias estão dentro do intent-filter, não da tela
        self.assertEqual(x.filhos(telas[0], "category"), [])
        filtro = x.filhos(telas[0], "intent-filter")[0]
        self.assertIn("android.intent.category.LAUNCHER", [x.atributo(c, "name") for c in x.filhos(filtro, "category")])

    def test_elemento_novo_entra_como_ultimo_filho_e_o_resto_fica_igual(self):
        x = Axml(EXPORTADO)
        antes = retrato(x)
        app = x.filhos(x.raiz(), "application")[0]
        novo = x.por_elemento(app, "meta-data", {"name": "chave.nova", "value": "valor novo"})
        self.assertEqual(x.nome(novo), "meta-data")
        relido = Axml(x.bytes())
        depois = retrato(relido)
        self.assertEqual(acrescimos(self, antes, depois),
                         [(2, "meta-data", {"android:name": "chave.nova", "android:value": "valor novo"})])
        # último filho de <application>: depois dele só vem o que fecha
        self.assertEqual(relido.filhos(relido.filhos(relido.raiz(), "application")[0])[-1],
                         max(i for i, no in enumerate(relido.nos) if no.tipo == 0x0102))

    def test_atributo_que_o_manifesto_nao_tinha_entra_na_lista_dos_numeros(self):
        x = Axml(EXPORTADO)
        self.assertNotIn(ATRIBUTOS["noHistory"], x.numeros)
        antes, quantos = retrato(x), len(x.numeros)
        app = x.filhos(x.raiz(), "application")[0]
        x.por_elemento(app, "activity", {"name": "a.B", "noHistory": True, "theme": Referencia(0x01030055)})
        relido = Axml(x.bytes())
        # entrou logo depois dos que já tinham número, e a palavra está na mesma posição do número
        self.assertEqual(relido.numeros[quantos], ATRIBUTOS["noHistory"])
        self.assertEqual(relido.palavras[quantos], "noHistory")
        self.assertEqual(len(relido.numeros), quantos + 1)
        # ninguém que já estava lá mudou de valor (as palavras andaram uma casa, os nós acompanharam)
        self.assertEqual(acrescimos(self, antes, retrato(relido)),
                         [(2, "activity", {"android:theme": Referencia(0x01030055), "android:name": "a.B",
                                           "android:noHistory": True})])

    def test_atributos_saem_na_ordem_do_numero_que_o_android_exige(self):
        x = Axml(EXPORTADO)
        app = x.filhos(x.raiz(), "application")[0]
        i = x.por_elemento(app, "activity", {"noHistory": True, "exported": True, "name": "a.B", "enabled": False,
                                             "theme": Referencia(1), "excludeFromRecents": True})
        numeros = [x.numeros[at.nome] for at in x.nos[i].atributos]
        self.assertEqual(numeros, sorted(numeros))
        self.assertEqual(len(numeros), 6)

    def test_tabela_em_utf8_tambem_e_lida_e_regravada(self):
        x = Axml(EXPORTADO)
        x._bandeiras |= 0x100
        em_utf8 = x.bytes()
        self.assertLess(len(em_utf8), len(EXPORTADO))
        y = Axml(em_utf8)
        self.assertEqual(retrato(y), retrato(Axml(EXPORTADO)))
        self.assertEqual(y.bytes(), em_utf8)
        app = y.filhos(y.raiz(), "application")[0]
        y.por_elemento(app, "meta-data", {"name": "ação", "value": "coração ❤ 𝄞"})
        z = Axml(y.bytes())
        self.assertEqual(retrato(z)[-1], (2, "meta-data", {"android:name": "ação", "android:value": "coração ❤ 𝄞"}))

    def test_palavra_com_acento_na_tabela_comum(self):
        x = Axml(MODELO)
        app = x.filhos(x.raiz(), "application")[0]
        x.por_elemento(app, "meta-data", {"name": "ação", "value": "coração ❤ 𝄞"})
        self.assertEqual(retrato(Axml(x.bytes()))[-1],
                         (2, "meta-data", {"android:name": "ação", "android:value": "coração ❤ 𝄞"}))

    def test_arquivo_que_nao_e_manifesto_e_recusado_com_explicacao(self):
        for ruim in (b"", b"<?xml version='1.0'?><manifest/>", EXPORTADO[:300], EXPORTADO[:-8],
                     b"\x03\x00\x08\x00" + os.urandom(500)):
            with self.assertRaises(ErroAxml):
                Axml(ruim)

    def test_atributo_que_o_gerador_nao_conhece_e_recusado(self):
        x = Axml(EXPORTADO)
        app = x.filhos(x.raiz(), "application")[0]
        with self.assertRaises(ErroAxml):
            x.por_elemento(app, "meta-data", {"inventado": "x"})
        with self.assertRaises(ErroAxml):
            x.por_elemento(app, "meta-data", {"name": object()})


class TestManifestoDoQuiosque(unittest.TestCase):
    def test_acrescenta_so_as_entradas_do_quiosque(self):
        for original in (EXPORTADO, MODELO):
            antes = retrato(Axml(original))
            depois = retrato(Axml(quiosque.mudar_manifesto(original)))
            self.assertEqual(acrescimos(self, antes, depois), [
                (4, "category", {"android:name": "android.intent.category.LEANBACK_LAUNCHER"}),
                (2, "meta-data", {"android:name": "org.godotengine.plugin.v1.LazerQuiosque",
                                  "android:value": "br.com.lazersport.kids.Quiosque"}),
                # a tela da tecla Home entra DESLIGADA: o jogo liga quando abre e pede o quiosque
                # ...e com a afinidade de tarefa VAZIA, para o Android não a confundir com o jogo
                (2, "activity", {"android:theme": Referencia(0x01030055), "android:name": "br.com.lazersport.kids.Inicio",
                                 "android:enabled": False, "android:exported": True, "android:taskAffinity": "",
                                 "android:excludeFromRecents": True}),
                (3, "intent-filter", {}),
                (4, "action", {"android:name": "android.intent.action.MAIN"}),
                (4, "category", {"android:name": "android.intent.category.HOME"}),
                (4, "category", {"android:name": "android.intent.category.DEFAULT"}),
            ])

    def test_a_tela_de_entrada_nao_divide_a_tarefa_com_o_jogo(self):
        """No emulador do Android 11, com a afinidade igual à do jogo (e o pedido antigo), a abertura do jogo
        era descartada ao ligar o aparelho: a tela de entrada sai com a afinidade vazia e a do jogo não muda."""
        for original in (EXPORTADO, MODELO):
            x = Axml(quiosque.mudar_manifesto(original))
            app = x.filhos(x.raiz(), "application")[0]
            telas = {x.atributo(t, "name"): x.atributo(t, "taskAffinity") for t in x.filhos(app, "activity")}
            self.assertEqual(telas["br.com.lazersport.kids.Inicio"], "")
            self.assertIsNone(telas["com.godot.game.GodotApp"])   # a do jogo fica a de fábrica (o pacote)

    def test_a_marca_da_tv_entra_no_filtro_da_tela_do_jogo(self):
        x = Axml(quiosque.mudar_manifesto(EXPORTADO))
        app = x.filhos(x.raiz(), "application")[0]
        jogo = [t for t in x.filhos(app, "activity") if x.atributo(t, "name") == "com.godot.game.GodotApp"][0]
        filtro = x.filhos(jogo, "intent-filter")[0]
        categorias = [x.atributo(c, "name") for c in x.filhos(filtro, "category")]
        self.assertIn("android.intent.category.LAUNCHER", categorias)          # continua na lista de apps
        self.assertIn("android.intent.category.LEANBACK_LAUNCHER", categorias)

    def test_aplicar_duas_vezes_nao_repete_nada(self):
        uma = quiosque.mudar_manifesto(EXPORTADO)
        self.assertEqual(quiosque.mudar_manifesto(uma), uma)

    def test_manifesto_sem_a_tela_do_jogo_e_recusado(self):
        x = Axml(EXPORTADO)
        # tira a categoria LAUNCHER: fica sem "a tela que abre o jogo"
        for no in x.nos:
            for at in no.atributos:
                if at.tipo == 0x03 and x.palavras[at.dado] == "android.intent.category.LAUNCHER":
                    x.palavras[at.dado] = "outra.categoria"
        with self.assertRaises(ErroGerador) as erro:
            quiosque.mudar_manifesto(x.bytes())
        self.assertIn("modo quiosque", str(erro.exception))
        self.assertIn("tela que abre o jogo", str(erro.exception))

    def test_lixo_no_lugar_do_manifesto_e_recusado(self):
        with self.assertRaises(ErroGerador) as erro:
            quiosque.mudar_manifesto(b"\x03\x00\x08\x00" + os.urandom(500))
        self.assertIn("modo quiosque", str(erro.exception))

    def test_android_minimo(self):
        self.assertEqual(quiosque.android_minimo(EXPORTADO), 19)
        self.assertEqual(quiosque.android_minimo(b"lixo"), 19)
        self.assertEqual(quiosque.android_minimo(b"lixo", padrao=21), 21)


class TestJogoPede(CasoComPasta):
    def projeto(self, arquivos: dict) -> Path:
        raiz = self.tmp / "jogo"
        for nome, texto in arquivos.items():
            (raiz / nome).parent.mkdir(parents=True, exist_ok=True)
            (raiz / nome).write_text(texto, encoding="utf-8")
        return raiz

    def test_jogo_que_chama_o_complemento_pede(self):
        self.assertTrue(quiosque.jogo_pede(self.projeto({"project.godot": "", "jogo.gd": JOGO_COM_QUIOSQUE})))
        self.assertTrue(quiosque.jogo_pede(self.projeto({"x/y/z.gd": "var q = Engine.get_singleton('LazerQuiosque')\n"})))

    def test_jogo_que_nao_chama_nao_pede(self):
        self.assertFalse(quiosque.jogo_pede(self.projeto({"project.godot": "", "jogo.gd": "extends Node\n"})))
        self.assertFalse(quiosque.jogo_pede(self.tmp / "nao-existe"))

    def test_so_vale_o_codigo_que_o_godot_enxerga(self):
        # falar do quiosque num texto, num comentário sem as aspas, numa pasta que o Godot ignora: não pede
        self.assertFalse(quiosque.jogo_pede(self.projeto({
            "README.md": 'O jogo usa Engine.get_singleton("LazerQuiosque").\n',
            "jogo.gd": "extends Node\n# o LazerQuiosque fica para depois\n",
            ".import/velho.gd": JOGO_COM_QUIOSQUE,
            "montagem/.gdignore": "",
            "montagem/exemplo.gd": JOGO_COM_QUIOSQUE,
        })))


class TestComplementoPronto(unittest.TestCase):
    """O quiosque.dex que vai dentro do Gerador (compilado dos .java de ferramentas_dev/quiosque)."""

    QUIOSQUE = "Lbr/com/lazersport/kids/Quiosque;"
    DO_GODOT = "Lorg/godotengine/godot/plugin/GodotPlugin;"

    def setUp(self):
        self.dados = quiosque.DEX.read_bytes()
        self.definidas, self.mencionadas = ler_dex(self.dados)

    def test_e_um_dex_com_as_classes_do_quiosque_e_so_elas(self):
        self.assertEqual(self.dados[:4], b"dex\n")
        self.assertEqual(struct.unpack_from("<I", self.dados, 32)[0], len(self.dados))  # tamanho declarado
        self.assertEqual(sorted(self.definidas), ["Lbr/com/lazersport/kids/Inicio;", "Lbr/com/lazersport/kids/Papel;",
                                                  "Lbr/com/lazersport/kids/Quiosque$1;",
                                                  "Lbr/com/lazersport/kids/Quiosque$2;", self.QUIOSQUE])
        # as classes do Godot NÃO entram: as de verdade já estão no APK (duas iguais = APK que não abre)
        self.assertFalse([c for c in self.definidas if "godotengine" in c])

    def test_os_nomes_batem_com_o_que_o_gerador_escreve_no_manifesto(self):
        self.assertIn(quiosque._classe_no_dex(quiosque.CLASSE).decode(), self.definidas)
        self.assertIn(quiosque._classe_no_dex(quiosque.INICIO).decode(), self.definidas)
        self.assertIn(quiosque.NOME.encode(), self.dados)   # o nome pelo qual o jogo chama

    def test_oferece_ao_jogo_os_tres_metodos_com_os_tipos_que_o_jogo_usa(self):
        dele = self.definidas[self.QUIOSQUE]
        self.assertIn(("definir", "(Z)V"), dele)              # qk.definir(true/false)
        self.assertIn(("e_inicio", "()Z"), dele)              # bool(qk.e_inicio())
        self.assertIn(("escolher_inicio", "()V"), dele)       # qk.escolher_inicio()
        self.assertIn(("getPluginName", "()Ljava/lang/String;"), dele)
        self.assertIn(("getPluginMethods", "()Ljava/util/List;"), dele)
        for nome in (b"definir", b"e_inicio", b"escolher_inicio"):   # a lista que o Godot lê
            self.assertIn(nome, self.dados)

    def test_so_usa_do_godot_o_que_o_motor_3_6_de_verdade_tem(self):
        # conferido no classes.dex do modelo oficial do Godot 3.6: GodotPlugin tem <init>(Godot),
        # getActivity(), getPluginName() e getPluginMethods(). Do Godot o complemento só chama o <init>;
        # o getActivity ele herda (por isso aparece como chamada na própria classe).
        do_godot = {c: m for c, m in self.mencionadas.items() if "godotengine" in c}
        self.assertEqual(do_godot, {self.DO_GODOT: {("<init>", "(Lorg/godotengine/godot/Godot;)V")}})
        herdados = self.mencionadas[self.QUIOSQUE] - self.definidas[self.QUIOSQUE]
        self.assertEqual(herdados, {("getActivity", "()Landroid/app/Activity;")})

    def test_fechado_no_meio_da_abertura_o_jogo_sai_limpo_em_vez_de_cair(self):
        """Ao ligar o aparelho o Android 7.1 às vezes fecha a tela do jogo e abre de novo. Com o motor ainda
        subindo a desmontagem do Godot cai, e a queda faz o Android esquecer quem é a tela inicial."""
        self.assertIn(("onMainDestroy", "()V"), self.definidas[self.QUIOSQUE])
        self.assertIn(("killProcess", "(I)V"), self.mencionadas["Landroid/os/Process;"])

    def test_a_tela_da_tecla_home_e_uma_tela_do_android(self):
        self.assertIn(("onCreate", "(Landroid/os/Bundle;)V"), self.definidas["Lbr/com/lazersport/kids/Inicio;"])
        self.assertIn(("<init>", "()V"), self.definidas["Lbr/com/lazersport/kids/Inicio;"])   # o Android cria

    def test_a_tecla_home_nunca_abre_uma_segunda_copia_do_jogo(self):
        """Até o Android 11 a tela do Godot é uma tela comum: um pedido diferente do que abriu o jogo faz o
        Android abrir OUTRA por cima, e o Godot cai (visto nos emuladores do Android 7.1 e 9). A abertura é
        a de uma lista de apps comum, com SINGLE_TOP, e sem o RESET_TASK_IF_NEEDED do pedido antigo (que,
        com a afinidade igual à do jogo, o Android 11 descartava)."""
        raiz = Path(quiosque.__file__).resolve().parents[1] / "ferramentas_dev"
        if not raiz.is_dir():
            self.skipTest("o Gerador empacotado não leva os fontes")
        fonte = next((raiz / "quiosque" / "src").rglob("Inicio.java")).read_text(encoding="utf-8")
        abrir = fonte[fonte.index("private void abrirOJogo()"):fonte.index("private boolean jogoNaoAbre()")]
        self.assertIn("Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP", abrir)
        self.assertNotIn("RESET_TASK_IF_NEEDED", abrir)
        self.assertIn("new Intent(Intent.ACTION_MAIN)", abrir)
        self.assertIn("addCategory(Intent.CATEGORY_LAUNCHER)", abrir)
        self.assertNotIn("startActivity(achado)", abrir)   # o pedido pronto do Android leva o pacote junto
        # ...e o complemento pronto foi compilado DESTE fonte: usa só o que ele usa do Intent
        usados = {m for m, _ in self.mencionadas.get("Landroid/content/Intent;", set())}
        self.assertLessEqual({"addCategory", "setComponent", "getComponent", "addFlags", "setClassName"}, usados)

    def test_os_fontes_estao_no_repositorio(self):
        raiz = Path(quiosque.__file__).resolve().parents[1] / "ferramentas_dev"
        if not raiz.is_dir():
            self.skipTest("o Gerador empacotado não leva os fontes")
        fontes = sorted(p.name for p in (raiz / "quiosque" / "src").rglob("*.java"))
        self.assertEqual(fontes, ["Inicio.java", "Papel.java", "Quiosque.java"])
        self.assertTrue((raiz / "compilar_quiosque.py").is_file())


def apk_exportado(caminho: Path, manifesto: bytes = EXPORTADO, codigo: bytes = DEX_DO_MOTOR) -> Path:
    """Um APK como o Godot 3.6 entrega: manifesto de verdade, código Java, motor, jogo e assinatura."""
    with zipfile.ZipFile(caminho, "w") as z:
        z.writestr("META-INF/com/android/build/gradle/app-metadata.properties", "appMetadataVersion=1.1\n")
        z.writestr("classes.dex", codigo, zipfile.ZIP_DEFLATED)
        z.writestr("lib/arm64-v8a/libgodot_android.so", b"\x7fELF" + os.urandom(3000), zipfile.ZIP_DEFLATED)
        z.writestr("AndroidManifest.xml", manifesto, zipfile.ZIP_DEFLATED)
        z.writestr("resources.arsc", b"\x02\x00\x0c\x00" + os.urandom(600), zipfile.ZIP_STORED)
        z.writestr("assets/project.binary", b"ECFG" + os.urandom(200), zipfile.ZIP_STORED)
        z.writestr("assets/jogo.gde", os.urandom(900), zipfile.ZIP_DEFLATED)
        z.writestr("META-INF/androidx.core_core.version", "1.8.0\n", zipfile.ZIP_DEFLATED)
        z.writestr("META-INF/CERT.SF", "Signature-Version: 1.0\n", zipfile.ZIP_DEFLATED)
        z.writestr("META-INF/CERT.RSA", os.urandom(300), zipfile.ZIP_DEFLATED)
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n", zipfile.ZIP_DEFLATED)
    return caminho


class FerramentasDeMentira:
    """Faz o papel do java + d8 + zipalign + apksigner: o mesmo efeito, sem Android SDK."""

    def __init__(self, falhar_em: str = ""):
        self.falhar_em = falhar_em
        self.chamadas = []
        self.senhas = []

    def __call__(self, cmd, cwd=None, env=None, saida=None, cancelar=None, timeout=None, entrada=None):
        cmd = [str(c) for c in cmd]
        if "com.android.tools.r8.D8" in cmd:
            passo = "d8"
        elif Path(cmd[0]).stem == "zipalign":
            passo = "zipalign"
        else:
            passo = cmd[cmd.index("-jar") + 2]   # sign | verify
        self.chamadas.append((passo, cmd))
        self.senhas.append((env or {}).get(quiosque._SENHA))
        if passo == self.falhar_em:
            saida("Picked up JAVA_TOOL_OPTIONS: -Dnada")
            saida(f"Error: {passo} quebrou de mentira")
            return 1
        if passo == "d8":
            destino = Path(cmd[cmd.index("--output") + 1])
            entradas = cmd[cmd.index("--output") + 2:]
            (destino / "classes.dex").write_bytes(b"".join(Path(e).read_bytes() for e in entradas))
        elif passo == "zipalign":
            Path(cmd[-1]).write_bytes(Path(cmd[-2]).read_bytes())
        elif passo == "sign":
            destino = Path(cmd[cmd.index("--out") + 1])
            destino.write_bytes(Path(cmd[-1]).read_bytes())
            with zipfile.ZipFile(destino, "a") as z:
                z.writestr("META-INF/LAZERSPO.SF", "Signature-Version: 1.0\n")
                z.writestr("META-INF/LAZERSPO.RSA", os.urandom(200))
                z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        elif passo == "verify":
            saida("WARNING: META-INF/androidx.core_core.version not protected by signature. Delete or move it.")
        return 0


class CasoComFerramentas(CasoComPasta):
    """Um PC com o Java, o Android SDK e a chave de assinatura (arquivos de mentira nos lugares certos)."""

    def setUp(self):
        super().setUp()
        self.fer = Ferramentas(self.pastas, self.conf, log=self.log)
        self.instalar_sdk()

    def instalar_sdk(self, versao="35.0.1", sem=()):
        for nome in ("java", "java.exe"):
            (self.fer.pasta_jdk / "bin").mkdir(parents=True, exist_ok=True)
            (self.fer.pasta_jdk / "bin" / nome).write_bytes(b"")
        pasta = self.fer.sdk / "build-tools" / versao
        (pasta / "lib").mkdir(parents=True, exist_ok=True)
        for nome in ("lib/d8.jar", "lib/apksigner.jar", "zipalign", "zipalign.exe"):
            if nome not in sem:
                (pasta / nome).write_bytes(b"")
        self.fer.keystore.write_bytes(b"chave de mentira")
        return pasta


class TestFerramentasDoQuiosque(CasoComFerramentas):
    def test_pc_pronto_nao_falta_nada(self):
        self.assertEqual(quiosque.o_que_falta(self.fer), [])
        onde = quiosque.ferramentas(self.fer)
        self.assertEqual(onde["d8"].name, "d8.jar")
        self.assertEqual(onde["java"].parent, self.fer.pasta_jdk / "bin")
        self.assertEqual(onde["complemento"], quiosque.DEX)

    def test_pc_vazio_diz_o_que_falta(self):
        vazio = Ferramentas(type(self.pastas)(self.tmp / "outro").criar(), self.conf, log=self.log)
        falta = quiosque.o_que_falta(vazio)
        self.assertIn("Java 17", falta)
        self.assertIn("Chave de assinatura", falta)
        self.assertTrue(any("Android SDK" in item for item in falta))
        with self.assertRaises(ErroGerador) as erro:
            quiosque.aplicar(apk_exportado(self.tmp / "a.apk"), vazio, "senha", log=self.log,
                             rodar_fn=FerramentasDeMentira())
        self.assertIn("Java 17", str(erro.exception))

    def test_usa_o_build_tools_mais_novo_que_tem_tudo(self):
        self.instalar_sdk("36.0.0", sem=("lib/d8.jar",))      # mais novo, mas incompleto
        self.instalar_sdk("9.0.0")                             # completo, mas mais velho ("9" < "35")
        self.assertEqual(quiosque.ferramentas(self.fer)["d8"].parent.parent.name, "35.0.1")
        self.assertEqual(self.fer.build_tools("lib/apksigner.jar").name, "36.0.0")
        self.assertIsNone(self.fer.build_tools("nao-existe.jar"))


class TestAplicar(CasoComFerramentas):
    def aplicar(self, apk, **kw):
        self.tools = kw.pop("tools", None) or FerramentasDeMentira()
        quiosque.aplicar(apk, self.fer, "s3nh4-da-chave", log=self.log, rodar_fn=self.tools, **kw)

    def test_na_segunda_montagem_nao_converte_de_novo(self):
        apks = []
        for vez, passos in enumerate((["d8", "zipalign", "sign", "verify"], ["zipalign", "sign", "verify"])):
            apks.append(apk_exportado(self.tmp / f"JOGO-{vez}.apk"))
            self.aplicar(apks[-1])
            self.assertEqual([p for p, _ in self.tools.chamadas], passos)
        codigos = []
        for apk in apks:
            with zipfile.ZipFile(apk) as z:
                self.assertEqual(quiosque.faltas_no_apk(z), [])
                codigos.append(z.read("classes.dex"))
        self.assertEqual(codigos[0], codigos[1])
        # outro d8: o guardado não serve
        (self.fer.sdk / "build-tools" / "35.0.1" / "lib" / "d8.jar").write_bytes(b"outro")
        self.aplicar(apk_exportado(self.tmp / "JOGO-2.apk"))
        self.assertEqual(self.tools.chamadas[0][0], "d8")

    def test_coloca_o_quiosque_e_assina_de_novo(self):
        apk = apk_exportado(self.tmp / "JOGO-N0001.montando.apk")
        with zipfile.ZipFile(apk) as z:
            antes = {i.filename: (i.compress_type, z.read(i)) for i in z.infolist()}
        self.aplicar(apk)
        with zipfile.ZipFile(apk) as z:
            depois = {i.filename: (i.compress_type, z.read(i)) for i in z.infolist()}
            self.assertEqual(quiosque.faltas_no_apk(z), [])
        # o manifesto ganhou o quiosque; o código Java é o do motor + o complemento
        self.assertEqual(depois["AndroidManifest.xml"][1], quiosque.mudar_manifesto(EXPORTADO))
        self.assertEqual(depois["classes.dex"][1], DEX_DO_MOTOR + quiosque.DEX.read_bytes())
        # a assinatura antiga saiu (não vale mais); a nova é a do Gerador
        self.assertNotIn("META-INF/CERT.SF", depois)
        self.assertNotIn("META-INF/CERT.RSA", depois)
        self.assertIn("META-INF/LAZERSPO.SF", depois)
        # todo o resto está lá, com o mesmo conteúdo e guardado do mesmo jeito (compactado ou não)
        for nome, (jeito, dados) in antes.items():
            if nome in ("AndroidManifest.xml", "classes.dex") or nome.startswith("META-INF/CERT") \
                    or nome == "META-INF/MANIFEST.MF":
                continue
            self.assertEqual(depois[nome], (jeito, dados), nome)
        self.assertEqual(depois["resources.arsc"][0], zipfile.ZIP_STORED)   # o Android exige sem compactar
        self.assertEqual(depois["AndroidManifest.xml"][0], zipfile.ZIP_DEFLATED)
        # a ordem das ferramentas, e nada sobrando na pasta do Gerador
        self.assertEqual([passo for passo, _ in self.tools.chamadas], ["d8", "zipalign", "sign", "verify"])
        self.assertEqual(list(self.pastas.downloads.iterdir()), [])
        self.assertEqual([p.name for p in self.tmp.glob("*.apk*")], [apk.name])

    def test_as_ferramentas_recebem_o_que_precisam(self):
        apk = apk_exportado(self.tmp / "a.apk")
        self.aplicar(apk)
        chamadas = dict(self.tools.chamadas)
        d8 = chamadas["d8"]
        self.assertEqual(d8[d8.index("--min-api") + 1], "19")           # o do manifesto do jogo
        self.assertIn("--release", d8)
        self.assertEqual(Path(d8[-1]), quiosque.DEX)                     # o complemento entra junto
        self.assertEqual(Path(d8[-2]).name, "classes.dex")
        self.assertEqual(chamadas["zipalign"][1:4], ["-f", "-p", "4"])
        sign = chamadas["sign"]
        self.assertEqual(sign[sign.index("--ks") + 1], str(self.fer.keystore))   # a MESMA chave do Gerador
        self.assertEqual(sign[sign.index("--ks-key-alias") + 1], ALIAS_ASSINATURA)
        # a senha da chave vai por variável de ambiente: não aparece na linha de comando nem no log
        self.assertEqual(set(self.tools.senhas), {"s3nh4-da-chave"})
        for _, cmd in self.tools.chamadas:
            self.assertNotIn("s3nh4-da-chave", " ".join(cmd))
        self.assertNotIn("s3nh4-da-chave", "\n".join(self.logs))
        # os recados do Java e do apksigner que não são erro ficam fora do log
        self.assertNotIn("Picked up", "\n".join(self.logs))
        self.assertNotIn("not protected by signature", "\n".join(self.logs))

    def test_ferramenta_que_falha_deixa_o_apk_como_estava(self):
        for passo, nome in (("d8", "d8"), ("zipalign", "zipalign"), ("sign", "apksigner"), ("verify", "apksigner")):
            apk = apk_exportado(self.tmp / f"{passo}.apk")
            original = apk.read_bytes()
            with self.assertRaises(ErroGerador) as erro:
                self.aplicar(apk, tools=FerramentasDeMentira(falhar_em=passo))
            texto = str(erro.exception)
            self.assertIn("modo quiosque", texto)
            self.assertIn(nome, texto)
            self.assertIn("quebrou de mentira", texto)       # o motivo que a ferramenta deu
            self.assertNotIn("Picked up", texto)
            self.assertEqual(apk.read_bytes(), original)
            self.assertEqual(list(self.pastas.downloads.iterdir()), [])

    def test_motor_que_nao_aceita_complemento_e_recusado(self):
        apk = apk_exportado(self.tmp / "a.apk", codigo=b"dex\n035\x00" + os.urandom(300))
        original = apk.read_bytes()
        with self.assertRaises(ErroGerador) as erro:
            self.aplicar(apk)
        self.assertIn("não aceita o complemento", str(erro.exception))
        self.assertEqual(self.tools.chamadas, [])
        self.assertEqual(apk.read_bytes(), original)

    def test_arquivo_que_nao_e_apk_e_recusado(self):
        ruim = self.tmp / "a.apk"
        ruim.write_bytes(b"isto nao e um zip")
        with self.assertRaises(ErroGerador):
            self.aplicar(ruim)
        self.assertEqual(ruim.read_bytes(), b"isto nao e um zip")

    def test_quiosque_que_nao_ficou_inteiro_e_recusado(self):
        # um "d8" que devolve só o código do motor, sem o complemento
        class SemComplemento(FerramentasDeMentira):
            def __call__(self, cmd, **kw):
                codigo = super().__call__(cmd, **kw)
                if self.chamadas[-1][0] == "d8":
                    destino = Path([str(c) for c in cmd][[str(c) for c in cmd].index("--output") + 1])
                    (destino / "classes.dex").write_bytes(DEX_DO_MOTOR)
                return codigo

        apk = apk_exportado(self.tmp / "a.apk")
        original = apk.read_bytes()
        with self.assertRaises(ErroGerador) as erro:
            self.aplicar(apk, tools=SemComplemento())
        self.assertIn("não ficou inteiro", str(erro.exception))
        self.assertEqual(apk.read_bytes(), original)

    def test_faltas_no_apk_diz_o_que_falta(self):
        with zipfile.ZipFile(apk_exportado(self.tmp / "sem.apk")) as z:
            faltas = quiosque.faltas_no_apk(z)
        self.assertEqual(len(faltas), 4)   # complemento no manifesto, tela da Home, marca da TV, código Java
        # a tela de entrada com a afinidade do jogo (como era antes da correção) também é falta
        x = Axml(quiosque.mudar_manifesto(EXPORTADO))
        app = x.filhos(x.raiz(), "application")[0]
        tela = [t for t in x.filhos(app, "activity") if x.atributo(t, "name") == quiosque.INICIO][0]
        x.nos[tela].atributos = [at for at in x.nos[tela].atributos if x.palavras[at.nome] != "taskAffinity"]
        with zipfile.ZipFile(apk_exportado(self.tmp / "afim.apk", manifesto=x.bytes())) as z:
            faltas = quiosque.faltas_no_apk(z)
        self.assertEqual([f for f in faltas if "divide a tarefa" in f],
                         ["a tela de entrada divide a tarefa com o jogo (no Android 8 a 11 o jogo "
                          "não abriria sozinho ao ligar)"])
        apk = apk_exportado(self.tmp / "com.apk")
        self.aplicar(apk)
        with zipfile.ZipFile(apk) as z:
            self.assertEqual(quiosque.faltas_no_apk(z), [])


VARIANTE = {"id": "speed-kids", "nome": "Speed Kids (TV Box)", "repo": "Bochino693/car-beta", "ref": "main",
            "pasta": "", "motor": "3.6", "preset": "Android (TV Box)", "plataforma": "android"}


class TestMontarComQuiosque(CasoComFerramentas):
    """A montagem inteira (com o Godot de mentira): quem pede o quiosque sai com ele; quem não pede, não."""

    def preparar(self, jogo_gd=JOGO_COM_QUIOSQUE, variante=None, presets="presets_grid_blast_36.cfg", **montador):
        self.v = dict(variante or VARIANTE)
        arquivos = arquivos_de_jogo(motor=self.v["motor"], com_trava=False, presets=None)
        arquivos["export_presets.cfg"] = fixture(presets)
        arquivos["main.gd"] = jogo_gd
        self.site = SiteFalso(zip_github(self.tmp / "fonte.zip", arquivos), jogo="speed-kids")
        instalar_pool_falso(self.fer, self.v["motor"], self.v["plataforma"], tamanho=int(self.conf["tamanho_pool"]))
        ambiente = mock.patch.dict(os.environ, {"GODOT_FALSO_MODO": "ok",
                                                "GODOT_FALSO_ESPIAO": str(self.tmp / "espiao.jsonl")})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.chamadas = []
        montador.setdefault("quiosque_fn", self.quiosque_de_mentira)
        if montador["quiosque_fn"] is None:
            del montador["quiosque_fn"]   # o de verdade
        self.montador = Montador(self.site, self.fer, self.pastas, self.conf, log=self.log,
                                 godot_cmd=[sys.executable, str(GODOT_FALSO)], **montador)

    def quiosque_de_mentira(self, apk, fer, senha, log=None, cancelar=None):
        """Como o de verdade: o APK sai com o manifesto e o código Java do quiosque, e assinado."""
        self.chamadas.append((Path(apk).name, senha))
        novo = Path(str(apk) + ".novo")
        with zipfile.ZipFile(apk) as entrada, zipfile.ZipFile(novo, "w", zipfile.ZIP_DEFLATED) as saida:
            for info in entrada.infolist():
                dados = entrada.read(info)
                saida.writestr(info, quiosque.mudar_manifesto(EXPORTADO) if info.filename == "AndroidManifest.xml" else dados)
            saida.writestr("classes.dex", DEX_DO_MOTOR + quiosque.DEX.read_bytes())
        os.replace(novo, apk)

    def pedido(self, **kw):
        base = dict(variante=self.v, jogo="speed-kids", titulo="Speed Kids", nova=True, estabelecimento="Bar do Ze")
        base.update(kw)
        return Pedido(**base)

    def test_jogo_que_pede_sai_com_o_quiosque(self):
        self.preparar()
        res = self.montador.montar(self.pedido())
        self.assertEqual(self.chamadas, [("SPEED-KIDS-N0007.montando.apk", self.conf.senha_da_assinatura())])
        self.assertIn(QUIOSQUE_OK, res.relatorio)
        with zipfile.ZipFile(res.arquivo) as z:
            self.assertEqual(quiosque.faltas_no_apk(z), [])
            self.assertTrue(any("licenca_local" in n for n in z.namelist()))   # a trava continua lá
        registro = "\n".join(self.logs)
        self.assertIn("Este jogo pede o modo quiosque", registro)
        self.assertIn("Colocando o modo quiosque", registro)
        self.assertLess(registro.index("Colocando o modo quiosque"), registro.index("Conferindo o arquivo pronto"))
        self.assertEqual(len(self.site.registrados), 1)
        # o que foi registrado no site é o arquivo FINAL (já com o quiosque)
        self.assertEqual(self.site.registrados[0]["tamanho"], res.arquivo.stat().st_size)

    def test_jogo_que_nao_pede_sai_como_sempre(self):
        self.preparar(jogo_gd="extends Node\n")
        res = self.montador.montar(self.pedido())
        self.assertEqual(self.chamadas, [])
        self.assertNotIn("quiosque", res.relatorio.lower())
        self.assertNotIn("quiosque", "\n".join(self.logs).lower())

    def test_sem_trava_tambem_leva_o_quiosque(self):
        self.preparar()
        res = self.montador.montar(self.pedido(sem_trava=True))
        self.assertEqual(len(self.chamadas), 1)
        self.assertIn(QUIOSQUE_OK, res.relatorio)
        self.assertEqual(self.site.criadas, [])

    def test_windows_nao_tem_quiosque(self):
        variante = dict(VARIANTE, id="speed-kids-windows", plataforma="windows", preset="Windows Desktop")
        self.preparar(variante=variante, presets="presets_slam_36.cfg")
        res = self.montador.montar(self.pedido())
        self.assertEqual(self.chamadas, [])
        self.assertNotIn("quiosque", res.relatorio.lower())

    def test_godot_4_sai_sem_o_quiosque_e_avisa(self):
        variante = dict(VARIANTE, motor="4.6.1", preset="Android TV Box")
        self.preparar(variante=variante, presets="presets_beta7_461.cfg")
        res = self.montador.montar(self.pedido())
        self.assertEqual(self.chamadas, [])
        self.assertTrue(any("modo quiosque" in a and "SEM ele" in a for a in res.avisos), res.avisos)

    def test_apk_que_ficou_sem_o_quiosque_e_reprovado(self):
        self.preparar(quiosque_fn=lambda *a, **k: None)   # um passo que "esquece" de colocar
        with self.assertRaises(ErroGerador) as erro:
            self.montador.montar(self.pedido())
        self.assertIn("MODO QUIOSQUE", str(erro.exception))
        saida = Path(self.conf["pasta_saida"])
        self.assertEqual(sorted(p.name for p in saida.iterdir()), ["SPEED-KIDS-N0007.REPROVADO.apk"])
        self.assertEqual(self.site.registrados, [])

    def test_passo_que_falha_nao_entrega_apk_e_ensina_a_tentar_de_novo(self):
        def falha(*a, **k):
            raise ErroGerador("Não consegui colocar o modo quiosque no APK: o d8 falhou (código 1).")

        self.preparar(quiosque_fn=falha)
        with self.assertRaises(ErroGerador) as erro:
            self.montador.montar(self.pedido())
        self.assertIn("o d8 falhou", str(erro.exception))
        self.assertIn("JÁ FOI CRIADO", str(erro.exception))     # o serial existe: dá para tentar sem criar outro
        self.assertEqual(list(Path(self.conf["pasta_saida"]).iterdir()), [])
        self.assertEqual(self.site.registrados, [])

    def test_pc_sem_as_ferramentas_para_antes_de_gastar_o_serial(self):
        self.preparar(quiosque_fn=None)
        (self.fer.sdk / "build-tools" / "35.0.1" / "lib" / "d8.jar").unlink()
        with self.assertRaises(ErroGerador) as erro:
            self.montador.montar(self.pedido())
        self.assertIn("modo quiosque", str(erro.exception))
        self.assertIn("Android SDK (d8)", str(erro.exception))
        self.assertIn("Nada foi gerado", str(erro.exception))
        self.assertEqual(self.site.criadas, [])                 # nenhuma máquina criada à toa
        self.assertNotIn("JÁ FOI CRIADO", str(erro.exception))

    def test_o_idsig_do_assinador_nao_fica_na_pasta_de_saida(self):
        self.preparar(jogo_gd="extends Node\n")
        saida = Path(self.conf["pasta_saida"])
        saida.mkdir(parents=True, exist_ok=True)
        (saida / "SPEED-KIDS-N0007.montando.apk.idsig").write_bytes(b"sobra do assinador")
        res = self.montador.montar(self.pedido())
        self.assertEqual([p.name for p in saida.iterdir()], [res.arquivo.name])


class TestConferenciaDoQuiosque(CasoComFerramentas):
    def test_conferir_sem_pedir_nao_fala_de_quiosque(self):
        apk = apk_exportado(self.tmp / "a.apk")
        rel = verificar_apk(apk, "3.6", False, "", "", sem_trava=True)
        self.assertNotIn("quiosque", rel.texto().lower())

    def test_conferir_pedindo_reprova_o_que_nao_tem_e_aprova_o_que_tem(self):
        apk = apk_exportado(self.tmp / "a.apk")
        rel = verificar_apk(apk, "3.6", False, "", "", sem_trava=True, quiosque=True)
        self.assertTrue(any("MODO QUIOSQUE" in e for e in rel.erros))
        quiosque.aplicar(apk, self.fer, "senha", log=self.log, rodar_fn=FerramentasDeMentira())
        rel = verificar_apk(apk, "3.6", False, "", "", sem_trava=True, quiosque=True)
        self.assertFalse([e for e in rel.erros if "QUIOSQUE" in e])
        self.assertIn(QUIOSQUE_OK, rel.ok_itens)


if __name__ == "__main__":
    unittest.main()
