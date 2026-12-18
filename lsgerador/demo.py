"""Modo DEMONSTRAÇÃO (GeradorLazerSport --demo): a tela inteira, sem site e sem Godot.

Serve para mostrar o programa, tirar as fotos de tela e mexer no visual.
Nada aqui fala com a internet nem monta arquivo de verdade: o login aceita
qualquer coisa, os jogos são de exemplo e o GERAR só faz de conta.
"""
from __future__ import annotations

import shutil
import threading
import time

from . import VERSAO, desenho
from .diagramas import ler_sketch
from .nucleo import PASSOS_GERAR, Nucleo, resumo_da_conferencia, rotulo_plataforma
from .site import ErroSite
from .util import Cancelado, ErroGerador


def _v(ident, nome, motor, plataforma, aparelho):
    return {"id": ident, "nome": nome, "repo": "exemplo/jogo", "ref": "main", "pasta": "", "motor": motor,
            "preset": "Android", "plataforma": plataforma, "aparelho": aparelho}


JOGOS = [
    {"slug": "strike-kids", "titulo": "Strike Kids", "maquina": "Boliche infantil", "cor": "#ffb703", "variantes": [
        _v("strike-kids", "Strike Kids — TV Box", "3.6", "android", "TV Box Android (GLES2)"),
        _v("strike-kids-windows", "Strike Kids — Windows (.exe)", "3.6", "windows", "PC Windows 64 bits")]},
    {"slug": "dragon-bowling", "titulo": "Dragon Bowling", "maquina": "Boliche", "cor": "#ff6b1a", "variantes": [
        _v("dragon-bowling-tvbox", "Dragon Bowling — TV Box Android 7", "3.6", "android", "TV Box Android 7.1"),
        _v("dragon-bowling-pro-ultra", "Dragon Bowling — Pro Ultra 4K", "4.6.1", "android", "TV Box Android 10 (4K)"),
        _v("dragon-bowling-windows", "Dragon Bowling — Windows (.exe)", "4.6.1", "windows", "PC Windows 64 bits")]},
    {"slug": "lazer-shot", "titulo": "Lazer Shot", "maquina": "Tiro ao alvo", "cor": "#ff2d3d", "variantes": [
        _v("lazer-shot", "Lazer Shot — TV Box", "3.6", "android", "TV Box Android (Mali-450)")]},
    {"slug": "super-boxing", "titulo": "Super Boxing", "maquina": "Boxe", "cor": "#8a5cff", "variantes": [
        _v("super-boxing", "Super Boxing — TV Box Android 7", "3.6", "android", "TV Box Android 7")]},
    {"slug": "slam-arena", "titulo": "Slam Arena", "maquina": "Basquete", "cor": "#ff8a00", "variantes": [
        _v("slam-arena", "Slam Arena — TV Box", "3.6", "android", "TV Box Android (GLES2)"),
        _v("slam-arena-windows", "Slam Arena — Windows (.exe)", "3.6", "windows", "PC Windows 64 bits")]},
    {"slug": "swish-arena", "titulo": "Swish Arena", "maquina": "Basquete", "cor": "#ff5a1f", "variantes": [
        _v("swish-arena", "Swish Arena — TV Box", "3.6", "android", "TV Box Android (S905L)")]},
    {"slug": "gol-flash-arena", "titulo": "Gol Flash Arena", "maquina": "Futebol", "cor": "#a6e22e", "variantes": [
        _v("gol-flash-arena", "Gol Flash Arena — TV Box", "4.6.1", "android", "TV Box Android"),
        _v("gol-flash-arena-windows", "Gol Flash Arena — Windows (.exe)", "4.6.1", "windows", "PC Windows 64 bits")]},
    {"slug": "craque-de-botao", "titulo": "Craque de Botão", "maquina": "Futebol de botão", "cor": "#1fbf5b",
     "variantes": [_v("craque-de-botao", "Craque de Botão — TV Box", "3.6", "android", "TV Box Android")]},
    {"slug": "hit-music", "titulo": "Hit Music", "maquina": "Música", "cor": "#ff3df2", "variantes": [
        _v("hit-music-windows", "Hit Music — Windows (.exe)", "4.6.1", "windows", "PC Windows 64 bits (quiosque)")]},
    {"slug": "grid-blast", "titulo": "GRID BLAST", "maquina": "Jogo novo (em teste)", "cor": "#22d3ee", "variantes": [
        _v("grid-blast", "GRID BLAST — TV Box", "3.6", "android", "TV Box Android")]},
]

