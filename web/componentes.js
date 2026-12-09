'use strict';
/* Viajud — componentes do Material Design 3, sem dependências: Snackbar, Tooltip e Menu de contexto.
   Carregado antes de app.js; de app.js usa só icone(), e só quando o app chama aviso() ou abre um menu. Tooltip e menu de contexto
   ficam na camada superior (popover="manual"), acima das janelas modais abertas. */

// Utilitários próprios: os ouvintes abaixo podem disparar antes de app.js terminar de carregar (ponteiro já sobre a página).
const qs = (sel, el = document) => el.querySelector(sel);
const qsa = (sel, el = document) => [...el.querySelectorAll(sel)];
const escHtml = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// ------------------------------------------------------------------ Toast (Sonner)
// aviso(texto, tipo, { descricao, acao: { rotulo, aoClicar }, duracao }). Tipos: '' (info), 'ok' e 'erro'.
// Empilha no canto inferior direito (os mais antigos recuam atrás do mais novo e se abrem com o ponteiro em cima),
// pausa a contagem enquanto o ponteiro está sobre a pilha e fecha pelo X, pela ação ou ao terminar o tempo.
const AVISOS_VISIVEIS = 3;

function aviso(texto, tipo = '', { descricao = '', acao = null, duracao = tipo === 'erro' ? 7000 : 4000 } = {}) {
  const dialogo = qsa('dialog[open]').at(-1);
  let caixa = dialogo ? qs('.avisos', dialogo) : qs('#avisos');
  if (!caixa) {
    caixa = document.createElement('div');
    caixa.className = 'avisos';
    caixa.setAttribute('aria-live', 'polite');
    dialogo.append(caixa);
  }
  if (!caixa.dataset.ligada) ligarPilhaAvisos(caixa);
  const el = document.createElement('div');
  el.className = `aviso ${tipo}`;
  el.setAttribute('role', tipo === 'erro' ? 'alert' : 'status');
  el.innerHTML = `<div class="aviso-texto"><div class="aviso-titulo"></div>${descricao ? '<div class="aviso-descricao"></div>' : ''}</div>
    ${acao ? '<button type="button" class="btn peq aviso-acao"></button>' : ''}
    <button type="button" class="aviso-fechar" aria-label="Fechar aviso">${icone('close')}</button>`;
  qs('.aviso-titulo', el).textContent = texto;
  if (descricao) qs('.aviso-descricao', el).textContent = descricao;
  if (acao) {
    const b = qs('.aviso-acao', el);
    b.textContent = acao.rotulo;
    b.onclick = () => { fecharAviso(el); acao.aoClicar?.(); };
  }
  qs('.aviso-fechar', el).onclick = () => fecharAviso(el);
  el._restante = duracao;
  caixa.appendChild(el);
  arrumarPilhaAvisos(caixa);
  if (!caixa.matches(':hover')) contarAviso(el);
  return el;
}

function contarAviso(el) {
  clearTimeout(el._timer);
  el._inicio = Date.now();
  el._timer = setTimeout(() => fecharAviso(el), el._restante);
}

function fecharAviso(el) {
  if (!el.isConnected || el.classList.contains('saindo')) return;
  clearTimeout(el._timer);
  el.classList.add('saindo');
  const caixa = el.parentElement;
  const remover = () => { el.remove(); arrumarPilhaAvisos(caixa); };
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) remover();
  else { el.addEventListener('animationend', remover, { once: true }); setTimeout(remover, 400); }
}

// Profundidade de cada aviso na pilha (0 = o mais novo); além de AVISOS_VISIVEIS, o mais antigo some.
function arrumarPilhaAvisos(caixa) {
  const ativos = qsa('.aviso:not(.saindo)', caixa).reverse();
  ativos.forEach((el, i) => {
    el.style.setProperty('--profundidade', i);
    el.toggleAttribute('data-escondido', i >= AVISOS_VISIVEIS);
    el.toggleAttribute('data-atras', i > 0);
  });
  ativos.slice(AVISOS_VISIVEIS + 2).forEach(fecharAviso);
}

