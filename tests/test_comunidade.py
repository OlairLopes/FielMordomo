"""Melhorias de comunidade: area do membro, mural de avisos, contato/retorno do visitante,
boas-vindas e resposta aos pedidos de oracao/atendimento.

Tudo roda em bancos SQLite temporarios. Nenhuma mensagem real e enviada: o envio pela
Evolution usa um cliente falso.
"""
import datetime
import json
import os
import sqlite3

import pytest

from data import repo_base
from data import repository as repo
from data.models import Igreja

HOJE = datetime.date(2026, 12, 15)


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
    return dados


def _igreja(slug="igreja-teste"):
    repo.criar_igreja(Igreja(
        nome="Igreja Teste", slug=slug, email_admin="admin@exemplo.com",
        senha_hash=repo.hash_senha("senha-forte-123"),
    ))
    repo.inicializar_tenant(slug)
    return slug


def _membro(slug, nome, cpf, telefone="62999990001", situacao="Ativo", opt_out=0):
    with sqlite3.connect(repo_base._tenant_db(slug)) as conn:
        cur = conn.execute(
            "INSERT INTO cadastros (tipo_cadastro, nome, cpf, telefone, situacao) VALUES ('Membro', ?, ?, ?, ?)",
            (nome, cpf, telefone, situacao),
        )
        try:
            conn.execute("UPDATE cadastros SET opt_out_mensagens=? WHERE id_cadastro=?", (opt_out, cur.lastrowid))
        except sqlite3.OperationalError:
            pass
        return cur.lastrowid


def _visitante(slug, nome="Carlos Visitante", data=None, telefone=""):
    return repo.salvar_visitante_culto(
        slug, (data or HOJE).isoformat(), "Jovens", nome, "Nao crente",
        denominacao="Sem denominacao", telefone=telefone,
    )


# ─── 1. Area do membro ──────────────────────────────────────────────────
def test_area_do_membro_junta_agenda_avisos_e_somente_os_proprios_pedidos(banco):
    slug = _igreja()
    ana = _membro(slug, "Ana Souza", "11122233344")
    bia = _membro(slug, "Bia Lima", "55566677788")
    repo.salvar_evento_igreja(slug, "Culto da familia", (HOJE + datetime.timedelta(days=3)).isoformat(),
                              visibilidade="Membros")
    repo.salvar_aviso(slug, "Santa ceia", "Domingo teremos santa ceia.", publico="Membros", data_inicio=HOJE)
    p_ana = repo.registrar_pedido_oracao(slug, ana, "Oracao pela saude da familia")
    repo.registrar_pedido_oracao(slug, bia, "Oracao pelo emprego novo")
    repo.responder_pedido_oracao(slug, p_ana, "A igreja orou por voce.", novo_status="Orado")

    # mesma identificacao por CPF ja usada na agenda e nos pedidos
    membro = repo.localizar_membro_por_pin_cpf(slug, "11122233344")
    dados = repo.dados_area_membro(slug, membro["id_cadastro"], hoje=HOJE)

    assert list(dados["eventos"]["titulo"]) == ["Culto da familia"]
    assert list(dados["avisos"]["titulo"]) == ["Santa ceia"]
    assert [p["id_pedido"] for p in dados["pedidos"]] == [p_ana]
    assert dados["pedidos"][0]["resposta"] == "A igreja orou por voce."
    assert dados["pedidos"][0]["status"] == "Orado"


def test_html_da_area_do_membro_escapa_conteudo():
    from modules.area_membro import html_avisos, html_pedidos
    import pandas as pd

    df = pd.DataFrame([{"titulo": "<script>x</script>", "mensagem": "oi", "fixado": 1,
                        "data_inicio": "2026-12-15", "data_fim": "", "publico": "Membros"}])
    html = html_avisos(df)
    assert "<script>" not in html and "&lt;script&gt;" in html
    pedidos = html_pedidos([{"tipo_pedido": "Pedido de oracao", "pedido": "<b>p</b>", "status": "Orado",
                             "resposta": "Oramos", "respondido_em": "2026-12-15 10:00:00",
                             "criado_em": "2026-12-14 09:00:00", "motivo_oracao": ""}])
    assert "&lt;b&gt;" in pedidos and "Resposta da igreja" in pedidos


