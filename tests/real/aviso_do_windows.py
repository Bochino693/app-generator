"""O "Deseja executar este arquivo?" do Windows aparece uma vez só (Windows de verdade, com tela).

    python tests/real/aviso_do_windows.py dist/GeradorLazerSport.exe

Põe no .exe a marca que o navegador põe no que é baixado e o abre pelo Explorer, que é o duplo clique:
  1. com a marca: o Windows tem de perguntar (aqui respondemos Executar);
  2. de novo: tem de abrir direto, e o arquivo já sem a marca;
  3. a contraprova: com a marca de volta, tem de perguntar outra vez. É ela que mostra que o silêncio da
     segunda abertura veio da marca, e não de o Windows ter guardado a resposta.

`--so-ver`: só mostra as duas primeiras (para olhar uma versão antiga).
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

from gerar_pela_tela import RAIZ_DO_GERADOR, dizer, janelas_abertas

NOME = "GeradorLazerSport.exe"
MARCA = "[ZoneTransfer]\r\nZoneId=3\r\nHostUrl=https://github.com/\r\n"


def marcar(exe: Path):
    Path(f"{exe}:Zone.Identifier").write_text(MARCA, encoding="utf-8", newline="")


def tem_a_marca(exe: Path) -> bool:
    try:
        with open(f"{exe}:Zone.Identifier", encoding="utf-8") as f:
            return "ZoneId=3" in f.read()
    except OSError:
        return False


def pergunta() -> str:
    return next((j for j in janelas_abertas() if "Security Warning" in j or "Aviso de Segurança" in j), "")


def programa_na_tela() -> bool:
    return any(j.startswith(NOME) and "“”" not in j for j in janelas_abertas())


def clicar_em_executar():
    user32 = ctypes.windll.user32
    tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def botao(janela, _):
        texto = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(janela, texto, 198)
        if user32.IsWindowVisible(janela) and texto.value.replace("&", "").strip().lower() in ("run", "executar"):
            user32.PostMessageW(wintypes.HWND(janela), 0x00F5, 0, 0)     # BM_CLICK
        return True

    user32.EnumWindows(tipo(lambda janela, _: user32.EnumChildWindows(janela, tipo(botao), 0) or True), 0)


def fechar():
    subprocess.run(["taskkill", "/f", "/t", "/im", NOME], capture_output=True)
    time.sleep(1.5)


def abrir(exe: Path, vez: str, limite: float = 75.0) -> str:
    """O duplo clique. Devolve o que o Windows perguntou ("" = abriu direto) e fecha o programa."""
    subprocess.Popen(["explorer.exe", str(exe)])
    perguntou, inicio = "", time.monotonic()
    while time.monotonic() - inicio < limite:
        agora = pergunta()
        if agora:
            perguntou = perguntou or agora
            clicar_em_executar()
        elif programa_na_tela():
            dizer(f"{vez}: " + (f"o Windows perguntou: {perguntou}" if perguntou else "abriu direto")
                  + f" | a marca {'continua' if tem_a_marca(exe) else 'saiu'}")
            fechar()
            return perguntou
        time.sleep(0.4)
    for janela in janelas_abertas():
        print("    janela:", janela)
    raise SystemExit(f"NÃO ABRIU em {limite:.0f} s ({vez})" + (f"; o Windows perguntava: {perguntou}" if perguntou else ""))


def main() -> int:
    if os.environ.get("GITHUB_ACTIONS"):
        # O SmartScreen consulta a Microsoft sobre a fama do arquivo antes desta pergunta, e a resposta muda
        # de um dia para o outro. Ele também só olha arquivo marcado: aqui a prova é a marca.
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Explorer", 0,
                                winreg.KEY_SET_VALUE) as chave:
            winreg.SetValueEx(chave, "SmartScreenEnabled", 0, winreg.REG_SZ, "Off")
        # pelo duplo clique não dá para passar opção: o programa abre de verdade, sem falar com o site
        RAIZ_DO_GERADOR.mkdir(parents=True, exist_ok=True)
        (RAIZ_DO_GERADOR / "config.json").write_text(json.dumps({"site": "http://127.0.0.1:9"}), encoding="utf-8")
    so_ver = "--so-ver" in sys.argv
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        exe = Path(tmp) / "Downloads" / NOME
        exe.parent.mkdir()
        shutil.copyfile(sys.argv[1], exe)
        marcar(exe)
        primeira = abrir(exe, "1ª abertura")
        segunda = abrir(exe, "2ª abertura")
        if so_ver:
            return 0
        ficou = tem_a_marca(exe)
        marcar(exe)
        contraprova = abrir(exe, "contraprova (com a marca de volta)")
    ruins = [texto for ruim, texto in (
        (not primeira, "na 1ª abertura este Windows não perguntou: a prova não prova nada"),
        (segunda, "o Windows perguntou de novo na 2ª abertura"),
        (ficou, "a marca ficou no arquivo"),
        (not contraprova, "com a marca de volta o Windows não perguntou: a prova não prova nada")) if ruim]
    print("FALHOU: " + "; ".join(ruins) if ruins else "TUDO CERTO: o Windows pergunta uma vez só.")
    return 1 if ruins else 0


if __name__ == "__main__":
    raise SystemExit(main())