function ligarPilhaAvisos(caixa) {
  caixa.dataset.ligada = '1';
  caixa.addEventListener('mouseenter', () => {
    caixa.classList.add('expandida');
    for (const el of qsa('.aviso:not(.saindo)', caixa)) {
      clearTimeout(el._timer);
      el._restante = Math.max(1000, el._restante - (Date.now() - el._inicio));
    }
  });
  caixa.addEventListener('mouseleave', () => {
    caixa.classList.remove('expandida');
    qsa('.aviso:not(.saindo)', caixa).forEach(contarAviso);
  });
}
const falha = (e) => aviso(e.message || String(e), 'erro');

// ------------------------------------------------------------------ Tooltip
// Todo elemento com title (ou data-dica) ganha o tooltip do M3: inverse-surface, texto body-small e a seta, acima do
// elemento (ou abaixo, sem espaço). O title vira data-dica na primeira passagem, para o navegador não mostrar o dele;
// o nome acessível continua (aria-label). Abre após 500 ms; com outra dica aberta há pouco, abre na hora.
// Não aparece quando repete o texto visível inteiro do elemento (ex.: itens do painel aberto, sem corte).
const DICA = { el: null, alvo: null, timer: 0, ultima: 0 };

function elementoDica() {
  if (DICA.el) return DICA.el;
  const el = document.createElement('div');
  el.className = 'dica';
  el.id = 'dica-flutuante';
  el.setAttribute('role', 'tooltip');
  el.setAttribute('popover', 'manual');
  el.innerHTML = '<span class="dica-texto"></span><span class="dica-seta" aria-hidden="true"></span>';
  document.body.append(el);
  DICA.el = el;
  return el;
}

function textoDica(alvo) {
  if (alvo.hasAttribute('title')) {
    const t = alvo.getAttribute('title');
    alvo.removeAttribute('title');
    if (t) {
      alvo.dataset.dica = t;
      if (!alvo.hasAttribute('aria-label') && !alvo.textContent.trim()) alvo.setAttribute('aria-label', t);
    }
  }
  const texto = alvo.dataset.dica || '';
  const visivel = alvo.textContent.replace(/\s+/g, ' ').trim();
  const cortado = [alvo, ...alvo.querySelectorAll('.rotulo-nav, span')].some(e => e.scrollWidth > e.clientWidth + 1);
  const recolhido = alvo.closest('.painel-recolhido .painel-nav');
  if (!recolhido && visivel && visivel === texto.trim() && !cortado) return '';
  return texto;
}

function mostrarDica(alvo) {
  const texto = textoDica(alvo);
  if (!texto || !alvo.isConnected) return;
  const el = elementoDica();
  qs('.dica-texto', el).textContent = texto;
  // Na camada superior acima de uma janela aberta depois: reabre para ficar por cima.
  if (el.matches(':popover-open')) el.hidePopover();
  el.showPopover();
  const r = alvo.getBoundingClientRect();
  const d = el.getBoundingClientRect();
  const lado = alvo.closest('.painel-recolhido .painel-nav') ? 'direita' : r.top - d.height - 8 < 4 ? 'baixo' : 'cima';
  let x, y;
  if (lado === 'direita') { x = r.right + 8; y = r.top + r.height / 2 - d.height / 2; }
  else { x = r.left + r.width / 2 - d.width / 2; y = lado === 'cima' ? r.top - d.height - 8 : r.bottom + 8; }
  const xLimitado = Math.min(Math.max(4, x), innerWidth - d.width - 4);
  el.dataset.lado = lado;
  el.style.left = xLimitado + 'px';
  el.style.top = Math.max(4, y) + 'px';
  el.style.setProperty('--seta-x', (lado === 'direita' ? 0 : r.left + r.width / 2 - xLimitado) + 'px');
  alvo.setAttribute('aria-describedby', [alvo.getAttribute('aria-describedby'), el.id].filter(Boolean).join(' '));
  DICA.alvo = alvo;
}

