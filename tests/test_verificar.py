"""A conferência do APK/EXE pronto (lsgerador/verificar.py).

Os arquivos são montados por tests/pacotes.py no formato do Godot de
verdade (índice do pacote, project.binary, criptografia do Godot 4). A
pergunta de cada teste é a mesma: se ESTE arquivo fosse para a máquina, o
jogo pediria o serial e o código estaria protegido? Se não, tem que reprovar.
"""
import os
import struct
import unittest

import pacotes
from ajuda import CasoComPasta
from lsgerador.verificar import (_parece_aberto, abrir_cifrado_godot4, abrir_compactado,
                                 arquivos_do_pacote, arquivos_do_projeto, configuracoes_do_exe,
                                 configuracoes_do_jogo, indice_do_pacote, motor_blindado, motor_tem_a_chave,
                                 scripts_com_outra_extensao, scripts_embutidos, verificar)

def _tem_zstd() -> bool:
    try:
        import zstandard  # noqa: F401
        return True
    except ImportError:
        try:
            from compression import zstd  # noqa: F401
            return True
        except ImportError:
            return False


H = "ab" * 32            # o hash do serial
S = "cd" * 16            # o sal
CHAVE = "0f1e2d3c" * 8   # a chave da máquina
OUTRA = "a1b2c3d4" * 8
LICENCA = f'extends Reference\nfunc hash_serial() -> String: return "{H}"\nfunc salt() -> String: return "{S}"\n'
TRAVA = "extends Node\n# a trava de licença\n"
AUTOLOADS = {"Som": "*res://som.gd", "Licenca": "*res://autoload/Licenca.gd"}
ALVOS = [("3.6", "android"), ("3.6", "windows"), ("4.6.1", "android"), ("4.6.1", "windows")]