for _jogo in JOGOS:   # cada jogo de exemplo no "repositório" dele (é assim que os diagramas se separam)
    for _variante in _jogo["variantes"]:
        _variante["repo"] = f"exemplo/{_jogo['slug']}"

#: Eletrônica de exemplo (página Diagramas): pasta, nome do programa, (pino, valor, para que serve) e
#: se o "jogo" já traz o desenho (quando não traz, é o Gerador que desenha, como nos jogos de verdade).
_PISTA = [("SENSOR_1_PINO", "2", "sensor da pista, esquerda"), ("SENSOR_2_PINO", "3", "sensor da pista, centro"),
          ("SENSOR_3_PINO", "4", "sensor da pista, direita"), ("LED_PINO", "6", "fita de LED (DIN)")]
_PAINEL = [("START_PINO", "A1", "botão START"), ("FICHA_PINO", "A2", "moedeiro")]
_ELETRONICA = {
    "strike-kids": [
        ("arduino/1_RELE_principal", "strike_kids_rele", _PISTA + [("RELE_PINO", "8", "relé da cancela")] + _PAINEL,
         True),
        ("arduino/2_PONTE_H", "strike_kids_ponte_h",
         _PISTA + [("PONTE_IN1", "10", "ponte H, motor da cancela"), ("PONTE_IN2", "12", "ponte H, motor da cancela")]
         + _PAINEL, True)],
    "slam-arena": [("arduino", "slam_arena", [
        ("PINO_FITA_1", "2", "fita de LED da tabela"), ("PINO_FITA_2", "3", "fita de LED do aro"),
        ("PINO_SENSOR", "4", "sensor da cesta")], False)],
    "grid-blast": [("esp32", "grid_blast_mesa", [
        ("PINO_SDA", "21", "sensores de toque (I2C)"), ("PINO_SCL", "22", "sensores de toque (I2C)"),
        ("PINO_SAIDA_1", "25", "fita de LED, 1º pedaço"), ("PINO_SAIDA_2", "26", "fita de LED, 2º pedaço")], False)],
}
#: A tabela dos botões da placa Zero Delay, do jeito que os jogos declaram.
_BOTOES = {"strike-kids": [("input_start", "STR  ·  START"), ("input_z", "QUADRADO  ·  JOGADA ESQUERDA"),
                           ("input_c", "BOLINHA  ·  CENTRO"), ("input_b", "R1  ·  JOGADA DIREITA"),
                           ("input_credit", "SELECT  ·  CRÉDITO"), ("input_teste", "R2  ·  CONFIGURAÇÃO")]}


