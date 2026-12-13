"""Agente de reconhecimento facial: regras, banco local, configuracao e API (escopo biometria)."""
import json

import pytest
from fastapi.testclient import TestClient

from agente_facial import config as cfg_mod
from agente_facial.banco_local import BancoVetores
from agente_facial.regras import Cooldown, escolher_evento
from api import main as api_main
from api.chaves import gerar_chave
from data import repo_base
from data import repository as repo
from data.models import Cadastro, Igreja


# ─── regras puras ─────────────────────────────────────────────────────

def test_cooldown_bloqueia_repeticao_dentro_do_intervalo():
    cd = Cooldown(600)
    cd.marcar((1, 9), agora=100.0)
    assert cd.pode((1, 9), agora=200.0) is False
    assert cd.pode((1, 9), agora=700.0) is True


def test_cooldown_e_por_pessoa_e_evento():
    cd = Cooldown(600)
    cd.marcar((1, 9), agora=0.0)
    assert cd.pode((2, 9), agora=10.0) is True
    assert cd.pode((1, 8), agora=10.0) is True


def test_escolher_evento():
    assert escolher_evento([]) is None
    assert escolher_evento([{"id_evento": 3}, {"id_evento": 4}]) == {"id_evento": 3}


# ─── banco local ──────────────────────────────────────────────────────

def test_banco_salva_substitui_e_lista(tmp_path):
    b = BancoVetores(str(tmp_path / "v.db"))
    b.salvar(1, [0.1, 0.2])
    b.salvar(1, [0.9, 0.8])
    b.salvar(2, [0.5, 0.5])
    assert b.todos() == {1: [0.9, 0.8], 2: [0.5, 0.5]}


def test_manter_somente_apaga_revogados(tmp_path):
    b = BancoVetores(str(tmp_path / "v.db"))
    b.salvar(1, [1.0])
    b.salvar(2, [1.0])
    b.salvar(3, [1.0])
    assert b.manter_somente([1, 3]) == 1
    assert sorted(b.todos()) == [1, 3]


def test_manter_somente_com_lista_vazia_apaga_tudo(tmp_path):
    b = BancoVetores(str(tmp_path / "v.db"))
    b.salvar(1, [1.0])
    assert b.manter_somente([]) == 1
    assert b.todos() == {}


# ─── configuracao ─────────────────────────────────────────────────────

def test_config_recusa_campos_obrigatorios_vazios(tmp_path):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"slug": "x", "api_url": "", "chave": "", "rtsp_url": "rtsp://a"}),
                       encoding="utf-8")
    with pytest.raises(ValueError, match="api_url"):
        cfg_mod.carregar(str(caminho))


def test_config_carrega_valores_padrao(tmp_path):
    caminho = tmp_path / "config.json"
    caminho.write_text(json.dumps({"slug": "x", "api_url": "http://a", "chave": "fm_x.y",
                                   "rtsp_url": "rtsp://a", "campo_desconhecido": 1}), encoding="utf-8")
    cfg = cfg_mod.carregar(str(caminho))
    assert cfg.cooldown_min == 10
    assert cfg.intervalo_amostragem_s == 1.0


# ─── API (escopo biometria) ───────────────────────────────────────────

@pytest.fixture
def cliente(tmp_path, monkeypatch):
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

    slug = "igreja-bio"
    repo.criar_igreja(Igreja(nome="Igreja Bio", slug=slug, email_admin="a@exemplo.com",
                             senha_hash=repo.hash_senha("senha-forte-123")))
    repo.inicializar_tenant(slug)
    id_membro = repo.inserir_cadastro(slug, Cadastro(
        nome="Membro Teste", tipo_cadastro="Membro", situacao="Ativo", cpf="52998224725"))
    id_evento = repo.salvar_geo_evento(
        slug, nome="Culto", data="2026-12-06", latitude=-16.0, longitude=-49.0,
        captura_habilitada=True, ativo=True)
    chave_bio = gerar_chave(slug, "biometria")
    chave_leitura = gerar_chave(slug, "leitura")
    return {
        "client": TestClient(api_main.app),
        "slug": slug,
        "id_membro": id_membro,
        "id_evento": id_evento,
        "chave_bio": chave_bio,
        "chave_leitura": chave_leitura,
    }


def _url(slug, sufixo):
    return f"/v1/igrejas/{slug}/biometria/{sufixo}"


