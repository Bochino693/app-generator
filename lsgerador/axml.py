"""Lê e regrava o AndroidManifest.xml que vai DENTRO de um APK (o XML binário do Android).

Dentro do APK o manifesto não é texto: é uma tabela de palavras seguida de uma
fila de "nós" (abre elemento, fecha elemento...), em que cada nome é o número
de uma palavra da tabela. Para acrescentar um elemento é preciso pôr as
palavras novas na tabela e os nós novos na fila -- é o que este módulo faz,
sem ferramenta de fora (o apktool não entra no Gerador).

Três regras do Android que o módulo respeita, porque sem elas o aparelho
recusa o APK ou lê o manifesto errado:

  * o nome de um atributo do Android (android:name, android:exported...) vale
    pelo NÚMERO dele, guardado numa lista ao lado da tabela; as palavras dessa
    lista ficam no começo da tabela, na mesma ordem. Atributo novo entra logo
    depois delas (e quem vinha depois anda uma casa);
  * dentro de um elemento, os atributos ficam em ordem crescente desse número;
  * o que já estava no arquivo sai igual: ler e gravar sem mudar nada devolve
    os mesmos bytes (os testes conferem com o manifesto de verdade do Godot).

O módulo também passa XML de texto para esse formato (`por_xml`, `de_texto`): é
como entram no APK o manifesto e os recursos dos complementos dos jogos
(nativos.py).
"""
from __future__ import annotations

import json
import re
import struct
import xml.etree.ElementTree as ET
from functools import lru_cache

from .trava import pasta_modelos

#: O "android:" dos atributos.
ANDROID = "http://schemas.android.com/apk/res/android"

#: Os atributos do Android que o Gerador sabe escrever: nome -> número (os do android.R.attr).
ATRIBUTOS = {
    "theme": 0x01010000,
    "label": 0x01010001,
    "icon": 0x01010002,
    "name": 0x01010003,
    "enabled": 0x0101000E,
    "exported": 0x01010010,
    "taskAffinity": 0x01010012,
    "excludeFromRecents": 0x01010017,
    "launchMode": 0x0101001D,
    "value": 0x01010024,
    "noHistory": 0x0101022D,
    "minSdkVersion": 0x0101020C,
    "targetSdkVersion": 0x01010270,
}

_SEM = 0xFFFFFFFF
_XML, _TABELA, _NUMEROS = 0x0003, 0x0001, 0x0180
_ABRE_NS, _FECHA_NS, _ABRE, _FECHA, _TEXTO = 0x0100, 0x0101, 0x0102, 0x0103, 0x0104
_UTF8 = 0x100
_T_REFERENCIA, _T_PALAVRA, _T_NUMERO, _T_INTEIRO, _T_HEXA, _T_LOGICO = 0x01, 0x03, 0x04, 0x10, 0x11, 0x12
_FERRAMENTAS = "http://schemas.android.com/tools"


class ErroAxml(Exception):
    """O manifesto binário não está como este módulo sabe ler (a mensagem diz o quê)."""


class Referencia(int):
    """O valor "@número" de um atributo: aponta para um recurso (um tema, um ícone...)."""


class Hexa(int):
    """Um número de "opções somadas" (android:configChanges, foregroundServiceType...)."""


@lru_cache(maxsize=1)
def publico() -> dict:
    """O que é público no Android (feito por ferramentas_dev/atributos_android.py):
    {"attr": {nome: [número, formatos, {nome da opção: valor}]}, "style": {nome: número}}."""
    return json.loads((pasta_modelos() / "android_publico.json").read_text(encoding="utf-8"))


def _numero_do_atributo(nome: str) -> int:
    numero = ATRIBUTOS.get(nome) or (publico()["attr"].get(nome) or [0])[0]
    if not numero:
        raise ErroAxml(f"não sei o número do atributo android:{nome}")
    return numero


