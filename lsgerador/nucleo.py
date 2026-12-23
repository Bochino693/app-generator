"""O cérebro do Gerador, sem tela: conta, internet, sincronização e as tarefas.

A tela (pasta web/) só MOSTRA o que este módulo diz e pede as coisas pelo
servidor local (servidor.py). Tudo aqui roda -- e é testado -- sem janela.

Regras que valem aqui:
  * nada aparece sem login; e por enquanto só o SUPERADMINISTRADOR entra;
  * o login precisa de internet;
  * queda de internet NÃO desloga: o app abre com os dados salvos e volta
    sozinho quando a conexão volta;
  * os jogos são sincronizados em segundo plano, para nunca ficarem velhos;
  * o próprio Gerador se atualiza sozinho quando o site anuncia versão nova;
  * GERAR resolve sozinho o que faltar no PC (ferramentas e criptografia).
"""
from __future__ import annotations

import collections
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

from . import NOME, VERSAO, atualizar
from . import motores as motores_prontos
from .compilar import compilar_pool, compilar_template
from .config import SITE_PADRAO, caminho_problematico
from .capas import Capas
from .diagramas import ABRIR_FORA, IMAGENS, Diagramas
from .ferramentas import Ferramentas
from .fonte import Cedeu, FilaDoCodigo, nome_da_obra, obra_pronta, obras_do_repo, preparar_fonte
from .montar import Montador, Pedido, ler_historico
from .site import ErroSite, SemInternet, Site, versao_ok
from .util import Cancelado, ErroGerador, baixar, eh_windows, sha256_arquivo, tamanho_legivel

COMBINACOES = [("3.6", "android"), ("3.6", "windows"), ("4.6.1", "android"), ("4.6.1", "windows")]

#: De quanto em quanto tempo o app reconfere os jogos no GitHub enquanto fica aberto
#: (o GERAR sempre confere na hora; isto só adianta o download). A conferência é uma
#: pergunta só ao site e não baixa nada de quem está em dia: pode ser frequente.
INTERVALO_SYNC = 10 * 60
INTERVALO_SYNC_PENDENTE = 5 * 60    # a conferência foi interrompida (internet caiu no meio)

#: De quanto em quanto tempo, com o app aberto, ele pergunta ao site se saiu versão
#: nova do PRÓPRIO Gerador (ao entrar ele sempre pergunta). Se o download da versão
#: nova falhou, tenta de novo mais cedo.
INTERVALO_VERSAO = 30 * 60
INTERVALO_VERSAO_COM_ERRO = 5 * 60

SO_SUPER = "Por enquanto só o superadministrador pode entrar no Gerador."
LOGIN_SEM_INTERNET = "O login precisa de internet. Conecte e tente de novo."

#: Os passos do GERAR, na ordem em que a tela mostra.
PASSOS_GERAR = [
    ("pc", "Este PC"),
    ("cripto", "Criptografia"),
    ("codigo", "Código do jogo"),
    ("serial", "Serial"),
    ("montar", "Montagem"),
    ("conferir", "Conferência"),
]


def _lista(nomes) -> str:
    nomes = list(nomes)
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1] if nomes else ""


def resumo_da_conferencia(versoes: int, baixados, atualizados, erros) -> str:
    """Uma frase curta e VERDADEIRA sobre a última conferência dos jogos.

    Só fala do que aconteceu: o que baixou, o que atualizou e o que não deu
    para conferir (com o motivo). Sem isso, "em dia".
    """
    partes = []
    if baixados:
        partes.append(f"Baixei {_lista(baixados)}." if len(baixados) <= 3 else f"Baixei {len(baixados)} jogos.")
    if atualizados:
        partes.append(f"Atualizei {_lista(atualizados)}." if len(atualizados) <= 3
                      else f"Atualizei {len(atualizados)} jogos.")
    if erros:
        if len(erros) == 1:
            alvo = erros[0]["jogo"] or "os jogos"
            partes.append(f"Não consegui conferir {alvo}: {erros[0]['erro']}")
        else:
            nomes = [e["jogo"] for e in erros[:3]]
            partes.append(f"{len(erros)} jogos não puderam ser conferidos ({_lista(nomes)}"
                          f"{' e outros' if len(erros) > 3 else ''}).")
    elif not partes:
        partes.append("Todos os jogos estão em dia." if versoes else "Nenhum jogo para conferir.")
    return " ".join(partes)


def rotulo_plataforma(plataforma: str) -> str:
    return "APK" if plataforma == "android" else "EXE"


