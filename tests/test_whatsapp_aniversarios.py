"""Parabens de aniversario por WhatsApp (Evolution API). A chamada HTTP e SEMPRE simulada: nada e enviado de verdade."""
import datetime
import json
import logging

import pytest
import requests

from data import repo_aniversarios as repo_aniv
from data import repo_base
from data import repository as repo
from data.models import Cadastro, Igreja
from utils import agendador_aniversarios as agendador
from utils import evolution
from utils import whatsapp_aniversarios as wa

CHAVE_SECRETA = "chave-super-secreta-123"
HOJE = datetime.datetime(2026, 11, 20, 9, 30)
NASC_HOJE = "1990-11-20"


class RespostaFalsa:
    def __init__(self, status=200, corpo=None, texto=None):
        self.status_code = status
        self._corpo = corpo
        self.text = texto if texto is not None else json.dumps(corpo)

    def json(self):
        if self._corpo is None:
            raise ValueError("sem json")
        return self._corpo


class HttpFalso:
    """Substitui requests.post/get. Guarda as chamadas e responde conforme o roteiro."""

    def __init__(self):
        self.posts = []
        self.gets = []
        self.estado = "open"
        self.respostas = []  # fila de RespostaFalsa/Exception para os proximos POSTs
        self.padrao = RespostaFalsa(201, {"key": {"id": "ABC"}, "status": "PENDING"})

    def post(self, url, headers=None, json=None, timeout=None):
        self.posts.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        item = self.respostas.pop(0) if self.respostas else self.padrao
        if isinstance(item, Exception):
            raise item
        return item

    def get(self, url, headers=None, timeout=None):
        self.gets.append({"url": url, "headers": headers})
        return RespostaFalsa(200, {"instance": {"instanceName": "x", "state": self.estado}})


@pytest.fixture
def http(monkeypatch):
    falso = HttpFalso()
    monkeypatch.setattr(evolution.requests, "post", falso.post)
    monkeypatch.setattr(evolution.requests, "get", falso.get)
    return falso


@pytest.fixture
def ambiente(monkeypatch):
    monkeypatch.setenv("EVOLUTION_URL", "https://evolution.exemplo.test/")
    monkeypatch.setenv("EVOLUTION_API_KEY", CHAVE_SECRETA)
    monkeypatch.setenv("EVOLUTION_INSTANCIA", "fielmordomo-tablet")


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
    agendador._concluidos.clear()
    return dados


def _igreja(slug="igreja-a", nome="Igreja Teste"):
    repo.criar_igreja(Igreja(nome=nome, slug=slug, email_admin="a@exemplo.com",
                             senha_hash=repo.hash_senha("senha-forte-123")))
    repo.inicializar_tenant(slug)


def _membro(slug, nome, telefone="62981431589", situacao="ATIVO", tipo="MEMBRO", nascimento=NASC_HOJE, sexo="F"):
    return repo.inserir_cadastro(slug, Cadastro(
        nome=nome, tipo_cadastro=tipo, situacao=situacao, funcao="Membro",
        telefone=telefone, data_nascimento=nascimento, sexo=sexo,
    ))


def _ligar(slug="igreja-a", limite=50, modelo=None):
    assert wa.salvar_config(slug, True, modelo or wa.MODELO_PADRAO, limite, 9) == ""


class Dormir:
    def __init__(self):
        self.pausas = []

    def __call__(self, segundos):
        self.pausas.append(segundos)


def _rodar(slug="igreja-a", agora=HOJE, **kw):
    dormir = kw.pop("dormir", Dormir())
    return wa.executar_envio(slug, agora=agora, dormir=dormir, sortear=kw.pop("sortear", lambda a, b: b), **kw)


# ── telefone, modelo, datas ─────────────────────────────────────────────────────

@pytest.mark.parametrize("entrada,esperado", [
    ("62981431589", "5562981431589"),
    ("(62) 98143-1589", "5562981431589"),
    ("+55 62 98143-1589", "5562981431589"),
    ("062 98143-1589", "5562981431589"),
    ("5562981431589", "5562981431589"),
    ("6281431589", "5562981431589"),          # celular antigo, sem o nono digito
    ("(62) 3333-4444", None),                 # fixo: sem WhatsApp
    ("", None), (None, None), ("abc", None),
    ("981431589", None),                      # sem DDD
    ("(00) 99999-1234", None),                # DDD invalido
    ("62 99999-9999", None),                  # numero repetido
    ("62 3333-4444 / 62 98143-1589", "5562981431589"),   # varios numeros: usa o primeiro valido
    ("6298143158912345", None),
])
def test_normalizar_whatsapp_br(entrada, esperado):
    assert wa.normalizar_whatsapp_br(entrada) == esperado


