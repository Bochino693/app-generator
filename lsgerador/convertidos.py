"""O código Java já convertido para o Android, guardado para a próxima montagem.

As peças Android de um jogo (USB do Arduino, câmera) e o quiosque passam pelo d8, o conversor do
Android SDK: de 5 a 20 segundos, em TODA montagem, para dar sempre o mesmo resultado. Aqui o
resultado fica guardado com o nome tirado do conteúdo de tudo que entrou nele (as classes, o d8, o
Android mínimo): mudou um byte do jogo, da biblioteca ou da ferramenta, o nome é outro e converte
de novo. Nada daqui é da máquina: nem serial, nem chave, nem o jogo.

Guardar é só para andar mais rápido: arquivo estragado, disco cheio ou pasta sem permissão nunca
param uma montagem -- converte de novo, como antes.
"""
from __future__ import annotations

import hashlib
import os
import zipfile
from pathlib import Path

#: Muda quando o que se guarda aqui mudar de forma (os guardados antigos deixam de servir).
_FORMATO = b"1"

#: Quantos resultados ficam no PC (os usados há mais tempo saem). Cada um tem poucos MB.
QUANTOS = 16


def nome_de(*entradas) -> str:
    """O nome do resultado: a impressão digital de tudo que entra na conversão (bytes ou texto), na ordem."""
    conta = hashlib.sha256(_FORMATO)
    for dados in entradas:
        dados = dados if isinstance(dados, (bytes, bytearray)) else str(dados).encode("utf-8")
        conta.update(len(dados).to_bytes(8, "big"))
        conta.update(dados)
    return conta.hexdigest()


def ler(pasta: Path, nome: str) -> list | None:
    """O que foi guardado com esse nome: [(arquivo, bytes)], na ordem. None = não tem, ou não está inteiro."""
    arquivo = Path(pasta) / f"{nome}.zip"
    try:
        with zipfile.ZipFile(arquivo) as zf:
            achados = [(i.filename, zf.read(i)) for i in zf.infolist()]     # (o zip confere cada um: CRC)
        os.utime(arquivo)
    except FileNotFoundError:
        return None
    except (OSError, zipfile.BadZipFile, ValueError, EOFError, NotImplementedError, RuntimeError):
        try:
            arquivo.unlink()
        except OSError:
            pass
        return None
    return achados or None


def guardar(pasta: Path, nome: str, arquivos: list) -> None:
    """Guarda [(arquivo, bytes)] para a próxima vez, se der (e tira os que não são usados há mais tempo)."""
    pasta = Path(pasta)
    parte = pasta / f"{nome}.{os.getpid()}.parte"
    try:
        pasta.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(parte, "w", zipfile.ZIP_STORED) as zf:
            for qual, dados in arquivos:
                zf.writestr(qual, dados)
        os.replace(parte, pasta / f"{nome}.zip")
        guardados = sorted(pasta.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        for velho in guardados[QUANTOS:]:
            velho.unlink()
    except OSError:
        pass
    finally:
        try:
            parte.unlink(missing_ok=True)
        except OSError:
            pass