def test_chave_de_leitura_nao_acessa_biometria(cliente):
    r = cliente["client"].get(_url(cliente["slug"], "consentimentos-ativos"),
                              headers={"X-API-Key": cliente["chave_leitura"]})
    assert r.status_code == 403


def test_consentimentos_ativos_lista_so_quem_aceitou(cliente):
    slug, id_membro = cliente["slug"], cliente["id_membro"]
    headers = {"X-API-Key": cliente["chave_bio"]}
    assert cliente["client"].get(_url(slug, "consentimentos-ativos"), headers=headers).json() == {"ids": []}
    repo.registrar_consentimento(slug, id_membro)
    assert cliente["client"].get(_url(slug, "consentimentos-ativos"), headers=headers).json() == {"ids": [id_membro]}


def test_presenca_sem_consentimento_e_recusada(cliente):
    r = cliente["client"].post(
        _url(cliente["slug"], "presencas"),
        json={"id_cadastro": cliente["id_membro"], "id_evento": cliente["id_evento"]},
        headers={"X-API-Key": cliente["chave_bio"]},
    )
    assert r.status_code == 403


def test_presenca_com_consentimento_e_evento_aberto_e_registrada(cliente):
    slug = cliente["slug"]
    repo.registrar_consentimento(slug, cliente["id_membro"])
    r = cliente["client"].post(
        _url(slug, "presencas"),
        json={"id_cadastro": cliente["id_membro"], "id_evento": cliente["id_evento"]},
        headers={"X-API-Key": cliente["chave_bio"]},
    )
    assert r.status_code == 201, r.text
    assert "reconhecimento facial" in r.json()["status"]


def test_presenca_em_evento_com_captura_desabilitada_retorna_409(cliente):
    slug = cliente["slug"]
    repo.registrar_consentimento(slug, cliente["id_membro"])
    id_fechado = repo.salvar_geo_evento(slug, nome="Fechado", data="2026-12-06",
                                        latitude=-16.0, longitude=-49.0, captura_habilitada=False)
    r = cliente["client"].post(
        _url(slug, "presencas"),
        json={"id_cadastro": cliente["id_membro"], "id_evento": id_fechado},
        headers={"X-API-Key": cliente["chave_bio"]},
    )
    assert r.status_code == 409
    assert r.json()["detail"] == "Captura desabilitada"


def test_eventos_em_andamento_lista_evento_aberto(cliente):
    r = cliente["client"].get(_url(cliente["slug"], "eventos-em-andamento"),
                              headers={"X-API-Key": cliente["chave_bio"]})
    ids = [e["id_evento"] for e in r.json()["eventos"]]
    assert cliente["id_evento"] in ids


def test_revogar_consentimento_remove_da_lista_de_ativos(cliente):
    slug, id_membro = cliente["slug"], cliente["id_membro"]
    headers = {"X-API-Key": cliente["chave_bio"]}
    repo.registrar_consentimento(slug, id_membro)
    repo.revogar_consentimento(slug, id_membro)
    assert cliente["client"].get(_url(slug, "consentimentos-ativos"), headers=headers).json() == {"ids": []}


# ─── sincronizacao do agente ──────────────────────────────────────────

class _ApiFalsa:
    def __init__(self, ids=None, erro=None):
        self._ids = ids
        self._erro = erro

    def consentimentos_ativos(self):
        if self._erro:
            raise self._erro
        return self._ids


class _CfgFalsa:
    slug = "x"


def test_sincronizar_apaga_vetor_de_quem_revogou(tmp_path):
    from agente_facial.executar import sincronizar
    b = BancoVetores(str(tmp_path / "v.db"))
    b.salvar(1, [1.0])
    b.salvar(2, [1.0])
    sincronizar(_CfgFalsa(), b, _ApiFalsa(ids=[1]))
    assert sorted(b.todos()) == [1]


def test_sincronizar_com_api_fora_nao_apaga_nada(tmp_path):
    from agente_facial.executar import sincronizar
    from agente_facial.api_cliente import ErroApi
    b = BancoVetores(str(tmp_path / "v.db"))
    b.salvar(1, [1.0])
    sincronizar(_CfgFalsa(), b, _ApiFalsa(erro=ErroApi(503, "indisponivel")))
    assert sorted(b.todos()) == [1]


# ─── escolha do evento (item 9) ───────────────────────────────────────

