"""O servidor local: só a janela do próprio Gerador consegue falar com ele."""
import http.client
import json
import queue
import socket
import threading
import time
import unittest
from unittest import mock

import ajuda  # noqa: F401  (põe a pasta do projeto no caminho)

from lsgerador.janela import ALTURA, LARGURA, tamanho_inicial, tela_apertada
from lsgerador.servidor import COOKIE, LIMITE_CORPO, Servidor


class NucleoFalso:
    """Só o que o servidor usa do núcleo."""

    def __init__(self):
        self.tarefa = None
        self.chamadas = []
        self.filas = []
        self.linhas = []
        self.desenhos = {}
        self.fotos = {}

    def log(self, texto):
        self.linhas.append(texto)

    def estado(self):
        return {"fase": "login", "app": "Gerador"}

    def linhas_do_log(self):
        return list(self.linhas)

    def maquinas(self, busca=""):
        self.chamadas.append(("maquinas", busca))
        return {"ok": True, "maquinas": [], "busca": busca}

    def historico(self):
        return {"ok": True, "itens": []}

    def entrar(self, usuario, senha):
        self.chamadas.append(("entrar", usuario, senha))
        return {"ok": True}

    def sair(self):
        self.chamadas.append(("sair",))
        return {"ok": True}

    def reconectar(self):
        return {"ok": True}

    def gerar(self, dados):
        self.chamadas.append(("gerar", dados))
        if dados.get("explodir"):
            raise RuntimeError("quebrou por dentro")
        return {"ok": True}

    def cancelar_tarefa(self):
        return None  # sem resposta própria: o servidor devolve {"ok": true}

    def preparar(self):
        return {"ok": True}

    def compilar(self, combinacoes):
        return {"ok": True}

    def sincronizar(self, forcar=False):
        return {"ok": True}

    def escolher_pasta(self):
        return {"ok": True}

    def abrir_pasta(self, pasta, selecionar):
        return {"ok": True}

    def baixar_versao_nova(self):
        return {"ok": True}

    def conferir_versao(self, aplicar=False, na_hora=False):
        self.chamadas.append(("conferir_versao",))
        self.conferiu_na_hora = na_hora
        return {"ok": True, "fase": "", "versao": "2.1.0", "sabe": True}

    def aplicar_atualizacao(self):
        self.chamadas.append(("aplicar_atualizacao",))
        return {"ok": True}

    def adiar_atualizacao(self):
        self.chamadas.append(("adiar_atualizacao",))
        return {"ok": True}

    def diagramas(self):
        self.chamadas.append(("diagramas",))
        return {"ok": True, "jogos": []}

    def imagem_de_diagrama(self, ident):
        self.chamadas.append(("imagem", ident))
        if ident == "e" * 24:
            raise RuntimeError("quebrou procurando")
        return self.desenhos.get(ident)

    def abrir_diagrama(self, ident, pasta=False):
        self.chamadas.append(("abrir_diagrama", ident, pasta))
        return {"ok": True}

    def texto_do_diagrama(self, ident):
        self.chamadas.append(("texto_do_diagrama", ident))
        return {"ok": True, "arquivo": "MONTAGEM.md", "markdown": True, "texto": "# Montagem", "imagens": {}}

    def codigo_do_diagrama(self, ident):
        self.chamadas.append(("codigo_do_diagrama", ident))
        return {"ok": True, "arquivo": "mesa.ino", "linguagem": "arduino", "texto": "#define PINO 4\n", "linhas": 1}

    def capa_do_jogo(self, slug):
        self.chamadas.append(("capa", slug))
        if slug == "quebra":
            raise RuntimeError("quebrou procurando")
        return self.fotos.get(slug)

    def assinar(self):
        fila = queue.Queue()
        self.filas.append(fila)
        return fila

    def desassinar(self, fila):
        if fila in self.filas:
            self.filas.remove(fila)

    def ouvintes(self):
        return len(self.filas)


class CasoServidor(unittest.TestCase):
    def setUp(self):
        self.nucleo = NucleoFalso()
        self.servidor = Servidor(self.nucleo).iniciar(intervalo=0.02)
        self.addCleanup(self.servidor.parar)

    # ---- ajudas
    def pedir(self, metodo, caminho, corpo=None, cabecalhos=None, cookie=True, host=None):
        con = http.client.HTTPConnection("127.0.0.1", self.servidor.porta, timeout=10)
        self.addCleanup(con.close)
        cab = dict(cabecalhos or {})
        if cookie is True:
            cab["Cookie"] = f"{COOKIE}={self.servidor.sessao}"
        elif cookie:
            cab["Cookie"] = cookie
        if host:
            cab["Host"] = host
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo).encode("utf-8")
            cab.setdefault("Content-Type", "application/json")
        con.request(metodo, caminho, body=corpo, headers=cab)
        resposta = con.getresponse()
        dados = resposta.read()
        return resposta, dados

    def json(self, metodo, caminho, corpo=None, **mais):
        resposta, dados = self.pedir(metodo, caminho, corpo, **mais)
        return resposta.status, json.loads(dados.decode("utf-8"))


