'use strict';

const NOMES_IA = { claude: 'Claude', codex: 'Codex CLI', openai: 'OpenAI API' };
const NOMES_ESFORCO = { none: 'Nenhum', minimal: 'Mínimo', low: 'Baixo', medium: 'Médio', high: 'Alto',
  xhigh: 'Muito alto', max: 'Máximo', ultra: 'Ultra (com delegação de tarefas)' };
const ESFORCOS_LIVRES = ['low', 'medium', 'high', 'xhigh', 'max'];
const OUTRO_MODELO = '__outro__';
const PADRAO_MODELO = { claude: 'Padrão do Claude Code', codex: 'Padrão da conta' };

// Modelo + inteligência (esforço de raciocínio). Os campos ocultos levam o valor salvo:
// no Claude, data-cfg (salvo pelo botão do cartão); no Codex e na OpenAI, name (salvo pelo formulário).
function escolhaModelo(p, c, atributos) {
  const dis = c.admin ? '' : 'disabled';
  return `<div class="ia-escolha" data-escolha="${p}">
      <div class="grade c2">
        <label class="campo"><span>Modelo</span><select data-modelo ${dis}><option>Carregando os modelos…</option></select></label>
        <label class="campo"><span>Inteligência (esforço de raciocínio)</span><select data-esforco ${atributos.esforco} ${dis}></select>
          <small data-esforco-ajuda></small></label>
      </div>
      <label class="campo ia-modelo" data-outro hidden><span>Identificador do modelo</span>
        <input type="text" data-outro-id maxlength="151" spellcheck="false" autocomplete="off" placeholder="Ex.: ${p === 'claude' ? 'claude-opus-5-5' : 'gpt-6.2-sol'}" ${dis}></label>
      <input type="hidden" ${atributos.modelo} value="${esc(c.config[`${p}_modelo`] || '')}">
      <p class="ajuda"><span data-fonte role="status"></span>${c.admin ? ' <button type="button" class="link" data-ia-lista>Atualizar lista</button>' : ''}</p>
    </div>`;
}

function ligarEscolha(caixa, p, c) {
  const selModelo = $('[data-modelo]', caixa), selEsforco = $('[data-esforco]', caixa);
  const outro = $('[data-outro]', caixa), outroId = $('[data-outro-id]', caixa);
  const oculto = $('input[type=hidden]', caixa), ajuda = $('[data-esforco-ajuda]', caixa), fonte = $('[data-fonte]', caixa);
  let lista = [];
  const atual = () => (selModelo.value === OUTRO_MODELO ? outroId.value.trim() : selModelo.value);
  const avisar = el => el.dispatchEvent(new Event('input', { bubbles: true }));
  function esforcos(manter) {
    const m = lista.find(x => x.id === atual());
    const niveis = m ? m.esforcos : ESFORCOS_LIVRES;
    if (m && !niveis.length) {
      selEsforco.innerHTML = '<option value="">Não ajustável neste modelo</option>';
      selEsforco.disabled = true;
      ajuda.textContent = '';
      return;
    }
    selEsforco.disabled = !c.admin;
    const padrao = m?.esforco_padrao ? ` (${NOMES_ESFORCO[m.esforco_padrao] || m.esforco_padrao})` : '';
    selEsforco.innerHTML = `<option value="">Padrão do modelo${padrao}</option>` +
      niveis.map(n => `<option value="${esc(n)}">${esc(NOMES_ESFORCO[n] || n)}</option>`).join('');
    selEsforco.value = niveis.includes(manter) ? manter : '';
    ajuda.textContent = m ? '' : 'Confira se o modelo digitado aceita o nível escolhido.';
  }
  function sincronizar() {
    outro.hidden = selModelo.value !== OUTRO_MODELO;
    const antes = selEsforco.value;
    esforcos(antes);
    if (oculto.value !== atual()) { oculto.value = atual(); avisar(oculto); }
    if (antes !== selEsforco.value) avisar(selEsforco);
  }
  function montar() {
    const salvo = c.config[`${p}_modelo`] || '';
    const valor = oculto.value;
    const padrao = PADRAO_MODELO[p] ? `<option value="">${PADRAO_MODELO[p]}</option>` : '';
    selModelo.innerHTML = padrao + lista.map(m => `<option value="${esc(m.id)}">${esc(m.nome && m.nome !== m.id ? `${m.nome} · ${m.id}` : m.id)}</option>`).join('')
      + (c.admin ? `<option value="${OUTRO_MODELO}">Outro modelo (digitar o identificador)</option>` : '');
    const naLista = (!valor && PADRAO_MODELO[p]) || lista.some(m => m.id === valor);
    if (naLista) selModelo.value = valor;
    else if (c.admin) { selModelo.value = OUTRO_MODELO; outroId.value = valor; }
    outro.hidden = selModelo.value !== OUTRO_MODELO;
    esforcos(c.config[`${p}_esforco`] || '');
    if (valor === salvo && selEsforco.value !== (c.config[`${p}_esforco`] || '')) avisar(selEsforco);
  }
  async function carregar(atualizar = false) {
    if (!c.admin) {
      const v = c.config[`${p}_modelo`] || '';
      lista = v ? [{ id: v, nome: v, esforcos: c.config[`${p}_esforco`] ? [c.config[`${p}_esforco`]] : [] }] : [];
      montar();
      return;
    }
    fonte.textContent = 'Carregando os modelos…';
    try {
      const r = await GET(`/api/ia/modelos/${p}${atualizar ? '?atualizar=1' : ''}`, true);
      if (!caixa.isConnected) return;
      lista = r.modelos;
      fonte.textContent = r.aviso || `${r.fonte}: ${r.modelos.length} ${r.modelos.length === 1 ? 'modelo' : 'modelos'}.`;
    } catch (err) {
      fonte.textContent = err.message;
    }
    montar();
  }
  selModelo.addEventListener('change', sincronizar);
  outroId.addEventListener('input', sincronizar);
  caixa.addEventListener('click', e => { if (e.target.closest('[data-ia-lista]')) carregar(true); });
  carregar();
  return { carregar, montar };
}

