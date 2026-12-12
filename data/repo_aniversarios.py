"""Opt-out de mensagens e registro de envios de aniversario.

- envios_aniversario: envios da API /v1 (no maximo um por membro por dia).
- whatsapp_aniversarios: envios pela Evolution API (no maximo um por membro por ANO).
"""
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


# ── Envio pela Evolution API: um por membro por ano ─────────────────────────────

MAX_TENTATIVAS_WHATSAPP = 3
ESPERA_RETENTATIVA_S = 3600
STATUS_ENVIADO = "enviado"
STATUS_ENVIANDO = "enviando"
STATUS_FALHOU = "falhou"


def _garantir_tabela_whatsapp(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS whatsapp_aniversarios (
            id_cadastro   INTEGER NOT NULL,
            ano           INTEGER NOT NULL,
            data_ref      TEXT NOT NULL,
            telefone      TEXT DEFAULT '',
            status        TEXT NOT NULL,
            tentativas    INTEGER NOT NULL DEFAULT 1,
            detalhe       TEXT DEFAULT '',
            atualizado_em TEXT NOT NULL,
            PRIMARY KEY (id_cadastro, ano)
        )
    """)


def _db_whatsapp(slug, criar=True):
    db = _base._tenant_db(slug)
    if not db.exists():
        if not criar:
            return None
        _base.inicializar_tenant(slug)
    return db


def reservar_whatsapp(slug, id_cadastro, ano, data_ref, telefone, agora_iso,
                      max_tentativas=MAX_TENTATIVAS_WHATSAPP, espera_s=ESPERA_RETENTATIVA_S):
    """Reserva o envio do ano ANTES de chamar a Evolution (assim um reinicio nunca repete a mensagem).

    Devolve True so para quem pode enviar agora: primeira vez, ou nova tentativa depois de uma
    falha (no maximo max_tentativas, com espera de espera_s segundos entre elas).
    Um registro 'enviando' que ficou preso (processo caiu) NUNCA e reenviado.
    """
    import datetime as _dt

    limite = (_dt.datetime.fromisoformat(agora_iso) - _dt.timedelta(seconds=espera_s)).isoformat(timespec="seconds")
    with _base._conn(_db_whatsapp(slug)) as conn:
        _garantir_tabela_whatsapp(conn)
        cur = conn.execute(
            "INSERT OR IGNORE INTO whatsapp_aniversarios "
            "(id_cadastro, ano, data_ref, telefone, status, tentativas, atualizado_em) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            (int(id_cadastro), int(ano), data_ref, telefone, STATUS_ENVIANDO, agora_iso),
        )
        if cur.rowcount == 1:
            return True
        cur = conn.execute(
            "UPDATE whatsapp_aniversarios SET status=?, tentativas=tentativas+1, telefone=?, atualizado_em=? "
            "WHERE id_cadastro=? AND ano=? AND status=? AND tentativas<? AND atualizado_em<=?",
            (STATUS_ENVIANDO, telefone, agora_iso, int(id_cadastro), int(ano), STATUS_FALHOU,
             int(max_tentativas), limite),
        )
        return cur.rowcount == 1


def marcar_whatsapp(slug, id_cadastro, ano, status, detalhe, agora_iso):
    with _base._conn(_db_whatsapp(slug)) as conn:
        _garantir_tabela_whatsapp(conn)
        conn.execute(
            "UPDATE whatsapp_aniversarios SET status=?, detalhe=?, atualizado_em=? WHERE id_cadastro=? AND ano=?",
            (status, str(detalhe or "")[:200], agora_iso, int(id_cadastro), int(ano)),
        )


def liberar_whatsapp(slug, id_cadastro, ano):
    """Desfaz a reserva de um envio que nem chegou a ser tentado (ex.: chave da Evolution invalida)."""
    with _base._conn(_db_whatsapp(slug)) as conn:
        _garantir_tabela_whatsapp(conn)
        conn.execute(
            "UPDATE whatsapp_aniversarios SET tentativas=tentativas-1, status=? "
            "WHERE id_cadastro=? AND ano=? AND tentativas>1",
            (STATUS_FALHOU, int(id_cadastro), int(ano)),
        )
        conn.execute(
            "DELETE FROM whatsapp_aniversarios WHERE id_cadastro=? AND ano=? AND tentativas<=1 AND status=?",
            (int(id_cadastro), int(ano), STATUS_ENVIANDO),
        )


def ids_whatsapp_bloqueados(slug, ano, agora_iso, max_tentativas=MAX_TENTATIVAS_WHATSAPP,
                            espera_s=ESPERA_RETENTATIVA_S):
    """Membros que NAO devem entrar na fila agora: ja enviados no ano, em envio, ou com falha recente/esgotada."""
    import datetime as _dt

    db = _db_whatsapp(slug, criar=False)
    if db is None:
        return set()
    limite = (_dt.datetime.fromisoformat(agora_iso) - _dt.timedelta(seconds=espera_s)).isoformat(timespec="seconds")
    with _base._conn(db) as conn:
        _garantir_tabela_whatsapp(conn)
        rows = conn.execute(
            "SELECT id_cadastro FROM whatsapp_aniversarios WHERE ano=? AND NOT ("
            "status=? AND tentativas<? AND atualizado_em<=?)",
            (int(ano), STATUS_FALHOU, int(max_tentativas), limite),
        ).fetchall()
    return {int(r[0]) for r in rows}


def contar_whatsapp_no_dia(slug, dia_iso):
    """Quantos envios foram feitos (ou reservados) no dia, para o limite diario."""
    db = _db_whatsapp(slug, criar=False)
    if db is None:
        return 0
    with _base._conn(db) as conn:
        _garantir_tabela_whatsapp(conn)
        row = conn.execute(
            "SELECT COUNT(*) FROM whatsapp_aniversarios WHERE substr(atualizado_em, 1, 10)=? AND status IN (?, ?)",
            (dia_iso, STATUS_ENVIADO, STATUS_ENVIANDO),
        ).fetchone()
    return int(row[0])


def listar_whatsapp_recentes(slug, limite=30):
    db = _db_whatsapp(slug, criar=False)
    if db is None:
        return []
    with _base._conn(db) as conn:
        _garantir_tabela_whatsapp(conn)
        rows = conn.execute(
            "SELECT w.id_cadastro, w.ano, w.data_ref, w.telefone, w.status, w.tentativas, w.detalhe, "
            "w.atualizado_em, c.nome FROM whatsapp_aniversarios w "
            "LEFT JOIN cadastros c ON c.id_cadastro = w.id_cadastro "
            "ORDER BY w.atualizado_em DESC LIMIT ?",
            (int(limite),),
        ).fetchall()
    return [dict(r) for r in rows]


def listar_slugs_ativos():
    """Igrejas ativas no master.db (o mesmo banco do sistema)."""
    with _base._conn(_base.MASTER_DB) as conn:
        rows = conn.execute("SELECT slug FROM igrejas WHERE ativa=1 ORDER BY slug").fetchall()
    return [r[0] for r in rows]
