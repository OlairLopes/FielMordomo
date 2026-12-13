"""Testes do envio de mensagens de aniversario pela API. Nenhuma mensagem real e enviada."""
import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from api.chaves import gerar_chave
from api.envio import obter_remetente
from data import repo_base
from data import repository as repo
from data.models import Cadastro, Igreja

DIA = "2026-11-20"


class RemetenteFalso:
    def __init__(self, ok=True):
        self.ok = ok
        self.enviados = []

    def enviar(self, telefone, texto):
        self.enviados.append((telefone, texto))
        return self.ok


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
    repo.criar_igreja(Igreja(nome="Igreja Teste", slug=slug, email_admin="a@exemplo.com",
                             senha_hash=repo.hash_senha("senha-forte-123")))
    repo.inicializar_tenant(slug)


def _membro(slug, nome, telefone="62999990000", situacao="ATIVO", tipo="MEMBRO", nascimento="1990-11-20"):
    return repo.inserir_cadastro(slug, Cadastro(
        nome=nome, tipo_cadastro=tipo, situacao=situacao, funcao="Membro",
        telefone=telefone, data_nascimento=nascimento, sexo="F",
    ))


@pytest.fixture
def cenario(banco):
    _igreja("igreja-a")
    ids = {
        "ana": _membro("igreja-a", "Ana Lima"),
        "bruno_sem_tel": _membro("igreja-a", "Bruno Sem Telefone", telefone=""),
        "carla_inativa": _membro("igreja-a", "Carla Inativa", situacao="INATIVO"),
        "diego_optout": _membro("igreja-a", "Diego Optout"),
        "elaine_outro_dia": _membro("igreja-a", "Elaine Outro Dia", nascimento="1985-03-05"),
    }
    repo.definir_opt_out_mensagens("igreja-a", ids["diego_optout"], True)
    fake = RemetenteFalso()
    api_main.app.dependency_overrides[obter_remetente] = lambda: fake
    yield {"cliente": TestClient(api_main.app), "remetente": fake, "ids": ids}
    api_main.app.dependency_overrides.clear()


def _cabecalho(escopo="aniversarios", slug="igreja-a"):
    return {"X-API-Key": gerar_chave(slug, escopo)}


def test_chave_de_leitura_nao_acessa_destinatarios(cenario):
    r = cenario["cliente"].get(f"/v1/igrejas/igreja-a/aniversarios/destinatarios?dia={DIA}",
                               headers=_cabecalho("leitura"))
    assert r.status_code == 403


def test_previa_lista_so_quem_deve_receber_com_telefone(cenario):
    r = cenario["cliente"].get(f"/v1/igrejas/igreja-a/aniversarios/destinatarios?dia={DIA}",
                               headers=_cabecalho())
    corpo = r.json()
    assert [i["nome"] for i in corpo["itens"]] == ["Ana Lima"]
    assert corpo["itens"][0]["telefone"] == "62999990000"
    motivos = {i["nome"]: i["motivo"] for i in corpo["ignorados"]}
    assert motivos == {"Bruno Sem Telefone": "sem telefone valido"}


def test_previa_nao_envia_nada(cenario):
    r = cenario["cliente"].post(f"/v1/igrejas/igreja-a/aniversarios/envios?dia={DIA}", headers=_cabecalho())
    corpo = r.json()
    assert corpo["modo"] == "previa"
    telefone_previa = corpo["itens"][0]["telefone"]
    assert telefone_previa.endswith("0000") and "62999990000" not in telefone_previa  # mascarado
    assert cenario["remetente"].enviados == []


def test_envio_confirmado_envia_uma_vez_e_nao_repete(cenario):
    cabecalho = _cabecalho()
    cliente = cenario["cliente"]
    primeiro = cliente.post(f"/v1/igrejas/igreja-a/aniversarios/envios?dia={DIA}&confirmar=true", headers=cabecalho).json()
    assert primeiro["modo"] == "envio" and primeiro["enviados"] == 1
    assert len(cenario["remetente"].enviados) == 1
    assert "Ana Lima" in cenario["remetente"].enviados[0][1]

    segundo = cliente.post(f"/v1/igrejas/igreja-a/aniversarios/envios?dia={DIA}&confirmar=true", headers=cabecalho).json()
    assert segundo["enviados"] == 0
    assert len(cenario["remetente"].enviados) == 1  # nao reenviou


def test_falha_no_envio_libera_nova_tentativa(cenario):
    cabecalho = _cabecalho()
    cenario["remetente"].ok = False
    falha = cenario["cliente"].post(f"/v1/igrejas/igreja-a/aniversarios/envios?dia={DIA}&confirmar=true", headers=cabecalho).json()
    assert falha["falhas"] == 1 and falha["enviados"] == 0

    cenario["remetente"].ok = True
    nova = cenario["cliente"].post(f"/v1/igrejas/igreja-a/aniversarios/envios?dia={DIA}&confirmar=true", headers=cabecalho).json()
    assert nova["enviados"] == 1


def test_data_invalida_retorna_400(cenario):
    r = cenario["cliente"].get("/v1/igrejas/igreja-a/aniversarios/destinatarios?dia=nao-e-data",
                               headers=_cabecalho())
    assert r.status_code == 400


def test_assinatura_vem_da_configuracao_da_igreja(cenario):
    repo.salvar_config_igreja("igreja-a", "assinatura_mensagens", "Pr. Teste")
    corpo = cenario["cliente"].get(f"/v1/igrejas/igreja-a/aniversarios/destinatarios?dia={DIA}",
                                   headers=_cabecalho()).json()
    assert corpo["itens"][0]["mensagem"].rstrip().endswith("Pr. Teste.")
