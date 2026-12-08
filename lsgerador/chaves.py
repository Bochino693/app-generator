"""Chaves de criptografia derivadas da chave-mestra do site.

A ideia: o site tem UMA chave-mestra (GERADOR_CHAVE_CRIPTO, 64 hex). A
chave que de fato cifra o código de CADA máquina é DERIVADA dela, para
que máquinas diferentes tenham chaves diferentes (quem extrair a chave de
uma máquina não abre o código das outras). Nada disso é guardado: a chave
de cada máquina é sempre recalculada da chave-mestra, então a mestra
continua só na variável de ambiente do site.

Dois jeitos:
  - POOL: um conjunto de N chaves (derivadas da mestra + um índice). O PC
    compila os N motores uma vez; no dia a dia a montagem é instantânea e a
    chave troca de máquina para máquina (o índice vem do serial). Rápido.
  - ÚNICA: uma chave só daquela máquina (derivada da mestra + o serial). O
    motor é recompilado para cada máquina. Mais seguro, mais lento.

A derivação (HMAC-SHA256 com a mestra como segredo) é feita SÓ AQUI, no
Gerador: o site entrega a mestra (GET /api/v1/gerador/chave/) e não deriva
nada. O que é IDÊNTICO no site (core/gerador_apk.py) é a `digital_da_chave`
— a impressão curta que casa a chave com o template compilado, sem expor a
chave (o teste core/tests_gerador_cadeia.py confere as duas).
"""
from __future__ import annotations

import hashlib
import hmac

#: Quantas chaves no pool, se nada for configurado.
TAMANHO_POOL_PADRAO = 8


def digital_da_chave(chave: str) -> str:
    """Impressão digital curta da chave (16 hex). Igual no site."""
    if not chave:
        return ""
    return hashlib.sha256(("lazer-sport-gerador:" + chave.lower()).encode()).hexdigest()[:16]


def chave_valida(chave: str) -> bool:
    chave = (chave or "").lower()
    return len(chave) == 64 and all(c in "0123456789abcdef" for c in chave)


def normalizar_serial(serial: str) -> str:
    return (serial or "").strip().upper().replace("-", "").replace(" ", "")


def _derivar(mestra_hex: str, rotulo: str) -> str:
    """HMAC-SHA256(mestra, rótulo) -> 64 hex. Determinístico, nada guardado."""
    if not chave_valida(mestra_hex):
        raise ValueError("chave-mestra inválida (precisa de 64 hex)")
    return hmac.new(bytes.fromhex(mestra_hex.lower()), rotulo.encode("utf-8"), hashlib.sha256).hexdigest()


def chave_pool(mestra_hex: str, indice: int) -> str:
    """A chave do slot `indice` do pool."""
    return _derivar(mestra_hex, f"pool/{int(indice)}")


def chave_do_serial(mestra_hex: str, serial: str) -> str:
    """A chave única daquela máquina (derivada do serial)."""
    return _derivar(mestra_hex, f"serial/{normalizar_serial(serial)}")


def indice_pool(serial: str, tamanho: int) -> int:
    """Qual slot do pool o serial usa (determinístico)."""
    if tamanho <= 0:
        return 0
    bruto = hashlib.sha256(normalizar_serial(serial).encode()).digest()
    return int.from_bytes(bruto[:4], "big") % tamanho


def pool_de(mestra_hex: str, tamanho: int) -> list:
    """Lista [(índice, chave, digital)] das `tamanho` chaves do pool."""
    saida = []
    for j in range(max(0, int(tamanho))):
        chave = chave_pool(mestra_hex, j)
        saida.append((j, chave, digital_da_chave(chave)))
    return saida
