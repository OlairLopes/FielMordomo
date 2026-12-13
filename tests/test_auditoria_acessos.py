"""Correcoes da auditoria de acessos (dez/2026):

1. A pagina publica de atualizacao cadastral nao altera a funcao ministerial.
2. A sincronizacao da recepcao automatica nao sobrescreve o PIN nem reativa
   usuario inativado/bloqueado pelo administrador.
3. Sessao aberta perde o acesso quando o usuario e inativado ou a igreja desativada.
4. A sincronizacao nao quebra com membro sem CPF e nao recalcula senhas a toa.
"""
import textwrap
import time

import pytest
from streamlit.testing.v1 import AppTest

from data import repo_base
from data import repository as repo
from data.models import Cadastro, Igreja

SLUG = "igreja-aud"
CPF = "52998224725"
NASC = "1980-05-10"


@pytest.fixture
def banco(tmp_path, monkeypatch):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(repo_base, "DATA_DIR", dados)
    monkeypatch.setattr(repo_base, "MASTER_DB", dados / "master.db")
    monkeypatch.setattr(repo_base, "TENANTS_DIR", dados / "tenants")
    monkeypatch.setattr(repo_base, "LOGOS_DIR", dados / "logos")
    monkeypatch.setattr(repo_base, "BACKUP_DIR", dados / "backups")
    repo.inicializar_master()
    repo.criar_igreja(Igreja(nome="Igreja Aud", slug=SLUG, email_admin="a@b.c",
                             senha_hash=repo.hash_senha("x" * 16), plano="basico"))
    return dados


def _membro(funcao="Membro", cpf=CPF, nome="Ana Souza"):
    return repo.inserir_cadastro(SLUG, Cadastro(
        nome=nome, tipo_cadastro="Membro", situacao="Ativo", funcao=funcao,
        cpf=cpf, data_nascimento=NASC))


def _recepcao_do_membro(id_cadastro):
    df = repo.listar_recepcao_usuarios(SLUG)
    linha = df[df["id_cadastro"] == id_cadastro]
    return None if linha.empty else linha.iloc[0]


# 1 -------------------------------------------------------------------------

def test_atualizacao_publica_nao_altera_funcao(banco):
    id_c = _membro(funcao="Membro")
    repo.atualizar_cadastro_publico(SLUG, id_c, CPF, NASC, {
        "nome": "Ana Souza", "funcao": "Diácono", "telefone": "75999990000",
    })
    cad = repo.carregar_cadastros(SLUG)
    assert cad.loc[cad["id_cadastro"] == id_c, "funcao"].iloc[0] == "Membro"
    assert cad.loc[cad["id_cadastro"] == id_c, "telefone"].iloc[0] != ""
    assert _recepcao_do_membro(id_c) is None


# 2 -------------------------------------------------------------------------

def test_pin_trocado_pelo_admin_continua_valendo(banco):
    id_c = _membro(funcao="Diácono")
    rec = _recepcao_do_membro(id_c)
    assert rec is not None
    assert repo.autenticar_recepcao(SLUG, rec["usuario"], CPF[-4:])  # PIN inicial

    repo.redefinir_senha_acesso_usuario(SLUG, "recepcao", int(rec["id_recepcao"]), "9137")
    repo.listar_acessos_usuarios(SLUG)  # roda a sincronizacao
    assert repo.autenticar_recepcao(SLUG, rec["usuario"], "9137")
    assert not repo.autenticar_recepcao(SLUG, rec["usuario"], CPF[-4:])


def test_bloqueio_do_admin_nao_e_revertido(banco):
    id_c = _membro(funcao="Diácono")
    rec = _recepcao_do_membro(id_c)
    repo.atualizar_situacao_acesso_usuario(SLUG, "recepcao", int(rec["id_recepcao"]), "Bloqueado")
    repo.listar_acessos_usuarios(SLUG)
    assert _recepcao_do_membro(id_c)["situacao"] == "Bloqueado"
    assert not repo.autenticar_recepcao(SLUG, rec["usuario"], CPF[-4:])


