"""Testes da API de leitura (membros e aniversariantes) com banco temporario."""
import datetime

import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from api.chaves import gerar_chave, verificar_chave
from data import repo_base
from data import repository as repo
from data.models import Cadastro, Igreja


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
    api_main._contadores.clear()
    api_main._falhas.clear()
    api_main._chaves_validas.clear()
    return dados


def _igreja(slug):
    repo.criar_igreja(Igreja(nome=f"Igreja {slug}", slug=slug, email_admin="a@exemplo.com",
                             senha_hash=repo.hash_senha("senha-forte-123")))
    repo.inicializar_tenant(slug)


def _membro(slug, nome, nascimento, situacao="ATIVO", tipo="MEMBRO"):
    repo.inserir_cadastro(slug, Cadastro(
        nome=nome, tipo_cadastro=tipo, situacao=situacao, funcao="Diacono",
        cpf="123.456.789-00", telefone="62999990000", data_nascimento=nascimento,
        logradouro="Rua X", cidade="Minacu",
    ))


@pytest.fixture
def cliente(banco):
    _igreja("igreja-a")
    _igreja("igreja-b")
    _membro("igreja-a", "Ana Lima", "1990-11-20")
    _membro("igreja-a", "Bruno Costa", "1985-03-05")
    _membro("igreja-a", "Carla Afastada", "1970-11-02", situacao="INATIVO")
    _membro("igreja-a", "Visitante Teste", "1999-11-10", tipo="VISITANTE")
    return TestClient(api_main.app)


def test_saude_nao_exige_chave(cliente):
    assert cliente.get("/v1/saude").json() == {"ok": True}


def test_sem_chave_retorna_401(cliente):
    assert cliente.get("/v1/igrejas/igreja-a/membros").status_code == 401


def test_chave_invalida_retorna_401(cliente):
    r = cliente.get("/v1/igrejas/igreja-a/membros", headers={"X-API-Key": "fm_igreja-a.errado"})
    assert r.status_code == 401


def test_chave_de_outra_igreja_retorna_403(cliente):
    chave_b = gerar_chave("igreja-b")
    r = cliente.get("/v1/igrejas/igreja-a/membros", headers={"X-API-Key": chave_b})
    assert r.status_code == 403


def test_chave_nao_fica_em_texto_no_banco(banco, cliente):
    chave = gerar_chave("igreja-a")
    segredo = chave.split(".", 1)[1]
    salvo = repo_base.obter_config_igreja("igreja-a", "api_chave_hash", "")
    assert salvo.startswith("pbkdf2_sha256$")
    assert segredo not in salvo
    assert verificar_chave(chave) == ("igreja-a", "leitura")


def test_membros_retorna_so_campos_minimos(cliente):
    chave = gerar_chave("igreja-a")
    r = cliente.get("/v1/igrejas/igreja-a/membros", headers={"X-API-Key": chave})
    assert r.status_code == 200
    corpo = r.json()
    nomes = {i["nome"] for i in corpo["itens"]}
    assert nomes == {"Ana Lima", "Bruno Costa", "Carla Afastada"}  # visitante fica de fora
    assert set(corpo["itens"][0]) == {"id_cadastro", "nome", "funcao", "situacao"}
    assert "cpf" not in str(corpo).lower() and "62999990000" not in str(corpo)


def test_filtro_por_situacao(cliente):
    chave = gerar_chave("igreja-a")
    r = cliente.get("/v1/igrejas/igreja-a/membros?situacao=ativo", headers={"X-API-Key": chave})
    assert {i["nome"] for i in r.json()["itens"]} == {"Ana Lima", "Bruno Costa"}


def test_aniversariantes_do_mes(cliente):
    chave = gerar_chave("igreja-a")
    r = cliente.get("/v1/igrejas/igreja-a/aniversariantes?mes=11", headers={"X-API-Key": chave})
    corpo = r.json()
    nomes = [i["nome"] for i in corpo["itens"]]
    # Mesmo criterio da tela de aniversariantes: membros de qualquer situacao; visitante fica de fora.
    assert sorted(nomes) == ["Ana Lima", "Carla Afastada"]
    item = next(i for i in corpo["itens"] if i["nome"] == "Ana Lima")
    assert item["data"] == "20/11" and item["dia"] == 20
    assert set(item) == {"id_cadastro", "nome", "dia", "data", "idade"}
    assert "telefone" not in str(corpo)


def test_aniversariantes_mes_atual_por_padrao(cliente):
    chave = gerar_chave("igreja-a")
    r = cliente.get("/v1/igrejas/igreja-a/aniversariantes", headers={"X-API-Key": chave})
    assert r.json()["mes"] == datetime.date.today().month


def test_limite_de_requisicoes(cliente):
    chave = gerar_chave("igreja-a")
    cabecalho = {"X-API-Key": chave}
    codigos = [cliente.get("/v1/igrejas/igreja-a/membros", headers=cabecalho).status_code
               for _ in range(api_main.LIMITE_REQUISICOES + 1)]
    assert codigos[-1] == 429
    assert codigos[0] == 200


def test_igreja_inexistente_com_chave_valida_de_outra(cliente):
    chave = gerar_chave("igreja-a")
    r = cliente.get("/v1/igrejas/igreja-zz/membros", headers={"X-API-Key": chave})
    assert r.status_code == 403
