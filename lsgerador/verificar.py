"""Confere o APK/EXE pronto ANTES de entregar.

O que se confere:
  * o arquivo da licença (licenca_local) está dentro do jogo;
  * a TRAVA DE LICENÇA (o script autoload/Licenca) está dentro do jogo e
    registrada para abrir junto com ele -- sem ela o jogo abriria sem pedir
    o serial, e é o arquivo pronto que vai para a máquina, não o projeto.
    O registro é LIDO nas configurações do jogo exportado (project.binary):
    tem que ser exatamente autoload/Licenca = "*res://autoload/Licenca.gd",
    sem desvio nenhum ("autoload/Licenca.<marca>") que o trocasse na máquina;
  * o HASH e o SAL do serial não aparecem em texto aberto em lugar nenhum
    do arquivo (com criptografia ligada, isso é obrigatório);
  * com criptografia: os scripts da licença e da trava estão mesmo
    criptografados (Godot 3: viram .gde; Godot 4: o pacote abre com a chave
    DESTA máquina -- o Gerador decifra o índice para ler o que tem dentro);
  * com criptografia: TODOS os scripts do jogo estão criptografados, não só
    os da licença (um script aberto é código que qualquer um lê);
  * com criptografia: o motor do jogo carrega a chave desta máquina.

Montagem SEM TRAVA (opção avançada, pedida de propósito): aí a conferência é
ao contrário na parte da licença -- NENHUM pedaço da trava pode ter ficado
dentro do arquivo (senão o jogo pediria um serial que não existe) -- e igual
no resto: criptografia e motor.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import struct
import zipfile
import zlib
from pathlib import Path

from . import aes, importar
from .nativos import faltas_no_apk as pecas_faltando
from .quiosque import faltas_no_apk as faltas_do_quiosque

CABECALHO_SCRIPT_ABERTO = (b"GDSC", b"extends", b"\xef\xbb\xbfextends")
MARCA_CIFRADO_GODOT4 = b"GDEC"  # FileAccessEncrypted do Godot 4, quando gravado com a marca
_BLOCO = 1024 * 1024

#: Como um script sai no pacote: .gd (texto), .gdc (compilado) ou .gde (criptografado, Godot 3).
EXTENSOES_DE_SCRIPT = (".gd", ".gdc", ".gde")
LICENCA = "licenca_local"
TRAVA = "autoload/Licenca"
#: O registro do autoload, como fica gravado nas configurações do jogo exportado (project.binary).
REGISTRO_DA_TRAVA = b"*res://autoload/Licenca.gd"
NOME_DO_REGISTRO = "autoload/Licenca"
VALOR_DO_REGISTRO = REGISTRO_DA_TRAVA.decode("ascii")
#: O maior índice/arquivo que o Gerador abre para conferir (o que passa disso vira aviso, não erro).
_LIMITE = 16 * 1024 * 1024

SEM_TRAVA = ("A TRAVA DE LICENÇA (autoload/Licenca) NÃO está dentro do {tipo}: o jogo abriria sem pedir o "
             "serial. Veja se o preset do jogo deixa scripts de fora (filtros de exportação).")
SEM_REGISTRO = ("A trava de licença está dentro do {tipo}, mas NÃO está registrada para abrir junto com o jogo "
                "(autoload “Licenca”): o jogo abriria sem pedir o serial.")
REGISTRO_DESVIADO = ("A trava de licença está registrada no {tipo}, mas as configurações do jogo têm um desvio "
                     "para ela ({nomes}): na máquina o Godot poderia usar o desvio no lugar da trava, e o jogo "
                     "abriria sem pedir o serial.")
REGISTRO_ILEGIVEL = ("Não consegui ler as configurações do jogo (project.binary) para confirmar que a trava de "
                     "licença abre junto com ele.")


SEM_TRAVA_PEDIDA = ("SEM A TRAVA DO SERIAL (como foi pedido): este {tipo} abre em QUALQUER aparelho, sem pedir "
                    "serial, e pode ser copiado. Nenhum serial foi gravado nele.")
TRAVA_SOBROU = ("Pedi o {tipo} SEM a trava, mas um pedaço dela ficou dentro ({onde}): o jogo pediria um serial "
                "que não existe. Não instale; mande o log da pasta “logs”.")
SCRIPTS_OK = "Todos os scripts do jogo estão criptografados ({n})."
SCRIPTS_ABERTOS = ("Há script do jogo SEM criptografia dentro do {tipo}: {nomes}. O código poderia ser lido por "
                   "quem abrir o arquivo.")
SEM_SCRIPTS = "Não achei scripts dentro do jogo para conferir a criptografia deles."

#: A marca que o motor BLINDADO carrega dentro dele (compilar.BLINDAGEM a escreve no código do Godot).
#: Motor blindado não lê o arquivo "override.cfg" (que, largado ao lado do jogo, tiraria a trava da lista
#: de inicialização) nem obedece às opções de linha de comando que trocam o pacote do jogo ou rodam um
#: script de fora. O número sobe quando a blindagem muda: motor com a marca antiga é compilado de novo.
MARCA_BLINDAGEM = "LSGERADOR-MOTOR-BLINDADO-1"
MOTOR_BLINDADO = ("Motor blindado: não lê “override.cfg” nem aceita trocar o pacote do jogo ou rodar script "
                  "pela linha de comando.")
MOTOR_SEM_BLINDAGEM = ("O motor deste {tipo} é de ANTES da blindagem: um arquivo “override.cfg” colocado ao lado "
                       "do jogo tiraria a trava. Gere de novo (o Gerador atualiza o motor sozinho); se repetir, "
                       "mande o log da pasta “logs”.")

MOTOR_OK = "Motor do jogo com a chave desta máquina (ele abre o que foi criptografado)."
QUIOSQUE_OK = "Modo quiosque dentro do APK: o jogo pode ser a tela inicial da TV Box (abrir sozinho ao ligar)."
QUIOSQUE_FALTANDO = ("O jogo pede o MODO QUIOSQUE, mas ele NÃO está inteiro dentro do APK ({faltas}). A TV Box "
                     "não abriria direto no jogo.")
PECAS_OK = ("As peças Android estão no APK: ele abre sozinho ao ligar o aparelho, e leva o que este jogo traz "
            "(Arduino pelo USB, câmera...).")
PECAS_FALTANDO = ("As peças Android deste jogo NÃO estão inteiras dentro do APK ({faltas}): o jogo não "
                  "ligaria com o aparelho, ou abriria sem falar com o Arduino ou com a câmera.")
MOTOR_ERRADO = ("O motor deste {tipo} NÃO carrega a chave desta máquina: o jogo NÃO ABRIRIA (o Godot avisa "
                "“Couldn't load project data”). O motor criptografado deste PC foi compilado com outra chave -- "
                "gere de novo (o Gerador recompila o motor sozinho); se repetir, mande o log da pasta “logs”.")


_SCRIPT_EMBUTIDO = re.compile(rb'^\[(?:sub_resource|gd_resource)\s[^\]]*type="GDScript"')
_CENAS_E_RECURSOS = (".tscn", ".tres", ".scn", ".res")


def _zstd(dados: bytes, maximo: int) -> bytes | None:
    """Abre um bloco compactado em Zstandard (o padrão do editor do Godot); None se este Python não sabe."""
    try:
        from compression import zstd  # Python 3.14 em diante
        return zstd.decompress(dados)
    except ImportError:
        pass
    try:
        import zstandard
    except ImportError:
        return None
    return zstandard.ZstdDecompressor().decompress(dados, max_output_size=max(maximo, 1))


def abrir_compactado(dados: bytes) -> bytes | None:
    """O conteúdo de um recurso binário que o Godot gravou COMPACTADO ("RSCC"); None se não deu para abrir.

    O formato (core/io/file_access_compressed.cpp): "RSCC", o tipo de compactação (0 FastLZ, 1 Deflate,
    2 Zstandard, 3 gzip), o tamanho do bloco, o tamanho total, o tamanho de cada bloco compactado e os
    blocos. O editor usa Zstandard."""
    if len(dados) < 16 or not dados.startswith(b"RSCC"):
        return None
    modo, bloco, total = struct.unpack_from("<III", dados, 4)
    if bloco == 0 or total > 16 * _LIMITE:
        return None
    quantos = total // bloco + 1
    pos = 16 + 4 * quantos
    if pos > len(dados):
        return None
    saida, falta = [], total
    try:
        for tamanho in struct.unpack_from(f"<{quantos}I", dados, 16):
            pedaco, pos = dados[pos:pos + tamanho], pos + tamanho
            if falta <= 0 or not pedaco:
                continue
            if modo == 2:
                claro = _zstd(pedaco, bloco)
            elif modo in (1, 3):
                claro = zlib.decompress(pedaco, 15 if modo == 1 else 31)
            else:
                claro = None
            if claro is None:
                return None
            saida.append(claro)
            falta -= len(claro)
    except Exception:  # bloco estragado, formato que não é o esperado
        return None
    return b"".join(saida)


def arquivos_do_projeto(projeto: Path) -> list:
    """Os arquivos do projeto que o Godot enxerga (caminhos relativos, em ordem).

    Ficam de fora as pastas que começam por ponto (.import, .godot, .git) e as que têm um arquivo
    ".gdignore" -- o Godot não importa nem exporta nada de dentro delas."""
    projeto = Path(projeto)
    achados = []
    for raiz, pastas, arquivos in os.walk(projeto):
        pastas[:] = [p for p in pastas if not p.startswith(".") and not os.path.exists(os.path.join(raiz, p, ".gdignore"))]
        for nome in arquivos:
            achados.append((Path(raiz) / nome).relative_to(projeto))
    # pela escrita do caminho, e não pelo jeito de cada sistema (o Windows ignora maiúsculas): a mesma
    # ordem em qualquer PC
    return sorted(achados, key=lambda r: r.as_posix())


def scripts_embutidos(projeto: Path, limite: int = 20, nao_lidos: list | None = None) -> list:
    """As cenas e os recursos do projeto que têm código escrito DENTRO deles (script embutido).

    O Godot 3 só criptografa os arquivos .gd. Um script embutido numa cena (.tscn/.scn) ou num
    recurso (.tres/.res) vai para o arquivo pronto como texto -- qualquer um lê. Por isso a
    montagem criptografada do Godot 3 não aceita jogo com script embutido. (No Godot 4 as cenas
    e os recursos entram na criptografia do pacote.)

    Cena ou recurso binário que o editor gravou compactado é aberto para olhar dentro. O que não
    der para abrir neste PC entra em `nao_lidos` (se a lista for passada): não é prova de defeito,
    mas também não foi conferido.
    """
    projeto = Path(projeto)
    achados = []
    for relativo in arquivos_do_projeto(projeto):
        extensao = relativo.suffix.lower()
        if extensao not in _CENAS_E_RECURSOS:
            continue
        arquivo = projeto / relativo
        try:
            if extensao in (".tscn", ".tres"):
                with open(arquivo, "rb") as f:
                    embutido = any(_SCRIPT_EMBUTIDO.match(linha) for linha in f)
            elif arquivo.stat().st_size <= _LIMITE:
                dados = arquivo.read_bytes()
                if dados.startswith(b"RSCC"):
                    dados = abrir_compactado(dados)
                if dados is None:
                    if nao_lidos is not None:
                        nao_lidos.append(relativo.as_posix())
                    continue
                embutido = b"GDScript" in dados and b"script/source" in dados
            else:
                if nao_lidos is not None:
                    nao_lidos.append(relativo.as_posix())
                continue
        except OSError:
            continue
        if embutido:
            achados.append(relativo.as_posix())
            if len(achados) >= limite:
                break
    return achados


def scripts_com_outra_extensao(projeto: Path, limite: int = 20) -> list:
    """Os scripts do projeto cuja extensão não é exatamente ".gd" (".GD", ".Gd"...).

    O Godot 3 abre o script com a extensão em maiúsculas, mas na exportação só transforma (e
    criptografa) o que termina em ".gd" em minúsculas: o outro iria para o arquivo pronto como texto."""
    return [r.as_posix() for r in arquivos_do_projeto(projeto)
            if r.suffix.lower() == ".gd" and r.suffix != ".gd"][:limite]


def configuracoes_do_jogo(dados: bytes) -> dict | None:
    """As configurações de um jogo exportado (o project.binary): {nome: valor}.

    Só os valores de texto são lidos (os autoloads são texto); os outros ficam como None. O formato
    (core/project_settings.cpp, igual no Godot 3 e no 4): "ECFG", a quantidade e, para cada
    configuração, o nome (tamanho + texto), o tamanho do valor e o valor (texto: tipo 4, tamanho,
    letras). Devolve None se `dados` não começa por um project.binary inteiro."""
    if len(dados) < 8 or not dados.startswith(b"ECFG"):
        return None
    quantas = struct.unpack_from("<I", dados, 4)[0]
    if not 0 < quantas <= 100_000:
        return None
    pos, cfg = 8, {}
    for _ in range(quantas):
        if pos + 4 > len(dados):
            return None
        tamanho = struct.unpack_from("<I", dados, pos)[0]
        pos += 4
        if not 0 < tamanho <= 4096 or pos + tamanho + 4 > len(dados):
            return None
        try:
            nome = dados[pos:pos + tamanho].decode("utf-8")
        except UnicodeDecodeError:
            return None
        if any(ord(c) < 32 for c in nome):
            return None
        pos += tamanho
        tamanho = struct.unpack_from("<I", dados, pos)[0]
        pos += 4
        if pos + tamanho > len(dados):
            return None
        valor = None
        if tamanho >= 8:
            tipo, letras = struct.unpack_from("<II", dados, pos)
            if tipo & 0xFFFF == 4 and 8 + letras <= tamanho:
                valor = dados[pos + 8:pos + 8 + letras].decode("utf-8", "replace")
        cfg[nome] = valor
        pos += tamanho
    return cfg if any("/" in nome for nome in cfg) else None


def _sobre_a_trava(cfg: dict) -> tuple:
    """(está registrada como deve?, [desvios do registro], sobrou algo dela?) nas configurações do jogo."""
    desvios = sorted(n for n in cfg if n.startswith(NOME_DO_REGISTRO + "."))
    return cfg.get(NOME_DO_REGISTRO) == VALOR_DO_REGISTRO, desvios, NOME_DO_REGISTRO in cfg or bool(desvios)


class Relatorio:
    def __init__(self):
        self.erros = []
        self.avisos = []
        self.ok_itens = []

    @property
    def ok(self):
        return not self.erros

    def texto(self):
        linhas = [f"✔ {t}" for t in self.ok_itens] + [f"⚠ {t}" for t in self.avisos] + [f"✖ {t}" for t in self.erros]
        return "\n".join(linhas)


def _procurar_em_fluxo(leitor, padroes):
    """Quais padrões (bytes) aparecem num fluxo (lê em blocos, com sobreposição)."""
    achados = set()
    maior = max(len(p) for p in padroes)
    resto = b""
    while True:
        bloco = leitor.read(_BLOCO)
        if not bloco:
            break
        janela = resto + bloco
        for p in padroes:
            if p not in achados and p in janela:
                achados.add(p)
        resto = janela[-(maior - 1):] if maior > 1 else b""
    return achados


def _padroes(hash_hex: str, sal: str):
    padroes = {hash_hex.encode(), sal.encode()}
    # UTF-32 (como o Godot 3 às vezes guarda texto) e UTF-16
    for t in (hash_hex, sal):
        padroes.add(t.encode("utf-16-le"))
        padroes.add(t.encode("utf-32-le"))
    return padroes


def _chave_em_bytes(chave: str) -> bytes | None:
    try:
        bruta = bytes.fromhex(chave or "")
    except ValueError:
        return None
    return bruta if len(bruta) == 32 else None


def _motores_do_apk(nomes) -> dict:
    """{pasta da arquitetura: [bibliotecas]} -- o motor do Godot é uma das .so de cada lib/<arquitetura>/."""
    grupos = {}
    for nome in nomes:
        partes = nome.split("/")
        if len(partes) >= 3 and partes[0] == "lib" and nome.endswith(".so"):
            grupos.setdefault(partes[1], []).append(nome)
    return grupos


def motor_tem_a_chave(caminho: Path, chave: str) -> bool | None:
    """O motor do Godot que está em `caminho` foi compilado com esta `chave`?

    A chave fica gravada dentro do motor (os 32 bytes, um atrás do outro): é com ela que o jogo
    abre o que foi criptografado. Motor compilado com OUTRA chave não abre o jogo ("Couldn't load
    project data"). Serve para o EXE (o próprio arquivo) e para o APK (em cada lib/<arquitetura>/
    uma das bibliotecas tem que carregar a chave).
    Devolve None quando não dá para saber (chave inválida, APK sem o motor, arquivo ilegível).
    """
    agulha = _chave_em_bytes(chave)
    if agulha is None:
        return None
    return _motor_contem(caminho, agulha)


def motor_blindado(caminho: Path) -> bool | None:
    """O motor do Godot que está em `caminho` (EXE, APK ou modelo de APK) é o BLINDADO?

    Ver MARCA_BLINDAGEM. Devolve None quando não dá para saber (APK sem o motor, arquivo ilegível)."""
    return _motor_contem(caminho, MARCA_BLINDAGEM.encode("ascii"))


def _motor_contem(caminho: Path, agulha: bytes) -> bool | None:
    """Os bytes `agulha` estão dentro do motor? No APK, em uma biblioteca de CADA lib/<arquitetura>/."""
    caminho = Path(caminho)
    try:
        if zipfile.is_zipfile(caminho):
            with zipfile.ZipFile(caminho) as zf:
                grupos = _motores_do_apk(zf.namelist())
                if not grupos:
                    return None
                for bibliotecas in grupos.values():
                    achou = False
                    for nome in bibliotecas:
                        with zf.open(nome) as f:
                            if _procurar_em_fluxo(f, {agulha}):
                                achou = True
                                break
                    if not achou:
                        return False
                return True
        with open(caminho, "rb") as f:
            return bool(_procurar_em_fluxo(f, {agulha}))
    except (OSError, zipfile.BadZipFile):
        return None


def abrir_cifrado_godot4(dados: bytes, chave: str) -> bytes | None:
    """O conteúdo de um arquivo que o Godot 4 criptografou, aberto com a chave (None se não abre).

    O formato (sem a marca "GDEC"): MD5 do conteúdo (16 bytes), tamanho
    (8 bytes), vetor inicial (16 bytes) e o conteúdo em AES-256-CFB, completado
    até um múltiplo de 16. O MD5 é a prova: só bate com a chave certa.
    """
    bruta = _chave_em_bytes(chave)
    if bruta is None or len(dados) < 40:
        return None
    if dados.startswith(MARCA_CIFRADO_GODOT4):
        dados = dados[4:]
    md5 = dados[:16]
    tamanho = struct.unpack("<Q", dados[16:24])[0]
    iv = dados[24:40]
    cheio = tamanho + (-tamanho % 16)
    if not 0 < tamanho <= _LIMITE or len(dados) < 40 + cheio:
        return None  # vazio não prova nada: o MD5 do nada bate com qualquer chave
    claro = aes.cfb_decifrar(bruta, iv, dados[40:40 + cheio])[:tamanho]
    return claro if hashlib.md5(claro).digest() == md5 else None


def _scripts(nomes, base: str) -> list:
    """Os arquivos de `nomes` que são o script `base` (em qualquer das formas em que ele sai)."""
    alvos = {base + ext for ext in EXTENSOES_DE_SCRIPT}
    return [n for n in nomes if n in alvos]


def _estado_godot4(dados: bytes, chave: str) -> str:
    """Um script exportado pelo Godot 4: "aberto", "cifrado" (abre com a chave) ou "estranho"."""
    if dados.startswith(CABECALHO_SCRIPT_ABERTO):
        return "aberto"
    if abrir_cifrado_godot4(dados, chave) is not None:
        return "cifrado"
    if dados.startswith(MARCA_CIFRADO_GODOT4):
        return "cifrado" if not chave else "estranho"
    return "estranho"


def _conferir_registro(rel, cfgs: list, tipo: str, visto: bool = True):
    """A trava está no pacote; aqui: ela está registrada para abrir junto com o jogo?

    `cfgs`: as configurações lidas do arquivo pronto (normalmente uma). Sem nenhuma, vale só o que
    aparece no arquivo (`visto`: o texto do registro está lá) -- e fica o aviso de que não deu para ler."""
    if not cfgs:
        if visto:
            rel.avisos.append(REGISTRO_ILEGIVEL)
        else:
            rel.erros.append(SEM_REGISTRO.format(tipo=tipo))
        return
    lidas = [_sobre_a_trava(cfg) for cfg in cfgs]
    desvios = sorted({nome for _, nomes, _ in lidas for nome in nomes})
    if not all(certa for certa, _, _ in lidas):
        rel.erros.append(SEM_REGISTRO.format(tipo=tipo))
    elif desvios:
        rel.erros.append(REGISTRO_DESVIADO.format(tipo=tipo, nomes=", ".join(desvios[:3])))
    else:
        rel.ok_itens.append(f"Trava de licença dentro do {tipo} e registrada para abrir junto com o jogo.")


def _eh_script(nome: str) -> bool:
    # o Godot reconhece a extensão sem ligar para maiúsculas: "Fase.GD" também é script
    return nome.lower().endswith(EXTENSOES_DE_SCRIPT)


def _resumo(nomes, limite: int = 5) -> str:
    nomes = sorted(nomes)
    resto = len(nomes) - limite
    return ", ".join(nomes[:limite]) + (f" (e mais {resto})" if resto > 0 else "")


def _parece_aberto(inicio: bytes) -> bool:
    """O começo de um script exportado pelo Godot 4 está legível?

    Legível é texto (.gd) ou os "tokens" (começam por GDSC e se desmontam de volta).
    O que o Godot criptografa começa por MD5 + tamanho em 8 bytes: sempre tem zeros.
    """
    if not inicio:
        return False
    if inicio.startswith(CABECALHO_SCRIPT_ABERTO):
        return True
    if b"\0" in inicio:
        return False
    texto = inicio.decode("utf-8", "replace")
    ruins = sum(1 for c in texto if c == "\ufffd" or (ord(c) < 32 and c not in "\t\r\n"))
    return ruins * 10 <= len(texto)


def _conferir_scripts(rel, tipo: str, total: int, abertos):
    """Com criptografia: nenhum script do jogo pode ter saído aberto."""
    if abertos:
        rel.erros.append(SCRIPTS_ABERTOS.format(tipo=tipo, nomes=_resumo(abertos)))
    elif total:
        rel.ok_itens.append(SCRIPTS_OK.format(n=total))
    else:
        rel.avisos.append(SEM_SCRIPTS)


def _conferir_sem_trava(rel, tipo: str, sobras, registrada: bool):
    """Montagem SEM TRAVA: nada da trava pode ter ficado dentro do arquivo."""
    onde = sorted(sobras) + (["o registro do autoload “Licenca”"] if registrada else [])
    if onde:
        rel.erros.append(TRAVA_SOBROU.format(tipo=tipo, onde=", ".join(onde[:5])))
    else:
        rel.avisos.append(SEM_TRAVA_PEDIDA.format(tipo=tipo))


def _conferir_recursos(rel, tipo: str, projeto, nomes):
    """As imagens e os sons do jogo estão todos dentro? (o Godot às vezes sai "com sucesso" sem eles)"""
    if projeto is None:
        return
    faltam = importar.fora_do_arquivo(projeto, nomes)
    if faltam:
        rel.erros.append(f"{len(faltam)} imagem(ns)/som(ns) do jogo NÃO entraram no {tipo}: {_resumo(faltam)}. "
                         "O jogo abriria com pedaços faltando.")
    else:
        rel.ok_itens.append("Imagens e sons do jogo: todos dentro.")


def verificar_apk(caminho: Path, motor: str, cripto: bool, hash_hex: str, sal: str, chave: str = "",
                  sem_trava: bool = False, quiosque: bool = False, projeto: Path | None = None,
                  pecas=None) -> Relatorio:
    rel = Relatorio()
    try:
        zf = zipfile.ZipFile(caminho)
    except zipfile.BadZipFile:
        rel.erros.append("O APK está corrompido (não é um zip válido).")
        return rel
    with zf:
        nomes = zf.namelist()
        tamanhos = {i.filename: i.file_size for i in zf.infolist()}

        def ler(nome):
            return zf.read(nome) if tamanhos.get(nome, _LIMITE + 1) <= _LIMITE else None

        licencas = [n for n in nomes if n.startswith("assets/") and Path(n).name.startswith(LICENCA + ".")]
        travas = _scripts(nomes, "assets/" + TRAVA)
        configuracoes = ler("assets/project.binary") if "assets/project.binary" in nomes else None
        if configuracoes is not None and not configuracoes.startswith(b"ECFG"):
            configuracoes = abrir_cifrado_godot4(configuracoes, chave)  # o jogo pode criptografar as configurações
        cfg = configuracoes_do_jogo(configuracoes or b"")
        if sem_trava:
            sobrou = _sobre_a_trava(cfg)[2] if cfg is not None else REGISTRO_DA_TRAVA in (configuracoes or b"")
            _conferir_sem_trava(rel, "APK", licencas + travas, sobrou)
        else:
            if not licencas:
                rel.erros.append("O arquivo da licença (licenca_local) NÃO está dentro do APK.")
            else:
                rel.ok_itens.append(f"Licença embutida: {', '.join(licencas)}")
            if not travas:
                rel.erros.append(SEM_TRAVA.format(tipo="APK"))
            else:
                _conferir_registro(rel, [] if cfg is None else [cfg], "APK")
        if not any(n.startswith("lib/") and n.endswith(".so") for n in nomes):
            rel.erros.append("O APK não tem o motor do jogo (lib/*.so).")
        if "AndroidManifest.xml" not in nomes:
            rel.erros.append("O APK não tem AndroidManifest.xml.")
        if not any(n.startswith("META-INF/") for n in nomes):
            rel.avisos.append("O APK parece não estar assinado (sem META-INF/).")
        if quiosque:  # o jogo pede o modo quiosque: ele tem que estar inteiro no APK
            faltas = faltas_do_quiosque(zf)
            if faltas:
                rel.erros.append(QUIOSQUE_FALTANDO.format(faltas="; ".join(faltas)))
            else:
                rel.ok_itens.append(QUIOSQUE_OK)
        if pecas is not None:  # o USB do Arduino, a câmera...: um APK sem elas abre, mas a máquina não joga
            faltas = pecas_faltando(zf, pecas)
            if faltas:
                rel.erros.append(PECAS_FALTANDO.format(faltas="; ".join(faltas[:5])))
            else:
                rel.ok_itens.append(PECAS_OK)

        _conferir_recursos(rel, "APK", projeto, [n[len("assets/"):] for n in nomes if n.startswith("assets/")])

        padroes = set() if sem_trava else _padroes(hash_hex, sal)  # sem trava não há serial para vazar
        agulha = _chave_em_bytes(chave) if cripto else None
        marca = MARCA_BLINDAGEM.encode("ascii") if agulha else None
        procurados = padroes | ({agulha, marca} if agulha else set())
        com_a_chave, com_a_marca = set(), set()
        vazou = []
        for info in zf.infolist():
            if info.is_dir() or not procurados:
                continue
            with zf.open(info) as f:
                achados = _procurar_em_fluxo(f, procurados)
            if agulha in achados:
                com_a_chave.add(info.filename)
            if marca in achados:
                com_a_marca.add(info.filename)
            if achados - {agulha, marca}:
                vazou.append(info.filename)
        if not sem_trava:
            _avaliar_vazamento(rel, vazou, cripto)
        if agulha:
            grupos = _motores_do_apk(nomes)
            if grupos and all(com_a_chave & set(bibliotecas) for bibliotecas in grupos.values()):
                rel.ok_itens.append(MOTOR_OK)
            elif grupos:
                rel.erros.append(MOTOR_ERRADO.format(tipo="APK"))
            if grupos and all(com_a_marca & set(bibliotecas) for bibliotecas in grupos.values()):
                rel.ok_itens.append(MOTOR_BLINDADO)
            elif grupos:
                rel.erros.append(MOTOR_SEM_BLINDAGEM.format(tipo="APK"))

        if cripto:
            # script VAZIO o Godot copia como está: não há código nele para proteger, e não entra na conta
            scripts = [n for n in nomes if n.startswith("assets/") and _eh_script(n) and tamanhos.get(n, 1) > 0]
            if motor.startswith("3."):
                abertos = [n for n in scripts if not n.endswith(".gde")]
            else:
                abertos = []
                for n in scripts:
                    with zf.open(n) as f:
                        if _parece_aberto(f.read(256)):
                            abertos.append(n)
            _conferir_scripts(rel, "APK", len(scripts), abertos)

        if cripto and licencas and not sem_trava:
            if motor.startswith("3."):
                if "assets/licenca_local.gde" in licencas and not any(n.endswith((".gd", ".gdc")) for n in licencas):
                    rel.ok_itens.append("Script da licença criptografado (.gde).")
                else:
                    rel.erros.append("A licença NÃO saiu criptografada (esperava licenca_local.gde).")
                if travas and travas != ["assets/" + TRAVA + ".gde"]:
                    rel.erros.append("A trava de licença NÃO saiu criptografada (esperava autoload/Licenca.gde).")
            else:
                # Godot 4 no Android cifra arquivo por arquivo, com a chave da máquina
                estados = {}
                for n in _scripts(licencas, "assets/" + LICENCA) + travas:
                    dados = ler(n)
                    estados.setdefault("estranho" if dados is None else _estado_godot4(dados, chave), []).append(n)
                if estados.get("aberto"):
                    rel.erros.append(f"Script NÃO criptografado: {', '.join(estados['aberto'])}.")
                elif estados.get("estranho"):
                    rel.avisos.append(f"Não reconheci o formato de {', '.join(estados['estranho'])} "
                                      "(o hash não está aberto, então ok).")
                elif estados.get("cifrado"):
                    rel.ok_itens.append("Scripts da licença e da trava criptografados com a chave desta máquina."
                                        if chave else "Script da licença criptografado (pacote Godot 4).")
                else:
                    rel.erros.append("Não achei o script da licença dentro do APK.")
    return rel


def _avaliar_vazamento(rel, vazou, cripto):
    if vazou:
        texto = f"O hash/sal do serial aparece em texto aberto em: {', '.join(vazou[:5])}."
        if cripto:
            rel.erros.append(texto + " A criptografia NÃO funcionou.")
        else:
            rel.avisos.append(texto + " (esperado sem criptografia: qualquer um consegue ler)")
    else:
        rel.ok_itens.append("Hash e sal do serial não aparecem em texto aberto.")


class _PacoteIlegivel(Exception):
    """O índice do pacote não deu para ler (vira aviso: não é prova de defeito)."""

    def __init__(self, motivo: str, marcas: int | None = None):
        super().__init__(motivo)
        self.marcas = marcas  # as marcas do cabeçalho, quando deu para ler até ali


class _ChaveErrada(Exception):
    """O índice está criptografado e NÃO abre com a chave desta máquina (vira erro)."""


def _entradas(fonte, quantas: int, com_marcas: bool) -> list:
    """[(caminho, marcas do arquivo, tamanho)] -- no Godot 4 a marca 1 quer dizer "este arquivo está
    criptografado"."""
    if quantas > 500_000:
        raise _PacoteIlegivel("o índice diz ter arquivos demais")
    resto = 8 + 8 + 16 + (4 if com_marcas else 0)  # posição, tamanho, MD5 (e as marcas, no Godot 4)
    arquivos = []
    for _ in range(quantas):
        bruto = fonte.read(4)
        tamanho = struct.unpack("<I", bruto)[0] if len(bruto) == 4 else -1
        if not 0 < tamanho <= 4096:
            raise _PacoteIlegivel("o índice está cortado")
        nome = fonte.read(tamanho)
        cauda = fonte.read(resto)
        if len(nome) != tamanho or len(cauda) != resto:
            raise _PacoteIlegivel("o índice está cortado")
        caminho = nome.rstrip(b"\0").decode("utf-8", "replace")
        marcas = struct.unpack("<I", cauda[-4:])[0] if com_marcas else 0
        arquivos.append((caminho[6:] if caminho.startswith("res://") else caminho, marcas,
                         struct.unpack("<Q", cauda[8:16])[0]))
    return arquivos


