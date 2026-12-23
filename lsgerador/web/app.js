/* Gerador Lazer & Sport — a tela.
   Só desenha o que o programa (núcleo) informa em /api/estado e pede as coisas por /api/... */
(() => {
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ico = (nome) => `<svg><use href="#i-${nome}"/></svg>`;

// As capas dos jogos da casa vêm no programa. Jogo que entrou depois (sozinho, pelo GitHub) mostra a foto
// que traz no próprio código (jogo.capa, que o núcleo acha no código já baixado). Só quem não tem nenhuma
// das duas fica com o cartão da cor e das iniciais.
const CAPAS = new Set(["strike-kids", "dragon-bowling", "lazer-shot", "super-boxing", "slam-arena", "swish-arena",
  "gol-flash-arena", "craque-de-botao", "hit-music"]);
const CAPA_INTEIRA = new Set(["strike-kids", "slam-arena"]);  // arte com fundo transparente: mostra inteira

let E = null;                 // o retrato do programa
let pagina = "gerar";
let vista = "form";           // na página Gerar: form | andamento | pronto | falha
const sel = { jogo: "", variante: "", modo: "nova" };
let assinaturaJogos = "";
let ultimoPedido = null;
let ultimaFalha = null;
let prefsAplicadas = false;
let demora = false;
let logLinhas = [];
let maquinas = { carregado: false, sujo: true, linhas: [] };
let diag = { dados: null, assinatura: "", jogo: "", pedindo: false, marca: "", modulo: {} };
let avisouPronta = false;

// ------------------------------------------------------------------ falar com o programa
// `limite` (ms): desiste do pedido se o programa não responder nesse tempo (0 = espera o que for).
async function pedir(metodo, caminho, dados, limite = 0) {
  const opcoes = { method: metodo, headers: {}, cache: "no-store" };
  if (metodo === "POST") {
    opcoes.headers["Content-Type"] = "application/json";
    opcoes.body = JSON.stringify(dados || {});
  }
  let relogio = null;
  if (limite) {
    const corte = new AbortController();
    opcoes.signal = corte.signal;
    relogio = setTimeout(() => corte.abort(), limite);
  }
  try {
    const r = await fetch(caminho, opcoes);
    return await r.json();
  } catch (e) {
    return { ok: false, erro: "O programa não respondeu. Feche e abra o Gerador de novo." };
  } finally {
    clearTimeout(relogio);
  }
}
const GET = (c, limite) => pedir("GET", c, undefined, limite);
const POST = (c, d) => pedir("POST", c, d);

// ------------------------------------------------------------------ avisos, diálogo, copiar
function toast(texto, tipo = "") {
  const el = document.createElement("div");
  el.className = `toast ${tipo}`;
  el.innerHTML = `${ico(tipo === "ruim" ? "alerta" : tipo === "bom" ? "ok" : "info")}<span>${esc(texto)}</span>`;
  $("#toasts").append(el);
  setTimeout(() => { el.classList.add("saindo"); setTimeout(() => el.remove(), 320); }, tipo === "ruim" ? 6000 : 3200);
}

// `perigo`: a pergunta é séria (gerar sem a trava). O botão do "sim" fica vermelho, quem nasce
// escolhido é o "Cancelar" e o Enter solto NÃO confirma -- só o clique (ou Enter em cima do botão).
function confirmar({ titulo, texto = "", sim = "Continuar", nao = "Cancelar", atencao = false, soAviso = false, perigo = false }) {
  return new Promise((resolver) => {
    $("#dlg-titulo").textContent = titulo;
    $("#dlg-texto").textContent = texto;
    $("#dlg-sim").textContent = sim;
    $("#dlg-nao").textContent = nao;
    $("#dlg-nao").hidden = soAviso;
    $("#dlg-ico").className = "dialogo-ico" + (atencao ? " atencao" : "");
    $("#dlg-ico").innerHTML = ico(atencao ? "alerta" : "info");
    $("#dlg-sim").classList.toggle("perigo", perigo);
    $("#veu").hidden = false;
    const fechar = (valor) => {
      $("#veu").hidden = true;
      $("#dlg-sim").onclick = $("#dlg-nao").onclick = null;
      document.removeEventListener("keydown", tecla);
      resolver(valor);
    };
    const tecla = (e) => { if (e.key === "Escape") fechar(false); if (e.key === "Enter" && !perigo) fechar(true); };
    $("#dlg-sim").onclick = () => fechar(true);
    $("#dlg-nao").onclick = () => fechar(false);
    document.addEventListener("keydown", tecla);
    (perigo ? $("#dlg-nao") : $("#dlg-sim")).focus();
  });
}

async function copiar(texto, mensagem = "Copiado.") {
  let ok = false;
  try { await navigator.clipboard.writeText(texto); ok = true; } catch (e) { /* cai no jeito antigo */ }
  if (!ok) {
    const t = document.createElement("textarea");
    t.value = texto; t.style.position = "fixed"; t.style.opacity = "0";
    document.body.append(t); t.select();
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    t.remove();
  }
  toast(ok ? mensagem : "Não consegui copiar. Selecione e use Ctrl+C.", ok ? "bom" : "ruim");
  return ok;
}

// ------------------------------------------------------------------ estado
let pedidoEstado = null;
let estadoNoAr = false;     // há um pedido de estado esperando resposta
let estadoDeNovo = false;   // algo mudou enquanto ele esperava: pede mais uma vez quando voltar
let semResposta = 0;        // pedidos de estado seguidos que o programa não respondeu
let fimVisto = null;        // nº do último fim de tarefa já mostrado (null = ainda não li o estado)
const abriuEm = Date.now();
function carregarEstado() {
  // um pedido de cada vez: dois no ar podiam voltar fora de ordem (o retrato velho por cima do novo)
  if (estadoNoAr) { estadoDeNovo = true; return; }
  clearTimeout(pedidoEstado);
  pedidoEstado = setTimeout(async () => {
    estadoNoAr = true;
    estadoDeNovo = false;
    const novo = await GET("/api/estado", 12000);
    estadoNoAr = false;
    if (estadoDeNovo) carregarEstado();
    if (!novo || novo.fase === undefined) { semResposta++; pintarAbertura(); return; }
    semResposta = 0;
    E = novo;
    // o fim de uma tarefa chega pelo canal de eventos; se o canal falhou bem na hora, chega por aqui
    if (fimVisto === null) fimVisto = E.fim ? E.fim.n : 0;   // ao abrir: o que já acabou não é novidade
    else if (E.fim && E.fim.n > fimVisto && !E.tarefa) aoTerminar(E.fim);
    desenhar();
    if (!avisouPronta) {
      avisouPronta = true;
      let fonte = false;
      try { fonte = document.fonts.check("16px Poppins"); } catch (e) { /* tanto faz */ }
      // "sobra" = quanto a tela passou do tamanho da janela (0 = tudo enquadrado)
      const raiz = document.documentElement, principal = $(".principal");
      POST("/api/ui-pronta", {
        fase: E.fase, largura: innerWidth, altura: innerHeight, fonte,
        sobra_largura: Math.max(0, raiz.scrollWidth - innerWidth),
        sobra_altura: principal ? Math.max(0, principal.scrollHeight - principal.clientHeight) : 0,
      });
    }
  }, 40);
}

// A tela de abertura nunca fica muda: diz o que está esperando e avisa se o programa não responde.
function pintarAbertura() {
  const nota = $("#abrindo-nota");
  const segundos = (Date.now() - abriuEm) / 1000;
  let texto = "";
  if (semResposta >= 3) texto = "O programa não está respondendo. Feche o Gerador e abra de novo.";
  else if (E && E.fase === "abrindo" && segundos > 6)
    texto = "Conferindo o seu login no site. Se o site estava parado, a primeira resposta leva até um minuto.";
  nota.hidden = !texto;
  nota.textContent = texto;
  nota.classList.toggle("ruim", semResposta >= 3);
  // (trocando de versão o programa antigo fecha mesmo: aí não é defeito)
  const trocando = !!E && ["aplicando", "reabrindo"].includes(E.atualizacao?.fase);
  if (semResposta >= 3 && E && E.fase !== "abrindo" && !trocando) toastUmaVez("O programa parou de responder. Feche o Gerador e abra de novo.");
}
let avisouSemResposta = false;
function toastUmaVez(texto) {
  if (avisouSemResposta) return;
  avisouSemResposta = true;
  toast(texto, "ruim");
}

function desenhar() {
  document.body.className = `fase-${E.fase}`;
  document.title = E.app.nome;
  avisouSemResposta = false;
  pintarAbertura();
  if (E.fase === "login") desenharLogin();
  if (E.fase === "app") desenharApp();
  desenharTroca();
}

// ------------------------------------------------------------------ login
function desenharLogin() {
  conferencia.vista = -1; conferencia.pedida = false; conferencia.erroAvisado = "";
  $("#login-versao").textContent = `versão ${E.app.versao}`;
  $("#login-offline").hidden = E.online !== false;
  const usuario = $("#login-usuario");
  if (!usuario.dataset.posto) {
    usuario.dataset.posto = "1";
    usuario.value = E.usuario || "";
    setTimeout(() => (usuario.value ? $("#login-senha") : usuario).focus(), 60);
  }
  prefsAplicadas = false;
  vista = "form";
  maquinas = { carregado: false, sujo: true, linhas: [] };
  diag = { dados: null, assinatura: "", jogo: "", pedindo: false, marca: "", modulo: {} };
  fecharVisor();
}

$("#login-olho").addEventListener("click", () => {
  const senha = $("#login-senha");
  const mostrar = senha.type === "password";
  senha.type = mostrar ? "text" : "password";
  $("#login-olho").innerHTML = ico(mostrar ? "olho-fechado" : "olho");
  senha.focus();
});

$("#form-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  const botao = $("#login-entrar");
  if (botao.classList.contains("carregando")) return;
  const erro = $("#login-erro");
  erro.hidden = true;
  botao.classList.add("carregando");
  $(".btn-texto", botao).textContent = "Entrando…";
  const r = await POST("/api/entrar", { usuario: $("#login-usuario").value, senha: $("#login-senha").value });
  botao.classList.remove("carregando");
  $(".btn-texto", botao).textContent = "Entrar";
  if (r.ok) {
    $("#login-senha").value = "";
    carregarEstado();
    return;
  }
  erro.textContent = r.erro || "Não consegui entrar.";
  erro.hidden = false;
  erro.style.animation = "none"; void erro.offsetWidth; erro.style.animation = "";
  $("#login-offline").hidden = !r.offline;
  $("#login-senha").select();
});

// ------------------------------------------------------------------ app: moldura
function iniciais(nome) {
  const partes = String(nome || "?").trim().split(/\s+/).filter((p) => /^[\p{L}\p{N}]/u.test(p));
  return ((partes[0] || "?")[0] + (partes.length > 1 ? partes[partes.length - 1][0] : "")).toUpperCase();
}

function desenharApp() {
  $("#conta-nome").textContent = E.nome || E.usuario || "—";
  $("#conta-nome").dataset.dica = E.nome || E.usuario || "";
  $("#conta-avatar").textContent = iniciais(E.nome || E.usuario);
  const semRede = E.online === false || E.offline;
  $(".conta").classList.toggle("sem-rede", semRede);
  $("#conta-estado span").textContent = semRede ? "Sem internet" : "Online";
  $("#faixa-offline").hidden = !semRede;
  $(".lateral-marca span").textContent = E.demo ? "Lazer & Sport · demo" : "Lazer & Sport";

  // a conferência dos jogos: o cartão diz só o que é verdade agora
  desenharConferencia(semRede);

  // a versão do próprio Gerador e os avisos importantes
  desenharVersao(semRede);
  $("#avisos").innerHTML = (E.avisos || []).map((a) => `
    <div class="faixa faixa-aviso">${ico("alerta")}<span>${esc(a.texto)}</span></div>`).join("");

  desenharGerar();
  desenharPC();
  desenharDoca();
  if (pagina === "maquinas" && maquinas.sujo) carregarMaquinas();
  // os diagramas saem do código baixado: quando a sincronização anda, a página se refaz sozinha
  const s = E.sync || {};
  const marca = `${s.ativo ? 1 : 0}|${s.feitos}|${s.n}|${(E.jogos || []).length}`;
  if (pagina === "diagramas" && marca !== diag.marca) carregarDiagramas();
}

function irPara(nova) {
  pagina = nova;
  $$("#nav button").forEach((b) => b.classList.toggle("ativo", b.dataset.pagina === nova));
  $$(".pagina").forEach((p) => p.classList.toggle("ativa", p.id === `pagina-${nova}`));
  $(".principal").scrollTop = 0;
  if (nova === "maquinas") carregarMaquinas();
  if (nova === "historico") carregarHistorico();
  if (nova === "diagramas") carregarDiagramas();
  if (nova === "pc") { desenharPC(); pintarLog(); }
  desenharDoca();
}
$("#nav").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-pagina]");
  if (b) irPara(b.dataset.pagina);
});

$("#btn-sair").addEventListener("click", async () => {
  if (!(await confirmar({ titulo: "Sair da conta?", texto: "Para usar o Gerador de novo será preciso entrar com usuário e senha.", sim: "Sair" }))) return;
  const r = await POST("/api/sair");
  if (!r.ok) toast(r.erro || "Não consegui sair.", "ruim");
  $("#login-usuario").dataset.posto = "";
  carregarEstado();
});

$("#btn-reconectar").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.disabled = true; b.textContent = "Tentando…";
  const r = await POST("/api/reconectar");
  b.disabled = false; b.textContent = "Tentar agora";
  toast(r.ok ? "Conectado de novo." : (r.offline ? "Ainda sem internet." : r.erro || "Não consegui reconectar."), r.ok ? "bom" : "ruim");
  carregarEstado();
});

// ---- a conferência dos jogos (cartão embaixo, à esquerda)
// O cartão mostra o que o programa está fazendo e, parado, o resultado da ÚLTIMA
// conferência de verdade: em dia, o que atualizou, ou o que deu erro e por quê.
const conferencia = { vista: -1, pedida: false, erroAvisado: "" };

