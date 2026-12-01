// Scijud: funções comuns aos coletores (rodam dentro da aba do sistema, sem IA).
(() => {
  if (globalThis.FL) return;
  const FL = (globalThis.FL = {});

  FL.CNJ = /\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}/;
  FL.norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  FL.digitos = (s) => (s || '').replace(/\D/g, '');
  FL.sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  FL.progresso = (texto) => {
    try { chrome.runtime.sendMessage({ evento: 'progresso', texto }); } catch (e) { /* painel fechado */ }
  };

  // Todos os documentos (frames) da aba, recursivamente (mesma origem).
  FL.frames = (d = document, acc = []) => {
    acc.push(d);
    for (const f of d.querySelectorAll('iframe,frame')) {
      try { if (f.contentDocument) FL.frames(f.contentDocument, acc); } catch (e) { /* outra origem */ }
    }
    return acc;
  };

  FL.decodificar = (buf, ct) => {
    let cs = (/charset=([\w-]+)/i.exec(ct || '') || [])[1];
    if (!cs) {
      const cabeca = new TextDecoder('latin1').decode(buf.slice(0, 4096));
      cs = (/<meta[^>]+charset=["']?([\w-]+)/i.exec(cabeca) || [])[1];
    }
    try { return new TextDecoder(cs || 'windows-1252').decode(buf); }
    catch (e) { return new TextDecoder('windows-1252').decode(buf); }
  };

  // Um pedido sem resposta prenderia o navegador do servidor (e a fila de protocolos) até reiniciar o serviço.
  FL.LIMITE_PEDIDO_MS = 5 * 60 * 1000;
  FL.pedir = async (url, init = {}) => {
    const limite = new AbortController();
    const relogio = setTimeout(() => limite.abort(), FL.LIMITE_PEDIDO_MS);
    try {
      const r = await fetch(url, { credentials: 'include', signal: limite.signal, ...init });
      if (!r.ok) throw new Error(`O tribunal respondeu com erro ${r.status} ao abrir ${new URL(url).pathname}. Tente de novo em alguns minutos.`);
      const buf = new Uint8Array(await r.arrayBuffer());
      return { url: r.url, ct: r.headers.get('content-type') || '', buf };
    } catch (e) {
      if (e && e.name === 'AbortError') throw new Error(`O tribunal não respondeu em ${FL.LIMITE_PEDIDO_MS / 60000} minutos ao abrir ${new URL(url).pathname}.`);
      if (e instanceof TypeError) throw new Error('A conexão com o tribunal caiu durante a leitura. Tente de novo.');
      throw e;
    } finally {
      clearTimeout(relogio);
    }
  };

  FL.html = async (url, init) => {
    const r = await FL.pedir(url, init);
    const texto = FL.decodificar(r.buf, r.ct);
    return { url: r.url, ct: r.ct, texto, doc: new DOMParser().parseFromString(texto, 'text/html') };
  };

  FL.ehPdf = (r) => /pdf/i.test(r.ct) || (r.buf.length > 4 && r.buf[0] === 0x25 && r.buf[1] === 0x50 && r.buf[2] === 0x44 && r.buf[3] === 0x46);
  FL.ehHtml = (r) => /html/i.test(r.ct);

  FL.b64 = (u8) => {
    let s = '';
    const CH = 0x8000;
    for (let i = 0; i < u8.length; i += CH) s += String.fromCharCode.apply(null, u8.subarray(i, i + CH));
    return btoa(s);
  };

  // Texto legível de um documento HTML (vivo ou obtido por fetch), com quebras de linha.
  FL.textoElemento = (el) => {
    if (!el) return '';
    const c = el.cloneNode(true);
    c.querySelectorAll('script,style,noscript').forEach((e) => e.remove());
    const doc = c.ownerDocument;
    c.querySelectorAll('br,p,div,tr,li,h1,h2,h3,h4,h5,legend,fieldset,table,dt,dd').forEach((e) => e.append(doc.createTextNode('\n')));
    c.querySelectorAll('td,th').forEach((e) => e.append(doc.createTextNode(' ')));
    return (c.textContent || '').replace(/[ \t ]+/g, ' ').replace(/ *\n */g, '\n').replace(/\n{2,}/g, '\n').trim();
  };
  FL.textoDoc = (doc) => (doc && doc.body ? FL.textoElemento(doc.body) : '');

  // Campos de um formulário como se fosse enviado pelo navegador.
  FL.camposForm = (form) => {
    const p = new URLSearchParams();
    for (const el of form.elements) {
      if (!el.name || el.disabled) continue;
      const tipo = (el.type || '').toLowerCase();
      if ((tipo === 'radio' || tipo === 'checkbox') && !el.checked) continue;
      if (['submit', 'button', 'image', 'reset', 'file'].includes(tipo)) continue;
      if (el.tagName === 'SELECT') {
        const op = el.options[el.selectedIndex];
        p.append(el.name, op ? op.value : '');
      } else {
        p.append(el.name, el.value);
      }
    }
    return p;
  };

  FL.abs = (u, base) => new URL(String(u).replace(/&amp;/g, '&'), base).href;

  // Abre uma página do próprio sistema num quadro oculto dentro da aba (para telas montadas
  // por script, como o "Navegar" do Projudi e o Painel do eproc), lê o que precisa e descarta.
  // `pronto(doc)` devolve o resultado quando a página terminou de montar, ou null para esperar.
  FL.quadro = async (url, pronto, limiteMs = 45000) => {
    const hospede = FL.frames().find((d) => d.body && d.body.tagName === 'BODY');
    if (!hospede) throw new Error('Não foi possível preparar a leitura em segundo plano.');
    const ifr = hospede.createElement('iframe');
    ifr.style.cssText = 'position:absolute;left:-12000px;top:0;width:1200px;height:900px;border:0;visibility:hidden';
    ifr.setAttribute('aria-hidden', 'true');
    ifr.setAttribute('data-fl', 'quadro');
    ifr.src = url;
    hospede.body.appendChild(ifr);
    try {
      const t0 = Date.now();
      while (Date.now() - t0 < limiteMs) {
        await FL.sleep(500);
        let d;
        try { d = ifr.contentDocument; } catch (e) { continue; }
        if (!d || d.readyState !== 'complete' || d.location.href === 'about:blank') continue;
        const v = pronto(d);
        if (v) return v;
      }
      throw new Error('A página do sistema demorou demais para carregar.');
    } finally {
      ifr.remove();
    }
  };

  FL.datas = (s) => (s || '').match(/\d{2}\/\d{2}\/\d{4}(?:\s+\d{2}:\d{2}(?::\d{2})?)?/g) || [];

  // Falha da própria exportação completa (sem botão, geração recusada, tempo esgotado): o servidor passa direto à
  // leitura documento a documento, sem reler a lista (a releitura é para endereço de processo expirado).
  FL.erroExportacao = (mensagem) => Object.assign(new Error(mensagem), { codigo: 'exportacao' });

  // ---------------------------------------------------------------------------
  // Seleção dos documentos a coletar (protocolo do escritório):
  // 1) tudo a partir do último ato decisório (inclusive): decisão, despacho, ato ordinatório, sentença;
  // 2) até 4 atos decisórios anteriores;
  // 3) peças-chave: inicial, acordo/homologação, sentença, cálculos, defesa/embargos/impugnação.
  // ---------------------------------------------------------------------------
  const RE_DECISORIO = /(senten|decis|despach|ato ordinat|julgad|homolog|extint|extin[çc][ãa]o|deferid|indeferid|acolhid|rejeitad|mero expediente|DESPADEC|ATOORD|SENT\d)/i;
  const PECAS_CHAVE = [
    /peti[çc][ãa]o inicial|INIC\d|PET\s*INIC/i,
    /acordo|homolog/i,
    /senten|SENT\d/i,
    /c[aá]lculo|planilha|demonstrativo|CALC\d/i,
    /contesta|embargos|impugna|CONT\d|EMBARG/i,
  ];

  FL.selecionarDocs = (eventos, max = 20, maxPorEvento = 6) => {
    const ev = [...eventos].filter((e) => e.docs && e.docs.length).sort((a, b) => b.seq - a.seq);
    const escolhidos = new Map();
    // Título do movimento sem o trecho "Referente ao evento ..." (que cita outros atos).
    const titulo = (e) => (e.descricao || '').replace(/\s*(Refer(ente|\.)?\s+ao\s+evento|Cumprimento de intima[çc][ãa]o).*$/i, '');
    const txt = (e) => `${titulo(e)} ${e.docs.map((d) => d.rotulo).join(' ')}`;
    const ehDec = (e) => RE_DECISORIO.test(txt(e));
    const add = (e, motivo, limite = maxPorEvento) => {
      for (const d of e.docs.slice(0, limite)) {
        if (escolhidos.size >= max) return;
        if (!escolhidos.has(d.url)) escolhidos.set(d.url, { evento: e, doc: d, motivo });
      }
    };
    const iUlt = ev.findIndex(ehDec);
    if (iUlt >= 0) ev.slice(0, iUlt + 1).forEach((e) => add(e, 'a partir do último ato decisório'));
    else ev.slice(0, 5).forEach((e) => add(e, 'mais recentes'));
    ev.slice(iUlt + 1).filter(ehDec).slice(0, 4).forEach((e) => add(e, 'ato decisório anterior', 3));
    for (const re of PECAS_CHAVE) {
      const e = ev.find((x) => re.test(txt(x)));
      if (e) add(e, 'peça-chave', 2);
    }
    if (ev.length) add(ev[ev.length - 1], 'peça inicial', 2);
    return [...escolhidos.values()];
  };

  // Baixa um documento e devolve {b64} (PDF) ou {texto} (HTML/texto).
  FL.conteudo = (r) => {
    if (FL.ehPdf(r)) return { mime: 'application/pdf', b64: FL.b64(r.buf), bytes: r.buf.length };
    const texto = FL.ehHtml(r)
      ? FL.textoDoc(new DOMParser().parseFromString(FL.decodificar(r.buf, r.ct), 'text/html'))
      : FL.decodificar(r.buf, r.ct);
    return { mime: r.ct || 'text/plain', texto, bytes: r.buf.length };
  };

  // Roteador de mensagens do painel -> coletor.
  FL.registrar = (handlers) => {
    chrome.runtime.onMessage.addListener((msg, _sender, responder) => {
      const h = msg && handlers[msg.cmd];
      if (!h) return false;
      Promise.resolve()
        .then(() => h(msg))
        .then((r) => responder({ ok: true, ...(r || {}) }))
        .catch((e) => responder({ ok: false, erro: String((e && e.message) || e), codigo: e?.codigo }));
      return true;
    });
  };
})();
