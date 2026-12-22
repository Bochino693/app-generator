"""O núcleo (o programa sem a tela): login, abrir sem internet, gerar, máquinas, sincronizar.

Tudo com um site de mentira e um Godot de mentira -- nada vai à rede.
"""
import json
import os
import queue
import shutil
import sys
import threading
import time
import unittest
from unittest import mock

from ajuda import (CHAVE, GODOT_FALSO, SHA, CasoComPasta, SiteFalso, arquivos_de_jogo, fixture,
                   instalar_template_falso, zip_github)

from lsgerador.chaves import digital_da_chave
from lsgerador.fonte import MARCA_OK, preparar_fonte
from lsgerador.nucleo import LOGIN_SEM_INTERNET, SO_SUPER, Nucleo, resumo_da_conferencia
from lsgerador.site import ErroSite, SemInternet
from lsgerador.util import Cancelado

BASE = "https://site-de-teste.invalid"
EU = {"usuario": "chefe", "nome": "Chefe de Teste", "superusuario": True, "chave_configurada": True,
      "digital_chave": "", "github_configurado": True, "versao_minima_app": "1.0.0", "link_app": "",
      "motores": ["3.6", "4.6.1"]}
JOGOS = [{"slug": "grid-blast", "titulo": "GRID BLAST", "cor": "#22d3ee", "variantes": [
    {"id": "grid-blast", "nome": "GRID BLAST (TV Box)", "repo": "Bochino693/grid-blast", "ref": "main", "pasta": "",
     "motor": "3.6", "preset": "Android (TV Box)", "plataforma": "android", "aparelho": "TV Box Android"},
]}, {"slug": "sem-nada", "titulo": "Sem montagem", "variantes": [], "sem_montagem": "Ainda não cadastrado."}]


class SiteDeTeste(SiteFalso):
    """O site de mentira completo: além das licenças, faz login e lista as máquinas."""

    def __init__(self, mundo, base="", token=""):
        super().__init__(mundo["zip"], jogo="grid-blast")
        self.mundo = mundo
        self.base = base
        self.token = token
        mundo["sites"].append(self)

    def _rede(self):
        if not self.mundo["online"]:
            raise SemInternet("Sem internet.")

    def _logado(self):
        self._rede()
        if not self.token or self.token in self.mundo["tokens_mortos"]:
            raise ErroSite("Login expirado.", 401)

    def entrar(self, login, senha):
        self._rede()
        if senha != "certa":
            raise ErroSite("Usuário ou senha incorretos.", 400)
        self.token = "tok-" + login

    def sair(self):
        self.token = ""

    def alcancavel(self, timeout=5.0):
        return self.mundo["online"]

    def eu(self, na_hora=False):
        self._logado()
        self.mundo.setdefault("eu_na_hora", []).append(bool(na_hora))   # True = pediu ao site para conferir agora
        return dict(self.mundo["eu"])

    def jogos(self):
        self._logado()
        return json.loads(json.dumps(self.mundo["jogos"]))

    def listar_licencas(self, jogo="", q="", limite=300):
        self._logado()
        todas = [self._lic("grid-blast")]
        achadas = [l for l in todas if not q or q.upper() in l["serial"]]
        return {"licencas": achadas, "total": len(achadas), "mostrando": len(achadas)}

    def criar_licenca(self, jogo, estabelecimento, apelido=""):
        self._logado()
        return super().criar_licenca(jogo, estabelecimento, apelido)

    def fonte(self, variante_id):
        self._logado()
        erro = self.mundo.get("erro_fonte", {}).get(variante_id)
        if erro:
            raise ErroSite(erro, 502)
        return {**super().fonte(variante_id), "sha": self.mundo.get("sha", SHA)}

    def app(self):
        """A versão publicada do próprio Gerador. mundo["app"]: dict = a resposta; exceção = o que o site devolve."""
        self._logado()
        self.mundo["perguntas_app"] = self.mundo.get("perguntas_app", 0) + 1
        resposta = self.mundo.get("app")
        if resposta is None:
            raise ErroSite("Não encontrado.", 404)
        if isinstance(resposta, Exception):
            raise resposta
        return dict(resposta)

    def commits(self):
        """A conferência de uma vez só. mundo["commits"]: None = site antigo (não tem a rota);
        "auto" = todo mundo no commit atual; dict = a resposta pronta; exceção = o que o site devolve."""
        self._logado()
        self.mundo["perguntas_commits"] = self.mundo.get("perguntas_commits", 0) + 1
        resposta = self.mundo.get("commits")
        if resposta is None:
            raise ErroSite("Não encontrado.", 404)
        if isinstance(resposta, Exception):
            raise resposta
        if resposta == "auto":
            ids = [v["id"] for j in self.mundo["jogos"] for v in j.get("variantes", [])]
            return {"commits": {i: self.mundo.get("sha", SHA) for i in ids}, "erros": {}}
        return resposta