function quandoConferiu(s) {
  const d = new Date();
  const hoje = `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`;
  return s.dia && s.dia !== hoje ? `em ${s.dia} às ${s.quando}` : `às ${s.quando}`;
}

function desenharConferencia(semRede) {
  const s = E.sync || {};
  const erros = s.erros || [], novos = (s.baixados || []).length + (s.atualizados || []).length;
  let classe = "", titulo, sub, dica = "Conferir agora se saiu versão nova dos jogos";
  if (s.ativo) {
    classe = " rodando";
    if (s.fase === "baixando" && s.total) {
      titulo = "Baixando atualização";
      sub = `${s.jogo || "jogo"} · ${Math.min((s.feitos || 0) + 1, s.total)} de ${s.total}`;
    } else {
      titulo = "Conferindo os jogos";
      sub = s.total ? `${s.feitos || 0} de ${s.total}` : "vendo se saiu versão nova";
    }
    dica = "Conferindo agora…";
  } else if (semRede) {
    classe = " parado"; titulo = "Jogos sem conferir"; sub = "volta com a internet";
    dica = s.quando ? `Última conferência ${quandoConferiu(s)}. Sem internet não dá para conferir.` : "Sem internet não dá para conferir.";
  } else if (s.pendente) {
    classe = " parado"; titulo = "Conferência interrompida"; sub = "tento de novo em 5 min";
    dica = "A conferência parou no meio. Clique para tentar agora.";
  } else if (!s.quando) {
    titulo = "Jogos"; sub = "ainda não conferidos";
  } else if (erros.length) {
    classe = " parado";
    titulo = erros.length === 1 ? `${erros[0].jogo || "Jogos"}: erro` : `${erros.length} jogos com erro`;
    sub = `conferido ${quandoConferiu(s)}`;
    dica = `${s.resumo} Clique para conferir de novo.`;
  } else {
    titulo = "Jogos em dia";
    sub = novos ? `${novos === 1 ? "1 atualizado" : novos + " atualizados"} ${quandoConferiu(s)}` : `conferido ${quandoConferiu(s)}`;
    dica = `${s.resumo || "Todos os jogos estão em dia."} Clique para conferir de novo.`;
  }
  $("#sync-ico").className = "sync-ico" + classe;
  $("#sync-titulo").textContent = titulo;
  $("#sync-sub").textContent = sub;
  $("#sync-cartao").dataset.dica = dica;

  // terminou uma conferência: conta o resultado (a pedida, sempre; a automática, só se houve novidade)
  const n = s.n || 0;
  if (conferencia.vista < 0) conferencia.vista = n;
  else if (n !== conferencia.vista && !s.ativo) {
    conferencia.vista = n;
    const textoErros = erros.map((e) => `${e.jogo}|${e.erro}`).join("\n");
    const novidade = novos > 0 || (erros.length && textoErros !== conferencia.erroAvisado);
    if (conferencia.pedida || novidade) toast(s.resumo || "Jogos conferidos.", erros.length ? "ruim" : "bom");
    conferencia.erroAvisado = textoErros;
    conferencia.pedida = false;
  }
}

$("#sync-cartao").addEventListener("click", async () => {
  const r = await POST("/api/sincronizar");
  if (!r.ok) return void toast(r.erro || "Não consegui conferir agora.", "ruim");
  conferencia.pedida = true;   // o resultado aparece quando a conferência terminar
});

// ---- a versão do próprio Gerador
// O programa confere sozinho (ao entrar e de tempos em tempos) se o site publicou versão nova,
// baixa, confere o arquivo e se troca. Aqui a tela só mostra em que pé isso está.
const TEM_NOVA = new Set(["manual", "baixando", "pronta", "aplicando", "reabrindo", "erro"]);
let avisouAtualizado = false;

const megas = (n) => `${(n / 1048576).toFixed(1).replace(".", ",")} MB`;
const porcento = (a) => (a.total ? Math.min(100, Math.floor((a.feito / a.total) * 100)) : 0);

function textoDaVersao(a, semRede) {
  const v = E.app.versao, veio = E.app.atualizado_de;
  switch (a.fase) {
    case "manual": return `Saiu a versão ${a.versao}. Este programa não se troca sozinho: baixe a nova.`;
    case "baixando": return `Saiu a versão ${a.versao}. Baixando… ${a.total ? porcento(a) + "%" : ""}`;
    case "pronta": return `A versão ${a.versao} está baixada e conferida. A troca leva alguns segundos.`;
    case "aplicando": return `Trocando o programa pela versão ${a.versao}…`;
    case "reabrindo": return `Abrindo a versão ${a.versao}…`;
    case "erro": return a.erro || `Não consegui atualizar para a versão ${a.versao}.`;
    default:
      if (a.obrigatoria) return `Esta versão não funciona mais com o site. ${a.automatica ? "Atualize" : "Baixe a nova"} para continuar.`;
      if (a.sabe) return `Você está na versão mais nova${veio ? ` (atualizada agora; era a ${veio})` : ""}. Conferido às ${a.conferido}.`;
      if (semRede) return `Versão ${v}. Sem internet não dá para conferir se saiu outra.`;
      return a.conferido ? `Versão ${v}. O site não informou qual é a versão publicada.` : `Versão ${v}.`;
  }
}

function desenharVersao(semRede) {
  const a = E.atualizacao || {}, v = E.app.versao;
  const nova = TEM_NOVA.has(a.fase), ruim = a.fase === "erro" || (!nova && a.obrigatoria);
  const ocupado = a.fase === "aplicando" || a.fase === "reabrindo";

  // a etiqueta ao lado do nome
  const chip = $("#versao-chip");
  chip.textContent = `v${v}`;
  chip.classList.toggle("nova", nova || !!a.obrigatoria);
  chip.dataset.dica = nova ? `Saiu a versão ${a.versao} do Gerador` : a.sabe ? "Você está na versão mais nova" : "Versão do Gerador";

  // a faixa no alto (só quando há o que fazer; o download em segundo plano não incomoda)
  const botao = (acao, texto, primario) => `<button class="btn ${primario ? "btn-primario" : "btn-fantasma"} btn-pequeno" data-acao="${acao}">${texto}</button>`;
  const fimDaFrase = a.obrigatoria ? " Esta versão já não funciona com o site." : "";
  let faixa = "";
  if (a.fase === "pronta") {
    faixa = `${ico("brilho")}<span><b>A versão ${esc(a.versao)} do Gerador está pronta.</b> A troca leva alguns segundos e o programa reabre sozinho.${fimDaFrase}</span>${botao("aplicar", "Reiniciar e atualizar", true)}`;
  } else if (a.fase === "erro") {
    faixa = `${ico("alerta")}<span><b>${a.etapa === "trocar" ? "Não consegui trocar para a" : "Não consegui baixar a"} versão ${esc(a.versao)} do Gerador.</b> ${esc(a.erro)}${fimDaFrase}</span>` +
      botao("aplicar", "Tentar de novo", true);
  } else if (a.fase === "manual") {
    faixa = `${ico("brilho")}<span><b>Saiu a versão ${esc(a.versao)} do Gerador.</b>${fimDaFrase}</span>${botao("site", "Baixar a nova", true)}`;
  } else if (a.fase === "baixando" && !a.ao_entrar && a.obrigatoria) {
    faixa = `${ico("baixar")}<span><b>Baixando a versão ${esc(a.versao)} do Gerador.</b>${fimDaFrase}</span>`;
  } else if (!nova && a.obrigatoria) {
    faixa = `${ico("alerta")}<span><b>Esta versão do Gerador não funciona mais com o site.</b> ${a.automatica ? "Atualize" : "Baixe a nova"} para continuar.</span>` +
      (a.automatica ? botao("aplicar", "Atualizar agora", true) : botao("site", "Baixar a nova"));
  }
  $("#faixa-versao").innerHTML = faixa ? `<div class="faixa faixa-versao${ruim ? " ruim" : ""}">${faixa}</div>` : "";

  // o cartão em Este PC
  $("#pc-versao").className = `cartao vidro cartao-largo cartao-versao${ruim ? " ruim" : nova ? " nova" : ""}`;
  $("#ver-ico").className = `cartao-ico${a.fase === "baixando" || ocupado ? " rodando" : ""}`;
  $("#ver-ico").innerHTML = ico(ruim ? "alerta" : a.fase === "baixando" || ocupado ? "atualizar" : nova ? "brilho" : "ok");
  $("#ver-titulo").textContent = `Gerador ${v}`;
  $("#ver-estado").textContent = textoDaVersao(a, semRede);
  $("#ver-barra").hidden = a.fase !== "baixando";
  $("#ver-barra").classList.toggle("indefinida", !a.total);
  $("#ver-barra i").style.width = `${porcento(a)}%`;
  const aplicar = $("#ver-aplicar"), conferir = $("#ver-conferir");
  const rotulo = { pronta: "Reiniciar e atualizar", erro: "Tentar de novo", manual: "Baixar a nova" }[a.fase] || (!a.obrigatoria ? "" : a.automatica ? "Atualizar agora" : "Baixar a nova");
  aplicar.hidden = !rotulo;
  aplicar.dataset.acao = a.fase === "manual" || (!nova && a.obrigatoria && !a.automatica) ? "site" : "aplicar";
  $("span", aplicar).textContent = rotulo;
  conferir.hidden = a.fase === "baixando" || ocupado;
  conferir.disabled = !!semRede;
}

// a troca em andamento (vale em qualquer tela) e o aviso de que o programa acabou de se atualizar
function desenharTroca() {
  const a = E.atualizacao || {};
  const baixando = a.fase === "baixando" && a.ao_entrar && E.fase === "app";
  const trocando = a.fase === "aplicando" || a.fase === "reabrindo";
  const veu = $("#veu-versao");
  veu.hidden = !(baixando || trocando);
  if (!veu.hidden) {
    $("#vv-texto").textContent = baixando ? `Saiu a versão ${a.versao}. Baixando…`
      : a.fase === "aplicando" ? `Trocando o programa pela versão ${a.versao}…`
        : `Pronto. Abrindo a versão ${a.versao}…`;
    $("#vv-depois").hidden = !baixando;
    pintarDownloadDaVersao();
  }
  if (E.app.atualizado_de && !avisouAtualizado && E.fase !== "abrindo") {
    avisouAtualizado = true;
    toast(`Gerador atualizado para a versão ${E.app.versao}.`, "bom");
  }
}

function pintarDownloadDaVersao() {
  const a = E?.atualizacao || {};
  const baixando = a.fase === "baixando";
  const barra = $("#vv-barra");
  barra.classList.toggle("indefinida", !(baixando && a.total));
  $("i", barra).style.width = baixando ? `${porcento(a)}%` : "";
  // na troca não há conta para mostrar: a espera é o Windows conferindo o programa novo (não é travamento)
  $("#vv-conta").textContent = baixando && a.total ? `${megas(a.feito)} de ${megas(a.total)}`
    : a.fase === "aplicando" ? "O Windows confere o programa novo antes de abrir. Pode levar um ou dois minutos." : "";
  if (baixando) {
    $("#ver-barra i").style.width = `${porcento(a)}%`;
    if (E.fase === "app") $("#ver-estado").textContent = textoDaVersao(a, false);
  }
}

async function pedirTroca(botao) {
  if (botao) botao.disabled = true;
  const r = await POST("/api/atualizacao-aplicar");
  if (botao) botao.disabled = false;
  if (!r.ok) toast(r.erro || "Não consegui atualizar agora.", "ruim");
  else if (r.fase === "") toast("O site ainda não tem a versão nova para entregar. Tente de novo daqui a pouco.");
  carregarEstado();
}

async function baixarPeloSite() {
  const r = await POST("/api/versao-nova");
  if (!r.ok) toast(r.erro || "Não consegui abrir o download.", "ruim");
}

$("#faixa-versao").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-acao]");
  if (!b) return;
  if (b.dataset.acao === "aplicar") pedirTroca(b);
  else baixarPeloSite();
});
$("#ver-aplicar").addEventListener("click", (e) => {
  if (e.currentTarget.dataset.acao === "site") baixarPeloSite();
  else pedirTroca(e.currentTarget);
});
$("#ver-conferir").addEventListener("click", async (e) => {
  const b = e.currentTarget;
  b.disabled = true; b.classList.add("rodando");
  const r = await POST("/api/atualizacao-conferir");
  b.disabled = false; b.classList.remove("rodando");
  if (!r.ok) toast(r.erro || "Não consegui conferir agora.", "ruim");
  else if (r.fase) toast(`Saiu a versão ${r.versao} do Gerador.`, "bom");
  else if (r.sabe) toast(`Você já está na versão mais nova (${E.app.versao}).`, "bom");
  else toast("O site não informou qual é a versão publicada.");
  carregarEstado();
});
$("#versao-chip").addEventListener("click", () => irPara("pc"));
$("#vv-depois").addEventListener("click", async () => {
  await POST("/api/atualizacao-depois");
  toast("Tudo bem. A versão nova fica pronta e entra na próxima vez que o Gerador abrir.");
  carregarEstado();
});

// ------------------------------------------------------------------ GERAR: formulário
const jogoAtual = () => (E?.jogos || []).find((j) => j.slug === sel.jogo);
const varianteAtual = () => (jogoAtual()?.variantes || []).find((v) => v.id === sel.variante);
const tipoDe = (v) => (v?.plataforma === "android" ? "APK" : "EXE");

function siglaDe(titulo) {
  const p = String(titulo).trim().split(/\s+/);
  return (p[0][0] + (p[1] ? p[1][0] : p[0][1] || "")).toUpperCase();
}

function capaHtml(jogo) {
  if (CAPAS.has(jogo.slug)) {
    return `<img${CAPA_INTEIRA.has(jogo.slug) ? ' class="inteira"' : ""} src="img/capas/${esc(jogo.slug)}.webp" alt="" draggable="false">`;
  }
  if (jogo.capa) {  // a foto do próprio jogo; "v" muda quando a foto muda (commit novo) e a tela troca
    return `<img src="capa/${encodeURIComponent(jogo.slug)}?v=${encodeURIComponent(jogo.capa)}" alt="" draggable="false" data-sigla="${esc(siglaDe(jogo.titulo))}">`;
  }
  return `<span class="jogo-sigla">${esc(siglaDe(jogo.titulo))}</span>`;
}
// a foto enche o cartão? (as artes de fundo transparente aparecem inteiras; as iniciais não são foto)
const fotoCheia = (jogo) => (CAPAS.has(jogo.slug) ? !CAPA_INTEIRA.has(jogo.slug) : !!jogo.capa);
// qual foto está desenhada: mudou o jogo OU a foto dele, desenha de novo
const chaveDaCapa = (jogo) => `${jogo.slug}|${jogo.capa || ""}`;