def valor_do_texto(nome: str, texto: str, recurso=None):
    """O valor de android:`nome`="`texto`" do jeito que o Android guarda: texto, True/False, número, Hexa ou
    Referencia. `recurso(tipo, nome)`: devolve o número de um recurso do próprio APK ("@xml/teclas")."""
    if texto == "@null":
        return Referencia(0)
    achado = re.fullmatch(r"@(\+?)(?:([\w.]+):)?(\w+)/([\w.]+)", texto)
    if achado:
        _, dono, tipo, qual = achado.groups()
        if dono == "android":
            numero = publico().get(tipo, {}).get(qual)
            if tipo != "style" or numero is None:
                raise ErroAxml(f"não sei o número de {texto}")
            return Referencia(numero)
        if dono or recurso is None:
            raise ErroAxml(f"não sei de onde vem {texto}")
        return recurso(tipo, qual)
    if texto.startswith(("?", "@")) and len(texto) > 1:
        raise ErroAxml(f"não sei gravar {texto} (em android:{nome})")
    ficha = publico()["attr"].get(nome) or [0, "s"]
    formatos, opcoes = ficha[1] or "s", ficha[2] if len(ficha) > 2 else {}
    if "b" in formatos and texto in ("true", "false"):
        return texto == "true"
    if ("e" in formatos or "f" in formatos) and texto:
        partes = [x.strip() for x in texto.split("|")]
        if all(x in opcoes for x in partes):
            soma = 0
            for x in partes:
                soma |= opcoes[x]
            return Hexa(soma) if "f" in formatos else soma
    if "i" in formatos and re.fullmatch(r"-?\d{1,10}", texto):
        return int(texto)
    if set("ief") & set(formatos) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", texto):
        return Hexa(int(texto, 16))
    if "n" in formatos and re.fullmatch(r"-?\d+\.\d+", texto):
        return float(texto)
    if "s" in formatos:
        return texto
    raise ErroAxml(f"não sei gravar android:{nome}=\"{texto}\"")


class Atributo:
    __slots__ = ("ns", "nome", "bruto", "tipo", "dado")

    def __init__(self, ns, nome, bruto, tipo, dado):
        self.ns, self.nome, self.bruto, self.tipo, self.dado = ns, nome, bruto, tipo, dado


class No:
    """Um nó da fila. `a` e `b` são números de palavra (o que cada um é depende do `tipo`)."""
    __slots__ = ("tipo", "linha", "comentario", "a", "b", "atributos", "posicoes", "valor")

    def __init__(self, tipo, linha, comentario, a, b, atributos=None, posicoes=(0, 0, 0), valor=b""):
        self.tipo, self.linha, self.comentario, self.a, self.b = tipo, linha, comentario, a, b
        self.atributos = atributos if atributos is not None else []
        self.posicoes = posicoes  # (id, class, style): a POSIÇÃO do atributo, começando em 1 (0 = não tem)
        self.valor = valor        # só no nó de texto: os 8 bytes do valor


