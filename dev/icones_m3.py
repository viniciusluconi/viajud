#!/usr/bin/env python3
"""Gera `web/icones.svg` — o sprite de ícones do app, com os Material Symbols do Material Design 3.

O app desenha ícone por `<use href="/static/icones.svg#id">` (função `icone()` em web/componentes.js),
então o sprite mantém exatamente os mesmos ids de antes: só o desenho muda, de Lucide para Material
Symbols Outlined (peso 400, grau 0, tamanho óptico 24), que é o conjunto do Material 3.

Os desenhos vêm do repositório oficial google/material-design-icons (licença Apache 2.0, guardada em
web/material-symbols-LICENSE.txt) e são baixados só aqui, para gerar o arquivo; o app serve o sprite
de dentro de si, sem CDN.

Uso (na raiz do repositório, com rede):

    python3 dev/icones_m3.py              # baixa e grava web/icones.svg
    python3 dev/icones_m3.py --conferir   # só confere a lista de ids, sem rede

Ao trocar de desenho, o script confere que a lista de ids do sprite novo é igual à do sprite atual:
se algum id do app ficasse de fora, um ícone sumiria da tela sem erro nenhum.
"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SPRITE = RAIZ / "web" / "icones.svg"
FONTE = "https://raw.githubusercontent.com/google/material-design-icons/master/symbols/web/{n}/materialsymbolsoutlined/{n}_24px.svg"

# id usado pelo app -> nome do Material Symbol. Os ids vêm da época do Material Design Icons, por isso
# os sufixos "-outline"; o nome ao lado é o símbolo correspondente no Material 3.
ICONES = {
    "account-circle-outline": "account_circle",
    "account-key-outline": "key",
    "archive-arrow-down-outline": "archive",
    "archive-arrow-up-outline": "unarchive",
    "arrow-left": "arrow_back",
    "arrow-right": "arrow_forward",
    "bank-outline": "account_balance",
    "book-open-page-variant-outline": "menu_book",
    "bookmark-plus-outline": "bookmark_add",
    "calculator-variant-outline": "calculate",
    "calendar-remove-outline": "event_busy",
    "check": "check",
    "chevron-down": "expand_more",
    "chevron-left": "chevron_left",
    "chevron-right": "chevron_right",
    "chevron-up": "expand_less",
    "clipboard-check-outline": "assignment_turned_in",
    "close": "close",
    "close-circle-outline": "cancel",
    "cog-outline": "settings",
    "content-copy": "content_copy",
    "download-outline": "download",
    "email-outline": "mail",
    "eye-off-outline": "visibility_off",
    "home-outline": "home",
    "eye-outline": "visibility",
    "file-document-edit-outline": "edit_document",
    "file-document-plus-outline": "note_add",
    "file-sign": "stylus_note",
    "filter-variant": "filter_list",
    "folder-open-outline": "folder_open",
    "information-variant-circle-outline": "info",
    "loading": "progress_activity",
    "lock-open-variant-outline": "lock_open",
    "lock-outline": "lock",
    "login-variant": "login",
    "logout": "logout",
    "magnify": "search",
    "menu": "menu",
    "minus": "remove",
    "note-edit-outline": "edit_note",
    "open-in-new": "open_in_new",
    "pencil-outline": "edit",
    "plus": "add",
    "refresh-circle": "refresh",
    "stop-circle-outline": "stop_circle",
    "text-box-search-outline": "find_in_page",
    "cadeado-aberto": "lock_open",
    "cadeado-fechado": "lock",
    "janela-maximizar": "crop_square",
    "janela-restaurar": "filter_none",
    "chat": "chat_bubble",
    "enviar": "send",
    "parar": "stop",
    "anexo": "attach_file",
    "lixeira": "delete",
    "bot": "smart_toy",
    "users": "group",
}


def ids_atuais() -> list[str]:
    return re.findall(r'<symbol id="([^"]+)"', SPRITE.read_text(encoding="utf-8"))


def conferir() -> list[str]:
    atuais, novos = set(ids_atuais()), set(ICONES)
    problemas = [f"id que o app usa e ficaria sem desenho: {i}" for i in sorted(atuais - novos)]
    problemas += [f"id no mapa que o sprite atual não tem: {i}" for i in sorted(novos - atuais)]
    return problemas


def baixar(nome: str) -> str:
    """Devolve o conteúdo do <path> do símbolo, com a cor vinda do texto."""
    url = FONTE.format(n=nome)
    try:
        bruto = urllib.request.urlopen(url, timeout=30).read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"símbolo '{nome}' não existe no repositório ({e.code}): {url}")
    dentro = re.search(r"<svg[^>]*>(.*)</svg>", bruto, re.S)
    caixa = re.search(r'viewBox="([^"]+)"', bruto)
    if not dentro or not caixa:
        raise SystemExit(f"símbolo '{nome}': SVG em formato inesperado")
    desenho = dentro.group(1).strip().replace("<path ", '<path fill="currentColor" ')
    return caixa.group(1), desenho


def main() -> int:
    ap = argparse.ArgumentParser(description="Gera web/icones.svg com os Material Symbols.")
    ap.add_argument("--conferir", action="store_true", help="só confere os ids, sem baixar nada")
    args = ap.parse_args()

    problemas = conferir()
    for p in problemas:
        print("PROBLEMA:", p)
    if problemas:
        return 1
    print(f"Ids conferidos: {len(ICONES)} ícones, os mesmos do sprite atual.")
    if args.conferir:
        return 0

    linhas = ['<svg xmlns="http://www.w3.org/2000/svg">',
              "  <!-- Material Symbols Outlined (os ícones do Material Design 3), peso 400 e tamanho óptico 24,",
              "       licença Apache 2.0 em material-symbols-LICENSE.txt. Os ids são os nomes que o app já usava;",
              "       cada um aponta para o símbolo indicado ao lado. Gerado por dev/icones_m3.py. -->"]
    for ident, nome in ICONES.items():
        caixa, desenho = baixar(nome)
        linhas.append(f'  <symbol id="{ident}" viewBox="{caixa}">{desenho}</symbol>  <!-- {nome} -->')
        print("  baixado", nome)
    linhas.append("</svg>")
    SPRITE.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    print(f"Gravado: {SPRITE.relative_to(RAIZ)} ({len(ICONES)} símbolos)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
