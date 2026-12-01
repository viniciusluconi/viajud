"""Contrato de segurança do catálogo e dos autos recursais. Não fala com tribunal nem com IA."""
import json
import sys
import time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import protocolo, projudi_protocolo as portal


def recusar(fn):
    try:
        fn()
    except (protocolo.ErroProtocolo, portal.ErroPortal):
        return
    raise AssertionError("aceitou condição que deveria ser bloqueada")


atos = [{"origem_ato": "recurso", "situacao": "cumprimento"}]
alvo = {"url": portal.ORIGEM+portal.AUTOS_2G+"?_tj=abc123", "intimacoes": atos,
        "numero": "8801234-56.2026.8.16.0001"}
assert portal.caminho_autos(alvo) == portal.AUTOS_2G
recusar(lambda: portal.caminho_autos({**alvo, "url": alvo["url"]+"&actionType=ver"}))
recusar(lambda: portal.caminho_autos({**alvo, "url": portal.ORIGEM+'/projudi/processo/intimacao.do?_tj=abc123'}))
recusar(lambda: portal.caminho_autos({**alvo, "intimacoes": [*atos, {}]}))
recusar(lambda: portal.cumprir_prazo(None, alvo, {"codigo": "123", "nome": "A"}, None, None, None, ja_lida=False))
recusar(lambda: portal.renunciar_prazo(None, alvo, atos[0], 1, None))
p = {"id": 1, "versao": 2, "assinatura": "A", "dados": json.dumps({"intimacoes": atos})}
u = {"id": 1}
now = time.monotonic()
with patch.dict(protocolo._CATALOGOS, {"t": (now+10,1,1,"A",2,{"123":"MANIFESTAÇÃO"}),
                                    "vencido": (now-1,1,1,"A",2,{"123":"MANIFESTAÇÃO"})}):
    d = {"catalogo_token":"t", "tipo":"123"}
    assert json.loads(protocolo._tipo_confirmado(p,u,d)) == {"codigo":"123", "chave":"123", "nome":"MANIFESTAÇÃO"}
    recusar(lambda: protocolo._tipo_confirmado(p,{"id":2},d))
    recusar(lambda: protocolo._tipo_confirmado({**p,"versao":3},u,d))
    recusar(lambda: protocolo._tipo_confirmado(p,u,{**d,"tipo":"456"}))
    recusar(lambda: protocolo._tipo_confirmado(p,u,{**d,"catalogo_token":"vencido"}))
    recusar(lambda: protocolo._tipo_confirmado({**p,"dados":json.dumps({"intimacoes":[{"situacao":"ciencia"}]})},u,d))
with patch.dict(protocolo._CATALOGOS, {"a": (now+20,1,1,"A",2,{"13161":"MATÉRIA DE FATO", "13161:2":"PETIÇÃO - MATÉRIA DE FATO"})}):
    assert json.loads(protocolo._tipo_confirmado(p,u,{"catalogo_token":"a", "tipo":"13161:2"})) == {
        "codigo":"13161", "chave":"13161:2", "nome":"PETIÇÃO - MATÉRIA DE FATO"}
from app import analise
peca = {"peca":"Manifestação: a pessoa fictícia requer dispensa da nomeação como curador especial, sem renunciar a prazo."}
tipos = {"13048":"PETIÇÃO - MANIFESTAÇÃO DA PARTE", "13045":"PETIÇÃO - CONTESTAÇÃO"}
with patch.object(protocolo.db,"cfg_ler",return_value="claude"), patch.object(analise,"rodar_claude",return_value={"structured_output":{"codigo":"13048"}}) as ia:
    assert protocolo._sugestao_ia(peca,tipos) == "13048"
    assert ia.call_args.kwargs["sem_ferramentas"] is True
    assert "13048" in ia.call_args.kwargs["esquema"]["properties"]["codigo"]["enum"]
with patch.object(protocolo.db,"cfg_ler",return_value="claude"), patch.object(analise,"rodar_claude",return_value={"structured_output":{"codigo":"renunciar"}}):
    assert not protocolo._sugestao_ia(peca,tipos)
print('Catálogo: só opção real, processo, usuário, assinatura, versão e tempo corretos; recurso sem ciência permanece bloqueado.')
