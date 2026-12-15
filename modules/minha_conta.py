import datetime
import logging

import streamlit as st

from data.repository import (
    DIAS_DIZIMISTA_ATIVO_DEFAULT,
    adicionar_subcategoria_despesa,
    carregar_cadastros,
    definir_senha_pastoral,
    excluir_subcategoria_despesa,
    gerar_credencial_temporaria_acesso,
    igreja_alterar_senha,
    atualizar_situacao_acesso_usuario,
    inativar_pastor_auxiliar,
    inativar_recepcao_usuario,
    inativar_secretario_geral,
    listar_acessos_usuarios,
    listar_pastores_auxiliares,
    listar_recepcao_usuarios,
    listar_secretarios_gerais,
    listar_subcategorias_despesa,
    obter_acesso_pastoral,
    obter_cadastro_igreja,
    obter_config_igreja,
    obter_permissoes_usuario,
    redefinir_senha_acesso_usuario,
    salvar_acesso_pastoral,
    salvar_pastor_auxiliar,
    salvar_permissoes_usuario,
    salvar_recepcao_usuario,
    salvar_secretario_geral,
    salvar_cadastro_igreja,
    salvar_config_igreja,
    senha_pastoral_configurada,
    validar_nova_senha,
)
from data.models import limpar_documento, validar_cnpj
from utils.helpers import formatar_data, slug_da_sessao
from utils.planos import obter_plano
from utils.helpers import cabecalho_modulo


LOGGER = logging.getLogger(__name__)
OPCOES_DIAS = [30, 60, 90, 120]
MODULOS_LIBERAVEIS = {
    "cadastros": "Membros",
    "lancamentos": "Lançamentos",
    "relatorios": "Relatórios",
    "dashboard": "Dashboard",
    "acompanhamento_pastoral": "Acompanhamento Pastoral (aba do Dashboard)",
    "geo_frequencia": "Monitoramento Geo",
    "ebd": "Escola Bíblica",
    "gfc": "Grupos Familiares",
    "orhafe": "Círculo de Oração",
    "obreiros": "Reunião de Obreiros",
    "eventos": "Agenda",
    "visitantes": "Visitantes",
    "pedidos_oracao": "Pedidos de Oração",
    "contribuicoes": "Conferência de contribuições",
    "documentos": "Documentos",
    "aniversariantes": "Aniversários",
}
SITUACOES_ACESSO = ["Ativo", "Inativo", "Bloqueado"]
MENSAGEM_ESCALA_EBD_PADRAO = """Paz do Senhor, {nome}!

Você está escalado(a) para servir na Escola Bíblica.
Data: {data}
Classe: {classe}
Função: {funcao}
Tema: {tema}

Contamos com sua presença e dedicação. Deus abençoe!"""


def _encerrar_sessao():
    for key in (
        "autenticado", "modo", "igreja", "tesoureiro", "secretario_ebd",
        "secretaria_orhafe", "pastor_auxiliar", "recepcao", "pagina", "mostrar_recuperacao",
    ):
        st.session_state.pop(key, None)
    for key in list(st.session_state.keys()):
        if key.startswith(("df_", "lote_", "nl_counter_", "dashboard_", "_auth_", "_edit_", "_del_")):
            st.session_state.pop(key, None)


def _config_dias(slug):
    valor = obter_config_igreja(
        slug, "dias_dizimista_ativo", str(DIAS_DIZIMISTA_ATIVO_DEFAULT)
    )
    try:
        dias = int(valor)
    except (ValueError, TypeError):
        dias = DIAS_DIZIMISTA_ATIVO_DEFAULT
    return dias if dias in OPCOES_DIAS else DIAS_DIZIMISTA_ATIVO_DEFAULT


def _numero_config(valor, padrao=0.0):
    texto = str(valor or "").strip().replace("R$", "").replace(" ", "")
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        numero = float(texto)
    except (TypeError, ValueError):
        return float(padrao)
    return numero if numero >= 0 else float(padrao)


def _membros_opcoes(slug):
    df = carregar_cadastros(slug)
    if df.empty:
        return {}, df
    membros = df[
        (df["tipo_cadastro"].astype(str).str.upper() == "MEMBRO")
        & (df["situacao"].astype(str).str.upper() == "ATIVO")
    ].copy()
    membros = membros.sort_values("nome")
    opcoes = {
        f'{int(row["id_cadastro"])} - {row["nome"]}': int(row["id_cadastro"])
        for _, row in membros.iterrows()
    }
    return opcoes, membros


CONFIG_PASTOR_AUXILIAR = {
    "campo_id": "id_pastor_auxiliar",
    "tipo_login": "pastor_auxiliar",
    "titulo": "Pastores auxiliares",
    "descricao": (
        "Cadastre acessos restritos para pastor auxiliar. A senha deve possuir "
        "ao menos 8 caracteres."
    ),
    "rotulo_membro_selectbox": "Pastor auxiliar",
    "rotulo_credencial": "Senha forte",
    "credencial_help_novo": "Minimo de 8 caracteres.",
    "credencial_max_chars": None,
    "colunas_tabela": ["id_cadastro", "nome", "usuario", "telefone", "email", "situacao"],
    "expander_cadastrar": "Cadastrar pastor auxiliar",
    "submit_cadastrar": "Salvar pastor auxiliar",
    "sucesso_cadastrar": "Pastor Auxiliar cadastrado.",
    "rotulo_editar_select": "Editar pastor auxiliar",
    "rotulo_nova_credencial": "Nova senha",
    "submit_editar": "Atualizar pastor auxiliar",
    "sucesso_editar": "Pastor Auxiliar atualizado.",
    "botao_inativar": "Inativar pastor auxiliar selecionado",
    "sucesso_inativar": "Pastor Auxiliar inativado.",
    "vazio": "Nenhum Pastor Auxiliar cadastrado.",
    "listar": listar_pastores_auxiliares,
    "salvar": salvar_pastor_auxiliar,
    "inativar": inativar_pastor_auxiliar,
}

