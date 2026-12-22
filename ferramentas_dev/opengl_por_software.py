"""Faz o pacote do OPENGL POR SOFTWARE (Mesa), que o Gerador usa em PC sem OpenGL.

O Godot 3.6 só monta com OpenGL, e há PC que não tem (Área de Trabalho Remota, máquina virtual, driver
genérico do Windows). O Mesa desenha pelo processador; basta a opengl32.dll dele ao lado do Godot.
O projeto mesa-dist-win publica o Mesa pronto num .7z grande, que o Python não abre. Este programa
tira dele só os dois arquivos que servem e faz um .zip (o que vai para a release "motores").

Uso:  python opengl_por_software.py PASTA_DE_SAIDA [--sete-zip 7z] [--fixar]

--fixar regrava lsgerador/modelos/opengl.json com o que saiu (depois de trocar a VERSAO). Sem ele, o
que sai TEM que ser o que está fixado lá.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

VERSAO = "26.3.2"
PACOTE = f"https://github.com/pal1000/mesa-dist-win/releases/download/{VERSAO}/mesa3d-{VERSAO}-release-msvc.7z"
ARQUIVOS = ("opengl32.dll", "libgallium_wgl.dll")
FIXADO = Path(__file__).resolve().parents[1] / "lsgerador" / "modelos" / "opengl.json"
LICENCA = f"""Mesa 3D {VERSAO} (https://mesa3d.org), compilado pelo projeto mesa-dist-win
(https://github.com/pal1000/mesa-dist-win). Arquivos sem nenhuma mudanca.

O Mesa e distribuido sob a licenca MIT:

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial
portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT
LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO
EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER
IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR
THE USE OR OTHER DEALINGS IN THE SOFTWARE.

Inclui o LLVM (https://llvm.org), sob a licenca Apache 2.0 com as excecoes do LLVM.
"""


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("saida")
    p.add_argument("--sete-zip", default="7z")
    p.add_argument("--pacote", default="", help="o .7z já baixado")
    p.add_argument("--fixar", action="store_true")
    op = p.parse_args()
    saida = Path(op.saida)
    saida.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pacote = Path(op.pacote) if op.pacote else Path(tmp) / "mesa.7z"
        if not op.pacote:
            urllib.request.urlretrieve(PACOTE, pacote)
        subprocess.run([op.sete_zip, "e", "-y", f"-o{tmp}", str(pacote), *[f"x64/{n}" for n in ARQUIVOS]],
                       check=True, stdout=subprocess.DEVNULL)
        dados = {n: (Path(tmp) / n).read_bytes() for n in ARQUIVOS}
    destino = saida / f"opengl-por-software-{VERSAO}.zip"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for nome, conteudo in [*dados.items(), ("LICENCA.txt", LICENCA.encode("utf-8"))]:
            info = zipfile.ZipInfo(nome, (1981, 1, 1, 1, 1, 2))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, conteudo)
    # (o sha256 é o de cada DLL, não o do .zip: outro Python compacta diferente o mesmo conteúdo)
    ficha = {"versao": VERSAO, "arquivo": destino.name, "tamanho": destino.stat().st_size,
             "dentro": {n: hashlib.sha256(d).hexdigest() for n, d in dados.items()}}
    if op.fixar:
        FIXADO.write_text(json.dumps(ficha, indent=1) + "\n", encoding="utf-8")
    fixado = json.loads(FIXADO.read_text(encoding="utf-8"))
    certo = fixado["dentro"] == ficha["dentro"] and fixado["arquivo"] == ficha["arquivo"]
    print(f"{destino} ({destino.stat().st_size / 1e6:.1f} MB): {'confere com o fixado' if certo else 'NAO CONFERE'}")
    return 0 if certo else 1


if __name__ == "__main__":
    sys.exit(main())