class CasoNucleo(CasoComPasta):
    def setUp(self):
        super().setUp()
        arquivos = arquivos_de_jogo(motor="3.6")
        arquivos["export_presets.cfg"] = fixture("presets_grid_blast_36.cfg")
        self.mundo = {"zip": zip_github(self.tmp / "fonte.zip", arquivos), "online": True, "eu": dict(EU),
                      "jogos": JOGOS, "tokens_mortos": set(), "sites": []}
        ambiente = mock.patch.dict(os.environ, {"LSGERADOR_SITE": BASE, "GODOT_FALSO_MODO": "ok",
                                                "GODOT_FALSO_ESPIAO": str(self.tmp / "espiao.jsonl")})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        self.compilados = []

    def nucleo(self, **kw):
        kw.setdefault("auto_sincronizar", False)
        kw.setdefault("vigiar_conexao", False)
        kw.setdefault("godot_cmd", [sys.executable, str(GODOT_FALSO)])
        kw.setdefault("compilar_fn", self._compilar_falso)
        n = Nucleo(self.pastas, self.conf, fabrica_site=lambda base="", token="": SiteDeTeste(self.mundo, base, token),
                   **kw)
        self.addCleanup(n.encerrar)
        return n

    def _compilar_falso(self, fer, motor, plataforma, chave):
        self.compilados.append((motor, plataforma))
        return instalar_template_falso(fer, motor, plataforma, digital_da_chave(chave), chave)

    def esperar(self, condicao, segundos=10.0, o_que="a condição"):
        fim = time.monotonic() + segundos
        while time.monotonic() < fim:
            if condicao():
                return
            time.sleep(0.02)
        self.fail(f"esperei {segundos}s e {o_que} não aconteceu")

    def esperar_fim(self, fila, segundos=30.0):
        """Lê os eventos até a tarefa acabar. Devolve (fim, eventos)."""
        eventos = []
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            try:
                tipo, dados = fila.get(timeout=0.2)
            except queue.Empty:
                continue
            eventos.append((tipo, dados))
            if tipo == "fim":
                return dados, eventos
        self.fail("a tarefa não terminou")

    def logado(self, **kw):
        n = self.nucleo(**kw)
        n.iniciar()
        self.assertEqual(n.entrar("chefe", "certa"), {"ok": True})
        return n


class TestLogin(CasoNucleo):
    def test_sem_login_salvo_abre_na_tela_de_entrar(self):
        n = self.nucleo()
        self.assertEqual(n.fase, "abrindo")
        n.iniciar()
        self.assertEqual(n.fase, "login")
        self.assertEqual(n.estado()["jogos"], [])

    def test_login_certo_entra_e_guarda_o_token(self):
        n = self.logado()
        self.assertEqual(n.fase, "app")
        self.assertTrue(n.online)
        self.assertEqual(self.conf["token"], "tok-chefe")
        self.assertEqual(self.conf["usuario"], "chefe")
        e = n.estado()
        self.assertEqual(e["nome"], "Chefe de Teste")
        self.assertEqual([j["slug"] for j in e["jogos"]], ["grid-blast", "sem-nada"])
        self.assertEqual(e["jogos"][0]["variantes"][0]["pool"], 0)

    def test_o_retrato_vira_json_e_nao_mostra_o_endereco_do_site_nem_o_token(self):
        n = self.logado()
        texto = json.dumps(n.estado())
        self.assertNotIn("site-de-teste", texto)
        self.assertNotIn("tok-chefe", texto)
        self.assertNotIn("http", texto)

    def test_senha_errada(self):
        n = self.nucleo()
        n.iniciar()
        r = n.entrar("chefe", "errada")
        self.assertFalse(r["ok"])
        self.assertIn("incorretos", r["erro"])
        self.assertEqual(n.fase, "login")
        self.assertEqual(self.conf["token"], "")

    def test_campos_vazios(self):
        n = self.nucleo()
        n.iniciar()
        self.assertFalse(n.entrar("", "certa")["ok"])
        self.assertFalse(n.entrar("chefe", "")["ok"])

    def test_quem_nao_e_superusuario_nao_entra(self):
        self.mundo["eu"]["superusuario"] = False
        n = self.nucleo()
        n.iniciar()
        r = n.entrar("chefe", "certa")
        self.assertEqual(r, {"ok": False, "erro": SO_SUPER})
        self.assertEqual(n.fase, "login")
        self.assertEqual(self.conf["token"], "")
        self.assertEqual(self.mundo["sites"][-1].token, "")  # saiu do site também

    def test_login_precisa_de_internet(self):
        self.mundo["online"] = False
        n = self.nucleo()
        n.iniciar()
        r = n.entrar("chefe", "certa")
        self.assertEqual(r, {"ok": False, "offline": True, "erro": LOGIN_SEM_INTERNET})
        self.assertIs(n.online, False)
        self.assertEqual(n.fase, "login")

    def test_sair_esquece_o_login(self):
        n = self.logado()
        self.assertEqual(n.sair(), {"ok": True})
        self.assertEqual(n.fase, "login")
        self.assertEqual(self.conf["token"], "")
        self.assertEqual(n.estado()["jogos"], [])