// Chamadas e custo dos últimos 30 dias, por nível (só para o administrador conferir a economia).
async function usoIA(el) {
  try {
    const r = await GET('/api/ia/uso?dias=30', true);
    if (!el.isConnected || !r.chamadas) return;
    const nomes = { rapido: 'rápido', padrao: 'padrão', avancado: 'avançado', maximo: 'máximo', fixo: 'fixo' };
    const porNivel = {};
    for (const l of r.linhas) porNivel[l.nivel] = (porNivel[l.nivel] || 0) + l.chamadas;
    const dinheiro = (v) => v.toLocaleString('pt-BR', { style: 'currency', currency: 'USD', minimumFractionDigits: 2 });
    el.textContent = `Últimos 30 dias: ${r.chamadas} chamadas, ${dinheiro(r.custo_usd)} (` +
      Object.entries(porNivel).map(([n, q]) => `${q} no nível ${nomes[n] || n}`).join(', ') + ').';
    el.hidden = false;
  } catch { /* sem o resumo de uso */ }
}

function conexaoClaude(c) {
  const k = c.config;
  const dis = c.admin ? '' : 'disabled';
  const auto = k.claude_roteamento !== '0';
  return `<div class="cab"><h3>Conexão com o Claude</h3><span class="status-sis"><span class="ponto ${c.claude ? 'ok' : 'at'}"></span>${esc(c.claude || 'CLI indisponível')}</span></div>
    <div class="corpo grade">
      <fieldset class="ia-modo"><legend>Forma de acesso</legend><div class="linha">
        <label class="check"><input type="radio" name="modo" value="assinatura" ${k.claude_modo !== 'api' ? 'checked' : ''} ${dis}> Assinatura do Claude</label>
        <label class="check"><input type="radio" name="modo" value="api" ${k.claude_modo === 'api' ? 'checked' : ''} ${dis}> API Anthropic</label>
      </div></fieldset>
      <div class="grade c2">
        <div class="campo" data-claude-oauth><span>Assinatura do Claude</span>
          <p class="ajuda" data-claude-estado>${c.segredos.claude_token ? 'Conta conectada.' : 'Nenhuma conta conectada.'}</p>
          ${c.admin ? `<div class="linha"><button class="btn" type="button" data-cfg-acao="conectar-claude">${c.segredos.claude_token ? 'Reconectar' : 'Conectar com o Claude'}</button>
            ${c.segredos.claude_token ? '<button class="btn" type="button" data-cfg-acao="desconectar-claude">Desconectar</button>' : ''}</div>
          <div class="linha" data-claude-codigo hidden><input type="text" data-claude-campo placeholder="Cole aqui o código exibido pelo Claude" autocomplete="off" spellcheck="false">
            <button class="btn primario" type="button" data-cfg-acao="concluir-claude">Concluir</button></div>` : ''}
        </div>
        <label class="campo"><span>Chave da API Anthropic</span><input type="password" data-seg="claude_api_key" placeholder="${c.segredos.claude_api_key ? 'Salva no servidor' : 'sk-ant-…'}" ${dis} autocomplete="new-password"></label>
      </div>
      <div class="ia-auto">
        <label class="check"><input type="checkbox" data-cfg="claude_roteamento" data-ia-auto ${auto ? 'checked' : ''} ${dis}>
          Escolha automática do modelo (recomendado)</label>
        <p class="ajuda">A cada tarefa, o Viajud escolhe o modelo do Claude e o nível de raciocínio pela complexidade:
          o mais rápido e barato para consultas e listas, o intermediário para perguntas sobre o caso e peças comuns, o
          mais capaz para análises e peças complexas (contestação, recursos, autos grandes). Se a resposta falhar na
          conferência, a tarefa é refeita no nível de cima. A equipe não escolhe nem vê o modelo.</p>
        <p class="ajuda" data-ia-uso hidden></p>
      </div>
      <div data-ia-fixo ${auto ? 'hidden' : ''}>${escolhaModelo('claude', c, { modelo: 'data-cfg="claude_modelo"', esforco: 'data-cfg="claude_esforco"' })}</div>
      <div class="linha">${c.admin ? '<button class="btn primario" data-cfg-acao="salvar-claude">Salvar configuração</button>' : ''}
        <button class="btn" data-cfg-acao="testar-claude">Testar conexão</button><span class="ajuda" role="status" id="res-claude"></span></div>
    </div>`;
}

