"""Um site de mentira INTEIRO: o Gerador de verdade entra, sincroniza e gera os jogos de verdade nele.

Responde tudo que o Gerador pede (core/api/gerador_views.py), com o catálogo real (catalogo.json) e o
código real de cada jogo no GitHub. De mentira aqui só há o login, os seriais e a CHAVE (de teste).
O download dos jogos sai do mesmo endereço que o site de verdade dá.

Uso:  python site_dos_jogos.py --porta-em ARQ --registro ARQ [--versao 2.1.8]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

AQUI = Path(__file__).resolve().parent
CATALOGO = json.loads((AQUI / "catalogo.json").read_text(encoding="utf-8"))
CHAVE = hashlib.sha256(b"chave de TESTE do gerador (nao protege nada)").hexdigest()
LETRAS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_trava = threading.Lock()


def variantes() -> dict:
    return {v["id"]: {**v, "jogo": j["slug"]} for j in CATALOGO for v in j["variantes"]}


def commit_atual(repo: str, ref: str) -> str:
    saida = subprocess.run(["git", "ls-remote", f"https://github.com/{repo}", f"refs/heads/{ref}"],
                           capture_output=True, text=True, timeout=60, check=True).stdout
    return re.match(r"[0-9a-f]{40}", saida).group(0)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--porta-em", required=True)
    p.add_argument("--registro", required=True)
    p.add_argument("--versao", default="")
    op = p.parse_args()

    def anotar(texto: str):
        with _trava, open(op.registro, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')}  {texto}\n")

    todas = variantes()
    shas = {}
    for v in todas.values():
        par = (v["repo"], v["ref"])
        if par not in shas:
            shas[par] = commit_atual(*par)
    licencas = []

    def nova_licenca(jogo, estabelecimento, apelido):
        titulo = next(j["titulo"] for j in CATALOGO if j["slug"] == jogo)
        with _trava:
            serial = "-".join("".join(random.choice(LETRAS) for _ in range(4)) for _ in range(4))
            lic = {"id": len(licencas) + 1, "serial": serial, "numero_maquina": 101 + len(licencas), "jogo": jogo,
                   "jogo_titulo": titulo, "estabelecimento": estabelecimento, "apelido": apelido, "ativo": True}
            licencas.append(lic)
        return lic

    class Pedido(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _responder(self, status, dados):
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)
            anotar(f"{self.command} {self.path} -> {status}")

        def do_HEAD(self):
            self._responder(200, {})

        def _corpo(self):
            bruto = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            return json.loads(bruto.decode("utf-8") or "{}")

        def _tem_login(self):
            if (self.headers.get("Authorization") or "") == "Token teste":
                return True
            self._responder(401, {"detail": "Sem login."})
            return False

        def do_POST(self):
            caminho, d = urlsplit(self.path).path.replace("/api/v1/", ""), self._corpo()
            if caminho == "auth/login/":
                certo = d.get("login") == "teste" and d.get("senha") == "teste"
                return self._responder(200, {"token": "teste"}) if certo else self._responder(
                    400, {"detail": "Usuário ou senha incorretos."})
            if not self._tem_login():
                return None
            if caminho == "gerador/fonte/":
                v = todas.get(d.get("variante"))
                if v is None:
                    return self._responder(400, {"detail": "Variante desconhecida."})
                sha = shas[(v["repo"], v["ref"])]
                return self._responder(200, {"repo": v["repo"], "ref": v["ref"], "sha": sha, "pasta": v["pasta"],
                                             "url": f"https://codeload.github.com/{v['repo']}/zip/{sha}"})
            if caminho == "gerador/licencas/":
                return self._responder(201, nova_licenca(d["jogo"], d["estabelecimento"], d.get("apelido", "")))
            if caminho == "gerador/apks/":
                anotar("REGISTRADO: " + json.dumps(d, ensure_ascii=False))
                return self._responder(201, {"id": 1})
            if caminho == "auth/logout/":
                return self._responder(200, {})
            return self._responder(404, {"detail": "O site de teste não tem isso."})

        def do_GET(self):
            partes = urlsplit(self.path)
            caminho, q = partes.path.replace("/api/v1/", ""), parse_qs(partes.query)
            if caminho == "/":
                return self._responder(200, {})
            if not self._tem_login():
                return None
            if caminho == "gerador/eu/":
                return self._responder(200, {
                    "usuario": "teste", "nome": "Teste de geração", "superusuario": True, "chave_configurada": True,
                    "digital_chave": hashlib.sha256(bytes.fromhex(CHAVE)).hexdigest()[:16], "github_configurado": True,
                    "versao_minima_app": "2.1.1", "versao_app": op.versao, "link_app": "https://example.invalid/",
                    "motores": ["3.6", "4.6.1"]})
            if caminho == "gerador/jogos/":
                return self._responder(200, {"jogos": CATALOGO})
            if caminho == "gerador/commits/":
                return self._responder(200, {"commits": {i: shas[(v["repo"], v["ref"])] for i, v in todas.items()},
                                             "erros": {}})
            if caminho == "gerador/chave/":
                return self._responder(200, {"chave": CHAVE})
            if caminho == "gerador/licencas/buscar/":
                texto = (q.get("q") or [""])[0]
                achou = next((x for x in licencas if texto in (str(x["numero_maquina"]), x["serial"])), None)
                return self._responder(200, achou) if achou else self._responder(404, {"detail": "Nenhuma máquina."})
            if caminho == "gerador/licencas/":
                return self._responder(200, {"licencas": licencas, "total": len(licencas), "mostrando": len(licencas)})
            return self._responder(404, {"detail": "O site de teste não tem isso."})   # inclusive gerador/motor/

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Pedido)
    pronto = Path(op.porta_em)
    pronto.with_suffix(".tmp").write_text(str(servidor.server_address[1]), encoding="ascii")
    os.replace(pronto.with_suffix(".tmp"), pronto)
    anotar(f"no ar na porta {servidor.server_address[1]}: {len(CATALOGO)} jogos, {len(todas)} versões")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