def test_mensagem_preenche_variaveis_e_ignora_desconhecidas():
    texto = wa.montar_mensagem("Oi {primeiro_nome}, {tratamento} {nome} da {igreja}! {assinatura} {outra} {0}",
                               "MARIA DA SILVA", "F", "Igreja Teste", "Pr. Olair")
    assert texto == "Oi Maria, irmã Maria da Silva da Igreja Teste! Pr. Olair {outra} {0}"


def test_mensagem_padrao_tem_nome_e_assinatura():
    texto = wa.montar_mensagem(wa.MODELO_PADRAO, "João Souza", "M", "Igreja Teste", "Pr. Olair")
    assert "irmão João Souza" in texto and "Igreja Teste" in texto and texto.rstrip().endswith("Pr. Olair.")


def test_validar_modelo():
    assert wa.validar_modelo("Parabéns {nome}!") == ""
    assert wa.validar_modelo("Parabéns {primeiro_nome}!") == ""
    assert wa.validar_modelo("Parabéns!") != ""
    assert wa.validar_modelo("   ") != ""
    assert wa.validar_modelo("{nome}" + "x" * 2000) != ""


def test_aniversario_29_fev_em_ano_comum():
    nasc = datetime.date(1992, 2, 29)
    assert wa.faz_aniversario_em(nasc, datetime.date(2027, 2, 28))
    assert not wa.faz_aniversario_em(nasc, datetime.date(2027, 3, 1))
    assert wa.faz_aniversario_em(nasc, datetime.date(2028, 2, 29))
    assert not wa.faz_aniversario_em(nasc, datetime.date(2028, 2, 28))


# ── cliente Evolution (HTTP simulado) ───────────────────────────────────────────

def test_cliente_envia_com_url_cabecalho_e_corpo_corretos(http, ambiente):
    cliente = evolution.ClienteEvolution(evolution.config_do_ambiente())
    ok, detalhe, fatal = cliente.enviar("5562981431589", "oi")
    assert (ok, fatal) == (True, False)
    chamada = http.posts[0]
    assert chamada["url"] == "https://evolution.exemplo.test/message/sendText/fielmordomo-tablet"
    assert chamada["headers"]["apikey"] == CHAVE_SECRETA
    assert chamada["json"] == {"number": "5562981431589", "text": "oi", "delay": 1500}
    assert chamada["timeout"]


@pytest.mark.parametrize("resposta,fatal", [
    (RespostaFalsa(500, {"message": "erro interno"}), False),
    (RespostaFalsa(400, {"response": {"message": ["numero nao existe"]}}), False),
    (RespostaFalsa(401, {"message": "Unauthorized"}), True),
    (RespostaFalsa(404, {"message": "instance does not exist"}), True),
    (RespostaFalsa(201, {"status": "PENDING"}), False),   # 2xx sem "key" nao conta como enviado
    (RespostaFalsa(200, None, texto="<html>"), False),
])
def test_cliente_falhas(http, ambiente, resposta, fatal):
    http.respostas.append(resposta)
    ok, detalhe, e_fatal = evolution.ClienteEvolution(evolution.config_do_ambiente()).enviar("5562981431589", "oi")
    assert ok is False and e_fatal is fatal
    assert CHAVE_SECRETA not in detalhe


def test_cliente_erro_de_rede_nao_levanta(http, ambiente):
    http.respostas.append(requests.ConnectionError("sem rede " + CHAVE_SECRETA))
    ok, detalhe, fatal = evolution.ClienteEvolution(evolution.config_do_ambiente()).enviar("5562981431589", "oi")
    assert (ok, fatal) == (False, False)
    assert CHAVE_SECRETA not in detalhe


def test_cliente_estado(http, ambiente):
    cliente = evolution.ClienteEvolution(evolution.config_do_ambiente())
    assert cliente.estado() == "open"
    http.estado = "close"
    assert cliente.estado() == "close"
    assert http.gets[0]["url"].endswith("/instance/connectionState/fielmordomo-tablet")


def test_config_do_ambiente_nunca_mostra_a_chave(ambiente):
    cfg = evolution.config_do_ambiente()
    assert cfg.configurada and cfg.url == "https://evolution.exemplo.test"
    assert CHAVE_SECRETA not in repr(cfg) and CHAVE_SECRETA not in str(cfg)
    assert not evolution.config_do_ambiente({}).configurada


