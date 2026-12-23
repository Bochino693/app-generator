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

> Na primeira abertura depois de baixar, o Windows pode perguntar se é para executar (o programa não
> tem assinatura digital paga). Clique em **Executar** ou, em “O Windows protegeu o computador”, em
> **Mais informações → Executar assim mesmo**. É uma vez só: da 2.2.1 em diante o Gerador tira do
> próprio arquivo a marca “veio da internet”, que fazia o Windows perguntar a cada abertura. A versão
> que ele mesmo baixa ao se atualizar já vem sem a marca.

**Baixar é só na primeira vez.** Da versão 2.1.0 em diante o Gerador se
atualiza sozinho (veja “O Gerador se atualiza sozinho”, abaixo). Quem ainda
tem a 2.0.1 baixa a nova por aqui uma última vez.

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
2. **Prepara a criptografia** daquele motor: **baixa o motor do Godot já
   pronto** (um arquivo por motor — Godot 3.6 e 4.6.1, cada um para APK e
   EXE —, uma vez só por PC, com a barra de download na tela) e escreve
   nele a chave desta máquina, o que leva segundos. A chave é derivada da
   chave-mestra do site (a mestra nunca fica no código). Só depois disso o
   serial da máquina é criado — se você cancelar no meio, nenhum serial é
   gasto.

Com tudo instalado, a montagem leva **segundos**: na medição da 2.1.9, num
Windows do GitHub, os EXEs saíram em 6 a 15 s e os APKs em 10 a 31 s, com ou
sem a trava do serial (na primeira vez de cada PC, de 20 segundos a 2
minutos; o Strike Kids para TV Box, com 110 imagens grandes para converter,
7 a 10 minutos, uma vez só). O que já foi convertido fica guardado:

- as **imagens e os sons** de cada jogo (código novo no GitHub só converte o
  que mudou);
- o **código Android** das peças e do quiosque (`ferramentas\convertidos`),
  enquanto o jogo, a biblioteca e a ferramenta forem os mesmos.

Enquanto gera, a tela mostra o que está sendo feito naquele instante, os MB
que já chegaram e há quanto tempo foi a última novidade. **Nada espera para
sempre**: download que para de receber é refeito, e programa que trava (sem
escrever nada e sem usar o processador por 6 minutos) é fechado, com o
motivo na tela.

**O antivírus não estraga a montagem.** O do Windows abre todo arquivo que
acaba de ser gravado, e às vezes o Godot perdia o APK por isso (“Safe save
failed… paranoid antivirus”, no log dele). O Gerador espera o arquivo soltar
e monta de novo sozinho; só se ele não soltar em quatro tentativas a tela
pede para pôr a pasta do Gerador nas exclusões do antivírus.

> **Até a 2.1.8 o GERAR podia ficar “pensando” sem terminar.** Ele esperava,
> calado, o download automático de outro jogo; convertia de novo todas as
> imagens de um jogo grande na qualidade máxima (o Strike Kids passava de
> meia hora, sem avanço na tela); e três jogos eram recusados pelo Godot por
> causa do preset (Super Boxing, Swish Arena e Craque de Botão). Da 2.1.9 em
> diante o jogo pedido passa na frente, a conversão mostra o avanço e só
> refaz o que falta, e o preset é arrumado na hora de montar.

> **Até a 2.1.5 este passo compilava o Godot inteiro no PC** — de 30
> minutos a mais de 1 hora na primeira vez de cada motor, ~15 GB de disco e
> a tela parada em “carregando”. Da 2.1.6 em diante o motor é compilado uma
> vez só, nas Actions deste repositório, e o Gerador baixa o arquivo pronto
> (veja “Motor pronto”, em “Para quem mexe no código”). Compilar no PC
> virou **plano B**: só acontece se o motor pronto não puder ser baixado
> (por exemplo, não está publicado para aquela combinação), e a tela avisa
> antes que vai demorar.

### Adiantar o serviço (opcional): página “Este PC”

- **Ferramentas → “Baixar tudo agora”** baixa de uma vez o que falta.
- **Chaves de criptografia → “Completar as marcadas”** prepara as outras
  chaves do conjunto. Cada motor tem um **conjunto de chaves** (padrão 8;
  `tamanho_pool` no `config.json`) e cada máquina usa a dela — quem
  extrair a chave de uma máquina não abre o código das outras. O Gerador
  prepara sozinho a chave de que a máquina precisa (com o motor pronto,
  segundos); por aqui dá para adiantar as demais. Se um dia a chave-mestra
  do site mudar, o Gerador percebe e prepara de novo.
- **Detalhes técnicos** mostra, linha a linha, o que o Gerador está fazendo,
  e **“Pasta de logs”** abre os registros completos.

### Chave única por máquina (mais segurança)

Em **Gerar → Opções avançadas**, ligue **“Chave única desta máquina”**. O
motor do Godot sai **só para aquela máquina**, com uma chave exclusiva dela
(derivada do serial). É o máximo de proteção. Com o motor pronto custa os
mesmos segundos de qualquer outra chave (até a 2.1.5 era uma recompilação
inteira). A chave é a mesma toda vez que você remonta a MESMA máquina.

### Gerar sem a trava do serial (só para demonstração)

**O padrão é sempre COM a trava.** Em **Gerar → Opções avançadas** existe a
caixa **“Gerar sem a trava do serial”**, que nasce **desligada**. Ligada, o
arquivo abre em **qualquer aparelho**, sem pedir serial, e pode ser copiado —
serve para mostrar um jogo, nunca para máquina de cliente. Por isso:

- ela **não é preferência**: não fica guardada, volta a ficar desligada
  depois de cada montagem, ao trocar de jogo ou de aparelho e toda vez que o
  Gerador abre;
- antes de gerar o Gerador **pergunta** (“Gerar SEM a trava do serial?”); o
  botão de confirmar é vermelho, quem nasce escolhido é o “Cancelar” e o
  Enter solto não confirma. “Tentar de novo” pergunta outra vez;
- **nenhuma máquina e nenhum serial** são criados no site, e nada vai para o
  histórico de máquinas dele. No **Histórico** deste PC a linha aparece como
  “Sem trava”;
- o arquivo sai com **SEM-TRAVA** no nome (ex.: `SKY-KIDS-TVBOX-SEM-TRAVA.apk`)
  e a tela do resultado diz o mesmo em letras grandes;
- a **criptografia é obrigatória** nesse modo (o código não sai aberto) e a
  “chave única” não se aplica (não há serial): vale a primeira chave do
  pool deste PC;
- a conferência do arquivo continua valendo, ao contrário na parte da trava:
  se sobrar **qualquer pedaço** dela dentro do arquivo (o jogo pediria um
  serial que não existe), ele sai `...REPROVADO`.

Só existe pelo Gerador, e o Gerador só abre para quem entra com a conta de
administrador do site. O modelo da trava continua sem atalho nenhum: “sem
trava” é **não pôr** a trava — não é uma trava que se desliga.

### Os jogos se atualizam sozinhos