class TestReabrir(CasoNucleo):
    def _com_login_salvo(self):
        n = self.logado()
        n.encerrar()

    def test_com_login_salvo_entra_direto(self):
        self._com_login_salvo()
        n = self.nucleo()
        n.iniciar()
        self.esperar(lambda: n.fase == "app", o_que="entrar direto")
        self.assertTrue(n.online)
        self.assertFalse(n.modo_offline)

    def test_sem_internet_abre_com_os_dados_salvos_e_nao_apaga_o_login(self):
        self._com_login_salvo()
        self.mundo["online"] = False
        n = self.nucleo()
        n.iniciar()
        self.esperar(lambda: n.fase == "app", o_que="abrir offline")
        self.assertTrue(n.modo_offline)
        self.assertIs(n.online, False)
        self.assertEqual(self.conf["token"], "tok-chefe")          # o login continua guardado
        e = n.estado()
        self.assertTrue(e["offline"])
        self.assertEqual(e["jogos"][0]["slug"], "grid-blast")        # os jogos vêm do que ficou salvo
        r = n.gerar({"jogo": "grid-blast", "variante": "grid-blast", "nova": True, "estabelecimento": "Bar"})
        self.assertFalse(r["ok"])
        self.assertTrue(r["offline"])
        self.assertIsNone(n.tarefa)

    def test_a_internet_volta_e_reconectar_destrava(self):
        self._com_login_salvo()
        self.mundo["online"] = False
        n = self.nucleo()
        n.iniciar()
        self.esperar(lambda: n.fase == "app")
        self.mundo["online"] = True
        self.assertTrue(n.reconectar()["ok"])
        self.assertTrue(n.online)
        self.assertFalse(n.modo_offline)

    def test_login_recusado_pelo_site_volta_para_entrar(self):
        self._com_login_salvo()
        self.mundo["tokens_mortos"].add("tok-chefe")
        n = self.nucleo()
        n.iniciar()
        self.esperar(lambda: n.fase == "login", o_que="voltar ao login")
        self.assertEqual(self.conf["token"], "")

    def test_deixou_de_ser_superusuario_volta_para_entrar(self):
        self._com_login_salvo()
        self.mundo["eu"]["superusuario"] = False
        n = self.nucleo()
        n.iniciar()
        self.esperar(lambda: n.fase == "login", o_que="voltar ao login")
        self.assertEqual(self.conf["token"], "")

    def test_sem_internet_e_sem_dados_salvos_fica_no_login(self):
        self._com_login_salvo()
        self.conf["cache_eu"] = {}
        self.conf.salvar()
        self.mundo["online"] = False
        n = self.nucleo()
        n.iniciar()
        self.esperar(lambda: n.fase == "login", o_que="ficar no login")
        self.assertIs(n.online, False)


