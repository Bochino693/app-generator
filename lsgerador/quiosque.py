"""O MODO QUIOSQUE no APK: o jogo como TELA INICIAL da TV Box (abre sozinho ao ligar).

O Android não deixa um app abrir sozinho só por estar instalado. O que ele abre
ao ligar -- e a cada toque na tecla Home -- é a "tela inicial"; o jeito certo de
uma máquina abrir direto no jogo é o jogo SER essa tela. Para isso o APK precisa
de três coisas que a exportação comum do Godot não coloca:

  * um complemento em Java (o "LazerQuiosque"), que o jogo chama para ligar e
    desligar o quiosque e para saber se já é a tela inicial;
  * uma tela de entrada (a "Inicio"), que atende a tecla Home e abre o jogo;
  * a marca que faz o jogo aparecer também no início das caixas com Android TV.

O jogo decide: quem usa o quiosque escreve no código
`Engine.get_singleton("LazerQuiosque")`. O Gerador vê isso e, depois de o Godot
exportar, coloca as três coisas no APK:

  1. acrescenta as entradas no AndroidManifest.xml (axml.py);
  2. junta o complemento (modelos/quiosque.dex) ao código Java do motor (d8);
  3. regrava o APK, alinha (zipalign) e assina de novo, com a MESMA chave que o
     Gerador já usa para assinar os APKs deste PC (apksigner).

As ferramentas (d8, zipalign, apksigner) são as do Android SDK que o Gerador já
baixa para montar APK; o Java é o dele. Nada é recompilado: leva segundos.

A Inicio entra DESLIGADA no manifesto: o jogo só vira candidato a tela inicial
depois de abrir uma vez e pedir (nas configurações dele, QUIOSQUE = SIM). Um
APK que nem chega a abrir nunca toma a tela inicial do aparelho.

Os fontes Java estão em ferramentas_dev/quiosque; ferramentas_dev/compilar_quiosque.py
gera o modelos/quiosque.dex.
"""
from __future__ import annotations

import os
import re
import shutil
import zipfile
from pathlib import Path

from . import convertidos
from .axml import Axml, ErroAxml, Referencia
from .trava import pasta_modelos
from .util import Cancelado, ErroGerador, apagar_pasta, eh_windows, rodar, sha256_arquivo, trocar_de_lugar

#: O nome pelo qual o jogo chama o complemento: Engine.get_singleton("LazerQuiosque").
NOME = "LazerQuiosque"
CLASSE = "br.com.lazersport.kids.Quiosque"
INICIO = "br.com.lazersport.kids.Inicio"
#: A entrada do manifesto pela qual o Godot 3 acha os complementos do APK.
META = "org.godotengine.plugin.v1." + NOME
#: O complemento pronto, no formato do Android.
DEX = pasta_modelos() / "quiosque.dex"

_TEMA_SEM_TELA = Referencia(0x01030055)  # @android:style/Theme.NoDisplay
_PRINCIPAL = "android.intent.action.MAIN"
_LISTA_DE_APPS = "android.intent.category.LAUNCHER"
_LISTA_DA_TV = "android.intent.category.LEANBACK_LAUNCHER"
_TECLA_HOME = "android.intent.category.HOME"
_PADRAO = "android.intent.category.DEFAULT"
_PEDIDO = re.compile(rb"""["']LazerQuiosque["']""")
_DEX = re.compile(r"classes\d*\.dex")
_ASSINATURA = re.compile(r"META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))", re.IGNORECASE)
#: O que o complemento usa do motor do Godot: tem que estar no código Java do APK.
_DO_MOTOR = b"Lorg/godotengine/godot/plugin/GodotPlugin;"
_SENHA = "LSGERADOR_SENHA_DA_ASSINATURA"


def _classe_no_dex(classe: str) -> bytes:
    return ("L" + classe.replace(".", "/") + ";").encode("ascii")


# ------------------------------------------------------------------ o jogo pede?
def jogo_pede(projeto: Path) -> bool:
    """O código do jogo chama o complemento do quiosque? (procura "LazerQuiosque" nos .gd)"""
    from .verificar import arquivos_do_projeto  # (aqui dentro: o verificar também usa este módulo)
    projeto = Path(projeto)
    for relativo in arquivos_do_projeto(projeto):
        if relativo.suffix.lower() != ".gd":
            continue
        try:
            if _PEDIDO.search((projeto / relativo).read_bytes()):
                return True
        except OSError:
            continue
    return False


