"""Monta o jogo de UMA máquina: serial do site -> código do GitHub -> APK/EXE pronto.

A ordem:
  1. confere se o PC tem o Godot certo (e Java/SDK para Android);
  2. criptografia: pega a chave no site e confere que o template deste PC
     foi compilado com ela (a digital tem que bater) -- senão, para;
  3. baixa o código do jogo (commit atual) pelo link do site e confere o que
     dá para saber só de olhar o código: trava do jogo pela metade; no Godot 3
     com criptografia, script embutido em cena ou com extensão fora do padrão
     (esse código sairia legível). Se algo impede a montagem, para AQUI --
     antes do serial, para não ficar uma máquina criada à toa no site;
  4. gera o serial da máquina nova no site (ou acha a que já existe);
  5. coloca a TRAVA DE LICENÇA PADRÃO do Gerador (trava.py) -- sempre, mesmo que
     o jogo traga uma: a trava que vai para a máquina é a daqui, igual em todos
     os jogos, e nenhum atalho escrito no repositório do jogo a desliga --,
     grava licenca_local.gd (só hash + sal) e ajusta o export_presets.cfg
     (o preset do jogo; se ele não traz, o Gerador cria -- presets.py);
  6. roda o Godot para exportar;
  7. DESFAZ os passos do item 5 (sempre, mesmo se der erro);
      APK de jogo com PEÇAS ANDROID (o Arduino pelo USB, a câmera): elas foram
      preparadas no passo 3 e entram no motor antes de o Godot rodar (nativos.py);
  7b. APK de jogo que pede o MODO QUIOSQUE (a TV Box abre direto no jogo): coloca
      o complemento e assina de novo, com a mesma chave (quiosque.py). Se este PC
      não tiver como fazer isso, a montagem para no passo 3 -- antes do serial;
  8. confere o arquivo pronto (verificar.py) e registra no site + histórico.
A chave nunca fica no disco no Godot 4 (vai por variável de ambiente); no
Godot 3 ela fica no export_presets.cfg só enquanto o Godot roda.

SEM TRAVA (Pedido.sem_trava): opção avançada, DESLIGADA por padrão, que a tela
só manda depois de a pessoa confirmar -- e que não fica guardada de uma vez
para a outra. Aí não existe o passo 4 (nenhum serial, nenhuma máquina no
site), o passo 5 TIRA a trava que o jogo trouxer em vez de pôr a padrão, o
arquivo sai com SEM-TRAVA no nome e a criptografia é obrigatória (o código
não sai aberto). O arquivo abre em qualquer aparelho: é para demonstração.
"""
from __future__ import annotations

import csv
import os
import platform
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import VERSAO, importar, ligar, nativos, opengl, quiosque, trava
from .chaves import (TAMANHO_POOL_PADRAO, chave_do_serial, chave_pool, digital_da_chave, indice_pool, pool_de)
from .compilar import compilar_template
from .fonte import FilaDoCodigo, descartar_obra, preparar_fonte
from .ferramentas import ALIAS_ASSINATURA
from .licenca import conteudo_licenca_local, hash_serial, novo_sal, validar
from .presets import PRESET_AUTOMATICO, aplicar_montagem, garantir_preset, pacote_android, preset_do_jogo
from .util import (Cancelado, ErroGerador, apagar_arquivo, esperar, rodar, sha256_arquivo, tamanho_legivel,
                   trocar_de_lugar)
from .verificar import (motor_blindado, motor_tem_a_chave, scripts_com_outra_extensao, scripts_embutidos,
                        verificar)

#: O Godot trabalhando não tem hora para acabar: a 1ª montagem de um jogo com imagens grandes leva muitos
#: minutos num PC simples. O que o para é PARAR DE TRABALHAR (sem escrever, sem usar o processador e sem
#: nenhum recurso novo pronto); o tempo total é só a última rede de proteção.
TEMPO_PARADO = 6 * 60
TEMPO_EXPORTAR = 4 * 3600
#: Montagem que o Godot não terminou: quanto esperar (s) antes de cada nova tentativa. O Godot grava o APK
#: num arquivo provisório e o abre logo em seguida; se o antivírus do Windows ainda está olhando esse
#: arquivo, ele desiste ("Safe save failed"). Aí vale insistir mais; qualquer outra falha ganha uma chance só.
PAUSAS_DO_ANTIVIRUS = (3, 6, 12)
PAUSAS_DE_OUTRA_FALHA = (2,)
_ARQUIVO_PRESO = ("Safe save failed", "Could not unzip temporary unaligned APK")


@dataclass
class Pedido:
    variante: dict                 # do site (gerador/jogos/)
    jogo: str                      # slug do jogo
    titulo: str = ""               # nome do jogo (vai na trava padrão, quando o Gerador a coloca)
    nova: bool = True              # True: gera serial novo; False: máquina que já existe
    estabelecimento: str = ""
    apelido: str = ""
    busca: str = ""                # serial ou Nº (máquina que já existe)
    criptografar: bool = True
    modo_chave: str = "pool"       # "pool": rápido (chaves pré-compiladas); "unica": recompila por máquina
    pasta_saida: Path | None = None
    sem_trava: bool = False        # SEM a trava do serial (abre em qualquer aparelho). O padrão é COM a trava.


@dataclass
class Resultado:
    arquivo: Path
    serial: str
    numero: int | None
    licenca_id: int
    criptografado: bool
    commit: str
    relatorio: str = ""
    avisos: list = field(default_factory=list)
    sem_trava: bool = False


#: Como a montagem sem trava aparece no histórico deste PC (no lugar do serial).
MARCA_SEM_TRAVA = "SEM TRAVA"


