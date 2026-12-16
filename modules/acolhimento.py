"""Acolhimento: boas-vindas para quem chega e retorno aos visitantes depois da visita.

O acompanhamento de quem se afasta continua onde ja existia (Acompanhamento Pastoral,
Monitoramento Geo e historico do membro); aqui fica so a chegada.
Nenhuma mensagem e enviada sozinha: a igreja abre o WhatsApp ou clica em enviar.
"""
import datetime as dt
import logging

import streamlit as st

from data.repository import (
    CANAIS_BOAS_VINDAS,
    STATUS_RETORNO_VISITANTE,
    listar_chegadas,
    listar_visitantes_cultos,
    montar_mensagem_boas_vindas,
    obter_modelo_boas_vindas,
    registrar_boas_vindas,
    registrar_retorno_visitante,
    salvar_modelo_boas_vindas,
)
from modules.comunidade_ui import nome_igreja_sessao, painel_envio_manual, usuario_sessao
from utils.helpers import cabecalho_modulo, formatar_data, horario_utc_para_brasilia, slug_da_sessao

ROTULO_STATUS_RETORNO = {"Nao deseja contato": "Não deseja contato"}
MENSAGEM_RETORNO_PADRAO = (
    "Paz do Senhor, {primeiro_nome}! Foi uma alegria receber você na {igreja}. "
    "Como você está? Se precisar de oração ou quiser conversar, estamos à disposição. "
    "Esperamos você no próximo culto!"
)


def _render_boas_vindas(slug):
    st.markdown("### Boas-vindas para quem chega")
    st.caption(
        "Visitantes recentes, membros com entrada no histórico (conversão, batismo, reconciliação, "
        "retorno, transferência recebida) e membros cadastrados depois que esta tela foi aberta pela 1ª vez."
    )
    igreja = nome_igreja_sessao() or slug
    modelo = obter_modelo_boas_vindas(slug)
    with st.expander("Mensagem de boas-vindas da igreja"):
        with st.form("form_modelo_boas_vindas"):
            novo_modelo = st.text_area(
                "Texto", value=modelo, height=120,
                help="Use {primeiro_nome}, {nome} e {igreja}.",
            )
            if st.form_submit_button("Salvar mensagem"):
                try:
                    salvar_modelo_boas_vindas(slug, novo_modelo)
                except Exception as exc:
                    logging.exception("acolhimento: erro ao salvar modelo")
                    st.error(str(exc))
                else:
                    st.success("Mensagem salva.")
                    st.rerun()

    c1, c2 = st.columns(2)
    dias = c1.selectbox("Chegadas dos últimos", [30, 60, 90], index=1, format_func=lambda d: f"{d} dias")
    mostrar = c2.radio("Mostrar", ["Pendentes", "Todos"], horizontal=True)
    df = listar_chegadas(slug, dias=dias)
    if mostrar == "Pendentes" and not df.empty:
        df = df[df["boas_vindas_em"].astype(str) == ""]
    if df.empty:
        st.info("Ninguém para receber boas-vindas neste período.")
        return
    exibir = df.copy()
    exibir["data_chegada"] = exibir["data_chegada"].apply(lambda v: formatar_data(v) if v else "")
    # boas_vindas_em vem de criado_em, gravado em UTC (datetime('now')); mostra em horario de Brasilia.
    # So na copia de exibicao: o filtro de pendentes e a ordenacao usam o df original.
    exibir["boas_vindas_em"] = exibir["boas_vindas_em"].map(horario_utc_para_brasilia)
    st.dataframe(
        exibir[["origem", "nome", "telefone", "data_chegada", "motivo", "boas_vindas_em", "boas_vindas_canal"]],
        width="stretch", hide_index=True,
    )
    opcoes = {f"{r['origem']} · {r['nome']} · {r['motivo']}": r for _, r in df.iterrows()}
    escolha = st.selectbox("Dar boas-vindas para", ["Selecione"] + list(opcoes.keys()), key="bv_escolha")
    if escolha == "Selecione":
        return
    pessoa = opcoes[escolha]
    if pessoa.get("boas_vindas_em"):
        st.success(f"Boas-vindas já registradas em {horario_utc_para_brasilia(pessoa['boas_vindas_em'])} ({pessoa['boas_vindas_canal']}).")
        return
    if int(pessoa.get("opt_out") or 0):
        st.warning("Este membro pediu para não receber mensagens. Faça as boas-vindas pessoalmente.")
    chave = f"bv_{pessoa['origem']}_{int(pessoa['id_ref'])}"
    mensagem = st.text_area(
        "Mensagem", value=montar_mensagem_boas_vindas(modelo, pessoa["nome"], igreja),
        height=120, key=f"{chave}_msg",
    )
    telefone = "" if int(pessoa.get("opt_out") or 0) else pessoa.get("telefone", "")
    painel_envio_manual(
        chave, telefone, mensagem, CANAIS_BOAS_VINDAS,
        lambda canal: registrar_boas_vindas(
            slug, pessoa["origem"], int(pessoa["id_ref"]), pessoa["nome"], canal,
            registrado_por=usuario_sessao(),
        ),
        rotulo_registrar="Registrar boas-vindas",
    )


