"""O AES do Gerador (lsgerador/aes.py) contra os vetores oficiais.

Ele só existe para LER o que o Godot 4 criptografou (o índice do pacote, na
conferência do arquivo pronto). Se uma conta aqui estiver errada, a
conferência diria que o pacote "não abre com a chave" -- por isso os
vetores do FIPS-197 e do NIST SP 800-38A, que não deixam margem.
"""
import os
import unittest

from lsgerador import aes


class TestAes(unittest.TestCase):
    def test_bloco_do_fips_197(self):
        chave = bytes(range(32))
        claro = bytes.fromhex("00112233445566778899aabbccddeeff")
        self.assertEqual(aes.cifrar_bloco(aes.chaves_de_rodada(chave), claro).hex(),
                         "8ea2b7ca516745bfeafc49904b496089")

    def test_cfb128_do_nist_sp_800_38a(self):
        chave = bytes.fromhex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4")
        iv = bytes(range(16))
        claro = bytes.fromhex("6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51"
                              "30c81c46a35ce411e5fbc1191a0a52eff69f2445df4f9b17ad2b417be66c3710")
        cifrado = bytes.fromhex("dc7e84bfda79164b7ecd8486985d386039ffed143b28b1c832113c6331e5407b"
                                "df10132415e54b92a13ed0a8267ae2f975a385741ab9cef82031623d55b1e471")
        self.assertEqual(aes.cfb_cifrar(chave, iv, claro), cifrado)
        self.assertEqual(aes.cfb_decifrar(chave, iv, cifrado), claro)

    def test_tamanho_quebrado_vai_e_volta(self):
        chave, iv = os.urandom(32), os.urandom(16)
        for tamanho in (0, 1, 15, 16, 17, 31, 32, 1000, 4099):
            claro = os.urandom(tamanho)
            cifrado = aes.cfb_cifrar(chave, iv, claro)
            self.assertEqual(len(cifrado), tamanho)
            self.assertEqual(aes.cfb_decifrar(chave, iv, cifrado), claro)
            if tamanho >= 16:
                self.assertNotEqual(cifrado, claro)

    def test_chave_ou_vetor_do_tamanho_errado(self):
        with self.assertRaises(ValueError):
            aes.chaves_de_rodada(b"curta")
        with self.assertRaises(ValueError):
            aes.cfb_decifrar(bytes(32), b"curto", b"x" * 16)


if __name__ == "__main__":
    unittest.main()
