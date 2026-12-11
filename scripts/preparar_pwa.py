"""Deixa o Fiel Mordomo instalável no celular (PWA) - etapa 1 do app.

O Streamlit entrega a página inicial (index.html) a partir da pasta do
próprio pacote instalado, e não existe opção de configuração para colocar
tags no <head>. Este script acrescenta ao index.html do Streamlit as tags
do app instalável:

- <link rel="manifest"> apontando para static/pwa/manifest.webmanifest
- theme-color e as tags apple-mobile-web-app-* (iPhone/Safari)
- apple-touch-icon com o logo do sistema

Os arquivos (manifest e ícones) ficam em ./static/pwa e são servidos pelo
próprio Streamlit em /app/static/pwa/ (enableStaticServing = true).

Uso (antes de iniciar o Streamlit):
    python scripts/preparar_pwa.py && streamlit run app.py

O script é idempotente (rodar várias vezes não duplica as tags), guarda
uma cópia do index.html original ao lado (index.html.fm-original) e refaz a
injeção quando o Streamlit é atualizado e troca o index.html. Ele nunca
impede o sistema de subir: se algo der errado, registra o aviso e sai com
código 0. Não cria banco, serviço nem backend novo: o app instalado é o
mesmo sistema web, com o mesmo banco de dados.
"""

from __future__ import annotations

import os
import re
import shutil
import sys

MARCA_INICIO = "<!-- fielmordomo-pwa:inicio -->"
MARCA_FIM = "<!-- fielmordomo-pwa:fim -->"

TAGS_PWA = f"""    {MARCA_INICIO}
    <link rel="manifest" href="/app/static/pwa/manifest.webmanifest" />
    <meta name="theme-color" content="#061B44" />
    <meta name="mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-status-bar-style" content="default" />
    <meta name="apple-mobile-web-app-title" content="Fiel Mordomo" />
    <link rel="apple-touch-icon" sizes="180x180" href="/app/static/pwa/apple-touch-icon-180.png" />
    {MARCA_FIM}
"""

_BLOCO_RE = re.compile(
    r"[ \t]*" + re.escape(MARCA_INICIO) + r".*?" + re.escape(MARCA_FIM) + r"[ \t]*\n?",
    re.DOTALL,
)


def localizar_index_streamlit() -> str | None:
    """Caminho do index.html dentro do pacote streamlit instalado."""
    try:
        import streamlit
    except Exception:
        return None
    caminho = os.path.join(os.path.dirname(streamlit.__file__), "static", "index.html")
    return caminho if os.path.isfile(caminho) else None


def injetar(html: str) -> str:
    """Devolve o HTML com as tags do PWA logo depois de <head>.

    Remove antes qualquer bloco antigo, para que mudanças nas tags sejam
    aplicadas e nada fique duplicado.
    """
    html = _BLOCO_RE.sub("", html)
    pos = html.find("<head>")
    if pos == -1:
        raise ValueError("index.html do Streamlit sem <head>")
    fim_head = pos + len("<head>")
    resto = html[fim_head:]
    if resto.startswith("\n"):
        resto = resto[1:]
    return html[:fim_head] + "\n" + TAGS_PWA + resto


def preparar(caminho_index: str | None = None) -> bool:
    """Aplica a injeção. Retorna True se o index.html ficou com as tags."""
    caminho_index = caminho_index or localizar_index_streamlit()
    if not caminho_index or not os.path.isfile(caminho_index):
        print("[pwa] index.html do Streamlit não encontrado; nada alterado.")
        return False

    with open(caminho_index, encoding="utf-8") as arquivo:
        atual = arquivo.read()

    backup = caminho_index + ".fm-original"
    if MARCA_INICIO not in atual:
        # index.html original (instalação nova ou Streamlit atualizado)
        shutil.copyfile(caminho_index, backup)

    novo = injetar(atual)
    if novo == atual:
        print("[pwa] index.html do Streamlit já estava preparado.")
        return True

    temporario = caminho_index + ".fm-tmp"
    with open(temporario, "w", encoding="utf-8") as arquivo:
        arquivo.write(novo)
    os.replace(temporario, caminho_index)
    print(f"[pwa] tags do app instalável adicionadas em {caminho_index}")
    return True


def main() -> int:
    try:
        preparar()
    except Exception as erro:  # nunca derruba a inicialização do sistema
        print(f"[pwa] aviso: não foi possível preparar o app instalável: {erro}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
