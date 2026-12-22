"""A foto da tela está mostrando a ATIVAÇÃO (o campo do serial) ou o jogo?

A trava pinta a tela inteira de uma cor só dela (a do _fundo, nos modelos Licenca_godot3.gd e
Licenca_godot4.gd). Pela parte da tela que tem exatamente essa cor dá para saber quem está na frente,
sem pôr sonda nenhuma no jogo: é o arquivo final, o mesmo que vai para a máquina.
"""
from __future__ import annotations

import base64
import io
import re
from pathlib import Path

MODELOS = Path(__file__).resolve().parents[2] / "lsgerador" / "modelos"
#: Com o teclado do Android aberto e o quadro na frente, ainda sobra bem mais fundo que isto.
MINIMO = 0.15


def cor_do_fundo() -> tuple:
    """A cor do fundo da trava (0 a 255), lida do modelo: se ela mudar lá, muda aqui."""
    cores = set()
    for nome in ("Licenca_godot3.gd", "Licenca_godot4.gd"):
        achado = re.search(r"fundo\.color = Color\(([\d., ]+)\)", (MODELOS / nome).read_text(encoding="utf-8"))
        cores.add(tuple(round(float(n) * 255) for n in achado.group(1).split(",")[:3]))
    assert len(cores) == 1, f"as duas travas têm fundos diferentes: {cores}"
    return cores.pop()


def parte_da_trava(imagem) -> float:
    """Que parte da tela (0 a 1) tem a cor do fundo da trava."""
    fundo = cor_do_fundo()
    pontos = list(imagem.convert("RGB").resize((160, 90), 0).getdata())   # (0 = sem misturar as cores vizinhas)
    return sum(all(abs(c - f) <= 2 for c, f in zip(ponto, fundo)) for ponto in pontos) / len(pontos)


def na_trava(imagem) -> bool:
    return parte_da_trava(imagem) >= MINIMO


def cores(imagem) -> int:
    """Quantas cores diferentes há na tela, de longe (tela vazia ou preta = 1 ou 2)."""
    return len(set(imagem.convert("RGB").resize((96, 54)).getdata()))


def miniatura(imagem, nome: str):
    """Põe a foto no registro, em texto: dá para ver a tela sem baixar nada."""
    pequena = imagem.convert("RGB")
    pequena.thumbnail((360, 360))
    dados = io.BytesIO()
    pequena.save(dados, "JPEG", quality=60)
    print(f"MINIATURA {nome}: {base64.b64encode(dados.getvalue()).decode()}", flush=True)
