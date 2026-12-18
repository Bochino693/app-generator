"""Coisas de apoio dos testes: site de mentira, zip estilo GitHub, pastas temporárias."""
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ_APP = AQUI.parent
if str(RAIZ_APP) not in sys.path:
    sys.path.insert(0, str(RAIZ_APP))

from lsgerador.chaves import (chave_do_serial, chave_pool, digital_da_chave,  # noqa: E402
                              indice_pool, pool_de)
from lsgerador.config import Config, Pastas  # noqa: E402
from lsgerador.site import ErroSite  # noqa: E402

FIXTURES = AQUI / "fixtures"
GODOT_FALSO = AQUI / "godot_falso.py"
CHAVE = "0f1e2d3c4b5a69788796a5b4c3d2e1f000112233445566778899aabbccddeeff"
OUTRA_CHAVE = "ffeeddccbbaa99887766554433221100f0e1d2c3b4a5968778695a4b3c2d1e0f"
assert len(CHAVE) == 64 and len(OUTRA_CHAVE) == 64
SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"


def instalar_pool_falso(fer, motor, plataforma, mestra=CHAVE, tamanho=8):
    """Escreve templates de mentira para cada chave do pool (como se tivessem sido compilados)."""
    for _, chave, digital in pool_de(mestra, tamanho):
        instalar_template_falso(fer, motor, plataforma, digital, chave)


def instalar_template_falso(fer, motor, plataforma, digital, chave="", blindado=True):
    """Um template como a compilação deixa: o motor, com a `chave` gravada dentro ("" = sem chave nenhuma).

    `blindado=False`: o motor que um Gerador de antes da blindagem deixou neste PC."""
    import pacotes
    tpl = fer.template_por_digital(motor, plataforma, digital)
    tpl.parent.mkdir(parents=True, exist_ok=True)
    if plataforma == "android":
        pacotes.modelo_apk(tpl, chave, blindado=blindado)
    else:
        tpl.write_bytes(pacotes.motor_falso(chave, blindado=blindado))
    return tpl


def publicar_motor_pronto(caso, fer, motor, plataforma, blindado=True, guardar=True, limpar=True) -> dict:
    """Faz de conta que o programa saiu com um MOTOR PRONTO de (motor, plataforma) -- vale até o teste acabar.

    `guardar`: o arquivo já está baixado neste PC (nenhum teste vai à internet por causa dele).
    `limpar`: as outras combinações ficam SEM motor pronto. Devolve a ficha ({"arquivo", "sha256", "tamanho", "dados"})."""
    import hashlib
    from unittest import mock

    import pacotes
    from lsgerador import motores
    if plataforma == "android":
        caminho = caso.tmp / f"pronto-{motor}.apk"
        pacotes.modelo_apk(caminho, motores.CHAVE_DE_LUGAR, blindado=blindado)
        dados = caminho.read_bytes()
    else:
        dados = pacotes.motor_falso(motores.CHAVE_DE_LUGAR, blindado=blindado)
    sha = hashlib.sha256(dados).hexdigest()
    info = {"arquivo": motores.nome_publicado(motor, plataforma, sha), "sha256": sha, "tamanho": len(dados)}
    remendo = mock.patch.dict(motores.PRONTOS, {(motor, plataforma): info}, clear=limpar)
    remendo.start()
    caso.addCleanup(remendo.stop)
    if guardar:
        guardado = fer.base / "motores" / info["arquivo"]
        guardado.parent.mkdir(parents=True, exist_ok=True)
        guardado.write_bytes(dados)
    return {**info, "dados": dados}


def chave_do_build(mestra, serial, tamanho=8, modo="pool"):
    """A chave que o Montador deve usar para este serial (com o pool TODO instalado)."""
    if modo == "unica":
        return chave_do_serial(mestra, serial)
    return chave_pool(mestra, indice_pool(serial, tamanho))

PROJECT_GODOT_COM_TRAVA = """config_version=4

[application]

config/name="Jogo de teste"

[autoload]

Licenca="*res://autoload/Licenca.gd"
"""

PROJECT_GODOT_SEM_TRAVA = """config_version=4

[application]

config/name="Jogo de teste sem trava"
"""


def fixture(nome):
    return (FIXTURES / nome).read_text(encoding="utf-8")


def zip_github(destino: Path, arquivos: dict, topo="Bochino693-jogo-a1b2c3d"):
    """Zip com a pasta "dono-repo-sha/" em volta de tudo, como o GitHub entrega."""
    with zipfile.ZipFile(destino, "w") as z:
        z.writestr(f"{topo}/", "")
        for nome, conteudo in arquivos.items():
            z.writestr(f"{topo}/{nome}", conteudo)
    return destino


def arquivos_de_jogo(motor="3.6", presets="presets_grid_blast_36.cfg", com_trava=True, pasta=""):
    """Os arquivos de um jogo. presets=None = jogo novo, que chegou sem export_presets.cfg."""
    pre = f"{pasta}/" if pasta else ""
    licenca = "licenca_local_36.gd" if motor.startswith("3.") else "licenca_local_461.gd"
    arqs = {
        f"{pre}project.godot": PROJECT_GODOT_COM_TRAVA if com_trava else PROJECT_GODOT_SEM_TRAVA,
        f"{pre}main.gd": "extends Node\n",
        "README.md": "jogo\n",
    }
    if presets:
        arqs[f"{pre}export_presets.cfg"] = fixture(presets)
    if com_trava:
        arqs[f"{pre}autoload/Licenca.gd"] = "extends Node\n# trava de licença\n"
        arqs[f"{pre}licenca_local.gd"] = fixture(licenca)
    return arqs


