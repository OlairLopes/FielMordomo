"""Dominio: biometria facial — termo de consentimento.

Guarda o aceite de cada membro ao uso de reconhecimento facial na entrada.
Nenhum dado biometrico e armazenado aqui: os vetores ficam no computador da
entrada (agente_facial). A nuvem guarda apenas o registro do consentimento.
"""
import datetime
import json

from data.repo_base import LOGGER, _conn, _tenant_db, _validar_slug, inicializar_tenant

# Versao do texto apresentado ao membro. Trocar quando o texto mudar,
# para que o aceite antigo nao valha para o novo termo. Uma versao que
# comece com "rascunho" bloqueia o registro (ver modules/cadastros.py).
VERSAO_TERMO_BIOMETRIA = "v1-2026-12"

TITULO_TERMO_BIOMETRIA = (
    "TERMO DE CIÊNCIA E CONSENTIMENTO PARA CAPTAÇÃO DE IMAGENS "
    "E TRATAMENTO DE DADOS BIOMÉTRICOS FACIAIS"
)

LINHA_EM_BRANCO = "_______________________________"


def dados_igreja_termo(slug):
    """Dados da igreja usados no termo, buscados no cadastro da igreja
    (Minha Conta > Dados da igreja) e na ficha do responsavel legal."""
    from data.repo_base import obter_cadastro_igreja
    c = obter_cadastro_igreja(slug)
    return {
        "cnpj": c.get("igreja_cnpj", ""),
        "endereco": c.get("igreja_endereco", ""),
        "responsavel_nome": c.get("responsavel_legal_nome", ""),
        "responsavel_cargo": c.get("responsavel_legal_cargo", "") or c.get("responsavel_legal_funcao", ""),
        "lgpd_email": c.get("igreja_email", ""),
        "lgpd_telefone": c.get("igreja_telefone", ""),
    }


def pendencias_dados_igreja_termo(dados):
    """Rotulos dos dados da igreja que faltam para o termo valer."""
    obrigatorios = (
        ("cnpj", "CNPJ"),
        ("endereco", "Endereço"),
        ("responsavel_nome", "Responsável legal"),
        ("responsavel_cargo", "Cargo do responsável legal"),
    )
    faltando = [r for k, r in obrigatorios if not str(dados.get(k, "") or "").strip()]
    if not (str(dados.get("lgpd_email", "") or "").strip()
            or str(dados.get("lgpd_telefone", "") or "").strip()):
        faltando.append("E-mail ou telefone da igreja")
    return faltando


