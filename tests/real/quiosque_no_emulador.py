"""O MODO QUIOSQUE num Android DE VERDADE (emulador do GitHub Actions, Linux).

Os outros testes conferem o ARQUIVO. Este instala o APK e faz o que o operador faz na TV Box:

  montar  monta o Speed Kids direto do GitHub com o Gerador deste repositório (Godot 3.6 de Linux,
          modelo oficial, COM a trava do serial e COM o quiosque) e confere o APK com as
          ferramentas do Android. Faz também uma cópia "para emulador": o MESMO APK com o motor
          para processador de PC (x86) ao lado do de TV Box (ARM) -- emulador não é ARM.

  provar  com um emulador ligado: instala, abre o jogo pela lista de apps, e confere
            - antes de abrir, o jogo NÃO se oferece como tela inicial;
            - o jogo abre e fica aberto (o código Java do motor foi regravado com o complemento);
            - o jogo ligou o quiosque sozinho (virou candidato a tela inicial);
            - escolhido como tela inicial: a tecla Home leva ao jogo, o Voltar não fecha,
              e RELIGAR O APARELHO abre direto no jogo;
            - saída de emergência: jogo que não fica aberto não prende o aparelho;
            - aberto de novo, o quiosque volta a se oferecer.

  criptografados
          com um emulador ligado e os APKs que a validação real (validar_real.py
          --apk-para-emulador) montou COM criptografia: instala cada mini-jogo com cada motor
          de ARM que o emulador traduz (o de 32 e o de 64 bits), abre e espera a marca que o
          CÓDIGO do jogo escreve -- motor que não abre o código criptografado não escreve nada.
          Depois faz o roteiro do "provar" com o Speed Kids criptografado, se ele veio junto.

  montar --jogo ID / pecas
          o mesmo para um jogo com PEÇAS ANDROID (Arduino pelo USB, câmera): monta o jogo real pelo
          Gerador, instala e abre no emulador e confere, no registro do Android, que o Godot
          CARREGOU cada peça e que o jogo ficou aberto.

Uso:
  python tests/real/quiosque_no_emulador.py montar --raiz DIR --godot GODOT --modelo android_release.apk --saida DIR
  python tests/real/quiosque_no_emulador.py provar --pasta DIR_DOS_APKS --saida DIR_DAS_PROVAS
  python tests/real/quiosque_no_emulador.py criptografados --pasta DIR_DOS_APKS --saida DIR_DAS_PROVAS
  python tests/real/quiosque_no_emulador.py finais --pasta DIR_DOS_APKS_DO_EXE --saida DIR_DAS_PROVAS
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

JOGO = ("speed-kids", "Speed Kids", "Bochino693/car-beta")
SERIAL = "KIDS-2345-6789-ABCD"
TELA_DO_JOGO = "com.godot.game.GodotApp"
TELA_DE_INICIO = "br.com.lazersport.kids.Inicio"

_inicio = time.monotonic()


def log(texto: str = "") -> None:
    print(f"[{(time.monotonic() - _inicio) / 60:5.1f} min] {texto}", flush=True)


# ====================================================================== montar
def _ligar(atalho: Path, alvo: Path) -> None:
    atalho.parent.mkdir(parents=True, exist_ok=True)
    if atalho.is_symlink() or atalho.exists():
        atalho.unlink()
    atalho.symlink_to(alvo, target_is_directory=True)


def _ferramenta(*comando, env=None) -> str:
    feito = subprocess.run([str(c) for c in comando], capture_output=True, text=True, env=env, timeout=600)
    saida = "\n".join(linha for linha in (feito.stdout + feito.stderr).splitlines()
                      if not linha.startswith("Picked up ") and "not protected by signature" not in linha)
    if feito.returncode != 0:
        raise SystemExit(f"FALHOU: {Path(str(comando[0])).name} {comando[1] if len(comando) > 1 else ''}: {saida[-1500:]}")
    return saida


def para_emulador(apk: Path, modelo: Path, destino: Path, onde: dict, fer, senha: str) -> None:
    """O mesmo APK, mais o motor do Godot para x86 e x86_64 (tirado do modelo oficial), assinado de novo."""
    from lsgerador import quiosque
    from lsgerador.ferramentas import ALIAS_ASSINATURA

    cru = destino.with_suffix(".cru.apk")
    with zipfile.ZipFile(apk) as entrada, zipfile.ZipFile(modelo) as oficial, zipfile.ZipFile(cru, "w") as saida:
        def gravar(nome, dados, igual_a):
            info = zipfile.ZipInfo(nome, date_time=igual_a.date_time)
            info.compress_type = igual_a.compress_type
            info.external_attr = igual_a.external_attr
            info.create_system = igual_a.create_system
            saida.writestr(info, dados, compresslevel=6 if igual_a.compress_type == zipfile.ZIP_DEFLATED else None)

        do_motor = None
        for info in entrada.infolist():
            if info.is_dir() or quiosque._ASSINATURA.fullmatch(info.filename):
                continue
            if info.filename.endswith("/libgodot_android.so"):
                do_motor = info
            gravar(info.filename, entrada.read(info), info)
        if do_motor is None:
            raise SystemExit("FALHOU: o APK montado não tem o motor do Godot (lib/.../libgodot_android.so)")
        postos = 0
        for info in oficial.infolist():
            if info.filename.startswith(("lib/x86/", "lib/x86_64/")) and not info.is_dir():
                gravar(info.filename, oficial.read(info), do_motor)
                postos += 1
        if postos < 2:
            raise SystemExit("FALHOU: o modelo oficial do Godot não trouxe o motor x86")
    alinhado = destino.with_suffix(".alinhado.apk")
    env = fer.env()
    env["LS_SENHA"] = senha
    _ferramenta(onde["zipalign"], "-f", "-p", "4", cru, alinhado)
    _ferramenta(onde["java"], "-jar", onde["apksigner"], "sign", "--ks", fer.keystore,
                "--ks-key-alias", ALIAS_ASSINATURA, "--ks-pass", "env:LS_SENHA", "--key-pass", "env:LS_SENHA",
                "--out", destino, alinhado, env=env)
    for sobra in (cru, alinhado, Path(str(destino) + ".idsig")):
        sobra.unlink(missing_ok=True)


SONDA = """extends Node
# So na prova: conta no registro do Android se o jogo esta andando (nao vai em jogo nenhum de verdade).
# (fala por um relogio da arvore, que anda com o jogo pausado: a trava para todas as partes do jogo)
var quadros = 0

func _ready():
	contar()

func _process(_delta):
	quadros += 1

func contar():
	var cena = get_tree().current_scene
	print("LSSONDA quadros=", quadros, " parado=", get_tree().paused, " cena=", cena.name if cena != null else "nenhuma")
	var trava = get_node_or_null("/root/Licenca")
	if get_tree().paused and trava != null and trava.get("_botao") != null:
		var b = trava._botao
		var v = get_tree().root
		var janela = Vector2(@JANELA@)
		var meio = v.get_final_transform() * b.get_global_transform_with_canvas()
		meio = (janela - Vector2(v.size)) / 2 + @MEIO@
		print("LSBOTAO x=", int(meio.x), " y=", int(meio.y), " visivel=", b.is_visible_in_tree(), " botao=", b.get_global_rect(),
			" campo=", trava._linha.get_global_rect(), " area=", trava._area, " tela=", v.get_visible_rect(), " janela=", janela)
	get_tree().create_timer(3.0).connect("timeout", @CONTAR@)