# ─── 2. Mural de avisos ─────────────────────────────────────────────────
def test_mural_respeita_periodo_publico_ativo_e_fixado(banco):
    slug = _igreja()
    repo.salvar_aviso(slug, "Aviso publico", "Para todos verem.", publico="Publico", data_inicio=HOJE)
    fixo = repo.salvar_aviso(slug, "Aviso fixado", "Fica no topo.", publico="Membros",
                             data_inicio=HOJE - datetime.timedelta(days=10), fixado=True)
    repo.salvar_aviso(slug, "Vencido", "Ja passou.", data_inicio=HOJE - datetime.timedelta(days=10),
                      data_fim=HOJE - datetime.timedelta(days=1))
    repo.salvar_aviso(slug, "Futuro", "Ainda nao.", data_inicio=HOJE + datetime.timedelta(days=2))
    repo.salvar_aviso(slug, "Inativo", "Desligado.", data_inicio=HOJE, ativo=False)

    membros = repo.listar_avisos(slug, somente_vigentes=True, incluir_membros=True, hoje=HOJE)
    assert list(membros["titulo"]) == ["Aviso fixado", "Aviso publico"]
    publico = repo.listar_avisos(slug, somente_vigentes=True, incluir_membros=False, hoje=HOJE)
    assert list(publico["titulo"]) == ["Aviso publico"]
    assert len(repo.listar_avisos(slug)) == 5

    repo.salvar_aviso(slug, "Aviso fixado", "Texto novo.", publico="Membros", data_inicio=HOJE, id_aviso=fixo)
    assert "Texto novo." in set(repo.listar_avisos(slug)["mensagem"])
    repo.excluir_aviso(slug, fixo)
    assert len(repo.listar_avisos(slug)) == 4


def test_mural_valida_campos(banco):
    slug = _igreja()
    with pytest.raises(ValueError, match="titulo"):
        repo.salvar_aviso(slug, "", "Mensagem valida")
    with pytest.raises(ValueError, match="Publico"):
        repo.salvar_aviso(slug, "Titulo", "Mensagem valida", publico="Todo mundo")
    with pytest.raises(ValueError, match="data final"):
        repo.salvar_aviso(slug, "Titulo", "Mensagem valida", data_inicio=HOJE,
                          data_fim=HOJE - datetime.timedelta(days=1))


# ─── 3. Contato e retorno do visitante ──────────────────────────────────
def test_visitante_guarda_telefone_e_registra_retorno(banco):
    slug = _igreja()
    vid = _visitante(slug, telefone="62 98888-7777")
    df = repo.listar_visitantes_cultos(slug)
    assert df.iloc[0]["telefone"] == "(62) 9 8888-7777"
    assert df.iloc[0]["retorno_status"] == "Pendente"

    repo.registrar_retorno_visitante(slug, vid, "Voltou a visitar", HOJE.isoformat(), "Voltou no domingo",
                                     "Recepcao", telefone="62 97777-6666")
    linha = repo.listar_visitantes_cultos(slug).iloc[0]
    assert linha["retorno_status"] == "Voltou a visitar"
    assert linha["retorno_data"] == HOJE.isoformat()
    assert linha["retorno_observacao"] == "Voltou no domingo"
    assert linha["telefone"] == "(62) 9 7777-6666"

    with pytest.raises(ValueError, match="retorno"):
        repo.registrar_retorno_visitante(slug, vid, "Qualquer")
    with pytest.raises(ValueError, match="Telefone"):
        _visitante(slug, telefone="123")
    with pytest.raises(ValueError, match="nao encontrado"):
        repo.registrar_retorno_visitante(slug, 999, "Contato feito")


def test_banco_antigo_de_visitantes_e_pedidos_ganha_colunas_novas(banco):
    slug = _igreja()
    db = repo_base._tenant_db(slug)
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TABLE IF EXISTS visitantes_cultos")
        conn.execute("""CREATE TABLE visitantes_cultos (
            id_visitante INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL,
            departamento TEXT NOT NULL DEFAULT '', nome_visitante TEXT NOT NULL,
            tipo_visitante TEXT NOT NULL, igreja_origem TEXT DEFAULT '', cidade TEXT DEFAULT '',
            estado TEXT DEFAULT '', denominacao TEXT DEFAULT '',
            deseja_ser_apresentado INTEGER NOT NULL DEFAULT 0, deseja_oracao_final INTEGER NOT NULL DEFAULT 0,
            observacoes TEXT DEFAULT '', criado_em TEXT, atualizado_em TEXT)""")
        conn.execute("INSERT INTO visitantes_cultos (data, nome_visitante, tipo_visitante) "
                     "VALUES ('2026-12-01', 'Antigo', 'Nao crente')")
    df = repo.listar_visitantes_cultos(slug)
    assert df.iloc[0]["nome_visitante"] == "Antigo"
    assert df.iloc[0]["telefone"] == ""
    assert df.iloc[0]["retorno_status"] == "Pendente"
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(visitantes_cultos)")}
    assert {"telefone", "retorno_status", "retorno_data", "retorno_observacao", "retorno_por"} <= cols