class TestGerar(CasoNucleo):
    PEDIDO = {"jogo": "grid-blast", "variante": "grid-blast", "nova": True, "estabelecimento": "Bar do Zé",
              "apelido": "Pista 1"}

    def test_valida_os_campos_antes_de_comecar(self):
        n = self.logado()
        r = n.gerar({**self.PEDIDO, "estabelecimento": "  "})
        self.assertEqual((r["ok"], r["campo"]), (False, "estabelecimento"))
        r = n.gerar({**self.PEDIDO, "nova": False, "busca": ""})
        self.assertEqual((r["ok"], r["campo"]), (False, "busca"))
        self.assertFalse(n.gerar({**self.PEDIDO, "variante": "nao-existe"})["ok"])
        self.assertIsNone(n.tarefa)

    def test_gera_de_ponta_a_ponta_e_compila_a_primeira_chave_sozinho(self):
        n = self.logado()
        fila = n.assinar()
        self.assertEqual(n.gerar(self.PEDIDO), {"ok": True})
        fim, eventos = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertEqual(self.compilados, [("3.6", "android")])     # não havia pool: compilou sozinho
        r = n.resultado
        self.assertEqual((r["numero"], r["serial"], r["tipo"]), ("0007", "ABCD-EFGH-JKLM-NPQR", "APK"))
        self.assertTrue(r["criptografado"])
        self.assertTrue(os.path.exists(r["arquivo"]))
        self.assertIsNone(n.tarefa)
        passos = [d["passo"] for t, d in eventos if t == "progresso" and d.get("passo")]
        vistos = list(dict.fromkeys(passos))
        self.assertEqual(vistos, ["pc", "cripto", "codigo", "serial", "montar", "conferir"])
        e = n.estado()
        self.assertEqual(e["resultado"]["numero"], "0007")
        self.assertEqual(e["jogos"][0]["variantes"][0]["pool"], 1)
        self.assertEqual(e["prefs"]["estabelecimento"], "Bar do Zé")
        self.assertEqual(len(n.historico()["linhas"]), 1)

    # ------------------------------------------------------------ SEM TRAVA: só pedindo, e nunca como preferência
    def test_sem_trava_gera_sem_criar_maquina_e_nao_vira_preferencia(self):
        n = self.logado()
        fila = n.assinar()
        self.assertTrue(n.gerar({**self.PEDIDO, "modo_chave": "unica"})["ok"])   # uma montagem normal antes
        fim, _ = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        criadas, registrados = len(n.site.criadas), len(n.site.registrados)
        prefs_antes = n.estado()["prefs"]

        pedido = {"jogo": "grid-blast", "variante": "grid-blast", "sem_trava": True, "criptografar": True,
                  "modo_chave": "unica", "estabelecimento": "", "apelido": "", "busca": ""}
        self.assertEqual(n.gerar(pedido), {"ok": True})
        fim, eventos = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        r = n.resultado
        self.assertTrue(r["sem_trava"])
        self.assertEqual((r["numero"], r["serial"]), ("", ""))
        self.assertTrue(r["criptografado"])
        self.assertTrue(r["nome_arquivo"].endswith("-SEM-TRAVA.apk"), r["nome_arquivo"])
        self.assertTrue(any("SEM A TRAVA DO SERIAL" in a for a in r["avisos"]), r["avisos"])
        # nada no site: nem máquina, nem registro
        self.assertEqual((len(n.site.criadas), len(n.site.registrados)), (criadas, registrados))
        # o passo "Serial" nem aparece
        passos = list(dict.fromkeys(d["passo"] for tp, d in eventos if tp == "progresso" and d.get("passo")))
        self.assertEqual(passos, ["pc", "cripto", "codigo", "montar", "conferir"])
        # não é preferência: o que estava guardado continua igual, e nada sobre "sem trava" é guardado
        e = n.estado()
        self.assertEqual(e["prefs"], prefs_antes)
        self.assertEqual(e["prefs"]["modo_chave"], "unica")
        self.assertNotIn("sem_trava", json.dumps(e["prefs"]))
        self.assertNotIn("sem_trava", self.pastas.config.read_text(encoding="utf-8"))
        self.assertEqual(n.historico()["linhas"][0]["serial"], "SEM TRAVA")

        # e o pedido seguinte, que não diz nada, sai COM a trava
        self.assertTrue(n.gerar({**self.PEDIDO, "nova": False, "busca": "7"})["ok"])
        fim, _ = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertFalse(n.resultado["sem_trava"])
        self.assertEqual(n.resultado["serial"], "ABCD-EFGH-JKLM-NPQR")

    def test_sem_trava_so_vale_com_um_sim_de_verdade(self):
        # qualquer coisa que não seja o "sim" explícito (True) é um pedido normal: exige a máquina
        n = self.logado()
        for valor in ("true", "sim", 1, "1", [True], {"x": 1}, None, False):
            with self.subTest(valor=valor):
                r = n.gerar({"jogo": "grid-blast", "variante": "grid-blast", "sem_trava": valor,
                             "estabelecimento": ""})
                self.assertEqual((r["ok"], r.get("campo")), (False, "estabelecimento"))
        self.assertIsNone(n.tarefa)
        self.assertEqual(n.site.criadas, [])

    def test_sem_trava_sem_criptografia_e_recusado(self):
        n = self.logado()
        r = n.gerar({"jogo": "grid-blast", "variante": "grid-blast", "sem_trava": True, "criptografar": False})
        self.assertFalse(r["ok"])
        self.assertIn("criptografia é obrigatória", r["erro"])
        self.assertIsNone(n.tarefa)

    def test_falha_depois_do_serial_devolve_a_maquina_para_tentar_de_novo(self):
        n = self.logado()
        fila = n.assinar()
        with mock.patch.dict(os.environ, {"GODOT_FALSO_MODO": "falha"}):
            n.gerar(self.PEDIDO)
            fim, _ = self.esperar_fim(fila)
        self.assertFalse(fim["ok"])
        self.assertIn("não conseguiu montar", fim["erro"])
        self.assertEqual(fim["maquina"], {"numero": 7, "serial": "ABCD-EFGH-JKLM-NPQR"})
        self.assertIsNone(n.resultado)
        self.assertIsNone(n.tarefa)
        # tentar de novo com a máquina que já existe NÃO cria outra
        criadas = len(n.site.criadas)
        n.gerar({**self.PEDIDO, "nova": False, "busca": "7"})
        fim, _ = self.esperar_fim(fila)
        self.assertTrue(fim["ok"], fim)
        self.assertEqual(len(n.site.criadas), criadas)

    def test_uma_tarefa_por_vez_e_cancelar(self):
        soltar = threading.Event()

        def _compilar_lento(fer, motor, plataforma, chave):
            soltar.wait(10)
            return self._compilar_falso(fer, motor, plataforma, chave)

        n = self.logado(compilar_fn=_compilar_lento)
        fila = n.assinar()
        self.assertTrue(n.gerar(self.PEDIDO)["ok"])
        self.esperar(lambda: n.tarefa and n.tarefa["passo"] == "cripto", o_que="chegar na criptografia")
        self.assertEqual(n.estado()["tarefa"]["tipo"], "gerar")
        self.assertFalse(n.gerar(self.PEDIDO)["ok"])                 # a segunda é recusada
        self.assertFalse(n.sair()["ok"])                              # e não dá para sair no meio
        n.cancelar_tarefa()
        soltar.set()
        fim, _ = self.esperar_fim(fila)
        self.assertFalse(fim["ok"])
        self.assertTrue(fim["cancelado"])
        self.assertEqual(n.site.criadas, [])                          # cancelou antes de gastar um serial
        self.assertIsNone(n.tarefa)

    def test_login_vencido_no_meio_volta_para_entrar(self):
        n = self.logado()
        fila = n.assinar()
        self.mundo["tokens_mortos"].add("tok-chefe")
        n.gerar(self.PEDIDO)
        fim, _ = self.esperar_fim(fila)
        self.assertFalse(fim["ok"])
        self.assertTrue(fim["expirou"])
        self.assertEqual(n.fase, "login")
        self.assertEqual(self.conf["token"], "")


