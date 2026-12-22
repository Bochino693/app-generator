"""Mexe no export_presets.cfg só durante a montagem (o original volta no fim).

O arquivo é um ConfigFile do Godot: seções [preset.N] e [preset.N.options]
com linhas chave=valor. Alguns valores são textos de VÁRIAS linhas (os
scripts de "ssh_remote_deploy" dos presets de Windows no Godot 4), então
a leitura acompanha as aspas para não confundir uma linha de dentro de um
texto com uma chave.
"""
from __future__ import annotations

import re
from pathlib import Path

from .util import ErroGerador

#: Godot 4: quais arquivos vão criptografados dentro do pacote. Scripts,
#: cenas e recursos de texto/binários e configurações. Mídia grande (vídeo,
#: música, fontes) fica de fora: o Godot 4 decifra arquivo criptografado
#: inteiro na memória, o que pesaria numa TV Box.
FILTROS_GODOT4 = "*.gd,*.gdc,*.tscn,*.scn,*.tres,*.res,*.cfg,*.json,*.txt,*.csv"

PLATAFORMA_NO_GODOT = {"android": "Android", "windows": "Windows Desktop"}

#: O nome do preset que o Gerador cria quando o jogo não traz o dele (jogo novo,
#: que chegou só com o código). O site manda a variante com "preset" vazio.
PRESET_AUTOMATICO = {"android": "Gerador - Android", "windows": "Gerador - Windows"}

_SECAO = re.compile(r"^\[(.+)\]\s*$")
_CHAVE = re.compile(r"^([A-Za-z0-9_./\-]+)\s*=")


def _fmt(valor) -> str:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, int):
        return str(valor)
    texto = str(valor).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{texto}"'


def _texto_de(valor_cru: str) -> str:
    v = valor_cru.strip()
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1]
        return re.sub(r"\\(.)", r"\1", v)
    return v


