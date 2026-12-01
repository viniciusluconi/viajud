// Viajud: coletor do Projudi (TJPR). Roda na aba logada do Projudi, sem IA.
// Regras: abre o processo SEMPRE pelo link do número; lê os documentos pelo "Navegar";
// NUNCA abre a intimação (botão "Ver"), nem abre/cumpre prazo, nem aciona qualquer outra ação.
(() => {
  if (globalThis.__FL_PROJUDI__) return;
  globalThis.__FL_PROJUDI__ = true;
  const VIAJUD = globalThis.VIAJUD;

  const HOST = 'projudi.tjpr.jus.br';
  const PAGINAS_PROCESSO = ['/projudi/processo.do', '/projudi/processo/navegarProcesso.do', '/projudi/arquivo.do'];
  const PAGINA_LISTA = '/projudi/usuario/mesaAdvogado.do';
  // Exportação completa: "Exportar Processo ▼ › Tudo" e a consulta das tarefas assíncronas do cabeçalho.
  const PAGINA_EXPORTAR = '/projudi/processo/exportar.do';
  const PAGINA_RECURSO = '/projudi/processo/recursal/recurso.do';
  const NAVEGAR_RECURSO = '/projudi/processo/recursal/navegarRecurso.do';
  const EXPORTAR_RECURSO = '/projudi/processo/recursal/exportar.do';
  const PAGINA_TAREFAS = '/projudi/ajaxUtils.do';

  // Trava de segurança: lista branca de páginas.
  function guardar(url, { lista = false, exportacao = false, recurso = false } = {}) {
    const u = new URL(url, location.href);
    if (u.host !== HOST) throw new Error(`Bloqueado (fora do Projudi): ${u.host}`);
    if (/intima/i.test(u.pathname)) throw new Error('Bloqueado: link de intimação');
    const tarefas = u.pathname === PAGINA_TAREFAS && u.searchParams.get('actionType') === 'ajaxGetTarefasAssincronas';
    if (recurso && !tarefas) {
      const permitidas = exportacao ? [EXPORTAR_RECURSO] : [PAGINA_RECURSO, NAVEGAR_RECURSO];
      if (u.origin === 'https://' + HOST && !u.username && !u.password && !u.hash && permitidas.includes(u.pathname) &&
          [...u.searchParams].length === 1 && /^[a-f0-9]+$/i.test(u.searchParams.get('_tj') || '')) return u.href;
      throw new Error('Bloqueado: endereço fora da consulta de recurso permitida.');
    }
    const ok = PAGINAS_PROCESSO.includes(u.pathname) || (lista && u.pathname === PAGINA_LISTA) ||
      (exportacao && (u.pathname === PAGINA_EXPORTAR || tarefas));
    if (!ok) throw new Error(`Bloqueado: página não permitida (${u.pathname})`);
    return u.href;
  }

  const frames = () => VIAJUD.frames();
  const docMesa = () => frames().find((d) => d.location.pathname === PAGINA_LISTA);
  const docProcesso = () => frames().find((d) => d.location.pathname === '/projudi/processo.do');
  const docFrameset = () => frames().find((d) => d.querySelector('[name=menumov]'));
  const docMenu = () => frames().find((d) => d.querySelector('[onclick*="updateSelecionado"]'));

  function logado() {
    const ps = frames().map((d) => d.location.pathname);
    if (ps.some((p) => p.endsWith('/home.do'))) return false;
    if (atribuicao()) return true;           // cabeçalho de usuário logado, em qualquer perfil
    return ps.some((p) => /autenticacao\.do|mesaAdvogado|processo/.test(p));
  }

  function numeroNoDoc(d) {
    const m = VIAJUD.CNJ.exec(VIAJUD.norm(d && d.body ? d.body.textContent : ''));
    return m ? m[0] : '';
  }

  // Perfil em uso, lido do cabeçalho: "Atribuição: Advogado (PR12345)".
  function atribuicao() {
    for (const d of frames()) {
      const m = /Atribui[çc][ãa]o\s*:\s*([^\r\n]+?)(?=\s+Data\s*:|\s+Expira|[\r\n]|$)/i.exec(d.body ? d.body.innerText : '');
      if (m) return VIAJUD.norm(m[1]);
    }
    return '';
  }

  function identificar() {
    if (!logado()) return { sistema: 'projudi', logado: false, pagina: 'login' };
    const atr = atribuicao();
    const dp = docProcesso();
    if (dp) return { sistema: 'projudi', logado: true, pagina: 'processo', numero: numeroNoDoc(dp), atribuicao: atr };
    if (docFrameset()) return { sistema: 'projudi', logado: true, pagina: 'processo', numero: numeroNoDoc(docMenu()), atribuicao: atr };
    if (docMesa()) {
      const m = docMesa();
      const form = m.querySelector('form[name="mesaAdvogadoForm"]');
      return { sistema: 'projudi', logado: true, pagina: 'mesa', atribuicao: atr,
        aba_intimacoes: !!form?.querySelector('input[name=lidas]'),
        mesa_advogado: m.location.origin === 'https://' + HOST && !!form };
    }
    return { sistema: 'projudi', logado: true, pagina: 'outra', atribuicao: atr };
  }

  // ------------------------------------------------------------------ lista
  async function garantirAbaIntimacoes() {
    const mesa = docMesa();
    if (!mesa) throw new Error('Abra a Mesa do Advogado no Projudi (menu Início) nesta aba e tente de novo.');
    if (mesa.querySelector('input[name=lidas]')) return mesa;
    const aba = mesa.querySelector('#tabItemprefix1') ||
      [...mesa.querySelectorAll('li')].find((li) => VIAJUD.norm(li.textContent) === 'Intimações');
    if (!aba) throw new Error('Aba "Intimações" da Mesa não encontrada.');
    VIAJUD.progresso('Projudi: abrindo a aba Intimações da Mesa…');
    aba.click();
    for (let i = 0; i < 60; i++) {
      await VIAJUD.sleep(500);
      const m = docMesa();
      if (m && m.readyState === 'complete' && m.querySelector('input[name=lidas]')) return m;
    }
    throw new Error('A aba Intimações da Mesa não carregou a tempo.');
  }

  // Apenas metadado explícito do ato/lista. Número, classe e tipo de recurso não estabelecem o grau.
  function grauDaLinha(tr, primeiroTd) {
    const marcar = valor => {
      const v = VIAJUD.norm(valor || '').toLowerCase();
      if (/^2\s*(?:[º°o]\s*)?(?:grau)?$|^segundo grau$/.test(v)) return 2;
      if (/^1\s*(?:[º°o]\s*)?(?:grau)?$|^primeiro grau$/.test(v)) return 1;
      return null;
    };
    const atributo = marcar(tr.getAttribute('data-grau'));
    if (atributo) return atributo;
    const linha = VIAJUD.textoElemento(primeiroTd).split('\n').map(t => VIAJUD.norm(t)).find(t => /^(?:[12][º°o] grau|(?:primeiro|segundo) grau)$/i.test(t));
    if (linha) return marcar(linha);
    const legenda = VIAJUD.norm(tr.closest('table')?.caption?.textContent || '');
    const grau = legenda.match(/^intimações\b.*\b([12][º°o] grau|(?:primeiro|segundo) grau)\s*$/i);
    return grau ? marcar(grau[1]) : null;
  }
  function lerLinhas(doc, base, incluirGrau = false) {
    const out = [];
    for (const tr of doc.querySelectorAll('tr')) {
      const tds = [...tr.querySelectorAll(':scope > td')];
      if (tds.length < 4) continue;
      // Só o número na primeira coluna pode fornecer o endereço dos autos; "Ver" nunca é usado.
      const classeAncora = link => {
        try {
          const href = link.getAttribute('href') || '';
          if (!VIAJUD.CNJ.test(link.textContent)) return '';
          // Nas variantes da Mesa, recurso.do pode estar aninhado ou como destino de um link JS.
          // Reconhecemos links legados para listar, mas nunca executamos JavaScript da linha.
          if (/^javascript:/i.test(href)) {
            return /(?:^|[\/'"\s])recurso\.do(?:[?#'"\s]|$)/i.test(href) ? 'recurso' : '';
          }
          const u = new URL(href, base);
          if (!/^https?:$/.test(u.protocol) || u.host !== HOST || u.username || u.password) return '';
          if (u.pathname === '/projudi/processo.do') return 'processo';
          if (u.pathname.startsWith('/projudi/') && u.pathname.endsWith('/recurso.do')) return 'recurso';
          return '';
        } catch { return ''; }
      };
      const a = [...tds[0].querySelectorAll('a[href]')].find(link => classeAncora(link));
      if (!a || VIAJUD.norm(tds[0].textContent).length > 400) continue;
      const recurso = classeAncora(a) === 'recurso';
      const href = a.getAttribute('href') || '';
      let url = recurso ? '' : VIAJUD.abs(href, base);
      if (recurso && !/^javascript:/i.test(href)) {
        try { url = guardar(new URL(href, base).href, { recurso: true }); } catch { /* listagem apenas */ }
        if (url && new URL(url).pathname !== PAGINA_RECURSO) url = '';
      }
      const numero = (VIAJUD.CNJ.exec(a.textContent) || [])[0];
      if (!numero) continue;
      const d2 = VIAJUD.datas(tds[2].textContent);
      const d3 = VIAJUD.datas(tds[3] ? tds[3].textContent : '');
      const linhas = VIAJUD.textoElemento(tds[0]).split('\n').map(VIAJUD.norm).filter((l) => l && !VIAJUD.CNJ.test(l));
      out.push({
        numero,
        url,
        recurso,
        parte_juizo: VIAJUD.norm(tds[0].textContent.replace(a.textContent, '')),
        linhas: linhas.slice(0, 6),
        grau: incluirGrau ? grauDaLinha(tr, tds[0]) : null,
        evento: VIAJUD.norm(tds[1].textContent),
        data_envio: d2[0] || '',
        ultimo_dia_ciencia: d2[1] || '',
        inicio_prazo: d3[0] || '',
        final_prazo: d3[1] || '',
      });
    }
    return out;
  }

  async function listar({ opcoes = {} }) {
    if (!logado()) throw new Error('O Projudi não está logado nesta aba.');
    const mesa = await garantirAbaIntimacoes();
    const destinos = opcoes.incluirSociedade ? ['1', '2'] : ['1'];
    // Situação da Mesa: "Aguardando Ciência" (lidas=false) e "Aguardando Cumprimento" (lidas=true, intimação já aberta).
    // A lista do escritório lê as duas (incluirLidas); protocolo e renúncia pedem uma só (jaLidas, que prevalece).
    const situacoes = typeof opcoes.jaLidas === 'boolean' ? [opcoes.jaLidas] : opcoes.incluirLidas ? [false, true] : [false];
    const mapa = new Map();
    const avisos = [];
    let incompleta = false;
    for (const lidas of situacoes) for (const destino of destinos) {
      const situacao = lidas ? 'cumprimento' : 'ciencia';
      const rotuloDestino = (destino === '1' ? 'Advogado' : 'Sociedade de advogados') +
        (situacoes.length > 1 ? (lidas ? ', aguardando cumprimento' : ', aguardando ciência') : '');
      let docAtual = mesa;
      let base = mesa.location.href;
      const form0 = mesa.forms.mesaAdvogadoForm || mesa.querySelector('form[name=mesaAdvogadoForm]');
      if (!form0) throw new Error('Formulário da Mesa não encontrado.');
      let pagina = parseInt((form0.elements.pageNumber && form0.elements.pageNumber.value) || '1', 10) || 1;
      let total = null;
      let lidos = 0;
      let ajustes = 0;
      for (let volta = 0; volta < 40; volta++) {
        const form = docAtual.forms.mesaAdvogadoForm || docAtual.querySelector('form[name=mesaAdvogadoForm]');
        if (!form) break;
        const acao = guardar(VIAJUD.abs(form.getAttribute('action') || PAGINA_LISTA, base), { lista: true });
        const campos = VIAJUD.camposForm(form);
        campos.set('lidas', lidas ? 'true' : 'false');
        campos.set('destinoIntimacao', destino);
        campos.set('pageSize', '100');
        campos.set('pageSizeOptions', '100');
        campos.set('pageNumber', String(pagina));
        const r = await VIAJUD.html(acao, {
          method: 'POST',
          body: campos,
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        });
        // Uma página de login ou de manutenção (HTTP 200) não pode virar "nenhuma intimação": isso tiraria todos
        // os processos da lista do escritório.
        if (new URL(r.url).pathname !== PAGINA_LISTA || !r.doc.querySelector('form[name=mesaAdvogadoForm]')) {
          throw new Error('O Projudi não devolveu a Mesa do Advogado (a sessão pode ter expirado). A lista não foi alterada; tente atualizar de novo.');
        }
        const texto = VIAJUD.norm(r.doc.body ? r.doc.body.textContent : '');
        const mt = /(\d+)\s*registro\(s\)\s*encontrado/i.exec(texto);
        const me = /exibindo de\s*(\d+)/i.exec(texto);
        if (mt) total = parseInt(mt[1], 10);
        if (lidos === 0 && me && parseInt(me[1], 10) > 1 && ajustes < 3 && pagina > 0) {
          pagina--; ajustes++; docAtual = r.doc; base = r.url; continue; // começou no meio: volta uma página
        }
        const linhas = lerLinhas(r.doc, r.url, opcoes.incluirGrau === true);
        let novos = 0;
        for (const l of linhas) {
          const chave = l.numero;
          if (!mapa.has(chave)) mapa.set(chave, { numero: l.numero, url: l.url, sistema: 'projudi', intimacoes: [] });
          const reg = mapa.get(chave);
          if (!reg.url && l.url) reg.url = l.url;
          if ((!l.recurso || l.url) && l.numero === opcoes.localizarNumero && !reg.paginaMesa) {
            reg.paginaMesa = { acao, campos: [...campos] };
          }
          const assinatura = `${l.evento}|${l.data_envio}|${l.parte_juizo}${l.recurso ? '|recurso' : l.grau === 2 ? '|2g' : ''}`;
          if (!reg.intimacoes.some((x) => x._k === assinatura)) {
            reg.intimacoes.push({ _k: assinatura, situacao, destino: destino === '1' ? 'Advogado' : 'Sociedade de advogados', parte_juizo: l.parte_juizo, linhas: l.linhas, evento: l.evento,
              ...(l.recurso ? { origem_ato: 'recurso' } : {}), ...(l.grau === 2 ? { grau: 2 } : {}), data_envio: l.data_envio, ultimo_dia_ciencia: l.ultimo_dia_ciencia, inicio_prazo: l.inicio_prazo, final_prazo: l.final_prazo });
            novos++;
          }
        }
        lidos += linhas.length;
        VIAJUD.progresso(`Projudi (${rotuloDestino}): ${lidos}${total !== null ? ' de ' + total : ''} intimações carregadas…`);
        if (!linhas.length || !novos || total === null || lidos >= total) break;
        pagina++;
        docAtual = r.doc;
        base = r.url;
        await VIAJUD.sleep(400);
      }
      if (total !== null && lidos < total) {
        avisos.push(`Projudi (${rotuloDestino}): carregadas ${lidos} de ${total} intimações.`);
        incompleta = true;
      }
    }
    const processos = [...mapa.values()].map((p) => ({ ...p, intimacoes: p.intimacoes.map(({ _k, ...x }) => x) }));
    return { processos, avisos, incompleta };
  }

  // --------------------------------------------------------------- processo
  function lerMovimentos(doc) {
    const mapa = new Map();
    for (const tr of doc.querySelectorAll('tr')) {
      const tds = [...tr.querySelectorAll(':scope > td')];
      for (let i = 0; i + 2 < tds.length; i++) {
        const seq = VIAJUD.norm(tds[i].textContent);
        const data = VIAJUD.norm(tds[i + 1].textContent);
        if (/^\d{1,5}$/.test(seq) && /^\d{2}\/\d{2}\/\d{4}/.test(data)) {
          const n = parseInt(seq, 10);
          if (!mapa.has(n)) {
            mapa.set(n, {
              seq: n,
              data: data.slice(0, 16),
              descricao: VIAJUD.norm(tds[i + 2].textContent).slice(0, 700),
              por: tds[i + 3] ? VIAJUD.norm(tds[i + 3].textContent).slice(0, 80) : '',
            });
          }
          break;
        }
      }
    }
    return [...mapa.values()];
  }

  function lerMenu(doc, base, recurso = false, indiceSemLinks = false) {
    const titulos = new Map();
    const docs = [];
    const vistos = new Set();
    for (const el of doc.querySelectorAll('[onclick*="updateSelecionado"]')) {
      const oc = el.getAttribute('onclick') || '';
      const m = oc.match(/[\w\/.\-]*navegarProcesso\.do\?[^'"\s]+/);
      const t = VIAJUD.norm(el.textContent);
      let x;
      if ((x = /^(\d+)\.(\d+)\s+(.+)$/.exec(t))) {
        if (x[2] === '0' || (!m && !recurso && !indiceSemLinks)) continue; // "N.0 Detalhes"
        const url = recurso || !m ? '' : VIAJUD.abs(m[0], base);
        const chave = !url ? x[1] + '.' + x[2] : url;
        if (vistos.has(chave)) continue;
        vistos.add(chave);
        docs.push({ seq: parseInt(x[1], 10), id: `${x[1]}.${x[2]}`, rotulo: x[3].slice(0, 120), url });
      } else if ((x = /^(\d+)\s*-\s*(.+?)(?=\s+\d+\.\d+\s|$)/.exec(t))) {
        titulos.set(parseInt(x[1], 10), x[2].slice(0, 200));
      }
    }
    // títulos de movimento que não têm onclick (texto puro)
    for (const el of doc.querySelectorAll('div,span,td,li,a,b,font')) {
      if (el.children.length) continue;
      const x = /^(\d+)\s*-\s*(.{3,200})$/.exec(VIAJUD.norm(el.textContent));
      if (x && !titulos.has(parseInt(x[1], 10))) titulos.set(parseInt(x[1], 10), x[2]);
    }
    return { titulos, docs };
  }

  async function baixarDoc(d) {
    const pag = await VIAJUD.html(guardar(d.url));
    const src = [...pag.doc.querySelectorAll('iframe,embed,object')]
      .map((f) => f.getAttribute('src') || f.getAttribute('data') || '')
      .find((s) => /arquivo\.do/.test(s));
    if (!src) return { mime: 'text/plain', texto: VIAJUD.textoDoc(pag.doc) };
    const r = await VIAJUD.pedir(guardar(VIAJUD.abs(src, pag.url)));
    return VIAJUD.conteudo(r);
  }

  function lerResumo(docs) {
    const r = docs.find((d) => /resumo\.do$/.test(d.location.pathname));
    return r ? VIAJUD.textoDoc(r).slice(0, 12000) : '';
  }

  // O painel lateral do "Navegar" é montado por script do próprio Projudi (não vem pronto no HTML).
  // Por isso ele é aberto num quadro oculto dentro da aba, lido e descartado.
  async function arvoreViaQuadro(navUrl, recurso = false, indiceSemLinks = false) {
    let anterior = -1;
    let estavel = 0;
    return VIAJUD.quadro(guardar(navUrl, { recurso }), (d) => {
      const docs = VIAJUD.frames(d);
      const menu = docs.find((x) => x.defaultView && x.defaultView.name === 'menumov');
      if (!menu || menu.readyState !== 'complete') return null;
      if (/Por favor, aguarde/i.test(((menu.body && menu.body.textContent) || '').slice(0, 300))) return null;
      const n = menu.querySelectorAll('[onclick*="updateSelecionado"]').length;
      estavel = n === anterior ? estavel + 1 : 0;
      anterior = n;
      if (estavel < 2) return null;
      return { ...lerMenu(menu, menu.location.href, recurso, indiceSemLinks), cabecalho: lerResumo(docs) };
    }, 60000);
  }

  function arvoreDaAba(fs) {
    const docs = VIAJUD.frames(fs);
    const menu = docs.find((d) => d.querySelector('[onclick*="updateSelecionado"]'));
    if (!menu) throw new Error('Painel lateral do "Navegar" não encontrado nesta aba.');
    return { ...lerMenu(menu, menu.location.href), cabecalho: lerResumo(docs) };
  }

  // Índice do processo: movimentos da página do processo + títulos e documentos do "Navegar".
  function indiceDoProcesso(arvore, eventosBase) {
    const { titulos, docs } = arvore;
    const mapa = new Map(eventosBase.map((e) => [e.seq, { ...e, docs: [] }]));
    for (const [seq, titulo] of titulos) if (!mapa.has(seq)) mapa.set(seq, { seq, data: '', descricao: titulo, docs: [] });
    for (const d of docs) {
      if (!mapa.has(d.seq)) mapa.set(d.seq, { seq: d.seq, data: '', descricao: titulos.get(d.seq) || '', docs: [] });
      mapa.get(d.seq).docs.push(d);
    }
    return [...mapa.values()].sort((a, b) => b.seq - a.seq);
  }

  function pacoteBase(eventos, processo, cabecalho) {
    return {
      sistema: 'projudi',
      tribunal: 'TJPR',
      numero: processo.numero,
      coletado_em: new Date().toISOString(),
      intimacoes: processo.intimacoes || [],
      cabecalho,
      eventos: eventos.map((e) => ({ seq: e.seq, data: e.data || '', descricao: e.descricao || '', documentos: e.docs.map((d) => `${d.id} ${d.rotulo}`) })),
      indice: eventos.flatMap((e) => e.docs.map((d) => ({ id: d.id, rotulo: d.rotulo, seq: e.seq }))),
      avisos: eventos.some((e) => e.docs.length) ? [] : ['Nenhum documento encontrado no painel do "Navegar".'],
    };
  }

  async function montarPacote(arvore, eventosBase, processo, opcoes, cabecalhoReserva = '') {
    const eventos = indiceDoProcesso(arvore, eventosBase);
    const { indice: _indice, avisos, ...pacote } = pacoteBase(eventos, processo, arvore.cabecalho || cabecalhoReserva);
    // somenteIds: documentos que a exportação completa não trouxe (o restante já está no servidor).
    const somente = Array.isArray(opcoes.somenteIds) ? new Set(opcoes.somenteIds.map(String)) : null;
    const selecionados = somente
      ? eventos.flatMap((e) => e.docs.filter((d) => somente.has(String(d.id))).map((d) => ({ evento: e, doc: d, motivo: 'fora da exportação do tribunal' })))
      : VIAJUD.selecionarDocs(eventos, opcoes.maxDocs || 20);
    const documentos = [];
    let i = 0;
    for (const s of selecionados) {
      i++;
      VIAJUD.progresso(`Projudi ${processo.numero}: documento ${i} de ${selecionados.length} (mov. ${s.doc.id})…`);
      try {
        const c = await baixarDoc(s.doc);
        documentos.push({ ...c, ref: `mov. ${s.doc.id}`, id: s.doc.id, evento: s.evento.seq, rotulo: s.doc.rotulo, data: s.evento.data || '', motivo: s.motivo });
      } catch (e) {
        avisos.push(`mov. ${s.doc.id} (${s.doc.rotulo}): ${e.message}`);
      }
      await VIAJUD.sleep(opcoes.pausaMs ?? 300);
    }
    const coletados = new Set(selecionados.map((s) => s.doc.url));
    return {
      ...pacote,
      documentos,
      nao_coletados: eventos.flatMap((e) => e.docs.filter((d) => !coletados.has(d.url)).map((d) => `mov. ${d.id} ${d.rotulo}`)),
      avisos,
    };
  }

  function urlNavegar(doc, base) {
    const btn = [...doc.querySelectorAll('input,button,a')].find((e) => /navegar/i.test(e.value || e.textContent || ''));
    const m = btn && `${btn.getAttribute('onclick') || ''} ${btn.getAttribute('href') || ''}`.match(/[\w\/.\-]*navegarProcesso\.do\?[^'"\s]+/);
    if (!m) throw new Error('Botão "Navegar" não encontrado no processo.');
    return VIAJUD.abs(m[0], base);
  }

  async function pacoteDoProcesso(doc, base, processo, opcoes) {
    const numero = processo.numero || numeroNoDoc(doc);
    const eventos = lerMovimentos(doc);
    const navegar = urlNavegar(doc, base);
    VIAJUD.progresso(`Projudi ${numero}: lendo os andamentos pelo "Navegar"…`);
    const arvore = await arvoreViaQuadro(navegar);
    return montarPacote(arvore, eventos, { ...processo, numero }, opcoes, VIAJUD.textoDoc(doc).slice(0, 3000));
  }

  // ---------------------------------------------------- exportação completa
  // Mesma consulta que o cabeçalho do Projudi faz para mostrar as tarefas (toastnotify.js: exibe_tarefas).
  async function tarefasAssincronas() {
    let r;
    try {
      r = await VIAJUD.pedir(guardar(`${PAGINA_TAREFAS}?actionType=ajaxGetTarefasAssincronas`, { exportacao: true }), {
        method: 'POST',
        body: 'idObjeto=-1&idTopico=-1&idTarefa=-1&fileName=-1',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded; charset=iso-8859-1' },
      });
    } catch (e) {
      // Falha da exportação em si (não de endereço vencido): o servidor não relê a lista nem repete a exportação.
      throw VIAJUD.erroExportacao(`Não foi possível consultar a exportação no Projudi. ${e.message}`);
    }
    const texto = VIAJUD.decodificar(r.buf, r.ct).trim();
    if (!texto) return [];
    try {
      return JSON.parse(texto).tarefas || [];
    } catch (e) {
      throw VIAJUD.erroExportacao('O Projudi devolveu a lista de tarefas em formato inesperado.');
    }
  }

  // Abre o processo pelo número, lê o índice pelo "Navegar", aciona "Exportar Processo ▼ › Tudo" e espera a
  // tarefa assíncrona ficar pronta. O arquivo é baixado pelo servidor (endereço do serviço de exportação do TJPR).
  async function exportar({ processo, opcoes = {} }) {
    VIAJUD.progresso(`Projudi ${processo.numero}: abrindo o processo pelo número…`);
    const recurso = processo.recurso === true;
    const p = await VIAJUD.html(guardar(processo.url, { recurso }));
    const numero = processo.numero || numeroNoDoc(p.doc);
    const cabRecurso = recurso && [...p.doc.querySelectorAll('h1,h2,h3,h4')].find(e => /^Recurso\s/i.test(VIAJUD.norm(e.textContent)));
    const numLido = recurso ? (VIAJUD.CNJ.exec(cabRecurso ? VIAJUD.norm(cabRecurso.textContent) : '') || [])[0] : numeroNoDoc(p.doc);
    if (recurso && (new URL(guardar(p.url, { recurso: true })).pathname !== PAGINA_RECURSO ||
        !p.doc.querySelector('#recursoForm, form[name=recursoForm]') || !p.doc.querySelector('#navegarRecursoButton'))) {
      throw new Error('O Projudi não abriu os autos do recurso pelo número da Mesa.');
    }
    // O endereço do processo vem da lista e é cifrado por sessão: depois de um novo login ele abre uma página de
    // erro. Sem a página do processo, o erro é comum (não de exportação), para o servidor reler a lista e repetir.
    const navegar = [...p.doc.querySelectorAll('input, button, a')].some((e) => /navegar/i.test(e.value || e.textContent || ''));
    if (!navegar || !numLido || VIAJUD.digitos(numLido) !== VIAJUD.digitos(numero)) {
      throw new Error('O Projudi não abriu a página do processo (o endereço da lista pode ter expirado).');
    }
    const tudo = [...p.doc.querySelectorAll('input, button, a')]
      .find((e) => /^tudo$/i.test(VIAJUD.norm(e.value || e.textContent)) && /exportar\.do/.test(e.getAttribute('onclick') || e.getAttribute('href') || ''));
    const m = tudo && `${tudo.getAttribute('onclick') || ''} ${tudo.getAttribute('href') || ''}`.match(recurso ? /\/projudi\/processo\/recursal\/exportar\.do\?[^'"\s]+/ : /\/projudi\/processo\/exportar\.do\?[^'"\s]+/);
    if (!m) throw VIAJUD.erroExportacao('O Projudi não mostrou a opção "Exportar Processo › Tudo" neste processo.');
    VIAJUD.progresso(`Projudi ${numero}: lendo o índice pelo "Navegar"…`);
    const linkNavegar = recurso ? (p.doc.querySelector('#navegarRecursoButton').getAttribute('onclick') || '')
      .match(/\/projudi\/processo\/recursal\/navegarRecurso\.do\?[^'"\s]+/)?.[0] : urlNavegar(p.doc, p.url);
    if (!linkNavegar) throw VIAJUD.erroExportacao('O Projudi não mostrou como navegar nos autos do recurso.');
    const arvore = await arvoreViaQuadro(VIAJUD.abs(linkNavegar, p.url), recurso);
    const eventos = indiceDoProcesso(arvore, lerMovimentos(p.doc));
    const pacote = pacoteBase(eventos, { ...processo, numero }, arvore.cabecalho || VIAJUD.textoDoc(p.doc).slice(0, 3000));
    const antes = new Set((await tarefasAssincronas()).map((t) => String(t.id)));
    VIAJUD.progresso(`Projudi ${numero}: pedindo a exportação completa (Exportar Processo › Tudo)…`);
    try {
      await VIAJUD.html(guardar(VIAJUD.abs(m[0], p.url), { exportacao: true, recurso }));
    } catch (e) {
      throw VIAJUD.erroExportacao(`O Projudi não aceitou o pedido de exportação. ${e.message}`);
    }
    const prefixo = numero.slice(0, 10);              // o arquivo se chama "0012079-19_1.pdf"
    const inicio = Date.now();
    const limite = inicio + (opcoes.limiteExportacaoMs || 15 * 60000);
    for (;;) {
      const nossas = (await tarefasAssincronas()).filter((t) => !antes.has(String(t.id)) && String(t.fileName || '').startsWith(prefixo));
      const pronta = nossas.find((t) => ['1', '5'].includes(String(t.status)) && t.url);
      if (pronta) {
        if (recurso && String(pronta.status) !== '1') throw VIAJUD.erroExportacao('O Projudi só disponibilizou uma exportação parcial do recurso.');
        return {
          pacote,
          arquivos: [{ url: pronta.url, remover: pronta.urlRemove || '', nome: pronta.fileName || '', parcial: String(pronta.status) === '5' }],
        };
      }
      const falha = nossas.find((t) => !['0', '1', '5'].includes(String(t.status)) || !t.url && String(t.status) !== '0');
      if (falha) {
        const motivo = VIAJUD.textoDoc(new DOMParser().parseFromString(falha.mensagem || '', 'text/html'));
        throw VIAJUD.erroExportacao(`O Projudi não concluiu a exportação. ${VIAJUD.norm(motivo).slice(0, 200)}`);
      }
      if (!nossas.length && Date.now() - inicio > (opcoes.limiteRegistroMs || 90000)) {
        throw VIAJUD.erroExportacao('O Projudi não registrou a exportação do processo.');
      }
      if (Date.now() > limite) throw VIAJUD.erroExportacao('A exportação do Projudi não ficou pronta a tempo.');
      VIAJUD.progresso(`Projudi ${numero}: aguardando o arquivo da exportação…`);
      await VIAJUD.sleep(opcoes.intervaloExportacaoMs || 5000);
    }
  }

  async function coletar({ processo, opcoes = {} }) {
    VIAJUD.progresso(`Projudi ${processo.numero}: abrindo o processo pelo número…`);
    const p = await VIAJUD.html(guardar(processo.url));
    return { pacote: await pacoteDoProcesso(p.doc, p.url, processo, opcoes) };
  }

  async function coletarAberto({ opcoes = {} }) {
    const dp = docProcesso();
    if (dp) return { pacote: await pacoteDoProcesso(dp, dp.location.href, { numero: numeroNoDoc(dp), intimacoes: [] }, opcoes) };
    const fs = docFrameset();
    if (fs) {
      const numero = numeroNoDoc(docMenu()) || numeroNoDoc(fs);
      return { pacote: await montarPacote(arvoreDaAba(fs), [], { numero, intimacoes: [] }, opcoes) };
    }
    throw new Error('Nenhum processo aberto nesta aba do Projudi.');
  }

  async function pdfRelacionadoPelaArvore(navegar, id) {
    let acionado = false;
    let inicial;
    const autorizarPdf = (end, base) => {
      try {
        const u = new URL(end, base);
        return u.origin === 'https://' + HOST && !u.username && !u.password && !u.hash &&
          ['/projudi/arquivo.do', '/projudi/processo/arquivo.do'].includes(u.pathname) ? u.href : '';
      } catch { return ''; }
    };
    const url = await VIAJUD.quadro(guardar(navegar), (d) => {
      const docs = VIAJUD.frames(d);
      const menu = docs.find(x => x.defaultView?.name === 'menumov' && x.readyState === 'complete');
      const principal = docs.find(x => x.defaultView?.name === 'principal');
      if (!menu || !principal) return null;
      if (!acionado) {
        const folhas = [...menu.querySelectorAll('[onclick*="updateSelecionado"]')].filter(e => {
          const numero = /^(\d+\.\d+)\s/.exec(VIAJUD.norm(e.textContent));
          const comando = e.getAttribute('onclick') || '';
          return numero?.[1] === id && /^\s*updateSelecionado\(\d+\);?\s*$/.test(comando);
        });
        if (folhas.length !== 1) return null;
        inicial = principal.location.href;
        acionado = true;
        folhas[0].click(); // Somente a folha exata do índice dos autos, sob guarda HTTP de leitura.
        return null;
      }
      if (principal.location.href === inicial || principal.readyState !== 'complete') return null;
      return autorizarPdf(principal.location.href, inicial) || [...principal.querySelectorAll('iframe[src],embed[src],object[data]')]
        .map(e => autorizarPdf(e.getAttribute('src') || e.getAttribute('data'), principal.location.href)).find(Boolean) || null;
    }, 30000);
    const r = await VIAJUD.pedir(url);
    if (!autorizarPdf(r.url,url) || !VIAJUD.ehPdf(r)) return {};
    return { mime:'application/pdf', b64:VIAJUD.b64(r.buf) };
  }
  // Consulta limitada ao link explícito dos autos de origem na ficha do recurso.
  // Não executa JavaScript do portal, não usa pesquisa livre nem abre a fila de intimações.
  async function relacionado({ processo, pedido }) {
    const falhar = (msg) => ({ relacionado: { aviso: msg } });
    let recurso;
    try {
      const u = new URL(guardar(processo.url, { recurso: true }));
      if (u.pathname !== PAGINA_RECURSO) return falhar('A origem não é um recurso consultável.');
      recurso = await VIAJUD.html(u.href);
      if (new URL(guardar(recurso.url, { recurso: true })).pathname !== PAGINA_RECURSO) throw Error();
    } catch { return falhar('Não foi possível abrir o recurso pela rota de leitura.'); }
    const form = recurso.doc.querySelector('#recursoForm, form[name=recursoForm]');
    const titulo = [...recurso.doc.querySelectorAll('h3')].find(e => /^Recurso\s/i.test(VIAJUD.norm(e.textContent)));
    if (!form || !titulo || (VIAJUD.CNJ.exec(VIAJUD.norm(titulo.textContent)) || [])[0] !== processo.numero) {
      return falhar('O portal não confirmou o número do recurso.');
    }
    const vinculos = new Map();
    for (const a of form.querySelectorAll('a[href]')) {
      const texto = VIAJUD.norm(a.textContent);
      if (!/^Processo\s*:/i.test(texto)) continue;
      const numero = (VIAJUD.CNJ.exec(texto) || [])[0];
      if (!numero || numero === processo.numero) continue;
      try {
        const u = new URL(a.getAttribute('href'), recurso.url);
        if (u.origin !== 'https://' + HOST || u.pathname !== '/projudi/processo.do' || u.hash ||
            u.username || u.password || [...u.searchParams].length !== 1 || !/^[a-f0-9]+$/i.test(u.searchParams.get('_tj') || '')) continue;
        vinculos.set(numero, u.href);
      } catch { /* nenhum redirecionamento, clique ou endereço não reconhecido */ }
    }
    if (vinculos.size !== 1) return falhar('Não foi identificado um único link oficial de processo de origem nos autos do recurso.');
    const [[numero,url]] = vinculos;
    if (pedido && pedido.numero !== numero) return falhar('O vínculo do processo de origem mudou. Nada foi baixado.');
    try {
      const p = await VIAJUD.html(guardar(url));
      if (new URL(guardar(p.url)).pathname !== '/projudi/processo.do' || numeroNoDoc(p.doc) !== numero) {
        return falhar('O tribunal não confirmou os autos de origem ou exige acesso que não pode ser realizado em modo leitura.');
      }
      const navegar = urlNavegar(p.doc, p.url);
      if (new URL(guardar(navegar)).pathname !== '/projudi/processo/navegarProcesso.do') throw Error();
      const arvore = await arvoreViaQuadro(navegar, false, true);
      const eventos = indiceDoProcesso(arvore, lerMovimentos(p.doc));
      const indice = eventos.flatMap(e => e.docs.map(d => ({id:d.id, seq:d.seq, rotulo:d.rotulo, evento:e.descricao, data:e.data || '', url:d.url})));
      const prioridade = d => /senten[çc]a|julgad[ao]|ac[oó]rd[ãa]o|decis[ãa]o|homologad[ao]/i.test(d.rotulo+' '+d.evento) ? 1 : 0;
      if (!pedido) return { relacionado: { numero, indice: indice.sort((a,b)=>prioridade(b)-prioridade(a)||b.seq-a.seq).slice(0,180).map(({url,...d}) => d) } };
      const alvos = indice.filter(d => d.id === pedido.id);
      if (alvos.length !== 1 || (alvos[0].url && new URL(guardar(alvos[0].url)).pathname !== '/projudi/processo/navegarProcesso.do')) {
        return falhar('O movimento solicitado não possui um único documento de leitura no índice atual.');
      }
      const {url:_, ...doc} = alvos[0];
      const arquivo = alvos[0].url ? await baixarDoc(alvos[0]) : await pdfRelacionadoPelaArvore(navegar, pedido.id);
      if (arquivo.mime !== 'application/pdf' || typeof arquivo.b64 !== 'string' || !arquivo.b64) return falhar('O Projudi não disponibilizou o PDF por uma rota de leitura.');
      if (arquivo.b64.length > 16000000) return falhar('O PDF ultrapassou o limite da consulta de documentos relacionados.');
      return {relacionado:{numero,doc,arquivo}};
    } catch { return falhar('O índice ou o PDF não pôde ser aberto pelas rotas de leitura do Projudi.'); }
  }
  VIAJUD.registrar({
    relacionado,
    identificar: async () => identificar(),
    abrir_intimacoes: async () => { await garantirAbaIntimacoes(); return identificar(); },
    listar,
    coletar,
    exportar,
    coletar_aberto: coletarAberto,
    buscar: async () => { throw new Error('No Projudi, abra o processo pelo número e use "Processos abertos nas abas".'); },
  });
})();
