import base64
import io
import logging
import datetime
import html
import sqlite3
import unicodedata

import streamlit as st
import pandas as pd
from PIL import Image

from data.models import Cadastro, limpar_documento
from data.repository import (
    carregar_cadastros, inserir_cadastro, atualizar_cadastro,
    excluir_cadastro, cadastro_em_uso, cpf_existe, LimiteMembrosExcedido,
    aprovar_pre_cadastro_membro, atualizar_status_pre_cadastro,
    listar_pre_cadastros_membros, obter_logo_igreja,
    consentimento_ativo, registrar_consentimento, revogar_consentimento,
    VERSAO_TERMO_BIOMETRIA, dados_igreja_termo, pendencias_dados_igreja_termo,
    termo_biometria_markdown, termo_biometria_pdf,
)
from utils.helpers import confirmar_exclusao, slug_da_sessao, solicitar_autorizacao
from utils.planos import obter_plano, pode_cadastrar_membro, proximo_plano
from utils.helpers import cabecalho_modulo


FUNCOES = [
    "Membro", "Congregado", "Auxiliar", "Pastor", "Diacono", "Diaconisa",
    "Presbitero", "Evangelista", "Cooperadora", "Dirigente",
    "Secretario", "Tesoureiro", "Professor", "Lider", "Missionário (a)", "",
]

SEXO_OPC = ["Masculino", "Feminino", ""]
TIPOS_CADASTRO = ["Membro", "Fornecedor"]

# Perfis de login (st.session_state["modo"]) que podem criar, editar e excluir
# cadastros. Sao os perfis que ja tem "Membros" no menu padrao em app.py
# (PAGINAS_IGREJA, PAGINAS_TESOUREIRO e PAGINAS_SECRETARIO_GERAL), mais o
# super admin. Os demais perfis (ex.: Pastor Auxiliar) so chegam aqui quando
# o gestor libera "Membros" no Controle de acessos, e entram somente para
# consulta.
PERFIS_QUE_EDITAM_CADASTROS = {"admin", "igreja", "tesoureiro", "secretario_geral"}


def _pode_editar_cadastros():
    """True quando o perfil logado pode alterar cadastros de membros."""
    return st.session_state.get("modo", "") in PERFIS_QUE_EDITAM_CADASTROS

# ═══════════════════════════════════════════════════════════════════════
# Historico do membro - tipos de ocorrencia padronizados
# Formato: (codigo, rotulo, categoria)  -> categoria: Entrada | Saida | Normal
# ═══════════════════════════════════════════════════════════════════════
TIPOS_HISTORICO = [
    (1, "Conversão", "Entrada"),
    (2, "Batismo nas Águas", "Entrada"),
    (3, "Batismo com o Espírito Santo", "Normal"),
    (4, "Consagrado a Diácono", "Normal"),
    (5, "Consagrado a Presbítero", "Normal"),
    (6, "Consagrado a Evangelista", "Normal"),
    (7, "Consagrado a Pastor", "Normal"),
    (8, "Consagrado a Bispo", "Normal"),
    (9, "Ordenação Ministerial", "Normal"),
    (10, "Casamento", "Normal"),
    (11, "Dedicação de Filho(a)", "Normal"),
    (12, "Excluído por Disciplina", "Saída"),
    (13, "Reconciliado", "Entrada"),
    (14, "Falecimento", "Saída"),
    (15, "Desligamento a Pedido", "Saída"),
    (16, "Mudança de Função Ministerial", "Normal"),
    (17, "Separado para Auxiliar na Obra", "Normal"),
    (18, "Separado para Obreiro", "Normal"),
    (19, "Licenciado Ministerialmente", "Normal"),
    (20, "Afastado Temporariamente", "Saída"),
    (21, "Retorno de Afastamento", "Entrada"),
    (30, "Transferência Recebida de Outra Igreja", "Entrada"),
    (31, "Transferências entre Congregações", "Normal"),
    (32, "Transferência Enviada para Outra Igreja", "Saída"),
    (99, "Outro (especificar na observação)", "Normal"),
]

CATEGORIA_COR = {
    "Entrada": "#10B981",
    "Saída": "#EF4444",
    "Normal": "#3B82F6",
}


# ═══════════════════════════════════════════════════════════════════════
# Helpers de formatacao
# ═══════════════════════════════════════════════════════════════════════

def _rotulo_tipo_cadastro(tipo):
    return "Fornecedor (empresa)" if tipo == "Fornecedor" else tipo


def _formatar_cpf(cpf):
    digits = "".join(c for c in cpf if c.isdigit())
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return cpf


def _formatar_cnpj(cnpj):
    digits = "".join(c for c in cnpj if c.isdigit())
    if len(digits) == 14:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    return cnpj


def _formatar_doc(doc, tipo):
    if tipo == "Fornecedor":
        return _formatar_cnpj(doc)
    return _formatar_cpf(doc)


def _formatar_cep(cep):
    digits = "".join(c for c in cep if c.isdigit())
    if len(digits) == 8:
        return f"{digits[:5]}-{digits[5:]}"
    return cep


FOTO_TIPOS_AUTORIZADOS = {"image/jpeg": "JPEG", "image/png": "PNG"}
FOTO_TAMANHO_MAXIMO = 8 * 1024 * 1024
FOTO_LARGURA, FOTO_ALTURA = 300, 400


def _recortar_foto_3x4(dados_brutos):
    """Recorta a imagem para a proporcao 3x4 e recomprime em JPEG pequeno,
    pronta para armazenar e imprimir."""
    imagem = Image.open(io.BytesIO(dados_brutos))
    imagem = imagem.convert("RGB")
    largura, altura = imagem.size
    proporcao_alvo = FOTO_LARGURA / FOTO_ALTURA
    if largura / altura > proporcao_alvo:
        nova_largura = int(altura * proporcao_alvo)
        offset = (largura - nova_largura) // 2
        imagem = imagem.crop((offset, 0, offset + nova_largura, altura))
    else:
        nova_altura = int(largura / proporcao_alvo)
        offset = (altura - nova_altura) // 2
        imagem = imagem.crop((0, offset, largura, offset + nova_altura))
    imagem = imagem.resize((FOTO_LARGURA, FOTO_ALTURA))
    buffer = io.BytesIO()
    imagem.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def _ler_upload_foto(arquivo):
    """Valida o arquivo de foto enviado e retorna a data URI (base64) pronta
    para salvar no cadastro, ja recortada em 3x4."""
    if arquivo.type not in FOTO_TIPOS_AUTORIZADOS:
        raise ValueError("Envie uma foto em JPG ou PNG.")
    dados = arquivo.getvalue()
    if not dados or len(dados) > FOTO_TAMANHO_MAXIMO:
        raise ValueError("A foto deve ter ate 8 MB.")
    try:
        recortada = _recortar_foto_3x4(dados)
    except Exception:
        logging.exception("cadastros._ler_upload_foto: erro tratado")
        raise ValueError("Nao foi possivel processar essa imagem. Tente outro arquivo.")
    b64 = base64.b64encode(recortada).decode()
    return f"data:image/jpeg;base64,{b64}"


