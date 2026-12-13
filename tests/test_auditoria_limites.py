"""Correcoes da auditoria (itens 5 a 11, dez/2026): limites de tentativas,
bloqueio de login por IP, API, alerta de backup e senha inicial fora do log."""
import datetime
import logging

import pytest
from fastapi.testclient import TestClient

from api import chaves as api_chaves
from api import main as api_main
from api.chaves import gerar_chave
from data import repo_base
from data import repository as repo
from data.models import Igreja

SLUG = "igreja-lim"
SENHA = "senha-forte-123456"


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
    repo.criar_igreja(Igreja(nome="Igreja Lim", slug=SLUG, email_admin="a@b.c",
                             senha_hash=repo.hash_senha(SENHA), plano="basico"))
    repo.inicializar_tenant(SLUG)
    api_main._contadores.clear()
    api_main._falhas.clear()
    api_main._chaves_validas.clear()
    yield dados
    repo.definir_ip_cliente("")


# 6. Login -----------------------------------------------------------------

def _errar(n):
    for _ in range(n):
        assert repo.autenticar_igreja(SLUG, "senha-errada-qualquer") is None


def test_erros_de_um_ip_nao_bloqueiam_outro_ip(banco):
    repo.definir_ip_cliente("203.0.113.10")
    _errar(5)
    assert repo.autenticar_igreja(SLUG, SENHA) is None  # este IP ficou bloqueado

    repo.definir_ip_cliente("198.51.100.7")
    assert repo.autenticar_igreja(SLUG, SENHA) is not None  # a igreja continua entrando


def test_muitos_ips_bloqueiam_a_conta(banco):
    for i in range(repo_base.LOGIN_FALHAS_POR_CONTA):
        repo.definir_ip_cliente(f"203.0.113.{i}")
        _errar(1)
    repo.definir_ip_cliente("198.51.100.7")
    assert repo.autenticar_igreja(SLUG, SENHA) is None


def test_sem_ip_mantem_bloqueio_de_5_por_conta(banco):
    repo.definir_ip_cliente("")
    _errar(5)
    assert repo.autenticar_igreja(SLUG, SENHA) is None


def test_erros_antigos_nao_acumulam(banco):
    repo.definir_ip_cliente("")
    _errar(4)
    antigo = (repo_base._agora_utc() - datetime.timedelta(hours=1)).isoformat()
    with repo_base._conn(repo_base.MASTER_DB) as conn:
        conn.execute("UPDATE tentativas_login SET ultima_falha=?", (antigo,))
    _errar(1)  # recomeca a contagem: 1 erro, sem bloqueio
    assert repo.autenticar_igreja(SLUG, SENHA) is not None


def test_redefinir_senha_libera_todos_os_ips(banco):
    repo.definir_ip_cliente("203.0.113.10")
    _errar(5)
    igreja = repo.buscar_igreja_por_slug(SLUG)
    nova = "outra-senha-forte-789"
    repo.redefinir_senha_acesso_usuario(SLUG, "igreja", igreja["id"], nova)
    assert repo.autenticar_igreja(SLUG, nova) is not None


# 7 e 8. Paginas publicas ----------------------------------------------------

def test_limite_publico_por_ip_e_por_igreja(banco):
    (lim_ip, _), (lim_igreja, _) = repo_base.LIMITES_PUBLICOS["contribuicao"]
    repo.definir_ip_cliente("203.0.113.10")
    for _ in range(lim_ip):
        assert not repo.limite_publico_atingido("contribuicao", SLUG)
        repo.registrar_uso_publico("contribuicao", SLUG)
    assert repo.limite_publico_atingido("contribuicao", SLUG)

    repo.definir_ip_cliente("198.51.100.7")  # outro visitante segue livre
    assert not repo.limite_publico_atingido("contribuicao", SLUG)
    for i in range(lim_igreja):
        repo.definir_ip_cliente(f"192.0.2.{i % 200}")
        repo.registrar_uso_publico("contribuicao", SLUG)
    repo.definir_ip_cliente("198.51.100.8")
    assert repo.limite_publico_atingido("contribuicao", SLUG)  # teto geral da igreja
    assert not repo.limite_publico_atingido("contribuicao", "outra-igreja")