# ------------------------------------------------------------------ o manifesto
def _tela_principal(x: Axml, app: int) -> tuple:
    """(posição do intent-filter, categorias) da tela que abre o jogo: a que tem MAIN + LAUNCHER."""
    for tela in x.filhos(app, "activity"):
        for filtro in x.filhos(tela, "intent-filter"):
            acoes = {x.atributo(i, "name") for i in x.filhos(filtro, "action")}
            categorias = {x.atributo(i, "name") for i in x.filhos(filtro, "category")}
            if _PRINCIPAL in acoes and _LISTA_DE_APPS in categorias:
                return filtro, categorias
    raise ErroAxml("não achei no manifesto a tela que abre o jogo")


def _aplicacao(x: Axml) -> int:
    raiz = x.raiz()
    apps = x.filhos(raiz, "application") if x.nome(raiz) == "manifest" else []
    if len(apps) != 1:
        raise ErroAxml("o manifesto não tem o elemento <application>")
    return apps[0]


def _entrada_do_complemento(x: Axml, app: int):
    for i in x.filhos(app, "meta-data"):
        if x.atributo(i, "name") == META:
            return x.atributo(i, "value")
    return None


def _tela_de_inicio(x: Axml, app: int):
    for i in x.filhos(app, "activity"):
        if x.atributo(i, "name") == INICIO:
            return i
    return None


def mudar_manifesto(dados: bytes) -> bytes:
    """O AndroidManifest.xml binário de um APK do Godot, com as entradas do quiosque.

    Só acrescenta (o que o Godot escreveu fica como está) e não repete o que já está lá."""
    try:
        x = Axml(dados)
        app = _aplicacao(x)   # (fica ANTES de tudo que entra: a posição dela não muda)
        filtro, categorias = _tela_principal(x, app)
        if _LISTA_DA_TV not in categorias:
            x.por_elemento(filtro, "category", {"name": _LISTA_DA_TV})
        if _entrada_do_complemento(x, app) is None:
            x.por_elemento(app, "meta-data", {"name": META, "value": CLASSE})
        if _tela_de_inicio(x, app) is None:
            # taskAffinity vazia: a tela de entrada NÃO divide a tarefa com o jogo. No emulador do Android 11,
            # com a afinidade igual à do jogo (e o pedido antigo da tela de entrada), a abertura do jogo era
            # descartada ao ligar o aparelho, e ele ficava na tela de fábrica. Pelo código do Android, do 8
            # ao 11 ele toma a tarefa da tela de entrada pela do jogo quando as duas têm a mesma afinidade.
            tela = x.por_elemento(app, "activity", {"name": INICIO, "enabled": False, "exported": True,
                                                    "excludeFromRecents": True, "theme": _TEMA_SEM_TELA,
                                                    "taskAffinity": ""})
            filtro = x.por_elemento(tela, "intent-filter")
            x.por_elemento(filtro, "action", {"name": _PRINCIPAL})
            x.por_elemento(filtro, "category", {"name": _TECLA_HOME})
            x.por_elemento(filtro, "category", {"name": _PADRAO})
        return x.bytes()
    except ErroAxml as exc:
        raise ErroGerador(f"Não consegui colocar o modo quiosque no manifesto do APK: {exc}.") from None


def android_minimo(dados: bytes, padrao: int = 19) -> int:
    """O minSdkVersion do manifesto (o Android mais antigo em que o APK instala)."""
    try:
        x = Axml(dados)
        for i in x.filhos(x.raiz(), "uses-sdk"):
            valor = x.atributo(i, "minSdkVersion")
            if isinstance(valor, int) and not isinstance(valor, bool) and 1 <= valor <= 99:
                return int(valor)
    except ErroAxml:
        pass
    return padrao


# ------------------------------------------------------------------ conferir
def faltas_no_apk(zf: zipfile.ZipFile) -> list:
    """O que falta para o quiosque estar INTEIRO dentro do APK aberto em `zf` (lista vazia = está)."""
    faltas = []
    nomes = zf.namelist()
    try:
        x = Axml(zf.read("AndroidManifest.xml"))
        app = _aplicacao(x)
        if _entrada_do_complemento(x, app) != CLASSE:
            faltas.append("o manifesto não registra o complemento LazerQuiosque")
        tela = _tela_de_inicio(x, app)
        if tela is None:
            faltas.append("o manifesto não tem a tela de entrada da tecla Home")
        else:
            completo = False
            for filtro in x.filhos(tela, "intent-filter"):
                acoes = {x.atributo(i, "name") for i in x.filhos(filtro, "action")}
                categorias = {x.atributo(i, "name") for i in x.filhos(filtro, "category")}
                completo = completo or (_PRINCIPAL in acoes and {_TECLA_HOME, _PADRAO} <= categorias)
            if not completo or x.atributo(tela, "exported") is not True:
                faltas.append("a tela de entrada não atende a tecla Home")
            if x.atributo(tela, "taskAffinity") != "":
                faltas.append("a tela de entrada divide a tarefa com o jogo (no Android 8 a 11 o jogo "
                              "não abriria sozinho ao ligar)")
        if _LISTA_DA_TV not in _tela_principal(x, app)[1]:
            faltas.append("o jogo não aparece no início das caixas com Android TV")
    except (KeyError, ErroAxml) as exc:
        faltas.append(f"não consegui ler o manifesto ({exc})")
    codigo = b"".join(zf.read(n) for n in nomes if _DEX.fullmatch(n))
    if not (_classe_no_dex(CLASSE) in codigo and _classe_no_dex(INICIO) in codigo):
        faltas.append("o complemento não está no código Java do APK")
    elif _DO_MOTOR not in codigo:
        faltas.append("o motor deste APK não aceita complementos")
    if not any(_ASSINATURA.fullmatch(n) and not n.upper().endswith("MANIFEST.MF") for n in nomes):
        faltas.append("o APK ficou sem assinatura")
    return faltas


