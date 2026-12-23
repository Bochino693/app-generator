import os, shutil, subprocess, sys, tempfile, time, winreg
from pathlib import Path
import aviso_do_windows as a
Z = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
def ler(raiz, chave, nome):
    try:
        with winreg.OpenKey(raiz, chave) as k: return winreg.QueryValueEx(k, nome)[0]
    except OSError: return None
def por(raiz, chave, nome, valor, tipo=winreg.REG_DWORD):
    with winreg.CreateKeyEx(raiz, chave, 0, winreg.KEY_SET_VALUE) as k: winreg.SetValueEx(k, nome, 0, tipo, valor)
CU, LM = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
print("Windows", sys.getwindowsversion(), "| SEE_MASK_NOZONECHECKS =", os.environ.get("SEE_MASK_NOZONECHECKS"))
for n, r in (("HKCU", CU), ("HKLM", LM)):
    for base in (Z, r"Software\Policies\Microsoft\Windows\CurrentVersion\Internet Settings"):
        print(n, base[-40:], "zona3 1806 =", ler(r, base + r"\Zones\3", "1806"), "| zona3 CurrentLevel =", ler(r, base + r"\Zones\3", "CurrentLevel"))
    for c, v in ((r"Software\Microsoft\Windows\CurrentVersion\Policies\Attachments", "SaveZoneInformation"),
                 (r"Software\Microsoft\Windows\CurrentVersion\Policies\Attachments", "HideZoneInfoOnProperties"),
                 (r"Software\Microsoft\Windows\CurrentVersion\Policies\Associations", "LowRiskFileTypes"),
                 (r"Software\Microsoft\Windows\CurrentVersion\Policies\Associations", "DefaultFileTypeRisk"),
                 (r"Software\Microsoft\Windows\CurrentVersion\Policies\System", "EnableLUA"),
                 (r"Software\Microsoft\Windows\CurrentVersion\Explorer", "SmartScreenEnabled"),
                 (r"Software\Policies\Microsoft\Windows\System", "EnableSmartScreen")):
        print("  ", n, c[-34:], v, "=", ler(r, c, v))
def tentar(nome):
    pasta = Path(tempfile.mkdtemp()) / "Downloads"; pasta.mkdir()
    for jeito in ("cmd start", "explorer"):
        exe = pasta / f"{jeito.replace(' ', '')}.exe"
        shutil.copyfile(Path(sys.executable).parent / "Scripts" / "pip.exe", exe)
        Path(f"{exe}:Zone.Identifier").write_text(a.MARCA, encoding="utf-8", newline="")
        antes = set(a.janelas_abertas())
        p = subprocess.Popen(["cmd", "/c", "start", "", str(exe), "--version"] if jeito == "cmd start" else ["explorer.exe", str(exe)], creationflags=0x08000000)
        time.sleep(6)
        novas = [j for j in a.janelas_abertas() if j not in antes]
        print(f"[{nome}] {jeito}: {novas or 'nada na tela'}", flush=True)
        a.clicar_em_executar(); time.sleep(1)
        for alvo in ("smartscreen.exe",): subprocess.run(["taskkill", "/f", "/im", alvo], capture_output=True)
        if p.poll() is None: p.kill()
tentar("como veio")
os.environ.pop("SEE_MASK_NOZONECHECKS", None)
for base in (Z,): por(CU, base + r"\Zones\3", "1806", 1); por(LM, base + r"\Zones\3", "1806", 1)
tentar("zona 3 pergunta (1806=1)")
por(LM, r"Software\Microsoft\Windows\CurrentVersion\Explorer", "SmartScreenEnabled", "Warn", winreg.REG_SZ)
tentar("e SmartScreen ligado")
print("fim")