# ── configuracao por igreja ─────────────────────────────────────────────────────

def test_config_padrao_desligada_e_por_igreja(banco):
    _igreja("igreja-a")
    _igreja("igreja-b", "Igreja B")
    cfg = wa.ler_config("igreja-a")
    assert cfg["ativo"] is False and cfg["limite_dia"] == 50 and cfg["modelo"] == wa.MODELO_PADRAO
    _ligar("igreja-a", limite=10, modelo="Feliz aniversário, {nome}!")
    assert wa.ler_config("igreja-a")["ativo"] is True
    assert wa.ler_config("igreja-a")["limite_dia"] == 10
    assert wa.ler_config("igreja-b")["ativo"] is False


def test_salvar_config_recusa_modelo_sem_nome(banco):
    _igreja()
    assert wa.salvar_config("igreja-a", True, "Parabéns!", 50, 9) != ""
    assert wa.ler_config("igreja-a")["ativo"] is False


def test_salvar_config_ajusta_limites(banco):
    _igreja()
    wa.salvar_config("igreja-a", True, "{nome}", 99999, 99)
    cfg = wa.ler_config("igreja-a")
    assert cfg["limite_dia"] == wa.LIMITE_DIA_MAXIMO and cfg["hora_inicio"] == wa.HORA_FIM - 1


# ── fila ────────────────────────────────────────────────────────────────────────

def test_fila_so_tem_quem_pode_receber(banco):
    _igreja()
    ana = _membro("igreja-a", "ANA LIMA")
    _membro("igreja-a", "Bruno Sem Telefone", telefone="")
    _membro("igreja-a", "Carla Fixo", telefone="6233334444")
    _membro("igreja-a", "Diego Inativo", situacao="INATIVO")
    optout = _membro("igreja-a", "Eva Optout")
    repo_aniv.definir_opt_out_mensagens("igreja-a", optout)
    _membro("igreja-a", "Fabio Visitante", tipo="VISITANTE")
    _membro("igreja-a", "Gil Outro Dia", nascimento="1990-11-21")
    fila, ignorados = wa.montar_fila("igreja-a", HOJE)
    assert [i["id_cadastro"] for i in fila] == [ana]
    assert fila[0]["telefone"] == "5562981431589" and "Ana Lima" in fila[0]["mensagem"]
    assert {i["nome"] for i in ignorados} == {"Bruno Sem Telefone", "Carla Fixo"}


# ── envio ───────────────────────────────────────────────────────────────────────

def test_desligado_por_padrao_nao_chama_a_rede(banco, http, ambiente):
    _igreja()
    _membro("igreja-a", "Ana Lima")
    resumo = _rodar()
    assert resumo["enviados"] == 0 and "desligado" in resumo["parada"]
    assert http.posts == [] and http.gets == []


def test_sem_variaveis_de_ambiente_nao_envia(banco, http, monkeypatch):
    for nome in ("EVOLUTION_URL", "EVOLUTION_API_KEY", "EVOLUTION_INSTANCIA"):
        monkeypatch.delenv(nome, raising=False)
    _igreja()
    _membro("igreja-a", "Ana Lima")
    _ligar()
    resumo = _rodar()
    assert "não configurada" in resumo["parada"] and http.posts == []


def test_envia_devagar_e_so_para_quem_pode(banco, http, ambiente):
    _igreja()
    _membro("igreja-a", "Ana Lima", telefone="(62) 98143-1589")
    _membro("igreja-a", "Beto Souza", telefone="62 98888-7777", sexo="M")
    _membro("igreja-a", "Carla Fixo", telefone="6233334444")
    _ligar()
    dormir = Dormir()
    resumo = _rodar(dormir=dormir)
    assert (resumo["enviados"], resumo["falhas"], resumo["restantes"], resumo["parada"]) == (2, 0, 0, "")
    assert {p["json"]["number"] for p in http.posts} == {"5562981431589", "5562988887777"}
    assert all(p["json"]["delay"] == 1500 for p in http.posts)
    assert len(dormir.pausas) == 1                     # pausa entre os dois, nenhuma antes do primeiro
    assert wa.PAUSA_MIN_S <= dormir.pausas[0] <= wa.PAUSA_MAX_S
    assert [h["status"] for h in repo_aniv.listar_whatsapp_recentes("igreja-a")] == ["enviado", "enviado"]