class Presets:
    def __init__(self, texto: str):
        self.nl = "\r\n" if "\r\n" in texto else "\n"
        self.final_nl = texto.endswith(("\n", "\r\n"))
        corpo = texto.replace("\r\n", "\n")
        if self.final_nl:
            corpo = corpo[:-1]
        self.linhas = corpo.split("\n")

    # ---------------------------------------------------------- leitura
    def _inicios(self):
        """Para cada linha: ela começa fora de um texto entre aspas?"""
        dentro = False
        marcas = []
        for linha in self.linhas:
            marcas.append(not dentro)
            j = 0
            while j < len(linha):
                c = linha[j]
                if dentro:
                    if c == "\\":
                        j += 2
                        continue
                    if c == '"':
                        dentro = False
                elif c == '"':
                    dentro = True
                j += 1
        return marcas

    def _entradas(self):
        """[(secao, chave|None, ini, fim)] -- fim exclusivo, cobre valores de várias linhas."""
        marcas = self._inicios()
        entradas = []
        secao = ""
        atual = None  # [secao, chave, ini, fim]
        for i, linha in enumerate(self.linhas):
            if not marcas[i]:
                # linha de dentro de um texto entre aspas: pertence à entrada anterior
                if atual is not None:
                    atual[3] = i + 1
                continue
            m_secao = _SECAO.match(linha)
            m_chave = None if m_secao else _CHAVE.match(linha)
            if not (m_secao or m_chave):
                # continuação de um valor de várias linhas sem aspas (ex.: uma
                # lista ou dicionário nas configurações do editor) faz parte da
                # entrada; linha em branco e comentário NÃO (ficam onde estão)
                limpa = linha.strip()
                if atual is not None and limpa and not limpa.startswith((";", "#")):
                    atual[3] = i + 1
                continue
            if atual is not None:
                entradas.append(tuple(atual))
                atual = None
            if m_secao:
                secao = m_secao.group(1)
                entradas.append((secao, None, i, i + 1))
                continue
            atual = [secao, m_chave.group(1), i, i + 1]
        if atual is not None:
            entradas.append(tuple(atual))
        return entradas

    def secoes(self):
        return [e[0] for e in self._entradas() if e[1] is None]

    def valor(self, secao: str, chave: str):
        for s, k, ini, fim in self._entradas():
            if s == secao and k == chave:
                bruto = "\n".join(self.linhas[ini:fim])
                return bruto.split("=", 1)[1]
        return None

    def chaves(self, secao: str) -> list:
        """Os nomes que a seção já traz, na ordem do arquivo."""
        return [k for s, k, _, _ in self._entradas() if s == secao and k is not None]

    def presets(self):
        """[(indice, nome, plataforma)] dos presets do arquivo."""
        achados = []
        for secao in self.secoes():
            m = re.fullmatch(r"preset\.(\d+)", secao)
            if m:
                nome = self.valor(secao, "name")
                plat = self.valor(secao, "platform")
                achados.append((int(m.group(1)), _texto_de(nome or ""), _texto_de(plat or "")))
        return achados

    def achar_preset(self, nome: str):
        for indice, nome_preset, plataforma in self.presets():
            if nome_preset == nome:
                return indice, plataforma
        nomes = ", ".join(f"“{n}”" for _, n, _ in self.presets()) or "nenhum"
        raise ErroGerador(f"O preset “{nome}” não existe no export_presets.cfg deste jogo (tem: {nomes}).")

    # ---------------------------------------------------------- escrita
    def _fim_da_secao(self, secao: str):
        entradas = self._entradas()
        dentro = False
        ultimo = None
        for s, k, ini, fim in entradas:
            if k is None:
                if dentro:
                    break
                dentro = s == secao
                if dentro:
                    ultimo = fim
                continue
            if dentro:
                ultimo = fim
        return ultimo

    def garantir_secao(self, secao: str, depois_de: str | None = None):
        if secao in self.secoes():
            return
        pos = self._fim_da_secao(depois_de) if depois_de else None
        novas = ["", f"[{secao}]", ""]
        if pos is None:
            self.linhas.extend(novas)
        else:
            self.linhas[pos:pos] = novas

    def definir(self, secao: str, chave: str, valor):
        """chave=valor na seção (troca a existente -- e as repetidas -- ou acrescenta)."""
        linha_nova = f"{chave}={_fmt(valor)}"
        alvos = [(ini, fim) for s, k, ini, fim in self._entradas() if s == secao and k == chave]
        if alvos:
            # remove de trás para frente para não bagunçar os índices
            for ini, fim in reversed(alvos[1:]):
                del self.linhas[ini:fim]
            ini, fim = alvos[0]
            self.linhas[ini:fim] = [linha_nova]
            return
        pos = self._fim_da_secao(secao)
        if pos is None:
            raise ErroGerador(f"Seção [{secao}] não encontrada no export_presets.cfg.")
        # acrescenta depois da última linha não vazia da seção
        while pos > 0 and self.linhas[pos - 1].strip() == "":
            pos -= 1
        self.linhas.insert(pos, linha_nova)

    def texto(self) -> str:
        corpo = self.nl.join(self.linhas)
        return corpo + (self.nl if self.final_nl else "")


def pacote_android(identificador: str) -> str:
    """O "nome de pacote" do Android para um jogo: com.lazersport.<só letras e números>.

    É ele que diz ao aparelho que dois APKs são o MESMO jogo (o novo entra por
    cima do antigo) ou jogos diferentes (ficam lado a lado). Sai do slug do jogo,
    então é sempre o mesmo para o mesmo jogo.
    """
    limpo = re.sub(r"[^a-z0-9]+", "", (identificador or "").lower())
    if not limpo:
        limpo = "jogo"
    if limpo[0].isdigit():
        limpo = "jogo" + limpo
    return "com.lazersport." + limpo[:60]


