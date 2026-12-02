'use strict';
/* Viajud — chat de IA. Duas formas, com a mesma caixa de conversa:
   - aba Chat da página do processo (montarChat), sobre aquele processo;
   - página Chat (paginaChat, a página inicial), o chat geral do escritório, com a lista de conversas no menu.
   Usa os utilitários de app.js ($, esc, icone, api, aviso…). A resposta chega pelo fluxo SSE
   /api/chat/conversas/{id}/eventos; a mensagem final fica no servidor. `@` cita processos e sistemas. */

const CHAT = { modo: 'processo', pid: null, processo: null, processos: {}, conversas: [], atual: null, fonte: null,
  viva: null, pendentes: [], mencoes: [], enviando: 0, disponivel: true, motivo: '', abertos: new Set(), resumo: null,
  timerPecas: 0 };
// Conversas do chat geral mais recentes (menu lateral).
const CHAT_RECENTES = { lista: [] };
const MENCAO = { aberta: false, itens: [], sel: 0, inicio: -1, termo: '', timer: 0, seq: 0 };
// Rótulo curto no botão; a pergunta completa é a mensagem enviada.
const SUGESTOES_CHAT = [
  ['Resumo do processo', 'Resuma o processo e a situação atual.'],
  ['Prazo da intimação', 'O que a última intimação determina e qual é o prazo?'],
  ['Riscos e alternativas', 'Quais são os riscos e as alternativas neste caso?'],
  ['Gerar a peça', 'Gere a peça adequada para a intimação pendente.'],
];
// Tamanho das respostas, escolhido na caixa de mensagem e guardado no perfil (vale no app do iPhone também).
const TAMANHOS_CHAT = [['concisa', 'Concisa', 'Só o essencial, em tópicos curtos'],
  ['equilibrada', 'Equilibrada', 'Os fundamentos principais'], ['detalhada', 'Detalhada', 'Fundamentos, riscos e alternativas']];
const SUGESTOES_GERAL = [
  ['Resumo do dia', 'Faça o resumo do dia: intimações novas, prazos próximos e peças prontas para protocolar.'],
  ['Prazos da semana', 'Quais intimações vencem nos próximos 7 dias e ainda não têm peça?'],
  ['Aguardando cliente', 'Quais processos estão aguardando informação ou documento do cliente?'],
  ['Prontas para protocolar', 'Quais peças estão prontas para protocolar?'],
];