function conexaoCodex(c) {
  return `<div class="cab"><h3>Conexão com o ChatGPT</h3><span class="status-sis" id="status-codex" role="status"></span></div>
    <div class="corpo grade">
      <p>Autorize o Codex CLI com a conta do ChatGPT que a equipe usará nas análises.</p>
      <div id="device-codex"></div>
      <form class="ia-form grade" id="form-codex">
        ${escolhaModelo('codex', c, { modelo: 'name="modelo"', esforco: 'name="esforco"' })}
        ${c.admin ? '<div class="linha"><button class="btn" type="submit">Salvar modelo</button></div>' : ''}
      </form>
    </div>`;
}

function conexaoOpenai(c) {
  const salva = c.segredos.openai_api_key;
  return `<div class="cab"><h3>Conexão por chave de API</h3><span id="status-openai" class="status-sis"></span></div>
    <div class="corpo grade">
      <p>As análises usam o modelo e os créditos do projeto da OpenAI associado à chave.</p>
      <form class="ia-form grade" id="form-openai">
        <div class="grade c2">
          ${c.admin ? `<label class="campo"><span>Chave da OpenAI API</span><input type="password" name="chave" maxlength="4096" placeholder="${salva ? 'Chave salva no servidor' : 'sk-…'}" autocomplete="new-password" spellcheck="false" ${salva ? '' : 'required'}>
            <small>A chave fica criptografada no servidor. <a href="https://platform.openai.com/api-keys" target="_blank" rel="noopener noreferrer">Gerenciar chaves na OpenAI</a></small></label>` : ''}
        </div>
        ${escolhaModelo('openai', c, { modelo: 'name="modelo"', esforco: 'name="esforco"' })}
        ${c.admin ? `<div class="linha"><button class="btn primario" type="submit">Salvar conexão</button>
          <button class="btn fantasma perigo" type="button" data-ia-acao="remover" ${salva ? '' : 'hidden'}>Remover chave</button></div>` : ''}
      </form>
    </div>`;
}

