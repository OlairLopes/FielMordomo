"""Agenda de eventos com data de inicio e data de termino.

Exemplo pedido pelo pastor: jornada com Jesus, inicio 14/12 e fim 20/12.
Tudo roda em bancos SQLite temporarios.
"""
import datetime
import sqlite3

import pytest

from data import repo_base
from data import repository as repo
from data.models import Igreja

SLUG = "igreja-agenda"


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
    repo.criar_igreja(Igreja(
        nome="Igreja Agenda", slug=SLUG, email_admin="admin@exemplo.com",
        senha_hash=repo.hash_senha("senha-forte-123"),
    ))
    repo.inicializar_tenant(SLUG)
    return dados


def _linha(df, titulo):
    achou = df[df["titulo"] == titulo]
    assert len(achou) == 1, list(df["titulo"])
    return achou.iloc[0]


def test_evento_de_varios_dias_guarda_inicio_e_termino(banco):
    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", data_fim="2026-12-20")
    row = _linha(repo.listar_eventos_igreja(SLUG), "Jornada com Jesus")
    assert row["data"] == "2026-12-14"
    assert row["data_fim"] == "2026-12-20"


def test_evento_de_um_dia_continua_sem_termino(banco):
    repo.salvar_evento_igreja(SLUG, "Culto de ensino", "2026-12-16")
    repo.salvar_evento_igreja(SLUG, "Culto igual", "2026-12-17", data_fim="2026-12-17")
    df = repo.listar_eventos_igreja(SLUG)
    assert _linha(df, "Culto de ensino")["data_fim"] == ""
    assert _linha(df, "Culto igual")["data_fim"] == ""


def test_termino_antes_do_inicio_e_recusado(banco):
    with pytest.raises(ValueError, match="anterior"):
        repo.salvar_evento_igreja(SLUG, "Errado", "2026-12-20", data_fim="2026-12-14")
    assert repo.listar_eventos_igreja(SLUG).empty


def test_termino_invalido_e_recusado(banco):
    with pytest.raises(ValueError, match="inválida"):
        repo.salvar_evento_igreja(SLUG, "Errado", "2026-12-20", data_fim="amanha")


def test_editar_pode_por_e_tirar_a_data_de_termino(banco):
    id_evento = repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14")
    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", id_evento=id_evento,
                              data_fim="2026-12-20")
    assert _linha(repo.listar_eventos_igreja(SLUG), "Jornada com Jesus")["data_fim"] == "2026-12-20"

    with pytest.raises(ValueError, match="anterior"):
        repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", id_evento=id_evento,
                                  data_fim="2026-12-10")
    assert _linha(repo.listar_eventos_igreja(SLUG), "Jornada com Jesus")["data_fim"] == "2026-12-20"

    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", id_evento=id_evento, data_fim="")
    assert _linha(repo.listar_eventos_igreja(SLUG), "Jornada com Jesus")["data_fim"] == ""


def test_banco_antigo_ganha_a_coluna_sem_perder_eventos(banco):
    caminho = repo_base._tenant_db(SLUG)
    with sqlite3.connect(caminho) as conn:
        conn.execute("DROP TABLE IF EXISTS eventos_igreja")
        conn.execute("""CREATE TABLE eventos_igreja (
            id_evento INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo TEXT NOT NULL, data TEXT NOT NULL,
            hora_inicio TEXT DEFAULT '', hora_fim TEXT DEFAULT '', local TEXT DEFAULT '',
            departamento TEXT DEFAULT '', descricao TEXT DEFAULT '', responsavel TEXT DEFAULT '',
            contato TEXT DEFAULT '', visibilidade TEXT NOT NULL DEFAULT 'Publico',
            situacao TEXT NOT NULL DEFAULT 'Programado',
            criado_em TEXT DEFAULT (datetime('now')))""")
        conn.execute("INSERT INTO eventos_igreja (titulo, data, hora_inicio) VALUES ('Culto antigo', '2026-12-13', '19:00')")

    df = repo.listar_eventos_igreja(SLUG)
    antigo = _linha(df, "Culto antigo")
    assert antigo["data"] == "2026-12-13"
    assert antigo["hora_inicio"] == "19:00"
    assert antigo["data_fim"] == ""

    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", data_fim="2026-12-20")
    df = repo.listar_eventos_igreja(SLUG)
    assert set(df["titulo"]) == {"Culto antigo", "Jornada com Jesus"}


