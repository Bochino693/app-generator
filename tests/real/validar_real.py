"""Validação DE VERDADE, de ponta a ponta (roda num Windows do GitHub Actions).

Os outros testes usam um Godot de mentira. Este faz o que o PC do dono faz:

  1. prepara o PC (Java, Android SDK, Godot, chave de assinatura);
  2. o motor criptografado do Godot, de um de três jeitos (--motor-pronto):
       fazer      compila o motor UMA vez com a CHAVE DE LUGAR, guarda como MOTOR
                  PRONTO (é o arquivo que vai para a release "motores") e instala
                  as chaves de TESTE do pool trocando a chave nele (segundos). Compila
                  também uma chave do jeito antigo e compara os dois motores;
       publicado  baixa o motor pronto que ESTE programa traz fixado (motores.PRONTOS),
                  como o PC de quem usa o Gerador, e instala as chaves por troca;
       nao        o caminho antigo inteiro: compila o POOL com a chave de TESTE
                  (a primeira chave compila tudo; a segunda só religa);
     daqui para a frente todos os jogos são montados com o motor que saiu daí;
  3. monta um mini-jogo com serial (o mesmo caminho do botão GERAR). Este
     mini-jogo vem com uma trava COM ATALHO no repositório e com um preset
     que se diz "editor": o arquivo tem que sair com a trava padrão do Gerador;
  4. confere o APK/EXE pronto (criptografado, sem o hash em texto aberto, com
     a trava de licença dentro e registrada);
  5. monta um mini-jogo NOVO -- sem trava de licença e sem export_presets.cfg,
     como os jogos chegam do GitHub -- e confere: é o Gerador que põe a trava
     padrão e cria o preset;
  6. (Windows) ABRE os dois jogos montados e prova a trava funcionando: sem
     ativar fica congelado; com o comprovante deste aparelho abre; com o
     comprovante copiado de outro aparelho fica congelado;
  7. (Godot 3.6) monta os quatro jogos da linha Kids direto do GitHub, com o
     preset que cada um traz, e confere os arquivos. No APK, os que pedem o
     MODO QUIOSQUE têm que sair com ele -- e continuar um APK que o Android
     aceita (alinhado, assinado com a chave do Gerador, visível como app de TV,
     com o motor que o complemento do quiosque espera);
  8. monta os dois mini-jogos SEM TRAVA (a opção avançada, pedida de propósito):
     nada é criado no "site", o arquivo sai sem nenhum pedaço da trava e com o
     código criptografado, e (Windows) abre direto, sem serial. Depois monta de
     novo do jeito normal e confere que a trava voltou -- "sem trava" não gruda;
  9. a blindagem do motor (override.cfg e linha de comando não tiram a trava);
 10. (com motor pronto) uma máquina com CHAVE ÚNICA: a chave dela entra no motor
     pronto na hora, e (Windows) o jogo abre e a trava funciona.

Com --apk-para-emulador DIR (alvos android) os APKs montados aqui -- criptografados,
com o motor deste caminho -- ficam em DIR para um Android de verdade (emulador)
instalar e ABRIR (tests/real/quiosque_no_emulador.py criptografados): os mini-jogos
(chave do pool e chave única), que escrevem uma marca quando o código deles roda,
e (3.6) o Speed Kids com a trava e o quiosque.

Uso:  python tests/real/validar_real.py --motor 3.6 --plataforma android
A pasta de trabalho vem de LSGERADOR_RAIZ (curta e sem acento).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
import zlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

from ajuda import CHAVE, FIXTURES, SiteFalso, ler_dex, zip_github  # noqa: E402
from lsgerador import motores  # noqa: E402
from lsgerador.axml import Axml  # noqa: E402
from lsgerador.chaves import chave_do_serial, chave_pool, digital_da_chave, pool_de  # noqa: E402
from lsgerador.compilar import compilar_pool, compilar_template  # noqa: E402
from lsgerador.util import sha256_arquivo  # noqa: E402
from lsgerador.verificar import QUIOSQUE_OK, motor_blindado, motor_tem_a_chave  # noqa: E402
from lsgerador import quiosque as modulo_quiosque  # noqa: E402
from lsgerador.config import Config, Pastas, pasta_raiz  # noqa: E402
from lsgerador import montar as modulo_montar  # noqa: E402
from lsgerador.ferramentas import Ferramentas  # noqa: E402
from lsgerador.licenca import hash_serial  # noqa: E402
from lsgerador.montar import Montador, Pedido  # noqa: E402

#: A trava como já esteve num repositório de jogo: com atalhos que abrem sem serial. Com ela
#: (e com o preset dizendo que é "editor") o arquivo montado NÃO pode sair aberto.
LICENCA_GD = """extends Node

func _ready():
\tif OS.has_feature("editor") or OS.has_feature("sem_ativador"):
\t\treturn
\tget_tree().paused = true
"""

#: O jogo deixa dois sinais na pasta LS_VALIDACAO_PASTA: "pronto" quando abre (o _ready roda
#: mesmo com o jogo congelado) e "rodando" só se a trava soltou (o _process não roda pausado).
MAIN_GD_3 = """extends Node

var _marcou := false

func _gravar(nome: String, texto: String) -> void:
\tvar pasta := OS.get_environment("LS_VALIDACAO_PASTA")
\tif pasta == "":
\t\treturn
\tvar f := File.new()
\tif f.open(pasta + "/" + nome, File.WRITE) == OK:
\t\tf.store_string(texto)
\t\tf.close()

func _ready():
\tprint("validacao no ar")
\t_gravar("pronto.txt", OS.get_unique_id() + "\\n" + OS.get_user_data_dir() + "\\n")

func _process(_delta):
\tif not _marcou:
\t\t_marcou = true
\t\t_gravar("rodando.txt", "sim")
"""

MAIN_GD_4 = """extends Node

var _marcou := false

func _gravar(nome: String, texto: String) -> void:
\tvar pasta := OS.get_environment("LS_VALIDACAO_PASTA")
\tif pasta == "":
\t\treturn
\tvar f := FileAccess.open(pasta + "/" + nome, FileAccess.WRITE)
\tif f != null:
\t\tf.store_string(texto)
\t\tf.close()

func _ready():
\tprint("validacao no ar")
\t_gravar("pronto.txt", OS.get_unique_id() + "\\n" + OS.get_user_data_dir() + "\\n")

func _process(_delta):
\tif not _marcou:
\t\t_marcou = true
\t\t_gravar("rodando.txt", "sim")
"""

#: O que um curioso largaria AO LADO do EXE para tentar rodar código dele dentro do jogo: se rodar,
#: deixa o sinal "invadiu". (No motor blindado nada disso é lido.)
INVASOR_GD_3 = """extends Node

func _ready():
\tvar pasta := OS.get_environment("LS_VALIDACAO_PASTA")
\tif pasta == "":
\t\treturn
\tvar f := File.new()
\tif f.open(pasta + "/invadiu.txt", File.WRITE) == OK:
\t\tf.store_string("sim")
\t\tf.close()
"""

INVASOR_GD_4 = """extends Node

func _ready():
\tvar pasta := OS.get_environment("LS_VALIDACAO_PASTA")
\tif pasta == "":
\t\treturn
\tvar f := FileAccess.open(pasta + "/invadiu.txt", FileAccess.WRITE)
\tif f != null:
\t\tf.store_string("sim")
\t\tf.close()
"""

#: O mesmo, para a opção de linha de comando que roda um script no lugar do jogo.
ROTEIRO_GD_3 = """extends SceneTree

