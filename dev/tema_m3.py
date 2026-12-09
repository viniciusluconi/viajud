#!/usr/bin/env python3
"""Gera `web/tema.css` — a fonte única dos tokens do Material Design 3 (Material You) do Viajud.

Toda a paleta sai de uma única cor semente (`SEMENTE`) pela lógica do Material Color Utilities, a
mesma biblioteca que o Android e o Material Theme Builder usam: a semente vira HCT (matiz, croma,
tom), daí saem as seis paletas tonais de referência e, delas, os esquemas claro e escuro inteiros.
Nenhuma cor é escolhida à mão.

O tema do app é **monocromático**: a croma de todas as paletas derivadas da semente é zerada
(`CROMA_MARCA`), então primário, secundário, terciário, neutras e variantes são a mesma rampa de
cinza puro, em tons leves. Só as cores de estado (erro, sucesso e atenção) guardam croma, porque são
o único jeito de o app avisar perigo, êxito e atenção. Com croma 0 o matiz da semente não tem efeito
nenhum; ela continua aqui para o dia em que o tema voltar a ser colorido.

Variante do esquema: **TonalSpot** (`SchemeTonalSpot`), o padrão do Material. Ela existia para cortar
a croma da semente, o que aqui não importa (já é zero), mas é também a que dá aos containers os tons
claros da convenção — 90 no claro (#e2e2e2), 30 no escuro (#474747). A variante Content, usada
enquanto o tema era laranja, põe os containers num tom médio (#747474 no claro), pesado demais para
um app que quer cinzas leves.

Versão da especificação: **2021**, fixada em `SPEC`. A biblioteca já vem na 2025 por padrão, que para
TonalSpot clareia o texto (`on-surface` 50 em vez de 10) e troca o vermelho de erro por um salmão
forte (`error-container` #fa746f). A 2021 é a escala tonal consolidada — e é a que o app já usa em
todos os papéis que não vêm da semente, então trocar a paleta para cinza não mexe em superfície,
texto nem erro.

Além dos tokens de cor, o arquivo traz os tokens estáticos da especificação (escala tipográfica,
forma, elevação, movimento, state layer, espaçamento e breakpoints) e as medidas de densidade
compacta do app. Eles ficam aqui, e não escritos à mão no CSS, para o `web/tema.css` ser inteiramente
gerado: ninguém edita o arquivo de saída.

Uso (na raiz do repositório):

    python3 -m venv /tmp/venv-m3 && /tmp/venv-m3/bin/pip install materialyoucolor
    /tmp/venv-m3/bin/python dev/tema_m3.py            # grava web/tema.css e confere o contraste
    /tmp/venv-m3/bin/python dev/tema_m3.py --conferir # só confere, não grava

A biblioteca `materialyoucolor` é usada só aqui, para gerar o arquivo; o app em si não depende dela
(por isso ela não está no requirements.txt).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from materialyoucolor.blend import Blend
from materialyoucolor.dynamiccolor.material_dynamic_colors import MaterialDynamicColors as MDC
from materialyoucolor.hct import Hct
from materialyoucolor.palettes.tonal_palette import TonalPalette
from materialyoucolor.scheme.scheme_tonal_spot import SchemeTonalSpot

SPEC = "2021"               # versão da especificação de cor usada pela biblioteca (veja o docstring)

RAIZ = Path(__file__).resolve().parents[1]
SAIDA = RAIZ / "web" / "tema.css"

# ----------------------------------------------------------------------------------------- semente
SEMENTE = 0xDB4914          # laranja-tijolo (HCT 35,5 / 77,3 / 51,7); sem efeito com CROMA_MARCA = 0

# Cores próprias do app, que o M3 não tem, e as únicas cores de uma paleta que no resto é cinza: são o
# único jeito de dizer êxito e atenção. Nenhuma das duas é harmonizada com a semente — num tema
# monocromático não há matiz da marca para puxá-las. Está anotado como desvio no LEIA-ME.
EXTRAS = {
    "success": (0x2E7D32, False),     # verde
    "warning": (0xFFB300, False),     # âmbar
}

# Tons das paletas de referência: os 13 da especificação original mais os tons intermediários que os
# esquemas e as superfícies do M3 usam.
TONS = [0, 4, 5, 6, 10, 12, 15, 17, 20, 22, 24, 25, 30, 35, 40, 50, 60, 70, 80, 87, 90, 92, 94, 95, 96, 98, 99, 100]

PALETAS = [
    ("primary", "primary_palette"),
    ("secondary", "secondary_palette"),
    ("tertiary", "tertiary_palette"),
    ("neutral", "neutral_palette"),
    ("neutral-variant", "neutral_variant_palette"),
    ("error", "error_palette"),
]

# Os tokens de cor do sistema, na ordem da especificação. São os nomes dos atributos de
# MaterialDynamicColors; o token CSS é o mesmo nome em kebab-case.
TOKENS = [
    "primary", "on_primary", "primary_container", "on_primary_container",
    "primary_fixed", "primary_fixed_dim", "on_primary_fixed", "on_primary_fixed_variant",
    "secondary", "on_secondary", "secondary_container", "on_secondary_container",
    "secondary_fixed", "secondary_fixed_dim", "on_secondary_fixed", "on_secondary_fixed_variant",
    "tertiary", "on_tertiary", "tertiary_container", "on_tertiary_container",
    "tertiary_fixed", "tertiary_fixed_dim", "on_tertiary_fixed", "on_tertiary_fixed_variant",
    "error", "on_error", "error_container", "on_error_container",
    "surface", "on_surface", "surface_variant", "on_surface_variant",
    "surface_dim", "surface_bright", "surface_container_lowest", "surface_container_low",
    "surface_container", "surface_container_high", "surface_container_highest",
    "background", "on_background", "outline", "outline_variant",
    "inverse_surface", "inverse_on_surface", "inverse_primary", "surface_tint", "shadow", "scrim",
]


def hexa(argb_ou_rgba) -> str:
    """#rrggbb a partir de um inteiro ARGB ou de uma lista [r, g, b, a]."""
    if isinstance(argb_ou_rgba, int):
        r, g, b = (argb_ou_rgba >> 16) & 0xFF, (argb_ou_rgba >> 8) & 0xFF, argb_ou_rgba & 0xFF
    else:
        r, g, b = argb_ou_rgba[:3]
    return f"#{r:02x}{g:02x}{b:02x}"