def montar_termo_biometria(igreja_nome, dados_igreja, titular=None):
    """Monta o termo em secoes [(titulo, [linhas])], preenchido com os dados
    da igreja e do titular. Linha que comeca com "- " e item de lista; o que
    nao foi informado fica em branco, para preencher a mao na via impressa."""
    titular = titular or {}

    def campo(valor):
        valor = str(valor or "").strip()
        return valor or LINHA_EM_BRANCO

    d = dados_igreja or {}
    return [
        ("1. IDENTIFICAÇÃO DA INSTITUIÇÃO", [
            f"Nome da Igreja: {campo(igreja_nome)}",
            f"CNPJ: {campo(d.get('cnpj'))}",
            f"Endereço: {campo(d.get('endereco'))}",
            f"Responsável legal: {campo(d.get('responsavel_nome'))}",
        ]),
        ("2. FINALIDADE DO SISTEMA DE VIGILÂNCIA", [
            "A Igreja informa que possui sistema de videovigilância instalado em suas "
            "dependências, com a finalidade de:",
            "- Proteger a integridade física de membros, visitantes, pastores, "
            "funcionários e colaboradores.",
            "- Preservar o patrimônio e as instalações da Igreja.",
            "- Prevenir situações de risco e acessos não autorizados.",
            "- Auxiliar na apuração de ocorrências relacionadas à segurança.",
            "- Realizar controle de acesso por reconhecimento facial, quando "
            "efetivamente implantado e legalmente autorizado.",
        ]),
        ("3. CAPTAÇÃO E TRATAMENTO DE DADOS", [
            "O sistema poderá realizar a captação de imagens das pessoas que circulam "
            "nas áreas monitoradas.",
            "Quando houver utilização de tecnologia de reconhecimento facial, poderão ser "
            "tratados dados biométricos faciais, que são considerados dados pessoais "
            "sensíveis pela Lei nº 13.709/2018 (LGPD).",
        ]),
        ("4. ARMAZENAMENTO E PROTEÇÃO", [
            "A Igreja compromete-se a adotar medidas de segurança para proteger as imagens "
            "e os dados coletados, restringindo o acesso às pessoas devidamente autorizadas.",
            "O armazenamento ocorrerá pelo período definido na política de retenção de "
            "dados da instituição, observadas as exigências legais.",
        ]),
        ("5. COMPARTILHAMENTO", [
            "As imagens e os dados poderão ser disponibilizados às autoridades competentes "
            "quando houver fundamento legal, bem como a prestadores de serviços "
            "responsáveis pela operação do sistema, mediante medidas adequadas de proteção.",
        ]),
        ("6. DIREITOS DOS TITULARES", [
            "O titular poderá solicitar informações sobre o tratamento de seus dados, "
            "acesso, correção e, quando cabível, eliminação ou revogação do consentimento, "
            "por meio do canal oficial da Igreja.",
        ]),
        ("7. MANIFESTAÇÃO DE CONSENTIMENTO", [
            "Declaro que fui informado(a) sobre a utilização do sistema de vigilância e "
            "sobre as finalidades do tratamento dos meus dados pessoais.",
            "Quanto ao tratamento de dados biométricos faciais para reconhecimento e "
            "controle de acesso:",
            "(   ) AUTORIZO o tratamento dos meus dados biométricos faciais, conforme as "
            "finalidades e condições informadas neste documento.",
            "(   ) NÃO AUTORIZO o tratamento dos meus dados biométricos faciais com "
            "fundamento no consentimento.",
            "A Igreja deverá informar os meios alternativos de identificação e acesso, "
            "quando aplicáveis, e respeitar os direitos previstos na legislação.",
        ]),
        ("8. IDENTIFICAÇÃO DO TITULAR", [
            f"Nome completo: {campo(titular.get('nome'))}",
            f"CPF: {campo(titular.get('cpf'))}",
            f"Telefone: {campo(titular.get('telefone'))}",
            "Data: ______/______/________",
            f"Assinatura: {LINHA_EM_BRANCO}",
        ]),
        ("9. RESPONSÁVEL PELA INSTITUIÇÃO", [
            f"Nome: {campo(d.get('responsavel_nome'))}",
            f"Cargo: {campo(d.get('responsavel_cargo'))}",
            f"Assinatura: {LINHA_EM_BRANCO}",
        ]),
        ("10. CANAL DE ATENDIMENTO LGPD", [
            f"E-mail: {campo(d.get('lgpd_email'))}",
            f"Telefone: {campo(d.get('lgpd_telefone'))}",
        ]),
        ("DECLARAÇÃO INSTITUCIONAL", [
            "A Igreja reafirma seu compromisso com a segurança, a privacidade, a "
            "transparência e o respeito aos direitos fundamentais de todas as pessoas que "
            "frequentam suas dependências, observando a Lei Geral de Proteção de Dados "
            "Pessoais (Lei nº 13.709/2018).",
        ]),
    ]


def termo_biometria_markdown(igreja_nome, dados_igreja, titular=None):
    """O termo em Markdown, para exibir na tela."""
    partes = [f"**{igreja_nome}: {TITULO_TERMO_BIOMETRIA}**"]
    for titulo, linhas in montar_termo_biometria(igreja_nome, dados_igreja, titular):
        partes.append(f"**{titulo}**")
        itens = []
        for linha in linhas + [""]:
            if linha.startswith("- "):
                itens.append(linha)
                continue
            if itens:
                partes.append("\n".join(itens))
                itens = []
            if linha:
                linha = linha.replace("_", r"\_").replace("(   )", "(&nbsp;&nbsp;&nbsp;)")
                partes.append(linha)
    return "\n\n".join(partes)


