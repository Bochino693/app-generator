"""Escreve o arquivo de "informações de versão" do .exe (o que o Windows mostra
em Propriedades > Detalhes e no Gerenciador de Tarefas).

Uso (o build faz sozinho): python ferramentas_dev/versao_exe.py build/versao.txt
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from lsgerador import NOME, VERSAO  # noqa: E402

MODELO = """VSVersionInfo(
  ffi=FixedFileInfo(filevers={tupla}, prodvers={tupla}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041604B0', [
      StringStruct('CompanyName', 'Lazer & Sport'),
      StringStruct('FileDescription', '{nome}'),
      StringStruct('FileVersion', '{versao}'),
      StringStruct('InternalName', 'GeradorLazerSport'),
      StringStruct('LegalCopyright', 'Lazer & Sport'),
      StringStruct('OriginalFilename', 'GeradorLazerSport.exe'),
      StringStruct('ProductName', '{nome}'),
      StringStruct('ProductVersion', '{versao}')])]),
    VarFileInfo([VarStruct('Translation', [1046, 1200])])
  ]
)
"""


def texto() -> str:
    partes = [int(p) for p in VERSAO.split(".")[:4] if p.isdigit()]
    tupla = tuple((partes + [0, 0, 0, 0])[:4])
    return MODELO.format(tupla=tupla, nome=NOME, versao=VERSAO)


if __name__ == "__main__":
    destino = Path(sys.argv[1] if len(sys.argv) > 1 else "versao.txt")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto(), encoding="utf-8")
    print(f"{destino}: {NOME} {VERSAO}")
