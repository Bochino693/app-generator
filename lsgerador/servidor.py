"""O servidor LOCAL que liga a tela (web/) ao núcleo.

Só escuta em 127.0.0.1, numa porta sorteada, e só responde a quem tem o
cookie da sessão -- que é entregue UMA ÚNICA VEZ, pelo endereço de entrada
que o próprio programa abre na janela dele (depois de usado, esse endereço
não serve mais para nada). Outro programa, ou uma página aberta no
navegador, não consegue pedir nada daqui.

  /entrar?t=...   entrega o cookie e manda para a tela
  /               a tela (index.html, app.css, app.js, fontes, imagens)
  /api/estado     o retrato do app (GET)
  /api/eventos    o que acontece ao vivo: log, progresso, fim (SSE)
  /diagrama/ID    um desenho de montagem (só os que o núcleo achou no código dos jogos)
  /capa/SLUG      a foto de um jogo (a que o núcleo achou no código baixado desse jogo)
  /api/...        os pedidos da tela (POST, JSON)
"""
from __future__ import annotations

import json
import queue
import re
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

TIPOS = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".woff2": "font/woff2", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml",
    ".ico": "image/x-icon", ".jpg": "image/jpeg",
}
COOKIE = "ls_sessao"
LIMITE_CORPO = 64 * 1024
#: Ao recusar um pedido sem ler o corpo: quanto tempo (s) e quanto dado, no
#: máximo, o servidor ainda joga fora antes de fechar (ver _despedir).
ESPERA_AO_RECUSAR = 1.0
SOBRA_AO_RECUSAR = 1024 * 1024