function painelIA(c) {
  S.abaIA = S.abaIA || c.config.provedor_ia;
  const opcoes = Object.entries(NOMES_IA).map(([chave, nome]) => ({ chave, nome }));
  const conexoes = { claude: conexaoClaude, codex: conexaoCodex, openai: conexaoOpenai };
  return `<div id="config-ia"><div class="ia-resumo">
      <div><h2>Provedor de análise</h2><p>Os documentos dos processos selecionados são enviados ao provedor em uso.</p></div>
      <div class="ia-atual" aria-live="polite">Em uso<strong id="ia-em-uso">${esc(NOMES_IA[c.config.provedor_ia])}</strong></div>
    </div>
    ${abas('abas-ia', 'Provedores de inteligência artificial', opcoes, S.abaIA)}
    ${opcoes.map(({ chave }) => `<section role="tabpanel" id="abas-ia-painel-${chave}" aria-labelledby="abas-ia-${chave}" data-provedor="${chave}" class="cartao ia-provedor">
      ${conexoes[chave](c)}
      <div class="ia-rodape"><div class="linha">
        ${c.admin && chave !== 'claude' ? '<button class="btn" data-ia-acao="testar">Testar conexão</button>' : ''}
        ${c.admin ? '<button class="btn primario" data-ia-acao="ativar">Usar nas análises</button>' : ''}
        <span class="ia-uso" data-ia-em-uso hidden>Em uso pela equipe</span>
      </div><p class="ajuda" data-ia-ajuda></p><p class="ia-retorno" role="status" data-ia-retorno></p></div>
    </section>`).join('')}</div>`;
}

function dispositivoCodex(d, admin) {
  if (!d.instalado) return '<p class="ajuda">O administrador do servidor precisa instalar o Codex CLI para habilitar esta conexão.</p>';
  if (!admin) return '';
  const botao = (acao, texto, classe = '') => `<button class="btn ${classe}" type="button" data-ia-acao="${acao}">${texto}</button>`;
  if (d.conectado) return botao('desconectar', 'Desconectar conta', 'fantasma perigo');
  if (d.fase === 'ocupado') return '<p role="status">Outro administrador está autorizando a conta. O estado será atualizado aqui.</p>';
  if (d.fase === 'iniciando') return `<div class="linha"><span role="status">Solicitando o código…</span>${botao('cancelar', 'Cancelar')}</div>`;
  if (d.fase === 'aguardando') return `<div class="ia-device">
    <h4>Código de dispositivo</h4><div class="linha"><code id="codigo-device" tabindex="0">${esc(d.codigo)}</code>${botao('copiar', 'Copiar código')}</div>
    <p>Abra a página da OpenAI, entre na conta e informe este código. Esta tela se atualiza após a autorização.</p>
    <div class="linha"><a class="btn primario" href="https://auth.openai.com/codex/device" target="_blank" rel="noopener noreferrer">Abrir página da OpenAI</a>
      ${botao('cancelar', 'Cancelar')}</div></div>`;
  const mensagens = { expirado: 'O código expirou. Solicite outro para continuar.', cancelado: 'Autorização cancelada.',
    erro: 'A autorização não foi concluída. Confira se o login por código de dispositivo está habilitado nas configurações de segurança do ChatGPT.' };
  return `<div class="grade">${mensagens[d.fase] ? `<p class="ajuda" role="status">${mensagens[d.fase]}</p>` : ''}
    <div class="linha">${botao('conectar', 'Gerar código de dispositivo', 'primario')}</div></div>`;
}

