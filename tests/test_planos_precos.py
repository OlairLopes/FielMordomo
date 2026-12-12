"""Preco dos planos ajustavel no Painel do Administrador."""
import pytest

from data import repo_base
from data import repository as repo
from utils import planos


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
    planos._cache_precos["ate"] = 0.0
    yield dados
    planos._cache_precos["ate"] = 0.0


def test_sem_ajuste_vale_o_preco_padrao(banco):
    assert planos.obter_plano("basico")["preco"] == "R$ 29,90/mês"
    assert planos.obter_plano("premium")["preco"] == "R$ 90,90/mês"
    assert planos.obter_plano("inexistente")["nome"] == "Basico"


def test_preco_ajustado_aparece_e_volta_ao_padrao(banco):
    planos.definir_preco_plano("profissional", 1234.5)
    assert planos.preco_mensal("profissional") == 1234.5
    assert planos.obter_plano("profissional")["preco"] == "R$ 1.234,50/mês"
    assert planos.obter_plano("basico")["preco"] == "R$ 29,90/mês"
    planos.definir_preco_plano("profissional", None)
    assert planos.obter_plano("profissional")["preco"] == "R$ 59,90/mês"


def test_preco_invalido_e_recusado(banco):
    with pytest.raises(ValueError):
        planos.definir_preco_plano("basico", -1)
    with pytest.raises(ValueError):
        planos.definir_preco_plano("ouro", 10)


def test_obter_plano_nao_altera_a_definicao(banco):
    planos.definir_preco_plano("basico", 10)
    planos.obter_plano("basico")["limite_membros"] = 1
    assert planos.PLANOS["basico"]["limite_membros"] == 50