def test_lista_mostra_evento_de_varios_dias_nos_dias_do_meio(banco):
    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", data_fim="2026-12-20")
    repo.salvar_evento_igreja(SLUG, "Culto de um dia", "2026-12-10")
    no_meio = repo.listar_eventos_igreja(SLUG, "2026-12-17", "2026-12-17")
    assert list(no_meio["titulo"]) == ["Jornada com Jesus"]
    depois = repo.listar_eventos_igreja(SLUG, "2026-12-21", "2026-12-31")
    assert depois.empty
    antes = repo.listar_eventos_igreja(SLUG, "2026-12-01", "2026-12-13")
    assert list(antes["titulo"]) == ["Culto de um dia"]


def test_agenda_publica_mantem_evento_ate_o_termino(banco):
    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", "19:00", data_fim="2026-12-20")
    repo.salvar_evento_igreja(SLUG, "Culto passado", "2026-12-13")
    repo.salvar_evento_igreja(SLUG, "Interno", "2026-12-15", visibilidade="Restrito", data_fim="2026-12-22")

    durante = repo.listar_eventos_publicos(SLUG, data_inicio="2026-12-18")
    assert list(durante["titulo"]) == ["Jornada com Jesus"]
    assert durante.iloc[0]["data_fim"] == "2026-12-20"

    ultimo_dia = repo.listar_eventos_publicos(SLUG, data_inicio="2026-12-20")
    assert list(ultimo_dia["titulo"]) == ["Jornada com Jesus"]

    depois = repo.listar_eventos_publicos(SLUG, data_inicio="2026-12-21")
    assert depois.empty

    membros = repo.listar_eventos_publicos(SLUG, incluir_membros=True, data_inicio="2026-12-18")
    assert "Interno" not in list(membros["titulo"])


def test_area_do_membro_mantem_evento_de_varios_dias_em_andamento(banco):
    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", visibilidade="Membros",
                              data_fim="2026-12-20")
    with sqlite3.connect(repo_base._tenant_db(SLUG)) as conn:
        cur = conn.execute(
            "INSERT INTO cadastros (tipo_cadastro, nome, cpf, telefone, situacao) "
            "VALUES ('Membro', 'Ana Souza', '11122233344', '62999990001', 'Ativo')"
        )
        id_membro = cur.lastrowid
    dados = repo.dados_area_membro(SLUG, id_membro, hoje="2026-12-18")
    assert list(dados["eventos"]["titulo"]) == ["Jornada com Jesus"]


def test_formatacao_do_periodo():
    assert repo.formatar_periodo_evento("2026-12-14", "") == "14/12/2026"
    assert repo.formatar_periodo_evento("2026-12-14", None) == "14/12/2026"
    assert repo.formatar_periodo_evento("2026-12-14", "2026-12-14") == "14/12/2026"
    assert repo.formatar_periodo_evento("2026-12-14", "2026-12-20") == "14/12/2026 a 20/12/2026"


def _rodar_agenda(slug):
    from streamlit.testing.v1 import AppTest

    def script(slug_logado):
        import streamlit as st
        from modules import eventos
        st.session_state["igreja"] = {"slug": slug_logado}
        eventos.render()

    return AppTest.from_function(script, args=(slug,), default_timeout=60).run()


def test_tela_da_agenda_cadastra_evento_com_periodo(banco):
    repo.salvar_evento_igreja(SLUG, "Jornada com Jesus", "2026-12-14", data_fim="2026-12-20")
    at = _rodar_agenda(SLUG)
    assert not at.exception, at.exception
    rotulos = [d.label for d in at.date_input]
    assert "Data de início" in rotulos
    assert "Data de término (opcional)" in rotulos

    novo_fim = [d for d in at.date_input if d.label == "Data de término (opcional)"][0]
    assert novo_fim.value is None

    at.text_input[0].set_value("Semana de oração")
    inicios = [d for d in at.date_input if d.label == "Data de início"]
    inicios[0].set_value(datetime.date(2026, 12, 21))
    novo_fim.set_value(datetime.date(2026, 12, 27))
    at.button[0].click().run()
    assert not at.exception, at.exception
    row = _linha(repo.listar_eventos_igreja(SLUG), "Semana de oração")
    assert row["data"] == "2026-12-21"
    assert row["data_fim"] == "2026-12-27"


def test_tela_da_agenda_recusa_termino_antes_do_inicio(banco):
    at = _rodar_agenda(SLUG)
    at.text_input[0].set_value("Evento errado")
    [d for d in at.date_input if d.label == "Data de início"][0].set_value(datetime.date(2026, 12, 20))
    [d for d in at.date_input if d.label == "Data de término (opcional)"][0].set_value(datetime.date(2026, 12, 14))
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert any("anterior" in e.value for e in at.error)
    assert repo.listar_eventos_igreja(SLUG).empty