class TestMaquinasESincronia(CasoNucleo):
    def test_maquinas_e_busca(self):
        n = self.logado()
        r = n.maquinas()
        self.assertTrue(r["ok"])
        self.assertEqual(r["licencas"][0]["serial"], "ABCD-EFGH-JKLM-NPQR")
        self.assertEqual(n.maquinas("ZZZZ")["licencas"], [])

    def test_maquinas_sem_internet_mostra_a_ultima_lista(self):
        n = self.logado()
        n.maquinas()
        self.mundo["online"] = False
        r = n.maquinas()
        self.assertFalse(r["ok"])
        self.assertTrue(r["offline"])
        self.assertEqual(len(r["licencas"]), 1)
        self.assertIs(n.online, False)

    def test_ao_entrar_baixa_o_codigo_dos_jogos_sozinho(self):
        n = self.logado(auto_sincronizar=True)
        self.esperar(lambda: n.sync["quando"] != "" and not n.sync["ativo"], o_que="a sincronização terminar")
        self.assertFalse(n.sync["pendente"])
        self.assertEqual((n.sync["feitos"], n.sync["total"]), (1, 1))
        self.assertEqual(n.site.pedidos_fonte, ["grid-blast"])
        self.assertTrue(any(self.pastas.obras.iterdir()))

    def test_sincronizar_sem_internet_fica_pendente_e_avisa(self):
        n = self.logado()
        self.mundo["online"] = False
        n._definir_online(False)
        r = n.sincronizar(forcar=True)
        self.assertFalse(r["ok"])
        self.assertTrue(r["offline"])


DOIS_JOGOS = JOGOS[:1] + [{"slug": "outro", "titulo": "Outro Jogo", "cor": "#ff8800", "variantes": [
    {"id": "outro", "nome": "Outro Jogo (TV Box)", "repo": "Bochino693/outro", "ref": "main", "pasta": "",
     "motor": "3.6", "preset": "Android (TV Box)", "plataforma": "android", "aparelho": "TV Box Android"},
    {"id": "outro-windows", "nome": "Outro Jogo (Windows)", "repo": "Bochino693/outro", "ref": "main", "pasta": "",
     "motor": "3.6", "preset": "Windows Desktop", "plataforma": "windows", "aparelho": "PC Windows"},
]}]