def _preset_automatico(indice: int, nome: str, motor: str, plataforma: str, pacote: str) -> list:
    """As linhas de um preset completo o bastante para o Godot montar (o resto ele preenche)."""
    godot3 = motor.startswith("3.")
    s = [f"[preset.{indice}]", "", f"name={_fmt(nome)}", f"platform={_fmt(PLATAFORMA_NO_GODOT[plataforma])}",
         "runnable=true"]
    if not godot3:
        s += ["dedicated_server=false"]
    s += ['custom_features=""', 'export_filter="all_resources"', 'include_filter=""', 'exclude_filter=""',
          'export_path=""']
    if godot3:
        s += ["script_export_mode=1", 'script_encryption_key=""']
    else:
        s += ['encryption_include_filters=""', 'encryption_exclude_filters=""', "seed=0", "encrypt_pck=false",
              "encrypt_directory=false", "script_export_mode=1"]
    o = ["", f"[preset.{indice}.options]", "", 'custom_template/debug=""', 'custom_template/release=""']
    if plataforma == "android":
        o += ["custom_build/use_custom_build=false"] if godot3 else ["gradle_build/use_gradle_build=false"]
        o += ["architectures/armeabi-v7a=true", "architectures/arm64-v8a=true", "architectures/x86=false",
              "architectures/x86_64=false", "version/code=1", 'version/name="1.0"',
              f"package/unique_name={_fmt(pacote)}", 'package/name=""', "package/signed=true"]
        o += ["package/classify_as_game=true"] if godot3 else ["package/app_category=2",
                                                               "package/show_in_android_tv=true"]
        o += ["package/retain_data_on_uninstall=false", "screen/immersive_mode=true"]
    else:
        o += ["binary_format/embed_pck=true"]
        if godot3:
            o += ["binary_format/64_bits=true", "texture_format/s3tc=true", "texture_format/etc=false",
                  "texture_format/etc2=false"]
        else:
            o += ['binary_format/architecture="x86_64"', "debug/export_console_wrapper=0",
                  "texture_format/s3tc_bptc=true", "texture_format/etc2_astc=false",
                  "application/modify_resources=false"]
        o += ["codesign/enable=false"]
    return s + o


def preset_do_jogo(texto: str | None, plataforma: str) -> str:
    """O nome do primeiro preset que o JOGO traz para esta plataforma ("" se não traz).

    Quando o catálogo não diz qual preset usar, o do próprio jogo vale mais do
    que um criado pelo Gerador: é nele que estão o ícone, o nome e o "nome de
    pacote" do Android que o jogo escolheu (e que não pode mudar de uma
    montagem para a outra, senão a TV Box trata como outro aplicativo).
    """
    if not (texto or "").strip() or plataforma not in PLATAFORMA_NO_GODOT:
        return ""
    esperado = PLATAFORMA_NO_GODOT[plataforma]
    for _, nome, plat in Presets(texto).presets():
        if plat == esperado and nome:
            return nome
    return ""


def garantir_preset(texto: str | None, *, nome: str, motor: str, plataforma: str, pacote: str = "") -> str:
    """O export_presets.cfg com o preset `nome` dentro (cria o arquivo ou acrescenta o preset).

    Jogo novo costuma chegar SEM export_presets.cfg (ele fica fora do Git) ou só
    com preset de outra plataforma. Aqui o Gerador cria o que falta, sem mexer
    nos presets que o jogo já tem.
    """
    if plataforma not in PLATAFORMA_NO_GODOT:
        raise ErroGerador(f"Plataforma desconhecida: {plataforma}.")
    if not (texto or "").strip():
        linhas = _preset_automatico(0, nome, motor, plataforma, pacote or pacote_android(nome))
        return "\n".join(linhas) + "\n"
    p = Presets(texto)
    existentes = p.presets()
    if any(n == nome for _, n, _ in existentes):
        return texto
    indice = max((i for i, _, _ in existentes), default=-1) + 1
    while p.linhas and not p.linhas[-1].strip():
        p.linhas.pop()
    p.linhas += [""] + _preset_automatico(indice, nome, motor, plataforma, pacote or pacote_android(nome))
    p.final_nl = True
    return p.texto()


