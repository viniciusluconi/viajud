'use strict';
/* Viajud — interface web (sem dependências). */

// ------------------------------------------------------------------ utilidades
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ANDAMENTO = new Set(['na_fila', 'coletando', 'analisando', 'calculando', 'corrigindo', 'gerando', 'protocolando']);
const STATUS = {
  nova: ['Nova', 'nova'], na_fila: ['Na fila', 'and'], coletando: ['Baixando os autos', 'and'], analisando: ['Em análise', 'and'],
  calculando: ['Calculando', 'and'], corrigindo: ['Revisando a peça', 'and'], gerando: ['Gerando a peça', 'and'],
  concluido: ['Peça pronta', 'ok'], sem_peca: ['Sem peça', 'at'], coletado: ['Autos baixados', 'ok'], erro: ['Erro', 'erro'],
  cancelado: ['Cancelado', ''],
  protocolando: ['Protocolando', 'and'], cumprido: ['Intimação cumprida', 'ok'], protocolado: ['Petição protocolada', 'ok'],
  incerto: ['Conferir protocolo', 'at'],
  falhou: ['Falha no protocolo', 'erro'],
  renunciado: ['Prazo renunciado', 'ok'], renunciando: ['Renúncia em andamento', 'and'],
  renuncia_incerta: ['Conferir renúncia', 'at'], renuncia_falhou: ['Falha na renúncia', 'erro'],
  renuncia_parcial: ['Renúncia parcial', 'at'],
};
// Sistemas de cada tribunal — o mesmo cadastro de app/config.py (TRIBUNAIS_EPROC). "eproc" é o eproc do TJPR (o id
// já gravado nos processos); os demais tribunais seguem "eproc_<tribunal>". Daqui saem os mapas abaixo, os menus
// e Configurações › Tribunais.
// O JS está no diretório servido; as fontes novas só aparecem junto com a versão validada.
const SEGUNDO_GRAU_PUBLICADO = ['2.21.0', '2.21.1', '2.21.2', '2.21.3', '2.21.4'].includes(new URL(document.currentScript?.src || location.href).searchParams.get('v'));
const SISTEMAS_INFO = {
  projudi: { tribunal: 'TJPR', software: 'projudi', url: 'https://projudi.tjpr.jus.br/projudi/' },
  eproc: { tribunal: 'TJPR', software: 'eproc', url: 'https://eproc1g.tjpr.jus.br/eproc/' },
  eproc_tjsc: { tribunal: 'TJSC', software: 'eproc', url: 'https://eproc1g.tjsc.jus.br/eproc/' },
  eproc_tjrs: { tribunal: 'TJRS', software: 'eproc', url: 'https://eproc1g.tjrs.jus.br/eproc/' },
  eproc_jfpr: { tribunal: 'JFPR', software: 'eproc', url: 'https://eproc.jfpr.jus.br/eprocV2/' },
  eproc_jfsc: { tribunal: 'JFSC', software: 'eproc', url: 'https://eproc.jfsc.jus.br/' },
  eproc_jfrs: { tribunal: 'JFRS', software: 'eproc', url: 'https://eproc.jfrs.jus.br/eprocV2/' },
  ...(SEGUNDO_GRAU_PUBLICADO ? {
    eproc_tjpr_2g: { tribunal: 'TJPR', software: 'eproc', grau: 2, grupo: 'eproc', url: 'https://eproc2g.tjpr.jus.br/eproc/' },
  eproc_tjsc_2g: { tribunal: 'TJSC', software: 'eproc', grau: 2, grupo: 'eproc_tjsc', url: 'https://eproc2g.tjsc.jus.br/eproc/' },
  eproc_tjrs_2g: { tribunal: 'TJRS', software: 'eproc', grau: 2, grupo: 'eproc_tjrs', url: 'https://eproc2g.tjrs.jus.br/eproc/' },
  eproc_trf4_2g: { tribunal: 'TRF4', software: 'eproc', grau: 2, grupo: null, url: 'https://eproc.trf4.jus.br/eproc2trf4/' },
  } : {}),
};
const SISTEMAS = Object.keys(SISTEMAS_INFO);
const MESAS = SISTEMAS.filter(s => SISTEMAS_INFO[s].grau !== 2);
const origensDaMesa = s => [s, ...SISTEMAS.filter(o => SISTEMAS_INFO[o].grupo === s)];
const ehEproc = (s) => SISTEMAS_INFO[s]?.software === 'eproc';
const porSistema = (f) => Object.fromEntries(SISTEMAS.map(s => [s, f(SISTEMAS_INFO[s], s)]));
// Nas frases ("Login no Projudi concluído"). O eproc do TJPR continua "eproc"; os outros levam o tribunal.
const NOME_SIS = porSistema((x, s) => x.software === 'projudi' ? 'Projudi' : s === 'eproc' ? 'eproc' : `eproc (${x.tribunal})`);
// Nome do tribunal com o sistema, nos títulos e nos cartões: "TJPR (Projudi)", "TJSC (Eproc)".
const ROTULO_SIS = porSistema(x => `${x.tribunal} (${x.software === 'projudi' ? 'Projudi' : 'Eproc'})`);
const SISTEMA_CURTO = porSistema(x => x.software === 'projudi' ? 'Projudi' : 'Eproc');

// Textos dos tribunais em maiúsculas ("EXECUÇÃO DE TÍTULO EXTRAJUDICIAL") ficam só com a inicial de cada palavra em
// maiúscula, menos as partículas (da, de, dos, e…) depois da primeira palavra; numerais romanos e siglas continuam em
// maiúsculas. Texto que já tem minúsculas fica como veio. Só na exibição: os dados guardados não mudam.
const PARTICULAS = new Set(['a', 'à', 'ao', 'aos', 'as', 'às', 'com', 'da', 'das', 'de', 'do', 'dos', 'e', 'em', 'na', 'nas',
  'no', 'nos', 'o', 'os', 'ou', 'para', 'pela', 'pelas', 'pelo', 'pelos', 'per', 'por', 'sem', 'sob', 'sobre']);
const SIGLAS = new Set(['CPC', 'CNJ', 'CNPJ', 'CPF', 'INSS', 'DJEN', 'SA', 'ME', 'EPP', 'MEI', 'EIRELI', 'PR', 'SC', 'RS', 'UF',
  'TJPR', 'TJSC', 'TJRS', 'TRF4', 'JEC', 'JEF', 'STJ', 'STF', 'OAB', 'MP', 'FGTS', 'IPTU', 'IPVA', 'ICMS', 'SUS']);
function capitalizar(texto) {
  const t = String(texto ?? '').replace(/\s+/g, ' ').trim();
  if (!t || /\p{Ll}/u.test(t)) return t;
  let primeira = true;
  return t.toLocaleLowerCase('pt-BR').replace(/[\p{L}\p{N}ºª]+/gu, (p, pos, todo) => {
    const maiuscula = p.toLocaleUpperCase('pt-BR');
    const inicio = primeira;
    primeira = false;
    const romano = /^[IVX]+$/.test(maiuscula) && !(maiuscula === 'I' && inicio);
    const abreviada = p.length === 1 && todo[pos + 1] === '.';           // "S.A.", "J. Silva"
    if (SIGLAS.has(maiuscula) || romano || abreviada) return maiuscula;
    if (!inicio && PARTICULAS.has(p)) return p;
    return p.charAt(0).toLocaleUpperCase('pt-BR') + p.slice(1);
  });
}
// Juízo por extenso: sem o "Juízo da" da capa do eproc e com a UF do tribunal ("… de Cascavel/PR"). O código da lista do
// eproc ("CAS17VJ01", com o "Cadastrar Lembrete" grudado) aparece limpo, sem UF, enquanto o nome não é conhecido.
function nomeJuizo(texto, sistema) {
  const bruto = String(texto ?? '').replace(/\s*Cadastrar(?:\s*Lembrete)?\s*$/i, '').trim();
  if (!bruto || /^[A-Z0-9]+$/.test(bruto)) return bruto;
  const nome = capitalizar(bruto).replace(/^Ju[ií]zo\s+(?:de\s+Direito\s+)?d[aeo]s?\s+(?=\S)/i, '');
  const uf = (SISTEMAS_INFO[sistema]?.tribunal || '').slice(-2);
  return uf && !/\/[A-Z]{2}$/.test(nome) ? `${nome}/${uf}` : nome;
}
// Intimações › Todas: as listas de todos os sistemas juntas. Não é um sistema: cada intimação continua com o seu
// (e as regras dele: situação, prazo, protocolo); "todas" só escolhe o que a mesa mostra.
const TODAS = 'todas';
NOME_SIS[TODAS] = 'todos os tribunais';
ROTULO_SIS[TODAS] = 'Todas';
const visaoDaMesa = (v) => v === TODAS || MESAS.includes(v);
// Tribunais, na ordem do menu. O tribunal é um item; com mais de um sistema (o TJPR), cada sistema vira subitem —
// no menu Intimações.
const TRIBUNAIS = [...new Set(MESAS.map(s => SISTEMAS_INFO[s].tribunal))].map(nome =>
  ({ chave: nome.toLowerCase(), nome, sistemas: MESAS.filter(s => SISTEMAS_INFO[s].tribunal === nome) }));
const TELA_ESTREITA = window.matchMedia('(max-width: 760px)');
// O Chat (chat.js, carregado depois) é a página inicial.
const MODULOS = {
  chat: ['Chat', 'chat', () => paginaChat()],
  intimacoes: ['Intimações', 'email-outline', paginaIntimacoes],
  calculos: ['Cálculos', 'calculator-variant-outline', paginaCalculos],
  aprendizado: ['Aprendizado', 'book-open-page-variant-outline', paginaAprendizado],
  configuracoes: ['Configurações', 'cog-outline', paginaConfig],
};
// Páginas abertas pelo endereço: os módulos do menu principal e o perfil (menu do usuário, à direita).
const PAGINAS = { ...MODULOS, perfil: ['Meu perfil', 'account-circle-outline', paginaPerfil] };
// Seções que aparecem na lista suspensa de cada módulo do menu principal.
const SUBMENUS = {
  // Chat: nova conversa e as conversas recentes do chat geral (chat.js atualiza a lista).
  chat: () => (typeof submenuChat === 'function' ? submenuChat() : []),
  // Sem "Todas": o próprio item Intimações abre a lista de todos os tribunais (com a contagem total).
  intimacoes: () => [...TRIBUNAIS.map(({ chave, nome, sistemas }) => {
      const item = (s, rotulo) => ({ chave: s, nome: rotulo, extra: `<span class="cont" id="cont-${s}"></span>` });
      if (sistemas.length === 1) return item(sistemas[0], nome);          // um sistema só: o item é o tribunal
      return { chave, nome, extra: `<span class="cont" id="cont-${chave}"></span>`, filhos: sistemas.map(s => item(s, SISTEMA_CURTO[s])) };
    })],
  // Configurações não tem lista no menu: as seções ficam na barra lateral secundária da própria página.
};
const S = {
  eu: null, pagina: '', sistema: visaoDaMesa(localStorage.getItem('viajud_sistema')) ? localStorage.getItem('viajud_sistema') : 'projudi', filtro: 'todas',
  situacao: 'ciencia', busca: '', ordem: 'prazo', itens: [], itensSistema: '', listas: {}, sel: new Set(), rascunhos: {},
  processo: null, dadosProcesso: null, abaProcesso: '', assinaturaProcesso: '', voltarPara: null, rolagemFila: 0,
  timer: null, calc: null, config: null, abaConfig: 'tribunais', paginaFila: 1, porPagina: 0, carregandoFila: false, erroFila: '',
  acoesAbertas: null,
};

let pedidosVisiveis = 0, inicioIndicador;

async function api(metodo, url, corpo, silencioso = false) {
  if (silencioso) return requisicao(metodo, url, corpo);
  if (++pedidosVisiveis === 1) {
    inicioIndicador = setTimeout(() => { $('#atividade-rede').hidden = false; }, 140);
  }
  try {
    return await requisicao(metodo, url, corpo);
  } finally {
    if (--pedidosVisiveis === 0) {
      clearTimeout(inicioIndicador);
      $('#atividade-rede').hidden = true;
    }
  }
}

async function requisicao(metodo, url, corpo) {
  const op = { method: metodo, headers: { 'X-VIAJUD': '1' }, credentials: 'same-origin' };
  if (corpo instanceof FormData) {
    op.body = corpo;
  } else if (corpo !== undefined) {
    op.headers['Content-Type'] = 'application/json';
    op.body = JSON.stringify(corpo);
  }
  let r;
  try {
    r = await fetch(url, op);
  } catch (e) {
    throw new Error('Sem conexão com o servidor.');
  }
  if (r.status === 401 && !url.startsWith('/api/login') && !url.startsWith('/api/estado-inicial')) {
    S.eu = null;
    telaEntrada('login');
    throw new Error('Sua sessão terminou. Faça login novamente.');
  }
  const tipo = r.headers.get('content-type') || '';
  if (!r.ok) {
    let msg = `Erro ${r.status}`;
    if (tipo.includes('json')) {
      const j = await r.json();
      msg = typeof j.detail === 'string' ? j.detail : (j.detail && j.detail[0] && j.detail[0].msg) || msg;
    }
    throw new Error(msg);
  }
  return tipo.includes('json') ? r.json() : r;
}
const GET = (u, silencioso = false) => api('GET', u, undefined, silencioso);
const POST = (u, b = {}) => api('POST', u, b);
const PATCH = (u, b = {}) => api('PATCH', u, b);
const DEL = (u) => api('DELETE', u);

// aviso() e falha(): o toast fica em componentes.js.

const formatoBrasil = new Intl.DateTimeFormat('pt-BR', { timeZone: 'Etc/GMT+3', year: 'numeric',
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
function horarioBrasil(d = new Date()) {
  const p = Object.fromEntries(formatoBrasil.formatToParts(d).map(parte => [parte.type, parte.value]));
  return { dia: `${p.year}-${p.month}-${p.day}`, hora: `${p.hour}:${p.minute}` };
}
function instanteApp(s) {
  if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.test(s)) return null;
  let iso = s.replace(' ', 'T');
  if (!/(Z|[+-]\d{2}:?\d{2})$/i.test(iso)) iso += 'Z'; // Registros antigos do servidor em UTC.
  const d = new Date(iso);
  return Number.isFinite(d.getTime()) ? d : null;
}
function dataBR(s) {
  const m = /(\d{2})\/(\d{2})\/(\d{4})/.exec(s || '');
  return m ? new Date(Date.UTC(+m[3], +m[2] - 1, +m[1])) : null;
}
function diasAte(d) {
  if (!d) return null;
  return Math.round((d - Date.parse(horarioBrasil().dia + 'T00:00:00Z')) / 86400000);
}
function quando(s) {
  const instante = instanteApp(s);
  if (!instante) return s || '';
  const { dia, hora } = horarioBrasil(instante);
  const hoje = horarioBrasil().dia;
  const [ano, mes, data] = dia.split('-');
  const rotulo = dia === hoje ? 'hoje' : `${data}/${mes}${ano !== hoje.slice(0, 4) ? '/' + ano : ''}`;
  return `${rotulo} às ${hora}`;
}
// Horário que ainda vai chegar (a próxima atualização automática): "às 14:30", "amanhã às 06:00".
function quandoProxima(s) {
  const instante = instanteApp(s);
  if (!instante) return '';
  const { dia, hora } = horarioBrasil(instante);
  if (dia === horarioBrasil().dia) return `às ${hora}`;
  if (dia === horarioBrasil(new Date(Date.now() + 86400000)).dia) return `amanhã às ${hora}`;
  return quando(s);
}
const soData = (s) => ((s || '').match(/\d{2}\/\d{2}\/\d{4}/) || [''])[0];
const iniciais = (nome) => (nome || '?').split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join('');
const moeda = (v) => (v == null ? '–' : Number(v).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }));
const num = (v, c = 2) => (v == null ? '–' : Number(v).toLocaleString('pt-BR', { minimumFractionDigits: c, maximumFractionDigits: c }));
function dataISOparaBR(s) {
  const instante = instanteApp(s);
  const dia = instante ? horarioBrasil(instante).dia : s;
  return dia && /^\d{4}-\d{2}-\d{2}$/.test(dia) ? dia.split('-').reverse().join('/') : dia || '';
}

// Selo de situação (processos, protocolos e usuários da equipe).
const selo = (texto, classe = '', antes = '') => `<span class="selo-st ${classe}">${antes}${esc(texto)}</span>`;
function seloStatus(st, giro = true) {
  const [rot, cls] = STATUS[st] || [st, ''];
  return selo(rot, cls, giro && ANDAMENTO.has(st) ? icone('loading') : '');
}
// Iniciais do nome num círculo (responsável pelo processo, equipe e perfil).
const avatar = (nome, eu = false) => `<span class="avatar${eu ? ' eu' : ''}" aria-hidden="true">${esc(iniciais(nome))}</span>`;
const funcao = (u) => (u.admin ? 'Administrador' : 'Usuário da equipe');

// `ato` (linha da lista): a renúncia daquela intimação. Sem ele, o resumo do processo.
function estadoDoProcesso(i, ato) {
  // No eproc, a renúncia ao prazo usa o mesmo registro do protocolo (`renuncia_eproc.atual`).
  const renunciaEproc = ehEproc(i.sistema) && i.renuncia_eproc?.atual;
  if (i.protocolo) return renunciaEproc ? 'renunciado' : ehEproc(i.sistema) ? 'protocolado' : 'cumprido';
  if (i.estado_protocolo === 'incerto') return renunciaEproc ? 'renuncia_incerta' : 'incerto';
  if (renunciaEproc && i.status === 'protocolando') return 'renunciando';
  if (renunciaEproc && i.estado_protocolo === 'falhou' && ['concluido', 'sem_peca'].includes(i.status)) return 'renuncia_falhou';
  const estadoRenuncia = ato === undefined ? i.estado_renuncia : ato?.estado;
  const renuncia = { cumprido: 'renunciado', preparando: 'renunciando', enviando: 'renunciando',
    incerto: 'renuncia_incerta', falhou: 'renuncia_falhou', parcial: 'renuncia_parcial' }[estadoRenuncia];
  const emRenuncia = i.status === 'protocolando' && ['preparando', 'enviando'].includes(i.estado_renuncia);
  if (renuncia && (['concluido', 'sem_peca'].includes(i.status) || emRenuncia || estadoRenuncia === 'cumprido')) return renuncia;
  // As outras intimações mantêm a situação da análise enquanto o prazo escolhido está sendo renunciado.
  if (ato !== undefined && emRenuncia) return temPeca(i) ? 'concluido' : 'sem_peca';
  if (i.estado_protocolo === 'falhou' && i.status === 'concluido') return 'falhou';
  if (i.status === 'concluido' && i.nova_intimacao && !i.analise_atual) return 'nova';
  return i.status;
}
const seloProcesso = (i, ato) => seloStatus(estadoDoProcesso(i, ato));

async function baixarPost(url, corpo, nomePadrao) {
  const r = await POST(url, corpo);
  const blob = await r.blob();
  const cd = r.headers.get('content-disposition') || '';
  const m = /filename\*=UTF-8''([^;]+)/.exec(cd) || /filename="?([^";]+)"?/.exec(cd);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = m ? decodeURIComponent(m[1]) : nomePadrao;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
}

// ------------------------------------------------------------------ componentes da interface
// Ícones Lucide (os do shadcn/ui), no sprite icones.svg. Os nomes são os que o app sempre usou; o sprite diz qual ícone
// Lucide desenha cada um. "loading" é o loader-circle girando (o Spinner do shadcn).
function icone(nome) {
  const svg = { 'seta-pequena': 'chevron-right', 'janela-minimizar': 'minus', 'janela-fechar': 'close' }[nome] || nome;
  return `<svg class="icone-mdi${nome === 'loading' ? ' giro' : ''}" data-icone="${nome}" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><use href="/static/icones.svg?v=lucide-1.84.0-cfg1#${svg}"></use></svg>`;
}

function botaoFechar(rotulo, atributos = 'data-fechar') {
  return `<button type="button" class="btn-icone fechar-modal" ${atributos} aria-label="${esc(rotulo)}" title="${esc(rotulo)} (Esc)">${icone('close')}</button>`;
}

// Campo de formulário: o rótulo dá o nome ao controle e a ajuda fica como descrição (não entra no nome lido pelo leitor de tela).
let numeroCampo = 0;
function campo(rotulo, controle, ajuda = '') {
  const proprio = /^\s*<(?:input|select|textarea)\b[^>]*?\sid="([^"]+)"/.exec(controle);
  const id = proprio ? proprio[1] : `campo-${++numeroCampo}`;
  const ligado = controle.replace(/^\s*<(input|select|textarea)\b/,
    `<$1${proprio ? '' : ` id="${id}"`}${ajuda ? ` aria-describedby="${id}-ajuda"` : ''}`);
  return `<div class="campo"><label for="${id}">${rotulo}</label>${ligado}${ajuda ? `<small id="${id}-ajuda">${ajuda}</small>` : ''}</div>`;
}

// Senha com o botão de mostrar e ocultar (acesso, perfil e janelas da equipe).
let numeroSenha = 0;
function campoSenha({ nome, rotulo, autocomplete = 'new-password', minimo = 0, ajuda = '', id = '' }) {
  const ident = id || `senha-${++numeroSenha}`;
  const mostrar = esc('Mostrar ' + rotulo.toLowerCase());
  return `<div class="campo"><label for="${ident}">${esc(rotulo)}</label><div class="senha-campo">
      <input id="${ident}" type="password" name="${nome}" autocomplete="${autocomplete}" required${minimo ? ` minlength="${minimo}"` : ''}${ajuda ? ` aria-describedby="${ident}-ajuda"` : ''}>
      <button class="btn-icone" type="button" data-mostrar-senha aria-label="${mostrar}" title="${mostrar}">${icone('eye-outline')}</button>
    </div>${ajuda ? `<small id="${ident}-ajuda">${ajuda}</small>` : ''}</div>`;
}
document.addEventListener('click', (e) => {
  const botao = e.target.closest('[data-mostrar-senha]');
  if (!botao) return;
  const entrada = botao.previousElementSibling;
  const mostrar = entrada.type === 'password';
  entrada.type = mostrar ? 'text' : 'password';
  const rotulo = (mostrar ? 'Ocultar ' : 'Mostrar ') + botao.getAttribute('aria-label').replace(/^(Mostrar|Ocultar) /, '');
  botao.setAttribute('aria-label', rotulo);
  botao.title = rotulo;
  botao.innerHTML = icone(mostrar ? 'eye-off-outline' : 'eye-outline');
});
// Depois de gravar, as senhas voltam a ficar ocultas.
function ocultarSenhas(raiz) {
  $$('[data-mostrar-senha]', raiz).forEach((b) => { if (b.previousElementSibling.type === 'text') b.click(); });
}

// Janela de confirmação ou de formulário curto (campos montados com campo() e campoSenha()).
// Sem `enviar`, devolve os valores (ou true, sem campos) ao confirmar e null ao desistir. Com `enviar`, a janela só fecha
// quando a gravação dá certo: o erro aparece dentro dela, sem perder o que foi digitado.
function dialogo({ titulo, mensagem = '', campos = '', botao = titulo, perigo = false, enviar = null }) {
  if ($('#pergunta')) return Promise.resolve(null);
  const m = document.createElement('dialog');
  m.id = 'pergunta';
  m.className = 'modal-caixa pergunta';
  m.setAttribute('aria-labelledby', 'titulo-pergunta');
  if (mensagem) m.setAttribute('aria-describedby', 'mensagem-pergunta');
  m.innerHTML = `<div class="cab"><h2 id="titulo-pergunta">${esc(titulo)}</h2>${botaoFechar('Fechar')}</div>
    <div class="corpo"><form method="dialog" class="grade">${mensagem ? `<p id="mensagem-pergunta">${esc(mensagem)}</p>` : ''}${campos}
      <p class="alerta erro" role="alert" data-erro hidden></p>
      <div class="linha fim"><button class="btn fantasma" type="button" data-voltar>Voltar</button>
        <button class="btn primario${perigo ? ' perigo' : ''}" type="submit" value="confirmar">${esc(botao)}</button></div></form></div>`;
  $('[data-fechar]', m).onclick = () => m.close();
  $('[data-voltar]', m).onclick = () => m.close();
  const form = $('form', m);
  let valores = null;
  form.addEventListener('submit', async (e) => {
    valores = Object.fromEntries(new FormData(form));
    if (!enviar) return;                       // o formulário da janela fecha sozinho
    e.preventDefault();
    const confirmar = $('[type=submit]', form);
    const erro = $('[data-erro]', form);
    if (confirmar.disabled) return;
    confirmar.disabled = true;
    erro.hidden = true;
    try {
      await enviar(valores);
      if (m.open) m.close('confirmar');
    } catch (err) {
      erro.textContent = err.message;
      erro.hidden = false;
    } finally { confirmar.disabled = false; }
  });
  document.body.append(m);
  return new Promise(resolve => {
    m.addEventListener('close', () => {
      const confirmado = m.returnValue === 'confirmar';
      m.remove();
      resolve(confirmado ? (campos ? valores : true) : null);
    }, { once: true });
    m.showModal();
    ($('input:not([type=hidden]), select, textarea', form) || $('[type=submit]', form)).focus();
  });
}

// Confirmação simples ou com um único campo; devolve true, o texto digitado ou null.
function perguntar(mensagem, acao, { campo: rotulo, senha = false } = {}) {
  const campos = !rotulo ? '' : senha ? campoSenha({ nome: 'resposta', rotulo, minimo: 6 })
    : campo(esc(rotulo), '<input type="text" name="resposta" required autocomplete="off">');
  return dialogo({ titulo: acao, mensagem, campos }).then((r) => (r && rotulo ? r.resposta : r));
}

// Cartão com título (perfil, equipe e aprendizado). "rente" tira a margem interna, para listas que ocupam o cartão todo.
function cartao(titulo, corpo, { extra = '', classe = '', atributos = '' } = {}) {
  return `<section class="cartao ${classe}" ${atributos}><div class="cab"><h2>${titulo}</h2>${extra}</div><div class="corpo">${corpo}</div></section>`;
}

// "Mais ações": botão que abre o menu com as demais ações de um registro (mesa, página do processo e equipe).
// A chave identifica o menu na página; a descrição completa os nomes acessíveis (ex.: "do processo 0001…").
function menuMais(chave, descricao, itens) {
  if (!itens.length) return '';
  return `<button type="button" class="btn peq mais-acoes" data-mais="${chave}" aria-expanded="false" aria-haspopup="menu"
      aria-controls="acoes-${chave}" aria-label="Mais ações ${descricao}">Mais ações${icone('chevron-down')}</button>
    <div class="menu-acoes" role="menu" aria-label="Mais ações ${descricao}" id="acoes-${chave}" hidden>${itens.join('')}</div>`;
}

function itemMenu(simbolo, rotulo, atributos, { perigo = false, alvo = '' } = {}) {
  return `<button type="button" class="item-menu${perigo ? ' perigo' : ''}" role="menuitem" tabindex="-1" ${atributos}
    ${alvo ? `aria-label="${esc(rotulo)} · ${alvo}"` : ''}>${icone(simbolo)}${esc(rotulo)}</button>`;
}

function monograma() {
  return '<span class="monograma" aria-hidden="true">VJ</span>';
}

function menuTopo(id, rotulo, gatilho, conteudo, classe = '') {
  return `<div class="menu-topo ${classe}"><button type="button" class="gatilho-menu" data-menu-topo
      aria-controls="${id}" aria-expanded="false" aria-label="${esc(rotulo)}">${gatilho}</button>
    <div class="painel-menu" id="${id}" inert>${conteudo}</div></div>`;
}

// Menu do usuário, à direita: o próprio perfil (nome, usuário e senha) e a saída.
function menuPerfil() {
  const nome = esc(S.eu.nome);
  return menuTopo('menu-perfil', 'Perfil de ' + S.eu.nome,
    // No cabeçalho, só o avatar e a seta; o nome fica no menu e no rótulo do botão.
    `<span class="avatar eu" aria-hidden="true">${esc(iniciais(S.eu.nome))}</span>${icone('chevron-down')}`,
    `<div class="dados-perfil"><strong>${nome}</strong><span>${funcao(S.eu)} · ${esc(S.eu.login)}</span></div>
     <a href="#perfil">${icone('account-circle-outline')}Meu perfil</a>
     <button type="button" id="sair">${icone('logout')}Sair</button>`, 'perfil');
}

function atualizarCabecalho() {
  const atual = $('.cabecalho-app .menu-topo.perfil');
  if (atual) atual.outerHTML = menuPerfil();
}

// ------------------------------------------------------------------ moldura da janela (Windows 11)
// Na janela do app (desktop/moldura.py), a barra de título mostra a página atual e os botões Minimizar, Maximizar
// e Fechar. Arrastar, Snap, clique duplo e o menu da janela
// são os do próprio Windows, pedidos pela ponte do pywebview. No navegador comum, ou no Edge em modo app, a barra
// não aparece (fica a do navegador). "?moldura=1" no endereço também a mostra no navegador, para conferir o visual.
const MOLDURA = new URLSearchParams(location.search).has('moldura');
const ponteJanela = () => window.pywebview?.api?.minimizar ? window.pywebview.api : null;

function montarMoldura() {
  const barra = $('#barra-titulo');
  if (!MOLDURA || !barra) return;
  document.documentElement.classList.add('com-moldura');
  const legenda = (acao, rotulo, simbolo, classe = '') =>
    `<button type="button" class="legenda ${classe}" data-janela="${acao}" aria-label="${rotulo}" title="${rotulo}" tabindex="-1">${icone(simbolo)}</button>`;
  barra.innerHTML = `<div class="redimensionar" data-redim="topo"></div>
    <div class="redimensionar canto" data-redim="topo-esquerda"></div><div class="redimensionar canto dir" data-redim="topo-direita"></div>
    <div class="guias" role="presentation"><div class="guia-janela" id="guia-janela"><img src="/static/favicon.svg?v=2.19.0" alt="" width="16" height="16">
      <span id="titulo-guia">Viajud</span></div></div>
    <div class="botoes-legenda">${legenda('minimizar', 'Minimizar', 'janela-minimizar')}${legenda('maximizar', 'Maximizar', 'janela-maximizar')}${
      legenda('fechar', 'Fechar', 'janela-fechar', 'fechar')}</div>`;
  barra.hidden = false;

  let ultimo = { t: 0, x: 0, y: 0 };
  barra.addEventListener('mousedown', (e) => {
    const api = ponteJanela();
    if (e.button !== 0 || e.target.closest('button')) return;
    const borda = e.target.closest('[data-redim]');
    if (borda) { api?.redimensionar(borda.dataset.redim); return; }
    // Clique duplo maximiza ou restaura (o arrasto do Windows engole o segundo "mouseup", então conta-se aqui).
    if (e.timeStamp - ultimo.t < 450 && Math.abs(e.screenX - ultimo.x) < 5 && Math.abs(e.screenY - ultimo.y) < 5) {
      ultimo.t = 0;
      api?.maximizar();
      return;
    }
    ultimo = { t: e.timeStamp, x: e.screenX, y: e.screenY };
    api?.arrastar();
  });
  barra.addEventListener('contextmenu', (e) => { e.preventDefault(); ponteJanela()?.menu_sistema(); });
  barra.addEventListener('click', (e) => {
    const botao = e.target.closest('[data-janela]');
    if (botao) ponteJanela()?.[botao.dataset.janela]();
  });
  // Alt + Espaço: o menu da janela, como em qualquer programa do Windows.
  document.addEventListener('keydown', (e) => {
    if (e.altKey && e.code === 'Space' && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); ponteJanela()?.menu_sistema(); }
  });
  // Janela ativa ou não (os botões e o título esmaecem) e maximizada ou não (o ícone do botão do meio muda).
  const ativa = () => document.documentElement.classList.toggle('janela-inativa', !document.hasFocus());
  window.addEventListener('focus', ativa);
  window.addEventListener('blur', ativa);
  let espera;
  const conferir = async () => {
    const api = ponteJanela();
    if (!api) return;
    try {
      const { maximizada } = await api.estado();
      document.documentElement.classList.toggle('janela-maximizada', maximizada);
      const botao = $('[data-janela=maximizar]', barra);
      const rotulo = maximizada ? 'Restaurar' : 'Maximizar';
      botao.setAttribute('aria-label', rotulo);
      botao.title = rotulo;
      botao.innerHTML = icone(maximizada ? 'janela-restaurar' : 'janela-maximizar');
    } catch { /* a ponte ainda não está pronta */ }
  };
  window.addEventListener('resize', () => { clearTimeout(espera); espera = setTimeout(conferir, 60); });
  window.addEventListener('pywebviewready', conferir);
  conferir();
}
// A janela não conseguiu tirar o título do Windows (moldura.py): a barra daqui sai.
window.semMoldura = () => {
  document.documentElement.classList.remove('com-moldura');
  const barra = $('#barra-titulo');
  if (barra) barra.hidden = true;
};