// ------------------------------------------------------------------ Markdown simples (texto já escapado)
function mdInline(s) {
  return esc(s)
    // Links só para páginas do próprio Viajud (#processo/12…); endereços externos ficam como texto.
    .replace(/\[([^\]\n]+)\]\((#[A-Za-z0-9_/-]+)\)/g, '<a href="$2">$1</a>')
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

// ------------------------------------------------------------------ montagem
// Título e ações da conversa. No chat geral ficam no cabeçalho do app (#topo-pagina); no do processo, sobre a conversa.
function htmlTopoChat(geral) {
  const topo = geral
    ? `<h1 class="chat-titulo" id="chat-titulo"></h1>
       <button type="button" class="btn-icone" data-chat-renomear aria-label="Renomear esta conversa" title="Renomear" hidden>${icone('pencil-outline')}</button>`
    : '<select id="chat-conversas" aria-label="Conversas deste processo" hidden></select>';
  return `<div class="chat-topo">${topo}
        <span class="chat-topo-espaco"></span>
        <button type="button" class="btn peq fantasma" data-chat-nova hidden>${icone('plus')}Nova conversa</button>
        <button type="button" class="btn-icone" data-chat-apagar aria-label="Apagar esta conversa" title="Apagar esta conversa" hidden>${icone('lixeira')}</button>
      </div>`;
}

function htmlCaixaChat(geral) {
  const sugestoes = geral ? SUGESTOES_GERAL : SUGESTOES_CHAT;
  return `<div class="chat vazio${geral ? ' geral' : ''}" id="chat"><div class="chat-coluna">
      ${geral ? '' : htmlTopoChat(false)}
      <div class="alerta" id="chat-aviso" hidden></div>
      <div class="chat-mensagens" id="chat-mensagens" role="log" aria-live="polite" aria-label="Mensagens da conversa"></div>
      <div class="chat-pe">
        <div class="chat-mencoes" id="chat-mencoes" role="listbox" aria-label="Citar com @" hidden></div>
        <div class="chat-sugestoes" id="chat-sugestoes" role="group" aria-label="Sugestões">${sugestoes.map(([rotulo, texto]) =>
          `<button type="button" class="chat-sugestao" data-chat-sugestao="${esc(texto)}" title="${esc(texto)}">${esc(rotulo)}</button>`).join('')}</div>
        <form class="chat-compositor" id="chat-form">
          <div class="chat-pendentes" id="chat-pendentes"></div>
          <div class="chat-linha">
            <label class="chat-btn" title="Anexar arquivos (PDF, imagem, texto ou documento)" aria-label="Anexar arquivos">
              <input type="file" id="chat-arquivo" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.txt,.md,.csv,.docx,.doc,.odt,.rtf">${icone('plus')}</label>
            <textarea id="chat-texto" rows="1" aria-label="Mensagem para a IA" aria-autocomplete="list" aria-controls="chat-mencoes"
              placeholder="${geral ? 'Pergunte sobre o escritório…' : 'Pergunte sobre o processo…'}"></textarea>
            <button type="button" class="chat-tamanho" id="chat-tamanho" aria-haspopup="menu" aria-expanded="false"
              title="Tamanho das respostas da IA">${icone('filter-variant')}<span class="chat-tamanho-rotulo"></span>${icone('chevron-down')}</button>
            <button type="submit" class="chat-btn enviar" id="chat-enviar" aria-label="Enviar" title="Enviar (Enter)">${icone('enviar')}</button>
            <button type="button" class="chat-btn parar" id="chat-parar" aria-label="Parar a resposta" title="Parar a resposta" hidden>${icone('parar')}</button>
          </div>
        </form>
        <p class="chat-rodape">Só você vê esta conversa. A IA pode errar: confira nos autos.</p>
      </div>
    </div></div>`;
}

function reiniciarChat(modo, pid = null) {
  fecharFluxoChat();
  fecharMencoes();
  clearTimeout(CHAT.timerPecas);
  Object.assign(CHAT, { modo, pid, conversas: [], atual: null, viva: null, pendentes: [], mencoes: [], enviando: 0, resumo: null });
}

// Aba Chat da página do processo.
function montarChat(painel, d) {
  CHAT.processo = d;
  if (CHAT.modo === 'processo' && painel.dataset.pid === String(d.id) && $('#chat', painel)) {
    atualizarPropostasChat();
    return;
  }
  reiniciarChat('processo', d.id);
  painel.dataset.pid = String(d.id);
  painel.innerHTML = htmlCaixaChat(false);
  ligarChat(painel);
  carregarConversasChat();
}

// Página Chat (a inicial): #chat (conversa nova), #chat/12 (conversa 12), #chat/todas (todas as conversas).
async function paginaChat() {
  const area = (location.hash || '#chat').slice(1).split('/')[1] || 'nova';
  S.chatArea = area;
  if (area === 'todas') return paginaConversasChat();
  reiniciarChat('geral');
  CHAT.processo = null;
  $('#principal').innerHTML = `<div id="pagina-chat" class="pagina-chat">${htmlCaixaChat(true)}</div>`;
  const topo = $('#topo-pagina');
  if (topo) topo.innerHTML = htmlTopoChat(true);
  ligarChat($('#pagina-chat'));
  await carregarConversasChat(/^\d+$/.test(area) ? Number(area) : null);
}

// Troca de conversa pelo menu sem redesenhar a página (rota() chama com a página Chat já aberta).
function rotaChat(area) {
  S.chatArea = area || 'nova';
  if (/^\d+$/.test(area || '')) {
    if (CHAT.atual?.id !== Number(area)) abrirConversaChat(Number(area));
  } else if (CHAT.atual || CHAT.viva) novaConversaChat(false);
}

function ligarChat(painel) {
  const texto = $('#chat-texto', painel);
  const ajustar = () => {
    texto.style.height = 'auto';
    texto.style.height = Math.min(texto.scrollHeight, 240) + 'px';
    botaoEnviarChat();
  };
  CHAT.ajustarTexto = ajustar;
  texto.addEventListener('input', () => { ajustar(); detectarMencao(texto); });
  texto.addEventListener('click', () => detectarMencao(texto));
  texto.addEventListener('blur', () => setTimeout(fecharMencoes, 150));
  texto.addEventListener('keydown', (e) => {
    if (MENCAO.aberta && !e.isComposing) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        MENCAO.sel = (MENCAO.sel + (e.key === 'ArrowDown' ? 1 : -1) + MENCAO.itens.length) % MENCAO.itens.length;
        renderMencoes();
        return;
      }
      if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); escolherMencao(MENCAO.sel); return; }
      if (e.key === 'Escape') { e.preventDefault(); fecharMencoes(); return; }
    }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); enviarChat(); }
  });
  $('#chat-form', painel).addEventListener('submit', (e) => { e.preventDefault(); enviarChat(); });
  $('#chat-arquivo', painel).addEventListener('change', (e) => { anexarChat([...e.target.files]); e.target.value = ''; });
  $('#chat-parar', painel).addEventListener('click', pararChat);
  // Tamanho das respostas: a lista do app (menu de opções, componentes.js), aberta para cima, acima do campo.
  const tamanho = $('#chat-tamanho', painel);
  const mostrarTamanho = (valor) => {
    const [, rotulo] = TAMANHOS_CHAT.find(([v]) => v === valor) || TAMANHOS_CHAT[0];
    $('.chat-tamanho-rotulo', tamanho).textContent = rotulo;
    tamanho.setAttribute('aria-label', `Tamanho das respostas da IA: ${rotulo}`);
  };
  mostrarTamanho(S.eu?.chat_respostas || 'concisa');
  const escolherTamanho = async (valor) => {
    const antes = S.eu?.chat_respostas || 'concisa';
    if (valor === antes) return;
    mostrarTamanho(valor);
    try {
      const r = await api('PATCH', '/api/perfil', { chat_respostas: valor });
      S.eu = { ...S.eu, chat_respostas: r.chat_respostas };
    } catch (e) { mostrarTamanho(antes); falha(e); }
  };
  const abrirTamanhos = (e) => {
    const atual = S.eu?.chat_respostas || 'concisa';
    abrirMenuContexto(e, TAMANHOS_CHAT.map(([valor, rotulo, dica]) =>
      ({ rotulo, dica, marcado: valor === atual, aoClicar: () => escolherTamanho(valor) })),
    'Tamanho das respostas da IA', { ancora: tamanho, acima: true });
  };
  tamanho.addEventListener('click', abrirTamanhos);
  tamanho.addEventListener('keydown', (e) => { if (e.key === 'ArrowUp' || e.key === 'ArrowDown') abrirTamanhos(e); });
  $('#chat-conversas', painel)?.addEventListener('change', (e) => abrirConversaChat(Number(e.target.value)));
  const listaMencoes = $('#chat-mencoes', painel);
  listaMencoes.addEventListener('mousedown', (e) => e.preventDefault());      // o foco fica no campo
  listaMencoes.addEventListener('click', (e) => {
    const op = e.target.closest('[data-mencao-i]');
    if (op) escolherMencao(Number(op.dataset.mencaoI));
  });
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
  // Grupos de consultas abertos continuam abertos depois de um redesenho.
  painel.addEventListener('toggle', (e) => {
    const chave = e.target.dataset?.passos;
    if (!chave) return;
    if (e.target.open) CHAT.abertos.add(chave); else CHAT.abertos.delete(chave);
  }, true);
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
    if (!alvo || !painel.contains(alvo) || alvo.closest('#chat-mencoes')) return;
    if (alvo.hasAttribute('data-chat-nova')) novaConversaChat();
    else if (alvo.hasAttribute('data-chat-apagar')) apagarConversaChat();
    else if (alvo.hasAttribute('data-chat-renomear')) renomearConversaChat(CHAT.atual);
    else if (alvo.dataset.chatSugestao) { texto.value = alvo.dataset.chatSugestao; ajustar(); enviarChat(); }
    else if (alvo.dataset.chatRemover) removerPendenteChat(Number(alvo.dataset.chatRemover));
    else if (alvo.hasAttribute('data-cp-gerar')) gerarPropostaChat(alvo.closest('[data-prop]'));
    else if (alvo.hasAttribute('data-cp-descartar')) descartarPropostaChat(alvo.closest('[data-prop]'));
    else if (alvo.hasAttribute('data-cp-peca')) mudarAbaProcesso('peca');
    else if (alvo.dataset.chatPdf) abrirPdfChat(alvo.dataset.chatPdf, alvo.dataset.nome, alvo.dataset.versao, Number(alvo.dataset.pid));
    else if (alvo.hasAttribute('data-chat-copiar')) copiarRespostaChat(alvo);
    else if (alvo.dataset.regra) regraChat(alvo, alvo.dataset.regra, alvo.dataset.acao);
    else if (alvo.dataset.chatProtocolar) protocolarChat(Number(alvo.dataset.chatProtocolar));
  });
}

const chaveChat = () => (CHAT.modo === 'geral' ? 'geral' : CHAT.pid);

function chatVisivel() {
  const caixa = $('#chat');
  if (!caixa || !document.body.contains(caixa)) return false;
  return CHAT.modo === 'geral' ? S.pagina === 'chat' && !!$('#pagina-chat') : CHAT.pid === S.processo;
}

// O botão de enviar só fica ativo com texto ou arquivo (como no Claude).
function botaoEnviarChat() {
  const botao = chatVisivel() && $('#chat-enviar');
  if (!botao) return;
  const temConteudo = !!$('#chat-texto').value.trim() || CHAT.pendentes.some(a => !a.enviando);
  botao.disabled = !CHAT.disponivel || CHAT.enviando > 0 || !temConteudo;
}