def test_limite_publico_expira(banco):
    repo.definir_ip_cliente("203.0.113.10")
    lim_ip = repo_base.LIMITES_PUBLICOS["cpf_publico"][0][0]
    for _ in range(lim_ip):
        repo.registrar_uso_publico("cpf_publico", SLUG)
    assert repo.limite_publico_atingido("cpf_publico", SLUG)
    antigo = (repo_base._agora_utc() - datetime.timedelta(hours=2)).isoformat()
    with repo_base._conn(repo_base.MASTER_DB) as conn:
        conn.execute("UPDATE limites_publicos SET inicio=?", (antigo,))
    assert not repo.limite_publico_atingido("cpf_publico", SLUG)


# 5. API ----------------------------------------------------------------------

@pytest.fixture
def cliente(banco):
    return TestClient(api_main.app)


def _contar_verificacoes(monkeypatch):
    chamadas = {"n": 0}
    original = api_chaves.verificar_chave

    def contando(chave):
        chamadas["n"] += 1
        return original(chave)

    monkeypatch.setattr(api_main, "verificar_chave", contando)
    return chamadas


def test_chaves_falsas_param_de_ser_verificadas(cliente, monkeypatch):
    chamadas = _contar_verificacoes(monkeypatch)
    url = f"/v1/igrejas/{SLUG}/membros"
    for i in range(api_main.LIMITE_FALHAS_IP):
        r = cliente.get(url, headers={"X-API-Key": f"fm_{SLUG}.falsa{i}"})
        assert r.status_code == 401
    r = cliente.get(url, headers={"X-API-Key": f"fm_{SLUG}.outra"})
    assert r.status_code == 429
    assert chamadas["n"] == api_main.LIMITE_FALHAS_IP  # a 11a nao custou PBKDF2


def test_chave_valida_fica_em_cache_e_troca_invalida(cliente, monkeypatch):
    chave = gerar_chave(SLUG, "leitura")
    chamadas = _contar_verificacoes(monkeypatch)
    url = f"/v1/igrejas/{SLUG}/membros"
    for _ in range(3):
        assert cliente.get(url, headers={"X-API-Key": chave}).status_code == 200
    assert chamadas["n"] == 1

    nova = gerar_chave(SLUG, "leitura")  # substitui a anterior
    assert cliente.get(url, headers={"X-API-Key": chave}).status_code == 401
    assert cliente.get(url, headers={"X-API-Key": nova}).status_code == 200


def test_memoria_dos_contadores_e_limitada(banco, monkeypatch):
    monkeypatch.setattr(api_main, "MAX_ENTRADAS_MEMORIA", 50)
    for i in range(200):
        api_main._limitar(f"chave-aleatoria-{i}")
    assert len(api_main._contadores) <= 50


# 10. Alerta de backup ----------------------------------------------------------

def test_alerta_de_backup_baixado(banco):
    from admin import painel
    assert painel._dias_desde_ultimo_backup_baixado() is None
    painel._registrar_backup_baixado()
    assert painel._dias_desde_ultimo_backup_baixado() == 0
    antigo = (datetime.datetime.now() - datetime.timedelta(days=9)).isoformat(timespec="seconds")
    repo.salvar_config(painel.CHAVE_ULTIMO_BACKUP_BAIXADO, antigo)
    assert painel._dias_desde_ultimo_backup_baixado() == 9


# 11. Senha inicial do super admin -------------------------------------------------

def test_senha_inicial_nao_vai_para_o_log(tmp_path, monkeypatch, caplog):
    dados = tmp_path / "novo"
    dados.mkdir()
    monkeypatch.setattr(repo_base, "MASTER_DB", dados / "master.db")
    monkeypatch.delenv("FIELMORDOMO_MASTER_PASSWORD", raising=False)
    with caplog.at_level(logging.WARNING):
        repo.inicializar_master()
    arquivo = dados / "senha_inicial_admin.txt"
    assert arquivo.exists()
    senha = arquivo.read_text(encoding="utf-8").split("temporaria: ")[1].split()[0]
    assert senha not in caplog.text
    assert repo.autenticar_super_admin("admin", senha)