// Painel de navegação à esquerda, com as seções de Intimações e Configurações em árvore. Acima do conteúdo,
// o cabeçalho traz o botão do painel e o menu do usuário; o caminho da página fica no título de cada tela.
// Só fica expandido o grupo da página ativa: ao ir para outro item, o anterior recolhe (marcarModulo/marcarSubmenus).
const PAINEL_SOBREPOSTO = window.matchMedia('(max-width: 1100px)');      // o mesmo limite de app.css

function painelNavegacao() {
  const abertos = new Set();                                             // tudo recolhido; marcarModulo abre o ativo
  const expandir = (chave, rotulo) => `<button type="button" class="expandir" data-expandir="${chave}" tabindex="-1"
      aria-label="${abertos.has(chave) ? 'Recolher' : 'Expandir'} ${esc(rotulo)}">${icone('seta-pequena')}</button>`;
  return Object.entries(MODULOS).map(([id, [titulo, simbolo]]) => {
    const intimacoes = id === 'intimacoes';
    const item = `<a href="#${intimacoes ? `${id}/${TODAS}` : id}" data-p="${id}" class="item-nav" title="${titulo}">${icone(simbolo)}<span class="rotulo-nav">${titulo}</span>${
      intimacoes ? `<span class="cont" id="cont-${TODAS}"></span>` : ''}</a>`;
    if (!SUBMENUS[id]) return `<div class="no-nav"><div class="linha-nav">${item}</div></div>`;
    const link = ({ chave, nome, extra = '' }) =>
      `<div class="linha-nav"><a href="#${id}/${chave}" data-sub="${chave}" class="item-nav"><span class="rotulo-nav">${esc(nome)}</span>${extra}</a></div>`;
    const itens = SUBMENUS[id]().map((sub) => {
      if (!sub.filhos) return link(sub);
      const chave = `${id}/${sub.chave}`;
      if (id === 'intimacoes') abertos.add(chave);                     // Intimações aberto mostra tudo, até os sistemas
      return `<div class="grupo-menu no-nav" data-grupo-nav="${chave}" data-aberto="${abertos.has(chave)}">
        <div class="linha-nav">${expandir(chave, sub.nome)}<button type="button" class="item-nav" data-grupo="${sub.chave}" aria-expanded="${abertos.has(chave)}">
          <span class="rotulo-nav">${sub.nome}</span>${sub.extra || ''}</button></div>
        <div class="subpainel-menu" role="group" aria-label="${esc(sub.nome)}">${sub.filhos.map(link).join('')}</div></div>`;
    }).join('');
    // Chat: a seta logo depois do nome e, no lugar dela (à direita), o "+" de nova conversa.
    const chat = id === 'chat';
    const nova = chat ? `<a href="#chat/nova" class="acao-nav" title="Nova conversa" aria-label="Nova conversa">${icone('plus')}</a>` : '';
    return `<div class="no-nav" data-grupo-nav="${id}" data-aberto="${abertos.has(id)}">
      <div class="linha-nav${chat ? ' seta-junto' : ''}">${expandir(id, titulo)}${item}${nova}</div>
      <div class="subnav" id="submenu-${id}" role="group" aria-label="${titulo}">${itens}</div></div>`;
  }).join('');
}

function alternarGrupoNav(no, abrir = no.dataset.aberto !== 'true') {
  // Abrir Intimações abre também os tribunais com mais de um sistema (subitens de subitens).
  if (abrir && no?.dataset.grupoNav === 'intimacoes') $$('.grupo-menu', no).forEach(g => alternarGrupoNav(g, true));
  if (!no || no.dataset.aberto === String(abrir)) return;
  no.dataset.aberto = String(abrir);
  const botao = $(':scope > .linha-nav > .expandir', no);
  const rotulo = botao.getAttribute('aria-label').replace(/^(Expandir|Recolher) /, '');
  botao.setAttribute('aria-label', (abrir ? 'Recolher ' : 'Expandir ') + rotulo);
  $(':scope > .linha-nav > [data-grupo]', no)?.setAttribute('aria-expanded', String(abrir));
}

document.addEventListener('click', (e) => {
  const seta = e.target.closest('[data-expandir]');
  const grupo = !seta && e.target.closest('.painel-nav [data-grupo]');
  if (seta || grupo) {
    e.preventDefault();
    alternarGrupoNav((seta || grupo).closest('[data-grupo-nav]'));
    return;
  }
  // Janela estreita: o painel aberto cobre o cabeçalho (e o botão que o abriu); um clique fora dele o fecha.
  const corpoAberto = $('.corpo-janela.painel-aberto');
  if (corpoAberto && !e.target.closest('.painel-nav, [data-nav=painel]')) corpoAberto.classList.remove('painel-aberto');
  if (e.target.closest('.cabecalho-app [data-nav=painel]')) {
    // Janela estreita: o painel (escondido ou só com ícones) abre por cima do conteúdo. Larga: recolhe aos ícones.
    const corpo = $('.corpo-janela');
    const estreita = PAINEL_SOBREPOSTO.matches;
    const chave = estreita ? 'painel-aberto' : 'painel-recolhido';
    corpo.classList.toggle(chave);
    if (!estreita) localStorage.setItem('viajud_nav_recolhido', corpo.classList.contains(chave) ? '1' : '');
  }
  // No celular o painel abre por cima do conteúdo e fecha ao escolher um item.
  if (e.target.closest('.painel-nav a')) $('.corpo-janela')?.classList.remove('painel-aberto');
});
document.addEventListener('keydown', (e) => {
  const corpo = $('.corpo-janela.painel-aberto');
  if (e.key !== 'Escape' || !corpo || document.querySelector('dialog[open]')) return;
  corpo.classList.remove('painel-aberto');
  $('.cabecalho-app [data-nav=painel]')?.focus();
});

// Clique direito no painel de navegação (menu de contexto, componentes.js): as opções de cada item. Comuns aos links:
// abrir, abrir em nova aba e copiar o link. Cada módulo, conversa, tribunal e sistema acrescenta as suas; no fim,
// recolher ou expandir o painel. Pelo teclado: tecla de menu ou Shift+F10 sobre o item.
function linkAbsoluto(href) { return location.origin + location.pathname + href; }

function opcoesDeLink(href, nome) {
  return [
    { rotulo: 'Abrir', icone: 'arrow-right', aoClicar: () => { location.hash = href; } },
    { rotulo: 'Abrir em nova aba', icone: 'open-in-new', aoClicar: () => window.open(linkAbsoluto(href), '_blank', 'noopener') },
    { rotulo: 'Copiar link', icone: 'content-copy', aoClicar: async () => {
      if (await copiarTexto(linkAbsoluto(href))) aviso(`Link de “${nome}” copiado.`, 'ok');
      else aviso('Não foi possível copiar o link.', 'erro');
    } },
  ];
}

function opcoesDoPainel() {
  const corpo = $('.corpo-janela');
  if (PAINEL_SOBREPOSTO.matches) {
    return corpo?.classList.contains('painel-aberto')
      ? [{ rotulo: 'Fechar o painel', icone: 'menu', atalho: 'Esc', aoClicar: () => corpo.classList.remove('painel-aberto') }] : [];
  }
  const recolhido = corpo?.classList.contains('painel-recolhido');
  return [{ rotulo: recolhido ? 'Expandir o painel' : 'Recolher o painel', icone: 'menu',
    aoClicar: () => $('.cabecalho-app [data-nav=painel]')?.click() }];
}

function opcoesDeGrupo(no, rotulo) {
  if (!no) return [];
  const aberto = no.dataset.aberto === 'true';
  return [{ rotulo: `${aberto ? 'Recolher' : 'Expandir'} ${rotulo}`, icone: aberto ? 'chevron-up' : 'chevron-down',
    aoClicar: () => alternarGrupoNav(no) }];
}

// Opções do item do painel sob o ponteiro (ou com o foco); [] fora de qualquer item.
function opcoesDoItemNav(alvo) {
  const modulo = alvo.closest('[data-p]');
  const sub = alvo.closest('[data-sub]');
  const grupo = alvo.closest('[data-grupo]');
  const nova = alvo.closest('.acao-nav');
  if (nova) {
    return [{ titulo: 'Chat' }, ...opcoesDeLink('#chat/nova', 'Nova conversa').map(o => o.rotulo === 'Abrir' ? { ...o, rotulo: 'Nova conversa', icone: 'plus' } : o)];
  }
  if (modulo) {
    const id = modulo.dataset.p;
    const [nome] = MODULOS[id];
    const itens = [{ titulo: nome }, ...opcoesDeLink(modulo.getAttribute('href'), nome)];
    const no = modulo.closest('[data-grupo-nav]');
    if (id === 'chat') {
      itens.push('-', { rotulo: 'Nova conversa', icone: 'plus', aoClicar: () => { location.hash = '#chat/nova'; } },
        { rotulo: 'Todas as conversas', icone: 'chat', aoClicar: () => { location.hash = '#chat/todas'; } });
    } else if (id === 'intimacoes') {
      itens.push('-', { rotulo: 'Atualizar todas as listas', icone: 'refresh-circle', aoClicar: () => atualizarListas(TODAS) },
        { rotulo: 'Configurar acesso aos tribunais', icone: 'cog-outline', aoClicar: () => { location.hash = '#configuracoes/tribunais'; } });
    } else if (id === 'aprendizado') {
      itens.push('-', { rotulo: 'Nova regra', icone: 'bookmark-plus-outline', aoClicar: async () => {
        location.hash = '#aprendizado';
        requestAnimationFrame(() => $('#principal textarea')?.focus());
      } }, { rotulo: 'Exportar as regras (.md)', icone: 'download-outline', aoClicar: () => { location.href = '/api/regras/exportar'; } });
    } else if (id === 'configuracoes') {
      itens.push('-', ...areasConfig().filter(a => !a.pai).map(a => ({ rotulo: a.nome, icone: ICONES_CONFIG[a.chave] || 'cog-outline',
        aoClicar: () => { location.hash = '#configuracoes/' + a.chave; } })));
    }
    if (no) itens.push('-', ...opcoesDeGrupo(no, nome));
    return itens;
  }
  if (sub) {
    const chave = sub.dataset.sub;
    const nome = ($('.rotulo-nav', sub) || sub).textContent.trim();
    const href = sub.getAttribute('href');
    if (sub.closest('#submenu-chat')) {
      if (!/^\d+$/.test(chave)) return [{ titulo: nome }, ...opcoesDeLink(href, nome)];
      const conversa = { id: Number(chave), titulo: nome };
      return [{ titulo: 'Conversa' }, ...opcoesDeLink(href, nome), '-',
        { rotulo: 'Renomear', icone: 'pencil-outline', aoClicar: () => renomearConversaChat(conversa) },
        { rotulo: 'Apagar', icone: 'lixeira', perigo: true, aoClicar: () => apagarConversaPorIdChat(conversa) }];
    }
    if (sub.closest('#submenu-intimacoes')) {
      const configurado = S.listas[chave]?.navegador?.configurado;
      return [{ titulo: ROTULO_SIS[chave] || nome }, ...opcoesDeLink(href, ROTULO_SIS[chave] || nome), '-',
        { rotulo: 'Atualizar a lista', icone: 'refresh-circle', desativado: S.listas[chave] && !configurado,
          aoClicar: () => atualizarListas(chave) },
        { rotulo: configurado ? 'Configurar o acesso' : 'Cadastrar o acesso', icone: 'cog-outline',
          aoClicar: () => { location.hash = '#configuracoes/' + chave; } },
        { rotulo: 'Abrir o portal do tribunal', icone: 'open-in-new', aoClicar: () => window.open(SISTEMAS_INFO[chave]?.url, '_blank', 'noopener') }];
    }
    return [{ titulo: nome }, ...opcoesDeLink(href, nome)];
  }
  if (grupo) {
    const no = grupo.closest('[data-grupo-nav]');
    const t = TRIBUNAIS.find(x => x.chave === grupo.dataset.grupo);
    return [{ titulo: t?.nome || grupo.textContent.trim() }, ...opcoesDeGrupo(no, t?.nome || ''),
      ...(t ? ['-', ...t.sistemas.map(s => ({ rotulo: `Abrir ${SISTEMA_CURTO[s]}`, icone: 'arrow-right', aoClicar: () => { location.hash = `#intimacoes/${s}`; } })),
        { rotulo: 'Atualizar as listas', icone: 'refresh-circle', aoClicar: async () => { for (const s of t.sistemas) await atualizarListas(s); } }] : [])];
  }
  return [];
}

document.addEventListener('contextmenu', (e) => {
  const painel = e.target.closest?.('.painel-nav');
  if (!painel || e.shiftKey && e.button === 2) return;          // Shift + clique direito: o menu do navegador
  const itens = opcoesDoItemNav(e.target);
  const painelOp = opcoesDoPainel();
  abrirMenuContexto(e, [...itens, ...(itens.length && painelOp.length ? ['-'] : []), ...painelOp], 'Opções do menu');
});

// Alt + setas, como no Explorador: voltar, avançar e subir um nível (sem botões na barra; só o atalho).
document.addEventListener('keydown', (e) => {
  if (!e.altKey || e.ctrlKey || e.shiftKey || !S.eu) return;
  if (e.key === 'ArrowLeft') history.back();
  else if (e.key === 'ArrowRight') history.forward();
  else if (e.key === 'ArrowUp') {
    const pai = trilhaEndereco().filter(s => s.href).at(-2);
    if (pai) location.hash = pai.href;
  } else return;
  e.preventDefault();
});

// O caminho da página atual, do módulo à seção: "Intimações › TJPR › Projudi", "Intimações › Processo 0001…".
function trilhaEndereco() {
  let [p, area] = (location.hash || '#chat').slice(1).split('/');
  const pagina = p === 'processo' ? 'intimacoes' : Object.hasOwn(PAGINAS, p) ? p : 'chat';
  // Sem a seção no endereço, a página abre a última usada (o tribunal da mesa, a área das configurações).
  if (!area && pagina === p) area = { intimacoes: S.sistema, configuracoes: S.abaConfig }[p];
  const [nome, simbolo] = PAGINAS[pagina];
  const trilha = [{ nome, href: '#' + pagina, simbolo }];
  if (p === 'processo') {
    const numero = $('.proc-numero h1')?.textContent.trim();
    trilha.push({ nome: numero ? 'Processo ' + numero : 'Processo', href: location.hash, simbolo: 'file-document-edit-outline' });
  } else if (area && (SUBMENUS[pagina] || pagina === 'configuracoes')) {
    for (const sub of SUBMENUS[pagina]?.() || []) {
      if (sub.chave === area) { trilha.push({ nome: sub.nome, href: `#${pagina}/${sub.chave}` }); break; }
      const filho = sub.filhos?.find(f => f.chave === area);
      if (filho) { trilha.push({ nome: sub.nome }, { nome: filho.nome, href: `#${pagina}/${filho.chave}` }); break; }
    }
    if (pagina === 'configuracoes' && trilha.length === 1) {
      const a = areaConfig(area);
      const pai = a?.pai && areaConfig(a.pai);
      if (pai) trilha.push({ nome: pai.nome, href: `#configuracoes/${pai.chave}` });
      if (a) trilha.push({ nome: a.nome, href: `#configuracoes/${a.chave}` });
    }
  }
  return trilha;
}

function atualizarTituloGuia() {
  const atual = trilhaEndereco().at(-1);
  const guia = $('#titulo-guia');
  if (guia) guia.textContent = atual.nome;
}
let esperaTituloGuia = 0;
const agendarTituloGuia = () => { cancelAnimationFrame(esperaTituloGuia); esperaTituloGuia = requestAnimationFrame(atualizarTituloGuia); };
window.addEventListener('hashchange', agendarTituloGuia);

// A área que rola: só o conteúdo, como numa janela do Windows (o cabeçalho e o painel ficam parados).
const rolagem = () => $('#area-rolagem') || document.scrollingElement;

// O cabeçalho fica sobre o conteúdo (o painel de navegação ocupa a lateral esquerda inteira). No meio, #topo-pagina
// recebe os controles da página: no Chat, o título da conversa, renomear, nova conversa e apagar.
function cabecalho() {
  const navegar = (acao, rotulo, simbolo) =>
    `<button type="button" class="btn-barra" data-nav="${acao}" aria-label="${rotulo}" title="${rotulo}">${icone(simbolo)}</button>`;
  return `<header class="cabecalho-app"><div class="barra-cabecalho">
      <div class="botoes-navegacao">${navegar('painel', 'Mostrar ou ocultar o painel de navegação', 'menu')}</div>
      <div class="topo-pagina" id="topo-pagina"></div>
      <div class="usuario">${menuPerfil()}</div>
    </div></header>`;
}

// Os controles do cabeçalho são da página aberta: saem ao trocar de página.
function limparTopoPagina() {
  const topo = $('#topo-pagina');
  if (topo) topo.innerHTML = '';
}

function abrirControleTopo(botao, abrir) {
  botao.setAttribute('aria-expanded', String(abrir));
  document.getElementById(botao.getAttribute('aria-controls')).inert = !abrir;
}

function recolherTopo(focar = false) {
  const anterior = $('[data-menu-topo][aria-expanded=true]');
  if (!anterior) return;
  abrirControleTopo(anterior, false);
  if (focar) anterior.focus({ preventScroll: true });
}

// Com mouse, as listas do menu principal abrem ao passar o ponteiro, como nos portais dos tribunais.
const COM_PONTEIRO = matchMedia('(hover: hover) and (pointer: fine)');
let timerMenuNav = null;
let menuNavEscolhido = null;   // depois de escolher um item, a lista só reabre quando o ponteiro sair e voltar
document.addEventListener('mouseover', (e) => {
  const menu = COM_PONTEIRO.matches && e.target.closest?.('.menu-nav');
  if (!menu || menu === menuNavEscolhido) return;
  clearTimeout(timerMenuNav);
  const botao = $('[data-menu-topo]', menu);
  if (botao.getAttribute('aria-expanded') === 'true') return;
  recolherTopo();
  abrirControleTopo(botao, true);
});
document.addEventListener('mouseout', (e) => {
  const menu = COM_PONTEIRO.matches && e.target.closest?.('.menu-nav');
  if (!menu || menu.contains(e.relatedTarget)) return;
  menuNavEscolhido = null;
  clearTimeout(timerMenuNav);
  timerMenuNav = setTimeout(() => {
    const botao = $('[data-menu-topo]', menu);
    if (botao.getAttribute('aria-expanded') === 'true' && !$(':focus-visible', menu)) abrirControleTopo(botao, false);
  }, 250);
});

document.addEventListener('click', (e) => {
  const botao = e.target.closest('[data-menu-topo]');
  if (botao) {
    // O clique do mouse numa lista já aberta pelo ponteiro não a fecha; Enter e toque continuam alternando.
    const aberto = botao.getAttribute('aria-expanded') === 'true';
    if (aberto && e.detail > 0 && COM_PONTEIRO.matches && botao.closest('.menu-nav')) return;
    const abrir = !aberto;
    recolherTopo();
    if (abrir) abrirControleTopo(botao, true);
  } else if (!e.target.closest('.painel-menu') || e.target.closest('.painel-menu a, .painel-menu button:not([data-grupo])')) {
    if (e.detail > 0) menuNavEscolhido = e.target.closest('.menu-nav');
    recolherTopo();
  }
});
document.addEventListener('focusin', (e) => {
  const aberto = $('[data-menu-topo][aria-expanded=true]');
  if (aberto && !aberto.parentElement.contains(e.target)) recolherTopo();
});
document.addEventListener('keydown', (e) => {
  const menu = e.target.closest('.menu-topo');
  if (e.key === 'Escape' && $('[data-menu-topo][aria-expanded=true]')) {
    e.preventDefault();
    recolherTopo(true);
  } else if (menu && e.key === 'ArrowRight' && e.target.matches('[data-grupo]')) {
    e.preventDefault();
    $('.subpainel-menu a', e.target.parentElement)?.focus();          // entra nos subitens
  } else if (menu && e.key === 'ArrowLeft' && e.target.closest('.subpainel-menu')) {
    e.preventDefault();
    $('[data-grupo]', e.target.closest('.grupo-menu')).focus();        // volta ao item do tribunal
  } else if (menu && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) {
    e.preventDefault();
    const botao = $('[data-menu-topo]', menu);
    if (botao.getAttribute('aria-expanded') !== 'true') botao.click();
    // Só os itens à vista: os subitens de um tribunal entram na sequência enquanto ele está aberto.
    const itens = $$('.painel-menu a, .painel-menu button', menu).filter(el => el.getClientRects().length);
    const i = itens.indexOf(document.activeElement);
    const j = e.key === 'Home' ? 0 : e.key === 'End' || (i < 0 && e.key === 'ArrowUp') ? itens.length - 1
      : (i + (e.key === 'ArrowUp' ? -1 : 1) + itens.length) % itens.length;
    itens[j]?.focus();
  }
});

function rodape() {
  // Barra de status da sessão.
  return `<footer class="rodape barra-status"><div>
    <span>Viajud${S.versao ? ' ' + esc(S.versao) : ''}</span><span class="espaco"></span><span>Horários de Brasília</span>
  </div></footer>`;
}

function tituloPagina(titulo, descricao = '', acao = '') {
  return `<div class="titulo-pagina"><div><h1>${titulo}</h1>${descricao ? `<p>${descricao}</p>` : ''}</div>${acao}</div>`;
}

// Trecho clicável do caminho no título da página; o último trecho (a tela aberta) fica como texto.
const migalha = (nome, href) => `<a class="migalha" href="${esc(href)}">${esc(nome)}</a>`;

// O painel pode ser compartilhado por abas que consultam fontes diferentes (a fila).
function abas(id, rotulo, opcoes, ativa, painelComum = '') {
  return `<div class="abas" id="${id}" role="tablist" aria-label="${rotulo}">${opcoes.map(({ chave, nome, extra = '', atributo = '' }) =>
    `<button type="button" class="aba" role="tab" id="${id}-${chave}" data-aba="${chave}" ${atributo}
      aria-selected="${chave === ativa}" aria-controls="${painelComum || id + '-painel-' + chave}" tabindex="${chave === ativa ? 0 : -1}">${nome}${extra}</button>`).join('')}</div>`;
}

function selecionarAba(lista, botao) {
  const painelAtivo = botao.getAttribute('aria-controls');
  for (const tab of $$('[role=tab]', lista)) {
    const id = tab.getAttribute('aria-controls');
    const selecionado = tab === botao;
    tab.tabIndex = selecionado ? 0 : -1;
    tab.setAttribute('aria-selected', String(selecionado));
    document.getElementById(id).hidden = id !== painelAtivo;
  }
  document.getElementById(painelAtivo).setAttribute('aria-labelledby', botao.id);
}

function ligarAbas(lista, aoMudar) {
  const botoes = $$('[role=tab]', lista);
  const mudar = (botao) => {
    if (botao.getAttribute('aria-selected') === 'true') return;
    selecionarAba(lista, botao);
    aoMudar(botao.dataset.aba);
  };
  lista.onclick = (e) => {
    const botao = e.target.closest('[role=tab]');
    if (botao) mudar(botao);
  };
  lista.onkeydown = (e) => {
    const i = botoes.indexOf(e.target);
    const destinos = { ArrowLeft: (i + botoes.length - 1) % botoes.length, ArrowRight: (i + 1) % botoes.length, Home: 0, End: botoes.length - 1 };
    if (i < 0 || !Object.hasOwn(destinos, e.key)) return;
    e.preventDefault();
    const destino = botoes[destinos[e.key]];
    mudar(destino);
    destino.focus();
  };
  selecionarAba(lista, $('[aria-selected=true]', lista));
}

function ligarAtalhoConteudo() {
  $('.pular').onclick = (e) => {
    e.preventDefault();
    $('#principal').focus();
  };
}

// ------------------------------------------------------------------ entrada
async function iniciar() {
  let e;
  try {
    e = await GET('/api/estado-inicial');
  } catch (err) {
    $('#app').innerHTML = `<main class="carregando-inicial"><p>${esc(err.message)}</p><button class="btn" id="tentar-entrada">Tentar novamente</button></main>`;
    $('#tentar-entrada').onclick = iniciar;
    return;
  }
  S.versao = e.versao;
  // Na janela do app (Windows) esta rota existe; num navegador comum dá 404 e
  // os arquivos continuam sendo abertos e baixados por link, como sempre.
  S.desktop = await GET('/api/desktop', true).catch(() => null);
  if (!e.tem_usuario) return telaEntrada('setup');
  if (!e.usuario) return telaEntrada('login');
  S.eu = e.usuario;
  montarCasca();
  rota();
  if (typeof carregarRecentesChat === 'function') carregarRecentesChat();      // conversas recentes no menu
  pedirAtualizacaoAuto();          // app aberto, recarregado ou logo depois do login: a lista do tribunal em dia
}

// ------------------------------------------------------- atualização automática
// O servidor relê as listas de tempos em tempos (Configurações › Tribunais). A tela pede também uma leitura quando o
// app é aberto ou recarregado, quando a aba volta ao primeiro plano (ou a janela recebe o foco), quando a conexão volta
// e quando a página é fechada — assim a próxima abertura já encontra a lista em dia. O servidor não relê o que acabou
// de ser lido, espera o navegador terminar outro trabalho e nunca tenta com o login suspenso (agenda.pedir).
const INTERVALO_PEDIDO_MS = 60000;
let ultimoPedidoAuto = 0, ultimaVolta = 0, ocultoDesde = 0, semFocoDesde = 0;

function pedirAtualizacaoAuto(saindo = false) {
  if (!S.eu) return;
  const agora = Date.now();
  if (!saindo && agora - ultimoPedidoAuto < INTERVALO_PEDIDO_MS) return;
  ultimoPedidoAuto = agora;
  const op = { method: 'POST', credentials: 'same-origin', headers: { 'X-VIAJUD': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify({ automatico: true }) };
  if (saindo) {
    // keepalive: o pedido segue mesmo com a página fechando (o sendBeacon não leva o cabeçalho X-VIAJUD).
    try { fetch('/api/fila/atualizar', { ...op, keepalive: true }).catch(() => {}); } catch { /* página já fechada */ }
    return;
  }
  fetch('/api/fila/atualizar', op).then((r) => (r.ok ? r.json() : null)).then((r) => {
    if (r?.iniciados?.length) setTimeout(recarregarTelaAtual, 800);
  }).catch(() => { /* sem conexão: o evento "online" pede de novo */ });
}

// Os dados da tela aberta de novo (a lista de intimações), sem redesenhar o resto.
function recarregarTelaAtual() {
  if (!S.eu || document.hidden) return;
  if (S.pagina === 'intimacoes') carregarFila(true);
}

function voltouParaPagina() {
  if (!S.eu || Date.now() - ultimaVolta < 3000) return;      // foco e visibilidade chegam juntos
  ultimaVolta = Date.now();
  pedirAtualizacaoAuto();
  recarregarTelaAtual();
}

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState !== 'visible') { ocultoDesde = Date.now(); return; }
  if (Date.now() - ocultoDesde > 5000) voltouParaPagina();   // uma troca rápida de aba não relê nada
});
window.addEventListener('pageshow', (e) => { if (e.persisted) voltouParaPagina(); });  // botão Voltar do navegador
// A janela de volta depois de outro programa (no app do Windows, a aba não fica oculta).
window.addEventListener('blur', () => { semFocoDesde = Date.now(); });
window.addEventListener('focus', () => { if (semFocoDesde && Date.now() - semFocoDesde > 5000) voltouParaPagina(); });
window.addEventListener('online', voltouParaPagina);
window.addEventListener('pagehide', () => pedirAtualizacaoAuto(true));   // fechar, recarregar ou sair do app

function telaEntrada(modo) {
  S.eu = null;
  S.pagina = '';
  $$('dialog[open]').forEach(d => d.close());
  clearTimeout(S.timer);
  S.sel.clear();
  S.busca = '';
  S.filtro = 'todas';
  S.situacao = 'ciencia';
  S.paginaFila = 1;
  S.acoesAbertas = null;
  S.abaConfig = 'projudi';
  S.abaIA = null;
  S.itens = [];
  S.itensSistema = '';
  S.listas = {};
  S.rascunhos = {};
  S.processo = S.dadosProcesso = S.voltarPara = null;
  S.config = S.calc = null;
  const setup = modo === 'setup';
  const entrada = setup ? 'Primeiro acesso' : 'Acesso da equipe';
  document.title = entrada + ' · Viajud';
  $('#app').innerHTML = `<a class="pular" href="#principal">Pular para o conteúdo</a>
    <div class="entrada-layout">
      <div class="entrada-principal">
        <header class="cab-acesso"><span>${icone('lock-outline')}${entrada}</span></header>
        <main class="entrada-centro" id="principal" tabindex="-1">
          <div class="entrada-identidade" aria-label="Viajud">${monograma()}
            <strong>Viajud</strong></div>
          <section class="entrada-form" aria-labelledby="titulo-login"><h1 id="titulo-login">${setup ? 'Primeiro acesso' : 'Entrar no sistema'}</h1>
            <p>${setup ? 'Crie a conta de administrador para cadastrar sua equipe.' : 'Use o usuário e a senha que o escritório cadastrou para você.'}</p>
            <form id="form-entrada" class="grade">
              ${setup ? '<label class="campo"><span>Nome</span><input type="text" name="nome" autocomplete="name" required></label>' : ''}
              <label class="campo"><span>Usuário</span><input type="text" name="login" autocomplete="username" required></label>
              ${campoSenha({ id: 'senha-entrada', nome: 'senha', rotulo: 'Senha', autocomplete: setup ? 'new-password' : 'current-password',
                minimo: setup ? 6 : 0, ajuda: setup ? 'Mínimo de 6 caracteres.' : '' })}
              <p class="alerta erro" id="erro-entrada" role="alert" hidden></p>
              <div class="acoes-entrada"><button class="btn primario" type="submit">${setup ? 'Criar e entrar' : 'Entrar'}${icone('arrow-right')}</button></div>
            </form>
          </section>
        </main>
        <footer class="versao-entrada">Viajud${S.versao ? ' v' + esc(S.versao) : ''}</footer>
      </div>
      <aside class="portais" id="portais-entrada" aria-labelledby="titulo-portais">
        <h2 id="titulo-portais">Portais dos tribunais</h2>
        ${MESAS.map(s => `<a href="${SISTEMAS_INFO[s].url}" target="_blank" rel="noopener noreferrer">
          ${icone('bank-outline')}<span><strong>${SISTEMA_CURTO[s] === 'Projudi' ? 'Projudi' : 'eproc'}</strong><small>${
            SISTEMAS_INFO[s].tribunal} · 1º grau</small></span>${icone('open-in-new')}</a>`).join('')}
      </aside>
    </div>`;
  ligarAtalhoConteudo();
  const form = $('#form-entrada');
  if (!TELA_ESTREITA.matches) $('input', form).focus({ preventScroll: true });
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const botao = $('button[type=submit]', form);
    if (botao.disabled) return;
    const erro = $('#erro-entrada');
    erro.hidden = true;
    botao.disabled = true;
    try {
      await POST(setup ? '/api/setup' : '/api/login', Object.fromEntries(new FormData(form)));
      await iniciar();
    } catch (e) {
      erro.textContent = e.message;
      erro.hidden = false;
    } finally { botao.disabled = false; }
  });
}

function montarCasca() {
  const recolhido = localStorage.getItem('viajud_nav_recolhido') ? ' painel-recolhido' : '';
  $('#app').innerHTML = `<a class="pular" href="#principal">Pular para o conteúdo</a><div class="corpo-janela${recolhido}">
      <nav class="painel-nav nav" aria-label="Menu principal">${painelNavegacao()}</nav>
      <div class="coluna-app">${cabecalho()}
        <div class="area-rolagem" id="area-rolagem"><div class="area-trabalho largura">
          <main class="principal" id="principal" tabindex="-1"></main></div></div>${rodape()}
      </div>
    </div>`;
  ligarAtalhoConteudo();
  // O título da janela acompanha a página (o número do processo só chega depois de carregar).
  new MutationObserver(agendarTituloGuia).observe($('#principal'), { childList: true, subtree: true });
  agendarTituloGuia();
  // No cabeçalho (e não no botão), para continuar valendo quando o menu do usuário é redesenhado.
  $('.cabecalho-app').addEventListener('click', async (e) => {
    if (!e.target.closest('#sair')) return;
    try {
      await POST('/api/logout');
      telaEntrada('login');
    } catch (err) { falha(err); }
  });
}

