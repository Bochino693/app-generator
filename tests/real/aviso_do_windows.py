"""O "Deseja executar este arquivo?" do Windows aparece uma vez só (Windows de verdade, com tela).

    python tests/real/aviso_do_windows.py dist/GeradorLazerSport.exe

Põe no .exe a marca que o navegador põe no que é baixado e abre como o duplo clique abre (pelo shell).
Antes, a contraprova: um programa qualquer, sem assinatura, com a mesma marca. Nele o Windows tem de
perguntar nas duas vezes; sem isso, o silêncio na segunda abertura do Gerador não provaria nada.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from gerar_pela_tela import dizer, janelas_abertas

MARCA = "[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://github.com/\r\n"
DE_QUEM = ("cmd.exe", "smartscreen.exe", "consent.exe")    # quem mostra a pergunta no lugar do programa


def tem_a_marca(exe: Path) -> bool:
    try:
        with open(f"{exe}:Zone.Identifier", encoding="utf-8") as f:
            return "ZoneId=3" in f.read()
    except OSError:
        return False


def pergunta() -> str:
    return next((j for j in janelas_abertas() if j.lower().startswith(DE_QUEM)), "")


def clicar_em_executar() -> bool:
    user32 = ctypes.windll.user32
    tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    achados = []

    def botao(janela, _):
        texto = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(janela, texto, 198)
        if user32.IsWindowVisible(janela) and texto.value.replace("&", "").strip().lower() in ("run", "executar"):
            achados.append(janela)
        return True

    user32.EnumWindows(tipo(lambda janela, _: user32.EnumChildWindows(janela, tipo(botao), 0) or True), 0)
    for janela in achados:
        user32.PostMessageW(wintypes.HWND(janela), 0x00F5, 0, 0)     # BM_CLICK
    return bool(achados)


def abrir(exe: Path, argumentos: list, abriu, limite: float = 100.0) -> str:
    """Abre pelo shell, responde "Executar" se o Windows perguntar. Devolve a pergunta ("" = não perguntou)."""
    aberto = subprocess.Popen(["cmd", "/c", "start", "", str(exe), *argumentos], creationflags=0x08000000)
    perguntou, fim = "", time.monotonic() + limite
    while time.monotonic() < fim:
        agora = pergunta()
        if agora:
            perguntou = perguntou or agora
            clicar_em_executar()
        elif aberto.poll() is not None and abriu():
            return perguntou
        time.sleep(0.4)
    for janela in janelas_abertas():
        print("    janela:", janela)
    raise SystemExit(f"NÃO ABRIU em {limite:.0f} s: {exe.name}" + (f" (o Windows perguntava: {perguntou})" if perguntou else ""))


def duas_vezes(nome: str, exe: Path, argumentos: list, abriu) -> list:
    Path(f"{exe}:Zone.Identifier").write_text(MARCA, encoding="utf-8", newline="")
    assert tem_a_marca(exe)
    vezes = []
    for vez in (1, 2):
        vezes.append(abrir(exe, argumentos, abriu))
        dizer(f"{nome}, {vez}ª abertura: " + (f"o Windows perguntou: {vezes[-1]}" if vezes[-1] else "abriu direto")
              + f" | a marca {'continua' if tem_a_marca(exe) else 'saiu'}")
    return vezes


def main() -> int:
    ruins = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        pasta = Path(tmp) / "Downloads"
        pasta.mkdir()
        outro = pasta / "outro-programa.exe"
        shutil.copyfile(Path(sys.executable).parent / "Scripts" / "pip.exe", outro)
        contraprova = duas_vezes("Contraprova", outro, ["--version"], lambda: True)
        if not all(contraprova):
            ruins.append("a contraprova: este Windows não pergunta a cada abertura, e a prova não prova nada")

        exe, resposta = pasta / "GeradorLazerSport.exe", Path(tmp) / "abriu.json"
        shutil.copyfile(sys.argv[1], exe)

        def abriu():
            if not resposta.exists():
                return False
            certo = json.loads(resposta.read_text(encoding="utf-8-sig")).get("ok")
            time.sleep(2)       # (ele fecha sozinho)
            resposta.unlink()
            if not certo:
                raise SystemExit("o Gerador abriu, mas a tela não carregou")
            return True

        vezes = duas_vezes("Gerador", exe, ["--demo", "--rapido", "--janela=webview", f"--autoteste={resposta}",
                                            "--autoteste-espera=3"], abriu)
        if vezes[1]:
            ruins.append("o Windows perguntou de novo na segunda abertura do Gerador")
        if tem_a_marca(exe):
            ruins.append("a marca ficou no Gerador")
    print("FALHOU: " + "; ".join(ruins) if ruins else "TUDO CERTO: o Windows pergunta uma vez só.")
    return 1 if ruins else 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    raise SystemExit(main())