CONFIG_SECRETARIO_GERAL = {
    "campo_id": "id_secretario_geral",
    "tipo_login": "secretario_geral",
    "titulo": "Secretarios gerais",
    "descricao": (
        "Cadastre acessos restritos para Secretaria Geral. Este perfil acessa "
        "membros, aniversarios e somente a chamada das reunioes de obreiros."
    ),
    "rotulo_membro_selectbox": "Secretario Geral",
    "rotulo_credencial": "Senha forte",
    "credencial_help_novo": "Minimo de 8 caracteres.",
    "credencial_max_chars": None,
    "colunas_tabela": ["id_cadastro", "nome", "usuario", "telefone", "email", "situacao"],
    "expander_cadastrar": "Cadastrar Secretario Geral",
    "submit_cadastrar": "Salvar Secretario Geral",
    "sucesso_cadastrar": "Secretario Geral cadastrado.",
    "rotulo_editar_select": "Editar Secretario Geral",
    "rotulo_nova_credencial": "Nova senha",
    "submit_editar": "Atualizar Secretario Geral",
    "sucesso_editar": "Secretario Geral atualizado.",
    "botao_inativar": "Inativar Secretario Geral selecionado",
    "sucesso_inativar": "Secretario Geral inativado.",
    "vazio": "Nenhum Secretario Geral cadastrado.",
    "listar": listar_secretarios_gerais,
    "salvar": salvar_secretario_geral,
    "inativar": inativar_secretario_geral,
}

CONFIG_RECEPCAO = {
    "campo_id": "id_recepcao",
    "tipo_login": "recepcao",
    "titulo": "Recepção",
    "descricao": (
        "Diáconos, diaconisas, auxiliares e cooperadoras ativos são incluídos "
        "automaticamente. Usuário automático: nome completo sem acentos, em "
        "minúsculas e com espaços convertidos em ponto. Exemplo: joao.da.silva. "
        "PIN inicial: últimos 4 dígitos do CPF. Esse perfil acessa somente "
        "visitantes."
    ),
    "rotulo_membro_selectbox": "Recepcionista",
    "rotulo_credencial": "PIN de 4 digitos",
    "credencial_help_novo": None,
    "credencial_max_chars": 4,
    "colunas_tabela": [
        "id_cadastro", "nome", "usuario", "telefone", "email", "situacao", "automatico",
    ],
    "expander_cadastrar": "Cadastrar usuario da recepção",
    "submit_cadastrar": "Salvar recepção",
    "sucesso_cadastrar": "Usuário da Recepção cadastrado.",
    "rotulo_editar_select": "Editar usuario da recepção",
    "rotulo_nova_credencial": "Novo PIN de 4 digitos",
    "submit_editar": "Atualizar recepção",
    "sucesso_editar": "Usuário da Recepção atualizado.",
    "botao_inativar": "Inativar usuario da recepção",
    "sucesso_inativar": "Usuário da Recepção inativado.",
    "vazio": "Nenhum usuário da Recepção cadastrado.",
    "listar": listar_recepcao_usuarios,
    "salvar": salvar_recepcao_usuario,
    "inativar": inativar_recepcao_usuario,
}