def _foto_para_bytes(foto_data_uri):
    if not foto_data_uri or "," not in foto_data_uri:
        return None
    try:
        return base64.b64decode(foto_data_uri.split(",", 1)[1])
    except (ValueError, IndexError):
        logging.exception("cadastros._foto_para_bytes: erro tratado")
        return None


def _formatar_tel(tel):
    digits = "".join(c for c in tel if c.isdigit())
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]
    if len(digits) == 11:
        return f"({digits[:2]}) {digits[2]} {digits[3:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
    return tel


def _normalizar_texto_busca(texto):
    """Minusculo e sem acentos, para comparacao tolerante a acentuacao."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in texto if not unicodedata.combining(c)).strip().casefold()


def _formatar_data(data_str):
    try:
        return datetime.date.fromisoformat(data_str).strftime("%d/%m/%Y")
    except (ValueError, TypeError):
        logging.debug("cadastros._formatar_data: valor invalido ignorado")
        return data_str


def _cache_key(slug):
    return f"df_cad_{slug}"


def _get(slug):
    k = _cache_key(slug)
    if k not in st.session_state:
        st.session_state[k] = carregar_cadastros(slug)
    return st.session_state[k]


def _invalida(slug):
    st.session_state.pop(_cache_key(slug), None)


def _val(row, col):
    v = row.get(col, "") if isinstance(row, dict) else getattr(row, col, "")
    return "" if pd.isna(v) else str(v).strip()


def _congregacao_da_sessao(slug, igreja):
    if not isinstance(igreja, dict):
        igreja = {}
    return str(
        igreja.get("identificador")
        or igreja.get("slug")
        or slug
        or ""
    ).strip()


# ═══════════════════════════════════════════════════════════════════════
# Historico do membro: acesso ao banco (tabela historico_membros)
# ═══════════════════════════════════════════════════════════════════════

def _tenant_db_path(slug):
    """Import defensivo de _tenant_db (nome interno do repository).
    Isola o restante do modulo de uma eventual mudanca de assinatura."""
    from data.repository import _tenant_db
    return _tenant_db(slug)


def _garantir_tabela_historico(slug):
    """Cria a tabela historico_membros se ainda nao existir (auto-migracao).
    Cacheia por sessao para evitar checagem repetida a cada rerun."""
    flag = f"_hist_membro_tabela_ok_{slug}"
    if st.session_state.get(flag):
        return
    try:
        db_path = _tenant_db_path(slug)
        with sqlite3.connect(db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS historico_membros (
                    id_historico INTEGER PRIMARY KEY AUTOINCREMENT,
                    id_cadastro INTEGER NOT NULL,
                    data_ocorrencia TEXT NOT NULL,
                    codigo_tipo INTEGER,
                    ocorrencia TEXT NOT NULL,
                    categoria TEXT,
                    localidade TEXT,
                    observacao TEXT,
                    criado_em TEXT
                )
            """)
            conn.commit()
        st.session_state[flag] = True
    except sqlite3.Error:
        logging.exception("Erro ignorado silenciosamente")


def _listar_historico(slug, id_cadastro):
    """Retorna DataFrame com o historico do membro, mais recente primeiro."""
    _garantir_tabela_historico(slug)
    try:
        db_path = _tenant_db_path(slug)
        with sqlite3.connect(db_path) as conn:
            df = pd.read_sql_query(
                """SELECT id_historico, data_ocorrencia, codigo_tipo,
                          ocorrencia, categoria, localidade, observacao
                   FROM historico_membros
                   WHERE id_cadastro = ?
                   ORDER BY data_ocorrencia DESC, id_historico DESC""",
                conn,
                params=(int(id_cadastro),),
            )
        return df
    except (sqlite3.Error, pd.errors.DatabaseError, ValueError, TypeError):
        logging.exception("cadastros._listar_historico: erro tratado")
        return pd.DataFrame(columns=[
            "id_historico", "data_ocorrencia", "codigo_tipo",
            "ocorrencia", "categoria", "localidade", "observacao",
        ])


