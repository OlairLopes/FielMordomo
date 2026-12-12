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


# ── Termo de consentimento (modelo da igreja) ────────────────────────────

def test_termo_nao_esta_em_rascunho():
    assert not VERSAO_TERMO_BIOMETRIA.startswith("rascunho")


def test_termo_busca_dados_no_cadastro_da_igreja_e_do_responsavel(tenant):
    from data.repo_biometria import dados_igreja_termo, pendencias_dados_igreja_termo
    slug, id_membro = tenant
    assert len(pendencias_dados_igreja_termo(dados_igreja_termo(slug))) == 5

    pastor = repo.inserir_cadastro(slug, Cadastro(
        nome="Pr. Joao Silva", tipo_cadastro="Membro", situacao="Ativo",
        cpf="11144477735", funcao="Pastor",
    ))
    repo.salvar_cadastro_igreja(slug, {
        "igreja_cnpj": "12.345.678/0001-90",
        "igreja_endereco": "Rua A, 10",
        "igreja_telefone": "(11) 99999-0000",
        "responsavel_legal_id": str(pastor),
    })
    dados = dados_igreja_termo(slug)
    assert dados["cnpj"] == "12.345.678/0001-90"
    assert dados["responsavel_nome"] == "Pr. Joao Silva"  # vem da ficha do membro
    assert dados["responsavel_cargo"] == "Pastor"          # sem cargo, usa a funcao da ficha
    assert dados["lgpd_telefone"] == "(11) 99999-0000"
    assert pendencias_dados_igreja_termo(dados) == []      # e-mail OU telefone basta

    repo.salvar_cadastro_igreja(slug, {**repo.obter_cadastro_igreja(slug),
                                       "responsavel_legal_cargo": "Pastor presidente"})
    assert dados_igreja_termo(slug)["responsavel_cargo"] == "Pastor presidente"


def test_termo_preenche_igreja_e_titular_e_deixa_branco_o_que_falta():
    from data.repo_biometria import LINHA_EM_BRANCO, montar_termo_biometria, termo_biometria_pdf
    secoes = dict(montar_termo_biometria(
        "Igreja X", {"cnpj": "12.345.678/0001-90"},
        {"nome": "Maria", "cpf": "529.982.247-25"},
    ))
    assert "Nome da Igreja: Igreja X" in secoes["1. IDENTIFICAÇÃO DA INSTITUIÇÃO"]
    assert "CNPJ: 12.345.678/0001-90" in secoes["1. IDENTIFICAÇÃO DA INSTITUIÇÃO"]
    assert f"Endereço: {LINHA_EM_BRANCO}" in secoes["1. IDENTIFICAÇÃO DA INSTITUIÇÃO"]
    assert "Nome completo: Maria" in secoes["8. IDENTIFICAÇÃO DO TITULAR"]
    assert f"Telefone: {LINHA_EM_BRANCO}" in secoes["8. IDENTIFICAÇÃO DO TITULAR"]
    assert any("NÃO AUTORIZO" in l for l in secoes["7. MANIFESTAÇÃO DE CONSENTIMENTO"])
    assert len(secoes) == 11
    assert termo_biometria_pdf("Igreja X", {}, {}).startswith(b"%PDF")