func _init():
\tvar pasta := OS.get_environment("LS_VALIDACAO_PASTA")
\tif pasta != "":
\t\tvar f := File.new()
\t\tif f.open(pasta + "/invadiu.txt", File.WRITE) == OK:
\t\t\tf.store_string("sim")
\t\t\tf.close()
\tquit()
"""

ROTEIRO_GD_4 = """extends SceneTree

func _init():
\tvar pasta := OS.get_environment("LS_VALIDACAO_PASTA")
\tif pasta != "":
\t\tvar f := FileAccess.open(pasta + "/invadiu.txt", FileAccess.WRITE)
\t\tif f != null:
\t\t\tf.store_string("sim")
\t\t\tf.close()
\tquit()
"""

#: Os quatro jogos da linha Kids (Godot 3.6), como estão no GitHub. Preset vazio: o Gerador usa o do jogo.
KIDS = [("speed-kids", "Speed Kids", "Bochino693/car-beta"), ("moto-jet-kids", "Moto Jet Kids", "Bochino693/moto-beta"),
        ("sky-kids", "Sky Kids", "Bochino693/air-beta"), ("aqua-kids", "Aqua Kids", "Bochino693/lancha-beta")]

PROJETO_3 = """; Engine configuration file.
config_version=4

[application]

config/name="Validacao LS"
run/main_scene="res://main.tscn"

[autoload]

Licenca="*res://autoload/Licenca.gd"

[rendering]

quality/driver/driver_name="GLES2"
vram_compression/import_etc=true
vram_compression/import_etc2=false
"""

PROJETO_4 = """; Engine configuration file.
config_version=5

[application]

config/name="Validacao LS"
run/main_scene="res://main.tscn"
config/features=PackedStringArray("4.6", "GL Compatibility")

[autoload]

Licenca="*res://autoload/Licenca.gd"

[rendering]

renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
textures/vram_compression/import_etc2_astc=true
"""

CENA_3 = """[gd_scene load_steps=2 format=2]

[ext_resource path="res://main.gd" type="Script" id=1]

[node name="Main" type="Node"]
script = ExtResource( 1 )
"""

CENA_4 = """[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://main.gd" id="1"]

[node name="Main" type="Node"]
script = ExtResource("1")
"""

PRESET_WINDOWS_3 = """[preset.0]

name="Windows Desktop"
platform="Windows Desktop"
runnable=true
custom_features=""
export_filter="all_resources"
include_filter=""
exclude_filter=""
export_path=""
script_export_mode=1
script_encryption_key=""

[preset.0.options]

custom_template/debug=""
custom_template/release=""
binary_format/64_bits=true
binary_format/embed_pck=false
texture_format/bptc=false
texture_format/s3tc=true
texture_format/etc=false
texture_format/etc2=false
texture_format/no_bptc_fallbacks=true
codesign/enable=false
application/modify_resources=false
application/icon=""
"""


def _png(lado=16) -> bytes:
    """Um PNG pequeno de verdade (para o Godot ter o que importar)."""
    linhas = b"".join(b"\x00" + bytes((40, 139, 255, 255)) * lado for _ in range(lado))

    def bloco(tipo, dados):
        corpo = tipo + dados
        return struct.pack(">I", len(dados)) + corpo + struct.pack(">I", zlib.crc32(corpo) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + bloco(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 8, 6, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(linhas)) + bloco(b"IEND", b""))


def _presets_4() -> str:
    """Os presets de um jogo de verdade (Godot 4), sem os ícones que o mini-jogo não tem."""
    texto = (FIXTURES / "presets_beta7_461.cfg").read_text(encoding="utf-8")
    texto = re.sub(r'(?m)^(application/(?:icon|console_wrapper_icon)|launcher_icons/main_192x192)="[^"]*"',
                   r'\1=""', texto)
    return texto.replace("application/modify_resources=true", "application/modify_resources=false")


VARIANTES = {
    ("3.6", "android"): {"preset": "Android (TV Box)",
                         "presets": lambda: (FIXTURES / "presets_grid_blast_36.cfg").read_text(encoding="utf-8")},
    ("3.6", "windows"): {"preset": "Windows Desktop", "presets": lambda: PRESET_WINDOWS_3},
    ("4.6.1", "android"): {"preset": "Android TV Box", "presets": _presets_4},
    ("4.6.1", "windows"): {"preset": "Olho no Lance - Windows", "presets": _presets_4},
}


def mini_jogo(destino: Path, motor: str, plataforma: str) -> Path:
    godot3 = motor.startswith("3.")
    licenca = "licenca_local_36.gd" if godot3 else "licenca_local_461.gd"
    arquivos = {
        "project.godot": PROJETO_3 if godot3 else PROJETO_4,
        "main.tscn": CENA_3 if godot3 else CENA_4,
        "main.gd": MAIN_GD_3 if godot3 else MAIN_GD_4,
        "autoload/Licenca.gd": LICENCA_GD,
        "licenca_local.gd": (FIXTURES / licenca).read_text(encoding="utf-8"),
        # o preset "diz" que é o editor e liga o atalho da trava do repositório
        "export_presets.cfg": VARIANTES[(motor, plataforma)]["presets"]().replace(
            'custom_features=""', 'custom_features="editor,sem_ativador"'),
        "icon.png": _png(),
        # script vazio: o Godot copia como está (não pode fazer a conferência reprovar o jogo)
        "vazio.gd": "",
    }
    assert 'custom_features="editor,sem_ativador"' in arquivos["export_presets.cfg"]
    # e o repositório ainda traz DESVIOS do registro da trava para o jogo exportado: no Godot 3 o
    # motor usaria o desvio no lugar do registro (a trava não abriria). O Gerador tem que tirá-los.
    registro = 'Licenca="*res://autoload/Licenca.gd"\n'
    assert arquivos["project.godot"].count(registro) == 1
    arquivos["project.godot"] = arquivos["project.godot"].replace(
        registro, registro + 'Licenca.standalone=""\nLicenca.Windows=""\nLicenca.Android=""\n"Licenca.pc"=""\n')
    return zip_github(destino, arquivos)


def mini_jogo_novo(destino: Path, motor: str) -> Path:
    """Jogo como chega do GitHub: só o código. Sem trava, sem licenca_local.gd, sem export_presets.cfg."""
    godot3 = motor.startswith("3.")
    projeto = (PROJETO_3 if godot3 else PROJETO_4).replace(
        '[autoload]\n\nLicenca="*res://autoload/Licenca.gd"\n\n', "").replace("Validacao LS", "Validacao Nova")
    assert "Licenca" not in projeto
    arquivos = {
        "project.godot": projeto,
        "main.tscn": CENA_3 if godot3 else CENA_4,
        "main.gd": MAIN_GD_3 if godot3 else MAIN_GD_4,
        "icon.png": _png(),
    }
    return zip_github(destino, arquivos, topo="Bochino693-jogo-novo-a1b2c3d")


def defeitos_do_relatorio(relatorio: str, avisos: list, motor: str, plataforma: str) -> list:
    """O que a conferência do Gerador TEM que ter dito de um arquivo bom (lista vazia = tudo certo)."""
    tipo = "APK" if plataforma == "android" else "EXE"
    esperado = [f"Trava de licença dentro do {tipo} e registrada para abrir junto com o jogo.",
                "Hash e sal do serial não aparecem em texto aberto.",
                "Motor do jogo com a chave desta máquina (ele abre o que foi criptografado).",
                "Motor blindado: não lê “override.cfg”",
                "Todos os scripts do jogo estão criptografados ("]
    if motor.startswith("3."):
        esperado.append("Script da licença criptografado (.gde).")
    elif plataforma == "android":
        esperado.append("Scripts da licença e da trava criptografados com a chave desta máquina.")
    else:
        esperado.append("Pacote do Godot 4 com o índice criptografado (abre com a chave desta máquina).")
    faltam = [f"a conferência não disse: {linha}" for linha in esperado if linha not in relatorio]
    faltam += [f"aviso que não podia aparecer: {a}" for a in avisos
               if "Não consegui ler" in a or "Não reconheci" in a or "project.binary" in a]
    return faltam


def defeitos_sem_trava(resultado, motor: str, plataforma: str) -> list:
    """O que tem que ser verdade num arquivo pedido SEM TRAVA (lista vazia = tudo certo)."""
    tipo = "APK" if plataforma == "android" else "EXE"
    relatorio = resultado.relatorio
    defeitos = []
    if not resultado.sem_trava or "-SEM-TRAVA." not in resultado.arquivo.name:
        defeitos.append(f"o arquivo sem trava não saiu marcado como tal ({resultado.arquivo.name})")
    if not resultado.criptografado:
        defeitos.append("o arquivo sem trava saiu sem criptografia")
    if resultado.serial or resultado.numero:
        defeitos.append("a montagem sem trava devolveu um serial")
    esperado = [f"SEM A TRAVA DO SERIAL (como foi pedido): este {tipo} abre em QUALQUER aparelho",
                "Motor do jogo com a chave desta máquina (ele abre o que foi criptografado).",
                "Motor blindado: não lê “override.cfg”",
                "Todos os scripts do jogo estão criptografados ("]
    if not motor.startswith("3.") and plataforma == "windows":
        esperado.append("Pacote do Godot 4 com o índice criptografado (abre com a chave desta máquina).")
    defeitos += [f"a conferência não disse: {linha}" for linha in esperado if linha not in relatorio]
    defeitos += [f"a conferência disse o que não podia: {linha}" for linha in ("Trava de licença dentro", "Licença embutida")
                 if linha in relatorio]
    defeitos += [f"aviso que não podia aparecer: {a}" for a in resultado.avisos
                 if "Não consegui ler" in a or "Não reconheci" in a or "Não achei scripts" in a]
    return defeitos


def janelas_do_processo(pid: int) -> list:
    """Os textos das janelas que um processo abriu (no Windows). Serve para ler um aviso que travou o jogo."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    textos = []
    tipo = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def texto_de(janela):
        n = user32.GetWindowTextLengthW(janela)
        buf = ctypes.create_unicode_buffer(n + 2)
        user32.GetWindowTextW(janela, buf, n + 1)
        return buf.value.strip()

    def filha(janela, _):
        s = texto_de(janela)
        if s:
            textos.append("   · " + s)
        return True

    def topo(janela, _):
        dono = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(janela, ctypes.byref(dono))
        if dono.value == pid:
            textos.append("janela: " + (texto_de(janela) or "(sem título)"))
            user32.EnumChildWindows(janela, tipo(filha), 0)
        return True

    try:
        user32.EnumWindows(tipo(topo), 0)
    except Exception as e:  # diagnóstico nunca derruba a validação
        textos.append(f"(não deu para listar as janelas: {e})")
    return textos


def registros_do_godot(desde: float) -> list:
    """O fim dos registros (user://logs) que o Godot gravou depois de `desde` (time.time())."""
    base = Path(os.environ.get("APPDATA", "")) / "Godot" / "app_userdata"
    linhas = []
    if not os.environ.get("APPDATA") or not base.is_dir():
        return linhas
    for arquivo in sorted(base.glob("*/logs/*.log")):
        try:
            if arquivo.stat().st_mtime < desde - 2:
                continue
            fim = arquivo.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-25:]
        except OSError:
            continue
        linhas.append(f"{arquivo.parent.parent.name}/{arquivo.name}:")
        linhas += ["   " + l for l in fim] or ["   (vazio)"]
    return linhas