class TestConferenciaDosJogos(CasoNucleo):
    """A conferência de uma pergunta só: baixa o que mudou e conta a verdade no cartão."""

    def setUp(self):
        super().setUp()
        self.mundo["commits"] = "auto"

    def conferir(self, n, **kw):
        antes = n.sync["n"]
        self.assertTrue(n.sincronizar(forcar=True, **kw)["ok"])
        self.esperar(lambda: not n.sync["ativo"] and (n.sync["n"] > antes or n.sync["pendente"] or n.fase != "app"),
                     o_que="a conferência terminar")
        return dict(n.sync)

    def test_primeira_vez_baixa_e_depois_nao_pede_mais_nada(self):
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual((s["baixados"], s["atualizados"], s["erros"]), (["GRID BLAST"], [], []))
        self.assertEqual(s["resumo"], "Baixei GRID BLAST.")
        self.assertEqual((s["versoes"], s["pendente"]), (1, False))
        self.assertRegex(s["quando"], r"^\d\d:\d\d$")
        self.assertEqual(n.site.pedidos_fonte, ["grid-blast"])
        # tudo em dia: uma pergunta ao site e nenhum link de download pedido
        s = self.conferir(n)
        self.assertEqual(n.site.pedidos_fonte, ["grid-blast"])
        self.assertEqual((s["baixados"], s["atualizados"], s["erros"]), ([], [], []))
        self.assertEqual(s["resumo"], "Todos os jogos estão em dia.")
        self.assertEqual(s["n"], 2)
        self.assertEqual(self.mundo["perguntas_commits"], 2)

    def test_commit_novo_no_github_atualiza_o_jogo(self):
        n = self.logado()
        self.conferir(n)
        self.mundo["sha"] = "b" * 40
        s = self.conferir(n)
        self.assertEqual((s["baixados"], s["atualizados"]), ([], ["GRID BLAST"]))
        self.assertEqual(s["resumo"], "Atualizei GRID BLAST.")
        self.assertTrue((self.pastas.obras / ("bochino693-grid-blast-" + "b" * 12) / MARCA_OK).exists())
        self.assertTrue(any("Atualizei GRID BLAST." in l for l in n.linhas_do_log()))

    def test_duas_versoes_do_mesmo_repositorio_baixam_uma_vez_so(self):
        self.mundo["jogos"] = DOIS_JOGOS
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual(sorted(n.site.pedidos_fonte), ["grid-blast", "outro"])
        self.assertEqual(s["baixados"], ["GRID BLAST", "Outro Jogo"])
        self.assertEqual(s["resumo"], "Baixei GRID BLAST e Outro Jogo.")
        self.assertEqual(s["versoes"], 3)

    def test_um_jogo_com_erro_nao_esconde_os_outros(self):
        self.mundo["jogos"] = DOIS_JOGOS
        self.mundo["commits"] = {"commits": {"grid-blast": SHA},
                                 "erros": {"outro": "O GitHub não achou Bochino693/outro (branch main).",
                                           "outro-windows": "O GitHub não achou Bochino693/outro (branch main)."}}
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual(s["baixados"], ["GRID BLAST"])
        self.assertEqual(s["erros"], [{"jogo": "Outro Jogo", "erro": "O GitHub não achou Bochino693/outro (branch main)."}])
        self.assertFalse(s["pendente"])                 # erro de um jogo não é "tento de novo em instantes"
        self.assertNotEqual(s["quando"], "")            # a conferência aconteceu de verdade
        self.assertIn("Baixei GRID BLAST.", s["resumo"])
        self.assertIn("Não consegui conferir Outro Jogo: O GitHub não achou", s["resumo"])
        self.assertEqual(n.site.pedidos_fonte, ["grid-blast"])

    def test_falha_ao_baixar_um_jogo_aparece_com_o_motivo(self):
        self.mundo["jogos"] = DOIS_JOGOS
        self.mundo["erro_fonte"] = {"outro": "GitHub fora do ar ou lento: Timeout.",
                                    "outro-windows": "GitHub fora do ar ou lento: Timeout."}
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual(s["baixados"], ["GRID BLAST"])
        self.assertEqual([e["jogo"] for e in s["erros"]], ["Outro Jogo"])
        self.assertIn("GitHub fora do ar", s["erros"][0]["erro"])
        # consertou: a próxima conferência baixa o que faltava
        self.mundo["erro_fonte"] = {}
        s = self.conferir(n)
        self.assertEqual((s["baixados"], s["erros"]), (["Outro Jogo"], []))

    def test_pedido_logo_depois_do_fim_nao_se_perde(self):
        """Num PC lento, quem clicava em "Conferir agora" enquanto a anterior escrevia o registro era ignorado."""
        n = self.logado()
        registrar = n.log
        n.log = lambda texto: (time.sleep(0.4 if texto.startswith("Jogos conferidos") else 0), registrar(texto))[1]
        self.assertEqual([self.conferir(n)["n"], self.conferir(n)["n"]], [1, 2])

    def test_falhou_numa_versao_mas_a_outra_do_mesmo_repositorio_trouxe_o_codigo(self):
        self.mundo["jogos"] = DOIS_JOGOS
        self.mundo["erro_fonte"] = {"outro": "GitHub fora do ar ou lento: Timeout."}
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual((s["baixados"], s["erros"]), (["GRID BLAST", "Outro Jogo"], []))

    def test_versao_que_o_site_nao_informou(self):
        self.mundo["commits"] = {"commits": {}, "erros": {}}
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual(s["erros"], [{"jogo": "GRID BLAST", "erro": "O site não informou a versão atual deste jogo."}])
        self.assertEqual(n.site.pedidos_fonte, [])

    def test_site_antigo_confere_versao_por_versao(self):
        self.mundo["commits"] = None
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual((s["baixados"], s["erros"], s["resumo"]), (["GRID BLAST"], [], "Baixei GRID BLAST."))
        s = self.conferir(n)
        self.assertEqual(s["resumo"], "Todos os jogos estão em dia.")
        self.assertEqual(n.site.pedidos_fonte, ["grid-blast", "grid-blast"])

    def test_erro_do_site_vira_aviso_e_nao_trava_o_cartao(self):
        self.mundo["commits"] = ErroSite("O site respondeu erro 500.", 500)
        n = self.logado()
        s = self.conferir(n)
        self.assertEqual(s["erros"], [{"jogo": "", "erro": "O site respondeu erro 500."}])
        self.assertEqual(s["resumo"], "Não consegui conferir os jogos: O site respondeu erro 500.")
        self.assertFalse(s["pendente"])
        self.assertEqual(n.fase, "app")

    def test_login_caido_na_conferencia_volta_para_entrar(self):
        self.mundo["commits"] = ErroSite("Login expirado.", 401)
        n = self.logado()
        self.conferir(n)
        self.assertEqual(n.fase, "login")
        self.assertEqual(n.conf["token"], "")
        self.assertFalse(n.sync["ativo"])

    def test_internet_cai_na_conferencia_fica_pendente(self):
        n = self.logado()
        s = self.conferir(n)
        self.mundo["commits"] = SemInternet("Sem internet.")
        s2 = self.conferir(n)
        self.assertTrue(s2["pendente"])
        self.assertIs(n.online, False)
        self.assertEqual((s2["n"], s2["quando"]), (s["n"], s["quando"]))     # o último resultado continua valendo
        self.assertFalse(n.sincronizar(forcar=True)["ok"])                    # sem internet nem tenta

    def test_conferir_pelo_botao_rele_a_lista_e_jogo_novo_entra_sozinho(self):
        n = self.logado()
        self.conferir(n)
        self.mundo["jogos"] = DOIS_JOGOS
        s = self.conferir(n)
        self.assertEqual([j["slug"] for j in n.jogos], ["grid-blast", "outro"])
        self.assertEqual(n.conf["cache_jogos"], n.jogos)
        self.assertEqual(s["baixados"], ["Outro Jogo"])
        self.assertTrue(any("Jogo novo no Gerador: Outro Jogo." in l for l in n.linhas_do_log()))

    def test_conferencia_automatica_ao_entrar_nao_rele_a_lista(self):
        n = self.logado(auto_sincronizar=True)
        self.esperar(lambda: n.sync["n"] == 1 and not n.sync["ativo"], o_que="a conferência terminar")
        self.assertEqual(n.sync["baixados"], ["GRID BLAST"])

    def test_duas_conferencias_ao_mesmo_tempo_viram_uma(self):
        n = self.logado()
        solta = threading.Event()
        self.addCleanup(solta.set)

        def segurar(*a, **k):                    # segura a conferência no meio
            solta.wait(10)
            return preparar_fonte(*a, **k)

        with mock.patch("lsgerador.nucleo.preparar_fonte", segurar):
            self.assertTrue(n.sincronizar(forcar=True)["ok"])
            self.esperar(lambda: n.sync["fase"] == "baixando", o_que="chegar no download")
            self.assertTrue(n.sincronizar(forcar=True).get("ja_conferindo"))
            self.assertEqual((n.sync["jogo"], n.sync["total"]), ("GRID BLAST", 1))
            solta.set()
            self.esperar(lambda: not n.sync["ativo"], o_que="a conferência terminar")
        self.assertEqual(self.mundo["perguntas_commits"], 1)


