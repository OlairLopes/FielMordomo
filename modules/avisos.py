"""Mural de Avisos da igreja (cadastro pela liderança)."""
import datetime as dt
import logging

import streamlit as st

from data.repository import (
    PUBLICOS_AVISO,
    ROTULOS_PUBLICO_AVISO,
    excluir_aviso,
    listar_avisos,
    salvar_aviso,
)
from modules.comunidade_ui import usuario_sessao
from utils.helpers import cabecalho_modulo, confirmar_exclusao, formatar_data, slug_da_sessao


def _formulario(slug, aviso=None):
    aviso = aviso or {}
    chave = f"aviso_{aviso.get('id_aviso', 'novo')}"
    with st.form(f"form_{chave}", clear_on_submit=not aviso):
        titulo = st.text_input("Título", value=aviso.get("titulo", ""), max_chars=120)
        mensagem = st.text_area("Mensagem", value=aviso.get("mensagem", ""), height=150, max_chars=4000)
        c1, c2, c3 = st.columns(3)
        publico_atual = aviso.get("publico", "Membros")
        publico = c1.selectbox(
            "Quem vê",
            list(PUBLICOS_AVISO),
            index=list(PUBLICOS_AVISO).index(publico_atual) if publico_atual in PUBLICOS_AVISO else 1,
            format_func=lambda p: ROTULOS_PUBLICO_AVISO.get(p, p),
        )
        inicio_padrao = dt.date.fromisoformat(aviso["data_inicio"]) if aviso.get("data_inicio") else dt.date.today()
        data_inicio = c2.date_input("Mostrar a partir de", value=inicio_padrao, format="DD/MM/YYYY")
        fim_padrao = dt.date.fromisoformat(aviso["data_fim"]) if aviso.get("data_fim") else None
        data_fim = c3.date_input("Mostrar até (opcional)", value=fim_padrao, format="DD/MM/YYYY")
        c4, c5 = st.columns(2)
        fixado = c4.checkbox("Fixar no topo do mural", value=bool(int(aviso.get("fixado", 0) or 0)))
        ativo = c5.checkbox("Ativo", value=bool(int(aviso.get("ativo", 1) if aviso else 1)))
        salvar = st.form_submit_button("Salvar aviso", type="primary")
    if salvar:
        try:
            salvar_aviso(
                slug, titulo, mensagem, publico=publico, data_inicio=data_inicio,
                data_fim=data_fim or "", fixado=fixado, ativo=ativo, autor=usuario_sessao(),
                id_aviso=aviso.get("id_aviso"),
            )
        except Exception as exc:
            logging.exception("avisos._formulario: erro tratado")
            st.error(str(exc))
        else:
            st.success("Aviso salvo. Ele aparece no mural do app conforme o período e o público escolhidos.")
            st.rerun()


def render():
    cabecalho_modulo("Mural de Avisos")
    slug = slug_da_sessao()
    if not slug:
        st.error("Sessão inválida. Faça login novamente.")
        return
    st.caption(
        "Avisos para a membresia. 'Somente membros' aparece na Área do membro (após o CPF); "
        "'Todos' aparece também na página pública do Mural. Diferente da Agenda, que mostra eventos."
    )
    tab_novo, tab_lista = st.tabs(["Novo aviso", "Avisos cadastrados"])
    with tab_novo:
        _formulario(slug)
    with tab_lista:
        df = listar_avisos(slug)
        if df.empty:
            st.info("Nenhum aviso cadastrado.")
            return
        hoje = dt.date.today().isoformat()
        for _, row in df.iterrows():
            aviso = row.to_dict()
            vigente = (
                int(aviso.get("ativo") or 0) == 1
                and str(aviso.get("data_inicio") or "") <= hoje
                and (not aviso.get("data_fim") or str(aviso["data_fim"]) >= hoje)
            )
            situacao = "No mural" if vigente else "Fora do mural"
            fixo = " · fixado" if int(aviso.get("fixado") or 0) else ""
            titulo = (
                f"{aviso['titulo']} — {ROTULOS_PUBLICO_AVISO.get(aviso['publico'], aviso['publico'])}"
                f" · {situacao}{fixo}"
            )
            with st.expander(titulo):
                periodo = formatar_data(aviso["data_inicio"])
                if aviso.get("data_fim"):
                    periodo += f" até {formatar_data(aviso['data_fim'])}"
                st.caption(f"Período: {periodo}")
                _formulario(slug, aviso)
                if confirmar_exclusao(f"excluir_aviso_{int(aviso['id_aviso'])}", "Excluir aviso"):
                    excluir_aviso(slug, int(aviso["id_aviso"]))
                    st.success("Aviso excluído.")
                    st.rerun()
