"""Acrescenta recursos na tabela do Android (o resources.arsc que vai dentro de um APK).

Cada arquivo de res/ de um APK (um XML, uma imagem) tem um número, e é por ele
que o manifesto e o código Java o acham. A tabela resources.arsc diz que número
é de quem. Quando um complemento de jogo traz um recurso (a lista das placas de
Arduino que ele atende, por exemplo), o arquivo entra no APK e ESTE módulo põe
a linha dele na tabela -- sem o aapt2, que só sabe fazer a tabela inteira.

Só acrescenta: os números que já existiam não mudam (o código do motor os usa),
e ler e gravar sem mudar nada devolve os mesmos bytes.
"""
from __future__ import annotations

import struct

_TABELA, _PALAVRAS, _PACOTE, _TIPO, _ESPEC = 0x0002, 0x0001, 0x0200, 0x0201, 0x0202
_UTF8, _EM_ORDEM = 0x100, 0x1
_NENHUM = 0xFFFFFFFF
_T_PALAVRA = 0x03
#: O número do pacote do aplicativo (os recursos dele são 0x7fTTEEEE).
_DO_APLICATIVO = 0x7F
#: As pastas de imagem por densidade de tela -> o que vai na tabela.
DENSIDADES = {"ldpi": 120, "mdpi": 160, "tvdpi": 213, "hdpi": 240, "xhdpi": 320, "xxhdpi": 480, "xxxhdpi": 640,
              "nodpi": 0xFFFF}


class ErroArsc(Exception):
    """A tabela de recursos não está como este módulo sabe ler (a mensagem diz o quê)."""


class _Palavras:
    """Uma lista de palavras da tabela, guardada em pedaços crus: o que já existia sai igual."""

    def __init__(self, dados: bytes):
        tipo, cabecalho, tamanho, quantas, estilos, self.bandeiras, onde, onde_estilos = \
            struct.unpack_from("<HHIIIIII", dados, 0)
        if tipo != _PALAVRAS or cabecalho != 28 or tamanho != len(dados):
            raise ErroArsc("uma lista de palavras tem o tamanho errado")
        self._original = dados
        self._mudou = False
        posicoes = struct.unpack_from(f"<{quantas}I", dados, 28)
        self.cruas = [self._crua(dados, onde + p) for p in posicoes]
        self._pos_estilos = struct.unpack_from(f"<{estilos}I", dados, 28 + 4 * quantas)
        self._estilos = dados[onde_estilos:] if estilos else b""
        self.textos = [self._abrir(c) for c in self.cruas]

    def _crua(self, dados: bytes, p: int) -> bytes:
        inicio = p
        if self.bandeiras & _UTF8:
            p += 2 if dados[p] & 0x80 else 1
            n = dados[p]
            p += 1
            if n & 0x80:
                n = ((n & 0x7F) << 8) | dados[p]
                p += 1
            return dados[inicio:p + n + 1]
        n = struct.unpack_from("<H", dados, p)[0]
        p += 2
        if n & 0x8000:
            n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", dados, p)[0]
            p += 2
        return dados[inicio:p + 2 * n + 2]

    def _abrir(self, crua: bytes) -> str:
        if self.bandeiras & _UTF8:
            p = 2 if crua[0] & 0x80 else 1
            p += 2 if crua[p] & 0x80 else 1
            return crua[p:-1].decode("utf-8", errors="replace")
        p = 4 if crua[1] & 0x80 else 2
        return crua[p:-2].decode("utf-16-le", errors="replace")

    def por(self, texto: str) -> int:
        """O número da palavra (entra no fim se ainda não existe)."""
        if texto in self.textos:
            return self.textos.index(texto)
        if len(texto) > 0x7F:
            raise ErroArsc("nome de recurso grande demais")
        if self.bandeiras & _UTF8:
            bruto = texto.encode("utf-8")
            if len(bruto) > 0x7F:
                raise ErroArsc("nome de recurso grande demais")
            crua = bytes([len(texto), len(bruto)]) + bruto + b"\x00"
        else:
            crua = struct.pack("<H", len(texto)) + texto.encode("utf-16-le") + b"\x00\x00"
        self.cruas.append(crua)
        self.textos.append(texto)
        self._mudou = True
        return len(self.textos) - 1

    def bytes(self) -> bytes:
        if not self._mudou:
            return self._original
        corpo, posicoes = bytearray(), []
        for crua in self.cruas:
            posicoes.append(len(corpo))
            corpo += crua
        corpo += b"\x00" * (-len(corpo) % 4)
        inicio = 28 + 4 * len(self.cruas) + 4 * len(self._pos_estilos)
        onde_estilos = inicio + len(corpo) if self._pos_estilos else 0
        return (struct.pack("<HHIIIIII", _PALAVRAS, 28, inicio + len(corpo) + len(self._estilos), len(self.cruas),
                            len(self._pos_estilos), self.bandeiras & ~_EM_ORDEM, inicio, onde_estilos)
                + struct.pack(f"<{len(posicoes)}I", *posicoes)
                + struct.pack(f"<{len(self._pos_estilos)}I", *self._pos_estilos) + bytes(corpo) + self._estilos)


