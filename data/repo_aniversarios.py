"""Opt-out de mensagens e registro de envios de aniversario (no maximo um por membro por dia)."""
from data import repo_base as _base


def definir_opt_out_mensagens(slug, id_cadastro, nao_receber=True):
    """Marca (ou desmarca) o membro que nao quer receber mensagens automaticas."""
    db = _base._tenant_db(slug)
    if not db.exists():
        _base.inicializar_tenant(slug)
    with _base._conn(db) as conn:
        _base._garantir_colunas_cadastros(conn)
        conn.execute(
            "UPDATE cadastros SET opt_out_mensagens=? WHERE id_cadastro=?",
            (1 if nao_receber else 0, int(id_cadastro)),
        )


def _garantir_tabela_envios(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS envios_aniversario (
            id_envio INTEGER PRIMARY KEY AUTOINCREMENT,
            id_cadastro INTEGER NOT NULL,
            data_envio TEXT NOT NULL,
            telefone TEXT DEFAULT '',
            criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (id_cadastro, data_envio)
        )
    """)


def reservar_envio(slug, id_cadastro, data_iso, telefone):
    """Reserva o envio do dia. Devolve False se ja houver envio para este membro nesta data."""
    db = _base._tenant_db(slug)
    if not db.exists():
        _base.inicializar_tenant(slug)
    with _base._conn(db) as conn:
        _garantir_tabela_envios(conn)
        cur = conn.execute(
            "INSERT OR IGNORE INTO envios_aniversario (id_cadastro, data_envio, telefone) VALUES (?, ?, ?)",
            (int(id_cadastro), data_iso, telefone),
        )
        return cur.rowcount == 1


def cancelar_reserva_envio(slug, id_cadastro, data_iso):
    """Desfaz a reserva quando o envio falha, para permitir nova tentativa no mesmo dia."""
    with _base._conn(_base._tenant_db(slug)) as conn:
        _garantir_tabela_envios(conn)
        conn.execute(
            "DELETE FROM envios_aniversario WHERE id_cadastro=? AND data_envio=?",
            (int(id_cadastro), data_iso),
        )


def ids_ja_enviados(slug, data_iso):
    db = _base._tenant_db(slug)
    if not db.exists():
        return set()
    with _base._conn(db) as conn:
        _garantir_tabela_envios(conn)
        rows = conn.execute(
            "SELECT id_cadastro FROM envios_aniversario WHERE data_envio=?", (data_iso,)
        ).fetchall()
    return {int(r[0]) for r in rows}
