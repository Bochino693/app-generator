"""OPENGL POR SOFTWARE: o Godot 3.6 monta também em PC que não tem OpenGL.

O editor do Godot 3.6 só abre com OpenGL. Num PC sem ele -- Área de Trabalho Remota, máquina virtual,
driver genérico do Windows -- o Godot mostra uma caixa de aviso e fica esperando um clique: até a 2.1.8
a montagem parecia "pensar" para sempre, em TODO jogo do Godot 3.6.

Há também driver de vídeo velho que derruba o Godot assim que ele abre: o remédio é o mesmo.
Aqui o Gerador percebe isso, baixa uma vez o Mesa (um OpenGL que desenha pelo processador), põe a
opengl32.dll dele na pasta do Godot DO GERADOR e monta de novo. O Windows não é mexido: a DLL vale só
para aquele Godot. O pacote é feito por ferramentas_dev/opengl_por_software.py, e o que está dentro
dele é conferido pelo sha256 fixado em modelos/opengl.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path

from .trava import pasta_modelos
from .util import ErroGerador, baixar, tamanho_legivel, trocar_de_lugar


def ficha() -> dict:
    return json.loads((pasta_modelos() / "opengl.json").read_text(encoding="utf-8"))


def _confere(arquivo: Path, sha256: str) -> bool:
    try:
        return hashlib.sha256(arquivo.read_bytes()).hexdigest() == sha256
    except OSError:
        return False


def serve(motor: str) -> bool:
    """Só no Windows e no Godot 3 (o 4 monta sem vídeo nenhum)."""
    return os.name == "nt" and motor.startswith("3.")


def quebrou(codigo: int) -> bool:
    """O programa foi derrubado pelo Windows (0xC0000005 e parecidos)? No Godot é quase sempre o driver de vídeo."""
    return (codigo & 0xFFFFFFFF) >= 0xC0000000


def ligado(pasta_godot: Path) -> bool:
    """O Godot desta pasta já usa o OpenGL por software?"""
    return all((Path(pasta_godot) / nome).is_file() for nome in ficha()["dentro"])


def ambiente(pasta_godot: Path, env: dict) -> dict:
    """O ambiente para rodar o Godot desta pasta."""
    if ligado(pasta_godot):
        env = {**env, "GALLIUM_DRIVER": "llvmpipe"}     # pelo processador, sem procurar placa nenhuma
    return env


def ligar(fer, pasta_godot: Path, site=None, baixar_fn=baixar) -> None:
    """Põe o OpenGL por software na pasta do Godot (baixa na primeira vez)."""
    info = ficha()
    pacote = fer.base / "motores" / info["arquivo"]
    if not zipfile.is_zipfile(pacote):
        etapa = f"Baixando um OpenGL por software ({tamanho_legivel(int(info['tamanho']))}, uma vez só)"
        fer.log(etapa + "...")
        pacote.parent.mkdir(parents=True, exist_ok=True)
        temporario = pacote.with_name(pacote.name + ".baixando")
        falha = None
        for url in _enderecos(info["arquivo"], site):
            try:
                temporario.unlink(missing_ok=True)
                baixar_fn(url, temporario, progresso=fer._prog(etapa), cancelar=fer.cancelar,
                          limite=int(info["tamanho"]) * 2)
                trocar_de_lugar(temporario, pacote)
                falha = None
                break
            except ErroGerador as exc:
                falha = exc
        if falha is not None:
            temporario.unlink(missing_ok=True)
            raise ErroGerador("O vídeo deste PC não serve para o Godot 3.6 (precisa de OpenGL) e não consegui baixar o "
                              f"substituto por software: {falha} Confira a internet e gere de novo. (Também resolve: "
                              "atualizar o driver de vídeo, ou abrir o Gerador direto no PC, sem acesso remoto.)")
    try:
        with zipfile.ZipFile(pacote) as z:
            for nome, sha256 in info["dentro"].items():
                destino = Path(pasta_godot) / nome
                if _confere(destino, sha256):
                    continue
                dados = z.read(nome)
                if hashlib.sha256(dados).hexdigest() != sha256:
                    raise zipfile.BadZipFile(f"{nome} não é o arquivo conferido")
                temporario = destino.with_name(nome + ".novo")
                temporario.write_bytes(dados)
                trocar_de_lugar(temporario, destino)
    except (zipfile.BadZipFile, KeyError) as exc:
        pacote.unlink(missing_ok=True)
        raise ErroGerador(f"O OpenGL por software que veio não é o que este programa espera ({exc}). Não vou usá-lo. "
                          "Gere de novo; se repetir, mande o log da pasta “logs”.") from None
    except OSError as exc:
        raise ErroGerador(f"Não consegui pôr o OpenGL por software na pasta do Godot ({exc}). O antivírus pode estar "
                          "segurando a pasta C:\\LazerSport\\gerador: libere-a e gere de novo.") from exc
    fer.log("OpenGL por software pronto: o Godot deste Gerador passa a usar ele (o Windows não foi mexido).")


def _enderecos(arquivo: str, site) -> list:
    from .motores import _enderecos as do_motor     # o mesmo caminho: o link do site e o endereço público
    return do_motor({"arquivo": arquivo}, site)