def _render_secao_acesso_restrito(slug, op_membros, df_membros, config, divisor=True):
    """Renderiza uma secao de acesso restrito (cadastrar/editar/inativar),
    parametrizada por perfil (pastor auxiliar, secretario geral, recepcao).
    As tres secoes eram praticamente identicas; aqui o texto e o
    comportamento visivel de cada uma sao preservados via `config`."""
    campo_id = config["campo_id"]

    if divisor:
        st.divider()
    st.markdown(f"### {config['titulo']}")
    st.caption(config["descricao"])

    try:
        registros = config["listar"](slug)
    except Exception:
        LOGGER.exception("Nao foi possivel carregar %s.", config["titulo"].lower())
        registros = None
        st.error(f"Não foi possível carregar {config['titulo'].lower()}.")

    with st.expander(config["expander_cadastrar"], expanded=False):
        with st.form(f"form_{campo_id}_novo"):
            id_cadastro = None
            nome = ""
            telefone = ""
            if not op_membros:
                st.warning("Não há membros ativos disponíveis no cadastro.")
            else:
                membro_label = st.selectbox(
                    config["rotulo_membro_selectbox"],
                    list(op_membros.keys()),
                    help="A lista traz somente membros ativos cadastrados.",
                    key=f"{campo_id}_membro",
                )
                id_cadastro = op_membros[membro_label]
                row_membro = df_membros[
                    df_membros["id_cadastro"].astype(int) == int(id_cadastro)
                ].iloc[0]
                c1, c2 = st.columns(2)
                c1.text_input(
                    "Nome", value=row_membro.get("nome", ""), disabled=True,
                    key=f"{campo_id}_nome_ro",
                )
                c2.text_input(
                    "Telefone", value=row_membro.get("telefone", ""), disabled=True,
                    key=f"{campo_id}_tel_ro",
                )
                nome = row_membro.get("nome", "")
                telefone = row_membro.get("telefone", "")
            c3, c4 = st.columns(2)
            usuario = c3.text_input("Usuário", key=f"{campo_id}_usuario_novo")
            senha = c4.text_input(
                config["rotulo_credencial"],
                type="password",
                help=config["credencial_help_novo"],
                max_chars=config["credencial_max_chars"],
                key=f"{campo_id}_senha_novo",
            )
            email = st.text_input(
                "E-mail", help="Opcional.", key=f"{campo_id}_email_novo"
            )
            observacoes = st.text_area("Observações", key=f"{campo_id}_obs_novo")
            if st.form_submit_button(config["submit_cadastrar"], type="primary"):
                try:
                    if not id_cadastro:
                        st.error("Selecione um membro para criar o acesso.")
                    else:
                        config["salvar"](
                            slug,
                            nome,
                            usuario,
                            senha,
                            id_cadastro=id_cadastro,
                            telefone=telefone,
                            email=email,
                            situacao="Ativo",
                            observacoes=observacoes,
                        )
                        st.toast(config["sucesso_cadastrar"])
                        st.rerun()
                except Exception as exc:
                    logging.exception("minha_conta._render_secao_acesso_restrito: erro tratado")
                    st.error(str(exc))

    if registros is not None and not registros.empty:
        st.dataframe(
            registros[config["colunas_tabela"]],
            use_container_width=True,
            hide_index=True,
        )
        opcoes = {
            f'{int(row[campo_id])} - {row["nome"]} - {row["usuario"]}': row
            for _, row in registros.iterrows()
        }
        selecionado = st.selectbox(
            config["rotulo_editar_select"],
            ["Selecione"] + list(opcoes.keys()),
            key=f"{campo_id}_sel_editar",
        )
        if selecionado != "Selecione":
            row = opcoes[selecionado]
            id_registro = int(row[campo_id])
            with st.form(f"form_editar_{campo_id}_{id_registro}"):
                c1, c2 = st.columns(2)
                nome = c1.text_input("Nome", value=row["nome"])
                usuario = c2.text_input("Usuário", value=row["usuario"])
                c3, c4 = st.columns(2)
                nova_senha = c3.text_input(
                    config["rotulo_nova_credencial"],
                    type="password",
                    max_chars=config["credencial_max_chars"],
                    help=(
                        "Deixe em branco para manter a senha atual. "
                        + (config["credencial_help_novo"] or "")
                    ).strip(),
                )
                situacao = c4.selectbox(
                    "Situação",
                    ["Ativo", "Inativo"],
                    index=0 if row.get("situacao") == "Ativo" else 1,
                    key=f"{campo_id}_situacao_{id_registro}",
                )
                telefone = st.text_input("Telefone", value=row.get("telefone", ""))
                email = st.text_input("E-mail", value=row.get("email", ""))
                observacoes = st.text_area(
                    "Observações", value=row.get("observacoes", "")
                )
                if st.form_submit_button(config["submit_editar"], type="primary"):
                    try:
                        if nova_senha:
                            # Troca a senha e libera o bloqueio por tentativas erradas;
                            # sem isso a senha nova so funcionava depois de 15 minutos.
                            redefinir_senha_acesso_usuario(
                                slug, config["tipo_login"], id_registro, nova_senha
                            )
                        config["salvar"](
                            slug,
                            nome,
                            usuario,
                            "",
                            id_cadastro=row.get("id_cadastro"),
                            telefone=telefone,
                            email=email,
                            situacao=situacao,
                            observacoes=observacoes,
                            **{campo_id: id_registro},
                        )
                        st.toast(config["sucesso_editar"])
                        st.rerun()
                    except Exception as exc:
                        logging.exception("minha_conta._render_secao_acesso_restrito: erro tratado")
                        st.error(str(exc))
            if st.button(config["botao_inativar"], key=f"{campo_id}_inativar_{id_registro}"):
                config["inativar"](slug, id_registro)
                st.toast(config["sucesso_inativar"])
                st.rerun()
    elif registros is not None:
        st.info(config["vazio"])


def _data_ou_none(iso):
    return datetime.date.fromisoformat(iso) if iso else None


def _status_acesso_pastoral(acesso):
    inicio, fim = formatar_data(acesso["inicio"]), formatar_data(acesso["fim"])
    if acesso["situacao"] == "vigente":
        ate = f"até {fim}" if acesso["fim"] else "sem data para terminar"
        st.success(f"Acompanhamento Pastoral liberado para este usuário, {ate}.")
    elif acesso["situacao"] == "agendado":
        ate = f" e vai até {fim}" if acesso["fim"] else ""
        st.info(f"O acesso ao Acompanhamento Pastoral começa em {inicio}{ate}.")
    elif acesso["situacao"] == "encerrado":
        st.warning(f"O acesso ao Acompanhamento Pastoral terminou em {fim}.")
    elif acesso["situacao"] == "sem_senha":
        st.warning(
            "O Acompanhamento Pastoral está marcado, mas este usuário ainda não tem senha "
            "pastoral. Defina a senha abaixo para o acesso funcionar."
        )