def criar_eletronica_de_exemplo(pastas):
    """Põe na pasta do demo o que a página Diagramas mostra (como se os jogos já estivessem baixados)."""
    titulos = {j["slug"]: j["titulo"] for j in JOGOS}
    for slug, programas in _ELETRONICA.items():
        obra = pastas.obras / f"exemplo-{slug}-{'0' * 12}"
        shutil.rmtree(obra, ignore_errors=True)
        try:
            for pasta, nome, pinos, com_desenho in programas:
                base = obra / pasta
                (base / nome).mkdir(parents=True, exist_ok=True)
                largura = max(len(n) for n, _, _ in pinos)
                sketch = ["// Programa de exemplo (demonstração do Gerador).", "#include <Adafruit_NeoPixel.h>", ""]
                sketch += [f"#define {n.ljust(largura)} {v}   // {s}" for n, v, s in pinos]
                sketch += ["", "void setup() {", "  Serial.begin(115200);" if "esp32" in pasta else "  Serial.begin(9600);",
                           "}", "", "void loop() {}", ""]
                texto = "\n".join(sketch)
                (base / nome / f"{nome}.ino").write_text(texto, encoding="utf-8")
                if com_desenho:
                    programa = ler_sketch(texto, f"{pasta}/{nome}/{nome}.ino")
                    programa.update(nome=nome, arquivo=f"{nome}.ino")
                    (base / f"ligacao_{nome}.svg").write_text(
                        desenho.prancha_da_placa(titulos.get(slug, slug), programa, "", f"{pasta}/{nome}/{nome}.ino"),
                        encoding="utf-8")
                    (base / "LEIA-ME.txt").write_text("Exemplo: o passo a passo desta montagem.\n", encoding="utf-8")
            if slug in _BOTOES:
                (obra / "autoload").mkdir(parents=True, exist_ok=True)
                linhas = ["## Os comandos do jogo vêm da placa Zero Delay.", "const SEQUENCIA: Array = ["]
                linhas += [f'\t["{acao}", "{rotulo}"],' for acao, rotulo in _BOTOES[slug]]
                (obra / "autoload" / "ArcadeControls.gd").write_text("\n".join(linhas + ["]", ""]), encoding="utf-8")
                (obra / "arduino").mkdir(parents=True, exist_ok=True)
                (obra / "arduino" / "LEIA-ME.txt").write_text("Exemplo: qual montagem escolher.\n", encoding="utf-8")
            (obra / ".lsgerador_extraido").write_text("0" * 40, encoding="utf-8")
        except OSError:
            pass


#: A arte que um jogo "novo" traz no próprio repositório: o GRID BLAST não tem capa dentro do programa,
#: então a foto dele na tela sai daqui, como nos jogos que entram sozinhos pelo GitHub (ver capas.py).
_CORES_DA_GRADE = ["#22d3ee", "#3b82f6", "#8b5cf6", "#3b82f6", "#ffffff", "#ec4899", "#8b5cf6", "#ec4899", "#22d3ee"]


def criar_fotos_de_exemplo(pastas):
    """Põe na pasta do demo o ícone do projeto do GRID BLAST (como se o código dele já estivesse baixado)."""
    obra = pastas.obras / f"exemplo-grid-blast-{'0' * 12}"
    quadrados = "".join(
        f'<rect x="{104 + (i % 3) * 108}" y="{104 + (i // 3) * 108}" width="88" height="88" rx="22" fill="{cor}"/>'
        for i, cor in enumerate(_CORES_DA_GRADE))
    arte = ('<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">'
            '<defs><radialGradient id="f" cx="50%" cy="50%" r="60%"><stop offset="0" stop-color="#3b1d6e"/>'
            '<stop offset="1" stop-color="#0b1020"/></radialGradient></defs>'
            f'<rect width="512" height="512" fill="url(#f)"/>{quadrados}</svg>')
    try:
        obra.mkdir(parents=True, exist_ok=True)
        (obra / "icon.svg").write_text(arte, encoding="utf-8")
        (obra / "project.godot").write_text(
            'config_version=4\n\n[application]\n\nconfig/name="GRID BLAST"\nconfig/icon="res://icon.svg"\n',
            encoding="utf-8")
        (obra / ".lsgerador_extraido").write_text("0" * 40, encoding="utf-8")
    except OSError:
        pass


_ESTABS = ["Bar do Zé", "Shopping Estação", "Parque da Criança", "Buffet Alegria", "Boliche Center", "Arena Kids",
           "Lanchonete Central", "Clube Náutico"]


