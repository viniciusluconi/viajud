'use strict';
/* Visualizador da peça em PDF, com as cores e os controles da interface.
   As páginas são desenhadas pelo PDF.js (Mozilla, licença Apache 2.0 em /static/pdfjs/LICENSE.txt), que acompanha o
   aplicativo e só é carregado quando a peça aparece na tela. Abre sempre em 100%, o tamanho real da página. */

const PDFJS = { pasta: '/static/pdfjs/', versao: '6.5.438' };
const ZOOM_PASSOS = [0.5, 0.67, 0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3];
const ZOOM_INICIAL = 1;
const PIXELS_POR_PAGINA = 16777216;     // acima disso a página perde um pouco de nitidez para poupar a memória do navegador
const VISUALIZADORES = new Set();
let carregandoPdfjs = null;

function carregarPdfjs() {
  if (!carregandoPdfjs) {
    carregandoPdfjs = import(`${PDFJS.pasta}pdf.min.mjs?v=${PDFJS.versao}`).then((pdfjs) => {
      pdfjs.GlobalWorkerOptions.workerSrc = `${PDFJS.pasta}pdf.worker.min.mjs?v=${PDFJS.versao}`;
      return pdfjs;
    });
    carregandoPdfjs.catch(() => { carregandoPdfjs = null; });     // tenta de novo na próxima abertura
  }
  return carregandoPdfjs;
}

function visualizadorPdfHtml(url, nome) {
  const zooms = ZOOM_PASSOS.map((z) => `<option value="${z}"${z === ZOOM_INICIAL ? ' selected' : ''}>${Math.round(z * 100)}%</option>`).join('');
  const botao = (acao, simbolo, rotulo) =>
    `<button type="button" class="btn-icone" data-vis="${acao}" aria-label="${rotulo}" title="${rotulo}" disabled>${icone(simbolo)}</button>`;
  return `<div class="visualizador" data-pdf="${esc(url)}" role="region" aria-label="Peça em PDF: ${esc(nome)}">
      <div class="vis-barra">
        <div class="vis-grupo">${botao('anterior', 'chevron-up', 'Página anterior')}${botao('seguinte', 'chevron-down', 'Próxima página')}
          <span class="vis-paginacao" data-vis="paginacao"></span></div>
        <div class="vis-grupo">${botao('menos', 'minus', 'Diminuir o zoom')}
          <select data-vis="zoom" aria-label="Zoom" disabled>${zooms}<option value="largura">Ajustar à largura</option></select>
          ${botao('mais', 'plus', 'Aumentar o zoom')}</div>
      </div>
      <div class="vis-area" tabindex="0" role="group" aria-label="Páginas da peça">
        <div class="vis-paginas"></div>
        <p class="vis-estado" role="status">${icone('loading')}<span>Carregando a peça…</span></p>
      </div>
    </div>`;
}

function montarVisualizadores(raiz = document) {
  fecharVisualizadores(null);
  raiz.querySelectorAll('.visualizador[data-pdf]').forEach((el) => { if (!el.visualizador) new VisualizadorPdf(el); });
}

// Libera a memória dos visualizadores dentro de `raiz` (sem argumento, de todos) e dos que já saíram da página.
function fecharVisualizadores(raiz = document) {
  for (const v of [...VISUALIZADORES]) if (!v.raiz.isConnected || raiz?.contains(v.raiz)) v.fechar();
}