def abrir_o_jogo(exe: Path, motor: str, espera_rodando: float = 12.0, espera_pronto: float = 120.0,
                 extra: tuple = ()) -> dict:
    """Abre o EXE montado e diz o que ele fez: {"pronto", "rodando", "invadiu", "saiu", "aparelho", ...}.

    Em "diagnostico" vai o que ajuda a entender um jogo que não abriu: o que ele escreveu, as
    janelas que deixou abertas (um aviso do Godot trava o jogo esperando o OK) e o registro dele.
    """
    with tempfile.TemporaryDirectory(prefix="lsvalida-") as pasta:
        ambiente = dict(os.environ, LS_VALIDACAO_PASTA=pasta.replace("\\", "/"))
        argumento = "--no-window" if motor.startswith("3.") else "--headless"
        escrito = Path(pasta) / "saida-do-jogo.txt"
        inicio = time.time()
        with open(escrito, "wb") as registro:
            processo = subprocess.Popen([str(exe), argumento, *extra], env=ambiente, cwd=str(exe.parent),
                                        stdin=subprocess.DEVNULL, stdout=registro, stderr=subprocess.STDOUT)
        pronto, rodando = Path(pasta) / "pronto.txt", Path(pasta) / "rodando.txt"
        invadiu = Path(pasta) / "invadiu.txt"
        diagnostico = []
        try:
            limite = time.monotonic() + espera_pronto
            while time.monotonic() < limite and not pronto.exists() and processo.poll() is None:
                time.sleep(0.25)
            limite = time.monotonic() + espera_rodando
            while time.monotonic() < limite and not rodando.exists() and processo.poll() is None:
                time.sleep(0.25)
            if not pronto.exists() and processo.poll() is None:
                diagnostico += janelas_do_processo(processo.pid) or ["(o processo não tem janela aberta)"]
            linhas = pronto.read_text(encoding="utf-8", errors="replace").split("\n") if pronto.exists() else []
            return {"pronto": pronto.exists(), "rodando": rodando.exists(), "saiu": processo.poll(),
                    "invadiu": invadiu.exists(),
                    "aparelho": linhas[0] if linhas else "", "pasta_do_usuario": linhas[1] if len(linhas) > 1 else "",
                    "diagnostico": diagnostico}
        finally:
            if processo.poll() is None:
                processo.kill()
            try:
                processo.wait(timeout=20)
            except Exception:
                pass
            time.sleep(1.0)  # o Windows solta os arquivos um instante depois
            if not pronto.exists():
                try:
                    fim = escrito.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-25:]
                except OSError:
                    fim = []
                diagnostico += ["o que o jogo escreveu:"] + (["   " + l for l in fim] or ["   (nada)"])
                diagnostico += registros_do_godot(inicio)


def comprovante(pasta_do_usuario: str, aparelho: str, serial: str, sal: str) -> None:
    """Grava o licenca.cfg que a trava deixa depois de um serial certo NESTE aparelho."""
    hash_hex = hash_serial(serial, sal)
    prova = hashlib.sha256(f"{aparelho}|{hash_hex}|{sal}".encode()).hexdigest()
    Path(pasta_do_usuario).mkdir(parents=True, exist_ok=True)
    (Path(pasta_do_usuario) / "licenca.cfg").write_text(
        f'[lic]\n\ndevice="{aparelho}"\nprova="{prova}"\n', encoding="utf-8", newline="\n")


