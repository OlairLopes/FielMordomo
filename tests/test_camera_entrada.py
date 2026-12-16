"""Camera da entrada: cadastro no site, API do agente e aplicacao no config.json."""
import datetime
import json
import textwrap

import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from agente_facial import camera, camera_remota
from agente_facial import config as cfg_mod
from agente_facial import executar as ex
from agente_facial.api_cliente import ErroApi
from api import main as api_main
from api.chaves import gerar_chave
from data import repo_base
from data import repository as repo
from data.models import Igreja

MAC_A, MAC_B = "0A:1B:2C:3D:4E:5F", "0A:1B:2C:3D:4E:60"


@pytest.fixture
def slug(tmp_path, monkeypatch):
    dados = tmp_path / "dados"
    for nome, sub in (("DATA_DIR", ""), ("TENANTS_DIR", "tenants"), ("LOGOS_DIR", "logos"), ("BACKUP_DIR", "backups")):
        (dados / sub).mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(repo_base, nome, dados / sub)
    monkeypatch.setattr(repo_base, "MASTER_DB", dados / "master.db")
    for tabela in (api_main._contadores, api_main._falhas, api_main._chaves_validas):
        tabela.clear()
    repo.inicializar_master()
    repo.criar_igreja(Igreja(nome="Igreja C", slug="igreja-c", email_admin="a@b.c", senha_hash=repo.hash_senha("x" * 16)))
    return "igreja-c"


@pytest.fixture
def agente(slug, tmp_path):
    """(cfg, api): config.json com a camera A e a API de verdade por tras."""
    arquivo = tmp_path / "config.json"
    arquivo.write_text(json.dumps({"slug": slug, "api_url": "http://x", "chave": "k", "rtsp_url": "x"}), encoding="utf-8")
    camera.salvar_camera(arquivo, camera.montar_url("192.168.1.10", "segredo"), MAC_A, "192.168.1.10")
    cliente, cab = TestClient(api_main.app), {"X-API-Key": gerar_chave(slug, "biometria")}

    class Api:
        def camera(self):
            r = cliente.get(f"/v1/igrejas/{slug}/biometria/camera", headers=cab)
            assert r.status_code == 200
            return r.json()["camera"]

        def informar_camera(self, situacao, versao, ip, mac):
            r = cliente.post(f"/v1/igrejas/{slug}/biometria/camera/status", headers=cab,
                             json={"situacao": situacao, "versao": versao, "ip": ip, "mac": mac})
            assert r.status_code == 200, r.text

        def consentimentos_ativos(self):
            return []

    return cfg_mod.carregar(str(arquivo)), Api()


def test_ip_novo_da_mesma_camera_mantem_a_chave(slug, agente):
    cfg, api = agente
    salvo = repo.salvar_camera_entrada(slug, "192.168.1.77", MAC_A)
    assert camera_remota.atualizar(cfg, api, "ok") is True
    assert cfg.rtsp_url.startswith("rtsp://admin:segredo@192.168.1.77:554/")
    assert cfg_mod.carregar(cfg.caminho).rtsp_url == cfg.rtsp_url
    assert camera_remota.atualizar(cfg, api, "ok") is False
    status = repo.obter_status_camera(slug)
    assert (status["situacao"], status["ip"], status["versao"]) == ("ok", "192.168.1.77", salvo["versao"])
    guardado = repo_base.obter_config_igreja(slug, "camera_entrada") + repo_base.obter_config_igreja(slug, "camera_entrada_status")
    assert "segredo" not in guardado


def test_outra_camera_espera_a_chave_e_depois_aplica(slug, agente):
    cfg, api = agente
    salvo = repo.salvar_camera_entrada(slug, "192.168.1.20", MAC_B)
    antes = cfg.rtsp_url
    assert camera_remota.atualizar(cfg, api, "ok") is False and cfg.rtsp_url == antes
    assert repo.obter_status_camera(slug)["situacao"] == "falta_chave"
    # alguem digita a chave na tela do computador, com o agente rodando
    camera.salvar_camera(cfg.caminho, camera.montar_url("192.168.1.20", "outra"), MAC_B, "192.168.1.20")
    assert camera_remota.atualizar(cfg, api, "ok") is True
    assert "outra@192.168.1.20" in cfg.rtsp_url
    camera_remota.atualizar(cfg, api, "ok")
    assert repo.obter_status_camera(slug)["versao"] == salvo["versao"]


def test_rtmp_configura_o_mediamtx(slug, agente, tmp_path, monkeypatch):
    cfg, api = agente
    monkeypatch.setattr(camera, "PASTA_MEDIAMTX", tmp_path)
    monkeypatch.setattr(camera, "ips_deste_computador", lambda: ["192.168.1.108"])
    repo.salvar_camera_entrada(slug, "192.168.1.20", MAC_B, rtmp=True, ip_computador="192.168.1.108")
    camera_remota.atualizar(cfg, api, "ok")
    assert repo.obter_status_camera(slug)["situacao"] == "erro"  # falta instalar
    (tmp_path / "mediamtx.exe").write_bytes(b"")
    assert camera_remota.atualizar(cfg, api, "ok") is True
    assert cfg.rtsp_url == camera.URL_LOCAL_RTMP
    assert "192.168.1.20" in (tmp_path / "mediamtx.yml").read_text(encoding="utf-8")