class TestEntrada(CasoServidor):
    def test_sem_cookie_nada_e_servido(self):
        for caminho in ("/", "/index.html", "/app.js", "/api/estado", "/api/eventos", "/api/log"):
            resposta, _ = self.pedir("GET", caminho, cookie=False)
            self.assertEqual(resposta.status, 403, caminho)
        resposta, _ = self.pedir("POST", "/api/entrar", {"usuario": "a", "senha": "b"}, cookie=False)
        self.assertEqual(resposta.status, 403)
        self.assertEqual(self.nucleo.chamadas, [])

    def test_cookie_errado_nao_vale(self):
        resposta, _ = self.pedir("GET", "/api/estado", cookie=f"{COOKIE}=chute")
        self.assertEqual(resposta.status, 403)
        # a senha do endereço de entrada não é a do cookie
        resposta, _ = self.pedir("GET", "/api/estado", cookie=f"{COOKIE}={self.servidor.token}")
        self.assertEqual(resposta.status, 403)

    def test_entrada_com_a_senha_errada(self):
        resposta, _ = self.pedir("GET", "/entrar?t=errado", cookie=False)
        self.assertEqual(resposta.status, 403)
        self.assertIsNone(resposta.getheader("Set-Cookie"))
        resposta, _ = self.pedir("GET", "/entrar", cookie=False)
        self.assertEqual(resposta.status, 403)

    def test_entrada_certa_entrega_o_cookie_uma_vez_so(self):
        caminho = self.servidor.url_de_entrada().replace(self.servidor.origem, "")
        resposta, _ = self.pedir("GET", caminho, cookie=False)
        self.assertEqual(resposta.status, 302)
        self.assertEqual(resposta.getheader("Location"), "/")
        biscoito = resposta.getheader("Set-Cookie")
        self.assertIn(f"{COOKIE}={self.servidor.sessao}", biscoito)
        self.assertIn("HttpOnly", biscoito)
        self.assertIn("SameSite=Strict", biscoito)
        # quem copiar o endereço depois não entra
        resposta, _ = self.pedir("GET", caminho, cookie=False)
        self.assertEqual(resposta.status, 403)
        self.assertIsNone(resposta.getheader("Set-Cookie"))
        # a própria janela (que já tem o cookie) pode recarregar sem problema
        resposta, _ = self.pedir("GET", caminho)
        self.assertEqual(resposta.status, 302)
        self.assertIsNone(resposta.getheader("Set-Cookie"))

    def test_nova_entrada_troca_o_endereco(self):
        antigo = self.servidor.url_de_entrada().replace(self.servidor.origem, "")
        self.pedir("GET", antigo, cookie=False)
        novo = self.servidor.nova_entrada().replace(self.servidor.origem, "")
        self.assertNotEqual(antigo, novo)
        resposta, _ = self.pedir("GET", antigo, cookie=False)
        self.assertEqual(resposta.status, 403)
        resposta, _ = self.pedir("GET", novo, cookie=False)
        self.assertEqual(resposta.status, 302)
        self.assertIn(self.servidor.sessao, resposta.getheader("Set-Cookie"))

    def test_so_atende_pelo_endereco_local(self):
        porta = self.servidor.porta
        for host in ("exemplo.com", f"exemplo.com:{porta}", "127.0.0.1:1", f"192.168.0.10:{porta}"):
            resposta, _ = self.pedir("GET", "/api/estado", host=host)
            self.assertEqual(resposta.status, 403, host)
            resposta, _ = self.pedir("POST", "/api/sair", {}, host=host)
            self.assertEqual(resposta.status, 403, host)
        resposta, _ = self.pedir("GET", "/api/estado", host=f"localhost:{porta}")
        self.assertEqual(resposta.status, 200)
        self.assertEqual(self.nucleo.chamadas, [])

    def test_escuta_so_neste_pc(self):
        self.assertEqual(self.servidor._http.server_address[0], "127.0.0.1")
        self.assertTrue(self.servidor.origem.startswith("http://127.0.0.1:"))


class TestArquivos(CasoServidor):
    def test_a_tela_e_servida_com_protecao(self):
        resposta, corpo = self.pedir("GET", "/")
        self.assertEqual(resposta.status, 200)
        self.assertIn("text/html", resposta.getheader("Content-Type"))
        self.assertIn(b"<html", corpo.lower())
        csp = resposta.getheader("Content-Security-Policy")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(resposta.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resposta.getheader("Cache-Control"), "no-store")

    def test_tipos_dos_arquivos(self):
        for caminho, tipo in (("/app.css", "text/css"), ("/app.js", "application/javascript")):
            resposta, corpo = self.pedir("GET", caminho)
            self.assertEqual(resposta.status, 200, caminho)
            self.assertIn(tipo, resposta.getheader("Content-Type"))
            self.assertGreater(len(corpo), 1000)

    def test_tudo_que_a_tela_pede_existe(self):
        """Cada arquivo citado no index.html e no app.css está na lista do servidor."""
        import re
        _, pagina = self.pedir("GET", "/")
        _, estilo = self.pedir("GET", "/app.css")
        citados = set(re.findall(r'(?:src|href)="([^"#:]+)"', pagina.decode("utf-8")))
        citados |= {c.strip("'\"") for c in re.findall(r"url\(([^)]+)\)", estilo.decode("utf-8"))
                    if not c.strip("'\"").startswith("data:")}
        self.assertGreater(len(citados), 3)
        for caminho in sorted(citados):
            resposta, _ = self.pedir("GET", "/" + caminho.lstrip("/"))
            self.assertEqual(resposta.status, 200, caminho)

    def test_nada_fora_da_pasta_da_tela(self):
        for caminho in ("/../servidor.py", "/..%2fservidor.py", "/%2e%2e/nucleo.py", "/nao-existe.js",
                        "/../../GeradorLazerSport.py", "//etc/passwd", "/index.html/"):
            resposta, _ = self.pedir("GET", caminho)
            self.assertEqual(resposta.status, 404, caminho)
        for caminho in self.servidor.arquivos.values():
            self.assertTrue(str(caminho.resolve()).startswith(str(self.servidor.web.resolve())))

    def test_a_tela_nao_fala_com_fora(self):
        """Nenhum endereço externo na tela (nem o do site): tudo vem deste PC."""
        import re
        for caminho, arquivo in self.servidor.arquivos.items():
            if arquivo.suffix not in (".html", ".css", ".js"):
                continue
            texto = arquivo.read_text(encoding="utf-8")
            achados = [e for e in re.findall(r"https?://[^\s\"')<]+", texto)
                       if not e.startswith("http://www.w3.org/")]
            self.assertEqual(achados, [], caminho)
            self.assertNotIn("lazersport.com", texto.lower(), caminho)


