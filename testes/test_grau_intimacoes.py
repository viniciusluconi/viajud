import json
from pathlib import Path
import os
import sys
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
NUM = '8801234-56.2026.8.16.0001'  # fixture, never sent to a tribunal

def main():
    with TemporaryDirectory(prefix='viajud-teste-2g-') as data:
        os.environ['VIAJUD_DADOS'] = data
        os.environ['VIAJUD_SEGUNDO_GRAU'] = '1'
        from app import db, pipeline, sistemas, main as api
        from app.config import ORIGENS_2G, origens_da_mesa
        db.iniciar()
        assert origens_da_mesa('eproc') == ('eproc', 'eproc_tjpr_2g')
        assert all(origens_da_mesa(s) == (s,) for s in ('projudi', 'eproc_jfpr', 'eproc_jfsc', 'eproc_jfrs'))
        assert len(ORIGENS_2G) == 4 and list(ORIGENS_2G.values()).count(None) == 1
        def ato(evento):
            return {'numero': NUM, 'intimacoes': [{'evento': evento, 'situacao': 'ciencia', 'data_envio': '03/11/2026'}]}
        pipeline.gravar_lista('eproc', [ato('Ato A')], [], 'ok')
        for origem in ORIGENS_2G:
            pipeline.gravar_lista(origem, [ato('Ato B')], [], 'ok')
            pipeline.gravar_lista(origem, [ato('Ato B')], [], 'ok')
        with patch.object(api.pipeline, 'estado_listas', return_value={}):
            tjpr = api.fila('eproc', {'id': 1})['itens']
            # Sem lista "todas": a mesa mostra um tribunal por vez.
            try:
                api.fila('todas', {'id': 1})
                raise AssertionError('a lista "todas" não existe mais')
            except api.HTTPException as e:
                assert e.status_code == 400
        assert [i['sistema'] for i in tjpr] == ['eproc', 'eproc_tjpr_2g']
        assert [i['somente_lista'] for i in tjpr] == [False, True]
        pipeline.gravar_lista('eproc_tjpr_2g', [], ['timeout'], 'falha parcial', marcar_ausentes=False)
        assert len(pipeline.listar_fila('eproc_tjpr_2g')) == 1
        status = pipeline.processar([tjpr[1]['id']], 'coletar', {'id': 1})
        assert not status['enfileirados'] and len(status['ignorados']) == 1
        pipeline.gravar_lista('eproc_tjpr_2g', [], [], 'vazia')
        assert not pipeline.listar_fila('eproc_tjpr_2g') and len(pipeline.listar_fila('eproc')) == 1
        fake = ato('JUNTADA DE CERTIDÃO')
        fake['intimacoes'][0]['origem_ato'] = 'recurso'
        pipeline.gravar_lista('projudi',[fake],[],'ok')
        pj = pipeline.listar_fila('projudi')[0]
        assert pj['somente_lista'] and 'grau' not in pj['intimacoes'][0]
        from app.renuncia import chave
        db.cfg_gravar('projudi_2g_atos_confirmados', db.json_texto([NUM + ':' + chave(fake['intimacoes'][0])]))
        assert pipeline.listar_fila('projudi')[0]['intimacoes'][0]['grau'] == 2
        assert pipeline.processar([pj['id']], 'coletar', {'id': 1})['ignorados']
        browser_class = next(c for c in vars(sistemas).values() if isinstance(c, type) and '_rodar' in c.__dict__)
        try:
            browser_class._rodar(SimpleNamespace(sistema='eproc_tjpr_2g'), 'protocolar', (), {})
        except sistemas.ErroSistema:
            pass
        else:
            raise AssertionError('Protocolo 2G não foi bloqueado')
    caminho = 'https://projudi.tjpr.jus.br/projudi/processo/recursal/recurso.do?_tj=abc123'
    pic = {"sistema": "projudi", "dados": json.dumps({"url": caminho, "intimacoes": [{"origem_ato": "recurso"}]})}
    assert pipeline.origem_somente_lista(pic)  # a defesa de protocolo/renúncia nunca é removida
    assert pipeline.recurso_projudi_coletavel(pic) and not pipeline._bloqueia_coleta(pic)
    for url in (caminho + '&actionType=ver', caminho + '#ver', caminho.replace('projudi.tjpr.jus.br', 'example.test'),
                caminho.replace('/recurso.do', '/navegarRecurso.do'), ''):
        bloqueado = {**pic, "dados": json.dumps({"url": url, "intimacoes": [{"origem_ato": "recurso"}]})}
        assert pipeline._bloqueia_coleta(bloqueado)
    assert pipeline._bloqueia_coleta({**pic, "sistema": "eproc_tjpr_2g"})
    fonte = (ROOT / 'app/coletores/coletor_projudi.js').read_text()
    trecho = fonte.split('  function grauDaLinha(', 1)[1].split('  function lerLinhas(', 1)[0]
    teste = '''const assert = require('node:assert/strict');
const VIAJUD={norm:s=>String(s).trim().replace(/ +/g,' '),textoElemento:e=>e.textContent};
''' + 'function grauDaLinha(' + trecho + '''
const row=(a='',c='')=>({getAttribute:()=>a,closest:()=>({caption:{textContent:c}})});
assert.equal(grauDaLinha(row('2'),{textContent:'Recurso'}),2);
assert.equal(grauDaLinha(row(),{textContent:['Texto','2º Grau'].join(String.fromCharCode(10))}),2);
assert.equal(grauDaLinha(row('','Intimações expedidas no 2º Grau'),{textContent:'Texto'}),2);
assert.equal(grauDaLinha(row(),{textContent:'Recurso inominado'}),null);
assert.equal(grauDaLinha(row(),{textContent:'Turma Recursal'}),null);
'''
    parser = fonte.split('  function lerLinhas(', 1)[1].split('  async function listar(', 1)[0]
    trava = fonte.split('  function guardar(', 1)[1].split('  const frames', 1)[0]
    teste += '\nfunction guardar(' + trava + '\nfunction lerLinhas(' + parser + '''
const HOST='projudi.tjpr.jus.br';
const base='https://'+HOST+'/projudi/mesaAdvogado.do';
const location={href:base};
const PAGINA_RECURSO='/projudi/processo/recursal/recurso.do', NAVEGAR_RECURSO='/projudi/processo/recursal/navegarRecurso.do', EXPORTAR_RECURSO='/projudi/processo/recursal/exportar.do';
const PAGINA_TAREFAS='/projudi/ajaxUtils.do', PAGINA_LISTA='/projudi/usuario/mesaAdvogado.do', PAGINA_EXPORTAR='/projudi/processo/exportar.do', PAGINAS_PROCESSO=[];
Object.assign(VIAJUD,{CNJ:/[0-9]{7}-[0-9]{2}[.][0-9]{4}[.][0-9][.][0-9]{2}[.][0-9]{4}/,datas:s=>[],abs:(url,b)=>new URL(url,b).href});
const montar=href=>({querySelectorAll:()=>[{getAttribute:()=>null,closest:()=>null,querySelectorAll:()=>[
{textContent:'8801234-56.2026.8.16.0001',querySelectorAll:()=>[{getAttribute:()=>href,textContent:'8801234-56.2026.8.16.0001'}]},
{textContent:'JUNTADA DE CERTIDÃO'},{textContent:''},{textContent:''}]}]});
const recurso=lerLinhas(montar('/projudi/recurso.do?_tj=x'),base);
assert.deepEqual(recurso.map(x=>[x.recurso,x.url,x.grau]),[[true,'',null]]);
assert.equal(lerLinhas(montar('/projudi/processo.do?_tj=x'),base)[0].recurso,false);
assert.equal(lerLinhas(montar('/projudi/recurso/recurso.do?_tj=x'),base)[0].url,'');
assert.equal(lerLinhas(montar("javascript:show('/projudi/recurso.do?_tj=x')"),base)[0].url,'');
assert.equal(lerLinhas(montar('https://example.test/projudi/recurso.do?_tj=x'),base).length,0);
assert.equal(lerLinhas(montar('/projudi/intimacao.do?_tj=x'),base).length,0);
assert.equal(lerLinhas(montar(PAGINA_RECURSO+'?_tj=abc123'),base)[0].url,'https://'+HOST+PAGINA_RECURSO+'?_tj=abc123');
assert.equal(lerLinhas(montar(PAGINA_RECURSO+'?_tj=abc123&actionType=ver'),base)[0].url,'');
assert.equal(lerLinhas(montar(PAGINA_RECURSO+'?_tj=abc123&_tj=abc'),base)[0].url,'');
assert.throws(()=>guardar(PAGINA_RECURSO+'?_tj=abc123'));
assert.throws(()=>guardar('/projudi/intimacao.do?_tj=abc123',{recurso:true}));
assert.throws(()=>guardar('/projudi/processo.do?_tj=abc123',{recurso:true}));
assert.throws(()=>guardar(EXPORTAR_RECURSO+'?_tj=abc123',{recurso:true}));
assert.ok(guardar(EXPORTAR_RECURSO+'?_tj=abc123',{recurso:true,exportacao:true}));
'''
    fluxo = fonte.split('  async function exportar(', 1)[1].split('  async function coletar(', 1)[0]
    teste += '\nasync function exportar(' + fluxo + r"""
    const num='8801234-56.2026.8.16.0001', seen=[];
    const u=p=>'https://'+HOST+p+'?_tj=abc123';
    const nav={textContent:'Navegar',getAttribute:k=>k==='onclick'?"go('"+u(NAVEGAR_RECURSO)+"')":null};
    const tudo={value:'Tudo',getAttribute:k=>k==='onclick'?"go('"+u(EXPORTAR_RECURSO)+"')":null};
    const ver={textContent:'Ver',getAttribute:()=>'/projudi/intimacao.do?_tj=abc123'};
    const heading={textContent:'Recurso '+num};
    const doc={querySelector:s=>s.includes('recursoForm')?{}:s==='#navegarRecursoButton'?nav:null,
      querySelectorAll:s=>s==='h1,h2,h3,h4'?[heading]:[ver,nav,tudo]};
    Object.assign(VIAJUD,{progresso:()=>{},digitos:s=>s.replace(/\D/g,''),erroExportacao:s=>Error(s),html:async s=>{seen.push(s);return {doc,url:s}}});
    function numeroNoDoc(){return num;}
    async function arvoreViaQuadro(url,recurso){assert.equal(recurso,true);seen.push(guardar(url,{recurso}));return {cabecalho:'fixture'};}
    function pacoteBase(){return {};}
    function lerMovimentos(){return [];}
    function indiceDoProcesso(){return [];}
    let taskCount=0;
    async function tarefasAssincronas(){return taskCount++?[{id:1,fileName:num.slice(0,10)+'_1.pdf',status:1,url:'fixture'}]:[];}
    (async()=>{
      const proc={numero:num,url:u(PAGINA_RECURSO),recurso:true};
      await exportar({processo:proc});
      assert.deepEqual(seen,[u(PAGINA_RECURSO),u(NAVEGAR_RECURSO),u(EXPORTAR_RECURSO)]);
      await assert.rejects(exportar({processo:{...proc,numero:'9999999-99.2026.8.16.0001'}}),/não abriu/);
      await assert.rejects(exportar({processo:{...proc,url:u('/projudi/intimacao.do')}}),/Bloqueado/);
      assert.ok(!seen.find(x=>x.includes('intimacao.do')));
    })().catch(e=>{console.error(e);process.exitCode=1});
    """
    subprocess.run(['node'], input=teste, text=True, check=True)
    print('OK: 4 origens, fila mista, repetição, falha parcial, origem vazia, proteção e Projudi explícito.')

if __name__ == '__main__':
    main()
