"""O que o GeradorLazerSport.exe desempacota A CADA ABERTURA (o build confere com isto).

O .exe é um arquivo só: toda vez que abre, ele grava tudo o que traz dentro numa pasta temporária e
só então começa. Cada arquivo a mais é tempo a mais para abrir -- e o antivírus olha um por um. Em
18/12 o programa levava 1.046 arquivos, 926 deles do Tcl/Tk, que só servia a uma caixa reserva de
"escolher pasta". Esta conferência não deixa esse peso voltar sem alguém ver.

Uso:  python ferramentas_dev/conteudo_do_exe.py CAMINHO.exe [--maximo N] [--sem PEDACO ...]
      Sai com erro se o .exe grava mais de N arquivos, ou se algum nome contém um PEDACO proibido.
"""
from __future__ import annotations

import argparse
import struct
import sys
from collections import Counter

_MARCA = b"MEI\014\013\012\013\016"      # o fim do pacote que o PyInstaller cola no .exe
_RODAPE = "!8sIIii64s"
_ITEM = "!iIIIBc"
#: Os tipos de item que viram arquivo no disco ao abrir (biblioteca e dado); o resto fica na memória.
_NO_DISCO = ("b", "x")


class ExeEstranho(Exception):
    pass


def itens(dados: bytes) -> list:
    """[(nome, tamanho desempacotado, tipo)] de tudo o que o .exe traz."""
    onde = dados.rfind(_MARCA)
    if onde < 0:
        raise ExeEstranho("não achei o pacote do programa dentro do arquivo (não é um .exe do Gerador?)")
    try:
        _, tamanho, indice_em, indice_tam, _, _ = struct.unpack_from(_RODAPE, dados, onde)
    except struct.error as exc:
        raise ExeEstranho("o fim do pacote veio cortado") from exc
    inicio = onde + struct.calcsize(_RODAPE) - tamanho
    indice = dados[inicio + indice_em: inicio + indice_em + indice_tam]
    if inicio < 0 or len(indice) != indice_tam:
        raise ExeEstranho("o índice do pacote não está onde o fim diz que está")
    achados, i, fixo = [], 0, struct.calcsize(_ITEM)
    while i < len(indice):
        try:
            total, _, _, cheio, _, tipo = struct.unpack_from(_ITEM, indice, i)
        except struct.error as exc:
            raise ExeEstranho("o índice do pacote veio cortado") from exc
        if total <= fixo:
            raise ExeEstranho("item de tamanho impossível no índice do pacote")
        nome = indice[i + fixo: i + total].rstrip(b"\0").decode("utf-8", "replace").replace("\\", "/")
        achados.append((nome, cheio, tipo.decode("latin-1")))
        i += total
    return achados


def no_disco(todos: list) -> list:
    return [(nome, tamanho) for nome, tamanho, tipo in todos if tipo in _NO_DISCO]


def resumo(gravados: list, quantos: int = 12) -> list:
    """Os maiores grupos (a primeira pasta do nome), para o log do build."""
    arquivos, peso = Counter(), Counter()
    for nome, tamanho in gravados:
        grupo = nome.split("/", 1)[0]
        arquivos[grupo] += 1
        peso[grupo] += tamanho
    return [f"  {peso[g] / 1e6:6.2f} MB  {arquivos[g]:4d} arq  {g}" for g, _ in peso.most_common(quantos)]


def problemas(gravados: list, maximo: int = 0, proibidos=()) -> list:
    achados = []
    if maximo and len(gravados) > maximo:
        achados.append(f"o .exe grava {len(gravados)} arquivos a cada abertura; o combinado é no máximo {maximo}")
    for pedaco in proibidos:
        com = [nome for nome, _ in gravados if pedaco.lower() in nome.lower()]
        if com:
            achados.append(f"o .exe voltou a levar “{pedaco}”: {len(com)} arquivos (ex.: {com[0]})")
    return achados


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("exe")
    p.add_argument("--maximo", type=int, default=0)
    p.add_argument("--sem", action="append", default=[])
    op = p.parse_args(argv)
    try:
        with open(op.exe, "rb") as f:
            gravados = no_disco(itens(f.read()))
    except (OSError, ExeEstranho) as exc:
        print(f"Não consegui olhar dentro de {op.exe}: {exc}", file=sys.stderr)
        return 2
    print(f"A cada abertura o programa desempacota {len(gravados)} arquivos "
          f"({sum(t for _, t in gravados) / 1e6:.1f} MB). Os maiores grupos:")
    print("\n".join(resumo(gravados)))
    ruins = problemas(gravados, op.maximo, op.sem)
    for ruim in ruins:
        print("ERRO: " + ruim, file=sys.stderr)
    return 1 if ruins else 0


if __name__ == "__main__":
    sys.exit(main())