function marcarModulo(id) {
  $$('.nav [data-p]').forEach((a) => {
    if (a.dataset.p === id) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  marcarSubmenus();
  // O painel expande só o módulo ativo; os demais recolhem.
  $$('.painel-nav > [data-grupo-nav]').forEach(no => alternarGrupoNav(no, no.dataset.grupoNav === id));
}

// Destaca, nas listas suspensas, a seção que está na tela.
function marcarSubmenus() {
  // Numa área filha (um tribunal), quem fica destacado no menu é a área mãe (Tribunais).
  const config = S.pagina === 'configuracoes' && (areaConfig(S.abaConfig)?.pai || S.abaConfig);
  const atual = { intimacoes: S.pagina === 'intimacoes' && S.sistema, configuracoes: config,
    chat: S.pagina === 'chat' && (S.chatArea || 'nova') };
  for (const [id, chave] of Object.entries(atual)) {
    $$(`#submenu-${id} [data-sub]`).forEach((a) => {
      if (a.dataset.sub === chave) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    });
    // O tribunal fica destacado quando um dos seus sistemas está na tela.
    // E só esse tribunal fica expandido: ao ir para outro item, o grupo anterior recolhe.
    $$(`#submenu-${id} .grupo-menu`).forEach((g) => {
      const atual = !!$('[aria-current=page]', g);
      g.classList.toggle('atual', atual);
      // Em Intimações os tribunais ficam abertos (só abre o atual, sem recolher os outros).
      if (id !== 'intimacoes' || atual) alternarGrupoNav(g, id === 'intimacoes' || atual);
    });
  }
}

function rota() {
  fecharMenuAcoes();
  $$('dialog[open]').forEach(d => d.close());
  // Sem endereço (ao abrir o app ou depois do login), a página inicial é o Chat.
  const [p, areaPedida, extra] = (location.hash || '#chat').slice(1).split('/');
  const area = p === 'configuracoes' && !areasConfig().some(a => a.chave === areaPedida) ? 'tribunais' : areaPedida;
  const anterior = S.pagina;
  if (anterior === 'intimacoes') S.rolagemFila = rolagem().scrollTop;
  clearTimeout(S.timer);
  recolherTopo();
  if (p === 'processo' && /^\d+$/.test(area || '')) {
    const id = Number(area);
    if (anterior === 'processo' && S.processo === id && $('#pagina-processo')) {
      // Mesmo processo: só troca a aba, sem recarregar a peça.
      if (Object.hasOwn(ABAS_PROCESSO, extra || '')) mudarAbaProcesso(extra);
      agendarProcesso();
      return;
    }
    fecharVisualizadores();
    limparTopoPagina();
    S.pagina = 'processo';
    marcarModulo('intimacoes');
    document.title = 'Processo · Viajud';
    $('#principal').focus({ preventScroll: true });
    rolagem().scrollTo(0, 0);
    paginaProcesso(id, extra);
    return;
  }
  // Chat: trocar de conversa pelo menu não redesenha a página (a resposta em andamento continua).
  if (p === 'chat' || !Object.hasOwn(PAGINAS, p)) S.chatArea = (p === 'chat' && area) || 'nova';
  if (p === 'chat' && anterior === 'chat' && $('#pagina-chat') && area !== 'todas') {
    rotaChat(area);
    marcarSubmenus();
    return;
  }
  limparTopoPagina();
  // Troca de seção na mesma página: não redesenha a tela, para manter pesquisa, filtros e campos ainda não salvos.
  if (p === 'intimacoes' && Object.hasOwn(NOME_SIS, area || '')) {
    if (anterior === 'intimacoes' && $('#tbody')) {
      if (area !== S.sistema) mudarSistema(area);
      else agendar();
      marcarSubmenus();
      return;
    }
    escolherSistema(area);
  }
  if (p === 'configuracoes' && areasConfig().some(a => a.chave === area)) {
    const provedor = Object.hasOwn(NOMES_IA, extra || '') ? extra : null;
    if (anterior === 'configuracoes' && $('#cfg [data-area]') && !(area === 'ia' && provedor && provedor !== S.abaIA)) {
      const mudou = area !== S.abaConfig;
      mostrarAreaConfig(area);
      // Do cartão de um tribunal (ou do "Voltar aos tribunais"): o elemento clicado some com a troca de área,
      // então o foco vai para a área que abriu, e a tela volta ao topo.
      if (mudou && (areaConfig(area).pai || area === 'tribunais')) {
        $('#cfg-' + area)?.focus({ preventScroll: true });
        rolagem().scrollTo(0, 0);
      }
      return;
    }
    S.abaConfig = area;
    if (area === 'ia') S.abaIA = provedor;
  }
  fecharVisualizadores();
  S.pagina = Object.hasOwn(PAGINAS, p) ? p : 'chat';
  S.processo = S.dadosProcesso = null;
  const [nome, , abrir] = PAGINAS[S.pagina];
  marcarModulo(S.pagina);
  document.title = nome + ' · Viajud';
  $('#principal').focus({ preventScroll: true });
  if (!(S.pagina === 'intimacoes' && anterior === 'processo')) rolagem().scrollTo(0, 0);
  abrir();
}
window.addEventListener('hashchange', () => { if (S.eu) rota(); });

// ================================================================ INTIMAÇÕES
function prazoDe(it, sistema = S.sistema) {
  return sistema === 'projudi' ? dataBR(it.final_prazo) || dataBR(it.ultimo_dia_ciencia) : dataBR(it.final_prazo);
}
function principal(item, its = item.intimacoes || []) {
  if (!its.length) return {};
  return [...its].sort((a, b) => (prazoDe(a, item.sistema) || 9e15) - (prazoDe(b, item.sistema) || 9e15))[0];
}
function dataPrazo(valor, destacar) {
  const data = soData(valor);
  if (!data) return '<span class="fraco">—</span>';
  const dias = destacar ? diasAte(dataBR(data)) : null;
  if (dias === null || dias > 2) return esc(data);
  const indicacao = dias < 0 ? 'Vencido' : ['Hoje', 'Amanhã', 'Em 2 dias'][dias];
  return `<span class="${dias < 0 ? 'vencido' : 'urgente'}">${esc(data)}<small class="indicacao-prazo">${indicacao}</small></span>`;
}
// Situação da intimação com os nomes do próprio tribunal. Projudi (Mesa do Advogado): aguardando ciência ou aguardando
// cumprimento (já aberta); se o próprio sistema abriu a intimação e o protocolo não terminou, o prazo já corre, mesmo
// antes de a lista ser relida. eproc (Painel do Advogado): pendentes de citação/intimação ou com prazo em aberto; as
// gravadas antes da leitura das pendentes vieram todas da lista de prazo em aberto.
const SITUACOES = porSistema(x => x.software === 'projudi'
  ? [['ciencia', 'Aguardando ciência'], ['cumprimento', 'Aguardando cumprimento']]
  : [['ciencia', 'Pendentes de citação/intimação'], ['cumprimento', 'Com prazo em aberto']]);
// Em "Todas", os nomes comuns aos dois sistemas.
SITUACOES[TODAS] = [['ciencia', 'Aguardando abertura'], ['cumprimento', 'Aguardando cumprimento']];
function situacaoDe(it, i) {
  if (ehEproc(i?.sistema || S.sistema)) return it.situacao === 'ciencia' ? 'ciencia' : 'cumprimento';
  return it.situacao === 'cumprimento' || i?.prazo_correndo ? 'cumprimento' : 'ciencia';
}
function naSituacao(i, situacao = S.situacao) {
  const its = i.intimacoes || [];
  if (!its.length && ehEproc(i.sistema)) return true;
  return its.length ? its.some((it) => situacaoDe(it, i) === situacao) : situacaoDe({}, i) === situacao;
}
// Uma linha por intimação na situação escolhida: num processo com várias, cada uma aparece na lista, com o próprio
// prazo e a própria renúncia. `k` é a posição da intimação no processo (a mesma de `renuncia_atos`).
function linhasDoProcesso(i, situacao = S.situacao) {
  const its = i.intimacoes || [];
  if (!its.length) return [{ i, it: {}, k: -1, chave: `${i.id}` }];
  const daSituacao = its.map((it, k) => k).filter((k) => situacaoDe(its[k], i) === situacao);
  return (daSituacao.length ? daSituacao : its.map((_, k) => k)).map((k) => ({ i, it: its[k], k, chave: `${i.id}-${k}` }));
}
function contarIntimacoes(processos, situacao = S.situacao) {
  return processos.reduce((n, i) => n + linhasDoProcesso(i, situacao).length, 0);
}
// Intimações do mesmo processo com o começo igual (ex.: três alvarás expedidos no mesmo dia): a linha compacta corta o
// texto e as três pareceriam iguais. Devolve o trecho que distingue esta intimação das demais (ex.: "Nº Alvará: 7244382026").
function trechoDistintivo(i, it) {
  const textos = (i.intimacoes || []).map((x) => String(x.evento || ''));
  const proprio = String(it.evento || '');
  if (textos.length < 2 || new Set(textos).size < 2) return '';
  let n = 0;
  while (textos.every((t) => t[n] !== undefined && t[n] === proprio[n])) n++;
  n = proprio.lastIndexOf(' ', n) + 1;                     // volta ao início da palavra
  const rotulo = proprio.slice(0, n).match(/(?:\S+\s)?\S+:\s*$/);   // e ao rótulo do número ("Nº Alvará:")
  if (rotulo) n -= rotulo[0].length;
  if (n < 15) return '';
  return proprio.slice(n).replace(/^[\s.,;:–-]+/, '').trim();
}
const atoDaLinha = (l) => (l.i.sistema === 'projudi' && l.k >= 0 ? l.i.renuncia_atos?.[l.k] || null : undefined);
function opcoesSituacao(sistema) {
  return `<legend>Situação</legend>${SITUACOES[sistema].map(([id, nome]) =>
    `<label class="opcao-situacao"><input type="radio" name="situacao" value="${id}" ${S.situacao === id ? 'checked' : ''}>${nome}<b data-qtd-situacao="${id}"></b></label>`).join('')}`;
}
function selecionavel(i) {
  return !i.somente_lista && !ANDAMENTO.has(i.status) && (!i.bloqueado_por || i.bloqueado_por === S.eu.id);
}
// Mensagens de progresso chegam com o sistema e o número na frente; na linha do próprio processo, isso sobra.
const limparProgresso = (t) => String(t || '').replace(/^(?:Projudi|eproc)(?: \([^)]*\))?(?: [\d.-]+)?: */, '');
const temPeca = (i) => (i.arquivos || []).some(a => a.tipo === 'peca_pdf' || a.tipo === 'peca_docx');

// Símbolos do sprite de ícones do aplicativo (desenhos Lucide; os cadeados são o lock e o lock-open).
const ACOES_PROCESSO = {
  gerar: 'file-document-edit-outline', analisar: 'text-box-search-outline', coletar: 'file-document-plus-outline',
  protocolar: 'file-sign', renunciar: 'calendar-remove-outline', zip: 'download-outline', copiar: 'content-copy',
  reservar: 'cadeado-aberto', liberar: 'cadeado-fechado', assumir: 'cadeado-fechado', cancelar: 'stop-circle-outline',
  conferir: 'clipboard-check-outline',
  ver: 'eye-outline',
};
const ACOES_CADEADO = new Set(['reservar', 'liberar', 'assumir']);

function podeProtocolar(i) {
  return selecionavel(i) && i.status === 'concluido' && i.analise_atual &&
    !(ehEproc(i.sistema) && i.tem_protocolo_incerto) &&
    (i.presente || i.ciencia_protocolo) && !i.protocolo && (!i.estado_protocolo || i.estado_protocolo === 'falhou') &&
    (!i.estado_renuncia || i.estado_renuncia === 'falhou') && !i.recibos_renuncia?.length && !i.renuncia_na_versao &&
    i.arquivos.some(a => a.tipo === 'peca_pdf');
}

// Próximo passo do processo (botão em destaque), cadeado de reserva e demais ações (menu).
// Serve à linha da mesa e à página do processo.
// `ato`: a renúncia da intimação da linha (a lista tem uma linha por intimação). Na página do processo com uma só
// intimação, o botão em destaque a renuncia; com várias, leva à aba Intimações, onde cada uma tem o próprio botão.
function acoesDoProcesso(i, naPagina = false, ato = undefined) {
  if (i.somente_lista) return { destaque: null, outras: [], cadeado: null };
  const livre = selecionavel(i);
  const estado = estadoDoProcesso(i, ato);
  const disponiveis = (i.renuncia_atos || []).filter((a) => a.pode);
  const varias = (i.intimacoes || []).length > 1;
  const alvoRenuncia = ato !== undefined ? (ato?.pode ? ato : null) : !varias && disponiveis.length === 1 ? disponiveis[0] : null;
  const renunciaPelaAba = naPagina && ato === undefined && varias && disponiveis.length > 0;
  // eproc: uma renúncia encerra todos os prazos do processo (evento "Renúncia ao Prazo").
  const renunciaEproc = ehEproc(i.sistema) && i.renuncia_eproc?.pode;
  const textoRenunciaEproc = varias ? 'Renunciar prazos' : 'Renunciar prazo';
  const podeCancelar = ANDAMENTO.has(i.status) && i.status !== 'protocolando' && (i.bloqueado_por === S.eu.id || S.eu.admin);
  const autosNovos = !i.versao && i.tem_coleta;
  const protocolo = ehEproc(i.sistema) ? 'Protocolar no eproc' : 'Assinar e protocolar no Projudi';
  let destaque = null;
  if (i.tem_protocolo_incerto) {
    const texto = ehEproc(i.sistema) && i.renuncia_eproc?.atual && i.estado_protocolo === 'incerto' ? 'Conferir renúncia' : 'Conferir protocolo';
    destaque = { acao: 'conferir', texto, link: `#processo/${i.id}/intimacoes` };
  }
  else if (i.tem_renuncia_incerta) destaque = { acao: 'conferir', texto: 'Conferir renúncia', link: `#processo/${i.id}/intimacoes` };
  else if (podeCancelar) destaque = { acao: 'cancelar', texto: 'Cancelar' };
  else if (podeProtocolar(i)) destaque = { acao: 'protocolar', texto: naPagina ? protocolo : 'Protocolar', rotulo: protocolo };
  else if (livre && alvoRenuncia) destaque = { acao: 'renunciar', texto: 'Renunciar prazo', chave: alvoRenuncia.chave };
  else if (livre && renunciaEproc) destaque = { acao: 'renunciar', texto: textoRenunciaEproc, rotulo: `${textoRenunciaEproc} no eproc` };
  else if (livre && renunciaPelaAba) {
    destaque = { acao: 'renunciar', texto: disponiveis.length > 1 ? 'Renunciar prazos' : 'Renunciar prazo', rotulo: 'Escolher na aba Intimações o prazo a renunciar' };
  }
  else if (livre && autosNovos) destaque = { acao: 'analisar', texto: 'Gerar peça', rotulo: 'Gerar a peça com os autos já baixados' };
  else if (livre && (!i.versao || ['nova', 'erro', 'cancelado'].includes(estado))) {
    destaque = { acao: 'gerar', texto: i.versao ? 'Gerar de novo' : 'Gerar peça', rotulo: i.versao ? 'Baixar os autos e gerar a peça de novo' : 'Baixar os autos e gerar a peça' };
  } else if (!naPagina && temPeca(i)) destaque = { acao: 'ver', texto: 'Ver peça', link: `#processo/${i.id}/peca` };
  const outras = [];
  const incluir = (acao, rotulo, extra = {}) => { if (destaque?.acao !== acao) outras.push({ acao, rotulo, ...extra }); };
  if (destaque?.link && destaque.acao === 'conferir' && naPagina) destaque.link = '';
  if (livre) {
    incluir('gerar', i.versao ? 'Gerar de novo, baixando os autos' : 'Baixar os autos e gerar a peça');
    if (i.tem_coleta) incluir('analisar', i.versao ? 'Gerar de novo com os autos já baixados' : 'Gerar a peça com os autos já baixados');
    incluir('coletar', 'Só baixar os autos');
    if (podeProtocolar(i)) incluir('protocolar', protocolo);
    if (alvoRenuncia) incluir('renunciar', 'Renunciar prazo', { chave: alvoRenuncia.chave });
    if (renunciaPelaAba) incluir('renunciar', 'Escolher o prazo a renunciar');
    if (renunciaEproc) incluir('renunciar', `${textoRenunciaEproc} no eproc`);
  }
  if (!naPagina && i.arquivos.length) incluir('zip', 'Baixar arquivos (ZIP)');
  if (!naPagina && i.resumo?.tem_mensagem_cliente) incluir('copiar', 'Copiar mensagem para o cliente');
  let cadeado = null;
  if (!ANDAMENTO.has(i.status)) {
    if (!i.bloqueado_por) cadeado = { acao: 'reservar', rotulo: 'Reservar para mim', responsavel: null };
    else if (i.bloqueado_por === S.eu.id) cadeado = { acao: 'liberar', rotulo: 'Liberar para a equipe', responsavel: i.bloqueado_por };
    else if (S.eu.admin) incluir('assumir', 'Assumir o processo', { responsavel: i.bloqueado_por });
  }
  if (podeCancelar) incluir('cancelar', 'Cancelar o processamento');
  return { destaque, outras, cadeado };
}

// Cadeado só com o ícone: aberto quando o processo está livre (reserva para a pessoa), fechado quando está com ela
// (libera para a equipe). O texto da ação fica na dica e no nome acessível.
function botaoCadeado(i, c) {
  if (!c) return '';
  return `<button type="button" class="btn peq fantasma cadeado" data-cadeado data-acao="${c.acao}" data-id="${i.id}"
    data-responsavel="${c.responsavel ?? ''}" title="${c.rotulo}" aria-label="${c.rotulo} · ${esc(i.numero)}">${icone(ACOES_PROCESSO[c.acao])}</button>`;
}

function botaoAcao(i, a, { menu = false, grande = false } = {}) {
  const dados = `data-acao="${a.acao}" data-id="${i.id}"${a.chave ? ` data-chave="${a.chave}"` : ''}${ACOES_CADEADO.has(a.acao) ? ` data-responsavel="${a.responsavel ?? ''}"` : ''}`;
  if (menu) return itemMenu(ACOES_PROCESSO[a.acao], a.rotulo || a.texto, dados, { perigo: a.acao === 'cancelar', alvo: esc(i.numero) });
  const rotulo = esc(a.rotulo || a.texto);
  const classe = `btn ${grande ? 'primario' : 'peq acao-principal'}${a.acao === 'cancelar' ? ' perigo' : ''}`;
  if (a.link) return `<a class="${classe}" href="${a.link}" title="${rotulo}">${icone(ACOES_PROCESSO[a.acao])}${esc(a.texto)}</a>`;
  return `<button type="button" class="${classe}" ${dados} title="${rotulo}" aria-label="${rotulo} · ${esc(i.numero)}">${icone(ACOES_PROCESSO[a.acao])}${esc(a.texto)}</button>`;
}

function menuAcoes(i, outras, chave = i.id) {
  return menuMais(chave, `do processo ${esc(i.numero)}`, outras.map(a => botaoAcao(i, a, { menu: true })));
}

const FILTROS = [
  ['todas', 'Todas', () => true],
  ['novas', 'Novas', (i) => i.status === 'nova' || i.nova_intimacao],
  ['andamento', 'Em andamento', (i) => ANDAMENTO.has(estadoDoProcesso(i)) || estadoDoProcesso(i) === 'renunciando'],
  ['prontas', 'Peça pronta', (i) => estadoDoProcesso(i) === 'concluido'],
  ['sem_peca', 'Sem peça', (i) => ['sem_peca', 'coletado'].includes(estadoDoProcesso(i))],
  ['conferir', 'A conferir', (i) => i.prazo_correndo || i.tem_protocolo_incerto || i.tem_renuncia_incerta || ['incerto', 'renuncia_incerta', 'renuncia_parcial'].includes(estadoDoProcesso(i))],
  ['erro', 'Com erro', (i) => ['erro', 'cancelado', 'falhou', 'renuncia_falhou'].includes(estadoDoProcesso(i))],
  ['minhas', 'Comigo', (i) => i.bloqueado_por === S.eu.id],
];
// Ordem por situação: primeiro o que pede conferência ou deu erro, depois o que falta fazer e por fim o que já foi resolvido.
const ORDEM_SITUACAO = ['incerto', 'renuncia_incerta', 'renuncia_parcial', 'erro', 'falhou', 'renuncia_falhou', 'nova',
  'concluido', 'coletado', 'sem_peca', 'cancelado', 'na_fila', 'coletando', 'analisando', 'calculando', 'corrigindo', 'gerando',
  'protocolando', 'renunciando', 'cumprido', 'protocolado', 'renunciado'];

function itensVisiveis() {
  const f = (FILTROS.find((x) => x[0] === S.filtro) || FILTROS[0])[2];
  const normalizar = (s) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  const q = normalizar(S.busca.trim());
  let lista = S.itens.filter((i) => naSituacao(i) && f(i));
  if (q) {
    lista = lista.filter((i) => {
      const txt = [i.numero, i.numero.replace(/\D/g, ''), i.bloqueado_nome, i.resumo && i.resumo.providencia,
        i.resumo && i.resumo.cliente, ...(i.intimacoes || []).map((x) => Object.values(x).flat().join(' '))].join(' ');
      return normalizar(txt).includes(q);
    });
  }
  const linhas = lista.flatMap((i) => linhasDoProcesso(i));
  const prazo = (l) => prazoDe(l.it, l.i.sistema)?.getTime() ?? Infinity;
  const posicao = (l) => { const k = ORDEM_SITUACAO.indexOf(estadoDoProcesso(l.i, atoDaLinha(l))); return k < 0 ? ORDEM_SITUACAO.length : k; };
  const comparar = {
    prazo: (a, b) => prazo(a) - prazo(b),
    processo: (a, b) => a.i.numero.localeCompare(b.i.numero),
    situacao: (a, b) => posicao(a) - posicao(b) || prazo(a) - prazo(b),
  }[S.ordem] || (() => 0);
  return linhas.sort((a, b) => comparar(a, b) || a.i.id - b.i.id || a.k - b.k);
}

// O sistema judicial é escolhido na lista suspensa "Intimações" do menu principal.
function escolherSistema(sistema) {
  S.sistema = sistema;
  localStorage.setItem('viajud_sistema', sistema);
}

function mudarSistema(sistema) {
  escolherSistema(sistema);
  $('#secao-mesa').textContent = ROTULO_SIS[sistema];
  $('#situacao-lista').innerHTML = opcoesSituacao(sistema);
  $('#painel-fila').setAttribute('aria-label', 'Intimações · ' + ROTULO_SIS[sistema]);
  recarregarMesa();
}

function recarregarMesa() {
  S.sel.clear();
  S.acoesAbertas = null;
  S.itens = [];
  S.paginaFila = 1;
  carregarFila();
}

function paginaIntimacoes() {
  $('#principal').innerHTML = `<div class="titulo-pagina titulo-mesa"><div><h1>${migalha('Intimações', '#intimacoes')}<span class="secao-titulo" id="secao-mesa">${esc(ROTULO_SIS[S.sistema])}</span></h1>
      <div class="estado-lista" id="estado-lista" role="status"></div></div>
      <button class="btn primario" id="btn-atualizar">${icone('refresh-circle')}<span>Atualizar<span class="sufixo-atualizar"> lista</span></span></button></div>
    <div class="painel-abas mesa" id="painel-fila" role="region" aria-label="Intimações · ${ROTULO_SIS[S.sistema]}">
      <fieldset class="situacao-lista" id="situacao-lista">${opcoesSituacao(S.sistema)}</fieldset>
      <div class="filtros" role="search" aria-label="Pesquisa e filtros">
        <label class="busca-campo">${icone('magnify')}<input type="search" id="busca" aria-label="Pesquisar processo"
          placeholder="Pesquisar por número, parte, intimação ou responsável" value="${esc(S.busca)}"></label>
        <label class="campo-filtro"><span>Ordenar por</span><select id="ordem">
          <option value="prazo">Prazo</option><option value="situacao">Situação</option><option value="processo">Número do processo</option></select></label>
      </div>
      <div class="linha-situacao"><div class="chips" id="chips" role="group" aria-label="Filtrar por situação">${FILTROS.map(([id, nome]) =>
        `<button type="button" class="chip" data-f="${id}">${nome}<b></b></button>`).join('')}</div>
        <button type="button" class="link limpar" id="limpar-filtros">Limpar filtros</button>
        <span class="qtd-fila" id="qtd-fila" role="status"></span></div>
      <div class="barra-sel" id="barra-sel" hidden></div>
      <div class="tabela-wrap"><table class="tabela fila" aria-label="Processos com intimação"><thead id="thead"></thead><tbody id="tbody"></tbody></table>
        <div class="vazio" id="vazio" hidden></div></div>
      <div class="paginador" hidden><label for="por-pagina">Por página</label><select id="por-pagina">
          <option value="0">Todos</option><option>25</option><option>50</option><option>100</option></select>
        <button class="btn-icone" id="pag-anterior" aria-label="Página anterior" title="Página anterior">${icone('chevron-left')}</button>
        <button class="btn-icone" id="pag-seguinte" aria-label="Próxima página" title="Próxima página">${icone('chevron-right')}</button></div>
    </div>`;
  $('#ordem').value = S.ordem;
  $('#por-pagina').value = String(S.porPagina);
  $('#busca').oninput = (e) => { S.busca = e.target.value; S.paginaFila = 1; renderFila(); };
  $('#ordem').onchange = (e) => { S.ordem = e.target.value; S.paginaFila = 1; renderFila(); };
  $('#situacao-lista').onchange = (e) => {
    S.situacao = e.target.value;
    S.paginaFila = 1;
    S.sel.clear();
    renderFila();
  };
  $('#por-pagina').onchange = (e) => { S.porPagina = Number(e.target.value); S.paginaFila = 1; renderFila(); };
  $('#pag-anterior').onclick = () => { S.paginaFila--; renderFila(); };
  $('#pag-seguinte').onclick = () => { S.paginaFila++; renderFila(); };
  $('#chips').onclick = (e) => {
    const b = e.target.closest('[data-f]');
    if (b) { S.filtro = b.dataset.f; S.paginaFila = 1; renderFila(); }
  };
  $('#limpar-filtros').onclick = () => {
    S.busca = $('#busca').value = '';
    S.ordem = $('#ordem').value = 'prazo';
    S.filtro = 'todas';
    S.paginaFila = 1;
    renderFila();
    $('#busca').focus();
  };
  $('#btn-atualizar').onclick = atualizarListas;
  $('#estado-lista').onclick = (e) => {
    if (e.target.closest('[data-recarregar]')) carregarFila();
  };
  $('#tbody').addEventListener('click', cliqueTabela);
  $('#tbody').addEventListener('auxclick', (e) => {
    const tr = e.target.closest('tr[data-id]');
    if (e.button === 1 && tr && !e.target.closest('a, button, input')) abrirProcesso(Number(tr.dataset.id), e);
  });
  $('#tbody').addEventListener('keydown', tecladoMenuAcoes);
  $('#thead').addEventListener('change', (e) => {
    if (e.target.id !== 'sel-todos') return;
    const vis = itensDaPagina(itensVisiveis()).map((l) => l.i).filter(selecionavel);
    if (e.target.checked) vis.forEach((i) => S.sel.add(i.id));
    else vis.forEach((i) => S.sel.delete(i.id));
    renderFila();
  });
  $('#barra-sel').addEventListener('click', acaoLote);
  // Volta do processo: mostra a lista já carregada na mesma posição e atualiza em segundo plano.
  const voltar = S.voltarPara;
  S.voltarPara = null;
  const aproveitar = S.itens.length > 0 && S.itensSistema === S.sistema;
  if (!aproveitar) S.itens = [];
  renderFila();
  if (voltar && aproveitar) {
    rolagem().scrollTo(0, S.rolagemFila);
    focoNaLinha(voltar, 'a.numero-processo');
  }
  carregarFila(aproveitar);
}

function itensDaPagina(lista) {
  if (!S.porPagina) return lista;
  S.paginaFila = Math.min(Math.max(1, S.paginaFila), Math.max(1, Math.ceil(lista.length / S.porPagina)));
  const inicio = (S.paginaFila - 1) * S.porPagina;
  return lista.slice(inicio, inicio + S.porPagina);
}

let consultaFila = 0;
async function carregarFila(silencioso = false) {
  if (!S.eu || S.pagina !== 'intimacoes') return;
  const consulta = ++consultaFila;
  if (!silencioso) {
    S.carregandoFila = true;
    S.erroFila = '';
    renderFila();
  }
  try {
    const sistema = S.sistema;
    const r = await GET(`/api/fila?sistema=${sistema}`, silencioso);
    if (consulta !== consultaFila || S.pagina !== 'intimacoes') return;
    S.itens = r.itens;
    S.itensSistema = sistema;
    S.listas = r.listas;
    S.erroFila = '';
    const ids = new Set(S.itens.filter(selecionavel).map((i) => i.id));
    [...S.sel].forEach((id) => { if (!ids.has(id)) S.sel.delete(id); });
  } catch (e) {
    if (consulta === consultaFila) S.erroFila = e.message;
  } finally {
    if (consulta === consultaFila && S.eu && S.pagina === 'intimacoes') {
      S.carregandoFila = false;
      renderFila();
      agendar();
    }
  }
}

function agendar() {
  clearTimeout(S.timer);
  if (S.pagina !== 'intimacoes') return;
  const rapido = S.itens.some((i) => ANDAMENTO.has(i.status)) ||
    SISTEMAS.some((s) => S.listas[s] && S.listas[s].atualizando);
  S.timer = setTimeout(async () => {
    if (!document.hidden && S.eu) await carregarFila(true);
    else agendar();
  }, rapido ? 2500 : 20000);
}

// Em "Todas", os sistemas com o acesso cadastrado (os outros não têm lista para atualizar).
const sistemasConectados = () => SISTEMAS.filter(s => S.listas[s]?.navegador?.configurado);

async function atualizarListas(sistema = S.sistema) {
  try {
    if (sistema === TODAS) {
      const alvos = sistemasConectados();
      if (!alvos.length) { aviso('Nenhum tribunal conectado. Cadastre o acesso em Configurações › Tribunais.'); return; }
      const r = await POST('/api/fila/atualizar', { sistemas: alvos });
      aviso(r.iniciados.length ? `Atualizando ${r.iniciados.length === 1 ? 'a lista do ' + ROTULO_SIS[r.iniciados[0]]
        : r.iniciados.length + ' listas'}…` : 'As listas já estão sendo atualizadas.');
    } else {
      const r = await POST('/api/fila/atualizar', { sistemas: origensDaMesa(sistema) });
      if (r.iniciados.length) aviso(`Atualizando a lista do ${NOME_SIS[sistema]}…`);
      else aviso('A lista já está sendo atualizada.');
    }
    if (S.pagina === 'intimacoes') setTimeout(() => carregarFila(true), 800);
  } catch (e) { falha(e); }
}

// Estado das listas em "Todas": uma linha só, com o que está em andamento, os erros e quando cada uma foi lida.
function estadoDeTodas() {
  const conectados = sistemasConectados();
  let estado;
  if (S.carregandoFila) estado = icone('loading') + '<span>Carregando as listas…</span>';
  else if (S.erroFila) estado = `<span class="erro-txt">${esc(S.erroFila)}</span><button class="link" data-recarregar>Tentar novamente</button>`;
  else if (!conectados.length) estado = '<span>Nenhum tribunal conectado. <a href="#configuracoes/tribunais">Cadastrar acesso</a></span>';
  else {
    const atualizando = conectados.filter(s => S.listas[s].atualizando);
    // Login parado por recusa (senha, código, CAPTCHA): só o escritório resolve, em Configurações › Tribunais.
    const parados = conectados.filter(s => !atualizando.includes(s) && S.listas[s].navegador?.suspenso);
    const erros = conectados.filter(s => !atualizando.includes(s) && !parados.includes(s) && S.listas[s].mensagem === 'erro');
    const partes = [];
    if (atualizando.length) partes.push(`${icone('loading')}<span>Atualizando: ${atualizando.map(s => esc(ROTULO_SIS[s])).join(', ')}</span>`);
    if (parados.length) partes.push(`<span class="erro-txt">O login precisa de atenção: ${parados.map(s =>
      `<a href="#configuracoes/${s}">${esc(ROTULO_SIS[s])}</a>`).join(', ')}</span>`);
    if (erros.length) partes.push(`<span class="erro-txt">Não foi possível atualizar: ${erros.map(s => esc(ROTULO_SIS[s])).join(', ')}</span>`);
    const lidas = conectados.filter(s => !atualizando.includes(s) && !erros.includes(s) && !parados.includes(s) && S.listas[s].atualizado_em);
    if (lidas.length) partes.push(`<span>${lidas.map(s => `${esc(ROTULO_SIS[s])} ${esc(quando(S.listas[s].atualizado_em))}`).join(' · ')}</span>`);
    const proximas = conectados.map(s => S.listas[s].auto?.proxima_auto).filter(Boolean).sort((a, b) => instanteApp(a) - instanteApp(b));
    if (proximas.length && !atualizando.length) partes.push(`<span class="muted">Próxima atualização automática ${esc(quandoProxima(proximas[0]))}</span>`);
    estado = partes.join('') || '<span>As listas ainda não foram carregadas. Clique em “Atualizar lista”.</span>';
  }
  const ocupado = S.carregandoFila || conectados.some(s => S.listas[s].atualizando);
  return { estado, ocupado, nav: { configurado: conectados.length > 0 } };
}

// Complemento da linha de estado da lista: quando vem a próxima atualização automática.
function textoAuto(l) {
  const a = l?.auto;
  if (!a || a.motivo === 'sem_cadastro' || a.motivo === 'login_suspenso') return '';
  if (a.motivo === 'desligada') return ' · atualização automática desligada';
  return a.proxima_auto ? ` · próxima atualização automática ${quandoProxima(a.proxima_auto)}` : '';
}

function estadoDaLista() {
  if (S.sistema === TODAS) return estadoDeTodas();
  const l = S.listas[S.sistema] || {};
  const nav = l.navegador || {};
  const nome = NOME_SIS[S.sistema];
  let estado;
  if (S.carregandoFila) estado = icone('loading') + '<span>Carregando a lista…</span>';
  else if (S.erroFila) estado = `<span class="erro-txt">${esc(S.erroFila)}</span><button class="link" data-recarregar>Tentar novamente</button>`;
  else if (!nav.configurado) estado = `<span>O acesso ao ${nome} ainda não foi cadastrado. <a href="#configuracoes/${S.sistema}">Cadastrar acesso</a></span>`;
  else if (l.atualizando) estado = `${icone('loading')}<span>Atualizando a lista do ${nome}… ${esc(limparProgresso(nav.mensagem))}</span>`;
  else if (nav.suspenso) estado = `<span class="erro-txt">${esc(nav.suspenso.mensagem)}</span><a href="#configuracoes/${S.sistema}">Ver o acesso ao ${nome}</a>`;
  else if (l.mensagem === 'erro') estado = `<span class="erro-txt">Não foi possível atualizar a lista: ${esc((l.avisos || [])[0] || 'tente de novo.')}</span>${
    l.auto?.proxima_auto ? `<span class="muted">Nova tentativa automática ${esc(quandoProxima(l.auto.proxima_auto))}</span>` : ''}`;
  else if (l.atualizado_em) estado = `<span>Lista do ${nome} atualizada ${esc(quando(l.atualizado_em))}${esc(textoAuto(l))}</span>`;
  else estado = '<span>A lista ainda não foi carregada. Clique em “Atualizar lista”.</span>';
  if (l.avisos?.length && l.mensagem !== 'erro') estado += `<details class="alertas-lista"><summary>${l.avisos.length} ${l.avisos.length === 1 ? 'aviso' : 'avisos'}</summary>${listaHtml(l.avisos)}</details>`;
  return { estado, ocupado: S.carregandoFila || l.atualizando, nav };
}

function renderFila() {
  if (S.pagina !== 'intimacoes' || !$('#tbody')) return;
  for (const s of SISTEMAS) {
    const l = S.listas[s];
    const el = $(`#cont-${s}`);
    if (el) {
      const totais = origensDaMesa(s).map(o => S.listas[o]?.total).filter(n => n != null);
      el.textContent = totais.length ? totais.reduce((a, b) => a + b, 0) : '';
    }
  }
  // Tribunal com subitens: a soma dos sistemas que já têm contagem.
  for (const t of TRIBUNAIS) {
    const el = $(`#cont-${t.chave}`);
    if (!el) continue;
    const totais = t.sistemas.flatMap(origensDaMesa).map(s => S.listas[s]?.total).filter(n => n != null);
    el.textContent = totais.length ? totais.reduce((a, b) => a + b, 0) : '';
  }
  const todas = $(`#cont-${TODAS}`);
  if (todas) {
    const totais = SISTEMAS.map(s => S.listas[s]?.total).filter(n => n != null);
    todas.textContent = totais.length ? totais.reduce((a, b) => a + b, 0) : '';
  }
  const { estado, ocupado, nav } = estadoDaLista();
  const faixa = $('#estado-lista');
  if (faixa.dataset.estado !== estado) {
    faixa.innerHTML = estado;
    faixa.dataset.estado = estado;
  }
  $('#btn-atualizar').disabled = !!ocupado;
  $('#painel-fila').setAttribute('aria-busy', String(!!S.carregandoFila));
  SITUACOES[S.sistema].forEach(([id]) => {
    $(`[data-qtd-situacao="${id}"]`).textContent = S.itens.length ? contarIntimacoes(S.itens.filter((i) => naSituacao(i, id)), id) : '';
  });
  const daSituacao = S.itens.filter((i) => naSituacao(i));
  FILTROS.forEach(([id, , filtrar]) => {
    const b = $(`#chips [data-f="${id}"]`);
    const n = contarIntimacoes(daSituacao.filter(filtrar));
    b.setAttribute('aria-pressed', String(S.filtro === id));
    b.hidden = id !== 'todas' && S.filtro !== id && !n;
    $('b', b).textContent = n;
  });
  const aplicados = [S.filtro !== 'todas', S.ordem !== 'prazo', !!S.busca].some(Boolean);
  $('#limpar-filtros').hidden = !aplicados;

  const filtrados = itensVisiveis();
  const vis = itensDaPagina(filtrados);
  const inicio = S.porPagina ? (S.paginaFila - 1) * S.porPagina : 0;
  const total = filtrados.length;
  const processos = new Set(filtrados.map((l) => l.i.id)).size;
  const qtd = (total === 1 ? '1 intimação' : total + ' intimações') + (processos < total ? ` em ${processos === 1 ? '1 processo' : processos + ' processos'}` : '');
  $('#qtd-fila').textContent = S.carregandoFila && !S.itens.length ? '' : (vis.length < total ? `${inicio + 1} a ${inicio + vis.length} de ${qtd}` : qtd);
  $('#pag-anterior').disabled = inicio === 0;
  $('#pag-seguinte').disabled = inicio + vis.length >= total;
  $('.paginador').hidden = total <= 25 && !S.porPagina;
  const selVis = vis.map((l) => l.i).filter(selecionavel);
  const todos = selVis.length > 0 && selVis.every((i) => S.sel.has(i.id));
  // eproc: a coluna aparece quando a lista de pendentes informa a data limite da ciência. Em "Todas", quando
  // alguma linha é do Projudi ou traz essa data.
  const ciencia = S.situacao === 'ciencia' && (S.sistema === 'projudi'
    || vis.some((l) => l.i.sistema === 'projudi' || l.it.ultimo_dia_ciencia));
  const focoAnterior = document.activeElement;
  const thead = $('#thead');
  const cabecalhoFila = `<tr>
    <th class="sel-col"><label class="check"><input type="checkbox" id="sel-todos" ${todos ? 'checked' : ''} ${selVis.length ? '' : 'disabled'} aria-label="Selecionar todos os processos desta página" title="Selecionar todos os processos desta página"><span class="so-celular">Selecionar todos</span></label></th>
    <th class="proc-col">Processo</th><th class="ev-col">Intimação</th>${ciencia ? '<th>Ciência até</th>' : ''}<th>Prazo</th>
    <th class="st-col">Situação</th><th>Responsável</th><th class="acoes-col" scope="col"><span class="oculto">Ações</span></th></tr>`;
  if (thead.ultimoConteudo !== cabecalhoFila) {
    thead.innerHTML = cabecalhoFila;
    thead.ultimoConteudo = cabecalhoFila;
  }
  $('#sel-todos').checked = todos;
  $('#sel-todos').indeterminate = !todos && selVis.some(i => S.sel.has(i.id));
  if (focoAnterior?.id === 'sel-todos') $('#sel-todos').focus({ preventScroll: true });
  const linhaFoco = focoAnterior?.closest('#tbody tr')?.dataset.linha;
  if (!vis.some(l => l.chave === S.acoesAbertas)) S.acoesAbertas = null;
  const tbody = $('#tbody');
  // Cada linha com as regras do próprio sistema (em "Todas", as linhas são de sistemas diferentes).
  const conteudo = vis.map((l, indice) => linhaFila(l, l.i.sistema === 'projudi', indice, ciencia)).join('');
  if (tbody.ultimoConteudo !== conteudo) {
    tbody.innerHTML = conteudo;
    tbody.ultimoConteudo = conteudo;
    if (S.acoesAbertas !== null) posicionarMenuAcoes();
    if (linhaFoco) {
      // O cadeado troca de ação (reservar ↔ liberar) e continua com o foco.
      const seletor = focoAnterior.hasAttribute('data-mais') ? '[data-mais]'
        : focoAnterior.hasAttribute('data-cadeado') ? '[data-cadeado]'
        : focoAnterior.dataset.acao ? `[data-acao="${focoAnterior.dataset.acao}"]`
        : focoAnterior.matches('a.numero-processo') ? 'a.numero-processo' : 'input[data-sel]';
      focoNaLinha(linhaFoco, seletor);
    }
  }
  const vazio = $('#vazio');
  vazio.hidden = vis.length > 0 || (!!S.carregandoFila && !S.itens.length) || !!S.erroFila;
  if (!vazio.hidden) {
    const nomeSituacao = SITUACOES[S.sistema].find(([id]) => id === S.situacao)[1];
    vazio.innerHTML = icone('folder-open-outline') + (S.itens.length && !daSituacao.length && !aplicados
      ? `<strong>Nenhuma intimação em “${esc(nomeSituacao)}”</strong>`
      : S.itens.length || S.busca || S.filtro !== 'todas'
      ? '<strong>Nenhum processo encontrado</strong><button class="link" data-limpar>Limpar filtros</button>'
      : '<strong>Nenhuma intimação nesta lista</strong>' + (nav.configurado ? '<span>Use “Atualizar lista” para buscar as intimações no tribunal.</span>' : ''));
    vazio.onclick = (e) => { if (e.target.closest('[data-limpar]')) $('#limpar-filtros').click(); };
  }
  renderBarraSel();
}

// `chave`: a linha (processo-intimação) ou, na volta da página do processo, o número do processo (primeira linha dele).
function focoNaLinha(chave, seletor) {
  const linha = $(`#tbody tr[data-linha="${chave}"]`) || $(`#tbody tr[data-id="${chave}"]`);
  if (!linha) return;
  const alvo = $(seletor, linha);
  const visivel = alvo && !alvo.disabled && !alvo.closest('[hidden]');
  (visivel ? alvo : $('[data-mais]', linha) || $('a.numero-processo', linha)).focus({ preventScroll: true });
}

function mensagemDaLinha(i, ato) {
  if (i.protocolo) return ehEproc(i.sistema) ? `${i.protocolo} no eproc` : `Protocolo ${i.protocolo}`;
  if (i.estado_protocolo === 'incerto') return i.mensagem_protocolo;
  const emRenuncia = i.status === 'protocolando' && ['preparando', 'enviando'].includes(i.estado_renuncia);
  const mostrarRenuncia = emRenuncia || ['concluido', 'sem_peca'].includes(i.status);
  if (ato?.estado === 'cumprido') return '';
  if (ato?.estado && mostrarRenuncia) return ato.mensagem;
  if (ato !== undefined && emRenuncia) return 'Aguardando a renúncia de outro prazo deste processo.';
  if (ato === undefined && i.estado_renuncia === 'cumprido') return '';
  if (ato === undefined && i.mensagem_renuncia && mostrarRenuncia) return i.mensagem_renuncia;
  if (i.status === 'concluido' && i.mensagem_protocolo) return i.mensagem_protocolo;
  const res = i.resumo;
  if (!ANDAMENTO.has(i.status) && !['erro', 'cancelado'].includes(i.status) && res?.providencia) {
    return res.providencia + (res.termo ? ` · prazo estimado ${res.termo}` : '');
  }
  return limparProgresso(i.mensagem);
}

function linhaFila(l, proj, indice, ciencia = proj) {
  const { i, it } = l;
  const ato = atoDaLinha(l);
  // Abaixo do número: a classe (no Projudi sem autos baixados, a parte) e o juízo por extenso.
  const classe = capitalizar(i.capa?.classe || (proj ? '' : it.classe)) || capitalizar(proj ? (it.linhas?.[0] || it.parte_juizo) : '');
  const juizo = nomeJuizo(i.capa?.juizo || (proj ? it.linhas?.[1] : it.juizo), i.sistema);
  const meu = i.bloqueado_por === S.eu.id;
  const outro = i.bloqueado_por && !meu;
  const marcado = S.sel.has(i.id);
  const tags = `${((SEGUNDO_GRAU_PUBLICADO && SISTEMAS_INFO[i.sistema]?.grau === 2) || it.grau === 2) ? '<span class="tag tag-grau">2º Grau</span>' : ''}${S.sistema === TODAS ? `<span class="tag azul tag-sistema">${esc(ROTULO_SIS[i.sistema] || i.sistema)}</span>` : ''}${i.prazo_correndo ? '<span class="tag erro" title="O sistema abriu a intimação e o protocolo não terminou">Prazo correndo</span>' : ''}${i.nova_intimacao ? '<span class="tag">Nova intimação</span>' : ''}`;
  const prazoAtivo = i.presente && (!proj || (!i.protocolo && (ato === undefined ? i.estado_renuncia : ato?.estado) !== 'cumprido'));
  const envio = soData(it.data_envio);
  const inicio = soData(it.inicio_prazo);
  const prazo = !it.final_prazo && it.prazo ? esc(it.prazo)
    : `${it.final_prazo && inicio ? `<small class="inicio-prazo">${esc(inicio)} a</small>` : ''}${dataPrazo(it.final_prazo, prazoAtivo)}`;
  const { destaque, outras, cadeado } = acoesDoProcesso(i, false, ato);
  // Lista compacta: no computador, cada informação ocupa uma linha; o texto completo aparece na dica e na página do processo.
  const dica = (texto) => (texto ? ` title="${esc(texto)}"` : '');
  const mensagem = mensagemDaLinha(i, ato);
  const recibos = ato !== undefined ? (ato?.recibo ? [ato.recibo] : []) : i.recibos_renuncia || [];
  const distintivo = trechoDistintivo(i, it);
  return `<tr data-id="${i.id}" data-linha="${l.chave}" class="${indice % 2 ? 'alternada' : ''} ${marcado ? 'sel' : ''} ${outro ? 'travado' : ''}">
    <td class="sel-col"><input type="checkbox" data-sel="${i.id}" aria-label="Selecionar processo ${esc(i.numero)}" ${marcado ? 'checked' : ''} ${selecionavel(i) ? '' : 'disabled'}></td>
    <td class="proc-col"><div class="num"><a class="numero-processo" href="#processo/${i.id}" title="Abrir o processo ${esc(i.numero)}">${esc(i.numero)}</a>${tags}</div>${classe ? `<div class="sub classe"${dica(classe)}>${esc(classe)}</div>` : ''}${juizo ? `<div class="sub juizo"${dica(juizo)}>${esc(juizo)}</div>` : ''}</td>
    <td class="ev-col"><div class="ev"${dica(it.evento)}>${esc(it.evento || '')}</div><div class="sub"${dica(distintivo)}>${[envio ? 'Enviada em ' + esc(envio) : '', esc(distintivo)].filter(Boolean).join(' · ')}</div></td>
    ${ciencia ? `<td class="data ciencia-col" data-rot="Ciência até">${dataPrazo(it.ultimo_dia_ciencia, prazoAtivo && !it.inicio_prazo && !i.ciencia_protocolo)}</td>` : ''}
    <td class="data prazo-col" data-rot="Prazo">${prazo}</td>
    <td class="st-col"><div class="situacao">${seloProcesso(i, ato)}${i.resumo?.gerar_peca === false && i.resumo.depende_do_cliente ? '<span class="tag">Depende do cliente</span>' : ''}</div>
      <div class="msg"${dica(mensagem)}>${esc(mensagem)}</div>
      ${recibos.map(r => '<div class="msg">Protocolo ' + esc(r) + '</div>').join('')}</td>
    <td class="resp-col ${i.bloqueado_por ? '' : 'sem-resp'}">${i.bloqueado_por ? `<span class="resp">${avatar(i.bloqueado_nome, meu)}${meu ? 'Você' : esc(i.bloqueado_nome || '')}</span>` : '<span class="fraco">—</span>'}</td>
    <td class="acoes-col"><div class="acoes-linha" role="group" aria-label="Ações do processo ${esc(i.numero)}">${cadeado ? botaoCadeado(i, cadeado) : '<span class="cadeado-vago" aria-hidden="true"></span>'}${destaque ? botaoAcao(i, destaque) : ''}${menuAcoes(i, outras, l.chave)}</div></td>
  </tr>`;
}

// ------------------------------------------------------------------ menu "Mais ações" (mesa e página do processo)
function fecharMenuAcoes(devolverFoco = false) {
  const id = S.acoesAbertas;
  if (id === null) return;
  S.acoesAbertas = null;
  const menu = document.getElementById('acoes-' + id);
  const botao = menu?.previousElementSibling;
  if (menu) menu.hidden = true;
  botao?.setAttribute('aria-expanded', 'false');
  if (devolverFoco) botao?.focus({ preventScroll: true });
}

function posicionarMenuAcoes() {
  const id = S.acoesAbertas;
  if (id === null) return;
  const menu = document.getElementById('acoes-' + id);
  if (!menu) { fecharMenuAcoes(); return; }
  const botao = menu.previousElementSibling;
  const ancora = botao.getBoundingClientRect();
  const margem = 6;
  const topo = $('.cabecalho-app').getBoundingClientRect().bottom + margem;
  const barra = $('#barra-sel');
  const fim = barra && !barra.hidden && getComputedStyle(barra).position === 'fixed'
    ? barra.getBoundingClientRect().top : document.documentElement.clientHeight;
  const direita = document.documentElement.clientWidth;
  const recorte = (botao.closest('.tabela-wrap') || document.documentElement).getBoundingClientRect();
  if (ancora.bottom < topo || ancora.top > fim || ancora.right <= Math.max(0, recorte.left) || ancora.left >= Math.min(direita, recorte.right)) {
    fecharMenuAcoes(menu.contains(document.activeElement));
    return;
  }
  menu.hidden = false;
  botao.setAttribute('aria-expanded', 'true');
  const abaixo = Math.max(0, fim - ancora.bottom - 2 * margem);
  const acima = Math.max(0, ancora.top - topo - margem);
  const paraCima = menu.scrollHeight + 2 > abaixo && acima > abaixo;
  menu.style.maxHeight = Math.max(1, paraCima ? acima : abaixo) + 'px';
  menu.style.left = Math.max(margem, Math.min(ancora.right - menu.offsetWidth, direita - menu.offsetWidth - margem)) + 'px';
  menu.style.top = (paraCima ? ancora.top - margem - menu.offsetHeight : ancora.bottom + margem) + 'px';
}

// S.acoesAbertas guarda a chave (texto) do menu aberto: o número do processo ou "u" + o número do usuário.
function abrirMenuAcoes(botao, ultimo = false) {
  fecharMenuAcoes();
  S.acoesAbertas = botao.dataset.mais;
  posicionarMenuAcoes();
  const menu = document.getElementById(botao.getAttribute('aria-controls'));
  if (!menu.hidden) (ultimo ? menu.lastElementChild : menu.firstElementChild).focus({ preventScroll: true });
}

function alternarMenuAcoes(botao) {
  if (S.acoesAbertas === botao.dataset.mais) fecharMenuAcoes(true);
  else abrirMenuAcoes(botao);
}

function tecladoMenuAcoes(e) {
  const botao = e.target.closest('[data-mais]');
  if (botao && e.key === 'Escape' && S.acoesAbertas === botao.dataset.mais) {
    e.preventDefault();
    fecharMenuAcoes(true);
    return;
  }
  if (botao && ['ArrowDown', 'ArrowUp'].includes(e.key)) {
    e.preventDefault();
    abrirMenuAcoes(botao, e.key === 'ArrowUp');
    return;
  }
  const menu = e.target.closest('.menu-acoes');
  if (!menu) return;
  if (e.key === 'Tab' || e.key === 'Escape') {
    if (e.key === 'Escape') e.preventDefault();
    fecharMenuAcoes(true);
    return;
  }
  const itens = $$('[role=menuitem]', menu);
  const i = itens.indexOf(e.target);
  const destinos = { ArrowDown: (i + 1) % itens.length, ArrowUp: (i + itens.length - 1) % itens.length, Home: 0, End: itens.length - 1 };
  if (Object.hasOwn(destinos, e.key)) {
    e.preventDefault();
    itens[destinos[e.key]].focus();
  }
}

function dispensarMenuAcoes(e) {
  if (S.acoesAbertas === null) return;
  const gatilho = e.target.closest?.('[data-mais]');
  if (gatilho?.dataset.mais === S.acoesAbertas || e.target.closest?.('.menu-acoes')?.id === 'acoes-' + S.acoesAbertas) return;
  fecharMenuAcoes();
}
document.addEventListener('pointerdown', dispensarMenuAcoes);
document.addEventListener('focusin', dispensarMenuAcoes);
window.addEventListener('resize', posicionarMenuAcoes);
document.addEventListener('scroll', e => {
  if (S.acoesAbertas !== null && !e.target.closest?.('.menu-acoes')) posicionarMenuAcoes();
}, { capture: true, passive: true });

// Clique em botão de ação (linha ou página): um único caminho para executar.
async function cliqueAcao(botao) {
  if (botao.disabled || botao.dataset.executando) return;
  botao.dataset.executando = '1';
  if (botao.closest('.menu-acoes')) fecharMenuAcoes(true);
  try { await executarAcaoProcesso(Number(botao.dataset.id), botao); }
  finally { delete botao.dataset.executando; }
}

function abrirProcesso(id, e) {
  const destino = '#processo/' + id;
  if (e && (e.ctrlKey || e.metaKey || e.button === 1)) { window.open(destino, '_blank', 'noopener'); return; }
  S.voltarPara = id;
  location.hash = destino;
}

async function cliqueTabela(e) {
  const mais = e.target.closest('[data-mais]');
  if (mais) { alternarMenuAcoes(mais); return; }
  const botao = e.target.closest('[data-acao]');
  if (botao) { await cliqueAcao(botao); return; }
  const tr = e.target.closest('tr[data-id]');
  if (e.target.closest('a')) { if (tr) S.voltarPara = Number(tr.dataset.id); return; }
  const cb = e.target.closest('input[data-sel]');
  if (cb) {
    const id = +cb.dataset.sel;
    if (cb.checked) S.sel.add(id); else S.sel.delete(id);
    renderFila();
    return;
  }
  if (e.target.closest('.sel-col, .acoes-col')) return;
  if (tr && !window.getSelection()?.toString()) abrirProcesso(+tr.dataset.id, e);
}

function renderBarraSel() {
  const b = $('#barra-sel');
  if (!b) return;
  const n = S.sel.size;
  b.hidden = n === 0;
  if (!n) {
    b.replaceChildren();
    b.ultimoConteudo = '';
    delete b.dataset.aberta;
    return;
  }
  const selecionados = S.itens.filter(i => S.sel.has(i.id));
  const comArquivos = selecionados.filter(i => i.arquivos.length).length;
  // Projudi e eproc protocolam por caminhos diferentes: numa seleção com os dois (em "Todas"), um botão para cada,
  // cada um com os processos do seu sistema. Com um sistema só, o botão de sempre.
  const prontos = selecionados.filter(podeProtocolar);
  const deProjudi = prontos.filter(i => !ehEproc(i.sistema)).length;
  const deEproc = prontos.filter(i => ehEproc(i.sistema)).length;
  const misto = deProjudi && deEproc;
  const protocolo = (deProjudi ? `<button class="btn" data-lote="protocolar" data-software="projudi">${icone('file-sign')}Assinar e protocolar${
    misto ? ` no Projudi (${deProjudi})` : ''}</button>` : '')
    + (deEproc ? `<button class="btn" data-lote="protocolar" data-software="eproc">${icone('file-sign')}Protocolar no eproc${
      misto ? ` (${deEproc})` : ''}</button>` : '');
  const html = `<strong>${n} ${n === 1 ? 'selecionado' : 'selecionados'}</strong>
    <button class="btn menu-lote" data-menu-lote aria-controls="opcoes-lote" aria-expanded="${b.dataset.aberta === 'sim'}">Ações em lote${icone('chevron-down')}</button>
    <div class="opcoes-lote" id="opcoes-lote">
    <button class="btn primario" data-lote="gerar">${icone('file-document-edit-outline')}Gerar peças</button>
    ${protocolo}
    <button class="btn" data-lote="coletar">Só baixar os autos</button>
    <button class="btn" data-lote="zip" ${comArquivos ? '' : 'disabled'}>${icone('download-outline')}Baixar arquivos${comArquivos ? ` (${comArquivos})` : ''}</button>
    ${selecionados.some(i => !i.bloqueado_por) ? '<button class="btn" data-lote="reservar">Reservar para mim</button>' : ''}
    ${selecionados.some(i => i.bloqueado_por === S.eu.id) ? '<button class="btn" data-lote="liberar">Liberar</button>' : ''}
    <button class="btn fantasma" data-lote="limpar">${icone('close')}Limpar seleção</button></div>`;
  if (b.ultimoConteudo !== html) {
    const acao = document.activeElement?.dataset.lote;
    b.innerHTML = html;
    b.ultimoConteudo = html;
    if (acao) ($(`[data-lote="${acao}"]:enabled`, b) || $('[data-lote=limpar]', b)).focus({ preventScroll: true });
  }
}

function mudarResponsavel(id, acao, anterior) {
  return POST(`/api/processos/${id}/${acao === 'liberar' ? 'liberar' : 'assumir'}`, { responsavel_esperado: anterior });
}

async function acaoLote(e) {
  const menu = e.target.closest('[data-menu-lote]');
  if (menu) {
    const barra = menu.closest('.barra-sel');
    barra.dataset.aberta = barra.dataset.aberta === 'sim' ? 'nao' : 'sim';
    renderBarraSel();
    $('[data-menu-lote]', barra).focus();
    return;
  }
  const b = e.target.closest('[data-lote]');
  if (!b || b.disabled) return;
  const ids = [...S.sel];
  const acao = b.dataset.lote;
  try {
    if (acao === 'limpar') { S.sel.clear(); renderFila(); $('#sel-todos').focus({ preventScroll: true }); return; }
    if (acao === 'protocolar') {
      // Só os selecionados do sistema do botão (a conferência mostra o motivo dos que ficarem de fora).
      const eproc = b.dataset.software === 'eproc';
      const alvos = S.itens.filter(i => S.sel.has(i.id) && ehEproc(i.sistema) === eproc).map(i => i.id);
      await abrirProtocoloLote(alvos, eproc ? 'eproc' : 'projudi');
      return;
    }
    if (acao === 'gerar' || acao === 'coletar') {
      const r = await POST('/api/processar', { ids, modo: acao });
      let msg = `${r.enfileirados.length} ${r.enfileirados.length === 1 ? 'processo na fila' : 'processos na fila'}.`;
      if (r.bloqueados.length) msg += ` ${r.bloqueados.length} com outro usuário.`;
      if (r.ignorados.length) msg += ` ${r.ignorados.length} já em andamento.`;
      aviso(msg, r.enfileirados.length ? 'ok' : '');
      S.sel.clear();
    } else if (acao === 'zip') {
      await baixarPost('/api/zip', { ids }, 'pecas.zip');
    } else if (acao === 'reservar' || acao === 'liberar') {
      const anterior = acao === 'reservar' ? null : S.eu.id;
      const alvos = S.itens.filter(i => S.sel.has(i.id) && i.bloqueado_por === anterior).map(i => i.id);
      b.disabled = true;
      let ok = 0;
      for (const id of alvos) {
        try {
          await mudarResponsavel(id, acao, anterior);
          ok++;
        } catch (err) { if (!S.eu) throw err; }
      }
      const estado = { reservar: 'reservado(s) para você', liberar: 'liberado(s) para a equipe' }[acao];
      aviso(`${ok} de ${alvos.length} processo(s) ${estado}.`);
      alvos.forEach(id => S.sel.delete(id));
    }
    carregarFila(true);
  } catch (err) { falha(err); }
}

const URL_PROTOCOLOS_LOTE = '/api/fila/projudi/protocolos';

function opcoesTipoProtocolo(tipos, escolhido) {
  return '<option value="">Selecione o movimento</option>' + Object.entries(tipos).map(([k, nome]) =>
    `<option value="${esc(k)}" ${k === escolhido ? 'selected' : ''}>${esc(nome)}</option>`).join('');
}

function processoParaEnvio(item) {
  const tipos = item.catalogo.tipos;
  const arquivos = item.arquivos.map(a => {
    const caminho = a.caminho.split('/').map(encodeURIComponent).join('/');
    return `<li><a href="/api/arquivos/${caminho}?ver=1" target="_blank" rel="noopener">${esc(a.nome)}</a></li>`;
  }).join('');
  const sugestao = item.catalogo.sugestao;
  const tipo = Object.hasOwn(tipos, sugestao) ? sugestao : '';
  return `<li class="processo-lote"><div><strong class="mono">${esc(item.numero)}</strong>
    <div class="ajuda">Versão ${item.versao} · ${item.intimacoes} ${item.intimacoes === 1 ? 'intimação' : 'intimações'}</div>
    <ul class="lista">${arquivos}</ul></div>
    <div class="dados-movimentacao"><label class="campo"><span>Tipo de documento</span>
      <select required data-tipo="${item.id}" aria-label="Tipo de movimento de ${esc(item.numero)}">${opcoesTipoProtocolo(tipos, tipo)}</select>
      <small>${tipo ? 'Sugestão da IA pré-selecionada. Confira antes de enviar.' : 'Sem sugestão da IA. Escolha o movimento no catálogo do Projudi.'}</small>
      ${item.catalogo.sem_ciencia ? '<small class="alerta">Intimação ainda sem ciência: o envio registra a ciência no Projudi ao cumprir o prazo.</small>' : ''}
    </label>
    <label class="check urgencia"><input type="checkbox" data-urgente="${item.id}" aria-label="Pedido de urgência em ${esc(item.numero)}">
      <span>Pedido de urgência? <small>(envolve pedido de tutela, liminar, arrestos etc.)</small></span></label></div>
    <div class="anexos-protocolo"><div class="grade" data-anexos="${item.id}"></div>
      <label class="anexar-pdf">${icone('file-document-plus-outline')}Adicionar outros documentos (PDF)<input data-anexar="${item.id}" type="file"
        accept=".pdf,application/pdf" multiple aria-label="Adicionar outros documentos em PDF a ${esc(item.numero)}"></label>
      <small class="ajuda">Seguem junto com a petição, assinados com o certificado da equipe, com o tipo “Outros” e a descrição digitada.</small></div></li>`;
}

// Anexo do computador no protocolo (Projudi ou eproc): o tipo é sempre “Outros” e a descrição é obrigatória.
function linhaAnexoOutros(nome, url, aoRemover, rotulo = 'Outros') {
  const linha = document.createElement('div');
  linha.className = 'documento-eproc anexo-outros';
  linha.innerHTML = `<div class="linha"><a target="_blank" rel="noopener" href="${esc(url)}">${esc(nome)}</a>
      <span class="tag">${esc(rotulo)}</span><span class="espaco"></span><span class="ajuda" data-estado-anexo></span>
      <button class="btn peq" type="button" data-remover>Remover</button></div>
    <label class="campo"><span>Descrição do documento</span><input data-descricao required minlength="3" maxlength="120"
      placeholder="Ex.: Comprovante de pagamento" aria-label="Descrição de ${esc(nome)}"></label>`;
  $('[data-remover]', linha).onclick = () => { linha.remove(); aoRemover(); };
  return linha;
}

function foraDoProtocolo(itens) {
  if (!itens.length) return '';
  return `<section><h3>Fora do envio (${itens.length})</h3><ul class="lista">${itens.map(i =>
    `<li><strong class="mono">${esc(i.numero || '#' + i.id)}</strong> · ${esc(i.motivo)}</li>`).join('')}</ul></section>`;
}

// Caixa de diálogo das ações com conferência no tribunal (protocolo e renúncia).
function abrirCaixaTribunal(titulo, carregando) {
  const m = document.createElement('dialog');
  m.id = 'protocolo-lote';
  m.className = 'modal-caixa';
  m.setAttribute('aria-labelledby', 'titulo-protocolo-lote');
  m.innerHTML = `<div class="cab"><h2 id="titulo-protocolo-lote">${titulo}</h2>${botaoFechar('Fechar', 'data-fechar autofocus')}</div>
    <div class="corpo grade"><span role="status">${carregando}</span></div>
    <div class="rodape-lote"><button class="btn primario" data-enviar hidden></button></div>`;
  document.body.append(m);
  const origem = document.activeElement;
  m.addEventListener('close', () => {
    m.remove();
    if (origem?.isConnected) origem.focus({ preventScroll: true });
  }, { once: true });
  const fechar = $('[data-fechar]', m);
  fechar.onclick = () => m.close();
  m.showModal();
  return { m, corpo: $('.corpo', m), enviar: $('[data-enviar]', m), fechar };
}

// Renúncia de prazo no Projudi: uma intimação por vez. Num processo com várias, cada prazo tem a própria linha na
// lista (e o próprio botão na aba Intimações) e a própria confirmação.
async function abrirRenuncia(id, chave) {
  if (!chave || $('#protocolo-lote')) return;
  const { m, corpo, enviar, fechar } = abrirCaixaTribunal('Renunciar prazo no Projudi', 'Conferindo a intimação…');
  let p;
  try {
    p = await POST('/api/fila/projudi/renuncias/previa', { id, chave });
  } catch (err) {
    corpo.innerHTML = `<p class="alerta erro" role="alert">${esc(err.message)}</p>`;
    if (!S.eu && m.open) m.close();
    return;
  }
  if (!m.open) return;
  if (p.motivo) {
    corpo.innerHTML = `<section><h3 class="mono">${esc(p.numero || '')}</h3><p class="alerta erro" role="alert">${esc(p.motivo)}</p></section>`;
    return;
  }
  const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
  corpo.innerHTML = `<section><h3 class="mono">${esc(p.numero)}</h3>${intimacaoHtml(p.ato, true)}
      ${p.justificativa ? `<p>${esc(p.justificativa)}</p>` : ''}</section>
    ${p.restantes ? `<p class="ajuda">Este processo tem mais ${plural(p.restantes, 'intimação', 'intimações')}. Cada prazo é renunciado separadamente, na própria linha da lista.</p>` : ''}
    ${p.outras_sem_ciencia ? `<p class="alerta">Ao abrir esta intimação, o Projudi pode dar ciência também ${p.outras_sem_ciencia === 1
      ? 'da outra intimação deste processo que aguarda ciência. O prazo dela passa a correr.'
      : `das outras ${p.outras_sem_ciencia} intimações deste processo que aguardam ciência. O prazo delas passa a correr.`}</p>` : ''}
    ${p.conferir_cliente ? `<p class="alerta">${p.depende_do_cliente
      ? 'A análise indicou que ainda há uma decisão ou informação pendente do cliente.'
      : 'A análise não registrou se ainda há pendência do cliente.'}</p>
      <label for="renuncia-ciente-pendencia"><input id="renuncia-ciente-pendencia" type="checkbox"> Conferi essa pendência e confirmo que posso renunciar a este prazo.</label>` : ''}
    <p class="alerta">Ao confirmar, você autoriza abrir esta intimação no Projudi e encerrar o prazo dela.${p.tem_peca
      ? ' A peça gerada ficará disponível para consulta.' : ''}${p.tem_peca && p.restantes
      ? ' Para protocolar pelos prazos restantes, atualize a lista e gere uma nova versão baixando os autos.' : ''}</p>`;
  enviar.hidden = false;
  enviar.textContent = 'Confirmar renúncia deste prazo';
  const cientePendencia = corpo.querySelector('#renuncia-ciente-pendencia');
  enviar.disabled = Boolean(cientePendencia);
  cientePendencia?.addEventListener('change', () => { enviar.disabled = !cientePendencia.checked; });
  enviar.onclick = async () => {
    if (enviar.disabled || (cientePendencia && !cientePendencia.checked)) return;
    enviar.disabled = true;
    enviar.textContent = 'Enfileirando…';
    try {
      await POST('/api/fila/projudi/renuncias', { id, chave, versao: p.versao, assinatura: p.assinatura, confirmar: true,
        confirmar_pendencia_cliente: cientePendencia?.checked === true });
      if (m.open) m.close();
      aviso('Renúncia na fila. Acompanhe a situação na lista.', 'ok');
    } catch (err) {
      const mensagem = err.message + ' Confira a situação do processo antes de tentar novamente.';
      if (m.open) corpo.innerHTML = `<p class="alerta erro" role="alert">${esc(mensagem)}</p>`;
      else aviso(mensagem, 'erro');
      if (!S.eu && m.open) m.close();
    } finally {
      enviar.hidden = true;
      if (m.open) fechar.focus();
      recarregarTela();
    }
  };
}

// Renúncia ao prazo no eproc: o evento "Renúncia ao Prazo", sem documentos, encerra de uma vez todos os prazos do
// processo. Intimação ainda pendente tem o prazo aberto antes, como no protocolo.
async function abrirRenunciaEproc(id) {
  if ($('#protocolo-lote')) return;
  const { m, corpo, enviar, fechar } = abrirCaixaTribunal('Renunciar prazo no eproc', 'Conferindo os prazos…');
  let p;
  try {
    p = await POST(`/api/processos/${id}/eproc/renuncia/previa`, {});
  } catch (err) {
    corpo.innerHTML = `<p class="alerta erro" role="alert">${esc(err.message)}</p>`;
    if (!S.eu && m.open) m.close();
    return;
  }
  if (!m.open) return;
  if (p.motivo) {
    corpo.innerHTML = `<section><h3 class="mono">${esc(p.numero || '')}</h3><p class="alerta erro" role="alert">${esc(p.motivo)}</p></section>`;
    return;
  }
  const varios = p.prazos.length > 1;
  const prazo = (a) => `<li>Evento ${a.seq} · ${esc(a.ato || 'Intimação')}${a.data ? ` · enviada em ${esc(a.data)}` : ''}${a.fim ? ` · prazo até ${esc(a.fim)}` : ''}${a.pendente ? ' · <strong>ainda não aberta</strong>' : ''}</li>`;
  corpo.innerHTML = `<section><h3 class="mono">${esc(p.numero)}</h3>
      <p>${varios ? `Prazos a renunciar (todos os ${p.prazos.length} deste processo):` : 'Prazo a renunciar:'}</p>
      <ul class="lista prazos-renuncia">${p.prazos.map(prazo).join('')}</ul>
      ${p.justificativa ? `<p>${esc(p.justificativa)}</p>` : ''}</section>
    ${p.abrir ? `<p class="alerta" data-abrir>${varios ? 'Há intimação que ainda não foi aberta' : 'A intimação ainda não foi aberta'} no eproc. O sistema abre o prazo no eproc e, em seguida, lança a renúncia. Se o eproc não permitir abrir (intimação pelo DJEN), usa o evento “Ciência, com Renúncia ao Prazo”, que dá a ciência e renuncia num ato só; se o formulário não mostrar o prazo, nada é enviado.</p>` : ''}
    ${p.conferir_cliente ? `<p class="alerta">${p.depende_do_cliente
      ? 'A análise indicou que ainda há uma decisão ou informação pendente do cliente.'
      : 'A análise não registrou se ainda há pendência do cliente.'}</p>
      <label for="renuncia-ciente-pendencia"><input id="renuncia-ciente-pendencia" type="checkbox"> Conferi essa pendência e confirmo que posso renunciar ${varios ? 'a estes prazos' : 'a este prazo'}.</label>` : ''}
    <p class="alerta">Ao confirmar, você autoriza lançar no eproc, pela conta do advogado, o evento “Renúncia ao Prazo”, sem documentos, encerrando ${varios ? 'os prazos acima' : 'o prazo acima'}.${p.tem_peca
      ? ' A peça gerada ficará disponível para consulta, mas não será protocolada.' : ''}</p>`;
  enviar.hidden = false;
  enviar.textContent = varios ? 'Confirmar renúncia dos prazos' : 'Confirmar renúncia do prazo';
  const cientePendencia = corpo.querySelector('#renuncia-ciente-pendencia');
  enviar.disabled = Boolean(cientePendencia);
  cientePendencia?.addEventListener('change', () => { enviar.disabled = !cientePendencia.checked; });
  enviar.onclick = async () => {
    if (enviar.disabled || (cientePendencia && !cientePendencia.checked)) return;
    enviar.disabled = true;
    enviar.textContent = 'Enfileirando…';
    try {
      await POST(`/api/processos/${id}/eproc/renunciar`, { versao: p.versao, assinatura: p.assinatura, confirmar: true,
        confirmar_pendencia_cliente: cientePendencia?.checked === true });
      if (m.open) m.close();
      aviso('Renúncia na fila. Acompanhe a situação na lista.', 'ok');
    } catch (err) {
      const mensagem = err.message + ' Confira a situação do processo antes de tentar novamente.';
      if (m.open) corpo.innerHTML = `<p class="alerta erro" role="alert">${esc(mensagem)}</p>`;
      else aviso(mensagem, 'erro');
      if (!S.eu && m.open) m.close();
    } finally {
      enviar.hidden = true;
      if (m.open) fechar.focus();
      recarregarTela();
    }
  };
}

async function abrirProtocoloLote(ids, sistema = S.sistema) {
  if (!ids.length || $('#protocolo-lote')) return;
  const eproc = ehEproc(sistema);
  const url = eproc ? '/api/fila/eproc/protocolos' : URL_PROTOCOLOS_LOTE;
  const { m, corpo, enviar, fechar } = abrirCaixaTribunal(eproc ? 'Protocolar no eproc' : 'Assinar e protocolar no Projudi',
    'Conferindo os processos selecionados…');
  let previa;
  try {
    previa = await POST(url + '/previa', { ids });
  } catch (err) {
    corpo.innerHTML = `<p class="alerta erro" role="alert">${esc(err.message)}</p>`;
    if (!S.eu && m.open) m.close();
    return;
  }
  if (!m.open) return;
  if (eproc) return montarProtocoloEproc(m, previa);
  const prontos = [];
  const fora = previa.itens.filter(i => i.motivo);
  for (const i of previa.itens.filter(i => !i.motivo)) {
    if (!m.open) return;
    corpo.textContent = 'Consultando os movimentos do Projudi para ' + i.numero + '…';
    try {
      const catalogo = await POST(url + '/catalogo', { id: i.id });
      if (catalogo.assinatura !== i.assinatura || catalogo.versao !== i.versao) throw new Error('A versão mudou. Reabra a confirmação.');
      prontos.push({ ...i, catalogo });
    } catch (err) {
      fora.push({ ...i, motivo: err.message });
    }
  }
  if (!m.open) return;
  const cert = previa.certificado;
  const assinatura = cert
    ? `<p>Certificado da equipe · <strong>${esc(cert.titular)}</strong></p>`
    : '<p class="alerta">Para protocolar, o administrador precisa cadastrar o certificado digital da equipe em <a href="#configuracoes/projudi">Configurações › Projudi</a>.</p>';
  corpo.innerHTML = assinatura + (prontos.length ? `<section><h3>Peças para protocolo (${prontos.length})</h3>
    <ul class="pecas-lote">${prontos.map(processoParaEnvio).join('')}</ul></section>` : '')
    + foraDoProtocolo(fora);
  const config = $('a[href^="#configuracoes"]', corpo);
  if (config) config.onclick = () => m.close();
  if (!cert || !prontos.length) return;
  const semCiencia = prontos.some(i => i.catalogo.sem_ciencia);
  corpo.insertAdjacentHTML('beforeend', `<p>Ao confirmar, você autoriza assinar os PDFs com o certificado da equipe e cumprir as intimações da mesma peça com o movimento escolhido.${semCiencia ? ' Nas intimações ainda sem ciência, o envio abre a intimação no Projudi e registra a ciência.' : ' A consulta não registra ciência.'}</p>`);
  enviar.hidden = false;
  enviar.textContent = `Assinar e protocolar ${prontos.length} ${prontos.length === 1 ? 'processo' : 'processos'}`;
  const seletores = $$('select[data-tipo]', corpo);
  const anexosProntos = () => $$('.anexo-outros', corpo).every(l => l.dataset.token && $('[data-descricao]', l).value.trim().length >= 3);
  const habilitar = () => { enviar.disabled = seletores.some(el => !el.value) || !anexosProntos(); };
  seletores.forEach(el => el.addEventListener('change', habilitar));
  corpo.addEventListener('input', (e) => { if (e.target.matches('[data-descricao]')) habilitar(); });
  // Outros documentos: sobem ao servidor na hora (o pedido leva o token); a descrição vira o nome no Projudi.
  for (const campoArquivo of $$('[data-anexar]', corpo)) {
    const id = Number(campoArquivo.dataset.anexar), lista = $(`[data-anexos="${id}"]`, corpo);
    campoArquivo.onchange = async () => {
      for (const f of [...campoArquivo.files]) {
        if (!f.size || !/\.pdf$/i.test(f.name)) { aviso('Selecione um arquivo PDF com conteúdo.', 'erro'); continue; }
        const url = URL.createObjectURL(f);
        const linha = linhaAnexoOutros(f.name, url, () => { URL.revokeObjectURL(url); habilitar(); campoArquivo.focus(); });
        lista.append(linha);
        const estado = $('[data-estado-anexo]', linha);
        estado.textContent = 'Enviando…';
        habilitar();
        try {
          const dados = new FormData();
          dados.append('arquivo', f, f.name);
          const r = await POST(`/api/processos/${id}/protocolo/anexos`, dados);
          linha.dataset.token = r.token;
          estado.textContent = '';
          $('[data-descricao]', linha).focus();
        } catch (err) {
          linha.remove();
          URL.revokeObjectURL(url);
          aviso(`${f.name}: ${err.message}`, 'erro');
        }
        habilitar();
      }
      campoArquivo.value = '';
    };
  }
  habilitar();
  enviar.onclick = async () => {
    if (enviar.disabled) return;
    const itens = prontos.map(({ id, versao, assinatura, catalogo }) => ({ id, versao, assinatura, catalogo_token: catalogo.token,
      tipo: $(`[data-tipo="${id}"]`, corpo).value, urgente: $(`[data-urgente="${id}"]`, corpo).checked,
      anexos: $$(`[data-anexos="${id}"] .anexo-outros`, corpo).map(l => ({ token: l.dataset.token, descricao: $('[data-descricao]', l).value.trim() })) }));
    enviar.disabled = true;
    enviar.textContent = 'Enfileirando…';
    $$('select, input', corpo).forEach(el => { el.disabled = true; });
    try {
      const r = await POST(url, { itens, digital: cert.digital });
      r.enfileirados.forEach(id => S.sel.delete(id));
      const n = r.enfileirados.length;
      const resumo = `${n} ${n === 1 ? 'processo' : 'processos'} na fila de protocolo.`;
      if (r.recusados.length && m.open) {
        const numeros = new Map(prontos.map(i => [i.id, i.numero]));
        corpo.innerHTML = `<p>${resumo} Acompanhe a situação na lista.</p>` +
          foraDoProtocolo([...fora, ...r.recusados.map(i => ({ ...i, numero: numeros.get(i.id) }))]);
      } else {
        if (m.open) m.close();
        aviso(resumo + (r.recusados.length ? ` ${r.recusados.length} fora do envio.` : ''), n ? 'ok' : '');
      }
    } catch (err) {
      const mensagem = err.message + ' Confira a situação dos processos antes de tentar novamente.';
      if (m.open) corpo.textContent = mensagem;
      else aviso(mensagem, 'erro');
      if (!S.eu && m.open) m.close();
    } finally {
      enviar.hidden = true;
      if (m.open) fechar.focus();
      recarregarTela();
    }
  };
}

// ================================================================ PÁGINA DO PROCESSO
const ABAS_PROCESSO = { chat: 'Chat', analise: 'Análise', peca: 'Peça', intimacoes: 'Intimações', autos: 'Autos' };
const urlArquivo = (a) => '/api/arquivos/' + a.caminho.split('/').map(encodeURIComponent).join('/');

function foraDaCaixa(caixa, e) {
  const r = caixa.getBoundingClientRect();
  return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
}

function listaHtml(itens) {
  const v = (itens || []).filter((x) => String(x).trim());
  return v.length ? `<ul class="lista">${v.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : '<span class="fraco">Nenhum.</span>';
}

function arquivoHtml(a, rotulo) {
  const ext = (a.nome.split('.').pop() || '').toLowerCase();
  const url = urlArquivo(a);
  const rot = rotulo || { peca_pdf: 'Peça', peca_docx: 'Peça', calculo_pdf: 'Demonstrativo', calculo_docx: 'Demonstrativo',
    relatorio: 'Relatório', pacote: 'Resumo dos autos', documentos: 'Documentos dos autos' }[a.tipo] || a.rotulo || 'Arquivo';
  // Na janela do app o arquivo já está nesta máquina: abre no programa do
  // Windows (o .docx no Word) e "Salvar" põe uma cópia em Downloads.
  const noWord = ext === 'docx' && S.desktop && S.desktop.word;
  const acoes = S.desktop
    ? `<button class="btn peq" type="button" data-arq="${esc(url)}"${noWord ? ' data-word' : ''}
         aria-label="Abrir ${esc(rot)}">${noWord ? 'Abrir no Word' : 'Abrir'}</button>
       <button class="btn peq" type="button" data-arq="${esc(url)}" data-salvar
         aria-label="Salvar ${esc(rot)}">Salvar</button>`
    : `${['pdf', 'md'].includes(ext) ? `<a class="btn peq" href="${url}?ver=1" target="_blank" rel="noopener" aria-label="Abrir ${esc(rot)}">Abrir</a>` : ''}
       <a class="btn peq" href="${url}" download aria-label="Baixar ${esc(rot)}">Baixar</a>`;
  return `<div class="arquivo"><span class="ext ${esc(ext)}">${esc(ext.toUpperCase())}</span>
    <span class="nome"><strong>${esc(rot)}</strong><small title="${esc(a.nome)}">${esc(a.nome)}</small></span>
    ${acoes}</div>`;
}

// Janela do app: os arquivos não passam pelo navegador. Os botões acima e
// qualquer link de arquivo da interface (autos, diagnóstico, exportações) são
// entregues ao Windows por /api/desktop (ver desktop/integracao.py). Sem isto,
// o link abriria no navegador padrão, que não tem a sessão, e a resposta seria
// "Faça login para continuar".
document.addEventListener('click', async (e) => {
  if (!S.desktop) return;
  const botao = e.target.closest('[data-arq]');
  const link = botao ? null : e.target.closest('a[href^="/api/"]');
  if (!botao && !(link && (link.target === '_blank' || link.hasAttribute('download')))) return;
  e.preventDefault();
  const alvo = botao || link;
  const url = botao ? botao.getAttribute('data-arq') : link.getAttribute('href');
  const salvar = alvo.hasAttribute('download') || alvo.hasAttribute('data-salvar');
  if (alvo.dataset.ocupado) return;
  alvo.dataset.ocupado = '1';
  try {
    const r = await POST('/api/desktop/abrir-url',
                         { url, salvar, word: alvo.hasAttribute('data-word') });
    aviso(salvar ? `"${r.nome}" salvo na pasta ${r.pasta}.` : `"${r.nome}" aberto no ${r.programa}.`, 'ok');
  } catch (err) {
    aviso(err.message, 'erro');
  } finally {
    delete alvo.dataset.ocupado;
  }
});

// `ato`: a renúncia desta intimação (página do processo do Projudi com mais de uma intimação): situação e o botão para
// renunciar só este prazo. Com uma só, o botão fica no alto da página.
function intimacaoHtml(it, proj, d, ato) {
  const aberta = situacaoDe(it, d || { sistema: proj ? 'projudi' : 'eproc' }) === 'cumprimento';
  const situacao = proj ? (aberta ? 'Aguardando cumprimento (já aberta)' : 'Aguardando ciência')
    : (aberta ? 'Com prazo em aberto' : 'Pendente de citação/intimação');
  const meta = proj
    ? [['Situação', situacao], ['Enviada em', soData(it.data_envio)], ['Ciência até', soData(it.ultimo_dia_ciencia)], ['Prazo', [soData(it.inicio_prazo), soData(it.final_prazo)].filter(Boolean).join(' a ')], ['Destinatário', it.destino]]
    : [['Situação', situacao], ['Enviada em', soData(it.data_envio)], ['Ciência até', soData(it.ultimo_dia_ciencia)], ['Prazo', it.prazo], ['Início do prazo', soData(it.inicio_prazo)], ['Final do prazo', soData(it.final_prazo)], ['Classe', capitalizar(it.classe)], ['Assunto', it.assunto], ['Juízo', nomeJuizo(d?.capa?.juizo || it.juizo, d?.sistema || 'eproc')]];
  const linhas = proj ? ((it.linhas && it.linhas.length) ? it.linhas.join(' · ') : it.parte_juizo) : '';
  return `<div class="intim"><div class="ev">${esc(it.evento || '(sem descrição)')}</div>
    ${linhas ? `<div class="partes-intim">${esc(linhas)}</div>` : ''}
    <div class="meta">${meta.filter((m) => m[1]).map((m) => `<span>${m[0]}: <strong>${esc(m[1])}</strong></span>`).join('')}</div>
    ${ato && d && d.intimacoes.length > 1 ? renunciaDaIntimacao(d, ato) : ''}</div>`;
}

function renunciaDaIntimacao(d, ato) {
  if (ato.recibo) return `<div class="renuncia-intim">${seloStatus('renunciado')}<span>Protocolo ${esc(ato.recibo)}</span></div>`;
  if (['preparando', 'enviando'].includes(ato.estado)) return `<div class="renuncia-intim">${seloStatus('renunciando')}<span>${esc(ato.mensagem)}</span></div>`;
  if (!ato.pode || !selecionavel(d)) return '';
  return `<div class="renuncia-intim"><button type="button" class="btn peq" data-acao="renunciar" data-id="${d.id}" data-chave="${ato.chave}"
    aria-label="Renunciar o prazo desta intimação · ${esc(d.numero)}">${icone(ACOES_PROCESSO.renunciar)}Renunciar este prazo</button></div>`;
}

async function paginaProcesso(id, aba) {
  S.processo = id;
  S.dadosProcesso = null;
  S.abaProcesso = Object.hasOwn(ABAS_PROCESSO, aba || '') ? aba : '';
  S.assinaturaProcesso = '';
  $('#principal').innerHTML = `<div class="pagina-processo" id="pagina-processo">
      <div id="proc-conteudo"><p class="estado-lista" role="status">${icone('loading')}Carregando o processo…</p></div></div>`;
  const raiz = $('#pagina-processo');
  raiz.addEventListener('click', async (e) => {
    // Guarda só a escolha da pessoa (o evento "toggle" também dispara quando a seção já nasce aberta).
    const resumo = e.target.closest('details[data-dobravel] > summary');
    if (resumo) SECOES_ABERTAS[resumo.parentElement.id] = !resumo.parentElement.open;
    const mais = e.target.closest('[data-mais]');
    if (mais) { alternarMenuAcoes(mais); return; }
    const numero = e.target.closest('[data-copiar-numero]');
    if (numero) { aviso(await copiarTexto(numero.dataset.copiarNumero) ? 'Número do processo copiado.' : 'Não foi possível copiar o número.'); return; }
    const botao = e.target.closest('[data-acao]');
    if (botao) await cliqueAcao(botao);
  });
  raiz.addEventListener('keydown', tecladoMenuAcoes);
  const guardar = (e) => {
    const t = e.target;
    if (!t.dataset.rascunho) return;
    (S.rascunhos[id] ||= {})[t.dataset.rascunho] = t.type === 'checkbox' ? t.checked : t.value;
    if (t.dataset.rascunho === 'salvar_regra') $$('[data-so-com-regra]', raiz).forEach(el => { el.hidden = !t.checked; });
  };
  raiz.addEventListener('input', guardar);
  raiz.addEventListener('change', guardar);
  await carregarProcesso();
}

async function carregarProcesso(silencioso = false) {
  const id = S.processo;
  if (!id || S.pagina !== 'processo') return;
  try {
    const d = await GET(`/api/processos/${id}`, silencioso);
    if (S.processo !== id || S.pagina !== 'processo') return;
    const ass = JSON.stringify([d.status, d.versao, d.atualizado_em, d.bloqueado_por, d.mensagem, d.presente,
      d.nova_intimacao, d.certificado?.digital, d.assinatura, d.pode_renunciar, d.renuncia_atos, d.renuncias, d.protocolos, d.arquivos]);
    if (ass !== S.assinaturaProcesso) {
      S.assinaturaProcesso = ass;
      renderProcesso(d);
    }
  } catch (e) {
    if (!silencioso && S.processo === id && S.pagina === 'processo') {
      const conteudo = $('#proc-conteudo');
      conteudo.innerHTML = `<p class="alerta erro" role="alert">${esc(e.message)}</p><div class="linha"><button class="btn" data-repetir>Tentar novamente</button></div>`;
      $('[data-repetir]', conteudo).onclick = () => carregarProcesso();
    }
  } finally {
    if (S.processo === id && S.pagina === 'processo') agendarProcesso();
  }
}

function agendarProcesso() {
  clearTimeout(S.timer);
  if (S.pagina !== 'processo') return;
  const rapido = S.dadosProcesso && ANDAMENTO.has(S.dadosProcesso.status);
  S.timer = setTimeout(() => {
    if (!document.hidden && S.eu) carregarProcesso(true);
    else agendarProcesso();
  }, rapido ? 2500 : 20000);
}

function mudarAbaProcesso(chave) {
  const botao = document.getElementById('proc-aba-' + chave);
  if (!botao) return;
  if (botao.getAttribute('aria-selected') !== 'true') botao.click();
}

function abaInicial(d, disponiveis) {
  if ((d.tem_protocolo_incerto || d.tem_renuncia_incerta) && disponiveis.includes('intimacoes')) return 'intimacoes';
  if (d.arquivos?.some(a => a.tipo === 'peca_pdf') && d.status === 'concluido') return 'peca';
  if (disponiveis.includes('analise')) return 'analise';
  return 'intimacoes';
}

function renderProcesso(d) {
  const raiz = $('#pagina-processo');
  if (!raiz) return;
  S.dadosProcesso = d;
  if (S.sistema !== d.sistema && S.sistema !== TODAS) {   // a mesa volta no sistema deste processo (ou em "Todas")
    S.sistema = d.sistema;
    localStorage.setItem('viajud_sistema', d.sistema);
    S.sel.clear();
  }
  document.title = `${d.numero} · Viajud`;
  const foco = raiz.contains(document.activeElement) ? document.activeElement : null;
  const selecao = foco?.tagName === 'TEXTAREA' ? [foco.selectionStart, foco.selectionEnd] : null;
  const conteudo = $('#proc-conteudo');
  if (!conteudo.dataset.montado) {
    conteudo.dataset.montado = '1';
    // Dados do processo, avisos e abas ficam presos no topo enquanto a página rola (CSS .proc-fixo).
    conteudo.innerHTML = `<div class="proc-fixo"><header class="proc-cab" id="proc-cab"></header><div class="proc-alertas" id="proc-alertas"></div>
      <div id="proc-abas"></div></div>${Object.keys(ABAS_PROCESSO).map(c =>
        `<section class="proc-painel" role="tabpanel" id="proc-aba-painel-${c}" tabindex="-1" hidden></section>`).join('')}`;
  }
  const podeEditar = (!d.bloqueado_por || d.bloqueado_por === S.eu.id) && !ANDAMENTO.has(d.status);
  const secoes = { analise: secaoAnalise(d), peca: secaoPeca(d, podeEditar), intimacoes: secaoIntimacoes(d), autos: secaoAutos(d),
    chat: typeof montarChat === 'function' ? true : null };
  const disponiveis = Object.keys(ABAS_PROCESSO).filter(c => secoes[c] != null);
  if (!disponiveis.includes(S.abaProcesso)) S.abaProcesso = abaInicial(d, disponiveis);
  $('#proc-cab').innerHTML = cabecalhoProcesso(d);
  $('#proc-alertas').innerHTML = alertasProcesso(d);
  const contagem = { intimacoes: (d.intimacoes || []).length, autos: d.coleta?.documentos.length };
  $('#proc-abas').innerHTML = abas('proc-aba', 'Seções do processo', disponiveis.map(c => ({
    chave: c, nome: ABAS_PROCESSO[c], extra: contagem[c] ? `<span class="cont">${contagem[c]}</span>` : '' })), S.abaProcesso);
  for (const c of Object.keys(ABAS_PROCESSO)) {
    const painel = $(`#proc-aba-painel-${c}`);
    if (secoes[c] == null) { painel.hidden = true; painel.replaceChildren(); continue; }
    if (c === 'peca') atualizarPainelPeca(painel, secoes.peca);
    else if (c === 'chat') montarChat(painel, d);       // chat.js: montado uma vez, a conversa não é redesenhada
    else painel.innerHTML = secoes[c];
  }
  ligarAbas($('#proc-aba'), (chave) => {
    S.abaProcesso = chave;
    history.replaceState(null, '', `#processo/${d.id}/${chave}`);
  });
  if (S.acoesAbertas !== null) posicionarMenuAcoes();
  if (foco && !raiz.contains(foco)) {
    const alvo = foco.id ? document.getElementById(foco.id)
      : foco.dataset.rascunho ? $(`[data-rascunho="${foco.dataset.rascunho}"]`, raiz)
      : foco.hasAttribute('data-cadeado') ? $('#proc-cab [data-cadeado]', raiz)
      : foco.dataset.acao ? $(`[data-acao="${foco.dataset.acao}"]:enabled`, raiz)
      : foco.hasAttribute('data-mais') ? $('[data-mais]', raiz) : null;
    (alvo || $('#titulo-processo')).focus({ preventScroll: true });
    if (alvo && selecao && alvo.tagName === 'TEXTAREA') alvo.setSelectionRange(...selecao);
  }
}

