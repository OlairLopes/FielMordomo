"""A aba Acompanhamento Pastoral e liberada por usuario no Controle de acessos."""
import textwrap

import pytest
from streamlit.testing.v1 import AppTest

BASE = textwrap.dedent('''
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
    if repo.buscar_igreja_por_slug("igreja-p") is None:
        repo.criar_igreja(Igreja(nome="Igreja P", slug="igreja-p", email_admin="a@b.c",
                                 senha_hash=repo.hash_senha("x" * 16), plano="basico"))
        with repo_base._conn(repo_base._tenant_db("igreja-p")) as conn:
            repo_base._garantir_tabelas_acesso_usuarios(conn)
            conn.execute(
                "INSERT INTO lancamentos (data, tipo, categoria, valor) "
                "VALUES ('2026-02-10', 'Entrada', 'Dizimo', 100)")
            conn.execute(
                "INSERT INTO tesoureiros (nome, cpf, usuario, senha_hash, situacao) "
                "VALUES ('Ana', '11144477735', 'ana', 'x', 'Ativo')")
    st.session_state.igreja = repo.buscar_igreja_por_slug("igreja-p")
''')

DASHBOARD = BASE + textwrap.dedent('''
    repo.salvar_permissoes_usuario("igreja-p", "tesoureiro", 1, ["dashboard"])
    repo.salvar_permissoes_usuario("igreja-p", "pastor_auxiliar", 1, [])
    if LIBERADO:
        repo.salvar_permissoes_usuario("igreja-p", MODO, 1, ["dashboard", "acompanhamento_pastoral"])
    st.session_state.modo = MODO
    st.session_state[MODO] = {"id": 1, "nome": "Teste"}
    from modules import dashboard
    dashboard.render()
''')

CONTA = BASE + textwrap.dedent('''
    st.session_state.modo = "igreja"
    from modules import minha_conta
    minha_conta._render_controle_acessos("igreja-p")
    st.text("SALVO:" + ",".join(repo.obter_permissoes_usuario("igreja-p", "tesoureiro", 1)))
''')


def _app(tmp_path, script, **variaveis):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    cabecalho = "".join(f"{k} = {v!r}\n" for k, v in {"DADOS": str(dados), **variaveis}.items())
    arquivo = tmp_path / "app_teste.py"
    arquivo.write_text(cabecalho + script, encoding="utf-8")
    at = AppTest.from_file(str(arquivo), default_timeout=60).run()
    assert not at.exception
    return at


@pytest.mark.parametrize("modo, liberado, visivel", [
    ("igreja", False, True),
    ("tesoureiro", False, False),
    ("tesoureiro", True, True),
    ("pastor_auxiliar", False, False),
    ("pastor_auxiliar", True, True),
])
def test_aba_segue_o_controle_de_acessos(tmp_path, modo, liberado, visivel):
    if modo == "igreja":
        script = DASHBOARD.replace('st.session_state[MODO] = {"id": 1, "nome": "Teste"}', "")
    else:
        script = DASHBOARD
    at = _app(tmp_path, script, MODO=modo, LIBERADO=liberado)
    abas = [a.label for a in at.tabs]
    assert abas[:3] == ["Visão Executiva", "Despesas", "Receitas"]
    assert ("Acompanhamento Pastoral" in abas) is visivel
    if visivel:
        # liberar a aba nao dispensa a senha pastoral
        assert any("senha exclusiva" in i.value for i in at.info)


def test_liberar_exige_dashboard_e_salva(tmp_path):
    at = _app(tmp_path, CONTA)
    at.multiselect[0].set_value(["acompanhamento_pastoral"])
    at.button[0].click().run()
    assert any("Libere também o módulo Dashboard" in e.value for e in at.error)
    assert at.text[-1].value == "SALVO:"

    at.multiselect[0].set_value(["dashboard", "acompanhamento_pastoral"])
    at.button[0].click().run()
    assert not at.error
    assert at.text[-1].value == "SALVO:acompanhamento_pastoral,dashboard"