def provar_a_trava(log, exe: Path, motor: str, serial: str, sal: str, com_comprovante: bool) -> list:
    """Abre o jogo montado e confere a trava funcionando. Devolve os defeitos (vazio = provado)."""
    defeitos = []
    a = abrir_o_jogo(exe, motor)
    log(f"   sem ativar: abriu={a['pronto']} destravou={a['rodando']} (código de saída: {a['saiu']})")
    if not a["pronto"]:
        for linha in a["diagnostico"]:
            log("      " + linha)
        # mais uma tentativa, falando tudo, só para o registro dizer por que não abriu
        de_novo = abrir_o_jogo(exe, motor, espera_rodando=5.0, espera_pronto=60.0, extra=("--verbose",))
        log(f"   segunda tentativa (--verbose): abriu={de_novo['pronto']} destravou={de_novo['rodando']} "
            f"(código de saída: {de_novo['saiu']})")
        for linha in de_novo["diagnostico"]:
            log("      " + linha)
        return [f"{exe.name}: o jogo montado nem abriu (não dá para provar a trava)"]
    if a["rodando"]:
        defeitos.append(f"{exe.name}: ABRIU SEM SERIAL")
    if not com_comprovante:
        return defeitos
    if not a["aparelho"] or not a["pasta_do_usuario"]:
        return defeitos + [f"{exe.name}: o jogo não disse o aparelho/pasta do usuário"]
    arquivo = Path(a["pasta_do_usuario"]) / "licenca.cfg"
    comprovante(a["pasta_do_usuario"], a["aparelho"], serial, sal)
    b = abrir_o_jogo(exe, motor, espera_rodando=40.0)
    log(f"   com o comprovante deste aparelho: abriu={b['pronto']} destravou={b['rodando']}")
    if not b["rodando"]:
        defeitos.append(f"{exe.name}: com o comprovante certo deste aparelho o jogo NÃO destravou")
    comprovante(a["pasta_do_usuario"], "OUTRO-APARELHO-0000", serial, sal)   # licenca.cfg copiado de outra máquina
    c = abrir_o_jogo(exe, motor)
    log(f"   com o comprovante de OUTRO aparelho: abriu={c['pronto']} destravou={c['rodando']}")
    if c["rodando"] or not c["pronto"]:
        defeitos.append(f"{exe.name}: destravou com o comprovante de outro aparelho")
    comprovante(a["pasta_do_usuario"], a["aparelho"], "AAAA-BBBB-CCCC-DDDD", sal)   # prova feita com outro serial
    d = abrir_o_jogo(exe, motor)
    log(f"   com o comprovante de OUTRO serial: abriu={d['pronto']} destravou={d['rodando']}")
    if d["rodando"] or not d["pronto"]:
        defeitos.append(f"{exe.name}: destravou com o comprovante de outro serial")
    arquivo.unlink(missing_ok=True)
    return defeitos


def provar_a_blindagem(log, exe: Path, motor: str) -> list:
    """O que qualquer um faz SEM ferramenta nenhuma para tentar tirar a trava de um EXE: largar um
    override.cfg ao lado dele, ou abrir com opções de linha de comando. Devolve os defeitos."""
    defeitos = []
    godot3 = motor.startswith("3.")
    pasta = exe.parent
    override, invasor, roteiro = pasta / "override.cfg", pasta / "ls_invasor.gd", pasta / "ls_roteiro.gd"

    def tentar(rotulo: str, arquivos: dict, extra: tuple = ()) -> dict:
        for arquivo, texto in arquivos.items():
            arquivo.write_text(texto, encoding="utf-8", newline="\n")
        try:
            r = abrir_o_jogo(exe, motor, espera_rodando=12.0, espera_pronto=60.0, extra=extra)
        finally:
            for arquivo in arquivos:
                arquivo.unlink(missing_ok=True)
        log(f"   {rotulo}: abriu={r['pronto']} destravou={r['rodando']} código de fora rodou={r['invadiu']} "
            f"(código de saída: {r['saiu']})")
        return r

    r = tentar('override.cfg tirando a trava (Licenca="")', {override: '[autoload]\n\nLicenca=""\n'})
    if r["rodando"]:
        defeitos.append(f"{exe.name}: um override.cfg ao lado do EXE TIROU A TRAVA")
    elif not r["pronto"]:
        defeitos.append(f"{exe.name}: com um override.cfg ao lado o jogo nem abriu")

    r = tentar("override.cfg tirando a trava (Licenca=null)", {override: "[autoload]\n\nLicenca=null\n"})
    if r["rodando"]:
        defeitos.append(f"{exe.name}: um override.cfg (null) ao lado do EXE TIROU A TRAVA")

    r = tentar("override.cfg pondo um script de fora para rodar",
               {override: '[autoload]\n\nInvasor="*res://ls_invasor.gd"\n',
                invasor: INVASOR_GD_3 if godot3 else INVASOR_GD_4})
    if r["invadiu"]:
        defeitos.append(f"{exe.name}: um override.cfg ao lado do EXE RODOU CÓDIGO DE FORA dentro do jogo")
    if r["rodando"]:
        defeitos.append(f"{exe.name}: com o script de fora o jogo destravou")

    r = tentar("linha de comando rodando um script no lugar do jogo",
               {roteiro: ROTEIRO_GD_3 if godot3 else ROTEIRO_GD_4},
               extra=("-s" if godot3 else "--script", "ls_roteiro.gd"))
    if r["invadiu"]:
        defeitos.append(f"{exe.name}: a linha de comando RODOU UM SCRIPT DE FORA com o motor do jogo")
    if r["rodando"]:
        defeitos.append(f"{exe.name}: com a linha de comando o jogo destravou")

    r = tentar("linha de comando trocando o pacote do jogo (--main-pack)", {},
               extra=("--main-pack", "ls-nao-existe.pck"))
    if r["rodando"] or r["invadiu"]:
        defeitos.append(f"{exe.name}: com --main-pack o jogo destravou")
    elif godot3 and not r["pronto"]:
        # se o motor obedecesse, procuraria o pacote que não existe e nem abriria
        defeitos.append(f"{exe.name}: o motor OBEDECEU ao --main-pack (aceita rodar outro pacote no lugar do jogo)")
    return defeitos


def codigo_pede_quiosque(fonte: Path) -> bool:
    """O código baixado (um .zip) chama o complemento do quiosque?"""
    with zipfile.ZipFile(fonte) as z:
        return any(nome.endswith(".gd") and re.search(rb"[\"']LazerQuiosque[\"']", z.read(nome))
                   for nome in z.namelist())


#: O que o complemento do quiosque usa do motor do Godot 3.6 (classe GodotPlugin): se o motor
#: compilado pelo Gerador não tiver isto, o jogo abriria sem o quiosque (ou nem abriria).
DO_MOTOR = [("<init>", "(Lorg/godotengine/godot/Godot;)V"), ("getActivity", "()Landroid/app/Activity;"),
            ("getPluginName", "()Ljava/lang/String;"), ("getPluginMethods", "()Ljava/util/List;")]