def termo_biometria_pdf(igreja_nome, dados_igreja, titular=None):
    """O termo em PDF (A4), para imprimir e colher as assinaturas."""
    import html as _html
    import io

    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    estilos = getSampleStyleSheet()
    titulo_doc = ParagraphStyle("titulo_termo", parent=estilos["Title"], fontSize=13,
                                leading=17, spaceAfter=14)
    secao = ParagraphStyle("secao_termo", parent=estilos["Normal"], fontName="Helvetica-Bold",
                           fontSize=10.5, spaceBefore=9, spaceAfter=4)
    corpo = ParagraphStyle("corpo_termo", parent=estilos["Normal"], fontSize=10, leading=14,
                           alignment=TA_JUSTIFY, spaceAfter=4)
    item = ParagraphStyle("item_termo", parent=corpo, leftIndent=14, bulletIndent=4)
    rodape = ParagraphStyle("rodape_termo", parent=estilos["Normal"], fontSize=7.5,
                            alignment=TA_CENTER, textColor="#777777")

    historia = [Paragraph(
        f"{_html.escape(igreja_nome)}: {_html.escape(TITULO_TERMO_BIOMETRIA)}", titulo_doc)]
    for titulo, linhas in montar_termo_biometria(igreja_nome, dados_igreja, titular):
        historia.append(Paragraph(_html.escape(titulo), secao))
        for linha in linhas:
            if linha.startswith("- "):
                historia.append(Paragraph(_html.escape(linha[2:]), item, bulletText="•"))
            else:
                texto = _html.escape(linha).replace("(   )", "(&nbsp;&nbsp;&nbsp;&nbsp;)")
                historia.append(Paragraph(texto, corpo))
    historia += [Spacer(1, 0.6 * cm),
                 Paragraph(f"Versão do termo: {VERSAO_TERMO_BIOMETRIA}", rodape)]

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=2.2 * cm, rightMargin=2.2 * cm,
                            topMargin=1.8 * cm, bottomMargin=1.6 * cm,
                            title="Termo de consentimento - biometria facial")
    doc.build(historia)
    return buffer.getvalue()


def _garantir_tabela_consentimentos_biometricos(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS consentimentos_biometricos (
            id_consentimento INTEGER PRIMARY KEY AUTOINCREMENT,
            id_cadastro      INTEGER NOT NULL REFERENCES cadastros(id_cadastro) ON DELETE CASCADE,
            versao_termo     TEXT NOT NULL,
            aceito_em        TEXT NOT NULL,
            revogado_em      TEXT,
            registrado_por   TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_consentimentos_biometricos_cadastro
            ON consentimentos_biometricos(id_cadastro, revogado_em);
    """)


def _abrir_tenant(slug):
    slug = _validar_slug(slug)
    db = _tenant_db(slug)
    if not db.exists():
        inicializar_tenant(slug)
    return db


def consentimento_ativo(slug, id_cadastro):
    """True se o membro tem um aceite vigente (nao revogado)."""
    db = _abrir_tenant(slug)
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        row = conn.execute(
            """SELECT 1 FROM consentimentos_biometricos
               WHERE id_cadastro=? AND revogado_em IS NULL LIMIT 1""",
            (int(id_cadastro),),
        ).fetchone()
    return row is not None


def registrar_consentimento(slug, id_cadastro, registrado_por=""):
    """Registra o aceite do termo vigente. Recusa se ja houver aceite ativo."""
    db = _abrir_tenant(slug)
    agora = datetime.datetime.now().isoformat(timespec="seconds")
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        ja_ativo = conn.execute(
            """SELECT 1 FROM consentimentos_biometricos
               WHERE id_cadastro=? AND revogado_em IS NULL LIMIT 1""",
            (int(id_cadastro),),
        ).fetchone()
        if ja_ativo:
            raise ValueError("Este membro ja possui consentimento ativo.")
        conn.execute(
            """INSERT INTO consentimentos_biometricos
               (id_cadastro, versao_termo, aceito_em, registrado_por)
               VALUES (?, ?, ?, ?)""",
            (int(id_cadastro), VERSAO_TERMO_BIOMETRIA, agora, str(registrado_por or "")),
        )
    LOGGER.info("Consentimento biometrico registrado (cadastro %s).", id_cadastro)


def revogar_consentimento(slug, id_cadastro):
    """Revoga o aceite vigente. Retorna True se havia aceite ativo.

    O vetor facial nao fica na nuvem: o agente da entrada apaga o seu ao sincronizar.
    """
    db = _abrir_tenant(slug)
    agora = datetime.datetime.now().isoformat(timespec="seconds")
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        cur = conn.execute(
            """UPDATE consentimentos_biometricos SET revogado_em=?
               WHERE id_cadastro=? AND revogado_em IS NULL""",
            (agora, int(id_cadastro)),
        )
        revogado = cur.rowcount > 0
    if revogado:
        LOGGER.info("Consentimento biometrico revogado (cadastro %s).", id_cadastro)
    return revogado


def listar_consentimentos_ativos(slug):
    """Ids dos membros com consentimento vigente (nao revogado). Nao traz dado biometrico."""
    db = _abrir_tenant(slug)
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        rows = conn.execute(
            "SELECT DISTINCT id_cadastro FROM consentimentos_biometricos WHERE revogado_em IS NULL"
        ).fetchall()
    return sorted(int(r["id_cadastro"]) for r in rows)
