"""O núcleo (o programa sem a tela): login, abrir sem internet, gerar, máquinas, sincronizar.

Tudo com um site de mentira e um Godot de mentira -- nada vai à rede.
"""
import json
import os
import queue
import sys
import threading
import time
import unittest
from unittest import mock

from ajuda import (CHAVE, GODOT_FALSO, CasoComPasta, SiteFalso, arquivos_de_jogo, fixture,
                   instalar_template_falso, zip_github)

from lsgerador.chaves import digital_da_chave
from lsgerador.nucleo import LOGIN_SEM_INTERNET, SO_SUPER, Nucleo
from lsgerador.site import ErroSite, SemInternet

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

    def eu(self):
        self._logado()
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
        return super().fonte(variante_id)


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
        return instalar_template_falso(fer, motor, plataforma, digital_da_chave(chave))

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
        self.assertEqual(vistos, ["pc", "cripto", "serial", "codigo", "montar", "conferir"])
        e = n.estado()
        self.assertEqual(e["resultado"]["numero"], "0007")
        self.assertEqual(e["jogos"][0]["variantes"][0]["pool"], 1)
        self.assertEqual(e["prefs"]["estabelecimento"], "Bar do Zé")
        self.assertEqual(len(n.historico()["linhas"]), 1)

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


if __name__ == "__main__":
    unittest.main()