O Gerador **baixa/atualiza sozinho**, em segundo plano, o código de todos os
jogos: ao entrar, a cada reconexão e **de 30 em 30 minutos** enquanto está
aberto. Além disso, **na hora de gerar** ele sempre confere o commit mais
novo daquele jogo — então nunca sai um arquivo desatualizado. O cache é por
commit: o que já está em dia não baixa nada. O cartão no canto de baixo, à
esquerda (“Jogos atualizados”), mostra a última conferência; clicar nele
confere na hora.

### Jogo novo entra sozinho

Não precisa mexer no Gerador (nem no site) para lançar um jogo. O site olha
os repositórios do GitHub da conta da empresa e todo repositório que for um
**projeto Godot** (`project.godot` na raiz) aparece no Gerador sozinho, com
o nome que está no próprio projeto. O Gerador coloca a trava de licença na
hora de montar e usa o preset de exportação que o jogo traz (é nele que
estão o ícone e o nome de pacote do Android); se o jogo não traz preset, o
Gerador cria um. O repositório do jogo não precisa trazer nada disso pronto.

No painel interno, em **Licenças das máquinas → Jogos que entraram sozinhos
pelo GitHub**, dá para procurar na hora, trocar o nome que aparece e
**ocultar** um repositório que não é jogo de máquina.

### Todo jogo com foto

Cada cartão da tela de jogos mostra a **foto do jogo**. Os jogos mais
antigos trazem a capa dentro do programa; **jogo que entra depois — sozinho,
pelo GitHub — mostra a arte que está no próprio repositório dele**, sem
versão nova do Gerador e sem mexer no site. A foto sai do código que o
Gerador já baixou (funciona sem internet) e acompanha o GitHub: trocou a
arte lá, troca aqui na conferência seguinte.

Qual imagem vira a foto, olhando a pasta do projeto (onde está o
`project.godot`), nesta ordem:

1. `capa_gerador.png` — para escolher à mão a foto que aparece no Gerador;
2. uma capa **quadrada** (`capa.png`, `vitrine.png`, `cover.png`…);
3. o **ícone do projeto** (o que está em *Projeto → Configurações →
   Aplicativo → Ícone* no Godot) — a arte quadrada com o nome do jogo;
4. uma capa larga (a tela mostra o meio dela).

Vale PNG, WebP, JPG e SVG, na raiz do projeto ou numa pasta de arte
(`arte/`, `imagens/`, `assets/`…). O cartão é quadrado, por isso a arte
quadrada vem antes da capa larga. O ícone padrão do Godot e imagem miúda
(menos de 96 px) não contam como foto. **Se um jogo chegar sem nenhuma
imagem que sirva**, ele aparece com as iniciais e a página **Este PC**, em
*Detalhes técnicos*, diz qual jogo é e o que pôr no repositório — a foto
aparece sozinha na conferência seguinte.

### Diagramas de montagem

A página **Diagramas** mostra a eletrônica de cada jogo: os desenhos de
ligação, o mapa de pinos de cada placa (tirado do próprio programa `.ino`)
e a função de cada borne da placa Zero Delay. A montagem vem separada em
**módulos** — por exemplo, nos boliches: *máquina sempre livre* (só a placa
Zero Delay) e *máquina de crédito* (Arduino com moedeiro e cancela). Tudo
sai do código que o Gerador já baixou: funciona sem internet e é sempre o
diagrama do código que vai ser montado. Onde o jogo ainda não tem desenho, o
Gerador desenha a prancha no mesmo padrão, só com o que está no código.

Jogo que aceita **duas placas** (os jogos Kids: **Raspberry Pi Pico** ou
**Zero Delay**) mostra cada montagem num bloco com o nome da placa. Da Pico
o Gerador lê o programa (`code.py` do CircuitPython ou `main.py` do
MicroPython) e mostra cada fio: o pino **GP**, o número do pino na placa e
como liga (por exemplo *GP15 · pino 20 · fecha no GND*), a biblioteca que
vai na pasta `lib` e o que copiar junto (`boot.py`). As **instruções de
montagem** do jogo (`MONTAGEM.md`, ou um `.txt`/`.md` de ligação) abrem
**dentro do Gerador**, com as tabelas e os desenhos, sem depender de
programa nenhum do Windows.

O **código de cada placa** também abre dentro do Gerador: no cartão do
programa (o `.ino` do Arduino ou do ESP32, o `code.py` da Pico), o botão
**Ver o código** mostra o programa inteiro, com as linhas numeradas e as
cores de editor. **Copiar o código** leva o texto do arquivo, letra por
letra, para colar na IDE do Arduino; **Mostrar na pasta** abre a pasta do
programa (a IDE abre o `.ino` direto dali; da Pico, é de onde se copia para
o drive da placa). O que vai para a placa junto aparece em abas: o
`boot.py` da Pico e os `.h`/`.cpp` da pasta do sketch. Os programas de
teste de bancada ficam na mesma página, recolhidos. É sempre o código do
jogo que o Gerador baixou: quando o jogo muda no GitHub, o programa da
placa que aparece aqui muda junto.

### Peças Android dos jogos: Arduino pelo USB, câmera

Alguns jogos trazem código Android próprio — é ele que fala com o Arduino
pelo USB, usa a câmera ou liga o jogo junto com o aparelho. O Gerador acha
essas peças no código do jogo e **põe tudo no APK sozinho**; não há nada
para marcar. No fim, a conferência diz *“As peças Android estão no APK”*,
e um APK que saísse sem alguma delas não é entregue.

| Jogo | O que entra no APK |
|---|---|
| Super Boxing | Arduino pelo USB, câmera USB, ligar com o aparelho, tela cheia |
| Swish Arena | Arduino pelo USB, tela cheia |
| Slam Arena, Strike Kids, Dragon Bowling | as peças prontas que o jogo guarda em `android/modelo_android` |
| Lazer Shot | câmera e a seta do mouse escondida |
| Gol Flash Arena | Arduino pelo USB (addon do Godot 4) |

Jogo novo que traga peças do mesmo jeito (plugin `.gdap` ligado no preset,
addon do Godot 4 ligado no projeto ou `extras.zip`) entra sem precisar de
versão nova do Gerador. As bibliotecas do Android que elas usam são
baixadas uma vez por PC. (Até a 2.1.8 o APK saía sem essas peças: o jogo
abria, mas não falava com o Arduino.)

### Com ou sem criptografia

**Criptografar o jogo** vem ligado. Desligado, o jogo sai com a mesma trava do
serial e o mesmo motor protegido, mas o código dele pode ser lido por quem abrir
o arquivo: a tela avisa e pede confirmação. Não precisa instalar nada a mais no
PC. **Sem o serial a criptografia é obrigatória**, senão o jogo sairia sem
proteção nenhuma.

### Todo jogo abre ao ligar o aparelho, e só pergunta depois do ativador

Ligou a TV Box na tomada, o jogo abre — **em todos os APKs**, sem escolher
nada na tela do Gerador (da 2.2.0 em diante). O jogo que já trazia isso no
código dele continua do jeito dele, e a peça do Gerador vai junto como segunda
garantia; nos outros é ela que abre.

Na máquina, na primeira vez:

1. Instale e abra o jogo. A tela é só a da **ativação**: o Android não
   pergunta nada antes do serial.
2. Digite o serial. **Agora** o Android faz as perguntas daquele jogo: a
   câmera, o Arduino no USB...