#: O que o Godot só aceita preenchido quando a montagem é pelo Gradle.
_SO_COM_GRADLE = ("custom_build/min_sdk", "custom_build/target_sdk",
                  "gradle_build/min_sdk", "gradle_build/target_sdk")


def aplicar_montagem(texto: str, *, preset: str, motor: str, plataforma: str, cripto: bool,
                     chave: str = "", template: Path, template_so_arm: bool = False,
                     keystore: Path | None = None, keystore_usuario: str = "", keystore_senha: str = "") -> str:
    """O export_presets.cfg ajustado para montar UMA máquina. Devolve o texto novo."""
    p = Presets(texto)
    indice, plataforma_preset = p.achar_preset(preset)
    esperado = PLATAFORMA_NO_GODOT[plataforma]
    if plataforma_preset != esperado:
        raise ErroGerador(f"O preset “{preset}” é de “{plataforma_preset}”, não de “{esperado}”.")
    if cripto and not re.fullmatch(r"[0-9a-f]{64}", chave or ""):
        raise ErroGerador("Chave de criptografia inválida.")
    s = f"preset.{indice}"
    o = f"preset.{indice}.options"
    p.garantir_secao(o, depois_de=s)
    godot3 = motor.startswith("3.")

    # --- criptografia ---
    if godot3:
        # Godot 3: modo 2 = scripts criptografados (.gde) com a chave; modo 1 = compilados (.gdc). O preset do
        # jogo pode pedir o 2: sem chave ele sairia fechado com uma chave vazia, e o jogo não abriria.
        p.definir(s, "script_export_mode", 2 if cripto else 1)
        p.definir(s, "script_encryption_key", chave if cripto else "")
    else:
        # Godot 4: o modo do script é outra coisa (tokens); a criptografia é
        # do pacote. A CHAVE vai por variável de ambiente, nunca no arquivo.
        p.definir(s, "encrypt_pck", bool(cripto))
        p.definir(s, "encrypt_directory", bool(cripto))
        p.definir(s, "encryption_include_filters", FILTROS_GODOT4 if cripto else "")
        p.definir(s, "encryption_exclude_filters", "")

    # --- o template (o "motor" que vai dentro do APK/EXE) ---
    p.definir(o, "custom_template/debug", "")
    p.definir(o, "custom_template/release", Path(template).as_posix())

    if plataforma == "android":
        p.definir(o, "package/signed", True)
        if godot3:
            p.definir(o, "custom_build/use_custom_build", False)
            if keystore:
                p.definir(o, "keystore/release", Path(keystore).as_posix())
                p.definir(o, "keystore/release_user", keystore_usuario)
                p.definir(o, "keystore/release_password", keystore_senha)
        else:
            p.definir(o, "gradle_build/use_gradle_build", False)
        # O jogo que no PC do programador é montado com o Gradle traz a versão mínima do Android e os
        # complementos ligados. Fora do Gradle o Godot RECUSA exportar com qualquer um deles preenchido
        # ("Use Custom Build" must be enabled...): aqui os complementos entram depois (nativos.py).
        for chave_do_preset in p.chaves(o):
            if chave_do_preset.startswith("plugins/"):
                p.definir(o, chave_do_preset, False)
            elif chave_do_preset in _SO_COM_GRADLE:
                p.definir(o, chave_do_preset, "")
        if template_so_arm:
            # o template que o Gerador compila tem só ARM (é o que TV Box usa)
            p.definir(o, "architectures/armeabi-v7a", True)
            p.definir(o, "architectures/arm64-v8a", True)
            p.definir(o, "architectures/x86", False)
            p.definir(o, "architectures/x86_64", False)
    else:  # windows: um .exe só, com o jogo dentro
        p.definir(o, "binary_format/embed_pck", True)
        if godot3:
            p.definir(o, "binary_format/64_bits", True)
        else:
            p.definir(o, "binary_format/architecture", "x86_64")
        p.definir(o, "codesign/enable", False)
    return p.texto()
