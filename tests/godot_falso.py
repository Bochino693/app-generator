"""Um "Godot" de mentira para os testes da montagem.

Recebe os mesmos argumentos que o Gerador passa ao Godot de verdade e
escreve um APK/EXE de mentira com a mesma "cara" do real (zip com assets/
ou executável com o pacote GDPC no fim). Guarda no arquivo do espião
(GODOT_FALSO_ESPIAO) o que ele viu no projeto NA HORA da exportação.

GODOT_FALSO_MODO:
  ok    -> exporta normal (criptografado se a montagem pediu);
  falha -> sai com erro sem gerar nada;
  vaza  -> "esquece" de criptografar (o hash fica aberto no arquivo).
"""
import json
import os
import secrets
import struct
import sys
import zipfile
from pathlib import Path

args = sys.argv[1:]
modo = os.environ.get("GODOT_FALSO_MODO", "ok")
espiao = os.environ.get("GODOT_FALSO_ESPIAO")
proj = Path(args[args.index("--path") + 1])


def anotar(dados):
    if espiao:
        with open(espiao, "a", encoding="utf-8") as f:
            f.write(json.dumps(dados) + "\n")


if "--editor" in args:
    (proj / ".import").mkdir(exist_ok=True)
    anotar({"tipo": "importar", "args": args})
    sys.exit(0)

if "--export" in args:
    flag, motor = "--export", "3"
elif "--export-release" in args:
    flag, motor = "--export-release", "4"
else:
    print("ERROR: comando inesperado", args)
    sys.exit(2)

i = args.index(flag)
preset, saida = args[i + 1], Path(args[i + 2])
presets = (proj / "export_presets.cfg").read_text(encoding="utf-8")
licenca = (proj / "licenca_local.gd").read_text(encoding="utf-8")
chave_env = os.environ.get("GODOT_SCRIPT_ENCRYPTION_KEY", "")
arq_trava = proj / "autoload" / "Licenca.gd"
anotar({"tipo": "exportar", "args": args, "preset": preset, "presets": presets, "licenca": licenca,
        "chave_env": chave_env, "headless": "--headless" in args, "no_window": "--no-window" in args,
        "keystore_env": os.environ.get("GODOT_ANDROID_KEYSTORE_RELEASE_PATH", ""),
        "projeto": (proj / "project.godot").read_text(encoding="utf-8"),
        "trava": arq_trava.read_text(encoding="utf-8") if arq_trava.exists() else ""})
print(f"Exportando {preset} -> {saida}")
if f'name="{preset}"' not in presets:  # como o Godot de verdade
    print(f"ERROR: Invalid export preset name: {preset}")
    sys.exit(1)

if modo == "falha":
    print("ERROR: falha de mentira")
    sys.exit(1)

if motor == "3":
    cripto = "script_export_mode=2" in presets
else:
    cripto = bool(chave_env)
    if chave_env:  # o Godot 4 de verdade guarda a chave aqui
        (proj / ".godot").mkdir(exist_ok=True)
        (proj / ".godot" / "export_credentials.cfg").write_text(
            f'[preset.0]\n\nscript_encryption_key="{chave_env}"\n', encoding="utf-8")

aberto = modo == "vaza" or not cripto
dados_licenca = licenca.encode("utf-8") if aberto else b"GDEC" + secrets.token_bytes(256)
if motor == "3":
    nome_licenca = "licenca_local.gde" if cripto else "licenca_local.gdc"
else:
    nome_licenca = "licenca_local.gd"

saida.parent.mkdir(parents=True, exist_ok=True)
if saida.suffix == ".apk":
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("AndroidManifest.xml", b"\x03\x00\x08\x00" + secrets.token_bytes(500))
        z.writestr("lib/arm64-v8a/libgodot_android.so", secrets.token_bytes(4096))
        z.writestr("META-INF/CERT.SF", "Signature-Version: 1.0\n")
        z.writestr(f"assets/{nome_licenca}", dados_licenca)
        if motor == "3":
            z.writestr("assets/autoload/Licenca.gde" if cripto else "assets/autoload/Licenca.gdc",
                       secrets.token_bytes(300))
        else:
            z.writestr("assets/licenca_local.gd.remap", '[remap]\n\npath="res://licenca_local.gdc"\n')
else:
    flags = 1 if (motor == "4" and cripto) else 0
    pck = b"GDPC" + struct.pack("<IIIII", 3 if motor == "4" else 1, int(motor), 6, 1, flags) + b"\0" * 16
    nome = b"" if flags else f"res://{nome_licenca}".encode()
    pck += nome + struct.pack("<I", len(dados_licenca)) + dados_licenca
    with open(saida, "wb") as f:
        f.write(b"MZ" + b"\0" * 4000)
        f.write(pck)
        f.write(struct.pack("<Q", len(pck)) + b"GDPC")
print("Exportado.")
