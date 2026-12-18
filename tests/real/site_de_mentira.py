"""Um site de mentira, só para provar a TROCA SOZINHA do Gerador pelo caminho de quem usa.

O teste de troca que já existia planta o download pronto e só confere a troca AO ABRIR. Quem usa o
programa passa por outro caminho: abre com o login salvo, o site diz que saiu versão nova, o programa
baixa com a janela aberta, troca e reabre. Este ajudante faz o papel do site nesse caminho, e só o que
esse caminho pede: confere o login, diz a versão publicada e entrega o link do .exe novo.

O link sai do GitHub do mesmo jeito que o site de verdade tira (core/gerador_apk.py, link_do_app):
pergunta a release pela etiqueta, acha o anexo e pede o endereço temporário dele. Assim o programa
baixa do mesmo lugar, com a mesma conferência de tamanho e SHA-256.

Uso:  python site_de_mentira.py --porta-em ARQ --registro ARQ --release dono/repo:etiqueta
      (o token do GitHub, se houver, vem de GH_TOKEN; serve só para a consulta não esbarrar na cota)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ANEXO = "GeradorLazerSport.exe"
_VERSAO = re.compile(r"(?<![\d.])(\d+\.\d+\.\d+)(?![\d.])")
_trava = threading.Lock()


class _SemSeguir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # o endereço temporário é o que interessa: não segue
        return None


def _cabecalhos(aceitar: str) -> dict:
    cab = {"User-Agent": "teste-da-troca-do-gerador", "Accept": aceitar, "X-GitHub-Api-Version": "2022-11-28"}
    token = (os.environ.get("GH_TOKEN") or "").strip()
    if token:
        cab["Authorization"] = f"Bearer {token}"
    return cab


def publicado(release: str) -> dict:
    """O que o site de verdade responde em gerador/app/, tirado da release agora."""
    repo, etiqueta = release.split(":", 1)
    base = f"https://api.github.com/repos/{repo}"
    pedido = urllib.request.Request(f"{base}/releases/tags/{etiqueta}", headers=_cabecalhos("application/vnd.github+json"))
    with urllib.request.urlopen(pedido, timeout=20) as r:
        dados = json.loads(r.read().decode("utf-8"))
    anexo = next(a for a in dados.get("assets") or [] if a.get("name") == ANEXO)
    achou = _VERSAO.search(str(dados.get("name") or ""))
    digital = str(anexo.get("digest") or "")
    pedido = urllib.request.Request(f"{base}/releases/assets/{anexo['id']}", headers=_cabecalhos("application/octet-stream"))
    try:
        urllib.request.build_opener(_SemSeguir).open(pedido, timeout=20).close()
        raise RuntimeError("o GitHub não devolveu o endereço temporário do anexo")
    except urllib.error.HTTPError as exc:
        url = exc.headers.get("Location", "")
        if exc.code not in (301, 302, 303, 307, 308) or not url.startswith("https://"):
            raise
    return {"versao": achou.group(1) if achou else "", "arquivo": ANEXO, "tamanho": anexo.get("size") or 0,
            "sha256": digital[7:].lower() if digital.startswith("sha256:") else "", "url": url,
            "publicado_em": anexo.get("updated_at") or ""}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--porta-em", required=True)
    p.add_argument("--registro", required=True)
    p.add_argument("--release", required=True)
    op = p.parse_args()

    def anotar(texto: str):
        with _trava, open(op.registro, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')}  {texto}\n")

    primeiro = publicado(op.release)
    anotar(f"publicado: versão {primeiro['versao']}, {primeiro['tamanho']} bytes, sha256 {primeiro['sha256']}")

    class Pedido(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _responder(self, status: int, dados=None):
            corpo = b"" if dados is None else json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)

        def do_HEAD(self):
            self._responder(200)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            anotar(f"POST {self.path} -> 404")
            self._responder(404, {"detail": "O site de mentira não faz isso."})

        def do_GET(self):
            caminho = self.path.split("?", 1)[0]
            com_login = bool((self.headers.get("Authorization") or "").startswith("Token "))
            if caminho.startswith("/api/v1/gerador/") and not com_login:
                anotar(f"GET {self.path} -> 401")
                return self._responder(401, {"detail": "Sem login."})
            if caminho == "/api/v1/gerador/eu/":
                resposta = {"usuario": "teste", "nome": "Teste da troca", "superusuario": True,
                            "chave_configurada": True, "digital_chave": "", "github_configurado": True,
                            "versao_minima_app": "2.1.1", "versao_app": primeiro["versao"],
                            "link_app": "https://example.invalid/gerador/baixar/", "motores": ["3.6", "4.6.1"]}
            elif caminho == "/api/v1/gerador/jogos/":
                resposta = {"jogos": []}
            elif caminho == "/api/v1/gerador/commits/":
                resposta = {"commits": {}, "erros": {}}
            elif caminho == "/api/v1/gerador/app/":
                try:
                    resposta = publicado(op.release)
                except Exception as exc:
                    anotar(f"GET {self.path} -> 502 ({exc!r})")
                    return self._responder(502, {"detail": f"O GitHub não entregou o link: {exc}"})
                anotar(f"GET {self.path} -> 200, link em {resposta['url'].split('/')[2]}")
                return self._responder(200, resposta)
            elif caminho == "/":
                return self._responder(200, {})
            else:
                anotar(f"GET {self.path} -> 404")
                return self._responder(404, {"detail": "O site de mentira não tem isso."})
            anotar(f"GET {self.path} -> 200 (quem pediu: {self.headers.get('User-Agent', '')})")
            self._responder(200, resposta)

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Pedido)
    with open(op.porta_em, "w", encoding="ascii") as f:
        f.write(str(servidor.server_address[1]))
    anotar(f"no ar na porta {servidor.server_address[1]}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
