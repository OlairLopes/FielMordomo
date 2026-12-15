"""A aba Acompanhamento Pastoral e liberada por usuario no Controle de acessos."""
import datetime
import textwrap

import pytest
from streamlit.testing.v1 import AppTest

from data import repo_equipe, repository as repo
from data.models import Igreja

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
        if repo.obter_acesso_pastoral("igreja-p", MODO, 1)["situacao"] == "sem_senha":
            repo.salvar_acesso_pastoral("igreja-p", MODO, 1, None, None, "senha-individual-1", "x" * 16)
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
    if modo == "igreja":
        assert any("senha exclusiva" in i.value for i in at.info)
    elif visivel:
        # liberar a aba nao dispensa a senha, que e a do proprio usuario
        campo = next(c for c in at.text_input if c.label == "Sua senha pastoral")
        campo.set_value("errada")
        botao = next(b for b in at.button if b.label == "Acessar acompanhamento pastoral")
        botao.click().run()
        assert any("incorreta" in e.value for e in at.error)
        next(c for c in at.text_input if c.label == "Sua senha pastoral").set_value("senha-individual-1")
        next(b for b in at.button if b.label == "Acessar acompanhamento pastoral").click().run()
        assert not at.exception
        assert "Sua senha pastoral" not in [c.label for c in at.text_input]


def _preencher(at, **campos):
    rotulos = {
        "senha": "Senha pastoral deste usuário",
        "confirma": "Confirmar senha pastoral deste usuário",
        "igreja": "Senha principal da igreja",
    }
    for nome, valor in campos.items():
        next(c for c in at.text_input if c.label == rotulos[nome]).set_value(valor)


def test_controle_de_acessos_libera_e_retira(tmp_path):
    at = _app(tmp_path, CONTA)
    at.multiselect[0].set_value(["acompanhamento_pastoral"])
    at.button[0].click().run()
    assert any("Libere também o módulo Dashboard" in e.value for e in at.error)

    at.multiselect[0].set_value(["dashboard", "acompanhamento_pastoral"])
    at.button[0].click().run()
    assert any("Defina a senha pastoral" in e.value for e in at.error)
    assert at.text[-1].value == "SALVO:"

    _preencher(at, senha="senha-individual-1", confirma="senha-individual-1", igreja="x" * 16)
    fim = datetime.date.today() + datetime.timedelta(days=30)
    at.date_input[1].set_value(fim)
    at.button[0].click().run()
    assert not at.error and not at.exception
    assert at.text[-1].value == "SALVO:acompanhamento_pastoral,dashboard"
    assert any(f"até {fim:%d/%m/%Y}" in m.value for m in at.success)
    assert all(not c.value for c in at.text_input)

    # salvar de novo sem senha mantem a atual; desmarcar retira tudo
    at.button[0].click().run()
    assert not at.error
    at.multiselect[0].set_value(["dashboard"])
    at.button[0].click().run()
    assert not at.error and at.text[-1].value == "SALVO:dashboard"


def test_bloquear_usuario_marcado_sem_senha(tmp_path):
    script = CONTA.replace(
        'from modules import minha_conta',
        'if "pronto" not in st.session_state:\n'
        '    repo.salvar_permissoes_usuario("igreja-p", "tesoureiro", 1, '
        '["dashboard", "acompanhamento_pastoral"])\n'
        '    st.session_state.pronto = True\n'
        'from modules import minha_conta')
    at = _app(tmp_path, script)
    assert any("ainda não tem senha" in a.value for a in at.warning)
    next(s for s in at.selectbox if s.label == "Situação do acesso").set_value("Bloqueado")
    at.button[0].click().run()
    assert not at.error and not at.exception
    assert next(s for s in at.selectbox if s.label == "Situação do acesso").value == "Bloqueado"


@pytest.fixture
def igreja(tmp_path, monkeypatch):
    from data import repo_base
    for nome, sub in (("DATA_DIR", ""), ("TENANTS_DIR", "tenants"), ("LOGOS_DIR", "logos"),
                      ("BACKUP_DIR", "backups")):
        (tmp_path / sub).mkdir(exist_ok=True)
        monkeypatch.setattr(repo_base, nome, tmp_path / sub)
    monkeypatch.setattr(repo_base, "MASTER_DB", tmp_path / "master.db")
    repo.inicializar_master()
    repo.criar_igreja(Igreja(nome="Igreja P", slug="igreja-p", email_admin="a@b.c",
                             senha_hash=repo.hash_senha("x" * 16), plano="basico"))
    return "igreja-p"


PASTOR = ("pastor_auxiliar", 1)
SENHA = "senha-individual-1"


def _liberar(slug, inicio=None, fim=None):
    repo.salvar_acesso_pastoral(slug, *PASTOR, inicio, fim, SENHA, "x" * 16)
    repo.salvar_permissoes_usuario(slug, *PASTOR, ["acompanhamento_pastoral"])


@pytest.mark.parametrize("hoje, situacao", [
    ("2027-01-04", "agendado"),
    ("2027-01-05", "vigente"),
    ("2027-01-31", "vigente"),
    ("2027-02-01", "encerrado"),
])
def test_periodo_inclui_as_duas_datas(igreja, monkeypatch, hoje, situacao):
    monkeypatch.setattr(repo_equipe, "_hoje_local", lambda: datetime.date.fromisoformat(hoje))
    _liberar(igreja, "2027-01-05", "2027-01-31")
    assert repo.obter_acesso_pastoral(igreja, *PASTOR)["situacao"] == situacao
    assert repo.autenticar_acesso_pastoral(igreja, *PASTOR, SENHA) is (situacao == "vigente")


def test_senhas_sao_independentes(igreja):
    repo.definir_senha_pastoral(igreja, "x" * 16, "senha-do-pastor-1")
    _liberar(igreja)
    assert repo.autenticar_acesso_pastoral(igreja, *PASTOR, SENHA)
    assert not repo.autenticar_acesso_pastoral(igreja, *PASTOR, "senha-do-pastor-1")
    assert not repo.autenticar_acesso_pastoral(igreja, "tesoureiro", 1, SENHA)
    assert not repo.autenticar_senha_pastoral(igreja, SENHA)
    for senha, principal in (("senha-do-pastor-1", "x" * 16), ("x" * 16, "x" * 16),
                             ("curta", "x" * 16), ("outra-senha-valida", "errada")):
        with pytest.raises(ValueError):
            repo.salvar_acesso_pastoral(igreja, *PASTOR, None, None, senha, principal)
    with pytest.raises(ValueError):
        repo.salvar_acesso_pastoral(igreja, *PASTOR, "2027-02-01", "2027-01-01")


def test_retirar_liberacao_apaga_a_senha(igreja):
    _liberar(igreja)
    repo.salvar_permissoes_usuario(igreja, *PASTOR, [])
    assert not repo.autenticar_acesso_pastoral(igreja, *PASTOR, SENHA)
    repo.salvar_permissoes_usuario(igreja, *PASTOR, ["acompanhamento_pastoral"])
    assert repo.obter_acesso_pastoral(igreja, *PASTOR)["situacao"] == "sem_senha"
