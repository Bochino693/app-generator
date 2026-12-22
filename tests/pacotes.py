"""Monta APK/EXE de mentira com o MESMO formato dos que o Godot exporta.

Usado pelo Godot de mentira (godot_falso.py) e pelos testes da conferência
(verificar.py). O formato foi copiado do código do Godot 3.6 e do 4.6.1
(core/io/file_access_pack.cpp, file_access_encrypted.cpp e o exportador):

  * EXE: o executável, o pacote ("GDPC" + cabeçalho + índice + arquivos) e,
    no fim, o tamanho do pacote e "GDPC" de novo;
      - formato 1 (Godot 3): índice aberto logo depois do cabeçalho;
      - formato 2 (Godot 4.0 a 4.4): índice depois do cabeçalho, com marcas;
      - formato 3 (Godot 4.5+): índice no fim, o cabeçalho diz onde;
    o índice (e cada arquivo protegido) do Godot 4 pode vir criptografado;
  * APK: um zip com cada arquivo do jogo em assets/;
  * arquivo criptografado do Godot 4: MD5 + tamanho + vetor inicial + o
    conteúdo em AES-256-CFB (sem marca na frente);
  * project.binary: "ECFG", a quantidade e, para cada configuração, o nome e
    o valor -- os autoloads ficam como "autoload/Nome" = "*res://caminho".
"""
import hashlib
import os
import struct
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lsgerador import aes  # noqa: E402

#: O manifesto do motor do Godot 3.6, como ele é.
MANIFESTO_DO_MOTOR = (Path(__file__).resolve().parent / "fixtures" / "AndroidManifest_godot36_modelo.bin").read_bytes()

def cifrado_godot4(dados: bytes, chave: str) -> bytes:
    """`dados` como o Godot 4 grava um arquivo criptografado com a `chave` (64 hexadecimais)."""
    iv = os.urandom(16)
    cheio = dados + b"\0" * (-len(dados) % 16)
    return hashlib.md5(dados).digest() + struct.pack("<Q", len(dados)) + iv + \
        aes.cfb_cifrar(bytes.fromhex(chave), iv, cheio)


def project_binary(autoloads: dict, outras: dict | None = None) -> bytes:
    """As configurações do jogo exportado, com os autoloads dados ({"Licenca": "*res://autoload/Licenca.gd"})."""
    linhas = {"application/config/name": "Jogo"}
    linhas.update(outras or {})
    linhas.update({f"autoload/{nome}": caminho for nome, caminho in autoloads.items()})
    partes = [b"ECFG", struct.pack("<I", len(linhas))]
    for nome, valor in linhas.items():
        n, v = nome.encode(), valor.encode()
        texto = struct.pack("<II", 4, len(v)) + v + b"\0" * (-len(v) % 4)   # variante do tipo "texto"
        partes += [struct.pack("<I", len(n)), n, struct.pack("<I", len(texto)), texto]
    return b"".join(partes)


def pacote(arquivos: dict, formato: int, chave: str = "", cifrados=(), indice_cifrado: bool = False) -> bytes:
    """O pacote do jogo. `arquivos`: {"autoload/Licenca.gde": bytes}; `cifrados`: quais vão criptografados."""
    godot4 = formato != 1
    com_prefixo = formato != 3            # o Godot 4.5+ guarda o caminho sem "res://"
    corpo, entradas = b"", []
    for nome, dados in arquivos.items():
        protegido = godot4 and nome in cifrados
        gravado = cifrado_godot4(dados, chave) if protegido else dados
        entradas.append((nome, len(corpo), len(dados), hashlib.md5(dados).digest(), 1 if protegido else 0))
        corpo += gravado + b"\0" * (-len(gravado) % 32)
    indice = b""
    for nome, posicao, tamanho, md5, marcas in entradas:
        caminho = (("res://" + nome) if com_prefixo else nome).encode()
        caminho += b"\0" * (-len(caminho) % 4)
        indice += struct.pack("<I", len(caminho)) + caminho + struct.pack("<QQ", posicao, tamanho) + md5
        if godot4:
            indice += struct.pack("<I", marcas)
    quantos = struct.pack("<I", len(entradas))
    if formato == 1:
        return b"GDPC" + struct.pack("<IIII", 1, 3, 6, 0) + b"\0" * 64 + quantos + indice + corpo
    marcas_do_pacote = (1 if indice_cifrado else 0) | 2
    if indice_cifrado:
        indice = cifrado_godot4(indice, chave)
    if formato == 2:
        cab = b"GDPC" + struct.pack("<IIIIIQ", 2, 4, 3, 0, marcas_do_pacote, 0) + b"\0" * 64
        return cab + quantos + indice + corpo
    tamanho_cab = 4 + 5 * 4 + 8 + 8 + 64
    cab = b"GDPC" + struct.pack("<IIIIIQQ", 3, 4, 6, 1, marcas_do_pacote, tamanho_cab, tamanho_cab + len(corpo))
    return cab + b"\0" * 64 + corpo + quantos + indice


#: A marca do motor blindado (igual a lsgerador.verificar.MARCA_BLINDAGEM; escrita aqui para o teste
#: perceber se alguém trocar a de lá sem querer).
MARCA_BLINDAGEM = b"LSGERADOR-MOTOR-BLINDADO-1"


def motor_falso(chave: str = "", blindado: bool = True) -> bytes:
    """O "motor" de um EXE. O de verdade carrega a chave com que foi compilado (os 32 bytes, em fila)
    e, se é o blindado, a marca da blindagem."""
    return (b"MZ" + b"\0" * 2000 + (bytes.fromhex(chave) if chave else b"") + b"\0" * 1000
            + (MARCA_BLINDAGEM + b"\n\0" if blindado else b"") + b"\0" * 1000)