class Nucleo:
    def __init__(self, pastas, conf, fabrica_site=Site, auto_sincronizar=True, vigiar_conexao=True,
                 godot_cmd=None, compilar_fn=None, atualizado_de="", motores="auto"):
        self.pastas = pastas
        self.conf = conf
        self._fabrica_site = fabrica_site
        self.site = fabrica_site(self._base_do_site(), conf["token"])
        self.auto_sincronizar = auto_sincronizar
        self._vigiar_conexao = vigiar_conexao
        self._godot_cmd = godot_cmd        # testes: um Godot de mentira
        self._compilar_fn = compilar_fn    # testes: compilação de mentira
        # o MOTOR PRONTO (motores.py). "auto": o programa de verdade usa; com Godot ou compilação de
        # mentira (testes) fica desligado, para nenhum teste sair baixando motor.
        if motores == "auto":
            motores = motores_prontos if (godot_cmd is None and compilar_fn is None) else None
        self._motores = motores

        self.fase = "abrindo"              # abrindo | login | app
        self.eu = None
        self.jogos = []
        self.online = None                 # None (ainda não sei) | True | False
        self.modo_offline = False
        self.tarefa = None                 # o que está rodando (dict) ou None
        self.resultado = None              # o último arquivo montado (dict)
        self.ultimo_fim = None             # como acabou a última tarefa (a tela lê daqui se perdeu o aviso)
        self._fins = 0
        # a conferência dos jogos: o que está fazendo agora e o resultado da última
        self.sync = {"ativo": False, "fase": "", "jogo": "", "feitos": 0, "total": 0, "pendente": False,
                     "quando": "", "dia": "", "n": 0, "versoes": 0, "baixados": [], "atualizados": [],
                     "erros": [], "resumo": ""}
        self.dialogo_pasta = None          # a janela ensina a abrir o "escolher pasta" nativo
        # a versão do próprio Gerador: o que o site publicou e em que pé está a troca.
        # fase: "" (em dia, ou ainda não sei) | manual (saiu versão, mas este programa não se
        # troca sozinho) | baixando | pronta | aplicando | reabrindo | erro (etapa: baixar | trocar)
        self.atualizacao = {"fase": "", "versao": "", "sabe": False, "feito": 0, "total": 0, "erro": "",
                            "etapa": "", "conferido": "", "ao_entrar": False}
        self.atualizado_de = atualizado_de if atualizar.versao_valida(atualizado_de) else ""
        self.ao_reiniciar = None           # o app.py ensina a fechar a janela para a versão nova assumir

        self.cancelar = threading.Event()
        self.fila = FilaDoCodigo()         # o GERAR tem preferência sobre o download automático
        self._sync_depois = False          # o download automático deu a vez a uma tarefa: continua quando ela acabar
        self._trava = threading.RLock()
        self._cancelar_sync = threading.Event()
        self._sync_thread = None
        self._fim = threading.Event()
        self._ouvintes = set()
        self._log = collections.deque(maxlen=3000)
        self._n_tarefa = 0
        self._ultimo_prog = 0.0
        self._maquinas_cache = None
        self._ultima_sync = 0.0            # quando a última sincronização começou (relógio monotônico)
        self._diagramas = Diagramas(pastas)
        self._capas = Capas(pastas)        # a foto de cada jogo, tirada do código já baixado
        self._sem_foto_avisados = set()    # jogos de que já avisei no registro que estão sem foto
        self._erro_das_fotos = ""          # o último problema ao procurar as fotos (para não repetir o aviso)
        self._exe = atualizar.exe_atual()  # o .exe em uso (None fora do .exe do Windows: aí só avisa)
        self._trocar_e_abrir = atualizar.trocar_e_abrir
        self._baixar_app = baixar
        self._atualizacao_thread = None
        self._ultima_versao = 0.0          # quando perguntei da versão pela última vez (relógio monotônico)
        if self.atualizado_de:
            self.log(f"Gerador atualizado: da versão {self.atualizado_de} para a {VERSAO}.")

    def _base_do_site(self) -> str:
        return os.environ.get("LSGERADOR_SITE", "").strip() or self.conf["site"] or SITE_PADRAO

    # ================================================================ eventos (a tela escuta)
    def assinar(self):
        fila = queue.Queue(maxsize=5000)
        with self._trava:
            self._ouvintes.add(fila)
        return fila

    def desassinar(self, fila):
        with self._trava:
            self._ouvintes.discard(fila)

    def ouvintes(self) -> int:
        with self._trava:
            return len(self._ouvintes)

    def emitir(self, tipo, dados=None):
        with self._trava:
            filas = list(self._ouvintes)
        for fila in filas:
            try:
                fila.put_nowait((tipo, dados))
            except queue.Full:  # tela travada: descarta em vez de segurar o trabalho
                pass

    def mudou(self):
        """Algo que a tela mostra mudou: ela pede o estado de novo."""
        self.emitir("estado")

    def log(self, texto):
        texto = str(texto)
        hora = time.strftime("%H:%M:%S")
        for linha in texto.splitlines() or [""]:
            self._log.append(f"{hora}  {linha}")
            self.emitir("log", {"t": f"{hora}  {linha}"})
        try:
            self.pastas.logs.mkdir(parents=True, exist_ok=True)
            arquivo = self.pastas.logs / "gerador.log"
            if arquivo.exists() and arquivo.stat().st_size > 2_000_000:
                os.replace(arquivo, arquivo.with_suffix(".log.1"))
            with open(arquivo, "a", encoding="utf-8", errors="replace") as f:
                f.write(f"{time.strftime('%d/%m/%Y')} {hora}  {texto}\n")
        except OSError:
            pass

    def linhas_do_log(self, limite=400):
        return list(self._log)[-limite:]

    def progresso(self, etapa, feito=0, total=0):
        agora = time.monotonic()
        with self._trava:
            t = self.tarefa
            if t is None:
                return
            mudou_etapa = t["etapa"] != etapa
            t["etapa"], t["feito"], t["total"] = etapa, int(feito or 0), int(total or 0)
            if not mudou_etapa and agora - self._ultimo_prog < 0.12:
                return
            self._ultimo_prog = agora
            dados = {"etapa": etapa, "feito": t["feito"], "total": t["total"], "passo": t["passo"]}
        self.emitir("progresso", dados)

    def _passo(self, chave):
        with self._trava:
            t = self.tarefa
            if t is None or t["passo"] == chave:
                return
            t["passo"] = chave
        self.emitir("progresso", {"etapa": t["etapa"], "feito": 0, "total": 0, "passo": chave})

    # ================================================================ estado (o retrato que a tela desenha)
    def ferramentas(self, quieto=False):
        if quieto:
            return Ferramentas(self.pastas, self.conf, log=lambda _t: None)
        return Ferramentas(self.pastas, self.conf, log=self.log, progresso=self.progresso, cancelar=self.cancelar)

    def _tamanho_pool(self) -> int:
        try:
            n = int(str(self.conf["tamanho_pool"]).strip())
        except (TypeError, ValueError):
            n = 0
        return n if n > 0 else 8

    def estado(self) -> dict:
        fer = self.ferramentas(quieto=True)
        capas = self._fotos_dos_jogos()
        jogos = []
        for j in self.jogos or []:
            variantes = []
            for v in j.get("variantes", []):
                try:
                    pool = len(fer.digitais_compiladas(v["motor"], v["plataforma"]))
                    falta = fer.pronto_para_montar(v["motor"], v["plataforma"])
                except (KeyError, OSError):
                    pool, falta = 0, ["?"]
                variantes.append({
                    "id": v["id"], "nome": v.get("nome", v["id"]), "motor": v.get("motor", ""),
                    "plataforma": v.get("plataforma", ""), "aparelho": v.get("aparelho", ""),
                    "pool": pool, "pc_pronto": not falta,
                    # há motor pronto para baixar? (aí a primeira vez neste PC é um download, não 1 h)
                    "motor_pronto": self._tem_motor_pronto(v.get("motor", ""), v.get("plataforma", "")),
                })
            jogos.append({
                "slug": j.get("slug", ""), "titulo": j.get("titulo", ""), "maquina": j.get("maquina", ""),
                "cor": j.get("cor") or "#2f8bff", "variantes": variantes,
                "sem_montagem": j.get("sem_montagem", ""),
                # a foto que o jogo traz no próprio código ("" = não traz, ou o código ainda não baixou);
                # o valor muda quando a foto muda, para a tela trocar
                "capa": capas.get(j.get("slug", ""), {}).get("marca", ""),
            })
        eu = self.eu or {}
        avisos = []
        if self.fase == "app":
            if eu and not eu.get("chave_configurada", True):
                avisos.append({"tipo": "chave", "texto": "O site ainda não tem a chave da criptografia "
                                                         "configurada. Sem ela só dá para montar sem criptografia."})
        problema = caminho_problematico(self.pastas.raiz)
        if problema:
            avisos.append({"tipo": "pasta", "texto": f"A pasta do Gerador {problema}; o Godot pode se perder. "
                                                     "O ideal é C:\\LazerSport\\gerador."})
        try:
            livre = shutil.disk_usage(self.pastas.raiz).free
        except OSError:
            livre = 0
        with self._trava:
            tarefa = dict(self.tarefa) if self.tarefa else None
            sync = dict(self.sync)
            atualizacao = dict(self.atualizacao)
        # "automatica": este programa consegue se trocar sozinho; "obrigatoria": o site já não aceita esta versão
        atualizacao["automatica"] = self._exe is not None
        atualizacao["obrigatoria"] = bool(self.fase == "app" and eu
                                          and not versao_ok(eu.get("versao_minima_app", "0")))
        n_pool = self._tamanho_pool()
        return {
            "app": {"nome": NOME, "versao": VERSAO, "windows": eh_windows(), "atualizado_de": self.atualizado_de},
            "atualizacao": atualizacao,
            "fase": self.fase,
            "usuario": self.conf["usuario"] or "",
            "nome": eu.get("nome") or eu.get("usuario") or self.conf["usuario"] or "",
            "online": self.online,
            "offline": self.modo_offline,
            "jogos": jogos,
            "prefs": {
                "jogo": self.conf["ultimo_jogo"] or "",
                "variante": self.conf["ultima_variante"] or "",
                "estabelecimento": self.conf["ultimo_estabelecimento"] or "",
                "pasta_saida": str(self.conf.pasta_de_saida()),
                "modo_chave": self.conf["modo_chave"] or "pool",
            },
            "tarefa": tarefa,
            "fim": self.ultimo_fim,
            "sync": sync,
            "avisos": avisos,
            "resultado": self.resultado,
            "pc": {
                "itens": [{"nome": nome, "ok": bool(ok)} for nome, ok in fer.estado().items()],
                "pool": [{"motor": m, "plataforma": p, "compiladas": len(fer.digitais_compiladas(m, p)),
                          "tamanho": n_pool, "motor_pronto": self._tem_motor_pronto(m, p)}
                         for m, p in COMBINACOES],
                "raiz": str(self.pastas.raiz),
                "livre": tamanho_legivel(livre) if livre else "",
            },
        }

    def _tem_motor_pronto(self, motor: str, plataforma: str) -> bool:
        return bool(self._motores is not None and self._motores.publicado(motor, plataforma))

    # ================================================================ conta
    def iniciar(self):
        """Ao abrir: com login salvo, confere no site; sem login, vai para a tela de entrar."""
        if self._vigiar_conexao:
            threading.Thread(target=self._vigia, daemon=True, name="ls-vigia").start()
        if not self.conf["token"]:
            self.fase = "login"
            self.mudou()
            return
        threading.Thread(target=self._retomar, daemon=True, name="ls-retomar").start()

    def _retomar(self):
        try:
            eu, jogos = self.site.eu(), self.site.jogos()
        except SemInternet:
            self._sem_internet_ao_abrir()
        except ErroSite as exc:
            self.log(f"O site não aceitou o login salvo ({exc}).")
            self._esquecer_login()
            self.fase = "login"
        except Exception as exc:  # nunca travar na tela de abertura
            self.log(traceback.format_exc())
            self.log(f"Erro inesperado ao abrir: {exc}")
            self._esquecer_login()
            self.fase = "login"
        else:
            erro = self._sessao_ok(eu, jogos)
            if erro:
                self.log(erro)
        self.mudou()

    def _sem_internet_ao_abrir(self):
        self.online = False
        cache = dict(self.conf["cache_eu"] or {})
        if self.conf["token"] and cache.get("superusuario"):
            self.log("Sem internet: abrindo com os dados salvos.")
            self.eu = cache
            self.jogos = list(self.conf["cache_jogos"] or [])
            self.modo_offline = True
            self.fase = "app"
        else:
            self.fase = "login"

    def _sessao_ok(self, eu, jogos, ao_entrar=True) -> str:
        """Entra no app. Devolve "" se entrou, ou o motivo de não entrar.

        `ao_entrar`: a pessoa acabou de abrir o programa ou de fazer login (se
        saiu versão nova do Gerador, é a hora boa de trocar: nada está em andamento).
        """
        if not (eu or {}).get("superusuario"):  # o site também exige; aqui é a segunda tranca
            self._esquecer_login()
            self.fase = "login"
            return SO_SUPER
        self.eu, self.jogos = eu, jogos or []
        self.online = True
        self.modo_offline = False
        self.fase = "app"
        try:  # para conseguir abrir sem internet da próxima vez
            self.conf["cache_eu"] = self.eu
            self.conf["cache_jogos"] = self.jogos
            self.conf.salvar()
        except OSError:
            pass
        if not self.eu.get("github_configurado", True):
            self.log("Aviso: o site está sem o token do GitHub; só código de repositório público baixa.")
        self.sincronizar()
        self._olhar_versao(eu, ao_entrar=ao_entrar)
        return ""

    def entrar(self, usuario, senha) -> dict:
        usuario = (usuario or "").strip()
        if not usuario or not senha:
            return {"ok": False, "erro": "Digite o usuário e a senha."}
        site = self._fabrica_site(self._base_do_site())
        try:
            site.entrar(usuario, senha)
            eu, jogos = site.eu(), site.jogos()
        except SemInternet:
            self._definir_online(False)
            return {"ok": False, "offline": True, "erro": LOGIN_SEM_INTERNET}
        except ErroSite as exc:
            self._definir_online(True)
            texto = str(exc)
            if exc.status in (400, 401) and "senha" not in texto.lower():
                texto = "Usuário ou senha incorretos."
            return {"ok": False, "erro": texto}
        if not (eu or {}).get("superusuario"):
            try:
                site.sair()
            except ErroSite:
                pass
            return {"ok": False, "erro": SO_SUPER}
        self.site = site
        self.conf["usuario"] = usuario
        self.conf["token"] = site.token
        try:
            self.conf.salvar()
        except OSError:
            pass
        self._sessao_ok(eu, jogos)
        self.log(f"Entrou: {self.eu.get('nome') or usuario}.")
        self.mudou()
        return {"ok": True}

    def sair(self) -> dict:
        if self.tarefa:
            return {"ok": False, "erro": "Espere terminar o que está rodando (ou cancele) antes de sair."}
        try:
            self.site.sair()
        except ErroSite:
            pass
        self._esquecer_login()
        self.fase = "login"
        self.mudou()
        return {"ok": True}

    def _esquecer_login(self):
        self._cancelar_sync.set()
        self.site.token = ""
        self.conf["token"] = ""
        try:
            self.conf.salvar()
        except OSError:
            pass
        self.eu, self.jogos = None, []
        self.modo_offline = False
        self.resultado = None
        self._maquinas_cache = None

    # ================================================================ internet
    def _definir_online(self, ligado: bool):
        antes = self.online
        self.online = bool(ligado)
        if ligado:
            self.modo_offline = False
        if antes != self.online:
            self.mudou()

    def reconectar(self) -> dict:
        """Fala com o site de novo (o botão da faixa "sem internet" e o vigia chamam)."""
        if not self.conf["token"]:
            self.fase = "login"
            self.mudou()
            return {"ok": False, "erro": "Entre na sua conta."}
        try:
            eu, jogos = self.site.eu(), self.site.jogos()
        except SemInternet as exc:
            self._definir_online(False)
            return {"ok": False, "offline": True, "erro": str(exc)}
        except ErroSite as exc:
            if exc.status in (401, 403):
                self._esquecer_login()
                self.fase = "login"
                self.mudou()
                return {"ok": False, "erro": "Seu login venceu. Entre de novo."}
            return {"ok": False, "erro": str(exc)}
        erro = self._sessao_ok(eu, jogos, ao_entrar=False)
        self.mudou()
        return {"ok": not erro, "erro": erro}

    def _vigia(self):
        """Sem internet, tenta voltar sozinho de tempos em tempos (sem ninguém clicar)."""
        while not self._fim.wait(20):
            try:
                self._rodada_do_vigia()
            except Exception:  # o vigia nunca pode derrubar o app
                pass

    def _rodada_do_vigia(self):
        if self.fase == "app" and self.online is False and self.conf["token"] and not self.tarefa:
            if self.site.alcancavel(4):
                self.log("A internet voltou: reconectando…")
                self.reconectar()
        elif self.fase == "login" and self.online is False:
            if self.site.alcancavel(4):
                self._definir_online(True)
        elif self.fase == "app" and self.online and not self.tarefa and self.auto_sincronizar:
            # app aberto o dia todo: reconfere os jogos no GitHub de tempos em tempos
            espera = INTERVALO_SYNC_PENDENTE if self.sync.get("pendente") else INTERVALO_SYNC
            if time.monotonic() - self._ultima_sync >= espera:
                self.sincronizar(catalogo=True)
        if self.fase == "app" and self.online and not self.tarefa and self.site.token:
            # ...e pergunta se saiu versão nova do próprio Gerador
            a = self.atualizacao
            falhou = a["fase"] == "erro" and a["etapa"] == "baixar"
            if time.monotonic() - self._ultima_versao >= (INTERVALO_VERSAO_COM_ERRO if falhou else INTERVALO_VERSAO):
                self.conferir_versao()

    # ================================================================ a versão do próprio Gerador
    def _olhar_versao(self, eu, ao_entrar=False):
        """O site acabou de dizer qual versão do Gerador está publicada: é maior que a minha?

        Se é, e este programa é o .exe do Windows, baixa e confere em segundo
        plano. `ao_entrar` (acabou de abrir ou de fazer login): troca assim que
        o download terminar; senão, a tela mostra o botão e a troca fica para
        quando a pessoa clicar -- ou para a próxima vez que abrir o programa.
        """
        self._ultima_versao = time.monotonic()
        publicada = str((eu or {}).get("versao_app") or "").strip()
        sabe = atualizar.versao_valida(publicada)
        with self._trava:
            a = self.atualizacao
            a["conferido"], a["sabe"] = time.strftime("%H:%M"), sabe
            if a["fase"] in ("aplicando", "reabrindo"):
                return
            if not atualizar.eh_mais_nova(publicada):
                a.update(fase="", versao=publicada if sabe else "", erro="", etapa="", feito=0, total=0,
                         ao_entrar=False)
                return
            if a["versao"] == publicada:
                if a["fase"] == "baixando":
                    a["ao_entrar"] = a["ao_entrar"] or bool(ao_entrar)
                    return
                if a["fase"] in ("pronta", "manual"):
                    return
                if a["fase"] == "erro" and a["etapa"] == "trocar" and not ao_entrar:
                    return  # a troca não deu certo: o botão está na tela, não fica insistindo sozinho
            if self._atualizacao_thread is not None and self._atualizacao_thread.is_alive():
                return
            a.update(versao=publicada, erro="", etapa="", feito=0, total=0, ao_entrar=False)
            if self._exe is None:
                a["fase"] = "manual"
            else:
                a.update(fase="baixando", ao_entrar=bool(ao_entrar))
                self._atualizacao_thread = threading.Thread(
                    target=self._buscar_atualizacao, args=(self.site, publicada), daemon=True,
                    name="ls-atualizacao")
            tarefa = self._atualizacao_thread if self._exe is not None else None
        self.log(f"Saiu a versão {publicada} do Gerador (esta é a {VERSAO})."
                 + ("" if tarefa else " Este programa não se troca sozinho: baixe a nova."))
        if tarefa:
            tarefa.start()

    def _progresso_da_atualizacao(self, feito, total):
        with self._trava:
            a = self.atualizacao
            a["feito"] = int(feito or 0)
            a["total"] = int(total or 0) or a["total"]
            dados = {"feito": a["feito"], "total": a["total"]}
        self.emitir("atualizacao", dados)

    def _buscar_atualizacao(self, site, versao):
        """Baixa e confere o .exe da versão nova (ou aproveita o que já está baixado e conferido)."""
        a = self.atualizacao
        try:
            pendente = atualizar.ler_pendente(self.pastas)
            if not (pendente and pendente["versao"] == versao
                    and sha256_arquivo(pendente["arquivo"]) == pendente["sha256"]):
                info = site.app() or {}
                do_site = str(info.get("versao") or "").strip()
                url = str(info.get("url") or "")
                if not atualizar.eh_mais_nova(do_site) or not url.startswith("https://"):
                    raise ErroGerador("O site anunciou a versão nova, mas ainda não entregou o arquivo dela. "
                                      "Tento de novo daqui a pouco.")
                versao = do_site
                try:
                    tamanho = int(info.get("tamanho") or 0)
                except (TypeError, ValueError):
                    tamanho = 0
                if tamanho > atualizar.TAMANHO_MAXIMO:
                    raise ErroGerador("O site anunciou um arquivo grande demais para ser o Gerador.")
                destino = atualizar.pasta_de(self.pastas) / atualizar.nome_do_arquivo(versao)
                with self._trava:
                    a.update(versao=versao, feito=0, total=tamanho)
                self.mudou()
                try:
                    self._baixar_app(url, destino, progresso=self._progresso_da_atualizacao, cancelar=self._fim,
                                     limite=atualizar.TAMANHO_MAXIMO)
                except ErroGerador as exc:
                    self.log(f"Download da versão nova: {exc}")
                    raise ErroGerador("Não consegui baixar a versão nova agora (a internet oscilou ou o "
                                      "GitHub não respondeu). Tento de novo sozinho.") from exc
                try:
                    digital = atualizar.conferir(destino, versao, tamanho, info.get("sha256") or "")
                except ErroGerador:
                    destino.unlink(missing_ok=True)
                    raise
                atualizar.gravar_pendente(self.pastas, versao, digital)
                pendente = atualizar.ler_pendente(self.pastas)
                if pendente is None:
                    raise ErroGerador("Não consegui guardar a versão nova na pasta do Gerador.")
                self.log(f"Versão {versao} do Gerador baixada e conferida "
                         f"({tamanho_legivel(pendente['arquivo'].stat().st_size)}).")
        except Cancelado:
            return
        except SemInternet:
            texto = "Sem internet para baixar a versão nova. Tento de novo sozinho."
        except (ErroSite, ErroGerador) as exc:
            texto = str(exc)
        except OSError as exc:
            texto = f"Não consegui guardar a versão nova na pasta do Gerador ({exc})."
        except Exception as exc:  # nada aqui pode derrubar o app
            self.log(traceback.format_exc())
            texto = f"Erro inesperado ao baixar a versão nova: {exc}"
        else:
            esgotou = pendente["tentativas"] >= atualizar.MAX_TENTATIVAS
            with self._trava:
                automatico = bool(a["ao_entrar"]) and self.tarefa is None and not esgotou
                if automatico:
                    a.update(fase="aplicando", versao=versao, erro="", etapa="")
                elif esgotou and pendente["erro"]:
                    a.update(fase="erro", etapa="trocar", versao=versao, erro=pendente["erro"], ao_entrar=False)
                else:
                    a.update(fase="pronta", versao=versao, erro="", etapa="", ao_entrar=False)
            self.mudou()
            if automatico:
                self._aplicar(pendente)
            return
        with self._trava:
            a.update(fase="erro", etapa="baixar", erro=texto, ao_entrar=False)
        self.log("✖ " + texto)
        self.mudou()

    def _aplicar(self, pendente=None) -> bool:
        """A troca: põe a versão nova no lugar deste programa, abre e pede para esta janela fechar."""
        a = self.atualizacao
        try:
            pendente = pendente or atualizar.ler_pendente(self.pastas)
            if pendente is None or self._exe is None:
                raise ErroGerador("A versão nova não está mais na pasta do Gerador. Confira de novo.")
            atualizar.anotar_tentativa(self.pastas, pendente)
            # a conferência dos jogos para aqui (continua sozinha na versão nova)
            self._cancelar_sync.set()
            sync = self._sync_thread
            if sync is not None and sync.is_alive() and sync is not threading.current_thread():
                sync.join(timeout=6)
            self.log(f"Trocando o Gerador para a versão {pendente['versao']}…")
            self._trocar_e_abrir(self._exe, pendente["arquivo"], pendente["sha256"], sys.argv[1:])
        except (ErroGerador, OSError) as exc:
            texto = str(exc) if isinstance(exc, ErroGerador) else f"Não consegui trocar o programa ({exc})."
            if pendente:
                atualizar.anotar_tentativa(self.pastas, pendente, texto)
            with self._trava:
                a.update(fase="erro", etapa="trocar", erro=texto, ao_entrar=False)
            self.log("✖ " + texto)
            self.emitir("atualizacao", {"falhou": True, "erro": texto})
            self.mudou()
            return False
        with self._trava:
            a.update(fase="reabrindo", erro="", etapa="")
        self.log(f"A versão {pendente['versao']} está no lugar e aberta. Fechando esta.")
        self.mudou()
        if self.ao_reiniciar:
            try:
                self.ao_reiniciar()
            except Exception as exc:
                self.log(f"Não consegui fechar a janela sozinho ({exc!r}). Feche o Gerador: a versão nova já abriu.")
        return True

    def conferir_versao(self, aplicar=False, na_hora=False) -> dict:
        """Pergunta ao site qual versão do Gerador está publicada (o botão da tela e o vigia chamam).

        `na_hora` é quando a PESSOA pediu (o botão "Conferir agora", o "Tentar
        de novo"): o site não pode responder de memória -- pergunta de novo
        ao GitHub. O vigia, que confere sozinho de tempos em tempos, aceita
        o que o site lembra.
        """
        if self.fase != "app" or not self.site.token:
            return {"ok": False, "erro": "Entre na sua conta."}
        if self.modo_offline or self.online is False:
            return {"ok": False, "offline": True, "erro": "Sem internet. Para conferir a versão é preciso conexão."}
        self._ultima_versao = time.monotonic()
        try:
            eu = self.site.eu(na_hora=True) if na_hora else self.site.eu()
        except SemInternet as exc:
            self._definir_online(False)
            return {"ok": False, "offline": True, "erro": str(exc)}
        except ErroSite as exc:
            if exc.status in (401, 403):
                self._esquecer_login()
                self.fase = "login"
                self.mudou()
                return {"ok": False, "erro": "Seu login venceu. Entre de novo."}
            return {"ok": False, "erro": str(exc)}
        if self.eu is not None:
            for campo in ("versao_app", "versao_minima_app", "link_app"):
                if campo in (eu or {}):
                    self.eu[campo] = eu[campo]
        self._olhar_versao(eu, ao_entrar=aplicar)
        self.mudou()
        with self._trava:
            a = dict(self.atualizacao)
        return {"ok": True, "fase": a["fase"], "versao": a["versao"], "sabe": a["sabe"]}

    def aplicar_atualizacao(self) -> dict:
        """O botão "Reiniciar e atualizar" (e o "Tentar de novo")."""
        if self._exe is None:
            return self.baixar_versao_nova()
        with self._trava:
            a = self.atualizacao
            if a["fase"] in ("aplicando", "reabrindo"):
                return {"ok": True}
            if self.tarefa is not None:
                return {"ok": False, "erro": "Espere terminar o que está rodando (ou cancele) antes de atualizar."}
            if a["fase"] == "baixando":
                a["ao_entrar"] = True  # troca assim que o download terminar
                return {"ok": True, "baixando": True}
            pendente = atualizar.ler_pendente(self.pastas)
            if pendente is not None:
                a.update(fase="aplicando", versao=pendente["versao"], erro="", etapa="")
            elif a["fase"] in ("pronta", "erro"):
                a.update(fase="erro", etapa="baixar")  # o arquivo sumiu: baixa de novo
        if pendente is None:
            return self.conferir_versao(aplicar=True, na_hora=True)
        self.mudou()
        threading.Thread(target=self._aplicar, args=(pendente,), daemon=True, name="ls-atualizar").start()
        return {"ok": True}

    def adiar_atualizacao(self) -> dict:
        """A pessoa preferiu continuar trabalhando: o download segue, a troca fica para depois."""
        with self._trava:
            self.atualizacao["ao_entrar"] = False
        self.mudou()
        return {"ok": True}

    # ================================================================ sincronização dos jogos
    def _atualizar_catalogo(self, site) -> bool:
        """Relê no site a lista de jogos (jogo novo no GitHub aparece sem fechar o programa).

        Devolve False se não deu para falar com o site; a lista antiga continua valendo.
        """
        try:
            jogos = site.jogos()
        except SemInternet:
            raise
        except ErroSite as exc:
            self.log(f"Não consegui reler a lista de jogos no site ({exc}). Sigo com a que já tenho.")
            return False
        if site is not self.site or not isinstance(jogos, list):
            return False
        antes = {j.get("slug"): {v.get("id") for v in j.get("variantes", [])} for j in (self.jogos or [])}
        for j in jogos:
            ids = {v.get("id") for v in j.get("variantes", [])}
            if j.get("slug") not in antes:
                self.log(f"Jogo novo no Gerador: {j.get('titulo') or j.get('slug')}.")
            elif ids - antes[j.get("slug")]:
                self.log(f"Versão nova de {j.get('titulo') or j.get('slug')} no Gerador.")
        if jogos != self.jogos:
            self.jogos = jogos
            try:
                self.conf["cache_jogos"] = jogos
                self.conf.salvar()
            except OSError:
                pass
            self.mudou()
        return True

    def sincronizar(self, forcar=False, catalogo=None) -> dict:
        """Confere se saiu código novo dos jogos e baixa só o que mudou, em segundo plano.

        Roda sozinha ao entrar, a cada reconexão e de tempos em tempos. Uma
        pergunta ao site devolve o commit atual de todas as versões; o que já
        está neste PC não baixa nem pede nada. Não trava a tela e dá a vez ao
        GERAR (fonte.FilaDoCodigo): com uma tarefa rodando ela espera e continua
        sozinha quando a tarefa acaba. Com `catalogo` (o padrão quando alguém pede
        pelo botão, e na conferência periódica), antes relê a lista de jogos
        do site: é assim que jogo novo entra sem reabrir o programa.
        """
        if not (self.auto_sincronizar or forcar):
            return {"ok": False, "erro": ""}
        if self.modo_offline or self.online is False or not self.site.token:
            return {"ok": False, "offline": True, "erro": "Sem internet. A atualização dos jogos precisa de conexão."}
        if self.fila.ocupada():
            self._sync_depois = True
            return {"ok": True, "depois": True}
        anterior = self._sync_thread
        if anterior is not None and anterior.is_alive():
            if not self.sync["ativo"] and anterior is not threading.current_thread():
                anterior.join(5)       # a de antes já terminou e só escreve o registro: este pedido não se perde
            if anterior.is_alive():
                return {"ok": True, "ja_conferindo": True}
        if catalogo is None:
            catalogo = forcar
        if not catalogo and not any(j.get("variantes") for j in (self.jogos or [])):
            return {"ok": True}
        self._cancelar_sync.clear()
        self._ultima_sync = time.monotonic()
        with self._trava:
            self.sync.update(ativo=True, fase="conferindo", jogo="", feitos=0, total=0, pendente=False)
        self._sync_thread = threading.Thread(target=self._conferir_jogos, args=(self.site, bool(catalogo), bool(forcar)),
                                             daemon=True, name="ls-sync")
        self._sync_thread.start()
        self.mudou()
        return {"ok": True}

    def _commits_do_site(self, site):
        """({id: sha}, {id: motivo}) de todas as versões, ou None se o site ainda não sabe responder de uma vez."""
        if not hasattr(site, "commits"):
            return None
        try:
            r = site.commits()
        except SemInternet:
            raise
        except ErroSite as exc:
            if exc.status in (404, 405):
                return None
            raise
        if not isinstance(r, dict):
            return None
        return dict(r.get("commits") or {}), dict(r.get("erros") or {})

    def _conferir_jogos(self, site, catalogo, avisar):
        def interromper(motivo=""):
            if motivo:
                self.log(motivo)
            with self._trava:
                self.sync.update(ativo=False, fase="", jogo="", pendente=True)
            self.mudou()

        def sem_internet():
            self._definir_online(False)
            interromper("Conferência dos jogos pausada: sem internet. Continua quando a conexão voltar.")

        erros = {}          # título do jogo -> motivo (o primeiro)
        baixados, atualizados = [], []
        try:
            if catalogo:
                self._atualizar_catalogo(site)
            pares = [(j, v) for j in (self.jogos or []) for v in j.get("variantes", [])]
            commits = self._commits_do_site(site)
        except SemInternet:
            return sem_internet()
        except ErroSite as exc:
            if exc.status in (401, 403):       # o login caiu: volta para a tela de entrar
                self._esquecer_login()
                self.fase = "login"
                with self._trava:
                    self.sync.update(ativo=False, fase="", jogo="")
                self.mudou()
                return
            pares, commits = [], ({}, {})
            erros[""] = str(exc)

        def titulo_de(jogo):
            return jogo.get("titulo") or jogo.get("slug") or "?"

        a_baixar = []
        if commits is None:
            a_baixar = list(pares)             # site antigo: pergunta versão por versão
        else:
            shas, falhas = commits
            for jogo, v in pares:
                if v.get("id") in falhas:
                    erros.setdefault(titulo_de(jogo), str(falhas[v["id"]]))
                elif not shas.get(v.get("id")):
                    erros.setdefault(titulo_de(jogo), "O site não informou a versão atual deste jogo.")
                elif not obra_pronta(self.pastas, v, shas[v["id"]]):
                    a_baixar.append((jogo, v))

        with self._trava:
            self.sync.update(fase="baixando" if a_baixar and commits is not None else "conferindo",
                             feitos=0, total=len(a_baixar))
        self.mudou()

        feitos = 0
        falhas_ao_baixar = []      # (jogo, versão, motivo)
        for jogo, v in a_baixar:
            titulo = titulo_de(jogo)
            if self._cancelar_sync.is_set() or site is not self.site:
                return interromper()
            with self._trava:
                self.sync["jogo"] = titulo
            self.mudou()
            try:
                with self.fila.em_segundo_plano(v.get("repo") or "", self._cancelar_sync) as parar:
                    if parar.is_set():
                        raise Cancelado()
                    # outra versão do mesmo repositório pode ter acabado de baixar este commit
                    if commits is None or not obra_pronta(self.pastas, v, commits[0][v["id"]]):
                        antes = obras_do_repo(self.pastas, v.get("repo") or "")
                        _, sha = preparar_fonte(site, v, self.pastas, lambda _t: None,
                                                progresso=self.fila.avancou, cancelar=parar)
                        if nome_da_obra(v.get("repo") or "", sha) not in antes:
                            alvo = atualizados if antes else baixados
                            if titulo not in alvo:
                                alvo.append(titulo)
            except Cedeu:
                if not self.fila.ocupada():      # a tarefa já acabou nesse meio-tempo: segue daqui mesmo
                    a_baixar.append((jogo, v))
                    continue
                self._sync_depois = True
                return interromper("Download automático dos outros jogos pausado: a vez é da tarefa que começou. "
                                   "Continua sozinho depois.")
            except Cancelado:
                return interromper()
            except SemInternet:
                return sem_internet()
            except Exception as exc:  # um jogo com problema não pode parar os outros
                falhas_ao_baixar.append((titulo, v, str(exc)))
                self.log(f"Não consegui atualizar “{v.get('nome', v.get('id', '?'))}”: {exc}")
            feitos += 1
            with self._trava:
                self.sync["feitos"] = feitos
            self.mudou()
        for titulo, v, motivo in falhas_ao_baixar:
            # se outra versão do mesmo repositório trouxe o código, este jogo ficou em dia
            if commits is None or not obra_pronta(self.pastas, v, commits[0].get(v.get("id"), "")):
                erros.setdefault(titulo, motivo)

        lista_erros = [{"jogo": j, "erro": e} for j, e in erros.items()]
        resumo = resumo_da_conferencia(len(pares), baixados, atualizados, lista_erros)
        # olha a pasta dos jogos ANTES de dar a conferência por terminada: depois de "ativo=False" só
        # pode sobrar o que é instantâneo (quem pedir outra conferência logo em seguida tem que ser atendido)
        sem_foto = self._jogos_sem_foto()
        with self._trava:
            self.sync.update(ativo=False, fase="", jogo="", pendente=False,
                             quando=time.strftime("%H:%M"), dia=time.strftime("%d/%m"),
                             n=int(self.sync.get("n") or 0) + 1, versoes=len(pares),
                             baixados=list(baixados), atualizados=list(atualizados),
                             erros=lista_erros, resumo=resumo)
        if avisar or baixados or atualizados or lista_erros:
            self.log(f"Jogos conferidos ({len(pares)} versões). {resumo}")
        for titulo in sem_foto:
            self.log(f"“{titulo}” não traz foto para a tela do Gerador. Ponha no repositório do jogo, ao lado do "
                     "project.godot, um capa.png quadrado (ou escolha o ícone do projeto no Godot): a foto aparece "
                     "sozinha na próxima conferência.")
        self.mudou()

    # ================================================================ tarefas (uma por vez)
    def _iniciar_tarefa(self, tipo, titulo, func, passos=None, repo="") -> dict:
        with self._trava:
            if self.tarefa is not None:
                return {"ok": False, "erro": "Espere terminar o que está rodando (ou cancele)."}
            if self.atualizacao["fase"] in ("aplicando", "reabrindo"):
                return {"ok": False, "erro": "O Gerador está se atualizando. Espere ele reabrir."}
            self._n_tarefa += 1
            self.cancelar.clear()
            self.tarefa = {
                "id": self._n_tarefa, "tipo": tipo, "titulo": titulo, "etapa": titulo, "feito": 0, "total": 0,
                "inicio": time.time(), "passo": None,
                "passos": [{"chave": c, "nome": n} for c, n in (passos or [])],
            }
            self.fila.preferir(repo)   # a internet e o disco são desta tarefa: o download automático espera
        self.log(f"=== {titulo} ===")
        self.mudou()
        threading.Thread(target=self._rodar, args=(tipo, func), daemon=True, name=f"ls-{tipo}").start()
        return {"ok": True}

    def _rodar(self, tipo, func):
        fim = {"tipo": tipo, "ok": False, "erro": "", "cancelado": False, "offline": False, "expirou": False}
        try:
            fim["dados"] = func()
            fim["ok"] = True
        except Cancelado:
            fim["erro"], fim["cancelado"] = "Cancelado.", True
        except SemInternet as exc:
            fim["erro"], fim["offline"] = str(exc), True
        except ErroSite as exc:
            fim["erro"], fim["expirou"] = str(exc), exc.status == 401
        except ErroGerador as exc:
            fim["erro"] = str(exc)
        except Exception as exc:
            self.log(traceback.format_exc())
            fim["erro"] = f"Erro inesperado: {exc}"
        extra = getattr(func, "ao_falhar", None)
        if not fim["ok"] and extra:
            try:
                fim.update(extra() or {})
            except Exception:
                pass
        self.fila.liberar()
        with self._trava:
            self.tarefa = None
            self._fins += 1
            fim["n"] = self._fins
            self.ultimo_fim = fim
        if fim["ok"]:
            if tipo in ("gerar", "compilar"):  # falou com o site: a internet está boa
                self._definir_online(True)
        else:
            self.log("✖ " + fim["erro"])
            if fim["offline"]:
                self._definir_online(False)
            if fim["expirou"]:
                self._esquecer_login()
                self.fase = "login"
        self.emitir("fim", fim)
        self.mudou()
        if self._sync_depois and self.fase == "app":
            self._continuar_a_conferencia()

    def _continuar_a_conferencia(self):
        """A tarefa acabou: o download automático dos jogos continua de onde deu a vez."""
        sync = self._sync_thread
        if sync is not None and sync is not threading.current_thread():
            sync.join(timeout=5)       # ele está só terminando de sair
        self._sync_depois = False
        self.sincronizar()

    def cancelar_tarefa(self) -> dict:
        if self.tarefa:
            self.cancelar.set()
            self.log("Cancelando…")
        return {"ok": True}

    # ---------------------------------------------------------------- GERAR
    def gerar(self, d: dict) -> dict:
        if self.fase != "app" or not self.site.token:
            return {"ok": False, "erro": "Entre na sua conta."}
        if self.online is False:
            resp = self.reconectar()  # última tentativa antes de recusar
            if not resp.get("ok"):
                return {"ok": False, "offline": True,
                        "erro": "Sem internet. Para montar, preciso registrar o serial e conferir o código do "
                                "jogo no site. Conecte e tente de novo."}
        jogo = next((j for j in self.jogos if j.get("slug") == d.get("jogo")), None)
        v = next((x for x in (jogo or {}).get("variantes", []) if x.get("id") == d.get("variante")), None)
        if not jogo or not v:
            return {"ok": False, "erro": "Escolha o jogo e a versão."}
        # SEM TRAVA: só com um "sim" explícito (True) em CADA pedido -- a tela pergunta antes de mandar.
        # Não é preferência: nada disso fica guardado, e o que não disser nada sai COM a trava.
        sem_trava = d.get("sem_trava") is True
        nova = bool(d.get("nova", True)) or sem_trava
        estab = (d.get("estabelecimento") or "").strip() if nova and not sem_trava else ""
        apelido = (d.get("apelido") or "").strip() if nova and not sem_trava else ""
        busca = "" if nova else (d.get("busca") or "").strip()
        if not sem_trava:
            if nova and not estab:
                return {"ok": False, "campo": "estabelecimento", "erro": "Digite o nome do estabelecimento."}
            if not nova and not busca:
                return {"ok": False, "campo": "busca", "erro": "Digite o serial ou o Nº da máquina."}
        cripto = bool(d.get("criptografar", True))
        if sem_trava and not cripto:
            return {"ok": False, "erro": "Sem a trava do serial a criptografia é obrigatória (senão o jogo sairia "
                                         "sem proteção nenhuma). Ligue “Criptografar o jogo”."}
        modo_chave = "unica" if d.get("modo_chave") == "unica" and not sem_trava else "pool"
        pasta = (d.get("pasta_saida") or "").strip()
        if self._godot_cmd is None and not eh_windows():
            return {"ok": False, "erro": "Montar APK/EXE só funciona no Windows."}

        self.conf["ultimo_jogo"] = jogo["slug"]
        self.conf["ultima_variante"] = v["id"]
        if not sem_trava:  # o pedido sem trava não muda as preferências de quem monta
            self.conf["modo_chave"] = modo_chave
            if nova:
                self.conf["ultimo_estabelecimento"] = estab
        if pasta:
            self.conf["pasta_saida"] = pasta
        try:
            self.conf.salvar()
        except OSError:
            pass

        pedido = Pedido(variante=v, jogo=jogo["slug"], titulo=jogo.get("titulo", ""), nova=nova,
                        estabelecimento=estab, apelido=apelido,
                        busca=busca, criptografar=cripto, modo_chave=modo_chave,
                        pasta_saida=Path(pasta) if pasta else None, sem_trava=sem_trava)
        montador = Montador(self.site, self.ferramentas(), self.pastas, self.conf, log=self.log,
                            progresso=self.progresso, cancelar=self.cancelar, fila=self.fila,
                            godot_cmd=self._godot_cmd, compilar_fn=self._compilar_fn or compilar_template,
                            passo=self._passo, motores=self._motores)

        def _tarefa():
            res = montador.montar(pedido)
            for aviso in res.avisos:
                self.log("⚠ " + aviso)
            self.resultado = self._resultado_dict(res, jogo, v)
            self._maquinas_cache = None
            return self.resultado

        def _ao_falhar():
            lic = montador.ultima_licenca
            if lic and pedido.nova:  # o serial já foi criado: a tela oferece tentar de novo com ele
                return {"maquina": {"numero": lic.get("numero_maquina"), "serial": lic.get("serial", "")}}
            return {}

        _tarefa.ao_falhar = _ao_falhar
        self.resultado = None
        passos = [p for p in PASSOS_GERAR if (cripto or p[0] != "cripto") and not (sem_trava and p[0] == "serial")]
        titulo = f"Montando {v.get('nome', v['id'])}" + (" SEM a trava" if sem_trava else "")
        return self._iniciar_tarefa("gerar", titulo, _tarefa, passos, repo=v.get("repo") or "")

    @staticmethod
    def _resultado_dict(res, jogo, v) -> dict:
        try:
            tamanho = tamanho_legivel(res.arquivo.stat().st_size)
        except OSError:
            tamanho = ""
        return {
            "numero": f"{int(res.numero):04d}" if res.numero else "",
            "serial": res.serial,
            "arquivo": str(res.arquivo),
            "nome_arquivo": res.arquivo.name,
            "pasta": str(res.arquivo.parent),
            "tamanho": tamanho,
            "criptografado": bool(res.criptografado),
            "sem_trava": bool(getattr(res, "sem_trava", False)),
            "jogo": jogo.get("titulo", ""),
            "slug": jogo.get("slug", ""),
            "versao": v.get("nome", ""),
            "tipo": rotulo_plataforma(v.get("plataforma", "")),
            "avisos": list(res.avisos),
            "quando": time.strftime("%H:%M"),
        }

    # ---------------------------------------------------------------- Este PC
    def preparar(self) -> dict:
        if not eh_windows():
            return {"ok": False, "erro": "Esta parte só funciona no Windows."}

        def _tarefa():
            self.ferramentas().preparar_para_montar()

        return self._iniciar_tarefa("preparar", "Baixando as ferramentas deste PC", _tarefa)

    def compilar(self, combinacoes) -> dict:
        if not eh_windows():
            return {"ok": False, "erro": "Esta parte só funciona no Windows."}
        if not self.site.token:
            return {"ok": False, "erro": "Entre na sua conta."}
        if self.online is False:
            return {"ok": False, "offline": True, "erro": "Sem internet. Preciso do site para pegar a chave."}
        pedidas = {tuple(c) for c in (combinacoes or []) if isinstance(c, (list, tuple)) and len(c) == 2}
        validas = [c for c in COMBINACOES if c in pedidas]
        if not validas:
            return {"ok": False, "erro": "Marque pelo menos um item."}
        n_pool = self._tamanho_pool()

        def _tarefa():
            mestra = self.site.chave()["chave"]
            fer = self.ferramentas()
            for motor, plat in validas:
                self.log(f"### Chaves de criptografia: Godot {motor} — {rotulo_plataforma(plat)}")
                fer.preparar_para(motor, plat)
                # com o motor pronto cada chave é uma troca (segundos); sem ele, compila
                pronto = self._motores.garantir(fer, motor, plat, site=self.site) if self._motores else None
                instalar = None
                if pronto is not None:
                    serve = [True]

                    def instalar(chave, motor=motor, plat=plat, pronto=pronto, serve=serve):
                        if not serve[0]:
                            return False
                        try:
                            self._motores.instalar(fer, motor, plat, chave, pronto)
                            return True
                        except ErroGerador as exc:  # o motor pronto não serviu: esta e as próximas, compilando
                            self.log(f"O motor pronto não serviu ({exc}) Vou compilar neste PC.")
                            serve[0] = False
                            return False
                compilar_pool(fer, motor, plat, mestra, n_pool, instalar_fn=instalar)
            return {"feitos": [f"Godot {m} — {rotulo_plataforma(p)}" for m, p in validas]}

        return self._iniciar_tarefa("compilar", "Preparando as chaves de criptografia", _tarefa)

    # ================================================================ consultas
    def maquinas(self, q="") -> dict:
        if not self.site.token:
            return {"ok": False, "erro": "Entre na sua conta."}
        try:
            dados = self.site.listar_licencas(q=(q or "").strip())
        except SemInternet as exc:
            self._definir_online(False)
            cache = self._maquinas_cache if not q else None
            return {"ok": False, "offline": True, "erro": str(exc), "licencas": (cache or {}).get("licencas", []),
                    "total": (cache or {}).get("total", 0)}
        except ErroSite as exc:
            return {"ok": False, "erro": str(exc), "licencas": [], "total": 0}
        self._definir_online(True)
        if not q:
            self._maquinas_cache = dados
        return {"ok": True, "licencas": dados.get("licencas", []), "total": dados.get("total", 0),
                "mostrando": dados.get("mostrando", len(dados.get("licencas", [])))}

    def historico(self) -> dict:
        linhas = []
        for linha in ler_historico(self.pastas):
            arquivo = linha.get("arquivo", "")
            linhas.append({**linha, "existe": bool(arquivo) and Path(arquivo).exists()})
        return {"ok": True, "linhas": linhas}

    # ================================================================ coisas do Windows
    def escolher_pasta(self) -> dict:
        inicial = str(self.conf.pasta_de_saida())
        if self.dialogo_pasta is None:
            return {"ok": False, "erro": "Digite o caminho da pasta."}
        try:
            pasta = self.dialogo_pasta(inicial)
        except Exception as exc:
            return {"ok": False, "erro": f"Não consegui abrir a escolha de pasta: {exc}"}
        if not pasta:
            return {"ok": False, "erro": ""}
        self.conf["pasta_saida"] = str(pasta)
        try:
            self.conf.salvar()
        except OSError:
            pass
        return {"ok": True, "pasta": str(pasta)}

    def abrir_pasta(self, pasta="", selecionar="") -> dict:
        alvo = Path(pasta) if pasta else self.pastas.raiz
        if pasta == "@saida":
            alvo = self.conf.pasta_de_saida()
        elif pasta == "@logs":
            alvo = self.pastas.logs
        try:
            if selecionar and Path(selecionar).exists() and eh_windows():
                subprocess.Popen(["explorer", "/select,", str(Path(selecionar))])
                return {"ok": True}
            alvo.mkdir(parents=True, exist_ok=True)
            if eh_windows():
                os.startfile(str(alvo))  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", str(alvo)])
        except OSError as exc:
            return {"ok": False, "erro": f"Não consegui abrir a pasta: {exc}"}
        return {"ok": True}

    # ================================================================ diagramas (Arduino, ESP32, botões)
    def diagramas(self) -> dict:
        """O que cada jogo traz de eletrônica, tirado do código já baixado (funciona sem internet)."""
        if self.fase != "app":
            return {"ok": False, "erro": "Entre na sua conta.", "jogos": []}
        dados = self._diagramas.montar(self.jogos or [])
        with self._trava:
            sincronizando = bool(self.sync.get("ativo"))
        return {"ok": True, "sincronizando": sincronizando, **dados}

    def imagem_de_diagrama(self, ident):
        """(arquivo, tipo) de um desenho para a tela mostrar, ou None."""
        if self.fase != "app":
            return None
        return self._diagramas.imagem(ident)

    def _fotos_dos_jogos(self) -> dict:
        """{slug: ficha da foto}. A foto é enfeite: problema ao procurá-la nunca derruba a tela."""
        try:
            return self._capas.do_catalogo(self.jogos or [])
        except Exception as exc:
            self._foto_falhou(exc)
            return {}

    def _jogos_sem_foto(self) -> list:
        """Os jogos que ficaram sem foto na tela e de que ainda não avisei (cada um é avisado uma vez só).

        Roda dentro da conferência: problema aqui nunca pode pará-la."""
        try:
            faltam = self._capas.sem_foto(self.jogos or [])
        except Exception as exc:
            self._foto_falhou(exc)
            return []
        novos = [titulo for titulo in faltam if titulo not in self._sem_foto_avisados]
        self._sem_foto_avisados.update(novos)
        return novos

    def _foto_falhou(self, exc):
        texto = repr(exc)
        if texto != self._erro_das_fotos:       # uma vez por problema, não a cada desenho da tela
            self._erro_das_fotos = texto
            self.log(f"Não consegui procurar as fotos dos jogos (a tela mostra as iniciais): {texto}")

    def capa_do_jogo(self, slug):
        """(arquivo, tipo) da foto de um jogo, tirada do código já baixado, ou None."""
        if self.fase != "app":
            return None
        return self._capas.de(self.jogos or [], slug)

    def texto_do_diagrama(self, ident) -> dict:
        """As instruções de montagem de um jogo, para ler dentro do Gerador (sem depender do Windows)."""
        if self.fase != "app":
            return {"ok": False, "erro": "Entre na sua conta."}
        try:
            dados = self._diagramas.texto(ident)
        except Exception as exc:
            self.log(f"Não consegui ler as instruções: {exc!r}")
            dados = None
        if dados is None:
            return {"ok": False, "erro": "Não achei mais este arquivo. Atualize os jogos e tente de novo."}
        return {"ok": True, **dados}

    def codigo_do_diagrama(self, ident) -> dict:
        """O programa de uma placa (o .ino do Arduino, o code.py da Pico), para ler e copiar dentro do Gerador."""
        if self.fase != "app":
            return {"ok": False, "erro": "Entre na sua conta."}
        try:
            dados = self._diagramas.codigo(ident)
        except Exception as exc:
            self.log(f"Não consegui ler o programa da placa: {exc!r}")
            dados = None
        if dados is None:
            return {"ok": False, "erro": "Não achei mais este programa. Atualize os jogos e tente de novo."}
        return {"ok": True, **dados}

    def abrir_diagrama(self, ident, pasta=False) -> dict:
        """Abre um arquivo de diagrama no programa padrão do Windows, ou mostra onde ele está."""
        if self.fase != "app":
            return {"ok": False, "erro": "Entre na sua conta."}
        caminho = self._diagramas.caminho(ident)
        if caminho is None:
            return {"ok": False, "erro": "Não achei mais este arquivo. Atualize os jogos e tente de novo."}
        ext = caminho.suffix.lower()
        # só abre direto o que é documento; programa da placa (.ino) e o resto: mostra na pasta
        direto = not pasta and (ext in ABRIR_FORA or ext in IMAGENS)
        try:
            if eh_windows():
                if direto:
                    os.startfile(str(caminho))  # noqa: S606
                else:
                    subprocess.Popen(["explorer", "/select,", str(caminho)])
            else:
                subprocess.Popen(["xdg-open", str(caminho if direto else caminho.parent)])
        except OSError as exc:
            return {"ok": False, "erro": f"Não consegui abrir: {exc}"}
        return {"ok": True}

    def baixar_versao_nova(self) -> dict:
        """O programa que não se troca sozinho (rodando do código-fonte) abre o download no navegador.

        O .exe nunca: ele troca a si mesmo, onde está. Pelo navegador a versão nova viraria outro
        arquivo na pasta Downloads, e a pessoa continuaria abrindo o antigo."""
        if self._exe is not None:
            return self.aplicar_atualizacao()
        link = (self.eu or {}).get("link_app") or ""
        if not link.startswith("https://"):
            return {"ok": False, "erro": "O site não informou de onde baixar. Peça o instalador novo."}
        webbrowser.open(link)
        return {"ok": True}

    def encerrar(self):
        self._fim.set()
        self._cancelar_sync.set()
        self.cancelar.set()
