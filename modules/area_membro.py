"""Area do membro (celular/app) e Mural de avisos publico.

O membro se identifica pelo CPF, do mesmo jeito que na Agenda e nos Pedidos de oracao
(localizar_membro_por_pin_cpf + limite de tentativas publicas). Depois ve, num lugar so:
agenda (eventos publicos e para membros), mural de avisos e os proprios pedidos com a
resposta da igreja.
"""
import datetime
import logging

import streamlit as st

from data.repository import (
    MENSAGEM_LIMITE_PUBLICO,
    dados_area_membro,
    limite_publico_atingido,
    listar_avisos,
    listar_igrejas,
    localizar_membro_por_pin_cpf,
    registrar_uso_publico,
)
from modules.comunidade_ui import esc
from utils.helpers import formatar_data, horario_utc_para_brasilia

LOGGER = logging.getLogger(__name__)
ROTULO_TIPO = {
    "Pedido de oracao": "Pedido de oração",
    "Agradecimento": "Agradecimento",
    "Aconselhamento": "Aconselhamento",
    "Visita pastoral": "Visita pastoral",
    "Solicitacao de visita pastoral": "Visita pastoral",
    "Solicitacao de atendimento no gabinete": "Atendimento no gabinete",
}
CSS_AREA = """
<style>
.fm-aviso-card, .fm-pedido-card {
    background:#FFFFFF; border:1px solid #E5E7EB; border-radius:14px;
    padding:14px 16px; margin:10px 0; box-shadow:0 10px 24px rgba(6,27,68,.06);
}
.fm-aviso-card.fixado { border-left:5px solid #F2B705; }
.fm-aviso-card h4, .fm-pedido-card h4 { margin:0 0 6px; color:#061B44; font-size:1.05rem; }
.fm-aviso-card p, .fm-pedido-card p { margin:4px 0; color:#334155; line-height:1.5; white-space:pre-wrap; }
.fm-aviso-meta, .fm-pedido-meta { color:#64748B; font-size:.82rem; }
.fm-pedido-status { display:inline-block; background:#EAF2FB; color:#0B3A66; border-radius:999px;
    padding:3px 10px; font-size:.78rem; font-weight:700; }
.fm-pedido-resposta { background:#EAF7F0; border:1px solid #BEE8D0; color:#0F6D3D;
    border-radius:10px; padding:10px 12px; margin-top:8px; white-space:pre-wrap; }
.fm-atalhos a { display:inline-block; margin:4px 6px 4px 0; padding:8px 12px; border-radius:999px;
    background:#061B44; color:#FFFFFF !important; text-decoration:none; font-weight:700; font-size:.86rem; }
</style>
"""


def _igrejas_ativas():
    igrejas = listar_igrejas()
    if igrejas.empty:
        return {}
    igrejas = igrejas[igrejas["ativa"].fillna(0).astype(int) == 1]
    return {f'{row["nome"]} ({row["slug"]})': row["slug"] for _, row in igrejas.iterrows()}


def html_avisos(df):
    if df is None or df.empty:
        return '<p class="fm-aviso-meta">Nenhum aviso no mural agora.</p>'
    partes = []
    for _, row in df.iterrows():
        classe = "fm-aviso-card fixado" if int(row.get("fixado") or 0) else "fm-aviso-card"
        meta = f"Publicado em {formatar_data(row.get('data_inicio'))}"
        if row.get("data_fim"):
            meta += f" · até {formatar_data(row.get('data_fim'))}"
        if str(row.get("publico")) == "Membros":
            meta += " · somente membros"
        partes.append(
            f'<div class="{classe}"><h4>{esc(row.get("titulo"))}</h4>'
            f'<p>{esc(row.get("mensagem"))}</p><div class="fm-aviso-meta">{esc(meta)}</div></div>'
        )
    return "".join(partes)


def html_pedidos(pedidos):
    if not pedidos:
        return (
            '<p class="fm-aviso-meta">Você ainda não tem pedidos registrados com o seu CPF. '
            'Use "Pedidos de oração" para fazer um pedido.</p>'
        )
    partes = []
    for p in pedidos:
        tipo = ROTULO_TIPO.get(p.get("tipo_pedido"), p.get("tipo_pedido") or "Pedido")
        resposta = ""
        if p.get("resposta"):
            quando = f" ({esc(horario_utc_para_brasilia(p.get('respondido_em'), 16))})" if p.get("respondido_em") else ""
            resposta = f'<div class="fm-pedido-resposta"><strong>Resposta da igreja{quando}:</strong><br>{esc(p["resposta"])}</div>'
        motivo = f" · {esc(p.get('motivo_oracao'))}" if p.get("motivo_oracao") else ""
        partes.append(
            f'<div class="fm-pedido-card"><h4>{esc(tipo)}{motivo}</h4>'
            f'<span class="fm-pedido-status">{esc(p.get("status") or "Novo")}</span>'
            f'<p>{esc(p.get("pedido"))}</p>'
            f'<div class="fm-pedido-meta">Enviado em {esc(horario_utc_para_brasilia(p.get("criado_em"), 16))}</div>'
            f"{resposta}</div>"
        )
    return "".join(partes)