function cabecalhoProcesso(d) {
  const res = d.resultado || {};
  const it = principal(d);
  const proj = d.sistema === 'projudi';
  const meu = d.bloqueado_por === S.eu.id;
  const partes = res.cliente ? res.cliente + (res.parte_contraria ? ' × ' + res.parte_contraria : '')
    : proj ? ((it.linhas || [])[0] || it.parte_juizo || '') : '';
  const juizo = [capitalizar(d.capa?.classe || (proj ? '' : it.classe)), nomeJuizo(d.capa?.juizo || (proj ? it.linhas?.[1] : it.juizo), d.sistema)]
    .filter(Boolean).join(' · ');
  const prazoAtivo = d.presente && (!proj || (!d.protocolo && d.estado_renuncia !== 'cumprido'));
  const datas = [];
  if (it.final_prazo) {
    datas.push(`<div><dt>Prazo</dt><dd>${soData(it.inicio_prazo) ? `<small>${esc(soData(it.inicio_prazo))} a</small> ` : ''}${dataPrazo(it.final_prazo, prazoAtivo)}</dd></div>`);
  } else if (res.prazo?.termo_final_estimado) {
    datas.push(`<div><dt>Prazo estimado</dt><dd>${esc(res.prazo.termo_final_estimado)}</dd></div>`);
  }
  if (proj && it.ultimo_dia_ciencia) {
    datas.push(`<div><dt>Ciência até</dt><dd>${dataPrazo(it.ultimo_dia_ciencia, prazoAtivo && !it.inicio_prazo && !d.ciencia_protocolo)}</dd></div>`);
  }
  const responsavel = d.bloqueado_por
    ? `<span class="resp">${avatar(d.bloqueado_nome, meu)}${meu ? 'Com você' : 'Com ' + esc(d.bloqueado_nome || 'outro usuário')}</span>`
    : '<span class="fraco">Livre para a equipe</span>';
  const { destaque, outras, cadeado } = acoesDoProcesso(d, true);
  return `<div class="proc-identidade">
      <div class="proc-numero"><h1 id="titulo-processo" tabindex="-1">${esc(d.numero)}</h1>
        <button type="button" class="btn-icone" data-copiar-numero="${esc(d.numero)}" aria-label="Copiar o número do processo" title="Copiar o número">${icone('content-copy')}</button></div>
      ${partes ? `<p class="proc-partes">${esc(partes)}</p>` : ''}
      <div class="proc-sub"><span class="sistema">${NOME_SIS[d.sistema]}</span>${seloProcesso(d)}${d.versao ? `<span>Versão ${d.versao}</span>` : ''}${responsavel}${juizo ? `<span class="fraco">${esc(juizo)}</span>` : ''}</div>
    </div>
    <div class="proc-lateral">
      ${datas.length ? `<dl class="proc-datas">${datas.join('')}</dl>` : ''}
      <div class="proc-acoes">${botaoCadeado(d, cadeado)}${destaque ? botaoAcao(d, destaque, { grande: true }) : ''}${menuAcoes(d, outras)}</div>
    </div>`;
}