function desenharGerar() {
  const jogos = E.jogos || [];
  if (!prefsAplicadas && jogos.length) {
    prefsAplicadas = true;
    const comVersao = jogos.filter((j) => j.variantes.length);
    const preferido = comVersao.find((j) => j.slug === E.prefs.jogo) || comVersao[0];
    sel.jogo = preferido ? preferido.slug : "";
    const v = preferido?.variantes.find((x) => x.id === E.prefs.variante) || preferido?.variantes[0];
    sel.variante = v ? v.id : "";
    $("#g-estab").value = E.prefs.estabelecimento || "";
    $("#g-pasta").value = E.prefs.pasta_saida || "";
    $("#g-unica").checked = E.prefs.modo_chave === "unica";
  }
  const assinatura = JSON.stringify(jogos.map((j) => [j.slug, j.variantes.map((v) => v.id)]));
  if (assinatura !== assinaturaJogos) {
    assinaturaJogos = assinatura;
    if (!jogoAtual() || !jogoAtual().variantes.length) {
      const primeiro = jogos.find((j) => j.variantes.length);
      sel.jogo = primeiro ? primeiro.slug : "";
      sel.variante = primeiro ? primeiro.variantes[0].id : "";
      $("#g-semtrava").checked = false;  // o jogo escolhido saiu da lista: a seleção nova nasce COM a trava
    }
    $("#jogos").innerHTML = jogos.map((j, i) => `
      <button class="jogo${j.variantes.length ? "" : " sem"}" data-slug="${esc(j.slug)}" data-capa="${esc(j.capa || "")}" style="--cor:${esc(j.cor)};animation-delay:${i * 35}ms"
              ${j.variantes.length ? "" : `data-dica="${esc(j.sem_montagem || "Ainda não dá para montar este jogo.")}" aria-disabled="true"`}>
        <span class="jogo-ok">${ico("ok")}</span>
        <span class="jogo-capa${fotoCheia(j) ? " cheia" : ""}">${capaHtml(j)}</span>
        <span class="jogo-nome">${esc(j.titulo)}</span>
      </button>`).join("") || `<p class="suave">Nenhum jogo disponível ainda.</p>`;
    // a grade escolhe sozinha quantas colunas usar (ver .jogos no CSS): aqui vão as linhas de cada opção
    for (let colunas = 3; colunas <= 8; colunas++) {
      $("#jogos").style.setProperty(`--r${colunas}`, Math.max(1, Math.ceil(jogos.length / colunas)));
    }
    desenharVersoes();
  }
  // a foto que chega depois (o código do jogo acabou de baixar, ou a arte mudou no GitHub) entra no
  // cartão dela, sem redesenhar a grade inteira
  for (const cartao of $$("#jogos .jogo")) {
    const j = jogos.find((x) => x.slug === cartao.dataset.slug);
    if (!j || (cartao.dataset.capa || "") === (j.capa || "")) continue;
    cartao.dataset.capa = j.capa || "";
    const capa = $(".jogo-capa", cartao);
    capa.classList.toggle("cheia", fotoCheia(j));
    capa.innerHTML = capaHtml(j);
  }
  $$("#jogos .jogo").forEach((b) => b.classList.toggle("ativo", b.dataset.slug === sel.jogo));
  atualizarOpcoes();

  // qual das quatro vistas mostrar
  const t = E.tarefa && E.tarefa.tipo === "gerar" ? E.tarefa : null;
  if (t) vista = "andamento";
  else if (vista === "andamento") vista = E.resultado ? "pronto" : (ultimaFalha ? "falha" : "form");
  $("#gerar-form").hidden = vista !== "form";
  $("#gerar-andamento").hidden = vista !== "andamento";
  $("#gerar-pronto").hidden = vista !== "pronto";
  $("#gerar-falha").hidden = vista !== "falha";
  if (t) desenharAndamento(t);
  if (vista === "pronto" && E.resultado) desenharPronto(E.resultado);
}

function desenharVersoes() {
  const jogo = jogoAtual();
  $("#versoes").innerHTML = (jogo?.variantes || []).map((v, i) => `
    <button class="versao${v.id === sel.variante ? " ativo" : ""}" data-id="${esc(v.id)}" style="animation-delay:${i * 50}ms">
      <span class="versao-ico${v.plataforma === "android" ? "" : " win"}">${ico(v.plataforma === "android" ? "android" : "windows")}</span>
      <span class="versao-txt"><b data-dica="${esc(v.aparelho || v.nome)}" data-so-cortado>${esc(v.aparelho || v.nome)}</b><small>${tipoDe(v)} · Godot ${esc(v.motor)}</small></span>
      <i class="versao-radio"></i>
    </button>`).join("");
}

// "Sem a trava do serial": NUNCA vem das preferências nem fica guardada. Nasce desligada e volta a
// ficar desligada depois de cada pedido (feito ou desistido), quando se troca de jogo e quando se
// pede "gerar de novo" o jogo de uma máquina; e o pedido só sai com um "sim".
function semTrava() { return $("#g-semtrava").checked; }
function desligarSemTrava() {
  if (!semTrava()) return;
  $("#g-semtrava").checked = false;
  atualizarOpcoes();
}

function atualizarOpcoes() {
  const v = varianteAtual();
  const livre = semTrava();
  if (livre) { $("#g-cripto").checked = true; $("#g-unica").checked = false; }  // sem trava: criptografia obrigatória
  $("#g-cripto").disabled = livre;
  $("#g-unica").disabled = livre;
  $("#g-cripto").closest(".linha-opcao").classList.toggle("travada", livre);
  $("#g-unica").closest(".linha-opcao").classList.toggle("travada", livre);
  $("#linha-semtrava").classList.toggle("perigo", livre);
  $("#semtrava-info").textContent = livre
    ? "LIGADA: o arquivo abre em qualquer aparelho. Desliga sozinha depois de gerar."
    : "Desligada: o jogo sai com a trava, como deve ser. Ligue só para demonstração.";
  $("#aviso-semtrava").hidden = !livre;
  $("#titulo-maquina").textContent = livre ? "Sem máquina (demonstração)" : "De quem é a máquina?";
  $("#seg-maquina").hidden = livre;
  $("#campos-nova").hidden = livre || sel.modo !== "nova";
  $("#campos-existe").hidden = livre || sel.modo !== "existe";
  $("#btn-gerar").classList.toggle("sem-trava", livre);
  const cripto = $("#g-cripto").checked;
  const unica = $("#g-unica").checked;
  const info = $("#cripto-info");
  const pronto = !!(v && v.motor_pronto);   // há motor pronto para baixar: nada de compilar neste PC
  $("#g-cripto").closest(".linha-opcao").classList.toggle("desligada", !cripto);
  if (!cripto) {
    info.className = "atencao"; info.textContent = "Desligada: o código do jogo fica legível. Só em emergência.";
  } else if (unica) {
    info.className = "info"; info.textContent = pronto
      ? "Chave única: o motor sai com uma chave só desta máquina."
      : "Chave única: o motor é recompilado só para esta máquina.";
  } else if (v && v.pool > 0) {
    info.className = "bom"; info.textContent = "Pronta neste PC. Cada máquina usa uma chave.";
  } else {
    info.className = "info"; info.textContent = pronto
      ? "Primeira vez deste motor: o Gerador baixa o motor pronto (poucos minutos, uma vez só)."
      : "Primeira vez deste motor: o Gerador prepara sozinho (30 a 60 min, uma vez só).";
  }
  $("#unica-info").textContent = pronto
    ? "O motor sai com uma chave só dela. O mais seguro."
    : "Recompila o motor só para ela. Mais seguro, bem mais demorado.";
  $("#btn-gerar-texto").textContent = v ? `Gerar ${tipoDe(v)}${livre ? " sem a trava" : ""}` : "Gerar";
  $("#btn-gerar").disabled = !v;
  const jogo = jogoAtual();
  const resumo = $("#resumo");
  resumo.classList.toggle("vazio-resumo", !(v && jogo));
  if (v && jogo) {
    resumo.style.setProperty("--cor", jogo.cor);
    if (resumo.dataset.slug !== chaveDaCapa(jogo)) { resumo.dataset.slug = chaveDaCapa(jogo); $("#resumo-capa").innerHTML = capaHtml(jogo); }
    $("#resumo-jogo").textContent = jogo.titulo;
    $("#resumo-detalhe").textContent = v.aparelho || v.nome;
    $("#resumo-tipo").innerHTML = `${ico(v.plataforma === "android" ? "android" : "windows")}${tipoDe(v)}`;
  } else {
    resumo.dataset.slug = ""; $("#resumo-capa").innerHTML = ""; $("#resumo-tipo").innerHTML = "";
    $("#resumo-jogo").textContent = "Escolha um jogo"; $("#resumo-detalhe").textContent = "para começar";
  }
  $("#gerar-resumo").textContent = livre ? "Sai SEM a trava: abre em qualquer aparelho. O código continua criptografado."
                                         : "Sai pronto para instalar, com o serial dentro.";
}

$("#jogos").addEventListener("click", (e) => {
  const b = e.target.closest(".jogo:not(.sem)");
  if (!b) return;
  sel.jogo = b.dataset.slug;
  sel.variante = jogoAtual()?.variantes[0]?.id || "";
  $$("#jogos .jogo").forEach((x) => x.classList.toggle("ativo", x === b));
  $("#g-semtrava").checked = false;  // outro jogo: volta a ser COM a trava
  desenharVersoes();
  atualizarOpcoes();
});
$("#versoes").addEventListener("click", (e) => {
  const b = e.target.closest(".versao");
  if (!b) return;
  sel.variante = b.dataset.id;
  $$("#versoes .versao").forEach((x) => x.classList.toggle("ativo", x === b));
  $("#g-semtrava").checked = false;  // outro aparelho: volta a ser COM a trava
  atualizarOpcoes();
});

function definirModo(modo) {
  sel.modo = modo;
  $("#seg-maquina").dataset.valor = modo;
  $$("#seg-maquina button").forEach((b) => b.classList.toggle("ativo", b.dataset.valor === modo));
  $("#campos-nova").hidden = modo !== "nova" || semTrava();
  $("#campos-existe").hidden = modo !== "existe" || semTrava();
  limparErroGerar();
}
$("#seg-maquina").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-valor]");
  if (b) { definirModo(b.dataset.valor); (b.dataset.valor === "nova" ? $("#g-estab") : $("#g-busca")).focus(); }
});
$("#g-cripto").addEventListener("change", atualizarOpcoes);
$("#g-unica").addEventListener("change", atualizarOpcoes);
$("#g-semtrava").addEventListener("change", () => { limparErroGerar(); atualizarOpcoes(); });
$("#btn-comtrava").addEventListener("click", desligarSemTrava);
["g-estab", "g-apelido", "g-busca"].forEach((id) => $("#" + id).addEventListener("input", limparErroGerar));
["g-estab", "g-apelido", "g-busca"].forEach((id) => $("#" + id).addEventListener("keydown", (e) => { if (e.key === "Enter") gerar(); }));

$("#btn-pasta").addEventListener("click", async () => {
  const r = await POST("/api/escolher-pasta");
  if (r.ok) $("#g-pasta").value = r.pasta;
  else if (r.erro) toast(r.erro, "ruim");
});

function limparErroGerar() {
  $("#gerar-erro").hidden = true;
  $$(".gerar-dir .campo").forEach((c) => c.classList.remove("invalido"));
}
function erroGerar(texto, campo) {
  const el = $("#gerar-erro");
  el.textContent = texto; el.hidden = false;
  el.style.animation = "none"; void el.offsetWidth; el.style.animation = "";
  const alvo = campo === "estabelecimento" ? $("#g-estab") : campo === "busca" ? $("#g-busca") : null;
  if (alvo) { alvo.closest(".campo").classList.add("invalido"); alvo.focus(); }
}

function montarPedido() {
  const pasta_saida = $("#g-pasta").value.trim();
  if (semTrava()) {  // sem máquina, sem serial; criptografia obrigatória
    return { jogo: sel.jogo, variante: sel.variante, sem_trava: true, nova: true, estabelecimento: "", apelido: "",
             busca: "", criptografar: true, modo_chave: "pool", pasta_saida };
  }
  const nova = sel.modo === "nova";
  return {
    jogo: sel.jogo, variante: sel.variante, sem_trava: false, nova,
    estabelecimento: $("#g-estab").value.trim(), apelido: $("#g-apelido").value.trim(),
    busca: $("#g-busca").value.trim(),
    criptografar: $("#g-cripto").checked, modo_chave: $("#g-unica").checked ? "unica" : "pool",
    pasta_saida,
  };
}

// O aviso da primeira vez de um motor neste PC: com o motor pronto é um download; sem ele, compilar.
function avisoPrimeiraVez(v) {
  return v && v.motor_pronto
    ? "\nÉ a primeira vez deste motor neste PC: antes, baixo o motor pronto (poucos minutos, uma vez só)."
    : "\nÉ a primeira vez deste motor neste PC: antes, preparo a criptografia (30 a 60 minutos, uma vez só). Pode deixar aberto.";
}

// O "sim" de quem pediu sem a trava. Sem ele o pedido não sai -- nem no "Tentar de novo".
function confirmarSemTrava(jogo, v, primeiraVez) {
  const tipo = v ? tipoDe(v) : "arquivo";
  const linhas = [
    `O ${tipo} de ${jogo ? jogo.titulo : "este jogo"} vai abrir em QUALQUER aparelho, sem pedir serial, e pode ser copiado à vontade.`,
    "\nNenhuma máquina é criada e o arquivo sai com SEM-TRAVA no nome. O código continua criptografado.",
    "\nUse só para demonstração. Para máquina de cliente, cancele e gere com a trava.",
  ];
  if (primeiraVez) linhas.push(avisoPrimeiraVez(v));
  return confirmar({ titulo: "Gerar SEM a trava do serial?", texto: linhas.join("\n"), atencao: true, perigo: true,
                     sim: "Gerar sem a trava", nao: "Cancelar" });
}

