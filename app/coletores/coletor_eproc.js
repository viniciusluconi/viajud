// Viajud: coletor do eproc (TJPR, TJSC, TJRS, JFPR, JFSC, JFRS). Roda na aba logada do eproc, sem IA.
// O tribunal vem de globalThis.VIAJUD_SISTEMA, que o servidor põe na frente deste código (sistemas._scripts).
// Regras: lista SOMENTE "Processos pendentes de citação/intimação" e "Processos com prazo em aberto"
// (Painel do Advogado > Citações/Intimações);
// abre o processo SEMPRE pelo link do número; lê os documentos dos eventos na própria página do processo;
// NUNCA abre intimação, prazo, petição, movimentação ou qualquer outra ação (o "Abrir Prazo" do protocolo é feito
// pelo servidor, em eproc_portal.abrir_prazo, fora deste coletor).
(() => {
  if (globalThis.__FL_EPROC__) return;
  globalThis.__FL_EPROC__ = true;
  const VIAJUD = globalThis.VIAJUD;

  const CTX = globalThis.VIAJUD_SISTEMA || { sistema: 'eproc', host: 'eproc1g.tjpr.jus.br', tribunal: 'TJPR' };
  const HOST = CTX.host;
  const SISTEMA = CTX.sistema;
  const TRIBUNAL = CTX.tribunal;
  const ACAO_LISTA = 'citacao_intimacao_prazo_aberto_listar';
  const ACOES_PAINEL = ['painel_adv_listar', 'painel_advogado_listar'];
  const NEGAR = /intima|ci[eê]ncia|renunc|peticion|moviment|cumpr|abrir|assinar|protocol|excluir|cadastr|lembrete|alterar|incluir|salvar|enviar|remover|desativ|substabelec|agendar/i;
  // Listagens de citações/intimações (só leitura). O nome da lista de pendentes vem da linha do próprio painel.
  const NEGAR_LISTA = /ci[eê]ncia|renunc|peticion|moviment|cumpr|abrir|assinar|protocol|excluir|cadastr|lembrete|alterar|incluir|salvar|enviar|remover|desativ|substabelec|agendar/i;
  const listaIntimacoes = (acao) => /^[a-z_]*intima[a-z_]*_listar$/i.test(acao) && !NEGAR_LISTA.test(acao);
  const PERMITIR = /^(processo_selecionar|acessar_documento\w*|processo_consultar\w*|processo_pesquisa\w*|pesquisa_rapida\w*|processo_evento\w*)$/;
  // "Download Completo": tela de opções/andamento e o agendamento da geração do PDF unificado (só na exportação).
  const ACOES_EXPORTACAO = ['selecionar_processos_agendar_arquivo_completo', 'agendar_geracao_arquivo_processo_completo'];

  // Trava de segurança: lista branca de ações do eproc.
  function guardar(url, { lista = false, exportacao = false } = {}) {
    const u = new URL(url, location.href);
    if (u.origin !== 'https://' + HOST || u.username || u.password) throw new Error(`Endereço fora do eproc do ${TRIBUNAL}.`);
    const acao = u.searchParams.get('acao') || '';
    if (lista && (acao === ACAO_LISTA || ACOES_PAINEL.includes(acao) || listaIntimacoes(acao))) return u.href;
    if (exportacao && ACOES_EXPORTACAO.includes(acao)) return u.href;
    if (NEGAR.test(acao)) throw new Error(`Bloqueado: ação "${acao}"`);
    if (PERMITIR.test(acao)) return u.href;
    throw new Error(`Bloqueado: ação não permitida (${acao || u.pathname})`);
  }

  const SEL_PAINEL = ACOES_PAINEL.map((a) => `a[href*="acao=${a}&"], a[href$="acao=${a}"]`).join(', ');
  const logado = () => location.origin === 'https://' + HOST &&
    !!(document.querySelector('#selInfraUnidades') || document.querySelector(SEL_PAINEL));

  // ----------------------------------------------------------------- eventos
  function tabelaEventos(doc) {
    return [...doc.querySelectorAll('table')].find((t) => {
      const h = [...t.querySelectorAll('th')].map((th) => VIAJUD.norm(th.textContent)).join('|');
      return /Evento/i.test(h) && /Documentos/i.test(h);
    });
  }

  function lerEventos(doc, base) {
    const tabela = tabelaEventos(doc);
    if (!tabela) return [];
    const ths = [...tabela.querySelectorAll('th')].map((th) => VIAJUD.norm(th.textContent));
    const idx = (re, padrao) => { const i = ths.findIndex((t) => re.test(t)); return i >= 0 ? i : padrao; };
    const I = { seq: idx(/^Evento$/i, 0), data: idx(/Data/i, 1), desc: idx(/Descri/i, 2), usuario: idx(/Usu[aá]rio/i, 3), docs: idx(/Documentos/i, 4) };
    const eventos = [];
    const vistos = new Set();
    for (const tr of tabela.querySelectorAll('tr')) {
      const tds = [...tr.querySelectorAll(':scope > td')];
      if (tds.length < 4) continue;
      const seq = parseInt(VIAJUD.norm((tds[I.seq] || tds[0]).textContent), 10);
      if (!seq || vistos.has(seq)) continue;
      vistos.add(seq);
      const tdDocs = tds[I.docs] || tds[tds.length - 1];
      const urls = new Set();
      const docs = [];
      [...tdDocs.querySelectorAll('a[href*="acao=acessar_documento"]')].forEach((a, k) => {
        const url = VIAJUD.abs(a.getAttribute('href'), base);
        if (urls.has(url)) return;
        urls.add(url);
        const rotulo = VIAJUD.norm(a.textContent) || a.getAttribute('data-nome') || `DOC${k + 1}`;
        docs.push({ seq, id: `${seq}, ${rotulo}`, rotulo, url, mime: a.getAttribute('data-mimetype') || '' });
      });
      eventos.push({
        seq,
        data: VIAJUD.norm((tds[I.data] || {}).textContent || '').slice(0, 19),
        descricao: VIAJUD.norm((tds[I.desc] || {}).textContent || '').slice(0, 900),
        por: VIAJUD.norm((tds[I.usuario] || {}).textContent || '').slice(0, 80),
        docs,
      });
    }
    return eventos.sort((a, b) => b.seq - a.seq);
  }

  function lerCapa(doc) {
    const area = doc.querySelector('#divInfraAreaTelaD') || doc.querySelector('#divInfraAreaTela') || doc.body;
    if (!area) return '';
    const c = area.cloneNode(true);
    const t = tabelaEventos(c);
    if (t) t.remove();
    c.querySelectorAll('#divInfraMenu, nav, script, style').forEach((e) => e.remove());
    return VIAJUD.textoElemento(c).slice(0, 15000);
  }

  function urlDocumento(src, base) {
    if (!src) return null;
    try {
      const url = new URL(guardar(VIAJUD.abs(src, base)));
      if (url.origin === location.origin && /^acessar_documento\w*$/.test(url.searchParams.get('acao'))) return url;
    } catch { /* o visualizador também contém links de navegação */ }
    return null;
  }

  // O eproc preenche #divdochtml por AJAX. Lê apenas a URL literal do documento,
  // sem executar o script do visualizador nem acionar o formulário de impressão.
  function urlDoConteudoHtml(doc, base) {
    for (const script of doc.querySelectorAll('script:not([src])')) {
      for (const [, , src] of script.textContent.matchAll(/\burl\s*:\s*(["'])([^"'\r\n]+)\1/g)) {
        const url = urlDocumento(src, base);
        if (url?.searchParams.get('acao') === 'acessar_documento_implementacao') return url;
      }
    }
    throw new Error('O visualizador não informou o endereço do conteúdo do documento.');
  }

  async function baixarDoc(d) {
    let url = urlDocumento(d.url, location.href);
    const visitados = new Set();
    while (url && !visitados.has(url.href) && visitados.size < 5) {
      visitados.add(url.href);
      const r = await VIAJUD.pedir(url.href, { mode: 'same-origin' });
      if (!urlDocumento(r.url, url.href)) throw new Error('O eproc redirecionou a leitura para fora do documento.');
      if (!r.buf.length) throw new Error('O documento retornou vazio.');
      if (VIAJUD.ehPdf(r)) return VIAJUD.conteudo(r);
      if (!VIAJUD.ehHtml(r)) {
        const c = VIAJUD.conteudo(r);
        if (!/^text\//i.test(r.ct) || !c.texto.trim()) throw new Error('O eproc não retornou PDF nem texto legível.');
        return c;
      }
      const doc = new DOMParser().parseFromString(VIAJUD.decodificar(r.buf, r.ct), 'text/html');
      if (doc.querySelector('#divdochtml')) {
        url = urlDoConteudoHtml(doc, r.url);
        continue;
      }
      const quadros = [...doc.querySelectorAll('iframe, frame, embed, object')];
      if (quadros.length) {
        url = quadros.map((q) => urlDocumento(q.getAttribute('src') || q.getAttribute('data'), r.url)).find(Boolean);
        if (!url) throw new Error('O visualizador não indicou um endereço de documento permitido.');
        continue;
      }
      const texto = VIAJUD.textoDoc(doc);
      if (!texto || doc.querySelector('#frmImprimirDocHtml, [id^="widgetlinkdocumento"], #kc-form-login, input[type="password"]')) {
        throw new Error('O eproc retornou a tela do visualizador ou de acesso sem o conteúdo do documento.');
      }
      return { mime: 'text/html', texto, bytes: r.buf.length };
    }
    throw new Error('O visualizador não chegou ao conteúdo do documento.');
  }

  function linkTodos(doc) {
    const a = [...doc.querySelectorAll('a')].find((x) => /todos os eventos|listar todos|carregar todos|exibir todos/i.test(x.textContent) && /acao=/.test(x.getAttribute('href') || ''));
    return a ? VIAJUD.abs(a.getAttribute('href'), doc.location ? doc.location.href : location.href) : '';
  }

  function linkDownloadCompleto(doc, base) {
    for (const el of doc.querySelectorAll('#btnDownloadCompletoRS, [onclick*="selecionar_processos_agendar_arquivo_completo"], a[href*="selecionar_processos_agendar_arquivo_completo"]')) {
      const m = `${el.getAttribute('onclick') || ''} ${el.getAttribute('href') || ''}`.match(/controlador\.php\?acao=selecionar_processos_agendar_arquivo_completo[^'"\s]*/);
      if (m) return VIAJUD.abs(m[0], base);
    }
    return '';
  }

  function dadosDoDoc(doc, base) {
    return {
      numero: (VIAJUD.CNJ.exec(doc.title || '') || VIAJUD.CNJ.exec(VIAJUD.norm(doc.body ? doc.body.textContent : '')) || [''])[0],
      eventos: lerEventos(doc, base),
      capa: lerCapa(doc),
      todos: linkTodos(doc),
      downloadCompleto: linkDownloadCompleto(doc, base),
    };
  }

  // A página do processo é aberta (pelo link do número) num quadro oculto e lida quando a tabela de eventos aparece.
  function conferirNumero(dados, numero) {
    if (numero && VIAJUD.digitos(dados.numero) !== VIAJUD.digitos(numero)) {
      throw new Error('O número na página do eproc diverge do processo solicitado.');
    }
    return dados;
  }
  function processoNoQuadro(url, numero) {
    return VIAJUD.quadro(guardar(url), (d) => tabelaEventos(d) ? conferirNumero(dadosDoDoc(d, d.location.href), numero) : null);
  }

  // Eventos do processo (com a lista completa, quando o eproc mostra só os mais recentes).
  async function eventosCompletos(dados, numero, avisos) {
    let eventos = dados.eventos;
    if (dados.todos) {
      try {
        const t = await processoNoQuadro(dados.todos, numero);
        if (t.eventos.length > eventos.length) eventos = t.eventos;
      } catch (e) { avisos.push(`Lista completa de eventos: ${e.message}`); }
    }
    if (!eventos.length) throw new Error('Tabela de eventos não encontrada na página do processo.');
    return eventos;
  }

  function pacoteBase(dados, eventos, processo, numero, avisos) {
    return {
      sistema: SISTEMA,
      tribunal: TRIBUNAL,
      numero,
      coletado_em: new Date().toISOString(),
      intimacoes: processo.intimacoes || [],
      cabecalho: dados.capa,
      eventos: eventos.map((e) => ({ seq: e.seq, data: e.data, descricao: e.descricao, documentos: e.docs.map((d) => d.rotulo) })),
      indice: eventos.flatMap((e) => e.docs.map((d) => ({ id: d.id, rotulo: d.rotulo, seq: e.seq }))),
      avisos,
    };
  }

  async function pacoteDeDados(dados, processo, opcoes) {
    const avisos = [];
    const numero = processo.numero || dados.numero;
    const eventos = await eventosCompletos(dados, numero, avisos);
    // somenteIds: documentos que o Download Completo não trouxe (o restante já está no servidor).
    const somente = Array.isArray(opcoes.somenteIds) ? new Set(opcoes.somenteIds.map(String)) : null;
    const selecionados = somente
      ? eventos.flatMap((e) => e.docs.filter((d) => somente.has(String(d.id))).map((d) => ({ evento: e, doc: d, motivo: 'fora da exportação do tribunal' })))
      : VIAJUD.selecionarDocs(eventos, opcoes.maxDocs || 20);
    const documentos = [];
    const coletados = new Set();
    let i = 0;
    for (const s of selecionados) {
      i++;
      VIAJUD.progresso(`eproc ${numero}: documento ${i} de ${selecionados.length} (evento ${s.doc.id})…`);
      try {
        const c = await baixarDoc(s.doc);
        documentos.push({ ...c, ref: `evento ${s.doc.id}`, id: s.doc.id, evento: s.evento.seq, rotulo: s.doc.rotulo, data: s.evento.data || '', motivo: s.motivo });
        coletados.add(s.doc.url);
      } catch (e) {
        avisos.push(`evento ${s.doc.id}: ${e.message}`);
      }
      await VIAJUD.sleep(opcoes.pausaMs ?? 300);
    }
    if (selecionados.length && !documentos.length) throw new Error(`Nenhum documento selecionado pôde ser lido. ${avisos.join(' ')}`);
    const { indice: _indice, ...pacote } = pacoteBase(dados, eventos, processo, numero, avisos);
    return {
      ...pacote,
      documentos,
      nao_coletados: eventos.flatMap((e) => e.docs.filter((d) => !coletados.has(d.url)).map((d) => `evento ${d.id}`)),
    };
  }

  // ------------------------------------------------- exportação completa
  const RE_DATA_HORA = /(\d{2})\/(\d{2})\/(\d{4})(?:\s+(\d{2}):(\d{2})(?::(\d{2}))?)?/;
  function quando(texto) {
    const m = RE_DATA_HORA.exec(texto || '');
    return m ? new Date(+m[3], +m[2] - 1, +m[1], +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)).getTime() : 0;
  }

  // Estado da tela "Download Completo": pronto (links das partes), formulário para gerar ou geração em andamento.
  function lerDownloadCompleto(d) {
    const texto = VIAJUD.norm(d.body ? d.body.innerText : '');
    const links = [...new Set([...d.querySelectorAll('a[href*="download_completo_download_pronto_enviar"]')].map((a) => a.href))];
    const forcar = d.querySelector('a[href*="forcarNovaGeracao=sim"]');
    if (links.length) {
      return {
        pronto: true,
        links,
        fim: quando((/Data de fim do processamento:\s*([\d/]+\s+[\d:]+)/i.exec(texto) || [])[1]),
        documentos: +((/N[úu]mero de documentos originais:\s*(\d+)/i.exec(texto) || [])[1] ?? -1),
        forcar: forcar ? forcar.href : '',
      };
    }
    if (d.querySelector('#btnGerar')) return { formulario: true };
    if (/n[ãa]o foi poss[ií]vel gerar|erro (ao|na) gera|falha (ao|na) gera|gera[çc][ãa]o cancelad/i.test(texto)) {
      return { falha: texto.slice(0, 240) };
    }
    conferirPaginaLista(d);               // página de erro ou sessão expirada interrompe
    return { processando: true };
  }

  function estadoDownloadCompleto(url) {
    let anterior = '';
    let estavel = 0;
    return VIAJUD.quadro(url, (d) => {
      const r = lerDownloadCompleto(d);
      const chave = JSON.stringify(r);
      estavel = chave === anterior ? estavel + 1 : 0;
      anterior = chave;
      return r.pronto || estavel >= 3 ? r : null;    // espera a tela assentar antes de concluir
    }, 60000);
  }

  // Clica em "Gerar Arquivo Completo" num quadro oculto e espera a confirmação do agendamento.
  async function agendarDownloadCompleto(url) {
    const hospede = VIAJUD.frames().find((x) => x.body && x.body.tagName === 'BODY');
    if (!hospede) throw VIAJUD.erroExportacao('Não foi possível preparar o Download Completo em segundo plano.');
    const ifr = hospede.createElement('iframe');
    ifr.style.cssText = 'position:absolute;left:-12000px;top:0;width:1200px;height:900px;border:0;visibility:hidden';
    ifr.setAttribute('aria-hidden', 'true');
    ifr.setAttribute('data-fl', 'quadro');
    ifr.src = url;
    hospede.body.appendChild(ifr);
    try {
      let clicado = false;
      const fim = Date.now() + 90000;
      while (Date.now() < fim) {
        await VIAJUD.sleep(500);
        let d;
        try { d = ifr.contentDocument; } catch (e) { continue; }
        if (!d || d.readyState !== 'complete' || d.location.href === 'about:blank') continue;
        const texto = VIAJUD.norm(d.body ? d.body.innerText : '');
        if (/agendad[oa] com sucesso/i.test(texto)) return;
        if (clicado && d.querySelector('a[href*="download_completo_download_pronto_enviar"]')) return;
        if (!clicado && d.querySelector('#btnGerar')) {
          d.querySelector('#btnGerar').click();
          clicado = true;
        }
      }
      throw VIAJUD.erroExportacao(clicado ? 'O eproc não confirmou o agendamento do Download Completo.' : 'O eproc não mostrou o botão "Gerar Arquivo Completo".');
    } finally {
      ifr.remove();
    }
  }

  // Abre o processo pelo número, lê os eventos e usa o "Download Completo". Reaproveita o arquivo pronto (72 h)
  // quando ele cobre o último evento e todos os documentos; senão agenda nova geração (o eproc avisa por e-mail).
  async function exportar({ processo, opcoes = {} }) {
    VIAJUD.progresso(`eproc ${processo.numero}: abrindo o processo pelo número…`);
    const dados = await processoNoQuadro(processo.url, processo.numero);
    const numero = processo.numero || dados.numero;
    const avisos = [];
    const eventos = await eventosCompletos(dados, numero, avisos);
    const pacote = pacoteBase(dados, eventos, processo, numero, avisos);
    if (!dados.downloadCompleto) throw VIAJUD.erroExportacao('O eproc não mostrou o botão "Download Completo" neste processo.');
    const url = guardar(dados.downloadCompleto, { exportacao: true });
    const ultimo = Math.max(0, ...eventos.map((e) => quando(e.data)));
    const totalDocs = eventos.reduce((n, e) => n + e.docs.length, 0);
    const limite = Date.now() + (opcoes.limiteExportacaoMs || 20 * 60000);
    let pedido = false;
    let fimAnterior = null;          // depois do pedido, só vale um arquivo gerado de novo (outro fim de processamento)
    for (;;) {
      const st = await estadoDownloadCompleto(url);
      const atual = st.pronto && st.fim >= ultimo && (st.documentos < 0 || st.documentos >= totalDocs);
      if (st.pronto && (pedido ? st.fim !== fimAnterior : atual)) {
        return { pacote, arquivos: st.links.map((u, i) => ({ url: u, nome: `parte ${i + 1}` })) };
      }
      if (st.falha) throw VIAJUD.erroExportacao(`O eproc não concluiu o Download Completo. ${st.falha}`);
      if (!pedido && (st.formulario || st.pronto)) {
        VIAJUD.progresso(`eproc ${numero}: pedindo o Download Completo do processo…`);
        fimAnterior = st.pronto ? st.fim : null;
        await agendarDownloadCompleto(st.pronto ? guardar(st.forcar || url, { exportacao: true }) : url);
        pedido = true;
      }
      if (Date.now() > limite) throw VIAJUD.erroExportacao('O Download Completo do eproc não ficou pronto a tempo.');
      VIAJUD.progresso(`eproc ${numero}: aguardando o Download Completo…`);
      await VIAJUD.sleep(opcoes.intervaloExportacaoMs || 15000);
    }
  }

  // ------------------------------------------------------------------- lista
  function lerLista(doc, base, situacao = '') {
    const mapa = new Map();
    const linhas = new Set();
    for (const a of doc.querySelectorAll('a[href*="acao=processo_selecionar"]')) {
      const numero = (VIAJUD.CNJ.exec(a.textContent) || [])[0];
      const tr = a.closest('tr');
      if (!numero || !tr || linhas.has(tr)) continue;
      linhas.add(tr);
      const tabela = tr.closest('table');
      const ths = tabela ? [...tabela.querySelectorAll('th')].map((th) => VIAJUD.norm(th.textContent)) : [];
      const tds = [...tr.querySelectorAll(':scope > td')];
      const alinhados = ths.length ? tds.slice(-ths.length) : tds;
      const campo = (re) => { const i = ths.findIndex((t) => re.test(t)); return i >= 0 && alinhados[i] ? VIAJUD.norm(alinhados[i].textContent) : ''; };
      if (!mapa.has(numero)) mapa.set(numero, { numero, url: VIAJUD.abs(a.getAttribute('href'), base), sistema: SISTEMA, intimacoes: [] });
      const ato = {
        juizo: (/Ju[ií]zo:\s*(\S+)/.exec(VIAJUD.norm(tr.textContent)) || [])[1] || '',
        classe: campo(/classe/i),
        assunto: campo(/assunto/i),
        evento: campo(/evento/i),
        data_envio: campo(/envio/i),
        inicio_prazo: campo(/in[ií]cio/i),
        final_prazo: campo(/final(?!.*ci[eê]ncia)/i),
      };
      if (situacao) {
        ato.situacao = situacao;
        const prazo = campo(/^prazo\b(?!.*(?:in[ií]cio|final))/i);
        const ciencia = campo(/ci[eê]ncia|limite/i);
        if (prazo) ato.prazo = prazo;
        if (ciencia) ato.ultimo_dia_ciencia = ciencia;
      }
      mapa.get(numero).intimacoes.push(ato);
    }
    return [...mapa.values()];
  }

  function conferirPaginaLista(d) {
    const texto = d.body?.innerText || d.body?.textContent || '';
    if (/403 forbidden|the request could not be satisfied|acesso (negado|bloqueado)/i.test(texto)) {
      throw new Error(`O ${TRIBUNAL} negou acesso à lista de prazos.`);
    }
    const tituloErro = [...d.querySelectorAll('title, h1, h2, .infraTituloPagina, #divInfraBarraLocalizacao')]
      .some(el => /^(erro|exceção)(\s*[-–:!]|$)/i.test(VIAJUD.norm(el.textContent)));
    if (tituloErro || /sess[ãa]o (expirad|encerrad)|(?:link|endere[çc]o|hash|url) (?:inválid|expirad)/i.test(texto)) {
      const erro = new Error('O eproc devolveu uma página de erro ao abrir a consulta de prazos.');
      erro.codigo = 'eproc_reabrir_consulta';
      throw erro;
    }
  }

  const SELETOR_LISTA = `a[href*="acao=${ACAO_LISTA}"]`;
  const CHAVES_LISTA_GERAL = new Set(['acao', 'hash', 'acao_origem', 'acao_retorno']);
  function listaGeral(url) {
    return url.origin === location.origin && url.searchParams.get('acao') === ACAO_LISTA &&
      [...url.searchParams.keys()].every(k => CHAVES_LISTA_GERAL.has(k));
  }
  function linkListaGeral(doc) {
    for (const link of doc.querySelectorAll(SELETOR_LISTA)) {
      const url = new URL(link.getAttribute('href'), doc.location.href);
      if (listaGeral(url)) return url.href;
    }
    return null;
  }

  // Linha "Processos com prazo em aberto" do quadro Citações/Intimações. Com quantidade 0 o eproc não põe link:
  // a lista está vazia e não há o que abrir.
  const ROTULO_ABERTOS = /^processos com prazo em aberto$/i;
  function abertosVazio(doc) {
    for (const tr of doc.querySelectorAll('tr')) {
      const celulas = [...tr.querySelectorAll(':scope > td, :scope > th')];
      if (celulas.length < 2 || !ROTULO_ABERTOS.test(VIAJUD.norm(celulas[0].textContent))) continue;
      return !tr.querySelector(SELETOR_LISTA) && /^0$/.test(VIAJUD.norm(celulas[celulas.length - 1].textContent));
    }
    return false;
  }

  function lerListaPronta(d, acaoEsperada = ACAO_LISTA, situacao = '') {
    const url = new URL(d.location.href);
    if (url.origin !== location.origin || url.searchParams.get('acao') !== acaoEsperada) {
      conferirPaginaLista(d);
      return null;
    }
    if (url.searchParams.has('urgente') || url.searchParams.has('vence_hoje')) {
      throw new Error('O eproc abriu um filtro de prazos. A lista anterior foi preservada.');
    }
    const processos = lerLista(d, url.href, situacao);
    if (!processos.length) conferirPaginaLista(d);
    const texto = VIAJUD.norm(d.body?.innerText || d.body?.textContent || '');
    const total = /\b\d[\d.]*\s*(?:a|até|[-–])\s*\d[\d.]*\s+de\s+([\d.]+)/i.exec(texto) ||
      /([\d.]+)\s+registros?\b/i.exec(texto);
    let quantidade = total ? Number(total[1].replace(/\./g, '')) : null;
    // Lista vazia no eproc: a área da tabela fica em branco e o contador oculto da Infra marca 0, sem texto algum.
    const area = d.querySelector('#divInfraAreaTabela');
    if (!processos.length && quantidade === null && area && !area.querySelector('table') &&
        d.querySelector('#hdnInfraNroItens')?.value === '0') quantidade = 0;
    if (!processos.length && quantidade !== 0 && !/nenhum (registro|processo|prazo)\b|nenhuma (?:cita[çc][ãa]o|intimação) (encontrada|pendente)/i.test(texto)) return null;
    const rotuloProxima = /^(?:ir para (?:a )?)?(?:(?:p[aá]gina )?(?:pr[oó]xim[ao]|seguinte)(?: p[aá]gina)?)$/i;
    const seguinte = [...d.querySelectorAll('a[href]')].find(a => !a.closest('.disabled, [aria-disabled=true]') &&
      (a.rel === 'next' || [a.title, a.getAttribute('aria-label'), a.querySelector('img')?.alt, a.textContent]
        .some(t => t && rotuloProxima.test(t.trim()))));
    let proxima = null;
    if (seguinte) {
      const u = new URL(seguinte.getAttribute('href'), url);
      u.hash = '';
      if (u.origin === url.origin && u.searchParams.get('acao') === acaoEsperada && u.href !== url.href) proxima = u.href;
      else if (quantidade === null || quantidade > processos.reduce((n, p) => n + p.intimacoes.length, 0)) {
        throw new Error('O eproc indicou outra página de prazos sem um link de consulta reconhecido. A lista anterior foi preservada.');
      }
    }
    return { processos, total: quantidade, proxima, url: url.href };
  }

  // Linha "Processos pendentes de citação/intimação" do quadro Citações/Intimações do painel (sem as variações
  // urgentes, de homologação de acordo e do art. 334). Quantidade 0 sem link: lista vazia.
  const ROTULO_PENDENTES = /^processos pendentes de cita[çc][ãa]o\s*\/\s*intima[çc][ãa]o$/i;
  function linkPendentes(doc) {
    for (const tr of doc.querySelectorAll('tr')) {
      const celulas = [...tr.querySelectorAll(':scope > td, :scope > th')];
      if (celulas.length < 2 || !ROTULO_PENDENTES.test(VIAJUD.norm(celulas[0].textContent))) continue;
      const a = tr.querySelector('a[href]');
      if (!a) return /^0$/.test(VIAJUD.norm(celulas[celulas.length - 1].textContent)) ? { vazia: true } : { invalido: true };
      const u = new URL(a.getAttribute('href'), doc.location.href);
      const acao = u.searchParams.get('acao') || '';
      if (u.origin !== location.origin || !listaIntimacoes(acao) || listaGeral(u)) return { invalido: true };
      return { href: u.href, acao };
    }
    return null;
  }

  async function lerTodasAsPaginas(r, acao, situacao) {
    const mapa = new Map();
    const visitadas = new Set();
    let total = r.total;
    for (;;) {
      if (visitadas.has(r.url)) throw new Error('O eproc repetiu uma página de prazos. A lista anterior foi preservada.');
      visitadas.add(r.url);
      total = total ?? r.total;
      for (const p of r.processos) {
        if (mapa.has(p.numero)) mapa.get(p.numero).intimacoes.push(...p.intimacoes);
        else mapa.set(p.numero, p);
      }
      if (!r.proxima) break;
      r = await VIAJUD.quadro(guardar(r.proxima, { lista: true }), (d) => lerListaPronta(d, acao, situacao));
    }
    const processos = [...mapa.values()];
    const lidos = processos.reduce((n, p) => n + p.intimacoes.length, 0);
    if (total !== null && total > lidos) {
      throw new Error(`O eproc informou ${total} registros e entregou ${lidos}. A lista anterior foi preservada.`);
    }
    return processos;
  }

  async function lerPendentes() {
    const painel = document.querySelector(SEL_PAINEL);
    // A página aberta pode ser o painel do login, com quantidades antigas: dela, só o link serve.
    let link = linkPendentes(document);
    if (!link?.href) {
      if (!painel) return { aviso: 'Não foi possível abrir o Painel do Advogado para ler as intimações pendentes de ciência.' };
      VIAJUD.progresso('eproc: abrindo o Painel do Advogado…');
      link = await VIAJUD.quadro(guardar(VIAJUD.abs(painel.getAttribute('href'), location.href), { lista: true }), (d) => {
        if (!linkListaGeral(d) && !abertosVazio(d)) {
          conferirPaginaLista(d);
          return null;
        }
        return linkPendentes(d) || { ausente: true };
      });
    }
    if (link.vazia) return { processos: [] };
    if (!link.href) return { aviso: 'O Painel do Advogado não mostrou a lista de pendentes de citação/intimação. As pendentes não foram atualizadas.' };
    VIAJUD.progresso('eproc: lendo "Processos pendentes de citação/intimação"…');
    let html = '';
    const r = await VIAJUD.quadro(guardar(link.href, { lista: true }), (d) => {
      const lida = lerListaPronta(d, link.acao, 'ciencia');
      if (lida) html = (d.documentElement?.outerHTML || '').slice(0, 600000);   // diagnóstico do "Abrir Prazo"
      return lida;
    });
    // O endereço serve ao protocolo, que abre o prazo ("Abrir Prazo") nessa mesma lista.
    return { processos: await lerTodasAsPaginas(r, link.acao, 'ciencia'), url: link.href, html };
  }

  async function listar({ opcoes = {} } = {}) {
    if (!logado()) throw new Error('O eproc não está logado nesta aba.');
    let pendentes = null;
    if (opcoes.incluirPendentes) {
      // Antes de sair da página atual: o painel aberto já traz o link das pendentes.
      try {
        pendentes = await lerPendentes();
      } catch (e) {
        pendentes = { aviso: `As intimações pendentes de ciência não foram lidas: ${e.message}` };
      }
    }
    let r;
    const situacaoAberta = opcoes.incluirPendentes ? 'cumprimento' : '';
    const atual = new URL(location.href);
    if (listaGeral(atual)) {
      const limite = Date.now() + 15000;
      while (!(r = lerListaPronta(document, ACAO_LISTA, situacaoAberta)) && Date.now() < limite) await VIAJUD.sleep(250);
      if (!r) throw new Error('O eproc não confirmou o conteúdo da lista de prazos. A lista anterior foi preservada.');
    } else {
      let hrefLista = linkListaGeral(document);
      if (!hrefLista && (ACOES_PAINEL.includes(atual.searchParams.get('acao')) || document.querySelector(SELETOR_LISTA))) {
        // O painel pode mostrar "vence hoje" e "urgentes" antes de terminar de montar o atalho geral.
        const limite = Date.now() + 8000;
        while (!hrefLista && Date.now() < limite) {
          await VIAJUD.sleep(200);
          hrefLista = linkListaGeral(document);
        }
      }
      if (!hrefLista && abertosVazio(document)) hrefLista = 'vazia';
      if (!hrefLista) {
        const painel = document.querySelector(SEL_PAINEL);
        if (!painel) throw new Error('Painel do Advogado do eproc não encontrado (faça login nesta aba).');
        VIAJUD.progresso('eproc: abrindo o Painel do Advogado…');
        hrefLista = await VIAJUD.quadro(guardar(VIAJUD.abs(painel.getAttribute('href'), location.href), { lista: true }), (d) => {
          const geral = linkListaGeral(d) || (abertosVazio(d) ? 'vazia' : null);
          if (!geral) conferirPaginaLista(d);
          return geral;
        });
      }
      if (hrefLista !== 'vazia') {
        VIAJUD.progresso('eproc: lendo "Processos com prazo em aberto"…');
        r = await VIAJUD.quadro(guardar(hrefLista, { lista: true }), (d) => lerListaPronta(d, ACAO_LISTA, situacaoAberta));
      }
    }
    const abertos = r ? await lerTodasAsPaginas(r, ACAO_LISTA, situacaoAberta) : [];
    VIAJUD.progresso(`eproc: ${abertos.length} processos com prazo em aberto.`);
    if (!pendentes) return { processos: abertos, avisos: [] };
    const mapa = new Map(abertos.map((p) => [p.numero, p]));
    for (const p of pendentes.processos || []) {
      if (mapa.has(p.numero)) mapa.get(p.numero).intimacoes.push(...p.intimacoes);
      else mapa.set(p.numero, p);
    }
    if (pendentes.processos) VIAJUD.progresso(`eproc: ${pendentes.processos.length} processos pendentes de citação/intimação.`);
    // Sem as pendentes, a leitura fica incompleta: quem só estava nelas continua na lista do aplicativo.
    return { processos: [...mapa.values()], avisos: pendentes.aviso ? [pendentes.aviso] : [], incompleta: Boolean(pendentes.aviso),
      naoLidas: pendentes.aviso ? ['ciencia'] : [], pendentesUrl: pendentes.url || '', pendentesHtml: pendentes.html || '' };
  }

  // ---------------------------------------------------------------- comandos
  function identificar() {
    if (!logado()) return { sistema: SISTEMA, logado: false, pagina: 'login' };
    const acao = new URL(location.href).searchParams.get('acao') || '';
    if (tabelaEventos(document)) {
      const numero = (VIAJUD.CNJ.exec(document.title || '') || VIAJUD.CNJ.exec(VIAJUD.norm(document.body.textContent)) || [''])[0];
      return { sistema: SISTEMA, logado: true, pagina: 'processo', numero };
    }
    if (acao === ACAO_LISTA) return { sistema: SISTEMA, logado: true, pagina: 'lista_prazo' };
    if (ACOES_PAINEL.includes(acao)) return { sistema: SISTEMA, logado: true, pagina: 'painel' };
    return { sistema: SISTEMA, logado: true, pagina: 'outra' };
  }

  async function coletar({ processo, opcoes = {} }) {
    VIAJUD.progresso(`eproc ${processo.numero}: abrindo o processo pelo número…`);
    const dados = await processoNoQuadro(processo.url, processo.numero);
    return { pacote: await pacoteDeDados(dados, processo, opcoes) };
  }

  async function coletarAberto({ opcoes = {} }) {
    if (!tabelaEventos(document)) throw new Error('Nenhum processo aberto nesta aba do eproc.');
    return { pacote: await pacoteDeDados(dadosDoDoc(document, location.href), { intimacoes: [] }, opcoes) };
  }

  // Número que não está na lista de prazos: usa a pesquisa rápida do cabeçalho do eproc.
  async function buscar({ numero, opcoes = {} }) {
    const inp = [...document.querySelectorAll('input')].find((i) => /n[ºo°]?\s*de\s*processo/i.test(`${i.placeholder || ''} ${i.title || ''} ${i.getAttribute('aria-label') || ''}`));
    if (!inp || !inp.form) throw new Error('Pesquisa rápida do eproc não encontrada nesta página.');
    const form = inp.form;
    const campos = VIAJUD.camposForm(form);
    campos.set(inp.name, VIAJUD.digitos(numero));
    const acao = guardar(VIAJUD.abs(form.getAttribute('action') || location.href, location.href));
    const r = (form.method || 'get').toLowerCase() === 'post'
      ? await VIAJUD.html(acao, { method: 'POST', body: campos, headers: { 'Content-Type': 'application/x-www-form-urlencoded' } })
      : await VIAJUD.html(`${acao}${acao.includes('?') ? '&' : '?'}${campos.toString()}`);
    if (tabelaEventos(r.doc)) return { pacote: await pacoteDeDados(conferirNumero(dadosDoDoc(r.doc, r.url), numero), { numero, intimacoes: [] }, opcoes) };
    const link = [...r.doc.querySelectorAll('a[href*="acao=processo_selecionar"]')].find(a =>
      VIAJUD.digitos((VIAJUD.CNJ.exec(a.textContent) || [''])[0]) === VIAJUD.digitos(numero));
    if (link) return coletar({ processo: { numero, url: VIAJUD.abs(link.getAttribute('href'), r.url), intimacoes: [] }, opcoes });
    throw new Error('Processo não encontrado pela pesquisa rápida do eproc.');
  }

  VIAJUD.registrar({
    identificar: async () => identificar(),
    listar,
    coletar,
    exportar,
    coletar_aberto: coletarAberto,
    buscar,
  });
})();