def test_pausa_sorteada_dentro_de_20_a_60(banco, http, ambiente):
    _igreja()
    for i in range(4):
        _membro("igreja-a", f"Pessoa {i}", telefone=f"6298143150{i}")
    _ligar()
    pedidos = []

    def sorteio(a, b):
        pedidos.append((a, b))
        return 33

    dormir = Dormir()
    _rodar(dormir=dormir, sortear=sorteio)
    assert pedidos == [(20, 60)] * 3 and dormir.pausas == [33] * 3


def test_uma_vez_por_ano_mesmo_reiniciando(banco, http, ambiente):
    _igreja()
    _membro("igreja-a", "Ana Lima")
    _ligar()
    assert _rodar()["enviados"] == 1
    assert _rodar()["enviados"] == 0                   # "reinicio": nova execucao no mesmo dia
    depois = HOJE.replace(hour=15)
    assert _rodar(agora=depois)["enviados"] == 0
    assert len(http.posts) == 1


def test_no_ano_seguinte_envia_de_novo(banco, http, ambiente):
    _igreja()
    _membro("igreja-a", "Ana Lima")
    _ligar()
    assert _rodar()["enviados"] == 1
    assert _rodar(agora=datetime.datetime(2027, 11, 20, 9, 30))["enviados"] == 1
    assert len(http.posts) == 2


def test_limite_diario(banco, http, ambiente):
    _igreja()
    for i in range(5):
        _membro("igreja-a", f"Pessoa {i}", telefone=f"6298143150{i}")
    _ligar(limite=3)
    resumo = _rodar()
    assert resumo["enviados"] == 3 and resumo["restantes"] == 2 and "Limite diário" in resumo["parada"]
    segunda = _rodar(agora=HOJE.replace(hour=14))      # mesmo dia: nada mais sai
    assert segunda["enviados"] == 0 and "Limite diário" in segunda["parada"]
    assert len(http.posts) == 3
    amanha = _rodar(agora=HOJE + datetime.timedelta(days=1, hours=-1))  # dia seguinte: recupera os pendentes de ontem
    assert amanha["enviados"] == 2
    assert len(http.posts) == 5


def test_whatsapp_desconectado_nao_envia(banco, http, ambiente):
    _igreja()
    _membro("igreja-a", "Ana Lima")
    _ligar()
    http.estado = "close"
    resumo = _rodar()
    assert resumo["enviados"] == 0 and "não está conectado" in resumo["parada"] and http.posts == []
    assert repo_aniv.listar_whatsapp_recentes("igreja-a") == []


def test_para_apos_tres_falhas_seguidas(banco, http, ambiente):
    _igreja()
    for i in range(6):
        _membro("igreja-a", f"Pessoa {i}", telefone=f"6298143150{i}")
    _ligar()
    http.padrao = RespostaFalsa(500, {"message": "boom"})
    resumo = _rodar()
    assert resumo["falhas"] == 3 and resumo["enviados"] == 0 and "3 falhas seguidas" in resumo["parada"]
    assert len(http.posts) == 3


def test_chave_invalida_para_na_hora_e_nao_queima_tentativas(banco, http, ambiente):
    _igreja()
    for i in range(3):
        _membro("igreja-a", f"Pessoa {i}", telefone=f"6298143150{i}")
    _ligar()
    http.padrao = RespostaFalsa(401, {"message": "Unauthorized"})
    resumo = _rodar()
    assert len(http.posts) == 1 and "recusou" in resumo["parada"]
    assert repo_aniv.listar_whatsapp_recentes("igreja-a") == []
    http.padrao = RespostaFalsa(201, {"key": {}})
    assert _rodar()["enviados"] == 3                   # depois de corrigir a chave, todos recebem


def test_falha_so_repete_apos_uma_hora_e_no_maximo_3_vezes(banco, http, ambiente):
    _igreja()
    _membro("igreja-a", "Ana Lima")
    _ligar()
    http.respostas = [RespostaFalsa(500, {"message": "x"})]
    assert _rodar()["falhas"] == 1
    assert _rodar(agora=HOJE + datetime.timedelta(minutes=10))["enviados"] == 0     # cedo demais
    assert len(http.posts) == 1
    http.respostas = [RespostaFalsa(500, {"message": "x"})]
    assert _rodar(agora=HOJE + datetime.timedelta(hours=1, minutes=1))["falhas"] == 1
    http.respostas = [RespostaFalsa(500, {"message": "x"})]
    assert _rodar(agora=HOJE + datetime.timedelta(hours=2, minutes=2))["falhas"] == 1
    assert _rodar(agora=HOJE + datetime.timedelta(hours=3, minutes=3))["enviados"] == 0  # esgotou as 3 tentativas
    assert len(http.posts) == 3


