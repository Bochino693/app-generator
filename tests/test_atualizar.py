"""A atualização do próprio Gerador: conferir o arquivo, trocar o programa em uso e desfazer se der errado.

Nada vai à rede; o ".exe" é um arquivo de mentira (com a versão gravada do
jeito que o Windows grava) e o "abrir o programa novo" é uma função do teste.
"""
import json
import os
import stat
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from ajuda import CasoComPasta

from lsgerador import VERSAO, atualizar
from lsgerador.config import Pastas
from lsgerador.util import ErroGerador, sha256_arquivo

NOVA = "99.1.0"       # sempre maior que a versão deste programa
MINIMO = 4096         # nos testes o "programa" é pequeno


def exe_falso(versao=NOVA, recheio=b"", tamanho=MINIMO * 2) -> bytes:
    """Um arquivo com cara de .exe: começa com MZ e traz a versão como o Windows grava."""
    dados = b"MZ" + b"\x90" * 62 + b"cabecalho" + recheio
    if versao:
        dados += "ProductVersion".encode("utf-16-le") + b"\x00\x00" + versao.encode("utf-16-le") + b"\x00\x00"
    return dados + b"\x01" * max(0, tamanho - len(dados))


class Processo:
    """O programa novo, de mentira: `vivo` diz se continua aberto."""

    def __init__(self, vivo=True):
        self.pid = 4242
        self.vivo = vivo
        self.matou = False

    def poll(self):
        return None if self.vivo else 1

    def kill(self):
        self.matou = True
        self.vivo = False

    def wait(self, timeout=None):
        return 1


