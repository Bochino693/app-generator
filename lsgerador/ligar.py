"""O JOGO LIGA COM O APARELHO, e o Android só pergunta alguma coisa DEPOIS do ativador -- em todo APK.

A TV Box da máquina fica sem teclado: ligou na tomada, o jogo tem que abrir. Quatro jogos
já traziam isso no código deles, cada um do seu jeito; os outros ficavam na tela da TV Box.
O Gerador põe a mesma peça em todos (ferramentas_dev/ligar -> modelos/ligar.dex):

  * o aviso de "ligou" do Android abre o jogo. Até o Android 9 basta isso; do 10 em diante o
    Android exige "Sobrepor a outros apps", e a peça abre a página dessa permissão uma vez;
  * enquanto o serial não foi digitado, as telas do jogo por onde o próprio Android pergunta
    (usar o Arduino do USB, ser a tela inicial) ficam desligadas, e voltam na ativação.

A outra parte são as permissões que o código do jogo pede (a câmera, por exemplo): `segurar_pedidos`
troca, só na montagem, `OS.request_permission(s)` pela fila da trava (Licenca_godot*.gd), que faz os
pedidos quando o jogo é liberado. Quando foi o aparelho que abriu o jogo, ao ligar, nenhuma permissão é
perguntada: não há ninguém ali. No APK sem a trava quem cuida disso é o Permissao_godot*.gd. O repositório
do jogo não muda.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .axml import Axml, ErroAxml
from .trava import CAMINHO, pasta_modelos
from .util import ErroGerador

CODIGO = pasta_modelos() / "ligar.dex"
PACOTE = "br.com.lazersport.ligar."
APLICACAO, AVISO = PACOTE + "Ligar", PACOTE + "Ligou"
SEM_TRAVA, JOGO_ABRE = PACOTE + "SEM_TRAVA", PACOTE + "JOGO_ABRE"
_LIGOU = ("android.intent.action.BOOT_COMPLETED", "android.intent.action.QUICKBOOT_POWERON",
          "com.htc.intent.action.QUICKBOOT_POWERON")
_PERMISSOES = ("android.permission.RECEIVE_BOOT_COMPLETED", "android.permission.SYSTEM_ALERT_WINDOW")
#: No APK sem a trava, o script por onde passam os pedidos de permissão do jogo.
PERMISSAO = "lazer_permissao.gd"
_PEDIDO = re.compile(rb"\bOS\s*\.\s*request_permissions?\s*\(")


def _abre_ao_ligar(x: Axml, app: int) -> list:
    """Os avisos de "ligou" que o manifesto já tem LIGADOS (o Gol Flash Arena traz o dele desligado)."""
    return [x.atributo(i, "name") for i in x.filhos(app, "receiver")
            if x.atributo(i, "enabled") is not False and any(x.atributo(a, "name") == _LIGOU[0]
                   for f in x.filhos(i, "intent-filter") for a in x.filhos(f, "action"))]


def mudar_manifesto(dados: bytes, sem_trava: bool) -> bytes:
    """O manifesto do motor com a peça. Só acrescenta."""
    x = Axml(dados)
    topo = x.raiz()
    ja = {x.atributo(i, "name") for i in x.filhos(topo, "uses-permission")}
    app = x.filhos(topo, "application")[0]
    dona = x.atributo(app, "name")
    if dona not in (None, APLICACAO):
        raise ErroAxml(f"o jogo já usa uma aplicação própria ({dona})")
    x.por_atributo(app, "name", APLICACAO)
    x.por_elemento(app, "meta-data", {"name": SEM_TRAVA, "value": "sim" if sem_trava else "nao"})
    # (o jogo que já traz o dele continua com o dele: o daqui vai junto, como segunda garantia, e precisa saber)
    x.por_elemento(app, "meta-data", {"name": JOGO_ABRE, "value": "sim" if _abre_ao_ligar(x, app) else "nao"})
    aviso = x.por_elemento(app, "receiver", {"name": AVISO, "enabled": True, "exported": True})
    filtro = x.por_elemento(aviso, "intent-filter")
    for acao in _LIGOU:
        x.por_elemento(filtro, "action", {"name": acao})
    for nome in _PERMISSOES:
        if nome not in ja:
            x.por_elemento(topo, "uses-permission", {"name": nome})
    return x.bytes()


def por(arquivos: dict, motor: Path, sem_trava: bool) -> None:
    """Põe a peça em `arquivos` ({caminho no APK: conteúdo}), o que vai entrar no `motor`."""
    try:
        codigo = CODIGO.read_bytes()
    except OSError as exc:
        raise ErroGerador("O Gerador está sem a peça que abre o jogo ao ligar o aparelho (ligar.dex). "
                          "Baixe o programa de novo.") from exc
    try:
        with zipfile.ZipFile(motor) as zf:
            nomes = set(zf.namelist()) | set(arquivos)
            manifesto = arquivos.get("AndroidManifest.xml") or zf.read("AndroidManifest.xml")
        arquivos["AndroidManifest.xml"] = mudar_manifesto(manifesto, sem_trava)
    except (ErroAxml, KeyError, IndexError, OSError, zipfile.BadZipFile) as exc:
        raise ErroGerador(f"Não consegui colocar no APK a peça que abre o jogo ao ligar o aparelho: {exc}. "
                          "Nada foi gerado.") from None
    numeros = [int(m.group(1) or 1) for m in (re.fullmatch(r"classes(\d*)\.dex", n) for n in nomes) if m]
    arquivos[f"classes{max(numeros) + 1}.dex" if numeros else "classes.dex"] = codigo


def segurar_pedidos(projeto: Path, trava_posta, motor: str = "", sem_trava: bool = False) -> list:
    """Faz os pedidos de permissão do código do jogo passarem pela trava. Devolve os arquivos mexidos.

    Sem a trava, passam por um script só disso (PERMISSAO): ligando sozinho, o jogo também não pergunta nada."""
    projeto, mexidos = Path(projeto), []
    quem = f'preload("res://{PERMISSAO}")' if sem_trava else "Licenca"
    for script in sorted(projeto.rglob("*.gd")):
        nome = script.relative_to(projeto).as_posix()
        if nome == CAMINHO or nome.startswith((".import/", ".godot/")):
            continue
        dados = script.read_bytes()
        if _PEDIDO.search(dados):
            trava_posta.escrever(script, _PEDIDO.sub(f"{quem}.pedir_permissao(".encode(), dados))
            mexidos.append(nome)
    if mexidos and sem_trava:
        modelo = f"Permissao_godot{'3' if motor.startswith('3.') else '4'}.gd"
        try:
            trava_posta.escrever(projeto / PERMISSAO, (pasta_modelos() / modelo).read_bytes())
        except OSError as exc:
            raise ErroGerador(f"O Gerador está sem uma parte dele ({modelo}). Baixe o programa de novo.") from exc
    return mexidos