function esconderDica() {
  clearTimeout(DICA.timer);
  if (DICA.alvo) {
    const resto = (DICA.alvo.getAttribute('aria-describedby') || '').split(' ').filter(i => i && i !== 'dica-flutuante');
    if (resto.length) DICA.alvo.setAttribute('aria-describedby', resto.join(' '));
    else DICA.alvo.removeAttribute('aria-describedby');
    DICA.ultima = Date.now();
  }
  DICA.alvo = null;
  if (DICA.el?.matches(':popover-open')) DICA.el.hidePopover();
}

function agendarDica(alvo) {
  if (alvo === DICA.alvo) return;
  esconderDica();
  const espera = Date.now() - DICA.ultima < 300 ? 0 : 500;
  DICA.timer = setTimeout(() => mostrarDica(alvo), espera);
}

const ALVO_DICA = '[title]:not(svg *, iframe, html, link, style, abbr), [data-dica]';
document.addEventListener('pointerover', (e) => {
  if (e.pointerType === 'touch' || qs('.menu-contexto:popover-open')) return;
  const alvo = e.target.closest?.(ALVO_DICA);
  if (alvo) agendarDica(alvo);
  else if (DICA.alvo || DICA.timer) esconderDica();
});
document.addEventListener('pointerout', (e) => {
  const alvo = e.target.closest?.(ALVO_DICA);
  if (alvo && !alvo.contains(e.relatedTarget)) esconderDica();
});
document.addEventListener('focusin', (e) => {
  const alvo = e.target.closest?.(ALVO_DICA);
  if (alvo && e.target.matches(':focus-visible')) agendarDica(alvo);
});
document.addEventListener('focusout', esconderDica);
document.addEventListener('pointerdown', esconderDica, true);
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && DICA.alvo) esconderDica(); });
addEventListener('scroll', esconderDica, true);
addEventListener('blur', esconderDica);

// ------------------------------------------------------------------ Context Menu
// abrirMenuContexto(evento, itens, rotulo, { ancora, acima }). Itens: { rotulo, icone, atalho, perigo, desativado,
// marcado, aoClicar }, '-' para o separador e { titulo } para um rótulo de grupo. Abre no ponteiro (ou junto do
// elemento, pela tecla de menu ou Shift+F10), cabe na janela e navega pelas setas, Home/End e pela primeira letra; Esc
// e clique fora fecham. Com `ancora`, é a lista de um botão (no lugar do <select> do navegador): abre colada a ele —
// acima, com `acima` (ou abaixo, sem espaço acima) —, com a escolha atual marcada (`marcado`) e em foco.
const MENU_CONTEXTO = { el: null, origem: null, ancora: null };