async function gerar() {
  if (E?.tarefa) { toast("Espere terminar o que está rodando.", "ruim"); return; }
  limparErroGerar();
  const jogo = jogoAtual(), v = varianteAtual();
  if (!jogo || !v) return erroGerar("Escolha o jogo e o aparelho.");
  const p = montarPedido();
  if (p.sem_trava) {
    const sim = await confirmarSemTrava(jogo, v, !(v.pool > 0));
    desligarSemTrava();  // vale para ESTE pedido só (e desistir desliga): a próxima montagem volta a ser com a trava
    if (!sim) return;
    return enviarPedido(p);
  }
  if (p.nova && !p.estabelecimento) return erroGerar("Digite o nome do estabelecimento.", "estabelecimento");
  if (!p.nova && !p.busca) return erroGerar("Digite o Nº da máquina ou o serial.", "busca");

  if (!p.criptografar && !(await confirmar({
    titulo: "Gerar sem criptografia?", atencao: true, sim: "Gerar assim mesmo",
    texto: "O código do jogo fica legível para quem abrir o arquivo. Use só em emergência." }))) return;
  if (p.criptografar && p.modo_chave === "unica" && !v.motor_pronto && !(await confirmar({
    titulo: "Chave única desta máquina", sim: "Continuar",
    texto: "O motor do Godot será recompilado só para esta máquina. É o mais seguro, mas demora bastante." }))) return;

  const primeiraVez = p.criptografar && p.modo_chave !== "unica" && !(v.pool > 0);
  const linhas = [];
  if (p.nova) linhas.push(`Vou criar uma máquina nova de ${jogo.titulo} em “${p.estabelecimento}” e gerar o ${tipoDe(v)}.`);
  else linhas.push(`Vou gerar de novo o ${tipoDe(v)} de ${jogo.titulo} para a máquina ${p.busca} (o serial continua o mesmo).`);
  if (primeiraVez) linhas.push(avisoPrimeiraVez(v));
  if (!(await confirmar({ titulo: p.nova ? "Criar a máquina e gerar?" : "Gerar de novo?", texto: linhas.join("\n"),
    sim: p.nova ? "Criar e gerar" : "Gerar" }))) return;
  enviarPedido(p);
}

async function enviarPedido(p) {
  ultimoPedido = p;
  ultimaFalha = null;
  demora = false;
  const botao = $("#btn-gerar");
  botao.disabled = true;
  const r = await POST("/api/gerar", p);
  botao.disabled = false;
  if (!r.ok) {
    if (vista !== "form") { vista = "form"; desenharGerar(); }
    erroGerar(r.erro || "Não consegui começar.", r.campo);
    if (r.offline) carregarEstado();
    return;
  }
  maquinas.sujo = true;
  vista = "andamento";
  temNovidade("");
  carregarEstado();
}
$("#btn-gerar").addEventListener("click", gerar);

// ------------------------------------------------------------------ GERAR: andamento
function tempoFmt(seg) {
  seg = Math.max(0, Math.floor(seg));
  const h = Math.floor(seg / 3600), m = Math.floor((seg % 3600) / 60), s = seg % 60;
  const dd = (n) => String(n).padStart(2, "0");
  return h ? `${h}:${dd(m)}:${dd(s)}` : `${dd(m)}:${dd(s)}`;
}

function desenharAndamento(t) {
  const pedido = ultimoPedido || {};
  const jogo = (E.jogos || []).find((j) => j.slug === (pedido.jogo || sel.jogo)) || jogoAtual();
  const v = jogo?.variantes.find((x) => x.id === (pedido.variante || sel.variante));
  const capa = $("#and-capa");
  if (jogo && capa.dataset.slug !== chaveDaCapa(jogo)) {
    capa.dataset.slug = chaveDaCapa(jogo);
    capa.style.setProperty("--cor", jogo.cor);
    capa.innerHTML = `${capaHtml(jogo)}<div class="capa-rotulo"><b>${esc(jogo.titulo)}</b>${esc(v ? (v.aparelho || v.nome) : "")}</div>`;
  }
  $("#and-sobre").textContent = v ? `Gerando ${tipoDe(v)}` : "Gerando";
  $("#and-titulo").textContent = pedido.sem_trava ? "Sem a trava do serial"
    : pedido.nova === false ? `Máquina ${pedido.busca}` : (pedido.estabelecimento || t.titulo);
  const lista = $("#and-passos");
  const chaves = t.passos.map((p) => p.chave).join(",");
  if (lista.dataset.chaves !== chaves) {
    lista.dataset.chaves = chaves;
    lista.innerHTML = t.passos.map((p) => `<li data-chave="${esc(p.chave)}"><span class="passo-marca">${ico("ok")}</span>${esc(p.nome)}</li>`).join("");
  }
  atualizarProgresso(t);
}

function atualizarProgresso(t) {
  const indice = t.passos.findIndex((p) => p.chave === t.passo);
  $$("#and-passos li").forEach((li, i) => {
    li.classList.toggle("feito", indice > i);
    li.classList.toggle("atual", indice === i);
  });
  const barra = $("#and-barra");
  const temTotal = t.total > 0;
  barra.classList.toggle("indefinida", !temTotal);
  $("i", barra).style.width = temTotal ? `${Math.min(100, Math.max(2, (t.feito / t.total) * 100)).toFixed(1)}%` : "";
  let etapa = t.etapa || "";
  if (temTotal) etapa += ` — ${Math.round((t.feito / t.total) * 100)}%`;
  if (/Baixando/.test(etapa) && t.feito > 1e5) {
    // sem o tamanho total (o GitHub não diz o de um jogo) os MB que já chegaram são o avanço
    const mb = (n) => (n / 1048576).toLocaleString("pt-BR", { maximumFractionDigits: 1 });
    etapa += temTotal ? ` (${mb(t.feito)} de ${mb(t.total)} MB)` : ` — ${mb(t.feito)} MB`;
  }
  $("#and-etapa").textContent = etapa;
  if (/primeira vez|Compilando o motor|chave única/i.test(t.etapa || "")) demora = true;
  if (!["pc", "cripto"].includes(t.passo)) demora = false;
  $("#and-demora").hidden = !demora;
}

// A última notícia do trabalho: sem nada novo por um tempo, a tela diz há quanto tempo (nunca fica muda).
const QUIETO = 20;
let novidade = { texto: "", em: Date.now() };
function pintarNovidade() {
  const quieto = Math.floor((Date.now() - novidade.em) / 1000);
  const linha = $("#and-vivo");
  linha.classList.toggle("quieto", quieto >= QUIETO);
  linha.textContent = quieto >= QUIETO
    ? `Trabalhando — última novidade há ${tempoFmt(quieto)}. Se travar, o Gerador para e diz o motivo.`
    : novidade.texto;
}
function temNovidade(texto) {
  novidade = { texto: texto ?? novidade.texto, em: Date.now() };
}

setInterval(() => {
  const t = E?.tarefa;
  if (!t) return;
  if (t.tipo === "gerar") pintarNovidade();
  const texto = tempoFmt(Date.now() / 1000 - t.inicio);
  if (t.tipo === "gerar") $("#and-tempo").textContent = texto;
}, 500);

$("#btn-cancelar").addEventListener("click", cancelarTarefa);
$("#doca-cancelar").addEventListener("click", (e) => { e.stopPropagation(); cancelarTarefa(); });
async function cancelarTarefa() {
  if (!(await confirmar({ titulo: "Cancelar?", texto: "O que está rodando será interrompido.", sim: "Cancelar agora", nao: "Continuar rodando", atencao: true }))) return;
  await POST("/api/cancelar");
  toast("Cancelando…");
}

// ------------------------------------------------------------------ GERAR: pronto / falha
function desenharPronto(r) {
  const caixa = $("#gerar-pronto");
  if (caixa.dataset.arquivo === r.arquivo + r.quando) return;
  caixa.dataset.arquivo = r.arquivo + r.quando;
  const livre = !!r.sem_trava;
  $("#pronto-sobre").textContent = livre ? "Pronto · só para demonstração" : "Pronto para instalar";
  $("#pronto-jogo").textContent = r.jogo;
  $("#pronto-maquina").hidden = livre;
  $("#pronto-serial").hidden = livre;
  $("#pronto-semtrava").hidden = !livre;
  $("#pronto-numero").textContent = r.numero ? `Nº ${r.numero}` : "Sem Nº";
  $("#pronto-serial span").textContent = r.serial;
  $("#pronto-serial").classList.remove("copiado");
  $("#pronto-chips").innerHTML = [
    `<span class="chip chip-azul">${ico(r.tipo === "APK" ? "android" : "windows")}${esc(r.tipo)}</span>`,
    livre ? `<span class="chip chip-vermelho">${ico("cadeado-aberto")}Sem trava</span>` : "",
    r.criptografado ? `<span class="chip chip-verde">${ico("cadeado")}Criptografado</span>`
                    : `<span class="chip chip-amarelo">${ico("cadeado-aberto")}Sem criptografia</span>`,
    r.tamanho ? `<span class="chip">${esc(r.tamanho)}</span>` : "",
    `<span class="chip chip-mono">${esc(r.nome_arquivo)}</span>`,
  ].join("");
  $("#pronto-lembrete").textContent = livre ? "Só para demonstração: não instale este arquivo em máquina de cliente."
    : r.numero ? `Escreva o Nº ${r.numero} dentro da máquina.` : "Anote o serial junto da máquina.";
  $("#pronto-avisos").innerHTML = (r.avisos || []).map((a) => `<div>⚠ ${esc(a)}</div>`).join("");
  // confete
  const cores = ["#3fd0ff", "#2f8bff", "#2ee59d", "#ffd23f", "#ff2d46", "#ffffff"];
  $("#confete").innerHTML = Array.from({ length: 34 }, (_, i) =>
    `<i style="left:${(i * 37 + 11) % 100}%;background:${cores[i % cores.length]};animation-delay:${(i % 9) * 0.07}s;` +
    `animation-duration:${1.7 + (i % 5) * 0.22}s;width:${6 + (i % 3) * 2}px"></i>`).join("");
}

$("#pronto-serial").addEventListener("click", async () => {
  if (await copiar($("#pronto-serial span").textContent, "Serial copiado.")) $("#pronto-serial").classList.add("copiado");
});
$("#pronto-abrir").addEventListener("click", async () => {
  const r = E?.resultado; if (!r) return;
  const resp = await POST("/api/abrir-pasta", { pasta: r.pasta, selecionar: r.arquivo });
  if (!resp.ok) toast(resp.erro, "ruim");
});
$("#pronto-outra").addEventListener("click", () => {
  vista = "form";
  definirModo("nova");
  $("#g-apelido").value = "";
  $("#g-busca").value = "";
  desenharGerar();
  $("#g-estab").focus(); $("#g-estab").select();
});

function mostrarFalha(fim) {
  ultimaFalha = fim;
  vista = "falha";
  const texto = String(fim.erro || "").split("\n\nO serial desta máquina JÁ FOI CRIADO")[0];
  $("#falha-titulo").textContent = fim.cancelado ? "Cancelado" : fim.offline ? "A internet caiu" : "Não deu para gerar";
  $("#falha-texto").textContent = fim.cancelado ? "A montagem foi interrompida." : texto;
  const maq = fim.maquina;
  $("#falha-maquina").hidden = !maq;
  if (maq) {
    const ref = maq.numero ? `Nº ${String(maq.numero).padStart(4, "0")}` : maq.serial;
    $("#falha-maquina-texto").innerHTML = `A máquina <b>${esc(ref)}</b> já foi criada no site. “Tentar de novo” aproveita o mesmo serial — não cria outra.`;
  }
  desenharGerar();
}
$("#falha-denovo").addEventListener("click", async () => {
  const maq = ultimaFalha?.maquina;
  const p = { ...(ultimoPedido || montarPedido()) };
  if (p.sem_trava) {  // pedir de novo sem a trava é confirmar de novo
    const jogo = (E.jogos || []).find((j) => j.slug === p.jogo);
    const v = jogo?.variantes.find((x) => x.id === p.variante);
    if (!(await confirmarSemTrava(jogo, v, false))) return;
    return enviarPedido(p);
  }
  if (maq) {
    p.nova = false;
    p.busca = String(maq.numero || maq.serial);
    definirModo("existe");
    $("#g-busca").value = p.busca;
  }
  enviarPedido(p);
});
$("#falha-voltar").addEventListener("click", () => {
  const maq = ultimaFalha?.maquina;
  if (maq) { definirModo("existe"); $("#g-busca").value = String(maq.numero || maq.serial); }
  ultimaFalha = null; vista = "form"; desenharGerar();
});