def _chaves(slug):
    return f"area_membro_id_{slug}", f"area_membro_nome_{slug}"


def render_publico_area():
    st.markdown(CSS_AREA, unsafe_allow_html=True)
    # Mesmo tamanho dos cartazes e dos cards da Agenda publica.
    from modules.institucional import CSS_CARDS_AGENDA

    st.markdown(CSS_CARDS_AGENDA, unsafe_allow_html=True)
    st.markdown(
        '<div class="fm-public-hero"><h1>Área do membro</h1>'
        "<p>Informe o seu CPF para ver, num lugar só, a agenda da igreja, os avisos do mural "
        "e os seus pedidos de oração com a resposta da igreja.</p></div>",
        unsafe_allow_html=True,
    )
    opcoes = _igrejas_ativas()
    if not opcoes:
        st.info("Nenhuma igreja ativa encontrada.")
        return
    escolha = st.selectbox("Selecione a igreja", list(opcoes.keys()), key="area_membro_igreja")
    slug = opcoes[escolha]
    chave_id, chave_nome = _chaves(slug)

    if not st.session_state.get(chave_id):
        with st.form("form_area_membro"):
            cpf = st.text_input("CPF do membro", type="password", max_chars=11, placeholder="Somente números")
            entrar = st.form_submit_button("Entrar", type="primary")
        if not entrar:
            return
        if limite_publico_atingido("cpf_publico", slug):
            st.error(MENSAGEM_LIMITE_PUBLICO)
            return
        try:
            membro = localizar_membro_por_pin_cpf(slug, cpf)
        except Exception as exc:
            LOGGER.exception("area_membro: erro ao validar CPF")
            st.error(str(exc))
            return
        if not membro:
            registrar_uso_publico("cpf_publico", slug)
            st.error("CPF não localizado no cadastro de membros ativos desta igreja.")
            return
        st.session_state[chave_id] = int(membro["id_cadastro"])
        st.session_state[chave_nome] = membro.get("nome", "")
        # Reaproveita a mesma identificacao na Agenda publica.
        st.session_state[f"agenda_membro_validado_{slug}"] = True
        st.session_state[f"agenda_membro_nome_{slug}"] = membro.get("nome", "")
        st.rerun()

    nome = st.session_state.get(chave_nome, "")
    primeiro = str(nome).split()[0].title() if str(nome).strip() else "membro"
    c1, c2 = st.columns([3, 1])
    c1.success(f"Olá, {primeiro}! Que bom ter você aqui.")
    if c2.button("Sair", key=f"area_membro_sair_{slug}", width="stretch"):
        for chave in (chave_id, chave_nome, f"agenda_membro_validado_{slug}", f"agenda_membro_nome_{slug}"):
            st.session_state.pop(chave, None)
        st.rerun()

    dados = dados_area_membro(slug, st.session_state[chave_id])
    tab_agenda, tab_avisos, tab_pedidos = st.tabs(["Agenda", "Avisos", "Meus pedidos"])
    with tab_agenda:
        from modules.institucional import _render_cards_eventos

        _render_cards_eventos(dados["eventos"], "Próximos eventos (públicos e para membros)", slug=slug)
    with tab_avisos:
        st.markdown(html_avisos(dados["avisos"]), unsafe_allow_html=True)
    with tab_pedidos:
        st.markdown(html_pedidos(dados["pedidos"]), unsafe_allow_html=True)
    st.markdown(
        '<div class="fm-atalhos">'
        '<a href="?pagina=pedidos-oracao" target="_top">Fazer pedido de oração</a>'
        '<a href="?pagina=leitura-biblica" target="_top">Plano de leitura</a>'
        '<a href="?pagina=atualizar-cadastro" target="_top">Atualizar cadastro</a>'
        "</div>",
        unsafe_allow_html=True,
    )


def render_publico_mural():
    st.markdown(CSS_AREA, unsafe_allow_html=True)
    st.markdown(
        '<div class="fm-public-hero"><h1>Mural de avisos</h1>'
        "<p>Avisos da igreja. Membros veem também os avisos internos na "
        '<a href="?pagina=area-membro" target="_top">Área do membro</a>.</p></div>',
        unsafe_allow_html=True,
    )
    opcoes = _igrejas_ativas()
    if not opcoes:
        st.info("Nenhuma igreja ativa encontrada.")
        return
    escolha = st.selectbox("Selecione a igreja", list(opcoes.keys()), key="mural_publico_igreja")
    slug = opcoes[escolha]
    chave_id, _ = _chaves(slug)
    incluir_membros = bool(st.session_state.get(chave_id))
    avisos = listar_avisos(
        slug, somente_vigentes=True, incluir_membros=incluir_membros,
        hoje=datetime.date.today().isoformat(),
    )
    st.markdown(html_avisos(avisos), unsafe_allow_html=True)