function abrirMenuContexto(e, itens, rotulo = 'Ações', { ancora = null, acima = false } = {}) {
  e.preventDefault();
  // O clique no próprio botão com a lista aberta só a fecha (o pointerdown fechou; o clique não reabre).
  const fechadaAgora = ancora && MENU_CONTEXTO.fechadoPor === ancora && Date.now() - MENU_CONTEXTO.fechadoEm < 600;
  MENU_CONTEXTO.fechadoPor = null;
  if (fechadaAgora) return;
  fecharMenuContexto(false);
  esconderDica();
  const lista = itens.filter((it, i, todos) => it !== '-' || (i > 0 && i < todos.length - 1 && todos[i - 1] !== '-'));
  if (!lista.length) return;
  const el = document.createElement('div');
  el.className = 'menu-contexto';
  el.setAttribute('role', 'menu');
  el.setAttribute('aria-label', rotulo);
  el.setAttribute('popover', 'manual');
  const escolha = lista.some(it => it && it.marcado !== undefined);      // lista de opções: uma delas marcada
  if (ancora) el.classList.add('menu-lista');
  el.innerHTML = lista.map((it, i) => {
    if (it === '-') return '<div class="mc-separador" role="separator"></div>';
    if (it.titulo) return `<div class="mc-titulo">${escHtml(it.titulo)}</div>`;
    const marca = escolha ? (it.marcado ? icone('check') : '<span class="mc-vazio"></span>') : '';
    return `<button type="button" class="mc-item${it.perigo ? ' perigo' : ''}" role="${escolha ? 'menuitemradio' : 'menuitem'}" tabindex="-1" data-i="${i}"
      ${escolha ? `aria-checked="${!!it.marcado}"` : ''} ${it.dica ? `title="${escHtml(it.dica)}"` : ''}
      ${it.desativado ? 'aria-disabled="true"' : ''}>${it.icone ? icone(it.icone) : escolha ? '' : '<span class="mc-vazio"></span>'}<span>${escHtml(it.rotulo)}</span>${
      it.atalho ? `<kbd class="kbd mc-atalho">${escHtml(it.atalho)}</kbd>` : ''}${marca}</button>`;
  }).join('');
  el.addEventListener('click', (ev) => {
    const b = ev.target.closest('.mc-item');
    if (!b || b.getAttribute('aria-disabled') === 'true') return;
    const it = lista[Number(b.dataset.i)];
    fecharMenuContexto(false);
    it.aoClicar?.();
  });
  el.addEventListener('keydown', teclaMenuContexto);
  el.addEventListener('pointermove', (ev) => {
    const b = ev.target.closest('.mc-item');
    if (b && b !== document.activeElement) b.focus({ preventScroll: true });
  });
  document.body.append(el);
  el.showPopover();
  MENU_CONTEXTO.el = el;
  MENU_CONTEXTO.origem = ancora || e.target?.closest?.('a, button, [tabindex]') || document.activeElement;
  MENU_CONTEXTO.ancora = ancora;
  ancora?.setAttribute('aria-expanded', 'true');
  const d = el.getBoundingClientRect();
  if (ancora) {
    // Colada ao botão, alinhada à direita dele; acima quando pedido e couber (senão, abaixo), e vice-versa.
    const r = ancora.getBoundingClientRect();
    const cabeAcima = r.top - d.height - 6 >= 4, cabeAbaixo = r.bottom + d.height + 6 <= innerHeight - 4;
    const emCima = acima ? cabeAcima || !cabeAbaixo : !cabeAbaixo && cabeAcima;
    el.style.left = Math.max(4, Math.min(r.right - d.width, innerWidth - d.width - 4)) + 'px';
    el.style.top = Math.max(4, emCima ? r.top - d.height - 6 : r.bottom + 6) + 'px';
    el.dataset.lado = emCima ? 'acima' : 'abaixo';
  } else {
    // Pela tecla de menu (sem ponteiro), abre junto do elemento.
    let x = e.clientX, y = e.clientY;
    if (!x && !y && e.target instanceof Element) {
      const r = e.target.getBoundingClientRect();
      x = r.left + 16; y = r.bottom;
    }
    el.style.left = Math.max(4, Math.min(x, innerWidth - d.width - 4)) + 'px';
    el.style.top = Math.max(4, y + d.height > innerHeight - 4 ? y - d.height : y) + 'px';
  }
  (qs('.mc-item[aria-checked=true]:not([aria-disabled=true])', el) || qs('.mc-item:not([aria-disabled=true])', el))?.focus({ preventScroll: true });
}

function fecharMenuContexto(devolverFoco = true) {
  const el = MENU_CONTEXTO.el;
  if (!el) return;
  MENU_CONTEXTO.el = null;
  el.remove();
  MENU_CONTEXTO.ancora?.setAttribute('aria-expanded', 'false');
  MENU_CONTEXTO.ancora = null;
  if (devolverFoco && MENU_CONTEXTO.origem?.isConnected) MENU_CONTEXTO.origem.focus({ preventScroll: true });
}

