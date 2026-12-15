"""Pecas de tela compartilhadas pelas melhorias de comunidade (Streamlit)."""
import html
import logging

import streamlit as st

from utils.envio_manual import enviar_whatsapp_manual, evolution_configurada, link_whatsapp

LOGGER = logging.getLogger(__name__)


def nome_igreja_sessao():
    igreja = st.session_state.get("igreja", {})
    if isinstance(igreja, dict):
        return str(igreja.get("nome") or igreja.get("slug") or "").strip()
    return ""


def usuario_sessao():
    """Quem esta usando o sistema (para registrar quem respondeu/acolheu)."""
    modo = str(st.session_state.get("modo", "igreja") or "igreja")
    if modo == "igreja":
        return "Login da igreja"
    dados = st.session_state.get(modo, {})
    if isinstance(dados, dict):
        nome = str(dados.get("nome") or dados.get("usuario") or "").strip()
        if nome:
            return f"{nome} ({modo.replace('_', ' ')})"
    return modo.replace("_", " ")


def esc(valor):
    return html.escape(str(valor if valor is not None else ""))


def painel_envio_manual(chave, telefone, mensagem, canais, ao_registrar, rotulo_registrar="Registrar envio"):
    """Mostra o link do WhatsApp (abre o WhatsApp de quem clicou), o botao de envio
    pelo WhatsApp da igreja (Evolution) quando configurado e o registro do envio.

    Nada e enviado sem clique. ao_registrar(canal) grava no banco.
    """
    link = link_whatsapp(telefone, mensagem)
    c1, c2 = st.columns(2)
    if link:
        c1.link_button("Abrir no WhatsApp", link, width="stretch")
    else:
        c1.caption("Sem celular válido para WhatsApp.")
    if link and evolution_configurada():
        if c2.button("Enviar pelo WhatsApp da igreja", key=f"{chave}_evolution", width="stretch"):
            ok, detalhe = enviar_whatsapp_manual(telefone, mensagem)
            if ok:
                try:
                    ao_registrar("WhatsApp da igreja (Evolution)")
                except Exception as exc:
                    LOGGER.exception("comunidade_ui: falha ao registrar envio")
                    st.error(str(exc))
                    return
                st.success(detalhe)
                st.rerun()
            else:
                st.error(detalhe)
    with st.form(f"{chave}_registro"):
        canal = st.selectbox(
            "Como foi feito o contato?",
            [c for c in canais if c != "WhatsApp da igreja (Evolution)"],
            key=f"{chave}_canal",
        )
        if st.form_submit_button(rotulo_registrar):
            try:
                ao_registrar(canal)
            except Exception as exc:
                LOGGER.exception("comunidade_ui: falha ao registrar envio")
                st.error(str(exc))
            else:
                st.success("Registrado.")
                st.rerun()