def _ler_tabela(dados: bytes, inicio: int) -> tuple:
    tipo, cabecalho, tamanho = struct.unpack_from("<HHI", dados, inicio)
    if tipo != _TABELA or cabecalho != 28:
        raise ErroAxml("o manifesto não começa pela tabela de palavras")
    quantas, estilos, bandeiras, onde, _ = struct.unpack_from("<IIIII", dados, inicio + 8)
    if estilos:
        raise ErroAxml("a tabela de palavras do manifesto tem estilos (não sei regravar)")
    utf8 = bool(bandeiras & _UTF8)
    palavras = []
    for i in range(quantas):
        p = inicio + onde + struct.unpack_from("<I", dados, inicio + 28 + 4 * i)[0]
        if utf8:
            n = dados[p]                       # tamanho em letras (1 ou 2 bytes): só pulo
            p += 2 if n & 0x80 else 1
            n = dados[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | dados[p + 1]
                p += 1
            p += 1
            palavras.append(dados[p:p + n].decode("utf-8", errors="surrogatepass"))
        else:
            n = struct.unpack_from("<H", dados, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", dados, p)[0]
                p += 2
            palavras.append(dados[p:p + 2 * n].decode("utf-16-le", errors="surrogatepass"))
    return palavras, bandeiras, inicio + tamanho


def _tamanho_utf8(n: int) -> bytes:
    if n > 0x7FFF:
        raise ErroAxml("palavra grande demais para o manifesto")
    return bytes([n]) if n < 0x80 else bytes([0x80 | (n >> 8), n & 0xFF])


def _gravar_tabela(palavras: list, bandeiras: int) -> bytes:
    corpo = bytearray()
    onde = []
    for palavra in palavras:
        onde.append(len(corpo))
        if bandeiras & _UTF8:
            bruto = palavra.encode("utf-8", errors="surrogatepass")
            letras = len(palavra.encode("utf-16-le", errors="surrogatepass")) // 2
            corpo += _tamanho_utf8(letras) + _tamanho_utf8(len(bruto)) + bruto + b"\x00"
        else:
            bruto = palavra.encode("utf-16-le", errors="surrogatepass")
            n = len(bruto) // 2
            if n > 0x7FFF:
                corpo += struct.pack("<HH", 0x8000 | (n >> 16), n & 0xFFFF)
            else:
                corpo += struct.pack("<H", n)
            corpo += bruto + b"\x00\x00"
    corpo += b"\x00" * (-len(corpo) % 4)
    inicio = 28 + 4 * len(palavras)
    return (struct.pack("<HHIIIIII", _TABELA, 28, inicio + len(corpo), len(palavras), 0, bandeiras, inicio, 0)
            + b"".join(struct.pack("<I", p) for p in onde) + bytes(corpo))


class Axml:
    """O manifesto aberto: `palavras` (a tabela), `numeros` (os dos atributos) e `nos` (a fila)."""

    def __init__(self, dados: bytes):
        try:
            self._ler(bytes(dados))
        except (struct.error, IndexError, UnicodeDecodeError) as exc:
            raise ErroAxml(f"o manifesto binário está cortado ou não é um manifesto ({exc})") from None

    @classmethod
    def novo(cls) -> "Axml":
        """Um XML binário vazio (para `por_xml` encher)."""
        x = cls.__new__(cls)
        x.palavras, x._bandeiras, x.numeros, x.nos = [], 0, [], []
        return x

    @classmethod
    def de_texto(cls, xml: bytes, recurso=None) -> "Axml":
        """O XML de texto `xml` (um arquivo de res/) no formato binário."""
        try:
            raiz = ET.fromstring(xml)
        except ET.ParseError as exc:
            raise ErroAxml(f"o XML não abre ({exc})") from None
        x = cls.novo()
        prefixo, endereco = x._palavra("android"), x._palavra(ANDROID)
        x.nos = [No(_ABRE_NS, 1, _SEM, prefixo, endereco), No(_FECHA_NS, 1, _SEM, prefixo, endereco)]
        x.por_xml(None, raiz, recurso)
        return x

    # ------------------------------------------------------------------ ler
    def _ler(self, dados: bytes):
        tipo, cabecalho, total = struct.unpack_from("<HHI", dados, 0)
        if tipo != _XML or cabecalho != 8 or total > len(dados):
            raise ErroAxml("o arquivo não é um XML binário do Android")
        self.palavras, self._bandeiras, p = _ler_tabela(dados, 8)
        self.numeros = []
        self.nos = []
        while p < total:
            tipo, cabecalho, tamanho = struct.unpack_from("<HHI", dados, p)
            if tamanho < 8 or p + tamanho > total:
                raise ErroAxml("um pedaço do manifesto tem o tamanho errado")
            if tipo == _NUMEROS:
                if self.numeros or self.nos:
                    raise ErroAxml("a lista dos números dos atributos está fora do lugar")
                self.numeros = list(struct.unpack_from(f"<{(tamanho - 8) // 4}I", dados, p + 8))
            elif tipo in (_ABRE_NS, _FECHA_NS, _FECHA):
                linha, comentario, a, b = struct.unpack_from("<IIII", dados, p + 8)
                if cabecalho != 16 or tamanho != 24:
                    raise ErroAxml("um nó do manifesto tem o tamanho errado")
                self.nos.append(No(tipo, linha, comentario, a, b))
            elif tipo == _ABRE:
                linha, comentario, ns, nome, onde, cada, quantos, pid, pclass, pstyle = \
                    struct.unpack_from("<IIIIHHHHHH", dados, p + 8)
                if cabecalho != 16 or onde != 20 or cada != 20 or tamanho != 36 + 20 * quantos:
                    raise ErroAxml("um elemento do manifesto tem o tamanho errado")
                atributos = []
                for i in range(quantos):
                    a_ns, a_nome, bruto, tam, zero, a_tipo, dado = struct.unpack_from("<IIIHBBI", dados,
                                                                                      p + 36 + 20 * i)
                    if tam != 8 or zero != 0:
                        raise ErroAxml("um atributo do manifesto tem o valor num formato que não conheço")
                    atributos.append(Atributo(a_ns, a_nome, bruto, a_tipo, dado))
                self.nos.append(No(tipo, linha, comentario, ns, nome, atributos, (pid, pclass, pstyle)))
            elif tipo == _TEXTO:
                linha, comentario, a = struct.unpack_from("<III", dados, p + 8)
                if cabecalho != 16 or tamanho != 28:
                    raise ErroAxml("um texto do manifesto tem o tamanho errado")
                self.nos.append(No(tipo, linha, comentario, a, _SEM, valor=dados[p + 20:p + 28]))
            else:
                raise ErroAxml(f"o manifesto tem um pedaço de tipo desconhecido (0x{tipo:04x})")
            p += tamanho
        if len(self.numeros) > len(self.palavras):
            raise ErroAxml("o manifesto tem mais números de atributo do que palavras")
        for no in self.nos:
            for indice in self._palavras_do_no(no):
                if indice != _SEM and indice >= len(self.palavras):
                    raise ErroAxml("o manifesto usa uma palavra que não está na tabela")

    @staticmethod
    def _palavras_do_no(no):
        yield no.comentario
        yield no.a
        if no.tipo != _TEXTO:
            yield no.b
        for at in no.atributos:
            yield at.ns
            yield at.nome
            yield at.bruto
            if at.tipo == _T_PALAVRA:
                yield at.dado

    # --------------------------------------------------------------- gravar
    def bytes(self) -> bytes:
        partes = [_gravar_tabela(self.palavras, self._bandeiras)]
        if self.numeros:
            partes.append(struct.pack(f"<HHI{len(self.numeros)}I", _NUMEROS, 8, 8 + 4 * len(self.numeros),
                                      *self.numeros))
        for no in self.nos:
            if no.tipo in (_ABRE_NS, _FECHA_NS, _FECHA):
                partes.append(struct.pack("<HHIIIII", no.tipo, 16, 24, no.linha, no.comentario, no.a, no.b))
            elif no.tipo == _ABRE:
                partes.append(struct.pack("<HHIIIIIHHHHHH", _ABRE, 16, 36 + 20 * len(no.atributos), no.linha,
                                          no.comentario, no.a, no.b, 20, 20, len(no.atributos), *no.posicoes))
                for at in no.atributos:
                    partes.append(struct.pack("<IIIHBBI", at.ns, at.nome, at.bruto, 8, 0, at.tipo, at.dado))
            else:
                partes.append(struct.pack("<HHIIII", _TEXTO, 16, 28, no.linha, no.comentario, no.a) + no.valor)
        corpo = b"".join(partes)
        return struct.pack("<HHI", _XML, 8, 8 + len(corpo)) + corpo

    # -------------------------------------------------------------- palavras
    def _palavra(self, texto: str) -> int:
        """O número da palavra comum `texto` (entra no fim da tabela se ainda não existe)."""
        for i in range(len(self.numeros), len(self.palavras)):
            if self.palavras[i] == texto:
                return i
        self.palavras.append(texto)
        return len(self.palavras) - 1

    def _nome_de_atributo(self, nome: str) -> int:
        """O número da palavra que é o NOME do atributo android:`nome` (cria se o manifesto não tem)."""
        numero = _numero_do_atributo(nome)
        for i, n in enumerate(self.numeros):
            if n == numero:
                return i
        # novo: logo depois dos que já têm número; todo mundo dali para a frente anda uma casa
        onde = len(self.numeros)
        self.palavras.insert(onde, nome)
        self.numeros.append(numero)
        for no in self.nos:
            no.comentario = _andar(no.comentario, onde)
            no.a = _andar(no.a, onde)
            if no.tipo != _TEXTO:
                no.b = _andar(no.b, onde)
            elif no.valor and no.valor[3] == _T_PALAVRA:
                dado = _andar(struct.unpack_from("<I", no.valor, 4)[0], onde)
                no.valor = no.valor[:4] + struct.pack("<I", dado)
            for at in no.atributos:
                at.ns, at.nome, at.bruto = _andar(at.ns, onde), _andar(at.nome, onde), _andar(at.bruto, onde)
                if at.tipo == _T_PALAVRA:
                    at.dado = _andar(at.dado, onde)
        return onde

    def _texto(self, indice: int) -> str:
        return "" if indice == _SEM else self.palavras[indice]

    # ------------------------------------------------------------- consultar
    def nome(self, i: int) -> str:
        """O nome do elemento que abre na posição `i` da fila."""
        return self._texto(self.nos[i].b)

    def fim(self, i: int) -> int:
        """A posição do nó que FECHA o elemento aberto em `i`."""
        fundo = 0
        for j in range(i, len(self.nos)):
            if self.nos[j].tipo == _ABRE:
                fundo += 1
            elif self.nos[j].tipo == _FECHA:
                fundo -= 1
                if fundo == 0:
                    return j
        raise ErroAxml("o manifesto tem um elemento que não fecha")

    def raiz(self) -> int:
        for i, no in enumerate(self.nos):
            if no.tipo == _ABRE:
                return i
        raise ErroAxml("o manifesto não tem elemento nenhum")

    def filhos(self, i: int, nome: str | None = None) -> list:
        """As posições dos elementos DIRETAMENTE dentro do elemento aberto em `i` (só os `nome`, se dado)."""
        achados = []
        fundo = 0
        for j in range(i + 1, self.fim(i)):
            if self.nos[j].tipo == _ABRE:
                if fundo == 0 and (nome is None or self.nome(j) == nome):
                    achados.append(j)
                fundo += 1
            elif self.nos[j].tipo == _FECHA:
                fundo -= 1
        return achados

    def atributo(self, i: int, nome: str, android: bool = True):
        """O valor do atributo `nome` do elemento em `i`: texto, True/False, número, Referencia -- ou None."""
        for at in self.nos[i].atributos:
            if self._texto(at.nome) != nome or (self._texto(at.ns) == ANDROID) != android:
                continue
            if at.tipo == _T_PALAVRA:
                return self._texto(at.dado)
            if at.tipo == _T_LOGICO:
                return at.dado != 0
            if at.tipo == _T_REFERENCIA:
                return Referencia(at.dado)
            return at.dado
        return None

    # --------------------------------------------------------------- mudar
    def _ns_android(self) -> int:
        for no in self.nos:
            if no.tipo == _ABRE_NS and self._texto(no.b) == ANDROID:
                return no.b
        raise ErroAxml("o manifesto não declara os atributos do Android (xmlns:android)")

    def _montar_atributos(self, atributos: dict, soltos: dict | None = None) -> list:
        prontos = []
        # os nomes primeiro: criar um nome de atributo muda o número das outras palavras
        nomes = {nome: self._nome_de_atributo(nome) for nome in atributos}
        ns = self._ns_android()
        for nome, valor in atributos.items():
            if isinstance(valor, bool):
                at = Atributo(ns, nomes[nome], _SEM, _T_LOGICO, _SEM if valor else 0)
            elif isinstance(valor, Referencia):
                at = Atributo(ns, nomes[nome], _SEM, _T_REFERENCIA, int(valor))
            elif isinstance(valor, int):
                at = Atributo(ns, nomes[nome], _SEM, _T_HEXA if isinstance(valor, Hexa) else _T_INTEIRO,
                              valor & 0xFFFFFFFF)
            elif isinstance(valor, float):
                at = Atributo(ns, nomes[nome], _SEM, _T_NUMERO, struct.unpack("<I", struct.pack("<f", valor))[0])
            elif isinstance(valor, str):
                palavra = self._palavra(valor)
                at = Atributo(ns, nomes[nome], palavra, _T_PALAVRA, palavra)
            else:
                raise ErroAxml(f"não sei gravar o valor do atributo android:{nome}")
            prontos.append((_numero_do_atributo(nome), at))
        prontos = [at for _, at in sorted(prontos, key=lambda par: par[0])]  # a ordem que o Android exige
        for nome, texto in sorted((soltos or {}).items()):     # os sem "android:" vêm depois, e são só texto
            palavra = self._palavra(texto)
            prontos.append(Atributo(_SEM, self._palavra(nome), palavra, _T_PALAVRA, palavra))
        return prontos

    def por_atributo(self, i: int, nome: str, valor):
        """Põe (ou troca) o atributo android:`nome` no elemento aberto em `i`."""
        novo = self._montar_atributos({nome: valor})[0]
        no = self.nos[i]
        for k, at in enumerate(no.atributos):
            if at.ns == novo.ns and at.nome == novo.nome:
                no.atributos[k] = novo
                return
        numero = _numero_do_atributo(nome)
        onde = 0
        while onde < len(no.atributos) and no.atributos[onde].nome < len(self.numeros) \
                and self.numeros[no.atributos[onde].nome] < numero:
            onde += 1
        no.atributos.insert(onde, novo)
        no.posicoes = tuple(p + 1 if p > onde else p for p in no.posicoes)

    def por_xml(self, dentro_de, elemento: ET.Element, recurso=None) -> int:
        """Põe o `elemento` (do ElementTree), com tudo o que tem dentro, como último filho de `dentro_de`
        (None = é a raiz de um XML novo). Devolve a posição dele na fila."""
        if (elemento.text or "").strip() or any((f.tail or "").strip() for f in elemento):
            raise ErroAxml(f"não sei gravar o texto solto dentro de <{elemento.tag}>")
        feitos, soltos = atributos_do_xml(elemento, recurso)
        if dentro_de is None:
            prontos, palavra = self._montar_atributos(feitos, soltos), self._palavra(elemento.tag)
            onde = len(self.nos) - 1
            self.nos[onde:onde] = [No(_ABRE, 1, _SEM, _SEM, palavra, prontos), No(_FECHA, 1, _SEM, _SEM, palavra)]
        else:
            onde = self.por_elemento(dentro_de, elemento.tag, feitos, soltos)
        for filho in elemento:
            if isinstance(filho.tag, str):      # (comentário não tem nome)
                self.por_xml(onde, filho, recurso)
        return onde

    def por_elemento(self, dentro_de: int, nome: str, atributos: dict | None = None,
                     soltos: dict | None = None) -> int:
        """Põe o elemento `nome` como ÚLTIMO filho do elemento aberto em `dentro_de`.

        `atributos`: {nome do atributo do Android: valor} (texto, True/False, número ou Referencia).
        `soltos`: {nome: texto} dos atributos que não são do Android.
        Devolve a posição do elemento novo na fila."""
        feitos = self._montar_atributos(atributos or {}, soltos)
        palavra = self._palavra(nome)
        onde = self.fim(dentro_de)
        linha = self.nos[onde].linha
        self.nos[onde:onde] = [No(_ABRE, linha, _SEM, _SEM, palavra, feitos), No(_FECHA, linha, _SEM, _SEM, palavra)]
        return onde


def atributos_do_xml(elemento: ET.Element, recurso=None) -> tuple:
    """({atributo do Android: valor}, {outro atributo: texto}) de um elemento de XML de texto."""
    do_android, soltos = {}, {}
    for nome, texto in elemento.attrib.items():
        if nome.startswith("{" + ANDROID + "}"):
            nome = nome[len(ANDROID) + 2:]
            do_android[nome] = valor_do_texto(nome, texto, recurso)
        elif nome.startswith("{" + _FERRAMENTAS + "}"):
            if nome.endswith("}node") and texto.startswith("remove"):
                raise ErroAxml(f"não sei seguir tools:node=\"{texto}\"")
        elif nome.startswith("{"):
            raise ErroAxml(f"não sei gravar o atributo {nome}")
        else:
            soltos[nome] = texto
    return do_android, soltos


def _andar(indice: int, onde: int) -> int:
    return indice + 1 if indice != _SEM and indice >= onde else indice
