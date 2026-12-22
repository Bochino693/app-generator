"""O teste que vale: o .exe do Gerador, num Windows limpo, gerando os jogos DE VERDADE pelo clique.

Abre o GeradorLazerSport.exe como quem usa (sem opção nenhuma), entra, escolhe o jogo na tela, digita o
estabelecimento, clica em GERAR e espera o "Pronto". O site é o de teste (site_dos_jogos.py), com o
catálogo e o código reais; a conferência automática dos jogos roda junto, como no PC de quem usa.
Quem clica é o Playwright, ligado à janela nativa do programa (WebView2) pela porta de depuração.

Cada versão pode ser gerada várias vezes seguidas (--modos), como no dia a dia: "serial" (uma máquina
nova, com a trava) e "livre" (a opção avançada, sem a trava). A primeira vez é a do PC limpo; as outras
são as de tudo já instalado, e é o tempo delas que quem usa sente todo dia.

O .exe montado é aberto: com a trava, a ativação tem que aparecer, o serial é DIGITADO no teclado e o
jogo tem que começar (e, aberto de novo, não pede mais nada); sem a trava, o jogo tem que abrir direto.
O .apk fica guardado (--guardar) para ser aberto num Android, no trabalho seguinte.

Anota quanto tempo cada etapa ficou na tela. Se a tela passa `--parado` segundos sem mudar nada, mostra
o que está rodando, as janelas abertas e o fim dos registros: é o retrato do "fica pensando".

Uso:  python gerar_pela_tela.py --exe C:\\...\\GeradorLazerSport.exe --versoes strike-kids,slam-arena-windows
      [--modos serial,serial,livre] [--guardar pasta] [--saida provas] [--limite 40] [--parado 240]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import tela_da_trava  # noqa: E402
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


def janela_do(pid: int):
    """(identificador, retângulo) da maior janela visível do programa, ou None."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    achadas = []

    def ver(janela, _):
        dono = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(janela, ctypes.byref(dono))
        if dono.value == pid and user32.IsWindowVisible(janela):
            r = wintypes.RECT()
            user32.GetWindowRect(janela, ctypes.byref(r))
            if r.right - r.left > 100 and r.bottom - r.top > 100:
                achadas.append(((r.right - r.left) * (r.bottom - r.top), janela, (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(ver), 0)
    return max(achadas)[1:] if achadas else None


def por_na_frente(janela) -> bool:
    """Traz a janela do jogo para a frente, por cima de tudo, com o teclado nela. Devolve se conseguiu.

    O Windows não deixa um programa aberto por outro tomar a frente: o jogo abria ATRÁS do Gerador."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    na_frente = lambda: user32.GetForegroundWindow() == janela[0]
    if na_frente():
        return True
    user32.SetWindowPos(wintypes.HWND(janela[0]), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)  # sempre por cima
    user32.keybd_event(0x12, 0, 0, 0)       # (logo depois de uma tecla ele deixa trocar a janela da frente)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(wintypes.HWND(janela[0]))
    time.sleep(0.3)
    if not na_frente():                     # como qualquer pessoa faria: um clique na janela (num canto vazio)
        x1, y1, x2, y2 = janela[1]
        user32.SetCursorPos(x1 + (x2 - x1) // 12, y1 + (y2 - y1) // 5)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.5)
    return na_frente()


def foto_do_jogo(pid: int):
    """A janela do jogo como está na tela agora (None se ela ainda não abriu ou não está na frente)."""
    from PIL import ImageGrab
    janela = janela_do(pid)
    if not janela or not por_na_frente(janela):
        return None
    x1, y1, x2, y2 = janela[1]
    tela = ImageGrab.grab()
    caixa = (max(0, x1), max(0, y1), min(tela.width, x2), min(tela.height, y2))
    return tela.crop(caixa) if caixa[2] > caixa[0] and caixa[3] > caixa[1] else None


def digitar(pid: int, texto: str):
    """Tecla por tecla, no teclado do Windows, com a janela do jogo na frente. No fim, Enter."""
    import ctypes
    user32 = ctypes.windll.user32

    def tecla(codigo):
        user32.keybd_event(codigo, 0, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(codigo, 0, 2, 0)
        time.sleep(0.05)

    janela = janela_do(pid)
    if janela:
        por_na_frente(janela)
    for letra in texto.upper():
        tecla(0xBD if letra == "-" else ord(letra))
    tecla(0x0D)


def abrir_o_jogo(arquivo: Path, serial: str, nome: str) -> tuple:
    """Abre o .exe montado, como o dono da máquina. Devolve (o que se viu, defeito -- vazio = certo).

    Com serial: a ativação aparece, o serial é digitado, o jogo começa; aberto de novo, não pede mais nada.
    Sem serial (sem a trava): a ativação não pode aparecer em momento nenhum."""
    proc = None

    def abrir():
        return subprocess.Popen([str(arquivo)], cwd=str(arquivo.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def fechar():
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        time.sleep(1)

    def olhar(segundos, serve):
        """Olha a tela até `serve(foto)`; devolve a última foto que serviu (ou None)."""
        fim = time.monotonic() + segundos
        while time.monotonic() < fim and proc.poll() is None:
            foto = foto_do_jogo(proc.pid)
            if foto is not None and serve(foto):
                return foto
            time.sleep(0.5)
        return None

    def ver_o_jogo(segundos):
        """O jogo na tela, sem a trava, o tempo todo. Devolve (última foto, defeito)."""
        ultima, fim = None, time.monotonic() + segundos
        while time.monotonic() < fim:
            if proc.poll() is not None:
                return ultima, f"fechou sozinho (código {proc.returncode})"
            foto = foto_do_jogo(proc.pid)
            if foto is not None:
                ultima = foto
                if tela_da_trava.na_trava(foto):
                    return foto, "a tela do serial apareceu"
            time.sleep(1)
        if ultima is None:
            return None, "não abriu janela nenhuma (ou ela não veio para a frente)"
        return ultima, "" if tela_da_trava.cores(ultima) > 20 else "a tela do jogo ficou vazia"

    visto = []
    try:
        proc = abrir()
        if serial:
            foto = olhar(90, tela_da_trava.na_trava)
            if foto is None:
                codigo = proc.poll()
                foto = foto_do_jogo(proc.pid)
                if foto is not None:
                    tela_da_trava.miniatura(foto, f"{nome}-sem-ativacao")
                    dizer(f"na tela: {tela_da_trava.parte_da_trava(foto):.0%} da cor da trava, {tela_da_trava.cores(foto)} cores")
                for linha in janelas_abertas():
                    print("    janela:", linha, flush=True)
                return "", "a tela do serial não apareceu" + (f": fechou (código {codigo})" if codigo is not None else "")
            # (a primeira foto pode pegar a troca da imagem de abertura do jogo, que o motor mostra antes de qualquer
            # código, pela ativação. Em seguida a ativação tem que estar sozinha na tela)
            limpa = olhar(5, lambda f: tela_da_trava.na_trava(f) and not tela_da_trava.jogo_em_volta(f))
            foto = limpa or foto_do_jogo(proc.pid) or foto
            tela_da_trava.miniatura(foto, f"{nome}-ativacao")
            if limpa is None:
                return "", f"o jogo aparece em volta da ativação ({tela_da_trava.jogo_em_volta(foto)} pontos da borda)"
            visto.append("pediu o serial, sozinho na tela")
            time.sleep(1)
            digitar(proc.pid, serial)
            if olhar(25, lambda f: not tela_da_trava.na_trava(f)) is None:
                foto = foto_do_jogo(proc.pid)
                if foto is not None:
                    tela_da_trava.miniatura(foto, f"{nome}-serial-recusado")
                return ", ".join(visto), "digitei o serial e o jogo não abriu"
            visto.append("aceitou o serial digitado")
            foto, defeito = ver_o_jogo(15)
            if foto is not None:
                tela_da_trava.miniatura(foto, f"{nome}-jogando")
            if defeito:
                return ", ".join(visto), "depois do serial " + defeito
            visto.append("o jogo começou")
            fechar()
            proc = abrir()
        foto, defeito = ver_o_jogo(25)
        if foto is not None:
            tela_da_trava.miniatura(foto, f"{nome}-" + ("reaberto" if serial else "direto"))
        if defeito:
            return ", ".join(visto), ("aberto de novo, " if serial else "sem a trava, ") + defeito
        visto.append("aberto de novo, foi direto para o jogo" if serial else "abriu direto no jogo, sem pedir serial")
        return ", ".join(visto), ""
    finally:
        if proc is not None:
            fechar()


def gerar(pagina, versao: str, provas: Path, op, modo: str = "serial", vez: int = 1) -> dict:
    jogo = next(j for j in CATALOGO for v in j["variantes"] if v["id"] == versao)
    v = next(v for v in jogo["variantes"] if v["id"] == versao)
    livre, aberto = modo == "livre", modo == "aberto"
    nome_da_vez = f"{versao}-{vez}-{modo}"
    como = ("SEM serial" if livre else "com serial, SEM criptografia" if aberto else "com serial") + (", 1ª vez neste PC" if vez == 1 else f", {vez}ª vez (tudo já instalado)")
    dizer(f"===== {v['nome']}: {como}  (Godot {v['motor']}, {v['repo']})")
    pagina.evaluate("document.querySelector('#gerar-pronto').hidden || document.querySelector('#pronto-outra').click()")
    pagina.click(f"#jogos .jogo[data-slug='{jogo['slug']}']", timeout=20000)
    pagina.click(f"#versoes .versao[data-id='{versao}']", timeout=20000)
    if livre:
        pagina.evaluate("document.querySelector('#avancado').open = true")
        pagina.click("#linha-semtrava label.chave", timeout=20000)
    elif pagina.is_checked("#g-semtrava"):
        return {"versao": versao, "como": como, "ok": False, "segundos": 0, "etapas": [],
                "erro": "a opção “sem a trava” ficou ligada de um pedido para o outro"}
    else:
        pagina.fill("#g-estab", f"Teste {versao} {vez}")
    if not livre and pagina.is_checked("#g-cripto") == aberto:
        pagina.click(".linha-opcao:has(#g-cripto) label.chave", timeout=20000)
    pagina.click("#btn-gerar", timeout=20000)
    if aberto:      # (duas perguntas: o aviso de que o código sai legível e a de criar a máquina)
        titulo = pagina.inner_text("#dlg-titulo", timeout=20000)
        if "sem criptografia" not in titulo.lower():
            return {"versao": versao, "como": como, "ok": False, "segundos": 0, "etapas": [],
                    "erro": f"não avisou que sai sem criptografia: {titulo}"}
        pagina.click("#dlg-sim", timeout=20000)
        pagina.wait_for_function("!/sem criptografia/i.test(document.querySelector('#dlg-titulo').textContent)", timeout=20000)
        time.sleep(0.5)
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
            pagina.screenshot(path=str(provas / f"{nome_da_vez}-parado.png"))
            retrato(f"a tela está há {int(agora - mudou)} s sem mudar: {nome}")
        if total > op.limite * 60:
            pagina.screenshot(path=str(provas / f"{nome_da_vez}-limite.png"))
            retrato(f"passou de {op.limite} min")
            return {"versao": versao, "como": como, "ok": False, "segundos": total, "etapas": etapas, "erro": f"não acabou em {op.limite} min"}
        if int(total) // 60 > foto:
            foto = int(total) // 60
            pagina.screenshot(path=str(provas / f"{nome_da_vez}-min{foto:02d}.png"))
        time.sleep(0.5)
    total = time.monotonic() - clicou
    time.sleep(1)
    pagina.screenshot(path=str(provas / f"{nome_da_vez}-fim.png"))
    res = {"versao": versao, "como": como, "ok": bool(r["pronto"]), "segundos": total, "etapas": etapas, "erro": "", "avisos": r["avisos"]}
    if r["pronto"]:
        dizer(f"PRONTO em {total:.0f} s: {r['arquivo']}  {r['avisos']}")
        resultado = pagina.evaluate("fetch('/api/estado').then((x) => x.json()).then((e) => e.resultado)")
        arquivo = Path(resultado["arquivo"])
        res["arquivo"], res["bytes"] = arquivo.name, arquivo.stat().st_size
        serial = "" if livre else resultado["serial"]
        if bool(resultado.get("sem_trava")) != livre or ("SEM-TRAVA" in arquivo.name) != livre:
            res["ok"], res["erro"] = False, f"pedi {como} e saiu {arquivo.name}"
        elif bool(resultado.get("criptografado")) == aberto:
            res["ok"], res["erro"] = False, f"pedi {como} e a criptografia saiu {resultado.get('criptografado')}"
        elif arquivo.suffix == ".exe":
            res["abrir"], defeito = abrir_o_jogo(arquivo, serial, nome_da_vez)
            dizer(f"abrindo o .exe montado: {res['abrir']}" + (f" -- DEFEITO: {defeito}" if defeito else ""))
            if defeito:
                res["ok"], res["erro"] = False, "o .exe montado: " + defeito
        elif op.guardar and not (Path(op.guardar) / f"{versao}-{modo}.apk").exists():
            guardar = Path(op.guardar)
            guardar.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(arquivo, guardar / f"{versao}-{modo}.apk")
            (guardar / f"{versao}-{modo}.json").write_text(json.dumps(
                {"versao": versao, "titulo": v["nome"], "motor": v["motor"], "arquivo": arquivo.name, "serial": serial,
                 "criptografado": not aberto},
                ensure_ascii=False), encoding="utf-8")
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
    p.add_argument("--modos", default="serial", help="uma geração para cada: serial | livre (sem a trava) | aberto (com a trava, sem criptografia)")
    p.add_argument("--guardar", default="", help="pasta para os .apk montados (para abrir num Android depois)")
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
            modos = [m.strip() for m in op.modos.split(",") if m.strip()]
            for versao, vez, modo in [(v, i, m) for v in versoes for i, m in enumerate(modos, 1)]:
                try:
                    resultados.append(gerar(pagina, versao, provas, op, modo, vez))
                except Exception as exc:
                    dizer(f"o teste não conseguiu clicar/ler: {exc!r}")
                    retrato("o teste parou")
                    resultados.append({"versao": versao, "como": f"{vez}ª vez, {modo}", "ok": False, "segundos": 0,
                                       "etapas": [], "erro": repr(exc)[:400]})
    finally:
        subprocess.run(["taskkill", "/PID", str(programa.pid), "/T", "/F"], capture_output=True)
        site.kill()

    print("\n================ RESULTADO")
    for r in resultados:
        print(("  OK    " if r["ok"] else "  FALHOU ") + f"{r['versao']:<26} {r['segundos']:6.0f} s  {r['como']}: "
              + (f"{r.get('arquivo')} ({r.get('bytes', 0) / 1e6:.0f} MB)" if r["ok"] else r["erro"]))
        if r.get("abrir"):
            print(f"            aberto: {r['abrir']}")
        for nome, seg in r["etapas"]:
            print(f"            {seg:6.0f} s  {nome}")
    (provas / "resultado.json").write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if resultados and all(r["ok"] for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