def test_escolher_evento_usa_o_que_comecou_mais_recentemente():
    eventos = [
        {"id_evento": 1, "hora_inicio": "08:00"},
        {"id_evento": 2, "hora_inicio": "19:00"},
        {"id_evento": 3, "hora_inicio": ""},
    ]
    assert escolher_evento(eventos)["id_evento"] == 2


def test_escolher_evento_fixo_so_se_estiver_aberto():
    eventos = [{"id_evento": 1, "hora_inicio": "08:00"}, {"id_evento": 2, "hora_inicio": "19:00"}]
    assert escolher_evento(eventos, id_fixo=1)["id_evento"] == 1
    assert escolher_evento(eventos, id_fixo=99) is None


# ─── loop do agente com camera e API falsas (item 7) ──────────────────

class _CameraFalsa:
    def __init__(self, frames):
        self._frames = frames
        self.liberada = False

    def read(self):
        return True, object()

    def release(self):
        self.liberada = True


class _ApiLoop:
    def __init__(self, eventos, falhar_registro=0):
        self.eventos = eventos
        self.registros = []
        self._falhas = falhar_registro

    def consentimentos_ativos(self):
        return [5]

    def eventos_em_andamento(self):
        return self.eventos

    def registrar_presenca(self, id_cadastro, id_evento):
        from agente_facial.api_cliente import ErroApi
        if self._falhas > 0:
            self._falhas -= 1
            raise ErroApi(503, "indisponivel")
        self.registros.append((id_cadastro, id_evento))
        return {"status": "Presente por reconhecimento facial"}


def _cfg_loop(**extra):
    from agente_facial.config import Config
    base = dict(slug="x", api_url="http://a", chave="fm_x.y", rtsp_url="rtsp://falso",
                intervalo_amostragem_s=0.0, cooldown_min=10)
    base.update(extra)
    return Config(**base)


@pytest.fixture
def loop(tmp_path, monkeypatch):
    import agente_facial.executar as ex
    monkeypatch.setattr(ex, "extrair_vetores", lambda frame: [[1.0, 0.0]])
    banco = BancoVetores(str(tmp_path / "v.db"))
    banco.salvar(5, [1.0, 0.0])
    return ex, banco


def test_loop_registra_presenca_uma_vez_por_cooldown(loop):
    ex, banco = loop
    api = _ApiLoop([{"id_evento": 9, "hora_inicio": "19:00"}])
    ex.executar(_cfg_loop(), banco, api, camera=lambda url: _CameraFalsa(10), max_leituras=10)
    assert api.registros == [(5, 9)]


def test_loop_tenta_de_novo_se_a_api_falhar(loop):
    ex, banco = loop
    api = _ApiLoop([{"id_evento": 9, "hora_inicio": "19:00"}], falhar_registro=2)
    ex.executar(_cfg_loop(), banco, api, camera=lambda url: _CameraFalsa(10), max_leituras=10)
    assert api.registros == [(5, 9)]


def test_loop_sem_evento_aberto_nao_registra(loop):
    ex, banco = loop
    api = _ApiLoop([])
    ex.executar(_cfg_loop(), banco, api, camera=lambda url: _CameraFalsa(10), max_leituras=10)
    assert api.registros == []


def test_loop_respeita_evento_fixo_da_configuracao(loop):
    ex, banco = loop
    api = _ApiLoop([{"id_evento": 9, "hora_inicio": "19:00"}, {"id_evento": 4, "hora_inicio": "08:00"}])
    ex.executar(_cfg_loop(id_evento=4), banco, api, camera=lambda url: _CameraFalsa(10), max_leituras=10)
    assert api.registros == [(5, 4)]


def test_loop_rosto_desconhecido_nao_registra(loop, monkeypatch):
    ex, banco = loop
    monkeypatch.setattr(ex, "extrair_vetores", lambda frame: [[0.0, 1.0]])
    api = _ApiLoop([{"id_evento": 9, "hora_inicio": "19:00"}])
    ex.executar(_cfg_loop(), banco, api, camera=lambda url: _CameraFalsa(10), max_leituras=10)
    assert api.registros == []


# ─── correcoes: resposta que nao e da API e membro inativo ─────────────

def _servidor_local(corpo: bytes, tipo: str):
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.end_headers()
            self.wfile.write(corpo)

        def do_POST(self):
            self.do_GET()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_cliente_resposta_html_vira_resposta_invalida():
    from agente_facial.api_cliente import ClienteApi, RespostaInvalida
    srv, url = _servidor_local(b"<html>Streamlit</html>", "text/html")
    try:
        api = ClienteApi(url, "fm_x.y", "x")
        for chamada in (api.consentimentos_ativos, api.eventos_em_andamento,
                        lambda: api.registrar_presenca(1, 1)):
            with pytest.raises(RespostaInvalida, match="nao e da API"):
                chamada()
    finally:
        srv.shutdown()


