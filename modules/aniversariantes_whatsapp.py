"""Aba "Envio automatico (WhatsApp)" dos aniversariantes: Evolution API, configuracao por igreja."""
import pandas as pd
import streamlit as st

from data import repo_aniversarios as repo
from utils import whatsapp_aniversarios as wa
from utils.evolution import ClienteEvolution, config_do_ambiente

_ROTULOS_STATUS = {"enviado": "Enviado", "enviando": "Enviando", "falhou": "Falhou"}


def _so_login_da_igreja() -> bool:
    """So o login principal da igreja liga o envio e altera o texto; os perfis auxiliares so acompanham."""
    return st.session_state.get("modo") == "igreja"


def render(slug: str, nome_igreja: str):
    st.markdown("### 📲 Parabéns automáticos pelo WhatsApp (Evolution)")
    st.caption(
        "Cada membro ativo recebe no máximo uma mensagem por ano, no dia do aniversário, enviada devagar "
        "(pausa de 20 a 60 segundos entre uma pessoa e outra) para proteger o número da igreja."
    )

    ambiente = config_do_ambiente()
    pode_alterar = _so_login_da_igreja()
    cfg = wa.ler_config(slug)

    if ambiente.configurada:
        st.success(f"Servidor Evolution configurado (instância: {ambiente.instancia}).")
        if st.button("Verificar conexão do WhatsApp", key="wa_verificar"):
            estado = ClienteEvolution(ambiente).estado()
            if estado == "open":
                st.success("WhatsApp conectado.")
            else:
                st.warning(f"WhatsApp não está conectado (estado: {estado}). Reconecte o aparelho na Evolution.")
    else:
        st.warning(
            "A Evolution ainda não foi configurada no servidor. Defina no Render as variáveis "
            "EVOLUTION_URL, EVOLUTION_API_KEY e EVOLUTION_INSTANCIA. A prévia abaixo funciona mesmo assim."
        )

    if cfg["ultimo_status"]:
        st.caption(f"Último envio: {cfg['ultimo_status']}")

    st.markdown("#### Configuração")
    if not pode_alterar:
        st.info("Somente o login principal da igreja pode ligar o envio ou mudar o texto.")
    with st.form("wa_aniv_config"):
        ativo = st.toggle("Envio automático ligado", value=cfg["ativo"], disabled=not pode_alterar,
                          help="Desligado por padrão. Ligado, o sistema envia sozinho todo dia a partir da hora abaixo.")
        modelo = st.text_area(
            "Texto da mensagem", value=cfg["modelo"], height=260, disabled=not pode_alterar,
            help="Variáveis: {nome}, {primeiro_nome}, {tratamento} (irmão/irmã), {igreja} e {assinatura}.",
        )
        col1, col2 = st.columns(2)
        with col1:
            limite = st.number_input("Limite de mensagens por dia", min_value=1, max_value=wa.LIMITE_DIA_MAXIMO,
                                     value=cfg["limite_dia"], step=5, disabled=not pode_alterar)
        with col2:
            hora = st.number_input("Começar a enviar a partir de (hora)", min_value=0, max_value=wa.HORA_FIM - 1,
                                   value=cfg["hora_inicio"], step=1, disabled=not pode_alterar)
        salvar = st.form_submit_button("Salvar configuração", type="primary", disabled=not pode_alterar)
    if salvar and pode_alterar:
        erro = wa.salvar_config(slug, ativo, modelo, limite, hora)
        if erro:
            st.error(erro)
        else:
            st.success("Configuração salva.")
            cfg = wa.ler_config(slug)

    st.markdown("#### Prévia de hoje")
    fila, ignorados = wa.montar_fila(slug)
    if not fila and not ignorados:
        st.info("Ninguém na fila hoje: sem aniversariantes pendentes (ou todos já receberam este ano).")
    if fila:
        tabela = pd.DataFrame([{"Nome": i["nome"], "Celular": wa.mascarar(i["telefone"]), "Aniversário": i["data_ref"]}
                               for i in fila])
        st.dataframe(tabela, width="stretch", hide_index=True)
        with st.expander("Ver como a mensagem vai chegar"):
            st.text(fila[0]["mensagem"])
    if ignorados:
        st.caption("Ignorados: " + "; ".join(f"{i['nome']} ({i['motivo']})" for i in ignorados))

    if pode_alterar:
        em_andamento = wa.envio_em_andamento(slug)
        confirma = st.checkbox(
            f"Confirmo o envio agora para {len(fila)} pessoa(s)", key="wa_confirma",
            disabled=not fila or not cfg["ativo"] or not ambiente.configurada,
        )
        if st.button("📤 Enviar agora", type="primary", disabled=not confirma or em_andamento, key="wa_enviar"):
            if wa.iniciar_envio_em_segundo_plano(slug):
                st.success("Envio iniciado em segundo plano, com pausas entre as mensagens. "
                           "Acompanhe no histórico abaixo (atualize a página).")
            else:
                st.warning("Já existe um envio em andamento.")
        if em_andamento:
            st.info("Envio em andamento...")
        if not cfg["ativo"]:
            st.caption("Ligue o envio automático e salve para poder enviar.")

    st.markdown("#### Histórico recente")
    historico = repo.listar_whatsapp_recentes(slug, 30)
    if historico:
        st.dataframe(pd.DataFrame([{
            "Quando": h["atualizado_em"].replace("T", " "), "Nome": h.get("nome") or f"#{h['id_cadastro']}",
            "Celular": wa.mascarar(h["telefone"]), "Situação": _ROTULOS_STATUS.get(h["status"], h["status"]),
            "Tentativas": h["tentativas"], "Detalhe": h["detalhe"],
        } for h in historico]), width="stretch", hide_index=True)
    else:
        st.caption("Nenhum envio registrado ainda.")
