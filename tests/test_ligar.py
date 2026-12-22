"""O jogo liga com o aparelho, e o Android só pergunta depois do ativador (ligar.py)."""
import re
import unittest
import zipfile
from pathlib import Path

from ajuda import CasoComPasta
from lsgerador import ligar, nativos, trava
from lsgerador.axml import Axml
from lsgerador.util import ErroGerador
from test_nativos import MANIFESTO, zip_de

FONTES = Path(ligar.__file__).resolve().parents[1] / "ferramentas_dev" / "ligar" / "src"
LIGOU = "android.intent.action.BOOT_COMPLETED"


def resumo(dados: bytes) -> dict:
    x = Axml(dados)
    app = x.filhos(x.raiz(), "application")[0]
    return {"aplicacao": x.atributo(app, "name"),
            "permissoes": [x.atributo(i, "name") for i in x.filhos(x.raiz(), "uses-permission")],
            "recados": {x.atributo(i, "name"): x.atributo(i, "value") for i in x.filhos(app, "meta-data")},
            "avisos": {x.atributo(i, "name"): [x.atributo(a, "name") for f in x.filhos(i, "intent-filter")
                                              for a in x.filhos(f, "action")] for i in x.filhos(app, "receiver")},
            "abertos": {x.atributo(i, "name"): x.atributo(i, "exported") for i in x.filhos(app, "receiver")}}


class TestManifesto(unittest.TestCase):
    def test_todo_apk_ganha_o_abre_sozinho(self):
        r = resumo(ligar.mudar_manifesto(MANIFESTO, sem_trava=False))
        self.assertEqual(r["aplicacao"], ligar.APLICACAO)
        self.assertIn(LIGOU, r["avisos"][ligar.AVISO])
        self.assertIs(r["abertos"][ligar.AVISO], True)      # o Android 12+ não instala sem isto escrito
        self.assertLessEqual({"android.permission.RECEIVE_BOOT_COMPLETED", "android.permission.SYSTEM_ALERT_WINDOW"},
                             set(r["permissoes"]))
        self.assertEqual((r["recados"][ligar.SEM_TRAVA], r["recados"][ligar.JOGO_ABRE]), ("nao", "nao"))

    def test_sem_a_trava_vem_escrito(self):
        self.assertEqual(resumo(ligar.mudar_manifesto(MANIFESTO, sem_trava=True))["recados"][ligar.SEM_TRAVA], "sim")

    def test_jogo_que_ja_abre_sozinho_continua_com_o_dele(self):
        x = Axml(MANIFESTO)
        app = x.filhos(x.raiz(), "application")[0]
        dele = x.por_elemento(app, "receiver", {"name": "com.jogo.Ligou", "exported": True})
        x.por_elemento(x.por_elemento(dele, "intent-filter"), "action", {"name": LIGOU})
        x.por_elemento(x.raiz(), "uses-permission", {"name": "android.permission.RECEIVE_BOOT_COMPLETED"})
        r = resumo(ligar.mudar_manifesto(x.bytes(), sem_trava=False))
        self.assertIn("com.jogo.Ligou", r["avisos"])
        self.assertIn(ligar.AVISO, r["avisos"])             # o daqui vai junto, sabendo que o jogo tem o dele
        self.assertEqual(r["recados"][ligar.JOGO_ABRE], "sim")
        self.assertEqual(r["aplicacao"], ligar.APLICACAO)   # mas a parte do "só depois do ativador" vai
        self.assertEqual(r["permissoes"].count("android.permission.RECEIVE_BOOT_COMPLETED"), 1)

    def test_aviso_que_o_jogo_traz_desligado_nao_conta(self):
        """O Gol Flash Arena traz o StrikeLigou com enabled="false": sem o do Gerador ele não abriria."""
        x = Axml(MANIFESTO)
        app = x.filhos(x.raiz(), "application")[0]
        dele = x.por_elemento(app, "receiver", {"name": "com.jogo.Ligou", "exported": True, "enabled": False})
        x.por_elemento(x.por_elemento(dele, "intent-filter"), "action", {"name": LIGOU})
        r = resumo(ligar.mudar_manifesto(x.bytes(), sem_trava=False))
        self.assertIn(ligar.AVISO, r["avisos"])
        self.assertEqual(r["recados"][ligar.JOGO_ABRE], "nao")

    def test_jogo_com_aplicacao_propria_para_a_montagem(self):
        x = Axml(MANIFESTO)
        x.por_atributo(x.filhos(x.raiz(), "application")[0], "name", "com.jogo.Aplicacao")
        with self.assertRaisesRegex(ligar.ErroAxml, "com.jogo.Aplicacao"):
            ligar.mudar_manifesto(x.bytes(), sem_trava=False)