def _jogo(slug, repo):
    v = dict(JOGOS[0]["variantes"][0], id=slug, nome=slug, repo=f"Bochino693/{repo}")
    return dict(JOGOS[0], slug=slug, titulo=slug.upper(), variantes=[v])


class TestGerarTemPreferencia(CasoNucleo):
    """O defeito de até a 2.1.8: GERAR esperava, calado, o download automático de OUTRO jogo."""

    def setUp(self):
        super().setUp()
        self.mundo["jogos"] = [_jogo("grande", "grande"), _jogo("outro", "outro"), _jogo("meu", "meu")]
        self.mundo["commits"] = "auto"
        self.solta = threading.Event()              # o download pendurado só anda quando isto liga
        self.addCleanup(self.solta.set)
        self.baixando = []

        def baixar_pendurado(url, destino, progresso=None, cancelar=None, **k):
            repo = destino.name.split("-")[1]
            self.baixando.append(repo)
            if repo in self.pendurados:
                while not self.solta.wait(0.02):
                    if cancelar is not None and cancelar.is_set():
                        raise Cancelado()
                    if progresso:
                        progresso(5_000_000, 0)
            shutil.copy(self.mundo["zip"], destino)
            return destino

        self.pendurados = {"grande"}
        remendo = mock.patch("lsgerador.fonte.baixar", baixar_pendurado)
        remendo.start()
        self.addCleanup(remendo.stop)

    def gerando(self, slug):
        n = self.logado(auto_sincronizar=True)
        self.esperar(lambda: self.baixando[:1] == ["grande"], o_que="o download automático do jogo grande começar")
        fila = n.assinar()
        self.assertTrue(n.gerar({"jogo": slug, "variante": slug, "estabelecimento": "Bar"})["ok"])
        return n, fila

    def test_gerar_nao_espera_o_download_de_outro_jogo(self):
        n, fila = self.gerando("meu")
        fim, _ = self.esperar_fim(fila, 15)          # o jogo grande continua pendurado o tempo todo
        self.assertTrue(fim["ok"], fim["erro"])
        self.assertEqual(self.baixando[:2], ["grande", "meu"])

    def test_o_download_automatico_continua_sozinho_depois(self):
        n, fila = self.gerando("meu")
        self.esperar_fim(fila, 15)
        self.pendurados.clear()
        self.solta.set()
        self.esperar(lambda: n.sync["n"] == 1 and not n.sync["ativo"], o_que="a conferência terminar")
        self.assertEqual({p.name.split("-")[1] for p in self.pastas.obras.glob("*-*")}, {"grande", "outro", "meu"})
        self.assertEqual(n.sync["erros"], [])

    def test_gerar_o_mesmo_jogo_aproveita_o_download_e_mostra_o_avanco(self):
        n, fila = self.gerando("grande")
        self.esperar(lambda: (n.tarefa or {}).get("etapa") == "Baixando o código" and n.tarefa["feito"] == 5_000_000,
                     o_que="o avanço do download aparecer na tarefa")
        self.solta.set()
        fim, _ = self.esperar_fim(fila, 15)
        self.assertTrue(fim["ok"], fim["erro"])
        self.assertEqual(self.baixando.count("grande"), 1)

    def test_cancelar_funciona_enquanto_espera_o_mesmo_jogo(self):
        n, fila = self.gerando("grande")
        self.esperar(lambda: (n.tarefa or {}).get("passo") == "codigo", o_que="chegar no código")
        n.cancelar_tarefa()
        fim, _ = self.esperar_fim(fila, 5)
        self.assertTrue(fim["cancelado"])
        self.assertEqual(self.mundo["sites"][-1].criadas, [])

    def test_conferir_durante_a_tarefa_fica_para_depois(self):
        self.pendurados = {"meu"}
        n = self.logado()
        fila = n.assinar()
        n.gerar({"jogo": "meu", "variante": "meu", "estabelecimento": "Bar"})
        self.esperar(lambda: self.baixando == ["meu"], o_que="o download do GERAR começar")
        self.assertEqual(n.sincronizar(forcar=True), {"ok": True, "depois": True})
        self.assertFalse(n.sync["ativo"])
        self.solta.set()
        self.assertTrue(self.esperar_fim(fila, 15)[0]["ok"])