3. Do **Android 10 em diante** ele abre também a página **“Sobrepor a outros
   apps”**: permita e aperte **VOLTAR**. Do Android 11 em diante ela abre na
   lista de aplicativos: toque no nome do jogo (o aviso na tela diz qual),
   ligue a chave e volte. Sem isso o Android não deixa nenhum aplicativo abrir
   sozinho ao ligar. Até o Android 9 essa página não existe e não aparece.

Pronto: da próxima vez que o aparelho ligar, o jogo abre direto.

- A página do “Sobrepor” só é aberta com alguém na frente da máquina: com o
  jogo parado na frente há 8 segundos, e só no primeiro minuto e meio depois da
  ativação (ou de abrir). Passado isso ela não aparece: pode haver alguém
  jogando. Também não aparece com o aparelho acabando de ligar, nem se o jogo já
  é a tela inicial (o quiosque), que abre sem precisar dela.
- Se ninguém permitir, ela volta nas duas vezes seguintes em que o jogo for
  aberto à mão e depois não insiste mais: aí é em *Configurações → Apps →
  (o jogo) → Sobrepor a outros apps*.
- No **Android 14** (e, por garantia, nos mais novos), depois de permitir,
  desligue a primeira vez **pelo menu do Android**, e só depois pela tomada. Esse
  Android demora a gravar a permissão: puxando a tomada antes, ele a esquece, e o
  jogo pede de novo quando for aberto. No 11 ela é gravada na hora.
- O jogo precisa ter sido **aberto uma vez** depois de instalado: antes disso
  o Android não avisa o aplicativo que o aparelho ligou.
- Nada aparece por cima do jogo: nenhum aviso, janela ou botão.
- **Ligando sozinho, o jogo não pergunta nada.** Se a câmera ou as fotos foram
  negadas, o Android não volta a perguntar a cada ligada. Para permitir depois,
  abra o jogo à mão com o aparelho ligado há mais de 3 minutos, ou vá em
  *Configurações → Apps → (o jogo) → Permissões*.
- O Dragon Bowling, o Strike Kids e o Swish Arena se oferecem também como
  **tela inicial** do Android, e os dois primeiros têm a própria instalação
  guiada. Isso é do jogo e continua como o jogo faz, só que **depois do
  ativador**. Vale a pena escolher o jogo (**Sempre**): a caixa liga direto
  nele. Até o Android 9 o Dragon Bowling ainda abre a página da tela inicial
  uns 20 segundos depois de ligar, às vezes mesmo já escolhido; sem ninguém
  ali, ela sai sozinha em poucos segundos e o jogo continua.
- **DEVOLVER A TV**, no menu do operador desses jogos, continua valendo: aí nada
  abre o jogo sozinho.
- APK gerado **sem a trava** também abre sozinho; nele as perguntas vêm logo
  que o jogo abre.
- Caixa com um gerenciador de inicialização próprio pode ter a sua lista de
  “iniciar com o sistema”: se houver, deixe o jogo permitido nela também.
- APK gerado antes da 2.2.0 não tem isto: **gere de novo**.

### Modo quiosque: a TV Box abre direto no jogo

Os jogos da linha Kids têm, nas configurações do operador, a opção
**QUIOSQUE (TV BOX)**: com ela ligada o jogo vira a **tela inicial** da
caixa — abre sozinho quando ela liga, a tecla Home volta para o jogo e o
Voltar não fecha. Para isso o APK precisa de uma peça Android que a
exportação do Godot não coloca. **O Gerador coloca sozinho**: quando o código
do jogo pede o quiosque, o APK já sai com ele. Não há nada para marcar na
tela; a conferência no fim da montagem diz *“Modo quiosque dentro do APK”*.

Na TV Box, depois de instalar:

1. Abra o jogo uma vez pela lista de apps (e ative o serial, como sempre).
   O quiosque vem ligado de fábrica nas configurações do jogo.
2. Escolha o jogo como tela inicial:
   - **Android até o 9** (as TV Box mais comuns): aperte a tecla **Home** —
     a caixa pergunta qual tela inicial usar → escolha o jogo → **Sempre**.
   - **Android 10 ou mais novo**: a tecla Home não pergunta. Entre nas
     configurações do jogo e saia com QUIOSQUE em **SIM** (o jogo abre a
     pergunta do Android), ou escolha nas configurações do aparelho, em
     *Apps → Apps padrão → App de início*.
3. Pronto: ao ligar a caixa, o jogo abre sozinho; a tecla Home volta para o
   jogo que já está aberto (não reinicia a partida) e o Voltar não fecha.

Para a caixa voltar ao normal: configurações do jogo → **QUIOSQUE → NÃO**.

O que mais vale saber:

- **Antes de o jogo ser aberto pela primeira vez, nada muda na caixa.** Ele
  só se oferece como tela inicial depois de aberto com o quiosque ligado.
- **Ao ligar o aparelho.** O Android às vezes fecha a tela do jogo no meio
  da abertura e abre de novo. Com o motor ainda subindo, a desmontagem do
  Godot caía — e, quando cai o app que é a tela inicial, o Android esquece a
  escolha e volta a perguntar qual usar. O complemento encerra o jogo limpo
  antes disso, e ele abre de novo sozinho.
- **Saída de emergência.** Se o jogo cair logo ao abrir cinco vezes
  seguidas, o quiosque se desliga sozinho e a caixa volta para a tela de
  fábrica — ela não fica presa. Abrindo o jogo de novo, ele volta a se
  oferecer.
- **Android TV “de fábrica”** (as caixas com a tela inicial da Google) não
  deixa nenhum app trocar a tela inicial. Nelas o jogo aparece na lista de
  apps de TV; ao ligar, quem o abre é a peça da seção anterior. Nas TV Box
  comuns (com o Android “de tablet”) a escolha funciona.
- O passo é feito depois da exportação, e o Gerador **assina o APK de novo
  com a mesma chave** dele: a regra para atualizar um jogo já instalado
  continua a de sempre (veja “APK: atualizar um jogo já instalado”).
- Só em jogo do **Godot 3**. Jogo do Godot 4 que pedir o quiosque sai sem
  ele, com aviso.
- Se faltar no PC alguma ferramenta do Android para esse passo, o Gerador
  avisa **antes de criar o serial** e não gera nada (abra **Este PC** para
  ele baixar o que falta). Se o passo falhar no meio, nenhum APK é entregue.

### O Gerador se atualiza sozinho

A versão aparece ao lado do nome, no canto de cima, e na página **Este PC**.
Quando sai uma versão nova, o Gerador:

1. **avisa** (uma faixa no alto da tela e o cartão da versão em “Este PC”);
2. **baixa sozinho**, em segundo plano, pelo site — com o mesmo login, sem
   link para copiar — e confere o arquivo (tamanho, SHA-256 e a versão
   gravada dentro do `.exe`);
3. **troca e reabre**: ao entrar, se nada estiver sendo montado, a troca é
   automática; no meio do trabalho ele espera você clicar em **Reiniciar e
   atualizar** (ou troca na próxima vez que o programa for aberto).