function estadoComposicao() {
  if (!chatVisivel()) return;
  const ocupado = !!CHAT.viva;
  $('#chat-parar').hidden = !ocupado;
  $('#chat-enviar').hidden = ocupado;
  $('#chat-texto').disabled = !CHAT.disponivel;
  $$('[data-chat-sugestao]').forEach(b => { b.disabled = ocupado || !CHAT.disponivel; });
  $('[data-chat-nova]').hidden = !CHAT.atual;
  const aviso = $('#chat-aviso');
  aviso.hidden = CHAT.disponivel;
  aviso.textContent = CHAT.disponivel ? '' : CHAT.motivo;
  const sel = $('#chat-conversas');
  if (sel) {
    sel.hidden = CHAT.conversas.length < 2;
    sel.innerHTML = CHAT.conversas.map(c => `<option value="${c.id}" ${c.id === CHAT.atual?.id ? 'selected' : ''}>${esc(c.titulo)}</option>`).join('');
  }
  const titulo = $('#chat-titulo');
  if (titulo) titulo.textContent = CHAT.atual?.titulo || '';
  const renomear = $('[data-chat-renomear]');
  if (renomear) renomear.hidden = !CHAT.atual;
  $('[data-chat-apagar]').hidden = !CHAT.atual;
  $('#chat-pendentes').innerHTML = CHAT.pendentes.map(a => `<span class="chat-anexo${a.enviando ? ' enviando' : ''}">
      ${icone(a.enviando ? 'loading' : 'anexo')}<span>${esc(a.nome)}</span>${a.enviando ? '' :
      `<button type="button" class="btn-icone" data-chat-remover="${a.id}" aria-label="Remover ${esc(a.nome)}">${icone('close')}</button>`}</span>`).join('');
  botaoEnviarChat();
}

// ------------------------------------------------------------------ conversas
async function carregarConversasChat(abrirId = null) {
  const chave = chaveChat();
  try {
    const url = CHAT.modo === 'geral' ? '/api/chat/conversas' : `/api/chat/conversas?processo=${CHAT.pid}`;
    const r = await GET(url, true);
    if (chaveChat() !== chave) return;
    Object.assign(CHAT, { conversas: r.conversas, disponivel: r.ok, motivo: r.motivo });
    if (CHAT.modo === 'geral') {
      atualizarRecentesChat(r.conversas);
      if (abrirId) await abrirConversaChat(abrirId);
      else { CHAT.atual = null; renderMensagensChat(); carregarResumoChat(); }
    } else if (r.conversas.length) await abrirConversaChat(r.conversas[0].id);
    else { CHAT.atual = null; renderMensagensChat(); }
  } catch (e) {
    if (chaveChat() === chave && chatVisivel()) $('#chat-mensagens').innerHTML = `<p class="alerta erro">${esc(e.message)}</p>`;
  }
  estadoComposicao();
}

async function abrirConversaChat(id) {
  fecharFluxoChat();
  const chave = chaveChat();
  const c = await GET(`/api/chat/conversas/${id}`, true).catch((e) => {
    falha(e);
    if (CHAT.modo === 'geral' && chatVisivel()) location.hash = '#chat';
  });
  if (!c || chaveChat() !== chave) return;
  CHAT.atual = c;
  CHAT.pendentes = c.pendentes || [];
  CHAT.mencoes = [];
  renderMensagensChat();
  if (c.em_andamento) iniciarRespostaChat(0);
  estadoComposicao();
  rolarChat(true);
  acompanharPecasChat();
}

async function novaConversaChat(mudarEndereco = true) {
  if (CHAT.viva) return aviso('Aguarde a resposta terminar ou use Parar.');
  fecharFluxoChat();
  CHAT.atual = null;
  CHAT.pendentes = [];
  CHAT.mencoes = [];
  if (CHAT.modo === 'geral') {
    S.chatArea = 'nova';
    if (mudarEndereco && location.hash !== '#chat/nova') history.replaceState(null, '', '#chat/nova');
    marcarSubmenus();
    carregarResumoChat();
  }
  renderMensagensChat();
  estadoComposicao();
  $('#chat-texto').focus();
}

async function garantirConversaChat() {
  if (CHAT.atual) return CHAT.atual;
  const c = await POST('/api/chat/conversas', { processo_id: CHAT.modo === 'geral' ? null : CHAT.pid });
  CHAT.atual = c;
  CHAT.conversas.unshift({ id: c.id, titulo: c.titulo, processo_id: c.processo_id });
  if (CHAT.modo === 'geral') {
    // O endereço passa a ser o da conversa (sem redesenhar a página); o menu ganha a conversa.
    S.chatArea = String(c.id);
    history.replaceState(null, '', `#chat/${c.id}`);
    atualizarRecentesChat(CHAT.conversas);
  }
  return c;
}

// Confirmação (o AlertDialog do shadcn, pela janela do app): apagar não tem volta.
const confirmarApagarChat = (c) => dialogo({ titulo: 'Apagar conversa', botao: 'Apagar', perigo: true,
  mensagem: `Apagar ${c?.titulo ? `a conversa “${c.titulo}”` : 'esta conversa'} e os arquivos enviados nela? Não dá para desfazer.` });

async function apagarConversaChat() {
  if (!CHAT.atual || !await confirmarApagarChat(CHAT.atual)) return;
  try {
    await DEL(`/api/chat/conversas/${CHAT.atual.id}`);
    fecharFluxoChat();
    CHAT.conversas = CHAT.conversas.filter(c => c.id !== CHAT.atual.id);
    CHAT.atual = null;
    if (CHAT.modo === 'geral') {
      atualizarRecentesChat(CHAT.conversas);
      novaConversaChat();
    } else if (CHAT.conversas.length) await abrirConversaChat(CHAT.conversas[0].id);
    else { renderMensagensChat(); estadoComposicao(); }
    aviso('Conversa apagada.', 'ok');
  } catch (e) { falha(e); }
}

// Apagar uma conversa qualquer (menu de contexto do painel e lista de conversas); a aberta segue o caminho acima.
async function apagarConversaPorIdChat(c) {
  if (CHAT.atual?.id === c.id && $('#pagina-chat')) return apagarConversaChat();
  if (!await confirmarApagarChat(c)) return false;
  try {
    await DEL(`/api/chat/conversas/${c.id}`);
    CHAT.conversas = CHAT.conversas.filter(x => x.id !== c.id);
    atualizarRecentesChat(CHAT_RECENTES.lista.filter(x => x.id !== c.id));
    aviso('Conversa apagada.', 'ok');
    return true;
  } catch (e) { falha(e); return false; }
}

async function renomearConversaChat(c) {
  if (!c) return null;
  const r = await dialogo({ titulo: 'Renomear conversa', botao: 'Salvar',
    campos: campo('Nome da conversa', `<input type="text" name="titulo" required maxlength="200" autocomplete="off" value="${esc(c.titulo || '')}">`) });
  const titulo = r?.titulo;
  if (!titulo || !titulo.trim() || titulo.trim() === c.titulo) return null;
  try {
    const r = await api('PATCH', `/api/chat/conversas/${c.id}`, { titulo: titulo.trim() });
    for (const x of [CHAT.atual, ...CHAT.conversas, ...CHAT_RECENTES.lista]) if (x && x.id === c.id) x.titulo = r.titulo;
    estadoComposicao();
    atualizarMenuChat();
    return r;
  } catch (e) { falha(e); return null; }
}

