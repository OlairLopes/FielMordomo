"""Minha Conta: trocar a senha de um acesso restrito (ex.: Secretario Geral)
pela ficha deve valer na hora, mesmo com o login bloqueado por tentativas erradas."""
import textwrap

from streamlit.testing.v1 import AppTest

SCRIPT = textwrap.dedent('''
    import pathlib
    import streamlit as st
    from data import repo_base, repository as repo
    from data.models import Cadastro, Igreja

    d = pathlib.Path(DADOS)
    repo_base.DATA_DIR = d
    repo_base.MASTER_DB = d / "master.db"
    repo_base.TENANTS_DIR = d / "tenants"
    repo_base.LOGOS_DIR = d / "logos"
    repo_base.BACKUP_DIR = d / "backups"
    repo.inicializar_master()
    if repo.buscar_igreja_por_slug("igreja-t") is None:
        repo.criar_igreja(Igreja(nome="Igreja T", slug="igreja-t", email_admin="a@b.c",
                                 senha_hash=repo.hash_senha("x" * 16), plano="basico"))
        idc = repo.inserir_cadastro("igreja-t", Cadastro(
            nome="Maria Sec", tipo_cadastro="Membro", situacao="Ativo", cpf="52998224725"))
        repo.salvar_secretario_geral("igreja-t", "Maria Sec", "maria.sec", "senhaAntiga1",
                                     id_cadastro=idc)
    st.session_state.modo = "igreja"
    st.session_state.slug = "igreja-t"
    st.session_state.igreja = repo.buscar_igreja_por_slug("igreja-t")
    from modules import minha_conta
    minha_conta.render()
''')


def test_trocar_senha_do_secretario_geral_libera_bloqueio(tmp_path):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    script = tmp_path / "app_teste.py"
    script.write_text(f"DADOS = {str(dados)!r}\n" + SCRIPT, encoding="utf-8")

    at = AppTest.from_file(str(script), default_timeout=60).run()
    assert not at.exception

    from data import repo_base, repository as repo
    antigos = {n: getattr(repo_base, n) for n in
               ("DATA_DIR", "MASTER_DB", "TENANTS_DIR", "LOGOS_DIR", "BACKUP_DIR")}
    try:
        repo_base.DATA_DIR = dados
        repo_base.MASTER_DB = dados / "master.db"
        repo_base.TENANTS_DIR = dados / "tenants"
        repo_base.LOGOS_DIR = dados / "logos"
        repo_base.BACKUP_DIR = dados / "backups"
        for _ in range(10):  # bloqueia o login por tentativas erradas
            repo.autenticar_secretario_geral("igreja-t", "maria.sec", "errada")

        sel = next(s for s in at.selectbox if s.label == "Editar Secretario Geral")
        sel.set_value(sel.options[1]).run()
        campo = next(t for t in at.text_input if t.label == "Nova senha"
                     and t.form_id.startswith("form_editar_id_secretario_geral"))
        campo.set_value("senhaNova12345")
        next(b for b in at.button if b.label == "Atualizar Secretario Geral").click().run()
        assert not at.exception
        assert not at.error
        assert any("atualizado" in t.value for t in at.toast)

        assert repo.autenticar_secretario_geral("igreja-t", "maria.sec", "senhaNova12345")
        assert not repo.autenticar_secretario_geral("igreja-t", "maria.sec", "senhaAntiga1")
    finally:
        for nome, valor in antigos.items():
            setattr(repo_base, nome, valor)


def test_senha_curta_mostra_erro_e_nao_troca(tmp_path):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    script = tmp_path / "app_teste.py"
    script.write_text(f"DADOS = {str(dados)!r}\n" + SCRIPT, encoding="utf-8")

    at = AppTest.from_file(str(script), default_timeout=60).run()
    sel = next(s for s in at.selectbox if s.label == "Editar Secretario Geral")
    sel.set_value(sel.options[1]).run()
    campo = next(t for t in at.text_input if t.label == "Nova senha"
                 and t.form_id.startswith("form_editar_id_secretario_geral"))
    campo.set_value("curta")
    next(b for b in at.button if b.label == "Atualizar Secretario Geral").click().run()
    assert any("8 caracteres" in e.value for e in at.error)