class VisualizadorPdf {
  constructor(raiz) {
    this.raiz = raiz;
    raiz.visualizador = this;
    this.area = $('.vis-area', raiz);
    this.folhas = $('.vis-paginas', raiz);
    this.estado = $('.vis-estado', raiz);
    this.controles = Object.fromEntries($$('[data-vis]', raiz).map((el) => [el.dataset.vis, el]));
    this.zoom = raiz.dataset.zoom === 'largura' ? 'largura' : ZOOM_INICIAL;      // data-zoom="largura": abre na largura
    this.fator = ZOOM_INICIAL;
    this.paginas = [];
    this.visiveis = new Set();
    this.paginaAtual = 0;
    this.giro = 0;
    this.ultimoGiro = 0;
    this.quadro = 0;
    this.sinal = new AbortController();
    VISUALIZADORES.add(this);
    const so = { signal: this.sinal.signal };
    raiz.addEventListener('click', (e) => this.clique(e), so);
    raiz.addEventListener('keydown', (e) => this.teclado(e), so);
    this.controles.zoom.addEventListener('change', (e) => {
      const v = e.target.value;
      this.aplicarZoom(v === 'largura' ? v : Number(v), this.leitura());
    }, so);
    this.area.addEventListener('wheel', (e) => this.roda(e), { ...so, passive: false });
    this.area.addEventListener('scroll', () => this.aoRolar(), { ...so, passive: true });
    const soltar = () => $$('.textLayer.selecting', raiz).forEach((t) => t.classList.remove('selecting'));
    document.addEventListener('pointerup', soltar, so);
    window.addEventListener('blur', soltar, so);
    // Só baixa a peça quando ela aparece: a aba Peça pode estar oculta e, no celular, o visualizador nem é exibido.
    this.entrada = new IntersectionObserver((itens) => {
      if (!itens.some((i) => i.isIntersecting)) return;
      this.entrada.disconnect();
      this.abrir();
    }, { rootMargin: '200px' });
    this.entrada.observe(raiz);
  }

  async abrir() {
    try {
      const pdfjs = await carregarPdfjs();
      if (this.fechado) return;
      this.pdfjs = pdfjs;
      this.carga = pdfjs.getDocument({ url: this.raiz.dataset.pdf, disableRange: true, useWasm: false, verbosity: pdfjs.VerbosityLevel.ERRORS });
      const doc = await this.carga.promise;
      const proxies = await Promise.all(Array.from({ length: doc.numPages }, (_, i) => doc.getPage(i + 1)));
      if (this.fechado) return;
      this.doc = doc;
      this.paraCss = pdfjs.PixelsPerInch.PDF_TO_CSS_UNITS;
      this.larguraInteira = Math.max(...proxies.map((p) => p.getViewport({ scale: this.paraCss }).width));
      this.paginas = proxies.map((proxy, i) => {
        const el = document.createElement('div');
        el.className = 'vis-pagina';
        el.dataset.pagina = i + 1;
        el.style.setProperty('--user-unit', proxy.userUnit || 1);
        return { proxy, numero: i + 1, el, canvas: null, desenhada: 0, pedida: 0, tarefa: null, texto: null };
      });
      this.folhas.append(...this.paginas.map((p) => p.el));
      this.estado.hidden = true;
      this.aplicarZoom(this.zoom, null);
      this.vista = new IntersectionObserver((itens) => this.aoAparecer(itens), { root: this.area, rootMargin: '100% 0px' });
      this.paginas.forEach((p) => this.vista.observe(p.el));
      this.tamanho = new ResizeObserver(() => {
        if (this.zoom === 'largura' && Math.abs(this.fatorLargura() - this.fator) > 0.005) this.aplicarZoom('largura', { x: 0, y: 0 });
      });
      this.tamanho.observe(this.area);
    } catch (erro) {
      if (!this.fechado) this.falhar(erro);
    }
  }

  falhar(erro) {
    console.error('Visualizador da peça:', erro);
    this.carga?.destroy();
    this.folhas.replaceChildren();
    $('.vis-barra', this.raiz).hidden = true;
    this.estado.hidden = false;
    this.estado.innerHTML = `${icone('information-variant-circle-outline')}<strong>Não foi possível mostrar a peça aqui.</strong>
      <a class="btn" href="${esc(this.raiz.dataset.pdf)}" target="_blank" rel="noopener">${icone('open-in-new')}Abrir a peça em outra aba</a>`;
  }

  fechar() {
    if (this.fechado) return;
    this.fechado = true;
    VISUALIZADORES.delete(this);
    this.sinal.abort();
    this.entrada?.disconnect();
    this.vista?.disconnect();
    this.tamanho?.disconnect();
    cancelAnimationFrame(this.quadro);
    for (const p of this.paginas) {
      p.tarefa?.cancel();
      p.texto?.cancel();
      this.soltarCanvas(p);
    }
    this.carga?.destroy();      // encerra o documento e o leitor de PDF em segundo plano
    this.raiz.visualizador = null;
  }

  // ---------------------------------------------------------------- zoom
  fatorLargura() {
    const margens = parseFloat(getComputedStyle(this.folhas).paddingLeft) * 2 + 2;
    return Math.min(ZOOM_PASSOS.at(-1), Math.max(0.25, (this.area.clientWidth - margens) / this.larguraInteira));
  }

