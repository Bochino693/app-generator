import json
import os
import re
import sys
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from ajuda import (chave_pool, CHAVE, GODOT_FALSO, OUTRA_CHAVE, SHA, CasoComPasta, SiteFalso, arquivos_de_jogo,
                   chave_do_build, fixture, instalar_pool_falso, instalar_template_falso, zip_github)
from lsgerador import ligar, montar, trava
from lsgerador.axml import Axml
from lsgerador.chaves import chave_do_serial, digital_da_chave
from lsgerador.ferramentas import Ferramentas
from lsgerador.licenca import hash_serial
from lsgerador.montar import Montador, Pedido, ler_historico, nome_do_arquivo
from lsgerador.util import Cancelado, ErroGerador
from lsgerador.verificar import motor_blindado, motor_tem_a_chave

VARIANTES = {
    "3.6-android": {"id": "grid-blast", "nome": "GRID BLAST (TV Box)", "repo": "Bochino693/grid-blast",
                    "ref": "main", "pasta": "", "motor": "3.6", "preset": "Android (TV Box)", "plataforma": "android",
                    "presets": "presets_grid_blast_36.cfg"},
    "3.6-windows": {"id": "slam-arena-windows", "nome": "SLAM ARENA (Windows)", "repo": "Bochino693/basquete-vertical",
                    "ref": "main", "pasta": "", "motor": "3.6", "preset": "Windows Desktop", "plataforma": "windows",
                    "presets": "presets_slam_36.cfg"},
    "4.6.1-android": {"id": "gol-flash-arena", "nome": "GOL FLASH ARENA (TV Box)", "repo": "Bochino693/beta7",
                      "ref": "main", "pasta": "", "motor": "4.6.1", "preset": "Android TV Box",
                      "plataforma": "android", "presets": "presets_beta7_461.cfg"},
    "4.6.1-windows": {"id": "hit-music-windows", "nome": "HIT MUSIC (Windows)", "repo": "Bochino693/hit-music-game",
                      "ref": "main", "pasta": "", "motor": "4.6.1", "preset": "Windows Desktop",
                      "plataforma": "windows", "presets": "presets_hit_461.cfg"},
}


class CasoMontar(CasoComPasta):
    """O palco de uma montagem: o jogo no "GitHub", o site e o Godot de mentira, e o Montador."""

    def preparar(self, chave_variante, com_trava=True, modo="ok", sem_template=False,
                 pool_de_outra_chave=False, modo_chave="pool", com_presets=True, preset=None,
                 mexer=None, motores=None):
        v = dict(VARIANTES[chave_variante])
        self.v = v
        self.modo_chave = modo_chave
        self.presets_original = fixture(v.pop("presets")) if com_presets else None
        if preset is not None:
            v["preset"] = preset  # "" = o Gerador cria o preset
        arquivos = arquivos_de_jogo(motor=v["motor"], com_trava=com_trava, presets=None)
        if com_presets:
            arquivos["export_presets.cfg"] = self.presets_original
        if mexer:
            mexer(arquivos)
        self.arquivos_originais = dict(arquivos)
        self.licenca_original = arquivos.get("licenca_local.gd")
        self.site = SiteFalso(zip_github(self.tmp / "fonte.zip", arquivos), jogo="grid-blast")
        self.fer = Ferramentas(self.pastas, self.conf, log=self.log)
        self.tamanho_pool = int(self.conf["tamanho_pool"])
        self.serial = self.site.serial
        # qual chave o Montador deve acabar usando (com o pool todo instalado)
        if modo_chave == "unica":
            self.chave_esperada = chave_do_serial(CHAVE, self.serial)
        else:
            self.chave_esperada = chave_do_build(CHAVE, self.serial, self.tamanho_pool, "pool")
        self.digital_esperado = digital_da_chave(self.chave_esperada)
        if not sem_template and modo_chave != "unica":
            mestra = OUTRA_CHAVE if pool_de_outra_chave else CHAVE
            instalar_pool_falso(self.fer, v["motor"], v["plataforma"], mestra=mestra, tamanho=self.tamanho_pool)
        self.compilados = []
        self.espiao = self.tmp / "espiao.jsonl"
        ambiente = mock.patch.dict(os.environ, {"GODOT_FALSO_MODO": modo, "GODOT_FALSO_ESPIAO": str(self.espiao)})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        for pausas in ("PAUSAS_DO_ANTIVIRUS", "PAUSAS_DE_OUTRA_FALHA"):      # as mesmas tentativas, sem a espera
            self.enterContext(mock.patch.object(montar, pausas, tuple(0 for _ in getattr(montar, pausas))))
        self.etapas = []
        self.montador = Montador(self.site, self.fer, self.pastas, self.conf, log=self.log,
                                 progresso=lambda etapa, feito, total: self.etapas.append(etapa),
                                 godot_cmd=[sys.executable, str(GODOT_FALSO)], compilar_fn=self._compilar_falso,
                                 motores=motores)

    def _compilar_falso(self, fer, motor, plataforma, chave):
        """Faz o papel de compilar_template: instala um template de mentira com a digital da chave."""
        digital = digital_da_chave(chave)
        self.compilados.append((motor, plataforma, chave))
        return instalar_template_falso(fer, motor, plataforma, digital, chave)

    def pedido(self, **kw):
        base = dict(variante=self.v, jogo="grid-blast", nova=True, estabelecimento="Bar do Ze",
                    apelido="Pista 1", modo_chave=self.modo_chave)
        base.update(kw)
        return Pedido(**base)

    def vistos(self):
        if not self.espiao.exists():
            return []
        return [json.loads(l) for l in self.espiao.read_text(encoding="utf-8").splitlines()]

    def projeto(self):
        return self.pastas.obras / (re.sub(r"[^a-z0-9_-]+", "-", self.v["repo"].lower()) + f"-{SHA[:12]}")

    def conferir_projeto_limpo(self):
        proj = self.projeto()
        # o que veio do GitHub está igualzinho, e nada que o Gerador pôs ficou para trás
        for nome, conteudo in self.arquivos_originais.items():
            self.assertEqual((proj / nome).read_text(encoding="utf-8"), conteudo, nome)
        for nome in ("export_presets.cfg", "licenca_local.gd", "licenca_local.gd.uid",
                     "autoload/Licenca.gd", "autoload/Licenca.gd.uid"):
            if nome not in self.arquivos_originais:
                self.assertFalse((proj / nome).exists(), f"sobrou {nome}")
        if not any(n.startswith("autoload/") for n in self.arquivos_originais):
            self.assertFalse((proj / "autoload").exists(), "sobrou a pasta autoload")
        self.assertFalse((proj / ".godot" / "export_credentials.cfg").exists())
        proibidas = {CHAVE, getattr(self, "chave_esperada", CHAVE)}
        for raiz, _, arquivos in os.walk(proj):
            for nome in arquivos:
                with open(os.path.join(raiz, nome), "rb") as f:
                    dados = f.read()
                for chave in proibidas:
                    self.assertNotIn(chave.encode(), dados, f"a chave ficou em {nome}")


