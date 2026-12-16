import logging
import datetime

import pandas as pd
import streamlit as st

from data.repository import (
    excluir_evento_igreja,
    formatar_periodo_evento,
    listar_eventos_igreja,
    normalizar_data_fim_evento,
    obter_evento_cartaz,
    salvar_evento_igreja,
)
from utils.helpers import (
    confirmar_exclusao,
    formatar_data as _fmt_data,
    gerar_csv,
    hoje as _hoje,
    inicio_mes as _inicio_mes,
    slug_da_sessao,
)
from utils.helpers import cabecalho_modulo


VISIBILIDADES = ["Publico", "Membros", "Restrito"]
SITUACOES = ["Programado", "Realizado", "Cancelado"]
TIPOS_EVENTO = [
    "Conscientização Missionária",
    "Consagração",
    "Culto de Ensino",
    "Culto Ministério de Homens",
    "Culto Ministério Família",
    "Culto Ministério Infantil",
    "Culto Ministério Jovens",
    "Culto Ministério Missões",
    "Culto Ministério Mulheres",
    "Dia com Deus",
    "Encontro Unificado",
    "Escola Bíblica",
    "Fraternal",
    "Outros",
    "Vigília",
]


def _parse_data(valor, padrao=None):
    try:
        return datetime.date.fromisoformat(str(valor))
    except (ValueError, TypeError):
        logging.debug("eventos._parse_data: valor invalido ignorado")
        return padrao or _hoje()


def _data_fim_do_campo(valor):
    """Campo opcional 'Data de termino': vazio vira ''."""
    if valor is None:
        return ""
    if isinstance(valor, (list, tuple)):
        valor = valor[0] if valor else None
    return valor.isoformat() if hasattr(valor, "isoformat") else str(valor or "")


def _valor_data_fim(row):
    valor = row.get("data_fim", "")
    try:
        return datetime.date.fromisoformat(str(valor or "").strip()[:10])
    except (ValueError, TypeError):
        return None


def _idx(lista, valor, padrao=0):
    try:
        return lista.index(valor)
    except ValueError:
        return padrao


def _render_form(slug):
    st.markdown("### Novo evento")
    st.caption(
        "Eventos publicos aparecem na página institucional. Eventos para membros "
        "exigem CPF válido. Eventos restritos ficam apenas dentro do sistema."
    )

    with st.form("form_evento_novo", clear_on_submit=True):
        titulo = st.text_input("Título do evento")
        c1, c2 = st.columns(2)
        data = c1.date_input("Data de início", value=_hoje(), format="DD/MM/YYYY")
        data_fim = c2.date_input(
            "Data de término (opcional)",
            value=None,
            format="DD/MM/YYYY",
            help="Preencha só se o evento durar vários dias, por exemplo uma jornada de 14/12 a 20/12. "
                 "Deixe em branco se o evento for de um dia só.",
        )
        c2a, c3 = st.columns(2)
        hora_inicio = c2a.text_input("Hora início", placeholder="19:00")
        hora_fim = c3.text_input("Hora fim", placeholder="21:00")

        c4, c5 = st.columns(2)
        local = c4.text_input("Local", placeholder="Templo sede, congregação, salão...")
        departamento = c5.selectbox("Departamento / tipo de evento", TIPOS_EVENTO)

        descricao = st.text_area("Descrição")
        c6, c7 = st.columns(2)
        responsavel = c6.text_input("Responsável")
        contato = c7.text_input("Contato")

        c8, c9 = st.columns(2)
        visibilidade = c8.selectbox("Visibilidade", VISIBILIDADES)
        situacao = c9.selectbox("Situação", SITUACOES)
        cartaz = st.file_uploader(
            "Cartaz do evento",
            type=["png", "jpg", "jpeg", "webp", "pdf"],
            help="Anexe uma imagem ou PDF do cartaz do evento.",
            key="evento_novo_cartaz",
        )

        if st.form_submit_button("Salvar evento", type="primary", use_container_width=True):
            try:
                data_fim_iso = normalizar_data_fim_evento(data.isoformat(), _data_fim_do_campo(data_fim))
                salvar_evento_igreja(
                    slug,
                    titulo,
                    data.isoformat(),
                    hora_inicio,
                    hora_fim,
                    local,
                    departamento,
                    descricao,
                    responsavel,
                    contato,
                    visibilidade,
                    situacao,
                    cartaz_nome=cartaz.name if cartaz else "",
                    cartaz_mime=cartaz.type if cartaz else "",
                    cartaz_bytes=cartaz.getvalue() if cartaz else None,
                    data_fim=data_fim_iso,
                )
                st.success("Evento salvo com sucesso.")
                st.rerun()
            except Exception as exc:
                logging.exception("eventos._render_form: erro tratado")
                st.error(str(exc))


