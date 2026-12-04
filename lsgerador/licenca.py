"""O serial dentro do jogo: o MESMO cálculo do autoload/Licenca.gd dos jogos.

No jogo (Licenca.gd):
    _normaliza(serial) = serial.strip_edges().to_upper().replace("-", "").replace(" ", "")
    _hash_de(serial)   = SHA-256 de (sal + ":" + _normaliza(serial)) em UTF-8, hex minúsculo

O arquivo res://licenca_local.gd leva só o HASH e o SAL (16 bytes aleatórios
em hex, novo a cada montagem); o serial em si nunca entra no jogo. É o
mesmo arquivo que o tools\\preparar_licenca.ps1 dos jogos escreve.
"""
from __future__ import annotations

import hashlib
import re
import secrets

from .util import ErroGerador

_SERIAL = re.compile(r"^[A-Z0-9]{16}$")
MARCA_PLACEHOLDER = "COLE_"


def normalizar(serial: str) -> str:
    return (serial or "").strip().upper().replace("-", "").replace(" ", "")


def validar(serial: str) -> str:
    """O serial normalizado, ou erro claro se não tem cara de serial."""
    norm = normalizar(serial)
    if not _SERIAL.match(norm):
        raise ErroGerador("Serial inválido: são 16 letras/números (ex.: ABCD-EFGH-JKLM-NPQR).")
    return norm


def novo_sal() -> str:
    return secrets.token_hex(16)


def hash_serial(serial: str, sal: str) -> str:
    return hashlib.sha256((sal + ":" + normalizar(serial)).encode("utf-8")).hexdigest()


def conteudo_licenca_local(motor: str, hash_hex: str, sal: str) -> str:
    """O res://licenca_local.gd preenchido (Godot 3 = Reference, Godot 4 = RefCounted)."""
    if not re.fullmatch(r"[0-9a-f]{64}", hash_hex) or not re.fullmatch(r"[0-9a-f]{32}", sal):
        raise ValueError("hash/sal em formato inesperado")
    base = "Reference" if motor.startswith("3.") else "RefCounted"
    return (
        f"extends {base}\n"
        f'func hash_serial() -> String: return "{hash_hex}"\n'
        f'func salt() -> String: return "{sal}"\n'
    )


def eh_placeholder(texto: str) -> bool:
    return MARCA_PLACEHOLDER in texto
