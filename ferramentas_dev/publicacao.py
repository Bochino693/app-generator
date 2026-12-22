"""O que o Gerador baixa sozinho da release "motores": junta o que falta publicar e confere o que está no ar.

São três tipos de arquivo, todos com o sha256 fixado no programa: os motores do Godot (motores.py), as
bibliotecas do Android que os jogos usam (modelos/bibliotecas.json; a cópia vale se o endereço original
sair do ar) e o OpenGL por software (modelos/opengl.json).

  python ferramentas_dev/publicacao.py juntar PASTA_DOS_MOTORES SAIDA < nomes_que_ja_estao_na_release
  python ferramentas_dev/publicacao.py no-ar          baixa cada um do endereço público e confere
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from lsgerador import motores, opengl  # noqa: E402


def bibliotecas() -> list:
    return list(json.loads((RAIZ / "lsgerador/modelos/bibliotecas.json").read_text(encoding="utf-8")).values())


def _sha256(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def _baixar(url: str) -> bytes:
    for tentativa in range(5):
        try:
            with urllib.request.urlopen(url, timeout=120) as resposta:
                return resposta.read()
        except OSError as exc:
            print(f"   (tentativa {tentativa + 1}: {exc})")
            time.sleep(10)
    return b""


def juntar(pasta: Path, saida: Path, ja: set) -> int:
    saida.mkdir(parents=True, exist_ok=True)
    ruins = 0

    def falhou(texto):
        nonlocal ruins
        ruins += 1
        print("FALHOU: " + texto)

    for par, ficha in motores.PRONTOS.items():
        nome = ficha["arquivo"]
        if nome in ja:
            print(f"   {nome}: já está na release")
            continue
        achado = next(iter(pasta.rglob(nome)), None)
        if achado is None:
            falhou(f"{nome} ({par}) não está na release nem na execução escolhida")
        elif _sha256(achado.read_bytes()) != ficha["sha256"]:
            falhou(f"{nome}: sha256 não confere")
        else:
            shutil.copyfile(achado, saida / nome)
            print(f"   {nome}: confere, vai ser publicado")
    for ficha in bibliotecas():
        nome = ficha["arquivo"]
        if nome in ja:
            print(f"   {nome}: já está na release")
            continue
        dados = _baixar(ficha["url"])
        if _sha256(dados) != ficha["sha256"]:
            falhou(f"{nome}: o que veio de {ficha['url']} não confere")
        else:
            (saida / nome).write_bytes(dados)
            print(f"   {nome}: confere, vai ser publicado")
    if opengl.ficha()["arquivo"] in ja:
        print(f"   {opengl.ficha()['arquivo']}: já está na release")
    elif subprocess.run([sys.executable, str(RAIZ / "ferramentas_dev/opengl_por_software.py"), str(saida)]).returncode:
        falhou("o OpenGL por software não confere com o fixado")
    return 1 if ruins else 0


def no_ar() -> int:
    ruins = 0
    for ficha in [*motores.PRONTOS.values(), *bibliotecas(), opengl.ficha()]:
        nome = ficha["arquivo"]
        dados = _baixar(motores.ENDERECO.format(tag=motores.TAG, arquivo=nome))
        if "dentro" in ficha:
            try:
                with zipfile.ZipFile(io.BytesIO(dados)) as z:
                    certo = all(_sha256(z.read(n)) == s for n, s in ficha["dentro"].items())
            except (zipfile.BadZipFile, KeyError):
                certo = False
        else:
            certo = _sha256(dados) == ficha["sha256"]
        print(f"{'   ' if certo else 'FALHOU: '}{nome}, {len(dados) / 1e6:.1f} MB, "
              f"sha256 {'confere' if certo else 'NÃO confere'}")
        ruins += 0 if certo else 1
    return 1 if ruins else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["juntar"] and len(sys.argv) == 4:
        sys.exit(juntar(Path(sys.argv[2]), Path(sys.argv[3]), set(sys.stdin.read().split())))
    if sys.argv[1:] == ["no-ar"]:
        sys.exit(no_ar())
    sys.exit(__doc__)
