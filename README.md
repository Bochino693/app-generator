# Gerador Lazer & Sport

Programa de Windows que monta o jogo de **uma máquina**: o **APK** (TV Box
Android) ou o **EXE** (PC com Windows), já com o serial daquela máquina e
com o código do jogo **criptografado**. Qualquer funcionário autorizado
consegue usar: entra com o login do site, escolhe o jogo e clica em GERAR.

```
 site (lazersport.com.br)                    Gerador (no seu PC)                    GitHub
 ───────────────────────                     ───────────────────                    ──────
 login + permissão  ───────────────────────▶ entra
 gera serial + Nº da máquina ──────────────▶ grava só o HASH do serial no jogo
 chave da criptografia (só em memória) ────▶ liga a criptografia
 link temporário do código ────────────────▶ baixa o commit atual  ◀─────────────── repositório (pode ser privado)
                                             Godot monta APK/EXE, desfaz tudo,
                                             confere o arquivo pronto
 histórico (quem, quando, commit) ◀───────── registra
```

## Baixar

Pelo **painel interno do site**, com o login de superadministrador:
**Licenças das máquinas → Baixar o Gerador (APK e EXE)** (ao lado tem o
**.zip**, com o programa + a conferência SHA-256). Não precisa instalar: é
só abrir.

O download é protegido. O site confere quem está logado e só então busca
o arquivo aqui, na release `app`, com o acesso que só ele tem — o
navegador recebe um link que vale poucos minutos. Não existe link fixo
para repassar, e este repositório pode ficar **privado** sem ninguém
perder o download (veja “Deixar este repositório privado”, abaixo).

Enquanto o repositório estiver aberto, os links diretos da release também
funcionam (para qualquer pessoa, sem login):

- <https://github.com/Bochino693/app-generator/releases/latest/download/GeradorLazerSport.exe>
- <https://github.com/Bochino693/app-generator/releases/latest/download/GeradorLazerSport.zip>

> O Windows pode mostrar “O Windows protegeu o computador” (o programa não
> tem assinatura digital paga). Clique em **Mais informações → Executar assim mesmo**.

## Quem pode usar

**Por enquanto só o superadministrador** (o dono do site) entra no Gerador.
O site também exige isso — uma conta comum recebe um aviso claro e não passa
do login. (A permissão “Pode usar o Gerador de APK” fica pronta para liberar
outros funcionários mais para a frente.)

O **login precisa de internet** (é o site que confere a conta e libera o
serial). Depois de entrar uma vez, o programa **abre offline** mostrando os
dados salvos — veja “Sem internet”, mais abaixo.

## Primeira vez em um PC

**Não tem nada para preparar: é só entrar e clicar em Gerar.** Tudo fica
dentro de `C:\LazerSport\gerador` (nada é instalado no Windows e o Godot que
você usa para editar os jogos não é tocado).

Na primeira vez que um PC monta um jogo o Gerador resolve sozinho, mostrando
o andamento na tela:

1. **Baixa as ferramentas** que faltam — Java 17, Android SDK e o Godot do
   jogo (~1,2 GB no total, uma vez só).
2. **Prepara a criptografia** daquele motor: compila o Godot com uma chave
   derivada da chave-mestra do site (a mestra nunca fica no código). Isso
   leva de **30 a 60 minutos e acontece uma vez só** por motor (Godot 3.6 e
   4.6.1, cada um para APK e EXE) e precisa de ~15 GB livres. Só depois
   disso o serial da máquina é criado — se você cancelar no meio, nenhum
   serial é gasto.

Da segunda vez em diante a montagem leva poucos minutos.

### Adiantar o serviço (opcional): página “Este PC”

- **Ferramentas → “Baixar tudo agora”** baixa de uma vez o que falta.
- **Chaves de criptografia → “Completar as marcadas”** compila as outras
  chaves do conjunto. Cada motor tem um **conjunto de chaves** (padrão 8;
  `tamanho_pool` no `config.json`) e cada máquina usa uma delas — quem
  extrair a chave de uma máquina não abre o código das outras. A primeira
  chave o Gerador prepara sozinho; as demais são compiladas quando uma
  máquina precisar ou quando você adiantar por aqui (deixe rodando numa
  noite). Se um dia a chave-mestra do site mudar, o Gerador percebe e
  compila de novo.
