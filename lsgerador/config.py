"""Onde o Gerador guarda as coisas dele e as preferências (config.json).

Tudo fica numa pasta CURTA e sem acento (C:\\LazerSport\\gerador), porque o
Godot, o NDK e o Gradle se perdem com caminho longo, com espaço ou com
acento (o nome do usuário do Windows costuma ter). Se não der para criar
lá, usa a pasta do usuário.
"""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

SITE_PADRAO = "https://www.lazersport.com.br"


def _pode_escrever(pasta: Path) -> bool:
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        teste = pasta / ".teste_escrita"
        teste.write_text("ok", encoding="utf-8")
        teste.unlink()
        return True
    except OSError:
        return False


def pasta_raiz() -> Path:
    """A pasta do Gerador (LSGERADOR_RAIZ manda, para testes e casos especiais)."""
    escolhida = os.environ.get("LSGERADOR_RAIZ", "").strip()
    if escolhida:
        raiz = Path(escolhida)
        raiz.mkdir(parents=True, exist_ok=True)
        return raiz
    candidatas = []
    if os.name == "nt":
        candidatas.append(Path(os.environ.get("SystemDrive", "C:") + "\\") / "LazerSport" / "gerador")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidatas.append(Path(local) / "LazerSport" / "gerador")
    candidatas.append(Path.home() / ".lazersport-gerador")
    for pasta in candidatas:
        if _pode_escrever(pasta):
            return pasta
    raise OSError("Não consegui criar a pasta do Gerador em nenhum lugar.")


def caminho_problematico(caminho: Path) -> str:
    """Explica se o caminho tem algo que o Godot/NDK/Gradle não aguentam ("" se está bom)."""
    texto = str(caminho)
    if " " in texto:
        return "tem espaço"
    if not texto.isascii():
        return "tem acento ou caractere especial"
    if len(texto) > 60:
        return "tem o caminho comprido demais"
    return ""


class Pastas:
    """Os caminhos de tudo dentro da pasta do Gerador."""

    def __init__(self, raiz: Path):
        self.raiz = Path(raiz)
        self.ferramentas = self.raiz / "ferramentas"
        self.templates = self.raiz / "templates"
        self.fontes = self.raiz / "fontes"          # zips baixados do GitHub (cache)
        self.obras = self.raiz / "obras"            # o código extraído, por commit
        self.compilacao = self.raiz / "compilacao"  # código do Godot para compilar os templates
        self.downloads = self.raiz / "downloads"
        self.logs = self.raiz / "logs"
        self.historico = self.raiz / "historico.csv"
        self.config = self.raiz / "config.json"

    def criar(self):
        for p in (self.ferramentas, self.templates, self.fontes, self.obras, self.compilacao, self.downloads, self.logs):
            p.mkdir(parents=True, exist_ok=True)
        return self


def saida_padrao() -> Path:
    """Onde os APK/EXE prontos vão parar, se o usuário não escolher outra."""
    docs = Path.home() / "Documents"
    if not docs.exists():
        docs = Path.home()
    return docs / "Jogos Lazer Sport"


class Config:
    """Preferências salvas em config.json (token do site, pasta de saída, senha da chave de assinatura)."""

    CAMPOS = {
        "site": SITE_PADRAO,
        "usuario": "",
        "token": "",
        "pasta_saida": "",
        "senha_assinatura": "",
        "ultimo_jogo": "",
        "ultima_variante": "",
        "ultimo_estabelecimento": "",
        "tamanho_pool": 8,          # quantas chaves no pool de criptografia
        "modo_chave": "pool",       # "pool" (rápido) ou "unica" (recompila por máquina)
        "cache_eu": {},             # última conta vista (pro app abrir offline)
        "cache_jogos": [],          # últimos jogos vistos (pro app abrir offline)
    }

    def __init__(self, arquivo: Path):
        self.arquivo = Path(arquivo)
        self.dados = dict(self.CAMPOS)
        if self.arquivo.exists():
            try:
                self.dados.update(json.loads(self.arquivo.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass

    def __getitem__(self, chave):
        return self.dados.get(chave, self.CAMPOS.get(chave, ""))

    def __setitem__(self, chave, valor):
        self.dados[chave] = valor

    def salvar(self):
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.dados, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.arquivo)

    def senha_da_assinatura(self) -> str:
        """Senha da chave que assina os APKs deste PC (criada na 1ª vez)."""
        if not self["senha_assinatura"]:
            self["senha_assinatura"] = secrets.token_urlsafe(18)
            self.salvar()
        return self["senha_assinatura"]

    def pasta_de_saida(self) -> Path:
        return Path(self["pasta_saida"]) if self["pasta_saida"] else saida_padrao()