# ------------------------------------------------------------------ as ferramentas
def _nome(programa: str) -> str:
    return programa + ".exe" if eh_windows() else programa


def ferramentas(fer) -> dict:
    """Onde estão o java, o d8, o zipalign e o apksigner deste PC (None em quem falta)."""
    pasta = fer.build_tools("lib/d8.jar", "lib/apksigner.jar", _nome("zipalign"))
    return {
        "java": fer.java(),
        "d8": pasta / "lib" / "d8.jar" if pasta else None,
        "zipalign": pasta / _nome("zipalign") if pasta else None,
        "apksigner": pasta / "lib" / "apksigner.jar" if pasta else None,
        "complemento": DEX if DEX.is_file() else None,
        "chave": fer.keystore if fer.keystore.exists() else None,
    }


def o_que_falta(fer) -> list:
    """O que falta NESTE PC para colocar o quiosque num APK (lista vazia = nada)."""
    nomes = {"java": "Java 17", "d8": "Android SDK (d8)", "zipalign": "Android SDK (zipalign)",
             "apksigner": "Android SDK (apksigner)", "complemento": "o complemento do quiosque (quiosque.dex)",
             "chave": "Chave de assinatura"}
    return [nomes[item] for item, onde in ferramentas(fer).items() if onde is None]


# ------------------------------------------------------------------ aplicar
def _reembalar(origem: Path, destino: Path, manifesto: bytes, codigo: list):
    """Copia o APK trocando o manifesto e o código Java; a assinatura antiga fica de fora
    (deixou de valer). Cada arquivo mantém o jeito de guardar (compactado ou não) que tinha."""
    with zipfile.ZipFile(origem) as entrada, zipfile.ZipFile(destino, "w") as saida:
        def gravar(nome, dados, igual_a):
            info = zipfile.ZipInfo(nome, igual_a.date_time)
            info.compress_type = igual_a.compress_type
            info.external_attr = igual_a.external_attr
            info.create_system = igual_a.create_system
            saida.writestr(info, dados, compresslevel=9 if igual_a.compress_type == zipfile.ZIP_DEFLATED else None)

        modelo_do_codigo = None
        for info in entrada.infolist():
            if info.is_dir() or _ASSINATURA.fullmatch(info.filename):
                continue
            if _DEX.fullmatch(info.filename):
                if modelo_do_codigo is None:   # o código novo entra onde o antigo começava
                    modelo_do_codigo = info
                    for nome, dados in codigo:
                        gravar(nome, dados, info)
                continue
            gravar(info.filename, manifesto if info.filename == "AndroidManifest.xml" else entrada.read(info), info)


