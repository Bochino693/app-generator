"""AES-256 "de ida" (cifrar um bloco) e o modo CFB-128, em Python puro.

Para quê: o Godot 4 guarda o ÍNDICE do pacote (a lista dos arquivos do jogo)
e cada arquivo protegido em AES-256-CFB. Na conferência do arquivo pronto
(verificar.py) o Gerador abre esse índice com a chave da máquina -- que ele
tem na mão naquele instante -- para ter certeza de duas coisas: que a trava
de licença está mesmo lá dentro e que o pacote abre com ESTA chave.

São poucos KB por montagem, então não vale carregar uma biblioteca de
criptografia para dentro do programa: o CFB só usa o AES de ida, tanto para
cifrar quanto para decifrar. Conferido com os vetores oficiais (FIPS-197 e
NIST SP 800-38A) em tests/test_aes.py.

NÃO é para proteger nada: é só para LER o que o Godot escreveu.
"""
from __future__ import annotations

import struct


def _tabelas():
    # a caixa de substituição do AES (inverso no corpo GF(2^8) + transformação afim)
    caixa = [0] * 256
    p = q = 1
    while True:
        p = (p ^ (p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF      # p vezes 3
        q ^= q << 1                                                 # q dividido por 3
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        x = q
        for giro in (1, 2, 3, 4):
            x ^= ((q << giro) | (q >> (8 - giro))) & 0xFF
        caixa[p] = x ^ 0x63
        if p == 1:
            break
    caixa[0] = 0x63

    def dobro(v):
        return ((v << 1) ^ 0x1B) & 0xFF if v & 0x80 else v << 1

    t0 = []
    for s in caixa:
        s2 = dobro(s)
        t0.append((s2 << 24) | (s << 16) | (s << 8) | (s2 ^ s))
    t1 = [((t >> 8) | (t << 24)) & 0xFFFFFFFF for t in t0]
    t2 = [((t >> 16) | (t << 16)) & 0xFFFFFFFF for t in t0]
    t3 = [((t >> 24) | (t << 8)) & 0xFFFFFFFF for t in t0]
    return caixa, t0, t1, t2, t3


_CAIXA, _T0, _T1, _T2, _T3 = _tabelas()
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40)


def _sub(palavra: int) -> int:
    c = _CAIXA
    return (c[palavra >> 24] << 24) | (c[(palavra >> 16) & 255] << 16) | (c[(palavra >> 8) & 255] << 8) | c[palavra & 255]


def chaves_de_rodada(chave: bytes) -> tuple:
    """As 60 palavras da chave expandida (AES-256: 14 rodadas)."""
    if len(chave) != 32:
        raise ValueError("A chave do AES-256 tem 32 bytes.")
    w = list(struct.unpack(">8I", chave))
    for i in range(8, 60):
        t = w[i - 1]
        if i % 8 == 0:
            t = _sub(((t << 8) | (t >> 24)) & 0xFFFFFFFF) ^ (_RCON[i // 8 - 1] << 24)
        elif i % 8 == 4:
            t = _sub(t)
        w.append(w[i - 8] ^ t)
    return tuple(w)


def cifrar_bloco(rk: tuple, bloco: bytes) -> bytes:
    """Um bloco de 16 bytes cifrado com a chave expandida `rk`."""
    t0, t1, t2, t3, c = _T0, _T1, _T2, _T3, _CAIXA
    s0, s1, s2, s3 = struct.unpack(">4I", bloco)
    s0 ^= rk[0]
    s1 ^= rk[1]
    s2 ^= rk[2]
    s3 ^= rk[3]
    k = 4
    for _ in range(13):
        a0 = t0[s0 >> 24] ^ t1[(s1 >> 16) & 255] ^ t2[(s2 >> 8) & 255] ^ t3[s3 & 255] ^ rk[k]
        a1 = t0[s1 >> 24] ^ t1[(s2 >> 16) & 255] ^ t2[(s3 >> 8) & 255] ^ t3[s0 & 255] ^ rk[k + 1]
        a2 = t0[s2 >> 24] ^ t1[(s3 >> 16) & 255] ^ t2[(s0 >> 8) & 255] ^ t3[s1 & 255] ^ rk[k + 2]
        a3 = t0[s3 >> 24] ^ t1[(s0 >> 16) & 255] ^ t2[(s1 >> 8) & 255] ^ t3[s2 & 255] ^ rk[k + 3]
        s0, s1, s2, s3 = a0, a1, a2, a3
        k += 4
    o0 = ((c[s0 >> 24] << 24) | (c[(s1 >> 16) & 255] << 16) | (c[(s2 >> 8) & 255] << 8) | c[s3 & 255]) ^ rk[k]
    o1 = ((c[s1 >> 24] << 24) | (c[(s2 >> 16) & 255] << 16) | (c[(s3 >> 8) & 255] << 8) | c[s0 & 255]) ^ rk[k + 1]
    o2 = ((c[s2 >> 24] << 24) | (c[(s3 >> 16) & 255] << 16) | (c[(s0 >> 8) & 255] << 8) | c[s1 & 255]) ^ rk[k + 2]
    o3 = ((c[s3 >> 24] << 24) | (c[(s0 >> 16) & 255] << 16) | (c[(s1 >> 8) & 255] << 8) | c[s2 & 255]) ^ rk[k + 3]
    return struct.pack(">4I", o0, o1, o2, o3)


def _cfb(chave: bytes, iv: bytes, dados: bytes, decifrando: bool) -> bytes:
    if len(iv) != 16:
        raise ValueError("O vetor inicial do CFB tem 16 bytes.")
    rk = chaves_de_rodada(chave)
    saida = bytearray()
    anterior = bytes(iv)
    for i in range(0, len(dados), 16):
        pedaco = dados[i:i + 16]
        fluxo = cifrar_bloco(rk, anterior)
        n = len(pedaco)
        novo = (int.from_bytes(pedaco, "big") ^ int.from_bytes(fluxo[:n], "big")).to_bytes(n, "big")
        saida += novo
        if n < 16:
            break
        anterior = pedaco if decifrando else novo
    return bytes(saida)


def cfb_decifrar(chave: bytes, iv: bytes, dados: bytes) -> bytes:
    """AES-256-CFB128: o texto aberto (mesmo tamanho dos dados)."""
    return _cfb(chave, iv, dados, True)


def cfb_cifrar(chave: bytes, iv: bytes, dados: bytes) -> bytes:
    """AES-256-CFB128: o texto cifrado (usado pelos testes para montar um pacote como o do Godot)."""
    return _cfb(chave, iv, dados, False)