def _render_lista(slug):
    st.markdown("### Eventos cadastrados")
    c1, c2, c3, c4 = st.columns(4)
    inicio = c1.date_input("Data inicial", value=_inicio_mes(), key="eventos_ini", format="DD/MM/YYYY")
    fim = c2.date_input("Data final", value=_hoje() + datetime.timedelta(days=120), key="eventos_fim", format="DD/MM/YYYY")
    vis = c3.selectbox("Visibilidade", ["Todas"] + VISIBILIDADES, key="eventos_vis")
    sit = c4.selectbox("Situação", ["Todas"] + SITUACOES, key="eventos_sit")

    if inicio > fim:
        st.error("A data inicial não pode ser maior que a data final.")
        return

    df = listar_eventos_igreja(
        slug,
        inicio.isoformat(),
        fim.isoformat(),
        "" if vis == "Todas" else vis,
        "" if sit == "Todas" else sit,
    )

    if df.empty:
        st.info("Nenhum evento encontrado no período.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Eventos", len(df))
    c2.metric("Públicos", int((df["visibilidade"] == "Publico").sum()))
    c3.metric("Membros", int((df["visibilidade"] == "Membros").sum()))
    c4.metric("Restritos", int((df["visibilidade"] == "Restrito").sum()))

    if "data_fim" not in df.columns:
        df["data_fim"] = ""
    exibir = df.copy()
    exibir["data"] = [
        formatar_periodo_evento(d, f) for d, f in zip(df["data"], df["data_fim"])
    ]
    exibir["data_fim"] = exibir["data_fim"].apply(lambda v: _fmt_data(v) if str(v or "").strip() else "")
    st.dataframe(
        exibir[[
            "data", "hora_inicio", "titulo", "local", "departamento",
            "visibilidade", "situacao", "responsavel",
        ]].rename(columns={"data": "data / período"}),
        use_container_width=True,
        hide_index=True,
    )
    st.download_button(
        "Baixar eventos CSV",
        data=gerar_csv(exibir),
        file_name="agenda_eventos.csv",
        mime="text/csv",
    )

    opcoes = {
        f'{formatar_periodo_evento(row["data"], row.get("data_fim", ""))} - {row["titulo"]} ({row["visibilidade"]})': row
        for _, row in df.iterrows()
    }
    escolha = st.selectbox("Selecionar evento para editar", list(opcoes.keys()))
    row = opcoes[escolha]
    id_evento = int(row["id_evento"])

    with st.expander("Editar evento selecionado", expanded=False):
        if int(row.get("tem_cartaz", 0) or 0) == 1:
            cartaz_atual = obter_evento_cartaz(slug, id_evento)
            if cartaz_atual:
                st.download_button(
                    "Baixar cartaz atual",
                    data=cartaz_atual["bytes"],
                    file_name=cartaz_atual["nome"],
                    mime=cartaz_atual["mime"],
                    use_container_width=True,
                    key=f"baixar_cartaz_evento_{id_evento}",
                )

        with st.form(f"form_evento_editar_{id_evento}", clear_on_submit=True):
            titulo = st.text_input("Título", value=row["titulo"])
            c1, c2 = st.columns(2)
            data = c1.date_input("Data de início", value=_parse_data(row["data"]), key=f"evento_data_{id_evento}", format="DD/MM/YYYY")
            data_fim = c2.date_input(
                "Data de término (opcional)",
                value=_valor_data_fim(row),
                format="DD/MM/YYYY",
                help="Preencha só se o evento durar vários dias. Deixe em branco se o evento for de um dia só.",
                key=f"evento_data_fim_{id_evento}",
            )
            c2a, c3 = st.columns(2)
            hora_inicio = c2a.text_input("Hora início", value=row["hora_inicio"] or "")
            hora_fim = c3.text_input("Hora fim", value=row["hora_fim"] or "")

            c4, c5 = st.columns(2)
            local = c4.text_input("Local", value=row["local"] or "")
            departamento_atual = row["departamento"] if row["departamento"] in TIPOS_EVENTO else "Outros"
            departamento = c5.selectbox(
                "Departamento / tipo de evento",
                TIPOS_EVENTO,
                index=_idx(TIPOS_EVENTO, departamento_atual),
                key=f"evento_departamento_{id_evento}",
            )

            descricao = st.text_area("Descrição", value=row["descricao"] or "")
            c6, c7 = st.columns(2)
            responsavel = c6.text_input("Responsável", value=row["responsavel"] or "")
            contato = c7.text_input("Contato", value=row["contato"] or "")

            c8, c9 = st.columns(2)
            visibilidade = c8.selectbox(
                "Visibilidade",
                VISIBILIDADES,
                index=_idx(VISIBILIDADES, row["visibilidade"]),
                key=f"evento_vis_{id_evento}",
            )
            situacao = c9.selectbox(
                "Situação",
                SITUACOES,
                index=_idx(SITUACOES, row["situacao"]),
                key=f"evento_sit_{id_evento}",
            )
            cartaz = st.file_uploader(
                "Novo cartaz do evento",
                type=["png", "jpg", "jpeg", "webp", "pdf"],
                help="Se nenhum arquivo for enviado, o cartaz atual será mantido.",
                key=f"evento_cartaz_{id_evento}",
            )

            if st.form_submit_button("Atualizar evento", type="primary"):
                try:
                    data_fim_iso = normalizar_data_fim_evento(data.isoformat(), _data_fim_do_campo(data_fim))
                    salvar_evento_igreja(
                        slug,
                        titulo,
                        data.isoformat(),
                        hora_inicio,
                        hora_fim,
                        local,
                        departamento,
                        descricao,
                        responsavel,
                        contato,
                        visibilidade,
                        situacao,
                        cartaz_nome=cartaz.name if cartaz else "",
                        cartaz_mime=cartaz.type if cartaz else "",
                        cartaz_bytes=cartaz.getvalue() if cartaz else None,
                        id_evento=id_evento,
                        data_fim=data_fim_iso,
                    )
                    st.success("Evento atualizado.")
                    st.rerun()
                except Exception as exc:
                    logging.exception("eventos._render_lista: erro tratado")
                    st.error(str(exc))

        if confirmar_exclusao(f"evento_{id_evento}", "Excluir evento selecionado"):
            excluir_evento_igreja(slug, id_evento)
            st.success("Evento excluído.")
            st.rerun()


def render():
    cabecalho_modulo("Agenda de Eventos")

    slug = slug_da_sessao()
    if not slug:
        st.error("Sessão inválida. Faça login novamente.")
        return

    tab_novo, tab_lista = st.tabs(["Cadastrar evento", "Eventos"])
    with tab_novo:
        _render_form(slug)
    with tab_lista:
        _render_lista(slug)