function alertasProcesso(d) {
  let h = '';
  if (d.bloqueado_por && d.bloqueado_por !== S.eu.id) h += `<div class="alerta">${esc(d.bloqueado_nome || 'Outro usuário')} está trabalhando neste processo. Você pode consultar, mas não alterar.</div>`;
  if (ANDAMENTO.has(d.status)) h += `<div class="alerta info" role="status">${icone('loading')}${esc(limparProgresso(d.mensagem) || 'Processando…')}</div>`;
  if (d.prazo_correndo) h += '<div class="alerta erro"><strong>Prazo correndo.</strong> O sistema abriu a intimação no Projudi e o protocolo (ou a renúncia) não terminou. Confira o processo no tribunal e protocole dentro do prazo.</div>';
  if (d.renuncia_na_versao && d.presente && temPeca(d) && d.renuncia_atos?.some(a => a.estado !== 'cumprido')) {
    h += '<div class="alerta">Esta versão da peça abrange um prazo renunciado. Para protocolar pelos prazos restantes, atualize a lista e gere uma nova versão baixando os autos.</div>';
  }
  if (d.status === 'erro') h += `<div class="alerta erro">${esc(d.mensagem || 'O processamento falhou. Tente de novo.')}</div>`;
  if (d.nova_intimacao) h += '<div class="alerta">Chegou nova intimação depois da última peça. Gere a peça de novo para considerá-la.</div>';
  if (!d.presente) h += '<div class="alerta info">Este processo saiu da lista de intimações do tribunal.</div>';
  return h;
}