class TestMontar(CasoMontar):
    # ------------------------------------------------------------ os 4 tipos
    def conferir_motor(self, visto, res, digital):
        """O jogo saiu do motor DESTA chave (o APK, de uma cópia dele com a peça que abre o jogo ao ligar)."""
        motor = self.fer.template_por_digital(self.v["motor"], self.v["plataforma"], digital)
        if self.v["plataforma"] != "android":
            self.assertIn(f'custom_template/release="{motor.as_posix()}"', visto["presets"])
            return
        copia = self.pastas.downloads / f"motor-com-pecas-{os.getpid()}.apk"
        self.assertIn(f'custom_template/release="{copia.as_posix()}"', visto["presets"])
        self.assertFalse(copia.exists())        # (e a cópia não fica no PC)
        with zipfile.ZipFile(motor) as antes, zipfile.ZipFile(res.arquivo) as apk:
            libs = [n for n in antes.namelist() if n.startswith("lib/")]
            self.assertEqual(len(libs), 2)
            for nome in libs:
                self.assertEqual(antes.read(nome), apk.read(nome))
            manifesto = Axml(apk.read("AndroidManifest.xml"))
            app = manifesto.filhos(manifesto.raiz(), "application")[0]
            self.assertEqual(manifesto.atributo(app, "name"), ligar.APLICACAO)
            valores = {manifesto.atributo(i, "name"): manifesto.atributo(i, "value")
                       for i in manifesto.filhos(app, "meta-data")}
            self.assertEqual(valores[ligar.SEM_TRAVA], "sim" if res.sem_trava else "nao")

    def _montar_e_conferir(self, chave_variante, extensao):
        self.preparar(chave_variante)
        res = self.montador.montar(self.pedido())
        v = self.v
        self.assertEqual(res.arquivo.name, nome_do_arquivo(v, 7))
        self.assertTrue(res.arquivo.name.endswith(f"-N0007{extensao}"))
        self.assertTrue(res.arquivo.exists())
        self.assertTrue(res.criptografado)
        self.assertEqual(res.serial, "ABCD-EFGH-JKLM-NPQR")
        self.assertEqual(res.commit, SHA)
        self.assertEqual(list(res.arquivo.parent.glob("*.montando*")), [])

        exportou = [x for x in self.vistos() if x["tipo"] == "exportar"]
        self.assertEqual(len(exportou), 1)
        visto = exportou[0]
        # durante a exportação: licença preenchida com o hash do serial (nunca o serial)
        h = re.search(r'hash_serial\(\) -> String: return "([0-9a-f]{64})"', visto["licenca"]).group(1)
        sal = re.search(r'salt\(\) -> String: return "([0-9a-f]{32})"', visto["licenca"]).group(1)
        self.assertEqual(h, hash_serial("ABCD-EFGH-JKLM-NPQR", sal))
        self.assertNotIn("ABCDEFGHJKLMNPQR", visto["licenca"])
        chave_esp = self.chave_esperada
        self.assertNotEqual(chave_esp, CHAVE)  # a chave do build é DERIVADA, nunca a mestra
        self.conferir_motor(visto, res, self.digital_esperado)
        if v["motor"] == "3.6":
            self.assertTrue(visto["no_window"])
            self.assertIn("script_export_mode=2", visto["presets"])
            self.assertIn(f'script_encryption_key="{chave_esp}"', visto["presets"])
            self.assertNotIn(CHAVE, visto["presets"])  # a mestra nunca aparece
            self.assertEqual(visto["chave_env"], "")
        else:
            self.assertTrue(visto["headless"])
            self.assertNotIn(chave_esp, visto["presets"])  # Godot 4: só por variável de ambiente
            self.assertNotIn(CHAVE, visto["presets"])
            self.assertEqual(visto["chave_env"], chave_esp)
            self.assertIn("encrypt_pck=true", visto["presets"])
            if v["plataforma"] == "android":
                self.assertEqual(visto["keystore_env"], str(self.fer.keystore))

        # depois: tudo como estava, chave em lugar nenhum
        self.conferir_projeto_limpo()
        # o arquivo final não tem o hash aberto
        dados = res.arquivo.read_bytes()
        self.assertNotIn(h.encode(), dados)
        if extensao == ".apk":
            with zipfile.ZipFile(res.arquivo) as z:
                self.assertTrue(any("licenca_local" in n for n in z.namelist()))

        # registrou no site e no histórico local
        self.assertEqual(self.site.criadas, [("grid-blast", "Bar do Ze", "Pista 1")])
        self.assertEqual(len(self.site.registrados), 1)
        reg = self.site.registrados[0]
        self.assertEqual(reg["licenca"], 42)
        self.assertEqual(reg["variante"], v["id"])
        self.assertEqual(reg["commit"], SHA)
        self.assertTrue(reg["criptografado"])
        self.assertEqual(reg["digital_chave"], self.digital_esperado)
        self.assertEqual(reg["tamanho"], res.arquivo.stat().st_size)
        self.assertNotIn(CHAVE, json.dumps(reg))
        self.assertNotIn(chave_esp, json.dumps(reg))
        hist = ler_historico(self.pastas)
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["numero"], "0007")
        self.assertEqual(hist[0]["plataforma"], "APK" if extensao == ".apk" else "EXE")
        self.assertEqual(hist[0]["criptografado"], "sim")
        return res

    def test_godot3_apk(self):
        self._montar_e_conferir("3.6-android", ".apk")
        # uma chamada só: o próprio --export converte as imagens e os sons antes de montar
        self.assertEqual([x["tipo"] for x in self.vistos()], ["exportar"])

    def test_godot3_exe(self):
        self._montar_e_conferir("3.6-windows", ".exe")

    def test_godot4_apk(self):
        self._montar_e_conferir("4.6.1-android", ".apk")
        self.assertEqual([x["tipo"] for x in self.vistos()], ["exportar"])  # Godot 4 não tem passo separado

    def test_godot4_exe(self):
        self._montar_e_conferir("4.6.1-windows", ".exe")

    # ------------------------------------------------------------ as imagens e os sons do jogo
    IMAGEM = ('[remap]\n\nimporter="texture"\ntype="StreamTexture"\npath.s3tc="res://.import/{0}.s3tc.stex"\n'
              'path.etc="res://.import/{0}.etc.stex"\nmetadata={{\n"imported_formats": [ "s3tc", "etc" ],\n'
              '"vram_texture": true\n}}\n\n[deps]\n\nsource_file="res://arte/fundo.png"\ndest_files=[ '
              '"res://.import/{0}.s3tc.stex", "res://.import/{0}.etc.stex" ]\n\n[params]\n\n'
              'compress/mode=2\ncompress/lossy_quality=1.0\n').format("fundo.png-" + "a" * 32)

    def _com_imagem(self, arquivos):
        arquivos["arte/fundo.png"] = "imagem de mentira " * 50
        arquivos["arte/fundo.png.import"] = self.IMAGEM
        if "[rendering]" not in arquivos["project.godot"]:
            arquivos["project.godot"] += "\n[rendering]\n\nvram_compression/import_etc=true\n"

    def test_o_exe_so_pede_o_formato_do_windows_e_o_avanco_aparece(self):
        self.preparar("3.6-windows", mexer=self._com_imagem)
        res = self.montador.montar(self.pedido())
        self.assertTrue(res.arquivo.exists())
        visto = [x for x in self.vistos() if x["tipo"] == "exportar"][0]
        self.assertIn("vram_compression/import_etc=false", visto["projeto"])
        self.assertTrue(any(e.startswith("Preparando as imagens e os sons do jogo") for e in self.etapas), self.etapas)
        # e o project.godot do jogo volta a ser o que veio do GitHub
        self.assertEqual((self.projeto() / "project.godot").read_text(encoding="utf-8"),
                         self.arquivos_originais["project.godot"])

    def test_conversao_que_ficou_pela_metade_e_completada(self):
        # o Godot sai "com sucesso" sem ter convertido nada: era assim que o jogo saía sem imagem
        self.preparar("3.6-android", mexer=self._com_imagem, modo="converte_na_segunda")
        res = self.montador.montar(self.pedido())
        self.assertTrue(res.arquivo.exists())
        self.assertEqual([x["tipo"] for x in self.vistos()], ["exportar", "exportar"])
        self.assertTrue(any("completando e montando de novo" in l for l in self.logs))
        with zipfile.ZipFile(res.arquivo) as z:
            self.assertTrue(any(n.endswith(".etc.stex") for n in z.namelist()))

    def test_arquivo_sem_as_imagens_do_jogo_nao_passa(self):
        self.preparar("3.6-android", mexer=self._com_imagem, modo="nunca_converte")
        with self.assertRaisesRegex(ErroGerador, "fundo.png"):
            self.montador.montar(self.pedido())
        self.assertEqual([p for p in self.tmp.rglob("*.apk") if p.name.startswith("GRID") and "REPROVADO" not in p.name], [])

    # ------------------------------------------------------------ montar de novo / máquina existente
    def test_maquina_que_ja_existe_reaproveita_o_codigo(self):
        self.preparar("3.6-android")
        self.montador.montar(self.pedido())
        res = self.montador.montar(self.pedido(nova=False, busca="0007"))
        self.assertEqual(len(self.site.criadas), 1)  # não criou outro serial
        self.assertEqual(self.site.buscas, ["0007"])
        self.assertEqual(res.arquivo.name, "GRID-BLAST-N0007.apk")
        self.assertEqual(len(ler_historico(self.pastas)), 2)
        self.assertTrue(any("já extraído" in l for l in self.logs))
        # a 2ª montagem tem sal novo: o hash muda, o serial não
        exportou = [x["licenca"] for x in self.vistos() if x["tipo"] == "exportar"]
        self.assertNotEqual(exportou[0], exportou[1])

    def test_serial_de_outro_jogo_e_recusado(self):
        self.preparar("3.6-android")
        self.site.jogo = "slam-arena"
        with self.assertRaisesRegex(ErroGerador, "SLAM-ARENA"):
            self.montador.montar(self.pedido(nova=False, busca="0007"))

    # ------------------------------------------------------------ o que falha uma vez e passa na outra
    def _vezes(self) -> int:
        return int(Path(str(self.espiao) + ".vezes").read_text())

    def test_antivirus_segurando_o_arquivo_monta_de_novo_sozinho(self):
        for variante, presas in (("3.6-android", 1), ("4.6.1-android", 3), ("3.6-windows", 2)):
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, modo=f"preso:{presas}")
                res = self.montador.montar(self.pedido())
                self.assertTrue(res.arquivo.exists())
                self.assertEqual(self._vezes(), presas + 1)
                self.assertTrue(any("antivírus segurou" in e for e in self.etapas))
                self.assertEqual(len(self.site.registrados), 1)      # uma máquina só, um serial só
                self.conferir_projeto_limpo()

    def test_antivirus_que_nao_solta_para_e_diz_o_que_fazer(self):
        self.preparar("3.6-android", modo="preso:99")
        with self.assertRaisesRegex(ErroGerador, "coloque a pasta .* nas exclusões"):
            self.montador.montar(self.pedido())
        self.assertEqual(self._vezes(), len(montar.PAUSAS_DO_ANTIVIRUS) + 1)
        self.assertEqual(list((self.tmp / "saida").iterdir()), [])      # nada pela metade na pasta de quem usa
        self.conferir_projeto_limpo()

    def test_sobra_de_outra_montagem_que_nao_da_para_apagar(self):
        self.preparar("3.6-android")
        with mock.patch.object(montar, "apagar_arquivo", lambda _a: False), \
                self.assertRaisesRegex(ErroGerador, "de uma montagem anterior, está aberto em outro programa"):
            self.montador.montar(self.pedido())
        self.assertEqual(self.vistos(), [])

    def test_godot_que_falha_uma_vez_tem_outra_chance(self):
        self.preparar("4.6.1-windows", modo="falha_uma_vez")
        self.assertTrue(self.montador.montar(self.pedido()).arquivo.exists())
        self.assertEqual(self._vezes(), 2)
        self.conferir_projeto_limpo()

    def test_cancelar_na_espera_para_na_hora(self):
        self.preparar("3.6-android", modo="preso:99")
        cancelar = threading.Event()
        self.montador.cancelar = cancelar
        antes = self.montador.progresso

        def progresso(etapa, feito, total):
            if "antivírus segurou" in etapa:
                cancelar.set()
            antes(etapa, feito, total)
        self.montador.progresso = progresso
        with mock.patch.object(montar, "PAUSAS_DO_ANTIVIRUS", (60,)), self.assertRaises(Cancelado):
            self.montador.montar(self.pedido())
        self.assertEqual(self._vezes(), 1)
        self.assertEqual(list((self.tmp / "saida").iterdir()), [])
        self.conferir_projeto_limpo()

    def test_arquivo_pronto_aberto_em_outro_programa(self):
        self.preparar("3.6-windows")
        verdadeiro = montar.trocar_de_lugar

        def preso(origem, destino):
            if str(destino).endswith("0007.exe") or "REPROVADO" not in str(destino):
                raise PermissionError(13, "em uso")
            return verdadeiro(origem, destino)
        with mock.patch.object(montar, "trocar_de_lugar", preso), \
                self.assertRaisesRegex(ErroGerador, "aberto em outro programa"):
            self.montador.montar(self.pedido())

    # ------------------------------------------------------------ o que NÃO pode acontecer
    def test_falha_do_godot_desfaz_tudo_e_ensina_a_tentar_de_novo(self):
        self.preparar("4.6.1-windows", modo="falha")
        with self.assertRaises(ErroGerador) as ctx:
            self.montador.montar(self.pedido())
        msg = str(ctx.exception)
        self.assertIn("não conseguiu montar", msg)
        self.assertIn("JÁ FOI CRIADO", msg)
        self.assertIn("Máquina que já existe", msg)
        self.conferir_projeto_limpo()
        self.assertEqual(self.site.registrados, [])
        self.assertEqual(ler_historico(self.pastas), [])

    def test_criptografia_que_nao_funcionou_reprova_o_arquivo(self):
        self.preparar("3.6-android", modo="vaza")
        with self.assertRaisesRegex(ErroGerador, "NÃO passou na conferência"):
            self.montador.montar(self.pedido())
        saida = self.tmp / "saida"
        self.assertTrue((saida / "GRID-BLAST-N0007.REPROVADO.apk").exists())
        self.assertFalse((saida / "GRID-BLAST-N0007.apk").exists())
        self.assertEqual(self.site.registrados, [])
        self.conferir_projeto_limpo()

    # ------------------------------------------------------------ jogo novo: sem trava e/ou sem preset
    def _exportou(self, vezes=1):
        exportou = [x for x in self.vistos() if x["tipo"] == "exportar"]
        self.assertEqual(len(exportou), vezes)
        return exportou[-1]

    def test_jogo_sem_trava_ganha_a_trava_padrao_do_gerador(self):
        for variante in ("3.6-android", "4.6.1-windows"):
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, com_trava=False)
                res = self.montador.montar(self.pedido(titulo='Turbo "Turminha"'))
                self.assertTrue(res.criptografado)
                visto = self._exportou()
                # na hora de exportar: o autoload em 1º lugar, o script da trava e o hash do serial
                self.assertIn('[autoload]\n\nLicenca="*res://autoload/Licenca.gd"', visto["projeto"])
                self.assertIn("extends Node", visto["trava"])
                self.assertIn('const JOGO := "Turbo Turminha"', visto["trava"])  # sem as aspas do nome
                self.assertNotIn("__JOGO__", visto["trava"])
                self.assertRegex(visto["licenca"], r'hash_serial\(\) -> String: return "[0-9a-f]{64}"')
                self.assertTrue(any("trava padrão" in l for l in self.logs))
                # depois: o código volta a ser o do GitHub (sem trava, sem serial)
                self.conferir_projeto_limpo()
                self.assertEqual(len(self.site.registrados), 1)

    def test_trava_que_veio_no_jogo_e_trocada_pela_padrao_do_gerador(self):
        # a cópia do repositório com um atalho (aconteceu: uma marca de exportação abria o jogo sem serial)
        atalho = ('extends Node\n\nfunc _ready():\n\tif OS.has_feature("editor") or '
                  'OS.has_feature("sem_ativador"):\n\t\treturn\n\tget_tree().paused = true\n')

        def mexer(arquivos):
            arquivos["autoload/Licenca.gd"] = atalho
        for variante in ("3.6-android", "3.6-windows", "4.6.1-android", "4.6.1-windows"):
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, mexer=mexer)
                res = self.montador.montar(self.pedido(titulo="Grid Blast"))
                self.assertTrue(res.criptografado)
                visto = self._exportou()
                # o que o Godot exportou é o modelo do Gerador, inteiro -- não a cópia do jogo
                self.assertEqual(visto["trava"], trava.texto_da_trava(self.v["motor"], "Grid Blast"))
                self.assertNotIn("sem_ativador", visto["trava"])
                self.assertNotIn("has_feature", visto["trava"])
                self.assertEqual(visto["projeto"].count('Licenca="*res://autoload/Licenca.gd"'), 1)
                self.assertTrue(any("entra no lugar da que veio no código do jogo" in l for l in self.logs))
                self.assertIn("Trava de licença dentro do", res.relatorio)
                # depois: o repositório baixado volta a ser o do GitHub, byte a byte (a cópia dele de volta)
                self.conferir_projeto_limpo()
                self.assertEqual((self.projeto() / "autoload" / "Licenca.gd").read_text(encoding="utf-8"), atalho)

    def test_falha_do_godot_devolve_a_trava_que_veio_no_jogo(self):
        self.preparar("4.6.1-windows", modo="falha")
        with self.assertRaises(ErroGerador):
            self.montador.montar(self.pedido())
        self.assertEqual(self._exportou(vezes=2)["trava"], trava.texto_da_trava("4.6.1", "HIT MUSIC (Windows)"))
        self.conferir_projeto_limpo()

    # ------------------------------------------------------------ o arquivo pronto tem que ter a trava dentro
    def _reprovado(self, variante, pedaco, **preparo):
        self.preparar(variante, **preparo)
        with self.assertRaisesRegex(ErroGerador, "NÃO passou na conferência") as ctx:
            self.montador.montar(self.pedido())
        self.assertIn(pedaco, str(ctx.exception))
        saida = self.tmp / "saida"
        self.assertEqual(len(list(saida.glob("*.REPROVADO.*"))), 1)
        self.assertEqual([p for p in saida.iterdir() if "REPROVADO" not in p.name], [])
        self.assertEqual(self.site.registrados, [])     # nada vai para o histórico do site
        self.assertEqual(ler_historico(self.pastas), [])
        self.conferir_projeto_limpo()

    def test_arquivo_que_saiu_sem_a_trava_e_reprovado(self):
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self._reprovado(variante, "TRAVA DE LICENÇA (autoload/Licenca) NÃO está dentro", modo="sem_trava")

    def test_arquivo_com_a_trava_sem_registro_e_reprovado(self):
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self._reprovado(variante, "NÃO está registrada", modo="sem_registro")

    def test_preset_que_deixa_a_trava_de_fora_do_pacote_e_reprovado(self):
        # o filtro de exportação do preset do jogo tira a pasta da trava: o Godot monta, a conferência barra
        def mexer(arquivos):
            arquivos["export_presets.cfg"] = arquivos["export_presets.cfg"].replace(
                'exclude_filter="ferramentas/*"', 'exclude_filter="ferramentas/*, autoload/*"')
            self.assertIn("autoload/*", arquivos["export_presets.cfg"])
        self._reprovado("3.6-android", "TRAVA DE LICENÇA (autoload/Licenca) NÃO está dentro", mexer=mexer)

    def test_godot4_pacote_cifrado_com_outra_chave_e_reprovado(self):
        self._reprovado("4.6.1-windows", "NÃO abre com a chave desta máquina", modo="outra_chave")

    def test_arquivo_bom_diz_que_o_motor_carrega_a_chave_da_maquina(self):
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante)
                res = self.montador.montar(self.pedido())
                self.assertIn("Motor do jogo com a chave desta máquina", res.relatorio)
                self.assertEqual(self.compilados, [])   # o motor guardado estava certo: nada a recompilar

    def test_motor_guardado_com_outra_chave_e_recompilado_sozinho(self):
        # aconteceu: o motor de uma chave do pool ficou com a chave da compilação anterior -- o jogo não abria
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante)
                v = self.v
                errado = instalar_template_falso(self.fer, v["motor"], v["plataforma"], self.digital_esperado,
                                                 OUTRA_CHAVE)
                self.assertIs(motor_tem_a_chave(errado, self.chave_esperada), False)
                res = self.montador.montar(self.pedido())
                self.assertEqual(self.compilados, [(v["motor"], v["plataforma"], self.chave_esperada)])
                self.assertTrue(any("está com outra chave" in l for l in self.logs), self.logs)
                self.assertIs(motor_tem_a_chave(errado, self.chave_esperada), True)
                self.assertIs(motor_tem_a_chave(res.arquivo, self.chave_esperada), True)
                self.assertIn("Motor do jogo com a chave desta máquina", res.relatorio)

    def test_motor_guardado_de_antes_da_blindagem_e_recompilado_sozinho(self):
        # o PC de quem já usava o Gerador: o motor guardado tem a chave certa, mas lê override.cfg
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante)
                v = self.v
                antigo = instalar_template_falso(self.fer, v["motor"], v["plataforma"], self.digital_esperado,
                                                 self.chave_esperada, blindado=False)
                self.assertIs(motor_blindado(antigo), False)
                res = self.montador.montar(self.pedido())
                self.assertEqual(self.compilados, [(v["motor"], v["plataforma"], self.chave_esperada)])
                self.assertTrue(any("Atualizando a proteção do motor" in l for l in self.logs), self.logs)
                self.assertIs(motor_blindado(antigo), True)
                self.assertIs(motor_blindado(res.arquivo), True)
                self.assertIn("Motor blindado", res.relatorio)

    def test_motor_que_nao_fica_blindado_nem_recompilando_nao_gera_nada(self):
        self.preparar("3.6-windows")
        v = self.v
        instalar_template_falso(self.fer, v["motor"], v["plataforma"], self.digital_esperado, self.chave_esperada,
                                blindado=False)
        self.montador._compilar_fn = lambda fer, motor, plataforma, chave: instalar_template_falso(
            fer, motor, plataforma, digital_da_chave(chave), chave, blindado=False)
        with self.assertRaises(ErroGerador) as erro:
            self.montador.montar(self.pedido())
        self.assertIn("não ficou blindado", str(erro.exception))
        self.assertEqual([x for x in self.vistos() if x["tipo"] == "exportar"], [])   # o Godot nem foi chamado
        self.assertEqual(list((self.tmp / "saida").glob("*.exe")), [])

    def test_sem_trava_tambem_troca_o_motor_de_antes_da_blindagem(self):
        self.preparar("3.6-windows")
        v = self.v
        chave0 = chave_pool(CHAVE, 0)
        antigo = instalar_template_falso(self.fer, v["motor"], v["plataforma"], digital_da_chave(chave0), chave0,
                                         blindado=False)
        res = self.montador.montar(self.pedido(sem_trava=True))
        self.assertEqual(self.compilados, [(v["motor"], v["plataforma"], chave0)])
        self.assertIs(motor_blindado(antigo), True)
        self.assertIs(motor_blindado(res.arquivo), True)

    def test_motor_que_nao_fica_com_a_chave_nem_recompilando_nao_gera_nada(self):
        self.preparar("4.6.1-windows")
        v = self.v
        instalar_template_falso(self.fer, v["motor"], v["plataforma"], self.digital_esperado, OUTRA_CHAVE)
        self.montador._compilar_fn = lambda fer, motor, plataforma, chave: instalar_template_falso(
            fer, motor, plataforma, digital_da_chave(chave), OUTRA_CHAVE)
        with self.assertRaises(ErroGerador) as erro:
            self.montador.montar(self.pedido())
        self.assertIn("não ficou com a chave desta máquina", str(erro.exception))
        self.assertEqual([x for x in self.vistos() if x["tipo"] == "exportar"], [])   # o Godot nem foi chamado
        self.assertEqual(list((self.tmp / "saida").glob("*.exe")), [])

    def test_exportado_com_um_motor_sem_a_chave_e_reprovado(self):
        # o motor guardado está certo, mas o arquivo saiu com outro motor: o jogo não abriria
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self._reprovado(variante, "NÃO carrega a chave desta máquina", modo="outro_motor")

    def test_preset_vazio_no_catalogo_usa_o_preset_que_o_jogo_traz(self):
        # o jogo traz o preset dele (ícone, nome de pacote do Android): o Gerador não cria outro
        self.preparar("3.6-android", com_trava=False, preset="")
        self.montador.montar(self.pedido())
        visto = self._exportou()
        self.assertEqual(visto["preset"], "Android (TV Box)")
        self.assertNotIn("Gerador - Android", visto["presets"])
        self.assertIn('package/unique_name="br.com.lazersport.gridblast"', visto["presets"])  # o do jogo
        self.assertNotIn('package/unique_name="com.lazersport.gridblast"', visto["presets"])
        self.assertTrue(any("Usando o preset “Android (TV Box)”, que o jogo traz." in l for l in self.logs))
        self.conferir_projeto_limpo()

    def test_sem_titulo_a_trava_usa_o_nome_da_variante(self):
        self.preparar("3.6-android", com_trava=False)
        self.montador.montar(self.pedido())
        self.assertIn('const JOGO := "GRID BLAST (TV Box)"', self._exportou()["trava"])

    def test_jogo_com_autoloads_a_trava_entra_na_frente(self):
        def mexer(arquivos):
            arquivos["project.godot"] += '\n[autoload]\n\nGame="*res://main.gd"\n\n[rendering]\n\nx=1\n'
        self.preparar("4.6.1-windows", com_trava=False, mexer=mexer)
        self.montador.montar(self.pedido())
        self.assertIn('[autoload]\n\nLicenca="*res://autoload/Licenca.gd"\nGame="*res://main.gd"\n\n[rendering]',
                      self._exportou()["projeto"])
        self.conferir_projeto_limpo()

    def test_trava_pela_metade_nao_monta(self):
        def mexer(arquivos):  # o autoload registrado, mas sem o script
            arquivos["project.godot"] += '\n[autoload]\n\nLicenca="*res://autoload/Licenca.gd"\n'
        self.preparar("3.6-android", com_trava=False, mexer=mexer)
        with self.assertRaisesRegex(ErroGerador, "PELA METADE") as ctx:
            self.montador.montar(self.pedido())
        self.assertEqual(self.vistos(), [])  # nem chamou o Godot
        self.assertEqual(self.site.criadas, [])                    # nem criou a máquina no site
        self.assertNotIn("JÁ FOI CRIADO", str(ctx.exception))
        self.conferir_projeto_limpo()

    def test_registro_da_trava_na_secao_errada_nao_monta(self):
        # a linha do autoload fora da seção [autoload] não registra nada: antes o Gerador achava que
        # a trava do jogo estava inteira, não registrava a dele, e o arquivo saía sem trava registrada
        def mexer(arquivos):
            arquivos["project.godot"] = arquivos["project.godot"].replace(
                '[autoload]\n\nLicenca="*res://autoload/Licenca.gd"\n', '[autoload]\n\n') \
                + '\n[debug]\n\nLicenca="*res://autoload/Licenca.gd"\n'
            self.assertEqual(arquivos["project.godot"].count('Licenca="*res://autoload/Licenca.gd"'), 1)
        self.preparar("3.6-windows", mexer=mexer)
        with self.assertRaisesRegex(ErroGerador, "PELA METADE"):
            self.montador.montar(self.pedido())
        self.assertEqual((self.vistos(), self.site.criadas), ([], []))

    def test_desvio_do_registro_no_jogo_sai_e_a_trava_fica_registrada(self):
        # o jogo traz a trava inteira E um desvio dela para o jogo exportado ("Licenca.standalone"):
        # o Gerador tira o desvio; o arquivo sai com UM registro, o da trava padrão, em primeiro lugar
        def mexer(arquivos):
            arquivos["project.godot"] = arquivos["project.godot"].replace(
                'Licenca="*res://autoload/Licenca.gd"\n',
                'Licenca="*res://autoload/Licenca.gd"\nLicenca.standalone=""\n"Licenca.pc"="*res://x.gd"\n')
            self.assertIn("Licenca.standalone", arquivos["project.godot"])
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, mexer=mexer)
                res = self.montador.montar(self.pedido())
                self.assertIn("registrada para abrir junto com o jogo", res.relatorio)
                visto = self._exportou()["projeto"]
                self.assertEqual(len(re.findall(r"(?m)^\"?Licenca", visto)), 1)
                self.assertRegex(visto, r'\[autoload\]\n\nLicenca="\*res://autoload/Licenca\.gd"\n')
                self.conferir_projeto_limpo()

    def test_arquivo_com_desvio_do_registro_e_reprovado(self):
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self._reprovado(variante, "têm um desvio para ela (autoload/Licenca.standalone)", modo="desvio")

    def test_jogo_sem_preset_o_gerador_cria(self):
        esperado = {"3.6-android": ("Gerador - Android", 'platform="Android"'),
                    "3.6-windows": ("Gerador - Windows", 'platform="Windows Desktop"'),
                    "4.6.1-android": ("Gerador - Android", 'platform="Android"'),
                    "4.6.1-windows": ("Gerador - Windows", 'platform="Windows Desktop"')}
        for variante, (nome, plataforma) in esperado.items():
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, com_trava=False, com_presets=False, preset="")
                res = self.montador.montar(self.pedido(jogo="grid-blast"))
                self.assertTrue(res.criptografado)
                visto = self._exportou()
                self.assertEqual(visto["preset"], nome)
                self.assertIn(f'name="{nome}"', visto["presets"])
                self.assertIn(plataforma, visto["presets"])
                self.conferir_motor(visto, res, self.digital_esperado)
                if self.v["plataforma"] == "android":
                    self.assertIn('package/unique_name="com.lazersport.gridblast"', visto["presets"])
                self.assertTrue(any("criando “" in l for l in self.logs))
                self.conferir_projeto_limpo()  # o export_presets.cfg criado não fica na pasta

    def test_preset_automatico_convive_com_os_presets_do_jogo(self):
        # o jogo só traz preset de Android; a variante Windows é a que o Gerador cria
        self.preparar("3.6-android", preset="")
        self.v["plataforma"] = "windows"
        instalar_pool_falso(self.fer, "3.6", "windows", mestra=CHAVE, tamanho=self.tamanho_pool)
        self.montador.montar(self.pedido())
        visto = self._exportou()
        self.assertEqual(visto["preset"], "Gerador - Windows")
        self.assertIn('name="Android (TV Box)"', visto["presets"])   # o do jogo continua lá
        self.assertIn('name="Gerador - Windows"', visto["presets"])
        self.conferir_projeto_limpo()

    def test_preset_com_nome_mas_sem_arquivo_continua_sendo_erro(self):
        self.preparar("3.6-android", com_presets=False)
        with self.assertRaisesRegex(ErroGerador, "não tem export_presets.cfg"):
            self.montador.montar(self.pedido())
        self.assertEqual(self.vistos(), [])

    def test_falha_do_godot_tira_a_trava_e_o_preset_que_o_gerador_pos(self):
        self.preparar("4.6.1-windows", com_trava=False, com_presets=False, preset="", modo="falha")
        with self.assertRaises(ErroGerador):
            self.montador.montar(self.pedido())
        self.conferir_projeto_limpo()

    def test_chave_do_site_mudou_compila_a_primeira_chave_sozinho(self):
        # pool compilado com OUTRA chave-mestra: nenhuma digital casa com a mestra atual.
        # Em vez de mandar a pessoa para outra tela, o GERAR compila a 1ª chave do pool novo.
        self.preparar("4.6.1-android", pool_de_outra_chave=True)
        res = self.montador.montar(self.pedido())
        self.assertTrue(res.criptografado)
        self.assertEqual(self.compilados, [("4.6.1", "android", chave_pool(CHAVE, 0))])
        self.assertEqual(self.site.registrados[0]["digital_chave"], digital_da_chave(chave_pool(CHAVE, 0)))

    def test_chave_ruim_do_site_para_antes_de_criar_serial(self):
        self.preparar("3.6-android")
        self.site._chave = "curta"
        with self.assertRaisesRegex(ErroGerador, "GERADOR_CHAVE_CRIPTO"):
            self.montador.montar(self.pedido())
        self.assertEqual(self.site.criadas, [])

    def test_sem_pool_compila_a_primeira_chave_antes_de_criar_o_serial(self):
        self.preparar("3.6-windows", sem_template=True)
        ordem = []
        compilar = self.montador._compilar_fn
        criar = self.site.criar_licenca
        self.montador._compilar_fn = lambda *a: (ordem.append("compilar"), compilar(*a))[1]
        self.site.criar_licenca = lambda *a: (ordem.append("serial"), criar(*a))[1]
        passos = []
        self.montador._passo = passos.append
        res = self.montador.montar(self.pedido())
        self.assertTrue(res.criptografado)
        # compilou UMA chave (a primeira do pool), e antes de gastar o serial
        self.assertEqual(self.compilados, [("3.6", "windows", chave_pool(CHAVE, 0))])
        self.assertEqual(ordem, ["compilar", "serial"])
        self.assertEqual([p for i, p in enumerate(passos) if i == 0 or passos[i - 1] != p],
                         ["pc", "cripto", "codigo", "serial", "montar", "conferir"])
        # a montagem seguinte reaproveita: não compila de novo
        self.montador.montar(self.pedido(nova=False, busca="0007"))
        self.assertEqual(len(self.compilados), 1)

    def test_compilacao_que_falha_nao_gasta_serial(self):
        self.preparar("3.6-android", sem_template=True)

        def _falha(*_a):
            raise ErroGerador("A compilação do Godot falhou (scons).")

        self.montador._compilar_fn = _falha
        with self.assertRaisesRegex(ErroGerador, "compilação do Godot falhou"):
            self.montador.montar(self.pedido())
        self.assertEqual(self.site.criadas, [])  # não gastou um serial à toa

    def test_estabelecimento_obrigatorio_para_maquina_nova(self):
        self.preparar("3.6-android")
        with self.assertRaisesRegex(ErroGerador, "estabelecimento"):
            self.montador.montar(self.pedido(estabelecimento="  "))
        self.assertEqual(self.site.criadas, [])

    def test_site_fora_do_ar_no_registro_so_avisa(self):
        self.preparar("4.6.1-windows")
        self.site.falhar_registro = True
        res = self.montador.montar(self.pedido())
        self.assertTrue(res.arquivo.exists())
        self.assertTrue(any("histórico do site" in a for a in res.avisos))
        self.assertEqual(len(ler_historico(self.pastas)), 1)

    # ------------------------------------------------------------ chave por máquina
    def test_modo_unica_recompila_e_usa_a_chave_do_serial(self):
        self.preparar("4.6.1-windows", modo_chave="unica")  # sem pool instalado
        res = self.montador.montar(self.pedido())
        self.assertTrue(res.criptografado)
        chave_unica = chave_do_serial(CHAVE, self.serial)
        # compilou o motor sob demanda, uma vez, com a chave única desta máquina
        self.assertEqual(self.compilados, [("4.6.1", "windows", chave_unica)])
        exportou = [x for x in self.vistos() if x["tipo"] == "exportar"][0]
        self.assertEqual(exportou["chave_env"], chave_unica)
        self.assertEqual(self.site.registrados[0]["digital_chave"], digital_da_chave(chave_unica))

    def test_modo_unica_nao_recompila_na_segunda_vez_da_mesma_maquina(self):
        self.preparar("3.6-android", modo_chave="unica")
        self.montador.montar(self.pedido())
        self.montador.montar(self.pedido(nova=False, busca="0007"))
        self.assertEqual(len(self.compilados), 1)  # mesmo serial -> mesma chave -> compilou uma vez só

    def test_duas_maquinas_chaves_diferentes_no_modo_unica(self):
        self.preparar("4.6.1-windows", modo_chave="unica")
        self.montador.montar(self.pedido())
        self.site.serial = "WXYZ-2345-6789-ABCD"
        self.site.numero = 8
        self.montador.montar(self.pedido())
        chaves = [c[2] for c in self.compilados]
        self.assertEqual(len(chaves), 2)
        self.assertNotEqual(chaves[0], chaves[1])  # máquinas diferentes, chaves diferentes

    def test_pool_usa_uma_chave_derivada_e_nao_a_mestra(self):
        self.preparar("4.6.1-android")  # modo pool (padrão)
        self.montador.montar(self.pedido())
        exportou = [x for x in self.vistos() if x["tipo"] == "exportar"][0]
        self.assertNotEqual(exportou["chave_env"], CHAVE)
        self.assertEqual(exportou["chave_env"], self.chave_esperada)
        self.assertEqual(self.compilados, [])  # pool já pronto: não recompilou nada

    # ------------------------------------------------------------ SEM TRAVA (opção avançada, desligada por padrão)
    def test_o_padrao_e_com_a_trava(self):
        self.preparar("3.6-android")
        self.assertIs(self.pedido().sem_trava, False)
        self.assertIs(Pedido(variante=self.v, jogo="grid-blast").sem_trava, False)
        res = self.montador.montar(self.pedido())
        self.assertIs(res.sem_trava, False)
        self.assertIn("Trava de licença dentro do APK", res.relatorio)
        self.assertNotIn("SEM-TRAVA", res.arquivo.name)

    def _sem_trava(self, variante, extensao, **preparo):
        self.preparar(variante, **preparo)
        res = self.montador.montar(self.pedido(sem_trava=True))
        v = self.v
        base = re.sub(r"[^A-Za-z0-9]+", "-", v["id"]).strip("-").upper()
        self.assertEqual(res.arquivo.name, f"{base}-SEM-TRAVA{extensao}")   # o nome avisa
        self.assertTrue(res.arquivo.exists())
        self.assertTrue(res.sem_trava)
        self.assertTrue(res.criptografado)                                   # o código continua protegido
        self.assertEqual((res.serial, res.numero, res.licenca_id), ("", None, 0))
        # nada foi criado nem registrado no site: sem trava não existe máquina
        self.assertEqual((self.site.criadas, self.site.buscas, self.site.registrados), ([], [], []))
        visto = self._exportou()
        # na hora de exportar o projeto estava SEM a trava: nem script, nem registro, nem licença
        self.assertEqual((visto["licenca"], visto["trava"]), ("", ""))
        self.assertNotIn("Licenca=", visto["projeto"])
        # a chave é a primeira do pool deste PC (não há serial para escolher outra)
        chave0 = chave_pool(CHAVE, 0)
        self.conferir_motor(visto, res, digital_da_chave(chave0))
        self.assertIs(motor_tem_a_chave(res.arquivo, chave0), True)
        self.assertEqual(self.compilados, [])
        # a conferência diz o que o arquivo é, e confere o resto (criptografia e motor)
        self.assertTrue(any("SEM A TRAVA DO SERIAL" in a for a in res.avisos), res.avisos)
        self.assertIn("Motor do jogo com a chave desta máquina", res.relatorio)
        self.assertIn("Todos os scripts do jogo estão criptografados", res.relatorio)
        self.assertNotIn("Trava de licença dentro do", res.relatorio)
        # o histórico deste PC guarda que saiu sem trava
        linha = ler_historico(self.pastas)[0]
        self.assertEqual((linha["serial"], linha["numero"], linha["estabelecimento"]), ("SEM TRAVA", "", ""))
        # e o código baixado volta a ser o do GitHub (com a trava que o jogo trouxe, se trouxe)
        self.conferir_projeto_limpo()
        return res

    def test_sem_trava_godot3_apk(self):
        res = self._sem_trava("3.6-android", ".apk")
        with zipfile.ZipFile(res.arquivo) as z:
            nomes = z.namelist()
        self.assertFalse([n for n in nomes if "licenca_local" in n or "autoload/Licenca" in n], nomes)
        self.assertIn("assets/main.gde", nomes)

    def test_sem_trava_godot3_exe(self):
        self._sem_trava("3.6-windows", ".exe")

    def test_sem_trava_godot4_apk(self):
        self._sem_trava("4.6.1-android", ".apk")

    def test_sem_trava_godot4_exe(self):
        self._sem_trava("4.6.1-windows", ".exe")

    def test_sem_trava_em_jogo_que_nao_traz_trava(self):
        self._sem_trava("3.6-android", ".apk", com_trava=False)
        self.assertFalse(any("Tirando a trava" in l for l in self.logs))

    def test_sem_trava_tira_a_trava_que_veio_no_jogo_e_devolve_depois(self):
        self._sem_trava("4.6.1-windows", ".exe")
        self.assertTrue(any("Tirando a trava de licença que veio no código do jogo" in l for l in self.logs))
        proj = self.projeto()
        self.assertEqual(trava.situacao(proj), "propria")   # o repositório baixado continua com a trava dele

    def test_sem_trava_exige_criptografia(self):
        self.preparar("3.6-android")
        with self.assertRaisesRegex(ErroGerador, "criptografia é obrigatória"):
            self.montador.montar(self.pedido(sem_trava=True, criptografar=False))
        self.assertEqual(self.vistos(), [])
        self.assertEqual(list((self.tmp / "saida").glob("*")) if (self.tmp / "saida").exists() else [], [])

    def test_sem_trava_ignora_a_chave_unica(self):
        # sem serial não há "chave única desta máquina": vale a primeira chave do pool, sem recompilar nada
        self.preparar("3.6-windows")
        res = self.montador.montar(self.pedido(sem_trava=True, modo_chave="unica"))
        self.assertEqual(self.compilados, [])
        self.assertIs(motor_tem_a_chave(res.arquivo, chave_pool(CHAVE, 0)), True)

    def test_sem_trava_sem_pool_compila_a_primeira_chave(self):
        self.preparar("3.6-android", sem_template=True)
        res = self.montador.montar(self.pedido(sem_trava=True))
        self.assertEqual(self.compilados, [("3.6", "android", chave_pool(CHAVE, 0))])
        self.assertTrue(res.sem_trava)

    def test_sem_trava_que_saiu_com_a_trava_dentro_e_reprovado(self):
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, modo="poe_trava")
                with self.assertRaisesRegex(ErroGerador, "NÃO passou na conferência") as ctx:
                    self.montador.montar(self.pedido(sem_trava=True))
                self.assertIn("SEM a trava, mas um pedaço dela ficou dentro", str(ctx.exception))
                saida = self.tmp / "saida"
                self.assertEqual([p.name for p in saida.iterdir()],
                                 [nome_do_arquivo(self.v, None, True).replace("-SEM-TRAVA", "-SEM-TRAVA.REPROVADO")])
                self.assertEqual(ler_historico(self.pastas), [])
                self.conferir_projeto_limpo()

    def test_sem_trava_com_trava_pela_metade_no_jogo_nao_monta(self):
        def mexer(arquivos):
            del arquivos["licenca_local.gd"]
        self.preparar("3.6-android", mexer=mexer)
        with self.assertRaisesRegex(ErroGerador, "PELA METADE"):
            self.montador.montar(self.pedido(sem_trava=True))
        self.assertEqual([x for x in self.vistos() if x["tipo"] == "exportar"], [])

    def test_sem_trava_falha_do_godot_devolve_o_projeto(self):
        self.preparar("4.6.1-android", modo="falha")
        with self.assertRaises(ErroGerador) as ctx:
            self.montador.montar(self.pedido(sem_trava=True))
        self.assertNotIn("JÁ FOI CRIADO", str(ctx.exception))   # não há serial para reaproveitar
        self.assertEqual(self._exportou(vezes=2)["trava"], "")
        self.conferir_projeto_limpo()

    # ------------------------------------------------------------ todos os scripts criptografados
    def test_script_do_jogo_que_saiu_aberto_e_reprovado(self):
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self._reprovado(variante, "SEM criptografia", modo="script_aberto")

    CENA_COM_SCRIPT = ('[gd_scene load_steps=2 format=2]\n\n[sub_resource type="GDScript" id=1]\n'
                       'script/source = "extends Node\\nvar segredo = 42\\n"\n\n'
                       '[node name="Fase" type="Node"]\nscript = SubResource( 1 )\n')

    def test_godot3_com_script_dentro_de_cena_nao_monta(self):
        # o Godot 3 só criptografa .gd: código embutido numa cena sairia legível
        def mexer(arquivos):
            arquivos["cenas/fase.tscn"] = self.CENA_COM_SCRIPT
        for variante in ("3.6-android", "3.6-windows"):
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, mexer=mexer)
                with self.assertRaisesRegex(ErroGerador, "DENTRO de cena ou recurso \\(cenas/fase.tscn\\)") as ctx:
                    self.montador.montar(self.pedido())
                self.assertEqual([x for x in self.vistos() if x["tipo"] == "exportar"], [])
                self.assertEqual(list((self.tmp / "saida").glob("*")), [])
                # parou ANTES de criar a máquina no site: nenhum serial gasto à toa
                self.assertEqual(self.site.criadas, [])
                self.assertNotIn("JÁ FOI CRIADO", str(ctx.exception))
                self.conferir_projeto_limpo()

    def test_godot3_script_com_a_extensao_em_maiusculas_nao_monta(self):
        # o Godot 3 abre "Fase.GD", mas só criptografa o que termina em ".gd": sairia legível
        def mexer(arquivos):
            arquivos["cenas/Fase.GD"] = "extends Node\nvar segredo = 42\n"
        self.preparar("3.6-android", mexer=mexer)
        with self.assertRaisesRegex(ErroGerador, "extensão fora do padrão \\(cenas/Fase.GD\\)"):
            self.montador.montar(self.pedido())
        self.assertEqual((self.vistos(), self.site.criadas), ([], []))
        self.conferir_projeto_limpo()

    def test_godot3_script_vazio_monta(self):
        # script vazio o Godot 3 copia como está; não é código aberto e não pode reprovar o jogo
        def mexer(arquivos):
            arquivos["vazio.gd"] = ""
            arquivos["cenas/outro_vazio.gd"] = ""
        for variante in ("3.6-android", "3.6-windows"):
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante, mexer=mexer)
                res = self.montador.montar(self.pedido())
                self.assertIn("Todos os scripts do jogo estão criptografados (3).", res.relatorio)
                self.assertEqual(res.avisos, [])

    def test_godot3_cena_compactada_que_nao_deu_para_abrir_vira_aviso(self):
        import pacotes
        cena = b"RSRC\0\0GDScript\0script/source\0extends Node\n" + b"\0" * 5000
        self.preparar("3.6-android")
        # o zip do "GitHub" de mentira só leva texto: a cena binária entra direto na pasta já extraída
        self.montador.montar(self.pedido())
        proj = self.projeto()
        (proj / "fastlz.scn").write_bytes(pacotes.compactado(cena, 0))      # compactação que o Gerador não abre
        res = self.montador.montar(self.pedido(nova=False, busca="0007"))
        self.assertEqual(len(res.avisos), 1)
        self.assertIn("Não consegui olhar dentro de 1 cena(s)/recurso(s) compactado(s) (fastlz.scn)", res.avisos[0])
        (proj / "deflate.scn").write_bytes(pacotes.compactado(cena, 1))     # esta abre: tem código dentro
        with self.assertRaisesRegex(ErroGerador, "DENTRO de cena ou recurso \\(deflate.scn\\)"):
            self.montador.montar(self.pedido(nova=False, busca="0007"))

    def test_codigo_que_nao_baixa_nao_gasta_serial(self):
        self.preparar("4.6.1-windows")
        with mock.patch.object(self.site, "fonte", side_effect=ErroGerador("GitHub fora do ar")):
            with self.assertRaisesRegex(ErroGerador, "GitHub fora do ar") as ctx:
                self.montador.montar(self.pedido())
        self.assertEqual(self.site.criadas, [])
        self.assertNotIn("JÁ FOI CRIADO", str(ctx.exception))

    # ------------------------------------------------------------ devolver o projeto ao que era
    def test_arquivo_que_nao_deixa_devolver_nao_impede_os_outros(self):
        # o export_presets.cfg (no Godot 3, com a chave dentro) "preso" na hora de devolver: o resto
        # volta ao que era do mesmo jeito, e a cópia do código é marcada para ser extraída de novo
        import lsgerador.montar as modulo
        de_verdade = modulo._devolver

        def devolver(arquivo, original, com_uid=False):
            if arquivo.name == "export_presets.cfg":
                raise PermissionError("arquivo em uso")
            return de_verdade(arquivo, original, com_uid)

        self.preparar("3.6-android")
        with mock.patch.object(modulo, "_devolver", devolver):
            res = self.montador.montar(self.pedido())
        self.assertTrue(res.arquivo.exists())
        proj = self.projeto()
        # a licença e a trava voltaram (o serial não ficou na cópia)
        self.assertEqual((proj / "licenca_local.gd").read_text(encoding="utf-8"), self.licenca_original)
        self.assertEqual((proj / "autoload" / "Licenca.gd").read_text(encoding="utf-8"),
                         self.arquivos_originais["autoload/Licenca.gd"])
        self.assertEqual((proj / "project.godot").read_text(encoding="utf-8"), self.arquivos_originais["project.godot"])
        self.assertTrue(any("não consegui devolver" in l and "export_presets.cfg" in l for l in self.logs))
        # a próxima montagem não confia nessa cópia: extrai o código de novo, e aí está tudo limpo
        self.assertFalse((proj / ".lsgerador_extraido").exists())
        self.montador.montar(self.pedido(nova=False, busca="0007"))
        self.assertTrue(any("Extraindo o código" in l for l in self.logs[-40:]))
        self.conferir_projeto_limpo()

    def test_godot4_com_script_dentro_de_cena_monta(self):
        # no Godot 4 as cenas entram na criptografia do pacote: não é motivo para parar
        def mexer(arquivos):
            arquivos["cenas/fase.tscn"] = self.CENA_COM_SCRIPT.replace("format=2", "format=3")
        self.preparar("4.6.1-windows", mexer=mexer)
        self.assertTrue(self.montador.montar(self.pedido()).criptografado)

    def test_arquivo_bom_diz_que_todos_os_scripts_estao_criptografados(self):
        for variante in VARIANTES:
            with self.subTest(variante=variante):
                self.setUp()
                self.preparar(variante)
                res = self.montador.montar(self.pedido())
                self.assertIn("Todos os scripts do jogo estão criptografados (3).", res.relatorio)

    def test_nome_do_arquivo(self):
        self.assertEqual(nome_do_arquivo({"id": "dragon-bowling-tvbox", "plataforma": "android"}, 3),
                         "DRAGON-BOWLING-TVBOX-N0003.apk")
        self.assertEqual(nome_do_arquivo({"id": "hit-music-windows", "plataforma": "windows"}, 1234),
                         "HIT-MUSIC-WINDOWS-N1234.exe")
        self.assertEqual(nome_do_arquivo({"id": "x", "plataforma": "windows"}, None), "X-SEM-NUMERO.exe")
        # sem trava: o nome não leva Nº (não há máquina) e avisa o que o arquivo é
        self.assertEqual(nome_do_arquivo({"id": "sky-kids-tvbox", "plataforma": "android"}, None, True),
                         "SKY-KIDS-TVBOX-SEM-TRAVA.apk")
        self.assertEqual(nome_do_arquivo({"id": "hit-music-windows", "plataforma": "windows"}, 12, True),
                         "HIT-MUSIC-WINDOWS-SEM-TRAVA.exe")


