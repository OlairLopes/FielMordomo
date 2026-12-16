"""Horario das respostas da comunidade exibido no horario de Brasilia.

O SQLite grava respondido_em e resposta_enviada_em com datetime('now'), que e UTC.
A exibicao (Area do membro e tela de resposta da lideranca) converte para Brasilia (UTC-3),
sem mudar o que fica gravado no banco.
"""
import datetime
import sqlite3

from tests.test_comunidade import _igreja, banco
from data import repo_base  # noqa: F401  (fixture banco)
from data import repository as repo
from utils.helpers import horario_utc_para_brasilia


def test_converte_utc_para_brasilia():
    assert horario_utc_para_brasilia("2026-12-15 22:30:00") == "2026-12-15 19:30:00"
    assert horario_utc_para_brasilia("2026-12-15 22:30:00", 16) == "2026-12-15 19:30"
    # vira o dia para tras
    assert horario_utc_para_brasilia("2026-12-16 01:10:05") == "2026-12-15 22:10:05"


def test_valores_vazios_ou_invalidos_nao_quebram():
    assert horario_utc_para_brasilia("") == ""
    assert horario_utc_para_brasilia(None) == ""
    assert horario_utc_para_brasilia("-") == "-"


def test_area_do_membro_mostra_resposta_no_horario_de_brasilia(banco):
    from modules.area_membro import html_pedidos

    slug = _igreja()
    pid = repo.registrar_pedido_oracao(slug, None, "Oracao pela minha mae no hospital",
                                       nome_manual="Rita", telefone_manual="62999990000")
    repo.responder_pedido_oracao(slug, pid, "A igreja orou por voce.", respondido_por="Pastor")
    pedido = dict(repo.obter_pedido_oracao(slug, pid))
    gravado = pedido["respondido_em"]
    esperado = (datetime.datetime.strptime(gravado, "%Y-%m-%d %H:%M:%S")
                - datetime.timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")

    html = html_pedidos([pedido])
    assert f"Resposta da igreja ({esperado})" in html
    if esperado != gravado[:16]:
        assert f"({gravado[:16]})" not in html
    # o banco continua em UTC, como foi gravado
    assert repo.obter_pedido_oracao(slug, pid)["respondido_em"] == gravado


def test_area_do_membro_converte_registro_antigo_em_utc():
    from modules.area_membro import html_pedidos

    html = html_pedidos([{"tipo_pedido": "Pedido de oracao", "pedido": "p", "status": "Orado",
                          "resposta": "Oramos", "respondido_em": "2026-12-15 13:00:00",
                          "criado_em": "2026-12-14 09:00:00", "motivo_oracao": ""}])
    assert "Resposta da igreja (2026-12-15 10:00)" in html


def test_area_do_membro_mostra_enviado_em_no_horario_de_brasilia():
    from modules.area_membro import html_pedidos

    html = html_pedidos([{"tipo_pedido": "Pedido de oracao", "pedido": "p", "status": "Novo",
                          "resposta": "", "respondido_em": "",
                          "criado_em": "2026-12-16 01:30:00", "motivo_oracao": ""}])
    assert "Enviado em 2026-12-15 22:30" in html


def test_lista_e_csv_de_pedidos_em_brasilia_sem_converter_duas_vezes(banco, monkeypatch):
    import modules.pedidos_oracao as po

    slug = _igreja()
    pid = repo.registrar_pedido_oracao(slug, None, "Oracao pela minha mae no hospital",
                                       nome_manual="Rita", telefone_manual="62999990000")
    repo.responder_pedido_oracao(slug, pid, "A igreja orou por voce.", respondido_por="Pastor")
    repo.marcar_resposta_enviada(slug, pid, "WhatsApp (link manual)")
    gravado = dict(repo.obter_pedido_oracao(slug, pid))

    tabelas, csvs, textos = [], [], []

    def escolha(rotulo, opcoes, **k):
        if rotulo == "Status":
            return "Todos"
        if rotulo == "Abrir pedido":
            return [o for o in opcoes if o != "Selecione"][0]
        return opcoes[0]

    def datas(rotulo, **k):
        return datetime.date(2020, 1, 1) if "inicial" in rotulo.lower() else datetime.date(2030, 1, 1)

    class Col:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def date_input(self, rotulo, **k):
            return datas(rotulo)

        def selectbox(self, rotulo, opcoes, **k):
            return escolha(rotulo, opcoes, **k)

    monkeypatch.setattr(po.st, "columns", lambda n: [Col() for _ in range(n)])
    monkeypatch.setattr(po.st, "selectbox", escolha)
    monkeypatch.setattr(po.st, "dataframe", lambda d, **k: tabelas.append(d.copy()))
    monkeypatch.setattr(po.st, "download_button", lambda *a, **k: csvs.append(k.get("data")))
    for nome in ("metric", "info", "markdown", "caption", "button", "rerun"):
        monkeypatch.setattr(po.st, nome, lambda *a, **k: None)
    monkeypatch.setattr(po.st, "success", lambda msg, **k: textos.append(str(msg)))
    monkeypatch.setattr(po.st, "form", lambda *a, **k: Col())
    monkeypatch.setattr(po.st, "text_area", lambda *a, **k: "")
    monkeypatch.setattr(po.st, "form_submit_button", lambda *a, **k: False)
    monkeypatch.setattr(po, "painel_envio_manual", lambda *a, **k: None)

    po._render_pedidos(slug)

    linha = tabelas[0].iloc[0]
    for coluna in ("criado_em", "respondido_em", "resposta_enviada_em"):
        assert linha[coluna] == horario_utc_para_brasilia(gravado[coluna]), coluna
    csv = csvs[0].decode("utf-8-sig")
    assert horario_utc_para_brasilia(gravado["respondido_em"]) in csv
    # a tela de resposta usa o valor original e converte uma vez so
    esperado = f"Resposta gravada em {horario_utc_para_brasilia(gravado['respondido_em'])} "
    assert any(esperado in t for t in textos), textos
    # banco continua em UTC
    assert repo.obter_pedido_oracao(slug, pid)["respondido_em"] == gravado["respondido_em"]


def test_acolhimento_mostra_boas_vindas_no_horario_de_brasilia(banco, monkeypatch):
    import modules.acolhimento as ac
    from tests.test_comunidade import _membro, _visitante

    slug = _igreja()
    repo.listar_chegadas(slug, dias=60)  # marca a 1a abertura da tela
    _membro(slug, "Joao Novo", "10000000002", telefone="62999998888")
    vid = _visitante(slug, "Maria Visitante", telefone="62988887777")
    assert repo.registrar_boas_vindas(slug, "Visitante", vid, "Maria Visitante", "WhatsApp (link manual)")
    with sqlite3.connect(repo_base._tenant_db(slug)) as conn:
        conn.execute("UPDATE boas_vindas_registros SET criado_em='2026-12-16 01:30:00'")

    tabelas, textos, escolhas = [], [], {}

    class Ctx:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def __getattr__(self, nome):
            return lambda *a, **k: None

    def escolha(rotulo, opcoes, **k):
        if rotulo == "Dar boas-vindas para":
            alvo = escolhas.get("alvo")
            return next((o for o in opcoes if alvo and alvo in o), "Selecione")
        return opcoes[0]

    monkeypatch.setattr(ac.st, "columns", lambda n: [Ctx() for _ in range(n)])
    monkeypatch.setattr(ac.st, "expander", lambda *a, **k: Ctx())
    monkeypatch.setattr(ac.st, "form", lambda *a, **k: Ctx())
    monkeypatch.setattr(ac.st, "selectbox", escolha)
    Ctx.selectbox = lambda self, rotulo, opcoes, **k: escolha(rotulo, opcoes, **k)
    monkeypatch.setattr(ac.st, "radio", lambda *a, **k: escolhas.get("mostrar", "Todos"))
    Ctx.radio = lambda self, *a, **k: escolhas.get("mostrar", "Todos")
    monkeypatch.setattr(ac.st, "dataframe", lambda d, **k: tabelas.append(d.copy()))
    monkeypatch.setattr(ac.st, "success", lambda msg, **k: textos.append(str(msg)))
    for nome in ("markdown", "caption", "info", "text_area", "form_submit_button"):
        monkeypatch.setattr(ac.st, nome, lambda *a, **k: None)

    escolhas["alvo"] = "Maria Visitante"
    ac._render_boas_vindas(slug)
    linha = tabelas[-1]
    maria = linha[linha["nome"] == "Maria Visitante"].iloc[0]
    assert maria["boas_vindas_em"] == "2026-12-15 22:30:00"
    assert (linha[linha["nome"] == "Joao Novo"]["boas_vindas_em"] == "").all()
    assert any("Boas-vindas já registradas em 2026-12-15 22:30:00" in t for t in textos), textos

    # filtro de pendentes continua funcionando e a ordenacao (pendentes primeiro) nao muda
    escolhas.update(alvo=None, mostrar="Pendentes")
    ac._render_boas_vindas(slug)
    pendentes = tabelas[-1]
    assert "Maria Visitante" not in set(pendentes["nome"])
    assert "Joao Novo" in set(pendentes["nome"])

    # banco continua em UTC
    with sqlite3.connect(repo_base._tenant_db(slug)) as conn:
        assert conn.execute("SELECT criado_em FROM boas_vindas_registros").fetchone()[0] == "2026-12-16 01:30:00"