def _inserir_historico(slug, id_cadastro, data_ocorrencia, codigo_tipo,
                        ocorrencia, categoria, localidade, observacao):
    _garantir_tabela_historico(slug)
    db_path = _tenant_db_path(slug)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """INSERT INTO historico_membros
               (id_cadastro, data_ocorrencia, codigo_tipo, ocorrencia,
                categoria, localidade, observacao, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                int(id_cadastro),
                data_ocorrencia,
                codigo_tipo,
                ocorrencia,
                categoria,
                localidade,
                observacao,
                datetime.datetime.now().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()


def _excluir_historico(slug, id_historico):
    _garantir_tabela_historico(slug)
    db_path = _tenant_db_path(slug)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "DELETE FROM historico_membros WHERE id_historico = ?",
            (int(id_historico),),
        )
        conn.commit()


def _rotulo_tipo_historico(codigo, ocorrencia, categoria):
    return f"{codigo} - {ocorrencia} - {categoria}"


def _renderizar_historico_membro(slug, id_cadastro, congregacao_padrao, pode_editar=True):
    """Aba de historico do membro: registra e lista marcos e movimentacoes
    (conversao, batismo, consagracoes, transferencias, desligamentos, etc.).
    Com pode_editar=False, so lista (sem adicionar nem excluir)."""
    st.caption(
        "Registre os marcos e movimentações do membro na igreja: conversão, "
        "batismo, consagrações, transferências, desligamentos, etc."
    )

    if pode_editar:
        _form_nova_ocorrencia_historico(slug, id_cadastro, congregacao_padrao)

    st.divider()

    df_hist = _listar_historico(slug, id_cadastro)

    if df_hist.empty:
        st.info("Nenhuma ocorrência registrada ainda para este membro.")
        return

    _lista_historico(slug, df_hist, pode_editar)


def _form_nova_ocorrencia_historico(slug, id_cadastro, congregacao_padrao):
    with st.expander("➕ Adicionar ocorrência", expanded=False):
        opcoes_tipo = {
            _rotulo_tipo_historico(codigo, ocorrencia, categoria): (codigo, ocorrencia, categoria)
            for codigo, ocorrencia, categoria in TIPOS_HISTORICO
        }
        col_data, col_tipo = st.columns([1, 2])
        with col_data:
            data_hist = st.date_input(
                "Data",
                value=datetime.date.today(),
                format="DD/MM/YYYY",
                key=f"chist_data_{id_cadastro}",
            )
        with col_tipo:
            escolha_tipo = st.selectbox(
                "Tipo de ocorrência",
                list(opcoes_tipo.keys()),
                key=f"chist_tipo_{id_cadastro}",
            )
        codigo_sel, ocorrencia_sel, categoria_sel = opcoes_tipo[escolha_tipo]

        localidade_hist = st.text_input(
            "Localidade / Congregação",
            value=congregacao_padrao,
            key=f"chist_local_{id_cadastro}",
            help="Congregação ou igreja relacionada a esta ocorrência.",
        )
        observacao_hist = st.text_area(
            "Observação (opcional)",
            key=f"chist_obs_{id_cadastro}",
            height=80,
        )

        if st.button(
            "💾 Salvar ocorrência",
            type="primary",
            use_container_width=True,
            key=f"chist_salvar_{id_cadastro}",
        ):
            try:
                _inserir_historico(
                    slug=slug,
                    id_cadastro=id_cadastro,
                    data_ocorrencia=data_hist.isoformat(),
                    codigo_tipo=codigo_sel,
                    ocorrencia=ocorrencia_sel,
                    categoria=categoria_sel,
                    localidade=localidade_hist,
                    observacao=observacao_hist,
                )
            except Exception as exc:
                logging.exception("cadastros._renderizar_historico_membro: erro tratado")
                st.error(f"Não foi possível salvar a ocorrência: {exc}")
            else:
                st.toast("✅ Ocorrência registrada!")
                st.rerun()


def _lista_historico(slug, df_hist, pode_editar):
    for _, linha in df_hist.iterrows():
        categoria_h = linha.get("categoria") or "Normal"
        cor_cat = CATEGORIA_COR.get(categoria_h, "#3B82F6")
        data_fmt = _formatar_data(linha.get("data_ocorrencia", ""))
        ocorrencia_txt = linha.get("ocorrencia", "") or ""
        localidade_txt = linha.get("localidade", "") or "(nao informado)"
        observacao_txt = linha.get("observacao", "") or ""
        id_hist = int(linha["id_historico"])

        col_txt, col_del = st.columns([9, 1])
        with col_txt:
            obs_html = (
                f'<div class="cad-hist-obs">'
                f'{_html(observacao_txt)}</div>'
                if observacao_txt else ""
            )
            st.markdown(
                f"""
                <style>
                .cad-hist {{ padding:10px 12px;border-left:3px solid var(--cor);
                    background:var(--cor-fundo);border-radius:6px;margin-bottom:8px; }}
                .cad-hist-topo {{ display:flex;justify-content:space-between;flex-wrap:wrap; }}
                .cad-hist-data {{ font-size:13px; }}
                .cad-hist-tag {{ background:var(--cor-tag);color:var(--cor);padding:1px 8px;
                    border-radius:10px;font-size:11px;font-weight:600; }}
                .cad-hist-texto {{ margin-top:4px;font-size:13px; }}
                .cad-hist-local {{ color:#6b7280;font-size:12px;margin-top:2px; }}
                .cad-hist-obs {{ color:#6b7280;font-size:12px;margin-top:3px; }}
                </style>
                <div class="cad-hist" style="--cor:{cor_cat};--cor-fundo:{cor_cat}10;--cor-tag:{cor_cat}22">
                    <div class="cad-hist-topo">
                        <strong class="cad-hist-data">{_html(data_fmt)}</strong>
                        <span class="cad-hist-tag">{_html(categoria_h)}</span>
                    </div>
                    <div class="cad-hist-texto">{_html(ocorrencia_txt)}</div>
                    <div class="cad-hist-local">
                        📍 {_html(localidade_txt)}
                    </div>
                    {obs_html}
                </div>
                """,
                unsafe_allow_html=True,
            )
        if not pode_editar:
            continue
        with col_del:
            if st.button(
                "🗑️",
                key=f"chist_del_{id_hist}",
                help="Excluir esta ocorrência",
            ):
                st.session_state[f"chist_confirmar_del_{id_hist}"] = True
                st.rerun()

        if st.session_state.get(f"chist_confirmar_del_{id_hist}"):
            st.warning(
                f"Confirma a exclusão da ocorrência "
                f"**{ocorrencia_txt}** de {data_fmt}?"
            )
            cc1, cc2 = st.columns(2)
            with cc1:
                if st.button(
                    "Sim, excluir",
                    type="primary",
                    use_container_width=True,
                    key=f"chist_del_sim_{id_hist}",
                ):
                    try:
                        _excluir_historico(slug, id_hist)
                    except Exception as exc:
                        logging.exception("cadastros._renderizar_historico_membro: erro tratado")
                        st.error(f"Não foi possível excluir: {exc}")
                    else:
                        st.session_state.pop(f"chist_confirmar_del_{id_hist}", None)
                        st.toast("Ocorrência excluída.")
                        st.rerun()
            with cc2:
                if st.button(
                    "Cancelar",
                    use_container_width=True,
                    key=f"chist_del_nao_{id_hist}",
                ):
                    st.session_state.pop(f"chist_confirmar_del_{id_hist}", None)
                    st.rerun()


def _html(valor):
    return html.escape(str(valor if valor is not None else ""), quote=True)


def _campo_linha(rotulo, valor):
    valor = _html(valor or "")
    return (
        '<div class="campo">'
        f'<div class="rotulo">{_html(rotulo)}</div>'
        f'<div class="valor">{valor}</div>'
        '</div>'
    )


# ═══════════════════════════════════════════════════════════════════════
# HTML do formulario para impressao (inalterado)
# ═══════════════════════════════════════════════════════════════════════

def _logo_base64(slug):
    resultado = obter_logo_igreja(slug)
    if not resultado:
        return None
    dados, ext = resultado
    b64 = base64.b64encode(dados).decode()
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    return f"data:{mime};base64,{b64}"


def _gerar_html_formulario_membro(row, igreja, slug=None):
    igreja = igreja if isinstance(igreja, dict) else {}
    nome_igreja = igreja.get("nome") or igreja.get("slug") or "Igreja"
    logo_src = _logo_base64(slug) if slug else None
    logo_html = f'<img class="logo" src="{logo_src}" alt="Logo"/>' if logo_src else ""
    foto_src = _val(row, "foto")
    foto_html = (
        f'<img class="foto-3x4" src="{foto_src}" alt="Foto 3x4"/>' if foto_src
        else '<div class="foto-3x4"></div>'
    )
    tipo = _val(row, "tipo_cadastro")
    documento = _formatar_doc(_val(row, "cpf"), tipo)
    nascimento = _formatar_data(_val(row, "data_nascimento"))
    telefone = _formatar_tel(_val(row, "telefone"))
    cep = _formatar_cep(_val(row, "cep"))
    endereco = " ".join(
        p for p in [
            _val(row, "logradouro"),
            _val(row, "numero"),
        ]
        if p
    )
    emitido = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")

    return f"""
<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8"/>
<title>Formulario de cadastro - {_html(_val(row, "nome"))}</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 18px; background: #f3f4f6; color: #111827; font-family: Arial, Helvetica, sans-serif; }}
.toolbar {{ text-align: center; margin-bottom: 14px; }}
.toolbar button {{ background: #061B44; color: white; border: 0; border-radius: 8px; padding: 10px 22px; font-size: 14px; font-weight: 700; cursor: pointer; }}
.folha {{ width: 210mm; min-height: 297mm; margin: 0 auto; background: white; padding: 16mm; border: 1px solid #d1d5db; }}
.cabecalho {{ position: relative; text-align: center; border-bottom: 2px solid #111827; padding-bottom: 10px; margin-bottom: 16px; }}
.logo {{ max-height: 64px; max-width: 160px; margin-bottom: 8px; }}
.foto-3x4 {{ position: absolute; top: 0; right: 0; width: 30mm; height: 40mm; border: 1px solid #111827; border-radius: 4px; object-fit: cover; background: #f9fafb; }}
.igreja {{ font-size: 18px; font-weight: 800; text-transform: uppercase; }}
.titulo {{ font-size: 15px; font-weight: 700; margin-top: 6px; }}
.emitido {{ font-size: 11px; color: #6b7280; margin-top: 4px; }}
.secao {{ margin-top: 16px; }}
.secao h2 {{ font-size: 13px; text-transform: uppercase; border-bottom: 1px solid #9ca3af; padding-bottom: 4px; margin: 0 0 8px; }}
.grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px 12px; }}
.grid-3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px 12px; }}
.campo {{ min-height: 42px; border: 1px solid #d1d5db; border-radius: 6px; padding: 6px 8px; }}
.campo.full {{ grid-column: 1 / -1; }}
.rotulo {{ font-size: 10px; color: #6b7280; text-transform: uppercase; margin-bottom: 4px; }}
.valor {{ font-size: 13px; font-weight: 600; min-height: 16px; word-break: break-word; }}
.observacoes {{ height: 80px; border: 1px solid #d1d5db; border-radius: 6px; padding: 8px; }}
.assinaturas {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 32px; margin-top: 42px; }}
.assinatura {{ border-top: 1px solid #111827; text-align: center; padding-top: 6px; font-size: 12px; }}
@media print {{
    body {{ background: white; padding: 0; }}
    .toolbar {{ display: none !important; }}
    .folha {{ width: 100%; min-height: auto; margin: 0; border: 0; padding: 12mm; }}
}}
</style>
</head>
<body>
<div class="toolbar">
    <button onclick="window.print()">Imprimir formulario</button>
</div>
<main class="folha">
    <header class="cabecalho">
        {foto_html}
        {logo_html}
        <div class="igreja">{_html(nome_igreja)}</div>
        <div class="titulo">Formulario de Cadastro de Membro</div>
        <div class="emitido">Emitido em {emitido}</div>
    </header>
    <section class="secao">
        <h2>Dados principais</h2>
        <div class="grid">
            {_campo_linha("Nome completo", _val(row, "nome"))}
            {_campo_linha("Tipo de cadastro", tipo)}
            {_campo_linha("CPF", documento)}
            {_campo_linha("Data de nascimento", nascimento)}
            {_campo_linha("Sexo", _val(row, "sexo"))}
            {_campo_linha("Situacao", _val(row, "situacao"))}
            {_campo_linha("Funcao ministerial", _val(row, "funcao"))}
            {_campo_linha("Congregacao", _val(row, "congregacao"))}
        </div>
    </section>
    <section class="secao">
        <h2>Contato</h2>
        <div class="grid">
            {_campo_linha("Telefone / WhatsApp", telefone)}
            {_campo_linha("CEP", cep)}
        </div>
    </section>
    <section class="secao">
        <h2>Endereco</h2>
        <div class="grid">
            {_campo_linha("Rua / Avenida", endereco)}
            {_campo_linha("Bairro", _val(row, "bairro"))}
            {_campo_linha("Cidade", _val(row, "cidade"))}
            {_campo_linha("Numero", _val(row, "numero"))}
        </div>
    </section>
    <section class="secao">
        <h2>Observacoes</h2>
        <div class="observacoes"></div>
    </section>
    <section class="assinaturas">
        <div class="assinatura">Assinatura do membro</div>
        <div class="assinatura">Responsavel pelo cadastro</div>
    </section>
</main>
</body>
</html>
"""


# ═══════════════════════════════════════════════════════════════════════
# MODAL: Excluir cadastro
# ═══════════════════════════════════════════════════════════════════════

@st.dialog("🗑️ Excluir cadastro", width="small")
def modal_excluir_cadastro(slug, sel):
    """Modal para confirmar exclusao do cadastro."""

    id_sel = int(sel["id_cadastro"])
    nome = _val(sel, "nome")
    tipo = _val(sel, "tipo_cadastro")

    # Verifica se esta em uso
    em_uso = cadastro_em_uso(slug, id_sel)

    if em_uso:
        st.error(
            f"**Não e possível excluir.**\n\n"
            f"O cadastro **{nome}** está vinculado a lançamentos. "
            f"Para excluir, primeiro remova ou altere todos os lançamentos vinculados."
        )

        if st.button("Fechar", use_container_width=True, key=f"mexc_fechar_{id_sel}"):
            st.rerun()
        return

    st.warning(
        f"Você está prestes a excluir:\n\n"
        f"**{nome}** ({_rotulo_tipo_cadastro(tipo)})\n\n"
        f"Esta ação **não pode ser desfeita**."
    )

    confirmar = st.checkbox(
        f"Confirmo a exclusão de {nome}",
        key=f"mexc_conf_{id_sel}",
    )

    c1, c2 = st.columns(2)
    with c1:
        excluir = st.button(
            "🗑️ Excluir definitivamente",
            type="primary",
            use_container_width=True,
            disabled=not confirmar,
            key=f"mexc_excluir_{id_sel}",
        )
    with c2:
        cancelar = st.button(
            "Cancelar",
            use_container_width=True,
            key=f"mexc_cancelar_{id_sel}",
        )

    if cancelar:
        st.session_state.pop(f"mexc_conf_{id_sel}", None)
        st.rerun()

    if excluir:
        try:
            excluir_cadastro(slug, id_sel)
            _invalida(slug)
            # Limpa keys
            for k in list(st.session_state.keys()):
                if (k.startswith("mexc_")
                    or k.startswith("_auth_")
                    or k == "sel_cad_acao"):
                    st.session_state.pop(k, None)
            st.toast(f"✅ Cadastro de {nome} excluído!")
            st.rerun()
        except Exception as exc:
            logging.exception("cadastros.modal_excluir_cadastro: erro tratado")
            st.error(f"Erro ao excluir: {exc}")


# ═══════════════════════════════════════════════════════════════════════
# Ficha de cadastro: painel fixo (nao-modal) com toolbar de icones e
# navegacao "registro anterior/proximo", estilo ficha de cadastro.
# ═══════════════════════════════════════════════════════════════════════

def _renderizar_biometria_membro(slug, registro, somente_leitura):
    """Aba do termo de consentimento para reconhecimento facial na entrada.
    Registra o aceite do termo; nenhum dado facial e coletado aqui."""
    id_cadastro = int(_val(registro, "id_cadastro"))
    st.caption(
        "Termo de ciência e consentimento para captação de imagens e reconhecimento facial "
        "na entrada da igreja. Sem a autorização, a presença é registrada por QR code ou WhatsApp."
    )
    ativo = consentimento_ativo(slug, id_cadastro)
    if ativo:
        st.success("Consentimento ativo: o membro AUTORIZOU o tratamento dos dados biométricos faciais.")
    else:
        st.info("Sem consentimento ativo.")

    igreja = st.session_state.get("igreja", {})
    igreja_nome = (igreja.get("nome", "") if isinstance(igreja, dict) else "") or slug
    dados = dados_igreja_termo(slug)
    pendencias = pendencias_dados_igreja_termo(dados)
    titular = {
        "nome": _val(registro, "nome"),
        "cpf": _formatar_cpf(_val(registro, "cpf")),
        "telefone": _formatar_tel(_val(registro, "telefone")),
    }

    with st.expander("Ver termo de consentimento", expanded=not ativo and not somente_leitura):
        st.markdown(termo_biometria_markdown(igreja_nome, dados, titular))
    st.download_button(
        "Baixar termo para assinatura (PDF)",
        data=termo_biometria_pdf(igreja_nome, dados, titular),
        file_name=f"termo_biometria_{id_cadastro}.pdf",
        mime="application/pdf",
        key=f"bio_pdf_{slug}_{id_cadastro}",
    )

    if somente_leitura:
        if _pode_editar_cadastros():
            st.caption("Para registrar ou revogar o consentimento, clique em editar.")
        return

    if ativo:
        st.caption(
            "O rosto é cadastrado pelo agente instalado no computador da entrada "
            "(`python -m agente_facial cadastrar`). A nuvem não guarda foto nem vetor facial."
        )
        if st.button("Revogar consentimento", key=f"bio_revogar_{slug}_{id_cadastro}"):
            revogar_consentimento(slug, id_cadastro)
            st.toast("Consentimento revogado. O rosto será apagado do computador da entrada na próxima sincronização.")
            st.rerun()
        return

    provisorio = VERSAO_TERMO_BIOMETRIA.startswith("rascunho")
    if provisorio:
        st.warning(
            "O termo ainda é provisório e aguarda revisão jurídica. "
            "O registro de consentimento fica desabilitado até a versão aprovada."
        )
    if pendencias:
        st.warning(
            "O termo busca os dados da instituição no cadastro da igreja. Complete em "
            "**Minha Conta → Dados da igreja** antes de registrar consentimentos. Falta: "
            + ", ".join(pendencias) + "."
        )
    bloqueado = provisorio or bool(pendencias)

    escolha = st.radio(
        "Manifestação do membro (item 7 do termo)",
        ["AUTORIZO", "NÃO AUTORIZO"],
        index=None,
        horizontal=True,
        key=f"bio_escolha_{slug}_{id_cadastro}",
        disabled=bloqueado,
    )
    if escolha == "NÃO AUTORIZO":
        st.info(
            "Nada é registrado. Guarde a via assinada com a opção NÃO AUTORIZO; "
            "a presença deste membro segue por QR code ou WhatsApp."
        )
        return
    confirmou = st.checkbox(
        "Confirmo que o membro leu o termo, marcou AUTORIZO e assinou a via impressa",
        key=f"bio_confirma_{slug}_{id_cadastro}",
        disabled=bloqueado or escolha != "AUTORIZO",
    )
    if st.button(
        "Registrar consentimento",
        type="primary",
        disabled=bloqueado or escolha != "AUTORIZO" or not confirmou,
        key=f"bio_registrar_{slug}_{id_cadastro}",
    ):
        try:
            registrar_consentimento(slug, id_cadastro, registrado_por=igreja_nome)
        except ValueError as ex:
            st.error(str(ex))
        else:
            st.toast("Consentimento registrado.")
            st.rerun()


def _ficha_cadastro(slug, plano, p_info, congregacao_fixa, bloqueado, limite, registro, modo):
    """Renderiza o formulario da ficha (novo, editando `registro`, ou
    somente consulta quando modo == 'navegar')."""
    novo = modo == "novo"
    somente_leitura = modo == "navegar"

    ver_key = f"cadf_ver_{slug}"
    ver = st.session_state.get(ver_key, 0)
    registro_id = "novo" if novo else str(int(_val(registro, "id_cadastro")))
    kp = f"cadf_{slug}_v{ver}_r{registro_id}_"

    tipo_atual = "Membro" if novo else (_val(registro, "tipo_cadastro") or "Membro")
    idx_tipo = TIPOS_CADASTRO.index(tipo_atual) if tipo_atual in TIPOS_CADASTRO else 0
    id_atual = None if novo else int(_val(registro, "id_cadastro"))

    rotulos_tabs = ["📋 Dados principais", "📞 Contato", "🏠 Endereço"]
    if tipo_atual == "Membro":
        rotulos_tabs.append("🕰️ Histórico")
        rotulos_tabs.append("🔐 Biometria")
        tab_dados, tab_contato, tab_endereco, tab_historico, tab_biometria = st.tabs(rotulos_tabs)
    else:
        tab_dados, tab_contato, tab_endereco = st.tabs(rotulos_tabs)
        tab_historico = None
        tab_biometria = None

    with tab_dados:
        col_tipo, col_nome, col_doc = st.columns([1, 2, 1.3])
        with col_tipo:
            tipo = st.selectbox(
                "Tipo", TIPOS_CADASTRO, index=idx_tipo,
                format_func=_rotulo_tipo_cadastro, key=kp + "tipo",
                disabled=somente_leitura,
            )
        with col_nome:
            nome = st.text_input(
                "Nome completo",
                value="" if novo else _val(registro, "nome"),
                key=kp + "nome", disabled=somente_leitura,
            )
        with col_doc:
            doc_label = "CPF *" if tipo == "Membro" else "CNPJ *"
            doc_placeholder = "000.000.000-00" if tipo == "Membro" else "00.000.000/0000-00"
            cpf_atual = "" if novo else _val(registro, "cpf")
            cpf = st.text_input(
                doc_label,
                value=_formatar_doc(cpf_atual, tipo) if cpf_atual else "",
                placeholder=doc_placeholder,
                key=kp + "cpf", disabled=somente_leitura,
            )

        if novo and tipo == "Membro" and bloqueado:
            st.error(
                f"Você atingiu o limite de **{limite} membros** do plano "
                f"**{p_info['nome']}**. Faça upgrade para "
                f"**{proximo_plano(plano).capitalize()}** para cadastrar mais membros."
            )
            return

        col_dn, col_sexo, col_funcao, col_sit = st.columns([1.1, 1, 1.3, 1])
        with col_dn:
            dn_atual = None if novo else _val(registro, "data_nascimento")
            try:
                dn_value = datetime.date.fromisoformat(dn_atual) if dn_atual else None
            except ValueError:
                dn_value = None
            dt_nasc = st.date_input(
                "Data nasc." if tipo == "Membro" else "Fundação",
                value=dn_value,
                format="DD/MM/YYYY",
                key=kp + "dn",
                min_value=datetime.date(1900, 1, 1),
                max_value=datetime.date.today(),
                disabled=somente_leitura,
            )
        with col_sexo:
            if tipo == "Membro":
                sexo_atual = "" if novo else _val(registro, "sexo")
                idx_sexo = SEXO_OPC.index(sexo_atual) if sexo_atual in SEXO_OPC else 2
                sexo = st.selectbox(
                    "Sexo", SEXO_OPC, index=idx_sexo, key=kp + "sexo",
                    disabled=somente_leitura,
                )
            else:
                sexo = ""
        with col_funcao:
            if tipo == "Membro":
                funcao_atual = "" if novo else _val(registro, "funcao")
                idx_funcao = FUNCOES.index(funcao_atual) if funcao_atual in FUNCOES else 0
                funcao = st.selectbox(
                    "Função", FUNCOES, index=idx_funcao, key=kp + "funcao",
                    disabled=somente_leitura,
                )
            else:
                funcao = ""
        with col_sit:
            sit_opc = ["Ativo", "Inativo"]
            sit_atual = "Ativo" if novo else (_val(registro, "situacao") or "Ativo")
            sit = st.selectbox(
                "Situação", sit_opc,
                index=sit_opc.index(sit_atual) if sit_atual in sit_opc else 0,
                key=kp + "sit", disabled=somente_leitura,
            )

        st.text_input(
            "Congregação", value=congregacao_fixa, disabled=True,
            key=kp + "cong",
            help="Definida automaticamente pelo identificador da igreja logada.",
        )

        st.markdown("**📷 Foto 3x4**")
        foto_atual = "" if novo else _val(registro, "foto")
        foto_removida = False
        arquivo_foto = None
        if not somente_leitura:
            arquivo_foto = st.file_uploader(
                "Enviar foto (JPG ou PNG)",
                type=["jpg", "jpeg", "png"],
                key=kp + "foto",
            )
        col_foto_preview, col_foto_upload = st.columns([1, 3])
        with col_foto_preview:
            if arquivo_foto is not None:
                st.image(arquivo_foto, width=100)
                st.caption("Novo — recortado 3x4 ao salvar")
            else:
                foto_bytes_atual = _foto_para_bytes(foto_atual)
                if foto_bytes_atual:
                    st.image(foto_bytes_atual, width=100)
                else:
                    st.caption("Sem foto")
        with col_foto_upload:
            if not somente_leitura and foto_atual and arquivo_foto is None:
                foto_removida = st.checkbox(
                    "Remover foto atual", key=kp + "foto_remover"
                )

    with tab_contato:
        tel_atual = "" if novo else _val(registro, "telefone")
        telefone = st.text_input(
            "Telefone / WhatsApp",
            value=_formatar_tel(tel_atual) if tel_atual else "",
            placeholder="(00) 00000-0000",
            key=kp + "tel", disabled=somente_leitura,
        )

    with tab_endereco:
        col_log, col_num = st.columns([3, 1])
        with col_log:
            logradouro = st.text_input(
                "Rua / Avenida",
                value="" if novo else _val(registro, "logradouro"),
                key=kp + "log", disabled=somente_leitura,
            )
        with col_num:
            numero = st.text_input(
                "Número",
                value="" if novo else _val(registro, "numero"),
                key=kp + "num", disabled=somente_leitura,
            )

        col_bai, col_cid, col_cep = st.columns([1.4, 1.4, 1])
        with col_bai:
            bairro = st.text_input(
                "Bairro",
                value="" if novo else _val(registro, "bairro"),
                key=kp + "bai", disabled=somente_leitura,
            )
        with col_cid:
            cidade = st.text_input(
                "Cidade",
                value=("Minacu" if novo else _val(registro, "cidade")),
                key=kp + "cid", disabled=somente_leitura,
            )
        with col_cep:
            cep_atual = "" if novo else _val(registro, "cep")
            cep = st.text_input(
                "CEP",
                value=_formatar_cep(cep_atual) if cep_atual else ("76450-000" if novo else ""),
                key=kp + "cep", disabled=somente_leitura,
            )

    if tab_historico is not None:
        with tab_historico:
            if novo or id_atual is None:
                st.info("Salve o cadastro primeiro para registrar o histórico do membro.")
            else:
                _renderizar_historico_membro(
                    slug, id_atual, congregacao_fixa, pode_editar=_pode_editar_cadastros(),
                )

    if tab_biometria is not None:
        with tab_biometria:
            if novo or id_atual is None:
                st.info("Salve o cadastro primeiro para registrar o consentimento do membro.")
            else:
                _renderizar_biometria_membro(slug, registro, somente_leitura)

    if somente_leitura:
        return

    c_salvar, c_cancelar = st.columns([1, 1])
    with c_salvar:
        salvar = st.button(
            "Salvar", type="primary", icon=":material/save:",
            use_container_width=True, key=kp + "salvar",
        )
    with c_cancelar:
        cancelar = st.button(
            "Cancelar", use_container_width=True, key=kp + "cancelar",
        )

    if cancelar:
        st.session_state[ver_key] = ver + 1
        st.session_state[f"cadf_modo_{slug}"] = "navegar"
        st.rerun()

    if salvar:
        dn_str = dt_nasc.isoformat() if dt_nasc else ""
        id_atual = None if novo else int(_val(registro, "id_cadastro"))

        foto_final = foto_atual
        foto_erro = None
        if arquivo_foto is not None:
            try:
                foto_final = _ler_upload_foto(arquivo_foto)
            except ValueError as exc:
                foto_erro = str(exc)
        elif foto_removida:
            foto_final = ""

        c = Cadastro(
            id_cadastro=id_atual,
            nome=nome,
            tipo_cadastro=tipo,
            funcao=funcao,
            congregacao=congregacao_fixa,
            cpf=cpf,
            situacao=sit,
            data_nascimento=dn_str,
            sexo=sexo,
            telefone=telefone,
            logradouro=logradouro,
            numero=numero,
            bairro=bairro,
            cidade=cidade,
            cep=cep,
            foto=foto_final,
        )
        erros = c.validar()
        if foto_erro:
            erros.append(foto_erro)

        doc_limpo = limpar_documento(cpf)
        if not novo and tipo == "Membro" and _val(registro, "tipo_cadastro") != "Membro" and bloqueado:
            erros.append(f"O plano {p_info['nome']} atingiu o limite de membros.")
        if doc_limpo:
            id_excluir = id_atual if not novo else None
            if cpf_existe(slug, doc_limpo, id_excluir=id_excluir):
                doc_tipo = "CPF" if tipo == "Membro" else "CNPJ"
                erros.append(doc_tipo + " ja cadastrado.")

        if erros:
            for e in erros:
                st.error(e)
        else:
            try:
                if novo:
                    inserir_cadastro(slug, c)
                else:
                    atualizar_cadastro(slug, c)
            except LimiteMembrosExcedido as ex:
                st.error(str(ex))
            except Exception as ex:
                logging.exception("cadastros._ficha_cadastro: erro tratado")
                st.error(f"Erro ao salvar: {ex}")
            else:
                _invalida(slug)
                st.session_state[ver_key] = ver + 1
                st.session_state[f"cadf_modo_{slug}"] = "navegar"
                st.toast("✅ Cadastro salvo!")
                st.rerun()


def _painel_cadastros(slug, df, plano, p_info, congregacao_fixa, bloqueado, limite):
    """Toolbar de icones + ficha do cadastro atual, com navegacao
    'registro anterior/proximo' entre os cadastros existentes."""
    st.markdown(
        """
        <style>
        div[class*="st-key-cad_toolbar_"] .stButton button {
            padding:8px 10px!important;min-width:0!important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    sk_modo = f"cadf_modo_{slug}"
    sk_idx = f"cadf_idx_{slug}"
    pode_editar = _pode_editar_cadastros()

    df_ficha = df.sort_values("nome", kind="stable").reset_index(drop=True) if not df.empty else df
    ids_ficha = df_ficha["id_cadastro"].astype(int).tolist() if not df_ficha.empty else []

    if sk_modo not in st.session_state:
        st.session_state[sk_modo] = "navegar" if ids_ficha else "novo"
    if sk_idx not in st.session_state or st.session_state[sk_idx] >= len(ids_ficha):
        st.session_state[sk_idx] = 0

    if not pode_editar:
        # Perfil somente consulta: nunca entra em "novo" ou "editar", mesmo que
        # o session_state tenha ficado com esse valor de outra sessao/perfil.
        st.session_state[sk_modo] = "navegar"

    modo = st.session_state[sk_modo]
    idx = st.session_state[sk_idx]

    registro_atual = None
    if modo != "novo" and ids_ficha:
        linhas = df_ficha[df_ficha["id_cadastro"] == ids_ficha[idx]]
        if not linhas.empty:
            registro_atual = linhas.iloc[0]

    st.markdown("### 🗂️ Ficha de cadastro")

    termo_busca = st.text_input(
        "🔎 Consultar membro ou fornecedor",
        key=f"cadf_busca_{slug}",
        placeholder="Digite nome, CPF/CNPJ ou telefone...",
    )
    termo_busca = termo_busca.strip()
    if termo_busca and not df_ficha.empty:
        termo_nome = _normalizar_texto_busca(termo_busca)
        termo_digitos = "".join(c for c in termo_busca if c.isdigit())

        def _bate_busca(row):
            if termo_nome and termo_nome in _normalizar_texto_busca(row.get("nome", "")):
                return True
            if termo_digitos:
                doc_digitos = "".join(c for c in str(row.get("cpf", "")) if c.isdigit())
                tel_digitos = "".join(c for c in str(row.get("telefone", "")) if c.isdigit())
                if doc_digitos and termo_digitos in doc_digitos:
                    return True
                if tel_digitos and termo_digitos in tel_digitos:
                    return True
            return False

        encontrados = df_ficha[df_ficha.apply(_bate_busca, axis=1)]

        if encontrados.empty:
            st.caption("Nenhum cadastro encontrado para essa busca.")
        else:
            opcoes_busca = {}
            for _, row in encontrados.iterrows():
                tipo_row = str(row.get("tipo_cadastro", "")).strip()
                doc_row = _formatar_doc(str(row.get("cpf", "")), tipo_row)
                rotulo = f'{row["nome"]} — {tipo_row}'
                if doc_row.strip():
                    rotulo += f' — {doc_row}'
                opcoes_busca[rotulo] = int(row["id_cadastro"])

            placeholder_busca = "Selecione um resultado"
            rotulo_escolhido = st.selectbox(
                f"Resultados ({len(opcoes_busca)})",
                [placeholder_busca] + list(opcoes_busca.keys()),
                key=f"cadf_busca_sel_{slug}",
            )
            if rotulo_escolhido != placeholder_busca:
                id_escolhido = opcoes_busca[rotulo_escolhido]
                if id_escolhido in ids_ficha and ids_ficha[idx] != id_escolhido:
                    st.session_state[sk_idx] = ids_ficha.index(id_escolhido)
                    st.session_state[sk_modo] = "navegar"
                    st.rerun()

    with st.container(key=f"cad_toolbar_{slug}", horizontal=True, gap="small"):
        if pode_editar and st.button(
            "Novo cadastro", key=f"cadt_novo_{slug}", icon=":material/add:", help="Novo cadastro",
        ):
            st.session_state[sk_modo] = "novo"
            st.rerun()
        if pode_editar and st.button(
            "", key=f"cadt_editar_{slug}", icon=":material/edit:", help="Editar",
            disabled=registro_atual is None or modo == "novo",
        ):
            st.session_state[sk_modo] = "editar"
            st.rerun()
        if st.button(
            "", key=f"cadt_ant_{slug}", icon=":material/arrow_back:", help="Registro anterior",
            disabled=not ids_ficha or idx <= 0,
        ):
            st.session_state[sk_idx] = idx - 1
            st.session_state[sk_modo] = "navegar"
            st.rerun()
        if st.button(
            "", key=f"cadt_prox_{slug}", icon=":material/arrow_forward:", help="Próximo registro",
            disabled=not ids_ficha or idx >= len(ids_ficha) - 1,
        ):
            st.session_state[sk_idx] = idx + 1
            st.session_state[sk_modo] = "navegar"
            st.rerun()
        if pode_editar and st.button(
            "", key=f"cadt_excluir_{slug}", icon=":material/delete:", help="Excluir",
            disabled=registro_atual is None or modo == "novo",
        ):
            modal_excluir_cadastro(slug, registro_atual)
        if st.button("Atualizar lista", key=f"cadt_atualizar_{slug}", icon=":material/refresh:", help="Atualizar lista"):
            _invalida(slug)
            st.rerun()

    if modo != "novo" and ids_ficha:
        st.caption(f"Registro {idx + 1} de {len(ids_ficha)}")
    elif not ids_ficha and modo != "novo":
        if pode_editar:
            st.info("Nenhum cadastro ainda. Use o botão ➕ da barra acima para criar o primeiro.")
        else:
            st.info("Nenhum cadastro ainda.")
        return

    disabled_navegar = modo == "navegar"
    if disabled_navegar:
        if pode_editar:
            st.caption("Modo consulta — clique no lápis da barra acima para editar.")
        else:
            st.caption("Modo consulta — seu perfil pode apenas visualizar os cadastros.")

    _ficha_cadastro(slug, plano, p_info, congregacao_fixa, bloqueado, limite, registro_atual, modo)


# ═══════════════════════════════════════════════════════════════════════
# Funcao principal: render()
# ═══════════════════════════════════════════════════════════════════════

def render():
    slug = slug_da_sessao()
    cabecalho_modulo("Membros e fornecedores")

    df = _get(slug)

    igreja = st.session_state.get("igreja", {})
    plano = igreja.get("plano", "basico")
    p_info = obter_plano(plano)

    congregacao_fixa = _congregacao_da_sessao(slug, igreja)

    # ─── Pre-cadastros pendentes (mantido como expander) ────────────
    with st.expander("Pré-cadastros pendentes", expanded=False):
        try:
            pre = listar_pre_cadastros_membros(slug, "Pendente")
        except Exception:
            logging.exception("cadastros.render: erro tratado")
            pre = pd.DataFrame()
            st.error("Não foi possível carregar os pré-cadastros.")
        if pre.empty:
            st.info("Nenhum pré-cadastro pendente.")
        else:
            exibir_pre = pre.copy()
            exibir_pre["cpf"] = exibir_pre["cpf"].apply(_formatar_cpf)
            exibir_pre["data_nascimento"] = exibir_pre["data_nascimento"].apply(_formatar_data)
            st.dataframe(
                exibir_pre[[
                    "id_pre_cadastro", "nome", "cpf", "data_nascimento",
                    "sexo", "estado_civil", "tipo_membro", "funcao",
                    "telefone", "cidade", "status", "criado_em",
                ]],
                use_container_width=True,
                hide_index=True,
            )
            op_pre = {
                f'{int(row["id_pre_cadastro"])} | {row["nome"]} | {row["cpf"]}': row
                for _, row in pre.iterrows()
            }
            selecionado_pre = st.selectbox(
                "Selecionar pré-cadastro",
                ["Selecione"] + list(op_pre.keys()),
                key="sel_pre_cadastro",
            )
            if selecionado_pre != "Selecione":
                row_pre = op_pre[selecionado_pre]
                st.write(row_pre.to_dict())
                if not _pode_editar_cadastros():
                    st.caption("Seu perfil pode apenas visualizar os pré-cadastros.")
                else:
                    c_aprovar, c_rejeitar, c_dup = st.columns(3)
                    with c_aprovar:
                        if st.button("Aprovar como membro", type="primary"):
                            try:
                                aprovar_pre_cadastro_membro(slug, int(row_pre["id_pre_cadastro"]))
                            except Exception as exc:
                                logging.exception("cadastros.render: erro tratado")
                                st.error(str(exc))
                            else:
                                _invalida(slug)
                                st.success("Pré-cadastro aprovado e membro criado.")
                                st.rerun()
                    with c_rejeitar:
                        if st.button("Rejeitar"):
                            atualizar_status_pre_cadastro(
                                slug, int(row_pre["id_pre_cadastro"]), "Rejeitado"
                            )
                            st.success("Pré-cadastro rejeitado.")
                            st.rerun()
                    with c_dup:
                        if st.button("Marcar duplicado"):
                            atualizar_status_pre_cadastro(
                                slug, int(row_pre["id_pre_cadastro"]), "Duplicado"
                            )
                            st.success("Pré-cadastro marcado como duplicado.")
                            st.rerun()

    # ─── Barra de progresso de membros ──────────────────────────────
    if not df.empty and "tipo_cadastro" in df.columns:
        tipos = df["tipo_cadastro"].fillna("").astype(str).str.strip().str.upper()
        qtd_membros = len(df[tipos == "MEMBRO"])
    else:
        qtd_membros = 0

    limite = p_info["limite_membros"]
    bloqueado = not pode_cadastrar_membro(plano, qtd_membros)

    if limite:
        pct = min(100, int((qtd_membros / limite) * 100))
        cor_barra = "#D85A30" if pct >= 90 else ("#F5A623" if pct >= 70 else "#1D9E75")
        st.markdown(f"""
        <style>
        .cad-plano {{ background:#f8f9fa;padding:10px 14px;border-radius:8px;margin-bottom:14px; }}
        .cad-plano-linha {{ display:flex;justify-content:space-between;font-size:0.85rem;margin-bottom:4px; }}
        .cad-plano-pct {{ color:var(--cor);font-weight:600; }}
        .cad-plano-trilho {{ background:#e9ecef;height:6px;border-radius:3px;overflow:hidden; }}
        .cad-plano-barra {{ background:var(--cor);height:100%; }}
        </style>
        <div class="cad-plano">
            <div class="cad-plano-linha">
                <span><b>Plano {p_info['nome']}:</b> {qtd_membros} de {limite} membros</span>
                <span class="cad-plano-pct" style="--cor:{cor_barra}">{pct}%</span>
            </div>
            <div class="cad-plano-trilho">
                <div class="cad-plano-barra" style="--cor:{cor_barra};width:{pct}%"></div>
            </div>
        </div>
        """, unsafe_allow_html=True)

    # ─── Tabela de cadastros ────────────────────────────────────────
    total = len(df)
    with st.expander(f"📋 Ver cadastros ({total} registros)", expanded=False):
        if df.empty:
            st.info("Nenhum cadastro ainda.")
        else:
            df_view = df.copy()

            for col in [
                "cpf", "cep", "telefone", "logradouro", "numero", "bairro",
                "cidade", "data_nascimento", "sexo"
            ]:
                if col not in df_view.columns:
                    df_view[col] = ""

            if "tipo_cadastro" in df_view.columns:
                df_view["cpf"] = df_view.apply(
                    lambda r: _formatar_doc(
                        str(r["cpf"]),
                        str(r["tipo_cadastro"])
                    ) if str(r["cpf"]).strip() else "",
                    axis=1,
                )
            else:
                df_view["cpf"] = df_view["cpf"].apply(
                    lambda x: _formatar_cpf(str(x)) if str(x).strip() else ""
                )

            df_view["cep"] = df_view["cep"].apply(
                lambda x: _formatar_cep(str(x)) if str(x).strip() else ""
            )
            df_view["telefone"] = df_view["telefone"].apply(
                lambda x: _formatar_tel(str(x)) if str(x).strip() else ""
            )
            df_view["data_nascimento"] = df_view["data_nascimento"].apply(
                lambda x: _formatar_data(str(x)) if str(x).strip() else ""
            )

            df_view = df_view.rename(columns={"cpf": "documento"})
            if "foto" in df_view.columns:
                df_view = df_view.drop(columns=["foto"])
            st.dataframe(df_view, use_container_width=True)

    # ─── Ficha de cadastro (toolbar + navegacao por registro) ───────
    st.divider()
    _painel_cadastros(slug, df, plano, p_info, congregacao_fixa, bloqueado, limite)

    # ─── Imprimir formulario (mantido como expander) ────────────────
    with st.expander("🖨️ Imprimir formulário de cadastro de membro", expanded=False):
        tipo_formulario = st.radio(
            "Tipo de formulário",
            ["Em branco", "Preenchido com dados de um membro"],
            horizontal=True,
            key="tipo_formulario_impressao_membro",
        )

        if tipo_formulario == "Em branco":
            row_imp = {
                "nome": "",
                "tipo_cadastro": "Membro",
                "cpf": "",
                "data_nascimento": "",
                "sexo": "",
                "situacao": "",
                "funcao": "",
                "congregacao": congregacao_fixa,
                "telefone": "",
                "cep": "",
                "logradouro": "",
                "numero": "",
                "bairro": "",
                "cidade": "",
            }
            html_form = _gerar_html_formulario_membro(row_imp, igreja, slug)
            st.iframe(html_form, height=760)
            st.download_button(
                "Baixar formulário em branco HTML",
                data=html_form,
                file_name="formulario_cadastro_membro_em_branco.html",
                mime="text/html",
                use_container_width=True,
            )
        elif df.empty:
            st.info("Nenhum cadastro ainda.")
        else:
            df_membros = (
                df[df["tipo_cadastro"].fillna("").astype(str).str.strip().str.upper() == "MEMBRO"].copy()
                if "tipo_cadastro" in df.columns
                else pd.DataFrame()
            )

            if df_membros.empty:
                st.info("Nenhum membro cadastrado para impressão.")
            else:
                df_membros = df_membros.sort_values("nome")
                op_membros = {
                    f'{int(row["id_cadastro"])} | {row["nome"]} | {row["situacao"]}': row
                    for _, row in df_membros.iterrows()
                }
                membro_imp = st.selectbox(
                    "Selecione o membro",
                    list(op_membros.keys()),
                    key="sel_membro_impressao_formulario",
                )
                row_imp = op_membros[membro_imp]
                html_form = _gerar_html_formulario_membro(row_imp, igreja, slug)
                st.iframe(html_form, height=760)
                nome_arquivo = (
                    "formulario_cadastro_"
                    + str(row_imp.get("nome", "membro")).strip().replace(" ", "_").lower()
                    + ".html"
                )
                st.download_button(
                    "Baixar formulário HTML",
                    data=html_form,
                    file_name=nome_arquivo,
                    mime="text/html",
                    use_container_width=True,
                )