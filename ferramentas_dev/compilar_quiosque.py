"""Compila os complementos Android do próprio Gerador:

  * o MODO QUIOSQUE (ferramentas_dev/quiosque) -> lsgerador/modelos/quiosque.dex, que entra no APK
    dos jogos que pedem o quiosque (quiosque.py);
  * a TELA CHEIA de TV Box (ferramentas_dev/tela_cheia) -> lsgerador/modelos/tela_cheia.dex, que
    entra no APK dos jogos que pedem isso no roteiro deles (nativos.py). Usa --qual tela_cheia;
  * o LIGAR COM O APARELHO (ferramentas_dev/ligar) -> lsgerador/modelos/ligar.dex, que entra em
    todo APK (ligar.py). Usa --qual ligar.

Só precisa rodar de novo quando um .java mudar. O PC de quem usa o Gerador não
compila nada disto: ele recebe o quiosque.dex pronto, dentro do Gerador.

Precisa de: um JDK (javac e java) e, do Android SDK, o android.jar de uma
plataforma e o d8.jar do build-tools.

Uso:
  python ferramentas_dev/compilar_quiosque.py --android-jar <sdk>/platforms/android-35/android.jar \
         --d8-jar <sdk>/build-tools/35.0.1/lib/d8.jar
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FONTES = RAIZ / "ferramentas_dev"
ASSINATURAS = FONTES / "quiosque" / "stubs"
DESTINO = RAIZ / "lsgerador" / "modelos"

#: O Android mais antigo em que o complemento tem que abrir (o mesmo do motor do Godot 3.6).
ANDROID_MINIMO = 19


def rodar(*comando):
    print("  $", " ".join(str(c) for c in comando), flush=True)
    subprocess.run([str(c) for c in comando], check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--android-jar", required=True, type=Path)
    ap.add_argument("--d8-jar", required=True, type=Path)
    ap.add_argument("--qual", default="quiosque", choices=["quiosque", "tela_cheia", "ligar"])
    ap.add_argument("--saida", type=Path)
    args = ap.parse_args()
    args.saida = args.saida or DESTINO / f"{args.qual}.dex"
    for arquivo in (args.android_jar, args.d8_jar):
        if not arquivo.is_file():
            print(f"Não achei {arquivo}.")
            return 2
    with tempfile.TemporaryDirectory(prefix="quiosque-") as tmp:
        tmp = Path(tmp)
        base = ["javac", "-nowarn", "-Xlint:-options", "-encoding", "UTF-8", "-source", "8", "-target", "8",
                "-bootclasspath", args.android_jar]
        # 1. as assinaturas do Godot (só para o compilador saber que existem)
        rodar(*base, "-d", tmp / "godot", *sorted(ASSINATURAS.rglob("*.java")))
        # 2. o complemento
        rodar(*base, "-classpath", tmp / "godot", "-d", tmp / "classes",
              *sorted((FONTES / args.qual / "src").rglob("*.java")))
        # 3. para o formato do Android (dex). O Godot fica de fora: ele já está no APK.
        (tmp / "dex").mkdir()
        rodar("java", "-cp", args.d8_jar, "com.android.tools.r8.D8", "--release", "--min-api", ANDROID_MINIMO,
              "--lib", args.android_jar, "--classpath", tmp / "godot", "--output", tmp / "dex",
              *sorted((tmp / "classes").rglob("*.class")))
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tmp / "dex" / "classes.dex", args.saida)
    print(f"Pronto: {args.saida} ({args.saida.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