  // Pelos botões, o zoom mantém no lugar o alto da área (a linha que se está lendo), no meio da largura.
  leitura() {
    return { x: this.area.clientWidth / 2, y: 0 };
  }

  passoZoom(sentido, ancora = this.leitura()) {
    const f = this.fator;
    const alvo = sentido > 0 ? ZOOM_PASSOS.find((z) => z > f + 0.001) : ZOOM_PASSOS.findLast((z) => z < f - 0.001);
    if (alvo) this.aplicarZoom(alvo, ancora);
  }

  // `ancora`: ponto da área visível que fica parado durante o zoom (o alto da área, ou o cursor com Ctrl + roda do mouse).
  aplicarZoom(zoom, ancora) {
    if (!this.paginas.length) return;
    const ponto = ancora && this.pontoEm(ancora);
    this.zoom = zoom;
    this.fator = zoom === 'largura' ? this.fatorLargura() : zoom;
    this.escala = this.fator * this.paraCss;
    for (const p of this.paginas) {
      const vp = p.proxy.getViewport({ scale: this.escala });
      p.viewport = vp;
      p.el.style.width = `${Math.floor(vp.width)}px`;
      p.el.style.height = `${Math.floor(vp.height)}px`;
      p.el.style.setProperty('--scale-factor', vp.scale);
      p.texto?.update({ viewport: vp });
    }
    if (ponto) this.voltarAoPonto(ponto);
    const { zoom: lista, menos, mais } = this.controles;
    lista.disabled = false;
    lista.value = String(zoom);
    this.habilitar(menos, this.fator > ZOOM_PASSOS[0] + 0.001, lista);
    this.habilitar(mais, this.fator < ZOOM_PASSOS.at(-1) - 0.001, lista);
    this.atualizarPaginacao();
    this.visiveis.forEach((p) => this.desenhar(p));
  }

  pontoEm({ x, y }) {
    const cx = this.area.scrollLeft + x, cy = this.area.scrollTop + y;
    let p = this.paginas[0];
    for (const q of this.paginas) { if (q.el.offsetTop <= cy) p = q; else break; }
    return { p, x, y, fx: (cx - p.el.offsetLeft) / p.el.offsetWidth, fy: (cy - p.el.offsetTop) / p.el.offsetHeight };
  }

  voltarAoPonto({ p, x, y, fx, fy }) {
    this.area.scrollLeft = p.el.offsetLeft + fx * p.el.offsetWidth - x;
    this.area.scrollTop = p.el.offsetTop + fy * p.el.offsetHeight - y;
  }