def nome_do_arquivo(variante: dict, numero, sem_trava: bool = False) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "-", variante["id"]).strip("-").upper()
    ext = ".apk" if variante["plataforma"] == "android" else ".exe"
    if sem_trava:  # o nome avisa quem pegar o arquivo: este abre em qualquer aparelho
        return f"{base}-SEM-TRAVA{ext}"
    num = f"N{int(numero):04d}" if numero else "SEM-NUMERO"
    return f"{base}-{num}{ext}"


def _alguns(nomes, limite: int = 5) -> str:
    """Os primeiros nomes de uma lista, para caber numa mensagem: "a, b, c (e mais 4)"."""
    resto = len(nomes) - limite
    return ", ".join(nomes[:limite]) + (f" (e mais {resto})" if resto > 0 else "")


def _devolver(arquivo: Path, original, com_uid: bool = False):
    """Devolve um arquivo do projeto ao que era antes da montagem (`original` None = não existia)."""
    if original is None:
        arquivo.unlink(missing_ok=True)
        if com_uid:  # o Godot 4 cria um ".uid" ao lado de cada script novo
            arquivo.with_name(arquivo.name + ".uid").unlink(missing_ok=True)
    else:
        arquivo.write_bytes(original)


def _comando_godot(godot_cmd, motor, *args):
    base = list(godot_cmd)
    if motor.startswith("3."):
        return [*base, "--no-window", *args]
    return [*base, "--headless", *args]


def _gravar_historico(pastas, linha: dict):
    novo = not pastas.historico.exists()
    with open(pastas.historico, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(linha.keys()), delimiter=";")
        if novo:
            w.writeheader()
        w.writerow(linha)


def ler_historico(pastas, limite=500):
    if not pastas.historico.exists():
        return []
    with open(pastas.historico, newline="", encoding="utf-8-sig") as f:
        linhas = list(csv.DictReader(f, delimiter=";"))
    return list(reversed(linhas))[:limite]