"""


def por_a_sonda(fonte: Path, pasta: str) -> None:
    """Acrescenta a sonda ao .zip do código do jogo (o projeto fica em <raiz do zip>/<pasta>)."""
    novo = fonte.with_suffix(".sonda.zip")
    with zipfile.ZipFile(fonte) as entrada, zipfile.ZipFile(novo, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as saida:
        saida.comment = entrada.comment
        projeto = "/".join(p for p in (entrada.namelist()[0].split("/")[0], pasta.strip("/"), "project.godot") if p)
        for item in entrada.infolist():
            dados = entrada.read(item)
            if item.filename == projeto:
                texto = dados.decode("utf-8").replace("\r\n", "\n")
                linha = 'LsSonda="*res://ls_sonda.gd"\n'
                texto = (texto.replace("[autoload]\n", "[autoload]\n\n" + linha, 1) if "[autoload]\n" in texto
                         else texto + "\n[autoload]\n\n" + linha)
                dados = texto.encode("utf-8")
                projeto = ""
            saida.writestr(item, dados)
        if projeto:
            raise SystemExit(f"FALHOU: não achei {projeto} no código do jogo para pôr a sonda")
        base = "/".join(p for p in (entrada.namelist()[0].split("/")[0], pasta.strip("/")) if p)
        godot3 = "config_version=4" in texto
        troca = {"@CONTAR@": 'self, "contar"' if godot3 else "contar",
                 "@JANELA@": "OS.window_size" if godot3 else "DisplayServer.window_get_size()",
                 "@MEIO@": "meio.xform(b.rect_size / 2)" if godot3 else "meio * (b.size / 2)"}
        sonda = SONDA
        for marca, valor in troca.items():
            sonda = sonda.replace(marca, valor)
        saida.writestr(f"{base}/ls_sonda.gd", sonda)
    os.replace(novo, fonte)


def montar(args) -> int:
    raiz = Path(args.raiz).resolve()
    saida = Path(args.saida).resolve()
    saida.mkdir(parents=True, exist_ok=True)
    os.environ["LSGERADOR_RAIZ"] = str(raiz)
    os.environ["APPDATA"] = str(raiz / "appdata")

    from ajuda import CHAVE, SiteFalso
    from validar_real import baixar_do_github
    from lsgerador import quiosque
    from lsgerador.axml import Axml
    from lsgerador.config import Config, Pastas
    from lsgerador.ferramentas import Ferramentas
    from lsgerador.montar import Montador, Pedido
    from lsgerador.verificar import PECAS_OK, QUIOSQUE_OK

    slug, titulo, repo = JOGO
    variante = {"id": f"{slug}-android", "nome": titulo, "repo": repo, "ref": "main", "pasta": "",
                "motor": "3.6", "preset": "", "plataforma": "android"}
    if args.jogo:      # um jogo do catálogo, com as peças Android dele
        from site_dos_jogos import variantes
        variante = {"nome": args.jogo, **variantes()[args.jogo]}
        slug, titulo, repo = variante["jogo"], args.jogo, variante["repo"]
    motor = variante["motor"]
    versao = "3.6.3" if motor == "3.6" else motor

    log(f"=== 1/4 Preparar a pasta do Gerador ({raiz})")
    pastas = Pastas(raiz).criar()
    conf = Config(pastas.config)
    conf["pasta_saida"] = str(raiz / "saida")
    fer = Ferramentas(pastas, conf, log=log)
    _ligar(fer.pasta_jdk, Path(os.environ["JAVA_HOME"]))
    _ligar(fer.sdk, Path(os.environ.get("ANDROID_HOME") or os.environ["ANDROID_SDK_ROOT"]))
    godot = fer.pasta_godot(motor) / Path(args.godot).name
    godot.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.godot, godot)
    godot.chmod(0o755)
    oficial = (raiz / "appdata" / "Godot" / ("templates" if motor == "3.6" else "export_templates")
               / f"{versao}.stable" / "android_release.apk")
    oficial.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(args.modelo, oficial)
    fer.garantir_keystore()
    fer.configurar_editor(motor)
    falta = quiosque.o_que_falta(fer)
    if falta:
        log(f"FALHOU: falta para o quiosque: {falta}")
        return 1
    onde = quiosque.ferramentas(fer)
    log("   ferramentas do Android: " + str(onde["d8"].parent.parent))

    log(f"=== 2/4 Montar o {titulo} ({repo}) com a trava do serial e com o que o jogo pede do Android")
    fonte = raiz / f"{slug}.zip"
    if args.fonte:   # (um .zip do código já baixado: para rodar onde o GitHub não é alcançável)
        shutil.copy2(args.fonte, fonte)
        with zipfile.ZipFile(fonte) as z:
            commit = (z.comment or b"").decode("ascii", "replace")[:40]
    else:
        commit = baixar_do_github(repo, fonte)
    log(f"   commit {commit[:7] or '?'}")
    por_a_sonda(fonte, variante.get("pasta") or "")
    # (o Godot de Linux sem tela não fecha sozinho depois de importar: o godot_sem_tela.py fecha)
    comando_godot = [sys.executable, str(Path(__file__).with_name("godot_sem_tela.py")), str(godot)]
    site = SiteFalso(fonte, chave=CHAVE, numero=31, serial=SERIAL, jogo=slug)
    resultado = Montador(site, fer, pastas, conf, log=log, godot_cmd=comando_godot).montar(
        Pedido(variante=variante, jogo=slug, titulo=titulo, nova=True, estabelecimento="CI", criptografar=False))
    print(resultado.relatorio, flush=True)
    for aviso in resultado.avisos:
        log(f"aviso: {aviso}")
    apk = resultado.arquivo
    log(f"ARQUIVO: {apk.name} ({apk.stat().st_size / 1e6:.1f} MB)")
    defeitos = []
    if args.jogo:
        if PECAS_OK not in resultado.relatorio:
            defeitos.append("a conferência do Gerador não confirmou as peças Android no APK")
    elif QUIOSQUE_OK not in resultado.relatorio:
        defeitos.append("a conferência do Gerador não confirmou o modo quiosque no APK")

    log("=== 3/4 O APK conferido pelas ferramentas do Android")
    pasta_bt = onde["d8"].parent.parent
    cracha = _ferramenta(pasta_bt / "aapt2", "dump", "badging", apk)
    for linha in cracha.splitlines():
        if linha.startswith(("package:", "sdkVersion", "targetSdkVersion", "launchable-activity",
                             "leanback-launchable-activity", "native-code", "application-label:")):
            log("   " + linha[:200])
    if not args.jogo and "leanback-launchable-activity" not in cracha:
        defeitos.append("o Android não vê o jogo como app de TV (leanback)")
    # (com peças, a tela que abre pode ser uma do próprio jogo; no Godot 4 é um apelido que o aapt2 não mostra)
    if motor == "3.6" and ("launchable-activity: name='" + ("" if args.jogo else TELA_DO_JOGO + "'")) not in cracha:
        defeitos.append("o Android não vê a tela que abre o jogo")
    _ferramenta(pasta_bt / "zipalign", "-c", "-p", "4", apk)
    log("   alinhamento: certo")
    assinatura = _ferramenta(onde["java"], "-jar", onde["apksigner"], "verify", "--verbose",
                             "--print-certs", apk)
    for linha in assinatura.splitlines():
        if "scheme" in linha and "true" in linha or "certificate DN" in linha:
            log("   " + linha.strip())
    minimo = int((re.search(r"(?m)^(?:minSdkVersion|sdkVersion):'(\d+)'", cracha) or [0, "21"])[1])
    # (a assinatura v1 só serve para Android anterior ao 7: jogo que pede o 7 ou mais novo sai sem ela)
    for esquema in (["v1 scheme (JAR signing): true"] if minimo < 24 else []) + [
            "v2 scheme (APK Signature Scheme v2): true"]:
        if esquema not in assinatura:
            defeitos.append(f"assinatura: faltou “{esquema}”")
    if "CN=Lazer Sport" not in assinatura:
        defeitos.append("o APK não saiu assinado com a chave do Gerador")
    with zipfile.ZipFile(apk) as zf:
        faltas = [] if args.jogo else quiosque.faltas_no_apk(zf)
        x = Axml(zf.read("AndroidManifest.xml"))
        pacote = x.atributo(x.raiz(), "package", android=False)
        sobras = [n for n in zf.namelist() if n.endswith(".idsig")]
    if faltas:
        defeitos.append(f"quiosque incompleto no APK: {faltas}")
    if sobras or list(apk.parent.glob("*.idsig")):
        defeitos.append("sobrou arquivo .idsig do assinador")
    log(f"   pacote: {pacote}")

    log("=== 4/4 A cópia para emulador (o mesmo APK + o motor x86 do modelo oficial)")
    original = saida / "jogo.apk"
    emulador = saida / "jogo-emulador.apk"
    shutil.copy2(apk, original)
    para_emulador(apk, oficial, emulador, onde, fer, conf.senha_da_assinatura())
    _ferramenta(onde["java"], "-jar", onde["apksigner"], "verify", emulador)
    with zipfile.ZipFile(emulador) as zf:
        motores = sorted(n.split("/")[1] for n in zf.namelist() if n.endswith("/libgodot_android.so"))
        if not args.jogo and quiosque.faltas_no_apk(zf):
            defeitos.append("a cópia para emulador perdeu o quiosque")
    log(f"   {emulador.name}: {emulador.stat().st_size / 1e6:.1f} MB, motores: {', '.join(motores)}")
    plugins = sorted({texto.rsplit(".", 1)[1] for texto in x.palavras
                      if re.fullmatch(r"org\.godotengine\.plugin\.v[12]\.\w+", texto)})
    log(f"   plugins do Godot no manifesto: {', '.join(plugins) or 'nenhum'}")
    (saida / "jogo.json").write_text(json.dumps({"plugins": plugins, "pacote": pacote, "titulo": titulo, "commit": commit,
                                                  "arquivo": apk.name, "serial": SERIAL}), encoding="utf-8")
    for defeito in defeitos:
        log(f"FALHOU: {defeito}")
    if not defeitos:
        log("TUDO CERTO")
    return 1 if defeitos else 0


# ====================================================================== provar
def adb(*args, tempo: int = 60, cru: bool = False):
    try:
        feito = subprocess.run(["adb", *[str(a) for a in args]], capture_output=True, timeout=tempo)
    except subprocess.TimeoutExpired:
        return b"" if cru else "(sem resposta do aparelho)"
    if cru:
        return feito.stdout
    return (feito.stdout + feito.stderr).decode("utf-8", "replace").replace("\r", "").strip()


def instalar(apk, *opcoes) -> str:
    """Instala o APK. No emulador antigo a ligação às vezes cai no meio ("device offline"): religa e tenta de novo."""
    for vez in range(4):
        disse = adb("install", "-r", *opcoes, apk, tempo=100)
        if "sem resposta" not in disse and "offline" not in disse and "not found" not in disse:
            break
        log(f"   (a ligação com o emulador caiu na instalação; religando, {vez + 1}ª vez)")
        adb("kill-server", tempo=20)
        adb("start-server", tempo=20)
        adb("reconnect", "offline", tempo=20)
        adb("wait-for-device", tempo=90)
        time.sleep(5)
    return disse


def sh(*args, tempo: int = 60) -> str:
    return adb("shell", *args, tempo=tempo)


def esperar(condicao, segundos: float, passo: float = 3.0):
    """Espera `condicao()` dar algo verdadeiro; devolve esse algo (ou o último valor falso)."""
    limite = time.monotonic() + segundos
    while True:
        valor = condicao()
        if valor or time.monotonic() >= limite:
            return valor
        time.sleep(passo)


class Aparelho:
    _quedas_vistas: set = set()     # de todos os APKs: a queda de um não pode ser contada no seguinte

    def __init__(self, pacote: str, provas: Path, titulo: str = ""):
        self.pacote = pacote
        self.titulo = titulo        # (é por ele que o robô acha o jogo na lista de aplicativos do Android)
        self.provas = provas
        self.inicio = f"{pacote}/{TELA_DE_INICIO}"
        self.foto_no_log = False
        # Android TV: pelas características de fábrica ou pela marca "leanback" (o emulador de TV só tem a marca)
        self.de_tv = ("tv" in sh("getprop", "ro.build.characteristics")
                      or bool(re.search(r"android\.software\.leanback\b", sh("pm", "list", "features"))))
        self.sdk = int(re.sub(r"\D", "", sh("getprop", "ro.build.version.sdk")) or 0)

    # -- perguntas ao Android
    def candidatos(self, categoria: str) -> str:
        return sh("cmd", "package", "query-activities", "--brief", "-a", "android.intent.action.MAIN",
                  "-c", f"android.intent.category.{categoria}")

    def e_candidato_a_inicio(self) -> bool:
        return "kids.Inicio" in self.candidatos("HOME")

    def inicio_ligada(self) -> bool:
        """A tela da tecla Home está ligada (pelo registro do Android, não pela pergunta)?"""
        texto = sh("dumpsys", "package", self.pacote)
        achado = re.search(r"enabledComponents:\n((?:[ \t]+[\w.$]+\n?)+)", texto)
        return bool(achado and TELA_DE_INICIO in achado.group(1))

    def tela_inicial_escolhida(self) -> str:
        linhas = sh("cmd", "package", "resolve-activity", "--brief", "-a", "android.intent.action.MAIN",
                    "-c", "android.intent.category.HOME").splitlines()
        return linhas[-1].strip() if linhas else ""

    def na_frente(self) -> str:
        """A tela que está na frente agora (pkg/Classe), pela pilha de telas do Android."""
        texto = sh("dumpsys", "activity", "activities")
        for padrao in (r"topResumedActivity[=:]\s*ActivityRecord\{\S+ \S+ (\S+)",
                       r"mResumedActivity[=:]\s*ActivityRecord\{\S+ \S+ (\S+)",
                       r"ResumedActivity[=:]\s*ActivityRecord\{\S+ \S+ (\S+)"):
            achado = re.search(padrao, texto)
            if achado:
                return achado.group(1).rstrip("}")
        return ""

    def jogo_na_frente(self) -> bool:
        return self.na_frente().startswith(f"{self.pacote}/")

    def pid(self) -> str:
        texto = sh("pidof", self.pacote).strip()
        return texto.split()[0] if re.fullmatch(r"\d+( \d+)*", texto) else ""

    def mostrar_quedas(self, quando: str) -> bool:
        """Se o jogo caiu DESDE a última conferência, põe no log o relato do Android. Devolve se caiu."""
        texto = adb("logcat", "-d", "-v", "brief", "AndroidRuntime:E", "DEBUG:*", "libc:F", "*:S", tempo=120)
        linhas = texto.splitlines()
        caiu = False
        for i, linha in enumerate(linhas):
            if "FATAL EXCEPTION" not in linha and "Fatal signal" not in linha:
                continue
            trecho = linhas[i:i + 70]
            if not any(self.pacote in t or "godot" in t.lower() or "lazersport" in t for t in trecho[:14]):
                continue
            if linha in self._quedas_vistas:
                continue   # (já contada: o registro do Android só é apagado ao religar)
            caiu = True
            self._quedas_vistas.add(linha)
            log(f"   !!! O JOGO CAIU ({quando}). O relato do Android:")
            for t in trecho:
                if "FATAL EXCEPTION" in t and t != linha or "Fatal signal" in t and t != linha:
                    break
                log("      | " + t[:230])
        return caiu

    def por_que(self, linhas_do_jogo: int = 80) -> None:
        """O jogo saiu da frente, fechou ou ficou preto: põe no log o que o Android sabe disso."""
        log("   POR QUÊ? As janelas na tela, de cima para baixo:")
        janela = ""
        for linha in sh("dumpsys", "window", "windows").splitlines():
            if re.match(r"\s*Window #\d+ Window\{", linha):
                janela = linha.strip()
            elif janela and re.search(r"isOnScreen=true|mHasSurface=true.*isReadyForDisplay\(\)=true", linha):
                log("      : " + janela[:200])
                janela = ""
        for linha in re.findall(r"^.*(?:mCurrentFocus|mFocusedApp|mRotation=|init=\d+x\d+).*$",
                                sh("dumpsys", "window", "displays"), re.M)[:8]:
            log("      : " + linha.strip()[:200])
        log("   As camadas com imagem:")
        for linha in [x for x in sh("dumpsys", "SurfaceFlinger", "--list").splitlines()
                      if self.pacote in x or "SurfaceView" in x][:20]:
            log("      : " + linha.strip()[:200])
        log("   Quem o Android abriu, encerrou ou trocou de tela:")
        for linha in [x for x in adb("logcat", "-b", "events", "-d", "-v", "time", tempo=120).splitlines() if re.search(
                r"am_(kill|proc_died|crash|anr|low_memory|proc_start)|wm_(set_resumed|finish|destroy|restart|relaunch|"
                r"on_paused|on_stop|create|new_intent)|killinfo", x)
                and re.search(re.escape(self.pacote) + r"|kill|died|crash|anr|low_memory|resumed", x)][-50:]:
            log("      : " + linha[:260])
        log("   O que o jogo e o Android escreveram:")
        for linha in [x for x in adb("logcat", "-d", "-v", "time", tempo=180).splitlines() if re.search(
                r"godot|DragonBowling|LazerLigar|EGL_BAD|OpenGL|ColorBuffer|ActivityTaskManager|lowmemorykiller|Killing|"
                r"BLASTBufferQueue|SurfaceView|Vigia|guarda:|" + re.escape(self.pacote), x, re.I)
                and "app_time_stats" not in x][-linhas_do_jogo:]:
            log("      : " + linha[:230])

    def marcar(self, passo: str) -> None:
        """Deixa uma marca no registro do Android: o rastro de um passo começa nela."""
        sh("log", "-t", "LSPROVA", passo)

    def rastro(self, passo: str, maximo: int = 30) -> list:
        """O que o ANDROID fez desde a marca `passo`: telas criadas, pedidos entregues, recusas, processos."""
        texto = adb("logcat", "-d", "-v", "brief", "-b", "main", "-b", "system", "-b", "events", tempo=120)
        linhas = texto.splitlines()
        for i in range(len(linhas) - 1, -1, -1):
            if "LSPROVA" in linhas[i] and linhas[i].rstrip().endswith(passo):
                linhas = linhas[i + 1:]
                break
        do_android = re.compile(r"[aw]m_(create_activity|new_intent|restart_activity|finish_activity|destroy_activity"
                                r"|task_to_front|create_task|proc_start|proc_died|kill|crash)\b"
                                r"|START u0 |Start proc|GodotPluginRegistry|LazerQuiosque")
        recusas = re.compile(r"Background activity start|Activity start request from|Abort background activity")
        achadas = [linha[:250] for linha in linhas
                   if recusas.search(linha) or (do_android.search(linha) and self.pacote in linha)
                   or ("GodotPluginRegistry" in linha or "LazerQuiosque" in linha)]
        return achadas[-maximo:]

    def copias_do_jogo(self) -> tuple:
        """(quantas telas do jogo estão ABERTAS, as linhas do Android que falam delas).

        Conta só o histórico das tarefas vivas ("Hist #n"): fora dele o Android 14 ainda cita telas que já
        fecharam. -1 = este Android escreve a lista de outro jeito e não deu para contar."""
        texto = sh("dumpsys", "activity", "activities")
        do_jogo = re.escape(self.pacote) + r"/com\.godot\.game\.GodotApp"
        linhas = [linha.strip()[:200] for linha in texto.splitlines() if re.search(do_jogo, linha)]
        vivas = set(re.findall(r"Hist\s+#\d+: ActivityRecord\{(\w+) \S+ " + do_jogo, texto))
        if not vivas and not re.search(r"Hist\s+#\d+: ActivityRecord\{", texto):
            return -1, linhas
        return len(vivas), linhas

    def telas_criadas(self, passo: str) -> tuple:
        """Desde a marca `passo`: (telas do jogo que o Android CRIOU, pedidos que ele ENTREGOU ao jogo aberto)."""
        rastro = self.rastro(passo, 400)
        criadas = sum(1 for linha in rastro if "m_create_activity" in linha and "com.godot.game.GodotApp" in linha)
        entregues = sum(1 for linha in rastro if "m_new_intent" in linha and "com.godot.game.GodotApp" in linha)
        return criadas, entregues

    def janela(self) -> list:
        """O que está escrito na tela agora: [(texto, id, (x, y) do meio, ligado)] (vazio se não deu para ler)."""
        sh("uiautomator", "dump", "/sdcard/janela.xml", tempo=60)
        texto = sh("cat", "/sdcard/janela.xml", tempo=60)
        nos = []
        for no in re.findall(r"<node [^>]*>", texto):
            campo = lambda nome: (re.search(rf'\b{nome}="([^"]*)"', no) or [None, ""])[1]
            cantos = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", campo("bounds"))
            if cantos:
                x1, y1, x2, y2 = (int(n) for n in cantos.groups())
                nos.append((campo("text"), campo("resource-id"), ((x1 + x2) // 2, (y1 + y2) // 2),
                            campo("enabled") == "true"))
        return nos

    def tocar(self, ponto: tuple) -> None:
        sh("input", "tap", ponto[0], ponto[1])

    def registro_do_jogo(self) -> list:
        texto = adb("logcat", "-d", "-v", "brief", tempo=120)
        return [linha[:260] for linha in texto.splitlines()
                if re.search(r"LazerQuiosque|GodotPlugin|godot\s*:|Godot\s*:|kids\.Inicio|kids\.Quiosque", linha)]

    def foto(self, nome: str) -> str:
        """Guarda a tela e devolve um resumo dela (para o log dizer se o jogo está desenhando)."""
        dados = adb("exec-out", "screencap", "-p", tempo=60, cru=True)
        if not dados.startswith(b"\x89PNG"):
            return "(sem foto)"
        caminho = self.provas / f"{nome}.png"
        caminho.write_bytes(dados)
        try:
            from PIL import Image
            imagem = Image.open(caminho).convert("RGB")
            dimensoes = f"{imagem.width}x{imagem.height}"
            pequena = imagem.resize((96, 54))
            cores = len(set(pequena.getdata()))
            brilho = sum(sum(p) for p in pequena.getdata()) / (96 * 54 * 3)
            if self.foto_no_log:        # (miniatura: dá para ver a tela sem baixar nada)
                imagem.thumbnail((360, 360))
                miniatura = io.BytesIO()
                imagem.save(miniatura, "JPEG", quality=60)
                print(f"MINIATURA {nome}: {base64.b64encode(miniatura.getvalue()).decode()}", flush=True)
            return f"{dimensoes}, {cores} cores diferentes, brilho médio {brilho:.0f}/255"
        except Exception as exc:  # sem o Pillow a foto fica só guardada
            return f"guardada ({len(dados)} bytes; {type(exc).__name__})"

    # -- o que o operador faz
    def abrir_pela_lista(self) -> None:
        sh("monkey", "-p", self.pacote, "-c", "android.intent.category.LAUNCHER", "1")

    def tecla(self, nome: str) -> None:
        sh("input", "keyevent", f"KEYCODE_{nome}")

    def fechar_a_forca(self) -> None:
        sh("am", "force-stop", self.pacote)

    def esperar_ligar(self, segundos: int = 420) -> bool:
        adb("wait-for-device", tempo=segundos)
        return bool(esperar(lambda: sh("getprop", "sys.boot_completed").strip() == "1", segundos, 5))


def provar_um(apk: Path, pacote: str, provas: Path, rotulo: str, titulo: str = "", serial: str = "") -> tuple:
    """Roda o roteiro inteiro com um APK. Devolve (defeitos, limites do aparelho); sem defeitos = tudo certo."""
    a = Aparelho(pacote, provas, titulo)
    defeitos, limites = [], []

    def mostrar_rastro(passo: str, maximo: int = 30) -> None:
        for linha in a.rastro(passo, maximo):
            log("      · " + linha)

    def uma_copia(quando: str) -> bool:
        copias, linhas = a.copias_do_jogo()
        if copias < 0:
            log(f"   (não deu para contar as telas do jogo neste Android: {quando})")
            return True
        certo = conferir(copias == 1, f"o Android tem UMA tela do jogo aberta, não duas ({quando})",
                         f"{copias} telas do jogo")
        if not certo:
            for linha in linhas[:14]:
                log("      > " + linha)
        return certo

    def conferir(certo, frase, detalhe=""):
        log(f"   {'✔' if certo else '✘'} {frase}" + (f"  [{detalhe}]" if detalhe and not certo else ""))
        if not certo:
            defeitos.append(f"{rotulo}: {frase}" + (f" [{detalhe}]" if detalhe else ""))
        return bool(certo)

    def sem_queda(quando: str) -> bool:
        return conferir(not a.mostrar_quedas(quando), f"o jogo não caiu ({quando})")

    def do_jogo_agora() -> str:
        return "\n".join(x for x in adb("logcat", "-d", "-v", "brief", tempo=120).splitlines() if "LSSONDA" in x or "LSBOTAO" in x)

    def fim():
        (provas / f"{rotulo}-registro.txt").write_text(adb("logcat", "-d", "-v", "time", tempo=180), encoding="utf-8")
        adb("uninstall", pacote)
        return defeitos, limites

    log(f"--- {rotulo}: {apk.name} ({apk.stat().st_size / 1e6:.1f} MB)")
    adb("uninstall", pacote)
    adb("logcat", "-c")
    instalou = instalar(apk)
    if not conferir("Success" in instalou, "o APK instala", instalou[-300:]):
        return defeitos, limites

    log("1. Recém-instalado, sem abrir")
    conferir(not a.e_candidato_a_inicio() and not a.inicio_ligada(),
             "o jogo ainda NÃO se oferece como tela inicial (só depois de aberto)")
    conferir(f"{pacote}/" in a.candidatos("LAUNCHER"), "o jogo está na lista de apps")
    if a.sdk >= 21:
        conferir(f"{pacote}/" in a.candidatos("LEANBACK_LAUNCHER"), "o jogo está na lista de apps de TV")
    fabrica = a.tela_inicial_escolhida()
    log(f"   tela inicial de fábrica: {fabrica}")

    log("2. Abrir o jogo pela lista de apps")
    time.sleep(ASSENTAR_DEPOIS_DE_INSTALAR)
    a.abrir_pela_lista()
    if serial:
        # antes do serial o jogo não se oferece como tela inicial: o quiosque dele fica esperando a ativação
        if not conferir(esperar(lambda: "LSSONDA" in do_jogo_agora(), 150), "o jogo abriu na tela do serial"):
            a.por_que()
        nada_perguntado(a, conferir, 25)
        livre = lambda: "ativado: " in adb("logcat", "-d", "-s", "LazerLigar", tempo=120)
        conferir(digitar_o_serial(a, serial, livre, lambda: onde_esta_o_ativar(do_jogo_agora())),
                 "com o serial digitado, o jogo é liberado")
        responder_perguntas(a, conferir)
    ligou = esperar(a.inicio_ligada, 60 if serial else 150)
    pid = a.pid()
    conferir(bool(pid), "o jogo abriu (o processo está vivo)")
    conferir(ligou, "o jogo ligou o quiosque sozinho (o complemento respondeu ao jogo)",
             " | ".join(a.registro_do_jogo()[-8:]))
    if not (pid and ligou):
        a.mostrar_quedas("ao abrir")
        for linha in a.registro_do_jogo()[-40:]:
            log("      " + linha)
        log("   foto: " + a.foto(f"{rotulo}-falhou"))
        return fim()
    conferir(a.e_candidato_a_inicio(), "o Android agora oferece o jogo como tela inicial")
    time.sleep(25)
    conferir(a.pid() == pid and a.jogo_na_frente(), "25 segundos depois o jogo continua aberto e na frente",
             f"na frente: {a.na_frente()}; processo {pid} → {a.pid() or 'nenhum'}")
    sem_queda("aberto pela lista de apps")
    log("   foto do jogo aberto: " + a.foto(f"{rotulo}-1-aberto"))

    log("3. Tecla Home logo depois de abrir (antes de escolher a tela inicial)")
    a.tecla("HOME")
    time.sleep(6)
    frente = a.na_frente()
    pela_pergunta = False
    if "ResolverActivity" in frente or "Chooser" in frente:
        log(f"   o Android PERGUNTOU qual tela inicial usar ({frente})")
        # o operador de verdade: toca no jogo e em "Sempre" (se a tela não der para ler, o passo 4 escolhe)
        tela = a.janela()
        do_jogo = [no for no in tela if titulo and no[0] == titulo]
        log(f"   na pergunta aparece “{titulo}”: {'sim' if do_jogo else 'não deu para ver'}"
            f" ({', '.join(sorted({no[0] for no in tela if no[0]}))[:160]})")
        if do_jogo:
            a.tocar(do_jogo[0][2])
            time.sleep(3)
            sempre = [no for no in a.janela() if no[1].endswith("id/button_always") and no[3]]
            if sempre:
                a.tocar(sempre[0][2])
                pela_pergunta = bool(esperar(lambda: "kids.Inicio" in a.tela_inicial_escolhida(), 20, 2))
            log("   toque no jogo e em “Sempre”: " + ("o Android gravou a escolha" if pela_pergunta
                                                      else "não deu para escolher pela tela"))
    elif frente.startswith(f"{pacote}/"):
        log("   o Android já foi direto para o jogo")
    else:
        log(f"   o Android foi para a tela de fábrica sem perguntar ({frente}): neste Android a escolha é "
            "pelas configurações do jogo (QUIOSQUE) ou do aparelho (App de início)")

    log("4. Escolher o jogo como tela inicial (o “Sempre” do operador)")
    if pela_pergunta:
        log("   (já escolhido na pergunta do Android, como o operador faz)")
        resposta = "pela pergunta"
        conferir(esperar(a.jogo_na_frente, 30, 2) and a.pid() == pid, "escolhido, o Android volta para o jogo aberto",
                 f"na frente: {a.na_frente()}; processo {pid} → {a.pid() or 'nenhum'}")
    else:
        resposta = sh("cmd", "package", "set-home-activity", a.inicio)
    escolhida = esperar(lambda: "kids.Inicio" in a.tela_inicial_escolhida(), 20, 2)
    if not escolhida and a.de_tv:
        # Android TV de fábrica: a tela inicial da Google tem prioridade e NENHUM app consegue o lugar dela
        limites.append(f"este aparelho (Android TV de fábrica) não deixa trocar a tela inicial: fica "
                       f"{a.tela_inicial_escolhida()}. O jogo abre pela lista de apps de TV, mas não sozinho ao ligar")
        log("   ✱ " + limites[-1])
        a.abrir_pela_lista()
        conferir(esperar(a.jogo_na_frente, 30, 2) and a.pid() == pid, "o jogo volta para a frente pela lista de apps")
        a.tecla("BACK")
        time.sleep(5)
        conferir(a.pid() == pid and a.jogo_na_frente(), "o Voltar não fecha o jogo",
                 f"na frente: {a.na_frente()}; processo {pid} → {a.pid() or 'nenhum'}")
        sem_queda("depois do Voltar")
        return fim()
    conferir(escolhida, "o Android aceitou o jogo como tela inicial", f"{resposta} | {a.tela_inicial_escolhida()}")

    log("5. Tecla Home com o jogo aberto")
    a.marcar("passo5")
    a.tecla("HOME")
    conferir(esperar(a.jogo_na_frente, 30, 2), "a tecla Home leva ao jogo", f"na frente: {a.na_frente()}")
    conferir(a.pid() == pid, "…e é o mesmo jogo que já estava aberto (não reiniciou)",
             f"processo {pid} → {a.pid() or 'nenhum'}")
    uma_copia("depois da tecla Home")
    time.sleep(8)
    a.tecla("HOME")       # o operador insiste na tecla
    time.sleep(8)
    conferir(a.pid() == pid and a.jogo_na_frente(), "apertar Home de novo não muda nada",
             f"na frente: {a.na_frente()}; processo {pid} → {a.pid() or 'nenhum'}")
    uma_copia("depois de duas teclas Home")
    criadas, entregues = a.telas_criadas("passo5")
    conferir(criadas == 0 and entregues >= 1,
             "o Android ENTREGOU a tecla Home ao jogo aberto, sem criar outra tela do jogo",
             f"{criadas} tela(s) criada(s), {entregues} pedido(s) entregue(s)")
    sem_queda("depois da tecla Home")
    mostrar_rastro("passo5", 16)

    log("6. Tecla Voltar")
    a.tecla("BACK")
    time.sleep(6)
    conferir(a.pid() == pid and a.jogo_na_frente(), "o Voltar não fecha o jogo",
             f"na frente: {a.na_frente()}; processo {pid} → {a.pid() or 'nenhum'}")
    sem_queda("depois do Voltar")

    log("7. O jogo fechado à força (como uma queda)")
    a.marcar("passo7")
    a.fechar_a_forca()
    time.sleep(3)
    a.tecla("HOME")
    voltou = esperar(lambda: a.jogo_na_frente() and a.pid(), 90, 3)
    conferir(voltou, "o jogo abre de novo sozinho", f"na frente: {a.na_frente()}")
    time.sleep(30)   # 20 s aberto zeram a conta da saída de emergência
    conferir(a.jogo_na_frente() and a.pid() and a.inicio_ligada(),
             "30 segundos depois o jogo reaberto continua na frente e o quiosque ligado", f"na frente: {a.na_frente()}")
    uma_copia("reaberto pela tecla Home")
    sem_queda("reaberto pela tecla Home")   # (religar apaga o registro do Android: confere antes)
    mostrar_rastro("passo7", 16)

    log("7b. O Android fecha a tela do jogo no meio da abertura (ao ligar o aparelho isso acontece sozinho)")
    # (mudar o tamanho da letra do Android obriga a tela a ser fechada e aberta de novo, na hora que se quiser)
    for espera, letra in ((0.3, "1.1"), (1.5, "1.0"), (4.0, "1.1")):
        a.fechar_a_forca()
        a.marcar(f"passo7b-{espera}")
        sh("am", "start", "-n", f"{pacote}/{TELA_DO_JOGO}")
        esperar(a.pid, 20, 0.2)
        time.sleep(espera)
        sh("settings", "put", "system", "font_scale", letra)
        time.sleep(6)
        if not a.jogo_na_frente():
            a.tecla("HOME")
        esperar(lambda: a.jogo_na_frente() and a.pid(), 60, 3)
        time.sleep(24)      # (20 s aberto zeram a conta da saída de emergência)
        limpo = any("saindo sem desmontar o motor" in linha for linha in desde_a_marca(f"passo7b-{espera}"))
        log(f"   {espera} s depois de abrir: " + ("a tela foi fechada e o jogo saiu limpo" if limpo
                                                 else "a tela não chegou a ser fechada"))
        voltou = conferir(a.jogo_na_frente() and a.pid(), f"fechado {espera} s depois de abrir, o jogo volta sozinho",
                          f"na frente: {a.na_frente()}")
        if not voltou:      # (raro: uma vez em oito no 7.1, com a tela de reserva do Android na frente)
            log("   o que o Android escreveu:")
            for linha in [x for x in desde_a_marca(f"passo7b-{espera}") if re.search(
                    r"ActivityManager|boot_progress|FATAL|SystemServer|Watchdog|has died|referred|user_|FallbackHome|"
                    r"Quiosque|Zygote|surfaceflinger|DEBUG", x)][:160]:
                log("      : " + linha[:230])
        sem_queda(f"fechado {espera} s depois de abrir")
        conferir("kids.Inicio" in a.tela_inicial_escolhida(), "…e o Android continua com o jogo como tela inicial",
                 a.tela_inicial_escolhida())
    sh("settings", "put", "system", "font_scale", "1.0")
    time.sleep(8)

    log("8. RELIGAR O APARELHO")
    if not conferir(desligar_e_ligar(a), "o aparelho ligou de novo"):
        return defeitos, limites
    direto = esperar(lambda: a.jogo_na_frente() and a.pid(), 240, 4)
    conferir(direto, "ao ligar, o aparelho abre DIRETO no jogo", f"na frente: {a.na_frente()}")
    time.sleep(30)
    conferir(a.jogo_na_frente() and a.pid() and a.inicio_ligada(),
             "30 segundos depois o jogo continua aberto e o quiosque ligado", f"na frente: {a.na_frente()}")
    uma_copia("depois de religar")
    sem_queda("depois de religar")
    log("   sobrepor a outros apps: " + (" ".join(sh("appops", "get", a.pacote, "SYSTEM_ALERT_WINDOW").split())[:160] or "?"))
    for linha in adb("logcat", "-d", "-s", "LazerLigar", tempo=120).splitlines()[-12:]:
        log("      : " + linha[:200])
    criadas = a.telas_criadas("(o aparelho acabou de ligar: o registro começa do zero)")[0]
    log(f"   desde que o aparelho ligou, o Android abriu o jogo {criadas} vez(es)"
        + (" (o jogo fechou no meio da partida do aparelho e a tela de entrada o abriu de novo)" if criadas > 1 else ""))
    mostrar_rastro("(o aparelho acabou de ligar: o registro começa do zero)", 44)
    log("   foto depois de religar: " + a.foto(f"{rotulo}-2-religado"))

    log("9. Saída de emergência: o jogo caindo logo depois de abrir, várias vezes seguidas")
    soltou = False
    for vez in range(1, 16):
        a.fechar_a_forca()
        a.tecla("HOME")
        time.sleep(7)      # (menos que os 20 s que contam como “abriu”)
        if not a.inicio_ligada():
            soltou = True
            log(f"   na {vez}ª queda seguida o quiosque se desligou")
            break
    conferir(soltou, "depois de várias quedas seguidas o quiosque se desliga sozinho")
    a.fechar_a_forca()
    a.tecla("HOME")
    time.sleep(8)
    frente = a.na_frente()
    conferir(frente and not frente.startswith(f"{pacote}/") and not a.e_candidato_a_inicio(),
             "o aparelho volta para a tela de fábrica (não fica preso)", f"na frente: {frente}")
    log(f"   na frente agora: {frente}")

    log("10. Abrir o jogo de novo pela lista de apps")
    a.abrir_pela_lista()
    conferir(esperar(a.inicio_ligada, 150), "aberto de novo, o jogo volta a se oferecer como tela inicial")
    conferir(bool(a.pid()), "…e está aberto")
    time.sleep(10)
    sem_queda("no fim")

    if a.sdk < 31:
        # CONTRAPROVA (só informa, não reprova): por que a tela de entrada abre o jogo do jeito que abre.
        # Até o Android 11 a tela do Godot é uma tela comum; um pedido para abrir o jogo que não seja
        # idêntico ao que o abriu (aqui: o pedido pronto do Android, que leva o nome do pacote junto --
        # o que a tela de entrada usava antes da correção) faz o Android abrir OUTRA tela do jogo por cima.
        log("11. Contraprova: o pedido que a tela de entrada NÃO usa mais")
        a.marcar("passo11")
        antes = a.copias_do_jogo()[0]
        sh("am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER",
           "-n", f"{pacote}/com.godot.game.GodotApp", "-p", pacote, "-f", "0x10200000")
        time.sleep(12)
        depois = a.copias_do_jogo()[0]
        caiu = a.mostrar_quedas("na contraprova: é o defeito que a correção evita")
        criou = a.telas_criadas("passo11")[0] > 0
        if criou or depois > antes:
            log("   com o pedido antigo o Android CRIOU outra tela do jogo por cima da que estava aberta"
                + ("; e o jogo CAIU (é a queda que a correção evita)" if caiu else "; o jogo não caiu desta vez"))
        else:
            log(f"   neste Android o pedido antigo não criou outra tela do jogo ({antes} antes, {depois} depois)"
                + ("; mesmo assim o jogo caiu" if caiu else ""))
        mostrar_rastro("passo11", 10)
    return fim()


def provar(args) -> int:
    pasta = Path(args.pasta)
    provas = Path(args.saida)
    provas.mkdir(parents=True, exist_ok=True)
    jogo = json.loads((pasta / "jogo.json").read_text(encoding="utf-8"))
    pacote = jogo["pacote"]
    adb("wait-for-device", tempo=300)
    processadores = sh("getprop", "ro.product.cpu.abilist")
    log(f"=== Android {sh('getprop', 'ro.build.version.release')} (API {sh('getprop', 'ro.build.version.sdk')}), "
        f"{sh('getprop', 'ro.build.characteristics')}, processadores: {processadores}")
    log(f"=== {jogo['titulo']} ({pacote}), commit {jogo['commit'][:7]}, montado como {jogo['arquivo']}")
    if "criptografado" in jogo:   # (o APK que veio da validação real: diz com que motor foi montado)
        log(f"=== criptografado: {'sim' if jogo['criptografado'] else 'NÃO'}; motor: {jogo.get('motor', '?')}")

    tentativas = []
    if "arm64-v8a" in processadores or "armeabi-v7a" in processadores:
        # este emulador traduz ARM: dá para rodar o APK exatamente como o Gerador entrega
        tentativas.append((pasta / "jogo.apk", "como-o-Gerador-entrega"))
    if (pasta / "jogo-emulador.apk").exists():
        tentativas.append((pasta / "jogo-emulador.apk", "com-motor-x86"))
    if not tentativas:
        # (o APK criptografado só existe com o motor ARM: o motor x86 não carrega a chave da máquina)
        log("FALHOU: este emulador não roda APK de ARM e não há cópia com motor x86 para ele: nada foi provado")
        return 1

    resultados = []
    for apk, rotulo in tentativas:
        defeitos, limites = provar_um(apk, pacote, provas, rotulo, jogo.get("titulo", ""), jogo.get("serial", ""))
        resultados.append((rotulo, defeitos, limites))
        if not defeitos and rotulo == "como-o-Gerador-entrega":
            break   # o original passou: a cópia para emulador não acrescenta nada

    log("=== RESUMO")
    for rotulo, defeitos, limites in resultados:
        log(f"   {rotulo}: " + ("TUDO CERTO" if not defeitos else f"{len(defeitos)} defeito(s)")
            + (" -- com limite do aparelho" if limites else ""))
        for limite in limites:
            log(f"      LIMITE DO APARELHO: {limite}")
        for defeito in defeitos:
            log(f"      FALHOU: {defeito}")
    final = resultados[-1][1]
    if not final and len(resultados) > 1 and resultados[0][1]:
        log("   ATENÇÃO: o APK original (só ARM) não passou neste emulador, que TRADUZ o ARM; o mesmo APK com "
            "o motor x86 passou. Fica valendo como prova do quiosque, não do motor ARM.")
    log("TUDO CERTO" if not final else "FALHOU")
    return 1 if final else 0


# ====================================================================== criptografados
def motores_do_apk(apk: Path) -> list:
    """Os processadores para os quais o APK traz motor (as pastas de lib/)."""
    with zipfile.ZipFile(apk) as z:
        return sorted({nome.split("/")[1] for nome in z.namelist() if nome.startswith("lib/") and nome.count("/") == 2})


# Instruções do conjunto BÁSICO do ARM de 64 bits (todo aparelho tem) que o tradutor do emulador do Android 11
# não conhece: (máscara, valor, nome). O tradutor deixa a instrução em que parou no registrador r12.
BASICAS_SEM_TRADUCAO = ((0xFFFFFC00, 0x5EA1B800, "fcvtzs s,s: converter número quebrado em inteiro"),)


def limite_do_tradutor(linhas: list, rodou: bool = False) -> str:
    """O jogo caiu DENTRO do tradutor de ARM do emulador? (devolve a explicação; "" se não foi isso)

    O emulador é um PC: ele traduz o motor de ARM instrução por instrução, e o tradutor das imagens
    mais antigas não conhece todas (o do Android 11 para no motor de 64 bits do Godot 4, na parte de
    vídeo, antes de qualquer código do jogo). Aparelho de verdade não tem tradutor.
    Com o jogo já rodando (`rodou`), só vale se a instrução for uma das BASICAS_SEM_TRADUCAO.
    """
    texto = "\n".join(linhas)
    if rodou:
        paradas = {int(p, 16) for p in re.findall(r"\br12 ([0-9a-f]{16})\b", texto)}
        nomes = {nome for p in paradas for mascara, valor, nome in BASICAS_SEM_TRADUCAO if p & mascara == valor}
        if not nomes or len(paradas) > 1 or "libndk_translation.so" not in texto:
            return ""
        return f"o tradutor de ARM deste emulador não conhece uma instrução básica do ARM ({nomes.pop()})"
    if re.search(r"Fatal signal 4 \(SIGILL\)", texto) and re.search(r"libndk_translation\.so|libhoudini", texto):
        return ("o tradutor de ARM deste emulador não conhece uma instrução do motor "
                "(SIGILL dentro do tradutor, antes de o jogo rodar)")
    return ""


def tela_agora() -> tuple:
    """(largura, altura) da tela como o Android a mostra AGORA, já contada a rotação ((0, 0) se ele não disse)."""
    achado = re.search(r"\bcur=(\d+)x(\d+)", sh("dumpsys", "window", "displays"))
    return (int(achado.group(1)), int(achado.group(2))) if achado else (0, 0)


def registro_grande() -> None:
    """O registro do Android de fábrica é pequeno, e há jogo que o enche em segundos (os avisos do vídeo do
    emulador): as linhas que a prova vai ler sumiam. Sem a poda automática dele também."""
    adb("logcat", "-G", "16M")
    adb("logcat", "-P", "")
    fechar_o_adb_de_dentro()


def fechar_o_adb_de_dentro() -> None:
    """Numa TV Box a depuração pela REDE vem desligada; no emulador ela fica aberta e nem pergunta nada. O Dragon
    Bowling e o Strike Kids usam essa porta, se existir, para preparar a TV sozinhos (desligam a tela inicial do
    aparelho): no Android 14 do emulador isso derrubava o próprio sistema e a tela ficava preta. Fecha a porta só para
    os aplicativos (uid 10000 em diante): no Android 14 o caminho do robô também passa por ela."""
    saida = sh("su", "0", "iptables", "-I", "OUTPUT", "-o", "lo", "-p", "tcp", "--dport", "5555",
               "-m", "owner", "--uid-owner", "10000-19999", "-j", "REJECT").strip()
    log("   porta da depuração fechada para os aplicativos do aparelho" + (f": {saida[:160]}" if saida else ""))
    if "vivo" not in sh("echo", "vivo", tempo=30):
        raise SystemExit("O emulador parou de responder ao robô depois de fechar a porta da depuração.")


def prender_a_tela(presa: bool) -> tuple:
    """Prende a tela DEITADA, como a de uma TV Box (ou solta: o Android volta a girá-la para cada tela aberta).

    O emulador é um celular em pé: a lista de aplicativos dele pede a tela em pé e o jogo pede deitada, então
    cada jogo aberto gira a tela. Numa TV Box a tela não gira nunca. Devolve o tamanho da tela depois."""
    for comando in ("fixed-to-user-rotation", "set-fix-to-user-rotation"):   # (do Android 12 em diante / até o 11)
        sh("wm", comando, "enabled" if presa else "default")
    sh("settings", "put", "system", "accelerometer_rotation", "0")
    sh("settings", "put", "system", "user_rotation", "1")
    if presa:
        esperar(lambda: tela_agora()[0] > tela_agora()[1], 30, 2)
    else:
        time.sleep(6)
    return tela_agora()


def desde_a_marca(passo: str) -> list:
    """O registro do Android desde a marca `passo` (inteiro, se a marca não estiver nele)."""
    linhas = adb("logcat", "-d", "-v", "brief", tempo=120).splitlines()
    for i in range(len(linhas) - 1, -1, -1):
        if "LSPROVA" in linhas[i] and linhas[i].rstrip().endswith(passo):
            return linhas[i + 1:]
    return linhas


def abrir_e_esperar(a: "Aparelho", marca: str, passo: str, limite: int = 180) -> tuple:
    """Abre o jogo pela lista de aplicativos e espera o código dele escrever `marca`.

    Devolve (as linhas com a marca, o processo do jogo, se a tela girou durante a abertura)."""
    antes = tela_agora()
    a.marcar(passo)
    a.abrir_pela_lista()
    comeco = time.monotonic()
    viu = []
    while time.monotonic() - comeco < limite:
        viu = [linha for linha in desde_a_marca(passo) if marca in linha]
        if viu or (time.monotonic() - comeco > 25 and not a.pid()):
            break   # (escreveu a marca; ou o jogo já fechou e não adianta esperar)
        time.sleep(3)
    return viu, a.pid(), antes != tela_agora()


def mostrar_o_fechamento(a: "Aparelho", passo: str, maximo: int = 90) -> None:
    """Põe no log TUDO o que o Android escreveu entre o jogo nascer e morrer (para ver quem fechou o jogo)."""
    linhas = desde_a_marca(passo)
    nasceu = next((i for i, linha in enumerate(linhas) if "Start proc" in linha and a.pacote in linha), 0)
    morreu = next((i for i, linha in enumerate(linhas) if i > nasceu and "has died" in linha and a.pacote in linha),
                  len(linhas) - 1)
    trecho = linhas[max(0, nasceu - 6):morreu + 4]
    log(f"   o registro inteiro do Android entre o jogo nascer e fechar ({len(trecho)} linhas"
        + (f", as últimas {maximo}" if len(trecho) > maximo else "") + "):")
    for linha in trecho[-maximo:]:
        log("      : " + linha[:240])


# Quanto esperar depois de instalar: o Android ainda passa alguns segundos avisando os outros programas do
# aplicativo novo. Ninguém abre um jogo no mesmo segundo em que o instalou.
ASSENTAR_DEPOIS_DE_INSTALAR = 12
ABERTURAS_POR_APK = 3


def abrir_um(apk: Path, ficha: dict, provas: Path, rotulo: str, abi: str) -> tuple:
    """Instala o mini-jogo para rodar o motor de `abi`, abre e espera a marca que o código dele escreve;
    depois fecha e abre de novo (ABERTURAS_POR_APK ao todo).

    Devolve (defeitos, limite do emulador): com limite, este motor não foi provado AQUI (nem reprovado)."""
    pacote, marca = ficha["pacote"], ficha["marca"]
    a = Aparelho(pacote, provas)
    defeitos = []

    def conferir(certo, frase, detalhe=""):
        log(f"   {'✔' if certo else '✘'} {frase}" + (f"  [{detalhe}]" if detalhe and not certo else ""))
        if not certo:
            defeitos.append(f"{rotulo}: {frase}" + (f" [{detalhe}]" if detalhe else ""))
        return bool(certo)

    def o_que_escreveu(passo: str) -> None:
        log("   o que o jogo escreveu no registro do Android:")
        do_jogo = [linha[:260] for linha in desde_a_marca(passo)
                   if re.search(r"godot|Godot|" + re.escape(pacote), linha)]
        for linha in do_jogo[-40:] or ["(nada)"]:
            log("      " + linha)
        mostrar_o_fechamento(a, passo)

    log(f"--- {rotulo}: {apk.name} ({apk.stat().st_size / 1e6:.1f} MB), motor de {abi}")
    adb("uninstall", pacote)
    adb("logcat", "-c")
    instalou = instalar(apk, "--abi", abi)
    if not conferir("Success" in instalou, f"o APK instala para rodar o motor de {abi}", instalou[-300:]):
        return defeitos, ""
    usado = re.search(r"primaryCpuAbi=(\S+)", sh("dumpsys", "package", pacote))
    conferir(bool(usado) and usado.group(1) == abi, f"o Android vai rodar o motor de {abi}",
             usado.group(1) if usado else "não disse")
    time.sleep(ASSENTAR_DEPOIS_DE_INSTALAR)
    viu, pid, girou = abrir_e_esperar(a, marca, rotulo)
    caiu = a.mostrar_quedas("ao abrir")
    limite = limite_do_tradutor(desde_a_marca(rotulo), rodou=bool(viu)) if caiu else ""
    if limite:
        log(f"   LIMITE DO EMULADOR: {limite}. Aqui este motor não foi provado (nem reprovado).")
    else:
        conferir(bool(viu), f"o código criptografado do jogo rodou (escreveu “{marca}”)")
        if viu:
            log("      " + viu[0][:200])
        conferir(bool(pid), "o jogo continua aberto")
        conferir(not caiu, "o jogo não caiu")
        if girou:
            log("      (a tela girou durante a abertura)")
        if not viu:
            o_que_escreveu(rotulo)
    log("   foto: " + a.foto(rotulo))
    for vez in range(2, ABERTURAS_POR_APK + 1):
        if limite or defeitos:
            break
        a.fechar_a_forca()
        time.sleep(3)
        passo = f"{rotulo}-vez-{vez}"
        viu, pid, girou = abrir_e_esperar(a, marca, passo)
        caiu = a.mostrar_quedas(f"ao abrir pela {vez}ª vez")
        if not conferir(bool(viu) and bool(pid) and not caiu,
                        f"fechado e aberto de novo ({vez}ª vez), o código criptografado rodou e o jogo ficou aberto",
                        "a tela girou durante a abertura" if girou else ""):
            o_que_escreveu(passo)
    (provas / f"{rotulo}-registro.txt").write_text(adb("logcat", "-d", "-v", "time", tempo=180), encoding="utf-8")
    adb("uninstall", pacote)
    return defeitos, limite


def experimento_da_abertura(apk: Path, ficha: dict, provas: Path, abi: str, nome: str) -> None:
    """DIAGNÓSTICO (não conta como defeito): o que faz um jogo do Godot 3 fechar ao abrir neste emulador?

    No emulador de celular com Android 14 um mini-jogo do Godot 3 às vezes fecha meio segundo depois de aberto:
    o Android destrói a janela dele logo na partida, e o Godot 3 fecha o processo quando a janela é destruída.
    Aqui as duas suspeitas são separadas e depois juntadas: a tela GIRAR ao abrir (o que uma TV Box não faz) e
    o jogo ser aberto no mesmo segundo em que foi INSTALADO (o que ninguém faz)."""
    pacote, marca = ficha["pacote"], ficha["marca"]
    a = Aparelho(pacote, provas)
    log(f"=== DIAGNÓSTICO (não conta como defeito): o que fecha o Godot 3 ao abrir neste emulador ({nome}, {abi})")

    def rodada(sigla: str, titulo: str, vezes: int, instalar_antes: bool) -> None:
        fecharam, giros, mostrou = 0, 0, False
        for vez in range(1, vezes + 1):
            if instalar_antes:
                adb("uninstall", pacote)
                instalar(apk, "--abi", abi)
            else:
                a.fechar_a_forca()
                time.sleep(3)
            passo = f"experimento-{sigla}-{vez}"
            viu, pid, girou = abrir_e_esperar(a, marca, passo, limite=60)
            giros += 1 if girou else 0
            if not (viu and pid):
                fecharam += 1
                if not mostrou:
                    mostrou = True
                    mostrar_o_fechamento(a, passo)
        log(f"    {titulo}: {vezes} aberturas, {fecharam} fecharam (a tela girou em {giros})")

    adb("uninstall", pacote)
    instalar(apk, "--abi", abi)
    time.sleep(ASSENTAR_DEPOIS_DE_INSTALAR)
    log(f"    tela solta: {'x'.join(str(n) for n in prender_a_tela(False))} com a lista de aplicativos na frente")
    rodada("solta", "tela SOLTA (gira ao abrir), jogo já instalado", 4, instalar_antes=False)
    rodada("solta-instalado-agora", "tela SOLTA (gira ao abrir), jogo aberto no segundo seguinte à instalação", 4,
           instalar_antes=True)
    log(f"    tela presa deitada: {'x'.join(str(n) for n in prender_a_tela(True))}")
    rodada("presa", "tela PRESA deitada, jogo aberto no segundo seguinte à instalação", 3, instalar_antes=True)
    a.fechar_a_forca()
    adb("uninstall", pacote)


def criptografados(args) -> int:
    pasta = Path(args.pasta)
    provas = Path(args.saida)
    provas.mkdir(parents=True, exist_ok=True)
    adb("wait-for-device", tempo=300)
    processadores = [p.strip() for p in sh("getprop", "ro.product.cpu.abilist").split(",") if p.strip()]
    log(f"=== Android {sh('getprop', 'ro.build.version.release')} (API {sh('getprop', 'ro.build.version.sdk')}), "
        f"processadores: {', '.join(processadores)}")
    # A tela presa deitada, como a de uma TV Box: lá ela não gira nunca. (O emulador é um celular em pé.)
    largura, altura = prender_a_tela(True)
    log(f"    tela: {sh('wm', 'size').replace(chr(10), ' ')}; como o Android a mostra agora: {largura}x{altura}"
        + ("" if largura > altura else "  -- ATENÇÃO: o emulador não deixou a tela deitada"))

    resultados = []
    limites = []
    for ficha_do_mini in sorted(pasta.rglob("mini-*.json")):
        ficha = json.loads(ficha_do_mini.read_text(encoding="utf-8"))
        apk = ficha_do_mini.with_suffix(".apk")
        nome = f"{ficha_do_mini.stem}-godot-{ficha.get('godot', '?')}"
        log(f"=== {ficha.get('titulo', nome)}, Godot {ficha.get('godot', '?')}: montado como {ficha.get('arquivo')}; "
            f"criptografado: {'sim' if ficha.get('criptografado') else 'NÃO'}; motor: {ficha.get('motor', '?')}")
        no_apk = motores_do_apk(apk)
        rodam = [abi for abi in no_apk if abi in processadores]
        if not ficha.get("criptografado"):
            resultados.append((nome, ["o APK chegou SEM criptografia: abrir não provaria o motor"]))
            continue
        if not rodam:
            resultados.append((nome, [f"este emulador não roda nenhum dos motores do APK ({', '.join(no_apk)})"]))
            continue
        provados = 0
        for abi in rodam:
            rotulo = f"{nome}-{abi}"
            defeitos, limite = abrir_um(apk, ficha, provas, rotulo, abi)
            if limite:
                limites.append((rotulo, limite))
                continue
            provados += 0 if defeitos else 1
            resultados.append((rotulo, defeitos))
        if not provados and not any(r.startswith(nome + "-") and d for r, d in resultados):
            # (todos os motores deste APK pararam no tradutor do emulador: aqui não ficou provado nada dele)
            resultados.append((nome, ["nenhum motor deste APK rodou neste emulador (só limites do tradutor)"]))

    # O roteiro do quiosque roda com a tela SOLTA, como um celular: é a condição mais dura (a tela gira a cada
    # abertura do jogo) e é a mesma das provas anteriores.
    prender_a_tela(False)
    for ficha_do_jogo in sorted(pasta.rglob("jogo.json")):
        log(f"=== O roteiro do quiosque com o jogo criptografado ({ficha_do_jogo.parent.name})")
        parou = [limite for rotulo, limite in limites if "godot-3" in rotulo and "instrução básica" in limite]
        if parou:       # (o jogo do quiosque é do mesmo motor: cairia no tradutor a cada abertura)
            limites.append((f"quiosque-{ficha_do_jogo.parent.name}", parou[0]))
            log(f"   LIMITE DO EMULADOR: {parou[0]}. Este roteiro é provado no Android 14 e no trabalho “Quiosque”.")
            continue
        codigo = provar(argparse.Namespace(pasta=str(ficha_do_jogo.parent), saida=str(provas)))
        resultados.append((f"quiosque-{ficha_do_jogo.parent.name}",
                           [] if codigo == 0 else ["o roteiro do quiosque não passou (está contado acima)"]))

    for ficha_do_mini in sorted(pasta.rglob("mini-*.json")):
        ficha = json.loads(ficha_do_mini.read_text(encoding="utf-8"))
        apk = ficha_do_mini.with_suffix(".apk")
        rodam = [abi for abi in motores_do_apk(apk) if abi in processadores]
        if str(ficha.get("godot", "")).startswith("3.") and ficha.get("criptografado") and rodam:
            try:
                experimento_da_abertura(apk, ficha, provas, rodam[0], ficha_do_mini.stem)
            except Exception as exc:   # (é só diagnóstico: nunca derruba a prova)
                log(f"    o diagnóstico parou: {type(exc).__name__}: {exc}")
            break

    log("=== RESUMO DOS CRIPTOGRAFADOS")
    if not resultados:
        log("FALHOU: não chegou nenhum APK criptografado para abrir")
        return 1
    falhou = False
    for rotulo, defeitos in resultados:
        log(f"   {rotulo}: " + ("TUDO CERTO" if not defeitos else f"{len(defeitos)} defeito(s)"))
        for defeito in defeitos:
            falhou = True
            log(f"      FALHOU: {defeito}")
    for rotulo, limite in limites:
        log(f"   {rotulo}: NÃO PROVADO AQUI -- LIMITE DO EMULADOR: {limite}")
    log("TUDO CERTO" if not falhou else "FALHOU")
    return 1 if falhou else 0


def onde_esta_o_ativar(registro: str):
    """Onde a sonda diz que está o botão ATIVAR (None se ela não disse)."""
    achados = re.findall(r"LSBOTAO x=(-?\d+) y=(-?\d+)", registro)
    return tuple(int(n) for n in achados[-1]) if achados else None


def fechar_aviso_do_aparelho() -> bool:
    """O Android do emulador às vezes avisa que um programa DELE parou ("Messenger has stopped"), por cima do jogo:
    o serial ia para o aviso. O operador o fecharia; o robô também. Havia um?"""
    qual = lambda: re.search(r"Application (?:Error|Not Responding): *[\w.]*", " ".join(re.findall(
        r"mCurrentFocus=.*", sh("dumpsys", "window", "windows") + sh("dumpsys", "window", "displays"))))
    aviso = havia = qual()
    for _ in range(4):
        if not aviso:
            break
        log(f"   aviso do próprio aparelho por cima do jogo ({aviso[0]}): fecho")
        sh("am", "broadcast", "-a", "android.intent.action.CLOSE_SYSTEM_DIALOGS")
        time.sleep(2)
        aviso = qual()
    return bool(havia)


def digitar_o_serial(a: "Aparelho", serial: str, livre, botao=lambda: None) -> bool:
    """Digita o serial na tela de ativação, como o operador, até `livre()` dizer que o jogo foi liberado.

    `botao()`: onde está o ATIVAR agora, se a prova souber -- é onde o operador toca com o teclado fechado."""
    for vez in range(4):
        fechar_aviso_do_aparelho()
        if not a.jogo_na_frente():      # (há jogo que abre uma tela do Android por cima, na primeira vez)
            log("   por cima do jogo: " + a.na_frente() + " (volto para o jogo)")
            a.tecla("BACK")
            time.sleep(4)
            if not a.jogo_na_frente():
                a.abrir_pela_lista()
                time.sleep(6)
        if vez:     # (o que foi digitado pode ter ido para um aviso do Android: apaga e digita de novo)
            sh("input", "keyevent", "KEYCODE_MOVE_END", *["KEYCODE_DEL"] * 24)
            time.sleep(1)
        sh("input", "text", serial)
        time.sleep(2)
        log("   serial digitado" + (" de novo" if vez else "") + "; foto: " + a.foto("digitado"))
        a.tecla("ENTER")
        if esperar(livre, 8):
            return True
        # (o Enter do robô não chega ao jogo no Android 7.1: toca no ✓ do teclado, ou no ATIVAR se ele está fechado)
        onde = botao()
        if onde and "mInputShown=true" not in sh("dumpsys", "input_method"):
            log(f"   teclado fechado: tocando no ATIVAR, em {onde}")
            a.tocar(onde)
            if esperar(livre, 12):
                return True
        largura, altura = tela_agora()
        log(f"   tocando no ✓ do teclado ({largura}x{altura})")
        sh("input", "tap", int(largura * 0.95), int(altura * 0.95))
        if esperar(livre, 12):
            return True
        if "mInputShown=true" in sh("dumpsys", "input_method"):
            a.tecla("BACK")     # (teclado de TV não tem o ✓ naquele canto: fecha, e na próxima toca no ATIVAR)
            time.sleep(1)
        log(f"   o serial não entrou ({vez + 1}ª vez): na frente {a.na_frente()}; foto: {a.foto(f'serial{vez}')}")
    return False


# ====================================================================== ligar com o aparelho; perguntas só depois do ativador
def nada_perguntado(a: "Aparelho", conferir, segundos: int = 45) -> None:
    """Com a tela do serial aberta, o Android não pode pôr nada por cima dela nem oferecer o jogo como tela inicial."""
    por_cima, fim = [], time.monotonic() + segundos     # (o Dragon Bowling perguntava aos 20 e poucos segundos)
    while time.monotonic() < fim:
        frente = a.na_frente()
        if frente and not frente.startswith(f"{a.pacote}/") and frente not in por_cima:
            por_cima.append(frente)
            log("   por cima da ativação: " + frente + "; foto: " + a.foto(f"por-cima{len(por_cima)}"))
        time.sleep(1.5)
    conferir(not por_cima, f"{segundos} s na tela do serial, e o Android não perguntou nada", ", ".join(por_cima))
    conferir(a.pacote not in a.candidatos("HOME"), "…nem oferece o jogo como tela inicial antes do serial")
    fechadas = [x.split("desligada: ", 1)[1].strip() for x in adb("logcat", "-d", "-s", "LazerLigar", tempo=120).splitlines()
                if "ate a ativacao, desligada: " in x]
    if fechadas:
        log("   portas do jogo fechadas até a ativação: " + ", ".join(sorted(set(fechadas))))


def sobrepor_dado(a: "Aparelho") -> bool:
    return bool(re.search(r"SYSTEM_ALERT_WINDOW: allow", sh("appops", "get", a.pacote, "SYSTEM_ALERT_WINDOW")))


def permitir_na_pagina(a: "Aparelho") -> bool:
    """Na página "Sobrepor a outros apps", faz o que o operador faz: acha o jogo na lista (do Android 11 em diante ela
    abre na lista), toca nele e liga a chave. Responde se o Android passou a permitir."""
    palavras = lambda texto: set(re.findall(r"\w+", html.unescape(texto).lower()))
    # (o nome no aparelho pode ser o que está entre parênteses: "Gol Flash Arena (Olho no Lance)")
    nomes = [n for n in map(palavras, re.split(r"[()]", a.titulo.split("\u2014")[0])) if n]
    parece = lambda texto: any(len(palavras(texto) & n) * 2 > len(palavras(texto) | n) for n in nomes)
    vistos, tocou = [], False
    for _ in range(14):
        sh("uiautomator", "dump", "/sdcard/lsprova.xml", tempo=40)
        nos = []
        for no in re.findall(r"<node [^>]*>", sh("cat", "/sdcard/lsprova.xml")):
            onde = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', no)
            if onde:
                nos.append((no, tuple(map(int, onde.groups()))))
        meio = lambda c: ((c[0] + c[2]) // 2, (c[1] + c[3]) // 2)
        chave = next(((no, c) for no, c in nos if 'checkable="true"' in no), None)
        if chave:
            if 'checked="true"' not in chave[0]:
                a.tocar(meio(chave[1]))
                time.sleep(2)
            return sobrepor_dado(a)
        textos = [(re.search(r'\btext="([^"]+)"', no), c) for no, c in nos]
        textos = [(html.unescape(m.group(1)), c) for m, c in textos if m]
        vistos += [x for x, _ in textos if x not in vistos]
        achado = next((c for x, c in textos if parece(x)), None)
        # (na página do jogo o nome dele está no alto e, com a tela deitada, a chave fica mais embaixo: aí é rolar)
        tocou = bool(achado) and not tocou
        if tocou:
            a.tocar(meio(achado))
            time.sleep(3)
        elif nos:
            largura, altura = max(c[2] for _, c in nos), max(c[3] for _, c in nos)
            sh("input", "swipe", largura // 2, altura * 3 // 4, largura // 2, altura // 3, 500)
            time.sleep(2)
        else:
            time.sleep(2)
    log("      (não achei o jogo ou a chave na página; o que estava escrito: " + " | ".join(vistos)[:400] + ")")
    return False


def responder_perguntas(a: "Aparelho", conferir, segundos: int = 110, negar: bool = False) -> int:
    """Liberado o jogo, faz o papel do operador: permite o que o Android perguntar. Do Android 10 em diante uma
    das perguntas tem que ser o "Sobrepor a outros apps": sem ele o jogo não abre sozinho ao ligar.

    Com `negar`, o operador é outro: não permite a câmera nem as fotos (o "Sobrepor", sim). Responde quantas negou."""
    negadas, vistas, sobrepor, fim, parado = 0, [], False, time.monotonic() + segundos, time.monotonic()
    while time.monotonic() < fim:
        frente = a.na_frente()      # (uma leitura só: a página pode abrir entre uma leitura e outra)
        if not frente or frente.startswith(f"{a.pacote}/"):
            if time.monotonic() - parado > (25 if sobrepor or a.sdk < 29 else segundos):
                break       # (há um tempo sem pergunta nenhuma)
            time.sleep(1.5)
            continue
        time.sleep(1.5)     # (a tela acaba de abrir)
        frente = a.na_frente() or frente
        if frente.startswith(f"{a.pacote}/"):
            continue
        vistas.append(frente)
        log(f"   o Android pergunta: {frente}; foto: {a.foto(f'pergunta{len(vistas)}')}")
        if not a.pid() or "launcher" in frente.lower():     # (isso não é pergunta: o jogo fechou ou foi para trás)
            a.por_que()
            break
        if a.sdk >= 29 and "settings" in frente.lower() and not sobrepor_dado(a):
            sobrepor = True
            if permitir_na_pagina(a):
                log("      liguei a chave do jogo na página, como o operador")
            else:       # (o resto da prova continua; o log diz que não foi pela tela)
                log("      dei a permissão pelo comando")
                sh("appops", "set", a.pacote, "SYSTEM_ALERT_WINDOW", "allow")
            for _ in range(4):      # (a chave, a lista, o jogo)
                a.tecla("BACK")
                if esperar(a.jogo_na_frente, 4, 1):
                    break
        else:
            sh("uiautomator", "dump", "/sdcard/lsprova.xml", tempo=40)
            quero = "deny" if negar else "allow"
            achados = re.findall(rf'resource-id="[^"]*:id/(permission_{quero}\w*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
                                 sh("cat", "/sdcard/lsprova.xml"))
            achados.sort(key=lambda x: "one_time" in x[0] or "selected" in x[0])
            if achados:
                nome, *onde = achados[0]
                x1, y1, x2, y2 = map(int, onde)
                log(f"      {'não ' if negar else ''}permito ({nome})")
                a.tocar(((x1 + x2) // 2, (y1 + y2) // 2))
            else:
                a.tecla("BACK")
            if negar and "GrantPermissions" in frente:
                negadas += 1
                if not achados:
                    log("      fechei a pergunta sem responder")
        time.sleep(2.5)
        parado = time.monotonic()
    log("   depois do serial o Android perguntou: " + (", ".join(vistas) or "nada"))
    if a.sdk >= 29:
        conferir(sobrepor, "depois do serial, o Android pede o “Sobrepor a outros apps” (é o que deixa abrir ao ligar)")
        conferir(sobrepor_dado(a), "…e a permissão fica dada")
    conferir(esperar(a.jogo_na_frente, 20, 2), "respondidas as perguntas, o jogo está na frente", a.na_frente())
    return negadas


def pergunta_de_novo_a_mao(a: "Aparelho", conferir) -> None:
    """O que o operador negou não volta quando o aparelho liga; volta quando alguém abre o jogo à mão."""
    ligado = lambda: float((sh("cat", "/proc/uptime").split() or ["0"])[0])
    while 0 < ligado() < 190:       # (a peça considera "acabou de ligar" os primeiros 3 minutos)
        time.sleep(5)
    a.fechar_a_forca()
    a.abrir_pela_lista()
    conferir(esperar(lambda: "GrantPermissions" in a.na_frente(), 60, 1),
             "aberto à mão, o Android volta a perguntar o que foi negado", a.na_frente())


def desligar_e_ligar(a: "Aparelho") -> bool:
    """Do Android 10 em diante religa pelo próprio Android, que grava tudo antes, como no menu de desligar. O
    "adb reboot" corta: num Android 14 recém-instalado o arquivo das permissões ainda não existe (nasce no primeiro
    desligamento normal) e o "Sobrepor" se perdia."""
    sessao = lambda: sh("cat", "/proc/sys/kernel/random/boot_id", tempo=20)
    antes = sessao()
    adb(*(("shell", "svc", "power", "reboot") if a.sdk >= 29 else ("reboot",)), tempo=30)
    time.sleep(12)
    nova = lambda: re.fullmatch(r"[0-9a-f-]{36}", sessao()) and sessao() != antes
    return bool(esperar(nova, 180, 3) and a.esperar_ligar())


def religar(a: "Aparelho", conferir, tolera: int = 0) -> bool:
    """Desliga e liga o aparelho: o jogo tem que abrir sozinho, sem ninguém tocar em nada, e ficar na frente.

    `tolera`: por quantos segundos uma página do Android pode cobrir o jogo antes de ele voltar sozinho (o Dragon
    Bowling e o Strike Kids abrem a da tela inicial enquanto ninguém os escolhe)."""
    log("   RELIGANDO O APARELHO")
    if not conferir(desligar_e_ligar(a), "o aparelho ligou de novo"):
        return False
    registro_grande()
    ligado = time.monotonic()
    abriu = conferir(esperar(lambda: a.jogo_na_frente() and a.pid(), 150, 3), "ao ligar, o jogo abre SOZINHO",
                     f"na frente: {a.na_frente()}")
    if abriu:
        log(f"   aberto {time.monotonic() - ligado:.0f} s depois de o Android terminar de ligar")
        # (a tela da TV Box termina de carregar depois e podia ficar por cima: olha o tempo todo)
        fim, coberto, por_cima = time.monotonic() + (110 if tolera else 45), 0.0, []
        antes = time.monotonic()
        while time.monotonic() < fim:
            time.sleep(2)
            frente, agora = a.na_frente(), time.monotonic()
            if not frente.startswith(f"{a.pacote}/"):
                coberto += agora - antes
                if frente not in por_cima:
                    por_cima.append(frente)
                    log(f"   {agora - ligado:.0f} s depois de ligar, por cima do jogo: {frente or 'nada'}; foto: "
                        + a.foto(f"coberto{len(por_cima)}"))
            antes = agora
        certo = coberto <= tolera + 6 if tolera else not por_cima or (coberto < 6 and a.jogo_na_frente())
        abriu = conferir(certo and a.jogo_na_frente() and a.pid(), "…e continua na frente"
                         + (f" (ou volta sozinho em até {tolera} s)" if tolera else ""),
                         f"coberto por {coberto:.0f} s: {', '.join(por_cima)}; agora na frente: {a.na_frente()}")
        if por_cima:
            log(f"   ficou coberto por {coberto:.0f} s no total")
        conferir(not any("GrantPermissions" in x for x in por_cima), "…sem nenhuma pergunta de permissão por cima do jogo")
        for linha in [x for x in adb("logcat", "-d", "-s", "LazerLigar", tempo=120).splitlines() if "nao pergunta" in x][-2:]:
            log("      : " + linha[-160:])
    log("   sobrepor a outros apps: " + (" ".join(sh("appops", "get", a.pacote, "SYSTEM_ALERT_WINDOW").split())[:160] or "?"))
    if not abriu:
        for linha in [x for x in adb("logcat", "-d", "-v", "time", tempo=180).splitlines() if re.search(
                r"LazerLigar|Background activity|BOOT_COMPLETED|Ligou|ActivityTaskManager.*START|ActivityManager.*START|"
                + re.escape(a.pacote), x)][:60]:
            log("      : " + linha[:230])
    return bool(abriu)


def so_a_do_jogo(a: "Aparelho", apk: Path, serial: str, conferir) -> None:
    """A TV Box preparada pelo PREPARAR_TV.bat de um jogo está com a tela inicial de fábrica desligada, e o jogo é
    trocado pelo APK do Gerador: a tela inicial que ele traz é a única do aparelho e não pode ser desligada."""
    fabrica = sorted({x.split("/", 1)[0].strip() for x in a.candidatos("HOME").splitlines() if "/" in x}
                     - {a.pacote, "android", "com.android.settings", "com.android.tv.settings"})
    log("   SEM A TELA INICIAL DE FÁBRICA: " + ", ".join(fabrica))
    adb("uninstall", a.pacote, tempo=120)
    try:
        for pacote in fabrica:
            log("      " + sh("pm", "disable-user", "--user", "0", pacote).strip()[:160])
        if not conferir("Success" in instalar(apk), "o APK instala na TV Box sem a tela de fábrica"):
            return
        time.sleep(ASSENTAR_DEPOIS_DE_INSTALAR)
        a.marcar("sozinha")
        a.abrir_pela_lista()
        sonda = lambda: re.findall(r"LSSONDA quadros=\d+ parado=(\w+)", "\n".join(desde_a_marca("sozinha")))
        conferir(esperar(sonda, 120), "…e abre")
        time.sleep(8)
        conferir(a.pacote in a.candidatos("HOME"), "antes do serial, a tela inicial do jogo (a única) continua ligada")
        digitar_o_serial(a, serial, lambda: sonda() and sonda()[-1].lower() == "false",
                         lambda: onde_esta_o_ativar("\n".join(desde_a_marca("sozinha"))))
        conferir(sonda() and sonda()[-1].lower() == "false", "…o serial libera o jogo")
        time.sleep(12)
        conferir(a.pacote in a.candidatos("HOME"), "…e depois do serial ela também continua")
        for linha in adb("logcat", "-d", "-s", "LazerLigar", tempo=120).splitlines()[-8:]:
            log("      : " + linha[:200])
    finally:
        for pacote in fabrica:
            sh("pm", "enable", pacote)


# ====================================================================== o arquivo FINAL, o que vai para a máquina
def finais(args) -> int:
    """Os APKs que o .exe do Gerador montou (criptografados, com o motor ARM), sem mexer em nada neles.

    Com a trava: a ativação aparece, o serial é digitado, o jogo começa e, aberto de novo, não pede mais nada.
    Sem a trava: a ativação não aparece em momento nenhum. Quem diz o que está na tela é a foto dela.
    Instalados sem permissão nenhuma, como na máquina: o Android só pergunta depois do serial. E, religando o
    aparelho, o jogo abre sozinho."""
    from lsgerador.axml import Axml
    from PIL import Image
    import tela_da_trava
    pasta, provas = Path(args.pasta), Path(args.saida)
    provas.mkdir(parents=True, exist_ok=True)
    adb("wait-for-device", tempo=300)
    registro_grande()
    prender_a_tela(True)
    defeitos = []

    def tela():
        dados = adb("exec-out", "screencap", "-p", tempo=60, cru=True)
        return Image.open(io.BytesIO(dados)).convert("RGB") if dados.startswith(b"\x89PNG") else None

    def conferir(certo, frase, detalhe=""):
        log(f"   {'✔' if certo else '✘'} {frase}" + (f"  [{detalhe}]" if detalhe and not certo else ""))
        if not certo:
            defeitos.append(f"{rotulo}: {frase}")
        return bool(certo)

    fichas = sorted(pasta.glob("*.json"))
    fila, repetido = list(fichas), False
    while fila:
        arquivo = fila.pop(0)
        antes = len(defeitos)
        ficha = json.loads(arquivo.read_text(encoding="utf-8"))
        apk, serial = arquivo.with_suffix(".apk"), ficha["serial"]
        rotulo = ("com serial" if serial else "SEM serial") + (
            "" if ficha.get("criptografado", True) else ", sem criptografia") + (", de novo" if repetido and not fila else "")
        with zipfile.ZipFile(apk) as zf:
            x = Axml(zf.read("AndroidManifest.xml"))
            pacote = x.atributo(x.raiz(), "package", android=False)
        a = Aparelho(pacote, provas, ficha["titulo"])
        a.foto_no_log = True
        nome = arquivo.stem.rsplit("-", 1)[-1]
        log(f"=== {ficha['titulo']} {rotulo}, no Android {sh('getprop', 'ro.build.version.release')}: {ficha['arquivo']} "
            f"({apk.stat().st_size / 1e6:.0f} MB; motores: {', '.join(motores_do_apk(apk))})")
        disse = instalar(apk)
        if not conferir("Success" in disse, "o APK instala", disse[-300:]):
            continue
        time.sleep(ASSENTAR_DEPOIS_DE_INSTALAR)
        a.abrir_pela_lista()

        def ver_o_jogo(segundos, quando) -> bool:
            """O jogo fica na tela esse tempo todo, sem a trava e sem cair."""
            comeco = time.monotonic()
            fim, viu_a_trava, foto, vazias = comeco + segundos, 0.0, None, []
            while time.monotonic() < fim or (vazias and vazias[-1] == "agora" and time.monotonic() < fim + 45):
                # (uma foto pode cair bem na passagem de uma tela para outra: aí olha mais um pouco, e conta quanto durou)
                foto = tela() or foto
                vazias = [x for x in vazias if x != "agora"]
                if foto is not None and tela_da_trava.cores(foto) <= 20:
                    vazias += [f"{time.monotonic() - comeco:.0f} s", "agora"]
                if foto is not None and tela_da_trava.na_trava(foto):
                    viu_a_trava = tela_da_trava.parte_da_trava(foto)
                    break
                time.sleep(4)
            log(f"   {quando}: na frente {a.na_frente()}; foto: {a.foto(nome + '-' + quando.split()[0])}")
            if vazias:
                log(f"   {quando}, tela vazia aos: {', '.join(x for x in vazias if x != 'agora')}")
            certo = conferir(not viu_a_trava, f"{quando}, a tela do serial não aparece", f"{viu_a_trava:.0%} da tela")
            certo &= conferir(not a.mostrar_quedas(quando), f"{quando}, o jogo não caiu")
            certo &= conferir(a.pid(), f"{quando}, o jogo continua aberto")
            certo &= conferir(foto is not None and tela_da_trava.cores(foto) > 20, f"{quando}, o jogo está desenhando")
            if not certo:
                a.por_que()
            return certo

        if serial:
            pediu = esperar(lambda: (lambda f: f is not None and tela_da_trava.na_trava(f))(tela()), 240, 3)
            log("   foto: " + a.foto(nome + "-ativacao"))
            if conferir(pediu, "o jogo abre pedindo o serial"):
                nada_perguntado(a, conferir)
                livre = lambda: (lambda f: f is not None and not tela_da_trava.na_trava(f))(tela())
                if conferir(digitar_o_serial(a, serial, livre), "com o serial digitado, o jogo é liberado"):
                    responder_perguntas(a, conferir)
                    ver_o_jogo(30, "depois do serial")
                    a.fechar_a_forca()
                    a.abrir_pela_lista()
                    ver_o_jogo(50, "aberto de novo")
                    if religar(a, conferir):
                        ver_o_jogo(20, "ligando o aparelho")
        else:
            esperar(lambda: (lambda f: f is not None and a.jogo_na_frente() and tela_da_trava.cores(f) > 20)(tela()), 240, 3)
            negadas = responder_perguntas(a, conferir, negar=True)
            ver_o_jogo(45, "sem serial")
            if religar(a, conferir):
                ver_o_jogo(20, "ligando o aparelho")
                if negadas:
                    pergunta_de_novo_a_mao(a, conferir)
        a.mostrar_quedas("no fim")
        (provas / f"{arquivo.stem}-registro.txt").write_text(adb("logcat", "-d", "-v", "time", tempo=180), encoding="utf-8")
        adb("uninstall", pacote)
        if len(defeitos) > antes and not repetido and arquivo == fichas[0]:
            # o primeiro divide o aparelho com o Android que acabou de ligar. Repetir não apaga o defeito: só diz se é
            # do jogo (acontece de novo) ou da hora em que ele foi aberto
            repetido = True
            fila.append(arquivo)
    if not fichas:
        defeitos.append("não chegou nenhum APK para abrir")
    log("TUDO CERTO" if not defeitos else "FALHOU: " + "; ".join(defeitos))
    return 1 if defeitos else 0


# ====================================================================== as peças Android dos jogos
def pecas(args) -> int:
    """Instala e abre o jogo; o Android tem que contar que cada peça foi carregada, e o jogo fica aberto."""
    pasta, provas = Path(args.pasta), Path(args.saida)
    provas.mkdir(parents=True, exist_ok=True)
    adb("wait-for-device", tempo=300)
    registro_grande()
    prender_a_tela(True)
    ficha = json.loads((pasta / "jogo.json").read_text(encoding="utf-8"))
    pacote, titulo = ficha["pacote"], ficha["titulo"]
    a = Aparelho(pacote, provas, titulo)
    log(f"=== {titulo} no Android {sh('getprop', 'ro.build.version.release')}: {ficha['arquivo']}")
    defeitos = []

    def conferir(certo, frase, detalhe=""):
        log(f"   {'✔' if certo else '✘'} {frase}" + (f"  [{detalhe}]" if detalhe and not certo else ""))
        if not certo:
            defeitos.append(frase)
        return bool(certo)

    instalou = instalar(pasta / "jogo-emulador.apk")
    if conferir("Success" in instalou, "o APK instala", instalou[-300:]):
        time.sleep(ASSENTAR_DEPOIS_DE_INSTALAR)
        oferecia = a.pacote in a.candidatos("HOME")     # (o Gol Flash Arena traz a dele desligada de fábrica)
        a.marcar("pecas")
        a.abrir_pela_lista()
        aberto = lambda: [nome for nome in ficha["plugins"] if not any(
            re.search(rf"Completed initialization for Godot plugin {nome}\b", linha) for linha in registro())]
        registro = lambda: desde_a_marca("pecas")
        esperar(lambda: not aberto() or not a.pid(), 90)
        time.sleep(40)             # (o jogo passa da abertura para o menu)
        linhas = registro()
        for linha in linhas:
            if re.search(r"GodotPluginRegistry|Unable to load|SCRIPT ERROR|UnsatisfiedLink|ClassNotFound|NoClassDef", linha):
                log("      | " + linha[:220])
        if not ficha["plugins"]:    # (o Lazer Shot chama a câmera só na hora da foto: nada para o Godot carregar antes)
            log("   este jogo não tem plugin: aqui só se prova que ele abre e fica aberto com as peças dentro")
        for nome in aberto():
            conferir(False, f"o Godot carregou a peça {nome}")
        for nome in set(ficha["plugins"]) - set(aberto()):
            conferir(True, f"o Godot carregou a peça {nome}")
        conferir(not any("Unable to load Godot plugin" in linha for linha in linhas), "nenhuma peça foi recusada")
        conferir(not a.mostrar_quedas("ao abrir"), "o jogo não caiu")
        conferir(a.pid(), "o jogo continua aberto depois de 40 segundos")
        a.foto_no_log = True
        log("   na frente: " + a.na_frente() + "; foto: " + a.foto("aberto"))

        # A trava segura o jogo até o serial entrar: sem digitar o serial, "ficou aberto" não prova que ele anda.
        def sonda() -> list:
            return [(int(q), p.lower() == "true", c) for q, p, c in
                    re.findall(r"LSSONDA quadros=(\d+) parado=(\w+) cena=(.*)", "\n".join(registro()))]
        antes = esperar(sonda, 30)
        conferir(antes and antes[-1][1], "sem o serial, o jogo fica parado na trava", str(antes[-1:]))
        nada_perguntado(a, conferir, 20)
        digitar_o_serial(a, ficha["serial"], lambda: sonda() and not sonda()[-1][1],
                         lambda: onde_esta_o_ativar("\n".join(registro())))
        for linha in [x for x in registro() if "LSBOTAO" in x][-1:]:
            log("   a tela de ativação: " + linha.split("LSBOTAO", 1)[1].strip()[:260])
        liberou = sonda()
        if conferir(liberou and not liberou[-1][1], "com o serial digitado, o jogo é liberado", str(liberou[-1:])):
            responder_perguntas(a, conferir)
            time.sleep(15)          # (carrega, aquece, chega ao menu)
            agora = sonda()
            quadros = agora[-1][0] - liberou[-1][0] if agora else 0
            conferir(quadros > 20 and not agora[-1][1], f"o jogo anda depois do serial ({quadros} quadros)")
            conferir(not a.mostrar_quedas("depois do serial"), "o jogo não caiu depois do serial")
            conferir(a.pid(), "o jogo continua aberto depois do serial")
            log(f"   cena: {agora[-1][2] if agora else '?'}; na frente: {a.na_frente()}; foto: {a.foto('jogando')}")
        log("   o que o jogo escreveu:")
        for linha in [x for x in registro() if re.match(r"\w/[Gg]odot\s*\(", x) and "LSSONDA" not in x and "LSBOTAO" not in x][-25:]:
            log("      " + linha[:220])
        (provas / "registro.txt").write_text(adb("logcat", "-d", "-v", "time", tempo=180), encoding="utf-8")
        inicio = next((x.strip() for x in a.candidatos("HOME").splitlines() if x.strip().startswith(a.pacote + "/")), "")
        if oferecia:
            conferir(inicio, "depois do serial, a tela inicial do jogo volta a ser como ele traz")
        if liberou and religar(a, conferir, 35 if inicio and a.sdk < 29 else 0):
            agora = esperar(lambda: re.findall(r"LSSONDA quadros=(\d+) parado=(\w+)", "\n".join(
                adb("logcat", "-d", "-v", "brief", tempo=120).splitlines())), 60, 4)
            conferir(agora and agora[-1][1].lower() == "false", "aberto sozinho, o jogo já está liberado", str(agora[-1:]))
            log("   foto: " + a.foto("religado"))
        if inicio and a.sdk < 30:
            log(f"   O OPERADOR ESCOLHE O JOGO COMO TELA INICIAL: {inicio}")
            resposta = sh("cmd", "package", "set-home-activity", inicio).strip()[:120]
            conferir(esperar(lambda: a.tela_inicial_escolhida().startswith(a.pacote + "/"), 20, 2),
                     "o Android aceitou o jogo como tela inicial", f"{resposta} | {a.tela_inicial_escolhida()}")
            religar(a, conferir)
            so_a_do_jogo(a, pasta / "jogo-emulador.apk", ficha["serial"], conferir)
    log("TUDO CERTO" if not defeitos else f"FALHOU: {'; '.join(defeitos)}")
    return 1 if defeitos else 0


def permissao(args) -> int:
    """Só uma pergunta: o "Sobrepor a outros apps" continua dado depois de religar? Dá de cada jeito (pelo comando e
    tocando na chave, como o operador), diz o que o Android guardou no disco e religa de cada jeito. Só mede."""
    pasta, provas = Path(args.pasta), Path(args.saida)
    provas.mkdir(parents=True, exist_ok=True)
    adb("wait-for-device", tempo=300)
    apk, pacote = pasta / "jogo.apk", json.loads((pasta / "jogo.json").read_text(encoding="utf-8"))["pacote"]
    a = Aparelho(pacote, provas, json.loads((pasta / "jogo.json").read_text(encoding="utf-8"))["titulo"])
    a.foto_no_log = True
    if a.sdk < 29:
        log("antes do Android 10 não há essa pergunta")
        return 0
    log(f"{apk.name} ({pacote}) no Android {sh('getprop', 'ro.build.version.release')}, "
        f"{sh('getprop', 'ro.build.fingerprint')}: {instalar(apk)[-60:]}")

    def estado() -> str:
        return " ".join(sh("appops", "get", pacote, "SYSTEM_ALERT_WINDOW").split())[:120]

    def no_disco() -> str:
        sh("su", "0", "sh", "-c", "'cp /data/system/appops.xml /data/local/tmp/lsops; chmod 644 /data/local/tmp/lsops'")
        texto = sh("su", "0", "sh", "-c", "'abx2xml /data/local/tmp/lsops - 2>/dev/null || cat /data/local/tmp/lsops'")
        achado = re.search(r'<pkg n="' + re.escape(pacote) + r'".*?</pkg>', texto, re.S)
        quando = sh("su", "0", "ls", "-l", "/data/system/appops.xml")
        return f"{quando} | {' '.join(achado.group(0).split())[:300] if achado else 'o jogo não está no arquivo'}"

    def pelo_comando():
        log("   comando: " + (sh("appops", "set", pacote, "SYSTEM_ALERT_WINDOW", "allow") or "sem resposta"))

    def pela_pagina():
        sh("am", "start", "-a", "android.settings.action.MANAGE_OVERLAY_PERMISSION", "-d", f"package:{pacote}")
        time.sleep(6)
        log("   foto: " + a.foto("pagina"))
        log("   " + ("liguei a chave" if permitir_na_pagina(a) else "não consegui pela página"))
        a.tecla("HOME")

    for dar, como, espera, religar_com in (
            (pela_pagina, "na página do Android", 5, ("shell", "svc", "power", "reboot")),
            (pela_pagina, "na página do Android", 25, ("reboot",)),
            (pelo_comando, "pelo comando", 25, ("reboot",))):
        log(f"=== {como}, {espera} s antes de religar com “adb {' '.join(religar_com)}”")
        sh("appops", "set", pacote, "SYSTEM_ALERT_WINDOW", "default")
        log("   antes: " + estado())
        dar()
        log("   dado: " + estado())
        time.sleep(espera)
        log("   no disco: " + no_disco())
        adb(*religar_com)
        time.sleep(12)
        if not a.esperar_ligar():
            log("   o aparelho não ligou de novo")
            return 1
        log("   no disco, ligado de novo: " + no_disco())
        log("   DEPOIS DE RELIGAR: " + estado())
        for linha in [x for x in adb("logcat", "-d", "-v", "time", tempo=120).splitlines()
                      if re.search(r"AppOps|appops", x)][:14]:
            log("      : " + linha[:220])
    return 0


def main() -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="o_que", required=True)
    m = sub.add_parser("montar")
    m.add_argument("--raiz", required=True)
    m.add_argument("--godot", required=True)
    m.add_argument("--modelo", required=True)
    m.add_argument("--saida", required=True)
    m.add_argument("--fonte", default="")
    m.add_argument("--jogo", default="", help="um jogo do catalogo.json (o id da versão), com as peças Android dele")
    p = sub.add_parser("provar")
    p.add_argument("--pasta", required=True)
    p.add_argument("--saida", required=True)
    c = sub.add_parser("criptografados")
    c.add_argument("--pasta", required=True)
    c.add_argument("--saida", required=True)
    n = sub.add_parser("pecas")
    n.add_argument("--pasta", required=True)
    n.add_argument("--saida", required=True)
    f = sub.add_parser("finais")
    f.add_argument("--pasta", required=True, help="os .apk que o .exe do Gerador montou (gerar_pela_tela.py --guardar)")
    f.add_argument("--saida", required=True)
    s = sub.add_parser("permissao")
    s.add_argument("--pasta", required=True)
    s.add_argument("--saida", required=True)
    args = ap.parse_args()
    return {"permissao": permissao, "montar": montar, "provar": provar, "criptografados": criptografados, "pecas": pecas,
            "finais": finais}[args.o_que](args)


if __name__ == "__main__":
    sys.exit(main())