class TestPedidos(CasoServidor):
    def test_estado(self):
        codigo, dados = self.json("GET", "/api/estado")
        self.assertEqual((codigo, dados["fase"]), (200, "login"))

    def test_consulta_vai_para_o_nucleo(self):
        codigo, dados = self.json("GET", "/api/maquinas?q=shopping")
        self.assertEqual(codigo, 200)
        self.assertEqual(dados["busca"], "shopping")
        self.assertEqual(self.nucleo.chamadas, [("maquinas", "shopping")])

    def test_entrar_chega_ao_nucleo(self):
        codigo, dados = self.json("POST", "/api/entrar", {"usuario": "chefe", "senha": "s3nh@"},
                                  cabecalhos={"Origin": self.servidor.origem})
        self.assertEqual((codigo, dados), (200, {"ok": True}))
        self.assertEqual(self.nucleo.chamadas, [("entrar", "chefe", "s3nh@")])

    def test_rota_sem_resposta_devolve_ok(self):
        codigo, dados = self.json("POST", "/api/cancelar", {})
        self.assertEqual((codigo, dados), (200, {"ok": True}))

    def test_pedido_vindo_de_outra_pagina_e_recusado(self):
        for origem in ("https://exemplo.com", "http://127.0.0.1:1", "null",
                       f"http://exemplo.com:{self.servidor.porta}"):
            resposta, _ = self.pedir("POST", "/api/gerar", {"jogo": "x"}, cabecalhos={"Origin": origem})
            self.assertEqual(resposta.status, 403, origem)
        self.assertEqual(self.nucleo.chamadas, [])

    def test_pedido_torto(self):
        codigo, dados = self.json("POST", "/api/gerar", b"{isso nao e json")
        self.assertEqual(codigo, 400)
        self.assertFalse(dados["ok"])
        codigo, dados = self.json("POST", "/api/gerar", [1, 2, 3])
        self.assertEqual(codigo, 400)
        codigo, dados = self.json("POST", "/api/gerar", b"\xff\xfe\xfd")
        self.assertEqual(codigo, 400)
        self.assertEqual(self.nucleo.chamadas, [])

    def test_pedido_grande_demais(self):
        resposta, _ = self.pedir("POST", "/api/gerar", b"x" * 10,
                                 cabecalhos={"Content-Length": str(LIMITE_CORPO + 1)})
        self.assertEqual(resposta.status, 413)
        self.assertEqual(self.nucleo.chamadas, [])

    def _cabecalho_grande_demais(self):
        return (
            "POST /api/gerar HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{self.servidor.porta}\r\n"
            f"Cookie: {COOKIE}={self.servidor.sessao}\r\n"
            f"Content-Length: {LIMITE_CORPO + 1}\r\n\r\n"
        ).encode("ascii")

    def _ler_ate_o_fim(self, con):
        resposta = b""
        while True:
            pedaco = con.recv(4096)
            if not pedaco:
                return resposta
            resposta += pedaco

    def test_recusa_chega_mesmo_com_o_corpo_atrasado(self):
        """Recusar sem ler o corpo não pode cortar a conexão antes de a resposta ser lida.

        A ordem ruim, forçada aqui: o servidor lê o cabeçalho, recusa e fecha
        ANTES de o corpo chegar. Se ele fechar de vez, o corpo atrasado bate
        numa conexão fechada, volta um corte seco, e o Windows joga fora a
        resposta que quem pediu ainda não leu ("conexão abortada", WinError
        10053, no lugar do 413). Sem forçar, isso acontecia uma vez ou outra,
        conforme o tempo entre as duas partes do pedido.
        """
        con = socket.create_connection(("127.0.0.1", self.servidor.porta), timeout=10)
        self.addCleanup(con.close)
        con.sendall(self._cabecalho_grande_demais())
        time.sleep(0.25)          # o servidor já respondeu
        con.sendall(b"x" * 10)    # e só agora chega o corpo
        time.sleep(0.25)          # tempo de um corte seco voltar, se fosse o caso
        resposta = self._ler_ate_o_fim(con)
        self.assertRegex(resposta[:12], rb"^HTTP/1\.[01] 413")
        self.assertIn(b"grande demais", resposta)

    def test_recusar_nao_demora(self):
        """Quem pediu leu a recusa e fechou: o servidor larga a conexão na hora."""
        inicio = time.monotonic()
        for _ in range(20):
            resposta, _ = self.pedir("POST", "/api/gerar", b"x" * 10,
                                     cabecalhos={"Content-Length": str(LIMITE_CORPO + 1)})
            self.assertEqual(resposta.status, 413)
            resposta, _ = self.pedir("POST", "/api/apagar-tudo", {"corpo": "que ninguém lê"})
            self.assertEqual(resposta.status, 404)
            resposta, _ = self.pedir("POST", "/api/gerar", {"corpo": "que ninguém lê"}, cookie=False)
            self.assertEqual(resposta.status, 403)
        self.assertEqual(self.nucleo.chamadas, [])
        # Se cada recusa esperasse o tempo máximo (1 s), as 60 levariam um minuto.
        self.assertLess(time.monotonic() - inicio, 20)

    def test_recusa_nao_segura_a_conexao_de_quem_nao_fecha(self):
        """O "fechar com calma" tem teto: quem recebe a recusa e não fecha é largado."""
        with mock.patch("lsgerador.servidor.ESPERA_AO_RECUSAR", 0.3):
            con = socket.create_connection(("127.0.0.1", self.servidor.porta), timeout=10)
            self.addCleanup(con.close)
            con.sendall(self._cabecalho_grande_demais() + b"x" * 10)
            resposta = self._ler_ate_o_fim(con)  # chega inteira e o servidor avisa que acabou
            self.assertRegex(resposta[:12], rb"^HTTP/1\.[01] 413")
            # Daqui em diante este lado continua aberto e mandando: depois do
            # teto o servidor fecha de vez, e mandar passa a dar erro.
            largou = False
            fim = time.monotonic() + 8
            while time.monotonic() < fim and not largou:
                try:
                    con.sendall(b"x")
                except OSError:
                    largou = True
                time.sleep(0.05)
            self.assertTrue(largou, "o servidor ficou segurando a conexão de quem não fechou")

    def test_rota_que_nao_existe(self):
        resposta, _ = self.pedir("POST", "/api/apagar-tudo", {})
        self.assertEqual(resposta.status, 404)
        resposta, _ = self.pedir("GET", "/api/entrar")  # só existe como POST
        self.assertEqual(resposta.status, 404)

    def test_erro_por_dentro_vira_resposta(self):
        codigo, dados = self.json("POST", "/api/gerar", {"explodir": True})
        self.assertEqual(codigo, 500)
        self.assertFalse(dados["ok"])
        self.assertIn("quebrou por dentro", dados["erro"])
        self.assertTrue(any("quebrou por dentro" in linha for linha in self.nucleo.linhas))
        # e o servidor continua de pé
        codigo, _ = self.json("GET", "/api/estado")
        self.assertEqual(codigo, 200)

    def test_tela_pronta_avisa_o_programa(self):
        recebido = []
        self.servidor.ao_ui_pronta = recebido.append
        self.assertFalse(self.servidor.teve_tela)
        codigo, dados = self.json("POST", "/api/ui-pronta", {"fase": "login", "largura": 1240})
        self.assertEqual((codigo, dados), (200, {"ok": True}))
        self.assertTrue(self.servidor.teve_tela)
        self.assertEqual(recebido, [{"fase": "login", "largura": 1240}])

    def test_a_janela_tambem_recebe_as_medidas(self):
        medidas, prontas = [], []
        self.servidor.ao_medir_tela = medidas.append
        self.servidor.ao_ui_pronta = prontas.append
        self.json("POST", "/api/ui-pronta", {"largura": 900, "altura": 500})
        self.assertEqual(medidas, [{"largura": 900, "altura": 500}])
        self.assertEqual(prontas, medidas)

    def test_aviso_com_problema_nao_derruba_a_tela(self):
        def quebra(_dados):
            raise RuntimeError("janela sumiu")
        prontas = []
        self.servidor.ao_medir_tela = quebra
        self.servidor.ao_ui_pronta = prontas.append
        codigo, dados = self.json("POST", "/api/ui-pronta", {"largura": 1240})
        self.assertEqual((codigo, dados), (200, {"ok": True}))
        self.assertEqual(len(prontas), 1)
        self.assertTrue(any("janela sumiu" in linha for linha in self.nucleo.linhas))

    def test_fechar_espera_a_tarefa(self):
        pediu = threading.Event()
        self.servidor.ao_pedir_fechar = pediu.set
        self.nucleo.tarefa = {"tipo": "gerar"}
        codigo, dados = self.json("POST", "/api/fechar", {})
        self.assertEqual(dados, {"ok": False, "ocupado": True})
        self.assertFalse(pediu.wait(0.4))
        codigo, dados = self.json("POST", "/api/fechar", {"forcar": True})
        self.assertEqual(dados, {"ok": True})
        self.assertTrue(pediu.wait(3))

    def test_fechar_sem_tarefa(self):
        pediu = threading.Event()
        self.servidor.ao_pedir_fechar = pediu.set
        codigo, dados = self.json("POST", "/api/fechar", {})
        self.assertEqual(dados, {"ok": True})
        self.assertTrue(pediu.wait(3))


