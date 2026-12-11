"""App instalável no celular (PWA): manifest, ícones e preparo do index.html."""

import json
import os

import pytest
from PIL import Image

from scripts import preparar_pwa

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PWA = os.path.join(RAIZ, "static", "pwa")

INDEX_FALSO = "<html>\n  <head>\n    <title>Streamlit</title>\n  </head>\n  <body></body>\n</html>\n"


def test_manifest_tem_campos_de_instalacao():
    with open(os.path.join(PWA, "manifest.webmanifest"), encoding="utf-8") as arquivo:
        manifest = json.load(arquivo)
    assert manifest["name"] == "Fiel Mordomo"
    assert manifest["short_name"]
    assert manifest["start_url"] == "/"
    assert manifest["display"] == "standalone"
    tamanhos = {(i["sizes"], i.get("purpose", "any")) for i in manifest["icons"]}
    assert ("192x192", "any") in tamanhos
    assert ("512x512", "any") in tamanhos
    assert any(p == "maskable" for _, p in tamanhos)
    for icone in manifest["icons"]:
        caminho = os.path.join(PWA, icone["src"])
        with Image.open(caminho) as imagem:
            assert f"{imagem.size[0]}x{imagem.size[1]}" == icone["sizes"]


def test_apple_touch_icon():
    with Image.open(os.path.join(PWA, "apple-touch-icon-180.png")) as imagem:
        assert imagem.size == (180, 180)


def test_injecao_e_idempotente(tmp_path):
    index = tmp_path / "index.html"
    index.write_text(INDEX_FALSO, encoding="utf-8")
    assert preparar_pwa.preparar(str(index))
    primeira = index.read_text(encoding="utf-8")
    assert preparar_pwa.preparar(str(index))
    assert index.read_text(encoding="utf-8") == primeira
    assert primeira.count('rel="manifest"') == 1
    assert primeira.count("apple-mobile-web-app-capable") == 1
    assert 'href="/app/static/pwa/manifest.webmanifest"' in primeira
    assert primeira.index("<head>") < primeira.index("rel=\"manifest\"") < primeira.index("</head>")
    assert (tmp_path / "index.html.fm-original").read_text(encoding="utf-8") == INDEX_FALSO


def test_injecao_refaz_bloco_antigo(tmp_path):
    index = tmp_path / "index.html"
    antigo = INDEX_FALSO.replace(
        "<head>\n",
        "<head>\n    " + preparar_pwa.MARCA_INICIO + "\n    <meta name=\"velho\" />\n    "
        + preparar_pwa.MARCA_FIM + "\n",
    )
    index.write_text(antigo, encoding="utf-8")
    preparar_pwa.preparar(str(index))
    novo = index.read_text(encoding="utf-8")
    assert 'name="velho"' not in novo
    assert novo.count(preparar_pwa.MARCA_INICIO) == 1


def test_index_sem_head_nao_derruba(tmp_path, capsys):
    index = tmp_path / "index.html"
    index.write_text("<html></html>", encoding="utf-8")
    with pytest.raises(ValueError):
        preparar_pwa.injetar("<html></html>")
    assert index.read_text(encoding="utf-8") == "<html></html>"
    assert preparar_pwa.preparar(str(tmp_path / "nao_existe.html")) is False
