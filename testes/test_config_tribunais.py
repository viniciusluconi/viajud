from pathlib import Path
import subprocess
src = (Path(__file__).resolve().parents[1] / 'web/app.js').read_text()
js = src[src.index('const tribunalConfigDisponivel = '):src.index('const areaConfig = ')]
subprocess.run(['node'], text=True, check=True, input="""
const assert = require('node:assert/strict');
const TRIBUNAIS_CONFIG = [{sistema:'projudi'},{sistema:'eproc'},{sistema:'eproc_tjpr_2g'}];
const AREAS_CONFIG = [{chave:'tribunais'}, {chave:'eproc_tjpr_2g',pai:'tribunais'}, {chave:'ia'}, {chave:'geracao'}, {chave:'equipe',admin:true}];
const S={config:null,eu:{admin:true}};
""" + js + """
S.config={sistemas:{projudi:{},eproc:{configurado:false}}};
assert.deepEqual(tribunaisConfig(S.config).map(t=>t.sistema),['projudi','eproc']);
assert.deepEqual(areasConfig().map(a=>a.chave),['tribunais','ia','geracao','equipe']);
S.config.sistemas.eproc_tjpr_2g={configurado:false};
assert.ok(areasConfig().some(a=>a.chave==='eproc_tjpr_2g'));
S.eu.admin=false;
assert.ok(!areasConfig().some(a=>a.chave==='equipe'));
assert.deepEqual(tribunaisConfig({}).map(t=>t.sistema), []);
""")
print('Configurações: lista trazida pela API, origem opcional ligada/desligada e permissão verificados.')
