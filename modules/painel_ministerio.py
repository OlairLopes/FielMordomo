"""Painel do Ministerio: visao consolidada das congregacoes, so para a sede.

O menu so mostra esta pagina para a sede, mas a permissao e conferida de novo
aqui, a cada exibicao: o painel mostra dados financeiros de outras igrejas.
"""
import streamlit as st

from admin.dashboard_geral import render as render_dashboard
from data.repository import ministerio_da_sede


def render():
    igreja = st.session_state.get("igreja", {})
    slug = igreja.get("slug", "") if isinstance(igreja, dict) else ""
    ministerio = ministerio_da_sede(slug)
    if not ministerio:
        st.error("Este painel é exclusivo da sede de um ministério.")
        return
    render_dashboard(ministerio_fixo=ministerio)