O Gerador confere a versão ao entrar e, aberto o dia todo, de meia em meia
hora. O botão **Conferir agora** (página “Este PC”) pergunta **na hora**: o
site não responde de memória, consulta de novo qual versão está publicada
antes de responder. (Até a 2.1.2 o botão aceitava a resposta que o site
lembrava, e uma versão recém-publicada podia levar até dez minutos para
aparecer.)

O arquivo continua no mesmo lugar e com o mesmo nome (o atalho não muda), e
os jogos baixados, as ferramentas e o login ficam como estavam. Na troca, o
Gerador espera a versão nova dizer que abriu — **até três minutos**, porque
na primeira vez o Windows (ou o antivírus) confere o programa novo antes de
deixá-lo abrir; a tela avisa que pode levar um ou dois minutos. (Até a
2.1.7 a espera era de 45 segundos, e num PC lento a troca era desfeita à
toa.) Se a versão nova não abrir naquele PC, o Gerador **desfaz a troca**,
continua na versão que já funcionava e diz o motivo (*ela fechou sozinha
antes de abrir*, *ela não respondeu em 3 min* ou *o Windows não deixou
abrir*). Depois de duas tentativas ele para de insistir sozinho e mostra
**Tentar de novo**.

**Nenhum botão de atualizar abre o navegador** (da 2.2.1 em diante): a versão
nova entra no lugar do programa que está aberto e o arquivo baixado para a
troca é apagado. Não aparece outro Gerador na pasta Downloads.

A partir da 2.1.8 o programa abre mais leve: saiu de dentro do `.exe` uma
biblioteca de janelas (Tcl/Tk) que só servia de reserva para escolher uma
pasta e fazia cada abertura desempacotar mais de mil arquivos. Agora são
pouco mais de cem, o arquivo ficou com 13,8 MB (eram 16,7) e a caixa de
escolher pasta de reserva é a do próprio Windows.

Para funcionar, o programa precisa poder gravar na pasta onde está (Área de
Trabalho, Documentos e Downloads funcionam; “Arquivos de Programas” não).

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

A tela mostra cada etapa (este PC, criptografia, código do jogo, serial,
montagem, conferência). O código é baixado e olhado **antes** de criar o
serial: se o download falhar, ou o código tiver algo que impede a montagem,
nenhuma máquina fica criada à toa no site. No fim aparecem o **Nº da máquina**, o serial (com
botão de copiar) e o botão **Abrir a pasta**. **Escreva o Nº dentro da
máquina.** O arquivo sai em `Documentos\Jogos Lazer Sport` com o nome do
jogo e o Nº (ex.: `GRID-BLAST-N0007.apk`); a pasta pode ser trocada em
**Opções avançadas → Salvar em**.

Antes de entregar o arquivo o Gerador confere se a licença e a **trava de
licença** estão dentro do jogo (e se a trava está registrada para abrir
junto com ele), se **todos os scripts** do jogo saíram mesmo criptografados
(não só os da licença), se o **motor do jogo carrega a chave desta
máquina** (sem ela o jogo nem abre) e se o motor é o **blindado** (veja
“Segurança”). Se algo deu errado o arquivo sai como `...REPROVADO.apk` e
**não deve ser instalado**.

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
| `GERADOR_GITHUB_DONOS` | (opcional) de quais contas do GitHub o site procura jogos novos; o padrão é `Bochino693`. Vazio desliga a procura |
| `GERADOR_GITHUB_IGNORAR` | (opcional) repositórios que nunca devem virar jogo, separados por vírgula |

As tabelas do Gerador (`core/migrations/0243_gerador_apk.py` e seguintes)
entram sozinhas: o site aplica as migrações que faltarem ao subir no Render
(`gunicorn.conf.py`, `on_starting`). Não precisa rodar nada à mão.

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

Os **motores prontos** do Godot (release `motores` deste repositório) seguem
a mesma regra: com o repositório fechado o Gerador os baixa pelo link
temporário que o site dá (com o mesmo token). Se o token não alcançar o
repositório, o Gerador não acha o motor pronto e volta a **compilar no PC**
(funciona, mas demora) — por isso o passo 1 vem antes do 2.

Em repositório privado, os minutos das Actions (o build do `.exe` e o
“validar-real”, que rodam em Windows) passam a contar na cota da conta do
GitHub.

## Segurança — o que protege e o que não protege

- **O padrão é com serial, sempre.** Toda montagem cria (ou busca) a licença
  da máquina no site e grava o hash dela no jogo. Sair sem a trava só
  acontece pela opção avançada **“Gerar sem a trava do serial”** (acima):
  desligada por padrão, nunca guardada, pedida e confirmada a cada vez, e
  com o arquivo marcado SEM-TRAVA. Um arquivo assim **não tem proteção
  contra cópia** — quem o recebe instala onde quiser. É decisão de quem
  gera; o Gerador só garante que ninguém faça isso sem querer.
- **A trava de licença é sempre a do Gerador** (`lsgerador/modelos/`), a
  mesma em todos os jogos. A cópia que alguns repositórios trazem em
  `autoload/Licenca.gd` não é usada na montagem: o Gerador põe a dele no
  lugar e devolve a do repositório no fim. Assim um atalho escrito no
  repositório do jogo (já houve: uma marca de exportação que abria sem
  serial) não chega à máquina. A trava padrão **não tem atalho nenhum** —
  nem “modo editor”.
- **O arquivo pronto só passa se a trava está dentro dele**: o Gerador abre
  o APK/EXE montado e confere o script da trava e o registro dela. O
  registro é **lido** nas configurações do jogo exportado (`project.binary`):
  tem que ser exatamente o autoload “Licenca” apontando para
  `autoload/Licenca.gd`, e sem **desvio** nenhum (`Licenca.standalone=...`,
  que no Godot 3 trocaria o registro no jogo exportado). O que o repositório
  do jogo disser sobre a “Licenca” na seção `[autoload]` — registro em outra
  posição, desvios — sai na montagem; fica uma linha só, a do Gerador, na
  frente de todos os outros autoloads. No Godot 4 o Gerador decifra o índice
  do pacote com a chave da máquina — o que também prova que o pacote abre
  com ela.
- **O motor é blindado.** O motor do Godot que vai dentro do jogo é
  compilado pelo Gerador, e a partir da 2.1.1 ele é compilado **sem as
  portas que tiravam a trava sem ferramenta nenhuma**: não lê o arquivo
  `override.cfg` (duas linhas num arquivo de texto ao lado do EXE tiravam a
  trava da inicialização, ou punham um script de fora para rodar dentro do
  jogo — medido no Godot de verdade, no 3.6 e no 4.6.1) e, no Godot 3.6, não
  aceita as opções de linha de comando que rodam um script de fora ou trocam
  o pacote do jogo (`-s`, `--main-pack`, `--path`, `--remote-fs`,
  `--remote-debug`; no 4.6.1 o motor de exportação já vem sem elas). O motor
  blindado carrega uma marca; o Gerador confere a marca ao compilar, antes
  de montar e no arquivo pronto. **Motor guardado no PC de antes da 2.1.1 é
  compilado de novo sozinho** na primeira montagem (alguns minutos; é uma
  vez só por motor). **Os arquivos gerados antes da 2.1.1 têm o motor
  antigo:** para fechar a porta numa máquina já entregue, gere o jogo dela
  de novo (“Já existe”, com o mesmo Nº) e reinstale.