def aplicar(apk: Path, fer, senha: str, log=print, cancelar=None, rodar_fn=None) -> None:
    """Coloca o modo quiosque no `apk` (um APK do Godot 3 já exportado e assinado), no lugar.

    Levanta ErroGerador com a explicação se qualquer passo falhar; nesse caso o `apk` fica como estava.
    `rodar_fn`: só para os testes (as ferramentas de mentira)."""
    apk = Path(apk)
    executar = rodar_fn or rodar
    onde = ferramentas(fer)
    if None in onde.values():
        raise ErroGerador("Falta neste PC para colocar o modo quiosque: " + ", ".join(o_que_falta(fer)) + ".")
    trabalho = fer.p.downloads / f"quiosque-{os.getpid()}"
    apagar_pasta(trabalho)
    (trabalho / "antes").mkdir(parents=True)
    (trabalho / "depois").mkdir()
    env = fer.env()
    env[_SENHA] = senha
    ultimas = []

    def saida(linha):
        # recados que não são erro: o Java avisando das variáveis de ambiente, e o apksigner lembrando
        # (uma linha por arquivo) que os avisos de versão das bibliotecas ficam fora da assinatura antiga
        if linha.startswith("Picked up ") or "not protected by signature" in linha:
            return
        ultimas.append(linha.strip()[:300])
        del ultimas[:-6]
        log("   " + linha[:400])

    def ferramenta(nome, *comando, tempo=600):
        del ultimas[:]
        codigo = executar(list(comando), cwd=trabalho, env=env, saida=saida, cancelar=cancelar, timeout=tempo)
        if codigo != 0:
            motivo = (" " + " | ".join(ultimas)) if ultimas else ""
            raise ErroGerador(f"Não consegui colocar o modo quiosque no APK: o {nome} falhou (código {codigo})."
                              f"{motivo}")

    try:
        try:
            with zipfile.ZipFile(apk) as zf:
                nomes = zf.namelist()
                original = zf.read("AndroidManifest.xml")
                antigos = sorted(n for n in nomes if _DEX.fullmatch(n))
                for n in antigos:
                    (trabalho / "antes" / n).write_bytes(zf.read(n))
        except (zipfile.BadZipFile, KeyError, OSError) as exc:
            raise ErroGerador(f"Não consegui abrir o APK exportado para colocar o modo quiosque ({exc}).") from None
        if not antigos or not any(_DO_MOTOR in (trabalho / "antes" / n).read_bytes() for n in antigos):
            raise ErroGerador("O motor deste APK não aceita o complemento do quiosque (não é o do Godot 3 que "
                              "o Gerador conhece). Nada foi gerado.")
        manifesto = mudar_manifesto(original)

        # 1. o complemento junto do código Java do motor (o mesmo motor já convertido neste PC não passa de novo)
        minimo, guardados = android_minimo(original), fer.base / "convertidos"
        nome = convertidos.nome_de("quiosque", sha256_arquivo(onde["d8"]), minimo, onde["complemento"].read_bytes(),
                                   *[(trabalho / "antes" / n).read_bytes() for n in antigos])
        codigo = convertidos.ler(guardados, nome)
        if codigo is None:
            ferramenta("d8", onde["java"], "-cp", onde["d8"], "com.android.tools.r8.D8", "--release",
                       "--min-api", minimo, "--output", trabalho / "depois",
                       *[trabalho / "antes" / n for n in antigos], onde["complemento"])
            codigo = [(p.name, p.read_bytes())
                      for p in sorted((p for p in (trabalho / "depois").iterdir() if _DEX.fullmatch(p.name)),
                                      key=lambda p: (len(p.name), p.name))]
            if not codigo:
                raise ErroGerador("Não consegui colocar o modo quiosque no APK: o d8 não devolveu o código Java.")
            convertidos.guardar(guardados, nome, codigo)

        # 2. o APK de novo, 3. alinhado e 4. assinado com a chave do Gerador
        _reembalar(apk, trabalho / "sem-assinatura.apk", manifesto, codigo)
        ferramenta("zipalign", onde["zipalign"], "-f", "-p", "4", trabalho / "sem-assinatura.apk",
                   trabalho / "alinhado.apk")
        from .ferramentas import ALIAS_ASSINATURA
        ferramenta("apksigner", onde["java"], "-jar", onde["apksigner"], "sign", "--ks", onde["chave"],
                   "--ks-key-alias", ALIAS_ASSINATURA, "--ks-pass", "env:" + _SENHA, "--key-pass", "env:" + _SENHA,
                   "--out", trabalho / "assinado.apk", trabalho / "alinhado.apk")
        ferramenta("apksigner (conferência da assinatura)", onde["java"], "-jar", onde["apksigner"], "verify",
                   trabalho / "assinado.apk")
        try:
            with zipfile.ZipFile(trabalho / "assinado.apk") as zf:
                faltas = faltas_no_apk(zf)
        except (zipfile.BadZipFile, OSError) as exc:
            faltas = [f"o APK assinado não abre ({exc})"]
        if faltas:
            raise ErroGerador("O modo quiosque não ficou inteiro no APK: " + "; ".join(faltas) + ".")
        novo = apk.with_name(apk.name + ".quiosque")
        shutil.copyfile(trabalho / "assinado.apk", novo)
        trocar_de_lugar(novo, apk)
    except Cancelado:
        raise
    except OSError as exc:
        raise ErroGerador(f"Não consegui colocar o modo quiosque no APK ({exc.__class__.__name__}: {exc}).") from None
    finally:
        apagar_pasta(trabalho)