  // Ctrl + roda do mouse (ou o gesto de pinça no touchpad) amplia a peça, e não a página inteira, como no leitor do navegador.
  roda(e) {
    if (!this.doc || !(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    const agora = performance.now();
    this.giro = (agora - this.ultimoGiro > 400 ? 0 : this.giro) + e.deltaY;
    this.ultimoGiro = agora;
    if (Math.abs(this.giro) < (e.deltaMode ? 1 : 40)) return;
    const sentido = this.giro < 0 ? 1 : -1;
    this.giro = 0;
    const r = this.area.getBoundingClientRect();
    this.passoZoom(sentido, { x: e.clientX - r.left, y: e.clientY - r.top });
  }

  teclado(e) {
    if (!this.doc || !(e.ctrlKey || e.metaKey) || e.altKey) return;
    if (e.key === '+' || e.key === '=') this.passoZoom(1);
    else if (e.key === '-' || e.key === '_') this.passoZoom(-1);
    else if (e.key === '0') this.aplicarZoom(ZOOM_INICIAL, this.leitura());
    else return;
    e.preventDefault();
  }

  // ---------------------------------------------------------------- páginas
  clique(e) {
    const b = e.target.closest('button[data-vis]');
    if (!b || !this.doc) return;
    const acao = b.dataset.vis;
    if (acao === 'anterior') this.irPara(this.paginaAtual - 1);
    else if (acao === 'seguinte') this.irPara(this.paginaAtual + 1);
    else if (acao === 'menos') this.passoZoom(-1);
    else if (acao === 'mais') this.passoZoom(1);
  }

  irPara(n) {
    const p = this.paginas[n - 1];
    if (p) this.area.scrollTop = p.el.offsetTop - this.paginas[0].el.offsetTop;
  }

  aoRolar() {
    if (!this.quadro) this.quadro = requestAnimationFrame(() => { this.quadro = 0; this.atualizarPaginacao(); });
  }

  // A página atual é a que ocupa o terço de cima da área; no fim da rolagem, a última.
  atualizarPaginacao() {
    const total = this.paginas.length;
    if (!total) return;
    const { scrollTop, clientHeight, scrollHeight } = this.area;
    let atual = 1;
    if (scrollTop > 0 && scrollTop + clientHeight >= scrollHeight - 2) atual = total;
    else for (const p of this.paginas) { if (p.el.offsetTop <= scrollTop + clientHeight / 3) atual = p.numero; else break; }
    if (atual === this.paginaAtual) return;
    this.paginaAtual = atual;
    const { paginacao, anterior, seguinte } = this.controles;
    paginacao.textContent = `Página ${atual} de ${total}`;
    this.habilitar(anterior, atual > 1, seguinte);
    this.habilitar(seguinte, atual < total, anterior);
  }

  // Ao desativar o botão que está com o foco, o foco passa para o controle vizinho em vez de se perder.
  habilitar(botao, ativo, vizinho) {
    const tinhaFoco = document.activeElement === botao;
    botao.disabled = !ativo;
    if (tinhaFoco && !ativo && !vizinho.disabled) vizinho.focus();
  }

  // Só ficam desenhadas as páginas à vista e as de uma altura de tela acima e abaixo; as demais devolvem a memória.
  aoAparecer(itens) {
    for (const item of itens) {
      const p = this.paginas[Number(item.target.dataset.pagina) - 1];
      if (item.isIntersecting) {
        this.visiveis.add(p);
        this.desenhar(p);
      } else {
        this.visiveis.delete(p);
        p.tarefa?.cancel();
        this.soltarCanvas(p);
      }
    }
  }

  async desenhar(p) {
    const escala = this.escala;
    if (this.fechado || p.desenhada === escala || p.pedida === escala) return;
    p.tarefa?.cancel();
    const vp = p.viewport;
    const nitidez = Math.min(window.devicePixelRatio || 1, Math.sqrt(PIXELS_POR_PAGINA / (vp.width * vp.height)));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.floor(vp.width * nitidez));
    canvas.height = Math.max(1, Math.floor(vp.height * nitidez));
    canvas.setAttribute('aria-hidden', 'true');
    const tarefa = p.proxy.render({ canvas, viewport: vp, transform: nitidez === 1 ? null : [nitidez, 0, 0, nitidez, 0, 0] });
    p.tarefa = tarefa;
    p.pedida = escala;
    try {
      await tarefa.promise;
    } catch (erro) {
      if (erro?.name !== 'RenderingCancelledException' && !this.fechado) console.error('Visualizador da peça:', erro);
      return;
    } finally {
      if (p.tarefa === tarefa) { p.tarefa = null; p.pedida = 0; }
    }
    if (this.fechado) return;
    this.soltarCanvas(p);
    p.el.prepend(canvas);
    p.canvas = canvas;
    p.desenhada = escala;
    if (!this.textos) this.textos = this.camadasDeTexto();
  }

  soltarCanvas(p) {
    if (!p.canvas) return;
    p.canvas.width = p.canvas.height = 0;       // devolve a memória já, sem esperar a coleta de lixo
    p.canvas.remove();
    p.canvas = null;
    p.desenhada = 0;
  }

  // Camada de texto invisível sobre cada página: permite selecionar, copiar e buscar (Ctrl + F) o texto da peça.
  async camadasDeTexto() {
    for (const p of this.paginas) {
      if (this.fechado) return;
      const div = document.createElement('div');
      div.className = 'textLayer';
      p.texto = new this.pdfjs.TextLayer({
        textContentSource: p.proxy.streamTextContent({ includeMarkedContent: true }), container: div, viewport: p.viewport,
      });
      p.el.append(div);
      try {
        await p.texto.render();
      } catch {
        return;     // visualizador fechado no meio
      }
      const fim = document.createElement('div');
      fim.className = 'endOfContent';
      div.append(fim);
      div.addEventListener('mousedown', () => div.classList.add('selecting'), { signal: this.sinal.signal });
    }
  }
}