def bibliotecas_falsas(chave: str = "", arquiteturas=("armeabi-v7a", "arm64-v8a"), blindado: bool = True) -> dict:
    """As bibliotecas do motor de um APK ({"lib/<arquitetura>/libgodot_android.so": bytes}), com a chave dentro."""
    dentro = bytes.fromhex(chave) if chave else os.urandom(32)
    marca = MARCA_BLINDAGEM + b"\n\0" if blindado else b""
    return {f"lib/{a}/libgodot_android.so": b"\x7fELF" + os.urandom(2000) + dentro + os.urandom(1000) + marca
            + os.urandom(1000) for a in arquiteturas}


def modelo_apk(caminho, chave: str = "", blindado: bool = True) -> Path:
    """O modelo (template) de Android que a compilação deixa pronto: um APK só com o motor."""
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("AndroidManifest.xml", MANIFESTO_DO_MOTOR)
        for nome, dados in bibliotecas_falsas(chave, blindado=blindado).items():
            z.writestr(nome, dados)
    return Path(caminho)


def bibliotecas_de(modelo) -> dict | None:
    """O que o Godot copia do modelo de Android para o APK (None se ele não for um APK)."""
    if not zipfile.is_zipfile(modelo):
        return None
    with zipfile.ZipFile(modelo) as z:
        return {n: z.read(n) for n in z.namelist() if n.startswith("lib/") and n.endswith(".so")
                or n == "AndroidManifest.xml" or n.startswith("classes") and n.endswith(".dex")}


def compactado(dados: bytes, modo: int = 1, bloco: int = 4096) -> bytes:
    """`dados` como o Godot grava um recurso binário COMPACTADO ("RSCC").

    `modo`: 1 = Deflate, 3 = gzip (os dois que o Python abre sozinho), 2 = Zstandard (precisa do
    módulo), 0 = FastLZ (aqui os blocos vão sem compactar: serve só para o teste do "não abri")."""
    import zlib
    pedacos = [dados[i:i + bloco] for i in range(0, len(dados), bloco)]
    if len(dados) % bloco == 0:
        pedacos.append(b"")           # o Godot sempre grava (tamanho // bloco) + 1 blocos
    if modo == 1:
        blocos = [zlib.compress(p) for p in pedacos]
    elif modo == 3:
        blocos = []
        for p in pedacos:
            c = zlib.compressobj(wbits=31)
            blocos.append(c.compress(p) + c.flush())
    elif modo == 2:
        try:
            from compression import zstd
            blocos = [zstd.compress(p) for p in pedacos]
        except ImportError:
            import zstandard
            blocos = [zstandard.ZstdCompressor().compress(p) for p in pedacos]
    else:
        blocos = pedacos
    return (b"RSCC" + struct.pack("<III", modo, bloco, len(dados))
            + b"".join(struct.pack("<I", len(b)) for b in blocos) + b"".join(blocos))


def exe(caminho, pacote_do_jogo: bytes | None, motor: bytes | None = None) -> Path:
    """Um .exe com o jogo embutido no fim (None = sem jogo dentro). `motor`: o começo do arquivo."""
    with open(caminho, "wb") as f:
        f.write(motor if motor is not None else motor_falso())
        if pacote_do_jogo is not None:
            f.write(pacote_do_jogo + struct.pack("<Q", len(pacote_do_jogo)) + b"GDPC")
    return Path(caminho)


def apk(caminho, arquivos: dict, assinado: bool = True, bibliotecas: dict | None = None) -> Path:
    """Um .apk com os arquivos do jogo em assets/ ({"autoload/Licenca.gde": bytes}) e o motor em lib/."""
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as z:
        do_motor = {"AndroidManifest.xml": MANIFESTO_DO_MOTOR,
                    **(bibliotecas if bibliotecas is not None else bibliotecas_falsas())}
        for nome, dados in do_motor.items():
            z.writestr(nome, dados)
        if assinado:
            z.writestr("META-INF/CERT.SF", "Signature-Version: 1.0\n")
        for nome, dados in arquivos.items():
            z.writestr("assets/" + nome, dados)
    return Path(caminho)


def scripts_exportados(scripts: dict, motor: str, cripto: bool, chave: str = "", abertos=()) -> tuple:
    """Como os scripts saem do Godot: ({arquivo no pacote: bytes}, [os que vão criptografados no Godot 4]).

    `scripts`: {"autoload/Licenca.gd": "texto do script"}. Godot 3: vira .gde
    (criptografado) ou .gdc; Godot 4: vira .gdc. Os dois deixam um
    ".gd.remap" apontando para o arquivo novo. `abertos`: scripts que
    "escapam" da criptografia (para os testes de defeito).
    Script VAZIO, no Godot 3, vai para o pacote como está (.gd, sem nada dentro):
    o exportador de verdade não transforma arquivo vazio.
    """
    godot3 = motor.startswith("3")
    saida, cifrados = {}, []
    for nome, texto in scripts.items():
        base = nome[:-3]
        aberto = nome in abertos or not cripto
        bruto = texto.encode("utf-8") if isinstance(texto, str) else texto
        if godot3 and not bruto:
            saida[nome] = b""
            continue
        if godot3:
            novo = base + (".gdc" if aberto else ".gde")
            # .gdc de verdade guarda os textos do script abertos; o .gde é o .gdc cifrado
            saida[novo] = (b"GDSC" + bruto) if aberto else os.urandom(max(64, len(bruto)))
        else:
            novo = base + ".gdc"
            saida[novo] = b"GDSC" + bruto
            if not aberto:
                cifrados.append(novo)
        saida[nome + ".remap"] = f'[remap]\n\npath="res://{novo}"\n'.encode()
    return saida, cifrados