- **O motor tem que carregar a chave da máquina.** O jogo só abre o que foi
  criptografado se o motor dentro do APK/EXE foi compilado com a mesma
  chave. O Gerador prova isso três vezes: ao compilar (motor que não saiu com
  a chave pedida não é instalado), antes de montar (motor guardado com outra
  chave é recompilado sozinho) e no arquivo pronto (reprovado se o motor não
  carregar a chave). Na 2.1.0 isso não era conferido, e o Godot 4.6.1 para
  Windows deixava o motor da 2ª chave do pool em diante com a chave da 1ª —
  o EXE saía “aprovado” e não abria.
- O serial **não entra** no jogo: só o hash (SHA-256 com sal novo a cada montagem).
- Com criptografia, os scripts do jogo ficam cifrados com AES-256 dentro do
  APK/EXE — e o Gerador **confere todos** no arquivo pronto: no Godot 3 cada
  script tem que ter virado `.gde`; no Godot 4, cada script tem que estar
  marcado como criptografado no pacote (EXE) ou ilegível (APK). Um único
  script aberto reprova o arquivo.
- **Godot 3: código só em arquivo `.gd`.** O Godot 3 criptografa os scripts
  `.gd` e mais nada; um script escrito **dentro** de uma cena (`.tscn`) ou de
  um recurso (`.tres`) sairia legível. Por isso a montagem criptografada do
  Godot 3 para, antes de criar o serial, se o jogo tiver script embutido — com
  o nome dos arquivos, para passar o código a um `.gd`. Cena ou recurso
  binário que o editor gravou compactado (`.scn`/`.res`) é aberto para olhar
  dentro; pasta com `.gdignore` fica de fora, como no Godot. Também para se
  houver script com a extensão fora do padrão (`Fase.GD`): o Godot 3 abre,
  mas não criptografa. Script vazio não conta — não há código nele. (Cenas, imagens e sons
  de um jogo do Godot 3 **não** são criptografados: dá para extraí-los do
  arquivo. O que fica protegido é o código. No Godot 4 cenas e recursos de
  texto também entram na criptografia; mídia grande fica de fora.)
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
  com tempo e ferramentas, consegue extraí-la do binário — e aí lê o código
  **daquela máquina**. Do mesmo jeito, quem desmonta o arquivo, troca as
  configurações do jogo lá dentro e monta de novo (no APK, assinando outra
  vez) consegue tirar a trava daquela cópia: nenhum programa que roda 100%
  offline no aparelho de quem o tem na mão consegue impedir isso. O que o
  Gerador garante é que **não existe caminho sem ferramenta** (copiar o
  arquivo, largar um arquivo de texto ao lado, passar uma opção na linha de
  comando) e que o código não sai legível. A barreira é alta, não
  intransponível.
- **O serial é a senha.** Quem tem o APK **e** o serial daquela máquina
  consegue ativar em outro aparelho, e o jogo (que é 100% offline) não tem
  como avisar. O serial fica só com a empresa: digite na instalação e não
  deixe anotado na máquina.
- **Quem escreve o código do jogo está dentro da cerca.** A trava protege
  contra quem recebe o arquivo pronto. Um script do próprio jogo, escrito de
  propósito para ignorar a trava, é coisa de quem tem acesso ao repositório
  — por isso o acesso de escrita aos repositórios dos jogos é só da empresa.

## Problemas comuns