class SiteDemo:
    def __init__(self, base="", token=""):
        self.base, self.token = base, token
        self._n = 41
        self._licencas = []
        for i in range(1, 42):
            jogo = JOGOS[i % len(JOGOS)]
            self._licencas.append(self._lic(i, jogo, _ESTABS[i % len(_ESTABS)], f"Pista {i % 4 + 1}" if i % 3 else ""))

    @staticmethod
    def _serial(n):
        letras = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        x, saida = n * 2654435761 + 97, ""
        for _ in range(16):
            x = (x * 6364136223846793005 + 1442695040888963407) % (1 << 64)
            saida += letras[(x >> 33) % len(letras)]
        return "-".join(saida[i:i + 4] for i in range(0, 16, 4))

    def _lic(self, n, jogo, estab, apelido=""):
        return {"id": n, "serial": self._serial(n), "numero_maquina": n, "jogo": jogo["slug"],
                "jogo_titulo": jogo["titulo"], "estabelecimento": estab, "apelido": apelido, "ativo": True,
                "criado": f"2026-{(n % 11) + 1:02d}-{(n % 27) + 1:02d}T10:00:00",
                "ultimo_apk": f"2026-{(n % 11) + 1:02d}-{(n % 27) + 1:02d}T10:30:00" if n % 5 else None,
                "ultimo_apk_criptografado": True, "ultima_variante": ""}

    def entrar(self, login, senha):
        if senha == "errada":
            raise ErroSite("Usuário ou senha incorretos.", 400)
        self.token = "demo"
        return self.token

    def sair(self):
        self.token = ""

    def alcancavel(self, timeout=5.0):
        return True

    def eu(self, na_hora=False):
        return {"usuario": "demo", "nome": "Leandro (demonstração)", "superusuario": True, "chave_configurada": True,
                "digital_chave": "", "github_configurado": True, "versao_minima_app": "1.0.0", "link_app": "",
                "versao_app": VERSAO, "motores": ["3.6", "4.6.1"]}

    def jogos(self):
        return JOGOS

    def listar_licencas(self, jogo="", q="", limite=300):
        linhas = list(reversed(self._licencas))
        if q:
            ql = q.lower()
            linhas = [l for l in linhas if ql in l["serial"].lower() or ql in l["estabelecimento"].lower()
                      or ql in (l["apelido"] or "").lower() or ql == str(l["numero_maquina"])]
        return {"licencas": linhas[:limite], "total": len(linhas), "mostrando": min(len(linhas), limite)}

    def criar_licenca(self, jogo, estabelecimento, apelido=""):
        self._n += 1
        info = next(j for j in JOGOS if j["slug"] == jogo)
        lic = self._lic(self._n, info, estabelecimento, apelido)
        self._licencas.append(lic)
        return lic

    def buscar_licenca(self, texto):
        t = texto.strip().upper()
        for lic in self._licencas:
            if t == str(lic["numero_maquina"]) or t.replace("-", "") == lic["serial"].replace("-", ""):
                return lic
        raise ErroSite("Nenhuma máquina com esse serial ou Nº.", 404)


