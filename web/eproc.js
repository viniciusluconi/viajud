'use strict';

function secaoProtocoloEproc(d) {
  const registros = d.protocolos || [];
  if (!registros.length) return '';
  const historico = registros.map(p => {
    const prazos = p.prazos.length ? p.prazos.map(a => 'evento ' + a.seq).join(', ') : 'nenhum prazo encerrado';
    const conferir = p.estado === 'incerto' && (p.usuario_id === S.eu.id || S.eu.admin);
    const aberta = p.ciencia && !p.recibo ? ' <strong>O prazo foi aberto pelo sistema e está correndo.</strong>' : '';
    // Renúncia ao prazo: mesmo registro, sem documentos.
    const titulo = p.recibo ? `${p.recibo} no eproc${p.renuncia ? ' · prazo renunciado' : ''}` : p.mensagem;
    const ato = p.renuncia ? 'da renúncia' : 'da petição';
    const marca = p.renuncia ? ' data-renuncia-eproc="1"' : '';
    return `<div class="intim"><strong>${esc(titulo)}</strong>${aberta}
      <div class="ajuda">${esc(p.evento)} · versão ${p.versao} · ${esc(quando(p.atualizado_em))}${p.usuario ? ' · ' + esc(p.usuario) : ''}</div>
      <div>${p.renuncia ? 'Prazos renunciados' : 'Prazos'}: ${esc(prazos)}</div>${p.renuncia ? '' : listaHtml(p.documentos.map(a => a.nome))}
      ${conferir ? `<div class="linha"><button class="btn peq" data-acao="registrar-recibo" data-id="${d.id}" data-prot="${p.id}"${marca}>Registrar o evento ${ato}</button>
      <button class="btn peq" data-acao="liberar-reenvio" data-id="${d.id}" data-prot="${p.id}"${marca}>Conferi: a ${p.renuncia ? 'renúncia' : 'petição'} não entrou</button></div>` : ''}</div>`;
  }).join('');
  return `<section class="secao" id="protocolo-processo" tabindex="-1"><h2>Protocolo no eproc</h2>${historico}</section>`;
}

function opcoesEproc(opcoes, atual) {
  return opcoes.map(o => `<option${o === atual ? ' selected' : ''}>${esc(o)}</option>`).join('');
}

function documentoEproc(d, classificacoes, anexado, aoRemover) {
  const linha = document.createElement('div');
  linha.className = 'documento-eproc';
  const url = anexado ? URL.createObjectURL(anexado) : '/api/arquivos/' + d.caminho.split('/').map(encodeURIComponent).join('/') + '?ver=1';
  linha.innerHTML = `<div class="linha"><a target="_blank" rel="noopener" href="${esc(url)}">${esc(d.nome)}</a>
    ${anexado ? '<button class="btn peq" type="button" data-remover>Remover</button>' : ''}</div>
    <div class="grade c2"><label class="campo"${anexado ? ' hidden' : ''}><span>Tipo de documento</span>
    <select required data-tipo aria-label="Tipo de ${esc(d.nome)}"></select></label>
    ${anexado ? '<div class="campo"><span>Tipo de documento</span><span class="tag" data-tipo-fixo>OUTROS</span></div>' : ''}
    <label class="campo"><span>Sigilo</span><select data-sigilo>${opcoesEproc(classificacoes.sigilos)}</select></label></div>
    <label class="campo" data-campo-obs hidden><span>Descrição do documento</span><input data-obs maxlength="240"
      placeholder="Ex.: Comprovante de pagamento" aria-label="Descrição de ${esc(d.nome)}"></label>`;
  const tipo = $('[data-tipo]', linha), obs = $('[data-obs]', linha);
  // Anexo do computador: sempre “OUTROS” (o nome que o eproc oferece) e com a descrição obrigatória.
  const outros = (tipos) => tipos.find(t => /^outros\b/i.test(t.trim())) || '';
  tipo.onchange = () => {
    obs.required = /^outros\b/i.test(tipo.value.trim());
    $('[data-campo-obs]', linha).hidden = !obs.required;
  };
  linha.atualizarTipos = (tipos, atual = tipo.value) => {
    tipo.innerHTML = '<option value="">Selecione o tipo</option>' + opcoesEproc(tipos);
    tipo.value = anexado ? outros(tipos) : tipos.includes(atual) ? atual : '';
    if (anexado) $('[data-tipo-fixo]', linha).textContent = tipo.value || 'OUTROS (indisponível neste evento)';
    tipo.onchange();
    const sigilo = $('[data-sigilo]', linha), escolhido = sigilo.value;
    sigilo.innerHTML = opcoesEproc(classificacoes.sigilos, escolhido);
  };
  linha.atualizarTipos(classificacoes.tipos, d.tipo);
  linha.dados = () => ({ nome: d.nome, tipo: tipo.value.trim(), sigilo: $('[data-sigilo]', linha).value,
    observacao: obs.required ? obs.value.trim() : '', ...(d.sha256 ? { sha256: d.sha256 } : {}) });
  if (anexado) {
    linha.arquivo = anexado;
    linha.liberar = () => URL.revokeObjectURL(url);
    $('[data-remover]', linha).onclick = () => { linha.liberar(); linha.remove(); aoRemover(); };
  }
  return linha;
}