// Nomes dos modelos do escritório vêm do arquivo (ex.: "peticao-busca-endereco.md").
const PALAVRAS_MODELO = { peticao: 'petição', execucao: 'execução', honorarios: 'honorários', conversao: 'conversão',
  cobranca: 'cobrança', desistencia: 'desistência', habilitacao: 'habilitação', justica: 'justiça', salario: 'salário',
  preposicao: 'preposição', declaracao: 'declaração', hipossuficiencia: 'hipossuficiência', alvara: 'alvará',
  intimacao: 'intimação', extincao: 'extinção', citacao: 'citação', endereco: 'endereço', calculos: 'cálculos',
  sentenca: 'sentença', manifestacao: 'manifestação', suspensao: 'suspensão', procuracao: 'procuração',
  diligencias: 'diligências', infrutiferas: 'infrutíferas', retro: 'retro', sisbajud: 'SISBAJUD', serasajud: 'SERASAJUD', ar: 'AR' };
function nomeModelo(arquivo) {
  const base = String(arquivo || '').split('/').pop().replace(/\.md$/i, '').replace(/^\d+[-_ ]*/, '');
  const texto = base.split(/[-_ ]+/).filter(Boolean).map(p => PALAVRAS_MODELO[p.toLowerCase()] || p).join(' ');
  return texto ? texto[0].toUpperCase() + texto.slice(1) : '';
}

function grade(principalHtml, lado) {
  return `<div class="proc-grade${lado.trim() ? '' : ' uma-coluna'}"><div class="proc-principal">${principalHtml}</div>${lado.trim() ? `<aside class="proc-lado">${lado}</aside>` : ''}</div>`;
}