class TestPor(CasoComPasta):
    def test_entra_no_motor_e_a_conferencia_acha(self):
        motor = zip_de(self.tmp / "motor.apk", {"AndroidManifest.xml": MANIFESTO, "classes.dex": ligar.CODIGO.read_bytes(),
                                                "classes2.dex": b"x"})
        feitas = nativos.Preparadas()
        ligar.por(feitas.arquivos, motor, sem_trava=False)
        self.assertEqual(set(feitas.arquivos), {"AndroidManifest.xml", "classes3.dex"})
        pronto = nativos.por_no_motor(feitas, motor, self.tmp / "com.apk")
        with zipfile.ZipFile(pronto) as z:
            self.assertIn("o código Java classes2.dex está estragado", nativos.faltas_no_apk(z, feitas))
        with zipfile.ZipFile(motor) as z:
            faltas = " / ".join(nativos.faltas_no_apk(z, feitas))
        for falta in ("application " + ligar.APLICACAO, "receiver " + ligar.AVISO, "RECEIVE_BOOT_COMPLETED"):
            self.assertIn(falta, faltas)

    def test_nao_passa_por_cima_das_pecas_do_jogo(self):
        motor = zip_de(self.tmp / "motor.apk", {"AndroidManifest.xml": MANIFESTO, "classes.dex": b"motor"})
        arquivos = {"classes2.dex": b"do jogo"}
        ligar.por(arquivos, motor, sem_trava=True)
        self.assertEqual(arquivos["classes2.dex"], b"do jogo")
        self.assertEqual(arquivos["classes3.dex"], ligar.CODIGO.read_bytes())

    def test_motor_estragado_da_erro_claro(self):
        motor = zip_de(self.tmp / "motor.apk", {"AndroidManifest.xml": b"nada"})
        with self.assertRaisesRegex(ErroGerador, "abre o jogo ao ligar.*Nada foi gerado"):
            ligar.por({}, motor, sem_trava=False)


class TestPedidos(CasoComPasta):
    """As permissões que o CÓDIGO do jogo pede passam pela fila da trava."""

    def test_so_na_montagem_e_volta_como_era(self):
        proj = self.tmp / "jogo"
        antes = {"scripts/foto.gd": b"func _ready():\r\n\tOS.request_permissions()\r\n\tOS . request_permission( \"CAMERA\" )\r\n",
                 "scripts/outro.gd": b"extends Node\n# OS.has_feature\n", "project.godot": b"config_version=4\n"}
        for nome, dados in antes.items():
            (proj / nome).parent.mkdir(parents=True, exist_ok=True)
            (proj / nome).write_bytes(dados)
        posta = trava.por(proj, "3.6", "Jogo")
        a_trava = (proj / trava.CAMINHO).read_bytes()
        self.assertEqual(ligar.segurar_pedidos(proj, posta), ["scripts/foto.gd"])
        self.assertEqual((proj / "scripts/foto.gd").read_bytes(),
                         b"func _ready():\r\n\tLicenca.pedir_permissao()\r\n\tLicenca.pedir_permissao( \"CAMERA\" )\r\n")
        self.assertEqual((proj / trava.CAMINHO).read_bytes(), a_trava)      # a trava é quem pede de verdade
        posta.desfazer()
        self.assertEqual({n: (proj / n).read_bytes() for n in antes}, antes)

    def test_sem_a_trava_os_pedidos_passam_por_um_script_so_disso(self):
        """O APK sem serial não tem a trava para calar a pergunta: ela voltava a cada ligada, por cima do jogo."""
        for motor, sem_nada in (("3.6", "empty()"), ("4.6.1", "is_empty()")):
            with self.subTest(motor=motor):
                proj = self.tmp / f"jogo-{motor}"
                (proj / "s").mkdir(parents=True)
                antes = {"s/foto.gd": b"func _ready():\n\tOS.request_permissions()\n\tvar ok = OS.request_permission('CAMERA')\n",
                         "project.godot": b"config_version=4\n"}
                for nome, dados in antes.items():
                    (proj / nome).write_bytes(dados)
                posta = trava.tirar(proj)
                self.assertEqual(ligar.segurar_pedidos(proj, posta, motor, sem_trava=True), ["s/foto.gd"])
                quem = b'preload("res://lazer_permissao.gd").pedir_permissao('
                self.assertEqual((proj / "s/foto.gd").read_bytes(),
                                 b"func _ready():\n\t" + quem + b")\n\tvar ok = " + quem + b"'CAMERA')\n")
                dele = (proj / ligar.PERMISSAO).read_text(encoding="utf-8")
                self.assertIn(f"if calar.{sem_nada}:", dele)
                # as mesmas regras da trava, palavra por palavra
                regra = lambda texto, comeco: texto.split(comeco, 1)[1].split("\n\n", 1)[0].strip().replace(
                    "Engine.get_main_loop()", "get_tree()")
                da_trava = trava.texto_da_trava(motor, "Jogo")
                for comeco in ("\tvar calar := _sem_ninguem()\n", "func _sem_ninguem() -> Array:\n"):
                    self.assertEqual(regra(dele, comeco), regra(da_trava, comeco))
                self.assertIn(re.search(r'const SEM_NINGUEM := .*', dele).group(0), da_trava)
                posta.desfazer()
                self.assertEqual({p.relative_to(proj).as_posix(): p.read_bytes() for p in proj.rglob("*") if p.is_file()}, antes)

    def test_jogo_que_nao_pede_nada_nao_ganha_o_script(self):
        proj = self.tmp / "quieto"
        proj.mkdir()
        (proj / "project.godot").write_bytes(b"config_version=4\n")
        (proj / "a.gd").write_bytes(b"extends Node\n")
        self.assertEqual(ligar.segurar_pedidos(proj, trava.tirar(proj), "3.6", sem_trava=True), [])
        self.assertFalse((proj / ligar.PERMISSAO).exists())

    def test_a_trava_dos_dois_motores_tem_a_fila(self):
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                texto = trava.texto_da_trava(motor, "Jogo")
                self.assertRegex(texto, r"func pedir_permissao\(nome: String = \"\"\) -> bool:\n\tif not _liberado:")
                # só o _liberar libera e avisa o Android; as três telas de máquina trancada desavisam
                self.assertEqual(texto.count("_liberado = true"), 1)
                self.assertEqual(texto.count("_avisar_o_android(true)"), 1)
                self.assertEqual(texto.count("\t_avisar_o_android(false)\n"), 3)