class TestResumoDaConferencia(unittest.TestCase):
    def test_frases(self):
        r = resumo_da_conferencia
        self.assertEqual(r(15, [], [], []), "Todos os jogos estão em dia.")
        self.assertEqual(r(0, [], [], []), "Nenhum jogo para conferir.")
        self.assertEqual(r(15, [], ["Strike Kids"], []), "Atualizei Strike Kids.")
        self.assertEqual(r(15, [], ["A", "B", "C"], []), "Atualizei A, B e C.")
        self.assertEqual(r(15, ["A", "B", "C", "D"], [], []), "Baixei 4 jogos.")
        self.assertEqual(r(15, ["Novo"], ["Velho"], []), "Baixei Novo. Atualizei Velho.")
        self.assertEqual(r(15, [], [], [{"jogo": "Hit Music", "erro": "GitHub fora do ar."}]),
                         "Não consegui conferir Hit Music: GitHub fora do ar.")
        self.assertEqual(r(15, [], ["A"], [{"jogo": "X", "erro": "e1"}, {"jogo": "Y", "erro": "e2"}]),
                         "Atualizei A. 2 jogos não puderam ser conferidos (X e Y).")
        quatro = [{"jogo": j, "erro": "e"} for j in "WXYZ"]
        self.assertEqual(r(15, [], [], quatro), "4 jogos não puderam ser conferidos (W, X e Y e outros).")


if __name__ == "__main__":
    unittest.main()