# ─── 4. Boas-vindas ─────────────────────────────────────────────────────
def test_boas_vindas_lista_quem_chega_sem_pegar_a_membresia_antiga(banco):
    slug = _igreja()
    _membro(slug, "Membro Antigo", "10000000001")
    primeira = repo.listar_chegadas(slug, dias=60, hoje=HOJE)
    assert primeira.empty  # a membresia existente nao vira "chegada"

    novo = _membro(slug, "Joao Novo", "10000000002", telefone="62999998888")
    vid = _visitante(slug, "Maria Visitante", data=HOJE - datetime.timedelta(days=5), telefone="62988887777")
    _visitante(slug, "Visitante Velho", data=HOJE - datetime.timedelta(days=200))
    antigo_retorno = _membro(slug, "Pedro Retorno", "10000000003")
    with sqlite3.connect(repo_base._tenant_db(slug)) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS historico_membros (
            id_historico INTEGER PRIMARY KEY AUTOINCREMENT, id_cadastro INTEGER NOT NULL,
            data_ocorrencia TEXT NOT NULL, codigo_tipo INTEGER, ocorrencia TEXT NOT NULL,
            categoria TEXT, localidade TEXT, observacao TEXT, criado_em TEXT)""")
        conn.execute("INSERT INTO historico_membros (id_cadastro, data_ocorrencia, codigo_tipo, ocorrencia, categoria) "
                     "VALUES (?, ?, 21, 'Retorno de Afastamento', 'Entrada')",
                     (antigo_retorno, (HOJE - datetime.timedelta(days=3)).isoformat()))

    df = repo.listar_chegadas(slug, dias=60, hoje=HOJE)
    chegadas = {(r["origem"], r["nome"]): r for _, r in df.iterrows()}
    assert set(chegadas) == {("Membro", "Joao Novo"), ("Visitante", "Maria Visitante"),
                             ("Membro", "Pedro Retorno")}
    assert chegadas[("Membro", "Pedro Retorno")]["motivo"] == "Retorno de Afastamento"
    assert chegadas[("Membro", "Joao Novo")]["motivo"] == "Novo cadastro de membro"

    assert repo.registrar_boas_vindas(slug, "Visitante", vid, "Maria Visitante", "WhatsApp (link manual)")
    assert not repo.registrar_boas_vindas(slug, "Visitante", vid, "Maria Visitante", "Telefone")
    df = repo.listar_chegadas(slug, dias=60, hoje=HOJE)
    maria = df[df["nome"] == "Maria Visitante"].iloc[0]
    assert maria["boas_vindas_em"] and maria["boas_vindas_canal"] == "WhatsApp (link manual)"
    assert df.iloc[-1]["nome"] == "Maria Visitante"  # pendentes primeiro
    assert novo in set(df["id_ref"])
    with pytest.raises(ValueError):
        repo.registrar_boas_vindas(slug, "Outro", 1, canal="Telefone")


def test_mensagem_de_boas_vindas_usa_modelo_da_igreja(banco):
    slug = _igreja()
    assert repo.obter_modelo_boas_vindas(slug) == repo.MODELO_BOAS_VINDAS_PADRAO
    repo.salvar_modelo_boas_vindas(slug, "Ola {primeiro_nome}, bem-vindo a {igreja}! ({nome})")
    texto = repo.montar_mensagem_boas_vindas(repo.obter_modelo_boas_vindas(slug), "maria da silva", "Igreja Teste")
    assert texto == "Ola Maria, bem-vindo a Igreja Teste! (Maria Da Silva)"
    with pytest.raises(ValueError):
        repo.salvar_modelo_boas_vindas(slug, "curto")


# ─── 5 e 6. Resposta para quem pediu ────────────────────────────────────
def test_resposta_ao_pedido_de_oracao_e_registro_do_envio(banco):
    slug = _igreja()
    pid = repo.registrar_pedido_oracao(slug, None, "Oracao pela minha mae no hospital",
                                       nome_manual="Rita", telefone_manual="62999990000")
    with pytest.raises(ValueError, match="Grave a resposta"):
        repo.marcar_resposta_enviada(slug, pid, "Telefone")
    texto = repo.modelo_resposta_pedido("Pedido de oracao", "Rita", "Igreja Teste")
    assert "a igreja orou" in texto and texto.endswith("Igreja Teste")
    repo.responder_pedido_oracao(slug, pid, texto, respondido_por="Pastor", novo_status="Orado")
    repo.marcar_resposta_enviada(slug, pid, "WhatsApp (link manual)")

    linha = repo.listar_pedidos_oracao(slug).iloc[0]
    assert linha["status"] == "Orado"
    assert linha["resposta"] == texto
    assert linha["respondido_por"] == "Pastor"
    assert linha["respondido_em"] and linha["resposta_enviada_em"]
    assert linha["resposta_canal"] == "WhatsApp (link manual)"
    with pytest.raises(ValueError):
        repo.responder_pedido_oracao(slug, pid, "")
    with pytest.raises(ValueError):
        repo.marcar_resposta_enviada(slug, pid, "Pombo-correio")


@pytest.mark.parametrize("tipo, trecho", [
    ("Aconselhamento", "aconselhamento"),
    ("Solicitacao de visita pastoral", "visita pastoral"),
    ("Solicitacao de atendimento no gabinete", "atendimento no gabinete"),
])
def test_lideranca_responde_aconselhamento_visita_e_gabinete(banco, tipo, trecho):
    slug = _igreja()
    mid = _membro(slug, "Lucas Alves", "20000000001")
    pid = repo.registrar_pedido_oracao(slug, mid, "Preciso conversar com o pastor", tipo_pedido=tipo)
    assert tipo in repo.TIPOS_ATENDIMENTO_LIDERANCA
    texto = repo.modelo_resposta_pedido(tipo, "Lucas Alves")
    assert trecho in texto and "Lucas" in texto
    repo.responder_pedido_oracao(slug, pid, "Pode vir na quinta as 19h.", respondido_por="Pastor")
    pedido = repo.obter_pedido_oracao(slug, pid)
    assert pedido["status"] == "Novo"  # status so muda se a lideranca escolher
    assert repo.listar_pedidos_do_membro(slug, mid)[0]["resposta"] == "Pode vir na quinta as 19h."


# ─── Envio manual (Evolution) sem disparo real ──────────────────────────
class _ClienteFalso:
    def __init__(self, ok=True):
        self.ok = ok
        self.chamadas = []

    def enviar(self, numero, texto):
        self.chamadas.append((numero, texto))
        return (True, "enviado", False) if self.ok else (False, "HTTP 500", False)


def test_envio_manual_usa_evolution_so_quando_configurada():
    from utils import envio_manual

    assert envio_manual.link_whatsapp("(62) 9 9999-0000", "Oi irmão").startswith(
        "https://wa.me/5562999990000?text=Oi%20irm")
    assert envio_manual.link_whatsapp("6232220000", "fixo") == ""

    cliente = _ClienteFalso()
    ok, detalhe = envio_manual.enviar_whatsapp_manual("62999990000", "Oi", env={}, cliente=cliente)
    assert not ok and "não configurado" in detalhe and cliente.chamadas == []

    env = {"EVOLUTION_URL": "https://evo.invalido", "EVOLUTION_API_KEY": "x", "EVOLUTION_INSTANCIA": "igreja"}
    ok, _ = envio_manual.enviar_whatsapp_manual("62999990000", "Oi", env=env, cliente=cliente)
    assert ok and cliente.chamadas == [("5562999990000", "Oi")]
    ok, detalhe = envio_manual.enviar_whatsapp_manual("62999990000", "Oi", env=env, cliente=_ClienteFalso(False))
    assert not ok and "HTTP 500" in detalhe
    ok, _ = envio_manual.enviar_whatsapp_manual("123", "Oi", env=env, cliente=cliente)
    assert not ok and len(cliente.chamadas) == 1


# ─── Menu, rotas publicas e app instalavel ──────────────────────────────
def test_paginas_novas_no_menu_e_rotas_publicas():
    import sistema

    assert sistema.PAGINAS_IGREJA["avisos"] == ("Mural de Avisos", "modules.avisos")
    assert sistema.PAGINAS_IGREJA["acolhimento"] == ("Acolhimento", "modules.acolhimento")
    assert "acolhimento" in sistema.PAGINAS_PASTOR_AUXILIAR
    assert {"area-membro", "mural"} <= sistema.PAGINAS_INSTITUCIONAIS
    chaves_menu = {c for _, _, chaves in sistema.GRUPOS_MENU_IGREJA for c in chaves}
    assert {"avisos", "acolhimento"} <= chaves_menu


def test_manifest_tem_atalhos_para_area_do_membro_e_mural():
    caminho = os.path.join(os.path.dirname(__file__), "..", "static", "pwa", "manifest.webmanifest")
    with open(caminho, encoding="utf-8") as arquivo:
        manifest = json.load(arquivo)
    urls = {a["url"] for a in manifest.get("shortcuts", [])}
    assert urls == {"/?pagina=area-membro", "/?pagina=mural"}


def test_area_do_membro_usa_o_mesmo_tamanho_de_cartaz_da_agenda():
    import inspect

    from modules import area_membro, institucional

    assert "max-height: 520px" in institucional.CSS_CARDS_AGENDA
    assert ".fm-event-poster img" in institucional.CSS_CARDS_AGENDA
    fonte = inspect.getsource(area_membro.render_publico_area)
    assert "CSS_CARDS_AGENDA" in fonte
    fonte_agenda = inspect.getsource(institucional._render_agenda_publica)
    assert "CSS_CARDS_AGENDA" in fonte_agenda


def _linhas_que_viram_bloco_de_codigo(markdown_fonte):
    """Linhas que o Markdown mostra como codigo (bloco indentado com 4 espacos).

    Regra do CommonMark usada pelo Streamlit: um bloco HTML como <style>...</style>
    termina na primeira linha em branco. Depois disso, linha indentada com 4 ou
    mais espacos vira bloco de codigo e o HTML aparece escrito na tela.
    Dentro do bloco HTML, ou logo depois de um paragrafo, a indentacao nao conta.
    """
    import re

    problemas = []
    em_html = False
    anterior_conteudo = False  # linha anterior faz parte de um paragrafo
    for linha in markdown_fonte.splitlines():
        vazia = not linha.strip()
        if em_html:
            if vazia:
                em_html = False
            anterior_conteudo = False
            continue
        if vazia:
            anterior_conteudo = False
            continue
        indent = len(linha) - len(linha.lstrip(" "))
        if indent >= 4 and not anterior_conteudo and "\t" not in linha[:1]:
            problemas.append(linha)
            continue
        if indent <= 3 and re.match(r"</?(div|style|section|p|h[1-6]|table)\b", linha.lstrip(" "), re.I):
            em_html = True
            anterior_conteudo = False
            continue
        anterior_conteudo = True
    return problemas


def test_topo_da_agenda_publica_nao_aparece_como_codigo(banco, monkeypatch):
    import pandas as pd
    from streamlit.testing.v1 import AppTest

    from data import repository as repo_mod
    from modules import institucional

    enviados = []
    original = institucional.st.markdown

    def capturar(corpo, *args, **kwargs):
        enviados.append(str(corpo))
        return original(corpo, *args, **kwargs)

    monkeypatch.setattr(institucional.st, "markdown", capturar)
    monkeypatch.setattr(repo_mod, "listar_igrejas", lambda: pd.DataFrame())

    def script():
        from modules import institucional

        institucional._render_agenda_publica()

    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.exception, at.exception

    topo = [c for c in enviados if 'class="fm-public-hero"' in c and "Agenda da Igreja" in c]
    assert topo, "topo da agenda publica nao foi enviado"
    for corpo in topo:
        assert "max-height: 520px" in corpo  # cartazes continuam com o tamanho do PR 30
        codigo = _linhas_que_viram_bloco_de_codigo(corpo)
        assert not codigo, f"HTML do topo viraria bloco de codigo: {codigo[:3]}"
        assert '<div class="fm-public-hero">' in corpo
        assert "<h1>Agenda da Igreja</h1>" in corpo


def test_detector_de_bloco_de_codigo_pega_o_topo_indentado():
    from modules import institucional

    antigo = institucional.CSS_CARDS_AGENDA + """
        <div class="fm-public-hero">
            <h1>Agenda da Igreja</h1>
        </div>
        """
    assert _linhas_que_viram_bloco_de_codigo(antigo)
