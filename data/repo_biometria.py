"""Dominio: biometria facial — termo de consentimento (etapa 1).

Guarda o aceite de cada membro ao uso de reconhecimento facial na porta.
Nenhum dado biometrico e armazenado aqui: apenas o registro do consentimento.
"""
import datetime
import json

from data.repo_base import LOGGER, _conn, _tenant_db, _validar_slug, inicializar_tenant

# Versao do texto apresentado ao membro. Trocar quando o texto mudar,
# para que o aceite antigo nao valha para o novo termo.
VERSAO_TERMO_BIOMETRIA = "rascunho-1"

# Texto provisorio. Enquanto a versao comecar com "rascunho", o sistema
# nao permite registrar consentimentos (ver modules/cadastros.py).
TEXTO_TERMO_BIOMETRIA = (
    "Autorizo a igreja a utilizar reconhecimento facial, por câmera instalada "
    "na entrada, para registrar minha presença nos eventos. Os dados faciais "
    "serão usados somente para essa finalidade, ficarão armazenados apenas no "
    "computador da igreja e poderão ser excluídos a qualquer momento, mediante "
    "revogação deste consentimento. Entendo que posso registrar minha presença "
    "por outros meios, como QR code ou WhatsApp, sem nenhum prejuízo."
)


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


def _garantir_tabela_templates_faciais(conn):
    # Vetor numerico (lista de floats em JSON) gerado a partir da foto na
    # cadastragem. Nao se guarda a imagem. Um membro tem no maximo um vetor.
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS templates_faciais (
            id_cadastro  INTEGER PRIMARY KEY REFERENCES cadastros(id_cadastro) ON DELETE CASCADE,
            vetor_json   TEXT NOT NULL,
            criado_em    TEXT NOT NULL
        );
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
    """Revoga o aceite vigente e apaga o vetor facial do membro.
    Retorna True se havia aceite ativo."""
    db = _abrir_tenant(slug)
    agora = datetime.datetime.now().isoformat(timespec="seconds")
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        _garantir_tabela_templates_faciais(conn)
        cur = conn.execute(
            """UPDATE consentimentos_biometricos SET revogado_em=?
               WHERE id_cadastro=? AND revogado_em IS NULL""",
            (agora, int(id_cadastro)),
        )
        revogado = cur.rowcount > 0
        # Sem consentimento vigente, o dado facial nao pode continuar guardado.
        conn.execute("DELETE FROM templates_faciais WHERE id_cadastro=?", (int(id_cadastro),))
    if revogado:
        LOGGER.info("Consentimento biometrico revogado (cadastro %s).", id_cadastro)
    return revogado


def salvar_template_facial(slug, id_cadastro, vetor):
    """Guarda o vetor facial do membro. Exige consentimento ativo.

    `vetor` e uma sequencia de numeros (saida do modelo de reconhecimento).
    Substitui um vetor anterior do mesmo membro.
    """
    if not vetor or not all(isinstance(x, (int, float)) for x in vetor):
        raise ValueError("Vetor facial invalido.")
    db = _abrir_tenant(slug)
    agora = datetime.datetime.now().isoformat(timespec="seconds")
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        _garantir_tabela_templates_faciais(conn)
        ativo = conn.execute(
            """SELECT 1 FROM consentimentos_biometricos
               WHERE id_cadastro=? AND revogado_em IS NULL LIMIT 1""",
            (int(id_cadastro),),
        ).fetchone()
        if not ativo:
            raise ValueError("Sem consentimento ativo: o rosto nao pode ser cadastrado.")
        conn.execute(
            """INSERT INTO templates_faciais (id_cadastro, vetor_json, criado_em)
               VALUES (?, ?, ?)
               ON CONFLICT(id_cadastro) DO UPDATE SET
                   vetor_json=excluded.vetor_json, criado_em=excluded.criado_em""",
            (int(id_cadastro), json.dumps([float(x) for x in vetor]), agora),
        )


def listar_templates_faciais(slug):
    """Retorna {id_cadastro: vetor} apenas dos membros com consentimento ativo."""
    db = _abrir_tenant(slug)
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        _garantir_tabela_templates_faciais(conn)
        rows = conn.execute(
            """SELECT t.id_cadastro, t.vetor_json
               FROM templates_faciais t
               WHERE EXISTS (
                   SELECT 1 FROM consentimentos_biometricos c
                   WHERE c.id_cadastro = t.id_cadastro AND c.revogado_em IS NULL
               )"""
        ).fetchall()
    return {int(r["id_cadastro"]): json.loads(r["vetor_json"]) for r in rows}


def tem_template_facial(slug, id_cadastro):
    """True se o membro ja tem rosto cadastrado (com consentimento vigente)."""
    db = _abrir_tenant(slug)
    with _conn(db) as conn:
        _garantir_tabela_consentimentos_biometricos(conn)
        _garantir_tabela_templates_faciais(conn)
        row = conn.execute(
            """SELECT 1 FROM templates_faciais t
               WHERE t.id_cadastro=? AND EXISTS (
                   SELECT 1 FROM consentimentos_biometricos c
                   WHERE c.id_cadastro = t.id_cadastro AND c.revogado_em IS NULL
               ) LIMIT 1""",
            (int(id_cadastro),),
        ).fetchone()
    return row is not None
