"""O teste que vale: o .exe do Gerador, num Windows limpo, gerando os jogos DE VERDADE pelo clique.

Abre o GeradorLazerSport.exe como quem usa (sem opção nenhuma), entra, escolhe o jogo na tela, digita o
estabelecimento, clica em GERAR e espera o "Pronto". O site é o de teste (site_dos_jogos.py), com o
catálogo e o código reais; a conferência automática dos jogos roda junto, como no PC de quem usa.
Quem clica é o Playwright, ligado à janela nativa do programa (WebView2) pela porta de depuração.

Anota quanto tempo cada etapa ficou na tela. Se a tela passa `--parado` segundos sem mudar nada, mostra
o que está rodando, as janelas abertas e o fim dos registros: é o retrato do "fica pensando".

Uso:  python gerar_pela_tela.py --exe C:\\...\\GeradorLazerSport.exe --versoes strike-kids,slam-arena-windows
      [--saida provas] [--limite 40] [--parado 240]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from site_dos_jogos import CATALOGO  # noqa: E402

PORTA = 9333
RAIZ_DO_GERADOR = Path(os.environ.get("LSGERADOR_RAIZ") or r"C:\LazerSport\gerador")
inicio = time.monotonic()


def dizer(texto=""):
    m, s = divmod(int(time.monotonic() - inicio), 60)
    print(f"[{m:02d}:{s:02d}] {texto}", flush=True)


def janelas_abertas() -> list:
    """Toda janela visível do Windows, com o processo dono e os textos de dentro (um aviso esperando um OK aparece aqui)."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    linhas = []

    def texto(janela):
        buf = ctypes.create_unicode_buffer(600)
        user32.GetWindowTextW(janela, buf, 598)
        return buf.value.strip()

    def dono(janela):
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(janela, ctypes.byref(pid))
        alca = kernel32.OpenProcess(0x1000, False, pid.value)
        nome = ctypes.create_unicode_buffer(600)
        tamanho = wintypes.DWORD(598)
        if alca:
            kernel32.QueryFullProcessImageNameW(alca, 0, nome, ctypes.byref(tamanho))
            kernel32.CloseHandle(alca)
        return f"{Path(nome.value).name or '?'} ({pid.value})"

    def topo(janela, _):
        if user32.IsWindowVisible(janela):
            dentro = []
            user32.EnumChildWindows(janela, tipo(lambda f, _x: (dentro.append(texto(f)) or True)), 0)
            linhas.append(f"{dono(janela)}: “{texto(janela)}” " + " | ".join(d for d in dentro if d)[:300])
        return True

    user32.EnumWindows(tipo(topo), 0)
    return linhas


def retrato(motivo: str):
    dizer(f"RETRATO ({motivo})")
    for linha in janelas_abertas():
        print("    janela:", linha, flush=True)
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'godot|java|cmd|keytool|Gerador|curl|webview2' -and $_.CommandLine -notmatch '--type=' } | "
                        "ForEach-Object { '{0} pid={1} pai={2} cpu={3:n0}s  {4}' -f $_.Name,$_.ProcessId,$_.ParentProcessId,"
                        "(($_.KernelModeTime+$_.UserModeTime)/1e7),$_.CommandLine }"],
                       capture_output=True, text=True, errors="replace", timeout=90)
    for linha in r.stdout.splitlines():
        print("    processo:", linha[:330], flush=True)
    registro = RAIZ_DO_GERADOR / "logs" / "gerador.log"
    if registro.exists():
        for linha in registro.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]:
            print("    log:", linha[:260], flush=True)
    do_godot = sorted((RAIZ_DO_GERADOR / "logs").glob("godot-*.log"), key=lambda p: p.stat().st_mtime)
    if do_godot:
        for linha in do_godot[-1].read_text(encoding="utf-8", errors="replace").splitlines()[-25:]:
            print("    godot:", linha[:260], flush=True)


def esperar(condicao, limite, oque):
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        try:
            r = condicao()
            if r:
                return r
        except Exception:
            pass
        time.sleep(0.5)
    retrato(oque)
    raise SystemExit(f"NÃO ACONTECEU em {limite} s: {oque}")


