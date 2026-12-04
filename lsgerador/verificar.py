"""Confere o APK/EXE pronto ANTES de entregar.

O que se confere:
  * o arquivo da licença (licenca_local) está dentro do jogo;
  * o HASH e o SAL do serial não aparecem em texto aberto em lugar nenhum
    do arquivo (com criptografia ligada, isso é obrigatório);
  * com criptografia: o script da licença está mesmo criptografado
    (Godot 3: vira .gde; Godot 4: o pacote está com a criptografia ligada e
    o script não começa com o cabeçalho de script aberto "GDSC").
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

CABECALHO_SCRIPT_ABERTO = (b"GDSC", b"extends", b"\xef\xbb\xbfextends")
MARCA_CIFRADO_GODOT4 = b"GDEC"  # FileAccessEncrypted do Godot 4
_BLOCO = 1024 * 1024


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


def verificar_apk(caminho: Path, motor: str, cripto: bool, hash_hex: str, sal: str) -> Relatorio:
    rel = Relatorio()
    try:
        zf = zipfile.ZipFile(caminho)
    except zipfile.BadZipFile:
        rel.erros.append("O APK está corrompido (não é um zip válido).")
        return rel
    with zf:
        nomes = zf.namelist()
        licencas = [n for n in nomes if n.startswith("assets/") and Path(n).name.startswith("licenca_local.")]
        if not licencas:
            rel.erros.append("O arquivo da licença (licenca_local) NÃO está dentro do APK.")
        else:
            rel.ok_itens.append(f"Licença embutida: {', '.join(licencas)}")
        if not any(n.startswith("lib/") and n.endswith(".so") for n in nomes):
            rel.erros.append("O APK não tem o motor do jogo (lib/*.so).")
        if "AndroidManifest.xml" not in nomes:
            rel.erros.append("O APK não tem AndroidManifest.xml.")
        if not any(n.startswith("META-INF/") for n in nomes):
            rel.avisos.append("O APK parece não estar assinado (sem META-INF/).")

        padroes = _padroes(hash_hex, sal)
        vazou = []
        for info in zf.infolist():
            if info.is_dir():
                continue
            with zf.open(info) as f:
                if _procurar_em_fluxo(f, padroes):
                    vazou.append(info.filename)
        _avaliar_vazamento(rel, vazou, cripto)

        if cripto and licencas:
            if motor.startswith("3."):
                if "assets/licenca_local.gde" in licencas and not any(n.endswith((".gd", ".gdc")) for n in licencas):
                    rel.ok_itens.append("Script da licença criptografado (.gde).")
                else:
                    rel.erros.append("A licença NÃO saiu criptografada (esperava licenca_local.gde).")
                if not any(n.startswith("assets/") and n.endswith(".gde") for n in nomes if "licenca_local" not in n):
                    rel.avisos.append("Não achei outros scripts .gde (confira se o jogo tem scripts).")
            else:
                # Godot 4 no Android cifra arquivo por arquivo; cifrado começa com "GDEC"
                abertos, cifrados, outros = [], [], []
                for n in licencas:
                    if n.endswith((".remap", ".import", ".uid")):
                        continue  # o "apontador" do script, não o script
                    with zf.open(n) as f:
                        inicio = f.read(16)
                    if inicio.startswith(MARCA_CIFRADO_GODOT4):
                        cifrados.append(n)
                    elif inicio.startswith(CABECALHO_SCRIPT_ABERTO):
                        abertos.append(n)
                    else:
                        outros.append(n)
                if abertos:
                    rel.erros.append(f"Script da licença NÃO criptografado: {', '.join(abertos)}.")
                elif cifrados:
                    rel.ok_itens.append("Script da licença criptografado (pacote Godot 4).")
                elif outros:
                    rel.avisos.append(f"Não reconheci o formato de {', '.join(outros)} (o hash não está aberto, então ok).")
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


def _flags_pck_godot4(dados_fim: bytes, arquivo) -> int | None:
    """Lê as flags do pacote (.pck) embutido no fim do EXE do Godot 4 (None se não achar)."""
    if len(dados_fim) < 12 or dados_fim[-4:] != b"GDPC":
        return None
    tamanho = struct.unpack("<Q", dados_fim[-12:-4])[0]
    arquivo.seek(0, 2)
    fim = arquivo.tell()
    inicio = fim - 12 - tamanho
    if inicio < 0:
        return None
    arquivo.seek(inicio)
    cab = arquivo.read(24)
    if len(cab) < 24 or cab[:4] != b"GDPC":
        return None
    _magic, versao, _maj, _min, _pat, flags = struct.unpack("<4sIIIII", cab)
    if versao < 2:
        return None
    return flags


def verificar_exe(caminho: Path, motor: str, cripto: bool, hash_hex: str, sal: str) -> Relatorio:
    rel = Relatorio()
    caminho = Path(caminho)
    with open(caminho, "rb") as f:
        if f.read(2) != b"MZ":
            rel.erros.append("O EXE não é um executável do Windows válido.")
            return rel
        f.seek(0)
        padroes = _padroes(hash_hex, sal) | {b"licenca_local.gde", b"licenca_local.gdc", b"licenca_local.gd"}
        achados = _procurar_em_fluxo(f, padroes)
        f.seek(-12, 2)
        fim = f.read(12)
        flags = _flags_pck_godot4(fim, f) if not motor.startswith("3.") else None
    if fim[-4:] != b"GDPC":
        rel.avisos.append("O jogo não está embutido no EXE (procure um .pck ao lado dele).")
    else:
        rel.ok_itens.append("Jogo embutido no EXE (um arquivo só).")

    vazou = [p.decode("latin-1") for p in achados if p not in (b"licenca_local.gde", b"licenca_local.gdc", b"licenca_local.gd")]
    _avaliar_vazamento(rel, ["o EXE"] if vazou else [], cripto)

    if cripto:
        if motor.startswith("3."):
            if b"licenca_local.gde" in achados and b"licenca_local.gdc" not in achados:
                rel.ok_itens.append("Script da licença criptografado (.gde).")
            else:
                rel.erros.append("A licença NÃO saiu criptografada (esperava licenca_local.gde no pacote).")
        else:
            if flags is None:
                rel.avisos.append("Não consegui ler o cabeçalho do pacote do Godot 4 para confirmar a criptografia.")
            elif flags & 1:
                rel.ok_itens.append("Pacote do Godot 4 com o índice criptografado.")
            else:
                rel.erros.append("O pacote do Godot 4 NÃO está criptografado.")
    elif not any(p in achados for p in (b"licenca_local.gde", b"licenca_local.gdc", b"licenca_local.gd")) and motor.startswith("3."):
        rel.avisos.append("Não achei o arquivo da licença no pacote.")
    return rel


def verificar(caminho: Path, plataforma: str, motor: str, cripto: bool, hash_hex: str, sal: str) -> Relatorio:
    if plataforma == "android":
        return verificar_apk(caminho, motor, cripto, hash_hex, sal)
    return verificar_exe(caminho, motor, cripto, hash_hex, sal)