class TestVerificar(CasoComPasta):
    n = 0

    def jogo(self, motor, plataforma, cripto=True, *, sem=(), abertos=(), autoloads=None, chave=CHAVE,
             formato=None, indice_cifrado=None, extras=None, chave_do_motor=CHAVE, bibliotecas=None,
             blindado=True):
        """Um APK/EXE como o Godot faria. `sem`: scripts que ficam de fora; `abertos`: os que escapam da cifra.

        `chave` é a que cifra o jogo; `chave_do_motor`, a que o motor carrega (num arquivo bom, a mesma).
        """
        scripts = {"main.gd": "extends Node\n", "licenca_local.gd": LICENCA, "autoload/Licenca.gd": TRAVA}
        for nome in sem:
            scripts.pop(nome)
        arquivos, cifrados = pacotes.scripts_exportados(scripts, motor, cripto, chave, abertos)
        arquivos["project.binary"] = pacotes.project_binary(AUTOLOADS if autoloads is None else autoloads)
        arquivos.update(extras or {})
        TestVerificar.n += 1
        if plataforma == "android":
            if not motor.startswith("3"):
                arquivos = {n: (pacotes.cifrado_godot4(d, chave) if n in cifrados else d)
                            for n, d in arquivos.items()}
            return pacotes.apk(self.tmp / f"j{self.n}.apk", arquivos,
                               bibliotecas=bibliotecas or pacotes.bibliotecas_falsas(chave_do_motor,
                                                                                     blindado=blindado))
        formato = formato or (1 if motor.startswith("3") else 3)
        if indice_cifrado is None:
            indice_cifrado = cripto and formato != 1
        return pacotes.exe(self.tmp / f"j{self.n}.exe",
                           pacotes.pacote(arquivos, formato, chave, cifrados, indice_cifrado),
                           pacotes.motor_falso(chave_do_motor, blindado=blindado))

    def conferir(self, arquivo, motor, plataforma, cripto=True, chave=CHAVE, sem_trava=False):
        if sem_trava:  # sem trava não há serial: a conferência não recebe hash nem sal
            return verificar(arquivo, plataforma, motor, cripto, "", "", chave, sem_trava=True)
        return verificar(arquivo, plataforma, motor, cripto, H, S, chave)

    SO_O_JOGO = ("licenca_local.gd", "autoload/Licenca.gd")     # o que NÃO entra numa montagem sem trava
    SEM_LICENCA = {"Som": "*res://som.gd"}

    def reprova(self, rel, pedaco):
        self.assertFalse(rel.ok, rel.texto())
        self.assertTrue(any(pedaco in e for e in rel.erros), rel.texto())

    # ------------------------------------------------------------ SEM TRAVA (pedida de propósito)
    def test_sem_trava_os_quatro_tipos_passam_com_o_aviso(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                arquivo = self.jogo(motor, plataforma, sem=self.SO_O_JOGO, autoloads=self.SEM_LICENCA)
                rel = self.conferir(arquivo, motor, plataforma, sem_trava=True)
                self.assertTrue(rel.ok, rel.texto())
                self.assertEqual(len(rel.avisos), 1, rel.texto())
                self.assertIn("SEM A TRAVA DO SERIAL", rel.avisos[0])
                self.assertIn("QUALQUER aparelho", rel.avisos[0])
                self.assertIn("Motor do jogo com a chave desta máquina (ele abre o que foi criptografado).",
                              rel.ok_itens)
                self.assertIn("Todos os scripts do jogo estão criptografados (1).", rel.ok_itens)
                self.assertFalse(any("Hash e sal" in t or "Trava de licença" in t for t in rel.ok_itens), rel.texto())

    def test_sem_trava_com_a_trava_dentro_reprova(self):
        # pediu sem trava e o arquivo saiu com ela: o jogo pediria um serial que ninguém tem
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma), motor, plataforma, sem_trava=True)
                self.reprova(rel, "SEM a trava, mas um pedaço dela ficou dentro")
                self.assertEqual(rel.avisos, [], rel.texto())

    def test_sem_trava_cada_pedaco_que_sobra_reprova(self):
        sobras = [
            (("licenca_local.gd",), self.SEM_LICENCA, "autoload/Licenca"),       # ficou o script da trava
            (("autoload/Licenca.gd",), self.SEM_LICENCA, "licenca_local"),       # ficou a licença
            (self.SO_O_JOGO, AUTOLOADS, "o registro do autoload"),               # ficou só o registro
        ]
        for motor, plataforma in ALVOS:
            for sem, autoloads, pedaco in sobras:
                with self.subTest(motor=motor, plataforma=plataforma, pedaco=pedaco):
                    arquivo = self.jogo(motor, plataforma, sem=sem, autoloads=autoloads)
                    rel = self.conferir(arquivo, motor, plataforma, sem_trava=True)
                    self.reprova(rel, "um pedaço dela ficou dentro")
                    self.assertTrue(any(pedaco in e for e in rel.erros), rel.texto())

    def test_sem_trava_continua_cobrando_a_criptografia_e_o_motor(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                aberto = self.jogo(motor, plataforma, sem=self.SO_O_JOGO, autoloads=self.SEM_LICENCA,
                                   abertos=("main.gd",))
                self.reprova(self.conferir(aberto, motor, plataforma, sem_trava=True), "SEM criptografia")
                outro = self.jogo(motor, plataforma, sem=self.SO_O_JOGO, autoloads=self.SEM_LICENCA,
                                  chave_do_motor=OUTRA)
                self.reprova(self.conferir(outro, motor, plataforma, sem_trava=True),
                             "NÃO carrega a chave desta máquina")

    def test_sem_trava_exe_com_indice_ilegivel_olha_o_arquivo(self):
        # sem a lista de arquivos, vale o que aparece no EXE: o nome da licença ou o registro da trava
        com = self.jogo("3.6", "windows")
        dados = bytearray(com.read_bytes())
        fim = len(dados) - 12
        inicio = fim - struct.unpack("<Q", dados[fim:fim + 8])[0]
        dados[inicio + 84:inicio + 88] = struct.pack("<I", 999_999_999)   # quantidade de arquivos absurda
        com.write_bytes(dados)
        rel = self.conferir(com, "3.6", "windows", sem_trava=True)
        self.reprova(rel, "um pedaço dela ficou dentro")
        self.assertTrue(any("nada da trava ficou dentro" in a for a in rel.avisos), rel.texto())

    # ------------------------------------------------------------ todos os scripts criptografados
    def test_script_do_jogo_aberto_reprova_nos_quatro_tipos(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, abertos=("main.gd",)), motor, plataforma)
                self.reprova(rel, "Há script do jogo SEM criptografia")
                self.assertTrue(any("main.gdc" in e for e in rel.erros), rel.texto())

    def test_arquivo_bom_conta_os_scripts_criptografados(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma), motor, plataforma)
                self.assertIn("Todos os scripts do jogo estão criptografados (3).", rel.ok_itens)

    def test_muitos_scripts_abertos_cabem_numa_linha(self):
        extras = {f"cenas/n{i}.gdc": b"GDSC" + b"x" * 40 for i in range(9)}
        rel = self.conferir(self.jogo("3.6", "android", extras=extras), "3.6", "android")
        self.reprova(rel, "(e mais 4)")

    def test_sem_criptografia_nao_cobra_os_scripts(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, cripto=False), motor, plataforma, cripto=False)
                self.assertTrue(rel.ok, rel.texto())
                self.assertFalse(any("scripts do jogo" in t for t in rel.ok_itens + rel.avisos), rel.texto())

    def test_scripts_embutidos_em_cenas_e_recursos(self):
        proj = self.tmp / "jogo"
        arquivos = {
            "main.tscn": '[gd_scene load_steps=2 format=2]\n\n[ext_resource path="res://main.gd" type="Script" id=1]\n',
            "cenas/fase.tscn": '[gd_scene format=2]\n\n[sub_resource type="GDScript" id=1]\nscript/source = "extends Node"\n',
            "dados/regra.tres": '[gd_resource type="GDScript" format=2]\n\n[resource]\nscript/source = "extends Node"\n',
            "dados/tema.tres": '[gd_resource type="Theme" format=2]\n\n[resource]\n',
            "texto.tscn": '[gd_scene format=2]\n\n[node name="A" type="Label"]\ntext = "type=\\"GDScript\\" num texto"\n',
            ".import/velha.tscn": '[sub_resource type="GDScript" id=1]\n',
            "main.gd": "extends Node\n",
        }
        for nome, texto in arquivos.items():
            (proj / nome).parent.mkdir(parents=True, exist_ok=True)
            (proj / nome).write_text(texto, encoding="utf-8")
        (proj / "bin.scn").write_bytes(b"RSRC\0\0" + b"GDScript\0" + b"script/source\0extends Node")
        (proj / "arte.res").write_bytes(b"RSRC\0\0" + b"StreamTexture\0")
        self.assertEqual(scripts_embutidos(proj), ["bin.scn", "cenas/fase.tscn", "dados/regra.tres"])
        self.assertEqual(scripts_embutidos(proj, limite=1), ["bin.scn"])
        self.assertEqual(scripts_embutidos(self.tmp / "nao-existe"), [])

    def _gravar(self, proj, arquivos):
        for nome, conteudo in arquivos.items():
            (proj / nome).parent.mkdir(parents=True, exist_ok=True)
            if isinstance(conteudo, bytes):
                (proj / nome).write_bytes(conteudo)
            else:
                (proj / nome).write_text(conteudo, encoding="utf-8")
        return proj

    COM_SCRIPT = b"RSRC\0\0" + b"GDScript\0" + b"script/source\0extends Node\nvar segredo = 1\n" + b"\0" * 9000
    SEM_SCRIPT = b"RSRC\0\0" + b"StreamTexture\0" + b"\0" * 9000

    def test_cena_binaria_compactada_e_aberta_para_olhar_dentro(self):
        # o editor do Godot grava cena/recurso binário compactado: o código embutido não aparece no arquivo
        proj = self._gravar(self.tmp / "jogo", {
            "deflate.scn": pacotes.compactado(self.COM_SCRIPT, 1),
            "gzip.res": pacotes.compactado(self.COM_SCRIPT, 3),
            "arte.res": pacotes.compactado(self.SEM_SCRIPT, 1),
            "fastlz.scn": pacotes.compactado(self.COM_SCRIPT, 0),     # este o Gerador não sabe abrir
            "estragado.res": b"RSCC" + b"\1\0\0\0" + b"\0\x10\0\0" + b"\xff\xff\0\0" + b"lixo",
        })
        self.assertNotIn(b"GDScript", (proj / "deflate.scn").read_bytes())
        nao_lidos = []
        self.assertEqual(scripts_embutidos(proj, nao_lidos=nao_lidos), ["deflate.scn", "gzip.res"])
        self.assertEqual(nao_lidos, ["estragado.res", "fastlz.scn"])
        self.assertEqual(scripts_embutidos(proj), ["deflate.scn", "gzip.res"])   # sem a lista também funciona

    def test_abrir_compactado(self):
        dados = os.urandom(10_000) + b"fim"
        for modo in (1, 3):
            self.assertEqual(abrir_compactado(pacotes.compactado(dados, modo)), dados)
        self.assertEqual(abrir_compactado(pacotes.compactado(b"x" * 8192, 1, bloco=4096)), b"x" * 8192)  # bloco final vazio
        self.assertIsNone(abrir_compactado(pacotes.compactado(dados, 0)))
        self.assertIsNone(abrir_compactado(b"RSRC" + dados))
        self.assertIsNone(abrir_compactado(b"RSCC" + b"\0" * 4))
        self.assertIsNone(abrir_compactado(pacotes.compactado(dados, 1)[:60]))

    @unittest.skipUnless(_tem_zstd(), "este Python não tem Zstandard")
    def test_cena_compactada_em_zstandard_que_e_o_padrao_do_editor(self):
        proj = self._gravar(self.tmp / "jogo", {"fase.scn": pacotes.compactado(self.COM_SCRIPT, 2),
                                                "arte.res": pacotes.compactado(self.SEM_SCRIPT, 2)})
        nao_lidos = []
        self.assertEqual(scripts_embutidos(proj, nao_lidos=nao_lidos), ["fase.scn"])
        self.assertEqual(nao_lidos, [])

    def test_pasta_com_gdignore_fica_de_fora(self):
        # o Godot não importa nem exporta o que está numa pasta com ".gdignore"
        cena = '[gd_scene format=2]\n\n[sub_resource type="GDScript" id=1]\nscript/source = "extends Node"\n'
        proj = self._gravar(self.tmp / "jogo", {
            "rascunho/.gdignore": "", "rascunho/velha.tscn": cena, "rascunho/dentro/outra.tscn": cena,
            "rascunho/Solto.GD": "extends Node\n", "jogo/fase.tscn": cena, "jogo/main.gd": "extends Node\n",
        })
        self.assertEqual(scripts_embutidos(proj), ["jogo/fase.tscn"])
        self.assertEqual([r.as_posix() for r in arquivos_do_projeto(proj)], ["jogo/fase.tscn", "jogo/main.gd"])
        self.assertEqual(scripts_com_outra_extensao(proj), [])

    def test_scripts_com_outra_extensao(self):
        proj = self._gravar(self.tmp / "jogo", {"main.gd": "extends Node\n", "Fase.GD": "extends Node\n",
                                                "cenas/Chefe.Gd": "extends Node\n", "leia.gdx": "x",
                                                ".import/Velho.GD": "x"})
        self.assertEqual(scripts_com_outra_extensao(proj), ["Fase.GD", "cenas/Chefe.Gd"])

    # ------------------------------------------------------------ as configurações do jogo (project.binary)
    def test_configuracoes_do_jogo(self):
        bruto = pacotes.project_binary(AUTOLOADS, {"display/window/size/width": "1920"})
        cfg = configuracoes_do_jogo(bruto)
        self.assertEqual(cfg["autoload/Licenca"], "*res://autoload/Licenca.gd")
        self.assertEqual(cfg["autoload/Som"], "*res://som.gd")
        self.assertEqual(cfg["application/config/name"], "Jogo")
        self.assertEqual(configuracoes_do_jogo(bruto + b"qualquer coisa depois"), cfg)   # o que vem depois não atrapalha
        # valor que não é texto (aqui um inteiro: tipo 2) fica como None, e a leitura continua
        inteiro = (b"ECFG" + struct.pack("<I", 2) + struct.pack("<I", 9) + b"a/numero" + b"x"[:1]
                   + struct.pack("<I", 8) + struct.pack("<II", 2, 7)
                   + struct.pack("<I", 7) + b"a/texto" + struct.pack("<I", 12) + struct.pack("<II", 4, 2) + b"oi\0\0")
        self.assertEqual(configuracoes_do_jogo(inteiro), {"a/numerox": None, "a/texto": "oi"})
        for ruim in (b"", b"ECFG", bruto[:40], b"XCFG" + bruto[4:], b"ECFG" + struct.pack("<I", 999_999) + bruto[8:],
                     b"ECFG" + os.urandom(64), b"ECFG" + struct.pack("<I", 1) + struct.pack("<I", 3) + b"abc"
                     + struct.pack("<I", 0)):
            self.assertIsNone(configuracoes_do_jogo(ruim), ruim[:20])

    def test_configuracoes_do_exe_acha_o_project_binary_nos_tres_formatos(self):
        for motor, formato in (("3.6", 1), ("4.6.1", 2), ("4.6.1", 3)):
            with self.subTest(formato=formato):
                # um "ECFG" solto no meio de outro arquivo do jogo não confunde
                exe = self.jogo(motor, "windows", formato=formato, extras={"musica.ogg": b"OggS" + b"ECFG" + os.urandom(300)})
                with open(exe, "rb") as f:
                    cfgs = configuracoes_do_exe(f)
                self.assertEqual(len(cfgs), 1)
                self.assertEqual(cfgs[0]["autoload/Licenca"], "*res://autoload/Licenca.gd")
        with open(pacotes.exe(self.tmp / "vazio.exe", None), "rb") as f:
            self.assertEqual(configuracoes_do_exe(f), [])

    def test_registro_escrito_em_outro_lugar_das_configuracoes_nao_vale(self):
        # o texto do registro está no arquivo, mas NÃO como o autoload "Licenca": a trava não abriria
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                bruto = pacotes.project_binary(self.SEM_LICENCA, {"application/Licenca": "*res://autoload/Licenca.gd",
                                                                  "Licenca": "*res://autoload/Licenca.gd"})
                arquivo = self.jogo(motor, plataforma, extras={"project.binary": bruto})
                self.reprova(self.conferir(arquivo, motor, plataforma), "NÃO está registrada")

    def test_registro_sem_o_asterisco_ou_apontando_para_outro_lado_nao_vale(self):
        for valor in ("res://autoload/Licenca.gd", "*res://autoload/licenca.gd", "*res://autoload/Licenca.gd2", ""):
            for motor, plataforma in (("3.6", "windows"), ("4.6.1", "android")):
                with self.subTest(valor=valor, motor=motor):
                    arquivo = self.jogo(motor, plataforma, autoloads={"Som": "*res://som.gd", "Licenca": valor})
                    self.reprova(self.conferir(arquivo, motor, plataforma), "NÃO está registrada")

    def test_desvio_do_registro_da_trava_reprova(self):
        # "autoload/Licenca.standalone": o Godot 3 usaria ESTE valor no lugar do registro, no jogo exportado
        desviado = dict(AUTOLOADS, **{"Licenca.standalone": ""})
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, autoloads=desviado), motor, plataforma)
                self.reprova(rel, "têm um desvio para ela (autoload/Licenca.standalone)")
                self.assertFalse(any("registrada para abrir junto" in t for t in rel.ok_itens), rel.texto())

    def test_sem_trava_o_desvio_tambem_e_sobra(self):
        sobra = dict(self.SEM_LICENCA, **{"Licenca.pc": "*res://x.gd"})
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                arquivo = self.jogo(motor, plataforma, sem=self.SO_O_JOGO, autoloads=sobra)
                rel = self.conferir(arquivo, motor, plataforma, sem_trava=True)
                self.reprova(rel, "o registro do autoload")

    def test_exe_com_as_configuracoes_ilegiveis_avisa_ou_reprova(self):
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                bom = self.jogo(motor, "windows")
                dados = bom.read_bytes()
                self.assertEqual(dados.count(b"ECFG"), 1)
                # a marca do project.binary estragada: não dá para ler, mas o texto do registro está lá -> aviso
                bom.write_bytes(dados.replace(b"ECFG", b"ECFX"))
                rel = self.conferir(bom, motor, "windows")
                self.assertTrue(rel.ok, rel.texto())
                self.assertTrue(any("project.binary" in a for a in rel.avisos), rel.texto())
                # e sem nem o texto do registro: reprova
                bom.write_bytes(dados.replace(b"ECFG", b"ECFX").replace(b"*res://autoload/Licenca.gd",
                                                                        b"*res://autoload/Xicenca.gd"))
                self.reprova(self.conferir(bom, motor, "windows"), "NÃO está registrada")

    # ------------------------------------------------------------ script vazio e extensão em maiúsculas
    def test_godot3_script_vazio_nao_reprova(self):
        # o Godot 3 copia o script vazio como está (.gd): não há código nele para proteger
        for plataforma in ("android", "windows"):
            with self.subTest(plataforma=plataforma):
                rel = self.conferir(self.jogo("3.6", plataforma, extras={"vazio.gd": b"", "cenas/outro.gd": b""}),
                                    "3.6", plataforma)
                self.assertTrue(rel.ok, rel.texto())
                self.assertEqual(rel.avisos, [], rel.texto())
                self.assertIn("Todos os scripts do jogo estão criptografados (3).", rel.ok_itens)
                # mas um .gd COM código continua reprovando
                rel = self.conferir(self.jogo("3.6", plataforma, extras={"aberto.gd": b"extends Node\n"}),
                                    "3.6", plataforma)
                self.reprova(rel, "Há script do jogo SEM criptografia")
                self.assertTrue(any("aberto.gd" in e for e in rel.erros), rel.texto())

    def test_script_com_a_extensao_em_maiusculas_tambem_e_script(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, extras={"cenas/Fase.GD": b"extends Node\nvar x = 1\n"}),
                                    motor, plataforma)
                self.reprova(rel, "Há script do jogo SEM criptografia")
                self.assertTrue(any("cenas/Fase.GD" in e for e in rel.erros), rel.texto())

    def test_parece_aberto(self):
        self.assertTrue(_parece_aberto(b"extends Node\n"))
        self.assertTrue(_parece_aberto(b"# coment\xc3\xa1rio\nclass_name Jogo\nextends Node\n"))
        self.assertTrue(_parece_aberto(b"@tool\nextends EditorPlugin\n"))
        self.assertTrue(_parece_aberto(b"GDSC\x65\x00\x00\x00" + os.urandom(40)))     # os "tokens" do Godot 4
        self.assertFalse(_parece_aberto(b""))
        self.assertFalse(_parece_aberto(pacotes.cifrado_godot4(b"extends Node\n" * 30, CHAVE)[:256]))
        self.assertFalse(_parece_aberto(b"GDEC" + pacotes.cifrado_godot4(b"extends Node\n", CHAVE)))

    def test_arquivos_do_pacote_diz_quais_estao_criptografados(self):
        exe = self.jogo("4.6.1", "windows", abertos=("main.gd",))
        with open(exe, "rb") as f:
            marcas, arquivos = arquivos_do_pacote(f, CHAVE)
        self.assertTrue(marcas & 1)
        estado = dict(arquivos)
        self.assertEqual((estado["main.gdc"] & 1, estado["licenca_local.gdc"] & 1, estado["autoload/Licenca.gdc"] & 1),
                         (0, 1, 1))

    # ------------------------------------------------------------ o arquivo bom
    def test_os_quatro_tipos_criptografados_passam_sem_aviso(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma), motor, plataforma)
                self.assertTrue(rel.ok, rel.texto())
                self.assertEqual(rel.avisos, [], rel.texto())
                tipo = "APK" if plataforma == "android" else "EXE"
                self.assertIn(f"Trava de licença dentro do {tipo} e registrada para abrir junto com o jogo.",
                              rel.ok_itens)
                self.assertIn("Hash e sal do serial não aparecem em texto aberto.", rel.ok_itens)
                self.assertIn("Motor do jogo com a chave desta máquina (ele abre o que foi criptografado).",
                              rel.ok_itens)

    # ------------------------------------------------------------ o motor e a chave
    def test_motor_compilado_com_outra_chave_reprova(self):
        # o jogo está cifrado com a chave certa, mas o motor carrega outra: na máquina, ele não abriria
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, chave_do_motor=OUTRA), motor, plataforma)
                self.reprova(rel, "NÃO carrega a chave desta máquina")
                self.assertIn("NÃO ABRIRIA", rel.texto())
                rel = self.conferir(self.jogo(motor, plataforma, chave_do_motor=""), motor, plataforma)
                self.reprova(rel, "NÃO carrega a chave desta máquina")

    # ------------------------------------------------------------ o motor blindado
    def test_motor_de_antes_da_blindagem_reprova(self):
        # o jogo está certo e o motor tem a chave, mas é o antigo: um override.cfg ao lado tiraria a trava
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, blindado=False), motor, plataforma)
                self.reprova(rel, "é de ANTES da blindagem")
                self.assertIn("override.cfg", rel.texto())
                self.assertIn("Motor do jogo com a chave desta máquina", rel.texto())   # a chave estava certa
                rel = self.conferir(self.jogo(motor, plataforma), motor, plataforma)
                self.assertTrue(rel.ok, rel.texto())
                self.assertTrue(any(item.startswith("Motor blindado") for item in rel.ok_itens), rel.texto())

    def test_sem_trava_tambem_exige_o_motor_blindado(self):
        # o código continua criptografado; o motor antigo deixaria rodar script de fora dentro do jogo
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                arquivo = self.jogo(motor, plataforma, sem=self.SO_O_JOGO, autoloads=self.SEM_LICENCA, blindado=False)
                self.reprova(self.conferir(arquivo, motor, plataforma, sem_trava=True), "é de ANTES da blindagem")

    def test_apk_com_uma_arquitetura_sem_a_blindagem_reprova(self):
        libs = pacotes.bibliotecas_falsas(CHAVE, ("arm64-v8a",))
        libs.update(pacotes.bibliotecas_falsas(CHAVE, ("armeabi-v7a",), blindado=False))
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                rel = self.conferir(self.jogo(motor, "android", bibliotecas=libs), motor, "android")
                self.reprova(rel, "é de ANTES da blindagem")

    def test_motor_blindado(self):
        self.assertIs(motor_blindado(pacotes.exe(self.tmp / "b.exe", None, pacotes.motor_falso(CHAVE))), True)
        self.assertIs(motor_blindado(pacotes.exe(self.tmp / "a.exe", None,
                                                 pacotes.motor_falso(CHAVE, blindado=False))), False)
        self.assertIs(motor_blindado(pacotes.modelo_apk(self.tmp / "b.apk", CHAVE)), True)
        self.assertIs(motor_blindado(pacotes.modelo_apk(self.tmp / "a.apk", CHAVE, blindado=False)), False)
        self.assertIsNone(motor_blindado(pacotes.apk(self.tmp / "s.apk", {}, bibliotecas={})))
        self.assertIsNone(motor_blindado(self.tmp / "não existe.exe"))

    def test_apk_com_uma_arquitetura_sem_a_chave_reprova(self):
        # TV Box de 32 bits usa uma biblioteca, o de 64 usa outra: as duas têm que carregar a chave
        libs = pacotes.bibliotecas_falsas(CHAVE, ("arm64-v8a",))
        libs.update(pacotes.bibliotecas_falsas(OUTRA, ("armeabi-v7a",)))
        for motor in ("3.6", "4.6.1"):
            with self.subTest(motor=motor):
                rel = self.conferir(self.jogo(motor, "android", bibliotecas=libs), motor, "android")
                self.reprova(rel, "NÃO carrega a chave desta máquina")

    def test_sem_criptografia_ninguem_cobra_a_chave_do_motor(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                arquivo = self.jogo(motor, plataforma, cripto=False, chave_do_motor="")
                rel = self.conferir(arquivo, motor, plataforma, cripto=False, chave="")
                self.assertTrue(rel.ok, rel.texto())
                self.assertNotIn("Motor do jogo", rel.texto())
                self.assertNotIn("blindad", rel.texto())   # sem criptografia o motor é o oficial do Godot

    def test_motor_tem_a_chave(self):
        exe = pacotes.exe(self.tmp / "m.exe", None, pacotes.motor_falso(CHAVE))
        self.assertIs(motor_tem_a_chave(exe, CHAVE), True)
        self.assertIs(motor_tem_a_chave(exe, OUTRA), False)
        self.assertIsNone(motor_tem_a_chave(exe, "não é chave"))
        self.assertIsNone(motor_tem_a_chave(self.tmp / "não existe.exe", CHAVE))
        modelo = pacotes.modelo_apk(self.tmp / "m.apk", CHAVE)
        self.assertIs(motor_tem_a_chave(modelo, CHAVE), True)
        self.assertIs(motor_tem_a_chave(modelo, OUTRA), False)
        sem_motor = pacotes.apk(self.tmp / "s.apk", {}, bibliotecas={})
        self.assertIsNone(motor_tem_a_chave(sem_motor, CHAVE))
        # a chave no fim de um bloco de leitura e começo do outro também é achada
        bruta = bytes.fromhex(CHAVE)
        (self.tmp / "b.exe").write_bytes(b"MZ" + b"\0" * (1024 * 1024 - 2 - 10) + bruta + b"\0" * 50)
        self.assertIs(motor_tem_a_chave(self.tmp / "b.exe", CHAVE), True)

    def test_godot4_diz_que_abriu_com_a_chave_da_maquina(self):
        rel = self.conferir(self.jogo("4.6.1", "windows"), "4.6.1", "windows")
        self.assertIn("Pacote do Godot 4 com o índice criptografado (abre com a chave desta máquina).", rel.ok_itens)
        rel = self.conferir(self.jogo("4.6.1", "android"), "4.6.1", "android")
        self.assertIn("Scripts da licença e da trava criptografados com a chave desta máquina.", rel.ok_itens)

    def test_sem_criptografia_passa_com_aviso_mas_a_trava_continua_obrigatoria(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, cripto=False), motor, plataforma, cripto=False, chave="")
                self.assertTrue(rel.ok, rel.texto())
                self.assertTrue(any("texto aberto" in a for a in rel.avisos), rel.texto())
                rel = self.conferir(self.jogo(motor, plataforma, cripto=False, sem=("autoload/Licenca.gd",)),
                                    motor, plataforma, cripto=False, chave="")
                self.reprova(rel, "TRAVA DE LICENÇA")

    # ------------------------------------------------------------ a trava tem que estar dentro
    def test_sem_o_script_da_trava_reprova(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, sem=("autoload/Licenca.gd",)), motor, plataforma)
                self.reprova(rel, "TRAVA DE LICENÇA (autoload/Licenca) NÃO está dentro")

    def test_trava_no_pacote_mas_sem_registro_reprova(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, autoloads={"Som": "*res://som.gd"}), motor, plataforma)
                self.reprova(rel, "NÃO está registrada")

    def test_registro_de_outro_script_com_o_nome_licenca_nao_vale(self):
        rel = self.conferir(self.jogo("3.6", "android", autoloads={"Licenca": "*res://outra/Trava.gd"}),
                            "3.6", "android")
        self.reprova(rel, "NÃO está registrada")

    def test_sem_o_arquivo_da_licenca_reprova(self):
        for motor, plataforma in ALVOS:
            with self.subTest(motor=motor, plataforma=plataforma):
                rel = self.conferir(self.jogo(motor, plataforma, sem=("licenca_local.gd",)), motor, plataforma)
                self.reprova(rel, "licenca_local) NÃO está dentro")

    def test_apk_sem_project_binary_avisa_em_vez_de_reprovar(self):
        import zipfile
        bom = self.jogo("3.6", "android")
        sem = self.tmp / "sem.apk"
        with zipfile.ZipFile(bom) as de, zipfile.ZipFile(sem, "w") as para:
            for item in de.infolist():
                if item.filename != "assets/project.binary":
                    para.writestr(item, de.read(item.filename))
        rel = self.conferir(sem, "3.6", "android")
        self.assertTrue(rel.ok, rel.texto())
        self.assertTrue(any("project.binary" in a for a in rel.avisos))

    # ------------------------------------------------------------ a criptografia tem que ter funcionado
    def test_godot3_licenca_ou_trava_fora_da_criptografia_reprova(self):
        for plataforma in ("android", "windows"):
            with self.subTest(plataforma=plataforma):
                rel = self.conferir(self.jogo("3.6", plataforma, abertos=("licenca_local.gd",)), "3.6", plataforma)
                self.reprova(rel, "A licença NÃO saiu criptografada")
                self.reprova(rel, "texto aberto")
                rel = self.conferir(self.jogo("3.6", plataforma, abertos=("autoload/Licenca.gd",)), "3.6", plataforma)
                self.reprova(rel, "A trava de licença NÃO saiu criptografada")

    def test_godot4_apk_script_aberto_reprova(self):
        rel = self.conferir(self.jogo("4.6.1", "android", abertos=("licenca_local.gd",)), "4.6.1", "android")
        self.reprova(rel, "Script NÃO criptografado: assets/licenca_local.gdc")
        self.reprova(rel, "texto aberto")
        rel = self.conferir(self.jogo("4.6.1", "android", abertos=("autoload/Licenca.gd",)), "4.6.1", "android")
        self.reprova(rel, "Script NÃO criptografado: assets/autoload/Licenca.gdc")

    def test_godot4_exe_que_nao_abre_com_a_chave_da_maquina_reprova(self):
        rel = self.conferir(self.jogo("4.6.1", "windows", chave=OUTRA), "4.6.1", "windows")
        self.reprova(rel, "NÃO abre com a chave desta máquina")

    def test_godot4_exe_sem_criptografia_no_pacote_reprova(self):
        rel = self.conferir(self.jogo("4.6.1", "windows", indice_cifrado=False), "4.6.1", "windows")
        self.reprova(rel, "O pacote do Godot 4 NÃO está criptografado")

    def test_godot4_apk_cifrado_com_outra_chave_so_avisa(self):
        # o hash não está aberto; o formato é que não foi reconhecido (não é prova de defeito)
        rel = self.conferir(self.jogo("4.6.1", "android", chave=OUTRA), "4.6.1", "android")
        self.assertTrue(rel.ok, rel.texto())
        self.assertTrue(any("Não reconheci o formato" in a for a in rel.avisos), rel.texto())

    def test_hash_em_utf32_tambem_e_achado(self):
        for plataforma in ("android", "windows"):
            rel = self.conferir(self.jogo("3.6", plataforma, extras={"dados.bin": H.encode("utf-32-le")}),
                                "3.6", plataforma)
            self.reprova(rel, "texto aberto")

    # ------------------------------------------------------------ o índice do pacote (EXE)
    def test_indice_nos_tres_formatos_aberto_e_criptografado(self):
        casos = [("3.6", 1, False), ("4.6.1", 2, False), ("4.6.1", 2, True), ("4.6.1", 3, False), ("4.6.1", 3, True)]
        for motor, formato, cifrado in casos:
            with self.subTest(formato=formato, cifrado=cifrado):
                exe = self.jogo(motor, "windows", formato=formato, indice_cifrado=cifrado)
                with open(exe, "rb") as f:
                    marcas, caminhos = indice_do_pacote(f, CHAVE)
                self.assertEqual(bool(marcas & 1), cifrado)
                extensao = ".gde" if formato == 1 else ".gdc"
                self.assertEqual(sorted(caminhos), sorted([
                    "main" + extensao, "main.gd.remap", "licenca_local" + extensao, "licenca_local.gd.remap",
                    "autoload/Licenca" + extensao, "autoload/Licenca.gd.remap", "project.binary"]))

    def test_godot4_formato_antigo_do_pacote_tambem_e_conferido(self):
        rel = self.conferir(self.jogo("4.6.1", "windows", formato=2), "4.6.1", "windows")
        self.assertTrue(rel.ok, rel.texto())
        self.assertEqual(rel.avisos, [])
        rel = self.conferir(self.jogo("4.6.1", "windows", formato=2, sem=("autoload/Licenca.gd",)), "4.6.1", "windows")
        self.reprova(rel, "TRAVA DE LICENÇA")

    def test_indice_criptografado_sem_a_chave_na_mao_avisa(self):
        rel = self.conferir(self.jogo("4.6.1", "windows"), "4.6.1", "windows", chave="")
        self.assertTrue(rel.ok, rel.texto())
        self.assertTrue(any("lista de arquivos" in a for a in rel.avisos), rel.texto())
        self.assertIn("Pacote do Godot 4 com o índice criptografado.", rel.ok_itens)

    def test_indice_estragado_avisa_em_vez_de_reprovar(self):
        exe = self.jogo("3.6", "windows")
        dados = bytearray(exe.read_bytes())
        inicio = len(dados) - 12 - struct.unpack("<Q", dados[-12:-4])[0]
        dados[inicio + 84:inicio + 88] = struct.pack("<I", 9999)   # diz ter 9999 arquivos
        exe.write_bytes(dados)
        rel = self.conferir(exe, "3.6", "windows")
        self.assertTrue(any("lista de arquivos" in a for a in rel.avisos), rel.texto())
        # sem o índice, vale a conferência antiga: o nome do .gde aparece no pacote
        self.assertIn("Script da licença criptografado (.gde).", rel.ok_itens)

    # ------------------------------------------------------------ arquivos que nem são o que dizem
    def test_apk_corrompido(self):
        ruim = self.tmp / "r.apk"
        ruim.write_bytes(b"isto nao e zip")
        self.assertFalse(self.conferir(ruim, "3.6", "android").ok)

    def test_exe_invalido_e_sem_pacote(self):
        ruim = self.tmp / "x.exe"
        ruim.write_bytes(b"ELF" + b"\0" * 100)
        self.assertFalse(self.conferir(ruim, "4.6.1", "windows").ok)
        sem = self.conferir(pacotes.exe(self.tmp / "s.exe", None), "4.6.1", "windows", cripto=False, chave="")
        self.assertTrue(any("embutido" in a for a in sem.avisos))

    # ------------------------------------------------------------ o arquivo criptografado do Godot 4
    def test_abrir_cifrado_do_godot4(self):
        for tamanho in (1, 16, 33, 5000):
            dados = os.urandom(tamanho)
            cifrado = pacotes.cifrado_godot4(dados, CHAVE)
            self.assertEqual(abrir_cifrado_godot4(cifrado, CHAVE), dados)
            self.assertIsNone(abrir_cifrado_godot4(cifrado, OUTRA))
            self.assertIsNone(abrir_cifrado_godot4(cifrado, ""))
            self.assertIsNone(abrir_cifrado_godot4(cifrado[:-1], CHAVE))
        self.assertIsNone(abrir_cifrado_godot4(b"GDSC" + os.urandom(80), CHAVE))
        # arquivo vazio "abre" com qualquer chave (o MD5 do nada é sempre o mesmo): não vale como prova
        self.assertIsNone(abrir_cifrado_godot4(pacotes.cifrado_godot4(b"", CHAVE), OUTRA))
        self.assertIsNone(abrir_cifrado_godot4(b"curto", CHAVE))


if __name__ == "__main__":
    unittest.main()