function processoEproc(i, previa, emLote, atualizarBotao) {
  const bloco = document.createElement('section');
  bloco.className = 'grade processo-eproc';
  bloco.innerHTML = `<header><h3 class="mono">${esc(i.numero)}</h3><span class="ajuda">Peça da versão ${i.versao}</span></header>
    ${emLote ? '<label class="check"><input type="checkbox" checked data-incluir>Incluir este processo no envio</label>' : ''}
    ${i.abrir ? '<p class="alerta" data-abrir>A intimação ainda não foi aberta no eproc. Ao peticionar, o sistema abre o prazo no eproc (o prazo passa a correr) e, em seguida, protocola a petição. Se o eproc não permitir abrir (intimação pelo DJEN, cujo prazo abre sozinho depois da publicação), a petição é protocolada mesmo assim.</p>' : ''}
    <fieldset class="grade dados-eproc" aria-label="Dados do envio de ${esc(i.numero)}">${i.providencia ? `<p>${esc(i.providencia)}</p>` : ''}
    <label class="campo"><span>Evento a ser lançado</span><select data-evento>${opcoesEproc(previa.eventos, i.evento)}</select></label>
    <div role="status" class="ajuda" data-status></div><button class="btn peq repetir-consulta" type="button" data-repetir hidden>Consultar novamente</button>
    <fieldset class="prazos-eproc"><legend>Prazos a encerrar</legend><div class="grade" data-prazos></div></fieldset>
    <fieldset class="prazos-eproc" data-pendentes hidden><legend>PDFs já presentes na seleção do eproc</legend><div class="grade"></div></fieldset>
    <fieldset class="prazos-eproc"><legend>Documentos para o envio</legend><div class="grade" data-documentos></div>
    <label class="anexar-pdf">${icone('file-document-plus-outline')}Adicionar outros documentos (PDF)<input data-adicionar type="file" accept=".pdf,application/pdf" multiple></label>
    <small class="ajuda">Seguem junto com a petição, com o tipo “OUTROS” e a descrição digitada.</small></fieldset>
    ${i.previstos.length ? `<div><strong>Documentos indicados na peça</strong>${listaHtml(i.previstos)}</div>
    <label class="campo"><span>Como esses documentos serão apresentados?</span>
    <select required data-conferencia><option value="">Selecione</option>
      <option value="incluidos">Estão nos PDFs anexos selecionados</option>
      <option value="na_peca">Estão no próprio PDF da petição</option>
      <option value="nos_autos">Já constam dos autos e foram conferidos</option></select></label>` : ''}</fieldset>
    <p class="resumo-envio" role="status" data-resumo hidden></p><p class="alerta erro" role="alert" data-erro hidden></p>`;
  const area = $('[data-documentos]', bloco);
  function resumir() {
    const resumo = $('[data-resumo]', bloco);
    resumo.hidden = !bloco.pronto || !bloco.incluido();
    const pdfs = area.children.length, prazos = $$('[data-prazo]:checked', bloco).length;
    const texto = `${pdfs} ${pdfs === 1 ? 'PDF' : 'PDFs'} para envio · ${prazos ? prazos + (prazos === 1 ? ' prazo marcado' : ' prazos marcados') : 'nenhum prazo marcado'}`;
    if (resumo.textContent !== texto) resumo.textContent = texto;
    $('[data-erro]', bloco).hidden = true;
  }
  bloco.addEventListener('change', resumir);
  const classificacoes = { tipos: previa.tipos, sigilos: previa.sigilos };
  for (const d of i.gerados) area.append(documentoEproc(d, classificacoes, null));
  const evento = $('[data-evento]', bloco), status = $('[data-status]', bloco), repetir = $('[data-repetir]', bloco);
  let consulta = 0, obrigatorio = false, substituir = [];
  bloco.incluido = () => !emLote || $('[data-incluir]', bloco).checked;
  bloco.consultar = async () => {
    const vez = ++consulta, escolhido = evento.value;
    bloco.pronto = false;
    resumir();
    atualizarBotao();
    repetir.hidden = true;
    $('[data-prazos]', bloco).replaceChildren();
    const pendentes = $('[data-pendentes]', bloco);
    pendentes.hidden = true;
    $('.grade', pendentes).replaceChildren();
    substituir = [];
    if (!escolhido) { status.textContent = 'Escolha um evento disponível neste processo.'; return; }
    status.textContent = 'Consultando os prazos e os tipos de documento no eproc… Pode levar até um minuto; o botão é liberado ao terminar.';
    try {
      const r = await POST(`/api/processos/${i.id}/eproc/opcoes`, { versao: i.versao, assinatura: i.assinatura, evento: escolhido });
      if (vez !== consulta || !bloco.isConnected) return;
      evento.innerHTML = '<option value="">Selecione o evento</option>' + opcoesEproc(r.eventos);
      evento.value = r.eventos.includes(escolhido) ? escolhido : '';
      if (!evento.value) { status.textContent = 'Escolha um dos eventos oferecidos pelo eproc neste processo.'; return; }
      obrigatorio = r.obrigatorio;
      // Prazo pendente: o eproc só o lista depois da abertura, que o protocolo faz antes de peticionar.
      const elegiveis = i.prazos.filter(p => p.seq && (r.prazos.filter(n => n === p.seq).length === 1 || (p.pendente && !r.prazos.includes(p.seq))));
      const areaPrazos = $('[data-prazos]', bloco);
      areaPrazos.innerHTML = elegiveis.map(p => {
        const detalhe = [p.ato, p.data && 'envio ' + p.data, p.fim && 'término ' + p.fim, p.pendente && 'prazo a abrir'].filter(Boolean);
        return `<label class="check"><input type="checkbox" data-prazo value="${p.seq}" ${elegiveis.length === 1 ? 'checked' : ''}>
          <span><strong>Evento ${p.seq}</strong>${detalhe.map(s => ' · ' + esc(s)).join('')}</span></label>`;
      }).join('');
      if (!elegiveis.length) areaPrazos.textContent = obrigatorio ? 'Este evento exige um prazo que corresponda à intimação da peça.'
        : 'Com este evento, os prazos da peça permanecerão em aberto.';
      const arquivosPendentes = r.pendentes || [];
      pendentes.hidden = !arquivosPendentes.length;
      for (const d of arquivosPendentes) {
        const anterior = d.versao && d.versao < i.versao;
        const item = document.createElement(anterior ? 'label' : 'p');
        if (anterior) {
          item.className = 'check';
          item.innerHTML = `<input type="checkbox" required data-substituir><span>Substituir o PDF da versão ${d.versao}
            (<strong>${esc(d.nome)}</strong>) pela versão ${i.versao} ao peticionar.</span>`;
          substituir.push({ campo: item.querySelector('input'), documento: d });
        } else {
          item.textContent = d.versao === i.versao ? d.nome + ' · versão atual. O aplicativo conferirá este PDF para reutilizá-lo.'
            : d.nome + ' · inclua o mesmo arquivo entre os PDFs do envio para reutilizá-lo, na ordem exibida pelo eproc.';
        }
        $('.grade', pendentes).append(item);
      }
      classificacoes.tipos = r.tipos;
      classificacoes.sigilos = ['Padrão do eproc', ...r.sigilos];
      for (const l of area.children) l.atualizarTipos(r.tipos);
      bloco.pronto = r.tipos.length > 0 && (!obrigatorio || elegiveis.length > 0);
      status.textContent = r.tipos.length ? '' : 'Selecione um evento que admita documentos.';
    } catch (e) {
      if (vez !== consulta || !bloco.isConnected) return;
      status.textContent = e.message;
      repetir.hidden = false;
    } finally { resumir(); atualizarBotao(); }
  };
  repetir.onclick = bloco.consultar;
  evento.onchange = bloco.consultar;
  if (emLote) $('[data-incluir]', bloco).onchange = () => {
    $('.dados-eproc', bloco).disabled = !bloco.incluido();
    atualizarBotao();
  };
  const incluir = $('[data-adicionar]', bloco);
  incluir.onchange = () => {
    for (const f of incluir.files) {
      if (!f.size || !/\.pdf$/i.test(f.name)) { aviso('Selecione um arquivo PDF com conteúdo.', 'erro'); continue; }
      if (Array.from(area.children).some(l => l.dados().nome.toLowerCase() === f.name.toLowerCase())) {
        aviso('Já existe um PDF com esse nome neste processo.', 'erro');
        continue;
      }
      area.append(documentoEproc({ nome: f.name, tipo: 'OUTROS' }, classificacoes, f, () => { resumir(); incluir.focus(); }));
    }
    incluir.value = '';
  };
  bloco.preparar = () => {
    const docs = Array.from(area.children), extras = docs.filter(l => l.arquivo);
    const conferencia = $('[data-conferencia]', bloco)?.value || null;
    function indicar(campo, mensagem) {
      const erro = $('[data-erro]', bloco);
      erro.textContent = mensagem;
      erro.hidden = false;
      campo.focus();
      campo.setCustomValidity(mensagem);
      campo.reportValidity();
      campo.setCustomValidity('');
      return null;
    }
    if (obrigatorio && !bloco.querySelector('[data-prazo]:checked')) return indicar($('[data-prazo]', bloco), 'Selecione o prazo a encerrar neste processo.');
    if (conferencia === 'incluidos' && docs.length < 2) return indicar(incluir, 'Adicione os PDFs indicados para este processo.');
    const pedido = { confirmar: true, assinatura: i.assinatura, versao: i.versao, evento: $('[data-evento]', bloco).value,
      prazos: $$('[data-prazo]:checked', bloco).map(el => +el.value),
      substituir: substituir.filter(s => s.campo.checked).map(s => s.documento),
      gerados: docs.filter(l => !l.arquivo).map(l => l.dados()), anexos: extras.map(l => l.dados()), conferencia_anexos: conferencia };
    const dados = new FormData();
    dados.append('pedido', JSON.stringify(pedido));
    extras.forEach(l => dados.append('anexos', l.arquivo, l.arquivo.name));
    return { id: i.id, numero: i.numero, dados };
  };
  return bloco;
}