class NucleoDemo(Nucleo):
    """O núcleo de verdade, com o site de exemplo e as tarefas de faz de conta."""

    def __init__(self, pastas, conf, rapido=False):
        super().__init__(pastas, conf, fabrica_site=SiteDemo, auto_sincronizar=False, vigiar_conexao=False)
        self._rapido = rapido
        self._pool_demo = {}
        self._conferencias_demo = 0
        versoes = sum(len(j["variantes"]) for j in JOGOS)
        self.sync.update(quando=time.strftime("%H:%M"), dia=time.strftime("%d/%m"), n=1, versoes=versoes,
                         resumo="Todos os jogos estão em dia.")
        criar_eletronica_de_exemplo(pastas)
        criar_fotos_de_exemplo(pastas)

    def _dormir(self, segundos):
        fim = time.monotonic() + (segundos * (0.12 if self._rapido else 1))
        while time.monotonic() < fim:
            if self.cancelar.is_set():
                raise Cancelado()
            time.sleep(0.04)

    def estado(self):
        e = super().estado()
        for item in e["pc"]["itens"]:
            item["ok"] = True
        for jogo in e["jogos"]:
            for v in jogo["variantes"]:
                v["pc_pronto"] = True
                v["pool"] = self._pool_demo.get((v["motor"], v["plataforma"]), 0)
        for p in e["pc"]["pool"]:
            p["compiladas"] = self._pool_demo.get((p["motor"], p["plataforma"]), 0)
        e["demo"] = True
        return e

    def sincronizar(self, forcar=False, catalogo=None):
        """A conferência de faz de conta: confere, e de vez em quando "acha" uma atualização."""
        if self._sync_thread is not None and self._sync_thread.is_alive():
            return {"ok": True, "ja_conferindo": True}

        def _trabalho():
            self._conferencias_demo += 1
            achou = self._conferencias_demo % 2 == 0      # a segunda conferência traz novidade
            jogo = JOGOS[self._conferencias_demo % len(JOGOS)]["titulo"]
            with self._trava:
                self.sync.update(ativo=True, fase="conferindo", jogo="", feitos=0, total=0, pendente=False)
            self.mudou()
            time.sleep(0.25 if self._rapido else 1.3)
            if achou:
                with self._trava:
                    self.sync.update(fase="baixando", jogo=jogo, total=1)
                self.mudou()
                time.sleep(0.25 if self._rapido else 1.6)
            atualizados = [jogo] if achou else []
            with self._trava:
                self.sync.update(ativo=False, fase="", jogo="", feitos=len(atualizados),
                                 quando=time.strftime("%H:%M"), dia=time.strftime("%d/%m"),
                                 n=self.sync["n"] + 1, baixados=[], atualizados=atualizados, erros=[],
                                 resumo=resumo_da_conferencia(self.sync["versoes"], [], atualizados, []))
            self.log(f"Jogos conferidos ({self.sync['versoes']} versões). {self.sync['resumo']}")
            self.mudou()

        self._sync_thread = threading.Thread(target=_trabalho, daemon=True, name="ls-sync-demo")
        self._sync_thread.start()
        return {"ok": True}

    def gerar(self, d):
        jogo = next((j for j in self.jogos if j["slug"] == d.get("jogo")), None)
        v = next((x for x in (jogo or {}).get("variantes", []) if x["id"] == d.get("variante")), None)
        if not jogo or not v:
            return {"ok": False, "erro": "Escolha o jogo e a versão."}
        sem_trava = d.get("sem_trava") is True
        nova = bool(d.get("nova", True))
        estab = (d.get("estabelecimento") or "").strip()
        if not sem_trava:
            if nova and not estab:
                return {"ok": False, "campo": "estabelecimento", "erro": "Digite o nome do estabelecimento."}
            if not nova and not (d.get("busca") or "").strip():
                return {"ok": False, "campo": "busca", "erro": "Digite o serial ou o Nº da máquina."}
        cripto = bool(d.get("criptografar", True))
        if sem_trava and not cripto:
            return {"ok": False, "erro": "Sem a trava do serial a criptografia é obrigatória."}
        tipo = rotulo_plataforma(v["plataforma"])
        chave_pool = (v["motor"], v["plataforma"])

        criada = {}

        def _tarefa():
            self._passo("pc")
            self.progresso("Conferindo o PC")
            self._dormir(0.7)
            if cripto:
                self._passo("cripto")
                if not self._pool_demo.get(chave_pool):
                    pronto = self._tem_motor_pronto(*chave_pool)   # como no Gerador de verdade: baixa, não compila
                    etapa = (f"Baixando o motor do Godot {v['motor']} (uma vez só)" if pronto else
                             f"Preparando a criptografia do Godot {v['motor']} (só na primeira vez neste PC)")
                    self.log("── " + etapa)
                    for i in range(0, 101, 5 if pronto else 2):
                        self.progresso(etapa, i, 100)
                        self._dormir(0.09)
                    self._pool_demo[chave_pool] = 1
                else:
                    self.progresso("Conferindo a criptografia")
                    self._dormir(0.6)
            self._passo("codigo")   # o código vem antes do serial, como no Gerador de verdade
            for i in range(0, 101, 5):
                self.progresso("Baixando o código do jogo", i, 100)
                self._dormir(0.05)
            if sem_trava:
                lic = None
                self.log("SEM A TRAVA DO SERIAL: nenhuma máquina e nenhum serial são criados no site.")
            else:
                self._passo("serial")
                self.progresso("Gerando o serial da máquina no site")
                self._dormir(0.8)
                if nova:
                    lic = self.site.criar_licenca(jogo["slug"], estab, (d.get("apelido") or "").strip())
                else:
                    try:
                        lic = self.site.buscar_licenca(d.get("busca") or "")
                    except ErroSite as exc:
                        raise ErroGerador(str(exc)) from exc
                self.log(f"Máquina Nº {lic['numero_maquina']:04d} — serial {lic['serial']}")
            self._passo("montar")
            self.progresso(f"Montando o {tipo} no Godot {v['motor']}")
            self._dormir(2.2)
            if lic and nova and "falha" in estab.lower():  # para ver a tela de erro
                criada["lic"] = lic
                raise ErroGerador("O Godot não conseguiu exportar o jogo: o preset “Android” não existe "
                                  "no export_presets.cfg deste projeto.")
            self._passo("conferir")
            self.progresso("Conferindo o arquivo pronto")
            self._dormir(0.8)
            marca = f"N{lic['numero_maquina']:04d}" if lic else "SEM-TRAVA"
            nome = f"{v['id'].upper()}-{marca}." + ("apk" if tipo == "APK" else "exe")
            pasta = str(self.conf.pasta_de_saida())
            avisos = [] if lic else [f"SEM A TRAVA DO SERIAL (como foi pedido): este {tipo} abre em QUALQUER aparelho, "
                                     "sem pedir serial, e pode ser copiado. Nenhum serial foi gravado nele."]
            self.resultado = {
                "numero": f"{lic['numero_maquina']:04d}" if lic else "", "serial": lic["serial"] if lic else "",
                "arquivo": f"{pasta}\\{nome}", "sem_trava": not lic,
                "nome_arquivo": nome, "pasta": pasta, "tamanho": "48,3 MB", "criptografado": cripto,
                "jogo": jogo["titulo"], "slug": jogo["slug"], "versao": v["nome"], "tipo": tipo, "avisos": avisos,
                "quando": time.strftime("%H:%M"),
            }
            return self.resultado

        def _ao_falhar():
            lic = criada.get("lic")
            return {"maquina": {"numero": lic["numero_maquina"], "serial": lic["serial"]}} if lic else {}

        _tarefa.ao_falhar = _ao_falhar
        self.resultado = None
        passos = [p for p in PASSOS_GERAR if (cripto or p[0] != "cripto") and not (sem_trava and p[0] == "serial")]
        return self._iniciar_tarefa("gerar", f"Montando {v['nome']}" + (" SEM a trava" if sem_trava else ""),
                                    _tarefa, passos)

    def preparar(self):
        def _tarefa():
            for nome in ("Java 17", "Android SDK", "Godot 3.6", "Godot 4.6.1"):
                for i in range(0, 101, 4):
                    self.progresso(f"Baixando {nome}", i, 100)
                    self._dormir(0.03)

        return self._iniciar_tarefa("preparar", "Baixando as ferramentas deste PC", _tarefa)

    def compilar(self, combinacoes):
        pedidas = [tuple(c) for c in (combinacoes or [])]
        if not pedidas:
            return {"ok": False, "erro": "Marque pelo menos um item."}

        def _tarefa():
            for motor, plat in pedidas:
                for n in range(self._pool_demo.get((motor, plat), 0), 8):
                    etapa = f"Godot {motor} — {rotulo_plataforma(plat)}: chave {n + 1} de 8"
                    for i in range(0, 101, 10):
                        self.progresso(etapa, i, 100)
                        self._dormir(0.05)
                    self._pool_demo[(motor, plat)] = n + 1
                    self.mudou()
            return {"feitos": [f"Godot {m} — {rotulo_plataforma(p)}" for m, p in pedidas]}

        return self._iniciar_tarefa("compilar", "Preparando as chaves de criptografia", _tarefa)

    def historico(self):
        linhas = []
        for lic in list(reversed(self.site._licencas))[:12]:
            linhas.append({"data": time.strftime("%d/%m/%Y") + " 10:30", "numero": f"{lic['numero_maquina']:04d}",
                           "serial": lic["serial"], "jogo": lic["jogo_titulo"], "plataforma": "APK",
                           "criptografado": "sim", "estabelecimento": lic["estabelecimento"],
                           "arquivo": f"C:\\Jogos\\{lic['jogo'].upper()}-N{lic['numero_maquina']:04d}.apk",
                           "existe": True})
        return {"ok": True, "linhas": linhas}

    def abrir_pasta(self, pasta="", selecionar=""):
        return {"ok": True}

    def abrir_diagrama(self, ident, pasta=False):
        return {"ok": True}

    def escolher_pasta(self):
        return {"ok": False, "erro": ""}