def _render_controle_acessos(slug):
    st.divider()
    st.markdown("### Controle de acessos")
    st.caption(
        "Ative, inative ou bloqueie usuários operacionais e libere módulos extras "
        "sem conceder acesso a áreas sensíveis como Backup, Tesoureiros e Minha Conta."
    )
    try:
        acessos = listar_acessos_usuarios(slug)
    except Exception:
        LOGGER.exception("Nao foi possivel carregar controle de acessos.")
        st.error("Não foi possível carregar o controle de acessos.")
        return

    if acessos.empty:
        st.info("Nenhum usuário operacional cadastrado.")
        return

    st.dataframe(
        acessos[["tipo", "nome", "usuario", "situacao"]],
        use_container_width=True,
        hide_index=True,
    )
    opcoes = {
        f'{row["tipo"]} - {row["nome"]} ({row["usuario"]})': row
        for _, row in acessos.iterrows()
    }
    selecionado = st.selectbox("Usuário para configurar", list(opcoes.keys()))
    row = opcoes[selecionado]
    tipo_login = row["tipo_login"]
    id_usuario = int(row["id_usuario"])
    permissoes_atuais = obter_permissoes_usuario(slug, tipo_login, id_usuario)
    acesso_pastoral = obter_acesso_pastoral(slug, tipo_login, id_usuario)

    if st.session_state.pop("controle_acesso_salvo", False):
        st.success("Controle de acesso atualizado.")
    _status_acesso_pastoral(acesso_pastoral)
    # Muda a cada gravacao para esvaziar os campos de senha.
    versao = st.session_state.setdefault("controle_acesso_versao", 0)
    sufixo = f"{tipo_login}_{id_usuario}_{versao}"

    with st.form(f"form_controle_acesso_{tipo_login}_{id_usuario}"):
        situacao_atual = row.get("situacao") if row.get("situacao") in SITUACOES_ACESSO else "Ativo"
        situacao = st.selectbox(
            "Situação do acesso",
            SITUACOES_ACESSO,
            index=SITUACOES_ACESSO.index(situacao_atual),
        )
        modulos = st.multiselect(
            "Módulos extras liberados",
            list(MODULOS_LIBERAVEIS.keys()),
            default=[m for m in permissoes_atuais if m in MODULOS_LIBERAVEIS],
            format_func=lambda chave: MODULOS_LIBERAVEIS.get(chave, chave),
            help="Permissões padrão do perfil continuam ativas. Aqui você adiciona apenas liberações extras.",
        )
        st.markdown("**Acompanhamento Pastoral: período e senha**")
        st.caption(
            "Preencha só se marcou o Acompanhamento Pastoral acima. Ele mostra contribuições "
            "individuais dos membros, por isso cada usuário tem a própria senha. "
            "Sem datas, o acesso vale até você desmarcar."
        )
        c1, c2 = st.columns(2)
        inicio = c1.date_input(
            "Liberar de", value=_data_ou_none(acesso_pastoral["inicio"]),
            format="DD/MM/YYYY", key=f"pastoral_inicio_{sufixo}",
        )
        fim = c2.date_input(
            "Até (inclusive)", value=_data_ou_none(acesso_pastoral["fim"]),
            format="DD/MM/YYYY", key=f"pastoral_fim_{sufixo}",
        )
        c3, c4 = st.columns(2)
        senha_pastoral = c3.text_input(
            "Senha pastoral deste usuário", type="password", key=f"pastoral_senha_{sufixo}",
            help="Mínimo de 15 caracteres. Deixe em branco para manter a atual.",
        )
        confirma_pastoral = c4.text_input(
            "Confirmar senha pastoral deste usuário", type="password",
            key=f"pastoral_confirma_{sufixo}",
        )
        senha_igreja = st.text_input(
            "Senha principal da igreja", type="password", key=f"pastoral_igreja_{sufixo}",
            help="Necessária só para definir ou trocar a senha pastoral do usuário.",
        )
        if st.form_submit_button("Salvar controle de acesso", type="primary"):
            try:
                # O pastor auxiliar ja tem o Dashboard no perfil padrao.
                if (
                    "acompanhamento_pastoral" in modulos
                    and "dashboard" not in modulos
                    and tipo_login != "pastor_auxiliar"
                ):
                    raise ValueError(
                        "O Acompanhamento Pastoral é uma aba do Dashboard. "
                        "Libere também o módulo Dashboard para este usuário."
                    )
                if "acompanhamento_pastoral" in modulos:
                    if senha_pastoral != confirma_pastoral:
                        raise ValueError("A senha pastoral e a confirmação não coincidem.")
                    # Quem ja estava marcado sem senha pode ser bloqueado ou editado sem
                    # definir uma: a aba segue fechada para ele ate a senha existir.
                    pendente = acesso_pastoral["situacao"] == "sem_senha"
                    if senha_pastoral or inicio or fim or not pendente:
                        salvar_acesso_pastoral(
                            slug, tipo_login, id_usuario, inicio, fim, senha_pastoral, senha_igreja,
                        )
                elif senha_pastoral:
                    raise ValueError(
                        "Para definir a senha pastoral, marque também o Acompanhamento "
                        "Pastoral em Módulos extras liberados."
                    )
                atualizar_situacao_acesso_usuario(slug, tipo_login, id_usuario, situacao)
                salvar_permissoes_usuario(slug, tipo_login, id_usuario, modulos)
                st.session_state["controle_acesso_salvo"] = True
                st.session_state["controle_acesso_versao"] = versao + 1
                st.rerun()
            except Exception as exc:
                logging.exception("minha_conta._render_controle_acessos: erro tratado")
                st.error(str(exc))

    with st.expander("Redefinir senha ou PIN deste usuário", expanded=False):
        st.warning(
            "Esta ação não mostra a senha antiga. Ela substitui a credencial atual "
            "por uma temporária. Entregue a nova credencial somente ao próprio usuário."
        )
        confirmar_reset = st.checkbox(
            "Confirmo que validei a identidade do usuário antes de redefinir o acesso",
            key=f"confirmar_reset_{tipo_login}_{id_usuario}",
        )
        if st.button(
            "Gerar credencial temporária",
            type="primary",
            disabled=not confirmar_reset,
            key=f"btn_reset_senha_{tipo_login}_{id_usuario}",
        ):
            try:
                credencial_temporaria = gerar_credencial_temporaria_acesso(tipo_login)
                redefinir_senha_acesso_usuario(
                    slug, tipo_login, id_usuario, credencial_temporaria
                )
            except Exception as exc:
                LOGGER.exception("Nao foi possivel redefinir a credencial do usuario.")
                st.error(str(exc))
            else:
                st.success("Credencial temporária gerada. Copie agora; ela não será exibida novamente.")
                st.code(credencial_temporaria)
                st.caption(
                    "Oriente o usuário a entrar com esta credencial e alterar a senha "
                    "assim que acessar o sistema."
                )