- **Detalhes técnicos** mostra, linha a linha, o que o Gerador está fazendo,
  e **“Pasta de logs”** abre os registros completos.

### Chave única por máquina (mais segurança)

Em **Gerar → Opções avançadas**, ligue **“Chave única desta máquina”**. O
motor do Godot é recompilado **só para aquela máquina**, com uma chave
exclusiva dela (derivada do serial). É o máximo de proteção, mas a montagem
demora bem mais por causa da recompilação. A chave é a mesma toda vez que
você remonta a MESMA máquina, então remontar não recompila de novo.

### Os jogos se atualizam sozinhos

O Gerador **baixa/atualiza sozinho**, em segundo plano, o código de todos os
jogos: ao entrar, a cada reconexão e **de 30 em 30 minutos** enquanto está
aberto. Além disso, **na hora de gerar** ele sempre confere o commit mais
novo daquele jogo — então nunca sai um arquivo desatualizado. O cache é por
commit: o que já está em dia não baixa nada. O cartão no canto de baixo, à
esquerda (“Jogos atualizados”), mostra a última conferência; clicar nele
confere na hora.

## Sem internet

O Gerador foi feito para não quebrar quando a internet cai:

- **Login precisa de internet** (é quando o site confere a conta e libera).
- Depois de entrar uma vez, o programa **abre offline** com os dados salvos
  (conta e lista de jogos). Aparece o aviso “Sem internet” com o botão
  **Tentar reconectar** (ele também tenta sozinho); um tropeço de rede **não
  desloga**.
- **Montar** precisa de internet (registrar o serial da máquina e baixar o
  código). Sem conexão, o Gerador avisa com clareza em vez de falhar no meio.
- O **histórico** deste PC e abrir as pastas dos arquivos já montados
  funcionam offline.
- A tela do programa é toda local: fontes, ícones e imagens vêm de dentro do
  `.exe`, nada é buscado na internet para desenhá-la.

## Dia a dia

Página **Gerar**:

1. **Qual jogo?** — clique na capa do jogo.
2. **Para qual aparelho?** — TV Box (sai um **APK**) ou PC com Windows (sai um **EXE**).
3. **De quem é a máquina?**
   **Máquina nova**: digite o estabelecimento (e uma identificação, se
   quiser, ex.: “Pista 2”). O site cria o serial e o **Nº da máquina**.
   **Já existe**: digite o Nº ou o serial (para montar de novo, por exemplo
   depois de uma atualização do jogo).
4. Clique em **Gerar APK** / **Gerar EXE** e confirme.

A tela mostra cada etapa (este PC, criptografia, serial, código do jogo,
montagem, conferência). No fim aparecem o **Nº da máquina**, o serial (com
botão de copiar) e o botão **Abrir a pasta**. **Escreva o Nº dentro da
máquina.** O arquivo sai em `Documentos\Jogos Lazer Sport` com o nome do
jogo e o Nº (ex.: `GRID-BLAST-N0007.apk`); a pasta pode ser trocada em
**Opções avançadas → Salvar em**.

Antes de entregar o arquivo o Gerador confere se a licença está dentro do
jogo e se o código saiu mesmo criptografado. Se algo deu errado o arquivo
sai como `...REPROVADO.apk` e **não deve ser instalado**.

Se a montagem de uma máquina NOVA falhar depois de o serial ter sido criado,
a tela de erro já oferece **Tentar de novo** com o mesmo Nº — não é criado
outro serial.

As páginas **Máquinas** (todas as máquinas, com busca e o botão de gerar de
novo) e **Histórico** (o que foi montado neste PC) completam o dia a dia.

### APK: atualizar um jogo já instalado

