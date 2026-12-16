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
from lsgerador.verificar import abrir_cifrado_godot4, indice_do_pacote, motor_tem_a_chave, verificar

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
             formato=None, indice_cifrado=None, extras=None, chave_do_motor=CHAVE, bibliotecas=None):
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
                               bibliotecas=bibliotecas or pacotes.bibliotecas_falsas(chave_do_motor))
        formato = formato or (1 if motor.startswith("3") else 3)
        if indice_cifrado is None:
            indice_cifrado = cripto and formato != 1
        return pacotes.exe(self.tmp / f"j{self.n}.exe",
                           pacotes.pacote(arquivos, formato, chave, cifrados, indice_cifrado),
                           pacotes.motor_falso(chave_do_motor))

    def conferir(self, arquivo, motor, plataforma, cripto=True, chave=CHAVE):
        return verificar(arquivo, plataforma, motor, cripto, H, S, chave)

    def reprova(self, rel, pedaco):
        self.assertFalse(rel.ok, rel.texto())
        self.assertTrue(any(pedaco in e for e in rel.erros), rel.texto())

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