# Croma das paletas que vêm da semente: primária (botões e ações), secundária (a pílula do item
# selecionado, o botão segmentado, o chip de filtro, a linha marcada), terciária (destaques) e as duas
# neutras (superfícies, fundos, contornos e os textos sobre eles). Zerada: o app é cinza de ponta a
# ponta, sem nada puxado para a cor da marca. As cinco viram a mesma rampa de cinza puro — o que
# separa um papel do outro é só o tom, como manda o M3 (no claro primário 40, container 90; no escuro
# primário 80, container 30).
CROMA_MARCA = 0.0

# As paletas acinzentadas. A de erro e as extras (sucesso e atenção) ficam de fora: um aviso de perigo
# em cinza não avisa nada. Está anotado como desvio no LEIA-ME.
PALETAS_CINZA = ("primary_palette", "secondary_palette", "tertiary_palette",
                 "neutral_palette", "neutral_variant_palette")


def esquema(escuro: bool) -> SchemeTonalSpot:
    s = SchemeTonalSpot(Hct.from_int(0xFF000000 | SEMENTE), escuro, 0.0, spec_version=SPEC)
    for atributo in PALETAS_CINZA:
        matiz = getattr(s, atributo).hue
        setattr(s, atributo, TonalPalette.from_hue_and_chroma(matiz, CROMA_MARCA))
    return s


def cores_do_sistema(escuro: bool) -> dict[str, str]:
    """Os tokens --md-sys-color-* do esquema (claro ou escuro), mais as cores próprias do app."""
    s = esquema(escuro)
    fora = {nome.replace("_", "-"): hexa(getattr(MDC, nome).get_hct(s).to_rgba()) for nome in TOKENS}
    for nome, (semente_extra, harmonizar) in EXTRAS.items():
        base = Blend.harmonize(0xFF000000 | semente_extra, 0xFF000000 | SEMENTE) if harmonizar else 0xFF000000 | semente_extra
        hct = Hct.from_int(base)
        p = TonalPalette.from_hue_and_chroma(hct.hue, hct.chroma)
        # Convenção do M3 para cores custom: no claro 40/100/90/10; no escuro 80/20/30/90.
        tons = (80, 20, 30, 90) if escuro else (40, 100, 90, 10)
        fora[nome] = hexa(p.tone(tons[0]))
        fora[f"on-{nome}"] = hexa(p.tone(tons[1]))
        fora[f"{nome}-container"] = hexa(p.tone(tons[2]))
        fora[f"on-{nome}-container"] = hexa(p.tone(tons[3]))
    return fora


