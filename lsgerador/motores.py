"""O MOTOR PRONTO: o motor do Godot já compilado, que o Gerador baixa e em que só troca a chave.

Por que existe. O Godot só abre o código criptografado de um jogo se o "motor"
que vai dentro do APK/EXE carrega a MESMA chave. Até a versão 2.1.5 o Gerador
conseguia isso compilando o Godot inteiro no PC de quem gera, com a chave da
máquina: de 30 minutos a mais de 1 hora na primeira vez de cada motor (e de
novo a cada mudança na proteção), com a tela "carregando".

Dentro do motor a chave são 32 bytes, um atrás do outro. Então o motor é
compilado UMA vez -- nas Actions do repositório do Gerador, pelo mesmo caminho
de compilar.py, com a blindagem e tudo -- com uma CHAVE DE LUGAR conhecida, e
publicado. O Gerador baixa esse arquivo (uma vez por PC; o sha256 é conferido
contra o que está escrito AQUI, no programa), acha os 32 bytes da chave de
lugar e escreve no lugar os da chave da máquina. O que sai é o motor que
sairia da compilação com aquela chave, e passa pelas mesmas conferências
(verificar.motor_tem_a_chave e verificar.motor_blindado).

A chave de lugar não protege nada e não é segredo: nenhum jogo é criptografado
com ela. O segredo continua sendo a chave-mestra (só no site), de onde sai a
chave de cada máquina.

Sem motor pronto para uma combinação -- ou se o arquivo publicado sumiu, ou
não confere --, o Gerador cai no caminho antigo e compila no PC (compilar.py).
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import zipfile
from pathlib import Path

from .chaves import chave_valida, digital_da_chave
from .util import ErroGerador, baixar, sha256_arquivo, tamanho_legivel, trocar_de_lugar
from .verificar import MARCA_BLINDAGEM, motor_blindado, motor_tem_a_chave

#: A chave com que os motores prontos são compilados. Pública, de propósito: só marca o LUGAR da chave.
CHAVE_DE_LUGAR = hashlib.sha256(b"lazer-sport-gerador:motor-pronto:chave-de-lugar:1").hexdigest()

#: Onde os motores prontos ficam publicados (uma release do repositório do Gerador, só para eles).
TAG = "motores"
ENDERECO = "https://github.com/Bochino693/app-generator/releases/download/{tag}/{arquivo}"

#: Os motores publicados. O nome do arquivo leva o começo do sha256 dele: motor novo é arquivo novo, e o
#: Gerador de uma versão anterior continua achando o dele. Quem faz o motor é a validação real
#: (tests/real/validar_real.py --motor-pronto fazer, nas Actions), que só o guarda depois de montar e
#: ABRIR jogos com ele; ferramentas_dev/fixar_motores.py escreve aqui o que ela guardou, e o trabalho
#: "Publicar os motores prontos" (do mesmo workflow) só põe na release o arquivo que confere com isto.
# --- motores fixados (escrito por ferramentas_dev/fixar_motores.py) ---
PRONTOS = {
    ("3.6", "android"): {
        "arquivo": "motor-3.6-android-edc5a53f81e3.apk",
        "sha256": "edc5a53f81e35276b1ec8ecfbcdfc78243eec1aaea52be883977a885da910c4e",
        "tamanho": 25435463,
    },
    ("3.6", "windows"): {
        "arquivo": "motor-3.6-windows-b3b09d898c72.exe",
        "sha256": "b3b09d898c726cd530e09579bd6d49e033a51df54241270913bc72a91085ec03",
        "tamanho": 31966208,
    },
    ("4.6.1", "android"): {
        "arquivo": "motor-4.6.1-android-b6da105fa46f.apk",
        "sha256": "b6da105fa46f7c321c993331af4412e0fc0a523f1a94f547ca4e4803695f5757",
        "tamanho": 50837052,
    },
    ("4.6.1", "windows"): {
        "arquivo": "motor-4.6.1-windows-2d93c4cb8ae1.exe",
        "sha256": "2d93c4cb8ae1c3a109a523576bfcc0ed0e9c3eca1734af4a135561db22b422df",
        "tamanho": 73799680,
    },
}
# --- fim dos motores fixados ---

EXTENSAO = {"android": ".apk", "windows": ".exe"}


def nome_publicado(motor: str, plataforma: str, sha256: str) -> str:
    return f"motor-{motor}-{plataforma}-{sha256[:12]}{EXTENSAO[plataforma]}"


def publicado(motor: str, plataforma: str) -> dict | None:
    """A ficha do motor pronto desta combinação ({"arquivo", "sha256", "tamanho"}), ou None se não há."""
    info = PRONTOS.get((motor, plataforma))
    if not info or not info.get("arquivo") or len(str(info.get("sha256") or "")) != 64:
        return None
    return info


def pasta(fer) -> Path:
    return fer.base / "motores"


def _confere(arquivo: Path, info: dict) -> bool:
    try:
        return arquivo.stat().st_size == int(info["tamanho"]) and sha256_arquivo(arquivo) == info["sha256"]
    except (OSError, ValueError, TypeError):
        return False


def _foi_a_internet(exc: BaseException) -> bool:
    """O download falhou por causa da rede? (e não porque o arquivo não está publicado, ou é outro)

    util.baixar leva a causa junto: sem causa, foi ele mesmo que recusou o arquivo (maior que o
    esperado); com um 404/410 do servidor, o arquivo não está lá.
    """
    causa = exc.__cause__
    if causa is None:
        return False
    return not (isinstance(causa, urllib.error.HTTPError) and causa.code in (404, 410))


def _enderecos(info: dict, site) -> list:
    """De onde baixar, na ordem: o link que o site dá (vale com o repositório privado) e o endereço público."""
    lista = []
    pedir = getattr(site, "motor", None)
    if callable(pedir):
        try:
            url = str((pedir(info["arquivo"]) or {}).get("url") or "")
            if url.startswith("https://"):
                lista.append(url)
        except Exception:  # site antigo (não conhece o pedido), sem internet, GitHub fora: tenta o público
            pass
    lista.append(ENDERECO.format(tag=TAG, arquivo=info["arquivo"]))
    return lista


def garantir(fer, motor: str, plataforma: str, site=None, baixar_fn=baixar) -> Path | None:
    """Deixa neste PC o motor pronto de (motor, plataforma), baixando na primeira vez.

    Devolve o arquivo, ou None quando o caminho é COMPILAR: não há motor pronto para esta
    combinação, o arquivo publicado sumiu, ou o que veio não confere com o sha256 do programa.
    Levanta ErroGerador quando o problema é a internet (compilar também não daria certo).
    """
    info = publicado(motor, plataforma)
    if info is None:
        return None
    local = pasta(fer) / info["arquivo"]
    if local.exists():
        if _confere(local, info):
            return local
        fer.log("O motor pronto guardado neste PC está estragado: baixando de novo.")
        local.unlink(missing_ok=True)

    alvo = "Android" if plataforma == "android" else "Windows"
    etapa = f"Baixando o motor do Godot {motor} para {alvo} ({tamanho_legivel(int(info['tamanho']))}, uma vez só)"
    fer.log(etapa + "...")
    local.parent.mkdir(parents=True, exist_ok=True)
    temporario = local.with_name(local.name + ".baixando")
    sem_rede = None
    for url in _enderecos(info, site):
        temporario.unlink(missing_ok=True)
        try:
            baixar_fn(url, temporario, progresso=fer._prog(etapa), cancelar=fer.cancelar,
                      limite=int(info["tamanho"]))
        except ErroGerador as exc:
            if _foi_a_internet(exc):
                sem_rede = exc
            continue
        if _confere(temporario, info):
            trocar_de_lugar(temporario, local)
            fer.log(f"Motor pronto do Godot {motor} para {alvo} baixado e conferido.")
            return local
        fer.log("O motor pronto que veio NÃO confere com o que este programa espera (sha256). Não vou usá-lo.")
        temporario.unlink(missing_ok=True)
        sem_rede = None
    temporario.unlink(missing_ok=True)
    if sem_rede is not None:
        raise ErroGerador(f"Não consegui baixar o motor do Godot {motor} para {alvo} (a internet oscilou ou o "
                          "GitHub não respondeu). Confira a conexão e gere de novo.")
    fer.log(f"O motor pronto do Godot {motor} para {alvo} não está disponível: o caminho é compilar neste PC.")
    return None


def _trocar(dados: bytes, de: bytes, para: bytes) -> tuple:
    vezes = dados.count(de)
    return (dados.replace(de, para) if vezes else dados), vezes


def trocar_chave(origem: Path, destino: Path, de: str, para: str) -> int:
    """Grava em `destino` o motor de `origem` com a chave `de` trocada por `para`.

    No EXE a chave está no próprio arquivo; no APK, dentro da biblioteca do motor de CADA
    lib/<arquitetura>/. Devolve quantas vezes a chave foi trocada. Se alguma arquitetura não
    tem a chave `de`, levanta ErroGerador e não deixa nada em `destino`.
    """
    if not chave_valida(de) or not chave_valida(para):
        raise ErroGerador("Chave inválida para trocar no motor (precisa de 64 caracteres 0-9 a-f).")
    velha, nova = bytes.fromhex(de), bytes.fromhex(para)
    origem, destino = Path(origem), Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    try:
        if zipfile.is_zipfile(origem):
            por_arquitetura = {}
            with zipfile.ZipFile(origem) as entrada, zipfile.ZipFile(destino, "w") as saida:
                for item in entrada.infolist():
                    dados = entrada.read(item)
                    partes = item.filename.split("/")
                    if len(partes) >= 3 and partes[0] == "lib" and item.filename.endswith(".so"):
                        dados, vezes = _trocar(dados, velha, nova)
                        por_arquitetura[partes[1]] = por_arquitetura.get(partes[1], 0) + vezes
                        total += vezes
                    # nível 1: em menos da metade do tempo. Este arquivo fica no PC; no APK do jogo o Godot
                    # compacta tudo de novo, no nível dele
                    saida.writestr(item, dados, compress_type=item.compress_type, compresslevel=1)
            sem_chave = sorted(a for a, vezes in por_arquitetura.items() if not vezes)
            if not por_arquitetura or sem_chave:
                raise ErroGerador("O motor pronto não tem a chave de lugar "
                                  + (f"em {', '.join(sem_chave)}" if sem_chave else "(não achei o motor no APK)")
                                  + ": não dá para trocar a chave nele.")
        else:
            dados, total = _trocar(origem.read_bytes(), velha, nova)
            if not total:
                raise ErroGerador("O motor pronto não tem a chave de lugar: não dá para trocar a chave nele.")
            destino.write_bytes(dados)
    except (ErroGerador, OSError, zipfile.BadZipFile) as exc:
        destino.unlink(missing_ok=True)
        if isinstance(exc, ErroGerador):
            raise
        raise ErroGerador(f"Não consegui preparar o motor a partir do motor pronto ({exc}).") from exc
    return total


def instalar(fer, motor: str, plataforma: str, chave: str, pronto: Path) -> Path:
    """Instala em templates/ o motor criptografado com `chave`, feito do motor pronto (segundos).

    Só instala depois de conferir o que saiu: carrega ESTA chave, não carrega mais a de lugar
    e é o motor blindado. Senão levanta ErroGerador e nada fica instalado.
    """
    chave = (chave or "").lower()
    if not chave_valida(chave):
        raise ErroGerador("A chave da criptografia é inválida (precisa de 64 caracteres 0-9 a-f).")
    if chave == CHAVE_DE_LUGAR:
        raise ErroGerador("A chave desta máquina não pode ser a chave de lugar do motor pronto.")
    digital = digital_da_chave(chave)
    destino = fer.template_por_digital(motor, plataforma, digital)
    novo = destino.with_suffix(destino.suffix + ".novo")
    trocar_chave(pronto, novo, CHAVE_DE_LUGAR, chave)
    try:
        if motor_tem_a_chave(novo, chave) is not True or motor_tem_a_chave(novo, CHAVE_DE_LUGAR) is not False:
            raise ErroGerador(f"O motor do Godot {motor} feito do motor pronto NÃO ficou com a chave desta "
                              "máquina (um jogo montado com ele não abriria). Nada foi instalado.")
        if motor_blindado(novo) is not True:
            raise ErroGerador(f"O motor pronto do Godot {motor} não é o blindado (ele leria um “override.cfg” "
                              "ao lado do jogo). Nada foi instalado.")
        trocar_de_lugar(novo, destino)
    except (ErroGerador, OSError) as exc:
        novo.unlink(missing_ok=True)
        if isinstance(exc, ErroGerador):
            raise
        raise ErroGerador(f"Não consegui guardar o motor na pasta do Gerador ({exc}).") from exc
    meta = destino.with_suffix(destino.suffix + ".json")
    meta.write_text(json.dumps({"motor": motor, "plataforma": plataforma, "digital": digital,
                                "blindagem": MARCA_BLINDAGEM, "origem": "motor pronto",
                                "motor_pronto": Path(pronto).name,
                                "compilado_em": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=2), encoding="utf-8")
    fer.log(f"Motor criptografado instalado a partir do motor pronto ({digital}): {destino}")
    return destino
