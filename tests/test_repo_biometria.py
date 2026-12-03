"""Testes do registro de consentimento para biometria facial (etapa 1).

Usa bancos SQLite temporarios: nenhum dado real e tocado.
"""
import pytest

from data import repo_base
from data import repository as repo
from data.models import Cadastro
from data.repo_biometria import VERSAO_TERMO_BIOMETRIA


@pytest.fixture
def tenant(tmp_path, monkeypatch):
    """Cria um tenant temporario com um membro cadastrado. Retorna (slug, id_cadastro)."""
    dados = tmp_path / "dados"
    tenants = dados / "tenants"
    logos = dados / "logos"
    backups = dados / "backups"
    for pasta in (dados, tenants, logos, backups):
        pasta.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(repo_base, "DATA_DIR", dados)
    monkeypatch.setattr(repo_base, "MASTER_DB", dados / "master.db")
    monkeypatch.setattr(repo_base, "TENANTS_DIR", tenants)
    monkeypatch.setattr(repo_base, "LOGOS_DIR", logos)
    monkeypatch.setattr(repo_base, "BACKUP_DIR", backups)
    repo.inicializar_master()

    slug = "igreja-bio"
    repo.inicializar_tenant(slug)
    membro = Cadastro(
        nome="Membro Teste",
        tipo_cadastro="Membro",
        situacao="Ativo",
        cpf="52998224725",
    )
    id_cadastro = repo.inserir_cadastro(slug, membro)
    return slug, id_cadastro


def test_sem_registro_nao_ha_consentimento_ativo(tenant):
    slug, id_cadastro = tenant
    assert repo.consentimento_ativo(slug, id_cadastro) is False


def test_registrar_torna_consentimento_ativo(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro, registrado_por="Secretaria")
    assert repo.consentimento_ativo(slug, id_cadastro) is True


def test_segundo_aceite_com_consentimento_ativo_e_recusado(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro)
    with pytest.raises(ValueError, match="ja possui consentimento ativo"):
        repo.registrar_consentimento(slug, id_cadastro)


def test_revogar_desativa_e_permite_novo_aceite(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro)

    assert repo.revogar_consentimento(slug, id_cadastro) is True
    assert repo.consentimento_ativo(slug, id_cadastro) is False

    repo.registrar_consentimento(slug, id_cadastro)
    assert repo.consentimento_ativo(slug, id_cadastro) is True


def test_revogar_sem_consentimento_retorna_false(tenant):
    slug, id_cadastro = tenant
    assert repo.revogar_consentimento(slug, id_cadastro) is False


def test_registro_guarda_versao_do_termo_e_quem_registrou(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro, registrado_por="Secretaria")

    db = repo_base._tenant_db(slug)
    with repo_base._conn(db) as conn:
        row = conn.execute(
            "SELECT versao_termo, registrado_por, revogado_em FROM consentimentos_biometricos"
        ).fetchone()
    assert row["versao_termo"] == VERSAO_TERMO_BIOMETRIA
    assert row["registrado_por"] == "Secretaria"
    assert row["revogado_em"] is None


def test_consentimento_e_isolado_por_membro(tenant):
    slug, id_cadastro = tenant
    outro = repo.inserir_cadastro(
        slug,
        Cadastro(nome="Outro Membro", tipo_cadastro="Membro", situacao="Ativo", cpf="11144477735"),
    )
    repo.registrar_consentimento(slug, id_cadastro)
    assert repo.consentimento_ativo(slug, outro) is False


def test_salvar_template_sem_consentimento_e_recusado(tenant):
    slug, id_cadastro = tenant
    with pytest.raises(ValueError, match="Sem consentimento ativo"):
        repo.salvar_template_facial(slug, id_cadastro, [0.1, 0.2, 0.3])
    assert repo.listar_templates_faciais(slug) == {}


def test_salvar_template_com_consentimento_fica_disponivel(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro)
    repo.salvar_template_facial(slug, id_cadastro, [0.1, 0.2, 0.3])
    assert repo.listar_templates_faciais(slug) == {id_cadastro: [0.1, 0.2, 0.3]}


def test_salvar_template_substitui_o_anterior(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro)
    repo.salvar_template_facial(slug, id_cadastro, [0.1, 0.2])
    repo.salvar_template_facial(slug, id_cadastro, [0.9, 0.8])
    assert repo.listar_templates_faciais(slug) == {id_cadastro: [0.9, 0.8]}


def test_revogar_apaga_o_template_facial(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro)
    repo.salvar_template_facial(slug, id_cadastro, [0.1, 0.2])

    repo.revogar_consentimento(slug, id_cadastro)

    db = repo_base._tenant_db(slug)
    with repo_base._conn(db) as conn:
        n = conn.execute("SELECT COUNT(*) AS n FROM templates_faciais").fetchone()["n"]
    assert n == 0
    assert repo.listar_templates_faciais(slug) == {}


def test_vetor_invalido_e_recusado(tenant):
    slug, id_cadastro = tenant
    repo.registrar_consentimento(slug, id_cadastro)
    with pytest.raises(ValueError, match="invalido"):
        repo.salvar_template_facial(slug, id_cadastro, [])
    with pytest.raises(ValueError, match="invalido"):
        repo.salvar_template_facial(slug, id_cadastro, ["a", "b"])