O Android só aceita atualizar um APK assinado pela **mesma chave**. Cada PC
com o Gerador tem a sua chave de assinatura (`ferramentas\assinatura-lazersport.keystore`).
Para atualizar uma TV Box com APK feito em **outro** PC, desinstale o jogo
antigo primeiro. (Para usar sempre a mesma chave em vários PCs, copie a
pasta `ferramentas\assinatura-lazersport.keystore` e o campo
`senha_assinatura` do `config.json` de um PC para o outro.)

## Configuração do site (uma vez, pelo responsável)

No **Render**: painel → o **serviço web** do site → **Environment** →
**Add Environment Variable** (ou no *Environment Group* que o serviço web
usa, se houver um). **Nunca no código.** Salve com **Save, rebuild, and
deploy**. O processo `worker` do Procfile não precisa delas.

| Variável | O que é |
|---|---|
| `GERADOR_CHAVE_CRIPTO` | a chave da criptografia: 64 caracteres de `0-9a-f` |
| `GERADOR_GITHUB_TOKEN` | token *fine-grained* do GitHub, só **Contents: Read-only**, nos repositórios dos jogos **e neste** (`app-generator`) — é com ele que o site busca o código dos jogos e o próprio Gerador |
| `GERADOR_APP_REPO`, `GERADOR_APP_TAG` | (opcionais) de qual repositório e release o site busca o Gerador; o padrão é `Bochino693/app-generator` e `app` |
| `GERADOR_APP_URL` | (opcional) saída de emergência: um endereço fixo de download, sem passar pelo login do painel. Deixe **sem criar** para valer o download protegido |

A tabela nova (`core/migrations/0243_gerador_apk.py`) precisa do
`migrate`. O Build Command do Render não roda migração: use o **Shell** do
serviço web no Render (ou o **Pre-Deploy Command**, se já estiver
configurado com ele):

```bash
python manage.py migrate core
```

Sem Shell no plano do Render? Rode o mesmo comando no seu PC, na pasta do
site, com o `.env` apontando para o Supabase (`SUPABASE_DATABASE_URL`): o
banco é o mesmo do Render.

Com o token configurado os repositórios dos jogos podem (e devem) ser
**privados**: o código só sai por um link temporário que o site gera para
quem está logado com a permissão. O token nunca sai do site.

### Deixar este repositório privado

O download do Gerador só fica protegido de verdade quando este repositório
(`app-generator`) também é privado: enquanto ele for aberto, a release tem
um endereço público. Para fechar sem quebrar nada, nesta ordem:

1. **Dê ao token do site acesso a este repositório.** No GitHub: foto do
   perfil → *Settings* → *Developer settings* → *Personal access tokens* →
   *Fine-grained tokens* → o token do site → em *Repository access*, inclua
   `app-generator` → em *Permissions*, **Contents: Read-only** → salvar.
   (Se o token já vale para “All repositories”, não precisa mexer.)
2. **Feche o repositório:** `app-generator` → *Settings* → *General* → no
   fim da página, *Danger Zone* → *Change repository visibility* → *Private*.
3. **Confira:** no painel interno, **Licenças das máquinas → Baixar o
   Gerador**. Se o token não alcançar o repositório, o painel avisa na hora
   (pede acesso de leitura para o `GERADOR_GITHUB_TOKEN`) em vez de baixar.

Em repositório privado, os minutos das Actions (o build do `.exe` e o
“validar-real”, que rodam em Windows) passam a contar na cota da conta do
GitHub.

## Segurança — o que protege e o que não protege

- O serial **não entra** no jogo: só o hash (SHA-256 com sal novo a cada montagem).
- Com criptografia, os scripts do jogo ficam cifrados com AES-256 dentro do APK/EXE.
- **Cada máquina tem uma chave diferente.** O site guarda só a chave-mestra;
  a chave que cifra cada máquina é **derivada** dela (HMAC) — no modo pool,
  da mestra + um índice; no modo única, da mestra + o serial. A chave-mestra
  nunca sai derivada e nunca fica no código. Quem extrair a chave de uma
  máquina não abre o código das outras.
- A chave-mestra só existe no site e, durante a montagem, na memória do
  Gerador (Godot 4: variável de ambiente; Godot 3: no `export_presets.cfg` só
  enquanto o Godot roda — o arquivo original volta no fim, mesmo se der erro).
