"""Dominio: biometria facial — termo de consentimento.

Guarda o aceite de cada membro ao uso de reconhecimento facial na entrada.
Nenhum dado biometrico e armazenado aqui: os vetores ficam no computador da
entrada (agente_facial). A nuvem guarda apenas o registro do consentimento.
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