def _formatar_cnpj(cnpj):
    d = limpar_documento(cnpj)
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return str(cnpj or "").strip()


def _render_cadastro_institucional(slug):
    """CNPJ, endereco, contatos e responsavel legal da igreja. Usados no termo
    de consentimento da biometria facial e em outros documentos."""
    st.markdown("**Dados institucionais**")
    st.caption(
        "Usados no termo de consentimento da biometria facial: identificação da igreja, "
        "responsável pela instituição e canal de atendimento LGPD."
    )
    try:
        atual = obter_cadastro_igreja(slug)
        opcoes, _ = _membros_opcoes(slug)
    except Exception:
        LOGGER.exception("Nao foi possivel carregar o cadastro institucional da igreja.")
        st.error("Não foi possível carregar os dados institucionais. Tente novamente.")
        return

    nenhum = "— selecione o membro —"
    rotulos = [nenhum] + list(opcoes)
    id_atual = str(atual.get("responsavel_legal_id") or "")
    idx = next((i for i, r in enumerate(rotulos) if r != nenhum and str(opcoes[r]) == id_atual), 0)
    if id_atual and idx == 0 and atual.get("responsavel_legal_nome"):
        st.warning(
            f"O responsável legal salvo ({atual['responsavel_legal_nome']}) não está mais ativo "
            "como membro. Selecione outro."
        )

    with st.form("form_cadastro_institucional"):
        c1, c2 = st.columns(2)
        cnpj = c1.text_input("CNPJ", value=atual.get("igreja_cnpj", ""), max_chars=18)
        telefone = c2.text_input("Telefone", value=atual.get("igreja_telefone", ""), max_chars=20)
        endereco = st.text_input(
            "Endereço", value=atual.get("igreja_endereco", ""), max_chars=200,
            placeholder="Rua, número, bairro, cidade - UF, CEP",
        )
        email = st.text_input("E-mail de contato (canal LGPD)", value=atual.get("igreja_email", ""),
                              max_chars=120)
        r1, r2 = st.columns(2)
        responsavel = r1.selectbox("Responsável legal", rotulos, index=idx,
                                   help="O nome vem da ficha do membro em Membros.")
        cargo = r2.text_input(
            "Cargo do responsável legal", value=atual.get("responsavel_legal_cargo", ""),
            max_chars=60, placeholder="Ex.: Pastor presidente",
            help="Se ficar em branco, usa a função da ficha do membro.",
        )
        if st.form_submit_button("Salvar dados institucionais"):
            if cnpj.strip() and not validar_cnpj(cnpj):
                st.error("CNPJ inválido.")
            elif email.strip() and "@" not in email:
                st.error("E-mail inválido.")
            else:
                try:
                    salvar_cadastro_igreja(slug, {
                        "igreja_cnpj": _formatar_cnpj(cnpj),
                        "igreja_endereco": endereco,
                        "igreja_telefone": telefone,
                        "igreja_email": email,
                        "responsavel_legal_id": "" if responsavel == nenhum else str(opcoes[responsavel]),
                        "responsavel_legal_cargo": cargo,
                    })
                except Exception:
                    LOGGER.exception("Nao foi possivel salvar o cadastro institucional.")
                    st.error("Não foi possível salvar. Tente novamente.")
                else:
                    st.toast("Dados institucionais salvos!")
                    st.rerun()