def abrir_o_jogo(arquivo: Path) -> str:
    """O .exe montado abre e continua aberto? (com a trava, ele abre pedindo a ativação)"""
    proc = subprocess.Popen([str(arquivo)], cwd=str(arquivo.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        codigo = proc.wait(timeout=15)
        return f"FECHOU sozinho (código {codigo})"
    except subprocess.TimeoutExpired:
        minhas = [j for j in janelas_abertas() if f"({proc.pid})" in j]
        return "aberto: " + ("; ".join(minhas)[:200] or "(sem janela visível)")
    finally:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)


def gerar(pagina, versao: str, provas: Path, op) -> dict:
    jogo = next(j for j in CATALOGO for v in j["variantes"] if v["id"] == versao)
    v = next(v for v in jogo["variantes"] if v["id"] == versao)
    dizer(f"===== {v['nome']}  (Godot {v['motor']}, {v['repo']})")
    pagina.evaluate("document.querySelector('#gerar-pronto').hidden || document.querySelector('#pronto-outra').click()")
    pagina.click(f"#jogos .jogo[data-slug='{jogo['slug']}']", timeout=20000)
    pagina.click(f"#versoes .versao[data-id='{versao}']", timeout=20000)
    pagina.fill("#g-estab", f"Teste {versao}")
    pagina.click("#btn-gerar", timeout=20000)
    pagina.click("#dlg-sim", timeout=20000)
    clicou = time.monotonic()
    dizer("cliquei em GERAR e confirmei")
    etapas, ultima, desde, sinal, mudou, avisou = [], None, clicou, None, clicou, False
    foto = 0
    while True:
        r = pagina.evaluate("""() => {
          const v = (s) => { const e = document.querySelector(s); return !!e && !e.hidden && e.offsetParent !== null; };
          const t = (s) => (document.querySelector(s)?.textContent || '').trim();
          return { pronto: v('#gerar-pronto'), falha: v('#gerar-falha'), form: v('#gerar-form'), etapa: t('#and-etapa'),
                   passo: t('#and-passos li.atual'), barra: document.querySelector('#and-barra i')?.style.width || '',
                   erro: t('#gerar-erro'), falhaTexto: t('#falha-titulo') + ': ' + t('#falha-texto'),
                   avisos: t('#pronto-avisos'), arquivo: t('#pronto-chips') }; }""")
        agora = time.monotonic()
        nome = (r["passo"] + " › " + r["etapa"].split(" — ")[0]) if not (r["pronto"] or r["falha"]) else "fim"
        if nome != ultima:
            if ultima:
                etapas.append((ultima, agora - desde))
            ultima, desde = nome, agora
            if nome != "fim":
                dizer("tela: " + nome)
        novo = (nome, r["etapa"], r["barra"])
        if novo != sinal:
            sinal, mudou, avisou = novo, agora, False
        total = agora - clicou
        if r["pronto"] or r["falha"] or (r["form"] and total > 15):
            break
        if agora - mudou > op.parado and not avisou:
            avisou = True
            pagina.screenshot(path=str(provas / f"{versao}-parado.png"))
            retrato(f"a tela está há {int(agora - mudou)} s sem mudar: {nome}")
        if total > op.limite * 60:
            pagina.screenshot(path=str(provas / f"{versao}-limite.png"))
            retrato(f"passou de {op.limite} min")
            return {"versao": versao, "ok": False, "segundos": total, "etapas": etapas, "erro": f"não acabou em {op.limite} min"}
        if int(total) // 60 > foto:
            foto = int(total) // 60
            pagina.screenshot(path=str(provas / f"{versao}-min{foto:02d}.png"))
        time.sleep(0.5)
    total = time.monotonic() - clicou
    time.sleep(1)
    pagina.screenshot(path=str(provas / f"{versao}-fim.png"))
    res = {"versao": versao, "ok": bool(r["pronto"]), "segundos": total, "etapas": etapas, "erro": "", "avisos": r["avisos"]}
    if r["pronto"]:
        dizer(f"PRONTO em {total:.0f} s: {r['arquivo']}  {r['avisos']}")
        resultado = pagina.evaluate("fetch('/api/estado').then((x) => x.json()).then((e) => e.resultado)")
        arquivo = Path(resultado["arquivo"])
        res["arquivo"], res["bytes"] = arquivo.name, arquivo.stat().st_size
        if arquivo.suffix == ".exe":
            res["abrir"] = abrir_o_jogo(arquivo)
            dizer(f"abrindo o .exe montado: {res['abrir']}")
            if res["abrir"].startswith("FECHOU"):
                res["ok"], res["erro"] = False, "o .exe montado " + res["abrir"]
    else:
        res["erro"] = r["falhaTexto"] if r["falha"] else "voltou para o formulário: " + r["erro"]
        dizer("FALHOU: " + res["erro"])
        retrato("falhou")
        pagina.evaluate("document.querySelector('#falha-voltar')?.click()")
    return res


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--exe", required=True)
    p.add_argument("--versoes", required=True)
    p.add_argument("--saida", default="provas")
    p.add_argument("--limite", type=float, default=40)
    p.add_argument("--parado", type=float, default=240)
    p.add_argument("--guardar-arquivos", action="store_true", dest="guardar")
    op = p.parse_args()
    provas = Path(op.saida)
    provas.mkdir(parents=True, exist_ok=True)
    versoes = [v.strip() for v in op.versoes.split(",") if v.strip()]

    pasta = Path(tempfile.mkdtemp(prefix="site-"))
    site = subprocess.Popen([sys.executable, str(AQUI / "site_dos_jogos.py"), "--porta-em", str(pasta / "porta"),
                             "--registro", str(provas / "site.log")])
    while not (pasta / "porta").exists():
        if site.poll() is not None:
            raise SystemExit("o site de teste não subiu")
        time.sleep(0.2)
    endereco = "http://127.0.0.1:" + (pasta / "porta").read_text()
    dizer(f"site de teste em {endereco}")

    opcoes = f"--remote-debugging-port={PORTA} --remote-allow-origins=*"
    if os.name == "nt":   # a porta de depuração da janela (WebView2) DESTE programa, só nesta máquina de teste
        for raiz in ("HKLM", "HKCU"):
            for nome in (Path(op.exe).name, "*"):
                subprocess.run(["reg", "add", raiz + r"\SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments",
                                "/v", nome, "/t", "REG_SZ", "/d", opcoes, "/f"], capture_output=True)
    ambiente = {**os.environ, "LSGERADOR_SITE": endereco, "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": opcoes,
                "NO_PROXY": "127.0.0.1,localhost"}
    programa = subprocess.Popen([op.exe], env=ambiente)
    dizer(f"abri {op.exe}")
    resultados = []
    from playwright.sync_api import sync_playwright
    try:
        esperar(lambda: urllib.request.urlopen(f"http://127.0.0.1:{PORTA}/json/version", timeout=3).status == 200, 60,
                "a janela do Gerador abrir")
        with sync_playwright() as pw:
            navegador = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{PORTA}")
            pagina = esperar(lambda: next((q for c in navegador.contexts for q in c.pages if "127.0.0.1" in q.url), None),
                             60, "a página do Gerador")
            pagina.wait_for_selector("#login-usuario", state="visible", timeout=60000)
            pagina.fill("#login-usuario", "teste")
            pagina.fill("#login-senha", "teste")
            pagina.click("#login-entrar")
            pagina.wait_for_selector("#jogos .jogo", state="visible", timeout=60000)
            dizer("entrei: os jogos estão na tela (" + pagina.inner_text("#versao-chip") + ")")
            pagina.screenshot(path=str(provas / "entrei.png"))
            for versao in versoes:
                try:
                    resultados.append(gerar(pagina, versao, provas, op))
                except Exception as exc:
                    dizer(f"o teste não conseguiu clicar/ler: {exc!r}")
                    retrato("o teste parou")
                    resultados.append({"versao": versao, "ok": False, "segundos": 0, "etapas": [], "erro": repr(exc)[:400]})
    finally:
        subprocess.run(["taskkill", "/PID", str(programa.pid), "/T", "/F"], capture_output=True)
        site.kill()

    print("\n================ RESULTADO")
    for r in resultados:
        print(("  OK    " if r["ok"] else "  FALHOU ") + f"{r['versao']:<26} {r['segundos']:6.0f} s  "
              + (f"{r.get('arquivo')} ({r.get('bytes', 0) / 1e6:.0f} MB)" if r["ok"] else r["erro"]))
        for nome, seg in r["etapas"]:
            print(f"            {seg:6.0f} s  {nome}")
    (provas / "resultado.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if resultados and all(r["ok"] for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
