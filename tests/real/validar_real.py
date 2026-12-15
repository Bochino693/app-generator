"""Validação DE VERDADE, de ponta a ponta (roda num Windows do GitHub Actions).

Os outros testes usam um Godot de mentira. Este faz o que o PC do dono faz:

  1. prepara o PC (Java, Android SDK, Godot, chave de assinatura);
  2. compila o POOL de criptografia do Godot com uma chave de TESTE
     (a primeira chave compila tudo; a segunda só religa -- mede os dois);
  3. monta um mini-jogo com serial (o mesmo caminho do botão GERAR);
  4. confere o APK/EXE pronto (criptografado, sem o hash em texto aberto);
  5. monta um mini-jogo NOVO -- sem trava de licença e sem export_presets.cfg,
     como os jogos chegam do GitHub -- e confere: é o Gerador que põe a trava
     padrão e cria o preset.

Uso:  python tests/real/validar_real.py --motor 3.6 --plataforma android
A pasta de trabalho vem de LSGERADOR_RAIZ (curta e sem acento).
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
import time
import zlib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "tests"))

from ajuda import CHAVE, FIXTURES, SiteFalso, zip_github  # noqa: E402
from lsgerador.compilar import compilar_pool  # noqa: E402
from lsgerador.config import Config, Pastas, pasta_raiz  # noqa: E402
from lsgerador.ferramentas import Ferramentas  # noqa: E402
from lsgerador.montar import Montador, Pedido  # noqa: E402

LICENCA_GD = """extends Node

const LOCAL = preload("res://licenca_local.gd")

func _ready():
\tvar l = LOCAL.new()
\tprint("licenca: ", l.salt().length())
"""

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
        "main.gd": 'extends Node\n\nfunc _ready():\n\tprint("validacao no ar")\n',
        "autoload/Licenca.gd": LICENCA_GD,
        "licenca_local.gd": (FIXTURES / licenca).read_text(encoding="utf-8"),
        "export_presets.cfg": VARIANTES[(motor, plataforma)]["presets"](),
        "icon.png": _png(),
    }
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
        "main.gd": 'extends Node\n\nfunc _ready():\n\tprint("jogo novo no ar")\n',
        "icon.png": _png(),
    }
    return zip_github(destino, arquivos, topo="Bochino693-jogo-novo-a1b2c3d")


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
    args = ap.parse_args()
    motor, plataforma = args.motor, args.plataforma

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

    log(f"=== 1/4 Preparar o PC ({pastas.raiz})")
    fer.preparar_para_montar()
    falta = fer.pronto_para_montar(motor, plataforma)
    if falta:
        log(f"FALHOU: depois de preparar ainda falta {falta}")
        return 1

    log(f"=== 2/4 Compilar o pool de criptografia (Godot {motor}, {plataforma}, {args.pool} chave(s))")
    tempos = []
    for n in range(1, args.pool + 1):
        t0 = time.monotonic()
        compilar_pool(fer, motor, plataforma, CHAVE, n)   # n=1 compila a 1ª; n=2 só a que falta
        tempos.append((time.monotonic() - t0) / 60)
        log(f"chave {n} do pool pronta em {tempos[-1]:.1f} min")
    log("digitais compiladas: " + ", ".join(fer.digitais_compiladas(motor, plataforma)))

    log("=== 3/4 Montar o mini-jogo com serial (o caminho do botão GERAR)")
    zip_jogo = mini_jogo(pastas.raiz / "mini-jogo.zip", motor, plataforma)
    site = SiteFalso(zip_jogo, chave=CHAVE, jogo="validacao")
    variante = {"id": f"validacao-{plataforma}", "nome": "Validação", "repo": "Bochino693/jogo", "ref": "main",
                "pasta": "", "motor": motor, "preset": VARIANTES[(motor, plataforma)]["preset"],
                "plataforma": plataforma}
    montador = Montador(site, fer, pastas, conf, log=log, progresso=progresso)
    resultado = montador.montar(Pedido(variante=variante, jogo="validacao", nova=True, estabelecimento="CI",
                                       criptografar=True, modo_chave="pool"))

    log("=== 4/5 Conferência")
    print(resultado.relatorio, flush=True)
    for aviso in resultado.avisos:
        log(f"aviso: {aviso}")
    log(f"ARQUIVO: {resultado.arquivo} ({resultado.arquivo.stat().st_size / 1e6:.1f} MB)")
    log("TEMPOS do pool (min): " + ", ".join(f"{t:.1f}" for t in tempos))

    log("=== 5/5 Jogo NOVO: sem trava e sem preset (o Gerador põe os dois)")
    zip_novo = mini_jogo_novo(pastas.raiz / "mini-jogo-novo.zip", motor)
    site_novo = SiteFalso(zip_novo, chave=CHAVE, numero=8, serial="STUV-WXYZ-2345-6789", jogo="validacao-nova")
    variante_nova = {"id": f"validacao-nova-{plataforma}", "nome": "Validação Nova", "repo": "Bochino693/jogo-novo",
                     "ref": "main", "pasta": "", "motor": motor, "preset": "", "plataforma": plataforma}
    montador_novo = Montador(site_novo, fer, pastas, conf, log=log, progresso=progresso)
    novo = montador_novo.montar(Pedido(variante=variante_nova, jogo="validacao-nova", titulo="Validação Nova",
                                       nova=True, estabelecimento="CI", criptografar=True, modo_chave="pool"))
    print(novo.relatorio, flush=True)
    for aviso in novo.avisos:
        log(f"aviso: {aviso}")
    log(f"ARQUIVO (jogo novo): {novo.arquivo} ({novo.arquivo.stat().st_size / 1e6:.1f} MB)")
    if not novo.criptografado:
        log("FALHOU: o jogo novo saiu sem criptografia")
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