class TestChavesDerivadas(unittest.TestCase):
    def test_pool_e_serial_deterministicos_e_diferentes(self):
        from lsgerador.chaves import chave_do_serial, chave_pool, digital_da_chave, indice_pool
        self.assertEqual(chave_pool(CHAVE, 3), chave_pool(CHAVE, 3))       # determinístico
        self.assertNotEqual(chave_pool(CHAVE, 3), chave_pool(CHAVE, 4))    # slots diferentes
        self.assertNotEqual(chave_pool(CHAVE, 0), CHAVE)                   # nunca é a mestra
        # normaliza o serial (com ou sem traço, maiúsc/minúsc)
        self.assertEqual(chave_do_serial(CHAVE, "ABCD-EFGH-JKLM-NPQR"), chave_do_serial(CHAVE, "abcdefghjklmnpqr"))
        self.assertNotEqual(chave_do_serial(CHAVE, "A"), chave_do_serial(CHAVE, "B"))
        self.assertNotEqual(chave_do_serial(CHAVE, "X"), chave_do_serial(OUTRA_CHAVE, "X"))  # mestra diferente
        self.assertTrue(0 <= indice_pool("qualquer-coisa", 8) < 8)
        for k in (chave_pool(CHAVE, 0), chave_do_serial(CHAVE, "Z")):
            self.assertRegex(k, r"^[0-9a-f]{64}$")
            self.assertRegex(digital_da_chave(k), r"^[0-9a-f]{16}$")

    def test_digital_bate_com_o_site(self):
        # MESMOS valores do teste do site (repositório lazer-sport,
        # core/tests_gerador_apk.py: DigitalDaChaveTests). Se a fórmula mudar de
        # um lado sem mudar do outro, o teste daquele lado quebra — é o que
        # garante que o site e o app continuam combinando sem um importar o outro.
        self.assertEqual(digital_da_chave("AB" * 32), "3b0762f1194cf0cd")
        self.assertEqual(digital_da_chave("f" * 64), "395f0c30636f7130")
        self.assertEqual(digital_da_chave(""), "")


if __name__ == "__main__":
    unittest.main()
