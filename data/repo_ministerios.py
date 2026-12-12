"""Dominio: ministerios (sede e congregacoes) e plano por ministerio.

Cada igreja continua sendo uma conta separada (login e dados proprios). O
ministerio agrupa as contas: uma sede e varias congregacoes.

O "Ministerio Principal" (MINISTERIO_PADRAO_SLUG) e o grupo automatico das
igrejas sem ministerio proprio: nao tem sede nem plano, porque reune igrejas
que nao tem relacao entre si.
"""
from data import repo_base as _base
from data.repo_base import _conn, _garantir_ministerio_padrao, sanitizar
from utils.planos import PLANOS


def _garantir_coluna_plano_ministerio(conn):
    colunas = {r[1] for r in conn.execute("PRAGMA table_info(ministerios)").fetchall()}
    if "plano" not in colunas:
        conn.execute("ALTER TABLE ministerios ADD COLUMN plano TEXT DEFAULT ''")


def _vinculo_da_igreja(conn, slug):
    _garantir_coluna_plano_ministerio(conn)
    return conn.execute(
        """SELECT m.id, m.nome, m.slug, COALESCE(m.plano, '') AS plano, m.ativo,
                  mi.tipo_unidade, i.plano AS plano_igreja
           FROM igrejas i
           JOIN ministerio_igrejas mi ON mi.igreja_id = i.id
           JOIN ministerios m ON m.id = mi.ministerio_id
           WHERE i.slug = ?""",
        (str(slug or ""),),
    ).fetchone()


def _ministerio_proprio(row):
    """True se o vinculo e com um ministerio criado de fato (ativo e nao o padrao)."""
    return bool(row) and bool(row["ativo"]) and row["slug"] != _base.MINISTERIO_PADRAO_SLUG


def ministerio_da_sede(slug):
    """Ministerio do qual a igreja e sede ({id, nome, slug}), ou None.

    Nunca devolve o Ministerio Principal: ele reune todas as igrejas sem
    ministerio proprio, e a 'sede' dele veria igrejas sem relacao entre si.
    """
    with _conn(_base.MASTER_DB) as conn:
        row = _vinculo_da_igreja(conn, slug)
    if not _ministerio_proprio(row) or row["tipo_unidade"] != "sede":
        return None
    return {"id": int(row["id"]), "nome": row["nome"], "slug": row["slug"]}


def plano_efetivo(slug, plano_igreja=None):
    """Plano que vale para a igreja: o do ministerio, se definido; senao o da propria igreja."""
    with _conn(_base.MASTER_DB) as conn:
        row = _vinculo_da_igreja(conn, slug)
    if _ministerio_proprio(row) and str(row["plano"] or "") in PLANOS:
        return row["plano"]
    if plano_igreja is None:
        plano_igreja = row["plano_igreja"] if row else "basico"
    plano = str(plano_igreja or "basico").strip().lower()
    return plano if plano in PLANOS else "basico"


def definir_plano_ministerio(ministerio_id, plano):
    """Define o plano do ministerio. Plano vazio: cada igreja volta a usar o proprio plano."""
    plano = str(plano or "").strip().lower()
    if plano and plano not in PLANOS:
        raise ValueError("Plano invalido.")
    with _conn(_base.MASTER_DB) as conn:
        _garantir_coluna_plano_ministerio(conn)
        row = conn.execute("SELECT slug FROM ministerios WHERE id=?", (int(ministerio_id),)).fetchone()
        if not row:
            raise ValueError("Ministerio nao encontrado.")
        if row["slug"] == _base.MINISTERIO_PADRAO_SLUG:
            raise ValueError("O Ministerio Principal nao tem plano proprio.")
        conn.execute("UPDATE ministerios SET plano=? WHERE id=?", (plano, int(ministerio_id)))


def desvincular_igreja_ministerio(igreja_id):
    """Tira a igreja do ministerio atual e devolve ao Ministerio Principal, como congregacao."""
    with _conn(_base.MASTER_DB) as conn:
        _garantir_ministerio_padrao(conn)
        padrao = conn.execute(
            "SELECT id FROM ministerios WHERE slug=?", (_base.MINISTERIO_PADRAO_SLUG,)
        ).fetchone()
        if not conn.execute("SELECT 1 FROM igrejas WHERE id=?", (int(igreja_id),)).fetchone():
            raise ValueError("Igreja nao encontrada.")
        conn.execute("DELETE FROM ministerio_igrejas WHERE igreja_id=?", (int(igreja_id),))
        conn.execute(
            """INSERT INTO ministerio_igrejas (ministerio_id, igreja_id, tipo_unidade)
               VALUES (?, ?, 'congregacao')""",
            (int(padrao["id"]), int(igreja_id)),
        )


def renomear_ministerio(ministerio_id, nome):
    """Troca o nome exibido do ministerio. O slug (identificador) nao muda."""
    nome = sanitizar(nome)
    if not nome:
        raise ValueError("Informe o nome do ministério.")
    with _conn(_base.MASTER_DB) as conn:
        if not conn.execute("SELECT 1 FROM ministerios WHERE id=?", (int(ministerio_id),)).fetchone():
            raise ValueError("Ministério não encontrado.")
        repetido = conn.execute(
            "SELECT 1 FROM ministerios WHERE lower(nome)=lower(?) AND id<>?",
            (nome, int(ministerio_id)),
        ).fetchone()
        if repetido:
            raise ValueError("Já existe um ministério com esse nome.")
        conn.execute("UPDATE ministerios SET nome=? WHERE id=?", (nome, int(ministerio_id)))
    return nome