// ------------------------------------------------------------------ Máquinas
let buscaTimer = null;
async function carregarMaquinas() {
  if (!E || E.fase !== "app") return;
  maquinas.sujo = false;
  const q = $("#maq-busca").value.trim();
  $("#maq-atualizar").classList.add("rodando");
  const r = await GET("/api/maquinas?q=" + encodeURIComponent(q));
  $("#maq-atualizar").classList.remove("rodando");
  maquinas.carregado = true;
  const linhas = r.licencas || [];
  const cores = Object.fromEntries((E.jogos || []).map((j) => [j.slug, j.cor]));
  $("#maq-corpo").innerHTML = linhas.map((l, i) => {
    const num = l.numero_maquina ? String(l.numero_maquina).padStart(4, "0") : "—";
    const ultimo = l.ultimo_apk
      ? `<span class="chip ${l.ultimo_apk_criptografado ? "chip-verde" : "chip-amarelo"}">${ico(l.ultimo_apk_criptografado ? "cadeado" : "cadeado-aberto")}${esc(dataBr(l.ultimo_apk))}</span>`
      : `<span class="suave">ainda não gerado</span>`;
    return `<tr style="animation-delay:${Math.min(i, 14) * 18}ms" data-serial="${esc(l.serial)}" data-numero="${esc(l.numero_maquina || "")}" data-jogo="${esc(l.jogo || "")}" data-variante="${esc(l.ultima_variante || "")}">
      <td><span class="n-maq">${esc(num)}</span></td>
      <td class="mono">${esc(l.serial)}</td>
      <td><span class="jogo-cel" style="--cor:${esc(cores[l.jogo] || "#2f8bff")}"><i></i>${esc(l.jogo_titulo || l.jogo || "")}</span></td>
      <td class="local" data-dica="${esc([l.estabelecimento, l.apelido].filter(Boolean).join(" — "))}" data-so-cortado><b>${esc(l.estabelecimento || "—")}</b>${l.apelido ? `<small>${esc(l.apelido)}</small>` : ""}</td>
      <td>${ultimo}</td>
      <td class="c-acao"><span class="acoes-linha">
        <button class="btn-icone" data-acao="copiar" data-dica="Copiar o serial" aria-label="Copiar o serial">${ico("copiar")}</button>
        <button class="btn-icone" data-acao="regerar" data-dica="Gerar de novo o jogo desta máquina" aria-label="Gerar de novo o jogo desta máquina">${ico("raio")}</button>
      </span></td></tr>`;
  }).join("");
  const vazio = $("#maq-vazio");
  vazio.hidden = linhas.length > 0;
  if (!linhas.length) {
    vazio.innerHTML = r.ok === false && !r.offline
      ? `${ico("alerta")}<b>Não consegui carregar</b>${esc(r.erro || "")}`
      : r.offline ? `${ico("sem-wifi")}<b>Sem internet</b>A lista de máquinas vem do site. Ela aparece quando a conexão voltar.`
      : q ? `${ico("busca")}<b>Nada encontrado</b>Nenhuma máquina com “${esc(q)}”.`
      : `${ico("maquinas")}<b>Nenhuma máquina ainda</b>Gere o primeiro jogo e ela aparece aqui.`;
  }
  const total = r.total || linhas.length;
  $("#maq-sub").textContent = r.offline && linhas.length ? `Sem internet: mostrando a última lista (${linhas.length}).`
    : total ? `${total} máquina${total > 1 ? "s" : ""}${total > linhas.length ? ` — mostrando as ${linhas.length} mais novas` : ""}.`
    : "Todas as máquinas e os seriais delas.";
}
function dataBr(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
}
$("#maq-busca").addEventListener("input", () => { clearTimeout(buscaTimer); buscaTimer = setTimeout(carregarMaquinas, 350); });
$("#maq-atualizar").addEventListener("click", carregarMaquinas);
$("#maq-corpo").addEventListener("click", (e) => {
  const botao = e.target.closest("button[data-acao]");
  const tr = e.target.closest("tr");
  if (!botao || !tr) return;
  if (botao.dataset.acao === "copiar") return void copiar(tr.dataset.serial, `Serial ${tr.dataset.serial} copiado.`);
  const jogo = (E.jogos || []).find((j) => j.slug === tr.dataset.jogo && j.variantes.length);
  if (!jogo) return void toast("Este jogo não tem montagem cadastrada no Gerador.", "ruim");
  sel.jogo = jogo.slug;
  sel.variante = (jogo.variantes.find((v) => v.id === tr.dataset.variante) || jogo.variantes[0]).id;
  assinaturaJogos = "";
  vista = "form";
  $("#g-semtrava").checked = false;  // gerar de novo o jogo de UMA máquina é sempre com a trava (o serial dela)
  definirModo("existe");
  $("#g-busca").value = tr.dataset.numero || tr.dataset.serial;
  irPara("gerar");
  desenharGerar();
});
$("#maq-corpo").addEventListener("dblclick", (e) => {
  const tr = e.target.closest("tr");
  if (tr && !e.target.closest("button")) copiar(tr.dataset.serial, `Serial ${tr.dataset.serial} copiado.`);
});

// ------------------------------------------------------------------ Histórico
async function carregarHistorico() {
  const r = await GET("/api/historico");
  const linhas = r.linhas || [];
  $("#hist-corpo").innerHTML = linhas.map((l, i) => `
    <tr style="animation-delay:${Math.min(i, 14) * 18}ms" data-arquivo="${esc(l.arquivo)}">
      <td>${esc(l.data)}</td>
      <td><span class="n-maq">${esc(l.numero || "—")}</span></td>
      <td class="mono">${l.serial === "SEM TRAVA" ? `<span class="chip chip-vermelho" data-dica="Gerado sem a trava do serial: abre em qualquer aparelho">${ico("cadeado-aberto")}Sem trava</span>` : esc(l.serial)}</td>
      <td>${esc(l.jogo)}</td>
      <td><span class="chip chip-azul">${ico(l.plataforma === "APK" ? "android" : "windows")}${esc(l.plataforma)}</span>
          ${l.criptografado === "sim" ? "" : `<span class="chip chip-amarelo chip-so-ico" data-dica="Gerado sem criptografia">${ico("cadeado-aberto")}</span>`}</td>
      <td data-dica="${esc(l.estabelecimento)}" data-so-cortado>${esc(l.estabelecimento || "—")}</td>
      <td class="c-acao"><span class="acoes-linha">
        ${l.serial === "SEM TRAVA" ? "" : `<button class="btn-icone" data-acao="copiar" data-serial="${esc(l.serial)}" data-dica="Copiar o serial" aria-label="Copiar o serial">${ico("copiar")}</button>`}
        ${l.existe ? `<button class="btn-icone" data-acao="abrir" data-dica="Mostrar o arquivo na pasta" aria-label="Mostrar o arquivo na pasta">${ico("pasta")}</button>` : ""}
      </span></td></tr>`).join("");
  const vazio = $("#hist-vazio");
  vazio.hidden = linhas.length > 0;
  if (!linhas.length) vazio.innerHTML = `${ico("relogio")}<b>Nada por aqui ainda</b>O que este computador gerar aparece nesta lista.`;
}
$("#hist-corpo").addEventListener("click", async (e) => {
  const b = e.target.closest("button[data-acao]");
  if (!b) return;
  if (b.dataset.acao === "copiar") return void copiar(b.dataset.serial, "Serial copiado.");
  const arquivo = b.closest("tr").dataset.arquivo;
  const r = await POST("/api/abrir-pasta", { pasta: arquivo.replace(/[\\/][^\\/]*$/, ""), selecionar: arquivo });
  if (!r.ok) toast(r.erro, "ruim");
});
$("#hist-pasta").addEventListener("click", async () => {
  const r = await POST("/api/abrir-pasta", { pasta: "@saida" });
  if (!r.ok) toast(r.erro, "ruim");
});

// ------------------------------------------------------------------ Diagramas
// Desenhos de ligação e pinos da placa de cada jogo. O programa tira tudo do código
// que já baixou (funciona sem internet); a tela só recebe um id por arquivo.
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;

async function carregarDiagramas() {
  if (!E || E.fase !== "app" || diag.pedindo) return;
  const s = E.sync || {};
  diag.marca = `${s.ativo ? 1 : 0}|${s.feitos}|${s.n}|${(E.jogos || []).length}`;
  diag.pedindo = true;
  const r = await GET("/api/diagramas");
  diag.pedindo = false;
  if (!r || r.ok === false) {
    diag.dados = null; diag.assinatura = "";
    $("#diag-lista").innerHTML = "";
    $("#diag-conteudo").innerHTML = `<div class="vazio">${ico("alerta")}<b>Não consegui carregar</b>${esc(r?.erro || "")}</div>`;
    return;
  }
  const assinatura = JSON.stringify([r.jogos, r.sincronizando]);
  if (assinatura === diag.assinatura) return;
  diag.assinatura = assinatura;
  diag.dados = r;
  desenharDiagramas();
}

function textoDoJogo(j) {
  return [j.titulo, ...j.desenhos.map((d) => d.titulo), ...j.outros.map((o) => o.titulo),
    ...(j.modulos || []).flatMap((m) => [m.titulo, m.etiqueta]),
    ...(j.portas || []).flatMap((t) => t.itens.flatMap((p) => [p.porta, p.funcao, p.obs])),
    ...j.sketches.flatMap((k) => [k.nome, k.placa, k.linguagem || "", k.arquivo, ...(k.junto || []), ...k.pinos.flatMap((p) => [p.pino, p.pino.replace(" ", ""), p.nome, p.obs, p.codigo])])]
    .join(" ").toLowerCase();
}

function contagemDe(j) {
  if (!j.baixado) return "ainda não baixado";
  if (!j.tem) return "sem placa no código";
  const partes = [];
  if (j.desenhos.length) partes.push(plural(j.desenhos.length, "desenho", "desenhos"));
  const placas = j.sketches.filter((k) => !k.teste).length;
  if (placas) partes.push(plural(placas, "programa", "programas"));
  else if (j.sketches.length) partes.push(plural(j.sketches.length, "teste", "testes"));
  if (!partes.length && (j.portas || []).length) partes.push("bornes da placa");
  if (!partes.length && j.outros.length) partes.push(plural(j.outros.length, "arquivo", "arquivos"));
  return partes.join(" · ");
}

function desenharDiagramas() {
  const dados = diag.dados;
  if (!dados) return;
  const q = $("#diag-busca").value.trim().toLowerCase();
  const todos = dados.jogos || [];
  const visiveis = q ? todos.filter((j) => textoDoJogo(j).includes(q)) : todos;
  const com = visiveis.filter((j) => j.tem), sem = visiveis.filter((j) => !j.tem);
  if (!visiveis.some((j) => j.slug === diag.jogo)) diag.jogo = (com[0] || sem[0] || {}).slug || "";

  const r = dados.resumo || {};
  $("#diag-sub").textContent = r.com
    ? `${plural(r.com, "jogo com diagrama", "jogos com diagrama")} · ${plural(r.desenhos, "desenho", "desenhos")} · ${plural(r.sketches, "programa de placa", "programas de placa")}. Sempre do código atual, mesmo sem internet.`
    : "A montagem da eletrônica de cada jogo: desenhos de ligação e os pinos da placa.";

  const linha = (j) => `
    <button class="diag-jogo${j.tem ? "" : " sem"}${j.slug === diag.jogo ? " ativo" : ""}" data-slug="${esc(j.slug)}" style="--cor:${esc(j.cor)}">
      <i class="diag-cor">${esc(siglaDe(j.titulo))}</i>
      <span class="diag-jogo-txt"><b>${esc(j.titulo)}</b><small>${esc(contagemDe(j))}</small></span>
    </button>`;
  $("#diag-lista").innerHTML = (com.map(linha).join("") +
    (sem.length ? `<p class="diag-separa">${com.length ? "Sem diagrama" : "Jogos"}</p>` + sem.map(linha).join("") : "")) ||
    `<p class="diag-separa">Nada encontrado</p>`;
  desenharJogoDoDiagrama();
}

function pinoHtml(p) {
  const classe = /^A\d/.test(p.pino) ? " analogico" : /^GP(IO )?\d/.test(p.pino) ? " gpio" : "";
  const dica = [p.pino, p.nome, p.obs, p.placa ? `só em ${p.placa}` : "", `no programa: ${p.codigo}`].filter(Boolean).join(" — ");
  return `<div class="pino" data-dica="${esc(dica)}">
    <span class="pino-num${classe}">${esc(p.pino)}</span>
    <span class="pino-txt"><b>${esc(p.nome)}</b>${p.obs ? `<small>${esc(p.obs)}</small>` : ""}</span>
    ${p.placa ? `<span class="pino-placa">${esc(p.placa.replace("Arduino ", ""))}</span>` : ""}</div>`;
}

function sketchHtml(k, i) {
  const chips = [`<span class="chip chip-azul">${ico("chip")}${esc(k.placa)}</span>`];
  if (k.firmware) chips.push(`<span class="chip">Firmware ${esc(k.firmware)}</span>`);
  if (k.serial) chips.push(`<span class="chip" data-dica="Velocidade da porta serial (monitor serial da IDE)">Serial ${esc(k.serial)}</span>`);
  // placa com Python (Raspberry Pi Pico): o programa não é gravado pela IDE, é copiado para a placa
  const python = !!k.linguagem;
  if (python) chips.push(`<span class="chip" data-dica="A linguagem do programa: a placa precisa estar com o ${esc(k.linguagem)} instalado">${esc(k.linguagem)}</span>`);
  for (const b of k.bibliotecas || []) chips.push(`<span class="chip chip-mono" data-dica="${python ? "Biblioteca que precisa estar na pasta lib da placa" : "Biblioteca que precisa estar instalada na IDE do Arduino"}">${esc(b)}</span>`);
  if (k.de && k.de.length) chips.push(`<span class="chip chip-amarelo" data-dica="Este programa é só desta versão do jogo">${esc(k.de.join(", "))}</span>`);
  const junto = python && (k.junto || []).length
    ? `<p class="diag-nada diag-junto">${ico("info")}<span>Copie para a placa junto com o <b class="mono">${esc(k.arquivo)}</b>: ${k.junto.map((a) => `<b class="mono">${esc(a)}</b>`).join(", ")}. Estão na mesma pasta.</span></p>` : "";
  return `<article class="diag-sketch vidro" style="animation-delay:${Math.min(i, 8) * 40}ms">
    <div class="diag-sketch-topo">
      <span class="cartao-ico">${ico("chip")}</span>
      <div><h4 data-dica="${esc(k.nome)}" data-so-cortado>${esc(k.nome)}</h4><p data-dica="${esc((k.local ? k.local + "/" : "") + k.arquivo)}" data-so-cortado>${esc((k.local ? k.local + "/" : "") + k.arquivo)}</p></div>
      <button class="btn btn-primario btn-pequeno" data-acao="codigo" data-id="${esc(k.id)}" data-dica="${python ? "Abre o programa da placa aqui mesmo, para ler e copiar" : "Abre o programa do Arduino aqui mesmo, para ler e copiar para a IDE"}">${ico("codigo")}Ver o código</button>
      <button class="btn btn-fantasma btn-pequeno btn-so-icone" data-acao="pasta" data-id="${esc(k.id)}" aria-label="Mostrar na pasta" data-dica="${python ? "Mostrar na pasta: o arquivo para copiar para a placa (o drive que ela abre no USB)" : "Mostrar na pasta: o arquivo para abrir na IDE do Arduino e gravar na placa"}">${ico("pasta")}</button>
    </div>
    <div class="diag-chips">${chips.join("")}</div>
    ${k.pinos.length ? `<div class="diag-pinos">${k.pinos.map(pinoHtml).join("")}</div>`
                     : `<p class="diag-nada">Este programa não declara os pinos com nome; veja o desenho ou o código.</p>`}
    ${junto}
  </article>`;
}

