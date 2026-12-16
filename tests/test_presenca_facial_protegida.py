"""Check-in por GPS posterior nao pode apagar presenca marcada por reconhecimento facial."""
import pytest

from data import repo_base
from data import repository as repo
from data.models import Cadastro, Igreja


@pytest.fixture
def base(tmp_path, monkeypatch):
    dados = tmp_path / "dados"
    for pasta in (dados, dados / "tenants", dados / "logos", dados / "backups"):
        pasta.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(repo_base, "DATA_DIR", dados)
    monkeypatch.setattr(repo_base, "MASTER_DB", dados / "master.db")
    monkeypatch.setattr(repo_base, "TENANTS_DIR", dados / "tenants")
    monkeypatch.setattr(repo_base, "LOGOS_DIR", dados / "logos")
    monkeypatch.setattr(repo_base, "BACKUP_DIR", dados / "backups")
    repo.inicializar_master()
    slug = "igreja-presenca"
    repo.criar_igreja(Igreja(nome="Igreja", slug=slug, email_admin="a@exemplo.com",
                             senha_hash=repo.hash_senha("senha-forte-123")))
    repo.inicializar_tenant(slug)
    id_membro = repo.inserir_cadastro(slug, Cadastro(
        nome="Membro Teste", tipo_cadastro="Membro", situacao="Ativo", cpf="52998224725"))
    id_evento = repo.salvar_geo_evento(
        slug, nome="Culto", data="2026-12-06", latitude=-16.0, longitude=-49.0,
        captura_habilitada=True, ativo=True)
    return slug, id_evento, id_membro


def _registrar(base, presente, status, distancia=0.0, dentro=True):
    slug, id_evento, id_membro = base
    repo.registrar_geo_presenca(
        slug=slug, id_evento=id_evento, id_cadastro=id_membro,
        latitude=-16.0, longitude=-49.0, distancia_m=distancia,
        dentro_raio=dentro, presente=presente, status=status,
    )


def _linha(base):
    slug, id_evento, _ = base
    df = repo.listar_geo_presencas(slug, id_evento)
    assert len(df) == 1
    return df.iloc[0]


FACIAL = "Presente por reconhecimento facial"


def test_gps_fora_do_raio_nao_apaga_presenca_facial(base):
    _registrar(base, True, FACIAL)
    _registrar(base, False, "Fora do raio", distancia=900.0, dentro=False)
    linha = _linha(base)
    assert int(linha["presente"]) == 1
    assert linha["status"] == FACIAL


def test_gps_presente_depois_mantem_o_registro_facial(base):
    _registrar(base, True, "Presente por reconhecimento facial (chegou atrasado)")
    _registrar(base, True, "Presente")
    linha = _linha(base)
    assert int(linha["presente"]) == 1
    assert linha["status"] == "Presente por reconhecimento facial (chegou atrasado)"


def test_novo_registro_facial_pode_atualizar(base):
    _registrar(base, True, FACIAL)
    _registrar(base, True, "Presente por reconhecimento facial (chegou atrasado)")
    assert _linha(base)["status"] == "Presente por reconhecimento facial (chegou atrasado)"


def test_facial_depois_do_gps_marca_presenca(base):
    _registrar(base, False, "Fora do raio", distancia=900.0, dentro=False)
    _registrar(base, True, FACIAL)
    linha = _linha(base)
    assert int(linha["presente"]) == 1
    assert linha["status"] == FACIAL


def test_gps_continua_atualizando_registro_de_gps(base):
    _registrar(base, False, "Fora do raio", distancia=900.0, dentro=False)
    _registrar(base, True, "Presente")
    linha = _linha(base)
    assert int(linha["presente"]) == 1
    assert linha["status"] == "Presente"
