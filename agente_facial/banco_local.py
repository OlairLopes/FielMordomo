"""Banco local com os vetores faciais. Fica so neste computador."""
import datetime
import json
import sqlite3


class BancoVetores:
    def __init__(self, caminho: str):
        self._caminho = caminho
        with self._conn() as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS templates (
                       id_cadastro INTEGER PRIMARY KEY,
                       vetor_json  TEXT NOT NULL,
                       criado_em   TEXT NOT NULL)"""
            )

    def _conn(self):
        return sqlite3.connect(self._caminho)

    def salvar(self, id_cadastro: int, vetor) -> None:
        agora = datetime.datetime.now().isoformat(timespec="seconds")
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO templates (id_cadastro, vetor_json, criado_em) VALUES (?, ?, ?)
                   ON CONFLICT(id_cadastro) DO UPDATE SET
                       vetor_json=excluded.vetor_json, criado_em=excluded.criado_em""",
                (int(id_cadastro), json.dumps([float(x) for x in vetor]), agora),
            )

    def todos(self) -> dict:
        with self._conn() as conn:
            rows = conn.execute("SELECT id_cadastro, vetor_json FROM templates").fetchall()
        return {int(i): json.loads(v) for i, v in rows}

    def manter_somente(self, ids_permitidos) -> int:
        """Apaga os vetores de quem nao esta na lista (consentimento revogado). Retorna quantos apagou."""
        permitidos = {int(i) for i in ids_permitidos}
        with self._conn() as conn:
            atuais = [int(r[0]) for r in conn.execute("SELECT id_cadastro FROM templates").fetchall()]
            remover = [i for i in atuais if i not in permitidos]
            conn.executemany("DELETE FROM templates WHERE id_cadastro=?", [(i,) for i in remover])
        return len(remover)