def indice_do_pacote(arquivo, chave: str = "") -> tuple:
    """(marcas do pacote, [caminhos dos arquivos]) do jogo embutido no fim de um EXE do Godot."""
    marcas, arquivos = arquivos_do_pacote(arquivo, chave)
    return marcas, [caminho for caminho, _ in arquivos]


def arquivos_do_pacote(arquivo, chave: str = "") -> tuple:
    """(marcas do pacote, [(caminho, marcas do arquivo)]) do jogo embutido no fim de um EXE do Godot."""
    marcas, arquivos = _ler_pacote(arquivo, chave)
    return marcas, [(caminho, m) for caminho, m, _ in arquivos]


def _regiao_do_pacote(arquivo) -> tuple:
    """(onde começa, onde acaba) o pacote do jogo embutido no fim de um EXE do Godot."""
    arquivo.seek(0, 2)
    fim = arquivo.tell()
    if fim < 12:
        raise _PacoteIlegivel("o arquivo é pequeno demais")
    arquivo.seek(fim - 12)
    cauda = arquivo.read(12)
    if cauda[-4:] != b"GDPC":
        raise _PacoteIlegivel("o jogo não está embutido no EXE")
    inicio = fim - 12 - struct.unpack("<Q", cauda[:8])[0]
    if inicio < 0:
        raise _PacoteIlegivel("o tamanho do pacote não confere")
    return inicio, fim - 12