def test_falha_da_api_nao_muda_nada(agente):
    cfg, _ = agente

    class Fora:
        def camera(self):
            raise ErroApi(404, "Not Found")

    antes = cfg.rtsp_url
    assert camera_remota.atualizar(cfg, Fora(), "ok") is False and cfg.rtsp_url == antes


def test_loop_troca_de_camera_mesmo_com_a_atual_fora_do_ar(slug, agente, monkeypatch):
    cfg, api = agente
    repo.salvar_camera_entrada(slug, "192.168.1.77", MAC_A)
    abertas = []

    class Banco:
        def todos(self):
            return {}

        def manter_somente(self, ids):
            return 0

    class Cap:
        def read(self):
            return True, object()

        def release(self):
            pass

    ex.executar(cfg, Banco(), api, camera=lambda url: abertas.append(url) or Cap(), max_leituras=3)
    assert len(abertas) == 1 and "192.168.1.77" in abertas[0]


def test_api_exige_chave_de_biometria(slug):
    cliente = TestClient(api_main.app)
    url = f"/v1/igrejas/{slug}/biometria/camera"
    assert cliente.get(url).status_code == 401
    assert cliente.get(url, headers={"X-API-Key": gerar_chave(slug, "leitura")}).status_code == 403


@pytest.mark.parametrize("campos", [
    {"ip": "8.8.8.8", "mac": MAC_A}, {"ip": "192.168.1.5", "mac": ""},
    {"ip": "192.168.1.5", "mac": MAC_A, "porta": "0"},
    {"ip": "192.168.1.5", "mac": MAC_A, "rtmp": True, "ip_computador": "192.168.1.5"},
])
def test_cadastro_recusa_dados_invalidos(slug, campos):
    with pytest.raises(ValueError):
        repo.salvar_camera_entrada(slug, **campos)
    assert repo.obter_camera_entrada(slug) == {}


ABA = textwrap.dedent('''
    import streamlit as st
    from modules import camera_entrada
    camera_entrada.render_aba("igreja-c")
''')


def test_aba_salva_e_mostra_a_situacao(slug):
    at = AppTest.from_string(ABA, default_timeout=60).run()
    assert not at.exception
    assert any("ainda não se comunicou" in i.value for i in at.info)
    assert not any("chave" in c.label.lower() for c in at.text_input)

    def campo(rotulo):
        return next(c for c in at.text_input if c.label == rotulo)

    def salvar():
        next(b for b in at.button if b.label == "Salvar câmera").click().run()

    campo("IP da câmera").set_value("8.8.8.8")
    salvar()
    assert at.error
    campo("IP da câmera").set_value("192.168.1.103")
    campo("MAC da câmera").set_value("0a-1b-2c-3d-4e-5f")
    salvar()
    assert not at.exception and not at.error
    salvo = repo.obter_camera_entrada(slug)
    assert (salvo["ip"], salvo["mac"], salvo["porta"]) == ("192.168.1.103", MAC_A, 554)

    for situacao, versao, lista, trecho in (
        ("ok", "antiga", "info", "até 2 minutos"), ("ok", salvo["versao"], "success", "funcionando"),
        ("sem_imagem", salvo["versao"], "error", "não recebe imagem"), ("falta_chave", "", "warning", "chave de acesso"),
    ):
        repo.registrar_status_camera(slug, situacao, versao, "192.168.1.103", MAC_A)
        at.run()
        assert any(trecho in m.value for m in getattr(at, lista)), situacao
    velho = repo.obter_status_camera(slug)
    velho["em"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)).isoformat()
    repo_base.salvar_config_igreja(slug, "camera_entrada_status", json.dumps(velho))
    at.run()
    assert any("Sem contato" in m.value for m in at.warning)

    at.radio[0].set_value(at.radio[0].options[1]).run()
    campo("IP do computador que recebe as imagens").set_value("192.168.1.108")
    salvar()
    assert not at.exception and at.code[0].value == "rtmp://192.168.1.108:1935/entrada"


@pytest.mark.parametrize("modo, visivel", [("igreja", True), ("tesoureiro", False)])
def test_so_o_login_da_igreja_ve_a_aba(slug, modo, visivel):
    at = AppTest.from_string(textwrap.dedent(f'''
        import streamlit as st
        from modules import geo_frequencia as g
        st.session_state.modo = "{modo}"
        st.session_state.igreja = {{"slug": "igreja-c", "nome": "Igreja C"}}
        g.GEO_LIB_OK = True
        g._captura_unica_topo = lambda: None
        g.render()
    '''), default_timeout=60).run()
    assert not at.exception
    assert ("📷 Câmera" in [a.label for a in at.tabs]) is visivel