def test_recupera_quem_ficou_pendente_ontem_mas_nao_antes(banco, http, ambiente):
    _igreja()
    ontem = _membro("igreja-a", "Ontem Silva", nascimento="1990-11-19")
    _membro("igreja-a", "Anteontem Silva", nascimento="1990-11-18")
    _ligar()
    resumo = _rodar()
    assert resumo["enviados"] == 1
    assert [h["id_cadastro"] for h in repo_aniv.listar_whatsapp_recentes("igreja-a")] == [ontem]


def test_trava_impede_dois_envios_ao_mesmo_tempo(banco, http, ambiente):
    _igreja()
    _membro("igreja-a", "Ana Lima")
    _ligar()
    trava = wa._trava_da_igreja("igreja-a")
    assert trava.acquire(blocking=False)
    try:
        assert wa.envio_em_andamento("igreja-a")
        assert "em andamento" in _rodar()["parada"]
        assert http.posts == []
    finally:
        trava.release()
    assert not wa.envio_em_andamento("igreja-a")


def test_igrejas_separadas(banco, http, ambiente):
    _igreja("igreja-a")
    _igreja("igreja-b", "Igreja B")
    _membro("igreja-a", "Ana Lima")
    _membro("igreja-b", "Bia Souza", telefone="62977776666")
    _ligar("igreja-a")
    _rodar("igreja-a")
    assert [p["json"]["number"] for p in http.posts] == ["5562981431589"]     # B esta desligada


def test_logs_nao_vazam_chave_nem_telefone_completo(banco, http, ambiente, caplog):
    _igreja()
    _membro("igreja-a", "Ana Lima")
    _ligar()
    http.padrao = RespostaFalsa(500, {"message": "falhou " + CHAVE_SECRETA})
    with caplog.at_level(logging.DEBUG):
        _rodar()
    assert CHAVE_SECRETA not in caplog.text
    assert "5562981431589" not in caplog.text
    assert all(CHAVE_SECRETA not in h["detalhe"] for h in repo_aniv.listar_whatsapp_recentes("igreja-a"))


# ── agendador diario ────────────────────────────────────────────────────────────

def test_agendador_respeita_janela_e_so_roda_igrejas_ligadas(banco, http, ambiente):
    _igreja("igreja-a")
    _igreja("igreja-b", "Igreja B")
    _membro("igreja-a", "Ana Lima")
    _membro("igreja-b", "Bia Souza", telefone="62977776666")
    _ligar("igreja-a")
    sem_pausa = {"dormir": Dormir(), "sortear": lambda a, b: 0}
    assert agendador.rodar_ciclo(HOJE.replace(hour=7), **sem_pausa) == {}          # antes da hora de inicio
    assert agendador.rodar_ciclo(HOJE.replace(hour=21), **sem_pausa) == {}         # depois do fim da janela
    assert http.posts == []
    resultado = agendador.rodar_ciclo(HOJE, **sem_pausa)
    assert list(resultado) == ["igreja-a"] and resultado["igreja-a"]["enviados"] == 1
    assert agendador.rodar_ciclo(HOJE.replace(hour=11), **sem_pausa) == {}         # ja concluido hoje
    assert len(http.posts) == 1


def test_agendador_nao_sobe_sem_evolution_ou_se_desligado(monkeypatch):
    monkeypatch.setattr(agendador, "_iniciado", False)
    for nome in ("EVOLUTION_URL", "EVOLUTION_API_KEY", "EVOLUTION_INSTANCIA"):
        monkeypatch.delenv(nome, raising=False)
    assert agendador.iniciar() is False
    monkeypatch.setenv("EVOLUTION_URL", "https://x.test")
    monkeypatch.setenv("EVOLUTION_API_KEY", CHAVE_SECRETA)
    monkeypatch.setenv("EVOLUTION_INSTANCIA", "i")
    monkeypatch.setenv("ANIVERSARIOS_AGENDADOR", "0")
    assert agendador.iniciar() is False


def test_agendador_sobe_uma_unica_vez(monkeypatch, ambiente):
    monkeypatch.setattr(agendador, "_iniciado", False)
    disparos = []

    class ThreadFalsa:
        def __init__(self, target=None, args=(), **kw):
            self.args = args

        def start(self):
            disparos.append(self.args)

    monkeypatch.setattr(agendador.threading, "Thread", ThreadFalsa)
    assert agendador.iniciar(intervalo=7) is True
    assert agendador.iniciar(intervalo=7) is False
    assert disparos == [(7,)]
