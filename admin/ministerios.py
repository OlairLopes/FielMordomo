"""Painel do administrador: ministerios (sede e congregacoes) e plano por ministerio."""
import logging

import streamlit as st

from data import repo_base
from data.repository import (
    criar_ministerio, definir_plano_ministerio, desvincular_igreja_ministerio,
    listar_igrejas, listar_igrejas_ministerio, listar_ministerios, renomear_ministerio,
    vincular_igreja_ministerio,
)
from utils.planos import PLANOS, obter_plano

LOGGER = logging.getLogger(__name__)
SEM_PLANO = "(cada igreja usa o próprio plano)"


def _novo_ministerio():
    with st.expander("➕ Novo ministério"):
        with st.form("form_novo_ministerio", clear_on_submit=True):
            nome = st.text_input("Nome do ministério", placeholder="Ex.: Assembleia de Deus Minaçu")
            criar = st.form_submit_button("Criar ministério", type="primary")
        if criar:
            try:
                criar_ministerio(nome)
            except ValueError as ex:
                st.error(str(ex))
            except Exception:
                LOGGER.exception("Falha ao criar ministerio.")
                st.error("Não foi possível criar o ministério. Verifique se o nome já existe.")
            else:
                st.success(f"Ministério criado: {nome}")
                st.rerun()


def _renomear(ministerio):
    with st.expander("✏️ Editar nome do ministério"):
        with st.form(f"form_renomear_min_{ministerio['id']}"):
            nome = st.text_input("Nome do ministério", value=str(ministerio.get("nome") or ""),
                                 max_chars=120)
            salvar = st.form_submit_button("Salvar nome", type="primary")
        st.caption(f"O identificador ({ministerio['slug']}) não muda: os vínculos e logins seguem iguais.")
        if salvar:
            try:
                novo = renomear_ministerio(int(ministerio["id"]), nome)
            except ValueError as ex:
                st.error(str(ex))
            except Exception:
                LOGGER.exception("Falha ao renomear ministerio.")
                st.error("Não foi possível renomear o ministério.")
            else:
                st.session_state.pop("admin_ministerio_sel", None)
                st.toast(f"Ministério renomeado para {novo}.")
                st.rerun()


def _plano_do_ministerio(ministerio):
    st.markdown("**Plano do ministério**")
    st.caption(
        "Com um plano definido, todas as igrejas do ministério passam a usar esse plano "
        "(o limite de membros continua contando por igreja). Sem plano, cada igreja usa o seu."
    )
    opcoes = [SEM_PLANO] + list(PLANOS)
    atual = str(ministerio.get("plano") or "")
    plano = st.selectbox(
        "Plano",
        opcoes,
        index=opcoes.index(atual) if atual in opcoes else 0,
        format_func=lambda p: p if p == SEM_PLANO else f"{obter_plano(p)['nome']} ({obter_plano(p)['preco']})",
        key=f"plano_min_{ministerio['id']}",
    )
    if st.button("Salvar plano", key=f"salvar_plano_min_{ministerio['id']}"):
        try:
            definir_plano_ministerio(int(ministerio["id"]), "" if plano == SEM_PLANO else plano)
        except ValueError as ex:
            st.error(str(ex))
        else:
            st.success("Plano do ministério atualizado. Vale no próximo login de cada igreja.")
            st.rerun()