class _Tipo:
    """Um bloco "tipo + configuração" (os xml; as imagens xhdpi...): a linha de cada recurso nele."""

    def __init__(self, dados: bytes):
        self._original, self._mudou = dados, False
        _, self.cabecalho, _, self.id, self.bandeiras, _, quantas, onde = struct.unpack_from("<HHIBBHII", dados, 0)
        self.config = dados[20:self.cabecalho]
        if self.bandeiras:                  # tabelas "econômicas": só sei passar adiante
            self.posicoes, self.linhas = None, b""
            return
        self.posicoes = list(struct.unpack_from(f"<{quantas}I", dados, self.cabecalho))
        self.linhas = dados[onde:]

    @classmethod
    def novo(cls, numero: int, config: bytes, quantas: int) -> "_Tipo":
        t = cls.__new__(cls)
        t._original, t._mudou, t.cabecalho, t.id, t.bandeiras = b"", True, 20 + len(config), numero, 0
        t.config, t.posicoes, t.linhas = config, [_NENHUM] * quantas, b""
        return t

    def crescer(self, quantas: int):
        if self.posicoes is None:
            raise ErroArsc("a tabela deste tipo de recurso está num formato que não sei aumentar")
        self.posicoes += [_NENHUM] * (quantas - len(self.posicoes))
        self._mudou = True

    def por(self, indice: int, nome: int, valor: int):
        self.posicoes[indice] = len(self.linhas)
        self.linhas += struct.pack("<HHIHBBI", 8, 0, nome, 8, 0, _T_PALAVRA, valor)
        self._mudou = True

    def bytes(self) -> bytes:
        if not self._mudou:
            return self._original
        onde = self.cabecalho + 4 * len(self.posicoes)
        return (struct.pack("<HHIBBHII", _TIPO, self.cabecalho, onde + len(self.linhas), self.id, 0, 0,
                            len(self.posicoes), onde) + self.config
                + struct.pack(f"<{len(self.posicoes)}I", *self.posicoes) + self.linhas)


class _Espec:
    """As marcas de um tipo: para cada recurso, em que ele varia (idioma, densidade...)."""

    def __init__(self, dados: bytes = b"", numero: int = 0):
        if dados:
            self.cabecalho, self.id, quantas = (struct.unpack_from("<H", dados, 2)[0], dados[8],
                                                struct.unpack_from("<I", dados, 12)[0])
            self.meio = dados[8:16]
            self.marcas = list(struct.unpack_from(f"<{quantas}I", dados, self.cabecalho))
        else:
            self.cabecalho, self.id, self.meio, self.marcas = 16, numero, bytes([numero, 0, 0, 0]) + b"\x00" * 4, []

    def bytes(self) -> bytes:
        return (struct.pack("<HHI", _ESPEC, self.cabecalho, self.cabecalho + 4 * len(self.marcas)) + self.meio[:4]
                + struct.pack("<I", len(self.marcas)) + struct.pack(f"<{len(self.marcas)}I", *self.marcas))


