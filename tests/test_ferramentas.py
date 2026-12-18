"""As ferramentas do PC: o avanço do Android SDK aparece na tela (era um trecho longo sem sinal de vida)."""
import os
import stat
import unittest
from unittest import mock

from ajuda import CasoComPasta
from lsgerador.ferramentas import Ferramentas, nome_do_pacote, porcento_do_sdkmanager
from lsgerador.util import ErroGerador

POSIX = os.name == "posix"

# o que o sdkmanager de verdade escreve (a barra é redesenhada na mesma linha, com "\r")
SDKMANAGER = r"""#!/bin/sh
case "$*" in
  *--licenses*) echo "All SDK package licenses accepted."; exit 0 ;;
esac
printf 'Warning: Observed package id ndk in inconsistent location\n'
printf '[                                       ] 3%% Fetch remote repository...        \r'
printf '[=========                              ] 25%% Downloading android-ndk.zip... \r'
printf '[=======================                ] 60%% Downloading android-ndk.zip... \r'
printf '[=======================================] 100%% Unzipping... toolchains/llvm   \r'
printf '\n'
if [ -n "$SDK_FALHA" ]; then echo "Failed to find package ndk"; exit 1; fi
for pacote in "$@"; do
  case "$pacote" in
    --*) ;;
    *) mkdir -p "$SDK_RAIZ/$(echo "$pacote" | tr ';' '/')" ;;
  esac
done
echo "done"
"""


class TestLinhasDoSdkmanager(unittest.TestCase):
    def test_a_barra_vira_porcentagem(self):
        self.assertEqual(porcento_do_sdkmanager("[=========                              ] 25% Downloading x.zip..."), 25)
        self.assertEqual(porcento_do_sdkmanager("[=======================================] 100% Unzipping... a/b"), 100)
        self.assertEqual(porcento_do_sdkmanager("[                                       ] 0% Fetch remote repository..."), 0)
        self.assertEqual(porcento_do_sdkmanager("  [===        ] 7% Computing updates..."), 7)

    def test_o_resto_nao_e_barra(self):
        for linha in ("Warning: Observed package id 'ndk' in inconsistent location", "done", "",
                      "Info: Parsing /sdk/build-tools/35.0.1/package.xml", "25% de alguma coisa", "[erro] 12% não é barra",
                      None):
            self.assertIsNone(porcento_do_sdkmanager(linha), linha)

    def test_porcentagem_absurda_fica_entre_0_e_100(self):
        self.assertEqual(porcento_do_sdkmanager("[====] 250% Downloading"), 100)

    def test_os_pacotes_ganham_nome_de_gente(self):
        self.assertEqual(nome_do_pacote("ndk;23.2.8568313"), "NDK, ~1 GB")
        self.assertEqual(nome_do_pacote("build-tools;35.0.1"), "ferramentas de montagem")
        self.assertEqual(nome_do_pacote("platforms;android-34"), "plataforma")
        self.assertEqual(nome_do_pacote("platform-tools"), "ferramentas da plataforma")
        self.assertEqual(nome_do_pacote("cmake;3.22.1"), "cmake")


@unittest.skipUnless(POSIX, "usa um script de shell no lugar do sdkmanager")
class TestGarantirSdk(CasoComPasta):
    def setUp(self):
        super().setUp()
        self.avancos = []
        self.fer = Ferramentas(self.pastas, self.conf, log=self.log,
                               progresso=lambda etapa, feito, total: self.avancos.append((etapa, feito, total)))
        gerente = self.fer.sdkmanager()
        gerente.parent.mkdir(parents=True)
        gerente.write_text(SDKMANAGER, encoding="utf-8")
        gerente.chmod(gerente.stat().st_mode | stat.S_IEXEC)
        ambiente = mock.patch.dict(os.environ, {"SDK_RAIZ": str(self.fer.sdk)})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        java = mock.patch.object(Ferramentas, "garantir_jdk")
        java.start()
        self.addCleanup(java.stop)

    def test_o_avanco_vai_para_a_barra_da_tela_e_nao_para_o_registro(self):
        self.fer.garantir_sdk(["platform-tools", "ndk;23.2.8568313"])
        etapa = "Instalando o Android SDK (ferramentas da plataforma, NDK, ~1 GB)"
        self.assertEqual(self.avancos, [(etapa, 0, 0), (etapa, 3, 100), (etapa, 25, 100), (etapa, 60, 100),
                                        (etapa, 100, 100)])
        self.assertTrue((self.fer.sdk / "ndk" / "23.2.8568313").is_dir())
        self.assertFalse(any("Downloading" in linha or "[===" in linha for linha in self.logs))
        self.assertTrue(any(linha.startswith("Warning: Observed package") for linha in self.logs))   # o resto fica
        self.assertIn("done", self.logs)

    def test_o_que_ja_esta_instalado_nao_chama_o_sdkmanager(self):
        self.fer.garantir_sdk(["platform-tools"])
        self.avancos.clear()
        self.logs.clear()
        self.fer.garantir_sdk(["platform-tools"])
        self.assertEqual((self.avancos, self.logs), ([], []))

    def test_so_o_que_falta_entra_no_nome_da_etapa(self):
        self.fer.garantir_sdk(["platform-tools"])
        self.avancos.clear()
        self.fer.garantir_sdk(["platform-tools", "build-tools;35.0.1"])
        self.assertEqual(self.avancos[0], ("Instalando o Android SDK (ferramentas de montagem)", 0, 0))

    def test_falha_do_sdkmanager_vira_erro(self):
        with mock.patch.dict(os.environ, {"SDK_FALHA": "1"}):
            with self.assertRaisesRegex(ErroGerador, "sdkmanager falhou"):
                self.fer.garantir_sdk(["ndk;23.2.8568313"])
        self.assertIn("Failed to find package ndk", self.logs)


if __name__ == "__main__":
    unittest.main()