// Título e ações da conversa geral, no cabeçalho do app (fora do painel do chat, que tem o próprio clique).
document.addEventListener('click', (e) => {
  const alvo = e.target.closest('#topo-pagina button');
  if (!alvo || CHAT.modo !== 'geral') return;
  if (alvo.hasAttribute('data-chat-nova')) novaConversaChat();
  else if (alvo.hasAttribute('data-chat-apagar')) apagarConversaChat();
  else if (alvo.hasAttribute('data-chat-renomear')) renomearConversaChat(CHAT.atual);
});

// ------------------------------------------------------------------ menu lateral (conversas recentes do chat geral)
function submenuChat() {
  // A nova conversa é o "+" na linha do Chat (painelNavegacao).
  return [...CHAT_RECENTES.lista.slice(0, 8).map(c => ({ chave: String(c.id), nome: c.titulo })),
    ...(CHAT_RECENTES.lista.length ? [{ chave: 'todas', nome: 'Todas as conversas' }] : [])];
}

function atualizarMenuChat() {
  const sub = $('#submenu-chat');
  if (!sub) return;
  sub.innerHTML = submenuChat().map(({ chave, nome }) => `<div class="linha-nav"><a href="#chat/${chave}" data-sub="${chave}"
    class="item-nav${/^\d+$/.test(chave) ? ' item-conversa' : ''}" title="${esc(nome)}"><span class="rotulo-nav">${esc(nome)}</span></a></div>`).join('');
  marcarSubmenus();
}

function atualizarRecentesChat(lista) {
  CHAT_RECENTES.lista = (lista || []).filter(c => !c.processo_id);
  atualizarMenuChat();
}

async function carregarRecentesChat() {
  try {
    const r = await GET('/api/chat/conversas', true);
    atualizarRecentesChat(r.conversas);
  } catch { /* o menu fica só com o "+" de nova conversa */ }
}

// ------------------------------------------------------------------ resumo do dia (só para as sugestões do chat geral)
async function carregarResumoChat() {
  try {
    const r = await GET('/api/chat/resumo', true);
    if (CHAT.modo !== 'geral') return;
    CHAT.resumo = r;
    if (!CHAT.atual && !CHAT.viva) renderMensagensChat();
  } catch { /* sem o resumo, ficam as sugestões padrão */ }
}