function montarProtocoloEproc(m, previa) {
  const corpo = $('.corpo', m), enviar = $('[data-enviar]', m);
  const prontos = previa.itens.filter(i => !i.motivo), fora = previa.itens.filter(i => i.motivo);
  corpo.innerHTML = foraDoProtocolo(fora);
  if (!prontos.length) return;
  const form = document.createElement('form');
  form.className = 'grade';
  form.onsubmit = e => e.preventDefault();
  let enviando = false;
  function atualizarBotao() {
    if (enviando) return;
    const selecionados = blocos.filter(b => b.incluido());
    enviar.disabled = !selecionados.length || selecionados.some(b => !b.pronto);
    enviar.textContent = selecionados.length < 2 ? 'Peticionar no eproc' : `Peticionar em ${selecionados.length} processos`;
  }
  const blocos = prontos.map(i => processoEproc(i, previa, prontos.length > 1, atualizarBotao));
  form.append(...blocos);
  corpo.prepend(form);
  const abrir = prontos.some(i => i.abrir) ? ', a abertura dos prazos das intimações pendentes' : '';
  corpo.insertAdjacentHTML('beforeend', `<p class="autorizacao-envio">Ao peticionar, você autoriza o envio dos PDFs pela conta do advogado no eproc${abrir} e o encerramento dos prazos marcados.</p>`);
  enviar.hidden = false;
  // Uma consulta por vez: cada uma ocupa o navegador do servidor (e consultas em paralelo só fariam fila lá).
  (async () => { for (const b of blocos) { if (m.open) await b.consultar(); } })();
  m.addEventListener('close', () => $$('.documento-eproc', form).forEach(l => l.liberar?.()), { once: true });
  enviar.onclick = async () => {
    if (enviar.disabled || !form.reportValidity()) return;
    const pedidos = [];
    for (const bloco of blocos.filter(b => b.incluido())) {
      const pedido = bloco.preparar();
      if (!pedido) return;
      pedidos.push(pedido);
    }
    enviando = true;
    enviar.disabled = true;
    enviar.textContent = 'Enfileirando…';
    $$('input,select,button', form).forEach(el => { el.disabled = true; });
    const recusados = [];
    let enviados = 0;
    for (const p of pedidos) {
      try {
        await POST(`/api/processos/${p.id}/eproc/protocolar`, p.dados);
        S.sel.delete(p.id);
        enviados++;
      } catch (e) {
        recusados.push({ ...p, motivo: e.message });
      }
    }
    const resumo = `${enviados} ${enviados === 1 ? 'processo na fila' : 'processos na fila'} de protocolo do eproc.`;
    enviar.hidden = true;
    if (recusados.length && m.open) {
      corpo.innerHTML = `<p>${resumo}</p>` + foraDoProtocolo([...fora, ...recusados]);
    } else {
      if (m.open) m.close();
      aviso(resumo + (recusados.length ? ' Confira os processos que ficaram fora do envio.' : ''), enviados ? 'ok' : 'erro');
    }
    recarregarTela();
  };
}