class TestVersaoDoGerador(CasoServidor):
    def test_os_botoes_da_atualizacao_chegam_ao_nucleo(self):
        for rota, chamada in (("/api/atualizacao-conferir", "conferir_versao"),
                              ("/api/atualizacao-aplicar", "aplicar_atualizacao"),
                              ("/api/atualizacao-depois", "adiar_atualizacao")):
            codigo, dados = self.json("POST", rota, {}, cabecalhos={"Origin": self.servidor.origem})
            self.assertEqual((codigo, dados["ok"]), (200, True), rota)
            self.assertEqual(self.nucleo.chamadas[-1], (chamada,))

    def test_o_botao_conferir_agora_pede_a_resposta_na_hora(self):
        """O botão é a pessoa perguntando AGORA: o site não pode responder de memória."""
        codigo, dados = self.json("POST", "/api/atualizacao-conferir", {}, cabecalhos={"Origin": self.servidor.origem})
        self.assertEqual((codigo, dados["ok"]), (200, True))
        self.assertIs(self.nucleo.conferiu_na_hora, True)

    def test_atualizar_so_a_pedido_da_propria_janela(self):
        resposta, _ = self.pedir("POST", "/api/atualizacao-aplicar", {}, cookie=False)
        self.assertEqual(resposta.status, 403)
        resposta, _ = self.pedir("POST", "/api/atualizacao-aplicar", {}, cabecalhos={"Origin": "https://outro.site"})
        self.assertEqual(resposta.status, 403)
        resposta, _ = self.pedir("GET", "/api/atualizacao-aplicar")   # só por POST
        self.assertEqual(resposta.status, 404)
        self.assertEqual(self.nucleo.chamadas, [])

    def test_a_tela_tem_onde_mostrar_a_versao(self):
        _, pagina = self.pedir("GET", "/")
        for pedaco in (b'id="versao-chip"', b'id="faixa-versao"', b'id="pc-versao"', b'id="veu-versao"',
                       b'id="ver-conferir"', b'id="ver-aplicar"', b'id="vv-depois"'):
            self.assertIn(pedaco, pagina)

    def test_sem_trava_nasce_desligada_na_tela_e_pede_confirmacao(self):
        """A opção de gerar sem a trava: desmarcada no HTML, nunca lida das preferências, e só com um "sim"."""
        import re
        _, pagina = self.pedir("GET", "/")
        _, script = self.pedir("GET", "/app.js")
        pagina, script = pagina.decode("utf-8"), script.decode("utf-8")
        caixa = re.search(r'<input[^>]*id="g-semtrava"[^>]*>', pagina).group(0)
        self.assertNotIn("checked", caixa)
        # fica dentro das opções avançadas (fechadas até alguém abrir)
        avancado = re.search(r'<details class="avancado" id="avancado">(.*?)</details>', pagina, re.S).group(1)
        self.assertIn('id="g-semtrava"', avancado)
        self.assertNotIn("open", re.search(r'<details class="avancado"[^>]*>', pagina).group(0))
        # nenhuma linha do script liga a caixa: ela só é ligada pela mão de quem usa
        self.assertEqual(re.findall(r'g-semtrava"\)\.checked\s*=(?!=)(?!\s*false\b)[^;]*', script), [])
        self.assertNotRegex(script, r"prefs\.sem_?trava")
        # o pedido sem trava passa pela confirmação -- no botão Gerar e no "Tentar de novo"
        self.assertEqual(len(re.findall(r"await confirmarSemTrava\(", script)), 2)
        # desistir na confirmação DESLIGA a caixa (ela é desligada antes de olhar a resposta)
        self.assertRegex(script, r"const sim = await confirmarSemTrava\([^;]*;\s*desligarSemTrava\(\);[^\n]*\n\s*if \(!sim\) return;")
        # "gerar de novo o jogo desta máquina" (página Máquinas) é sempre com a trava
        de_novo = script[script.index('$("#maq-corpo").addEventListener("click"'):]
        de_novo = de_novo[:de_novo.index('definirModo("existe")')]
        self.assertIn('$("#g-semtrava").checked = false;', de_novo)
        # e quando o jogo escolhido some da lista, a seleção nova também nasce com a trava
        self.assertRegex(script, r"sel\.variante = primeiro \? primeiro\.variantes\[0\]\.id : \"\";\s*"
                                 r"\$\(\"#g-semtrava\"\)\.checked = false;")
        self.assertIn('titulo: "Gerar SEM a trava do serial?"', script)

    def test_toda_rota_que_a_tela_chama_existe(self):
        import re
        _, script = self.pedir("GET", "/app.js")
        chamadas = set(re.findall(r"[\"'`](/api/[a-z-]+)", script.decode("utf-8")))
        self.assertGreater(len(chamadas), 15)
        conhecidas = set(self.servidor.rotas_get) | set(self.servidor.rotas_post) | {"/api/eventos"}
        self.assertEqual(chamadas - conhecidas, set())