class CasoAtualizar(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.pastas = Pastas(self.tmp / "raiz").criar()
        self.instalado = self.tmp / "Area de Trabalho"
        self.instalado.mkdir()
        self.exe = self.instalado / "GeradorLazerSport.exe"
        self.exe.write_bytes(exe_falso(VERSAO, b"programa antigo"))
        minimo = mock.patch.object(atualizar, "TAMANHO_MINIMO", MINIMO)
        minimo.start()
        self.addCleanup(minimo.stop)
        self.addCleanup(atualizar._parar_limpeza.set)
        self.chamadas = []

    def baixado(self, versao=NOVA, conteudo=None, tentativas=0, erro=""):
        """Deixa uma versão nova baixada e conferida, esperando a troca."""
        pasta = atualizar.pasta_de(self.pastas)
        pasta.mkdir(parents=True, exist_ok=True)
        arquivo = pasta / atualizar.nome_do_arquivo(versao)
        arquivo.write_bytes(conteudo if conteudo is not None else exe_falso(versao, b"programa novo"))
        atualizar.gravar_pendente(self.pastas, versao, sha256_arquivo(arquivo), tentativas, erro)
        return arquivo

    def abre_e_responde(self, cmd, **opcoes):
        """Um programa novo que abre direito: dá o sinal de vida."""
        self.chamadas.append((cmd, opcoes))
        sinal = next(a.split("=", 1)[1] for a in cmd if a.startswith("--sinal-de-vida="))
        Path(sinal).write_text("ok", encoding="utf-8")
        return Processo()

    def abre_e_morre(self, cmd, **opcoes):
        self.chamadas.append((cmd, opcoes))
        return Processo(vivo=False)


class TestVersoes(unittest.TestCase):
    def test_so_e_mais_nova_se_for_maior(self):
        self.assertTrue(atualizar.eh_mais_nova("2.1.0", "2.0.1"))
        self.assertTrue(atualizar.eh_mais_nova("2.0.2", "2.0.1"))
        self.assertTrue(atualizar.eh_mais_nova("10.0.0", "9.9.9"))
        self.assertTrue(atualizar.eh_mais_nova("2.1", "2.0.9"))
        self.assertTrue(atualizar.eh_mais_nova("2.0.1.1", "2.0.1"))
        self.assertFalse(atualizar.eh_mais_nova("2.0.1", "2.0.1"))
        self.assertFalse(atualizar.eh_mais_nova("2.0.1.0", "2.0.1"))
        self.assertFalse(atualizar.eh_mais_nova("2.0.0", "2.0.1"))
        self.assertFalse(atualizar.eh_mais_nova("1.9.9", "2.0.1"))

    def test_texto_que_nao_e_versao_nunca_e_mais_novo(self):
        for texto in ("", None, "nova", "v9.9.9", "9", "9.9.9-beta", "9.9.9; rm -rf", "../9.9.9", "9..9"):
            self.assertFalse(atualizar.eh_mais_nova(texto, "1.0.0"), texto)
            self.assertFalse(atualizar.versao_valida(texto), texto)

    def test_a_versao_deste_programa_e_uma_versao_de_verdade(self):
        self.assertTrue(atualizar.versao_valida(VERSAO))
        self.assertFalse(atualizar.eh_mais_nova(VERSAO))

    def test_fora_do_exe_do_windows_o_programa_nao_se_troca(self):
        self.assertIsNone(atualizar.exe_atual())  # os testes rodam do código-fonte
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(atualizar, "eh_windows", return_value=True):
            self.assertEqual(atualizar.exe_atual(), Path(sys.executable))
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(atualizar, "eh_windows", return_value=False):
            self.assertIsNone(atualizar.exe_atual())


class TestConferir(CasoAtualizar):
    def arquivo(self, dados):
        alvo = self.tmp / "novo.exe"
        alvo.write_bytes(dados)
        return alvo

    def test_le_a_versao_gravada_dentro_do_exe(self):
        self.assertEqual(atualizar.versao_do_exe(self.arquivo(exe_falso("2.1.0"))), "2.1.0")
        self.assertEqual(atualizar.versao_do_exe(self.arquivo(exe_falso("12.34.56"))), "12.34.56")
        self.assertEqual(atualizar.versao_do_exe(self.arquivo(exe_falso(""))), "")
        self.assertEqual(atualizar.versao_do_exe(self.tmp / "nao-existe.exe"), "")

    def test_versao_com_enchimento_entre_o_nome_e_o_valor(self):
        dados = (b"MZ" + b"\x00" * 30 + "ProductVersion".encode("utf-16-le") + b"\x00\x00\x00\x00"
                 + "3.4.5".encode("utf-16-le") + b"\x00\x00" + b"\x01" * MINIMO)
        self.assertEqual(atualizar.versao_do_exe(self.arquivo(dados)), "3.4.5")

    def test_arquivo_bom_passa_e_devolve_a_digital(self):
        alvo = self.arquivo(exe_falso())
        digital = sha256_arquivo(alvo)
        self.assertEqual(atualizar.conferir(alvo, NOVA, alvo.stat().st_size, digital.upper()), digital)
        self.assertEqual(atualizar.conferir(alvo, NOVA), digital)  # o site não informou tamanho nem digital

    def test_tamanho_diferente_do_anunciado(self):
        alvo = self.arquivo(exe_falso())
        with self.assertRaisesRegex(ErroGerador, "anunciou"):
            atualizar.conferir(alvo, NOVA, alvo.stat().st_size + 1)

    def test_pagina_de_erro_no_lugar_do_programa(self):
        with self.assertRaisesRegex(ErroGerador, "pequeno demais"):
            atualizar.conferir(self.arquivo(b"<html>Not Found</html>"), NOVA)
        with self.assertRaisesRegex(ErroGerador, "não é um programa"):
            atualizar.conferir(self.arquivo(b"PK" + b"\x00" * MINIMO * 2), NOVA)

    def test_digital_diferente_nao_instala(self):
        with self.assertRaisesRegex(ErroGerador, "SHA-256"):
            atualizar.conferir(self.arquivo(exe_falso()), NOVA, 0, "ab" * 32)

    def test_arquivo_que_nao_e_a_versao_anunciada(self):
        # o título da release mudou mas o .exe publicado ainda é o velho: instalar daria um laço sem fim
        with self.assertRaisesRegex(ErroGerador, f"anunciou a versão {NOVA}.*é a {VERSAO}"):
            atualizar.conferir(self.arquivo(exe_falso(VERSAO)), NOVA)

    def test_sem_versao_dentro_vale_o_resto(self):
        alvo = self.arquivo(exe_falso(""))
        self.assertEqual(atualizar.conferir(alvo, NOVA), sha256_arquivo(alvo))

    def test_arquivo_que_sumiu(self):
        with self.assertRaisesRegex(ErroGerador, "Não consegui ler"):
            atualizar.conferir(self.tmp / "sumiu.exe", NOVA)


class TestPendente(CasoAtualizar):
    def test_guarda_e_le(self):
        arquivo = self.baixado()
        p = atualizar.ler_pendente(self.pastas)
        self.assertEqual((p["versao"], p["arquivo"], p["sha256"], p["tentativas"], p["erro"]),
                         (NOVA, arquivo, sha256_arquivo(arquivo), 0, ""))

    def test_nada_baixado(self):
        self.assertIsNone(atualizar.ler_pendente(self.pastas))

    def test_versao_que_ja_e_a_minha_nao_esta_pendente(self):
        self.baixado(VERSAO)
        self.assertIsNone(atualizar.ler_pendente(self.pastas))
        self.baixado("0.0.1")
        self.assertIsNone(atualizar.ler_pendente(self.pastas))

    def test_arquivo_apagado_nao_esta_pendente(self):
        self.baixado().unlink()
        self.assertIsNone(atualizar.ler_pendente(self.pastas))

    def test_anotacao_estragada(self):
        self.baixado()
        anotacao = atualizar.pasta_de(self.pastas) / atualizar.ARQUIVO_PENDENTE
        for texto in ("", "{", "[]", '"texto"', json.dumps({"versao": NOVA, "sha256": "curta"}),
                      json.dumps({"versao": "nova", "sha256": "a" * 64}), json.dumps({"sha256": "a" * 64})):
            anotacao.write_text(texto, encoding="utf-8")
            self.assertIsNone(atualizar.ler_pendente(self.pastas), texto)

    def test_o_caminho_nunca_vem_da_anotacao(self):
        arquivo = self.baixado()
        fora = self.tmp / "outro.exe"
        fora.write_bytes(exe_falso())
        anotacao = atualizar.pasta_de(self.pastas) / atualizar.ARQUIVO_PENDENTE
        dados = json.loads(anotacao.read_text(encoding="utf-8"))
        dados["arquivo"] = str(fora)
        anotacao.write_text(json.dumps(dados), encoding="utf-8")
        self.assertEqual(atualizar.ler_pendente(self.pastas)["arquivo"], arquivo)

    def test_nome_do_arquivo_so_aceita_versao(self):
        self.assertEqual(atualizar.nome_do_arquivo("2.1.0"), "GeradorLazerSport-2.1.0.exe")
        for ruim in ("", "../../x", "2.1.0/..", "a.b.c"):
            with self.assertRaises(ErroGerador):
                atualizar.nome_do_arquivo(ruim)

    def test_tentativas_e_o_ultimo_erro(self):
        self.baixado()
        p = atualizar.ler_pendente(self.pastas)
        atualizar.anotar_tentativa(self.pastas, p)
        atualizar.anotar_tentativa(self.pastas, p, "o Windows não deixou")
        atualizar.anotar_tentativa(self.pastas, p)
        p = atualizar.ler_pendente(self.pastas)
        self.assertEqual((p["tentativas"], p["erro"]), (2, "o Windows não deixou"))


class TestPecinhas(CasoAtualizar):
    def test_ambiente_do_programa_novo_comeca_do_zero(self):
        env = atualizar.ambiente_limpo({"PATH": "/bin", "_PYI_ARCHIVE_FILE": "x", "_PYI_APPLICATION_HOME_DIR": "y",
                                        "_PYI_PARENT_PROCESS_LEVEL": "1", "_MEIPASS2": "z", "LSGERADOR_RAIZ": "r"})
        self.assertEqual(env, {"PATH": "/bin", "LSGERADOR_RAIZ": "r", "PYINSTALLER_RESET_ENVIRONMENT": "1"})

    def test_ambiente_padrao_e_o_do_processo(self):
        with mock.patch.dict(os.environ, {"_PYI_ARCHIVE_FILE": "x", "LS_TESTE": "1"}):
            env = atualizar.ambiente_limpo()
        self.assertNotIn("_PYI_ARCHIVE_FILE", env)
        self.assertEqual((env["LS_TESTE"], env["PYINSTALLER_RESET_ENVIRONMENT"]), ("1", "1"))

    def test_opcoes_do_programa_novo(self):
        argv = ["--janela=edge", "--atualizado-de=1.0.0", "--esperar-pid", "77", "--porta", "8080",
                "--sinal-de-vida=/tmp/velho.sinal", "--autoteste=r.json"]
        self.assertEqual(atualizar.argumentos_de_reinicio(argv, "2.0.1", 123, "/x/novo.sinal"),
                         ["--janela=edge", "--porta", "8080", "--autoteste=r.json",
                          "--atualizado-de=2.0.1", "--esperar-pid=123", "--sinal-de-vida=/x/novo.sinal"])
        self.assertEqual(atualizar.argumentos_de_reinicio(None, "2.0.1", 5),
                         ["--atualizado-de=2.0.1", "--esperar-pid=5"])

    def test_sinal_de_vida_so_escreve_arquivo_de_sinal(self):
        sinal = self.tmp / "abriu.sinal"
        atualizar.dar_sinal(sinal)
        self.assertEqual(sinal.read_text(encoding="utf-8"), VERSAO)
        outro = self.tmp / "config.json"
        atualizar.dar_sinal(outro)
        self.assertFalse(outro.exists())
        atualizar.dar_sinal(self.tmp / "pasta-que-nao-existe" / "abriu.sinal")  # não quebra

    def test_esperar_processo_que_ja_acabou(self):
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        self.assertTrue(atualizar.esperar_processo(p.pid, 5))
        self.assertTrue(atualizar.esperar_processo(os.getpid(), 5))
        self.assertTrue(atualizar.esperar_processo(0, 5))
        self.assertTrue(atualizar.esperar_processo("texto", 5))

    def test_esperar_processo_que_demora(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        inicio = time.monotonic()
        self.assertFalse(atualizar.esperar_processo(p.pid, 0.4))
        self.assertLess(time.monotonic() - inicio, 5)

    def test_esperar_processo_ate_ele_fechar(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
        threading.Thread(target=p.wait, daemon=True).start()  # como o sistema faz com processo de outro programa
        self.assertTrue(atualizar.esperar_processo(p.pid, 20))

    def test_abrir_passa_o_ambiente_limpo_e_a_pasta_do_programa(self):
        with mock.patch.dict(os.environ, {"_PYI_ARCHIVE_FILE": "x"}):
            atualizar.abrir(self.exe, ["--a"], executar=lambda cmd, **o: self.chamadas.append((cmd, o)))
        cmd, opcoes = self.chamadas[0]
        self.assertEqual(cmd, [str(self.exe), "--a"])
        self.assertEqual(opcoes["cwd"], str(self.instalado))
        self.assertNotIn("_PYI_ARCHIVE_FILE", opcoes["env"])
        self.assertEqual(opcoes["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")


class TestTrocar(CasoAtualizar):
    def test_o_novo_entra_no_lugar_e_o_antigo_fica_guardado(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        antigo = atualizar.trocar(self.exe, novo, sha256_arquivo(novo))
        self.assertEqual(self.exe.read_bytes(), novo.read_bytes())
        self.assertEqual(antigo.read_bytes(), antes)
        self.assertEqual(antigo.name, "GeradorLazerSport.exe.antigo")
        self.assertTrue(novo.exists())  # o download continua lá até a versão nova abrir
        self.assertEqual(sorted(p.name for p in self.instalado.iterdir()),
                         ["GeradorLazerSport.exe", "GeradorLazerSport.exe.antigo"])

    def test_resto_de_uma_troca_anterior_nao_atrapalha(self):
        (self.instalado / "GeradorLazerSport.exe.antigo").write_bytes(b"de outra vez")
        (self.instalado / "GeradorLazerSport.exe.novo").write_bytes(b"pela metade")
        novo = self.baixado()
        antes = self.exe.read_bytes()
        antigo = atualizar.trocar(self.exe, novo)
        self.assertEqual(antigo.read_bytes(), antes)
        self.assertEqual(self.exe.read_bytes(), novo.read_bytes())

    def test_copia_diferente_do_conferido_nao_troca(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        with self.assertRaisesRegex(ErroGerador, "Não troquei nada"):
            atualizar.trocar(self.exe, novo, "cd" * 32)
        self.assertEqual(self.exe.read_bytes(), antes)
        self.assertEqual([p.name for p in self.instalado.iterdir()], ["GeradorLazerSport.exe"])

    def test_sem_poder_gravar_na_pasta_nada_muda(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        with mock.patch.object(atualizar.shutil, "copyfile", side_effect=PermissionError(13, "Acesso negado")):
            with self.assertRaisesRegex(ErroGerador, "sem permissão"):
                atualizar.trocar(self.exe, novo)
        self.assertEqual(self.exe.read_bytes(), antes)
        self.assertEqual([p.name for p in self.instalado.iterdir()], ["GeradorLazerSport.exe"])

    def test_windows_nao_deixou_renomear_o_programa(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        with mock.patch.object(atualizar.os, "replace", side_effect=PermissionError(13, "Acesso negado")):
            with self.assertRaisesRegex(ErroGerador, "não deixou trocar"):
                atualizar.trocar(self.exe, novo)
        self.assertEqual(self.exe.read_bytes(), antes)
        self.assertEqual([p.name for p in self.instalado.iterdir()], ["GeradorLazerSport.exe"])

    def test_falhou_no_ultimo_passo_o_antigo_volta(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        de_verdade, feitos = os.replace, []

        def renomear(origem, destino):
            feitos.append(Path(origem).name)
            if len(feitos) == 2:  # o novo entrando no lugar
                raise OSError(5, "Erro de E/S")
            return de_verdade(origem, destino)

        with mock.patch.object(atualizar.os, "replace", side_effect=renomear):
            with self.assertRaisesRegex(ErroGerador, "pôr a versão nova no lugar"):
                atualizar.trocar(self.exe, novo)
        self.assertEqual(self.exe.read_bytes(), antes)
        self.assertEqual([p.name for p in self.instalado.iterdir()], ["GeradorLazerSport.exe"])

    def test_desfazer_devolve_o_antigo(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        antigo = atualizar.trocar(self.exe, novo)
        self.assertTrue(atualizar.desfazer(self.exe, antigo))
        self.assertEqual(self.exe.read_bytes(), antes)
        self.assertEqual([p.name for p in self.instalado.iterdir()], ["GeradorLazerSport.exe"])
        self.assertFalse(atualizar.desfazer(self.exe, antigo))  # não há mais o que devolver


class TestTrocarEAbrir(CasoAtualizar):
    def test_troca_abre_e_espera_o_sinal_de_vida(self):
        novo = self.baixado()
        atualizar.trocar_e_abrir(self.exe, novo, sha256_arquivo(novo), ["--janela=edge"],
                                 executar=self.abre_e_responde, espera=5)
        self.assertEqual(self.exe.read_bytes(), novo.read_bytes())
        cmd, opcoes = self.chamadas[0]
        self.assertEqual(cmd[:4], [str(self.exe), "--janela=edge", f"--atualizado-de={VERSAO}",
                                   f"--esperar-pid={os.getpid()}"])
        self.assertTrue(cmd[4].startswith("--sinal-de-vida=" + str(atualizar.pasta_de(self.pastas))))
        self.assertEqual(opcoes["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")
        self.assertEqual(list(atualizar.pasta_de(self.pastas).glob("*.sinal")), [])

    def test_programa_novo_que_demora_a_abrir_nao_e_desfeito(self):
        # PC com antivírus ou disco lento: o novo está vivo e só demora. Com o limite de 45 s a troca
        # era desfeita e a tela mandava baixar pelo site; a espera agora é longa enquanto ele vive.
        self.assertGreaterEqual(atualizar.ESPERA_DO_SINAL, 120)
        novo = self.baixado()
        vivo = Processo(vivo=True)

        def demora(cmd, **opcoes):
            sinal = next(c.split("=", 1)[1] for c in cmd if c.startswith("--sinal-de-vida="))
            threading.Timer(1.2, lambda: Path(sinal).write_text("abri", encoding="utf-8")).start()
            return vivo

        inicio = time.monotonic()
        atualizar.trocar_e_abrir(self.exe, novo, executar=demora, espera=30)
        self.assertGreaterEqual(time.monotonic() - inicio, 1.0)
        self.assertFalse(vivo.matou)                               # ninguém fechou o programa que só demorava
        self.assertEqual(self.exe.read_bytes(), novo.read_bytes())

    def test_programa_novo_fechou_sem_responder_a_troca_e_desfeita(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        inicio = time.monotonic()
        with self.assertRaisesRegex(ErroGerador, r"não abriu neste PC \(ela fechou sozinha antes de abrir\)\. "
                                                 "Continuo na versão atual"):
            atualizar.trocar_e_abrir(self.exe, novo, executar=self.abre_e_morre, espera=30)
        self.assertLess(time.monotonic() - inicio, 10)  # não fica esperando quem já fechou
        self.assertEqual(self.exe.read_bytes(), antes)
        self.assertEqual([p.name for p in self.instalado.iterdir()], ["GeradorLazerSport.exe"])

    def test_programa_novo_travado_e_fechado_e_a_troca_desfeita(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        travado = Processo(vivo=True)
        with self.assertRaisesRegex(ErroGerador, r"ela não respondeu em 1 s\)"):
            atualizar.trocar_e_abrir(self.exe, novo, executar=lambda cmd, **o: travado, espera=0.5)
        self.assertTrue(travado.matou or atualizar.eh_windows())
        self.assertEqual(self.exe.read_bytes(), antes)

    def test_windows_nao_deixou_abrir_o_novo(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()

        def barrado(cmd, **opcoes):
            raise PermissionError(13, "Acesso negado")

        with self.assertRaisesRegex(ErroGerador, "o Windows não deixou abrir: sem permissão"):
            atualizar.trocar_e_abrir(self.exe, novo, executar=barrado, espera=5)
        self.assertEqual(self.exe.read_bytes(), antes)

    def test_nao_deu_para_devolver_o_antigo_diz_onde_ele_ficou(self):
        novo = self.baixado()
        with mock.patch.object(atualizar, "desfazer", return_value=False):
            with self.assertRaisesRegex(ErroGerador, "GeradorLazerSport.exe.antigo"):
                atualizar.trocar_e_abrir(self.exe, novo, executar=self.abre_e_morre, espera=5)

    @unittest.skipIf(os.name == "nt", "o programa de mentira deste teste é um script de shell")
    def test_de_verdade_com_um_programa_que_abre_e_fica_aberto(self):
        """Sem dublê: o 'programa novo' é um script executável que dá o sinal e continua rodando."""
        novo = atualizar.pasta_de(self.pastas) / atualizar.nome_do_arquivo(NOVA)
        novo.parent.mkdir(parents=True, exist_ok=True)
        # o recado é escrito ANTES do sinal: quem espera o sinal já encontra o recado pronto
        novo.write_text('#!/bin/sh\necho "$PYINSTALLER_RESET_ENVIRONMENT $*" > "$(dirname "$0")/abriu.txt"\n'
                        'for a in "$@"; do case "$a" in --sinal-de-vida=*) echo ok > "${a#*=}";; esac; done\n'
                        'sleep 2\n', encoding="utf-8")
        novo.chmod(novo.stat().st_mode | stat.S_IXUSR)
        self.exe.chmod(self.exe.stat().st_mode | stat.S_IXUSR)
        abertos = []

        def executar(cmd, **opcoes):
            abertos.append(subprocess.Popen(cmd, **opcoes))
            return abertos[-1]

        self.addCleanup(lambda: [p.wait(timeout=10) for p in abertos])
        with mock.patch.dict(os.environ, {"_PYI_ARCHIVE_FILE": "velho"}):
            atualizar.trocar_e_abrir(self.exe, novo, sha256_arquivo(novo), ["--porta", "0"], executar=executar,
                                     espera=20)
        self.assertEqual(self.exe.read_bytes(), novo.read_bytes())
        self.assertIsNone(abertos[0].poll())  # continua aberto depois de quem o abriu seguir a vida
        recado = (self.instalado / "abriu.txt").read_text(encoding="utf-8")
        self.assertTrue(recado.startswith(f"1 --porta 0 --atualizado-de={VERSAO} --esperar-pid={os.getpid()} "), recado)


class TestAoAbrir(CasoAtualizar):
    def test_rodando_do_codigo_fonte_nao_troca_nada(self):
        self.baixado()
        self.assertFalse(atualizar.aplicar_ao_abrir(self.pastas, [], executar=self.abre_e_responde))
        self.assertEqual(self.chamadas, [])

    def test_sem_nada_baixado_abre_normal(self):
        self.assertFalse(atualizar.aplicar_ao_abrir(self.pastas, [], exe=self.exe, executar=self.abre_e_responde))
        self.assertEqual(self.chamadas, [])

    def test_versao_baixada_entra_antes_de_a_tela_abrir(self):
        novo = self.baixado()
        self.assertTrue(atualizar.aplicar_ao_abrir(self.pastas, ["--janela=edge"], exe=self.exe,
                                                   executar=self.abre_e_responde, espera=5))
        self.assertEqual(self.exe.read_bytes(), novo.read_bytes())
        self.assertIn("--janela=edge", self.chamadas[0][0])
        self.assertEqual(atualizar.ler_pendente(self.pastas)["tentativas"], 1)

    def test_troca_que_nao_deu_certo_abre_na_versao_atual_e_guarda_o_motivo(self):
        self.baixado()
        antes = self.exe.read_bytes()
        self.assertFalse(atualizar.aplicar_ao_abrir(self.pastas, [], exe=self.exe, executar=self.abre_e_morre,
                                                    espera=5))
        self.assertEqual(self.exe.read_bytes(), antes)
        p = atualizar.ler_pendente(self.pastas)
        self.assertEqual(p["tentativas"], 1)
        self.assertIn("não abriu neste PC", p["erro"])

    def test_para_de_insistir_sozinho(self):
        self.baixado()
        for _ in range(atualizar.MAX_TENTATIVAS + 3):
            atualizar.aplicar_ao_abrir(self.pastas, [], exe=self.exe, executar=self.abre_e_morre, espera=5)
        self.assertEqual(len(self.chamadas), atualizar.MAX_TENTATIVAS)
        self.assertEqual(atualizar.ler_pendente(self.pastas)["tentativas"], atualizar.MAX_TENTATIVAS)

    def test_arquivo_mexido_depois_de_conferido_nao_entra(self):
        novo = self.baixado()
        antes = self.exe.read_bytes()
        novo.write_bytes(exe_falso(NOVA, b"outra coisa no lugar"))
        self.assertFalse(atualizar.aplicar_ao_abrir(self.pastas, [], exe=self.exe, executar=self.abre_e_responde))
        self.assertEqual(self.chamadas, [])
        self.assertEqual(self.exe.read_bytes(), antes)
        self.assertIn("mudou depois de conferido", atualizar.ler_pendente(self.pastas)["erro"])


class TestLimpeza(CasoAtualizar):
    def test_depois_de_atualizar_some_o_que_sobrou(self):
        for resto in (".antigo", ".antigo2", ".novo", ".falhou"):
            (self.instalado / f"GeradorLazerSport.exe{resto}").write_bytes(b"resto")
        (self.instalado / "GeradorLazerSport.exe.config").write_text("não é meu", encoding="utf-8")
        (self.instalado / "Outro.exe.antigo").write_bytes(b"de outro programa")
        self.baixado(VERSAO)  # a versão que acabou de ser instalada
        (atualizar.pasta_de(self.pastas) / "GeradorLazerSport-0.9.0.exe.parte").write_bytes(b"pela metade")
        (atualizar.pasta_de(self.pastas) / "abriu-1-2.sinal").write_text("ok", encoding="utf-8")
        self.assertEqual(atualizar.limpar(self.pastas, self.exe), [])
        self.assertEqual(sorted(p.name for p in self.instalado.iterdir()),
                         ["GeradorLazerSport.exe", "GeradorLazerSport.exe.config", "Outro.exe.antigo"])
        self.assertEqual(list(atualizar.pasta_de(self.pastas).iterdir()), [])

    def test_a_versao_que_espera_a_troca_fica(self):
        novo = self.baixado()
        velho = atualizar.pasta_de(self.pastas) / atualizar.nome_do_arquivo("98.0.0")
        velho.write_bytes(exe_falso("98.0.0"))
        atualizar.limpar(self.pastas, self.exe)
        self.assertEqual(sorted(p.name for p in atualizar.pasta_de(self.pastas).iterdir()),
                         sorted([novo.name, atualizar.ARQUIVO_PENDENTE]))

    def test_sem_pasta_e_sem_exe_nao_quebra(self):
        self.assertEqual(atualizar.limpar(Pastas(self.tmp / "vazia")), [])

    def test_o_que_nao_deu_para_apagar_agora_e_tentado_de_novo(self):
        antigo = self.instalado / "GeradorLazerSport.exe.antigo"
        antigo.write_bytes(b"ainda em uso")
        preso = {"sim": True}
        de_verdade = atualizar._apagar

        def apagar(arquivo):
            return False if preso["sim"] and Path(arquivo) == antigo else de_verdade(arquivo)

        with mock.patch.object(atualizar, "_apagar", side_effect=apagar):
            restos = atualizar.limpar(self.pastas, self.exe)
            self.assertEqual(restos, [antigo])
            atualizar.insistir_na_limpeza(restos, limite=10, intervalo=0.05)
            time.sleep(0.2)
            self.assertTrue(antigo.exists())
            preso["sim"] = False  # o programa antigo terminou de fechar
            fim = time.monotonic() + 5
            while antigo.exists() and time.monotonic() < fim:
                time.sleep(0.05)
        self.assertFalse(antigo.exists())

    def test_a_limpeza_para_quando_outra_troca_comeca(self):
        antigo = self.instalado / "GeradorLazerSport.exe.antigo"
        antigo.write_bytes(b"ainda em uso")
        with mock.patch.object(atualizar, "_apagar", return_value=False):
            atualizar.insistir_na_limpeza([antigo], limite=30, intervalo=0.05)
            time.sleep(0.15)
        novo = self.baixado()
        guardado = atualizar.trocar(self.exe, novo)  # usa o mesmo nome .antigo
        time.sleep(0.3)
        self.assertTrue(guardado.exists())  # a limpeza antiga não apagou o que esta troca guardou


if __name__ == "__main__":
    unittest.main()