def configuracoes_do_exe(arquivo, maximo: int = 32) -> list:
    """As configurações do jogo (project.binary) que estão no pacote embutido no EXE -- normalmente uma.

    O pacote é percorrido atrás do começo de um project.binary ("ECFG"); cada lugar achado é lido e
    só vale se for um project.binary inteiro. Assim a conferência não depende de como cada versão do
    Godot anota a posição dos arquivos. Lista vazia: não achei (ou o jogo não está embutido)."""
    try:
        inicio, fim = _regiao_do_pacote(arquivo)
    except _PacoteIlegivel:
        return []
    lugares, pos, resto = [], inicio, b""
    arquivo.seek(inicio)
    while pos < fim and len(lugares) < maximo:
        bloco = arquivo.read(min(_BLOCO, fim - pos))
        if not bloco:
            break
        janela = resto + bloco
        i = janela.find(b"ECFG")
        while i != -1 and len(lugares) < maximo:
            lugares.append(pos - len(resto) + i)
            i = janela.find(b"ECFG", i + 1)
        pos += len(bloco)
        resto = janela[-3:]
    achadas = []
    for lugar in lugares:
        arquivo.seek(lugar)
        cfg = configuracoes_do_jogo(arquivo.read(min(_LIMITE, fim - lugar)))
        if cfg is not None:
            achadas.append(cfg)
    return achadas