class TestDiagramas(CasoServidor):
    SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'

    def setUp(self):
        super().setUp()
        import tempfile
        from pathlib import Path
        pasta = Path(tempfile.mkdtemp(prefix="lsgerador-teste-"))
        self.addCleanup(__import__("shutil").rmtree, pasta, ignore_errors=True)
        self.arquivo = pasta / "ligacao.svg"
        self.arquivo.write_bytes(self.SVG)
        self.nucleo.desenhos["a" * 24] = (self.arquivo, "image/svg+xml")
        self.nucleo.desenhos["b" * 24] = (pasta / "sumiu.png", "image/png")

    def test_lista_vem_do_nucleo(self):
        codigo, dados = self.json("GET", "/api/diagramas")
        self.assertEqual((codigo, dados), (200, {"ok": True, "jogos": []}))

    def test_desenho_e_servido_trancado(self):
        resposta, corpo = self.pedir("GET", "/diagrama/" + "a" * 24)
        self.assertEqual((resposta.status, corpo), (200, self.SVG))
        self.assertEqual(resposta.getheader("Content-Type"), "image/svg+xml")
        csp = resposta.getheader("Content-Security-Policy")
        self.assertIn("default-src 'none'", csp)   # mesmo um desenho com script dentro não roda nada
        self.assertIn("sandbox", csp)
        self.assertEqual(resposta.getheader("X-Content-Type-Options"), "nosniff")

    def test_so_o_que_o_nucleo_conhece(self):
        resposta, _ = self.pedir("GET", "/diagrama/" + "c" * 24)        # id que não existe
        self.assertEqual(resposta.status, 404)
        resposta, _ = self.pedir("GET", "/diagrama/" + "b" * 24)        # arquivo que sumiu do disco
        self.assertEqual(resposta.status, 404)
        resposta, _ = self.pedir("GET", "/diagrama/" + "e" * 24)        # o núcleo tropeçou
        self.assertEqual(resposta.status, 404)
        self.assertTrue(any("diagrama" in linha for linha in self.nucleo.linhas))

    def test_caminho_no_lugar_do_id_nem_chega_ao_nucleo(self):
        for chute in ("../config.json", "..%2f..%2fconfig.json", "A" * 24, "a" * 23, "a" * 25, "", "a" * 24 + "/x",
                      str(self.arquivo)):
            resposta, _ = self.pedir("GET", "/diagrama/" + chute)
            self.assertEqual(resposta.status, 404, chute)
        self.assertEqual([c for c in self.nucleo.chamadas if c[0] == "imagem"], [])

    def test_desenho_so_para_a_propria_janela(self):
        resposta, _ = self.pedir("GET", "/diagrama/" + "a" * 24, cookie=False)
        self.assertEqual(resposta.status, 403)
        self.assertEqual(self.nucleo.chamadas, [])

    def test_abrir_fora_passa_o_id_e_se_e_para_mostrar_a_pasta(self):
        self.json("POST", "/api/diagrama-abrir", {"id": "a" * 24})
        self.json("POST", "/api/diagrama-abrir", {"id": "a" * 24, "pasta": 1})
        self.assertEqual(self.nucleo.chamadas, [("abrir_diagrama", "a" * 24, False), ("abrir_diagrama", "a" * 24, True)])

    def test_instrucoes_para_ler_na_tela_passam_so_o_id(self):
        codigo, dados = self.json("POST", "/api/diagrama-texto", {"id": "a" * 24, "caminho": "C:/segredo.txt"})
        self.assertEqual((codigo, dados["ok"], dados["texto"]), (200, True, "# Montagem"))
        self.json("POST", "/api/diagrama-texto", {})
        self.assertEqual(self.nucleo.chamadas, [("texto_do_diagrama", "a" * 24), ("texto_do_diagrama", None)])

    def test_programa_da_placa_para_ler_na_tela_passa_so_o_id(self):
        codigo, dados = self.json("POST", "/api/diagrama-codigo", {"id": "a" * 24, "caminho": "C:/jogo/main.gd"})
        self.assertEqual((codigo, dados["ok"], dados["arquivo"], dados["texto"]), (200, True, "mesa.ino", "#define PINO 4\n"))
        self.json("POST", "/api/diagrama-codigo", {})
        self.assertEqual(self.nucleo.chamadas, [("codigo_do_diagrama", "a" * 24), ("codigo_do_diagrama", None)])

    def test_programa_da_placa_so_para_a_propria_janela(self):
        resposta, _ = self.pedir("POST", "/api/diagrama-codigo", corpo={"id": "a" * 24}, cookie=False)
        self.assertEqual(resposta.status, 403)
        resposta, _ = self.pedir("GET", "/api/diagrama-codigo")              # só por pedido da tela (POST)
        self.assertIn(resposta.status, (404, 405))
        self.assertEqual(self.nucleo.chamadas, [])

    def test_cada_programa_de_placa_tem_o_botao_de_ver_o_codigo(self):
        """O cartão do programa abre o código aqui dentro; o leitor tem o Copiar e continua mostrando na pasta."""
        import re
        _, pagina = self.pedir("GET", "/")
        _, script = self.pedir("GET", "/app.js")
        _, estilo = self.pedir("GET", "/app.css")
        pagina, script, estilo = pagina.decode("utf-8"), script.decode("utf-8"), estilo.decode("utf-8")
        cartao = script[script.index("function sketchHtml("):script.index("const classeDaEtiqueta")]
        self.assertRegex(cartao, r'data-acao="codigo" data-id="\$\{esc\(k\.id\)\}"[^>]*>\$\{ico\("codigo"\)\}Ver o código</button>')
        self.assertIn('data-acao="pasta" data-id="${esc(k.id)}" aria-label="Mostrar na pasta"', cartao)
        self.assertIn('if (b.dataset.acao === "codigo") return void abrirCodigo(b.dataset.id);', script)
        self.assertIn('POST("/api/diagrama-codigo", { id })', script)
        self.assertIn('<symbol id="i-codigo"', pagina)
        leitor = pagina[pagina.index('id="leitor"'):]
        leitor = leitor[:re.search(r"</div>\s*</div>", leitor).start()]     # até o fim do leitor (com qualquer quebra de linha)
        for pedaco in ('id="leitor-copiar" hidden', "Copiar o código", 'id="leitor-pasta"', 'id="leitor-abas" hidden'):
            self.assertIn(pedaco, leitor)
        # o que vai para a área de transferência é o texto do arquivo, não o que a tela coloriu
        self.assertRegex(script, r"leitor\.texto = r\.texto;")
        self.assertRegex(script, r"copiar\(leitor\.texto,")
        # o código aparece letra por letra: a fonte não junta != e <= num símbolo só
        self.assertRegex(estilo, r"\.codigo-area\{[^}]*font-variant-ligatures:none")
        # e o texto do programa entra na página sempre escapado
        colorir = script[script.index("function colorirCodigo("):script.index("function codigoHtml(")]
        for pedaco in ("return esc(texto);", "return saida + esc(texto.slice(fim));"):
            self.assertIn(pedaco, colorir)
        # programa que começa com linha em branco: a linha não some (o navegador come uma quebra depois de <pre>)
        self.assertIn('<pre class="codigo-txt">\\n${colorirCodigo(corpo, linguagem)}', script)
        self.assertEqual(re.findall(r"saida \+= (?!esc\()(?!tipo \? `<span class=\"tk-\$\{tipo\}\">\$\{esc\(t\)\}</span>` : esc\(t\))[^;]*;", colorir), [])

    def test_instrucoes_so_para_a_propria_janela(self):
        resposta, _ = self.pedir("POST", "/api/diagrama-texto", corpo={"id": "a" * 24}, cookie=False)
        self.assertEqual(resposta.status, 403)
        self.assertEqual(self.nucleo.chamadas, [])