function secaoAnalise(d) {
  const res = d.resultado || {};
  if (!Object.keys(res).length) return null;
  const prazo = res.prazo || {};
  const calc = res._calculo;
  const lista = (titulo, itens) => {
    const v = (itens || []).filter(x => String(x).trim());
    return v.length ? `<section class="secao"><h2>${titulo}</h2>${listaHtml(v)}</section>` : '';
  };
  const principalHtml = `<section class="secao providencia-caixa"><h2>Providência</h2>
      <p class="providencia">${esc(res.providencia || '—')}</p>
      ${res.justificativa ? `<p>${esc(res.justificativa)}</p>` : ''}
      ${res.gerar_peca === false && res.motivo_sem_peca ? `<div class="alerta">${res.depende_do_cliente ? '<strong>Depende do cliente.</strong> ' : ''}${esc(res.motivo_sem_peca)}</div>` : ''}
      ${res.ato_pendente ? `<p><strong>O que está pendente:</strong> ${esc(res.ato_pendente)}</p>` : ''}
    </section>
    ${lista('Documentos a anexar', res.documentos_anexar)}${lista('Riscos', res.riscos)}${lista('Observações', res.observacoes)}`;
  const ficha = [['Cliente', res.cliente ? res.cliente + (res.polo_cliente ? ` (${res.polo_cliente})` : '') : ''],
    ['Parte contrária', res.parte_contraria], ['Fase', res.fase], ['Modelo usado', nomeModelo(res.modelo_utilizado)]].filter(x => x[1]);
  const lado = `${prazo.termo_final_estimado || prazo.base_legal ? `<section class="secao prazo-caixa"><h2>Prazo estimado</h2>
        <div class="termo">${esc(prazo.termo_final_estimado || '—')}</div>
        ${prazo.base_legal ? `<p><span class="fraco">Base legal:</span> ${esc(prazo.base_legal)}</p>` : ''}
        ${prazo.contagem ? `<p><span class="fraco">Contagem:</span> ${esc(prazo.contagem)}</p>` : ''}
        ${prazo.observacao ? `<p class="fraco">${esc(prazo.observacao)}</p>` : ''}
        <p class="ajuda">Confira sempre o prazo no sistema do tribunal.</p></section>` : ''}
    ${ficha.length ? `<section class="secao"><h2>Ficha do processo</h2><dl class="ficha">${ficha.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl></section>` : ''}
    ${calc ? `<section class="secao"><h2>Cálculo</h2><div class="rotulo">Total até ${esc(dataISOparaBR(calc.parametros.data_calculo))}</div>
        <div class="total-grande">${moeda(calc.total)}</div>${listaHtml(calc.criterios_texto)}
        ${res.calculo?.fontes?.length ? `<div class="rotulo">Fontes dos dados</div>${listaHtml(res.calculo.fontes)}` : ''}
        ${calc.avisos?.length ? `<div class="alerta">${calc.avisos.map(esc).join('<br>')}</div>` : ''}</section>` : ''}
    ${(res.mensagem_cliente || '').trim() ? `<section class="secao"><h2>Mensagem para o cliente</h2>
        <div class="copiavel" id="msg-cliente" tabindex="-1">${esc(res.mensagem_cliente)}</div>
        <div class="linha"><button class="btn peq" data-acao="copiar" data-id="${d.id}">${icone('content-copy')}Copiar mensagem</button></div></section>` : ''}`;
  return grade(principalHtml, lado);
}

// Seção que abre e fecha; o estado aberto sobrevive às atualizações automáticas da página.
const SECOES_ABERTAS = {};
function dobravel(id, titulo, aberto, conteudo) {
  const estado = SECOES_ABERTAS[id] ?? aberto;
  return `<section class="secao"><details id="${id}" data-dobravel ${estado ? 'open' : ''}><summary><h2>${titulo}</h2></summary>${conteudo}</details></section>`;
}

function vazioPeca(simbolo, titulo, texto = '') {
  return `<div class="vazio vazio-peca">${icone(simbolo)}<strong>${esc(titulo)}</strong>${texto ? `<span>${esc(texto)}</span>` : ''}</div>`;
}

function secaoPeca(d, podeEditar) {
  const res = d.resultado || {};
  const temRes = Object.keys(res).length > 0;
  const rasc = S.rascunhos[d.id] || {};
  const dis = podeEditar ? '' : 'disabled';
  const pdf = d.arquivos.find(a => a.tipo === 'peca_pdf');
  const docx = d.arquivos.find(a => a.tipo === 'peca_docx');
  let visual, chave;
  if (pdf) {
    const url = urlArquivo(pdf) + '?ver=1';
    chave = url;
    visual = `${visualizadorPdfHtml(url, pdf.nome)}
      <a class="btn abrir-pdf" href="${url}" target="_blank" rel="noopener">${icone('open-in-new')}Abrir a peça em outra aba</a>`;
  } else if (docx) {
    chave = 'docx:' + docx.caminho;
    visual = vazioPeca('file-document-edit-outline', 'A peça foi gerada só em Word (DOCX)', 'Baixe o arquivo na lista ao lado para revisar.');
  } else if (temRes && res.gerar_peca === false) {
    chave = 'sem:' + d.versao;
    visual = vazioPeca('file-document-edit-outline', 'A análise concluiu que não há peça a protocolar',
      'O motivo está na aba Análise. Se quiser a peça mesmo assim, descreva o pedido em “Ajustar a peça”.');
  } else if (ANDAMENTO.has(d.status)) {
    chave = 'andamento';
    visual = vazioPeca('loading', 'A peça está sendo preparada', 'Esta página se atualiza sozinha.');
  } else {
    chave = 'nada';
    visual = vazioPeca('file-document-edit-outline', 'Ainda não há peça',
      'Use “Gerar peça” no alto da página. Para direcionar a redação, escreva antes a orientação ao lado.');
  }
  const rotulos = { peca_pdf: 'Peça · PDF', peca_docx: 'Peça · Word', calculo_pdf: 'Demonstrativo · PDF', calculo_docx: 'Demonstrativo · Word',
    relatorio: 'Relatório da análise', pacote: 'Resumo dos autos', documentos: 'Documentos dos autos (ZIP)', processo_completo: 'Processo completo · PDF' };
  const arquivos = d.arquivos.length ? `<section class="secao"><div class="cab-secao"><h2>Arquivos</h2>
      ${d.arquivos.length > 1 ? `<button class="btn peq fantasma" data-acao="zip" data-id="${d.id}">${icone('download-outline')}Baixar todos</button>` : ''}</div>
      <div class="arquivos">${d.arquivos.map(a => arquivoHtml(a, rotulos[a.tipo])).join('')}</div></section>` : '';
  const ajuste = temRes && res.gerar_peca !== undefined ? `<section class="secao" id="ajuste-peca"><h2>Ajustar a peça</h2>
      <textarea aria-label="O que deve mudar na peça" data-rascunho="adendo" rows="4" ${dis}
        placeholder="Descreva o que deve mudar. Ex.: incluir pedido de SERASAJUD; retirar o pedido de multa.">${esc(rasc.adendo || '')}</textarea>
      <label class="check"><input type="checkbox" data-rascunho="recoletar" ${rasc.recoletar ? 'checked' : ''} ${dis}> Baixar os autos de novo antes</label>
      <label class="check"><input type="checkbox" data-rascunho="salvar_regra" ${rasc.salvar_regra ? 'checked' : ''} ${dis}> Usar também nas próximas peças</label>
      <p class="ajuda" data-so-com-regra ${rasc.salvar_regra ? '' : 'hidden'}>Depois da nova versão, a IA redige a regra completa a partir deste ajuste, escolhe o escopo e a cadastra no Aprendizado.</p>
      <div class="linha fim"><button class="btn primario" data-acao="ajustar" data-id="${d.id}" ${dis}>Gerar nova versão</button></div></section>` : '';
  const textoOrientacao = rasc.orientacao ?? d.orientacao ?? '';
  // Antes da primeira peça, a orientação fica aberta; depois, recolhida se estiver vazia (o ajuste é o caminho usual).
  const orientacao = dobravel('orientacao-peca', 'Orientação para a IA', !temRes || !!textoOrientacao.trim(), `
      <p class="ajuda">Vale para todas as gerações deste processo e prevalece sobre as instruções padrão.</p>
      <textarea aria-label="Orientação para a IA" data-rascunho="orientacao" rows="3" ${dis}
        placeholder="Ex.: pedir busca de endereço; redigir contrarrazões à apelação.">${esc(textoOrientacao)}</textarea>
      <div class="linha fim"><button class="btn peq" data-acao="salvar-orientacao" data-id="${d.id}" ${dis}>Salvar orientação</button></div>`);
  const regra = (res.regra_sugerida || '').trim() ? dobravel('regra-peca', 'Regra sugerida pela IA', rasc.regra !== undefined, `
      <p class="ajuda">Revise se quiser. A IA redige a regra completa, escolhe o escopo e a cadastra no Aprendizado para as próximas peças.</p>
      <textarea aria-label="Regra sugerida" data-rascunho="regra" rows="3">${esc(rasc.regra ?? res.regra_sugerida)}</textarea>
      <div class="linha fim"><button class="btn peq" data-acao="salvar-regra" data-id="${d.id}">${icone('bookmark-plus-outline')}Gerar nova regra</button></div>`) : '';
  const versoes = (d.versoes || []).length > 1 ? `<section class="secao"><h2>Versões</h2>${d.versoes.map((v) => {
    const pdfVersao = (v.arquivos || []).find((a) => a.tipo === 'peca_pdf');
    return `<div class="versao"><strong>v${v.versao}</strong><span class="versao-desc">${esc(v.adendo || (v.versao === 1 ? 'Primeira versão' : 'Nova geração'))}
        <small class="fraco">${esc(quando(v.criado_em))}${v.usuario ? ` · ${esc(v.usuario)}` : ''}${v.versao === d.versao ? ' · atual' : ''}</small></span>
      ${pdfVersao ? `<a class="btn peq" href="${urlArquivo(pdfVersao)}?ver=1" target="_blank" rel="noopener">PDF</a>` : ''}</div>`;
  }).join('')}</section>` : '';
  const lado = temRes ? arquivos + ajuste + orientacao + regra + versoes : orientacao + arquivos;
  return { chave: chave + '|' + d.versao, visual, lado };
}

function atualizarPainelPeca(painel, partes) {
  if (!$('.peca-visual', painel)) painel.innerHTML = '<div class="peca-layout"><div class="peca-visual"></div><aside class="peca-lado"></aside></div>';
  const visual = $('.peca-visual', painel);
  if (visual.dataset.chave !== partes.chave) {      // a peça só recarrega quando muda de arquivo
    fecharVisualizadores(visual);
    visual.innerHTML = partes.visual;
    visual.dataset.chave = partes.chave;
    montarVisualizadores(visual);
  }
  $('.peca-lado', painel).innerHTML = partes.lado;
}

function secaoIntimacoes(d) {
  const proj = d.sistema === 'projudi';
  const lista = (d.intimacoes || []).map((it, k) => intimacaoHtml(it, proj, d, proj ? d.renuncia_atos?.[k] : undefined)).join('')
    || '<p class="fraco">Sem dados da lista do tribunal.</p>';
  return grade(`<section class="secao"><h2>Intimações</h2>${lista}</section>`, secaoProtocolo(d) + secaoRenuncia(d));
}

function secaoProtocolo(d) {
  if (ehEproc(d.sistema)) return secaoProtocoloEproc(d);
  const protocolos = d.protocolos || [];
  const atual = protocolos.find((p) => p.assinatura === d.assinatura);
  const anteriores = protocolos.filter((p) => p !== atual && (p.recibo || p.estado === 'incerto' || (p.estado === 'falhou' && p.ciencia)));
  if (!atual && !anteriores.length) return '';
  const registro = (p) => {
    const autor = p.usuario ? ' · ' + esc(p.usuario) : '';
    const urgencia = p.urgente ? '<span class="selo-urgencia">Enviado com pedido de urgência</span>' : '';
    if (p.recibo) return `<div class="registro"><strong>Protocolo ${esc(p.recibo)}</strong>${urgencia}<small class="fraco">${esc(quando(p.atualizado_em))} · versão ${p.versao}${autor}</small></div>`;
    if (p.estado === 'incerto') return `<div class="alerta">${esc(p.mensagem)}
      ${p.usuario_id === S.eu.id || S.eu.admin ? `<div class="linha"><button class="btn peq" data-acao="registrar-recibo" data-id="${d.id}" data-prot="${p.id}">Registrar o protocolo do Projudi</button>
      <button class="btn peq" data-acao="liberar-reenvio" data-id="${d.id}" data-prot="${p.id}">Conferi: o movimento não foi feito</button></div>` : ''}</div>`;
    if (p.estado !== 'falhou') return '';
    const correndo = p.ciencia ? ' <strong>A intimação foi aberta pelo sistema: o prazo está correndo.</strong>' : '';
    return `<p class="alerta erro">${esc(p.mensagem)}${correndo}<br><small>${esc(quando(p.atualizado_em))} · versão ${p.versao}${autor}</small></p>`;
  };
  return `<section class="secao" id="protocolo-processo" tabindex="-1"><h2>Protocolo no Projudi</h2>${atual ? registro(atual) : ''}
    ${anteriores.length ? '<h3>Protocolos anteriores</h3>' + anteriores.map(registro).join('') : ''}</section>`;
}

function secaoRenuncia(d) {
  if (d.sistema !== 'projudi' || !d.renuncias?.length) return '';
  return `<section class="secao" id="renuncia-processo" tabindex="-1"><h2>Renúncia de prazo</h2>
    ${d.renuncias.map(r => `<div class="intim"><strong>${esc(r.ato.evento)}</strong>
      <div class="fraco">${esc(r.ato.data_envio)} · ${esc(r.ato.linhas?.[0] || r.ato.parte_juizo)}</div>
      <p>${esc(r.mensagem)} ${r.recibo ? '<strong>Protocolo ' + esc(r.recibo) + '</strong>' : ''}</p>
      <small class="fraco">${esc(quando(r.atualizado_em))}${r.usuario ? ' · ' + esc(r.usuario) : ''}</small>
      ${r.estado === 'incerto' && (S.eu.admin || r.usuario_id === S.eu.id) ? `<div class="linha">
        <button class="btn peq" data-acao="registrar-recibo" data-id="${d.id}" data-renuncia-id="${r.id}">Registrar o protocolo do Projudi</button>
        <button class="btn peq" data-acao="liberar-reenvio" data-id="${d.id}" data-renuncia-id="${r.id}">Conferi: a renúncia não foi feita</button></div>` : ''}</div>`).join('')}</section>`;
}

function secaoAutos(d) {
  const c = d.coleta;
  if (!c) return null;
  const item = (x) => {
    const nome = `${esc(x.ref)} · ${esc(x.rotulo)}`;
    const doc = x.arquivo ? `<a href="/api/processos/${d.id}/documentos/${encodeURIComponent(x.arquivo)}" target="_blank" rel="noopener">${nome}</a>` : nome;
    const marca = x.sem_texto ? ' <span class="tag">Sem texto legível</span>' : x.ocr ? ' <span class="tag azul">Escaneado</span>' : '';
    return `<li${x.motivo ? ` title="${esc(x.motivo)}"` : ''}>${doc}${marca}${x.data ? ` <span class="fraco">${esc(x.data)}</span>` : ''}</li>`;
  };
  const integra = c.documentos.filter((x) => x.integra !== false);
  const demais = c.documentos.filter((x) => x.integra === false);
  const completo = d.arquivos.filter((a) => a.tipo === 'processo_completo');
  const resumo = [c.coletado_em ? 'Baixados ' + quando(c.coletado_em) : '',
    `${c.documentos.length} ${c.documentos.length === 1 ? 'documento' : 'documentos'}`, c.paginas ? `${c.paginas} páginas` : '',
    c.origem === 'exportacao' ? 'processo completo exportado pelo tribunal' : 'documentos lidos um a um'].filter(Boolean).join(' · ');
  const lado = `<section class="secao"><h2>Sobre os autos</h2><p>${esc(resumo)}</p>
      <p class="ajuda">A IA lê por inteiro os documentos mais relevantes (decisões recentes, pesquisas, inicial, título, cálculos). Os demais ficam disponíveis para consulta.</p>
      ${completo.map(a => `<a class="btn peq" href="${urlArquivo(a)}?ver=1" target="_blank" rel="noopener">${icone('open-in-new')}${esc(a.rotulo || 'Processo completo')}</a>`).join(' ')}</section>
    ${c.avisos.length ? `<section class="secao"><h2>Avisos da coleta</h2><div class="alerta">${c.avisos.map(esc).join('<br>')}</div></section>` : ''}`;
  const principalHtml = `<section class="secao"><h2>Lidos por inteiro pela IA <span class="cont">${integra.length}</span></h2>
      ${integra.length ? `<ul class="lista docs-coletados">${integra.map(item).join('')}</ul>` : '<p class="fraco">Nenhum.</p>'}</section>
    ${demais.length ? `<section class="secao"><details><summary><h2>Demais documentos dos autos <span class="cont">${demais.length}</span></h2></summary>
      <ul class="lista docs-coletados">${demais.map(item).join('')}</ul></details></section>` : ''}`;
  return grade(principalHtml, lado);
}


async function copiarTexto(texto) {
  try {
    await navigator.clipboard.writeText(texto);
    return true;
  } catch { /* Sem permissão de área de transferência: tenta a cópia pela seleção. */ }
  const area = document.createElement('textarea');
  area.value = texto;
  area.setAttribute('readonly', '');
  area.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
  document.body.append(area);
  area.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { ok = false; }
  area.remove();
  return ok;
}

function recarregarTela() {
  if (!S.eu) return;
  if (S.pagina === 'intimacoes') carregarFila(true);
  else if (S.pagina === 'processo') { S.assinaturaProcesso = ''; carregarProcesso(true); }
}

async function executarAcaoProcesso(id, b) {
  const acao = b.dataset.acao;
  const naPagina = S.pagina === 'processo' && S.processo === id;
  const campo = (k) => (naPagina ? $(`#pagina-processo [data-rascunho="${k}"]`) : null);
  const valor = (k) => {
    const el = campo(k);
    return el ? (el.type === 'checkbox' ? el.checked : el.value) : (S.rascunhos[id] || {})[k];
  };
  const item = naPagina ? S.dadosProcesso : S.itens.find(i => i.id === id);
  try {
    switch (acao) {
      case 'zip': await baixarPost('/api/zip', { ids: [id] }, 'pecas.zip'); return;
      case 'protocolar': await abrirProtocoloLote([id], item?.sistema || S.sistema); return;
      case 'renunciar':
        if (b.dataset.chave) { await abrirRenuncia(id, b.dataset.chave); return; }
        if (ehEproc(item?.sistema || S.sistema)) { await abrirRenunciaEproc(id); return; }
        // Várias intimações com renúncia possível: cada uma tem o próprio botão na aba Intimações.
        if (naPagina) {
          mudarAbaProcesso('intimacoes');
          $('#pagina-processo [data-acao="renunciar"][data-chave]')?.focus();
        } else location.hash = `processo/${id}/intimacoes`;
        return;
      case 'conferir':
        if (naPagina) {
          mudarAbaProcesso('intimacoes');
          ($('#protocolo-processo') || $('#renuncia-processo'))?.focus();
        } else location.hash = `processo/${id}/intimacoes`;
        return;
      case 'registrar-recibo': case 'liberar-reenvio': {
        const eproc = ehEproc(item?.sistema);
        let dados;
        if (acao === 'registrar-recibo') {
          const confirmacao = await perguntar(eproc ? `Qual é o número do evento ${b.dataset.renunciaEproc ? 'da renúncia' : 'da petição'} nos autos do eproc?`
            : 'Digite o número do protocolo deste movimento no Projudi ou cole a mensagem “Operação realizada com sucesso. Protocolo: …”.', 'Registrar confirmação', { campo: 'Número ou mensagem do tribunal' });
          if (!confirmacao) return;
          dados = { confirmacao };
        } else {
          const tribunal = NOME_SIS[item?.sistema] || (eproc ? 'eproc' : 'Projudi');
          const ato = b.dataset.renunciaId || b.dataset.renunciaEproc ? 'a renúncia não foi registrada' : 'o movimento não foi concluído';
          if (!await perguntar(`Você abriu o processo no ${tribunal} e confirmou que ${ato}? Isso libera um novo envio.`, 'Liberar novo envio')) return;
          dados = { sem_movimento: true };
        }
        const operacao = b.dataset.renunciaId ? `renuncias/${b.dataset.renunciaId}` : `protocolos/${b.dataset.prot}`;
        await POST(`/api/processos/${id}/${operacao}/conferir`, dados);
        aviso('Conferência registrada.', 'ok');
        break;
      }
      case 'copiar': {
        const texto = naPagina ? item?.resultado?.mensagem_cliente : (await GET(`/api/processos/${id}`)).resultado?.mensagem_cliente;
        if (!texto) { aviso('A mensagem para o cliente não está disponível.'); return; }
        if (await copiarTexto(texto)) { aviso('Mensagem copiada.', 'ok'); return; }
        const caixa = $('#msg-cliente');
        if (caixa) {
          const faixa = document.createRange();
          faixa.selectNodeContents(caixa);
          window.getSelection().removeAllRanges();
          window.getSelection().addRange(faixa);
          caixa.focus();
          aviso('Mensagem selecionada. Use o comando Copiar do navegador.');
        } else aviso('Não foi possível copiar. Abra o processo e copie a mensagem na aba Análise.', 'erro');
        return;
      }
      case 'salvar-orientacao':
        await POST(`/api/processos/${id}/orientacao`, { texto: valor('orientacao') || '' });
        aviso('Orientação salva.', 'ok');
        break;
      case 'gerar': case 'coletar': case 'analisar': {
        const r = await POST('/api/processar', { ids: [id], modo: acao, orientacao: campo('orientacao') ? valor('orientacao') : undefined });
        if (r.enfileirados.length) aviso(acao === 'coletar' ? 'Processo na fila para baixar os autos.' : 'Processo na fila para gerar a peça.', 'ok');
        else if (r.bloqueados.length) aviso(`O processo está com ${r.bloqueados[0].por}.`, 'erro');
        else aviso('O processo já está em andamento.');
        break;
      }
      case 'ajustar': {
        const adendo = (valor('adendo') || '').trim();
        if (adendo.length < 3) { aviso('Descreva o ajuste desejado.', 'erro'); campo('adendo')?.focus(); return; }
        await POST(`/api/processos/${id}/ajustar`, { adendo, salvar_regra: !!valor('salvar_regra'), recoletar: !!valor('recoletar') });
        delete S.rascunhos[id];
        aviso('Nova versão na fila.', 'ok');
        break;
      }
      case 'salvar-regra': {
        const rotulo = b.innerHTML;
        b.disabled = true;
        b.innerHTML = `${icone('loading')}Gerando a regra…`;
        try {
          const r = await POST(`/api/processos/${id}/regra`, { texto: valor('regra') || '' });
          aviso(resumoRegrasGeradas(r) + ' Ela vale para as próximas peças.', 'ok');
        } finally { if (b.isConnected) { b.disabled = false; b.innerHTML = rotulo; } }
        break;
      }
      case 'reservar': case 'assumir': case 'liberar': {
        if (acao === 'assumir' && !await perguntar('Assumir este processo? O outro usuário deixa de ser o responsável.', 'Assumir processo')) return;
        if (acao === 'liberar' && item?.prazo_correndo && !await perguntar('O sistema abriu a intimação deste processo e o protocolo não terminou: o prazo está correndo. Liberar mesmo assim?', 'Liberar processo')) return;
        const anterior = b.dataset.responsavel ? Number(b.dataset.responsavel) : null;
        await mudarResponsavel(id, acao, anterior);
        aviso(acao === 'liberar' ? 'Processo liberado para a equipe.' : 'Processo reservado para você.', 'ok');
        break;
      }
      case 'cancelar':
        if (!await perguntar('Cancelar o processamento deste processo?', 'Cancelar processamento')) return;
        await POST(`/api/processos/${id}/cancelar`);
        break;
      default: return;
    }
    recarregarTela();
  } catch (err) {
    falha(err);
    if (S.eu && ACOES_CADEADO.has(acao)) recarregarTela();
  }
}

// ================================================================ CÁLCULOS
function calcPadrao(o) {
  return {
    criterio: 'legal', indice: (o && o.indice_padrao) || 'ipca15', indice_anterior: '', metodo_correcao: (o && o.metodo_padrao) || 'pro_rata',
    taxa_anterior: '1', taxa_posterior: '1', data_calculo: horarioBrasil().dia, autos: '', credor: '', devedor: '',
    parcelas: [{ descricao: '', valor: '', data: '', juros_desde: '', sem_juros: false }], abatimentos: [], multa: false, honorarios: false,
    acrescimos: [],
  };
}

async function paginaCalculos() {
  $('#principal').innerHTML = tituloPagina('Cálculo judicial') + `<div class="calc-layout"><div>
    <div id="calc-form"><p class="estado-lista" role="status">Carregando os critérios…</p></div>
    <div id="calc-res"></div></div><aside id="calc-lado" aria-label="Índices oficiais"></aside></div>`;
  const form = $('#calc-form');
  let o;
  try { o = await GET('/api/calculo/opcoes'); } catch (e) { form.textContent = e.message; return; }
  if (!form.isConnected) return;
  S.calcOpcoes = o;
  if (!S.calc) S.calc = calcPadrao(o);
  renderCalcForm();
  renderIndices(o.status_indices);
}

function renderCalcForm() {
  const c = S.calc;
  const o = S.calcOpcoes;
  const opt = (lista, atual) => lista.map((x) => `<option value="${esc(x.id)}" ${x.id === atual ? 'selected' : ''}>${esc(x.nome)}</option>`).join('');
  const crit = o.criterios.find((x) => x.id === c.criterio) || o.criterios[0];
  const usaAnt = crit.juros_anterior === 'fixo';
  const usaPos = crit.juros_posterior === 'fixo';
  $('#calc-form').innerHTML = `<div class="cartao"><div class="cab"><h2>Critérios</h2></div><div class="corpo grade">
    <label class="campo"><span>Critério de juros</span><select data-c="criterio">${opt(o.criterios, c.criterio)}</select><small>${esc(crit.descricao)}</small></label>
    <div class="grade c4">
      <label class="campo"><span>Índice de correção</span><select data-c="indice">${opt(o.indices, c.indice)}</select></label>
      <label class="campo"><span>Índice até 29/08/2024</span><select data-c="indice_anterior"><option value="">O mesmo</option>${opt(o.indices, c.indice_anterior)}</select></label>
      <label class="campo"><span>Correção</span><select data-c="metodo_correcao">${opt(o.metodos, c.metodo_correcao)}</select></label>
      <label class="campo"><span>Data do cálculo</span><input type="date" data-c="data_calculo" value="${esc(c.data_calculo)}"></label>
    </div>
    ${usaAnt || usaPos ? `<div class="grade c4">
      ${usaAnt ? `<label class="campo"><span>Juros ${usaPos ? '' : 'até 29/08/2024 '}(% ao mês)</span><input type="text" data-c="taxa_anterior" value="${esc(c.taxa_anterior)}"></label>` : ''}
      ${usaPos && usaAnt ? `<label class="campo"><span>Juros desde 30/08/2024 (% ao mês)</span><input type="text" data-c="taxa_posterior" value="${esc(c.taxa_posterior)}"></label>` : ''}
    </div>` : ''}
    <div class="grade c3">
      <label class="campo"><span>Autos (opcional)</span><input type="text" data-c="autos" value="${esc(c.autos)}"></label>
      <label class="campo"><span>Credor (opcional)</span><input type="text" data-c="credor" value="${esc(c.credor)}"></label>
      <label class="campo"><span>Devedor (opcional)</span><input type="text" data-c="devedor" value="${esc(c.devedor)}"></label>
    </div></div></div>

    <div class="cartao"><div class="cab"><h2>Parcelas</h2><div class="espaco"></div><button class="btn peq" data-calc="add-parcela">+ Parcela</button></div><div class="corpo">
      <table class="tab-editavel"><thead><tr><th>Descrição</th><th>Valor (R$)</th><th>Data-base da correção</th><th>Juros desde</th><th></th><th></th></tr></thead>
      <tbody>${c.parcelas.map((p, i) => `<tr>
        <td class="desc" data-rot="Descrição"><input type="text" aria-label="Descrição da parcela ${i + 1}" data-p="${i}" data-k="descricao" value="${esc(p.descricao)}" placeholder="Ex.: Valor da condenação"></td>
        <td class="peq" data-rot="Valor (R$)"><input type="text" aria-label="Valor da parcela ${i + 1} em reais" inputmode="decimal" data-p="${i}" data-k="valor" value="${esc(p.valor)}" placeholder="0,00"></td>
        <td class="peq" data-rot="Data-base da correção"><input type="date" aria-label="Data-base da parcela ${i + 1}" data-p="${i}" data-k="data" value="${esc(p.data)}"></td>
        <td class="peq" data-rot="Juros desde"><input type="date" aria-label="Início dos juros da parcela ${i + 1}" data-p="${i}" data-k="juros_desde" value="${esc(p.juros_desde)}" ${p.sem_juros ? 'disabled' : ''}></td>
        <td class="ck"><label class="check" title="Sem juros (ex.: custas)"><input type="checkbox" data-p="${i}" data-k="sem_juros" ${p.sem_juros ? 'checked' : ''}> sem juros</label></td>
        <td class="mini"><button class="btn-icone" data-calc="rem-parcela" data-i="${i}" aria-label="Remover parcela ${i + 1}" title="Remover parcela">${icone('close')}</button></td></tr>`).join('')}</tbody></table>
      <p class="ajuda" style="margin:8px 0 0">Juros desde: citação, vencimento, evento danoso ou trânsito em julgado, conforme o título.</p>
    </div></div>

    <div class="cartao"><div class="cab"><h2>Abatimentos</h2><div class="espaco"></div><button class="btn peq" data-calc="add-abat">+ Pagamento</button></div><div class="corpo">
      ${c.abatimentos.length ? `<table class="tab-editavel"><thead><tr><th>Descrição</th><th>Valor (R$)</th><th>Data</th><th></th></tr></thead>
      <tbody>${c.abatimentos.map((a, i) => `<tr>
        <td class="desc" data-rot="Descrição"><input type="text" aria-label="Descrição do pagamento ${i + 1}" data-a="${i}" data-k="descricao" value="${esc(a.descricao)}" placeholder="Ex.: Depósito judicial"></td>
        <td class="peq" data-rot="Valor (R$)"><input type="text" aria-label="Valor do pagamento ${i + 1} em reais" inputmode="decimal" data-a="${i}" data-k="valor" value="${esc(a.valor)}" placeholder="0,00"></td>
        <td class="peq" data-rot="Data"><input type="date" aria-label="Data do pagamento ${i + 1}" data-a="${i}" data-k="data" value="${esc(a.data)}"></td>
        <td class="mini"><button class="btn-icone" data-calc="rem-abat" data-i="${i}" aria-label="Remover pagamento ${i + 1}" title="Remover pagamento">${icone('close')}</button></td></tr>`).join('')}</tbody></table>`
      : '<span class="fraco">Nenhum pagamento. Os abatimentos são imputados primeiro nos juros (art. 354 do CC).</span>'}
    </div></div>

    <div class="cartao"><div class="cab"><h2>Acréscimos</h2></div><div class="corpo grade">
      <div class="linha">
        <label class="check"><input type="checkbox" data-c="multa" ${c.multa ? 'checked' : ''}> Multa de 10% (art. 523, § 1º, do CPC)</label>
        <label class="check"><input type="checkbox" data-c="honorarios" ${c.honorarios ? 'checked' : ''}> Honorários de 10% (art. 523, § 1º, do CPC)</label>
      </div>
      <div class="linha fim">
        <button class="btn" data-calc="limpar">Limpar</button>
        <button class="btn" data-calc="documento">Gerar demonstrativo (PDF e DOCX)</button>
        <button class="btn primario" data-calc="calcular">Calcular</button>
      </div></div></div>`;
  const f = $('#calc-form');
  f.oninput = f.onchange = (e) => {
    const t = e.target;
    const v = t.type === 'checkbox' ? t.checked : t.value;
    if (t.dataset.c) {
      S.calc[t.dataset.c] = v;
      if (t.dataset.c === 'criterio' && e.type === 'change') { renderCalcForm(); $('[data-c=criterio]', f).focus(); }
    } else if (t.dataset.p) {
      S.calc.parcelas[+t.dataset.p][t.dataset.k] = v;
      if (t.dataset.k === 'sem_juros' && e.type === 'change') {
        renderCalcForm();
        $(`[data-p="${t.dataset.p}"][data-k=sem_juros]`, f).focus();
      }
    } else if (t.dataset.a) S.calc.abatimentos[+t.dataset.a][t.dataset.k] = v;
  };
  f.onclick = (e) => {
    const b = e.target.closest('[data-calc]');
    if (!b) return;
    const a = b.dataset.calc;
    if (a === 'add-parcela') S.calc.parcelas.push({ descricao: '', valor: '', data: '', juros_desde: '', sem_juros: false });
    else if (a === 'rem-parcela') { S.calc.parcelas.splice(+b.dataset.i, 1); if (!S.calc.parcelas.length) S.calc.parcelas.push({ descricao: '', valor: '', data: '', juros_desde: '', sem_juros: false }); }
    else if (a === 'add-abat') S.calc.abatimentos.push({ descricao: '', valor: '', data: '' });
    else if (a === 'rem-abat') S.calc.abatimentos.splice(+b.dataset.i, 1);
    else if (a === 'limpar') { S.calc = calcPadrao(S.calcOpcoes); $('#calc-res').innerHTML = ''; }
    else if (a === 'calcular') { executarCalculo(false); return; }
    else if (a === 'documento') { executarCalculo(true); return; }
    renderCalcForm();
    const foco = a === 'add-parcela' ? `[data-p="${S.calc.parcelas.length - 1}"][data-k=descricao]`
      : a === 'add-abat' ? `[data-a="${S.calc.abatimentos.length - 1}"][data-k=descricao]`
      : a === 'rem-parcela' ? '[data-calc=add-parcela]' : a === 'rem-abat' ? '[data-calc=add-abat]' : '[data-c=criterio]';
    $(foco, f).focus();
  };
}

function specCalculo() {
  const c = S.calc;
  const acrescimos = [];
  if (c.multa) acrescimos.push({ descricao: 'Multa (art. 523, § 1º, do CPC)', percentual: 10 });
  if (c.honorarios) acrescimos.push({ descricao: 'Honorários advocatícios (art. 523, § 1º, do CPC)', percentual: 10 });
  return {
    criterio: c.criterio, indice: c.indice, indice_anterior: c.indice_anterior || undefined, metodo_correcao: c.metodo_correcao,
    taxa_anterior: c.taxa_anterior, taxa_posterior: c.taxa_posterior, data_calculo: c.data_calculo,
    autos: c.autos, credor: c.credor, devedor: c.devedor,
    parcelas: c.parcelas.filter((p) => String(p.valor).trim()).map((p) => ({ descricao: p.descricao, valor: p.valor, data: p.data, juros_desde: p.sem_juros ? null : (p.juros_desde || null), sem_juros: p.sem_juros })),
    abatimentos: c.abatimentos.filter((a) => String(a.valor).trim()),
    acrescimos,
  };
}

async function executarCalculo(documento) {
  const destino = $('#calc-res');
  try {
    const spec = specCalculo();
    let r;
    let arquivos = [];
    if (documento) {
      const d = await POST('/api/calculo/documento', spec);
      r = d.resultado;
      arquivos = d.arquivos;
    } else r = await POST('/api/calculo', spec);
    if (destino.isConnected) renderResultadoCalc(r, arquivos);
  } catch (e) { falha(e); }
}

function renderResultadoCalc(r, arquivos) {
  const p = r.parametros;
  const dataCalc = dataISOparaBR(p.data_calculo);
  const t = r.totais_parcelas;
  const info = [['Autos nº', p.autos], ['Credor', p.credor], ['Devedor', p.devedor]].filter((x) => x[1])
    .concat(r.criterios_texto.map((f) => { const i = f.indexOf(': '); return [f.slice(0, i), f.slice(i + 2)]; }));
  const linhas = r.parcelas.map((l, i) => `<tr><td>${i + 1}</td><td>${esc(l.descricao)}</td><td>${esc(dataISOparaBR(l.data))}</td>
    <td class="v">${num(l.valor, 2)}</td><td class="v">${num(l.valor_corrigido, 2)}</td><td class="v">${num(l.juros_valor, 2)}</td>
    <td>${l.juros_desde ? `${esc(dataISOparaBR(l.juros_desde))} a ${esc(dataCalc)}` : '<span class="fraco">sem juros</span>'}</td>
    <td class="v">${num(l.total, 2)}</td></tr>`).join('');
  const abat = r.abatimentos.length ? `<h3>Abatimentos</h3><div class="planilha-rolagem"><table><thead><tr><th scope="col">Data</th><th scope="col">Descrição</th>
      <th scope="col" class="v">Valor pago</th><th scope="col" class="v">Imputado nos juros</th><th scope="col" class="v">Imputado no capital</th></tr></thead>
    <tbody>${r.abatimentos.map((a) => `<tr><td>${esc(dataISOparaBR(a.data))}</td><td>${esc(a.descricao)}</td><td class="v">${num(a.valor, 2)}</td>
      <td class="v">${num(a.juros, 2)}</td><td class="v">${num(a.capital, 2)}</td></tr>`).join('')}</tbody></table></div>` : '';
  const resumo = [
    ...(r.abatimentos.length ? [['Total das parcelas atualizadas', r.bruto, ''], ['(-) Abatimentos atualizados', -r.abatido, '']] : []),
    ['Subtotal', r.subtotal, 'subtotal'],
    ...r.acrescimos.map((a) => [`${a.descricao} (${num(a.percentual, 2)}%)`, a.valor, '']),
  ];
  $('#calc-res').innerHTML = `<section class="cartao planilha" aria-labelledby="planilha-titulo"><div class="corpo">
      <div class="planilha-topo"><h2 id="planilha-titulo" tabindex="-1">Planilha de débitos judiciais</h2>
        ${arquivos.length ? `<div class="arquivos">${arquivos.map((a) => arquivoHtml(a)).join('')}</div>` : ''}</div>
      ${r.avisos.length ? `<div class="alerta">${r.avisos.map(esc).join('<br>')}</div>` : ''}
      <dl class="planilha-info">${info.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>
      <div class="planilha-rolagem"><table class="planilha-parcelas"><thead><tr><th scope="col">Nº</th><th scope="col">Descrição</th><th scope="col">Data</th>
        <th scope="col" class="v">Valor original</th><th scope="col" class="v">Valor corrigido</th><th scope="col" class="v">${esc(r.rotulo_juros)}</th>
        <th scope="col">Período dos juros</th><th scope="col" class="v">Total</th></tr></thead>
        <tbody>${linhas}</tbody>
        <tfoot><tr><th scope="row" colspan="3">Totais</th><td class="v">${num(t.valor, 2)}</td><td class="v">${num(t.valor_corrigido, 2)}</td>
          <td class="v">${num(t.juros_valor, 2)}</td><td></td><td class="v">${num(t.total, 2)}</td></tr></tfoot></table></div>
      ${abat}
      <div class="planilha-resumo"><dl>${resumo.map(([k, v, c]) => `<div class="${c}"><dt>${esc(k)}</dt><dd>${moeda(v)}</dd></div>`).join('')}</dl>
        <div class="planilha-total"><span>Total geral</span><strong>${moeda(r.total)}</strong></div>
        <p class="fraco">${esc(r.placeholders.TOTAL_CALCULO)}, atualizado até ${esc(dataCalc)}.</p></div>
    </div></section>`;
  $('#calc-res').scrollIntoView({ block: 'start' });
  $('#planilha-titulo').focus({ preventScroll: true });
}

function renderIndices(st) {
  const nomes = { ipca15: 'IPCA-15', selic: 'Selic mensal', taxa_legal: 'Taxa legal', ipca: 'IPCA', inpc: 'INPC' };
  $('#calc-lado').innerHTML = `<div class="cartao"><div class="cab"><h2>Índices oficiais</h2><div class="espaco"></div>
      <button class="btn peq" id="atualizar-indices">Atualizar</button></div><div class="corpo">
      ${st.series.map((s) => `<div class="serie"><div><strong>${esc(nomes[s.serie] || s.nome)}</strong><div class="fraco" style="font-size:12px">${esc(s.fonte || 'sem dados')}</div></div>
        <div style="text-align:right">${s.fim ? `<div>${esc(s.fim.slice(5) + '/' + s.fim.slice(0, 4))}: <strong>${num(s.ultimo_valor, s.serie === 'taxa_legal' ? 6 : (s.serie === 'selic' ? 4 : 2))}%</strong></div><div class="fraco" style="font-size:12px">${esc(s.meses)} meses desde ${esc(s.inicio ? s.inicio.slice(0, 4) : '')}</div>` : '<span class="fraco">—</span>'}</div></div>`).join('')}
      <p class="ajuda" style="margin:10px 0 0">${st.atualizado_em ? `Atualizados ${esc(quando(st.atualizado_em))}. ` : 'Ainda não atualizados. '}Atualização automática a cada 12 horas (BCB e IBGE).</p>
    </div></div>`;
  $('#atualizar-indices').addEventListener('click', async () => {
    try {
      await POST('/api/indices/atualizar');
      aviso('Atualizando os índices…');
      setTimeout(async () => { try { const o = await GET('/api/calculo/opcoes'); if (S.pagina === 'calculos') renderIndices(o.status_indices); } catch (e) { /* */ } }, 30000);
    } catch (e) { falha(e); }
  });
}

// ================================================================ APRENDIZADO
function paginaAprendizado() {
  $('#principal').innerHTML = tituloPagina('Aprendizado', 'Regras do escritório que orientam a geração das próximas peças.')
    + cartao('Nova regra', `<form class="grade" id="form-regra">
      ${campo('Texto da nova regra', `<textarea id="nova-regra" rows="4" required aria-describedby="ajuda-nova-regra"
        placeholder="Ex.: nos pedidos de penhora, pedir primeiro o SISBAJUD na modalidade teimosinha por 30 dias."></textarea>`)}
      <p class="ajuda" id="ajuda-nova-regra">Descreva a regra com as suas palavras. A IA interpreta o pedido, confere com as instruções
        e as regras que já conhece, redige o texto completo e detalhado e escolhe o escopo. Só o texto redigido por ela é cadastrado.</p>
      <div class="linha acoes-regra"><button type="submit" class="btn primario" id="criar-regra">${icone('bookmark-plus-outline')}Gerar nova regra</button>
        <span class="muted" id="estado-regra" role="status"></span></div></form>`)
    + cartao('Regras cadastradas', `<div id="lista-regras" class="lista-regras">${esqueleto(3, 'Carregando as regras…')}</div>`, {
      extra: `<span class="muted" id="qtd-regras" role="status"></span><div class="espaco"></div>
        <a class="btn peq" href="/api/regras/exportar">${icone('download-outline')}Exportar (.md)</a>`, classe: 'rente' });
  $('#form-regra').onsubmit = async (e) => {
    e.preventDefault();
    const campo = $('#nova-regra');
    const botao = $('#criar-regra');
    const estado = $('#estado-regra');
    if (botao.disabled) return;
    botao.disabled = campo.readOnly = true;
    estado.textContent = 'A IA está redigindo a regra. Isso pode levar alguns minutos…';
    try {
      const r = await POST('/api/regras', { texto: campo.value });
      campo.value = '';
      aviso(resumoRegrasGeradas(r), 'ok');
      if (campo.isConnected) carregarRegras(r.regras.map(x => x.id));
    } catch (err) { falha(err); }
    finally { botao.disabled = campo.readOnly = false; estado.textContent = ''; }
  };
  $('#lista-regras').addEventListener('click', acaoRegra);
  $('#lista-regras').addEventListener('change', async (e) => {
    if (!e.target.dataset.ativo) return;
    try { await PATCH(`/api/regras/${e.target.dataset.ativo}`, { ativo: e.target.checked }); carregarRegras(); }
    catch (err) { e.target.checked = !e.target.checked; falha(err); }
  });
  carregarRegras();
}

// Aviso depois de gerar: quantas regras a IA cadastrou, quais ela substituiu e o resumo dela.
function resumoRegrasGeradas(r) {
  const n = r.regras.length;
  const k = r.substituidas.length;
  const subst = k ? ` ${k} ${k === 1 ? 'regra anterior desativada' : 'regras anteriores desativadas'}.` : '';
  return `${n === 1 ? 'Regra gerada e cadastrada' : `${n} regras geradas e cadastradas`}.${subst}${r.resumo ? ' ' + r.resumo : ''}`;
}

async function carregarRegras(novas = []) {
  const lista = $('#lista-regras');
  if (!lista) return;
  try {
    const r = await GET('/api/regras');
    if (!lista.isConnected) return;
    const ativas = r.regras.filter(x => x.ativo).length;
    $('#qtd-regras').textContent = `${ativas} ${ativas === 1 ? 'ativa' : 'ativas'} de ${r.regras.length}`;
    lista.innerHTML = r.regras.length ? `<table class="tabela regras" aria-label="Regras cadastradas"><thead><tr>
      <th scope="col">Ativa</th><th scope="col">Regra e escopo</th><th scope="col">Ações</th></tr></thead><tbody>
      ${r.regras.map((x) => `<tr class="regra ${x.ativo ? '' : 'inativa'}${novas.includes(x.id) ? ' nova' : ''}" data-id="${x.id}">
        <td><input type="checkbox" aria-label="Ativar regra ${esc(x.texto)}" data-ativo="${x.id}" ${x.ativo ? 'checked' : ''}></td>
        <td class="txt"><span class="escopo">${esc(x.escopo || 'Geral')}</span><span class="texto">${esc(x.texto)}</span>
          <div class="meta">${[x.origem, x.autor, quando(x.criado_em)].filter(Boolean).map(esc).join(' · ')}</div></td>
        <td class="acoes-registro"><button class="btn peq" data-regra="editar">Editar</button><button class="btn peq perigo" data-regra="excluir">Excluir</button></td>
      </tr>`).join('')}</tbody></table>`
      : `<p class="vazio">${icone('book-open-page-variant-outline')}<strong>Nenhuma regra cadastrada</strong><span>Gere uma regra acima ou marque “Usar também nas próximas peças” ao ajustar uma peça.</span></p>`;
  } catch (e) { if (lista.isConnected) lista.textContent = e.message; }
}

async function acaoRegra(e) {
  const b = e.target.closest('[data-regra]');
  if (!b) return;
  const caixa = b.closest('.regra');
  const id = caixa.dataset.id;
  try {
    if (b.dataset.regra === 'excluir') {
      if (!await perguntar('Excluir esta regra?', 'Excluir regra')) return;
      await DEL(`/api/regras/${id}`);
      carregarRegras();
    } else if (b.dataset.regra === 'editar') {
      const atual = $('.texto', caixa).textContent;
      const escopo = $('.escopo', caixa).outerHTML;
      b.hidden = true;
      $('.txt', caixa).innerHTML = `${escopo}<textarea aria-label="Texto da regra" rows="4" style="width:100%;margin-top:6px">${esc(atual)}</textarea>
        <div class="linha" style="margin-top:6px"><button class="btn peq primario" data-regra="salvar">Salvar</button>
        <button class="btn peq" data-regra="voltar">Cancelar</button></div>`;
      $('textarea', caixa).focus();
    } else if (b.dataset.regra === 'salvar') {
      await PATCH(`/api/regras/${id}`, { texto: $('textarea', caixa).value });
      aviso('Regra atualizada.', 'ok');
      carregarRegras();
    } else if (b.dataset.regra === 'voltar') carregarRegras();
  } catch (err) { falha(err); }
}

// ================================================================ CONFIGURAÇÕES
// Configurações do escritório. Os dados e a senha de cada pessoa ficam em Meu perfil (menu do usuário).
// Cada tribunal é uma área "filha" de Tribunais: não aparece na lista do menu, só no cartão da página Tribunais.
const TRIBUNAIS_CONFIG = SISTEMAS.map(sistema => ({ sistema, descricao: sistema === 'projudi'
  ? 'Acesso, verificação em duas etapas, intimações da sociedade e certificado digital do protocolo.'
  : 'Acesso e verificação em duas etapas.' }));
// Seções na barra lateral secundária da página (as áreas sem "pai"), com o ícone de cada uma.
const ICONES_CONFIG = { tribunais: 'bank-outline', ia: 'bot', geracao: 'file-document-edit-outline', equipe: 'users' };
const AREAS_CONFIG = [{ chave: 'tribunais', nome: 'Tribunais' },
  ...TRIBUNAIS_CONFIG.map(t => ({ chave: t.sistema, nome: ROTULO_SIS[t.sistema] + (SISTEMAS_INFO[t.sistema].grau === 2 ? ' · 2º Grau' : ''), pai: 'tribunais' })),
  { chave: 'ia', nome: 'Inteligência artificial' }, { chave: 'geracao', nome: 'Geração e cálculo' },
  { chave: 'equipe', nome: 'Equipe', admin: true }];
// A presença na API, e não a versão do JS, informa se o tribunal pode ser configurado.
const tribunalConfigDisponivel = (s, c = S.config) => !c || Boolean(c.sistemas?.[s]);
const tribunaisConfig = (c) => TRIBUNAIS_CONFIG.filter(t => tribunalConfigDisponivel(t.sistema, c));
const areasConfig = () => AREAS_CONFIG.filter(a => (!a.admin || S.eu?.admin) &&
  (!a.pai || tribunalConfigDisponivel(a.chave)));
const areaConfig = (chave) => AREAS_CONFIG.find(a => a.chave === chave);
const nomeAreaConfig = (chave) => areaConfig(chave).nome;
// Título da seção: numa área filha, com o caminho ("Tribunais › TJPR (Projudi)").
const tituloAreaConfigTexto = (chave) => {
  const a = areaConfig(chave);
  return a.pai ? `${nomeAreaConfig(a.pai)} › ${a.nome}` : a.nome;
};
// O mesmo caminho, mas com o pai clicável (o último trecho é a área aberta).
const tituloAreaConfig = (chave) => {
  const a = areaConfig(chave);
  return a.pai ? `${migalha(nomeAreaConfig(a.pai), '#configuracoes/' + a.pai)} › ${esc(a.nome)}` : esc(a.nome);
};

let atualizarIAConfig = () => {};

// Barra lateral secundária (o SidebarNav das configurações do shadcn): as seções da página, com a atual destacada.
function navConfig() {
  return areasConfig().filter(a => !a.pai).map(a => `<a class="item-secundario" href="#configuracoes/${a.chave}" data-area-nav="${a.chave}">
    ${icone(ICONES_CONFIG[a.chave] || 'cog-outline')}<span>${esc(a.nome)}</span></a>`).join('');
}

function mostrarAreaConfig(chave) {
  if (!areasConfig().some(a => a.chave === chave)) chave = 'tribunais';
  S.abaConfig = chave;
  $$('#cfg [data-area]').forEach((p) => { p.hidden = p.dataset.area !== chave; });
  const secaoNav = areaConfig(chave).pai || chave;            // um tribunal destaca Tribunais
  $$('[data-area-nav]').forEach((a) => {
    if (a.dataset.areaNav === secaoNav) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  });
  const secao = $('#secao-config');
  if (secao) secao.innerHTML = tituloAreaConfig(chave);
  if (chave !== 'ia' || S.abaIA) marcarEnderecoConfig();
  marcarSubmenus();
  atualizarIAConfig();
}

function marcarEnderecoConfig() {
  const provedor = S.abaConfig === 'ia' ? '/' + S.abaIA : '';
  history.replaceState(null, '', '#configuracoes/' + S.abaConfig + provedor);
}

async function paginaConfig() {
  if (S.pagina !== 'configuracoes') return;
  if (!areasConfig().some(a => a.chave === S.abaConfig)) S.abaConfig = 'tribunais';
  const secao = tituloAreaConfig(S.abaConfig);
  $('#principal').innerHTML = tituloPagina(`${migalha('Configurações', '#configuracoes')}<span class="secao-titulo" id="secao-config">${secao}</span>`) +
    `<div class="config-layout"><nav class="nav-secundaria" aria-label="Seções das configurações">${navConfig()}</nav>
      <div id="cfg" class="config-conteudo"><p class="estado-lista" role="status">Carregando as configurações…</p></div></div>`;
  const cfg = $('#cfg');
  try {
    const dados = await GET('/api/config');
    if (!cfg.isConnected) return;
    S.config = dados;
    if (!areasConfig().some(a => a.chave === S.abaConfig)) S.abaConfig = 'tribunais';
    renderConfig();
  } catch (e) {
    if (cfg.isConnected) {
      cfg.textContent = e instanceof TypeError ? 'Não foi possível exibir as configurações. Recarregue a página e tente novamente.' : e.message;
      cfg.setAttribute('role', 'alert');
    }
  }
}

const URL_LOGIN_PADRAO = porSistema(x => x.url);

// Situação do acesso ao tribunal: a mesma no cartão da página Tribunais e na configuração do tribunal.
function estadoAcesso(s) {
  const e = S.config?.sistemas?.[s];
  if (!e) return { ponto: 'at', txt: 'Tribunal indisponível' };
  let ponto = 'at';
  let txt = 'Acesso não cadastrado';
  if (e.configurado) {
    ponto = e.logado ? 'ok' : (e.logado === false ? 'erro' : 'at');
    const confirmada = e.sessao_confirmada || e.ultimo_login;
    txt = e.logado ? `Conectado${confirmada ? ` · sessão confirmada ${quando(confirmada)}` : ''}` : (e.logado === false ? 'O último login falhou' : 'Cadastrado, ainda não testado');
  }
  if (e.configurado && e.logado == null && e.ultimo_login) txt = `Último acesso confirmado ${quando(e.ultimo_login)}`;
  // Login parado por recusa: o sistema não tenta sozinho (ou só depois da pausa), para não bloquear a conta.
  if (e.configurado && e.suspenso) {
    ponto = 'erro';
    txt = e.suspenso.manual ? 'Login parado: precisa de atenção' : `Login em pausa; nova tentativa ${quandoProxima(e.suspenso.retomar_em)}`;
  }
  return { ponto, txt };
}

// Avisos do acesso no cartão do tribunal: a recusa que parou o login e o ajuste do relógio para o código TOTP.
function avisosAcesso(e) {
  const partes = [];
  if (e.suspenso) {
    const proximo = e.suspenso.manual
      ? 'O login automático fica parado até o cadastro ser corrigido e o “Testar login” funcionar (ou até o acesso ser concluído em “Ver a tela do tribunal”).'
      : `O sistema tenta de novo sozinho ${quandoProxima(e.suspenso.retomar_em)}.`;
    partes.push(`<p class="alerta erro" role="status">${esc(e.suspenso.mensagem)} ${esc(proximo)}</p>`);
  } else if (e.mensagem) {
    partes.push(`<p class="ajuda">${esc(e.mensagem)}</p>`);
  }
  if (e.desvio_relogio) {
    partes.push(`<p class="ajuda">O relógio deste servidor está ${Math.abs(e.desvio_relogio)} segundos ${e.desvio_relogio > 0 ? 'atrasado' : 'adiantado'} em relação ao do tribunal; o código do autenticador é ajustado automaticamente.</p>`);
  }
  return partes.join('');
}

const statusAcesso = (s) => {
  const { ponto, txt } = estadoAcesso(s);
  return `<span class="status-sis"><span class="ponto ${ponto}"></span>${esc(txt)}</span>`;
};

// Página Tribunais: um bloco compacto por tribunal (ícone, nome e situação do acesso); o bloco leva à configuração dele.
// A situação completa (com a hora da sessão confirmada) fica no texto de ajuda do bloco.
function painelTribunais(c) {
  const blocos = tribunaisConfig(c).map(({ sistema: s }) => {
    const rotulo = ROTULO_SIS[s] + (SISTEMAS_INFO[s].grau === 2 ? ' · 2º Grau' : '');
    const { ponto, txt } = estadoAcesso(s);
    return `<a class="bloco-config" href="#configuracoes/${s}" aria-label="Configurar o ${esc(rotulo)}: ${esc(txt)}" title="${esc(txt)}">
      <span class="bloco-icone">${icone('bank-outline')}</span>
      <span class="bloco-texto"><strong>${esc(rotulo)}</strong><small><span class="ponto ${ponto}"></span>${esc(resumoAcesso(ponto, txt))}</small></span>
      ${icone('chevron-right')}</a>`;
  }).join('');
  return `<h2 class="titulo-grupo-config">Acesso aos tribunais</h2><div class="blocos-config">${blocos}</div>
    <h2 class="titulo-grupo-config">Intimações</h2><div class="blocos-config">${blocoAtualizacao(c)}</div>`;
}

// Situação do acesso em poucas palavras, para o bloco.
function resumoAcesso(ponto, txt) {
  if (txt.startsWith('Conectado')) return 'Conectado';
  if (txt === 'Acesso não cadastrado') return 'Não cadastrado';
  if (txt === 'Tribunal indisponível') return 'Indisponível';
  if (txt.startsWith('Cadastrado')) return 'Não testado';
  if (txt.startsWith('Último acesso')) return 'Cadastrado';
  if (txt.startsWith('Login em pausa')) return 'Login em pausa';
  return ponto === 'erro' ? 'Precisa de atenção' : txt;
}

// Atualização automática das listas (app/agenda.py): bloco com o resumo; os valores mudam no modal.
function resumoAtualizacao(k) {
  const min = Number(k.lista_auto_min) || 0;
  if (!min) return 'Desligada';
  const dia = !k.lista_auto_inicio || k.lista_auto_inicio === k.lista_auto_fim;
  return `A cada ${min} min · ${dia ? 'o dia todo' : `${k.lista_auto_inicio} às ${k.lista_auto_fim}`}`;
}

function blocoAtualizacao(c) {
  const k = c.config;
  const conteudo = `<span class="bloco-icone">${icone('refresh-circle')}</span>
      <span class="bloco-texto"><strong>Atualização automática</strong><small id="resumo-atualizacao">${esc(resumoAtualizacao(k))}</small></span>`;
  return c.admin
    ? `<button type="button" class="bloco-config" data-cfg-acao="atualizacao" aria-haspopup="dialog">${conteudo}${icone('chevron-right')}</button>`
    : `<div class="bloco-config estatico" title="Só o administrador altera.">${conteudo}</div>`;
}

async function editarAtualizacao() {
  const k = S.config.config;
  const campos = `${campo('A cada (minutos)', `<input type="number" name="lista_auto_min" min="0" max="240" step="5" required value="${esc(k.lista_auto_min)}">`, 'De 10 a 240. Use 0 para desligar.')}
    <div class="grade c2">
      ${campo('A partir de', `<input type="time" name="lista_auto_inicio" required value="${esc(k.lista_auto_inicio)}">`)}
      ${campo('Até', `<input type="time" name="lista_auto_fim" required value="${esc(k.lista_auto_fim)}">`)}
    </div><p class="ajuda">Com os dois horários iguais, vale o dia todo.</p>`;
  const valores = await dialogo({
    titulo: 'Atualização automática das intimações', botao: 'Salvar', campos,
    mensagem: 'O sistema relê sozinho as listas dos tribunais conectados nesse intervalo, e também quando alguém abre ou volta para o Viajud. Depois de uma falha do tribunal, tenta de novo em 2, 5, 10 e 20 minutos; com o login recusado, não tenta sozinho, para não bloquear a conta.',
    enviar: v => POST('/api/config', v),
  });
  if (!valores) return;
  Object.assign(S.config.config, valores);
  const resumo = $('#resumo-atualizacao');
  if (resumo) resumo.textContent = resumoAtualizacao(S.config.config);
  aviso(valores.lista_auto_min === '0' ? 'Atualização automática desligada.' : 'Atualização automática salva.', 'ok');
}

const trilhaTribunais = `<nav class="trilha" aria-label="Navegação"><a href="#configuracoes/tribunais">${icone('arrow-left')}Voltar aos tribunais</a></nav>`;

function cartaoSistema(s) {
  const c = S.config;
  const e = c.sistemas[s];
  const seg = c.segredos;
  const adm = c.admin;
  const dis = adm ? '' : 'disabled';
  const nome = ROTULO_SIS[s];
  const salvo = (k) => (seg[`${s}_${k}`] ? 'Salvo. Deixe em branco para manter.' : '');
  const url = c.config[`${s}_url_login`] || '';
  const sociedade = s === 'projudi' ? `<label class="check"><input type="checkbox" data-geral="projudi_sociedade" ${c.config.projudi_sociedade === '1' ? 'checked' : ''} ${dis}>
      Trazer também as intimações enviadas à sociedade de advogados</label>` : '';
  return `<div class="cartao" data-sistema="${s}"><div class="cab"><h2>Acesso ao ${nome}</h2><div class="espaco"></div>${statusAcesso(s)}</div>
    <div class="corpo grade">
      <div class="grade c3">
        <label class="campo"><span>Usuário (CPF)</span><input type="text" data-seg="${s}_usuario" placeholder="${esc(salvo('usuario') || 'CPF ou usuário')}" ${dis} autocomplete="off"></label>
        <label class="campo"><span>Senha</span><input type="password" data-seg="${s}_senha" placeholder="${esc(salvo('senha'))}" ${dis} autocomplete="new-password"></label>
        <label class="campo"><span>Chave do autenticador (2FA)</span><input type="password" data-seg="${s}_totp" placeholder="${esc(salvo('totp') || 'Código em texto do autenticador')}" ${dis} autocomplete="off"></label>
      </div>
      <p class="ajuda">A chave do autenticador é o código em texto que o tribunal mostra junto do QR code ao ativar a verificação em duas etapas. Com ela, o sistema gera sozinho o código de 6 dígitos.</p>
      ${sociedade}
      ${adm ? `<details class="avancado"${url ? ' open' : ''}><summary>Endereço de login diferente do padrão</summary>
        <label class="campo"><span>Endereço de login</span><input type="text" data-cfg="${s}_url_login" value="${esc(url)}" placeholder="${URL_LOGIN_PADRAO[s]}"></label></details>` : ''}
      ${avisosAcesso(e)}
      <div class="linha">
        ${adm ? '<button class="btn primario" data-sis="salvar">Salvar</button>' : ''}
        <button class="btn" data-sis="testar">Testar login</button>
        <button class="btn" data-sis="tela">Ver a tela do tribunal</button>
        ${e.diagnostico ? `<a class="btn fantasma" href="/api/diagnostico/${encodeURIComponent(e.diagnostico)}" target="_blank" rel="noopener">Última tela registrada</a>` : ''}
        <div class="espaco"></div>
        ${adm && e.configurado ? '<button class="btn fantasma perigo" data-sis="remover">Remover acesso</button>' : ''}
      </div>
      <p class="ajuda">Se o tribunal pedir CAPTCHA ou a liberação do dispositivo, conclua o login em “Ver a tela do tribunal”.</p>
    </div></div>`;
}

function renderConfig() {
  const c = S.config;
  const k = c.config;
  const adm = c.admin;
  const dis = adm ? '' : 'disabled';
  const sel = (chave, opcoes) => `<select data-cfg="${chave}" ${dis}>${opcoes.map(([v, r]) => `<option value="${v}" ${String(k[chave]) === v ? 'selected' : ''}>${r}</option>`).join('')}</select>`;
  const numero = (chave, min, max, passo = 1) => `<input type="number" min="${min}" max="${max}" step="${passo}" data-cfg="${chave}" value="${esc(k[chave])}" ${dis}>`;
  const painel = (chave) => `<div class="painel-abas" role="region" id="cfg-${chave}" data-area="${chave}" tabindex="-1"
    aria-label="${esc(tituloAreaConfigTexto(chave))}" ${chave === S.abaConfig ? '' : 'hidden'}>`;
  $('#cfg').innerHTML = `${painel('tribunais')}${painelTribunais(c)}</div>
    ${painel('projudi')}${trilhaTribunais}
    ${cartaoSistema('projudi')}
    <div class="cartao"><div class="cab"><h2>Certificado digital do Projudi</h2></div>
      <div class="corpo grade">
        <div>${c.certificado ? `<strong>${esc(c.certificado.titular)}</strong> · válido até ${esc(dataISOparaBR(c.certificado.validade))}` : 'Nenhum certificado cadastrado.'}</div>
        <p class="ajuda">O certificado é usado pela equipe para assinar a petição e o cálculo no protocolo. O arquivo e a senha ficam guardados com criptografia.</p>
        ${adm ? `<div class="grade c2">
          <label class="campo"><span>Certificado A1 (.pfx)</span><input type="file" id="cert-pfx" accept=".pfx"></label>
          <label class="campo"><span>Senha do certificado</span><input type="password" autocomplete="new-password" id="cert-senha"></label>
        </div><div class="linha"><button class="btn primario" data-cfg-acao="salvar-certificado">${c.certificado ? 'Substituir certificado' : 'Salvar certificado'}</button>
        ${c.certificado ? '<button class="btn fantasma perigo" data-cfg-acao="remover-certificado">Remover certificado</button>' : ''}</div>` : ''}
      </div></div>
    </div>${tribunaisConfig(c).map(t => t.sistema).filter(ehEproc).map(s => `${painel(s)}${trilhaTribunais}${cartaoSistema(s)}</div>`).join('')}
    ${painel('ia')}${painelIA(c)}</div>
    ${painel('geracao')}
    <div class="cartao"><div class="cab"><h2>Peças e cálculos</h2></div><div class="corpo grade">
      <div class="grade c2">
        <label class="campo"><span>Demonstrativo de cálculo</span>${sel('demonstrativo_modo', [['ambos', 'No fim da peça e em arquivo próprio'], ['anexo', 'Só no fim da peça'], ['separado', 'Só em arquivo próprio']])}</label>
        <label class="campo"><span>Pesquisa na internet durante a análise</span>${sel('pesquisa_web', [['0', 'Desligada'], ['1', 'Ligada (somente fontes oficiais)']])}</label>
      </div>
      <div class="grade c2">
        <label class="campo"><span>Índice de correção padrão</span>${sel('indice_padrao', [['ipca15', 'IPCA-15 (IBGE)'], ['ipca', 'IPCA (IBGE)'], ['inpc', 'INPC (IBGE)']])}</label>
        <label class="campo"><span>Correção monetária</span>${sel('metodo_correcao', [['pro_rata', 'Pro rata die'], ['mensal', 'Mês a mês']])}</label>
      </div>
      <label class="check"><input type="checkbox" data-cfg="ocr_ativo" ${k.ocr_ativo === '1' ? 'checked' : ''} ${dis}> Ler documentos escaneados (ARs, procurações, pesquisas em imagem)</label>
      <details class="avancado"><summary>Opções avançadas</summary><div class="grade">
        <div class="grade c2">
          <label class="campo"><span>Como baixar os autos</span>${sel('coleta_modo', [['exportacao', 'Processo completo, gerado pelo tribunal (recomendado)'], ['documentos', 'Documento a documento']])}
            <small>Se o tribunal não entregar o processo completo, o sistema lê os documentos um a um.</small></label>
          <label class="campo"><span>Documentos enviados por inteiro à IA</span>${numero('max_docs', 5, 40)}<small>Os mais relevantes de cada processo.</small></label>
        </div>
        <div class="grade c2">
          <label class="campo"><span>Limite de texto enviado por inteiro à IA (caracteres)</span>${numero('max_chars_pacote', 20000, 400000, 10000)}
            <small>Os documentos que passarem do limite continuam disponíveis para consulta da IA.</small></label>
          <label class="campo"><span>Páginas escaneadas lidas por processo</span>${numero('ocr_max_paginas', 0, 2000, 10)}
            <small>Cerca de 1 segundo por página. As mais recentes são lidas primeiro.</small></label>
        </div>
        <div class="grade c3">
          <label class="campo"><span>Tempo máximo de cada análise (minutos)</span>${numero('claude_timeout_min', 5, 90)}</label>
          <label class="campo"><span>Análises ao mesmo tempo</span>${numero('analises_simultaneas', 1, 6)}<small>Vale depois que o sistema for reiniciado.</small></label>
          <label class="campo"><span>Novas tentativas quando a peça vem com erro</span>${numero('tentativas_gerador', 0, 4)}</label>
        </div></div></details>
      ${adm ? '<div class="linha"><button class="btn primario" data-cfg-acao="salvar-geral">Salvar</button></div>' : ''}
      ${c.soffice ? '' : '<div class="alerta erro">O servidor não está conseguindo gerar PDF (LibreOffice ausente). As peças sairão só em Word (DOCX).</div>'}
    </div></div>
    </div>${adm ? `${painel('equipe')}<div id="equipe">${esqueleto(3, 'Carregando a equipe…')}</div></div>` : ''}`;
  atualizarIAConfig = ligarIA(c);
  mostrarAreaConfig(S.abaConfig);
  $('#cfg').onclick = acaoConfig;
  if (adm) {
    $('#equipe').addEventListener('click', cliqueEquipe);
    $('#equipe').addEventListener('keydown', tecladoMenuAcoes);
    carregarEquipe();
  }
}

function coletarCampos(raiz, seletor, atributo) {
  const out = {};
  $$(seletor, raiz).forEach((el) => {
    const chave = el.dataset[atributo];
    out[chave] = el.type === 'checkbox' ? (el.checked ? '1' : '0') : el.value;
  });
  return out;
}

async function acaoConfig(e) {
  const sis = e.target.closest('[data-sis]');
  const ac = e.target.closest('[data-cfg-acao]');
  try {
    if (sis) {
      const cartao = sis.closest('[data-sistema]');
      const s = cartao.dataset.sistema;
      const acao = sis.dataset.sis;
      if (acao === 'salvar') {
        await POST('/api/config/segredos', { ...coletarCampos(cartao, '[data-seg]', 'seg'),
          ...coletarCampos(cartao, '[data-cfg]', 'cfg') });
        const gerais = coletarCampos(cartao, '[data-geral]', 'geral');
        if (Object.keys(gerais).length) await POST('/api/config', gerais);
        aviso('Acesso salvo.', 'ok');
        paginaConfig();
      } else if (acao === 'remover') {
        if (!await perguntar(`Remover o usuário, a senha e a chave do autenticador do ${NOME_SIS[s]}? O sistema deixa de acessar o tribunal até um novo cadastro.`, 'Remover acesso')) return;
        await POST('/api/config/segredos', { limpar: [`${s}_usuario`, `${s}_senha`, `${s}_totp`] });
        paginaConfig();
      } else if (acao === 'testar') {
        sis.disabled = true;
        sis.textContent = 'Testando…';
        try {
          if (S.config.admin) {
            const segs = coletarCampos(cartao, '[data-seg]', 'seg');
            const cfg = coletarCampos(cartao, '[data-cfg]', 'cfg');
            if (Object.values(segs).some(Boolean) || Object.keys(cfg).some(k => cfg[k] !== S.config.config[k])) {
              await POST('/api/config/segredos', { ...segs, ...cfg });
              Object.assign(S.config.config, cfg);
              $$('[data-seg]', cartao).forEach(el => { if (el.value) { el.value = ''; el.placeholder = 'Salvo no servidor'; } });
            }
          }
          try {
            await POST(`/api/sistemas/${s}/testar`);
            aviso(`Login no ${NOME_SIS[s]} concluído.`, 'ok');
          } finally { await paginaConfig(); }
        } finally { sis.disabled = false; sis.textContent = 'Testar login'; }
      } else if (acao === 'tela') abrirNavegador(s);
      return;
    }
    if (!ac) return;
    const acao = ac.dataset.cfgAcao;
    if (acao === 'salvar-certificado') {
      const arquivo = $('#cert-pfx').files[0];
      const senha = $('#cert-senha');
      if (!arquivo || !/\.pfx$/i.test(arquivo.name) || !senha.value) throw new Error('Selecione um .pfx e informe a senha do certificado.');
      if (!arquivo.size || arquivo.size > 1024 * 1024) throw new Error('O .pfx deve ter até 1 MB e conter um certificado.');
      ac.disabled = true;
      try {
        const base64 = await new Promise((resolve, reject) => {
          const leitor = new FileReader();
          leitor.onload = () => resolve(leitor.result.split(',')[1]);
          leitor.onerror = () => reject(new Error('Não foi possível ler o .pfx.'));
          leitor.readAsDataURL(arquivo);
        });
        await api('PUT', '/api/config/certificado', { nome: arquivo.name, arquivo: base64, senha: senha.value });
        aviso('Certificado da equipe salvo.', 'ok');
        await paginaConfig();
      } finally { senha.value = ''; ac.disabled = false; }
    } else if (acao === 'remover-certificado') {
      if (!await perguntar('Remover o certificado compartilhado e a senha do servidor?', 'Remover certificado')) return;
      await DEL('/api/config/certificado');
      aviso('Certificado removido.', 'ok');
      await paginaConfig();
    } else if (acao === 'salvar-claude') {
      const raiz = ac.closest('.cartao');
      const segs = coletarCampos(raiz, '[data-seg]', 'seg');
      Object.keys(segs).forEach((x) => { if (!segs[x]) delete segs[x]; });
      if (Object.keys(segs).length) await POST('/api/config/segredos', segs);
      const cfg = coletarCampos(raiz, '[data-cfg]', 'cfg');
      cfg.claude_modo = ($('input[name=modo]:checked', raiz) || {}).value || 'assinatura';
      await POST('/api/config', cfg);
      Object.assign(S.config.config, cfg);
      $$('[data-seg]', raiz).forEach(campo => {
        if (Object.hasOwn(segs, campo.dataset.seg)) {
          S.config.segredos[campo.dataset.seg] = true;
          campo.placeholder = 'Salvo no servidor';
          campo.value = '';
        }
      });
      aviso('Configuração do Claude salva.', 'ok');
    } else if (acao === 'testar-claude') {
      $('#res-claude').textContent = 'Testando…';
      const r = await POST('/api/claude/testar');
      $('#res-claude').textContent = r.ok ? `Funcionando (${r.versao || ''})` : `Falhou: ${r.erro}`;
    } else if (acao === 'salvar-geral') {
      await POST('/api/config', coletarCampos(ac.closest('.cartao'), '[data-cfg]', 'cfg'));
      aviso('Configurações salvas.', 'ok');
    } else if (acao === 'atualizacao') {
      await editarAtualizacao();
    }
  } catch (err) { falha(err); }
}

// ================================================================ EQUIPE (Configurações › Equipe, só para o administrador)
let EQUIPE = [];

async function carregarEquipe(foco = null) {
  const caixa = $('#equipe');
  if (!caixa) return;
  try {
    const lista = await GET('/api/usuarios');
    if (!caixa.isConnected) return;
    EQUIPE = lista;
    renderEquipe(foco);
  } catch (e) {
    if (caixa.isConnected) caixa.innerHTML = `<p class="alerta erro" role="alert">${esc(e.message)}</p>`;
  }
}

function linhaEquipe(u, indice) {
  const nome = esc(u.nome);
  const dados = `data-uid="${u.id}"`;
  // Na linha de quem está usando, o caminho é Meu perfil: os próprios dados e a senha ficam só lá.
  const acoes = u.eu ? `<a class="btn peq acao-principal" href="#perfil">${icone('account-circle-outline')}Meu perfil</a>`
    : `<button type="button" class="btn peq acao-principal" data-equipe="editar" ${dados} title="Editar nome, usuário e função"
        aria-label="Editar · ${nome}">${icone('pencil-outline')}Editar</button>`
      + menuMais('u' + u.id, `de ${nome}`, [
        itemMenu('account-key-outline', 'Redefinir senha', `data-equipe="senha" ${dados}`, { alvo: nome }),
        u.ativo ? itemMenu('lock-outline', 'Desativar acesso', `data-equipe="desativar" ${dados}`, { perigo: true, alvo: nome })
          : itemMenu('lock-open-variant-outline', 'Reativar acesso', `data-equipe="reativar" ${dados}`, { alvo: nome }),
        ...(u.pode_excluir ? [itemMenu('close-circle-outline', 'Excluir', `data-equipe="excluir" ${dados}`, { perigo: true, alvo: nome })] : []),
      ]);
  return `<tr data-uid="${u.id}" class="${indice % 2 ? 'alternada' : ''}${u.ativo ? '' : ' inativo'}">
    <td class="nome-col"><span class="pessoa">${avatar(u.nome, u.eu)}<span class="nome-pessoa">${nome}</span>${u.eu ? '<span class="tag azul">Você</span>' : ''}</span></td>
    <td class="login-col" data-rot="Usuário">${esc(u.login)}</td>
    <td data-rot="Função">${funcao(u)}</td>
    <td data-rot="Situação">${u.ativo ? selo('Ativo', 'ok') : selo('Desativado')}</td>
    <td class="data" data-rot="Último acesso">${u.ultimo_acesso ? esc(quando(u.ultimo_acesso)) : '<span class="fraco">Ainda não entrou</span>'}</td>
    <td class="acoes-col"><div class="acoes-linha" role="group" aria-label="Ações de ${nome}">${acoes}</div></td></tr>`;
}

function renderEquipe(foco = null) {
  const caixa = $('#equipe');
  if (!caixa) return;
  const ativos = EQUIPE.filter(u => u.ativo).length;
  const inativos = EQUIPE.length - ativos;
  caixa.innerHTML = `<div class="barra-lista">
      <span class="muted" role="status">${ativos} ${ativos === 1 ? 'usuário ativo' : 'usuários ativos'}${inativos ? ` · ${inativos} ${inativos === 1 ? 'desativado' : 'desativados'}` : ''}</span>
      <button type="button" class="btn primario" data-equipe="novo">${icone('plus')}Novo usuário</button></div>
    <div class="tabela-wrap"><table class="tabela equipe" aria-label="Usuários da equipe"><thead><tr>
      <th scope="col">Nome</th><th scope="col">Usuário</th><th scope="col">Função</th><th scope="col">Situação</th>
      <th scope="col">Último acesso</th><th scope="col" class="acoes-col"><span class="oculto">Ações</span></th></tr></thead>
      <tbody>${EQUIPE.map(linhaEquipe).join('')}</tbody></table></div>`;
  if (foco) {          // depois de uma ação, o foco volta à linha do usuário (ou ao "Novo usuário", se ela saiu)
    const alvo = foco.uid && $(`tr[data-uid="${foco.uid}"] ${foco.seletor}`, caixa);
    (alvo || $('[data-equipe=novo]', caixa)).focus({ preventScroll: true });
  }
}

async function cliqueEquipe(e) {
  const mais = e.target.closest('[data-mais]');
  if (mais) { alternarMenuAcoes(mais); return; }
  const b = e.target.closest('[data-equipe]');
  if (!b || b.disabled || b.dataset.executando) return;
  if (b.closest('.menu-acoes')) fecharMenuAcoes(true);
  b.dataset.executando = '1';
  try { await acaoEquipe(b.dataset.equipe, EQUIPE.find(x => x.id === Number(b.dataset.uid))); }
  catch (err) { falha(err); }
  finally { delete b.dataset.executando; }
}

// Cadastro e edição pela mesma janela; a senha só é pedida no cadastro (depois, use "Redefinir senha").
async function formularioUsuario(u = null) {
  const novo = !u;
  let criado = null;
  const opcoes = [['equipe', 'Usuário da equipe'], ['admin', 'Administrador']]
    .map(([v, r]) => `<option value="${v}" ${(u?.admin ? 'admin' : 'equipe') === v ? 'selected' : ''}>${r}</option>`).join('');
  const campos = campo('Nome', `<input type="text" name="nome" required maxlength="120" autocomplete="off" value="${esc(u?.nome || '')}">`)
    + campo('Usuário', `<input type="text" name="login" required maxlength="60" autocomplete="off" autocapitalize="none" spellcheck="false"
        value="${esc(u?.login || '')}">`, 'Usado para entrar no sistema. Uma palavra só, sem espaços.')
    + (novo ? campoSenha({ nome: 'senha', rotulo: 'Senha', minimo: 6, ajuda: 'Mínimo de 6 caracteres. Depois, a pessoa pode trocá-la em Meu perfil.' }) : '')
    + campo('Função', `<select name="funcao">${opcoes}</select>`,
      'O administrador altera as configurações, cuida da equipe e pode assumir processos de outros usuários.');
  const r = await dialogo({ titulo: novo ? 'Novo usuário' : 'Editar usuário', campos, botao: novo ? 'Cadastrar' : 'Salvar',
    enviar: async (v) => {
      const dados = { nome: v.nome, login: v.login, admin: v.funcao === 'admin' };
      if (novo) criado = (await POST('/api/usuarios', { ...dados, senha: v.senha })).id;
      else await PATCH(`/api/usuarios/${u.id}`, dados);
    } });
  if (!r) return null;
  aviso(novo ? 'Usuário cadastrado.' : 'Usuário atualizado.', 'ok');
  return novo ? criado : u.id;
}

async function acaoEquipe(acao, u) {
  const linha = (seletor) => ({ uid: u.id, seletor });
  switch (acao) {
    case 'novo': {
      const id = await formularioUsuario();
      if (id) await carregarEquipe({ uid: id, seletor: '[data-equipe=editar]' });
      return;
    }
    case 'editar':
      if (await formularioUsuario(u)) await carregarEquipe(linha('[data-equipe=editar]'));
      return;
    case 'senha':
      if (await dialogo({ titulo: 'Redefinir senha', botao: 'Redefinir senha',
        mensagem: `Crie uma nova senha para ${u.nome}. Quem estiver conectado com a senha antiga sai do sistema.`,
        campos: campoSenha({ nome: 'senha', rotulo: 'Nova senha', minimo: 6, ajuda: 'Mínimo de 6 caracteres. Depois, a pessoa pode trocá-la em Meu perfil.' }),
        enviar: (v) => PATCH(`/api/usuarios/${u.id}`, { senha: v.senha }) })) aviso('Senha redefinida.', 'ok');
      return;
    case 'desativar':
      if (!await dialogo({ titulo: 'Desativar acesso', perigo: true,
        mensagem: `${u.nome} deixará de entrar no sistema e sairá dos aparelhos conectados. Os processos reservados voltam para a equipe; as peças e os protocolos continuam registrados com esse nome. O acesso pode ser reativado depois.` })) return;
      await PATCH(`/api/usuarios/${u.id}`, { ativo: false });
      aviso('Acesso desativado.', 'ok');
      await carregarEquipe(linha('[data-mais]'));
      return;
    case 'reativar':
      await PATCH(`/api/usuarios/${u.id}`, { ativo: true });
      aviso('Acesso reativado.', 'ok');
      await carregarEquipe(linha('[data-mais]'));
      return;
    case 'excluir':
      if (!await dialogo({ titulo: 'Excluir usuário', perigo: true,
        mensagem: `Excluir ${u.nome}? O cadastro é apagado de vez, e os processos reservados voltam para a equipe.` })) return;
      await DEL(`/api/usuarios/${u.id}`);
      aviso('Usuário excluído.', 'ok');
      await carregarEquipe({});
      return;
    default:
  }
}

// ================================================================ MEU PERFIL (menu do usuário)
function sessoesHtml(p) {
  const n = p.sessoes;
  return `<p role="status" tabindex="-1" data-sessoes-texto>${n > 1 ? `Há ${n} sessões abertas, contando a deste aparelho.` : 'Só este aparelho está conectado.'}</p>
    <p class="ajuda">Entrou num computador e não clicou em Sair? Encerre as outras sessões. Ao trocar a senha, elas são encerradas automaticamente.</p>
    <div class="linha"><button class="btn" type="button" data-perfil="sessoes" ${n > 1 ? '' : 'disabled'}>${icone('logout')}Sair dos outros aparelhos</button></div>`;
}

async function atualizarSessoes(focar = false) {
  const caixa = $('#sessoes-perfil');
  if (!caixa) return;
  const p = await GET('/api/perfil');
  if (!caixa.isConnected) return;
  caixa.innerHTML = sessoesHtml(p);
  if (focar) $('[data-sessoes-texto]', caixa).focus({ preventScroll: true });
}

// Envio de formulário com o botão bloqueado até a resposta (perfil).
function aoEnviar(form, acao) {
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const botao = $('[type=submit]', form);
    if (botao.disabled) return;
    botao.disabled = true;
    try { await acao(form.elements); }
    catch (err) { falha(err); }
    finally { botao.disabled = false; }
  });
}