def _ler_pacote(arquivo, chave: str = "") -> tuple:
    """(marcas do pacote, [(caminho, marcas do arquivo, tamanho)]) do jogo embutido no fim de um EXE do Godot.

    Godot 3 (formato 1): o índice vem aberto, logo depois do cabeçalho.
    Godot 4 (formatos 2 e 3): pode vir criptografado -- aí abre com a `chave`.
    Levanta _PacoteIlegivel (não deu para ler) ou _ChaveErrada.
    """
    inicio, _fim = _regiao_do_pacote(arquivo)
    arquivo.seek(inicio)
    cab = arquivo.read(20)
    if len(cab) < 20 or cab[:4] != b"GDPC":
        raise _PacoteIlegivel("não achei o começo do pacote")
    formato = struct.unpack("<I", cab[4:8])[0]
    if formato == 1:                       # Godot 3
        arquivo.seek(16 * 4, 1)
        return 0, _entradas(arquivo, struct.unpack("<I", arquivo.read(4))[0], False)
    if formato not in (2, 3):
        raise _PacoteIlegivel(f"formato de pacote desconhecido ({formato})")
    marcas, _base = struct.unpack("<IQ", arquivo.read(12))
    if formato == 3:                       # Godot 4.5+: o índice fica no fim, o cabeçalho diz onde
        arquivo.seek(inicio + struct.unpack("<Q", arquivo.read(8))[0])
    else:
        arquivo.seek(16 * 4, 1)
    bruto = arquivo.read(4)
    if len(bruto) != 4:
        raise _PacoteIlegivel("o índice está cortado", marcas)
    quantas = struct.unpack("<I", bruto)[0]
    if not marcas & 1:
        try:
            return marcas, _entradas(arquivo, quantas, True)
        except _PacoteIlegivel as exc:
            raise _PacoteIlegivel(str(exc), marcas) from None
    if _chave_em_bytes(chave) is None:
        raise _PacoteIlegivel("o índice está criptografado e a conferência não recebeu a chave", marcas)
    cab = arquivo.read(40)
    if len(cab) < 40:
        raise _PacoteIlegivel("o índice está cortado", marcas)
    tamanho = struct.unpack("<Q", cab[16:24])[0]
    if tamanho > _LIMITE:
        raise _PacoteIlegivel("o índice é grande demais para conferir", marcas)
    claro = abrir_cifrado_godot4(cab + arquivo.read(tamanho + (-tamanho % 16)), chave)
    if claro is None:
        raise _ChaveErrada()
    try:
        return marcas, _entradas(io.BytesIO(claro), quantas, True)
    except _PacoteIlegivel as exc:
        raise _PacoteIlegivel(str(exc), marcas) from None


