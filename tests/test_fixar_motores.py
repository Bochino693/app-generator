"""ferramentas_dev/fixar_motores.py: o que a validação real fez vira o bloco PRONTOS do programa."""
import contextlib
import hashlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from ajuda import CasoComPasta

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "ferramentas_dev"))

import fixar_motores  # noqa: E402
from lsgerador import motores  # noqa: E402


def ficha(motor="3.6", plataforma="android", conteudo=b"motor" * 300_000):
    sha = hashlib.sha256(conteudo).hexdigest()
    return {"motor": motor, "plataforma": plataforma, "arquivo": motores.nome_publicado(motor, plataforma, sha),
            "sha256": sha, "tamanho": len(conteudo)}, conteudo


class TestFixarMotores(CasoComPasta):
    def copia_do_programa(self) -> Path:
        copia = self.tmp / "motores.py"
        copia.write_text((RAIZ / "lsgerador" / "motores.py").read_text(encoding="utf-8"), encoding="utf-8")
        return copia

    def test_le_as_fichas_do_log_da_validacao(self):
        f1, _ = ficha()
        f2, _ = ficha("4.6.1", "windows", b"outro" * 300_000)
        log = (f"2026-01-01T00:00:00Z [ 31.0 min] motor pronto compilado\n"
               f"2026-01-01T00:00:01Z MOTOR PRONTO: {json.dumps(f1)}\nqualquer coisa\n"
               f"MOTOR PRONTO: {json.dumps(f2)}\nMOTOR PRONTO: {{quebrado\n")
        self.assertEqual(fixar_motores.fichas_do_texto(log), [f1, f2])

    def test_le_o_json_que_vai_no_artefato(self):
        f1, _ = ficha()
        self.assertEqual(fixar_motores.fichas_do_texto(json.dumps(f1, indent=2)), [f1])
        self.assertEqual(fixar_motores.fichas_do_texto("nada aqui"), [])

    def test_ficha_valida_exige_o_nome_com_o_sha(self):
        f1, _ = ficha()
        self.assertTrue(fixar_motores.ficha_valida(f1))
        self.assertFalse(fixar_motores.ficha_valida({**f1, "arquivo": "motor-3.6-android-000000000000.apk"}))
        self.assertFalse(fixar_motores.ficha_valida({**f1, "sha256": "xyz"}))
        self.assertFalse(fixar_motores.ficha_valida({**f1, "tamanho": 10}))
        self.assertFalse(fixar_motores.ficha_valida({**f1, "motor": "9.9"}))
        self.assertFalse(fixar_motores.ficha_valida({"motor": "3.6"}))

    def test_grava_o_bloco_e_o_programa_le_de_volta(self):
        f1, _ = ficha()
        f2, _ = ficha("3.6", "windows", b"exe" * 500_000)
        copia = self.copia_do_programa()
        prontos = {(f["motor"], f["plataforma"]): {k: f[k] for k in ("arquivo", "sha256", "tamanho")} for f in (f2, f1)}
        fixar_motores.gravar(prontos, copia)
        texto = copia.read_text(encoding="utf-8")
        escopo = {}
        exec(texto[texto.index(fixar_motores.COMECO):texto.index(fixar_motores.FIM)], escopo)
        self.assertEqual(escopo["PRONTOS"], prontos)
        self.assertLess(texto.index('("3.6", "android")'), texto.index('("3.6", "windows")'))   # ordem fixa
        # gravar de novo não acumula nem estraga o resto do arquivo
        fixar_motores.gravar(prontos, copia)
        self.assertEqual(copia.read_text(encoding="utf-8"), texto)
        self.assertIn("def trocar_chave(", texto)
        compile(texto, "motores.py", "exec")

    def test_o_programa_tem_as_marcas_do_bloco(self):
        texto = (RAIZ / "lsgerador" / "motores.py").read_text(encoding="utf-8")
        self.assertEqual(texto.count(fixar_motores.COMECO), 1)
        self.assertEqual(texto.count(fixar_motores.FIM), 1)
        escopo = {}
        exec(texto[texto.index(fixar_motores.COMECO):texto.index(fixar_motores.FIM)], escopo)
        self.assertEqual(escopo["PRONTOS"], motores.PRONTOS)
        for par, f in motores.PRONTOS.items():   # o que estiver fixado tem que ser coerente
            self.assertTrue(fixar_motores.ficha_valida({"motor": par[0], "plataforma": par[1], **f}), par)

    def conferir(self, prontos, pasta):
        saida = io.StringIO()
        with mock.patch.dict(motores.PRONTOS, prontos, clear=True), contextlib.redirect_stdout(saida):
            return fixar_motores.conferir(pasta), saida.getvalue()

    def test_conferir_so_passa_com_os_arquivos_fixados(self):
        f1, conteudo = ficha()
        prontos = {("3.6", "android"): {k: f1[k] for k in ("arquivo", "sha256", "tamanho")}}
        pasta = self.tmp / "baixados" / "motor-pronto-3.6-android"
        pasta.mkdir(parents=True)
        self.assertEqual(self.conferir(prontos, pasta.parent)[0], 1)            # o arquivo não veio
        (pasta / f1["arquivo"]).write_bytes(conteudo)
        codigo, dito = self.conferir(prontos, pasta.parent)
        self.assertEqual(codigo, 0, dito)
        self.assertIn("sha256 confere", dito)
        (pasta / f1["arquivo"]).write_bytes(conteudo[:-1] + b"!")               # mesmo tamanho, outro conteúdo
        codigo, dito = self.conferir(prontos, pasta.parent)
        self.assertEqual(codigo, 1)
        self.assertIn("NÃO confere", dito)
        self.assertEqual(self.conferir({}, pasta.parent)[0], 1)                 # nada fixado: nada a publicar


if __name__ == "__main__":
    unittest.main()