# ------------------------------------------------------------------- tokens estáticos da spec
# Escala tipográfica do Material 3: tamanho, entrelinha, peso e espaçamento entre letras oficiais.
TIPOGRAFIA = [
    ("display-large",   57, 64, 400, -0.25),
    ("display-medium",  45, 52, 400, 0),
    ("display-small",   36, 44, 400, 0),
    ("headline-large",  32, 40, 400, 0),
    ("headline-medium", 28, 36, 400, 0),
    ("headline-small",  24, 32, 400, 0),
    ("title-large",     22, 28, 400, 0),
    ("title-medium",    16, 24, 500, 0.15),
    ("title-small",     14, 20, 500, 0.1),
    ("body-large",      16, 24, 400, 0.5),
    ("body-medium",     14, 20, 400, 0.25),
    ("body-small",      12, 16, 400, 0.4),
    ("label-large",     14, 20, 500, 0.1),
    ("label-medium",    12, 16, 500, 0.5),
    ("label-small",     11, 16, 500, 0.5),
]

FORMA = [("none", "0"), ("extra-small", "4px"), ("small", "8px"), ("medium", "12px"), ("large", "16px"),
         ("large-increased", "20px"), ("extra-large", "28px"), ("extra-large-increased", "32px"), ("full", "999px")]

# Elevação: as duas sombras (chave e ambiente) de cada nível, com a cor do token shadow.
ELEVACAO = [
    "none",
    "0 1px 2px 0 var(--sombra-30), 0 1px 3px 1px var(--sombra-15)",
    "0 1px 2px 0 var(--sombra-30), 0 2px 6px 2px var(--sombra-15)",
    "0 1px 3px 0 var(--sombra-30), 0 4px 8px 3px var(--sombra-15)",
    "0 2px 3px 0 var(--sombra-30), 0 6px 10px 4px var(--sombra-15)",
    "0 4px 4px 0 var(--sombra-30), 0 8px 12px 6px var(--sombra-15)",
]

MOVIMENTO_EASING = [
    ("linear", "linear"),
    ("standard", "cubic-bezier(0.2, 0, 0, 1)"),
    ("standard-accelerate", "cubic-bezier(0.3, 0, 1, 1)"),
    ("standard-decelerate", "cubic-bezier(0, 0, 0, 1)"),
    ("emphasized", "cubic-bezier(0.2, 0, 0, 1)"),
    ("emphasized-accelerate", "cubic-bezier(0.3, 0, 0.8, 0.15)"),
    ("emphasized-decelerate", "cubic-bezier(0.05, 0.7, 0.1, 1)"),
]
MOVIMENTO_DURACAO = [("short1", 50), ("short2", 100), ("short3", 150), ("short4", 200),
                     ("medium1", 250), ("medium2", 300), ("medium3", 350), ("medium4", 400),
                     ("long1", 450), ("long2", 500), ("long3", 550), ("long4", 600),
                     ("extra-long1", 700), ("extra-long2", 800), ("extra-long3", 900), ("extra-long4", 1000)]

ESTADO = [("hover", "0.08"), ("focus", "0.1"), ("pressed", "0.1"), ("dragged", "0.16"),
          ("disabled-content", "0.38"), ("disabled-container", "0.12")]

# Window size classes do M3 (os breakpoints não cabem em custom property dentro de @media; ficam aqui
# como referência e para o JS, e as consultas de mídia do app.css usam os mesmos valores).
BREAKPOINTS = [("compact", "0px"), ("medium", "600px"), ("expanded", "840px"),
               ("large", "1200px"), ("extra-large", "1600px")]