def verificar_exe(caminho: Path, motor: str, cripto: bool, hash_hex: str, sal: str, chave: str = "",
                  sem_trava: bool = False, projeto: Path | None = None) -> Relatorio:
    rel = Relatorio()
    caminho = Path(caminho)
    godot3 = motor.startswith("3.")
    marcas, arquivos, ilegivel, chave_errada, cfgs = None, None, "", False, []
    with open(caminho, "rb") as f:
        if f.read(2) != b"MZ":
            rel.erros.append("O EXE não é um executável do Windows válido.")
            return rel
        f.seek(0)
        # os nomes da licença só servem se o índice do pacote não der para ler (conferência antiga)
        nomes_no_fluxo = {b"licenca_local.gde", b"licenca_local.gdc", b"licenca_local.gd"}
        agulha = _chave_em_bytes(chave) if cripto else None
        padroes = set() if sem_trava else _padroes(hash_hex, sal)  # sem trava não há serial para vazar
        marca = MARCA_BLINDAGEM.encode("ascii") if agulha else None
        achados = _procurar_em_fluxo(f, padroes | {REGISTRO_DA_TRAVA} | nomes_no_fluxo
                                     | ({agulha, marca} if agulha else set()))
        f.seek(-12, 2)
        embutido = f.read(12)[-4:] == b"GDPC"
        if embutido:
            try:
                marcas, arquivos = _ler_pacote(f, chave if cripto else "")
            except _ChaveErrada:
                chave_errada = True
            except _PacoteIlegivel as exc:
                ilegivel, marcas = str(exc), exc.marcas
            except (struct.error, OSError) as exc:
                ilegivel = exc.__class__.__name__
            try:
                cfgs = configuracoes_do_exe(f)
            except (struct.error, OSError):
                cfgs = []
    # o que as configurações do jogo dizem da trava; sem elas, vale o que aparece no arquivo
    sobrou_registro = any(_sobre_a_trava(cfg)[2] for cfg in cfgs) if cfgs else REGISTRO_DA_TRAVA in achados
    if not embutido:
        rel.avisos.append("O jogo não está embutido no EXE (procure um .pck ao lado dele).")
    else:
        rel.ok_itens.append("Jogo embutido no EXE (um arquivo só).")

    caminhos = None if arquivos is None else [c for c, _, _ in arquivos]
    vazou = achados - {REGISTRO_DA_TRAVA} - nomes_no_fluxo - {agulha, marca}
    if not sem_trava:
        _avaliar_vazamento(rel, ["o EXE"] if vazou else [], cripto)
    if agulha:
        if agulha in achados:
            rel.ok_itens.append(MOTOR_OK)
        else:
            rel.erros.append(MOTOR_ERRADO.format(tipo="EXE"))
        if marca in achados:
            rel.ok_itens.append(MOTOR_BLINDADO)
        else:
            rel.erros.append(MOTOR_SEM_BLINDAGEM.format(tipo="EXE"))

    if chave_errada:
        rel.erros.append("O pacote do jogo NÃO abre com a chave desta máquina: a criptografia saiu errada.")
    elif caminhos is None:
        if embutido:
            rel.avisos.append(f"Não consegui ler a lista de arquivos do jogo ({ilegivel}) para confirmar " +
                              ("que nada da trava ficou dentro." if sem_trava else
                               "que a licença e a trava estão dentro."))
        if sem_trava:
            # sem a lista, vale o que aparece no arquivo: o nome da licença ou o registro da trava
            _conferir_sem_trava(rel, "EXE", [n.decode() for n in nomes_no_fluxo & achados], sobrou_registro)
        elif cripto and godot3:
            if b"licenca_local.gde" in achados and b"licenca_local.gdc" not in achados:
                rel.ok_itens.append("Script da licença criptografado (.gde).")
            else:
                rel.erros.append("A licença NÃO saiu criptografada (esperava licenca_local.gde no pacote).")
    else:
        _conferir_recursos(rel, "EXE", projeto, caminhos)
        licencas, travas = _scripts(caminhos, LICENCA), _scripts(caminhos, TRAVA)
        if sem_trava:
            _conferir_sem_trava(rel, "EXE", licencas + travas, sobrou_registro)
        else:
            if not licencas:
                rel.erros.append("O arquivo da licença (licenca_local) NÃO está dentro do EXE.")
            if not travas:
                rel.erros.append(SEM_TRAVA.format(tipo="EXE"))
            else:
                _conferir_registro(rel, cfgs, "EXE", visto=REGISTRO_DA_TRAVA in achados)
            if cripto and godot3:
                if licencas == [LICENCA + ".gde"]:
                    rel.ok_itens.append("Script da licença criptografado (.gde).")
                elif licencas:
                    rel.erros.append("A licença NÃO saiu criptografada (esperava licenca_local.gde no pacote).")
                if travas and travas != [TRAVA + ".gde"]:
                    rel.erros.append("A trava de licença NÃO saiu criptografada (esperava autoload/Licenca.gde).")
        if cripto:
            # script VAZIO o Godot copia como está: não há código nele para proteger, e não entra na conta
            scripts = [(c, m) for c, m, tamanho in arquivos if _eh_script(c) and tamanho > 0]
            if godot3:
                abertos = [c for c, _ in scripts if not c.endswith(".gde")]
            else:
                abertos = [c for c, m in scripts if not m & 1]  # marca 1 = arquivo criptografado
            _conferir_scripts(rel, "EXE", len(scripts), abertos)

    if cripto and not godot3 and not chave_errada:
        if marcas is None:
            rel.avisos.append("Não consegui ler o cabeçalho do pacote do Godot 4 para confirmar a criptografia.")
        elif marcas & 1:
            rel.ok_itens.append("Pacote do Godot 4 com o índice criptografado (abre com a chave desta máquina)."
                                if caminhos is not None else "Pacote do Godot 4 com o índice criptografado.")
        else:
            rel.erros.append("O pacote do Godot 4 NÃO está criptografado.")
    return rel


def verificar(caminho: Path, plataforma: str, motor: str, cripto: bool, hash_hex: str, sal: str,
              chave: str = "", sem_trava: bool = False, quiosque: bool = False,
              projeto: Path | None = None, pecas=None) -> Relatorio:
    """`chave` (64 hexadecimais) é a da máquina: com ela a conferência abre o que o Godot 4 criptografou.

    `sem_trava`: a montagem foi pedida SEM a trava do serial (aí `hash_hex` e `sal` não valem nada).
    `quiosque`: o jogo pede o modo quiosque (só APK): o complemento tem que estar inteiro lá dentro.
    `projeto`: o código do jogo, para conferir se todas as imagens e sons foram junto.
    `pecas`: as peças Android do jogo (nativos.Preparadas) que têm que estar no APK."""
    if plataforma == "android":
        return verificar_apk(caminho, motor, cripto, hash_hex, sal, chave, sem_trava, quiosque, projeto, pecas)
    return verificar_exe(caminho, motor, cripto, hash_hex, sal, chave, sem_trava, projeto)