def test_cliente_json_sem_campo_esperado_vira_resposta_invalida():
    from agente_facial.api_cliente import ClienteApi, RespostaInvalida
    srv, url = _servidor_local(b'{"ok": true}', "application/json")
    try:
        api = ClienteApi(url, "fm_x.y", "x")
        with pytest.raises(RespostaInvalida):
            api.consentimentos_ativos()
        with pytest.raises(RespostaInvalida):
            api.eventos_em_andamento()
    finally:
        srv.shutdown()


def test_cliente_resposta_valida_continua_funcionando():
    from agente_facial.api_cliente import ClienteApi
    srv, url = _servidor_local(b'{"ids": [1, 2]}', "application/json")
    try:
        assert ClienteApi(url, "fm_x.y", "x").consentimentos_ativos() == [1, 2]
    finally:
        srv.shutdown()


class _ApiHtml(_ApiLoop):
    def __init__(self):
        super().__init__([{"id_evento": 9}])
        self.consultas = 0

    def consentimentos_ativos(self):
        from agente_facial.api_cliente import RespostaInvalida
        raise RespostaInvalida("Resposta que nao e da API")

    def eventos_em_andamento(self):
        from agente_facial.api_cliente import RespostaInvalida
        self.consultas += 1
        raise RespostaInvalida("Resposta que nao e da API")


def test_loop_nao_cai_com_resposta_invalida_e_espera_antes_de_tentar(loop, caplog):
    ex, banco = loop
    api = _ApiHtml()
    with caplog.at_level("ERROR", logger="agente_facial"):
        ex.executar(_cfg_loop(), banco, api, camera=lambda url: _CameraFalsa(10), max_leituras=10)
    assert api.registros == []
    assert api.consultas == 1  # depois da resposta invalida, espera antes de consultar de novo
    assert any("nao e da API" in r.getMessage() for r in caplog.records)


def test_sincronizar_com_resposta_invalida_nao_apaga_nada(tmp_path):
    from agente_facial.api_cliente import RespostaInvalida
    from agente_facial.executar import sincronizar
    b = BancoVetores(str(tmp_path / "v.db"))
    b.salvar(1, [1.0])
    sincronizar(_CfgFalsa(), b, _ApiFalsa(erro=RespostaInvalida("html")))
    assert sorted(b.todos()) == [1]


def _mudar_cadastro(slug, id_cadastro, **campos):
    import sqlite3
    db = repo_base._tenant_db(slug)
    with sqlite3.connect(db) as c:
        for k, v in campos.items():
            c.execute(f"UPDATE cadastros SET {k}=? WHERE id_cadastro=?", (v, id_cadastro))
        c.commit()


@pytest.mark.parametrize("campos,codigo,detalhe", [
    ({"situacao": "Inativo"}, 403, "Membro inativo."),
    ({"tipo_cadastro": "Fornecedor"}, 403, "Cadastro nao e de membro."),
])
def test_presenca_de_membro_inativo_ou_nao_membro_e_recusada(cliente, campos, codigo, detalhe):
    slug, id_membro = cliente["slug"], cliente["id_membro"]
    repo.registrar_consentimento(slug, id_membro)
    _mudar_cadastro(slug, id_membro, **campos)
    r = cliente["client"].post(
        _url(slug, "presencas"),
        json={"id_cadastro": id_membro, "id_evento": cliente["id_evento"]},
        headers={"X-API-Key": cliente["chave_bio"]},
    )
    assert r.status_code == codigo, r.text
    assert r.json()["detail"] == detalhe
    assert repo.listar_geo_presencas(slug, cliente["id_evento"]).empty


def test_presenca_de_cadastro_inexistente_retorna_404(cliente):
    r = cliente["client"].post(
        _url(cliente["slug"], "presencas"),
        json={"id_cadastro": 9999, "id_evento": cliente["id_evento"]},
        headers={"X-API-Key": cliente["chave_bio"]},
    )
    assert r.status_code == 404


def test_ajuda_do_cli_de_chaves_cita_biometria():
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-m", "api.chaves"], capture_output=True, text=True)
    assert "biometria" in r.stderr