def _render_retorno(slug):
    st.markdown("### Retorno ao visitante")
    st.caption("Depois da visita, registre o contato e acompanhe se o visitante voltou ou se tornou membro.")
    c1, c2, c3 = st.columns(3)
    inicio = c1.date_input("Visitas desde", value=dt.date.today() - dt.timedelta(days=60), format="DD/MM/YYYY",
                           key="retorno_ini")
    fim = c2.date_input("Até", value=dt.date.today(), format="DD/MM/YYYY", key="retorno_fim")
    filtro = c3.selectbox("Situação", ["Todas"] + list(STATUS_RETORNO_VISITANTE),
                          format_func=lambda s: ROTULO_STATUS_RETORNO.get(s, s), key="retorno_filtro")
    df = listar_visitantes_cultos(slug, inicio.isoformat(), fim.isoformat())
    if not df.empty:
        df["retorno_status"] = df["retorno_status"].fillna("").replace("", "Pendente")
        if filtro != "Todas":
            df = df[df["retorno_status"] == filtro]
    if df.empty:
        st.info("Nenhum visitante neste filtro.")
        return
    contagem = df["retorno_status"].value_counts()
    m = st.columns(4)
    m[0].metric("Visitantes", len(df))
    m[1].metric("Pendentes", int(contagem.get("Pendente", 0)))
    m[2].metric("Voltaram", int(contagem.get("Voltou a visitar", 0)))
    m[3].metric("Tornaram-se membros", int(contagem.get("Tornou-se membro", 0)))
    exibir = df.copy()
    exibir["data"] = exibir["data"].apply(formatar_data)
    exibir["retorno_status"] = exibir["retorno_status"].map(lambda s: ROTULO_STATUS_RETORNO.get(s, s))
    st.dataframe(
        exibir[["data", "nome_visitante", "telefone", "departamento", "retorno_status",
                "retorno_data", "retorno_observacao", "retorno_por"]],
        width="stretch", hide_index=True,
    )
    opcoes = {
        f'{int(r["id_visitante"])} - {formatar_data(r["data"])} - {r["nome_visitante"]}': r
        for _, r in df.iterrows()
    }
    escolha = st.selectbox("Registrar retorno de", ["Selecione"] + list(opcoes.keys()), key="retorno_escolha")
    if escolha == "Selecione":
        return
    v = opcoes[escolha]
    vid = int(v["id_visitante"])
    igreja = nome_igreja_sessao() or slug
    mensagem = st.text_area(
        "Mensagem de retorno",
        value=montar_mensagem_boas_vindas(MENSAGEM_RETORNO_PADRAO, v["nome_visitante"], igreja),
        height=110, key=f"retorno_msg_{vid}",
    )
    from utils.envio_manual import enviar_whatsapp_manual, evolution_configurada, link_whatsapp

    link = link_whatsapp(v.get("telefone", ""), mensagem)
    b1, b2 = st.columns(2)
    if link:
        b1.link_button("Abrir no WhatsApp", link, width="stretch")
        if evolution_configurada() and b2.button(
            "Enviar pelo WhatsApp da igreja", key=f"retorno_evo_{vid}", width="stretch"
        ):
            ok, detalhe = enviar_whatsapp_manual(v.get("telefone", ""), mensagem)
            (st.success if ok else st.error)(detalhe)
    else:
        b1.caption("Visitante sem celular válido. Informe o telefone abaixo e salve o retorno.")

    atual = v.get("retorno_status") or "Pendente"
    with st.form(f"form_retorno_{vid}"):
        status = st.selectbox(
            "Situação do retorno", list(STATUS_RETORNO_VISITANTE),
            index=list(STATUS_RETORNO_VISITANTE).index(atual) if atual in STATUS_RETORNO_VISITANTE else 0,
            format_func=lambda s: ROTULO_STATUS_RETORNO.get(s, s),
        )
        data_ret = st.date_input("Data do retorno", value=dt.date.today(), format="DD/MM/YYYY")
        telefone = st.text_input("Telefone / WhatsApp do visitante", value=v.get("telefone") or "")
        obs = st.text_area("Observação", value=v.get("retorno_observacao") or "", placeholder="Como foi o contato?")
        if st.form_submit_button("Salvar retorno", type="primary"):
            try:
                registrar_retorno_visitante(
                    slug, vid, status, data_ret.isoformat(), obs, usuario_sessao(), telefone=telefone
                )
            except Exception as exc:
                logging.exception("acolhimento: erro ao salvar retorno")
                st.error(str(exc))
            else:
                st.success("Retorno registrado.")
                st.rerun()


def render():
    cabecalho_modulo("Acolhimento")
    slug = slug_da_sessao()
    if not slug:
        st.error("Sessão inválida. Faça login novamente.")
        return
    tab_bv, tab_ret = st.tabs(["Boas-vindas", "Retorno ao visitante"])
    with tab_bv:
        _render_boas_vindas(slug)
    with tab_ret:
        _render_retorno(slug)