function teclaMenuContexto(e) {
  const itens = qsa('.mc-item:not([aria-disabled=true])', MENU_CONTEXTO.el);
  const i = itens.indexOf(document.activeElement);
  if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); fecharMenuContexto(); return; }
  let j = null;
  if (e.key === 'ArrowDown') j = (i + 1) % itens.length;
  else if (e.key === 'ArrowUp') j = (i - 1 + itens.length) % itens.length;
  else if (e.key === 'Home') j = 0;
  else if (e.key === 'End') j = itens.length - 1;
  else if (e.key.length === 1 && /\S/.test(e.key)) {
    const letra = e.key.toLocaleLowerCase('pt-BR');
    const ordem = [...itens.slice(i + 1), ...itens.slice(0, i + 1)];
    const achado = ordem.find(b => b.textContent.trim().toLocaleLowerCase('pt-BR').startsWith(letra));
    if (achado) j = itens.indexOf(achado);
  }
  if (j === null) return;
  e.preventDefault();
  itens[j]?.focus({ preventScroll: true });
}

document.addEventListener('pointerdown', (e) => {
  if (!MENU_CONTEXTO.el || MENU_CONTEXTO.el.contains(e.target)) return;
  if (MENU_CONTEXTO.ancora?.contains(e.target)) Object.assign(MENU_CONTEXTO, { fechadoPor: MENU_CONTEXTO.ancora, fechadoEm: Date.now() });
  fecharMenuContexto(false);
}, true);
addEventListener('blur', () => fecharMenuContexto(false));
addEventListener('resize', () => fecharMenuContexto(false));
addEventListener('scroll', (e) => { if (!MENU_CONTEXTO.el?.contains(e.target)) fecharMenuContexto(false); }, true);
addEventListener('hashchange', () => fecharMenuContexto(false));

// ------------------------------------------------------------------ Skeleton
// Linhas cinzas pulsando no lugar de uma lista que ainda está chegando; o rótulo fica para o leitor de tela.
function esqueleto(linhas = 3, rotulo = 'Carregando…') {
  const larguras = ['92%', '76%', '84%', '64%', '88%'];
  return `<div class="esqueleto-lista" role="status" aria-label="${escHtml(rotulo)}">${Array.from({ length: linhas },
    (_, i) => `<span class="skeleton" style="width:${larguras[i % larguras.length]}"></span>`).join('')}</div>`;
}

// ------------------------------------------------------------------ state layer (Material 3)
// O ripple da spec nasce no ponto do toque. A camada de estado em si é CSS (um ::after com a cor do
// conteúdo e a opacidade do token); aqui só marcamos onde o dedo ou o ponteiro encostou, em
// --toque-x/--toque-y, que a animação usa como centro. Sem isso o ripple nasce no meio do botão.
// Nada além da aparência depende disto, e com "movimento reduzido" o CSS nem anima.
const ALVO_TOQUE = '.camada, .btn, .btn-icone, .btn-barra, .fab, .chip, .aba, .item-nav, .mc-item, .item-menu, '
  + '.legenda, .bloco-config, .item-conversa, .ce-link, .opcao-situacao, .acao-nav, .gatilho-menu, .item-secundario';
addEventListener('pointerdown', (e) => {
  const alvo = e.target.closest?.(ALVO_TOQUE);
  if (!alvo) return;
  const r = alvo.getBoundingClientRect();
  if (!r.width || !r.height) return;
  alvo.style.setProperty('--toque-x', `${((e.clientX - r.left) / r.width * 100).toFixed(1)}%`);
  alvo.style.setProperty('--toque-y', `${((e.clientY - r.top) / r.height * 100).toFixed(1)}%`);
}, true);
