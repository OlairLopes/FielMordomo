"""Chave Pix das contribuicoes fica em Minha Conta; a conferencia segue no Financeiro."""
import textwrap

from streamlit.testing.v1 import AppTest

import sistema

SCRIPT = textwrap.dedent('''
    import pathlib
    import streamlit as st
    from data import repo_base, repository as repo
    from data.models import Igreja

    d = pathlib.Path(DADOS)
    repo_base.DATA_DIR = d
    repo_base.MASTER_DB = d / "master.db"
    repo_base.TENANTS_DIR = d / "tenants"
    repo_base.LOGOS_DIR = d / "logos"
    repo_base.BACKUP_DIR = d / "backups"
    repo.inicializar_master()
    if repo.buscar_igreja_por_slug("igreja-c") is None:
        repo.criar_igreja(Igreja(nome="Igreja C", slug="igreja-c", email_admin="a@b.c",
                                 senha_hash=repo.hash_senha("x" * 16), plano="basico"))
    st.session_state.modo = "igreja"
    st.session_state.slug = "igreja-c"
    st.session_state.igreja = repo.buscar_igreja_por_slug("igreja-c")
    from modules import minha_conta
    minha_conta.render()
''')


def test_conferencia_continua_no_financeiro():
    assert sistema.PAGINAS_IGREJA["contribuicoes"][0] == "Conferência de contribuições"
    financeiro = next(c for t, _, c in sistema.GRUPOS_MENU_IGREJA if t == "Financeiro")
    assert "contribuicoes" in financeiro
    assert "contribuicoes" in sistema.PAGINAS_TESOUREIRO
    assert "contribuicoes" in sistema.PAGINAS_LIBERAVEIS


def test_minha_conta_mostra_contribuicoes_online(tmp_path):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    script = tmp_path / "app_teste.py"
    script.write_text(f"DADOS = {str(dados)!r}\n" + SCRIPT, encoding="utf-8")

    at = AppTest.from_file(str(script), default_timeout=60).run()
    assert not at.exception
    textos = [m.value for m in at.markdown]
    assert "### Contribuições online" in textos
    assert "Chave Pix" in [i.label for i in at.text_input]
    # a conferencia das pendentes nao aparece em Minha Conta
    assert not any("Pendentes de conferência" in t for t in textos)


def test_minha_conta_organizada_em_abas(tmp_path):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    script = tmp_path / "app_abas.py"
    script.write_text(f"DADOS = {str(dados)!r}\n" + SCRIPT, encoding="utf-8")

    at = AppTest.from_file(str(script), default_timeout=60).run()
    assert not at.exception
    assert [a.label for a in at.tabs] == [
        "🏛️ Igreja", "💠 Contribuições", "⚙️ Configurações",
        "🧾 Despesas", "👥 Usuários e acessos", "🔒 Senhas",
    ]
    titulos = {
        a.label: [m.value for m in a.markdown if m.value.startswith("### ")] for a in at.tabs
    }
    assert "### Dados da igreja" in titulos["🏛️ Igreja"]
    assert "### Contribuições online" in titulos["💠 Contribuições"]
    assert "### Subcategorias de despesas" in titulos["🧾 Despesas"]
    assert "### Controle de acessos" in titulos["👥 Usuários e acessos"]
    assert "### Alterar senha principal" in titulos["🔒 Senhas"]
