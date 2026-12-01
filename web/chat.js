'use strict';
/* Viajud — chat de IA na página do processo (aba Chat). Usa os utilitários de app.js ($, esc, icone, api, aviso…).
   A resposta chega pelo fluxo SSE /api/chat/conversas/{id}/eventos; a mensagem final fica no servidor. */

const CHAT = { pid: null, processo: null, conversas: [], atual: null, fonte: null, viva: null, pendentes: [],
  enviando: 0, disponivel: true, motivo: '' };
const SUGESTOES_CHAT = ['Resuma o processo e a situação atual', 'O que a última intimação determina e qual é o prazo?',
  'Quais são os riscos e as alternativas neste caso?'];

// ------------------------------------------------------------------ Markdown simples (texto já escapado)
function mdInline(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, '$1<em>$2</em>');
}

function mdChat(texto) {
  const linhas = String(texto || '').replace(/\r/g, '').split('\n');
  let html = '', lista = null, para = [], codigo = null, tabela = [];
  const fecharPara = () => { if (para.length) { html += `<p>${para.map(mdInline).join('<br>')}</p>`; para = []; } };
  const fecharLista = () => { if (lista) { html += `</${lista}>`; lista = null; } };
  const celulas = (l) => l.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim());
  const fecharTabela = () => {
    if (!tabela.length) return;
    const sep = tabela.length > 1 && /^[\s|:-]+$/.test(tabela[1]);
    const cab = sep ? celulas(tabela[0]) : null;
    const corpo = tabela.slice(sep ? 2 : 0);
    html += `<div class="chat-tabela"><table>${cab ? `<thead><tr>${cab.map(c => `<th>${mdInline(c)}</th>`).join('')}</tr></thead>` : ''}<tbody>${
      corpo.map(l => `<tr>${celulas(l).map(c => `<td>${mdInline(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
    tabela = [];
  };
  const fechar = () => { fecharPara(); fecharLista(); fecharTabela(); };
  for (const linha of linhas) {
    if (codigo !== null) {
      if (/^\s*```/.test(linha)) { html += `<pre><code>${esc(codigo.join('\n'))}</code></pre>`; codigo = null; } else codigo.push(linha);
      continue;
    }
    if (/^\s*```/.test(linha)) { fechar(); codigo = []; continue; }
    if (/^\s*\|.*\|\s*$/.test(linha)) { fecharPara(); fecharLista(); tabela.push(linha); continue; }
    fecharTabela();
    const tit = /^(#{1,4})\s+(.*)$/.exec(linha);
    if (tit) { fechar(); const n = Math.min(6, tit[1].length + 2); html += `<h${n}>${mdInline(tit[2])}</h${n}>`; continue; }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(linha)) { fechar(); html += '<hr>'; continue; }
    const ul = /^\s*[-*•]\s+(.*)$/.exec(linha), ol = /^\s*\d+[.)]\s+(.*)$/.exec(linha);
    if (ul || ol) {
      fecharPara();
      const tipo = ul ? 'ul' : 'ol';
      if (lista !== tipo) { fecharLista(); html += `<${tipo}>`; lista = tipo; }
      html += `<li>${mdInline((ul || ol)[1])}</li>`;
      continue;
    }
    if (!linha.trim()) { fechar(); continue; }
    fecharLista();
    para.push(linha);
  }
  if (codigo !== null) html += `<pre><code>${esc(codigo.join('\n'))}</code></pre>`;
  fechar();
  return html;
}

// ------------------------------------------------------------------ montagem da aba
function montarChat(painel, d) {
  CHAT.processo = d;
  if (painel.dataset.pid === String(d.id) && $('#chat', painel)) {
    atualizarPropostasChat();
    return;
  }
  fecharFluxoChat();
  painel.dataset.pid = String(d.id);
  Object.assign(CHAT, { pid: d.id, conversas: [], atual: null, viva: null, pendentes: [], enviando: 0 });
  painel.innerHTML = `<div class="chat" id="chat">
      <div class="chat-topo">
        <select id="chat-conversas" aria-label="Conversas deste processo" hidden></select>
        <button type="button" class="btn peq fantasma" data-chat-nova>${icone('plus')}Nova conversa</button>
        <button type="button" class="btn-icone" data-chat-apagar aria-label="Apagar esta conversa" title="Apagar esta conversa" hidden>${icone('lixeira')}</button>
        <span class="chat-privado fraco">Só você vê as suas conversas.</span>
      </div>
      <div class="alerta" id="chat-aviso" hidden></div>
      <div class="chat-mensagens" id="chat-mensagens" role="log" aria-live="polite" aria-label="Mensagens da conversa"></div>
      <div class="chat-pe"><form class="chat-compositor" id="chat-form">
        <div class="chat-pendentes" id="chat-pendentes"></div>
        <textarea id="chat-texto" rows="1" aria-label="Mensagem para a IA"
          placeholder="Pergunte sobre o processo, envie documentos ou peça a petição…"></textarea>
        <div class="chat-acoes">
          <label class="btn-icone" title="Anexar arquivos (PDF, imagem, texto ou documento)" aria-label="Anexar arquivos">
            <input type="file" id="chat-arquivo" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.txt,.md,.csv,.docx,.doc,.odt,.rtf">${icone('anexo')}</label>
          <span class="chat-dica fraco">Enter envia · Shift+Enter quebra a linha</span>
          <button type="button" class="btn peq" id="chat-parar" hidden>${icone('stop-circle-outline')}Parar</button>
          <button type="submit" class="btn primario peq" id="chat-enviar">${icone('enviar')}Enviar</button>
        </div>
      </form></div>
    </div>`;
  ligarChat(painel);
  carregarConversasChat();
}

function ligarChat(painel) {
  const texto = $('#chat-texto', painel);
  const ajustar = () => { texto.style.height = 'auto'; texto.style.height = Math.min(texto.scrollHeight + 2, 220) + 'px'; };
  texto.addEventListener('input', ajustar);
  texto.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); enviarChat(); }
  });
  $('#chat-form', painel).addEventListener('submit', (e) => { e.preventDefault(); enviarChat(); });
  $('#chat-arquivo', painel).addEventListener('change', (e) => { anexarChat([...e.target.files]); e.target.value = ''; });
  $('#chat-parar', painel).addEventListener('click', pararChat);
  $('#chat-conversas', painel).addEventListener('change', (e) => abrirConversaChat(Number(e.target.value)));
  // Ao abrir a aba Chat, mostra o fim da conversa.
  new MutationObserver(() => { if (!painel.hidden) requestAnimationFrame(() => rolarChat(true)); })
    .observe(painel, { attributes: true, attributeFilter: ['hidden'] });
  const caixa = $('#chat', painel);
  caixa.addEventListener('dragover', (e) => { if (e.dataTransfer?.types?.includes('Files')) { e.preventDefault(); caixa.classList.add('arrastando'); } });
  caixa.addEventListener('dragleave', (e) => { if (!caixa.contains(e.relatedTarget)) caixa.classList.remove('arrastando'); });
  caixa.addEventListener('drop', (e) => {
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault();
    caixa.classList.remove('arrastando');
    anexarChat([...e.dataTransfer.files]);
  });
  // A edição da proposta fica no modelo: um redesenho (atualização do processo) não apaga o que a pessoa escreveu.
  const propostaDe = (el) => {
    const id = el.closest('[data-prop]')?.dataset.prop;
    for (const m of CHAT.atual?.mensagens || []) {
      const p = m.partes.find(x => x.tipo === 'proposta' && x.id === id);
      if (p) return p;
    }
    return null;
  };
  painel.addEventListener('input', (e) => {
    if (!e.target.matches('[data-cp-orientacao]')) return;
    const p = propostaDe(e.target);
    if (p) p.orientacao = e.target.value;
  });
  painel.addEventListener('change', (e) => {
    const p = e.target.matches('[data-cp-anexo], [data-cp-regra]') && propostaDe(e.target);
    if (!p) return;
    if (e.target.matches('[data-cp-regra]')) p.marcar_regra = e.target.checked;
    else {
      const id = Number(e.target.dataset.cpAnexo);
      p.anexos = (p.anexos || []).filter(x => x !== id).concat(e.target.checked ? [id] : []);
    }
  });
  painel.addEventListener('click', (e) => {
    const alvo = e.target.closest('button, [data-chat-sugestao]');
    if (!alvo || !painel.contains(alvo)) return;
    if (alvo.hasAttribute('data-chat-nova')) novaConversaChat();
    else if (alvo.hasAttribute('data-chat-apagar')) apagarConversaChat();
    else if (alvo.dataset.chatSugestao) { texto.value = alvo.dataset.chatSugestao; ajustar(); enviarChat(); }
    else if (alvo.dataset.chatRemover) removerPendenteChat(Number(alvo.dataset.chatRemover));
    else if (alvo.hasAttribute('data-cp-gerar')) gerarPropostaChat(alvo.closest('[data-prop]'));
    else if (alvo.hasAttribute('data-cp-descartar')) descartarPropostaChat(alvo.closest('[data-prop]'));
    else if (alvo.hasAttribute('data-cp-peca')) mudarAbaProcesso('peca');
  });
}

function chatVisivel() {
  const painel = $('#chat');
  return painel && document.body.contains(painel) && CHAT.pid === S.processo;
}

function estadoComposicao() {
  if (!chatVisivel()) return;
  const ocupado = !!CHAT.viva;
  $('#chat-parar').hidden = !ocupado;
  $('#chat-enviar').hidden = ocupado;
  $('#chat-enviar').disabled = !CHAT.disponivel || CHAT.enviando > 0;
  $('#chat-texto').disabled = !CHAT.disponivel;
  const aviso = $('#chat-aviso');
  aviso.hidden = CHAT.disponivel;
  aviso.textContent = CHAT.disponivel ? '' : CHAT.motivo;
  const sel = $('#chat-conversas');
  sel.hidden = CHAT.conversas.length < 2;
  sel.innerHTML = CHAT.conversas.map(c => `<option value="${c.id}" ${c.id === CHAT.atual?.id ? 'selected' : ''}>${esc(c.titulo)}</option>`).join('');
  $('[data-chat-apagar]').hidden = !CHAT.atual;
  $('#chat-pendentes').innerHTML = CHAT.pendentes.map(a => `<span class="chat-anexo${a.enviando ? ' enviando' : ''}">
      ${icone(a.enviando ? 'loading' : 'anexo')}<span>${esc(a.nome)}</span>${a.enviando ? '' :
      `<button type="button" class="btn-icone" data-chat-remover="${a.id}" aria-label="Remover ${esc(a.nome)}">${icone('close')}</button>`}</span>`).join('');
}

// ------------------------------------------------------------------ conversas
async function carregarConversasChat() {
  const pid = CHAT.pid;
  try {
    const r = await GET(`/api/chat/conversas?processo=${pid}`, true);
    if (CHAT.pid !== pid) return;
    Object.assign(CHAT, { conversas: r.conversas, disponivel: r.ok, motivo: r.motivo });
    if (r.conversas.length) await abrirConversaChat(r.conversas[0].id);
    else { CHAT.atual = null; renderMensagensChat(); }
  } catch (e) {
    if (CHAT.pid === pid && chatVisivel()) $('#chat-mensagens').innerHTML = `<p class="alerta erro">${esc(e.message)}</p>`;
  }
  estadoComposicao();
}

async function abrirConversaChat(id) {
  fecharFluxoChat();
  const pid = CHAT.pid;
  const c = await GET(`/api/chat/conversas/${id}`, true).catch(falha);
  if (!c || CHAT.pid !== pid) return;
  CHAT.atual = c;
  CHAT.pendentes = c.pendentes || [];
  renderMensagensChat();
  if (c.em_andamento) iniciarRespostaChat(0);
  estadoComposicao();
  rolarChat(true);
}

async function novaConversaChat() {
  if (CHAT.viva) return aviso('Aguarde a resposta terminar ou use Parar.');
  fecharFluxoChat();
  CHAT.atual = null;
  CHAT.pendentes = [];
  renderMensagensChat();
  estadoComposicao();
  $('#chat-texto').focus();
}

async function garantirConversaChat() {
  if (CHAT.atual) return CHAT.atual;
  const c = await POST('/api/chat/conversas', { processo_id: CHAT.pid });
  CHAT.atual = c;
  CHAT.conversas.unshift({ id: c.id, titulo: c.titulo });
  return c;
}

async function apagarConversaChat() {
  if (!CHAT.atual || !confirm('Apagar esta conversa e os arquivos enviados nela? Não dá para desfazer.')) return;
  try {
    await DEL(`/api/chat/conversas/${CHAT.atual.id}`);
    fecharFluxoChat();
    CHAT.conversas = CHAT.conversas.filter(c => c.id !== CHAT.atual.id);
    CHAT.atual = null;
    if (CHAT.conversas.length) await abrirConversaChat(CHAT.conversas[0].id);
    else { renderMensagensChat(); estadoComposicao(); }
  } catch (e) { falha(e); }
}

// ------------------------------------------------------------------ mensagens
function anexosDaConversa() {
  const lista = [];
  for (const m of CHAT.atual?.mensagens || []) {
    for (const p of m.partes) if (p.tipo === 'anexo') lista.push(p);
  }
  return lista;
}

function htmlParteChat(p, viva) {
  if (p.tipo === 'texto') return `<div class="chat-md">${mdChat(p.texto)}</div>`;
  if (p.tipo === 'atividade') return `<div class="chat-atividade">${icone('text-box-search-outline')}${esc(p.texto)}</div>`;
  if (p.tipo === 'proposta') return htmlPropostaChat(p, viva);
  if (p.tipo === 'erro') return `<div class="alerta erro">${esc(p.texto)}</div>`;
  if (p.tipo === 'aviso') return `<div class="chat-atividade">${esc(p.texto)}</div>`;
  return '';
}

function htmlMensagemChat(m, viva = false) {
  if (m.papel === 'usuario') {
    const textos = m.partes.filter(p => p.tipo === 'texto').map(p => esc(p.texto).replace(/\n/g, '<br>')).join('<br>');
    const anexos = m.partes.filter(p => p.tipo === 'anexo').map(p =>
      `<a class="chat-anexo" href="/api/chat/conversas/${CHAT.atual.id}/anexos/${p.id}" target="_blank" rel="noopener">${icone('anexo')}<span>${esc(p.nome)}</span></a>`).join('');
    return `<div class="chat-msg usuario"><div class="chat-balao">${textos ? `<div>${textos}</div>` : ''}${anexos ? `<div class="chat-anexos">${anexos}</div>` : ''}</div></div>`;
  }
  const corpo = m.partes.map(p => htmlParteChat(p, viva)).join('');
  const pensando = viva && !m.partes.some(p => p.tipo === 'texto' && p.texto.trim())
    ? `<div class="chat-atividade">${icone('loading')}Pensando…</div>` : '';
  return `<div class="chat-msg assistente${viva ? ' viva' : ''}">${corpo}${pensando}</div>`;
}

function renderMensagensChat() {
  if (!chatVisivel()) return;
  const caixa = $('#chat-mensagens');
  const msgs = CHAT.atual?.mensagens || [];
  if (!msgs.length && !CHAT.viva) {
    caixa.innerHTML = `<div class="chat-vazio">
        <div class="chat-vazio-icone">${icone('chat')}</div>
        <h2>Converse sobre este processo</h2>
        <p class="fraco">A IA lê os autos, a análise e a peça atual, com as instruções do escritório. Para gerar uma peça,
          ela propõe a orientação e você confirma: a geração é a mesma do botão das intimações.</p>
        <div class="chat-sugestoes">${SUGESTOES_CHAT.map(s => `<button type="button" class="btn peq" data-chat-sugestao="${esc(s)}">${esc(s)}</button>`).join('')}</div>
      </div>`;
    return;
  }
  caixa.innerHTML = msgs.map(m => htmlMensagemChat(m)).join('') + (CHAT.viva ? `<div id="chat-viva">${htmlMensagemChat(CHAT.viva, true)}</div>` : '');
}

function renderVivaChat() {
  if (!chatVisivel() || !CHAT.viva) return;
  if (CHAT.renderPendente) return;
  CHAT.renderPendente = requestAnimationFrame(() => {
    CHAT.renderPendente = 0;
    if (!chatVisivel() || !CHAT.viva) return;
    const perto = pertoDoFimChat();
    let el = $('#chat-viva');
    if (!el) { renderMensagensChat(); el = $('#chat-viva'); }
    if (el) el.innerHTML = htmlMensagemChat(CHAT.viva, true);
    if (perto) rolarChat(true);
  });
}

// A conversa rola junto com a página (a área de rolagem do app); só rola sozinha com a aba Chat à vista.
function roladorChat() {
  const chat = $('#chat');
  return chat && chat.offsetParent !== null ? (chat.closest('.area-rolagem') || document.scrollingElement) : null;
}

function pertoDoFimChat() {
  const r = roladorChat();
  return !r || r.scrollHeight - r.scrollTop - r.clientHeight < 160;
}

function rolarChat(forcar = false) {
  const r = chatVisivel() && roladorChat();
  if (r && (forcar || pertoDoFimChat())) r.scrollTop = r.scrollHeight;
}

// ------------------------------------------------------------------ anexos
async function anexarChat(arquivos) {
  if (!arquivos.length || !CHAT.disponivel) return;
  let conversa;
  try { conversa = await garantirConversaChat(); } catch (e) { return falha(e); }
  for (const arquivo of arquivos) {
    const temp = { id: -Date.now() - Math.random(), nome: arquivo.name, enviando: true };
    CHAT.pendentes.push(temp);
    CHAT.enviando++;
    estadoComposicao();
    try {
      const fd = new FormData();
      fd.append('arquivo', arquivo, arquivo.name);
      const a = await api('POST', `/api/chat/conversas/${conversa.id}/anexos`, fd);
      CHAT.pendentes.splice(CHAT.pendentes.indexOf(temp), 1, a);
    } catch (e) {
      CHAT.pendentes.splice(CHAT.pendentes.indexOf(temp), 1);
      aviso(`${arquivo.name}: ${e.message}`, 'erro');
    } finally {
      CHAT.enviando--;
      estadoComposicao();
    }
  }
}

async function removerPendenteChat(id) {
  try {
    await DEL(`/api/chat/conversas/${CHAT.atual.id}/anexos/${id}`);
    CHAT.pendentes = CHAT.pendentes.filter(a => a.id !== id);
    estadoComposicao();
  } catch (e) { falha(e); }
}

// ------------------------------------------------------------------ envio e resposta
async function enviarChat() {
  const campo = $('#chat-texto');
  const texto = campo.value.trim();
  const anexos = CHAT.pendentes.filter(a => !a.enviando);
  if (CHAT.viva || CHAT.enviando || (!texto && !anexos.length) || !CHAT.disponivel) return;
  try {
    const conversa = await garantirConversaChat();
    $('#chat-enviar').disabled = true;
    const r = await POST(`/api/chat/conversas/${conversa.id}/mensagens`, { texto, anexos: anexos.map(a => a.id) });
    campo.value = '';
    campo.style.height = 'auto';
    CHAT.pendentes = [];
    conversa.mensagens = [...(conversa.mensagens || []), r.mensagem];
    conversa.titulo = r.titulo;
    const item = CHAT.conversas.find(c => c.id === conversa.id);
    if (item) item.titulo = r.titulo;
    iniciarRespostaChat(0);
    rolarChat(true);
  } catch (e) {
    falha(e);
  } finally {
    estadoComposicao();
  }
}

function iniciarRespostaChat(desde) {
  const cid = CHAT.atual.id;
  CHAT.viva = { papel: 'assistente', partes: [] };
  renderMensagensChat();
  estadoComposicao();
  const fonte = new EventSource(`/api/chat/conversas/${cid}/eventos?desde=${desde}`);
  CHAT.fonte = fonte;
  fonte.onmessage = (e) => {
    if (CHAT.fonte !== fonte) return fonte.close();
    let ev;
    try { ev = JSON.parse(e.data); } catch { return; }
    aplicarEventoChat(ev, cid);
  };
  fonte.onerror = () => {
    // O EventSource se reconecta sozinho (Last-Event-ID). Fechado de vez (sessão, servidor reiniciado): recarrega.
    if (fonte.readyState === EventSource.CLOSED && CHAT.fonte === fonte) {
      CHAT.fonte = null;
      CHAT.viva = null;
      setTimeout(() => { if (CHAT.atual?.id === cid) abrirConversaChat(cid); }, 1500);
    }
  };
}

function aplicarEventoChat(ev, cid) {
  const viva = CHAT.viva;
  if (!viva || CHAT.atual?.id !== cid) return;
  if (ev.tipo === 'texto') {
    const ult = viva.partes.at(-1);
    if (ult?.tipo === 'texto') ult.texto += ev.texto; else viva.partes.push({ tipo: 'texto', texto: ev.texto });
    renderVivaChat();
  } else if (ev.tipo === 'atividade' || ev.tipo === 'proposta') {
    viva.partes.push(ev.parte);
    renderVivaChat();
  } else if (ev.tipo === 'fim') {
    fecharFluxoChat();
    if (ev.mensagem) CHAT.atual.mensagens = [...(CHAT.atual.mensagens || []), ev.mensagem];
    CHAT.viva = null;
    renderMensagensChat();
    estadoComposicao();
    rolarChat();
    if (!ev.mensagem) abrirConversaChat(cid);
  }
}

function fecharFluxoChat() {
  if (CHAT.fonte) CHAT.fonte.close();
  CHAT.fonte = null;
  CHAT.viva = null;
}

async function pararChat() {
  if (!CHAT.atual) return;
  try { await POST(`/api/chat/conversas/${CHAT.atual.id}/parar`); } catch (e) { falha(e); }
}

// ------------------------------------------------------------------ propostas de peça
function podeGerarChat() {
  const d = CHAT.processo;
  if (!d) return { ok: false, motivo: '' };
  if (ANDAMENTO.has(d.status)) return { ok: false, motivo: 'O processo está em andamento. Aguarde terminar para gerar.' };
  if (d.bloqueado_por && d.bloqueado_por !== S.eu.id) return { ok: false, motivo: `${d.bloqueado_nome || 'Outro usuário'} está trabalhando neste processo.` };
  return { ok: true, motivo: '' };
}

function htmlPropostaChat(p, viva) {
  const titulo = p.modo === 'nova_versao' ? `Gerar nova versão da peça (versão ${(p.versao_atual || 0) + 1})` : 'Gerar a peça';
  const cab = `<div class="cp-titulo">${icone('file-document-edit-outline')}<strong>${titulo}</strong></div>${p.resumo ? `<p>${esc(p.resumo)}</p>` : ''}`;
  if (p.estado === 'enviada') {
    const d = CHAT.processo || {};
    const pronta = d.versao >= p.versao_esperada && !ANDAMENTO.has(d.status);
    const situacao = pronta ? (d.status === 'concluido' ? `Versão ${p.versao_esperada} pronta.` : 'A geração terminou. Confira a aba Peça.')
      : ANDAMENTO.has(d.status) ? `${icone('loading')}Gerando a versão ${p.versao_esperada}…` : `Enviada para geração (versão ${p.versao_esperada}).`;
    return `<div class="chat-proposta enviada" data-prop="${esc(p.id)}">${cab}
      <details><summary>Orientação enviada</summary><p class="cp-orientacao">${esc(p.orientacao).replace(/\n/g, '<br>')}</p></details>
      <div class="linha cp-rodape"><span class="cp-situacao">${situacao}</span><button type="button" class="btn peq" data-cp-peca>Abrir a aba Peça</button></div></div>`;
  }
  if (p.estado === 'descartada') return `<div class="chat-proposta descartada" data-prop="${esc(p.id)}">${cab}<p class="fraco">Proposta descartada.</p></div>`;
  const anexos = anexosDaConversa();
  const pode = podeGerarChat();
  return `<div class="chat-proposta" data-prop="${esc(p.id)}">${cab}
    <label class="cp-rotulo"><span>Orientação para a geração <span class="fraco">(edite antes de gerar)</span></span>
      <textarea data-cp-orientacao rows="5" maxlength="4000" ${viva ? 'disabled' : ''}>${esc(p.orientacao)}</textarea></label>
    ${anexos.length ? `<fieldset class="cp-anexos"><legend>Arquivos da conversa que vão para a peça</legend>${anexos.map(a =>
      `<label class="check"><input type="checkbox" data-cp-anexo="${a.id}" ${(p.anexos || []).includes(a.id) ? 'checked' : ''} ${viva ? 'disabled' : ''}> ${esc(a.nome)}</label>`).join('')}</fieldset>` : ''}
    ${p.modo === 'nova_versao' ? `<label class="check"><input type="checkbox" data-cp-regra ${p.marcar_regra ? 'checked' : ''} ${viva ? 'disabled' : ''}> Usar também nas próximas peças</label>` : ''}
    <p class="fraco cp-nota">A peça segue as mesmas instruções, modelos e regras do botão das intimações.</p>
    ${!pode.ok && !viva ? `<p class="fraco cp-nota">${esc(pode.motivo)}</p>` : ''}
    <div class="linha"><button type="button" class="btn primario peq" data-cp-gerar ${viva || !pode.ok ? 'disabled' : ''}>Gerar</button>
      <button type="button" class="btn peq fantasma" data-cp-descartar ${viva ? 'disabled' : ''}>Descartar</button></div></div>`;
}

function atualizarProposta(prop) {
  for (const m of CHAT.atual?.mensagens || []) {
    const i = m.partes.findIndex(p => p.tipo === 'proposta' && p.id === prop.id);
    if (i >= 0) m.partes[i] = prop;
  }
  renderMensagensChat();
}

function atualizarPropostasChat() {
  if (!chatVisivel() || !$('#chat-mensagens .chat-proposta')) return;
  // Não redesenha enquanto a pessoa edita a orientação de uma proposta.
  if (document.activeElement?.closest?.('.chat-proposta:not(.enviada)')) return;
  const r = roladorChat();
  const pos = r?.scrollTop;
  renderMensagensChat();
  if (r) r.scrollTop = pos;
}

async function gerarPropostaChat(card) {
  if (!card || !CHAT.atual) return;
  const orientacao = $('[data-cp-orientacao]', card).value.trim();
  if (orientacao.length < 3) return aviso('Descreva a orientação da peça.', 'erro');
  const botao = $('[data-cp-gerar]', card);
  botao.disabled = true;
  try {
    const prop = await POST(`/api/chat/conversas/${CHAT.atual.id}/propostas/${card.dataset.prop}/gerar`, {
      orientacao, salvar_regra: !!$('[data-cp-regra]', card)?.checked,
      anexos: $$('[data-cp-anexo]', card).filter(c => c.checked).map(c => Number(c.dataset.cpAnexo)),
    });
    atualizarProposta(prop);
    aviso('Peça enviada para geração. Acompanhe na aba Peça.');
    carregarProcesso(true);
  } catch (e) {
    botao.disabled = false;
    falha(e);
  }
}

async function descartarPropostaChat(card) {
  if (!card || !CHAT.atual) return;
  try {
    atualizarProposta(await POST(`/api/chat/conversas/${CHAT.atual.id}/propostas/${card.dataset.prop}/descartar`));
  } catch (e) { falha(e); }
}