- **Limite honesto:** a chave precisa estar dentro do motor do jogo para ele
  conseguir abrir os próprios scripts. Um especialista em engenharia reversa,
  com tempo, consegue extraí-la do binário. A criptografia sobe muito a
  barreira (copiar o APK de uma máquina para outra não funciona, e ler o
  código deixa de ser trivial), mas não é impossível de quebrar.

## Problemas comuns

| Mensagem | O que fazer |
|---|---|
| “…não conseguiu usar o vídeo deste PC (precisa de OpenGL)” | O Godot 3.6 precisa de vídeo de verdade para montar. Abra o Gerador direto no PC (sem Área de Trabalho Remota nem máquina virtual) ou atualize o driver de vídeo |
| “NÃO tem a trava de licença” | Esse jogo/commit ainda não tem o `autoload/Licenca.gd` + `licenca_local.gd` |
| Aviso de que o site está sem o token do GitHub | Configure `GERADOR_GITHUB_TOKEN` no site (veja acima) |
| “A compilação do Godot falhou” / “O Gradle falhou…” | A mensagem já traz o motivo; o registro completo fica em `C:\LazerSport\gerador\logs\` (o nome do arquivo aparece no erro). Falta de espaço em disco é a causa mais comum |
| “O Gerador não conseguiu abrir” | Os detalhes ficam em `C:\LazerSport\gerador\logs\erro-ao-abrir.log`. O programa usa o Microsoft Edge/WebView2, que já vem no Windows 10 e 11 |
| O programa pede versão nova | Baixe de novo pelos links de “Baixar” |

## Para quem mexe no código

```bash
python -m unittest discover -s tests -v
```

Os testes usam um site, um Godot, um SCons e um Gradle de mentira
(`tests/godot_falso.py`) e montam APK e EXE de Godot 3.6 e 4.6.1 de ponta a
ponta; também cobrem o núcleo do programa e o servidor local. Só biblioteca
padrão do Python (3.10+).

**Como o programa é feito** (pasta `lsgerador/`):

- `nucleo.py` — faz o trabalho (login, sincronia, gerar, compilar), sem tela.
- `servidor.py` — um servidor **local** (`127.0.0.1`, porta sorteada) que
  liga a tela ao núcleo. Só a janela do próprio Gerador fala com ele: o
  endereço de entrada vale uma vez só e entrega um cookie de sessão.
- `web/` — a tela (HTML/CSS/JS, com as fontes e imagens junto).
- `janela.py` — mostra a tela numa janela própria (WebView2; se não houver,
  o Edge em modo aplicativo).

**Ver a tela sem site e sem gerar nada** (dados de exemplo):

```bash
python GeradorLazerSport.py --demo --janela=navegador
```

**Build.** O `.exe` (e um `.zip` com ele) é montado pelo GitHub Actions
(`.github/workflows/build.yml`) a cada push na `main` e publicado na release
`app`, marcada como *latest* — por isso os links de “Baixar” acima sempre
pegam a versão mais nova. Antes de publicar, o próprio workflow **abre o
`.exe`** (janela nativa e modo Edge) e confere que a tela carrega. Para
montar na mão (no Windows):

```bash
pip install "pyinstaller>=6.10,<7" "pywebview>=5.4,<7"
pyinstaller --onefile --windowed --name GeradorLazerSport --icon assets/icone.ico --add-data "lsgerador/web;lsgerador/web" GeradorLazerSport.py
```

**Validação real.** O workflow `validar-real.yml` (rodado à mão, em
*Actions*) compila o motor do Godot de verdade num Windows do GitHub, monta
um mini-jogo criptografado e confere o resultado — para os quatro alvos
(Godot 3.6 e 4.6.1 × APK e EXE). Use depois de mexer em `compilar.py`.

Mudou algo que quebra a conversa com o site? Suba a `VERSAO` em
`lsgerador/__init__.py` e o `VERSAO_MINIMA_APP` em `core/api/gerador_views.py`:
quem estiver com o Gerador antigo é avisado para baixar o novo.