def render():
    cabecalho_modulo("Minha Conta")

    slug = slug_da_sessao()
    igreja = st.session_state.get("igreja", {})

    if not isinstance(igreja, dict) or not igreja or not slug:
        st.error("Sessão inválida. Faça login novamente.")
        return

    abas = st.tabs([
        "🏛️ Igreja", "💠 Contribuições", "⚙️ Configurações",
        "🧾 Despesas", "👥 Usuários e acessos", "🔒 Senhas",
    ])
    secoes = [
        lambda: _aba_igreja(slug, igreja),
        lambda: _aba_contribuicoes(slug),
        lambda: _aba_configuracoes(slug),
        lambda: _aba_despesas(slug),
        lambda: _aba_acessos(slug),
        lambda: _aba_senhas(slug),
    ]
    for aba, secao in zip(abas, secoes):
        with aba:
            secao()


def _aba_igreja(slug, igreja):
    st.markdown("### Dados da igreja")

    col1, col2 = st.columns(2)
    with col1:
        st.text_input("Nome da igreja", value=igreja.get("nome", ""), disabled=True)
        st.text_input("Identificador (slug)", value=igreja.get("slug", ""), disabled=True)
    with col2:
        st.text_input("E-mail do admin", value=igreja.get("email_admin", ""), disabled=True)

        plano = igreja.get("plano", "basico")
        p_info = obter_plano(plano)
        st.text_input(
            "Plano atual",
            value=f"{p_info['nome']} - {p_info.get('preco', '')}",
            disabled=True,
        )

    st.caption(
        "Para alterar nome, e-mail ou plano, entre em contato com o administrador do sistema."
    )

    _render_cadastro_institucional(slug)


def _aba_contribuicoes(slug):
    st.markdown("### Contribuições online")
    from modules import contribuicao_online
    contribuicao_online.render_config_pix(slug)


