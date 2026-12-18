"""Conversa com o site (API do Gerador: core/api/gerador_views.py)."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from . import VERSAO
from .util import USER_AGENT


class ErroSite(Exception):
    def __init__(self, mensagem, status=0):
        super().__init__(mensagem)
        self.status = status


class SemInternet(ErroSite):
    """Não deu para falar com o site (internet caiu, site fora do ar, DNS...).

    É diferente de login expirado (401): aqui NÃO se apaga o login — é só
    esperar a internet voltar e tentar de novo.
    """


def _versao_tupla(v: str):
    partes = []
    for p in (v or "0").split("."):
        try:
            partes.append(int(p))
        except ValueError:
            partes.append(0)
    return tuple(partes + [0] * (3 - len(partes)))


def versao_ok(minima: str, atual: str = VERSAO) -> bool:
    return _versao_tupla(atual) >= _versao_tupla(minima)


class Site:
    def __init__(self, base: str, token: str = "", abrir=None, timeout: float = 30.0):
        self.base = base.rstrip("/")
        self.token = token
        self._abrir = abrir or urllib.request.urlopen
        self.timeout = timeout

    def _req(self, metodo: str, caminho: str, dados=None, params=None, com_token: bool = True):
        url = f"{self.base}/api/v1/{caminho.lstrip('/')}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        corpo = json.dumps(dados).encode("utf-8") if dados is not None else None
        cab = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if corpo is not None:
            cab["Content-Type"] = "application/json"
        if com_token and self.token:
            cab["Authorization"] = f"Token {self.token}"
        req = urllib.request.Request(url, data=corpo, headers=cab, method=metodo)
        try:
            with self._abrir(req, timeout=self.timeout) as resp:
                texto = resp.read().decode("utf-8") or "{}"
                return json.loads(texto)
        except urllib.error.HTTPError as exc:
            try:
                detalhe = json.loads(exc.read().decode("utf-8")).get("detail", "")
            except Exception:
                detalhe = ""
            if exc.code == 401:
                detalhe = detalhe or "Login expirado ou inválido. Entre de novo."
            raise ErroSite(detalhe or f"O site respondeu erro {exc.code}.", exc.code) from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            motivo = getattr(exc, "reason", exc)
            raise SemInternet(f"Sem internet (não falei com o site: {motivo}). "
                              "Confira a conexão e tente de novo.") from exc
        except ValueError as exc:
            raise ErroSite("O site respondeu algo que não é JSON (endereço errado?).") from exc

    def alcancavel(self, timeout: float = 5.0) -> bool:
        """Dá para falar com o site agora? (não checa login — só se a rede responde)."""
        req = urllib.request.Request(self.base + "/", headers={"User-Agent": USER_AGENT}, method="HEAD")
        try:
            with self._abrir(req, timeout=timeout):
                return True
        except urllib.error.HTTPError:
            return True  # respondeu (mesmo um 4xx/5xx) => a internet e o site estão de pé
        except Exception:
            return False

    # ---- login ----
    def entrar(self, login: str, senha: str) -> str:
        r = self._req("POST", "auth/login/", {"login": login, "senha": senha}, com_token=False)
        token = r.get("token", "")
        if not token:
            raise ErroSite("O site não devolveu o token de acesso.")
        self.token = token
        return token

    def sair(self):
        try:
            self._req("POST", "auth/logout/", {})
        finally:
            self.token = ""

    # ---- gerador ----
    def eu(self, na_hora: bool = False) -> dict:
        """Quem está logado e o que o site tem pronto (inclusive a versão publicada do Gerador).

        `na_hora` é o botão "Conferir agora": o site não responde a versão de
        memória, pergunta de novo ao GitHub antes de responder.
        """
        return self._req("GET", "gerador/eu/", params={"atualizar": "1"} if na_hora else None)

    def jogos(self) -> list:
        return self._req("GET", "gerador/jogos/").get("jogos", [])

    def criar_licenca(self, jogo: str, estabelecimento: str, apelido: str = "") -> dict:
        return self._req("POST", "gerador/licencas/", {"jogo": jogo, "estabelecimento": estabelecimento, "apelido": apelido})

    def buscar_licenca(self, texto: str) -> dict:
        return self._req("GET", "gerador/licencas/buscar/", params={"q": texto.strip()})

    def listar_licencas(self, jogo: str = "", q: str = "", limite: int = 300) -> dict:
        params = {"limite": limite}
        if jogo:
            params["jogo"] = jogo
        if q:
            params["q"] = q
        return self._req("GET", "gerador/licencas/", params=params)

    def fonte(self, variante_id: str) -> dict:
        return self._req("POST", "gerador/fonte/", {"variante": variante_id})

    def commits(self) -> dict:
        """O commit atual de TODAS as versões, numa pergunta só: {"commits": {id: sha}, "erros": {id: motivo}}."""
        return self._req("GET", "gerador/commits/")

    def app(self) -> dict:
        """A versão publicada do próprio Gerador e um link temporário do .exe:
        {"versao", "arquivo", "tamanho", "sha256", "url", "publicado_em"}."""
        return self._req("GET", "gerador/app/")

    def motor(self, arquivo: str) -> dict:
        """Um link temporário de um MOTOR PRONTO (motores.py): {"arquivo", "url", "tamanho", "sha256"}.

        Vale também com o repositório do Gerador privado. Site que ainda não conhece o pedido
        responde 404: quem chama cai no endereço público."""
        return self._req("GET", "gerador/motor/", params={"arquivo": arquivo})

    def chave(self) -> dict:
        return self._req("GET", "gerador/chave/")

    def registrar_apk(self, dados: dict) -> dict:
        return self._req("POST", "gerador/apks/", dados)