class TestCapas(CasoServidor):
    """A foto de cada jogo: a tela só diz o jogo, o arquivo é o que o núcleo achou."""
    SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'

    def setUp(self):
        super().setUp()
        import tempfile
        from pathlib import Path
        pasta = Path(tempfile.mkdtemp(prefix="lsgerador-teste-"))
        self.addCleanup(__import__("shutil").rmtree, pasta, ignore_errors=True)
        self.arquivo = pasta / "icon.svg"
        self.arquivo.write_bytes(self.SVG)
        self.nucleo.fotos["speed-kids"] = (self.arquivo, "image/svg+xml")
        self.nucleo.fotos["sumiu"] = (pasta / "sumiu.png", "image/png")

    def test_a_foto_e_servida_trancada(self):
        resposta, corpo = self.pedir("GET", "/capa/speed-kids")
        self.assertEqual((resposta.status, corpo), (200, self.SVG))
        self.assertEqual(resposta.getheader("Content-Type"), "image/svg+xml")
        csp = resposta.getheader("Content-Security-Policy")
        self.assertIn("default-src 'none'", csp)   # mesmo um ícone em SVG com script dentro não roda nada
        self.assertIn("sandbox", csp)
        self.assertEqual(resposta.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resposta.getheader("Cache-Control"), "no-store")

    def test_a_marca_no_endereco_nao_muda_o_jogo_pedido(self):
        resposta, corpo = self.pedir("GET", "/capa/speed-kids?v=0123456789abcdef")
        self.assertEqual((resposta.status, corpo), (200, self.SVG))
        self.assertEqual(self.nucleo.chamadas, [("capa", "speed-kids")])

    def test_so_o_que_o_nucleo_achou(self):
        resposta, _ = self.pedir("GET", "/capa/outro-jogo")          # jogo sem foto
        self.assertEqual(resposta.status, 404)
        resposta, _ = self.pedir("GET", "/capa/sumiu")               # arquivo que saiu do disco
        self.assertEqual(resposta.status, 404)
        resposta, _ = self.pedir("GET", "/capa/quebra")              # o núcleo tropeçou
        self.assertEqual(resposta.status, 404)
        self.assertTrue(any("foto de um jogo" in linha for linha in self.nucleo.linhas))

    def test_caminho_no_lugar_do_jogo_nem_chega_ao_nucleo(self):
        for chute in ("../config.json", "..%2f..%2fconfig.json", "Speed-Kids", "speed%20kids", "", "speed-kids/x",
                      "a" * 81, "-speed", str(self.arquivo)):
            resposta, _ = self.pedir("GET", "/capa/" + chute)
            self.assertEqual(resposta.status, 404, chute)
        self.assertEqual([c for c in self.nucleo.chamadas if c[0] == "capa"], [])

    def test_foto_so_para_a_propria_janela(self):
        resposta, _ = self.pedir("GET", "/capa/speed-kids", cookie=False)
        self.assertEqual(resposta.status, 403)
        self.assertEqual(self.nucleo.chamadas, [])

    def test_a_tela_pede_a_foto_por_este_endereco(self):
        _, script = self.pedir("GET", "/app.js")
        texto = script.decode("utf-8")
        self.assertIn("capa/${encodeURIComponent(jogo.slug)}", texto)
        self.assertIn("jogo.capa", texto)