def pasta_web() -> Path:
    """Onde está a tela: ao lado deste arquivo, ou dentro do .exe (PyInstaller)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "lsgerador" / "web"
    return Path(__file__).resolve().parent / "web"


class _ServidorHttp(ThreadingHTTPServer):
    """Igual ao do Python, só que quieto: tela que fechou no meio de um pedido
    não é erro, e o resto vai para o registro do programa (o .exe não tem console)."""

    avisar = None

    def handle_error(self, request, client_address):
        erro = sys.exc_info()[1]
        if isinstance(erro, (ConnectionError, TimeoutError)):
            return
        if self.avisar:
            try:
                self.avisar(f"Servidor local: erro inesperado num pedido ({erro!r}).")
            except Exception:
                pass


class Servidor:
    def __init__(self, nucleo, porta=0, web=None):
        self.nucleo = nucleo
        self.token = secrets.token_urlsafe(32)     # vai no endereço de entrada; vale uma vez só
        self.sessao = secrets.token_urlsafe(32)    # vai no cookie; é o que autoriza os pedidos
        self._entrada_usada = False
        self._trava_entrada = threading.Lock()
        self.web = Path(web) if web else pasta_web()
        self.arquivos = self._mapear_arquivos()
        self.ao_pedir_fechar = None       # a janela diz como fechar
        self.ao_ui_pronta = None          # a tela avisa que carregou (autoteste)
        self.ao_medir_tela = None         # a janela confere se a tela coube nela
        self.ultimo_contato = time.monotonic()
        self.teve_tela = False
        self.pulso = 10.0                 # de quanto em quanto tempo o canal ao vivo dá sinal de vida, parado
        self._http = _ServidorHttp(("127.0.0.1", porta), self._fabrica())
        self._http.daemon_threads = True
        self._http.avisar = nucleo.log
        self.porta = self._http.server_address[1]
        self._thread = None
        self.rotas_get = {
            "/api/estado": lambda q: nucleo.estado(),
            "/api/log": lambda q: {"linhas": nucleo.linhas_do_log()},
            "/api/maquinas": lambda q: nucleo.maquinas(q.get("q", "")),
            "/api/historico": lambda q: nucleo.historico(),
            "/api/diagramas": lambda q: nucleo.diagramas(),
        }
        self.rotas_post = {
            "/api/entrar": lambda d: nucleo.entrar(d.get("usuario"), d.get("senha")),
            "/api/sair": lambda d: nucleo.sair(),
            "/api/reconectar": lambda d: nucleo.reconectar(),
            "/api/gerar": nucleo.gerar,
            "/api/cancelar": lambda d: nucleo.cancelar_tarefa(),
            "/api/preparar": lambda d: nucleo.preparar(),
            "/api/compilar": lambda d: nucleo.compilar(d.get("combinacoes")),
            "/api/sincronizar": lambda d: nucleo.sincronizar(forcar=True),
            "/api/escolher-pasta": lambda d: nucleo.escolher_pasta(),
            "/api/abrir-pasta": lambda d: nucleo.abrir_pasta(d.get("pasta", ""), d.get("selecionar", "")),
            "/api/versao-nova": lambda d: nucleo.baixar_versao_nova(),
            "/api/atualizacao-conferir": lambda d: nucleo.conferir_versao(na_hora=True),
            "/api/atualizacao-aplicar": lambda d: nucleo.aplicar_atualizacao(),
            "/api/atualizacao-depois": lambda d: nucleo.adiar_atualizacao(),
            "/api/diagrama-abrir": lambda d: nucleo.abrir_diagrama(d.get("id"), bool(d.get("pasta"))),
            "/api/diagrama-texto": lambda d: nucleo.texto_do_diagrama(d.get("id")),
            "/api/diagrama-codigo": lambda d: nucleo.codigo_do_diagrama(d.get("id")),
            "/api/ui-pronta": self._ui_pronta,
            "/api/fechar": self._fechar,
        }

    # ------------------------------------------------------------ endereços
    @property
    def origem(self) -> str:
        return f"http://127.0.0.1:{self.porta}"

    def url_de_entrada(self) -> str:
        return f"{self.origem}/entrar?t={self.token}"

    def nova_entrada(self) -> str:
        """Troca o endereço de entrada (o anterior deixa de valer). Serve para
        tentar outro jeito de abrir a janela quando o primeiro não deu certo."""
        with self._trava_entrada:
            self.token = secrets.token_urlsafe(32)
            self._entrada_usada = False
        return self.url_de_entrada()

    def _mapear_arquivos(self) -> dict:
        """Lista fechada do que pode ser servido (nada de caminho montado pelo pedido)."""
        mapa = {}
        if self.web.is_dir():
            for arq in self.web.rglob("*"):
                if arq.is_file() and arq.suffix.lower() in TIPOS:
                    mapa["/" + arq.relative_to(self.web).as_posix()] = arq
        if "/index.html" in mapa:
            mapa["/"] = mapa["/index.html"]
        return mapa

    # ------------------------------------------------------------ vida
    def iniciar(self, intervalo=0.5):
        self._thread = threading.Thread(target=self._http.serve_forever, args=(intervalo,),
                                        daemon=True, name="ls-servidor")
        self._thread.start()
        return self

    def parar(self):
        try:
            self._http.shutdown()
            self._http.server_close()
        except OSError:
            pass

    def segundos_sem_tela(self) -> float:
        """Há quanto tempo nenhuma tela está ligada (0 se há uma agora)."""
        if self.nucleo.ouvintes() > 0:
            self.ultimo_contato = time.monotonic()
            return 0.0
        return time.monotonic() - self.ultimo_contato

    def _ui_pronta(self, dados):
        self.teve_tela = True
        for aviso in (self.ao_medir_tela, self.ao_ui_pronta):
            if aviso:
                try:
                    aviso(dados)
                except Exception as exc:  # um aviso com problema não derruba a tela
                    self.nucleo.log(f"Servidor local: aviso de tela pronta falhou ({exc!r}).")
        return {"ok": True}

    def _fechar(self, dados):
        if self.nucleo.tarefa and not dados.get("forcar"):
            return {"ok": False, "ocupado": True}
        if self.ao_pedir_fechar:
            threading.Timer(0.15, self.ao_pedir_fechar).start()
        return {"ok": True}

    # ------------------------------------------------------------ pedidos
    def _fabrica(self):
        servidor = self

        class Pedido(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "LS"
            sys_version = ""

            def log_message(self, *_a):  # sem barulho no console
                pass

            # ---- respostas
            def _enviar(self, codigo, corpo=b"", tipo="text/plain; charset=utf-8", extras=None, fechar=False):
                if fechar:  # o corpo do pedido não foi lido: esta conexão não serve mais
                    self.close_connection = True
                self.send_response(codigo)
                if fechar:
                    self.send_header("Connection", "close")
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                for nome, valor in (extras or {}).items():
                    self.send_header(nome, valor)
                self.end_headers()
                if corpo and self.command != "HEAD":
                    self.wfile.write(corpo)
                if fechar:
                    self._despedir()

            def _despedir(self):
                """Fecha com calma depois de recusar um pedido sem ler o corpo dele.

                Fechar a conexão com dado ainda por ler faz o sistema mandar um
                corte seco no lugar do encerramento normal -- e o Windows, ao
                receber o corte, joga fora a resposta que quem pediu ainda não
                leu: em vez do 403/404/413 aparece "conexão abortada". Era uma
                corrida de tempo (acontecia uma vez ou outra). Então: avisa que
                a resposta acabou e joga fora o que ainda chegar, até quem pediu
                fechar o lado dele. Com teto de tempo e de tamanho, para um
                pedido torto não segurar a conexão.
                """
                try:
                    self.wfile.flush()
                    self.connection.shutdown(socket.SHUT_WR)
                    fim = time.monotonic() + ESPERA_AO_RECUSAR
                    resta = SOBRA_AO_RECUSAR
                    while resta > 0:
                        falta = fim - time.monotonic()
                        if falta <= 0:
                            break
                        self.connection.settimeout(falta)
                        pedaco = self.connection.recv(min(resta, 64 * 1024))
                        if not pedaco:  # quem pediu já leu a resposta e fechou
                            break
                        resta -= len(pedaco)
                except OSError:
                    pass

            def _json(self, dados, codigo=200):
                self._enviar(codigo, json.dumps(dados, ensure_ascii=False).encode("utf-8"), TIPOS[".json"])

            # ---- quem está pedindo
            def _host_ok(self) -> bool:
                host = (self.headers.get("Host") or "").lower()
                return host in (f"127.0.0.1:{servidor.porta}", f"localhost:{servidor.porta}")

            def _tem_cookie(self) -> bool:
                for parte in (self.headers.get("Cookie") or "").split(";"):
                    nome, _, valor = parte.strip().partition("=")
                    if nome == COOKIE and secrets.compare_digest(valor, servidor.sessao):
                        return True
                return False

            def _origem_ok(self) -> bool:
                origem = self.headers.get("Origin")
                return origem is None or origem in (servidor.origem, f"http://localhost:{servidor.porta}")

            # ---- GET
            def do_GET(self):
                url = urlparse(self.path)
                if not self._host_ok():
                    return self._enviar(403, b"proibido")
                if url.path == "/entrar":
                    t = (parse_qs(url.query).get("t") or [""])[0]
                    if not secrets.compare_digest(t, servidor.token):
                        return self._enviar(403, b"proibido")
                    if self._tem_cookie():  # a própria janela recarregando: só volta para a tela
                        return self._enviar(302, extras={"Location": "/"})
                    with servidor._trava_entrada:
                        if servidor._entrada_usada:
                            return self._enviar(403, b"proibido")
                        servidor._entrada_usada = True
                    return self._enviar(302, extras={
                        "Location": "/",
                        "Set-Cookie": f"{COOKIE}={servidor.sessao}; Path=/; HttpOnly; SameSite=Strict",
                    })
                if not self._tem_cookie():
                    return self._enviar(403, b"proibido")
                servidor.ultimo_contato = time.monotonic()
                if url.path == "/api/eventos":
                    return self._eventos()
                rota = servidor.rotas_get.get(url.path)
                if rota:
                    consulta = {k: v[0] for k, v in parse_qs(url.query).items()}
                    return self._responder(rota, consulta)
                if url.path.startswith("/diagrama/"):
                    return self._diagrama(url.path[len("/diagrama/"):])
                if url.path.startswith("/capa/"):
                    return self._capa(url.path[len("/capa/"):])
                arquivo = servidor.arquivos.get(url.path)
                if arquivo is None:
                    return self._enviar(404, b"nao achei")
                try:
                    corpo = arquivo.read_bytes()
                except OSError:
                    return self._enviar(404, b"nao achei")
                extras = {}
                if arquivo.suffix == ".html":
                    extras["Content-Security-Policy"] = (
                        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                        "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; "
                        "frame-ancestors 'none'")
                self._enviar(200, corpo, TIPOS[arquivo.suffix.lower()], extras)

            do_HEAD = do_GET

            def _diagrama(self, ident):
                """Um desenho de montagem. O id só vale para o que o núcleo achou: nada de
                caminho vindo do pedido."""
                achado = None
                if re.fullmatch(r"[0-9a-f]{24}", ident or ""):
                    try:
                        achado = servidor.nucleo.imagem_de_diagrama(ident)
                    except Exception as exc:
                        servidor.nucleo.log(f"Erro ao procurar um diagrama: {exc!r}")
                if not achado:
                    return self._enviar(404, b"nao achei")
                arquivo, tipo = achado
                try:
                    corpo = arquivo.read_bytes()
                except OSError:
                    return self._enviar(404, b"nao achei")
                # desenho é só para olhar: mesmo um SVG com script dentro não roda nada
                self._enviar(200, corpo, tipo, {
                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                                               "sandbox",
                    "Content-Disposition": "inline"})

            def _capa(self, slug):
                """A foto de um jogo. O pedido só diz QUAL jogo: o arquivo é o que o núcleo achou."""
                achado = None
                if re.fullmatch(r"[a-z0-9_][a-z0-9_-]{0,79}", slug or ""):
                    try:
                        achado = servidor.nucleo.capa_do_jogo(slug)
                    except Exception as exc:
                        servidor.nucleo.log(f"Erro ao procurar a foto de um jogo: {exc!r}")
                if not achado:
                    return self._enviar(404, b"nao achei")
                arquivo, tipo = achado
                try:
                    corpo = arquivo.read_bytes()
                except OSError:
                    return self._enviar(404, b"nao achei")
                # foto é só para olhar: mesmo um SVG com script dentro não roda nada
                self._enviar(200, corpo, tipo, {
                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                                               "sandbox",
                    "Content-Disposition": "inline"})

            # ---- POST
            def do_POST(self):
                url = urlparse(self.path)
                if not (self._host_ok() and self._tem_cookie() and self._origem_ok()):
                    return self._enviar(403, b"proibido", fechar=True)
                servidor.ultimo_contato = time.monotonic()
                rota = servidor.rotas_post.get(url.path)
                if rota is None:
                    return self._enviar(404, b"nao achei", fechar=True)
                try:
                    tamanho = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    tamanho = 0
                if tamanho < 0 or tamanho > LIMITE_CORPO:
                    return self._enviar(413, b"grande demais", fechar=True)
                bruto = self.rfile.read(tamanho) if tamanho else b""
                try:
                    dados = json.loads(bruto.decode("utf-8")) if bruto else {}
                except (ValueError, UnicodeDecodeError):
                    return self._json({"ok": False, "erro": "Pedido inválido."}, 400)
                if not isinstance(dados, dict):
                    return self._json({"ok": False, "erro": "Pedido inválido."}, 400)
                self._responder(rota, dados)

            def _responder(self, rota, dados):
                try:
                    resposta = rota(dados)
                except Exception as exc:  # a tela nunca fica sem resposta
                    servidor.nucleo.log(f"Erro inesperado ao atender a tela: {exc!r}")
                    return self._json({"ok": False, "erro": f"Erro inesperado: {exc}"}, 500)
                self._json(resposta if resposta is not None else {"ok": True})

            # ---- eventos ao vivo (SSE)
            def _eventos(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                fila = servidor.nucleo.assinar()
                servidor.teve_tela = True
                try:
                    self.wfile.write(b"retry: 1000\n\nevent: estado\ndata: {}\n\n")
                    self.wfile.flush()
                    while True:
                        try:
                            tipo, dados = fila.get(timeout=servidor.pulso)
                        except queue.Empty:
                            # sinal de vida: a tela sabe que o canal está de pé (sem ele, ela pergunta sozinha)
                            self.wfile.write(b"event: pulso\ndata: {}\n\n")
                            self.wfile.flush()
                            continue
                        corpo = json.dumps(dados if dados is not None else {}, ensure_ascii=False)
                        self.wfile.write(f"event: {tipo}\ndata: {corpo}\n\n".encode("utf-8"))
                        # junta o que já estiver na fila antes de descarregar (log em rajada)
                        for _ in range(200):
                            try:
                                tipo, dados = fila.get_nowait()
                            except queue.Empty:
                                break
                            corpo = json.dumps(dados if dados is not None else {}, ensure_ascii=False)
                            self.wfile.write(f"event: {tipo}\ndata: {corpo}\n\n".encode("utf-8"))
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionError, OSError):
                    pass
                finally:
                    servidor.nucleo.desassinar(fila)
                    servidor.ultimo_contato = time.monotonic()
                    self.close_connection = True

        return Pedido