def _aba_configuracoes(slug):
    st.markdown("### Configurações da igreja")
    st.caption("Personalize critérios usados nos relatórios, dashboard e comprovantes.")

    try:
        dias_atual = _config_dias(slug)
        assinatura_atual = obter_config_igreja(
            slug, "nome_assinatura_comprovante", "Responsavel"
        )
        reserva_atual = _numero_config(
            obter_config_igreja(slug, "reserva_financeira_disponivel", "0")
        )
        meta_reserva_atual = int(_numero_config(
            obter_config_igreja(slug, "meta_reserva_meses", "3"), 3
        ))
        mensagem_ebd_atual = obter_config_igreja(
            slug, "mensagem_whatsapp_escala_ebd", MENSAGEM_ESCALA_EBD_PADRAO
        )
        codigo_cadastro_atual = obter_config_igreja(
            slug, "codigo_atualizacao_cadastral", ""
        )
        nome_pastor_oracao_atual = obter_config_igreja(
            slug, "nome_pastor_oracao", "Pastor"
        )
        whatsapp_pastor_oracao_atual = obter_config_igreja(
            slug, "whatsapp_pastor_oracao", ""
        )
        mensagem_oracao_atual = obter_config_igreja(
            slug,
            "mensagem_whatsapp_pedido_oracao",
            """Paz do Senhor!

Novo pedido recebido pelo FielMordomo.

Congregacao: {congregacao}
Membro: {nome}
Tipo: {tipo}
Motivo: {motivo}
Privacidade: {privacidade}
Solicitou visita: {visita}
Horario da visita: {horario}

Pedido:
{pedido}
""",
        )
    except Exception:
        LOGGER.exception("Nao foi possivel carregar as configuracoes da igreja.")
        st.error("Não foi possível carregar as configurações. Tente novamente.")
        return

    idx_atual = OPCOES_DIAS.index(dias_atual)

    with st.form("form_config_igreja"):
        st.markdown("**Dizimista ativo**")
        st.caption(
            "Um membro e considerado dizimista ativo se contribuiu com dízimo "
            "nos últimos N dias."
        )

        dias_novo = st.selectbox(
            "Dias para considerar dizimista ativo",
            OPCOES_DIAS,
            index=idx_atual,
            format_func=lambda x: f"{x} dias" + (
                "  (mensal)" if x == 30 else
                "  (bimestral)" if x == 60 else
                "  (trimestral)" if x == 90 else
                "  (quadrimestral)"
            ),
            help="Padrão do sistema: 30 dias.",
        )

        assinatura_nova = st.text_input(
            "Nome da assinatura nos comprovantes",
            value=str(assinatura_atual or "Responsavel"),
            max_chars=100,
            help="Exemplo: Pr. Joao Silva ou Tesoureiro Responsável.",
        )

        st.markdown("**Saúde financeira**")
        st.caption(
            "Informe a reserva financeira separada para emergências e a meta de cobertura. "
            "Esses valores alimentam o painel de saúde financeira."
        )
        reserva_nova = st.text_input(
            "Reserva financeira disponível",
            value=f"{reserva_atual:.2f}".replace(".", ","),
            help="Informe apenas recursos realmente disponíveis como reserva.",
        )
        opcoes_meta = list(range(1, 13))
        meta_reserva_nova = st.selectbox(
            "Meta de cobertura da reserva",
            opcoes_meta,
            index=opcoes_meta.index(meta_reserva_atual) if meta_reserva_atual in opcoes_meta else 2,
            format_func=lambda meses: f"{meses} mes(es)",
        )

        st.markdown("**Mensagem da escala da Escola Bíblica**")
        st.caption(
            "Use as variáveis {nome}, {data}, {classe}, {funcao} e {tema}. "
            "Elas serão preenchidas automaticamente ao gerar o aviso pelo WhatsApp."
        )
        mensagem_ebd_nova = st.text_area(
            "Modelo da mensagem WhatsApp para professores da Escola Bíblica",
            value=str(mensagem_ebd_atual or MENSAGEM_ESCALA_EBD_PADRAO),
            height=180,
        )

        st.markdown("**Atualização cadastral pública**")
        st.caption(
            "Código divulgado internamente para membros atualizarem ou enviarem "
            "pré-cadastro pela página institucional."
        )
        codigo_cadastro_novo = st.text_input(
            "Código de atualização cadastral",
            value=str(codigo_cadastro_atual or ""),
            max_chars=30,
            help="Exemplo: AD2026 ou MEMBROS2026.",
        )

        st.markdown("**Pedidos de oração e visita pastoral**")
        st.caption(
            "Configure o contato pastoral que recebera notificações. "
            "Pastores auxiliares ativos com telefone cadastrado também serão notificados."
        )
        p1, p2 = st.columns(2)
        nome_pastor_oracao_novo = p1.text_input(
            "Nome do pastor responsável",
            value=str(nome_pastor_oracao_atual or "Pastor"),
            max_chars=100,
        )
        whatsapp_pastor_oracao_novo = p2.text_input(
            "WhatsApp do pastor para pedidos de oração",
            value=str(whatsapp_pastor_oracao_atual or ""),
            placeholder="Ex.: 62999999999",
            max_chars=20,
        )
        st.caption(
            "Use as variáveis {congregacao}, {nome}, {tipo}, {motivo}, "
            "{privacidade}, {confidencial}, {visita}, {horario} e {pedido}."
        )
        mensagem_oracao_nova = st.text_area(
            "Modelo da mensagem WhatsApp para pedidos de oração",
            value=str(mensagem_oracao_atual or ""),
            height=180,
        )

        if st.form_submit_button("Salvar configurações", type="primary"):
            assinatura_nova = assinatura_nova.strip()
            reserva_numero = _numero_config(reserva_nova, -1)
            if not assinatura_nova:
                st.error("Informe o nome da assinatura dos comprovantes.")
            elif reserva_numero < 0:
                st.error("Informe uma reserva financeira válida.")
            else:
                try:
                    salvar_config_igreja(slug, "dias_dizimista_ativo", str(dias_novo))
                    salvar_config_igreja(
                        slug, "nome_assinatura_comprovante", assinatura_nova
                    )
                    salvar_config_igreja(
                        slug, "reserva_financeira_disponivel", f"{reserva_numero:.2f}"
                    )
                    salvar_config_igreja(
                        slug, "meta_reserva_meses", str(meta_reserva_nova)
                    )
                    salvar_config_igreja(
                        slug, "mensagem_whatsapp_escala_ebd", mensagem_ebd_nova.strip()
                    )
                    salvar_config_igreja(
                        slug, "codigo_atualizacao_cadastral", codigo_cadastro_novo.strip()
                    )
                    salvar_config_igreja(
                        slug, "nome_pastor_oracao", nome_pastor_oracao_novo.strip()
                    )
                    salvar_config_igreja(
                        slug, "whatsapp_pastor_oracao", whatsapp_pastor_oracao_novo.strip()
                    )
                    salvar_config_igreja(
                        slug, "mensagem_whatsapp_pedido_oracao", mensagem_oracao_nova.strip()
                    )
                except Exception:
                    LOGGER.exception("Nao foi possivel salvar as configuracoes da igreja.")
                    st.error("Não foi possível salvar as configurações. Tente novamente.")
                else:
                    st.toast("Configurações salvas!")
                    st.rerun()