# Medidas dos componentes (md.comp.*), na densidade compacta aprovada: a proporção, a forma e os
# alvos de toque são os do M3, mas as alturas seguem o nível de densidade -2 que a própria spec
# prevê para interfaces de trabalho com muita informação (a mesa de intimações e a planilha).
MEDIDAS = [
    ("touch-target", "48px", "alvo mínimo de toque, garantido por área clicável"),
    ("button-height", "36px", "M3: 40px"),
    ("button-height-small", "28px", "botões .peq do app"),
    ("button-height-large", "40px", "ações principais de diálogo e entrada"),
    ("icon-button-size", "40px", "M3: 40px, com alvo de 48px"),
    ("icon-button-size-small", "32px", "barras densas"),
    ("fab-size", "56px", "M3: 56px"),
    ("fab-size-small", "40px", "M3: 40px"),
    ("fab-size-large", "96px", "M3: 96px"),
    ("chip-height", "32px", "M3: 32px"),
    ("text-field-height", "48px", "M3: 56px"),
    ("text-field-height-small", "36px", "campos dentro de tabela e barra de busca"),
    ("list-item-height", "48px", "M3: 56px (uma linha)"),
    ("list-item-height-two-line", "64px", "M3: 72px"),
    ("table-row-height", "36px", "M3 não especifica tabela; densidade da mesa"),
    ("table-header-height", "40px", ""),
    ("top-app-bar-height", "56px", "M3 small: 64px"),
    ("top-app-bar-height-medium", "88px", "M3 medium: 112px"),
    ("top-app-bar-height-large", "120px", "M3 large: 152px"),
    ("nav-item-height", "48px", "M3 drawer: 56px"),
    ("nav-drawer-width", "280px", "M3: 360px; a lateral do app tinha 256px"),
    ("nav-rail-width", "72px", "M3: 80px"),
    ("nav-bar-height", "72px", "M3: 80px"),
    ("nav-indicator-height", "32px", "pílula do item ativo"),
    ("switch-track-width", "52px", "M3: 52x32"),
    ("switch-track-height", "32px", ""),
    ("switch-handle-size", "24px", "16px quando desligado"),
    ("checkbox-size", "18px", "M3: 18px"),
    ("radio-size", "20px", "M3: 20px"),
    ("slider-track-height", "4px", "M3: 4px"),
    ("slider-handle-size", "20px", "M3: 20px"),
    ("progress-height", "4px", "M3: 4px"),
    ("divider-thickness", "1px", "M3: 1px"),
    ("dialog-max-width", "560px", "M3: 560px"),
    ("snackbar-min-height", "48px", "M3: 48px"),
    ("menu-min-width", "112px", "M3: 112px"),
    ("tooltip-height", "24px", "plain tooltip"),
]

ESPACAMENTO = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16]


# ------------------------------------------------------------------------------- contraste (WCAG)
def luminancia(rgb) -> float:
    def canal(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a: str, b: str) -> float:
    def rgb(h: str):
        return [int(h[i:i + 2], 16) for i in (1, 3, 5)]
    la, lb = luminancia(rgb(a)), luminancia(rgb(b))
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


# Pares texto/fundo que o app usa de verdade. O limite é 4,5:1 (AA para texto normal); nos pares que
# são só contorno ou texto grande, 3:1 (AA para componentes e texto grande).
PARES = [
    ("on-primary", "primary", 4.5), ("on-primary-container", "primary-container", 4.5),
    ("on-secondary", "secondary", 4.5), ("on-secondary-container", "secondary-container", 4.5),
    ("on-tertiary", "tertiary", 4.5), ("on-tertiary-container", "tertiary-container", 4.5),
    ("on-error", "error", 4.5), ("on-error-container", "error-container", 4.5),
    ("on-success", "success", 4.5), ("on-success-container", "success-container", 4.5),
    ("on-warning", "warning", 4.5), ("on-warning-container", "warning-container", 4.5),
    ("on-surface", "surface", 4.5), ("on-surface", "background", 4.5),
    ("on-surface", "surface-container-lowest", 4.5), ("on-surface", "surface-container-low", 4.5),
    ("on-surface", "surface-container", 4.5), ("on-surface", "surface-container-high", 4.5),
    ("on-surface", "surface-container-highest", 4.5), ("on-surface", "surface-dim", 4.5),
    ("on-surface", "surface-bright", 4.5),
    ("on-surface-variant", "surface", 4.5), ("on-surface-variant", "surface-variant", 4.5),
    ("on-surface-variant", "surface-container", 4.5), ("on-surface-variant", "surface-container-high", 4.5),
    ("on-background", "background", 4.5),
    ("primary", "surface", 4.5), ("primary", "surface-container", 4.5), ("primary", "surface-container-high", 4.5),
    ("secondary", "surface", 4.5), ("tertiary", "surface", 4.5), ("error", "surface", 4.5),
    ("error", "surface-container", 4.5), ("success", "surface", 4.5), ("warning", "surface", 4.5),
    ("inverse-on-surface", "inverse-surface", 4.5), ("inverse-primary", "inverse-surface", 4.5),
    ("outline", "surface", 3.0), ("outline", "surface-container", 3.0), ("outline", "surface-container-high", 3.0),
    ("outline-variant", "surface", 1.3), ("primary", "primary-container", 1.3),
]