def ferramenta_do_android(fer, nome: str, *args, tempo: int = 600):
    """Roda uma ferramenta do build-tools do Android SDK (ou um .jar dele). Devolve (código, saída)."""
    onde = modulo_quiosque.ferramentas(fer)
    pasta = onde["zipalign"].parent
    if nome.endswith(".jar"):
        comando = [onde["java"], "-jar", pasta / "lib" / nome]
    else:
        comando = [pasta / (nome + (".exe" if os.name == "nt" else ""))]
    feito = subprocess.run([str(c) for c in (*comando, *args)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=fer.env(), timeout=tempo)
    return feito.returncode, (feito.stdout or "") + (feito.stderr or "")


def defeitos_do_quiosque(log, fer, apk: Path, relatorio: str, pede: bool, plataforma: str) -> list:
    """O modo quiosque de um jogo montado: quem pede (e é APK) tem que sair com ele, e o APK tem que
    continuar um que o Android aceita; quem não pede (ou é EXE) não pode nem falar de quiosque."""
    if plataforma != "android" or not pede:
        return ["o relatório fala de quiosque num arquivo que não leva quiosque"] \
            if "quiosque" in relatorio.lower() else []
    if QUIOSQUE_OK not in relatorio:
        return ["o jogo pede o modo quiosque e a conferência não o confirmou no APK"]
    defeitos = []
    with zipfile.ZipFile(apk) as zf:
        faltas = modulo_quiosque.faltas_no_apk(zf)
    if faltas:
        defeitos.append(f"quiosque incompleto no APK: {faltas}")
    codigo, saida = ferramenta_do_android(fer, "zipalign", "-c", "-p", "4", apk)
    if codigo != 0:
        defeitos.append("o APK com o quiosque saiu desalinhado (zipalign): " + saida[-200:])
    codigo, saida = ferramenta_do_android(fer, "apksigner.jar", "verify", "--verbose", "--print-certs", apk)
    for esquema in ("v1 scheme (JAR signing): true", "v2 scheme (APK Signature Scheme v2): true"):
        if codigo != 0 or esquema not in saida:
            defeitos.append(f"a assinatura do APK com o quiosque não confere ({esquema.split(' (')[0]})")
    if "CN=Lazer Sport" not in saida:
        defeitos.append("o APK com o quiosque não saiu assinado com a chave do Gerador")
    codigo, saida = ferramenta_do_android(fer, "aapt2", "dump", "badging", apk)
    if codigo != 0 or "leanback-launchable-activity" not in saida or "launchable-activity: name=" not in saida:
        defeitos.append("o Android não vê o jogo como app (ou como app de TV): " + saida[-200:])
    # o código Java do APK, lido direto: um arquivo só, com o complemento DENTRO e com o motor que ele usa
    with zipfile.ZipFile(apk) as zf:
        codigos = [n for n in zf.namelist() if re.fullmatch(r"classes\d*\.dex", n)]
        definidas, _ = ler_dex(zf.read("classes.dex")) if "classes.dex" in codigos else ({}, {})
    do_motor = definidas.get("Lorg/godotengine/godot/plugin/GodotPlugin;", set())
    faltando = [nome for nome, tipo in DO_MOTOR if (nome, tipo) not in do_motor]
    if faltando:
        defeitos.append(f"o motor deste APK não tem o que o complemento do quiosque usa: {faltando}")
    classes = sorted(c for c in definidas if c.startswith("Lbr/com/lazersport/kids/"))
    if codigos != ["classes.dex"] or len(classes) < 3:
        defeitos.append(f"o código Java do APK não ficou num arquivo só com o complemento ({codigos}, {classes})")
    if defeitos:
        log("   quiosque: COM DEFEITO")
    else:
        log("   quiosque: dentro do APK; alinhado; assinatura v1 e v2 da chave do Gerador; app de TV; motor com "
            f"o que o complemento usa; {len(classes)} classes do complemento num código Java só")
    return defeitos


def baixar_do_github(repo: str, destino: Path) -> str:
    """O código atual (branch main) de um repositório público. Devolve o commit baixado."""
    pedido = urllib.request.Request(f"https://codeload.github.com/{repo}/zip/refs/heads/main",
                                    headers={"User-Agent": "gerador-validacao"})
    with urllib.request.urlopen(pedido, timeout=180) as resposta, open(destino, "wb") as f:
        while True:
            bloco = resposta.read(1024 * 1024)
            if not bloco:
                break
            f.write(bloco)
    with zipfile.ZipFile(destino) as z:
        return (z.comment or b"").decode("ascii", "replace")[:40]


#: O que o mini-jogo escreve quando o código dele roda (no Android vai para o registro do aparelho).
MARCA_DO_MINI_JOGO = "validacao no ar"


def guardar_para_emulador(log, destino: str, apk: Path, nome: str, **ficha) -> None:
    """Deixa um APK montado aqui, com a ficha dele, para o emulador de Android instalar e abrir."""
    pasta = Path(destino)
    pasta.mkdir(parents=True, exist_ok=True)
    shutil.copy2(apk, pasta / f"{nome}.apk")
    with zipfile.ZipFile(apk) as zf:
        manifesto = Axml(zf.read("AndroidManifest.xml"))
        pacote = manifesto.atributo(manifesto.raiz(), "package", android=False)
    (pasta / f"{nome}.json").write_text(json.dumps({"pacote": pacote, "arquivo": apk.name, **ficha}),
                                        encoding="utf-8")
    log(f"   guardado para o emulador: {nome}.apk (pacote {pacote})")


def fazer_motor_pronto(fer, pastas, motor: str, plataforma: str) -> tuple:
    """Compila o motor com a CHAVE DE LUGAR e o guarda como motor pronto (o que vai para a release).

    Devolve (ficha, arquivo guardado, minutos). Daqui em diante `motores.garantir` acha este
    arquivo como se o programa o trouxesse fixado e já o tivesse baixado."""
    lugar = motores.CHAVE_DE_LUGAR
    t0 = time.monotonic()
    compilar_template(fer, motor, plataforma, lugar)
    minutos = (time.monotonic() - t0) / 60
    feito = fer.template_por_digital(motor, plataforma, digital_da_chave(lugar))
    sha = sha256_arquivo(feito)
    ficha = {"arquivo": motores.nome_publicado(motor, plataforma, sha), "sha256": sha,
             "tamanho": feito.stat().st_size}
    guardado = pastas.raiz / "motor-pronto" / ficha["arquivo"]
    guardado.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(feito, guardado)
    (guardado.parent / f"motor-{motor}-{plataforma}.json").write_text(
        json.dumps({"motor": motor, "plataforma": plataforma, **ficha}, indent=2), encoding="utf-8")
    no_pc = motores.pasta(fer) / ficha["arquivo"]
    no_pc.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(feito, no_pc)
    motores.PRONTOS[(motor, plataforma)] = ficha
    # a chave de lugar não é chave de máquina nenhuma: o motor dela não fica entre os do PC
    shutil.rmtree(feito.parent, ignore_errors=True)
    return ficha, guardado, minutos


def comparar_motores(log, compilado: Path, trocado: Path) -> None:
    """Quanto o motor COMPILADO com uma chave difere do motor pronto com a chave TROCADA para ela.

    É só informação (o que prova a troca é o jogo abrir, mais adiante): fora a hora da compilação
    e a identificação que o ligador calcula do próprio arquivo, os dois deveriam ser iguais."""
    def pedacos(arquivo):
        if zipfile.is_zipfile(arquivo):
            with zipfile.ZipFile(arquivo) as z:
                return {n: z.read(n) for n in z.namelist() if n.startswith("lib/") and n.endswith(".so")}
        return {"o executável": arquivo.read_bytes()}

    a, b = pedacos(compilado), pedacos(trocado)
    for nome in sorted(set(a) | set(b)):
        x, y = a.get(nome), b.get(nome)
        if x is None or y is None:
            log(f"   {nome}: só existe em um dos dois")
        elif len(x) != len(y):
            log(f"   {nome}: tamanhos diferentes ({len(x)} e {len(y)} bytes)")
        elif x == y:
            log(f"   {nome}: {len(x) / 1e6:.1f} MB -- IGUAIS, byte a byte")
        else:
            trechos = []          # [início, fim] de cada pedaço diferente (vizinhos a menos de 16 bytes contam junto)
            bloco = 1 << 16
            for base in range(0, len(x), bloco):
                if x[base:base + bloco] == y[base:base + bloco]:
                    continue
                for i in range(base, min(base + bloco, len(x))):
                    if x[i] != y[i]:
                        if trechos and i - trechos[-1][1] <= 16:
                            trechos[-1][1] = i
                        else:
                            trechos.append([i, i])
            total = sum(fim - ini + 1 for ini, fim in trechos)
            onde = ", ".join(f"{ini:#x}+{fim - ini + 1}" for ini, fim in trechos[:6])
            log(f"   {nome}: {len(x) / 1e6:.1f} MB, diferentes em {len(trechos)} trecho(s), "
                f"{total} byte(s) ao todo: {onde}")


def main() -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--motor", required=True, choices=["3.6", "4.6.1"])
    ap.add_argument("--plataforma", required=True, choices=["android", "windows"])
    ap.add_argument("--pool", type=int, default=2, help="quantas chaves do pool compilar (2 mede a religação)")
    ap.add_argument("--motor-pronto", dest="motor_pronto", default="fazer", choices=["fazer", "publicado", "nao"],
                    help="fazer = compila o motor pronto e usa; publicado = baixa o fixado no programa; nao = só compila")
    ap.add_argument("--apk-para-emulador", dest="apk_para_emulador", default="",
                    help="pasta onde deixar os APKs montados (alvos android) para o emulador abrir")
    args = ap.parse_args()
    motor, plataforma = args.motor, args.plataforma
    usar = motores if args.motor_pronto != "nao" else None     # o que o Montador recebe, como no programa
    para_emulador = args.apk_para_emulador if plataforma == "android" else ""
    origem_do_motor = "motor pronto com a chave trocada" if usar is not None else "compilado com a chave"

    inicio = time.monotonic()

    def minutos():
        return f"{(time.monotonic() - inicio) / 60:6.1f} min"

    def log(texto):
        print(f"[{minutos()}] {texto}", flush=True)

    etapa_atual = {"t": ""}

    def progresso(etapa, feito, total):
        if etapa != etapa_atual["t"]:
            etapa_atual["t"] = etapa
            log(f"» {etapa}")

    pastas = Pastas(pasta_raiz()).criar()
    conf = Config(pastas.config)
    conf["pasta_saida"] = str(pastas.raiz / "saida")
    conf["tamanho_pool"] = args.pool
    fer = Ferramentas(pastas, conf, log=log, progresso=progresso)

    log(f"=== 1/10 Preparar o PC ({pastas.raiz})")
    fer.preparar_para_montar()
    falta = fer.pronto_para_montar(motor, plataforma)
    if falta:
        log(f"FALHOU: depois de preparar ainda falta {falta}")
        return 1

    def fim_do_log_da_compilacao():
        for registro in sorted(pastas.logs.glob("compilar-*.log"), key=lambda a: a.stat().st_mtime)[-1:]:
            linhas = registro.read_text(encoding="utf-8", errors="replace").splitlines()
            log(f"   {registro.name}: {len(linhas)} linhas" + ("" if len(linhas) <= 120 else " (as últimas 25)"))
            for linha in (linhas if len(linhas) <= 120 else linhas[-25:]):
                log("      | " + linha[:260])

    defeitos = []
    tempos = []
    pronto = None
    if args.motor_pronto == "fazer":
        log(f"=== 2/10 Fazer o MOTOR PRONTO (Godot {motor}, {plataforma}): compilar uma vez com a chave de lugar")
        ficha, guardado, minutos_do_motor = fazer_motor_pronto(fer, pastas, motor, plataforma)
        fim_do_log_da_compilacao()
        log(f"motor pronto compilado em {minutos_do_motor:.1f} min: {guardado.name} "
            f"({ficha['tamanho'] / 1e6:.1f} MB)")
        print("MOTOR PRONTO: " + json.dumps({"motor": motor, "plataforma": plataforma, **ficha}), flush=True)
        if motor_tem_a_chave(guardado, motores.CHAVE_DE_LUGAR) is not True or motor_blindado(guardado) is not True:
            defeitos.append("o motor pronto não saiu com a chave de lugar ou não saiu blindado")
        # o caminho antigo continua valendo (plano B): uma chave compilada de verdade, e a comparação
        primeira = chave_pool(CHAVE, 0)
        t0 = time.monotonic()
        compilar_template(fer, motor, plataforma, primeira)
        compilado = fer.template_por_digital(motor, plataforma, digital_da_chave(primeira))
        log(f"a mesma chave pelo caminho antigo (compilando) levou {(time.monotonic() - t0) / 60:.1f} min")
        trocado = pastas.raiz / "motor-pronto" / ("trocado" + compilado.suffix)
        t0 = time.monotonic()
        motores.trocar_chave(guardado, trocado, motores.CHAVE_DE_LUGAR, primeira)
        log(f"e trocando a chave no motor pronto, {time.monotonic() - t0:.1f} s. Compilado x trocado:")
        comparar_motores(log, compilado, trocado)
        trocado.unlink(missing_ok=True)
        shutil.rmtree(compilado.parent, ignore_errors=True)   # daqui em diante, só motor que veio da troca
    elif args.motor_pronto == "publicado":
        log(f"=== 2/10 Baixar o MOTOR PRONTO publicado (Godot {motor}, {plataforma}), como o PC de quem usa")
        ficha = motores.publicado(motor, plataforma)
        if ficha is None:
            log("FALHOU: este programa não traz motor pronto fixado para esta combinação (motores.PRONTOS)")
            return 1
        log(f"   fixado no programa: {ficha['arquivo']} ({int(ficha['tamanho']) / 1e6:.1f} MB), sha256 {ficha['sha256']}")
    else:
        log(f"=== 2/10 Compilar o pool de criptografia (Godot {motor}, {plataforma}, {args.pool} chave(s))")

    if usar is not None:
        t0 = time.monotonic()
        pronto = motores.garantir(fer, motor, plataforma)
        if pronto is None:
            log("FALHOU: o motor pronto não veio (não está publicado, ou não confere com o sha256 do programa)")
            return 1
        if args.motor_pronto == "publicado":
            log(f"   baixado e conferido em {time.monotonic() - t0:.1f} s")

        def instalar(chave):
            motores.instalar(fer, motor, plataforma, chave, pronto)
            return True
    else:
        instalar = None
    for n in range(1, args.pool + 1):
        t0 = time.monotonic()
        compilar_pool(fer, motor, plataforma, CHAVE, n, instalar_fn=instalar)   # n=1 faz a 1ª; n=2 só a que falta
        tempos.append((time.monotonic() - t0) / 60)
        if usar is not None:
            log(f"chave {n} do pool pronta em {tempos[-1] * 60:.1f} s (troca da chave no motor pronto)")
        else:
            log(f"chave {n} do pool pronta em {tempos[-1]:.1f} min")
            fim_do_log_da_compilacao()
    log("digitais compiladas: " + ", ".join(fer.digitais_compiladas(motor, plataforma)))

    # cada motor tem que carregar a chave DELE (e só ela): é com ela que o jogo abre
    pool = pool_de(CHAVE, args.pool)
    for indice, chave, digital in pool:
        modelo = fer.template_por_digital(motor, plataforma, digital)
        tem = {j: motor_tem_a_chave(modelo, outra) for j, outra, _d in pool}
        log(f"   motor da chave {indice + 1} ({digital}): " + ", ".join(
            f"chave {j + 1}={'sim' if v else 'NÃO' if v is False else '?'}" for j, v in tem.items()))
        if tem[indice] is not True:
            defeitos.append(f"o motor compilado para a chave {indice + 1} do pool NÃO carrega essa chave")
        if any(v for j, v in tem.items() if j != indice):
            defeitos.append(f"o motor compilado para a chave {indice + 1} do pool carrega a chave de outra")
        if usar is not None and motor_tem_a_chave(modelo, motores.CHAVE_DE_LUGAR) is not False:
            defeitos.append(f"o motor da chave {indice + 1} do pool ainda carrega a chave de lugar")
        blindado = motor_blindado(modelo)
        log(f"   motor da chave {indice + 1}: blindado={'sim' if blindado else 'NÃO' if blindado is False else '?'}")
        if blindado is not True:
            defeitos.append(f"o motor compilado para a chave {indice + 1} do pool NÃO saiu blindado")

    # os sais de cada montagem (o sal é sorteado na hora): a prova da trava precisa deles
    sais = []
    sal_de_verdade = modulo_montar.novo_sal

    def sal_anotado():
        sais.append(sal_de_verdade())
        return sais[-1]

    modulo_montar.novo_sal = sal_anotado

    log("=== 3/10 Montar o mini-jogo com serial (o caminho do botão GERAR)")
    log("    (o repositório dele traz uma trava com atalho, um preset que se diz “editor”, desvios do")
    log("     registro da trava para o jogo exportado e um script vazio)")
    zip_jogo = mini_jogo(pastas.raiz / "mini-jogo.zip", motor, plataforma)
    site = SiteFalso(zip_jogo, chave=CHAVE, jogo="validacao")
    variante = {"id": f"validacao-{plataforma}", "nome": "Validação", "repo": "Bochino693/jogo", "ref": "main",
                "pasta": "", "motor": motor, "preset": VARIANTES[(motor, plataforma)]["preset"],
                "plataforma": plataforma}
    montador = Montador(site, fer, pastas, conf, log=log, progresso=progresso, motores=usar)
    resultado = montador.montar(Pedido(variante=variante, jogo="validacao", nova=True, estabelecimento="CI",
                                       criptografar=True, modo_chave="pool"))
    sal_do_primeiro = sais[-1]

    log("=== 4/10 Conferência")
    print(resultado.relatorio, flush=True)
    for aviso in resultado.avisos:
        log(f"aviso: {aviso}")
    log(f"ARQUIVO: {resultado.arquivo} ({resultado.arquivo.stat().st_size / 1e6:.1f} MB)")
    if para_emulador:
        guardar_para_emulador(log, para_emulador, resultado.arquivo, "mini-pool", titulo="Mini-jogo (chave do pool)",
                              marca=MARCA_DO_MINI_JOGO, godot=motor, criptografado=bool(resultado.criptografado),
                              motor=origem_do_motor)
    log("TEMPOS do pool (min): " + ", ".join(f"{t:.1f}" for t in tempos))
    defeitos += defeitos_do_relatorio(resultado.relatorio, resultado.avisos, motor, plataforma)

    log("=== 5/10 Jogo NOVO: sem trava e sem preset (o Gerador põe os dois)")
    zip_novo = mini_jogo_novo(pastas.raiz / "mini-jogo-novo.zip", motor)
    site_novo = SiteFalso(zip_novo, chave=CHAVE, numero=8, serial="STUV-WXYZ-2345-6789", jogo="validacao-nova")
    variante_nova = {"id": f"validacao-nova-{plataforma}", "nome": "Validação Nova", "repo": "Bochino693/jogo-novo",
                     "ref": "main", "pasta": "", "motor": motor, "preset": "", "plataforma": plataforma}
    montador_novo = Montador(site_novo, fer, pastas, conf, log=log, progresso=progresso, motores=usar)
    novo = montador_novo.montar(Pedido(variante=variante_nova, jogo="validacao-nova", titulo="Validação Nova",
                                       nova=True, estabelecimento="CI", criptografar=True, modo_chave="pool"))
    sal_do_novo = sais[-1]
    print(novo.relatorio, flush=True)
    for aviso in novo.avisos:
        log(f"aviso: {aviso}")
    log(f"ARQUIVO (jogo novo): {novo.arquivo} ({novo.arquivo.stat().st_size / 1e6:.1f} MB)")
    if not novo.criptografado:
        defeitos.append("o jogo novo saiu sem criptografia")
    defeitos += defeitos_do_relatorio(novo.relatorio, novo.avisos, motor, plataforma)

    log("=== 6/10 A trava funcionando no jogo montado")
    if plataforma != "windows":
        log("   (APK não abre neste computador: fica a conferência do arquivo, feita acima)")
    else:
        log(f"   {resultado.arquivo.name} -- repositório com trava de atalho e preset “editor”:")
        defeitos += provar_a_trava(log, resultado.arquivo, motor, site.serial, sal_do_primeiro, False)
        log(f"   {novo.arquivo.name} -- jogo novo, trava posta pelo Gerador:")
        defeitos += provar_a_trava(log, novo.arquivo, motor, site_novo.serial, sal_do_novo, True)

    log("=== 7/10 Os quatro jogos da linha Kids, direto do GitHub")
    if not motor.startswith("3."):
        log("   (são jogos do Godot 3.6: ficam para os alvos 3.6)")
    else:
        for numero, (slug, titulo, repo) in enumerate(KIDS, start=21):
            fonte = pastas.raiz / f"{slug}.zip"
            commit = baixar_do_github(repo, fonte)
            log(f"   {titulo} ({repo}, commit {commit[:7] or '?'})")
            site_kids = SiteFalso(fonte, chave=CHAVE, numero=numero, serial="KIDS-2345-6789-ABCD", jogo=slug)
            variante_kids = {"id": f"{slug}-{plataforma}", "nome": titulo, "repo": repo, "ref": "main", "pasta": "",
                             "motor": motor, "preset": "", "plataforma": plataforma}
            kids = Montador(site_kids, fer, pastas, conf, log=log, progresso=progresso, motores=usar).montar(
                Pedido(variante=variante_kids, jogo=slug, titulo=titulo, nova=True, estabelecimento="CI",
                       criptografar=True, modo_chave="pool"))
            print(kids.relatorio, flush=True)
            for aviso in kids.avisos:
                log(f"aviso: {aviso}")
            log(f"ARQUIVO ({titulo}): {kids.arquivo.name} ({kids.arquivo.stat().st_size / 1e6:.1f} MB)")
            defeitos += [f"{titulo}: {d}" for d in defeitos_do_relatorio(kids.relatorio, kids.avisos, motor, plataforma)]
            defeitos += [f"{titulo}: {d}" for d in defeitos_do_quiosque(
                log, fer, kids.arquivo, kids.relatorio, codigo_pede_quiosque(fonte), plataforma)]
            if para_emulador and slug == "speed-kids":
                # este APK -- criptografado, com o motor deste caminho -- vai ser ABERTO num Android de verdade
                guardar_para_emulador(log, para_emulador, kids.arquivo, "jogo", titulo=titulo, commit=commit,
                                      serial=site_kids.serial, criptografado=bool(kids.criptografado),
                                      motor=origem_do_motor)
            if plataforma == "windows":
                # o jogo de verdade não deixa os sinais do mini-jogo; aqui vale ele abrir sem cair
                a = abrir_o_jogo(kids.arquivo, motor, espera_rodando=5.0, espera_pronto=15.0)
                log(f"   aberto por 20 s: código de saída {a['saiu']} (None = continuou aberto, na tela do serial)")
                if a["saiu"] is not None:
                    defeitos.append(f"{titulo}: o jogo montado fechou sozinho (código {a['saiu']})")

    log("=== 8/10 SEM TRAVA (opção avançada, pedida de propósito) -- e a volta ao normal")
    casos = [("repositório com trava própria", site, variante, "validacao", "Validação"),
             ("jogo novo", site_novo, variante_nova, "validacao-nova", "Validação Nova")]
    for rotulo, site_do_caso, variante_do_caso, slug, titulo in casos:
        antes = (len(site_do_caso.criadas), len(site_do_caso.buscas), len(site_do_caso.registrados))
        livre = Montador(site_do_caso, fer, pastas, conf, log=log, progresso=progresso, motores=usar).montar(
            Pedido(variante=variante_do_caso, jogo=slug, titulo=titulo, criptografar=True, sem_trava=True))
        print(livre.relatorio, flush=True)
        log(f"ARQUIVO (sem trava, {rotulo}): {livre.arquivo.name} ({livre.arquivo.stat().st_size / 1e6:.1f} MB)")
        defeitos += [f"sem trava ({rotulo}): {d}" for d in defeitos_sem_trava(livre, motor, plataforma)]
        if (len(site_do_caso.criadas), len(site_do_caso.buscas), len(site_do_caso.registrados)) != antes:
            defeitos.append(f"sem trava ({rotulo}): a montagem falou com o site sobre máquina/serial")
        if plataforma == "windows":
            a = abrir_o_jogo(livre.arquivo, motor, espera_rodando=40.0)
            log(f"   sem trava, sem ativar nada: abriu={a['pronto']} destravou={a['rodando']}")
            if not a["pronto"]:
                for linha in a["diagnostico"]:
                    log("      " + linha)
                defeitos.append(f"sem trava ({rotulo}): o jogo montado nem abriu")
            elif not a["rodando"]:
                defeitos.append(f"sem trava ({rotulo}): o jogo ficou congelado (sobrou trava?)")
    # "sem trava" não gruda: a montagem seguinte, sem dizer nada, sai COM a trava
    de_volta = Montador(site, fer, pastas, conf, log=log, progresso=progresso, motores=usar).montar(
        Pedido(variante=variante, jogo="validacao", nova=False, busca=site.serial, criptografar=True))
    sal_de_volta = sais[-1]
    print(de_volta.relatorio, flush=True)
    log(f"ARQUIVO (de volta ao normal): {de_volta.arquivo.name}")
    if de_volta.sem_trava or "SEM-TRAVA" in de_volta.arquivo.name:
        defeitos.append("depois de uma montagem sem trava, a seguinte saiu sem trava também")
    defeitos += [f"de volta ao normal: {d}" for d in
                 defeitos_do_relatorio(de_volta.relatorio, de_volta.avisos, motor, plataforma)]
    if plataforma == "windows":
        log(f"   {de_volta.arquivo.name} -- montado depois do sem trava:")
        defeitos += provar_a_trava(log, de_volta.arquivo, motor, site.serial, sal_de_volta, True)

    log("=== 9/10 Blindagem do motor: override.cfg e linha de comando não tiram a trava")
    if plataforma != "windows":
        log("   (APK não abre neste computador; nele não existe “ao lado do arquivo” nem linha de comando)")
    else:
        log(f"   {de_volta.arquivo.name}:")
        defeitos += provar_a_blindagem(log, de_volta.arquivo, motor)

    log("=== 10/10 Máquina com CHAVE ÚNICA: a chave dela entra no motor pronto na hora")
    if usar is None:
        log("   (sem motor pronto a chave única compila o motor de novo: fica de fora desta validação)")
    else:
        t0 = time.monotonic()
        unica = Montador(site_novo, fer, pastas, conf, log=log, progresso=progresso, motores=usar).montar(
            Pedido(variante=variante_nova, jogo="validacao-nova", titulo="Validação Nova", nova=False,
                   busca=site_novo.serial, criptografar=True, modo_chave="unica"))
        sal_da_unica = sais[-1]
        print(unica.relatorio, flush=True)
        log(f"ARQUIVO (chave única): {unica.arquivo.name}, montado em {(time.monotonic() - t0) / 60:.1f} min")
        chave_unica = chave_do_serial(CHAVE, site_novo.serial)
        outras = [motores.CHAVE_DE_LUGAR, *[c for _i, c, _d in pool]]
        if chave_unica in outras:
            defeitos.append("a chave única caiu igual a uma chave do pool (o teste não prova nada)")
        if motor_tem_a_chave(unica.arquivo, chave_unica) is not True:
            defeitos.append("o arquivo da chave única não saiu com o motor da chave dela")
        if any(motor_tem_a_chave(unica.arquivo, c) for c in outras):
            defeitos.append("o arquivo da chave única carrega outra chave (de lugar ou do pool)")
        defeitos += [f"chave única: {d}" for d in
                     defeitos_do_relatorio(unica.relatorio, unica.avisos, motor, plataforma)]
        if plataforma == "windows":
            defeitos += provar_a_trava(log, unica.arquivo, motor, site_novo.serial, sal_da_unica, True)
        if para_emulador:
            guardar_para_emulador(log, para_emulador, unica.arquivo, "mini-unica", titulo="Mini-jogo (chave única)",
                                  marca=MARCA_DO_MINI_JOGO, godot=motor, criptografado=bool(unica.criptografado),
                                  motor=origem_do_motor)

    if defeitos:
        for defeito in defeitos:
            log(f"FALHOU: {defeito}")
        return 1
    log("TUDO CERTO")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # o log do CI mostra o motivo sem um traceback gigante no meio
        import traceback
        traceback.print_exc()
        # o fim do log da compilação vai junto: é onde está o motivo de verdade
        try:
            logs = sorted((pasta_raiz() / "logs").glob("compilar-*.log"), key=lambda p: p.stat().st_mtime)
            if logs:
                linhas = logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()
                print(f"--- fim de {logs[-1].name} ({len(linhas)} linhas) ---", flush=True)
                for linha in linhas[-120:]:
                    print(linha[:500], flush=True)
        except Exception as exc2:
            print(f"(não consegui ler o log da compilação: {exc2})", flush=True)
        print(f"FALHOU: {exc}", flush=True)
        sys.exit(1)
