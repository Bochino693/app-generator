"""Um "Godot" de mentira para os testes da montagem.

Recebe os mesmos argumentos que o Gerador passa ao Godot de verdade e
escreve um APK/EXE com o MESMO formato do real (pacotes.py): os scripts do
projeto viram .gde/.gdc, as configurações viram project.binary (com os
autoloads que estão no project.godot NA HORA da exportação) e, no Godot 4,
o que é protegido sai criptografado de verdade com a chave recebida. Como o
de verdade, deixa de fora o que o "exclude_filter" do preset manda.

Guarda no arquivo do espião (GODOT_FALSO_ESPIAO) o que viu no projeto.

GODOT_FALSO_MODO:
  ok           -> exporta normal (criptografado se a montagem pediu);
  falha        -> sai com erro sem gerar nada;
  falha_uma_vez -> sai com erro na 1ª vez; da 2ª em diante monta;
  preso:N      -> o antivírus está com o arquivo provisório nas N primeiras vezes (o recado do Godot de verdade);
  vaza         -> "esquece" de criptografar a licença (o hash fica aberto);
  sem_trava    -> o script da trava não entra no pacote;
  sem_registro -> o script entra, mas o autoload "Licenca" não fica registrado;
  outra_chave  -> (Godot 4) criptografa com uma chave que não é a da máquina;
  outro_motor  -> exporta com um motor que não é o do template pedido (sem a chave dentro);
  script_aberto-> "esquece" de criptografar um script do jogo (main.gd);
  poe_trava    -> o pacote sai com a trava dentro e registrada mesmo que o projeto não a tenha
                  (para a montagem SEM TRAVA: o Gerador tem que reprovar);
  converte_na_segunda -> na 1ª vez exporta "com sucesso" sem converter as imagens (só na 2ª converte);
  nunca_converte -> exporta "com sucesso" e nunca converte as imagens;
  sem_video    -> PC sem OpenGL: avisa e sai com erro, a não ser com o OpenGL por software (GALLIUM_DRIVER);
  desvio       -> as configurações saem com um desvio do registro da trava ("Licenca.standalone").

O motor do arquivo exportado é o do template que o preset aponta
("custom_template/release"), como no Godot de verdade.
"""
import fnmatch
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pacotes  # noqa: E402
from lsgerador.presets import Presets, _texto_de  # noqa: E402

args = sys.argv[1:]
modo = os.environ.get("GODOT_FALSO_MODO", "ok")
espiao = os.environ.get("GODOT_FALSO_ESPIAO")
proj = Path(args[args.index("--path") + 1])


def anotar(dados):
    if espiao:
        with open(espiao, "a", encoding="utf-8") as f:
            f.write(json.dumps(dados) + "\n")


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
arq_licenca = proj / "licenca_local.gd"
licenca = arq_licenca.read_text(encoding="utf-8") if arq_licenca.exists() else ""  # sem trava: não existe
projeto_godot = (proj / "project.godot").read_text(encoding="utf-8")
chave_env = os.environ.get("GODOT_SCRIPT_ENCRYPTION_KEY", "")
arq_trava = proj / "autoload" / "Licenca.gd"
anotar({"tipo": "exportar", "args": args, "preset": preset, "presets": presets, "licenca": licenca,
        "chave_env": chave_env, "headless": "--headless" in args, "no_window": "--no-window" in args,
        "keystore_env": os.environ.get("GODOT_ANDROID_KEYSTORE_RELEASE_PATH", ""),
        "projeto": projeto_godot,
        "trava": arq_trava.read_text(encoding="utf-8") if arq_trava.exists() else ""})
print(f"Exportando {preset} -> {saida}")
if f'name="{preset}"' not in presets:  # como o Godot de verdade
    print(f"ERROR: Invalid export preset name: {preset}")
    sys.exit(1)

if modo == "sem_video" and not os.environ.get("GALLIUM_DRIVER"):
    print("ALERT: Unable to initialize Video driver: Your video card driver does not support any of the supported "
          "OpenGL versions.")
    sys.exit(255)
vezes = Path((espiao or str(proj)) + ".vezes")
vez = int(vezes.read_text()) + 1 if vezes.exists() else 1
if modo.startswith(("falha", "preso")):
    vezes.write_text(str(vez))
if modo == "falha" or (modo == "falha_uma_vez" and vez == 1):
    print("ERROR: falha de mentira")
    sys.exit(1)
if modo.startswith("preso:") and vez <= int(modo.split(":")[1]):
    Path(saida).write_bytes(b"PK pela metade" * 200)
    print("ERROR: Safe save failed. This may be a permissions problem, but also may happen because you are running "
          "a paranoid antivirus.")
    print("ERROR: Export: Could not unzip temporary unaligned APK.")
    print(f'ERROR: Project export for preset "{preset}" failed.')
    sys.exit(1)

