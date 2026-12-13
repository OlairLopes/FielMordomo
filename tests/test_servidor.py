"""Serviço único: Streamlit + API /v1 na mesma porta e no mesmo banco (app.py -> sistema.py + api)."""
import datetime
import pathlib

import pytest
from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route, WebSocketRoute

from api import main as api_main
from api.chaves import gerar_chave
from api.roteamento import EncaminharApi, eh_rota_api
from data import repo_base
from data import repository as repo
from data.models import Cadastro, Igreja
from data.repo_biometria import registrar_consentimento

RAIZ = pathlib.Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("caminho", ["/v1", "/v1/", "/v1/saude", "/v1/igrejas/x/biometria/presencas"])
def test_caminhos_da_api(caminho):
    assert eh_rota_api(caminho)


@pytest.mark.parametrize("caminho", [
    "", "/", "/v10", "/v1x", "/v2/saude", "/_stcore/stream", "/_stcore/health",
    "/app/static/pwa/manifest.webmanifest", "/docs", "/membros", "/V1/saude",
])
def test_caminhos_do_streamlit(caminho):
    assert not eh_rota_api(caminho)


def _app_interno():
    """Faz o papel do Streamlit: responde HTTP e websocket em /_stcore/stream."""

    async def pagina(request):
        return PlainTextResponse(f"streamlit:{request.url.path}:{request.headers.get('host')}")

    async def stream(websocket):
        await websocket.accept(subprotocol="streamlit")
        msg = await websocket.receive_text()
        await websocket.send_text(f"eco:{msg}")
        await websocket.close()

    return Starlette(routes=[
        WebSocketRoute("/_stcore/stream", stream),
        Route("/{caminho:path}", pagina),
    ])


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


@pytest.fixture
def cliente():
    return TestClient(EncaminharApi(_app_interno(), api_app=api_main.app))


def test_saude_vai_para_a_api(cliente):
    r = cliente.get("/v1/saude")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_v1_desconhecido_responde_json_da_api(cliente):
    r = cliente.get("/v1/nao-existe")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")


def test_telas_continuam_no_streamlit_com_o_mesmo_host(cliente):
    for caminho in ("/", "/v10", "/docs", "/app/static/pwa/manifest.webmanifest"):
        r = cliente.get(caminho, headers={"host": "fielmordomo.com.br"})
        assert r.status_code == 200
        assert r.text == f"streamlit:{caminho}:fielmordomo.com.br"


def test_websocket_do_streamlit_passa_direto(cliente):
    with cliente.websocket_connect("/_stcore/stream", subprotocols=["streamlit"]) as ws:
        assert ws.accepted_subprotocol == "streamlit"
        ws.send_text("oi")
        assert ws.receive_text() == "eco:oi"


def test_agente_registra_presenca_pelo_servico_unico(banco, cliente):
    """Fluxo do agente facial, pelo roteamento, gravando no banco da igreja."""
    slug = "igreja-bio"
    repo.criar_igreja(Igreja(nome="Igreja Bio", slug=slug, email_admin="a@exemplo.com",
                             senha_hash=repo.hash_senha("senha-forte-123")))
    repo.inicializar_tenant(slug)
    id_membro = repo.inserir_cadastro(slug, Cadastro(
        nome="Membro Teste", tipo_cadastro="Membro", situacao="Ativo", cpf="52998224725"))
    registrar_consentimento(slug, id_membro, "teste")
    id_evento = repo.salvar_geo_evento(
        slug, nome="Culto", data=datetime.date.today().isoformat(), latitude=-16.0, longitude=-49.0,
        captura_habilitada=True, ativo=True)
    cab = {"X-API-Key": gerar_chave(slug, "biometria")}
    base = f"/v1/igrejas/{slug}/biometria"

    assert cliente.get(f"{base}/consentimentos-ativos", headers=cab).json()["ids"] == [id_membro]
    eventos = cliente.get(f"{base}/eventos-em-andamento", headers=cab).json()["eventos"]
    assert [e["id_evento"] for e in eventos] == [id_evento]
    r = cliente.post(f"{base}/presencas", headers=cab,
                     json={"id_cadastro": id_membro, "id_evento": id_evento})
    assert r.status_code == 201

    presencas = repo.listar_geo_presencas(slug, id_evento)
    assert list(presencas["id_cadastro"]) == [id_membro]
    assert list(presencas["status"]) == ["Presente por reconhecimento facial"]


def test_streamlit_run_app_py_sobe_o_app_asgi_com_a_api():
    """`streamlit run app.py` (render.yaml OU comando do painel do Render) precisa subir o st.App com /v1."""
    from streamlit.web.server.app_discovery import discover_asgi_app

    resultado = discover_asgi_app(RAIZ / "app.py")
    assert resultado.is_asgi_app
    assert resultado.app_name == "app"
    texto = (RAIZ / "app.py").read_text(encoding="utf-8")
    assert 'st.App("sistema.py"' in texto
    assert "EncaminharApi" in texto
    assert "preparar_pwa" in texto  # app instalável sem depender do comando de início


def test_sistema_continua_sendo_um_script_streamlit():
    from streamlit.web.server.app_discovery import discover_asgi_app

    assert not discover_asgi_app(RAIZ / "sistema.py").is_asgi_app
    assert 'if __name__ == "__main__":' in (RAIZ / "sistema.py").read_text(encoding="utf-8")


def test_comando_de_inicio_nao_precisa_mudar():
    texto = (RAIZ / "render.yaml").read_text(encoding="utf-8")
    inicio = next(l for l in texto.splitlines() if l.strip().startswith("startCommand:"))
    assert "cp /etc/secrets/secrets.toml .streamlit/secrets.toml" in inicio
    assert "streamlit run app.py" in inicio
    assert "--server.port=10000" in inicio
    assert texto.count("- type: web") == 1  # um serviço só: sem custo novo, mesmo disco
    assert "mountPath: /opt/render/project/src/dados" in texto
    assert "streamlit run app.py" in (RAIZ / "Dockerfile").read_text(encoding="utf-8")