@unittest.skipUnless(FONTES.is_dir(), "o Gerador empacotado não leva os fontes")
class TestCodigoJava(unittest.TestCase):
    def setUp(self):
        self.fontes = {p.stem: p.read_text(encoding="utf-8") for p in FONTES.rglob("*.java")}

    def test_os_nomes_sao_os_mesmos_dos_dois_lados(self):
        self.assertEqual(nativos.classes_do_dex(ligar.CODIGO.read_bytes()) & {
            "br/com/lazersport/ligar/Ligar", "br/com/lazersport/ligar/Ligou"},
            {"br/com/lazersport/ligar/Ligar", "br/com/lazersport/ligar/Ligou"})
        for recado in (ligar.SEM_TRAVA, ligar.JOGO_ABRE):
            self.assertIn(f'"{recado}"', self.fontes["Ligar"])
        recado = re.search(r'LIBERADO = "(\w+)"', self.fontes["Ligar"]).group(1)
        for motor in ("3.6", "4.6.1"):
            self.assertIn(f'const RECADO := "user://{recado}"', trava.texto_da_trava(motor, "Jogo"))

    def test_maquina_ja_ativada_que_recebe_apk_novo(self):
        """Sem o recado e COM o comprovante, a peça espera a trava: desligar a tela inicial ali faria a TV Box
        esquecer que o jogo é a tela inicial dela."""
        comprovante = re.search(r'COMPROVANTE = "([\w.]+)"', self.fontes["Ligar"]).group(1)
        for motor in ("3.6", "4.6.1"):
            self.assertIn(f'const ARQUIVO := "user://{comprovante}"', trava.texto_da_trava(motor, "Jogo"))

    def test_depois_do_ativador_a_tela_inicial_do_jogo_volta_como_era(self):
        """No Dragon Bowling e no Strike Kids, desligada quer dizer "TV devolvida": o jogo parava de abrir ao ligar."""
        fonte = self.fontes["Ligar"]
        desliga = "COMPONENT_ENABLED_STATE_DISABLED, PackageManager.DONT_KILL_APP"
        self.assertEqual(fonte.count(desliga), 1)
        self.assertIn(desliga, fonte.split("private void fecharPortas()", 1)[1].split("\n    }\n", 1)[0])
        volta = fonte.split("private void abrirPortas()", 1)[1].split("\n    }\n", 1)[0]
        self.assertNotIn("daCasa", volta)       # (sem exceção nenhuma)

    def test_tv_devolvida_pelo_operador_continua_devolvida(self):
        dela = self.fontes["Ligar"].split("boolean devolvida()", 1)[1].split("\n    }\n", 1)[0]
        for parte in ("jogoAbre()", "daCasa(c)", '!p.contains("porta:" + c.getClassName())'):   # (não a que a peça fechou)
            self.assertIn(parte, dela)
        ligou = self.fontes["Ligou"]
        self.assertLess(ligou.index("devolvida()) {"), ligou.index("abrir(app)"))

    def test_a_pagina_do_sobrepor_so_abre_com_alguem_na_frente_da_maquina(self):
        """Religado o aparelho, o jogo que é a tela inicial (ou que a própria TV Box abre) punha a página por cima
        de si mesmo, sem ninguém ali para responder."""
        fonte = self.fontes["Ligar"]
        self.assertIn("if (temAlguemNaFrente() && !jaEhATelaInicial()) {\n            pedirSobrepor(tela);", fonte)
        self.assertEqual(fonte.count("pedirSobrepor("), 2)      # (o método e este único pedido)
        quem = fonte.split("private boolean temAlguemNaFrente()", 1)[1].split("\n    }\n", 1)[0]
        for parte in ("ativadoAgora", "elapsedRealtime() > ACABOU_DE_LIGAR_MS", '"vezes", 0) == 0'):
            self.assertIn(parte, quem)

    def test_o_aviso_diz_o_nome_do_jogo_quando_a_pagina_abre_na_lista(self):
        """Do Android 11 em diante a página abre na lista de aplicativos: sem o nome, não se sabe em qual tocar."""
        corpo = self.fontes["Ligar"].split("private void pedirSobrepor(", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn('Build.VERSION.SDK_INT >= 30\n                ? "Toque em " + getApplicationInfo().loadLabel(', corpo)
        self.assertIn("permita e aperte VOLTAR", ligar.CODIGO.read_bytes().decode("utf-8", "replace"))

    def test_ligando_sozinho_nenhuma_permissao_e_perguntada(self):
        """Negada, ou só com algumas fotos, a permissão era pedida de novo a cada ligada, por cima do jogo."""
        fonte = self.fontes["Ligar"]
        recado = re.search(r'SEM_NINGUEM = "(\w+)"', fonte).group(1)
        for motor in ("3.6", "4.6.1"):
            texto = trava.texto_da_trava(motor, "Jogo")
            self.assertIn(f'const SEM_NINGUEM := "user://{recado}"', texto)
            pedir = texto.split("func pedir_permissao(", 1)[1].split("\n\n", 1)[0]
            self.assertLess(pedir.index("if not _liberado"), pedir.index("_sem_ninguem()"))
            self.assertLess(pedir.index("_sem_ninguem()"), pedir.index("OS.request_permissions()"))
            # na tela do serial há alguém na frente: o recado antigo não vale
            self.assertIn("SEM_NINGUEM", texto.split("func _avisar_o_android(", 1)[1].split("\n\n", 1)[0])
        avisa = fonte.split("private void avisarSeNaoHaNinguem()", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("ligando && !estreia && estaLiberado() ? perguntariam()", avisa)
        self.assertIn("recado.delete()", avisa)         # (aberto à mão, pergunta)
        self.assertIn("telaCriada = true;\n            avisarSeNaoHaNinguem();", fonte)     # antes de o Godot começar
        self.assertIn("Ligar.ligouEm = SystemClock.elapsedRealtime();", self.fontes["Ligou"])
        self.assertIn(recado.encode(), ligar.CODIGO.read_bytes())

    def test_quem_diz_se_o_jogo_e_a_tela_inicial_e_o_android(self):
        """Do Android 11 em diante o app só enxerga a própria tela inicial: perguntando "qual abre?", ele achava
        que já era a escolhida e nunca pedia o "Sobrepor" (os jogos com quiosque não abriam ao ligar)."""
        corpo = self.fontes["Ligar"].split("private boolean jaEhATelaInicial()", 1)[1].split("\n    }\n", 1)[0]
        self.assertIn("isRoleHeld(android.app.role.RoleManager.ROLE_HOME)", corpo)
        self.assertNotIn("resolveActivity", self.fontes["Ligar"])

    def test_a_tv_box_nunca_fica_sem_tela_inicial(self):
        """Preparada pelo PREPARAR_TV.bat de um jogo, a de fábrica está desligada: a do jogo é a única que sobra."""
        fonte = self.fontes["Ligar"]
        self.assertIn("(daCasa(c) && unicaTelaInicial())",
                      fonte.split("private void fecharPortas()", 1)[1].split("\n    }\n", 1)[0])

    def test_o_aviso_de_ligou_e_devolvido_na_hora_e_nao_esconde_pergunta(self):
        self.assertNotIn("goAsync", self.fontes["Ligou"])
        self.assertIn("if (!Ligar.aparece && !Ligar.pedindo)", self.fontes["Ligou"])

    def test_nada_aparece_por_cima_do_jogo(self):
        """Nenhum aviso, janela ou botão desenhado: só a página do Android, e o recado de texto em cima DELA."""
        tudo = "\n".join(self.fontes.values())
        for proibido in ("AlertDialog", "WindowManager", "addView", "Notification", "setContentView"):
            self.assertNotIn(proibido, tudo)
        self.assertEqual(tudo.count("Toast.makeText"), 2)
        self.assertEqual(tudo.count("ACTION_MANAGE_OVERLAY_PERMISSION"), 2)


if __name__ == "__main__":
    unittest.main()
