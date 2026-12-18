"""Escreve em lsgerador/motores.py os MOTORES PRONTOS que a validação real fez.

A validação real (workflow "Validar compilação real", com motor_pronto = fazer)
compila cada motor com a chave de lugar e escreve no log dela uma linha

    MOTOR PRONTO: {"motor": "3.6", "plataforma": "android", "arquivo": "...", "sha256": "...", "tamanho": 123}

Este programa lê essas linhas (dos logs dos trabalhos, ou dos .json que vão no
artefato "motor-pronto-…") e regrava o bloco PRONTOS do programa. O Gerador só
aceita o arquivo que confere com o que fica escrito ali.

Uso:
  python ferramentas_dev/fixar_motores.py LOG_OU_JSON [LOG_OU_JSON ...]      (ou os logs pela entrada padrão)
  python ferramentas_dev/fixar_motores.py --conferir PASTA    confere os arquivos de PASTA com o que está fixado
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from lsgerador import motores  # noqa: E402

ARQUIVO = RAIZ / "lsgerador" / "motores.py"
COMECO = "# --- motores fixados (escrito por ferramentas_dev/fixar_motores.py) ---\n"
FIM = "# --- fim dos motores fixados ---\n"
ORDEM = [("3.6", "android"), ("3.6", "windows"), ("4.6.1", "android"), ("4.6.1", "windows")]


def ficha_valida(ficha: dict) -> bool:
    try:
        par = (ficha["motor"], ficha["plataforma"])
        return (par in ORDEM and re.fullmatch(r"[0-9a-f]{64}", ficha["sha256"]) is not None
                and int(ficha["tamanho"]) > 1_000_000
                and ficha["arquivo"] == motores.nome_publicado(par[0], par[1], ficha["sha256"]))
    except (KeyError, TypeError, ValueError):
        return False


def fichas_do_texto(texto: str) -> list:
    """As fichas que aparecem num log (linhas "MOTOR PRONTO: {...}") ou num .json de artefato."""
    achadas = []
    for bruto in re.findall(r"MOTOR PRONTO: (\{[^\n]*\})", texto):
        try:
            achadas.append(json.loads(bruto))
        except ValueError:
            pass
    if not achadas:
        try:
            unico = json.loads(texto)
            achadas = [unico] if isinstance(unico, dict) else []
        except ValueError:
            pass
    return achadas


def bloco(prontos: dict) -> str:
    linhas = [COMECO, "PRONTOS = {\n"]
    for par in ORDEM:
        ficha = prontos.get(par)
        if not ficha:
            continue
        linhas.append(f'    ("{par[0]}", "{par[1]}"): {{\n'
                      f'        "arquivo": "{ficha["arquivo"]}",\n'
                      f'        "sha256": "{ficha["sha256"]}",\n'
                      f'        "tamanho": {int(ficha["tamanho"])},\n'
                      f'    }},\n')
    linhas += ["}\n", FIM]
    return "".join(linhas)


def gravar(prontos: dict, arquivo: Path = ARQUIVO) -> None:
    texto = arquivo.read_text(encoding="utf-8")
    inicio, fim = texto.index(COMECO), texto.index(FIM) + len(FIM)
    arquivo.write_text(texto[:inicio] + bloco(prontos) + texto[fim:], encoding="utf-8", newline="\n")


def conferir(pasta: Path) -> int:
    """Os arquivos de `pasta` são exatamente os que o programa traz fixados? (é o que a publicação exige)"""
    if not motores.PRONTOS:
        print("FALHOU: o programa não traz nenhum motor fixado (lsgerador/motores.py, PRONTOS)")
        return 1
    ruins = 0
    for par in ORDEM:
        ficha = motores.publicado(*par)
        if ficha is None:
            print(f"   Godot {par[0]} {par[1]}: sem motor fixado (o Gerador compila no PC)")
            continue
        achados = list(pasta.rglob(ficha["arquivo"]))
        if not achados:
            print(f"FALHOU: Godot {par[0]} {par[1]}: {ficha['arquivo']} não está em {pasta}")
            ruins += 1
            continue
        arquivo = achados[0]
        resumo = hashlib.sha256()
        with open(arquivo, "rb") as f:
            for pedaco in iter(lambda: f.read(1 << 20), b""):
                resumo.update(pedaco)
        certo = resumo.hexdigest() == ficha["sha256"] and arquivo.stat().st_size == int(ficha["tamanho"])
        print(f"{'   ' if certo else 'FALHOU: '}Godot {par[0]} {par[1]}: {arquivo.name}, "
              f"{arquivo.stat().st_size / 1e6:.1f} MB, sha256 {'confere' if certo else 'NÃO confere'}")
        ruins += 0 if certo else 1
    return 1 if ruins else 0


def main(args: list) -> int:
    if args[:1] == ["--conferir"]:
        return conferir(Path(args[1]))
    textos = [Path(a).read_text(encoding="utf-8", errors="replace") for a in args] or [sys.stdin.read()]
    prontos = dict(motores.PRONTOS)
    novas = 0
    for texto in textos:
        for ficha in fichas_do_texto(texto):
            if not ficha_valida(ficha):
                print(f"FALHOU: ficha que não confere com as regras do programa: {ficha}")
                return 1
            prontos[(ficha["motor"], ficha["plataforma"])] = {
                "arquivo": ficha["arquivo"], "sha256": ficha["sha256"], "tamanho": int(ficha["tamanho"])}
            novas += 1
    if not novas:
        print("FALHOU: nenhuma linha “MOTOR PRONTO: {...}” no que foi lido")
        return 1
    gravar(prontos)
    for par in ORDEM:
        if par in prontos:
            print(f"   Godot {par[0]} {par[1]}: {prontos[par]['arquivo']} ({prontos[par]['tamanho'] / 1e6:.1f} MB)")
    print(f"gravado em {ARQUIVO.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
