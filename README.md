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

Direto da última versão publicada aqui no GitHub (não precisa instalar: é só abrir):

- **Programa:** <https://github.com/Bochino693/app-generator/releases/latest/download/GeradorLazerSport.exe>
- **Ou em .zip** (com o programa + a conferência SHA-256): <https://github.com/Bochino693/app-generator/releases/latest/download/GeradorLazerSport.zip>

No painel interno do site também tem o botão **“Baixar o Gerador (APK e EXE)”**,
que aponta para o mesmo lugar.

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

Tudo fica dentro de `C:\LazerSport\gerador` (nada é instalado no Windows e
o Godot que você usa para editar os jogos não é tocado).

1. **Aba “Preparar este PC” → “Preparar para montar”** — baixa Java 17,
   Android SDK e os editores Godot 3.6 e 4.6.1 (~1,2 GB, uma vez só).
2. **“Compilar o pool marcado”** — compila um **conjunto** de motores do
   Godot, cada um com uma **chave diferente** (todas derivadas da
   chave-mestra do site; a mestra nunca fica no código). No dia a dia cada
   máquina usa uma dessas chaves, então quem extrair a chave de uma máquina
   não abre o código das outras — e a montagem é **instantânea**. São 4
   itens (Godot 3.6 e 4.6.1, cada um para APK e EXE); cada motor leva de 20
   min a 1 h e precisa de ~15 GB livres. O que já estiver pronto é pulado.
   Se só for montar APK, marque só os dois de Android.

A quantidade de chaves do pool fica em `config.json` (`tamanho_pool`,
padrão 8). Se um dia a chave-mestra do site mudar, o Gerador avisa e é só
compilar o pool de novo.

### Chave única por máquina (mais segurança)

Na aba **Gerar**, em “Chave de criptografia”, dá para trocar de **Rápida
(pool)** para **Única (recompila)**. Nesse modo o motor do Godot é
recompilado **só para aquela máquina**, com uma chave exclusiva dela
(derivada do serial). É o máximo de proteção (cada máquina tem a sua
chave), mas cada montagem leva alguns minutos a mais por causa da
recompilação. A chave é a mesma toda vez que você remonta a MESMA máquina,
então remontar não recompila de novo.

### Os jogos vêm sincronizados

Ao entrar (e a cada reconexão), o Gerador **baixa/atualiza sozinho**, em
segundo plano, o código de todos os jogos — assim eles **nunca ficam
desatualizados** e um PC novo já tem tudo na mão para montar. O cache é por
commit: o que já está atualizado não baixa nada. Dá para forçar na hora em
**Preparar este PC → “Sincronizar jogos agora”**.

## Sem internet

O Gerador foi feito para não quebrar quando a internet cai:

- **Login precisa de internet** (é quando o site confere a conta e libera).
- Depois de entrar uma vez, o programa **abre offline** com os dados salvos
  (conta e lista de jogos). Aparece uma faixa “Sem internet” com um botão
  **Tentar reconectar**; um tropeço de rede **não desloga**.
- **Montar** precisa de internet (registrar o serial da máquina e baixar o
  código). Sem conexão, o Gerador avisa com clareza em vez de falhar no meio.
- O **histórico** deste PC e abrir as pastas dos arquivos já montados
  funcionam offline.

## Dia a dia

Aba **Gerar**:

1. Escolha o **jogo** e a **versão**: `[APK]` é para TV Box, `[EXE]` é para PC com Windows.
2. **Máquina NOVA**: digite o estabelecimento (e um apelido, se quiser). O site
   cria o serial e o **Nº da máquina**.
   **Máquina que JÁ EXISTE**: digite o serial ou o Nº (para montar de novo,
   por exemplo depois de uma atualização do jogo).
3. Clique em **GERAR APK** / **GERAR EXE**.

O arquivo sai em `Documentos\Jogos Lazer Sport` com o nome do jogo e o Nº
(ex.: `GRID-BLAST-N0007.apk`). **Escreva o Nº dentro da máquina.**

Antes de entregar o arquivo o Gerador confere se a licença está dentro do
jogo e se o código saiu mesmo criptografado. Se algo deu errado o arquivo
sai como `...REPROVADO.apk` e **não deve ser instalado**.

Se a montagem de uma máquina NOVA falhar, o serial já foi criado: tente de
novo com “Máquina que já existe” e o Nº mostrado, para não criar outro.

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
| `GERADOR_GITHUB_TOKEN` | token *fine-grained* do GitHub, só **Contents: Read-only** nos repositórios dos jogos |
| `GERADOR_APP_URL` | (opcional) link de download do Gerador; o padrão é a release `gerador` deste repositório |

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
| “Falta preparar este PC” | Aba Preparar este PC → Preparar para montar |
| “Falta compilar o pool…” | Aba Preparar este PC → marque o item e compile o pool |
| “…ou a chave do site mudou” | A chave-mestra do site mudou: compile o pool de novo |
| “NÃO tem a trava de licença” | Esse jogo/commit ainda não tem o `autoload/Licenca.gd` + `licenca_local.gd` |
| “O site não tem o token do GitHub” | Configure `GERADOR_GITHUB_TOKEN` no site |
| A compilação falhou | Veja o arquivo em `C:\LazerSport\gerador\logs\` (o nome aparece no erro) |

## Para quem mexe no código

```bash
python -m unittest discover -s tests -v
```

Os testes usam um site e um Godot de mentira (`tests/godot_falso.py`) e
montam APK e EXE de Godot 3.6 e 4.6.1 de ponta a ponta. Só biblioteca padrão
do Python (3.10+). (O `test_gui.py` só roda onde há Tkinter e tela — no
Windows do GitHub Actions roda; num servidor Linux sem tela ele pula.)

O `.exe` (e um `.zip` com ele) é montado pelo GitHub Actions
(`.github/workflows/build.yml`) a cada push na `main` e publicado na release
`app`, marcada como *latest* — por isso os links de “Baixar” acima sempre
pegam a versão mais nova. Para montar na mão (no Windows):

```bash
pip install "pyinstaller>=6.10,<7"
pyinstaller --onefile --windowed --name GeradorLazerSport GeradorLazerSport.py
```

Mudou algo que quebra a conversa com o site? Suba a `VERSAO` em
`lsgerador/__init__.py` e o `VERSAO_MINIMA_APP` em `core/api/gerador_views.py`:
quem estiver com o Gerador antigo é avisado para baixar o novo.
