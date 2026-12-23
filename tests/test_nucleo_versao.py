"""O núcleo cuidando da versão do PRÓPRIO Gerador: avisar, baixar, conferir, trocar e não insistir à toa.

Site de mentira, download de mentira e troca de mentira: nada vai à rede e
nenhum programa é trocado de verdade (isso é do test_atualizar.py).
"""
import json
import queue
import threading
import time
from unittest import mock

from test_atualizar import MINIMO, NOVA, exe_falso
from test_nucleo import CasoNucleo

from lsgerador import VERSAO, atualizar
from lsgerador import nucleo as modulo_nucleo
from lsgerador.nucleo import Nucleo
from lsgerador.site import ErroSite
from lsgerador.util import ErroGerador, sha256_arquivo

LINK = "https://arquivos.exemplo.invalid/GeradorLazerSport.exe?assinatura=abc"


class CasoVersao(CasoNucleo):
    def setUp(self):
        super().setUp()
        minimo = mock.patch.object(atualizar, "TAMANHO_MINIMO", MINIMO)
        minimo.start()
        self.addCleanup(minimo.stop)
        self.exe = self.tmp / "GeradorLazerSport.exe"
        self.exe.write_bytes(exe_falso(VERSAO, b"programa em uso"))
        self.baixados, self.trocas, self.fechou = [], [], []
        self.liberar = threading.Event()
        self.liberar.set()
        self.erro_download = None
        self.erro_troca = None
        self.publicar(NOVA)

    # ---- o que o site diz
    def publicar(self, anunciada, conteudo=None, **mudar):
        """O site passa a anunciar a versão `anunciada` (e a entregar o arquivo dela)."""
        self.conteudo = conteudo if conteudo is not None else exe_falso(anunciada, b"programa novo")
        arquivo = self.tmp / "publicado.exe"
        arquivo.write_bytes(self.conteudo)
        self.mundo["eu"]["versao_app"] = anunciada
        self.mundo["app"] = {"versao": anunciada, "arquivo": "GeradorLazerSport.exe", "tamanho": len(self.conteudo),
                             "sha256": sha256_arquivo(arquivo), "url": LINK, "publicado_em": "2026-12-15T10:00:00Z",
                             **mudar}

    # ---- os dublês
    def _baixar(self, url, destino, progresso=None, cancelar=None, limite=0, **_):
        self.baixados.append(url)
        if not self.liberar.wait(20):
            raise ErroGerador("o teste não liberou o download")
        if self.erro_download:
            raise self.erro_download
        destino.parent.mkdir(parents=True, exist_ok=True)
        if progresso:
            progresso(len(self.conteudo) // 2, len(self.conteudo))
        destino.write_bytes(self.conteudo)
        if progresso:
            progresso(len(self.conteudo), len(self.conteudo))
        return destino

    def _trocar(self, alvo, novo, sha256="", argv=None, **_):
        self.trocas.append((alvo, novo, sha256))
        if self.erro_troca:
            raise self.erro_troca

    def nucleo_exe(self, exe=True, **kw):
        """Um núcleo que acredita ser o .exe do Windows (o único que se troca sozinho)."""
        n = self.nucleo(**kw)
        n._exe = self.exe if exe else None
        n._baixar_app = self._baixar
        n._trocar_e_abrir = self._trocar
        n.ao_reiniciar = lambda: self.fechou.append(True)
        return n

    def entrar(self, n):
        n.iniciar()
        self.assertEqual(n.entrar("chefe", "certa"), {"ok": True})
        return n

    def fase(self, n, esperada, segundos=10.0):
        self.esperar(lambda: n.atualizacao["fase"] == esperada, segundos,
                     f"a fase “{esperada}” (está em “{n.atualizacao['fase']}”: {n.atualizacao['erro']})")
        self.esperar(lambda: n._atualizacao_thread is None or not n._atualizacao_thread.is_alive()
                     or esperada == "baixando", segundos, "o download terminar")

    def pendente(self):
        return atualizar.ler_pendente(self.pastas)

    def deixar_baixado(self, versao=NOVA, tentativas=0, erro=""):
        pasta = atualizar.pasta_de(self.pastas)
        pasta.mkdir(parents=True, exist_ok=True)
        arquivo = pasta / atualizar.nome_do_arquivo(versao)
        arquivo.write_bytes(exe_falso(versao, b"programa novo"))
        atualizar.gravar_pendente(self.pastas, versao, sha256_arquivo(arquivo), tentativas, erro)
        return arquivo


class TestSaberDaVersao(CasoVersao):
    def test_a_tela_sempre_sabe_a_versao_deste_programa(self):
        n = self.nucleo_exe()
        n.iniciar()
        self.assertEqual(n.estado()["app"]["versao"], VERSAO)          # já na tela de entrar
        self.assertEqual(n.estado()["atualizacao"]["fase"], "")

    def test_em_dia(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        a = n.estado()["atualizacao"]
        self.assertEqual((a["fase"], a["versao"], a["sabe"], a["automatica"], a["obrigatoria"]),
                         ("", VERSAO, True, True, False))
        self.assertRegex(a["conferido"], r"^\d\d:\d\d$")
        self.assertEqual((self.baixados, self.trocas), ([], []))

    def test_site_que_ainda_nao_informa_a_versao(self):
        del self.mundo["eu"]["versao_app"]
        n = self.entrar(self.nucleo_exe())
        a = n.estado()["atualizacao"]
        self.assertEqual((a["fase"], a["versao"], a["sabe"]), ("", "", False))  # não afirma "em dia" sem saber
        self.assertEqual(self.baixados, [])

    def test_versao_publicada_mais_antiga_ou_torta_nao_e_novidade(self):
        for texto in ("0.0.1", "", "em breve", "v9.9.9", None):
            self.mundo["eu"]["versao_app"] = texto
            n = self.entrar(self.nucleo_exe())
            self.assertEqual(n.atualizacao["fase"], "", texto)
        self.assertEqual(self.baixados, [])

    def test_rodando_do_codigo_fonte_so_avisa(self):
        self.mundo["eu"]["link_app"] = "https://interno.exemplo.invalid/gerador/baixar/"
        n = self.entrar(self.nucleo_exe(exe=False))
        a = n.estado()["atualizacao"]
        self.assertEqual((a["fase"], a["versao"], a["automatica"]), ("manual", NOVA, False))
        self.assertEqual(self.baixados, [])
        with mock.patch.object(modulo_nucleo.webbrowser, "open") as abrir:
            self.assertEqual(n.aplicar_atualizacao(), {"ok": True})  # o botão vira "baixar a nova"
        abrir.assert_called_once_with("https://interno.exemplo.invalid/gerador/baixar/")

    def test_o_exe_nunca_manda_baixar_outro_pelo_navegador(self):
        """Pelo navegador a versão nova viraria outro arquivo na pasta Downloads: o .exe troca a si mesmo."""
        self.mundo["eu"]["link_app"] = "https://interno.exemplo.invalid/gerador/baixar/"
        n = self.entrar(self.nucleo_exe())
        with mock.patch.object(modulo_nucleo.webbrowser, "open") as abrir, \
                mock.patch.object(n, "aplicar_atualizacao", return_value={"ok": True}) as trocar:
            self.assertEqual(n.baixar_versao_nova(), {"ok": True})
        abrir.assert_not_called()
        trocar.assert_called_once_with()

    def test_versao_que_o_site_nao_aceita_mais(self):
        self.publicar(VERSAO)
        self.mundo["eu"]["versao_minima_app"] = "98.0.0"
        n = self.entrar(self.nucleo_exe())
        e = n.estado()
        self.assertTrue(e["atualizacao"]["obrigatoria"])
        self.assertEqual([a for a in e["avisos"] if a["tipo"] == "versao"], [])  # quem mostra é o bloco da versão

    def test_acabou_de_se_atualizar(self):
        n = Nucleo(self.pastas, self.conf, auto_sincronizar=False, vigiar_conexao=False, atualizado_de="2.0.1")
        self.addCleanup(n.encerrar)
        self.assertEqual(n.estado()["app"]["atualizado_de"], "2.0.1")
        self.assertIn(f"da versão 2.0.1 para a {VERSAO}", "\n".join(n.linhas_do_log()))
        torto = Nucleo(self.pastas, self.conf, auto_sincronizar=False, vigiar_conexao=False,
                       atualizado_de="<b>2.0.1</b>")
        self.addCleanup(torto.encerrar)
        self.assertEqual(torto.estado()["app"]["atualizado_de"], "")

    def test_o_retrato_continua_virando_json(self):
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "reabrindo")
        texto = json.dumps(n.estado())
        self.assertNotIn("arquivos.exemplo", texto)  # o link do download não vai para a tela
        self.assertNotIn("site-de-teste", texto)


class TestAtualizarSozinho(CasoVersao):
    def test_ao_entrar_baixa_confere_troca_e_fecha(self):
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "reabrindo")
        self.assertEqual(self.baixados, [LINK])
        arquivo = atualizar.pasta_de(self.pastas) / atualizar.nome_do_arquivo(NOVA)
        self.assertEqual(self.trocas, [(self.exe, arquivo, sha256_arquivo(arquivo))])
        self.assertEqual(arquivo.read_bytes(), self.conteudo)
        self.assertEqual(self.fechou, [True])
        self.assertEqual(self.pendente()["tentativas"], 1)
        log = "\n".join(n.linhas_do_log())
        self.assertIn(f"Saiu a versão {NOVA} do Gerador (esta é a {VERSAO})", log)
        self.assertIn("baixada e conferida", log)
        self.assertNotIn("arquivos.exemplo", log)

    def test_login_salvo_ao_abrir_tambem_troca(self):
        self.conf["token"] = "tok-chefe"
        n = self.nucleo_exe()
        n.iniciar()
        self.fase(n, "reabrindo")
        self.assertEqual(len(self.trocas), 1)

    def test_download_ja_feito_e_conferido_nao_baixa_de_novo(self):
        arquivo = self.deixar_baixado()
        self.mundo["app"] = ErroSite("não era para perguntar", 500)
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "reabrindo")
        self.assertEqual(self.baixados, [])
        self.assertEqual(self.mundo.get("perguntas_app", 0), 0)
        self.assertEqual(self.trocas, [(self.exe, arquivo, sha256_arquivo(arquivo))])

    def test_download_guardado_mas_mexido_e_baixado_de_novo(self):
        self.deixar_baixado().write_bytes(exe_falso(NOVA, b"alguem mexeu"))
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "reabrindo")
        self.assertEqual(self.baixados, [LINK])
        self.assertEqual(self.trocas[0][1].read_bytes(), self.conteudo)

    def test_com_o_programa_ja_aberto_so_oferece(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.publicar(NOVA)                       # a versão sai com a pessoa trabalhando
        r = n.conferir_versao()
        self.assertEqual((r["ok"], r["versao"], r["sabe"]), (True, NOVA, True))
        self.fase(n, "pronta")
        self.assertEqual((self.trocas, self.fechou), ([], []))
        self.assertEqual(self.pendente()["tentativas"], 0)
        self.assertEqual(n.aplicar_atualizacao(), {"ok": True})   # o botão "Reiniciar e atualizar"
        self.fase(n, "reabrindo")
        self.assertEqual((len(self.trocas), self.fechou), (1, [True]))

    def test_internet_voltou_no_meio_do_trabalho_nao_troca_sozinho(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.publicar(NOVA)
        self.assertTrue(n.reconectar()["ok"])
        self.fase(n, "pronta")
        self.assertEqual(self.trocas, [])

    def test_atualizar_depois(self):
        self.liberar.clear()
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "baixando")
        self.assertTrue(n.estado()["atualizacao"]["ao_entrar"])
        self.assertEqual(n.adiar_atualizacao(), {"ok": True})
        self.liberar.set()
        self.fase(n, "pronta")
        self.assertEqual(self.trocas, [])          # fica para o botão ou para a próxima vez que abrir
        self.assertIsNotNone(self.pendente())

    def test_botao_no_meio_do_download_troca_quando_terminar(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.publicar(NOVA)
        self.liberar.clear()
        n.conferir_versao()
        self.fase(n, "baixando")
        self.assertEqual(n.aplicar_atualizacao(), {"ok": True, "baixando": True})
        self.liberar.set()
        self.fase(n, "reabrindo")
        self.assertEqual(len(self.trocas), 1)

    def test_nao_troca_com_tarefa_em_andamento(self):
        self.liberar.clear()
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "baixando")
        n.tarefa = {"id": 1, "tipo": "gerar", "titulo": "Montando", "etapa": "", "feito": 0, "total": 0,
                    "inicio": time.time(), "passo": None, "passos": []}
        self.liberar.set()
        self.fase(n, "pronta")
        self.assertEqual(self.trocas, [])
        r = n.aplicar_atualizacao()
        self.assertFalse(r["ok"])
        self.assertIn("Espere terminar", r["erro"])
        n.tarefa = None
        self.assertEqual(n.aplicar_atualizacao(), {"ok": True})
        self.fase(n, "reabrindo")

    def test_nao_comeca_tarefa_no_meio_da_troca(self):
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "reabrindo")
        r = n._iniciar_tarefa("preparar", "Baixando as ferramentas", lambda: None)
        self.assertFalse(r["ok"])
        self.assertIn("se atualizando", r["erro"])
        self.assertIsNone(n.tarefa)

    def test_progresso_do_download_chega_a_tela(self):
        self.liberar.clear()
        n = self.nucleo_exe()
        fila = n.assinar()
        self.entrar(n)
        self.fase(n, "baixando")
        # a fase muda um instante antes de chegar o primeiro pedaço: espera o tamanho que o site anunciou
        self.esperar(lambda: n.estado()["atualizacao"]["total"] == len(self.conteudo), 10.0,
                     "o tamanho do download chegar à tela")
        self.liberar.set()
        self.fase(n, "reabrindo")
        avisos = []
        while True:
            try:
                tipo, dados = fila.get_nowait()
            except queue.Empty:
                break
            if tipo == "atualizacao":
                avisos.append(dados)
        self.assertEqual(avisos, [{"feito": len(self.conteudo) // 2, "total": len(self.conteudo)},
                                  {"feito": len(self.conteudo), "total": len(self.conteudo)}])

    def test_versao_ainda_mais_nova_substitui_a_que_estava_baixada(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.publicar(NOVA)
        n.conferir_versao()
        self.fase(n, "pronta")
        self.publicar("99.2.0")
        n.conferir_versao()
        self.esperar(lambda: (self.pendente() or {}).get("versao") == "99.2.0", o_que="a 99.2.0 ficar pronta")
        self.fase(n, "pronta")
        self.assertEqual(n.atualizacao["versao"], "99.2.0")
        self.assertEqual(len(self.baixados), 2)

    def test_o_botao_conferir_agora_nao_aceita_resposta_de_memoria(self):
        """Quem clica quer saber AGORA: o pedido vai ao site marcado, e o site pergunta de novo ao GitHub.

        O defeito de 17/12: a 2.1.2 saiu, o dono clicou três minutos depois
        e a tela disse "você está na versão mais nova" -- o site respondeu a
        versão que lembrava (2.1.1) e o botão aceitou.
        """
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.mundo["eu_na_hora"] = []
        self.publicar(NOVA)
        r = n.conferir_versao(na_hora=True)                       # o botão "Conferir agora"
        self.assertEqual((r["ok"], r["versao"]), (True, NOVA))
        self.assertEqual(self.mundo["eu_na_hora"], [True])
        self.fase(n, "pronta")

    def test_o_vigia_e_o_login_aceitam_o_que_o_site_lembra(self):
        """Só a pessoa pede "na hora": o vigia confere sozinho a cada meia hora e não gasta consulta do site."""
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.assertNotIn(True, self.mundo["eu_na_hora"], "entrar e abrir não pedem na hora")
        self.mundo["eu_na_hora"] = []
        n._ultima_versao = time.monotonic() - modulo_nucleo.INTERVALO_VERSAO - 1
        n._rodada_do_vigia()
        self.assertEqual(self.mundo["eu_na_hora"], [False])

    def test_tentar_de_novo_tambem_pede_na_hora(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.publicar(NOVA)
        self.erro_download = ErroGerador("a internet caiu no meio")
        n.conferir_versao()
        self.fase(n, "erro")
        self.erro_download = None
        self.mundo["eu_na_hora"] = []
        self.assertTrue(n.aplicar_atualizacao()["ok"])            # o botão "Tentar de novo"
        self.assertEqual(self.mundo["eu_na_hora"], [True])
        self.fase(n, "reabrindo")

    def test_o_vigia_pergunta_da_versao_de_tempos_em_tempos(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        perguntas = []
        with mock.patch.object(n, "conferir_versao", side_effect=lambda: perguntas.append(1)):
            n._rodada_do_vigia()
            self.assertEqual(perguntas, [])                      # acabou de perguntar (ao entrar)
            n._ultima_versao = time.monotonic() - modulo_nucleo.INTERVALO_VERSAO - 1
            n._rodada_do_vigia()
            self.assertEqual(perguntas, [1])
            n.atualizacao.update(fase="erro", etapa="baixar")    # download falhou: tenta de novo mais cedo
            n._ultima_versao = time.monotonic() - modulo_nucleo.INTERVALO_VERSAO_COM_ERRO - 1
            n._rodada_do_vigia()
            self.assertEqual(perguntas, [1, 1])
            n.tarefa = {"tipo": "gerar"}                         # no meio de uma montagem, não
            n._ultima_versao = 0.0
            n._rodada_do_vigia()
            self.assertEqual(perguntas, [1, 1])
        n.tarefa = None


class TestQuandoDaErrado(CasoVersao):
    def test_download_que_falha(self):
        self.erro_download = ErroGerador(f"Não consegui baixar {LINK.split('?')[0]}: conexão caiu")
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "erro")
        a = n.estado()["atualizacao"]
        self.assertEqual((a["etapa"], a["versao"]), ("baixar", NOVA))
        self.assertIn("Não consegui baixar a versão nova agora", a["erro"])
        self.assertNotIn("exemplo.invalid", a["erro"])           # endereço não vai para a tela
        self.assertIsNone(self.pendente())
        self.assertEqual(self.trocas, [])
        # da próxima vez que perguntar, tenta de novo sozinho
        self.erro_download = None
        n.conferir_versao()
        self.fase(n, "pronta")

    def test_arquivo_que_nao_confere_nao_fica_guardado(self):
        self.publicar(NOVA, sha256="ab" * 32)
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "erro")
        self.assertIn("SHA-256", n.atualizacao["erro"])
        self.assertIsNone(self.pendente())
        self.assertFalse((atualizar.pasta_de(self.pastas) / atualizar.nome_do_arquivo(NOVA)).exists())
        self.assertEqual(self.trocas, [])

    def test_release_com_titulo_novo_e_arquivo_velho(self):
        self.publicar(NOVA, conteudo=exe_falso(VERSAO, b"ainda o antigo"))
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "erro")
        self.assertIn(f"o arquivo publicado é a {VERSAO}", n.atualizacao["erro"])
        self.assertEqual(self.trocas, [])

    def test_site_anuncia_mas_ainda_nao_entrega(self):
        for mudar in ({"versao": VERSAO}, {"versao": ""}, {"url": "http://sem-cadeado.invalid/x.exe"}, {"url": ""}):
            self.publicar(NOVA, **mudar)
            n = self.entrar(self.nucleo_exe())
            self.fase(n, "erro")
            self.assertIn("ainda não entregou o arquivo", n.atualizacao["erro"], mudar)
        self.assertEqual(self.baixados, [])

    def test_arquivo_grande_demais_nem_baixa(self):
        self.publicar(NOVA, tamanho=atualizar.TAMANHO_MAXIMO + 1)
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "erro")
        self.assertIn("grande demais", n.atualizacao["erro"])
        self.assertEqual(self.baixados, [])

    def test_site_nao_conseguiu_o_link(self):
        self.mundo["app"] = ErroSite("O GitHub limitou as consultas do servidor por agora.", 502)
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "erro")
        self.assertEqual((n.atualizacao["etapa"], n.atualizacao["erro"]),
                         ("baixar", "O GitHub limitou as consultas do servidor por agora."))

    def test_troca_que_falha_fica_na_versao_atual_e_nao_insiste(self):
        self.erro_troca = ErroGerador("A versão nova não abriu neste PC (ela não respondeu). Continuo na versão atual.")
        n = self.nucleo_exe()
        fila = n.assinar()
        self.entrar(n)
        self.fase(n, "erro")
        a = n.estado()["atualizacao"]
        self.assertEqual((a["etapa"], a["erro"]), ("trocar", str(self.erro_troca)))
        self.assertEqual((len(self.trocas), self.fechou), (1, []))
        p = self.pendente()
        self.assertEqual((p["tentativas"], p["erro"]), (1, str(self.erro_troca)))
        falhas = []
        while True:
            try:
                tipo, dados = fila.get_nowait()
            except queue.Empty:
                break
            if tipo == "atualizacao" and dados.get("falhou"):
                falhas.append(dados["erro"])
        self.assertEqual(falhas, [str(self.erro_troca)])
        # perguntar de novo (o vigia) não tenta a troca outra vez sozinho...
        n.conferir_versao()
        time.sleep(0.2)
        self.assertEqual((len(self.trocas), n.atualizacao["fase"], n.atualizacao["etapa"]), (1, "erro", "trocar"))
        # ...mas o botão "Tentar de novo" tenta
        self.erro_troca = None
        self.assertEqual(n.aplicar_atualizacao(), {"ok": True})
        self.fase(n, "reabrindo")
        self.assertEqual((len(self.trocas), self.fechou), (2, [True]))

    def test_depois_de_duas_tentativas_nao_troca_mais_sozinho(self):
        self.deixar_baixado(tentativas=atualizar.MAX_TENTATIVAS, erro="O Windows não deixou trocar o programa.")
        n = self.entrar(self.nucleo_exe())
        self.fase(n, "erro")
        a = n.atualizacao
        self.assertEqual((a["etapa"], a["erro"], a["versao"]),
                         ("trocar", "O Windows não deixou trocar o programa.", NOVA))
        self.assertEqual(self.trocas, [])
        self.assertEqual(n.aplicar_atualizacao(), {"ok": True})   # à mão, pode
        self.fase(n, "reabrindo")

    def test_botao_sem_o_arquivo_baixa_de_novo_e_troca(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.publicar(NOVA)
        n.conferir_versao()
        self.fase(n, "pronta")
        for arquivo in atualizar.pasta_de(self.pastas).iterdir():
            arquivo.unlink()                                      # alguém limpou a pasta de downloads
        self.assertTrue(n.aplicar_atualizacao()["ok"])
        self.fase(n, "reabrindo")
        self.assertEqual((len(self.baixados), len(self.trocas)), (2, 1))

    def test_conferir_sem_internet_ou_sem_login(self):
        self.publicar(VERSAO)
        n = self.nucleo_exe()
        n.iniciar()
        self.assertEqual(n.conferir_versao(), {"ok": False, "erro": "Entre na sua conta."})
        n.entrar("chefe", "certa")
        self.mundo["online"] = False
        r = n.conferir_versao()
        self.assertEqual((r["ok"], r["offline"]), (False, True))
        self.assertFalse(n.online)
        r = n.conferir_versao()                                    # já sabe que está sem rede: nem pergunta
        self.assertIn("Sem internet", r["erro"])

    def test_login_vencido_ao_conferir(self):
        self.publicar(VERSAO)
        n = self.entrar(self.nucleo_exe())
        self.mundo["tokens_mortos"].add("tok-chefe")
        r = n.conferir_versao()
        self.assertFalse(r["ok"])
        self.assertEqual(n.fase, "login")

    def test_falha_ao_fechar_a_janela_nao_derruba(self):
        n = self.nucleo_exe()
        n.ao_reiniciar = mock.Mock(side_effect=RuntimeError("janela sumiu"))
        self.entrar(n)
        self.fase(n, "reabrindo")
        self.assertIn("a versão nova já abriu", "\n".join(n.linhas_do_log()))