def conferir(mostrar: bool = True) -> list[str]:
    """Confere o contraste dos pares nos dois esquemas. Devolve a lista de falhas."""
    falhas = []
    for escuro in (False, True):
        cores = cores_do_sistema(escuro)
        if mostrar:
            print(f"\n--- esquema {'escuro' if escuro else 'claro'}")
        for frente, fundo, limite in PARES:
            r = contraste(cores[frente], cores[fundo])
            ok = r >= limite
            if not ok:
                falhas.append(f"{'escuro' if escuro else 'claro'}: {frente} sobre {fundo} = {r:.2f}:1 (mínimo {limite})")
            if mostrar:
                print(f"  {'ok  ' if ok else 'FALHA'} {r:5.2f}:1  (min {limite}) {frente} sobre {fundo}")
    return falhas


# --------------------------------------------------------------------------------------- escrita
def bloco_cores(cores: dict[str, str], recuo: str) -> str:
    return "\n".join(f"{recuo}--md-sys-color-{nome}: {valor};" for nome, valor in cores.items())


def gerar() -> str:
    s = esquema(False)
    semente = Hct.from_int(0xFF000000 | SEMENTE)
    L = []
    a = L.append
    a("/* Viajud — tokens do Material Design 3 (Material You).")
    a("")
    a("   ARQUIVO GERADO por dev/tema_m3.py; não edite à mão (as mudanças são perdidas na próxima")
    a("   geração). Para mudar o tema, mude a semente ou os tokens no gerador e rode-o de novo.")
    a("")
    a(f"   Cor semente: {hexa(SEMENTE)} — HCT matiz {semente.hue:.1f}, croma {semente.chroma:.1f}, tom {semente.tone:.1f}.")
    a("   Tema monocromático: a croma das paletas primária, secundária, terciária e neutras é zerada,")
    a("   então todo papel é um tom de cinza puro (variante TonalSpot, a padrão do M3, especificação de")
    a("   2021: containers em tons claros, 90 no claro e 30 no escuro). Só erro, sucesso e atenção têm cor.")
    a("   Contraste conferido par a par: AA (4,5:1 em texto, 3:1 em contornos) nos dois esquemas.")
    a("")
    a("   Os componentes (web/app.css) consomem só estes tokens — nenhuma cor, tamanho de fonte,")
    a("   raio, sombra ou duração solta. */")
    a("")
    a(":root {")
    a("  color-scheme: light;")
    a("")
    a("  /* ----------------------------------------------- paletas tonais de referência (md.ref.palette) */")
    for rotulo, atributo in PALETAS:
        paleta = getattr(s, atributo)
        a(f"  /* {rotulo}: matiz {paleta.hue:.1f}, croma {paleta.chroma:.1f} */")
        a("  " + " ".join(f"--md-ref-palette-{rotulo}{t}: {hexa(paleta.tone(t))};" for t in TONS))
    a("")
    a("  /* ----------------------------------------------- tipografia de referência (md.ref.typeface) */")
    a('  --md-ref-typeface-brand: "Roboto Flex", Roboto, ui-sans-serif, system-ui, sans-serif, "Apple Color Emoji", "Segoe UI Emoji";')
    a('  --md-ref-typeface-plain: "Roboto Flex", Roboto, ui-sans-serif, system-ui, sans-serif, "Apple Color Emoji", "Segoe UI Emoji";')
    a('  --md-ref-typeface-mono: "Roboto Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;')
    a("")
    a("  /* ----------------------------------------------- cores do sistema: esquema claro (md.sys.color) */")
    a(bloco_cores(cores_do_sistema(False), "  "))
    a("")
    a("  /* ----------------------------------------------- escala tipográfica (md.sys.typescale) */")
    for nome, tam, entre, peso, letra in TIPOGRAFIA:
        a(f"  --md-sys-typescale-{nome}-size: {tam}px; --md-sys-typescale-{nome}-line-height: {entre}px;"
          f" --md-sys-typescale-{nome}-weight: {peso}; --md-sys-typescale-{nome}-tracking: {letra}px;"
          f" --md-sys-typescale-{nome}-font: {peso} {tam}px/{entre}px var(--md-ref-typeface-plain);")
    a("")
    a("  /* ----------------------------------------------- forma (md.sys.shape) */")
    a("  " + " ".join(f"--md-sys-shape-corner-{nome}: {valor};" for nome, valor in FORMA))
    a("")
    a("  /* ----------------------------------------------- elevação (md.sys.elevation): sombra-chave e ambiente */")
    a("  --sombra-30: color-mix(in srgb, var(--md-sys-color-shadow) 30%, transparent);")
    a("  --sombra-15: color-mix(in srgb, var(--md-sys-color-shadow) 15%, transparent);")
    for i, sombra in enumerate(ELEVACAO):
        a(f"  --md-sys-elevation-level{i}: {sombra};")
    a("  /* Elevação tonal: as superfícies usam os tokens surface-container-* (do mais baixo ao mais alto),")
    a("     na ordem lowest → low → container → high → highest, no lugar de clarear a cor à mão. */")
    a("")
    a("  /* ----------------------------------------------- movimento (md.sys.motion) */")
    for nome, valor in MOVIMENTO_EASING:
        a(f"  --md-sys-motion-easing-{nome}: {valor};")
    a("  " + " ".join(f"--md-sys-motion-duration-{nome}: {ms}ms;" for nome, ms in MOVIMENTO_DURACAO))
    a("")
    a("  /* ----------------------------------------------- state layer (md.sys.state) */")
    for nome, valor in ESTADO:
        a(f"  --md-sys-state-{nome}-state-layer-opacity: {valor};")
    a("")
    a("  /* ----------------------------------------------- window size classes (md.sys.breakpoint) */")
    a("  /* Em @media não se pode usar custom property: as consultas do app.css repetem estes valores. */")
    a("  " + " ".join(f"--md-sys-breakpoint-{nome}: {valor};" for nome, valor in BREAKPOINTS))
    a("  --md-sys-margin-pane: 16px;              /* compact; nas faixas maiores vira 24px */")
    a("")
    a("  /* ----------------------------------------------- espaçamento: grade de 4px */")
    a("  " + " ".join(f"--md-sys-spacing-{n}: {n * 4}px;" for n in ESPACAMENTO))
    a("")
    a("  /* ----------------------------------------------- medidas dos componentes (md.comp.*), densidade compacta */")
    for nome, valor, nota in MEDIDAS:
        a(f"  --md-comp-{nome}: {valor};" + (f"   /* {nota} */" if nota else ""))
    a("}")
    a("")
    a("@media (min-width: 600px) { :root { --md-sys-margin-pane: 24px; } }")
    a("")
    a("/* ------------------------------------------------- cores do sistema: esquema escuro */")
    a("@media (prefers-color-scheme: dark) {")
    a("  :root {")
    a("    color-scheme: dark;")
    a(bloco_cores(cores_do_sistema(True), "    "))
    a("  }")
    a("}")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera web/tema.css a partir da cor semente.")
    ap.add_argument("--conferir", action="store_true", help="só confere o contraste, não grava")
    args = ap.parse_args()
    falhas = conferir()
    print()
    if falhas:
        for f in falhas:
            print("FALHA DE CONTRASTE:", f)
        print(f"\n{len(falhas)} par(es) abaixo do mínimo AA.")
        return 1
    print("Contraste: todos os pares passam no AA, nos dois esquemas.")
    if not args.conferir:
        SAIDA.write_text(gerar(), encoding="utf-8")
        print(f"Gravado: {SAIDA.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