| Mensagem | O que fazer |
|---|---|
| “O vídeo deste PC não serve para o Godot: preparando um por software” | Não é erro. O Godot 3.6 só monta com OpenGL, e neste PC ele falta ou derruba o Godot (acesso remoto, máquina virtual, driver de vídeo genérico ou velho): o Gerador baixa um que usa o processador, uma vez só, e monta de novo. Ele vale só para o Godot do Gerador; o Windows não é mexido |
| “…não conseguiu usar o vídeo deste PC (precisa de OpenGL)” | Nem o OpenGL por software serviu. Abra o Gerador direto no PC (sem Área de Trabalho Remota nem máquina virtual) ou atualize o driver de vídeo |
| “A trava de licença deste jogo está PELA METADE” | O repositório tem um pedaço da trava e não o resto (o autoload “Licenca” sem o `autoload/Licenca.gd`, ou sem o `licenca_local.gd`). Tire os pedaços do repositório (o Gerador coloca a trava inteira) ou complete |
| “A TRAVA DE LICENÇA NÃO está dentro do APK/EXE” (arquivo `REPROVADO`) | O preset de exportação do jogo deixou o script da trava de fora (filtro “exclude” pegando `autoload/` ou `*.gd`). Corrija o filtro no `export_presets.cfg` do jogo e gere de novo |
| O jogo montado (EXE do Godot 4) abre com “Couldn't load project data… Is the .pck file missing?” | Foi montado pela 2.1.0 com um motor que carregava a chave de outra máquina. Gere de novo com a 2.1.1 ou mais nova: ela confere o motor, recompila sozinha (alguns minutos) e só entrega arquivo que abre |
| “O motor deste EXE/APK é de ANTES da blindagem” (arquivo `REPROVADO`) | O arquivo saiu com um motor que ainda lia o `override.cfg`. Gere de novo (o Gerador compila o motor blindado sozinho); se repetir, mande o log da pasta `logs` |
| “Este jogo tem código escrito DENTRO de cena ou recurso” / “…script com a extensão fora do padrão” | Só Godot 3 com criptografia: esse código sairia legível. Passe o script embutido para um arquivo `.gd` (ou renomeie `Fase.GD` para `Fase.gd`), envie para o GitHub e gere de novo. Nenhum serial foi criado |
| Aviso “Não consegui olhar dentro de N cena(s)/recurso(s) compactado(s)” | O Gerador não conseguiu abrir uma cena binária compactada para ver se tem código dentro (o jogo foi montado). Se aparecer, mande o log da pasta `logs` |
| “O motor deste EXE/APK NÃO carrega a chave desta máquina” (arquivo `REPROVADO`) | O arquivo saiu com um motor compilado com outra chave. Gere de novo (o Gerador recompila o motor sozinho); se repetir, mande o log da pasta `logs` |
| “Este jogo pede o modo quiosque… e falta neste PC para colocá-lo no APK” | Falta uma ferramenta do Android (Java 17, Android SDK ou a chave de assinatura). Abra **Este PC**, deixe o Gerador baixar o que falta e gere de novo. Nenhum serial foi criado |
| “O jogo pede o MODO QUIOSQUE, mas ele NÃO está inteiro dentro do APK” (arquivo `REPROVADO`) | O passo do quiosque não ficou completo no APK. Gere de novo; se repetir, mande o log da pasta `logs` |
| “Este jogo traz peças Android… e falta neste PC para colocá-las no APK” | Falta o Java 17 ou o Android SDK. Abra **Este PC**, deixe o Gerador baixar o que falta e gere de novo. Nenhum serial foi criado |
| “Este jogo usa a biblioteca … do Android e não consegui baixá-la” | É a primeira vez deste jogo neste PC e a internet falhou. Confira a internet e gere de novo |
| “As peças Android deste jogo NÃO estão inteiras dentro do APK” (arquivo `REPROVADO`) | O jogo não ligaria com o aparelho, ou abriria sem falar com o Arduino ou com a câmera. Gere de novo; se repetir, mande o log da pasta `logs` |
| “…parou de responder (nenhum sinal de trabalho…) e foi fechado” | Um programa auxiliar travou e o Gerador o fechou em vez de esperar para sempre. Gere de novo; se repetir, mande o log da pasta `logs` |
| O jogo não abre sozinho ao ligar o aparelho | Abra o jogo uma vez e ative. No Android 10 ou mais novo, veja se *Configurações → Apps → (o jogo) → Sobrepor a outros apps* está permitido. APK da 2.1.9 ou antes: gere de novo |
| Na TV Box, a tecla Home não leva ao jogo | O jogo ainda não foi escolhido como tela inicial (veja “Modo quiosque”), o QUIOSQUE está em NÃO nas configurações do jogo, ou a caixa é um Android TV “de fábrica”, que não deixa trocar a tela inicial |
| Aviso de que o site está sem o token do GitHub | Configure `GERADOR_GITHUB_TOKEN` no site (veja acima) |
| O Gerador fica muito tempo “carregando” ao gerar | Na 2.1.5 e anteriores a primeira montagem de cada motor compilava o Godot inteiro no PC (30 min a mais de 1 h, com trechos sem avanço na tela). Atualize para a 2.1.6 ou mais nova: ela baixa o motor pronto e mostra a barra do download. Se mesmo assim a tela disser que vai **compilar** o motor, é o plano B (o motor pronto não pôde ser baixado): confira a internet e tente de novo |
| “O programa não está respondendo. Feche o Gerador e abra de novo.” | A tela perdeu o contato com o programa (ele travou ou foi fechado pelo Windows/antivírus). Feche a janela e abra de novo; se repetir, mande o arquivo mais novo da pasta `C:\LazerSport\gerador\logs\` |
| A tela de abertura fica em “Conferindo o seu login no site…” | O site estava parado e está acordando: a primeira resposta leva até um minuto. Se passar disso, confira a internet |
| “A compilação do Godot falhou” / “O Gradle falhou…” | A mensagem já traz o motivo; o registro completo fica em `C:\LazerSport\gerador\logs\` (o nome do arquivo aparece no erro). Falta de espaço em disco é a causa mais comum |
| “O Gerador não conseguiu abrir” | Os detalhes ficam em `C:\LazerSport\gerador\logs\erro-ao-abrir.log`. O programa usa o Microsoft Edge/WebView2, que já vem no Windows 10 e 11 |
| “A versão nova não abriu neste PC (…)” | O Gerador já voltou sozinho para a versão anterior e continua funcionando; o motivo vem entre parênteses. *Ela não respondeu em…*: o Windows ou o antivírus demorou para liberar o programa novo — clique em **Tentar de novo** (da segunda vez costuma ser rápido). *Ela fechou sozinha antes de abrir* ou *o Windows não deixou abrir*: o antivírus barrou o arquivo — libere o `GeradorLazerSport.exe` nele e clique em **Tentar de novo**. Se repetir, mande o `C:\LazerSport\gerador\logs\gerador.log` |
| O Gerador avisa da versão nova e não troca sozinho (o botão abre o site) | Abra **Este PC** e clique em **Conferir agora**: o cartão da versão diz o que aconteceu. Se for a 2.1.7 ou mais antiga num PC em que o programa demora a abrir, baixe a nova **uma vez** pelo site (a espera maior só existe da 2.1.8 em diante); daí para a frente ela troca sozinha |
| “Não consegui gravar a versão nova em…” / “O Windows não deixou trocar o programa…” | O Gerador está numa pasta onde não pode gravar (ou o antivírus segurou o arquivo). Mova o `GeradorLazerSport.exe` para a Área de Trabalho (ou Documentos) e abra de novo |
| O programa pede versão nova e não atualiza sozinho | É a 2.0.1 (ou mais antiga), que ainda não sabia se atualizar: baixe a nova uma vez pelo painel, em “Baixar” |

## Para quem mexe no código

```bash
python -m unittest discover -s tests -v
```

Os testes usam um site, um Godot, um SCons e um Gradle de mentira
(`tests/godot_falso.py`) e montam APK e EXE de Godot 3.6 e 4.6.1 de ponta a
ponta; também cobrem o núcleo do programa e o servidor local. Só biblioteca
padrão do Python (3.10+); o `zstandard` é opcional (com ele o Gerador abre
as cenas binárias compactadas do Godot 3 para procurar código embutido — o
`.exe` publicado já leva).

**Como o programa é feito** (pasta `lsgerador/`):

- `nucleo.py` — faz o trabalho (login, sincronia, gerar, compilar), sem tela.
- `motores.py` — o **motor pronto**: baixa o motor do Godot já compilado,
  confere o sha256 e troca a chave de lugar pela chave da máquina.
- `compilar.py` — compila o motor do Godot com a chave (é como o motor pronto
  é feito nas Actions, e o plano B no PC de quem gera).
- `servidor.py` — um servidor **local** (`127.0.0.1`, porta sorteada) que
  liga a tela ao núcleo. Só a janela do próprio Gerador fala com ele: o
  endereço de entrada vale uma vez só e entrega um cookie de sessão.
- `atualizar.py` — a troca do próprio `.exe` pela versão nova (e o desfazer).
- `diagramas.py` e `desenho.py` — os diagramas de montagem, lidos do código
  dos jogos, as pranchas desenhadas no padrão da casa e o programa de cada
  placa para ler na tela (só o que a varredura reconheceu como programa de
  placa sai como código; o script do jogo não).
- `capas.py` — a foto de cada jogo na tela, tirada do código já baixado.
- `quiosque.py` e `axml.py` — o modo quiosque no APK: as entradas no
  `AndroidManifest.xml` binário (lido e regravado em Python puro), o
  complemento `modelos/quiosque.dex` junto do código Java do motor (`d8`), o
  alinhamento e a assinatura de novo.
- `nativos.py` — as peças Android dos jogos: acha, baixa as bibliotecas
  (fixadas por sha256 em `modelos/bibliotecas.json`), junta só as classes
  usadas (`d8`), o manifesto e os recursos (`arsc.py`) e põe no motor
  daquela montagem.
- `ligar.py` — a peça que vai em todo APK: abre o jogo ao ligar o aparelho e
  deixa as perguntas do Android para depois do ativador.
- `importar.py` — a conversão das imagens e sons do jogo (só o que falta).
- `convertidos.py` — o código Java já convertido, guardado para a próxima
  montagem.
- `web/` — a tela (HTML/CSS/JS, com as fontes e imagens junto).
- `janela.py` — mostra a tela numa janela própria (WebView2; se não houver,
  o Edge em modo aplicativo). A caixa de escolher pasta de reserva é a do
  Windows (`SHBrowseForFolderW`, por `ctypes`): o programa não leva o Tk.

**Ver a tela sem site e sem gerar nada** (dados de exemplo):

```bash
python GeradorLazerSport.py --demo --janela=navegador
```

**Build.** O `.exe` (e um `.zip` com ele) é montado pelo GitHub Actions
(`.github/workflows/build.yml`) a cada push na `main` e publicado na release
`app`, marcada como *latest* — por isso os links de “Baixar” acima sempre
pegam a versão mais nova. Antes de publicar, o próprio workflow **abre o
`.exe`** (janela nativa e modo Edge), confere que a tela carrega e **testa a
atualização automática de verdade**: monta um `.exe` “antigo”, deixa o novo
baixado e confere que ele se troca sozinho (e que desfaz a troca quando o
novo não abre). Confere também **o peso da abertura**: lista o que o `.exe`
desempacota cada vez que abre (`ferramentas_dev/conteudo_do_exe.py`) e
reprova se passar de 250 arquivos ou se o Tcl/Tk voltar para dentro.

**Depois de publicar**, o trabalho `troca-pela-tela` faz a prova pelo
caminho de quem usa: pega o `.exe` da publicação **anterior** (o
“instalado”), põe numa pasta como a Área de Trabalho, com um login salvo e
um site de mentira (`tests/real/site_de_mentira.py`) que anuncia a versão
recém-publicada e entrega o link do GitHub como o site de verdade, e abre o
programa sem argumento nenhum. Passa se o instalado avisar, baixar, trocar
e reabrir sozinho na versão nova, com a janela aberta e sem sobras ao lado
do arquivo. Para repetir à mão com qualquer instalado, rode o workflow com
`troca_pela_tela` = número da execução que montou aquele `.exe`.

Para montar na mão (no Windows):

```bash
pip install "pyinstaller>=6.10,<7" "pywebview>=5.4,<7"
pyinstaller --onefile --windowed --name GeradorLazerSport --icon assets/icone.ico --exclude-module tkinter --exclude-module _tkinter --add-data "lsgerador/web;lsgerador/web" --add-data "lsgerador/modelos;lsgerador/modelos" GeradorLazerSport.py
```

**Como os Geradores instalados ficam sabendo da versão nova.** O workflow
grava a versão no **título** da release (`Gerador Lazer & Sport 2.1.0`),
depois de subir os arquivos. O site lê esse título e informa a versão a cada
Gerador; o Gerador baixa pelo site e só aceita o arquivo se a versão gravada
dentro do `.exe` for a anunciada. Ou seja: para lançar uma versão, basta
subir a `VERSAO` em `lsgerador/__init__.py` e publicar na `main`.

**Validação real.** O workflow `validar-real.yml` (rodado à mão, em
*Actions*) compila o motor do Godot de verdade num Windows do GitHub, monta
mini-jogos criptografados e confere o resultado — para os quatro alvos
(Godot 3.6 e 4.6.1 × APK e EXE). Um dos mini-jogos traz no “repositório” uma
trava com atalho e um preset que se diz “editor”: tem que sair travado. Nos
alvos de Windows ele **abre o jogo montado** e prova a trava: sem ativar
fica congelado; com o comprovante deste aparelho abre; com o comprovante de
outro aparelho (ou de outro serial) fica congelado. Compila **duas** chaves
do pool e confere que o motor de cada uma carrega a chave dela (e só ela);
os dois mini-jogos usam chaves diferentes, então um motor trocado aparece
como jogo que não abre. Nos alvos do Godot 3.6 monta também os quatro jogos
da linha Kids direto do GitHub. No fim monta os dois mini-jogos **sem trava**
(nada é criado no “site”, nenhum pedaço da trava dentro, código
criptografado; no Windows o jogo abre direto) e depois monta de novo do
jeito normal, provando que a trava voltou. Nos Kids confere também o modo
quiosque dentro do APK (manifesto, código Java, alinhamento, assinatura e a
marca de app de TV). A entrada `cache: nao` compila do zero, sem
o cache de compilação (demora bem mais).
Use depois de mexer em `compilar.py`, `montar.py`, `verificar.py`,
`motores.py` ou nos modelos da trava.

**Os jogos de verdade, clicando em Gerar.** O `build.yml` com `gerar =
todas` (ou os ids das versões) abre o `.exe` recém-montado num Windows limpo
do GitHub, entra num site de teste e clica em **Gerar** para cada versão do
catálogo, com o código real de cada jogo (`tests/real/gerar_pela_tela.py`).
Cada versão é gerada **três vezes seguidas no mesmo PC**: com serial (a
primeira vez, baixando tudo), **sem a trava** (a opção avançada) e com serial
de novo, para outra máquina. O log conta quanto demorou cada vez e cada etapa.

O arquivo que sai é **aberto**. O EXE, ali mesmo: com a trava a ativação tem
que aparecer, o serial é digitado no teclado, o jogo tem que começar e, aberto
de novo, não pedir mais nada; sem a trava, tem que abrir direto no jogo. O APK
final (criptografado, com o motor ARM) vai para um Android 14 e passa pelo
mesmo roteiro (trabalho “Abrir…”). Quem diz se a tela é a da ativação ou a do
jogo é a foto dela (`tests/real/tela_da_trava.py`); as fotos ficam no log.
Use antes de publicar.

**Peças Android num Android de verdade.** O alvo `pecas` do
`validar-real.yml` monta os sete jogos que trazem peças, instala cada um em
emuladores do Android 7.1 e 11, abre e confere no registro do Android que o
Godot carregou cada peça. Depois confere que o jogo está **parado na trava**,
digita o serial como o operador, e exige que o jogo destrave e ande. As fotos
da tela saem no log (linhas `MINIATURA`). O emulador não tem Arduino nem
câmera: a conversa com a placa só se prova no aparelho.

**A tela de ativação.** Cinco defeitos vistos no Android, corrigidos na trava
padrão (vale para todos os jogos):

- partes do jogo que "nunca pausam" seguiam vivas atrás da trava e pegavam as
  teclas do serial (no Dragon Bowling o 5 virava crédito: serial certo dava
  errado, e errar demais bloqueia a máquina). Agora **nada do jogo anda** até o
  serial entrar; depois tudo volta ao que era;
- no Gol Flash Arena a tela de carregar do jogo ficava na frente da ativação;
- no jogo que gira a tela para a TV em pé o quadro saía cortado;
- o teclado do Android cobria o campo;
- em tela inteira o Android 10 ou mais antigo não diz a altura do teclado
  (devolve um número negativo): o quadro fica então, sempre, na parte da tela
  que nenhum teclado cobre;
- a janela do Windows abre pequena e só depois vira tela cheia: o quadro
  seguinte saía maior que o fundo da trava. O fundo agora passa muito das
  bordas. (A imagem de abertura do jogo, que o motor mostra antes de rodar
  qualquer código, continua a aparecer antes da ativação: ela não é o jogo.)

Depois do serial a trava some inteira: na tela fica **só o jogo**, sem aviso,
sem número e sem marca do Gerador. Aberto de novo, a ativação não aparece nem
por um instante.

`python3 tests/real/trava_no_godot.py <godot 3> <godot 4>` prova isso num Godot
de verdade, com um jogo de mentira que atrapalha a trava de propósito.

**Godot 3.6.** O motor da linha 3.6 é o **3.6.3** (o mesmo dos roteiros de
APK dos jogos). Os `extras.zip` guardados nos jogos foram feitos para ele: o
Gerador confere os números dos recursos e recusa um feito para outro motor.

**Motor pronto.** O Godot só abre o código criptografado de um jogo se o
motor que vai dentro do APK/EXE carrega a mesma chave — e dentro do motor a
chave são 32 bytes seguidos. Por isso o motor é compilado **uma vez**, nas
Actions, com uma **chave de lugar** conhecida (`motores.CHAVE_DE_LUGAR`: não
protege nada e não é segredo; nenhum jogo é criptografado com ela), e o
Gerador só escreve por cima dela a chave da máquina. O que garante que o
arquivo baixado é o certo é o **sha256 fixado no programa**
(`motores.PRONTOS`); depois da troca o motor passa pelas mesmas conferências
do motor compilado (carrega a chave da máquina, não carrega a de lugar, é o
blindado). Para publicar motores novos (mudou `compilar.py`, a blindagem ou
a versão do Godot):

1. rode o `validar-real.yml` com `motor_pronto = fazer` (o normal). Cada
   alvo compila o motor com a chave de lugar, monta todos os jogos de teste
   **trocando só a chave** (no Windows abre cada um e prova a trava; compara
   também com o motor compilado do jeito antigo) e guarda o motor no
   artefato `motor-pronto-…`. O trabalho “Criptografado” instala os APKs
   criptografados num Android (emuladores 11 e 14), com o motor de 32 e o de
   64 bits, e espera a marca que o **código do jogo** escreve — motor que
   não abre o código criptografado não escreve —, e faz o roteiro do
   quiosque com o Speed Kids criptografado;
2. fixe no programa o que a validação fez, a partir dos logs dela:
   `python ferramentas_dev/fixar_motores.py log-de-cada-alvo.txt …`
   (regrava o bloco `PRONTOS` de `lsgerador/motores.py`);
3. rode o `validar-real.yml` com `publicar_motores = <número daquela
   execução>` e `alvos = nenhum`: o trabalho “Publicar os motores prontos”
   põe na release `motores` o que ainda falta lá — **só** o arquivo que
   confere com o sha256 fixado — e confere o endereço público. Vão junto a
   cópia das bibliotecas Android (`biblioteca-….aar`) e o OpenGL por
   software (`opengl-por-software-….zip`, feito por
   `ferramentas_dev/opengl_por_software.py`);
4. rode o `validar-real.yml` com `motor_pronto = publicado`: nada é
   compilado — o motor vem da release, como no PC de quem usa.

O nome do arquivo leva o começo do sha256, então motor novo é arquivo novo e
o Gerador de uma versão anterior continua achando o dele. A release
`motores` não é a *latest* (essa é a `app`, com o `.exe`). O site tem
`gerador/motor/`, que dá ao Gerador um link temporário do mesmo arquivo —
é o que vale quando este repositório for privado. (Esse link é só para os
motores: com o repositório privado, o OpenGL por software e a cópia das
bibliotecas precisam entrar nele também.)

**O complemento do quiosque.** A peça Android do modo quiosque é Java, e
mora em `ferramentas_dev/quiosque/src` (`Quiosque.java`, o que o jogo chama;
`Inicio.java`, a tela que atende a tecla Home e abre o jogo; `Papel.java`, a
pergunta “usar como tela inicial?” do Android 10 em diante). O Gerador não
compila Java: leva pronto o `lsgerador/modelos/quiosque.dex`. Mexeu no Java,
compile e grave o `.dex` junto:

```bash
python ferramentas_dev/compilar_quiosque.py --android-jar <SDK>/platforms/android-35/android.jar --d8-jar <SDK>/build-tools/<versão>/lib/d8.jar
```

O jogo “pede” o quiosque quando algum `.gd` que o Godot enxerga traz
`"LazerQuiosque"` — é o `Engine.get_singleton("LazerQuiosque")`, com
`definir(ligado)`, `e_inicio()` e `escolher_inicio()`. Dois cuidados do
complemento vieram de defeitos vistos no emulador, e os testes guardam os
dois: a tela de entrada sai com a **afinidade de tarefa vazia** e abre o
jogo com o pedido de uma lista de apps comum, com **`SINGLE_TOP`** e sem
`RESET_TASK_IF_NEEDED`. Com a afinidade igual à do jogo e o pedido antigo, o
Android 11 descartava a abertura do jogo ao ligar o aparelho; e no Android
7.1 e 9 a tecla Home abria uma segunda tela do jogo por cima da primeira, e
o Godot caía.

**Quiosque num Android de verdade.** O alvo `quiosque` do `validar-real.yml`
monta o Speed Kids com o Gerador (num Linux, com o Godot oficial), confere o
APK com as ferramentas do Android e o instala em **emuladores do Android
7.1, 7.1 de TV, 9, 11 e 14**. Em cada um faz o que o operador faz
(`tests/real/quiosque_no_emulador.py`): abre o jogo, escolhe a tela inicial
— pela pergunta do próprio Android quando ela aparece —, aperta Home e
Voltar, fecha o jogo à força, **religa o aparelho** e confere que ele abre
direto no jogo, com uma única tela do jogo aberta e sem queda; depois
derruba o jogo várias vezes seguidas para ver a saída de emergência soltar
o aparelho. No Android 11 e 14 o emulador traduz ARM e roda o APK
**exatamente como o Gerador entrega**; nos outros roda o mesmo APK com o
motor x86 do modelo oficial ao lado. Use depois de mexer em `quiosque.py`,
`axml.py` ou no Java do complemento.

**A peça que abre o jogo ao ligar.** Fica em `ferramentas_dev/ligar/src`:
`Ligou.java` recebe o aviso de que o aparelho ligou e abre o jogo; `Ligar.java`
fecha as portas por onde o Android pergunta sozinho (Arduino no USB, tela
inicial) enquanto a trava não libera, e pede o “Sobrepor” depois. Quem conta
que liberou é a trava, com o arquivo `user://lazer_liberado`; ele é só um
recado e não abre nada. Os pedidos do código do jogo
(`OS.request_permission(s)`) são trocados na montagem por
`Licenca.pedir_permissao()`, que espera o serial. E, quando foi o próprio
aparelho que abriu o jogo ao ligar, nada é perguntado: a `Ligar.java` deixa em
`user://lazer_sem_ninguem` as permissões que o Android ainda perguntaria, e a
trava responde “não” ao jogo no lugar dele (no APK sem a trava, quem responde é
o `Permissao_godot*.gd`, que entra só na montagem). Sem isso, a câmera negada (ou só
“algumas fotos” permitidas) era perguntada de novo a cada ligada, por cima do
jogo, sem ninguém ali. Aberto à mão com o aparelho ligado há mais de 3
minutos, o jogo volta a perguntar. Mexeu no Java, compile com o mesmo comando
de cima e `--qual ligar`. A prova é o alvo `pecas` do
`validar-real.yml` (os 13 jogos, no Android 7.1 e no 11) e os trabalhos “Abrir”
do `gerar-de-verdade.yml` (o APK final, no 14): instalado sem permissão
nenhuma, o robô vigia a tela do serial, responde ao que o Android perguntar
depois dela e **religa o aparelho**.

Mudou algo que quebra a conversa com o site? Suba também o
`VERSAO_MINIMA_APP` em `core/api/gerador_views.py`: o Gerador antigo deixa
de montar até se atualizar (o que ele faz sozinho ao entrar).