async function paginaPerfil() {
  $('#principal').innerHTML = `<div id="pagina-perfil">${tituloPagina('Meu perfil')}
    <p class="estado-lista" role="status">${icone('loading')}Carregando o perfil…</p></div>`;
  const raiz = $('#pagina-perfil');
  let p;
  try { p = await GET('/api/perfil'); }
  catch (e) {
    if (raiz.isConnected) $('.estado-lista', raiz).outerHTML = `<p class="alerta erro" role="alert">${esc(e.message)}</p>`;
    return;
  }
  if (!raiz.isConnected) return;
  const desde = p.criado_em ? ` · no sistema desde ${esc(dataISOparaBR(p.criado_em))}` : '';
  raiz.innerHTML = `${tituloPagina('Meu perfil', funcao(p) + desde)}<div class="perfil-grade">
    ${cartao('Dados pessoais', `<form class="grade" id="form-perfil">
      ${campo('Nome', `<input type="text" name="nome" required maxlength="120" autocomplete="name" value="${esc(p.nome)}">`,
        'Aparece no menu, na coluna Responsável e no histórico das peças.')}
      ${campo('Usuário', `<input type="text" name="login" required maxlength="60" autocomplete="username" autocapitalize="none" spellcheck="false"
        value="${esc(p.login)}">`, 'Usado para entrar no sistema. Uma palavra só, sem espaços.')}
      <div class="linha"><button class="btn primario" type="submit">Salvar dados</button></div></form>`)}
    ${cartao('Senha', `<form class="grade" id="form-senha">
      <input type="text" name="username" autocomplete="username" value="${esc(p.login)}" hidden>
      ${campoSenha({ nome: 'atual', rotulo: 'Senha atual', autocomplete: 'current-password' })}
      ${campoSenha({ nome: 'nova', rotulo: 'Nova senha', minimo: 6, ajuda: 'Mínimo de 6 caracteres.' })}
      <div class="linha"><button class="btn primario" type="submit">Trocar senha</button></div></form>`)}
    ${cartao('Sessões', `<div class="grade" id="sessoes-perfil">${sessoesHtml(p)}</div>`)}
  </div>`;
  aoEnviar($('#form-perfil', raiz), async (campos) => {
    const novo = await PATCH('/api/perfil', { nome: campos.nome.value, login: campos.login.value });
    S.eu = { ...S.eu, nome: novo.nome, login: novo.login };
    campos.nome.value = novo.nome;
    campos.login.value = novo.login;
    $('#form-senha').elements.username.value = novo.login;
    atualizarCabecalho();
    aviso('Dados salvos.', 'ok');
  });
  aoEnviar($('#form-senha', raiz), async (campos) => {
    const r = await POST('/api/senha', { atual: campos.atual.value, nova: campos.nova.value });
    campos.atual.value = campos.nova.value = '';
    ocultarSenhas($('#form-senha'));
    const n = r.sessoes_encerradas;
    aviso('Senha alterada.' + (n ? ` ${n === 1 ? 'A outra sessão foi encerrada' : `As outras ${n} sessões foram encerradas`}.` : ''), 'ok');
    await atualizarSessoes();
  });
  $('#sessoes-perfil', raiz).addEventListener('click', async (e) => {
    const b = e.target.closest('[data-perfil=sessoes]');
    if (!b || b.disabled) return;
    b.disabled = true;
    try {
      const r = await POST('/api/perfil/sessoes/encerrar');
      aviso(`${r.encerradas} ${r.encerradas === 1 ? 'sessão encerrada' : 'sessões encerradas'}.`, 'ok');
      await atualizarSessoes(true);
    } catch (err) { falha(err); b.disabled = false; }
  });
}

// ------------------------------------------------------------- navegador do servidor
function abrirNavegador(s) {
  const m = document.createElement('dialog');
  m.className = 'modal-caixa navegador';
  m.setAttribute('aria-labelledby', 'titulo-navegador');
  m.innerHTML = `<div class="cab"><div><h2 id="titulo-navegador">Tela do ${NOME_SIS[s]}</h2>
      <span class="muted" id="nav-url"></span></div>${botaoFechar('Fechar navegador', 'data-nav="fechar" autofocus')}</div>
    <div class="corpo grade">
      <div class="alerta">Use esta tela só para concluir o login (CAPTCHA ou liberação do dispositivo). Não abra intimações nem prazos por aqui: abrir uma intimação pode dar ciência. Clique na imagem para clicar na página.</div>
      <div class="tela-nav"><img id="nav-img" alt="Tela do navegador do servidor"></div>
      <div class="linha">
        <input type="text" id="nav-texto" aria-label="Texto para digitar no campo selecionado" placeholder="Texto para digitar no campo selecionado">
        <button class="btn" data-nav="digitar">Digitar</button>
        <button class="btn" data-nav="tecla" data-tecla="Enter">Enter</button>
        <button class="btn" data-nav="tecla" data-tecla="Tab">Tab</button>
        <button class="btn" data-nav="tecla" data-tecla="Backspace">Apagar</button>
        <button class="btn" data-nav="rolar" data-dy="500">Rolar ↓</button>
        <button class="btn" data-nav="rolar" data-dy="-500">Rolar ↑</button>
      </div>
      <div class="linha">
        <button class="btn" data-nav="atualizar">Atualizar a imagem</button>
        <button class="btn" data-nav="inicio">Ir para o login</button>
        ${S.eu.admin ? '<button class="btn" data-nav="codigo">Mostrar o código 2FA do momento</button><span class="codigo-totp" id="nav-codigo"></span>' : ''}
        <div class="espaco"></div>
        <button class="btn perigo" data-nav="encerrar">Encerrar a sessão no tribunal</button>
      </div></div>`;
  document.body.appendChild(m);
  const img = $('#nav-img', m);
  m.addEventListener('close', () => {
    if (img.dataset.url) URL.revokeObjectURL(img.dataset.url);
    m.remove();
  }, { once: true });
  m.showModal();
  const atualizar = async () => {
    try {
      const r = await fetch(`/api/sistemas/${s}/tela?t=${Date.now()}`, { credentials: 'same-origin' });
      if (!r.ok) {
        const j = await r.json().catch(() => ({}));
        throw new Error(j.detail || `Erro ${r.status}`);
      }
      $('#nav-url', m).textContent = r.headers.get('X-Url') || '';
      const blob = await r.blob();
      if (!m.open) return;
      if (img.dataset.url) URL.revokeObjectURL(img.dataset.url);
      img.dataset.url = URL.createObjectURL(blob);
      img.src = img.dataset.url;
    } catch (e) { falha(e); }
  };
  img.addEventListener('click', async (e) => {
    const x = (e.offsetX / img.clientWidth) * 1366;
    const y = (e.offsetY / img.clientHeight) * 900;
    try { await POST(`/api/sistemas/${s}/clicar`, { x, y }); } catch (err) { falha(err); }
    atualizar();
  });
  m.addEventListener('click', async (e) => {
    if (e.target === m && foraDaCaixa(m, e)) { m.close(); return; }
    const b = e.target.closest('[data-nav]');
    if (!b) return;
    try {
      switch (b.dataset.nav) {
        case 'fechar': m.close(); return;
        case 'digitar': await POST(`/api/sistemas/${s}/digitar`, { texto: $('#nav-texto', m).value }); $('#nav-texto', m).value = ''; break;
        case 'tecla': await POST(`/api/sistemas/${s}/tecla`, { tecla: b.dataset.tecla }); break;
        case 'rolar': await POST(`/api/sistemas/${s}/rolar`, { dy: +b.dataset.dy }); break;
        case 'inicio': await POST(`/api/sistemas/${s}/inicio`); break;
        case 'codigo': {
          const r = await GET(`/api/sistemas/${s}/codigo`);
          $('#nav-codigo', m).textContent = `${r.codigo} (${r.restante}s)`;
          return;
        }
        case 'encerrar':
          if (!await perguntar('Encerrar a sessão no tribunal? O próximo uso fará o login de novo.', 'Encerrar sessão')) return;
          await POST(`/api/sistemas/${s}/fechar`);
          m.close();
          return;
        default: break;
      }
    } catch (err) { falha(err); }
    atualizar();
  });
  atualizar();
}

montarMoldura();
iniciar();