def test_perder_e_recuperar_funcao_inativa_e_reativa(banco):
    id_c = _membro(funcao="Diácono")
    cad = repo.carregar_cadastros(SLUG)
    registro = cad[cad["id_cadastro"] == id_c].iloc[0].to_dict()

    repo.atualizar_cadastro(SLUG, Cadastro(**{**_campos(registro), "funcao": "Membro"}))
    assert _recepcao_do_membro(id_c)["situacao"] == "Inativo"

    repo.atualizar_cadastro(SLUG, Cadastro(**{**_campos(registro), "funcao": "Diácono"}))
    assert _recepcao_do_membro(id_c)["situacao"] == "Ativo"


def _campos(registro):
    campos = set(Cadastro.__dataclass_fields__)
    return {k: v for k, v in registro.items() if k in campos}


# 4 -------------------------------------------------------------------------

def test_membro_elegivel_sem_cpf_nao_quebra(banco):
    id_sem_cpf = _membro(funcao="Diácono", cpf="", nome="Sem Cpf")
    assert _recepcao_do_membro(id_sem_cpf) is None
    id_ok = _membro(funcao="Auxiliar", nome="Com Cpf")
    acessos = repo.listar_acessos_usuarios(SLUG)
    assert (acessos["tipo_login"] == "recepcao").sum() == 1
    rec = _recepcao_do_membro(id_ok)
    assert repo.autenticar_recepcao(SLUG, rec["usuario"], CPF[-4:])


def test_sincronizacao_nao_recalcula_senhas(banco):
    for k in range(15):
        _membro(funcao="Diácono", cpf=f"{k:03d}52998220", nome=f"Membro {k}")
    inicio = time.perf_counter()
    repo.listar_acessos_usuarios(SLUG)
    assert time.perf_counter() - inicio < 1.0


# 3 -------------------------------------------------------------------------

def test_acesso_ainda_ativo(banco):
    id_c = _membro(funcao="Diácono")
    rec = _recepcao_do_membro(id_c)
    id_rec = int(rec["id_recepcao"])
    assert repo.acesso_ainda_ativo(SLUG, "igreja")
    assert repo.acesso_ainda_ativo(SLUG, "recepcao", id_rec)

    repo.atualizar_situacao_acesso_usuario(SLUG, "recepcao", id_rec, "Inativo")
    assert not repo.acesso_ainda_ativo(SLUG, "recepcao", id_rec)
    assert not repo.acesso_ainda_ativo(SLUG, "recepcao", None)
    assert not repo.acesso_ainda_ativo(SLUG, "modo_inexistente", id_rec)

    igreja = repo.buscar_igreja_por_slug(SLUG)
    repo.atualizar_igreja(igreja["id"], igreja["nome"], igreja["email_admin"], igreja["plano"], 0)
    assert not repo.acesso_ainda_ativo(SLUG, "igreja")


SCRIPT_SESSAO = textwrap.dedent('''
    import pathlib
    import streamlit as st
    from data import repo_base, repository as repo

    d = pathlib.Path(DADOS)
    repo_base.DATA_DIR = d
    repo_base.MASTER_DB = d / "master.db"
    repo_base.TENANTS_DIR = d / "tenants"
    repo_base.LOGOS_DIR = d / "logos"
    repo_base.BACKUP_DIR = d / "backups"
    if "modo" not in st.session_state and not st.session_state.get("_ja_logou"):
        st.session_state["_ja_logou"] = True
        st.session_state.autenticado = True
        st.session_state.modo = "recepcao"
        st.session_state.igreja = repo.buscar_igreja_por_slug(SLUG)
        st.session_state.recepcao = {"id": ID_REC, "nome": "Ana", "usuario": "ana"}
    from modules import auth
    st.session_state["resultado"] = auth.tela_login()
''')


def test_sessao_aberta_cai_quando_usuario_e_inativado(banco, tmp_path):
    id_c = _membro(funcao="Diácono")
    id_rec = int(_recepcao_do_membro(id_c)["id_recepcao"])
    script = tmp_path / "app_sessao.py"
    script.write_text(
        f"DADOS = {str(banco)!r}\nSLUG = {SLUG!r}\nID_REC = {id_rec}\n" + SCRIPT_SESSAO,
        encoding="utf-8",
    )
    at = AppTest.from_file(str(script), default_timeout=60).run()
    assert not at.exception
    assert at.session_state["resultado"] is True

    repo.atualizar_situacao_acesso_usuario(SLUG, "recepcao", id_rec, "Inativo")
    at.run()
    assert not at.exception
    assert at.session_state["resultado"] is False
    assert "modo" not in at.session_state
    assert any("sessão foi encerrada" in w.value for w in at.warning)
