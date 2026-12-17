"""O Godot 3.6 de Linux SEM TELA, para o teste do quiosque no emulador.

Esse Godot importa os recursos do jogo (“--editor --quit”) e NÃO fecha sozinho quando termina -- o de
Windows, que o Gerador usa, fecha. Este ajudante roda o Godot de verdade e, só nessa chamada, fecha-o
quando a pasta “.import” do jogo fica 20 segundos sem mudar. Nas outras chamadas (a exportação) ele
só repassa tudo.

Uso (no lugar do Godot):  python godot_sem_tela.py GODOT [argumentos do Godot...]
"""
import subprocess
import sys
import time
from pathlib import Path

PARADO = 20.0      # segundos sem nada novo na “.import” = a importação acabou
LIMITE = 20 * 60   # nunca mais que isto


def retrato(pasta: Path):
    try:
        arquivos = list(pasta.iterdir())
        return len(arquivos), max((a.stat().st_mtime for a in arquivos), default=0.0)
    except OSError:
        return 0, 0.0


def main() -> int:
    godot, args = sys.argv[1], sys.argv[2:]
    if not ("--editor" in args and "--quit" in args and "--path" in args):
        return subprocess.call([godot, *args])
    importados = Path(args[args.index("--path") + 1]) / ".import"
    processo = subprocess.Popen([godot, *args])
    inicio = mudou = time.monotonic()
    antes = retrato(importados)
    while processo.poll() is None:
        time.sleep(2)
        agora = retrato(importados)
        if agora != antes:
            antes, mudou = agora, time.monotonic()
        parado = time.monotonic() - mudou
        if (agora[0] and parado > PARADO) or time.monotonic() - inicio > LIMITE:
            print(f"(godot_sem_tela: importação parada há {parado:.0f} s com {agora[0]} arquivos: "
                  "fechando o editor)", flush=True)
            processo.terminate()
            try:
                processo.wait(15)
            except subprocess.TimeoutExpired:
                processo.kill()
                processo.wait()
            return 0
    return processo.returncode


if __name__ == "__main__":
    sys.exit(main())