function ligarIA(c) {
  const raiz = $('#config-ia');
  let dispositivo = { ...c.codex, fase: c.codex.conectado ? 'conectado' : 'desconectado' };
  let versaoConsulta = 0, timer, escolhas = null;
  const emCodex = () => raiz.isConnected && S.pagina === 'configuracoes' && S.abaConfig === 'ia' && S.abaIA === 'codex';
  const painel = p => $(`[data-provedor="${p}"]`, raiz);
  const habilitado = p => p === 'claude' || (p === 'codex' ? dispositivo.conectado && dispositivo.instalado : c.segredos.openai_api_key);
  const pendente = p => {
    const form = $(`#form-${p}`, raiz);
    return form && (form.elements.modelo.value.trim() !== (c.config[`${p}_modelo`] || '')
      || form.elements.esforco.value !== (c.config[`${p}_esforco`] || '') || Boolean(form.elements.chave?.value));
  };
  const informar = (p, msg, erro = false) => {
    const el = $('[data-ia-retorno]', painel(p));
    el.textContent = msg;
    el.classList.toggle('erro-txt', erro);
  };
  function botoes() {
    $('#ia-em-uso', raiz).textContent = NOMES_IA[c.config.provedor_ia];
    for (const p of Object.keys(NOMES_IA)) {
      const sec = painel(p), ativo = c.config.provedor_ia === p;
      const ativar = $('[data-ia-acao=ativar]', sec), testar = $('[data-ia-acao=testar]', sec);
      if (ativar) { ativar.hidden = ativo; ativar.disabled = !habilitado(p) || pendente(p); }
      if (testar) testar.disabled = !habilitado(p) || pendente(p) || testar.dataset.ocupado === '1';
      $('[data-ia-em-uso]', sec).hidden = !ativo;
      const falta = p === 'codex' ? 'Conecte a conta do ChatGPT para usar o Codex CLI.' : 'Salve uma chave para usar a OpenAI API.';
      $('[data-ia-ajuda]', sec).textContent = !habilitado(p) && c.admin ? falta
        : pendente(p) ? 'Salve as alterações para testar ou usar esta configuração.' : '';
    }
    const salva = c.segredos.openai_api_key;
    $('#status-openai', raiz).innerHTML = `<span class="ponto ${salva ? 'ok' : 'at'}"></span>${salva ? 'Chave cadastrada' : 'Sem chave cadastrada'}`;
    const remover = $('[data-ia-acao=remover]', raiz);
    if (remover) remover.hidden = !salva;
    const chave = $('#form-openai', raiz).elements.chave;
    if (chave) { chave.placeholder = salva ? 'Chave salva no servidor' : 'sk-…'; chave.required = !salva; }
  }
  function mostrarDevice(d) {
    if (escolhas && d.conectado !== dispositivo.conectado) escolhas.codex.carregar(true);   // catálogo da conta
    dispositivo = d;
    c.codex = { conectado: d.conectado, instalado: d.instalado };
    const texto = { iniciando: 'Gerando código', aguardando: 'Aguardando autorização', ocupado: 'Autorização em andamento' };
    const rotulo = !d.instalado ? 'CLI indisponível' : d.conectado ? 'Conta conectada' : texto[d.fase] || 'Conta desconectada';
    const status = $('#status-codex', raiz);
    if (status.textContent !== rotulo) status.innerHTML = `<span class="ponto ${d.conectado ? 'ok' : 'at'}"></span>${rotulo}`;
    const caixa = $('#device-codex', raiz);
    const html = dispositivoCodex(d, c.admin);
    if (caixa.dataset.fase !== d.fase || caixa.dataset.tentativa !== (d.tentativa || '') || !caixa.hasChildNodes()) {
      const foco = caixa.contains(document.activeElement);
      caixa.innerHTML = html;
      caixa.dataset.fase = d.fase;
      caixa.dataset.tentativa = d.tentativa || '';
      if (foco) {
        const proximo = d.conectado ? $('[data-ia-acao=testar]', painel('codex')) : caixa.querySelector('#codigo-device, button, a');
        botoes();
        proximo?.focus();
      }
    }
    botoes();
  }
  function pararConsulta() {
    clearTimeout(timer);
    return ++versaoConsulta;
  }
  async function consultar(versao) {
    if (!emCodex() || versao !== versaoConsulta) return;
    try {
      const d = await GET('/api/ia/codex', true);
      if (!emCodex() || versao !== versaoConsulta) return;
      mostrarDevice(d);
      if (['iniciando', 'aguardando', 'ocupado'].includes(d.fase)) timer = setTimeout(() => consultar(versao), 1800);
    } catch (err) {
      if (emCodex() && versao === versaoConsulta) {
        informar('codex', err.message, true);
        timer = setTimeout(() => consultar(versao), 5000);
      }
    }
  }
  function atualizar() {
    const versao = pararConsulta();
    if (c.admin && emCodex()) consultar(versao);
    else if (dispositivo.codigo) mostrarDevice({ ...c.codex, fase: 'desconectado' });
  }
  escolhas = Object.fromEntries(Object.keys(NOMES_IA).map(p => [p, ligarEscolha($(`[data-escolha="${p}"]`, raiz), p, c)]));
  // Escolha automática do modelo: o modelo fixo só aparece com ela desligada.
  const autoIA = $('[data-ia-auto]', raiz);
  if (autoIA) {
    autoIA.addEventListener('change', () => { $('[data-ia-fixo]', raiz).hidden = autoIA.checked; });
    if (c.admin) usoIA($('[data-ia-uso]', raiz));
  }
  ligarAbas($('#abas-ia', raiz), p => { S.abaIA = p; marcarEnderecoConfig(); atualizar(); });
  mostrarDevice(dispositivo);

  raiz.oninput = e => {
    if (e.target.form) { informar(e.target.closest('[data-provedor]').dataset.provedor, ''); botoes(); }
  };
  raiz.onsubmit = async e => {
    e.preventDefault();
    const form = e.target, p = form.closest('[data-provedor]').dataset.provedor;
    const b = $('button[type=submit]', form);
    if (!c.admin || b.disabled) return;
    b.disabled = true;
    try {
      const modelo = form.elements.modelo.value.trim(), esforco = form.elements.esforco.value;
      if (p === 'openai' && !modelo) throw new Error('Escolha o modelo da OpenAI API.');
      const novaChave = p === 'openai' && Boolean(form.elements.chave.value);
      if (p === 'openai') {
        await api('PUT', '/api/ia/openai', { modelo, esforco, chave: form.elements.chave.value });
        form.elements.chave.value = '';
        c.segredos.openai_api_key = true;
      } else await POST('/api/config', { codex_modelo: modelo, codex_esforco: esforco });
      c.config[`${p}_modelo`] = modelo;
      c.config[`${p}_esforco`] = esforco;
      if (novaChave) escolhas.openai.carregar(true);
      informar(p, p === 'openai' ? 'Conexão salva.' : 'Modelo salvo.');
      botoes();
    } catch (err) { informar(p, err.message, true); }
    finally { b.disabled = false; }
  };
  raiz.onclick = async e => {
    const b = e.target.closest('[data-ia-acao]');
    if (!b || b.disabled) return;
    const p = b.closest('[data-provedor]').dataset.provedor, acao = b.dataset.iaAcao;
    if (acao === 'copiar') {
      const codigo = $('#codigo-device', raiz);
      try {
        await navigator.clipboard.writeText(codigo.textContent);
        informar(p, 'Código copiado.');
      } catch {
        const faixa = document.createRange();
        faixa.selectNodeContents(codigo);
        const selecao = window.getSelection();
        selecao.removeAllRanges(); selecao.addRange(faixa);
        informar(p, 'Código selecionado. Use a opção de copiar do dispositivo.');
      }
      return;
    }
    const consequencia = c.config.provedor_ia === p ? ' As novas análises precisarão de outra conexão.' : '';
    if (acao === 'remover' && !await perguntar('Remover a chave da OpenAI API da equipe?' + consequencia, 'Remover chave')) return;
    if (acao === 'desconectar' && !await perguntar('Desconectar a conta do ChatGPT da equipe?' + consequencia, 'Desconectar conta')) return;
    b.disabled = true;
    b.dataset.ocupado = '1';
    informar(p, '');
    try {
      if (acao === 'ativar') {
        await POST('/api/config', { provedor_ia: p });
        c.config.provedor_ia = p;
        informar(p, `As próximas análises usarão ${NOMES_IA[p]}.`);
      } else if (acao === 'testar') {
        informar(p, 'Testando a conexão com o modelo salvo…');
        const r = await POST(`/api/ia/${p}/testar`);
        informar(p, r.ok ? 'Conexão verificada. O modelo respondeu ao teste.' : r.erro, !r.ok);
      } else if (acao === 'remover') {
        await POST('/api/config/segredos', { limpar: ['openai_api_key'] });
        c.segredos.openai_api_key = false;
        $('#form-openai', raiz).elements.chave.value = '';
        escolhas.openai.carregar(true);
        informar(p, 'Chave removida.');
      } else {
        const versao = pararConsulta();
        const corpo = acao === 'cancelar' ? { tentativa: dispositivo.tentativa } : undefined;
        const d = await POST(`/api/ia/codex/${acao}`, corpo);
        if (versao === versaoConsulta && emCodex()) {
          mostrarDevice(d);
          if (['iniciando', 'aguardando', 'ocupado'].includes(d.fase)) consultar(versao);
        }
      }
    } catch (err) { informar(p, err.message, true); }
    finally { b.disabled = false; delete b.dataset.ocupado; botoes(); }
  };
  return atualizar;
}