const classeDaEtiqueta = (e) => (!e ? "" : /livre/i.test(e) ? " mod-livre" : " mod-credito");
const icoDoModulo = (m) => (m.tipo === "zero-delay" ? "controle" : m.tipo === "geral" ? "documento" : "chip");

function portasHtml(t, i) {
  const chips = [`<span class="chip chip-azul">${ico("controle")}${plural(t.itens.length, "borne", "bornes")}</span>`,
    `<span class="chip" data-dica="É a ordem em que o jogo pede cada botão na configuração dos botões da placa">na ordem que o jogo pede</span>`];
  if (t.de && t.de.length) chips.push(`<span class="chip chip-amarelo" data-dica="Esta tabela é só desta versão do jogo">${esc(t.de.join(", "))}</span>`);
  const onde = (t.local ? t.local + "/" : "") + t.arquivo;
  return `<article class="diag-sketch vidro" style="animation-delay:${Math.min(i, 8) * 40}ms">
    <div class="diag-sketch-topo">
      <span class="cartao-ico">${ico("controle")}</span>
      <div><h4>Bornes da placa de botões</h4><p data-dica="${esc(onde)}" data-so-cortado>${esc(onde)}</p></div>
      <button class="btn btn-fantasma btn-pequeno" data-acao="pasta" data-id="${esc(t.id)}" data-dica="Mostra o arquivo do jogo de onde esta tabela saiu">${ico("pasta")}Mostrar na pasta</button>
    </div>
    <div class="diag-chips">${chips.join("")}</div>
    <div class="diag-pinos">${t.itens.map((p, n) => `
      <div class="pino${p.opcional ? " opcional" : ""}" data-dica="${esc([p.porta ? "Borne " + p.porta : "O jogo aprende o borne na configuração", p.funcao, p.obs, p.opcional ? "opcional" : "", "no jogo: " + p.acao].filter(Boolean).join(" — "))}">
        <span class="pino-num borne">${esc(p.porta || `${n + 1}º`)}</span>
        <span class="pino-txt"><b>${esc(p.funcao)}</b>${p.obs ? `<small>${esc(p.obs)}</small>` : ""}</span>
        ${p.opcional ? `<span class="pino-placa">opcional</span>` : ""}</div>`).join("")}</div>
  </article>`;
}

// As seções de um módulo (ou do jogo inteiro, quando a montagem é de um jeito só: chave = null).
function conteudoDoModulo(j, chave) {
  const do_modulo = (x) => chave === null || x.modulo === chave;
  const desenhos = j.desenhos.filter(do_modulo), portas = (j.portas || []).filter(do_modulo);
  const sketches = j.sketches.filter(do_modulo), outros = j.outros.filter(do_modulo);
  const principais = sketches.filter((k) => !k.teste), testes = sketches.filter((k) => k.teste);
  const partes = [];
  if (desenhos.length) {
    partes.push(`<section><h3 class="diag-sec">${ico("imagem")}Desenhos de ligação</h3><div class="diag-grade">` +
      desenhos.map((d, i) => `
        <figure class="diag-desenho${d.gerado ? " gerado" : ""}" style="animation-delay:${Math.min(i, 10) * 35}ms">
          <button class="diag-img" data-acao="ver" data-indice="${j.desenhos.indexOf(d)}" aria-label="Ampliar ${esc(d.titulo)}">
            <img src="/diagrama/${esc(d.id)}" alt="" loading="lazy" draggable="false"><span class="diag-lupa">${ico("ampliar")}</span>
            ${d.gerado ? `<span class="diag-selo" data-dica="O jogo ainda não trazia este desenho: o Gerador desenhou no mesmo padrão, só com o que está no código">desenho do Gerador</span>` : ""}</button>
          <figcaption class="diag-legenda">
            <span class="diag-legenda-txt"><b data-dica="${esc(d.titulo)}" data-so-cortado>${esc(d.titulo)}</b>
              <small${d.de && d.de.length ? ' class="diag-de"' : ""}>${esc(d.de && d.de.length ? "só " + d.de.join(", ") : d.gerado ? "tirado do código do jogo" : d.local || "na raiz do jogo")}</small></span>
            <span class="diag-botoes">${(d.extras || []).map((x) =>
              `<button class="diag-mini" data-acao="abrir" data-id="${esc(x.id)}" data-dica="${x.rotulo === "PDF" ? "Abrir o PDF (bom para imprimir)" : "Abrir fora do Gerador"}">${esc(x.rotulo)}</button>`).join("")}
              ${d.gerado ? `<button class="diag-mini" data-acao="abrir" data-id="${esc(d.id)}" data-dica="Abrir no navegador (bom para imprimir)">Abrir</button>` : ""}
              <button class="diag-mini" data-acao="pasta" data-id="${esc(d.id)}" data-dica="Mostrar o arquivo na pasta" aria-label="Mostrar o arquivo na pasta">${ico("pasta")}</button></span>
          </figcaption>
        </figure>`).join("") + `</div></section>`);
  }
  if (portas.length) {
    partes.push(`<section><h3 class="diag-sec">${ico("controle")}Placa de botões: função de cada borne</h3>` + portas.map(portasHtml).join("") + `</section>`);
  }
  if (sketches.length) {
    partes.push(`<section><h3 class="diag-sec">${ico("chip")}Programa da placa e pinos</h3>` +
      principais.map(sketchHtml).join("") +
      (testes.length ? `<details class="diag-testes"${principais.length ? "" : " open"}><summary>${plural(testes.length, "programa de teste", "programas de teste")} (bancada)${ico("seta-baixo")}</summary>${testes.map(sketchHtml).join("")}</details>` : "") +
      `</section>`);
  }
  if (outros.length) {
    const icone = { "Vídeo": "olho", "Página": "abrir", "PDF": "documento", "Texto": "documento" };
    partes.push(`<section><h3 class="diag-sec">${ico("documento")}Instruções e outros arquivos</h3><div class="diag-outros">` +
      outros.map((o) => `
        <button class="diag-outro" data-acao="${o.tipo === "Texto" ? "ler" : "abrir"}" data-id="${esc(o.id)}" data-indice="${j.outros.indexOf(o)}" data-dica="${o.tipo === "Texto" ? "Ler aqui mesmo" : "Abrir"} ${esc(o.arquivo)}">
          ${ico(icone[o.tipo] || "documento")}<span><b>${esc(o.titulo)}</b><small>${esc(o.tipo === "Texto" ? "Instruções" : o.tipo)} · ${esc((o.local ? o.local + "/" : "") + o.arquivo)}${o.de && o.de.length ? " · só " + esc(o.de.join(", ")) : ""}</small></span>${ico(o.tipo === "Texto" ? "olho" : "abrir")}
        </button>`).join("") + `</div></section>`);
  }
  return partes.join("");
}

function desenharJogoDoDiagrama() {
  const dados = diag.dados;
  const alvo = $("#diag-conteudo");
  const j = (dados?.jogos || []).find((x) => x.slug === diag.jogo);
  $$("#diag-lista .diag-jogo").forEach((b) => b.classList.toggle("ativo", b.dataset.slug === diag.jogo));
  if (!j) {
    const q = $("#diag-busca").value.trim();
    alvo.innerHTML = q ? `<div class="vazio">${ico("busca")}<b>Nada encontrado</b>Nenhum jogo, pino ou desenho com “${esc(q)}”.</div>`
      : `<div class="vazio">${ico("chip")}<b>Nenhum jogo ainda</b>Os diagramas aparecem aqui assim que os jogos forem baixados.</div>`;
    return;
  }
  if (!j.tem) {
    alvo.innerHTML = !j.baixado
      ? `<div class="vazio">${ico(dados.sincronizando ? "atualizar" : "baixar")}<b>${dados.sincronizando ? "Baixando o código deste jogo…" : "O código deste jogo ainda não foi baixado"}</b>${dados.sincronizando ? "O diagrama aparece aqui sozinho, em instantes." : "Clique em “Jogos” (embaixo, à esquerda) para atualizar. Precisa de internet só nessa hora."}</div>`
      : `<div class="vazio">${ico("chip")}<b>${esc(j.titulo)} não traz diagrama no código</b>Este jogo não usa placa, ou o desenho ainda não foi guardado junto do jogo.<br>Quando ele entrar na pasta <span class="mono">arduino/</span> ou <span class="mono">docs/</span> do jogo, aparece aqui sozinho.</div>`;
    return;
  }
  const principais = j.sketches.filter((k) => !k.teste), testes = j.sketches.filter((k) => k.teste);
  const modulos = j.modulos || [];
  const partes = [`<div class="diag-topo"><h2>${esc(j.titulo)}</h2>
    ${j.desenhos.length ? `<span class="chip chip-azul">${ico("imagem")}${plural(j.desenhos.length, "desenho", "desenhos")}</span>` : ""}
    ${principais.length ? `<span class="chip chip-verde">${ico("chip")}${plural(principais.length, "programa de placa", "programas de placa")}</span>` : ""}
    ${testes.length ? `<span class="chip" data-dica="Programas pequenos, só para testar uma peça na bancada">${plural(testes.length, "de teste", "de teste")}</span>` : ""}</div>`];
  if (!modulos.length) {
    partes.push(conteudoDoModulo(j, null));
  } else {
    // a mesma máquina montada de mais de um jeito: um bloco por módulo, com um atalho para cada
    if (!modulos.some((m) => m.chave === diag.modulo[j.slug])) delete diag.modulo[j.slug];
    const escolhido = diag.modulo[j.slug] || "";
    partes.push(`<div class="diag-mods" role="tablist">
      <button class="diag-mod${escolhido ? "" : " ativo"}" data-acao="modulo" data-modulo="">${ico("grade")}<span><b>Tudo</b><small>${plural(modulos.length, "parte", "partes")} da montagem</small></span></button>` +
      modulos.map((m) => `
      <button class="diag-mod${m.chave === escolhido ? " ativo" : ""}${classeDaEtiqueta(m.etiqueta)}" data-acao="modulo" data-modulo="${esc(m.chave)}" data-dica="${esc(m.resumo)}">
        ${ico(icoDoModulo(m))}<span><b>${esc(m.titulo)}</b><small>${esc(m.etiqueta || (m.tipo === "geral" ? "para a máquina toda" : m.tipo === "zero-delay" ? "placa de botões" : "programa de placa"))}</small></span></button>`).join("") + `</div>`);
    for (const m of modulos) {
      if (escolhido && m.chave !== escolhido) continue;
      partes.push(`<section class="diag-bloco${classeDaEtiqueta(m.etiqueta)}">
        <header class="diag-bloco-topo"><span class="cartao-ico">${ico(icoDoModulo(m))}</span>
          <div><h3>${esc(m.titulo)}${m.etiqueta ? `<span class="etiqueta">${esc(m.etiqueta)}</span>` : ""}</h3>${m.resumo ? `<p>${esc(m.resumo)}</p>` : ""}</div></header>
        ${conteudoDoModulo(j, m.chave)}</section>`);
    }
  }
  alvo.innerHTML = partes.join("");
  alvo.scrollTop = 0;
}

async function abrirDiagrama(id, pasta) {
  const r = await POST("/api/diagrama-abrir", { id, pasta: !!pasta });
  if (!r.ok) toast(r.erro || "Não consegui abrir.", "ruim");
}

$("#diag-lista").addEventListener("click", (e) => {
  const b = e.target.closest(".diag-jogo");
  if (!b) return;
  diag.jogo = b.dataset.slug;
  desenharJogoDoDiagrama();
});
let diagBuscaTimer = null;
$("#diag-busca").addEventListener("input", () => { clearTimeout(diagBuscaTimer); diagBuscaTimer = setTimeout(desenharDiagramas, 160); });
$("#diag-conteudo").addEventListener("click", (e) => {
  const b = e.target.closest("[data-acao]");
  if (!b) return;
  if (b.dataset.acao === "ver") return void abrirVisor(Number(b.dataset.indice));
  if (b.dataset.acao === "ler") return void abrirLeitor(Number(b.dataset.indice));
  if (b.dataset.acao === "codigo") return void abrirCodigo(b.dataset.id);
  if (b.dataset.acao === "modulo") {
    if (b.dataset.modulo) diag.modulo[diag.jogo] = b.dataset.modulo; else delete diag.modulo[diag.jogo];
    return void desenharJogoDoDiagrama();
  }
  abrirDiagrama(b.dataset.id, b.dataset.acao === "pasta");
});