class TestEventos(CasoServidor):
    def _abrir(self):
        con = http.client.HTTPConnection("127.0.0.1", self.servidor.porta, timeout=10)
        self.addCleanup(con.close)
        con.request("GET", "/api/eventos", headers={"Cookie": f"{COOKIE}={self.servidor.sessao}"})
        return con, con.getresponse()

    def _ler_evento(self, resposta):
        linhas = []
        while True:
            linha = resposta.fp.readline().decode("utf-8")
            if linha in ("\n", "\r\n", ""):
                if linhas:
                    return linhas
                if linha == "":
                    return linhas
                continue
            linhas.append(linha.rstrip("\r\n"))

    def test_eventos_ao_vivo(self):
        con, resposta = self._abrir()
        self.assertEqual(resposta.status, 200)
        self.assertIn("text/event-stream", resposta.getheader("Content-Type"))
        self.assertEqual(self._ler_evento(resposta), ["retry: 1000"])
        self.assertEqual(self._ler_evento(resposta), ["event: estado", "data: {}"])
        self.assertTrue(self.servidor.teve_tela)
        self.assertEqual(self.nucleo.ouvintes(), 1)
        self.assertEqual(self.servidor.segundos_sem_tela(), 0.0)

        self.nucleo.filas[0].put(("log", {"linha": "Baixando o Godot… ação"}))
        self.assertEqual(self._ler_evento(resposta),
                         ["event: log", 'data: {"linha": "Baixando o Godot… ação"}'])
        self.nucleo.filas[0].put(("progresso", None))
        self.assertEqual(self._ler_evento(resposta), ["event: progresso", "data: {}"])

    def test_parado_o_canal_da_sinal_de_vida(self):
        """Sem o "pulso" a tela não sabe se o canal está de pé ou se alguém segura a conexão no caminho."""
        self.servidor.pulso = 0.15
        con, resposta = self._abrir()
        self._ler_evento(resposta)
        self._ler_evento(resposta)
        self.assertEqual(self._ler_evento(resposta), ["event: pulso", "data: {}"])
        self.assertEqual(self._ler_evento(resposta), ["event: pulso", "data: {}"])
        self.nucleo.filas[0].put(("estado", None))               # e o que acontecer continua chegando
        self.assertEqual(self._ler_evento(resposta), ["event: estado", "data: {}"])

    def test_a_tela_tem_o_plano_b_do_canal(self):
        _, script = self.pedir("GET", "/app.js")
        texto = script.decode("utf-8")
        self.assertIn('ouvir("pulso"', texto)
        self.assertIn("canalVivo()", texto)
        self.assertIn("setInterval(", texto)
        _, pagina = self.pedir("GET", "/index.html")
        self.assertIn('id="abrindo-nota"', pagina.decode("utf-8"))

    def test_quando_a_tela_fecha_o_ouvinte_sai(self):
        con, resposta = self._abrir()
        self._ler_evento(resposta)
        self._ler_evento(resposta)
        fila = self.nucleo.filas[0]
        resposta.close()
        con.close()
        import time
        fim = time.monotonic() + 5
        while self.nucleo.ouvintes() and time.monotonic() < fim:
            fila.put(("log", {"linha": "x"}))  # é ao escrever que o servidor nota que a tela sumiu
            time.sleep(0.05)
        self.assertEqual(self.nucleo.ouvintes(), 0)