class Montador:
    def __init__(self, site, ferramentas, pastas, config, log=print, progresso=None, cancelar=None,
                 godot_cmd=None, compilar_fn=None, fila=None, passo=None, quiosque_fn=None,
                 motores=None):
        self.site = site
        self.fer = ferramentas
        self.p = pastas
        self.config = config
        self.log = log
        self.progresso = progresso
        self.cancelar = cancelar
        self._godot_cmd = godot_cmd  # testes: um "Godot" de mentira
        self._compilar_fn = compilar_fn or compilar_template  # testes: compilação de mentira
        # o MOTOR PRONTO (motores.py): baixa o motor já compilado e só troca a chave. None = este PC
        # compila (é o que os testes de compilação usam; o programa de verdade passa o módulo).
        self._motores = motores
        self._prontos = {}  # (motor, plataforma) -> arquivo do motor pronto, ou None (já perguntado)
        self._quiosque_fn = quiosque_fn or quiosque.aplicar   # testes: ferramentas do Android de mentira
        self._fila = fila or FilaDoCodigo()  # o GERAR e o download automático dos jogos não se atropelam
        self._passo = passo  # a tela acompanha: "pc", "cripto", "serial", "codigo", "montar", "conferir"
        self.ultima_licenca = None  # a máquina desta montagem (para a tela oferecer "tentar de novo")

    def _etapa(self, texto, passo=None):
        # cancelou no meio de um passo demorado? para ANTES do próximo (e antes de gastar um serial)
        if self.cancelar is not None and self.cancelar.is_set():
            raise Cancelado()
        self.log(f"── {texto}")
        if passo and self._passo:
            self._passo(passo)
        if self.progresso:
            self.progresso(texto, 0, 0)

    def _tamanho_pool(self) -> int:
        bruto = str(self.config["tamanho_pool"]).strip()
        try:
            n = int(bruto)
        except (TypeError, ValueError):
            n = 0
        return n if n > 0 else TAMANHO_POOL_PADRAO

    def _pool_compilado(self, mestra: str, motor: str, plataforma: str) -> list:
        """Pares (chave, digital) do pool da chave-mestra ATUAL que já têm template neste PC."""
        return [(chave, digital) for (_, chave, digital) in pool_de(mestra, self._tamanho_pool())
                if self.fer.tem_template(motor, plataforma, digital)]

    def _motor_pronto(self, motor: str, plataforma: str):
        """O motor pronto desta combinação neste PC (baixa na 1ª vez), ou None se o caminho é compilar."""
        if self._motores is None:
            return None
        par = (motor, plataforma)
        if par not in self._prontos:
            self._prontos[par] = self._motores.garantir(self.fer, motor, plataforma, site=self.site)
        return self._prontos[par]

    def _instalar_motor(self, motor: str, plataforma: str, chave: str, rapido: str, demorado: str):
        """Deixa neste PC o motor criptografado com `chave`.

        Com o motor pronto é trocar a chave nele (segundos; a tela mostra `rapido`). Sem ele --
        ou se ele não serviu -- compila o Godot aqui (a tela mostra `demorado`)."""
        pronto = self._motor_pronto(motor, plataforma)
        if pronto is not None:
            self._etapa(rapido, "cripto")
            try:
                self._motores.instalar(self.fer, motor, plataforma, chave, pronto)
                return
            except ErroGerador as exc:
                self.log(f"O motor pronto não serviu ({exc}) Vou compilar neste PC.")
                self._prontos[(motor, plataforma)] = None
        self._etapa(demorado, "cripto")
        self._compilar_fn(self.fer, motor, plataforma, chave)

    def _resolver_cripto(self, mestra: str, serial: str, pedido, motor: str, plataforma: str):
        """Depois do serial: escolhe a chave do build e garante o template dela.

        Sem trava não há serial: vale a primeira chave do pool que este PC tem."""
        if pedido.modo_chave == "unica" and not pedido.sem_trava:
            chave = chave_do_serial(mestra, serial)
            digital = digital_da_chave(chave)
            if not self.fer.tem_template(motor, plataforma, digital):
                self._instalar_motor(motor, plataforma, chave,
                                     "Preparando o motor com a chave só desta máquina",
                                     "Compilando o motor com a chave única desta máquina (pode demorar)")
        elif not pedido.sem_trava and self._motor_pronto(motor, plataforma) is not None:
            # com o motor pronto cada chave custa segundos: a máquina usa a vaga DELA no pool inteiro
            # (antes valia só o que o PC já tinha compilado -- em geral uma chave para todas)
            tamanho = self._tamanho_pool()
            _, chave, digital = pool_de(mestra, tamanho)[indice_pool(serial, tamanho)]
            if not self.fer.tem_template(motor, plataforma, digital):
                self._instalar_motor(motor, plataforma, chave,
                                     "Preparando a chave de criptografia desta máquina",
                                     "Compilando o motor com a chave desta máquina (alguns minutos; até 1 h se "
                                     "este PC não tiver mais a compilação anterior)")
        else:
            pares = self._pool_compilado(mestra, motor, plataforma)
            if not pares:  # alguém apagou a pasta no meio do caminho: refaz a primeira chave
                self._garantir_pool(mestra, motor, plataforma)
                pares = self._pool_compilado(mestra, motor, plataforma)
            chave, digital = pares[0] if pedido.sem_trava else pares[indice_pool(serial, len(pares))]
        template = self.fer.template_por_digital(motor, plataforma, digital)
        if not template.exists():
            raise ErroGerador("O motor criptografado não ficou onde devia depois de preparar. "
                              "Tente de novo; se repetir, mande o log da pasta “logs”.")
        # O motor guardado carrega mesmo a chave desta máquina? Com outra chave o jogo montado não abre.
        if motor_tem_a_chave(template, chave) is False:
            self._instalar_motor(motor, plataforma, chave,
                                 "O motor guardado neste PC para esta máquina está com outra chave: refazendo",
                                 "O motor guardado neste PC para esta máquina está com outra chave: compilando de "
                                 "novo (alguns minutos; até 1 h se este PC não tiver mais a compilação anterior)")
            if motor_tem_a_chave(template, chave) is not True:
                raise ErroGerador("O motor criptografado deste PC não ficou com a chave desta máquina nem depois "
                                  "de refeito (o jogo não abriria). Nada foi gerado. Mande o log da "
                                  "pasta “logs”.")
        # E é o motor BLINDADO? O de antes lia um "override.cfg" ao lado do jogo, que tirava a trava.
        if motor_blindado(template) is False:
            self._instalar_motor(motor, plataforma, chave,
                                 "Atualizando a proteção do motor guardado neste PC",
                                 "Atualizando a proteção do motor guardado neste PC (compila de novo: alguns "
                                 "minutos; até 1 h se este PC não tiver mais a compilação anterior)")
            if motor_blindado(template) is not True:
                raise ErroGerador("O motor criptografado deste PC não ficou blindado nem depois de refeito "
                                  "(um “override.cfg” ao lado do jogo tiraria a trava). Nada foi gerado. "
                                  "Mande o log da pasta “logs”.")
        return chave, digital, template

    def _garantir_pool(self, mestra: str, motor: str, plataforma: str):
        """Sem nenhuma chave do pool neste PC: prepara a PRIMEIRA aqui mesmo -- antes do serial.

        Acontece na primeira montagem de cada motor (ou quando a chave do site
        muda). Com o MOTOR PRONTO é um download (uma vez) e uma troca de chave.
        Sem ele o Godot é compilado neste PC: demora, mas é uma vez só. Nos dois
        casos a pessoa não precisa ir a outra tela nem entender o que é "pool".
        """
        self._motor_pronto(motor, plataforma)  # baixa agora: depois do serial não pode faltar internet
        if self._pool_compilado(mestra, motor, plataforma):
            return
        alvo = "Android" if plataforma == "android" else "Windows"
        self._instalar_motor(motor, plataforma, chave_pool(mestra, 0),
                             f"Preparando a criptografia do Godot {motor} para {alvo}",
                             f"Preparando a criptografia do Godot {motor} para {alvo} "
                             "(só na primeira vez neste PC — pode levar de 30 min a 1 h)")
        if not self._pool_compilado(mestra, motor, plataforma):
            raise ErroGerador(f"Preparei o motor do Godot {motor} mas ele não apareceu na pasta de templates. "
                              "Tente de novo; se repetir, mande o log da pasta “logs”.")

    def _motor_sem_cripto(self, motor: str, plataforma: str) -> tuple:
        """O motor do jogo SEM criptografia: (arquivo, só tem ARM?).

        É o mesmo motor pronto, sem trocar a chave de lugar dele (que não é segredo e aí não abre nada):
        ele também abre jogo que não foi criptografado, já está neste PC ou é um download só, e é o
        blindado. O template oficial do Godot fica para quando não há motor pronto."""
        pronto = self._motor_pronto(motor, plataforma)
        if pronto is not None and motor_blindado(pronto) is not False:
            return pronto, plataforma == "android"
        oficial = self.fer.template_oficial(motor, plataforma)
        if oficial is None:
            raise ErroGerador(f"Não achei o motor do Godot {motor} para montar sem criptografia. "
                              "Ligue “Criptografar o jogo” e gere de novo.")
        return oficial, False

    def montar(self, pedido: Pedido) -> Resultado:
        v = pedido.variante
        motor, plataforma = v["motor"], v["plataforma"]
        avisos = []
        self.ultima_licenca = None
        if pedido.sem_trava and not pedido.criptografar:
            raise ErroGerador("Sem a trava do serial a criptografia é obrigatória: senão o jogo sairia sem "
                              "proteção nenhuma. Ligue “Criptografar o jogo”.")

        # 1. o PC está pronto? (se faltar alguma ferramenta, baixa agora -- uma vez só)
        self._etapa("Conferindo o PC", "pc")
        if self._godot_cmd is None:
            falta = self.fer.pronto_para_montar(motor, plataforma)
            if falta:
                self._etapa("Baixando o que falta neste PC (" + ", ".join(falta) + ") — só na primeira vez", "pc")
                self.fer.preparar_para(motor, plataforma)
                falta = self.fer.pronto_para_montar(motor, plataforma)
                if falta:
                    raise ErroGerador("Não consegui preparar este PC: ainda falta " + ", ".join(falta) + ".")
            godot_cmd = [self.fer.godot(motor)]
        else:
            godot_cmd = list(self._godot_cmd)

        # 2. criptografia: confere a chave-mestra do site ANTES de gastar um serial.
        #    A chave que cifra cada máquina é DERIVADA da mestra (pool ou única); o
        #    template dela é resolvido só depois do serial (passo 3b).
        mestra = ""
        motor_aberto, so_arm = None, False
        if pedido.criptografar:
            self._etapa("Conferindo a criptografia", "cripto")
            resp = self.site.chave()
            mestra = (resp.get("chave") or "").lower()
            if not re.fullmatch(r"[0-9a-f]{64}", mestra):
                raise ErroGerador("A chave da criptografia que veio do site é inválida (confira o "
                                  "GERADOR_CHAVE_CRIPTO no site: 64 caracteres de 0-9 e a-f).")
            if resp.get("digital") and resp["digital"] != digital_da_chave(mestra):
                raise ErroGerador("A chave recebida do site não confere com a digital dele.")
            # no modo pool, o PC precisa ter pelo menos UMA chave do pool compilada para
            # ESTA chave-mestra. Se não tem (primeira vez, ou a chave do site mudou),
            # compila agora -- ANTES de gastar um serial, para um erro aqui não deixar
            # uma máquina criada à toa no site.
            if pedido.modo_chave != "unica" or pedido.sem_trava:
                self._garantir_pool(mestra, motor, plataforma)
            else:  # chave única: ela só existe depois do serial, mas o motor pronto já pode vir
                self._motor_pronto(motor, plataforma)
        else:
            motor_aberto, so_arm = self._motor_sem_cripto(motor, plataforma)
            avisos.append("APK/EXE SEM criptografia: o serial fica protegido pelo hash, mas o código do jogo pode ser lido.")

        # 3. o código do jogo -- ANTES do serial: se o download falhar, ou o código tiver algo que
        #    impede a montagem, nenhuma máquina fica criada à toa no site
        self._etapa("Baixando o código do jogo", "codigo")
        with self._fila.do_gerar(v["repo"], self.log, self.progresso, self.cancelar):
            projeto, commit = preparar_fonte(self.site, v, self.p, self.log, self.progresso, self.cancelar)
        self._conferir_o_codigo(projeto, pedido, avisos)
        com_quiosque = self._quiosque_do_jogo(projeto, pedido, avisos)
        pecas = self._pecas_do_jogo(projeto, pedido)
        if pecas:
            modelo = motor_aberto or self._motor_de_modelo(mestra, motor, plataforma)
            if modelo is not None:      # (None: o motor só fica pronto depois do serial -- elas entram lá)
                pecas = self._preparar_pecas(pecas, modelo, avisos)
        fonte = (projeto, commit)

        # 4. a máquina (serial) -- sem trava não tem: nada é criado no site
        if pedido.sem_trava:
            self.log("SEM A TRAVA DO SERIAL: nenhuma máquina e nenhum serial são criados no site.")
            chave, digital, template = self._resolver_cripto(mestra, "", pedido, motor, plataforma)
            return self._montar_maquina(pedido, None, chave, digital, template, plataforma == "android",
                                        godot_cmd, avisos, fonte, com_quiosque, pecas)
        if pedido.nova:
            if not pedido.estabelecimento.strip():
                raise ErroGerador("Digite o nome do estabelecimento.")
            self._etapa("Gerando o serial da máquina no site", "serial")
            lic = self.site.criar_licenca(pedido.jogo, pedido.estabelecimento.strip(), pedido.apelido.strip())
        else:
            self._etapa("Procurando a máquina no site", "serial")
            lic = self.site.buscar_licenca(pedido.busca)
            if lic.get("jogo") and lic["jogo"] != pedido.jogo:
                raise ErroGerador(f"Esse serial é do jogo “{lic.get('jogo_titulo') or lic['jogo']}”, não deste.")
        self.ultima_licenca = lic
        serial = lic["serial"]
        validar(serial)
        numero = lic.get("numero_maquina")
        self.log(f"Máquina Nº {int(numero):04d} — serial {serial}" if numero else f"Serial {serial}")
        try:
            # 4b. a chave desta máquina (derivada da mestra) e o template dela
            if pedido.criptografar:
                chave, digital, template = self._resolver_cripto(mestra, serial, pedido, motor, plataforma)
                template_so_arm = plataforma == "android"
            else:
                chave, digital, template, template_so_arm = "", "", motor_aberto, so_arm
            return self._montar_maquina(pedido, lic, chave, digital, template, template_so_arm, godot_cmd, avisos,
                                        fonte, com_quiosque, pecas)
        except ErroGerador as exc:
            if pedido.nova:
                ref = f"Nº {int(numero):04d}" if numero else f"serial {serial}"
                raise ErroGerador(f"{exc}\n\nO serial desta máquina JÁ FOI CRIADO no site ({ref}). Para tentar de novo "
                                  f"sem criar outro, escolha “Máquina que já existe” e digite {numero or serial}.") from exc
            raise

    def _conferir_o_codigo(self, projeto: Path, pedido, avisos: list):
        """O que dá para saber só olhando o código baixado -- antes de criar a máquina no site."""
        motor = pedido.variante["motor"]
        if trava.situacao(projeto) == "incompleta":
            raise ErroGerador("A trava de licença deste jogo (neste commit) está PELA METADE: falta o autoload "
                              "“Licenca”, o autoload/Licenca.gd ou o licenca_local.gd. Sem ela inteira o serial "
                              "não protege nada: não vou montar. Tire os pedaços (o Gerador coloca a trava "
                              "padrão) ou complete a do jogo.")
        if not (pedido.criptografar and motor.startswith("3.")):
            return
        # O Godot 3 só criptografa os arquivos .gd: código escrito DENTRO de uma cena sairia legível.
        nao_lidos = []
        embutidos = scripts_embutidos(projeto, nao_lidos=nao_lidos)
        if embutidos:
            raise ErroGerador(
                f"Este jogo tem código escrito DENTRO de cena ou recurso ({_alguns(embutidos)}). O Godot {motor} "
                "só criptografa os arquivos .gd: esse código sairia legível para quem abrir o arquivo. Passe "
                "cada script embutido para um arquivo .gd, envie para o GitHub e gere de novo. Nada foi gerado.")
        estranhos = scripts_com_outra_extensao(projeto)
        if estranhos:
            raise ErroGerador(
                f"Este jogo tem script com a extensão fora do padrão ({_alguns(estranhos)}). O Godot {motor} só "
                "criptografa os arquivos terminados em “.gd”, em minúsculas: esse código sairia legível para "
                "quem abrir o arquivo. Renomeie para “.gd”, envie para o GitHub e gere de novo. Nada foi gerado.")
        if nao_lidos:
            avisos.append(f"Não consegui olhar dentro de {len(nao_lidos)} cena(s)/recurso(s) compactado(s) "
                          f"({_alguns(nao_lidos, 3)}) para ver se têm código escrito dentro deles. O Godot "
                          f"{motor} só criptografa os arquivos .gd.")

    def _quiosque_do_jogo(self, projeto: Path, pedido, avisos: list) -> bool:
        """Este APK leva o MODO QUIOSQUE? Leva se o código do jogo pede (chama o "LazerQuiosque").

        Roda ANTES do serial: se o jogo pede e este PC não tem como colocar, a montagem para aqui --
        um APK sem o quiosque que o jogo espera ligaria a TV Box na tela de fábrica, e ninguém veria
        o motivo."""
        motor = pedido.variante["motor"]
        if pedido.variante["plataforma"] != "android" or not quiosque.jogo_pede(projeto):
            return False
        if not motor.startswith("3."):
            avisos.append(f"Este jogo pede o modo quiosque (a TV Box abrir direto no jogo), mas o Gerador só "
                          f"sabe colocá-lo em jogo do Godot 3: este APK (Godot {motor}) sai SEM ele.")
            return False
        self.log("Este jogo pede o modo quiosque (a TV Box abre direto no jogo): ele entra no APK.")
        if self._quiosque_fn is quiosque.aplicar:
            falta = quiosque.o_que_falta(self.fer)
            if falta:
                raise ErroGerador("Este jogo pede o modo quiosque (a TV Box abrir direto no jogo) e falta neste PC "
                                  "para colocá-lo no APK: " + ", ".join(falta) + ". Abra “Este PC”, deixe o "
                                  "Gerador baixar o que falta e gere de novo. Nada foi gerado.")
        return True

    def _pecas_do_jogo(self, projeto: Path, pedido):
        """As peças Android que este jogo traz (None = nenhuma). Roda ANTES do serial: falta de ferramenta
        ou de arquivo para a montagem aqui, sem deixar máquina criada à toa no site."""
        v = pedido.variante
        if v["plataforma"] != "android":
            return None
        texto, preset = self._preset_do_jogo(projeto, v)
        pecas = nativos.procurar(projeto, v["motor"], texto, preset)
        if not pecas:
            return None
        self.log(f"Este jogo traz peças Android ({pecas.nomes()}): elas entram no APK.")
        falta = nativos.o_que_falta(pecas, self.fer)
        if falta:
            raise ErroGerador(f"Este jogo traz peças Android ({pecas.nomes()}) e falta neste PC para colocá-las no "
                              "APK: " + ", ".join(falta) + ". Abra “Este PC”, deixe o Gerador baixar o que falta e "
                              "gere de novo. Nada foi gerado.")
        return pecas

    @staticmethod
    def _preset_do_jogo(projeto: Path, v: dict) -> tuple:
        """(texto do export_presets.cfg, nome do preset desta plataforma) -- vazios se o jogo não traz."""
        try:
            texto = (projeto / "export_presets.cfg").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return "", ""
        return texto, (v.get("preset") or "").strip() or preset_do_jogo(texto, v["plataforma"])

    def _motor_de_modelo(self, mestra: str, motor: str, plataforma: str):
        """Um motor deste PC para preparar as peças em cima (os de todas as chaves são iguais fora a chave)."""
        pronto = self._motor_pronto(motor, plataforma)
        if pronto is not None:
            return pronto
        pares = self._pool_compilado(mestra, motor, plataforma)
        return self.fer.template_por_digital(motor, plataforma, pares[0][1]) if pares else None

    def _preparar_pecas(self, pecas, modelo: Path, avisos: list):
        self._etapa(f"Preparando as peças Android do jogo ({pecas.nomes()})")
        feitas = nativos.preparar(pecas, modelo, self.fer, self.log, self.cancelar)
        avisos.extend(feitas.avisos)
        return feitas

    def _exportar(self, comando, projeto: Path, env, saida, montando: str, precisa) -> int:
        """Roda o Godot até o arquivo sair, mostrando o avanço de verdade.

        Na 1ª vez de cada código o próprio Godot converte as imagens e os sons antes de montar, na mesma
        chamada (é como os scripts dos jogos fazem). Até a 2.1.8 isso era uma chamada à parte, com
        "--editor --quit" -- que às vezes sai antes de converter qualquer coisa."""
        olho = importar.Acompanhar(projeto, precisa)
        convertendo = not olho.terminou
        if convertendo:
            self._etapa("Preparando as imagens e os sons do jogo (só na 1ª vez deste código)")
        else:
            self._etapa(montando)
        estado = {"convertendo": convertendo, "vez": 0}

        def _pulso() -> bool:
            if not estado["convertendo"]:
                return False
            estado["vez"] += 1
            if estado["vez"] % 2:       # a pasta é olhada a cada 2 s
                return False
            andou = olho.atualizar()
            if olho.terminou:
                estado["convertendo"] = False
                self._etapa(montando)
                return True
            if self.progresso:
                self.progresso(f"Preparando as imagens e os sons do jogo: {olho.feitos} de {olho.total} "
                               "(só na 1ª vez deste código)", olho.peso_feito, olho.peso_total)
            return andou

        return rodar(comando, cwd=projeto, env=env, saida=saida, cancelar=self.cancelar, timeout=TEMPO_EXPORTAR,
                     pulso=_pulso, parado=TEMPO_PARADO)

    def _montar_maquina(self, pedido, lic, chave, digital, template, template_so_arm, godot_cmd, avisos,
                        fonte, com_quiosque: bool = False, pecas=None) -> Resultado:
        v = pedido.variante
        motor, plataforma = v["motor"], v["plataforma"]
        sem_trava = lic is None
        serial = "" if sem_trava else lic["serial"]
        numero = None if sem_trava else lic.get("numero_maquina")
        projeto, commit = fonte

        # 5..7. grava, exporta, desfaz
        saida_dir = Path(pedido.pasta_saida or self.config.pasta_de_saida())
        saida_dir.mkdir(parents=True, exist_ok=True)
        destino = saida_dir / nome_do_arquivo(v, numero, sem_trava)
        temporario = destino.with_name(destino.stem + ".montando" + destino.suffix)

        def _tirar_o_velho():       # (com o de antes no lugar, não daria para saber se o Godot montou mesmo)
            if not apagar_arquivo(temporario):
                raise ErroGerador(f"O arquivo {temporario.name}, de uma montagem anterior, está aberto em outro "
                                  "programa. Feche-o (ou reinicie o PC) e gere de novo.")
        _tirar_o_velho()
        montou = False

        sal = "" if sem_trava else novo_sal()
        hash_hex = "" if sem_trava else hash_serial(serial, sal)
        arq_presets = projeto / "export_presets.cfg"
        arq_licenca = projeto / "licenca_local.gd"
        credenciais = projeto / ".godot" / "export_credentials.cfg"
        # preset vazio no catálogo = "o Gerador resolve": usa o que o jogo traz para esta
        # plataforma; se não traz (jogo novo, sem export_presets.cfg), cria um
        preset = (v.get("preset") or "").strip()
        preset_automatico = not preset
        if preset_automatico:
            try:
                preset = preset_do_jogo(arq_presets.read_text(encoding="utf-8"), plataforma) \
                    if arq_presets.exists() else ""
            except (OSError, UnicodeDecodeError):
                preset = ""
            if preset:
                preset_automatico = False
                self.log(f"Usando o preset “{preset}”, que o jogo traz.")
            else:
                preset = PRESET_AUTOMATICO[plataforma]
        elif not arq_presets.exists():
            raise ErroGerador("O jogo não tem export_presets.cfg.")
        estado_trava = trava.situacao(projeto)
        original_presets = arq_presets.read_bytes() if arq_presets.exists() else None
        original_licenca = arq_licenca.read_bytes() if arq_licenca.exists() else None
        original_credenciais = credenciais.read_bytes() if credenciais.exists() else None

        env = self.fer.env()
        if chave and not motor.startswith("3."):
            env["GODOT_SCRIPT_ENCRYPTION_KEY"] = chave
        if plataforma == "android" and not motor.startswith("3."):
            env["GODOT_ANDROID_KEYSTORE_RELEASE_PATH"] = str(self.fer.keystore)
            env["GODOT_ANDROID_KEYSTORE_RELEASE_USER"] = ALIAS_ASSINATURA
            env["GODOT_ANDROID_KEYSTORE_RELEASE_PASSWORD"] = self.config.senha_da_assinatura()

        trava_posta = None
        motor_com_pecas = self.p.downloads / f"motor-com-pecas-{os.getpid()}.apk"
        try:
            if pecas is not None:       # o motor DESTA montagem leva as peças do jogo dentro
                if isinstance(pecas, nativos.Pecas):
                    pecas = self._preparar_pecas(pecas, template, avisos)
                for velho in self.p.downloads.glob("motor-com-pecas-*.apk"):    # (sobra de um PC que desligou)
                    try:
                        velho.unlink()
                    except OSError:
                        pass
            if plataforma == "android":     # todo APK abre o jogo ao ligar o aparelho
                pecas = pecas or nativos.Preparadas()
                ligar.por(pecas.arquivos, template, sem_trava)
                template = nativos.por_no_motor(pecas, template, motor_com_pecas)
            if sem_trava:
                self._etapa("Ligando a criptografia (SEM a trava do serial)", "montar")
                if estado_trava != "nenhuma":
                    self.log("Tirando a trava de licença que veio no código do jogo (só nesta montagem).")
                trava_posta = trava.tirar(projeto)
                if plataforma == "android":
                    ligar.segurar_pedidos(projeto, trava_posta, motor, sem_trava=True)
            else:
                self._etapa("Gravando o serial (hash)" + (" e ligando a criptografia" if chave else ""), "montar")
                # A trava que vai para a máquina é SEMPRE a do Gerador. A que vem no código
                # do jogo não é conferida linha a linha -- é trocada: assim todos os jogos
                # saem com a mesma trava, e um atalho no repositório não a desliga.
                if estado_trava == "nenhuma":
                    self.log("Este jogo não traz a trava de licença: colocando a trava padrão do Gerador.")
                else:
                    self.log("Trava de licença: a padrão do Gerador entra no lugar da que veio no código do jogo.")
                trava_posta = trava.por(projeto, motor, pedido.titulo or v.get("nome") or pedido.jogo)
                if plataforma == "android":
                    adiados = ligar.segurar_pedidos(projeto, trava_posta)
                    if adiados:
                        self.log("As permissões que o jogo pede ao Android ficam para depois da ativação "
                                 f"({', '.join(adiados)}).")
                arq_licenca.write_text(conteudo_licenca_local(motor, hash_hex, sal), encoding="utf-8",
                                       newline="\n")
            texto = original_presets.decode("utf-8") if original_presets is not None else ""
            if preset_automatico:
                self.log(f"Este jogo não traz preset de exportação: criando “{preset}”.")
                texto = garantir_preset(texto, nome=preset, motor=motor, plataforma=plataforma,
                                        pacote=pacote_android(pedido.jogo or v["id"]))
            novo = aplicar_montagem(
                texto, preset=preset, motor=motor, plataforma=plataforma, cripto=bool(chave),
                chave=chave, template=template, template_so_arm=template_so_arm,
                keystore=self.fer.keystore if (plataforma == "android" and motor.startswith("3.")) else None,
                keystore_usuario=ALIAS_ASSINATURA,
                keystore_senha=self.config.senha_da_assinatura() if plataforma == "android" else "",
            )
            arq_presets.write_bytes(novo.encode("utf-8"))
            if self._godot_cmd is None:
                self.fer.configurar_editor(motor)

            log_godot = self.p.logs / f"godot-{v['id']}-{time.strftime('%Y%m%d-%H%M%S')}.log"
            self.p.logs.mkdir(parents=True, exist_ok=True)
            pistas = {"sem_video": False, "preso": False, "erros": []}
            with open(log_godot, "w", encoding="utf-8", errors="replace") as lg:
                def _saida(linha):
                    lg.write(linha + "\n")
                    self.log("   " + linha[:400])
                    if "Unable to initialize Video driver" in linha or "supported OpenGL versions" in linha:
                        pistas["sem_video"] = True
                        return
                    if any(recado in linha for recado in _ARQUIVO_PRESO):
                        pistas["preso"] = True
                    if linha.lstrip().startswith(("ERROR:", "SCRIPT ERROR:", "ALERT:")):
                        pistas["erros"].append(linha.strip()[:220])
                        del pistas["erros"][:-2]

                if motor.startswith("3."):
                    importar.limitar_qualidade(projeto)     # 8x mais rápido, sem diferença que se veja
                # O EXE não usa as imagens no formato da TV Box: não faz o PC gastar minutos com elas.
                # (a trava já guardou o project.godot original: o desfazer devolve)
                if motor.startswith("3.") and plataforma == "windows":
                    ajustado = importar.so_para_windows(projeto)
                    if ajustado is not None:
                        trava_posta.escrever(projeto / "project.godot", ajustado.encode("utf-8"))
                if pecas is not None and pecas.ajustes:
                    antes = (projeto / "project.godot").read_bytes()
                    trava_posta.escrever(projeto / "project.godot", nativos.ajustar_projeto(antes, pecas.ajustes))
                precisa = importar.formatos_ligados(projeto, motor)
                flag = "--export" if motor.startswith("3.") else "--export-release"
                comando = _comando_godot(godot_cmd, motor, "--path", projeto, flag, preset, temporario)
                montando = f"Montando o {'APK' if plataforma == 'android' else 'EXE'} no Godot {motor}"
                pasta_godot = self.fer.pasta_godot(motor)
                env = opengl.ambiente(pasta_godot, env)

                def _saiu(codigo) -> bool:
                    return codigo == 0 and temporario.exists() and temporario.stat().st_size >= 1024

                def _outra_vez() -> int:
                    pistas.update(sem_video=False, preso=False, erros=[])
                    _tirar_o_velho()
                    return self._exportar(comando, projeto, env, _saida, montando, precisa)

                def _insistir(codigo) -> int:
                    """Falhou: monta de novo sozinho antes de dizer que não deu."""
                    vez = 0
                    while not _saiu(codigo) and not pistas["sem_video"]:
                        pausas = PAUSAS_DO_ANTIVIRUS if pistas["preso"] else PAUSAS_DE_OUTRA_FALHA
                        if vez >= len(pausas):
                            break
                        if pistas["preso"]:
                            self.log("O antivírus do Windows estava com o arquivo que o Godot acabou de gravar: "
                                     "espero ele soltar e monto de novo.")
                            self._etapa("O antivírus segurou o arquivo do Godot: esperando para montar de novo")
                        else:
                            self.log(f"O Godot não terminou a montagem (código {codigo}): tentando mais uma vez.")
                            self._etapa("O Godot não terminou a montagem: tentando mais uma vez")
                        esperar(pausas[vez], self.cancelar)
                        vez += 1
                        codigo = _outra_vez()
                    return codigo

                codigo = self._exportar(comando, projeto, env, _saida, montando, precisa)
                if (codigo != 0 and (pistas["sem_video"] or opengl.quebrou(codigo)) and opengl.serve(motor)
                        and not opengl.ligado(pasta_godot)):
                    self.log("O vídeo deste PC não serve para o Godot (" +
                             ("sem OpenGL" if pistas["sem_video"] else f"ele caiu, código {codigo:#x}") +
                             "): vou usar um OpenGL por software, só no Godot deste Gerador.")
                    self._etapa("O vídeo deste PC não serve para o Godot: preparando um por software")
                    opengl.ligar(self.fer, pasta_godot, self.site)
                    env = opengl.ambiente(pasta_godot, env)
                    codigo = _outra_vez()
                codigo = _insistir(codigo)
                # O Godot pode sair "com sucesso" deixando recurso sem converter (acontece quando uma
                # montagem anterior foi cancelada no meio): agora que ele já olhou a pasta, faz o que falta.
                if codigo == 0 and importar.pendentes(projeto, precisa):
                    self.log("Alguns recursos do jogo não ficaram prontos: completando e montando de novo.")
                    codigo = _insistir(_outra_vez())
            if codigo != 0 or not temporario.exists() or temporario.stat().st_size < 1024:
                if pistas["sem_video"]:
                    raise ErroGerador(
                        f"O Godot {motor} não conseguiu usar o vídeo deste PC (precisa de OpenGL). Isso acontece por "
                        "Área de Trabalho Remota, em máquina virtual ou com o driver de vídeo desatualizado. "
                        "Abra o Gerador direto no PC (sem acesso remoto) ou atualize o driver de vídeo e tente de novo.")
                if pistas["preso"]:
                    raise ErroGerador(
                        "O antivírus deste PC não deixou o Godot terminar o arquivo (tentei "
                        f"{len(PAUSAS_DO_ANTIVIRUS) + 1} vezes). No antivírus, coloque a pasta {self.p.raiz} nas "
                        f"exclusões e gere de novo. O log completo está em {log_godot.name} (pasta “logs”).")
                motivo = (" Motivo: " + " | ".join(pistas["erros"])) if pistas["erros"] else ""
                raise ErroGerador(f"O Godot não conseguiu montar (código {codigo}).{motivo} "
                                  f"O log completo está em {log_godot.name} (pasta “logs”).")
            montou = True
        finally:
            # 7. desfaz SEMPRE: o serial e a chave não ficam no código. Cada arquivo é devolvido por si:
            #    um que não deixe (antivírus segurando, disco cheio) não impede a devolução dos outros.
            sobrou = []
            for arquivo, original, com_uid in ((arq_presets, original_presets, False),
                                               (arq_licenca, original_licenca, True),   # ".uid": Godot 4
                                               (credenciais, original_credenciais, False)):
                try:
                    _devolver(arquivo, original, com_uid)
                except OSError as exc:
                    sobrou.append(f"{arquivo.name} ({exc.__class__.__name__})")
            if trava_posta is not None:
                trava_posta.desfazer()
            if not montou:      # falhou ou foi cancelado: ninguém pode instalar um arquivo pela metade por engano
                apagar_arquivo(temporario)
            apagar_arquivo(motor_com_pecas)     # (por último: se o antivírus não deixar, só sobra um temporário)
            if sobrou:
                self.log("ATENÇÃO: não consegui devolver ao estado original: " + ", ".join(sobrou) +
                         ". O código deste jogo será baixado de novo na próxima montagem.")
                descartar_obra(projeto)

        # o assinador do Android deixa um ".idsig" ao lado do APK (só serve para instalar pelo cabo, em
        # pedaços): não vai para a pasta de quem usa o Gerador
        apagar_arquivo(temporario.with_name(temporario.name + ".idsig"))

        # 7b. o modo quiosque (só no APK de jogo que pede): complemento + assinatura de novo
        if com_quiosque:
            self._etapa("Colocando o modo quiosque (a TV Box abre direto no jogo)")
            try:
                self._quiosque_fn(temporario, self.fer, self.config.senha_da_assinatura(), log=self.log,
                                  cancelar=self.cancelar)
            except (ErroGerador, Cancelado):
                apagar_arquivo(temporario)   # não entregar um APK pela metade
                raise

        # 8. confere e registra
        self._etapa("Conferindo o arquivo pronto", "conferir")
        rel = verificar(temporario, plataforma, motor, bool(chave), hash_hex, sal, chave, sem_trava=sem_trava,
                        quiosque=com_quiosque, projeto=projeto, pecas=pecas)
        self.log(rel.texto())
        if not rel.ok:
            ruim = destino.with_name(destino.stem + ".REPROVADO" + destino.suffix)
            trocar_de_lugar(temporario, ruim)
            raise ErroGerador("O arquivo montado NÃO passou na conferência e não deve ser instalado:\n" +
                              "\n".join(rel.erros))
        try:
            trocar_de_lugar(temporario, destino)
        except PermissionError:
            raise ErroGerador(f"O arquivo {destino.name} já existe e está aberto em outro programa (o jogo está "
                              "rodando?). Feche-o e gere de novo.") from None
        avisos.extend(rel.avisos)

        tamanho = destino.stat().st_size
        sha = sha256_arquivo(destino)
        if not sem_trava:  # o histórico do site é das máquinas: sem trava não há máquina
            try:
                self.site.registrar_apk({
                    "licenca": lic["id"], "variante": v["id"], "commit": commit, "criptografado": bool(chave),
                    "digital_chave": digital, "sha256_apk": sha, "tamanho": tamanho,
                    "computador": platform.node()[:120], "versao_app": VERSAO,
                })
            except Exception as exc:  # o arquivo está bom; só o histórico do site falhou
                avisos.append(f"Não consegui registrar no histórico do site: {exc}")
        _gravar_historico(self.p, {
            "data": time.strftime("%d/%m/%Y %H:%M"),
            "numero": f"{int(numero):04d}" if numero else "",
            "serial": MARCA_SEM_TRAVA if sem_trava else serial,
            "jogo": v["nome"],
            "plataforma": "APK" if plataforma == "android" else "EXE",
            "criptografado": "sim" if chave else "NÃO",
            "estabelecimento": "" if sem_trava else lic.get("estabelecimento", ""),
            "arquivo": str(destino),
            "commit": commit[:7],
            "sha256": sha,
        })
        self.log(f"PRONTO: {destino} ({tamanho_legivel(tamanho)})")
        return Resultado(arquivo=destino, serial=serial, numero=numero, licenca_id=0 if sem_trava else lic["id"],
                         criptografado=bool(chave), commit=commit, relatorio=rel.texto(), avisos=avisos,
                         sem_trava=sem_trava)