// ---- o desenho em tela cheia (clique amplia para o tamanho real; setas trocam de desenho)
const visor = { indice: 0 };
const desenhosDoVisor = () => (diag.dados?.jogos || []).find((x) => x.slug === diag.jogo)?.desenhos || [];
function abrirVisor(indice) {
  const lista = desenhosDoVisor();
  if (!lista.length) return;
  visor.indice = (indice + lista.length) % lista.length;
  const d = lista[visor.indice];
  const jogo = (diag.dados.jogos || []).find((x) => x.slug === diag.jogo);
  $("#visor").classList.remove("ampliado");
  $("#visor-titulo").textContent = d.titulo;
  $("#visor-sub").textContent = `${jogo ? jogo.titulo : ""}${d.gerado ? " · desenho do Gerador, tirado do código" : ""}${lista.length > 1 ? ` · ${visor.indice + 1} de ${lista.length}` : ""}`;
  $("#visor-acoes").innerHTML = (d.extras || []).map((x) =>
    `<button class="btn btn-fantasma btn-pequeno" data-id="${esc(x.id)}">${ico(x.rotulo === "PDF" ? "documento" : "abrir")}${x.rotulo === "PDF" ? "Abrir o PDF" : "Abrir " + esc(x.rotulo.toLowerCase())}</button>`).join("") +
    `<button class="btn btn-fantasma btn-pequeno" data-id="${esc(d.id)}" data-pasta="1">${ico("pasta")}Mostrar na pasta</button>`;
  $("#visor-antes").hidden = $("#visor-depois").hidden = lista.length < 2;
  $("#visor-dica").textContent = "Clique no desenho para ampliar";
  const img = $("#visor-img");
  img.style.animation = "none"; void img.offsetWidth; img.style.animation = "";
  img.src = `/diagrama/${d.id}`;
  $("#visor").hidden = false;
}
function fecharVisor() { $("#visor").hidden = true; $("#visor-img").removeAttribute("src"); }
$("#visor-fechar").addEventListener("click", fecharVisor);
$("#visor-antes").addEventListener("click", () => abrirVisor(visor.indice - 1));
$("#visor-depois").addEventListener("click", () => abrirVisor(visor.indice + 1));
$("#visor-acoes").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-id]");
  if (b) abrirDiagrama(b.dataset.id, !!b.dataset.pasta);
});
$("#visor-palco").addEventListener("click", (e) => {
  if (e.target.id !== "visor-img") return void fecharVisor();   // clicou fora do desenho
  const v = $("#visor"), palco = $("#visor-palco"), img = e.target;
  if (v.classList.contains("ampliado")) {
    v.classList.remove("ampliado");
    $("#visor-dica").textContent = "Clique no desenho para ampliar";
    return;
  }
  // amplia para o tamanho real, mantendo debaixo do mouse o ponto em que a pessoa clicou
  const caixa = img.getBoundingClientRect();
  const fx = (e.clientX - caixa.left) / caixa.width, fy = (e.clientY - caixa.top) / caixa.height;
  v.classList.add("ampliado");
  palco.scrollLeft = Math.max(0, img.offsetWidth * fx - palco.clientWidth / 2);
  palco.scrollTop = Math.max(0, img.offsetHeight * fy - palco.clientHeight / 2);
  $("#visor-dica").textContent = "Tamanho real — role para andar pelo desenho; clique para voltar";
});
document.addEventListener("keydown", (e) => {
  if ($("#visor").hidden || !$("#veu").hidden) return;
  if (e.key === "Escape") fecharVisor();
  if (e.key === "ArrowLeft") abrirVisor(visor.indice - 1);
  if (e.key === "ArrowRight") abrirVisor(visor.indice + 1);
});

