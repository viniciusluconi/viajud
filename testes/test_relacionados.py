import base64
import json
import sys
from pathlib import Path
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import relacionados as r, sistemas

proc={'numero':'1234567-80.2026.8.16.0000','sistema':'projudi','dados':json.dumps({'url':'fixture','intimacoes':[{'origem_ato':'recurso'}]})}
orig='2234567-81.2025.8.16.0001'
indice={'numero':orig,'indice':[{'id':'20.1','rotulo':'Sentença'}]}
pdf=b'%PDF-fixture'
nav=Mock(); nav.executar.side_effect=[indice,{'numero':orig,'doc':{'id':'20.1'},'arquivo':{'b64':base64.b64encode(pdf).decode()}}]
with patch.object(r.sistemas,'navegador',return_value=nav), patch.object(r,'escolher',return_value=({'movimento':'20.1'},{'20.1':indice['indice'][0]})), patch.object(r.analise,'ler_pdf',return_value=('O conteúdo do PDF fictício. '*20,1)):
    res=r.preparar(proc,{},'Consulte a sentença.',{},'claude',None,lambda:None)
    assert res['numero']==orig and res['mov']=='20.1' and res['pdf']==pdf
    assert 'mov. 20.1' in r.contexto(res) and nav.executar.call_count==2
nav=Mock(); nav.executar.return_value=indice
with patch.object(r.sistemas,'navegador',return_value=nav), patch.object(r,'escolher',return_value=({'movimento':'999.1','falta':'a sentença específica'},{'20.1':indice['indice'][0]})):
    res=r.preparar(proc,{},'',{},'claude',None,lambda:None)
    assert orig in res['observacao'] and nav.executar.call_count==1
assert r.preparar({**proc,'sistema':'eproc'},{},'',{},'claude',None,lambda:None) is None
# Testa a mesma função de guarda aplicada às requisições do Chromium.
class Fake:
    sistema='projudi'; guarda_relacionados=True; guarda=True
    def _proibido(self,url):return sistemas.PROIBIDO_PROJUDI.search(url.split('?')[0]) is not None
    bloqueios=[]
for route,method,allowed in [('/projudi/processo.do','GET',True),('/projudi/processo/navegarProcesso.do','GET',True),('/projudi/arquivo.do','GET',True),('/projudi/processo/intimacao.do','GET',False),('/projudi/processo/peticionar.do','GET',False),('/projudi/processo.do','POST',False),('/projudi/processo/renunciar.do','GET',False)]:
    fluxo=Mock(); req=Mock(url='https://projudi.tjpr.jus.br'+route,method=method,resource_type='document')
    cls=next(c for c in vars(sistemas).values() if isinstance(c,type) and '_rota' in c.__dict__)
    cls._rota(Fake(),fluxo,req)
    assert fluxo.continue_.called is allowed and fluxo.abort.called is not allowed,route
from types import SimpleNamespace
fake=Fake(); fake.quadros_indice_relacionado={}
url='https://projudi.tjpr.jus.br/projudi/processo/navegarProcesso.do'
pai=SimpleNamespace(url=url); fr=SimpleNamespace(name='menumov',url=url,parent_frame=pai)
for quadro, dados, extra, permitido in [(fr,'dummy=null','',True),(fr,'dummy=null','',False),
        (SimpleNamespace(name='outro',url=url,parent_frame=pai),'dummy=null','',False),
        (SimpleNamespace(name='menumov',url=url,parent_frame=pai),'dummy=null&acao=escrever','',False),
        (SimpleNamespace(name='menumov',url=url,parent_frame=pai),'dummy=null','&actionType=abrir',False)]:
    fluxo=Mock(); req=Mock(url='https://projudi.tjpr.jus.br/projudi/ajaxUtils.do?_tj='+'a'*736+extra,
                           method='POST', resource_type='xhr',post_data=dados,frame=quadro)
    cls._rota(fake,fluxo,req)
    assert fluxo.continue_.called is permitido and fluxo.abort.called is not permitido
print('Consulta relacionada: PDF identificado, escolha fora do índice recusada e escrita/ciência bloqueadas.')