class Tabela:
    def __init__(self, dados: bytes):
        try:
            self._ler(bytes(dados))
        except (struct.error, IndexError, ValueError) as exc:
            raise ErroArsc(f"a tabela de recursos está cortada ou não é uma tabela ({exc})") from None

    def _ler(self, dados: bytes):
        tipo, cabecalho, total, pacotes = struct.unpack_from("<HHII", dados, 0)
        if tipo != _TABELA or cabecalho != 12 or total > len(dados):
            raise ErroArsc("o arquivo não é uma tabela de recursos do Android")
        self._pacotes, self.valores, self._partes = pacotes, None, []
        self._cabeca = None
        p = 12
        while p < total:
            tipo, cabecalho, tamanho = struct.unpack_from("<HHI", dados, p)
            if tamanho < 8 or p + tamanho > total:
                raise ErroArsc("um pedaço da tabela tem o tamanho errado")
            pedaco = dados[p:p + tamanho]
            if tipo == _PALAVRAS and self.valores is None:
                self.valores = _Palavras(pedaco)
                self._partes.append(self.valores)
            elif tipo == _PACOTE and struct.unpack_from("<I", pedaco, 8)[0] == _DO_APLICATIVO and not self._cabeca:
                self._ler_pacote(pedaco, cabecalho)
                self._partes.append(None)       # o lugar do pacote do aplicativo
            else:
                self._partes.append(pedaco)
            p += tamanho
        if self.valores is None or not self._cabeca:
            raise ErroArsc("a tabela não tem os recursos do aplicativo")

    def _ler_pacote(self, dados: bytes, cabecalho: int):
        self._cabeca = dados[:cabecalho]
        tipos, _, nomes, _ = struct.unpack_from("<IIII", dados, 268)
        self.tipos = self.nomes = None
        self._blocos = []
        p = cabecalho
        while p < len(dados):
            tipo, _, tamanho = struct.unpack_from("<HHI", dados, p)
            if tamanho < 8 or p + tamanho > len(dados):
                raise ErroArsc("um pedaço do pacote tem o tamanho errado")
            pedaco = dados[p:p + tamanho]
            if tipo == _PALAVRAS and p == tipos:
                self.tipos = _Palavras(pedaco)
            elif tipo == _PALAVRAS and p == nomes:
                self.nomes = _Palavras(pedaco)
            elif tipo == _TIPO:
                self._blocos.append(_Tipo(pedaco))
            elif tipo == _ESPEC:
                self._blocos.append(_Espec(pedaco))
            else:
                self._blocos.append(pedaco)
            p += tamanho
        if self.tipos is None or self.nomes is None:
            raise ErroArsc("o pacote não tem as listas de nomes")

    # ------------------------------------------------------------- consultar
    def _numero_do_tipo(self, tipo: str) -> int:
        return self.tipos.textos.index(tipo) + 1 if tipo in self.tipos.textos else 0

    def _do_tipo(self, numero: int, classe) -> list:
        return [b for b in self._blocos if isinstance(b, classe) and b.id == numero]

    def achar(self, tipo: str, nome: str) -> int | None:
        """O número do recurso (0x7f...), ou None se a tabela não tem."""
        numero = self._numero_do_tipo(tipo)
        if not numero or nome not in self.nomes.textos:
            return None
        for bloco in self._do_tipo(numero, _Tipo):
            for i, posicao in enumerate(bloco.posicoes or ()):
                if posicao != _NENHUM and \
                        self.nomes.textos[struct.unpack_from("<I", bloco.linhas, posicao + 4)[0]] == nome:
                    return _DO_APLICATIVO << 24 | numero << 16 | i
        return None

    def todos(self) -> dict:
        """{(tipo, nome): número} de tudo o que a tabela tem."""
        achados = {}
        for bloco in self._blocos:
            if isinstance(bloco, _Tipo):
                for i, posicao in enumerate(bloco.posicoes or ()):
                    if posicao != _NENHUM:
                        nome = self.nomes.textos[struct.unpack_from("<I", bloco.linhas, posicao + 4)[0]]
                        achados[self.tipos.textos[bloco.id - 1], nome] = _DO_APLICATIVO << 24 | bloco.id << 16 | i
        return achados

    # --------------------------------------------------------------- mudar
    def por(self, tipo: str, nome: str, arquivo: str, densidade: int = 0) -> int:
        """Põe o recurso `nome`, cujo conteúdo é o `arquivo` do APK. Devolve o número dele.

        Chamar de novo com outra densidade acrescenta a mesma imagem para outra tela."""
        numero = self._numero_do_tipo(tipo)
        if not numero:
            numero = self.tipos.por(tipo) + 1
            if numero > 0xFF:
                raise ErroArsc("a tabela não tem lugar para mais um tipo de recurso")
            self._blocos.append(_Espec(numero=numero))
        especs = self._do_tipo(numero, _Espec)
        if len(especs) != 1:
            raise ErroArsc(f"a tabela não descreve o tipo “{tipo}” do jeito que conheço")
        existente = self.achar(tipo, nome)
        if existente is None:
            indice = len(especs[0].marcas)
            especs[0].marcas.append(0)
            for bloco in self._do_tipo(numero, _Tipo):   # todos com o mesmo tanto de linhas: o Android exige
                bloco.crescer(indice + 1)
        else:
            indice = existente & 0xFFFF
        if densidade:
            especs[0].marcas[indice] |= 0x0100           # "varia com a densidade da tela"
        bloco = self._bloco(numero, densidade, len(especs[0].marcas))
        bloco.por(indice, self.nomes.por(nome), self.valores.por(arquivo))
        return _DO_APLICATIVO << 24 | numero << 16 | indice

    def _bloco(self, numero: int, densidade: int, quantas: int) -> _Tipo:
        modelo = next((b for b in self._blocos if isinstance(b, _Tipo)), None)
        tamanho = len(modelo.config) if modelo else 64
        config = bytearray(struct.pack("<I", tamanho) + b"\x00" * (tamanho - 4))
        if densidade:
            struct.pack_into("<H", config, 14, densidade)
            struct.pack_into("<H", config, 24, 4)        # imagem por densidade existe desde o Android 1.6 ("v4")
        for bloco in self._do_tipo(numero, _Tipo):
            if bloco.config == bytes(config):
                return bloco
        novo = _Tipo.novo(numero, bytes(config), quantas)
        ultimo = max(i for i, b in enumerate(self._blocos) if isinstance(b, (_Tipo, _Espec)) and b.id == numero)
        self._blocos.insert(ultimo + 1, novo)
        return novo

    # --------------------------------------------------------------- gravar
    def bytes(self) -> bytes:
        tipos, nomes = self.tipos.bytes(), self.nomes.bytes()
        corpo = tipos + nomes + b"".join(b if isinstance(b, bytes) else b.bytes() for b in self._blocos)
        cabeca = bytearray(self._cabeca)
        struct.pack_into("<I", cabeca, 4, len(cabeca) + len(corpo))
        struct.pack_into("<I", cabeca, 268, len(cabeca))
        struct.pack_into("<I", cabeca, 276, len(cabeca) + len(tipos))
        partes = b"".join(bytes(cabeca) + corpo if p is None else p if isinstance(p, bytes) else p.bytes()
                          for p in self._partes)
        return struct.pack("<HHII", _TABELA, 12, 12 + len(partes), self._pacotes) + partes