// ---- as instruções de montagem, lidas aqui dentro (o Windows não sabe abrir .md)
// Tudo passa por esc() ANTES de virar marcação: o texto do jogo nunca vira HTML por conta própria.
function mdLinha(bruto) {
  let t = esc(bruto).replace(/\u0001/g, "");
  const codigos = [];
  t = t.replace(/`([^`]+)`/g, (_, c) => { codigos.push(c); return `\u0001${codigos.length - 1}\u0001`; });
  t = t.replace(/!\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)/g, "$1")   // figura no meio da frase: fica a legenda
    .replace(/\[([^\]]+)\]\((?:[^()]|\([^()]*\))*\)/g, "$1")       // link: fica o texto (o Gerador não navega)
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/__([^_]+)__/g, "<b>$1</b>")
    .replace(/(^|[^*\w])\*([^*\s][^*]*)\*(?![*\w])/g, "$1<i>$2</i>").replace(/(^|[^_\w])_([^_\s][^_]*)_(?![_\w])/g, "$1<i>$2</i>");
  return t.replace(/\u0001(\d+)\u0001/g, (_, n) => `<code>${codigos[Number(n)]}</code>`);
}
const mdCelulas = (linha) => linha.trim().replace(/^\|/, "").replace(/\|\s*$/, "").split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
const mdEhSeparador = (linha) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(linha) && linha.includes("-");

function mdParaHtml(texto, imagens) {
  const linhas = String(texto || "").replace(/\r\n?/g, "\n").split("\n");
  const saida = [];
  let paragrafo = [];
  const fechar = () => { if (paragrafo.length) { saida.push(`<p>${paragrafo.map(mdLinha).join("<br>")}</p>`); paragrafo = []; } };
  for (let i = 0; i < linhas.length; i++) {
    const linha = linhas[i];
    if (/^\s*(```|~~~)/.test(linha)) {                               // bloco de código
      fechar();
      const bloco = [];
      for (i++; i < linhas.length && !/^\s*(```|~~~)/.test(linhas[i]); i++) bloco.push(linhas[i]);
      saida.push(`<pre>${esc(bloco.join("\n"))}</pre>`);
      continue;
    }
    if (!linha.trim()) { fechar(); continue; }
    let m = linha.match(/^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/);
    if (m) { fechar(); const n = Math.min(m[1].length, 4); saida.push(`<h${n}>${mdLinha(m[2])}</h${n}>`); continue; }
    if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(linha)) { fechar(); saida.push("<hr>"); continue; }
    m = linha.match(/^\s*!\[([^\]]*)\]\(\s*(<[^>]+>|[^)\s]+)[^)]*\)\s*$/);
    if (m) {                                                          // figura sozinha na linha: o desenho do jogo
      fechar();
      const alvo = m[2].replace(/^<|>$/g, "").split("#")[0].split("?")[0];
      const id = imagens && Object.prototype.hasOwnProperty.call(imagens, alvo) ? imagens[alvo] : "";
      saida.push(id ? `<figure><img src="/diagrama/${esc(id)}" alt="" draggable="false">${m[1] ? `<figcaption>${esc(m[1])}</figcaption>` : ""}</figure>`
                    : `<p class="leitor-sem-figura">${ico("imagem")}${esc(m[1] || alvo)}</p>`);
      continue;
    }
    if (linha.includes("|") && i + 1 < linhas.length && mdEhSeparador(linhas[i + 1])) {   // tabela
      fechar();
      const topo = mdCelulas(linha);
      const corpo = [];
      for (i += 2; i < linhas.length && linhas[i].includes("|") && linhas[i].trim(); i++) corpo.push(mdCelulas(linhas[i]));
      i--;
      saida.push(`<div class="leitor-tabela"><table><thead><tr>${topo.map((c) => `<th>${mdLinha(c)}</th>`).join("")}</tr></thead><tbody>` +
        corpo.map((l) => `<tr>${topo.map((_, n) => `<td>${mdLinha(l[n] || "")}</td>`).join("")}</tr>`).join("") + `</tbody></table></div>`);
      continue;
    }
    m = linha.match(/^\s*(?:([-*+])|(\d{1,3})[.)])\s+(.*)$/);
    if (m) {                                                          // lista (com ou sem número)
      fechar();
      const ordenada = !!m[2];
      const itens = [];
      for (; i < linhas.length; i++) {
        const x = linhas[i].match(/^\s*(?:([-*+])|(\d{1,3})[.)])\s+(.*)$/);
        if (x && !!x[2] === ordenada) { itens.push([x[3]]); continue; }
        if (itens.length && /^\s{2,}\S/.test(linhas[i]) && !x) { itens[itens.length - 1].push(linhas[i].trim()); continue; }
        break;
      }
      i--;
      saida.push(`<${ordenada ? "ol" : "ul"}>${itens.map((x) => `<li>${x.map(mdLinha).join("<br>")}</li>`).join("")}</${ordenada ? "ol" : "ul"}>`);
      continue;
    }
    if (/^\s*>/.test(linha)) { fechar(); saida.push(`<blockquote>${mdLinha(linha.replace(/^\s*>\s?/, ""))}</blockquote>`); continue; }
    paragrafo.push(linha.trim());
  }
  fechar();
  return saida.join("");
}

const leitor = { id: "", texto: "", programa: null };
function leitorDeTexto() {      // o leitor volta a ser de instruções (sem as coisas do código)
  $("#leitor").classList.remove("codigo");
  $("#leitor-copiar").hidden = true;
  $("#leitor-abas").hidden = true;
  $("#leitor-abas").innerHTML = "";
  leitor.texto = "";
  leitor.programa = null;
}
async function abrirLeitor(indice) {
  const jogo = (diag.dados?.jogos || []).find((x) => x.slug === diag.jogo);
  const o = jogo && jogo.outros[indice];
  if (!o) return;
  const r = await POST("/api/diagrama-texto", { id: o.id });
  if (!r.ok) return void toast(r.erro || "Não consegui abrir as instruções.", "ruim");
  leitorDeTexto();
  leitor.id = o.id;
  $("#leitor-titulo").textContent = o.titulo;
  $("#leitor-sub").textContent = `${jogo.titulo} · ${(o.local ? o.local + "/" : "") + o.arquivo}`;
  const folha = $("#leitor-folha");
  folha.innerHTML = r.markdown ? mdParaHtml(r.texto, r.imagens || {}) : `<pre class="leitor-puro">${esc(r.texto)}</pre>`;
  $("#leitor").hidden = false;
  $("#leitor-palco").scrollTop = 0;
}

// ---- o programa da placa (o .ino do Arduino, o code.py da Pico), lido aqui dentro
const PALAVRAS_DO_CODIGO = {
  arduino: new Set(("void int long short char float double bool boolean byte word unsigned signed const static volatile " +
    "struct enum class union typedef if else for while do switch case default break continue return true false " +
    "HIGH LOW INPUT OUTPUT INPUT_PULLUP INPUT_PULLDOWN uint8_t uint16_t uint32_t uint64_t int8_t int16_t int32_t int64_t " +
    "size_t String sizeof new delete nullptr NULL public private protected this namespace using inline extern auto goto").split(" ")),
  python: new Set(("def class import from as if elif else for while try except finally with return yield pass break continue " +
    "lambda and or not in is None True False global nonlocal raise assert del async await").split(" ")),
};
const DA_PLACA = {
  arduino: new Set(("setup loop pinMode digitalWrite digitalRead analogRead analogWrite delay delayMicroseconds millis micros " +
    "attachInterrupt detachInterrupt Serial tone noTone map constrain random randomSeed pulseIn shiftIn shiftOut").split(" ")),
  python: new Set("board digitalio analogio pwmio busio usb_hid usb_cdc machine Pin ADC PWM time".split(" ")),
};
// 1 comentário · 2 texto entre aspas · 3 diretiva (#define, @decorador) · 4 número · 5 nome
const PEDACOS_DO_CODIGO = {
  arduino: /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(^[ \t]*#[ \t]*[A-Za-z_]+)|(\b(?:0[xX][0-9a-fA-F]+|0[bB][01]+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)[uUlLfF]*\b)|([A-Za-z_]\w*)/gm,
  python: /(#[^\n]*)|("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(^[ \t]*@[\w.]+)|(\b(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\b)|([A-Za-z_]\w*)/gm,
};
const LIMITE_DAS_CORES = 600000;   // programa maior que isto aparece sem cor (não trava a tela)

function colorirCodigo(texto, linguagem) {
  const pedacos = PEDACOS_DO_CODIGO[linguagem];
  if (!pedacos || texto.length > LIMITE_DAS_CORES) return esc(texto);
  const palavras = PALAVRAS_DO_CODIGO[linguagem], placa = DA_PLACA[linguagem];
  const re = new RegExp(pedacos.source, pedacos.flags);
  let saida = "", fim = 0, m;
  while ((m = re.exec(texto))) {
    const t = m[0];
    if (!t) { re.lastIndex++; continue; }
    if (m.index > fim) saida += esc(texto.slice(fim, m.index));
    const tipo = m[1] ? "c" : m[2] ? "s" : m[3] ? "d" : m[4] ? "n" : palavras.has(t) ? "k" : placa.has(t) ? "f" : "";
    saida += tipo ? `<span class="tk-${tipo}">${esc(t)}</span>` : esc(t);
    fim = m.index + t.length;
  }
  return saida + esc(texto.slice(fim));
}

function codigoHtml(texto, linguagem) {
  const corpo = texto.replace(/\n+$/, "");
  const linhas = corpo.split("\n").length;
  let numeros = "";
  for (let n = 1; n <= linhas; n++) numeros += n + "\n";
  // o navegador joga fora uma quebra de linha logo depois de <pre>: a de sobra garante que um programa
  // que começa com linha em branco não suba uma linha em relação à régua dos números
  return `<div class="codigo-area"><pre class="codigo-num" aria-hidden="true">\n${numeros}</pre><pre class="codigo-txt">\n${colorirCodigo(corpo, linguagem)}\n</pre></div>`;
}

async function abrirCodigo(id) {
  const jogo = (diag.dados?.jogos || []).find((x) => x.slug === diag.jogo);
  const k = jogo && jogo.sketches.find((s) => s.id === id);
  if (!k) return;
  const partes = k.partes && k.partes.length ? k.partes : [{ id: k.id, arquivo: k.arquivo }];
  await mostrarCodigo({ nome: k.nome, jogo: jogo.titulo, local: k.local || "", python: !!k.linguagem, partes }, partes[0].id);
}

async function mostrarCodigo(programa, id) {
  const r = await POST("/api/diagrama-codigo", { id });
  if (!r.ok) return void toast(r.erro || "Não consegui abrir o programa.", "ruim");
  leitor.id = id;
  leitor.texto = r.texto;
  leitor.programa = programa;
  $("#leitor").classList.add("codigo");
  $("#leitor-titulo").textContent = programa.nome;
  $("#leitor-sub").textContent = `${programa.jogo} · ${(programa.local ? programa.local + "/" : "") + r.arquivo} · ${plural(r.linhas, "linha", "linhas")}`;
  const abas = $("#leitor-abas");
  abas.hidden = programa.partes.length < 2;
  abas.innerHTML = abas.hidden ? "" : programa.partes.map((p) =>
    `<button class="leitor-aba${p.id === id ? " ativa" : ""}" data-id="${esc(p.id)}">${ico("documento")}${esc(p.arquivo)}</button>`).join("");
  $("#leitor-copiar").hidden = false;
  const folha = $("#leitor-folha");
  folha.innerHTML = codigoHtml(r.texto, r.linguagem);
  $("#leitor").hidden = false;
  folha.scrollTop = 0;
  folha.scrollLeft = 0;
}
$("#leitor-abas").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-id]");
  if (b && leitor.programa && b.dataset.id !== leitor.id) mostrarCodigo(leitor.programa, b.dataset.id);
});
$("#leitor-copiar").addEventListener("click", () => {
  if (!leitor.texto) return;
  copiar(leitor.texto, leitor.programa && leitor.programa.python
    ? "Código copiado." : "Código copiado. Cole na IDE do Arduino.");
});

function fecharLeitor() { $("#leitor").hidden = true; $("#leitor-folha").innerHTML = ""; leitor.id = ""; leitorDeTexto(); }
$("#leitor-fechar").addEventListener("click", fecharLeitor);
$("#leitor-pasta").addEventListener("click", () => { if (leitor.id) abrirDiagrama(leitor.id, true); });
$("#leitor-palco").addEventListener("click", (e) => { if (e.target.id === "leitor-palco") fecharLeitor(); });
document.addEventListener("keydown", (e) => {
  if ($("#leitor").hidden || !$("#veu").hidden) return;
  if (e.key === "Escape") fecharLeitor();
});

// ------------------------------------------------------------------ Este PC
function desenharPC() {
  if (!E || E.fase !== "app") return;
  $("#pc-itens").innerHTML = E.pc.itens.map((i) =>
    `<li class="${i.ok ? "ok" : ""}"><i>${ico(i.ok ? "ok" : "baixar")}</i>${esc(i.nome.replace(" (compilar)", ""))}</li>`).join("");
  $("#pc-livre").textContent = E.pc.livre ? `${E.pc.livre} livres no disco` : "";
  const marcados = new Set($$("#pc-pool input:checked").map((c) => c.value));
  const jaDesenhou = $("#pc-pool").childElementCount > 0;
  $("#pc-pool").innerHTML = E.pc.pool.map((p) => {
    const valor = `${p.motor}|${p.plataforma}`;
    const cheio = p.compiladas >= p.tamanho;
    const marcado = jaDesenhou ? marcados.has(valor) : !cheio && p.motor === "3.6" && p.plataforma === "android";
    return `<label class="pool-linha">
      <input type="checkbox" value="${esc(valor)}" ${marcado && !cheio ? "checked" : ""} ${cheio ? "disabled" : ""}>
      <span class="pool-nome">Godot ${esc(p.motor)}<small>${p.plataforma === "android" ? "APK · TV Box" : "EXE · Windows"}</small></span>
      <span class="pool-dentes">${Array.from({ length: p.tamanho }, (_, i) => `<i class="${i < p.compiladas ? "ok" : ""}"></i>`).join("")}</span>
      <span class="pool-conta">${Math.min(p.compiladas, p.tamanho)}/${p.tamanho}</span></label>`;
  }).join("");
  const ocupado = !!E.tarefa;
  $("#pc-preparar").disabled = ocupado || E.pc.itens.slice(0, 5).every((i) => i.ok);
  $("#pc-compilar").disabled = ocupado;
}
$("#pc-preparar").addEventListener("click", async () => {
  if (!(await confirmar({ titulo: "Baixar as ferramentas agora?", sim: "Baixar",
    texto: "Java, Android SDK e os dois Godot (uns 1,2 GB). Não é obrigatório: o Gerador baixa sozinho o que faltar na hora de gerar." }))) return;
  const r = await POST("/api/preparar");
  if (!r.ok) toast(r.erro, "ruim");
});
$("#pc-compilar").addEventListener("click", async () => {
  const combinacoes = $$("#pc-pool input:checked").map((c) => c.value.split("|"));
  if (!combinacoes.length) return void toast("Marque pelo menos um item.", "ruim");
  const prontos = combinacoes.every(([motor, plataforma]) =>
    (E.pc.pool.find((p) => p.motor === motor && p.plataforma === plataforma) || {}).motor_pronto);
  if (!(await confirmar({ titulo: "Completar as chaves marcadas?", sim: "Começar",
    texto: prontos
      ? "O Gerador baixa o motor pronto (poucos minutos, só na primeira vez) e prepara cada chave em segundos. Precisa de internet. O que já está pronto é pulado."
      : "A primeira chave de cada motor leva de 30 a 60 minutos; as outras, poucos minutos cada. O PC precisa ficar ligado e com internet. O que já está pronto é pulado." }))) return;
  const r = await POST("/api/compilar", { combinacoes });
  if (!r.ok) toast(r.erro, "ruim");
});
$("#pc-pasta").addEventListener("click", () => POST("/api/abrir-pasta", {}));
$("#pc-logs").addEventListener("click", () => POST("/api/abrir-pasta", { pasta: "@logs" }));

// ------------------------------------------------------------------ doca (tarefa fora da tela do Gerar)
function desenharDoca() {
  const t = E?.tarefa;
  const doca = $("#doca");
  const mostrar = !!t && !(t.tipo === "gerar" && pagina === "gerar");
  doca.hidden = !mostrar;
  if (!mostrar) return;
  doca.classList.toggle("clicavel", t.tipo === "gerar");
  $("#doca-titulo").textContent = t.titulo;
  atualizarDoca(t);
}
function atualizarDoca(t) {
  const temTotal = t.total > 0;
  $("#doca-etapa").textContent = (t.etapa || "") + (temTotal ? ` — ${Math.round((t.feito / t.total) * 100)}%` : "");
  const barra = $("#doca-barra");
  barra.classList.toggle("indefinida", !temTotal);
  $("i", barra).style.width = temTotal ? `${Math.min(100, (t.feito / t.total) * 100).toFixed(1)}%` : "";
}
$("#doca").addEventListener("click", () => { if (E?.tarefa?.tipo === "gerar") irPara("gerar"); });

// ------------------------------------------------------------------ detalhes (log)
function pintarLog() {
  for (const alvo of [$("#console"), $("#console-gaveta")]) {
    if (!alvo || alvo.offsetParent === null) continue;
    const noFim = alvo.scrollHeight - alvo.scrollTop - alvo.clientHeight < 60;
    alvo.textContent = logLinhas.join("\n");
    if (noFim || !alvo.dataset.visto) alvo.scrollTop = alvo.scrollHeight;
    alvo.dataset.visto = "1";
  }
}
let logTimer = null;
function novaLinhaDeLog(linha) {
  logLinhas.push(linha);
  if (logLinhas.length > 800) logLinhas = logLinhas.slice(-600);
  if (!logTimer) logTimer = setTimeout(() => { logTimer = null; pintarLog(); }, 150);
}
function abrirGaveta() { $("#gaveta").hidden = false; $("#console-gaveta").dataset.visto = ""; pintarLog(); }
$("#btn-detalhes").addEventListener("click", abrirGaveta);
$("#falha-detalhes").addEventListener("click", abrirGaveta);
$("#gaveta-fechar").addEventListener("click", () => { $("#gaveta").hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#veu").hidden) $("#gaveta").hidden = true; });

// ------------------------------------------------------------------ o que acontece ao vivo
function aoTerminar(fim) {
  if (fim.n) {  // o mesmo fim pode chegar pelo canal e pelo estado: mostra uma vez
    if (fimVisto !== null && fim.n <= fimVisto) return;
    fimVisto = fim.n;
  }
  if (fim.tipo === "gerar") {
    if (fim.ok) { ultimaFalha = null; vista = "pronto"; maquinas.sujo = true; }
    else if (fim.cancelado && !fim.maquina) { ultimaFalha = null; vista = "form"; toast("Cancelado."); }
    else mostrarFalha(fim);
  } else if (fim.tipo === "preparar") {
    toast(fim.ok ? "Ferramentas prontas neste PC." : (fim.cancelado ? "Cancelado." : fim.erro), fim.ok ? "bom" : "ruim");
  } else if (fim.tipo === "compilar") {
    if (fim.ok) toast("Chaves de criptografia prontas.", "bom");
    else if (fim.cancelado) toast("Cancelado.");
    else confirmar({ titulo: "A compilação parou", texto: fim.erro, sim: "Entendi", soAviso: true, atencao: true });
  }
  carregarEstado();
}

// O canal ao vivo. O programa manda um "pulso" a cada 10 s mesmo parado: sem nenhum sinal há mais de
// 25 s, o canal caiu ou alguém está segurando a conexão (antivírus), e a tela passa a perguntar sozinha.
let canal = null;
let ultimoSinal = 0;
const canalVivo = () => !!canal && canal.readyState === 1 && Date.now() - ultimoSinal < 25000;
function ligarEventos() {
  const fonte = canal = new EventSource("/api/eventos");
  const ouvir = (tipo, fazer) => fonte.addEventListener(tipo, (e) => { ultimoSinal = Date.now(); fazer(e); });
  ouvir("pulso", () => {});
  ouvir("estado", carregarEstado);
  ouvir("log", (e) => {
    const linha = JSON.parse(e.data).t;
    novaLinhaDeLog(linha);
    temNovidade(linha.replace(/^[\d:]+\s+/, "").trim());
  });
  ouvir("progresso", (e) => {
    const d = JSON.parse(e.data);
    const t = E?.tarefa;
    if (!t) return;
    temNovidade();
    Object.assign(t, { etapa: d.etapa, feito: d.feito, total: d.total, passo: d.passo ?? t.passo });
    if (t.tipo === "gerar") atualizarProgresso(t);
    if (!$("#doca").hidden) atualizarDoca(t);
  });
  ouvir("fim", (e) => aoTerminar(JSON.parse(e.data)));
  ouvir("atualizacao", (e) => {
    const d = JSON.parse(e.data);
    if (d.falhou) return void toast(d.erro || "Não consegui trocar para a versão nova.", "ruim");
    if (!E?.atualizacao) return;
    Object.assign(E.atualizacao, { feito: d.feito, total: d.total });
    pintarDownloadDaVersao();
  });
}

// Plano B do canal ao vivo: sem ele a tela ficaria parada no que mostrava -- "Conectando…" para sempre,
// ou uma barra que não anda. Enquanto o programa abre, ou com o canal fora, a tela pergunta o estado
// de tempos em tempos (e, com a gaveta de detalhes aberta, relê o que o programa escreveu).
let voltaDoPlanoB = 0;
setInterval(async () => {
  if (E && E.fase !== "abrindo" && canalVivo()) return;
  carregarEstado();
  const logNaTela = !$("#gaveta").hidden || $("#console").offsetParent !== null;
  if (!E || canalVivo() || !logNaTela || ++voltaDoPlanoB % 2) return;
  const log = await GET("/api/log");
  if (Array.isArray(log.linhas) && !canalVivo()) { logLinhas = log.linhas; pintarLog(); }
}, 2500);

// a janela pergunta antes de fechar no meio de uma montagem
window.LS = {
  async pedirFechar() {
    if (!(await confirmar({ titulo: "Fechar o Gerador?", atencao: true, sim: "Cancelar e fechar", nao: "Continuar aberto",
      texto: "Tem uma tarefa em andamento. Se fechar agora ela é interrompida." }))) return;
    POST("/api/fechar", { forcar: true });
  },
};

// ---------------------------------------------------------------- dicas (data-dica)
// No lugar do balão branco do Windows: uma dica com o visual do app. Com
// "data-so-cortado" ela só aparece se o texto não coube (reticências).
const balao = document.createElement("div");
balao.className = "balao";
balao.setAttribute("role", "tooltip");
document.body.appendChild(balao);
let balaoAlvo = null, balaoEspera = 0;

function estaCortado(el) {
  return [el, ...el.querySelectorAll("*")].some((x) => x.scrollWidth > x.clientWidth + 1);
}
function esconderBalao() {
  clearTimeout(balaoEspera);
  balaoAlvo = null;
  balao.classList.remove("visivel");
}
function mostrarBalao(alvo) {
  const texto = alvo.dataset.dica;
  if (!texto || !alvo.isConnected || (alvo.hasAttribute("data-so-cortado") && !estaCortado(alvo))) return;
  balao.textContent = texto;
  const a = alvo.getBoundingClientRect();
  const folga = 8, largura = balao.offsetWidth, altura = balao.offsetHeight;
  const x = Math.min(Math.max(folga, a.left + a.width / 2 - largura / 2), innerWidth - largura - folga);
  const emCima = a.top - altura - folga >= folga;   // em cima, se couber; senão embaixo
  balao.style.left = `${Math.round(x)}px`;
  balao.style.top = `${Math.round(emCima ? a.top - altura - folga : Math.min(a.bottom + folga, innerHeight - altura - folga))}px`;
  balao.classList.add("visivel");
}
document.addEventListener("mouseover", (e) => {
  const alvo = e.target.closest?.("[data-dica]") || null;
  if (alvo === balaoAlvo) return;
  esconderBalao();
  if (!alvo) return;
  balaoAlvo = alvo;
  balaoEspera = setTimeout(() => mostrarBalao(alvo), 420);
});
document.addEventListener("focusin", (e) => {
  const alvo = e.target.closest?.("[data-dica]");
  if (alvo && alvo.matches(":focus-visible")) { esconderBalao(); balaoAlvo = alvo; mostrarBalao(alvo); }
});
for (const evento of ["mousedown", "keydown", "wheel", "focusout"]) document.addEventListener(evento, esconderBalao, true);
document.addEventListener("scroll", esconderBalao, true);
window.addEventListener("blur", esconderBalao);
document.documentElement.addEventListener("mouseleave", esconderBalao);

// nada de menu de navegador nem de arrastar imagem: é um programa
document.addEventListener("contextmenu", (e) => { if (!e.target.closest("input,.console,.mono,.falha-texto")) e.preventDefault(); });
document.addEventListener("dragstart", (e) => e.preventDefault());
// a foto de um jogo não abriu (o código saiu do PC no meio do caminho)? volta o cartão das iniciais
document.addEventListener("error", (e) => {
  const img = e.target;
  if (!(img instanceof HTMLImageElement) || !img.dataset.sigla) return;
  const sigla = document.createElement("span");
  sigla.className = "jogo-sigla";
  sigla.textContent = img.dataset.sigla;
  const moldura = img.closest(".jogo-capa");
  if (moldura) moldura.classList.toggle("cheia", false);
  img.replaceWith(sigla);
}, true);

(async () => {
  const log = await GET("/api/log");
  logLinhas = log.linhas || [];
  ligarEventos();
  carregarEstado();
})();
})();