def _vincular(ministerio, padrao):
    st.markdown("**Vincular igreja**")
    igrejas = listar_igrejas()
    if igrejas.empty:
        st.info("Nenhuma igreja cadastrada.")
        return
    rotulos = {f"{r['nome']} ({r['slug']})": int(r["id"]) for _, r in igrejas.iterrows()}
    c1, c2, c3 = st.columns([2.4, 1.2, 1])
    with c1:
        escolha = st.selectbox("Igreja", list(rotulos), key=f"vinc_igreja_{ministerio['id']}")
    with c2:
        tipo = st.radio(
            "Tipo", ["congregacao", "sede"],
            format_func=lambda t: "Sede" if t == "sede" else "Congregação",
            horizontal=True, key=f"vinc_tipo_{ministerio['id']}",
            disabled=padrao,
        )
    with c3:
        st.write("")
        vincular = st.button("Vincular", type="primary", key=f"vinc_btn_{ministerio['id']}")
    st.caption("Uma igreja pertence a um único ministério: vincular aqui a tira do anterior. "
               "Ao marcar uma nova sede, a sede anterior passa a congregação.")
    if vincular:
        try:
            vincular_igreja_ministerio(int(ministerio["id"]), rotulos[escolha], tipo)
        except ValueError as ex:
            st.error(str(ex))
        else:
            st.success(f"{escolha} vinculada como {'sede' if tipo == 'sede' else 'congregação'}.")
            st.rerun()


def _desvincular(ministerio, igrejas_min):
    if igrejas_min.empty:
        return
    st.markdown("**Remover igreja do ministério**")
    rotulos = {f"{r['nome']} ({r['slug']})": int(r["id"]) for _, r in igrejas_min.iterrows()}
    c1, c2 = st.columns([3.6, 1])
    with c1:
        escolha = st.selectbox("Igreja", list(rotulos), key=f"desv_igreja_{ministerio['id']}")
    with c2:
        st.write("")
        remover = st.button("Remover", key=f"desv_btn_{ministerio['id']}")
    st.caption("A igreja volta ao Ministério Principal e passa a usar o próprio plano.")
    if remover:
        try:
            desvincular_igreja_ministerio(rotulos[escolha])
        except ValueError as ex:
            st.error(str(ex))
        else:
            st.success(f"{escolha} removida do ministério.")
            st.rerun()


def render_ministerios():
    st.subheader("Ministérios: sede e congregações")
    st.caption(
        "Cada igreja continua com login e dados próprios. O ministério agrupa as igrejas "
        "e dá à sede um painel consolidado das congregações."
    )
    _novo_ministerio()

    ministerios = listar_ministerios(incluir_inativos=False)
    if ministerios.empty:
        st.info("Nenhum ministério ativo.")
        return
    opcoes = {
        f"{r['nome']} ({int(r['qtd_igrejas'])} igreja(s))": r.to_dict()
        for _, r in ministerios.iterrows()
    }
    ministerio = opcoes[st.selectbox("Ministério", list(opcoes), key="admin_ministerio_sel")]
    padrao = ministerio["slug"] == repo_base.MINISTERIO_PADRAO_SLUG
    if padrao:
        st.info(
            "O Ministério Principal reúne as igrejas sem ministério próprio. "
            "Ele não tem sede nem plano: crie um ministério para agrupar sede e congregações."
        )

    _renomear(ministerio)

    igrejas_min = listar_igrejas_ministerio(int(ministerio["id"]), incluir_inativas=True)
    if igrejas_min.empty:
        st.info("Nenhuma igreja vinculada a este ministério.")
    else:
        if not padrao and not (igrejas_min["tipo_unidade"] == "sede").any():
            st.warning("Este ministério ainda não tem sede.")
        view = igrejas_min.assign(
            Tipo=igrejas_min["tipo_unidade"].map({"sede": "Sede", "congregacao": "Congregação"}),
            Ativa=igrejas_min["ativa"].astype(int).map({1: "Sim", 0: "Não"}),
        ).rename(columns={"nome": "Igreja", "slug": "Identificador", "plano": "Plano próprio"})
        st.dataframe(view[["Igreja", "Identificador", "Tipo", "Plano próprio", "Ativa"]],
                     use_container_width=True, hide_index=True)

    st.divider()
    if not padrao:
        _plano_do_ministerio(ministerio)
        st.divider()
    _vincular(ministerio, padrao)
    if not padrao:
        st.divider()
        _desvincular(ministerio, igrejas_min)