// ------------------------------------------------------------------ todas as conversas (#chat/todas)
async function paginaConversasChat() {
  reiniciarChat('lista');
  $('#principal').innerHTML = `<div id="pagina-conversas" class="pagina-conversas">${tituloPagina('Conversas',
    'As suas conversas com a IA: as do chat geral e as dos processos. Só você as vê.',
    `<a class="btn primario" href="#chat/nova">${icone('plus')}Nova conversa</a>`)}
    <label class="campo-busca">${icone('magnify')}<input type="search" id="busca-conversas" placeholder="Buscar pelo nome da conversa ou pelo número do processo" aria-label="Buscar conversas"></label>
    <div id="lista-conversas" class="lista-conversas">${esqueleto(5, 'Carregando as conversas…')}</div></div>`;
  const raiz = $('#pagina-conversas');
  let lista = [];
  const desenhar = () => {
    const termo = $('#busca-conversas', raiz).value.trim().toLowerCase();
    const vis = lista.filter(c => !termo || `${c.titulo} ${c.numero || ''}`.toLowerCase().includes(termo));
    $('#lista-conversas', raiz).innerHTML = vis.length ? vis.map(c => `<div class="lc-linha" data-id="${c.id}">
        <a class="lc-titulo" href="${c.processo_id ? `#processo/${c.processo_id}/chat` : `#chat/${c.id}`}">${icone('chat')}<span>${esc(c.titulo)}</span></a>
        ${c.processo_id ? `<a class="lc-processo" href="#processo/${c.processo_id}/chat">${esc(c.numero || 'Processo')}</a>` : '<span class="lc-processo geral">Chat geral</span>'}
        <span class="lc-data">${esc(dataHoraCurtaChat(c.atualizado_em))}</span>
        <button type="button" class="btn-icone" data-lc-renomear aria-label="Renomear ${esc(c.titulo)}" title="Renomear">${icone('pencil-outline')}</button>
        <button type="button" class="btn-icone" data-lc-apagar aria-label="Apagar ${esc(c.titulo)}" title="Apagar">${icone('lixeira')}</button></div>`).join('')
      : `<p class="estado-lista">${lista.length ? 'Nenhuma conversa encontrada.' : 'Nenhuma conversa ainda.'}</p>`;
  };
  $('#busca-conversas', raiz).addEventListener('input', desenhar);
  raiz.addEventListener('click', async (e) => {
    const linha = e.target.closest('.lc-linha');
    const c = linha && lista.find(x => x.id === Number(linha.dataset.id));
    if (!c) return;
    if (e.target.closest('[data-lc-renomear]')) {
      const r = await renomearConversaChat(c);
      if (r) { c.titulo = r.titulo; desenhar(); }
    } else if (e.target.closest('[data-lc-apagar]')) {
      if (!await apagarConversaPorIdChat(c)) return;
      lista = lista.filter(x => x.id !== c.id);
      atualizarRecentesChat(lista);
      desenhar();
    }
  });
  try {
    const r = await GET('/api/chat/conversas?todas=1');
    if (!raiz.isConnected) return;
    lista = r.conversas;
    atualizarRecentesChat(lista);
    desenhar();
  } catch (e) {
    if (raiz.isConnected) $('#lista-conversas', raiz).innerHTML = `<p class="alerta erro" role="alert">${esc(e.message)}</p>`;
  }
}

function dataHoraCurtaChat(valor) {
  if (!valor) return '';
  const d = new Date(String(valor).replace(' ', 'T') + (/[zZ]|[+-]\d\d:?\d\d$/.test(valor) ? '' : 'Z'));
  if (Number.isNaN(d.getTime())) return '';
  const hoje = new Date();
  return d.toDateString() === hoje.toDateString()
    ? d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: d.getFullYear() === hoje.getFullYear() ? undefined : '2-digit' });
}

// ------------------------------------------------------------------ menções com @
function detectarMencao(campo) {
  const ate = campo.selectionStart;
  if (ate !== campo.selectionEnd) return fecharMencoes();
  const m = /(^|\s)@([^\s@]{0,40})$/.exec(campo.value.slice(0, ate));
  if (!m) return fecharMencoes();
  MENCAO.inicio = ate - m[2].length - 1;
  MENCAO.termo = m[2];
  clearTimeout(MENCAO.timer);
  MENCAO.timer = setTimeout(buscarMencoes, 150);
}

async function buscarMencoes() {
  const seq = ++MENCAO.seq;
  try {
    const r = await GET(`/api/chat/mencoes?q=${encodeURIComponent(MENCAO.termo)}`, true);
    if (seq !== MENCAO.seq || MENCAO.inicio < 0) return;
    MENCAO.itens = r.itens || [];
    MENCAO.sel = 0;
    renderMencoes();
  } catch { fecharMencoes(); }
}

function renderMencoes() {
  const caixa = chatVisivel() && $('#chat-mencoes');
  if (!caixa) return;
  MENCAO.aberta = MENCAO.itens.length > 0;
  caixa.hidden = !MENCAO.aberta;
  $('#chat-texto')?.setAttribute('aria-expanded', String(MENCAO.aberta));
  caixa.innerHTML = MENCAO.itens.map((it, i) => `<button type="button" role="option" tabindex="-1" id="chat-mencao-${i}"
      class="chat-mencao-op${i === MENCAO.sel ? ' sel' : ''}" aria-selected="${i === MENCAO.sel}" data-mencao-i="${i}">
      ${icone(it.tipo === 'processo' ? 'file-document-edit-outline' : 'bank-outline')}
      <span><strong>${esc(it.rotulo)}</strong>${it.detalhe ? `<small>${esc(it.detalhe)}</small>` : ''}</span></button>`).join('');
  if (MENCAO.aberta) {
    $('#chat-texto')?.setAttribute('aria-activedescendant', `chat-mencao-${MENCAO.sel}`);
    $(`#chat-mencao-${MENCAO.sel}`)?.scrollIntoView({ block: 'nearest' });
  }
}

function fecharMencoes() {
  clearTimeout(MENCAO.timer);
  MENCAO.seq++;
  Object.assign(MENCAO, { aberta: false, itens: [], inicio: -1 });
  const caixa = $('#chat-mencoes');
  if (caixa) { caixa.hidden = true; caixa.innerHTML = ''; }
  $('#chat-texto')?.removeAttribute('aria-activedescendant');
  $('#chat-texto')?.setAttribute('aria-expanded', 'false');
}

function escolherMencao(i) {
  const it = MENCAO.itens[i];
  const campo = $('#chat-texto');
  if (!it || !campo || MENCAO.inicio < 0) return fecharMencoes();
  const fim = campo.selectionStart;
  const inserido = `@${it.rotulo} `;
  campo.value = campo.value.slice(0, MENCAO.inicio) + inserido + campo.value.slice(fim);
  const pos = MENCAO.inicio + inserido.length;
  campo.setSelectionRange(pos, pos);
  if (!CHAT.mencoes.some(m => m.tipo === it.tipo && String(m.id) === String(it.id))) {
    CHAT.mencoes.push({ tipo: it.tipo, id: it.id, rotulo: it.rotulo });
  }
  fecharMencoes();
  campo.focus();
  CHAT.ajustarTexto?.();
}

// ------------------------------------------------------------------ mensagens
function anexosDaConversa() {
  const lista = [];
  for (const m of CHAT.atual?.mensagens || []) {
    for (const p of m.partes) if (p.tipo === 'anexo') lista.push(p);
  }
  return lista;
}

// Consultas seguidas da IA (ler um documento, procurar, calcular) viram uma linha só, que abre ao clicar.
function htmlPassosChat(passos, chave, trabalhando) {
  const ult = passos.at(-1).texto;
  if (trabalhando) return `<div class="chat-passo">${icone('loading')}<span>${esc(ult)}…</span></div>`;
  if (passos.length === 1) return `<div class="chat-passo">${icone('text-box-search-outline')}<span>${esc(ult)}</span></div>`;
  return `<details class="chat-passos" data-passos="${esc(chave)}" ${CHAT.abertos.has(chave) ? 'open' : ''}>
    <summary>${icone('text-box-search-outline')}<span>${passos.length} consultas aos autos e às ferramentas</span>${icone('chevron-down')}</summary>
    <ul>${passos.map(p => `<li>${esc(p.texto)}</li>`).join('')}</ul></details>`;
}

const semSugestoesChat = (t) => String(t || '').replace(/<sugest(?:oes|ões)>[\s\S]*$/i, '').replace(/<s[ugestõoe]{0,9}$/i, '').trimEnd();

function htmlParteChat(p, viva) {
  if (p.tipo === 'texto') { const t = semSugestoesChat(p.texto); return t ? `<div class="chat-md">${mdChat(t)}</div>` : ''; }
  if (p.tipo === 'sugestoes') return '';
  if (p.tipo === 'peca') return htmlPecaChat(p);
  if (p.tipo === 'regra') return htmlRegraChat(p, viva);
  if (p.tipo === 'proposta') return htmlPropostaChat(p, viva);
  if (p.tipo === 'erro') return `<div class="alerta erro">${esc(p.texto)}</div>`;
  if (p.tipo === 'aviso') return `<div class="chat-passo">${esc(p.texto)}</div>`;
  return '';
}

function hrefMencao(p) {
  return p.alvo === 'processo' ? `#processo/${Number(p.id)}/chat` : MESAS.includes(p.id) ? `#intimacoes/${p.id}` : '';
}

// Texto do usuário com as menções viradas em links para o item citado.
function textoUsuarioChat(m) {
  let html = m.partes.filter(p => p.tipo === 'texto').map(p => esc(p.texto)).join('\n');
  for (const p of m.partes.filter(x => x.tipo === 'mencao')) {
    const marca = '@' + esc(p.rotulo);
    const href = hrefMencao(p);
    const etiqueta = href ? `<a class="chat-mencao" href="${href}">${marca}</a>` : `<span class="chat-mencao">${marca}</span>`;
    html = html.includes(marca) ? html.split(marca).join(etiqueta) : `${html}${html ? ' ' : ''}${etiqueta}`;
  }
  return html.replace(/\n/g, '<br>');
}

// Ordem de leitura (a mesma do servidor, chat.ordenar_partes): o texto com as consultas, depois a peça e, no fim, o
// aviso de interrupção ou a falha. A IA pode chamar gerar_peca antes de escrever o relatório: a peça fica por último.
const ORDEM_PARTES_CHAT = { peca: 1, proposta: 1, regra: 1, aviso: 2, erro: 2, sugestoes: 3 };
function ordenarPartesChat(partes) {
  return partes.map((p, i) => ({ p, i, g: ORDEM_PARTES_CHAT[p.tipo] || 0 }))
    .sort((a, b) => a.g - b.g || a.i - b.i).map(x => x.p);
}

function htmlMensagemChat(m, viva = false) {
  if (m.papel === 'usuario') {
    const textos = textoUsuarioChat(m);
    const anexos = m.partes.filter(p => p.tipo === 'anexo').map(p =>
      `<a class="chat-anexo" href="/api/chat/conversas/${CHAT.atual.id}/anexos/${p.id}" target="_blank" rel="noopener">${icone('anexo')}<span>${esc(p.nome)}</span></a>`).join('');
    return `<div class="chat-msg usuario"><div class="chat-balao">${textos ? `<div>${textos}</div>` : ''}${anexos ? `<div class="chat-anexos">${anexos}</div>` : ''}</div></div>`;
  }
  const partes = ordenarPartesChat(m.partes);
  const ultima = m.partes.at(-1);                      // a última que chegou (a consulta em andamento)
  const leitura = partes.filter(p => !ORDEM_PARTES_CHAT[p.tipo]);
  let corpo = '';
  for (let i = 0; i < leitura.length; i++) {
    if (leitura[i].tipo !== 'atividade') { corpo += htmlParteChat(leitura[i], viva); continue; }
    const inicio = i;
    while (i + 1 < leitura.length && leitura[i + 1].tipo === 'atividade') i++;
    const grupo = leitura.slice(inicio, i + 1);
    corpo += htmlPassosChat(grupo, `${m.id ?? 'viva'}-${inicio}`, viva && grupo.includes(ultima));
  }
  // Ainda sem nada, ou com a peça já pedida e o relatório por vir.
  if (viva && (!ultima || ORDEM_PARTES_CHAT[ultima.tipo])) corpo += `<div class="chat-passo">${icone('loading')}<span>Pensando…</span></div>`;
  corpo += partes.filter(p => ORDEM_PARTES_CHAT[p.tipo]).map(p => htmlParteChat(p, viva)).join('');
  const acoes = !viva && m.partes.some(p => p.tipo === 'texto' && semSugestoesChat(p.texto))
    ? `<div class="chat-acoes"><button type="button" class="chat-acao" data-chat-copiar aria-label="Copiar a resposta" title="Copiar a resposta">${icone('content-copy')}</button></div>` : '';
  return `<div class="chat-msg assistente${viva ? ' viva' : ''}">${corpo}${acoes}</div>`;
}

// Copia a resposta com a formatação (negrito, listas e tabelas colam assim no Word e no e-mail) e em texto simples.
async function copiarRespostaChat(botao) {
  const blocos = $$('.chat-md', botao.closest('.chat-msg'));
  if (!blocos.length) return;
  const caixa = document.createElement('div');
  for (const b of blocos) caixa.append(...b.cloneNode(true).childNodes);
  for (const a of caixa.querySelectorAll('a')) a.replaceWith(...a.childNodes);   // links do Viajud não valem fora dele
  const texto = blocos.map(b => b.innerText.trim()).join('\n\n');
  let ok = false;
  try {
    if (window.ClipboardItem && navigator.clipboard?.write) {
      await navigator.clipboard.write([new ClipboardItem({
        'text/html': new Blob([caixa.innerHTML], { type: 'text/html' }),
        'text/plain': new Blob([texto], { type: 'text/plain' }),
      })]);
      ok = true;
    }
  } catch { /* sem permissão para HTML: copia só o texto */ }
  if (!ok) ok = await copiarTexto(texto);
  if (!ok) return aviso('Não foi possível copiar a resposta.', 'erro');
  botao.innerHTML = icone('clipboard-check-outline');
  botao.title = 'Copiada';
  setTimeout(() => { if (botao.isConnected) { botao.innerHTML = icone('content-copy'); botao.title = 'Copiar a resposta'; } }, 1600);
}

function htmlVazioChat() {
  if (CHAT.modo === 'geral') {
    const nome = (S.eu?.nome || '').split(/\s+/)[0];
    return `<div class="chat-vazio geral">
        <h2>${icone('chat')}${nome ? `Olá, ${esc(nome)}. Como posso ajudar?` : 'Como posso ajudar?'}</h2>
        <p>Intimações, prazos e processos do escritório. Use <strong>@</strong> para citar um processo.</p>
      </div>`;
  }
  return `<div class="chat-vazio">
      <h2>${icone('chat')}Converse sobre este processo</h2>
      <p>A IA lê os autos, a análise e a peça atual. Para gerar a peça, é só pedir.</p>
    </div>`;
}

// Próximos passos acima da caixa de mensagem: os que a IA sugeriu no fim da última resposta (o bloco <sugestoes>);
// sem eles, os da situação: autos por baixar, peça por gerar ou por revisar, prazos do dia.
function sugestoesProcessoChat(d) {
  if (!d) return SUGESTOES_CHAT;
  const s = [];
  if (!d.tem_coleta) s.push(['Baixar os autos', 'Baixe os autos deste processo e me diga o que a intimação pede.']);
  if (d.protocolo) s.push(['Próximos passos', 'A petição foi protocolada. Quais são os próximos passos do processo?']);
  else if (podeProtocolar(d)) s.push(['Revisar a peça', 'Revise a peça atual e diga o que conferir antes de protocolar.']);
  else if (!d.versao || !d.analise_atual) s.push(['Gerar a peça', 'Gere a peça adequada para a intimação pendente.']);
  s.push(['Prazo da intimação', 'O que a última intimação determina e qual é o prazo?'],
    ['Resumo do processo', 'Resuma o processo e a situação atual.'], ['Riscos e alternativas', 'Quais são os riscos e as alternativas neste caso?']);
  return s.slice(0, 4);
}

function sugestoesGeralChat(r) {
  const s = [['Resumo do dia', SUGESTOES_GERAL[0][1]]];
  const urgente = r?.prazos?.itens?.[0];
  if (urgente) s.push([`O que falta no ${urgente.numero.slice(0, 7)}…`, `O que falta fazer no @${urgente.numero}?`]);
  if (r?.prazos?.total) s.push(['Prazos da semana', SUGESTOES_GERAL[1][1]]);
  if (r?.novas?.total) s.push(['Intimações novas', 'Quais intimações chegaram e o que cada uma pede?']);
  if (r?.prontas?.total) s.push(['Prontas para protocolar', SUGESTOES_GERAL[3][1]]);
  s.push(['Aguardando cliente', SUGESTOES_GERAL[2][1]]);
  return s.slice(0, 4);
}

function sugestoesAtuaisChat() {
  const ultima = [...(CHAT.atual?.mensagens || [])].reverse().find(m => m.papel === 'assistente');
  const ia = ultima?.partes.find(p => p.tipo === 'sugestoes')?.itens || [];
  if (ia.length) return ia.map(t => [t, t, true]);
  return CHAT.modo === 'geral' ? sugestoesGeralChat(CHAT.resumo) : sugestoesProcessoChat(CHAT.processo);
}

function renderSugestoesChat() {
  const caixa = chatVisivel() && $('#chat-sugestoes');
  if (!caixa) return;
  caixa.innerHTML = sugestoesAtuaisChat().map(([rotulo, texto, ia]) => `<button type="button" class="chat-sugestao${ia ? ' ia' : ''}"
      data-chat-sugestao="${esc(texto)}" title="${esc(texto)}" ${CHAT.viva || !CHAT.disponivel ? 'disabled' : ''}>${esc(rotulo)}</button>`).join('');
}

function renderMensagensChat() {
  if (!chatVisivel()) return;
  renderSugestoesChat();
  const caixa = $('#chat-mensagens');
  const msgs = CHAT.atual?.mensagens || [];
  const vazio = !msgs.length && !CHAT.viva;
  $('#chat').classList.toggle('vazio', vazio);
  if (vazio) {
    caixa.innerHTML = htmlVazioChat();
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

// A conversa rola junto com a página (a área de rolagem do app); só rola sozinha com o chat à vista.
function roladorChat() {
  const chat = $('#chat');
  return chat && chat.offsetParent !== null ? (chat.closest('.area-rolagem') || document.scrollingElement) : null;
}

function pertoDoFimChat() {
  const r = roladorChat();
  return !r || r.scrollHeight - r.scrollTop - r.clientHeight < 160;
}

function rolarChat(forcar = false) {
  if ($('#chat')?.classList.contains('vazio')) return;      // sem conversa, a página fica no topo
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
  fecharMencoes();
  try {
    const conversa = await garantirConversaChat();
    $('#chat-enviar').disabled = true;
    const mencoes = CHAT.mencoes.filter(m => texto.includes('@' + m.rotulo)).map(m => ({ tipo: m.tipo, id: m.id }));
    const r = await POST(`/api/chat/conversas/${conversa.id}/mensagens`, { texto, anexos: anexos.map(a => a.id), mencoes });
    campo.value = '';
    campo.style.height = 'auto';
    botaoEnviarChat();
    CHAT.pendentes = [];
    CHAT.mencoes = [];
    conversa.mensagens = [...(conversa.mensagens || []), r.mensagem];
    conversa.titulo = r.titulo;
    for (const lista of [CHAT.conversas, CHAT_RECENTES.lista]) {
      const item = lista.find(c => c.id === conversa.id);
      if (item) item.titulo = r.titulo;
    }
    if (CHAT.modo === 'geral') {
      // A conversa sobe para o topo do menu.
      CHAT.conversas = [CHAT.conversas.find(c => c.id === conversa.id) || conversa, ...CHAT.conversas.filter(c => c.id !== conversa.id)];
      atualizarRecentesChat(CHAT.conversas);
    }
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
  } else if (ev.tipo === 'atividade' || ev.tipo === 'proposta' || ev.tipo === 'peca' || ev.tipo === 'regra') {
    viva.partes.push(ev.parte);
    renderVivaChat();
    if (ev.tipo === 'peca') {                                // a página passa a acompanhar a geração
      if (CHAT.modo === 'geral') acompanharPecasChat(true); else carregarProcesso(true);
    }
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

// ------------------------------------------------------------------ peça gerada pelo chat
// A geração é a do botão das intimações; o cartão acompanha o processo e, pronta a versão, entrega o PDF e o DOCX.
// No chat do processo, os dados vêm da própria página (CHAT.processo); no chat geral, de cada processo das peças.
function processoDaPeca(p) {
  return (CHAT.modo === 'geral' ? CHAT.processos[p.processo_id] : CHAT.processo) || null;
}

function pecaPendente(p, d) {
  if (p.estado === 'erro') return false;
  if (!d) return true;
  if ((d.versoes || []).some(v => v.versao === p.versao_esperada)) return false;
  return ANDAMENTO.has(d.status) || !['erro', 'cancelado', 'sem_peca', 'concluido'].includes(d.status);
}

// Chat geral: busca o processo de cada peça da conversa e repete enquanto alguma estiver sendo gerada.
async function acompanharPecasChat(forcar = false) {
  clearTimeout(CHAT.timerPecas);
  if (CHAT.modo !== 'geral' || !chatVisivel()) return;
  const partes = [...(CHAT.atual?.mensagens || []), ...(CHAT.viva ? [CHAT.viva] : [])]
    .flatMap(m => m.partes).filter(p => p.tipo === 'peca' && p.processo_id && p.estado !== 'erro');
  const pids = [...new Set(partes.filter(p => forcar || pecaPendente(p, CHAT.processos[p.processo_id])).map(p => p.processo_id))];
  if (!pids.length) return;
  await Promise.all(pids.map(async (pid) => {
    try { CHAT.processos[pid] = await GET(`/api/processos/${pid}`, true); } catch { /* tenta de novo no próximo ciclo */ }
  }));
  if (CHAT.modo !== 'geral' || !chatVisivel()) return;
  atualizarPropostasChat();
  if (partes.some(p => pecaPendente(p, CHAT.processos[p.processo_id]))) CHAT.timerPecas = setTimeout(acompanharPecasChat, 4000);
}

// Cartão da peça: uma linha no fim da resposta, como os arquivos entregues no Claude e no ChatGPT. Pronta, o cartão
// inteiro abre o PDF no visualizador do app e o botão ao lado baixa o Word.
function htmlPecaChat(p) {
  const d = processoDaPeca(p) || {};
  const n = p.versao_esperada;
  const geral = CHAT.modo === 'geral' && p.processo_id;
  const pid = p.processo_id || d.id || '';
  const nome = esc(p.resumo || (p.modo === 'nova_versao' ? 'Nova versão da peça' : 'Peça'));
  const meta = [n ? `Peça v${n}` : 'Peça', geral && p.numero
    ? `<a class="ce-link" href="#processo/${Number(p.processo_id)}/peca" title="Abrir o processo">${esc(p.numero)}</a>` : ''].filter(Boolean);
  const cartao = (classe, tile, situacao, extra = {}) => `<div class="chat-entrega ${classe}">${tile}<div class="ce-texto">${
    extra.titulo || `<strong class="ce-titulo">${nome}</strong>`}<small class="${classe === 'erro' ? 'erro-texto' : ''}">${
    [...meta, situacao].filter(Boolean).join('<span class="ce-sep">·</span>')}</small></div>${extra.acoes || ''}</div>`;
  const girando = `<span class="ce-icone">${icone('loading')}</span>`;
  const marca = (simbolo, classe = '') => `<span class="ce-icone ${classe}">${icone(simbolo)}</span>`;
  if (p.estado === 'erro') return cartao('erro', marca('close-circle-outline', 'erro'), esc(p.erro || 'A geração não começou.'));
  if (geral && !processoDaPeca(p)) return cartao('', girando, 'Carregando…');
  const versao = (d.versoes || []).find(v => v.versao === n);
  if (versao) {
    const pdf = (versao.arquivos || []).find(a => a.tipo === 'peca_pdf');
    const docx = (versao.arquivos || []).find(a => a.tipo === 'peca_docx');
    if (pdf || docx) {
      const nomeArq = (a, padrao) => esc(a.nome || padrao);
      const titulo = pdf
        ? `<button type="button" class="ce-titulo" data-chat-pdf="${esc(urlArquivo(pdf) + '?ver=1')}" data-nome="${nomeArq(pdf, 'Peça.pdf')}"
            data-versao="${n}" data-pid="${pid}" title="Abrir o PDF">${nome}</button>`
        : `<a class="ce-titulo" href="${esc(urlArquivo(docx))}" download title="Baixar o Word">${nome}</a>`;
      const atual = Number(n) === d.versao;
      const sistema = ehEproc(d.sistema) ? 'eproc' : 'Projudi';
      const protocolar = atual && podeProtocolar(d) ? `<button type="button" class="ce-acao primaria" data-chat-protocolar="${Number(pid)}"
          title="Protocolar no ${sistema}">${icone('file-sign')}<span>Protocolar</span></button>` : '';
      const acoes = `${pdf && docx ? `<a class="ce-acao" href="${esc(urlArquivo(docx))}" download="${nomeArq(docx, 'Peça.docx')}"
          title="Baixar o Word (.docx)">${icone('download-outline')}<span>Word</span></a>` : ''}${protocolar}`;
      const situacao = atual && d.protocolo ? `Protocolada no ${sistema}` : (pdf ? 'Pronta' : 'Pronta · Word');
      return cartao('pronta', `<span class="ce-icone ${pdf ? 'pdf' : 'docx'}">${pdf ? 'PDF' : 'DOCX'}</span>`,
        situacao, { titulo, acoes: acoes ? `<div class="ce-botoes">${acoes}</div>` : '' });
    }
    const motivo = n === d.versao ? (d.resultado?.motivo_sem_peca || '') : '';
    return cartao('', marca('file-document-edit-outline'), `Sem peça a protocolar${motivo ? `: ${esc(motivo)}` : ''}`);
  }
  if (ANDAMENTO.has(d.status)) return cartao('gerando', girando, esc(limparProgresso(d.mensagem) || 'Gerando a peça…'));
  if (d.status === 'erro') return cartao('erro', marca('close-circle-outline', 'erro'), `A geração falhou: ${esc(d.mensagem || 'tente de novo.')}`);
  if (d.status === 'cancelado') return cartao('', marca('file-document-edit-outline'), 'A geração foi cancelada.');
  return cartao('gerando', girando, 'Gerando a peça…');
}

// ------------------------------------------------------------------ ensinar ao Viajud (regra para o Aprendizado)
// A IA propõe a regra quando o usuário pede para lembrar uma preferência; ela só entra no Aprendizado (e passa a valer
// para as próximas peças) com o clique em Salvar, como a memória com confirmação do Harvey e do ChatGPT.
function htmlRegraChat(p, viva) {
  const estado = p.estado || 'proposta';
  const situacao = estado === 'salva' ? 'Salva no <a class="ce-link" href="#aprendizado">Aprendizado</a>: vale para as próximas peças'
    : estado === 'descartada' ? 'Regra descartada' : `Regra para as próximas peças<span class="ce-sep">·</span>${esc(p.escopo || 'Geral')}`;
  const botao = (acao, rotulo, classe = '') => `<button type="button" class="ce-acao${classe}" data-regra="${esc(p.id)}"
      data-acao="${acao}" ${viva ? 'disabled' : ''}>${rotulo}</button>`;
  return `<div class="chat-entrega regra ${esc(estado)}">
      <span class="ce-icone regra">${icone(estado === 'salva' ? 'clipboard-check-outline' : 'bookmark-plus-outline')}</span>
      <div class="ce-texto"><span class="ce-regra">${esc(p.texto)}</span><small>${situacao}</small></div>
      ${estado === 'proposta' ? `<div class="ce-botoes">${botao('salvar', 'Salvar', ' primaria')}${botao('descartar', 'Descartar')}</div>` : ''}</div>`;
}

async function regraChat(botao, id, acao) {
  if (!CHAT.atual) return;
  botao.closest('.ce-botoes')?.querySelectorAll('button').forEach(b => { b.disabled = true; });
  try {
    const parte = await POST(`/api/chat/conversas/${CHAT.atual.id}/regras/${encodeURIComponent(id)}/${acao}`);
    for (const m of CHAT.atual.mensagens || []) {
      const i = m.partes.findIndex(p => p.tipo === 'regra' && p.id === id);
      if (i >= 0) m.partes[i] = parte;
    }
    const r = roladorChat();
    const pos = r?.scrollTop;
    renderMensagensChat();
    if (r) r.scrollTop = pos;
    if (acao === 'salvar') aviso('Regra salva no Aprendizado.', 'ok');
  } catch (e) {
    falha(e);
    if (CHAT.atual) abrirConversaChat(CHAT.atual.id);
  }
}

// Protocolo direto do cartão da peça: a mesma conferência do botão do cabeçalho do processo.
async function protocolarChat(pid) {
  const d = CHAT.modo === 'geral' ? CHAT.processos[pid] : CHAT.processo;
  if (!d || !podeProtocolar(d)) return aviso('Esta peça não pode ser protocolada agora. Confira o processo.', 'erro');
  await abrirProtocoloLote([d.id], d.sistema);
  if (CHAT.modo === 'geral') acompanharPecasChat(true); else carregarProcesso(true);
}

// O PDF da peça abre sempre no visualizador do app, numa janela sobre a conversa.
function abrirPdfChat(url, nome, versao, pid) {
  // Protocolo pelo modal: só da versão atual da peça e quando o fluxo do cabeçalho também permitiria.
  const d = CHAT.modo === 'geral' ? CHAT.processos[pid] : CHAT.processo;
  const protocolo = d && Number(versao) === d.versao && podeProtocolar(d)
    ? `<button type="button" class="btn primario peq" data-protocolar>${icone('file-sign')}Protocolar no ${ehEproc(d.sistema) ? 'eproc' : 'Projudi'}</button>` : '';
  const m = document.createElement('dialog');
  m.className = 'modal-caixa chat-modal-pdf';
  m.setAttribute('aria-label', `Peça em PDF: ${nome}`);
  m.innerHTML = `<div class="cab"><h2>${esc(nome)}</h2>
      <div class="linha">${protocolo}<a class="btn peq" href="${esc(url.replace(/\?ver=1$/, ''))}" download>${icone('download-outline')}Baixar</a>
      <a class="btn peq fantasma" href="${esc(url)}" target="_blank" rel="noopener">${icone('open-in-new')}Nova aba</a>
      ${botaoFechar('Fechar', 'data-fechar autofocus')}</div></div>
    <div class="corpo">${visualizadorPdfHtml(url, nome)}</div>`;
  document.body.append(m);
  const origem = document.activeElement;
  m.addEventListener('close', () => {
    fecharVisualizadores(m);
    m.remove();
    if (origem?.isConnected) origem.focus({ preventScroll: true });
  }, { once: true });
  m.addEventListener('click', (e) => { if (e.target === m) m.close(); });
  $('[data-fechar]', m).onclick = () => m.close();
  const botaoProtocolo = $('[data-protocolar]', m);
  if (botaoProtocolo) {
    botaoProtocolo.onclick = async () => {
      m.close();
      await abrirProtocoloLote([d.id], d.sistema);
      if (CHAT.modo === 'geral') acompanharPecasChat(true);
    };
  }
  // No celular a página inteira cabe na tela: abre ajustada à largura.
  if (matchMedia('(max-width: 760px)').matches) $('.visualizador', m).dataset.zoom = 'largura';
  m.showModal();
  montarVisualizadores(m);
}

// ------------------------------------------------------------------ propostas de peça (conversas antigas)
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
  if (!chatVisivel() || !$('#chat-mensagens :is(.chat-proposta, .chat-entrega)')) return;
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