def _aba_despesas(slug):
    st.markdown("### Subcategorias de despesas")
    st.caption(
        "Cadastre as classificações usadas nos lançamentos de saída. "
        "Essa lista pertence a esta igreja e aparece no módulo Lançamentos."
    )

    try:
        subcategorias = listar_subcategorias_despesa(slug)
    except Exception:
        LOGGER.exception("Nao foi possivel carregar as subcategorias de despesa.")
        subcategorias = []
        st.error("Não foi possível carregar as subcategorias.")

    if subcategorias:
        st.dataframe(
            [{"Subcategoria": nome} for nome in subcategorias],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Nenhuma subcategoria cadastrada.")

    with st.form("form_adicionar_subcategoria", clear_on_submit=True):
        nova_subcategoria = st.text_input(
            "Nova subcategoria",
            max_chars=80,
            placeholder="Exemplo: Agua, Energia, Missões, Manutenção...",
        )
        if st.form_submit_button("Adicionar subcategoria", type="primary"):
            nome = nova_subcategoria.strip()
            if not nome:
                st.error("Informe o nome da subcategoria.")
            else:
                try:
                    adicionada = adicionar_subcategoria_despesa(nome, slug)
                except Exception:
                    LOGGER.exception("Nao foi possivel adicionar a subcategoria.")
                    st.error("Não foi possível adicionar a subcategoria.")
                else:
                    if adicionada:
                        st.toast("Subcategoria adicionada!")
                        st.rerun()
                    else:
                        st.warning("Essa subcategoria já existe ou e inválida.")

    if subcategorias:
        with st.form("form_excluir_subcategoria"):
            remover_subcategoria = st.selectbox(
                "Subcategoria para excluir",
                subcategorias,
                help=(
                    "A exclusão remove a opção da lista. Lançamentos antigos "
                    "continuam preservando o texto já salvo."
                ),
            )
            confirmar_remocao = st.checkbox(
                "Confirmo que desejo remover esta subcategoria da lista"
            )
            if st.form_submit_button("Excluir subcategoria"):
                if not confirmar_remocao:
                    st.error("Confirme a exclusão antes de continuar.")
                else:
                    try:
                        excluir_subcategoria_despesa(remover_subcategoria, slug)
                    except Exception:
                        LOGGER.exception("Nao foi possivel excluir a subcategoria.")
                        st.error("Não foi possível excluir a subcategoria.")
                    else:
                        st.toast("Subcategoria excluída.")
                        st.rerun()


def _aba_acessos(slug):
    try:
        op_membros, df_membros = _membros_opcoes(slug)
    except Exception:
        LOGGER.exception("Nao foi possivel carregar os membros ativos.")
        op_membros, df_membros = {}, None
        st.error("Não foi possível carregar os membros ativos.")

    _render_secao_acesso_restrito(slug, op_membros, df_membros, CONFIG_PASTOR_AUXILIAR, divisor=False)
    _render_secao_acesso_restrito(slug, op_membros, df_membros, CONFIG_SECRETARIO_GERAL)
    _render_secao_acesso_restrito(slug, op_membros, df_membros, CONFIG_RECEPCAO)

    _render_controle_acessos(slug)


def _aba_senhas(slug):
    st.markdown("### Senha do acompanhamento pastoral")
    st.caption(
        "Esta é a senha do pastor, usada no login da igreja para abrir os dados individuais "
        "de contribuição. Ela deve ser diferente da senha principal. Os demais usuários têm "
        "senha própria, definida em Usuários e acessos → Controle de acessos."
    )
    try:
        pastoral_configurada = senha_pastoral_configurada(slug)
    except Exception:
        LOGGER.exception("Nao foi possivel consultar a senha pastoral.")
        pastoral_configurada = False
        st.error("Não foi possível verificar a configuração da senha pastoral.")
    else:
        if pastoral_configurada:
            st.success("Senha pastoral cadastrada. Use o formulário para substitui-la.")
        else:
            st.warning("Cadastre uma senha pastoral para liberar o acompanhamento pastoral.")

    with st.form("form_senha_pastoral", clear_on_submit=True):
        senha_principal = st.text_input(
            "Senha principal da igreja",
            type="password",
            key="senha_principal_para_pastoral",
        )
        nova_senha_pastoral = st.text_input(
            "Nova senha pastoral",
            type="password",
            key="nova_senha_pastoral",
        )
        confirma_senha_pastoral = st.text_input(
            "Confirmar senha pastoral",
            type="password",
            key="confirma_senha_pastoral",
        )
        if st.form_submit_button(
            "Salvar senha pastoral" if not pastoral_configurada else "Alterar senha pastoral",
            type="primary",
        ):
            erros = []
            if not senha_principal:
                erros.append("Informe a senha principal da igreja.")
            erros.extend(validar_nova_senha(nova_senha_pastoral))
            if nova_senha_pastoral != confirma_senha_pastoral:
                erros.append("Senha pastoral e confirmacao nao coincidem.")

            if erros:
                for erro in dict.fromkeys(erros):
                    st.error(erro)
            else:
                try:
                    alterada = definir_senha_pastoral(
                        slug, senha_principal, nova_senha_pastoral
                    )
                except ValueError as ex:
                    st.error(str(ex))
                except Exception:
                    LOGGER.exception("Nao foi possivel salvar a senha pastoral.")
                    st.error("Não foi possível salvar a senha pastoral. Tente novamente.")
                else:
                    if alterada:
                        st.success("Senha pastoral salva com sucesso.")
                        st.rerun()
                    else:
                        st.error("Senha principal incorreta.")

    st.divider()
    st.markdown("### Alterar senha principal")
    st.caption(
        "Use uma senha longa e exclusiva. A nova senha deve possuir entre "
        "15 e 128 caracteres."
    )

    with st.form("form_trocar_senha", clear_on_submit=True):
        senha_atual = st.text_input("Senha atual", type="password")
        nova_senha = st.text_input("Nova senha", type="password")
        confirma = st.text_input("Confirmar nova senha", type="password")

        if st.form_submit_button("Alterar senha", type="primary"):
            erros = []
            if not senha_atual:
                erros.append("Informe a senha atual.")
            erros.extend(validar_nova_senha(nova_senha))
            if nova_senha != confirma:
                erros.append("Nova senha e confirmacao nao coincidem.")

            if erros:
                for erro in dict.fromkeys(erros):
                    st.error(erro)
            else:
                try:
                    alterada = igreja_alterar_senha(slug, senha_atual, nova_senha)
                except Exception:
                    LOGGER.exception("Nao foi possivel alterar a senha da igreja.")
                    st.error("Não foi possível alterar a senha. Tente novamente.")
                else:
                    if alterada:
                        _encerrar_sessao()
                        st.success("Senha alterada. Entre novamente com a nova senha.")
                        st.rerun()
                    else:
                        st.error("Senha atual incorreta.")
