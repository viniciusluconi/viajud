"""Caminhos e constantes do servidor."""
import os
from pathlib import Path

# abspath, e não resolve(): numa instalação de desenvolvimento a pasta app\ é uma
# junção para o código-fonte, e resolve() seguiria a junção para fora da instalação
# (certificado.py procura o assinador-tjpr ao lado desta pasta).
RAIZ = Path(os.path.abspath(__file__)).parent.parent
DADOS = Path(os.environ.get("VIAJUD_DADOS", str(RAIZ / "dados"))).resolve()
MOTOR = RAIZ / "motor"
WEB = RAIZ / "web"
COLETORES = RAIZ / "app" / "coletores"

TRABALHO = DADOS / "trabalho"      # pacotes coletados (lidos pelo Claude)
SAIDA = DADOS / "saida"            # peças e relatórios para download
PERFIS = DADOS / "perfis"          # perfis persistentes do Chromium (sessões dos sistemas)
DIAGNOSTICO = DADOS / "diagnostico"
BANCO = DADOS / "viajud.db"
CHAVE = DADOS / "chave.key"

GERADOR = MOTOR / "sistema" / "gerar_peticao.py"
TIMBRADO = MOTOR / "sistema" / "timbrado_oficial_base64_NAO_EXCLUIR.txt"
CLAUDE_MD = MOTOR / "CLAUDE.md"

# Tribunais no eproc (o mesmo programa, instalado em cada tribunal). O id "eproc" é o do TJPR e não muda: é o
# que está gravado nos processos, protocolos e configurações já existentes. Os demais seguem "eproc_<tribunal>".
#   host     endereço do eproc (onde ficam as listas, os autos e o peticionamento)
#   url      página de entrada, aberta para o login (pode ser trocada em Configurações › Tribunais)
#   sso      outros endereços onde o tribunal recebe o usuário e a senha; fora deles o app não digita a senha.
#            Conferidos nas telas de login de cada tribunal (24/11/2026): o TJPR usa o SSO próprio; o TJRS, o
#            Keycloak em keycloak-eks.tjrs.jus.br; a JFPR, a JFSC e a JFRS, o SSO do TRF4 (eproc-sso.trf4.jus.br),
#            passando pelo login único do CNJ (PDPJ). Todos levam também o SSO do domínio e o PDPJ.
#   download endereços de onde o tribunal entrega o PDF do processo completo
TRIBUNAIS_EPROC = {
    "eproc": {"tribunal": "TJPR", "host": "eproc1g.tjpr.jus.br", "url": "https://eproc1g.tjpr.jus.br/eproc/",
              "sso": ("sso.tjpr.jus.br",), "download": ("eproc1g-down.tjpr.jus.br",)},
    "eproc_tjsc": {"tribunal": "TJSC", "host": "eproc1g.tjsc.jus.br", "url": "https://eproc1g.tjsc.jus.br/eproc/"},
    "eproc_tjrs": {"tribunal": "TJRS", "host": "eproc1g.tjrs.jus.br", "url": "https://eproc1g.tjrs.jus.br/eproc/",
                   "sso_extra": ("keycloak-eks.tjrs.jus.br",)},
    "eproc_jfpr": {"tribunal": "JFPR", "host": "eproc.jfpr.jus.br", "url": "https://eproc.jfpr.jus.br/eprocV2/",
                   "sso_extra": ("eproc-sso.trf4.jus.br",)},
    "eproc_jfsc": {"tribunal": "JFSC", "host": "eproc.jfsc.jus.br", "url": "https://eproc.jfsc.jus.br/",
                   "sso_extra": ("eproc-sso.trf4.jus.br",)},
    "eproc_jfrs": {"tribunal": "JFRS", "host": "eproc.jfrs.jus.br", "url": "https://eproc.jfrs.jus.br/eprocV2/",
                   "sso_extra": ("eproc-sso.trf4.jus.br",)},
}
# Segundo grau usa uma fonte independente, com credenciais e perfil próprios.
SEGUNDO_GRAU_ATIVO = os.environ.get("VIAJUD_SEGUNDO_GRAU") == "1"
ORIGENS_2G = {"eproc_tjpr_2g": "eproc", "eproc_tjsc_2g": "eproc_tjsc",
              "eproc_tjrs_2g": "eproc_tjrs", "eproc_trf4_2g": None}
TRIBUNAIS_EPROC.update({
    "eproc_tjpr_2g": {"tribunal": "TJPR", "host": "eproc2g.tjpr.jus.br", "url": "https://eproc2g.tjpr.jus.br/eproc/",
                      "sso": ("sso.tjpr.jus.br",)},
    "eproc_tjsc_2g": {"tribunal": "TJSC", "host": "eproc2g.tjsc.jus.br", "url": "https://eproc2g.tjsc.jus.br/eproc/"},
    "eproc_tjrs_2g": {"tribunal": "TJRS", "host": "eproc2g.tjrs.jus.br", "url": "https://eproc2g.tjrs.jus.br/eproc/",
                      "sso_extra": ("keycloak-eks.tjrs.jus.br",)},
    "eproc_trf4_2g": {"tribunal": "TRF4", "host": "eproc.trf4.jus.br", "url": "https://eproc.trf4.jus.br/eproc2trf4/",
                      "sso_extra": ("eproc-sso.trf4.jus.br",)},
})

if not SEGUNDO_GRAU_ATIVO:
    for _origem in ORIGENS_2G:
        TRIBUNAIS_EPROC.pop(_origem)
    ORIGENS_2G = {}

def origens_da_mesa(sistema):
    return (sistema, *(s for s, grupo in ORIGENS_2G.items() if grupo == sistema))

PDPJ_SSO = "sso.cloud.pje.jus.br"
for _id, _t in TRIBUNAIS_EPROC.items():
    _dominio = _t["host"].split(".", 1)[1]                         # tjsc.jus.br, jfpr.jus.br...
    _primeiro = _t["host"].split(".", 1)[0]
    _t.setdefault("sso", (*_t.pop("sso_extra", ()), "sso." + _dominio, PDPJ_SSO))
    _t.setdefault("download", (f"{_primeiro}-down.{_dominio}", _t["host"]))

SISTEMAS = ("projudi",) + tuple(TRIBUNAIS_EPROC)
SOFTWARE = {"projudi": "projudi", **{s: "eproc" for s in TRIBUNAIS_EPROC}}
TRIBUNAL = {"projudi": "TJPR", **{s: t["tribunal"] for s, t in TRIBUNAIS_EPROC.items()}}
NOME_SISTEMA = {"projudi": "Projudi (TJPR)", **{s: f"eproc ({t['tribunal']})" for s, t in TRIBUNAIS_EPROC.items()}}
URL_SISTEMA = {"projudi": "https://projudi.tjpr.jus.br/projudi/", **{s: t["url"] for s, t in TRIBUNAIS_EPROC.items()}}
SISTEMAS_EPROC = tuple(TRIBUNAIS_EPROC)


def eh_eproc(sistema):
    """O sistema é um eproc (de qualquer tribunal)? O id "eproc" sozinho é só o do TJPR."""
    return SOFTWARE.get(sistema) == "eproc"

EM_ANDAMENTO = ("na_fila", "coletando", "analisando", "calculando", "corrigindo", "gerando", "protocolando")
FINAIS = ("concluido", "sem_peca", "coletado", "erro", "cancelado")

for pasta in (DADOS, TRABALHO, SAIDA, PERFIS, DIAGNOSTICO):
    pasta.mkdir(parents=True, exist_ok=True)