class SiteFalso:
    """Faz o papel do site (API do Gerador)."""

    def __init__(self, zip_fonte: Path, chave=CHAVE, numero=7, serial="ABCD-EFGH-JKLM-NPQR", jogo="grid-blast"):
        self.zip_fonte = Path(zip_fonte)
        self._chave = chave
        self.numero = numero
        self.serial = serial
        self.jogo = jogo
        self.criadas = []
        self.buscas = []
        self.registrados = []
        self.pedidos_fonte = []
        self.falhar_registro = False

    def _lic(self, jogo, estabelecimento="Bar do Ze"):
        return {"id": 42, "serial": self.serial, "numero_maquina": self.numero, "jogo": jogo,
                "jogo_titulo": jogo.upper(), "estabelecimento": estabelecimento, "apelido": "", "ativo": True}

    def chave(self):
        return {"chave": self._chave, "digital": digital_da_chave(self._chave)}

    def criar_licenca(self, jogo, estabelecimento, apelido=""):
        self.criadas.append((jogo, estabelecimento, apelido))
        return self._lic(jogo, estabelecimento)

    def buscar_licenca(self, texto):
        self.buscas.append(texto)
        t = texto.strip().upper().replace("-", "")
        if not ((t.isdigit() and int(t) == self.numero) or t == self.serial.replace("-", "")):
            raise ErroSite("Nenhuma máquina com esse serial ou Nº.", 404)
        return self._lic(self.jogo)

    def fonte(self, variante_id):
        self.pedidos_fonte.append(variante_id)
        return {"repo": "Bochino693/jogo", "ref": "main", "sha": SHA, "url": self.zip_fonte.as_uri()}

    def registrar_apk(self, dados):
        if self.falhar_registro:
            raise ErroSite("site fora do ar", 503)
        self.registrados.append(dados)
        return {"id": len(self.registrados)}


class CasoComPasta(unittest.TestCase):
    """Cada teste ganha uma pasta temporária limpa (self.tmp) e as Pastas do Gerador nela."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lsgerador-teste-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.pastas = Pastas(self.tmp / "gerador").criar()
        self.conf = Config(self.pastas.config)
        self.conf["pasta_saida"] = str(self.tmp / "saida")
        self.logs = []

    def log(self, texto):
        self.logs.append(str(texto))


def ler_dex(dados: bytes) -> tuple:
    """Um arquivo .dex (o código Java de um APK), lido direto -- sem ferramenta do Android.

    Devolve (definidas, mencionadas), as duas no formato {classe: {(método, assinatura)}}:
    `definidas` é o que o arquivo DEFINE (as classes que moram nele e os métodos de cada uma);
    `mencionadas` é tudo que ele cita, definido nele ou só chamado."""
    def uleb(p):
        valor = desloca = 0
        while True:
            b = dados[p]
            p += 1
            valor |= (b & 0x7F) << desloca
            desloca += 7
            if not b & 0x80:
                return valor, p

    if dados[:4] != b"dex\n":
        raise ValueError("não é um arquivo .dex")
    n_str, o_str, n_tipo, o_tipo, n_proto, o_proto = struct.unpack_from("<6I", dados, 0x38)
    n_met, o_met, n_cls, o_cls = struct.unpack_from("<4I", dados, 0x58)
    palavras = {}

    def palavra(i):
        if i not in palavras:
            p = struct.unpack_from("<I", dados, o_str + 4 * i)[0]
            _, p = uleb(p)
            palavras[i] = dados[p:dados.index(b"\x00", p)].decode("utf-8", "replace")
        return palavras[i]

    def tipo(i):
        return palavra(struct.unpack_from("<I", dados, o_tipo + 4 * i)[0])

    def assinatura(i):
        _, retorno, parametros = struct.unpack_from("<3I", dados, o_proto + 12 * i)
        entra = ""
        if parametros:
            quantos = struct.unpack_from("<I", dados, parametros)[0]
            entra = "".join(tipo(t) for t in struct.unpack_from(f"<{quantos}H", dados, parametros + 4))
        return f"({entra}){tipo(retorno)}"

    metodos = []
    mencionadas = {}
    for i in range(n_met):
        classe, proto, nome = struct.unpack_from("<HHI", dados, o_met + 8 * i)
        metodos.append((tipo(classe), palavra(nome), assinatura(proto)))
        mencionadas.setdefault(metodos[-1][0], set()).add(metodos[-1][1:])

    definidas = {}
    for i in range(n_cls):
        classe, _, _, _, _, _, dados_da_classe, _ = struct.unpack_from("<8I", dados, o_cls + 32 * i)
        dela = definidas.setdefault(tipo(classe), set())
        if not dados_da_classe:
            continue
        p = dados_da_classe
        estaticos, p = uleb(p)
        de_instancia, p = uleb(p)
        diretos, p = uleb(p)
        virtuais, p = uleb(p)
        for _ in range(2 * (estaticos + de_instancia)):   # cada campo: 2 números
            _, p = uleb(p)
        for quantos in (diretos, virtuais):
            indice = 0
            for _ in range(quantos):
                salto, p = uleb(p)
                _, p = uleb(p)
                _, p = uleb(p)
                indice += salto
                dela.add(metodos[indice][1:])
    return definidas, mencionadas