# --- a conversão das imagens e dos sons (o Godot de verdade faz na mesma chamada, antes de montar)
convertidos = {}
marca = proj / ".import" / "ja-passou"
converter = modo != "nunca_converte" and (modo != "converte_na_segunda" or marca.exists())
for arq_import in proj.rglob("*.import"):
    if not arq_import.is_file():
        continue
    texto_import = arq_import.read_text(encoding="utf-8")
    convertidos[arq_import.relative_to(proj).as_posix()] = texto_import.encode("utf-8")
    for formato, alvo in re.findall(r'^path(?:\.(\w+))?="res://([^"]+)"', texto_import, re.MULTILINE):
        if formato and f"vram_compression/import_{formato}=false" in projeto_godot:
            continue
        if converter:
            (proj / alvo).parent.mkdir(parents=True, exist_ok=True)
            (proj / alvo).write_bytes(b"GDST" + b"\0" * 60)
        if (proj / alvo).exists():
            convertidos[alvo] = (proj / alvo).read_bytes()
if modo == "converte_na_segunda":
    marca.parent.mkdir(exist_ok=True)
    marca.write_text("1")

if motor == "3":
    cripto = "script_export_mode=2" in presets
else:
    cripto = bool(chave_env)
    if chave_env:  # o Godot 4 de verdade guarda a chave aqui
        (proj / ".godot").mkdir(exist_ok=True)
        (proj / ".godot" / "export_credentials.cfg").write_text(
            f'[preset.0]\n\nscript_encryption_key="{chave_env}"\n', encoding="utf-8")

# --- o que entra no pacote: os scripts do projeto, menos o que o preset deixa de fora
lidos = Presets(presets)
indice, _ = lidos.achar_preset(preset)
filtros = [f.strip().lower() for f in _texto_de(lidos.valor(f"preset.{indice}", "exclude_filter") or "").split(",")
           if f.strip()]


def de_fora(caminho: str) -> bool:
    nome = caminho.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(caminho.lower(), f) or fnmatch.fnmatchcase(nome.lower(), f) for f in filtros)


scripts = {}
for arquivo in sorted(proj.rglob("*.gd")):
    caminho = arquivo.relative_to(proj).as_posix()
    if caminho.startswith(".") or "/." in caminho or de_fora(caminho):
        continue
    scripts[caminho] = arquivo.read_text(encoding="utf-8")
if modo == "sem_trava":
    scripts.pop("autoload/Licenca.gd", None)

autoloads, secao = {}, ""
for linha in projeto_godot.replace("\r\n", "\n").split("\n"):
    m = re.match(r"^\[(.+)\]\s*$", linha)
    if m:
        secao = m.group(1)
        continue
    # como o Godot: o nome pode vir entre aspas e levar a marca de um desvio ("Licenca.standalone")
    m = re.match(r'^\s*"?([A-Za-z0-9_.]+)"?\s*=\s*"(.*)"\s*$', linha)
    if m and secao.strip() == "autoload":
        autoloads[m.group(1)] = m.group(2)
if modo == "sem_registro":
    autoloads.pop("Licenca", None)
if modo == "desvio":
    autoloads["Licenca.standalone"] = ""
if modo == "poe_trava":
    scripts.setdefault("autoload/Licenca.gd", "extends Node\n# trava que não devia estar aqui\n")
    autoloads["Licenca"] = "*res://autoload/Licenca.gd"

chave = chave_env
if modo == "outra_chave" and chave_env:
    chave = "f" * 64
abertos = ("licenca_local.gd",) if modo == "vaza" else ("main.gd",) if modo == "script_aberto" else ()
arquivos, cifrados = pacotes.scripts_exportados(scripts, motor, cripto, chave, abertos)
arquivos["project.binary"] = pacotes.project_binary(autoloads)
arquivos.update(convertidos)

# --- o motor: o do template que o preset pede (o Godot de verdade copia o template e põe o jogo dentro)
modelo = Path(_texto_de(lidos.valor(f"preset.{indice}.options", "custom_template/release") or ""))
motor_exe, bibliotecas = None, None
if modo != "outro_motor" and modelo.name and modelo.is_file():
    bibliotecas = pacotes.bibliotecas_de(modelo)
    if bibliotecas is None and modelo.read_bytes()[:2] == b"MZ":
        motor_exe = modelo.read_bytes()

saida.parent.mkdir(parents=True, exist_ok=True)
if saida.suffix == ".apk":
    if motor == "4":
        arquivos = {n: (pacotes.cifrado_godot4(d, chave) if n in cifrados else d) for n, d in arquivos.items()}
    pacotes.apk(saida, arquivos, bibliotecas=bibliotecas or None)
elif motor == "3":
    pacotes.exe(saida, pacotes.pacote(arquivos, 1), motor_exe)
else:
    pacotes.exe(saida, pacotes.pacote(arquivos, 3, chave, cifrados, indice_cifrado=cripto), motor_exe)
print("Exportado.")