class TestTamanhoDaJanela(unittest.TestCase):
    def test_sem_saber_o_monitor_usa_o_padrao(self):
        self.assertEqual(tamanho_inicial(None), (LARGURA, ALTURA, False))

    def test_monitor_pequeno_abre_maximizada(self):
        for area in ((1366, 728), (1280, 680), (1024, 728), (1536, 824)):
            largura, altura, maximizada = tamanho_inicial(area)
            self.assertTrue(maximizada, area)
            self.assertLessEqual(largura, area[0])
            self.assertLessEqual(altura, area[1])

    def test_monitor_normal_e_grande(self):
        for area in ((1920, 1040), (2560, 1400), (3840, 2100)):
            largura, altura, maximizada = tamanho_inicial(area)
            self.assertFalse(maximizada, area)
            self.assertGreaterEqual(largura, LARGURA)
            self.assertLess(largura, area[0])
            self.assertLess(altura, area[1])
            self.assertAlmostEqual(largura / altura, LARGURA / ALTURA, places=1)
        # num monitor enorme a janela para de crescer (a tela também)
        self.assertEqual(tamanho_inicial((3840, 2100)), tamanho_inicial((2560, 1400)))


class TestTelaApertada(unittest.TestCase):
    def test_tela_folgada(self):
        self.assertFalse(tela_apertada({"largura": 1240, "altura": 760, "sobra_largura": 0}))
        self.assertFalse(tela_apertada({"largura": 1024, "altura": 697}))

    def test_tela_pequena_ou_estourada(self):
        self.assertTrue(tela_apertada({"largura": 693, "altura": 447}))
        self.assertTrue(tela_apertada({"largura": 1240, "altura": 520}))
        self.assertTrue(tela_apertada({"largura": 1240, "altura": 760, "sobra_largura": 12}))

    def test_medida_estranha_nao_decide_nada(self):
        for medida in ({}, {"largura": "x"}, None, {"largura": 0, "altura": 0}, []):
            self.assertFalse(tela_apertada(medida), medida)


if __name__ == "__main__":
    unittest.main()
