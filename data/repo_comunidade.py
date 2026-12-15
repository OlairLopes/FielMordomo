"""Dominio: comunidade (mural de avisos, area do membro, boas-vindas e respostas aos pedidos).

Tudo grava no MESMO banco SQLite de cada igreja (data/tenants/<slug>.db), usado pelo
sistema, pela pagina publica e pelo app instalavel. Nenhum envio automatico acontece
aqui: as mensagens sao montadas para a igreja enviar manualmente.
"""
import datetime
import sqlite3

import pandas as pd

from data.repo_base import (
    _conn, _garantir_colunas_cadastros, _garantir_tabela_config_igreja, _garantir_tabelas_comunidade,
    _garantir_tabelas_pedidos_oracao, _garantir_tabelas_visitantes, _read_sql_query_formatado,
    _tenant_db, inicializar_tenant, sanitizar
)

# ─── Mural de avisos ────────────────────────────────────────────────────
PUBLICOS_AVISO = ("Publico", "Membros")
ROTULOS_PUBLICO_AVISO = {"Publico": "Todos (página pública)", "Membros": "Somente membros"}


def _hoje_iso(hoje=None):
    if hoje is None:
        return datetime.date.today().isoformat()
    return hoje.isoformat() if hasattr(hoje, "isoformat") else str(hoje)


def _db(slug):
    db = _tenant_db(slug)
    if not db.exists():
        inicializar_tenant(slug)
    return db


def salvar_aviso(
    slug,
    titulo,
    mensagem,
    publico="Membros",
    data_inicio=None,
    data_fim="",
    fixado=False,
    ativo=True,
    autor="",
    id_aviso=None,
):
    titulo = sanitizar(titulo or "")
    mensagem = sanitizar(mensagem or "")
    publico = str(publico or "").strip()
    if len(titulo) < 3:
        raise ValueError("Informe o titulo do aviso.")
    if len(mensagem) < 5:
        raise ValueError("Escreva a mensagem do aviso.")
    if len(titulo) > 120:
        raise ValueError("O titulo do aviso deve ter no maximo 120 caracteres.")
    if len(mensagem) > 4000:
        raise ValueError("A mensagem do aviso deve ter no maximo 4000 caracteres.")
    if publico not in PUBLICOS_AVISO:
        raise ValueError("Publico do aviso invalido.")
    inicio = _hoje_iso(data_inicio)
    fim = _hoje_iso(data_fim) if data_fim else ""
    if fim and fim < inicio:
        raise ValueError("A data final do aviso nao pode ser anterior a data inicial.")
    dados = (titulo, mensagem, publico, int(bool(fixado)), inicio, fim, int(bool(ativo)), sanitizar(autor or ""))
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_comunidade(conn)
        if id_aviso:
            cur = conn.execute(
                """UPDATE avisos_igreja
                   SET titulo=?, mensagem=?, publico=?, fixado=?, data_inicio=?, data_fim=?,
                       ativo=?, autor=?, atualizado_em=datetime('now')
                   WHERE id_aviso=?""",
                dados + (int(id_aviso),),
            )
            if cur.rowcount == 0:
                raise ValueError("Aviso nao encontrado.")
            return int(id_aviso)
        cur = conn.execute(
            """INSERT INTO avisos_igreja
               (titulo, mensagem, publico, fixado, data_inicio, data_fim, ativo, autor)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            dados,
        )
        return int(cur.lastrowid)


def listar_avisos(slug, somente_vigentes=False, incluir_membros=True, hoje=None):
    """Lista os avisos do mural. Vigente = ativo e dentro do periodo (data_fim vazia = sem fim)."""
    where = []
    params = []
    if somente_vigentes:
        dia = _hoje_iso(hoje)
        where.append("ativo=1 AND data_inicio<=? AND (COALESCE(data_fim,'')='' OR data_fim>=?)")
        params += [dia, dia]
    if not incluir_membros:
        where.append("publico='Publico'")
    filtro = f"WHERE {' AND '.join(where)}" if where else ""
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_comunidade(conn)
        return _read_sql_query_formatado(
            f"""SELECT id_aviso, titulo, mensagem, publico, fixado, data_inicio, data_fim,
                       ativo, autor, criado_em, atualizado_em
                FROM avisos_igreja
                {filtro}
                ORDER BY fixado DESC, data_inicio DESC, id_aviso DESC""",
            conn,
            params=params,
        )


def excluir_aviso(slug, id_aviso):
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_comunidade(conn)
        conn.execute("DELETE FROM avisos_igreja WHERE id_aviso=?", (int(id_aviso),))
        return True


# ─── Resposta para quem fez o pedido ────────────────────────────────────
TIPOS_ORACAO = {"Pedido de oracao", "Agradecimento"}
TIPOS_ATENDIMENTO_LIDERANCA = {
    "Aconselhamento",
    "Visita pastoral",
    "Solicitacao de visita pastoral",
    "Solicitacao de atendimento no gabinete",
}
CANAIS_RESPOSTA = (
    "WhatsApp (link manual)",
    "WhatsApp da igreja (Evolution)",
    "Telefone",
    "Pessoalmente",
)
_STATUS_PEDIDO = {"Novo", "Em acompanhamento", "Orado", "Visitado", "Arquivado"}


def _primeiro_nome(nome):
    partes = str(nome or "").strip().split()
    return partes[0].title() if partes else ""


def modelo_resposta_pedido(tipo_pedido, nome="", igreja=""):
    """Texto sugerido para a igreja responder quem fez o pedido (pode ser editado antes de salvar)."""
    primeiro = _primeiro_nome(nome) or "irmão(ã)"
    assinatura = f"\n\n{igreja}" if str(igreja or "").strip() else ""
    tipo = str(tipo_pedido or "")
    if tipo == "Agradecimento":
        corpo = (
            f"Paz do Senhor, {primeiro}! Recebemos o seu agradecimento e a igreja "
            "glorificou a Deus junto com você. Deus abençoe!"
        )
    elif tipo == "Aconselhamento":
        corpo = (
            f"Paz do Senhor, {primeiro}! Recebemos o seu pedido de aconselhamento. "
            "A liderança vai conversar com você. Responda esta mensagem com o melhor dia e horário."
        )
    elif tipo in {"Visita pastoral", "Solicitacao de visita pastoral"}:
        corpo = (
            f"Paz do Senhor, {primeiro}! Recebemos o seu pedido de visita pastoral. "
            "Vamos combinar a visita com você. Qual o melhor dia e horário?"
        )
    elif tipo == "Solicitacao de atendimento no gabinete":
        corpo = (
            f"Paz do Senhor, {primeiro}! Recebemos o seu pedido de atendimento no gabinete. "
            "Vamos confirmar com você o dia e o horário do atendimento."
        )
    else:
        corpo = (
            f"Paz do Senhor, {primeiro}! Passando para avisar que a igreja orou pelo seu pedido. "
            "Continuamos em oração com você. Deus abençoe!"
        )
    return corpo + assinatura


def obter_pedido_oracao(slug, id_pedido):
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_pedidos_oracao(conn)
        row = conn.execute(
            """SELECT id_pedido, id_cadastro, congregacao, nome_membro, telefone, tipo_pedido,
                      motivo_oracao, pedido, privacidade, status, criado_em,
                      resposta, respondido_em, respondido_por, resposta_enviada_em, resposta_canal
               FROM pedidos_oracao WHERE id_pedido=?""",
            (int(id_pedido),),
        ).fetchone()
    return dict(row) if row else None


def responder_pedido_oracao(slug, id_pedido, resposta, respondido_por="", novo_status=None):
    """Grava a resposta da igreja/liderança. A pessoa ve a resposta na Area do membro
    (se for membro) e a igreja pode enviar pelo WhatsApp manualmente."""
    resposta = sanitizar(resposta or "")
    if len(resposta) < 5:
        raise ValueError("Escreva a resposta para quem fez o pedido.")
    if len(resposta) > 2000:
        raise ValueError("A resposta deve ter no maximo 2000 caracteres.")
    if novo_status is not None and novo_status not in _STATUS_PEDIDO:
        raise ValueError("Status de pedido invalido.")
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_pedidos_oracao(conn)
        sets = "resposta=?, respondido_em=datetime('now'), respondido_por=?, atualizado_em=datetime('now')"
        params = [resposta, sanitizar(respondido_por or "")]
        if novo_status:
            sets += ", status=?"
            params.append(novo_status)
        cur = conn.execute(
            f"UPDATE pedidos_oracao SET {sets} WHERE id_pedido=?",
            params + [int(id_pedido)],
        )
        if cur.rowcount == 0:
            raise ValueError("Pedido nao encontrado.")
        return True


def marcar_resposta_enviada(slug, id_pedido, canal):
    canal = str(canal or "").strip()
    if canal not in CANAIS_RESPOSTA:
        raise ValueError("Canal de envio invalido.")
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_pedidos_oracao(conn)
        row = conn.execute(
            "SELECT COALESCE(resposta,'') AS resposta FROM pedidos_oracao WHERE id_pedido=?",
            (int(id_pedido),),
        ).fetchone()
        if not row:
            raise ValueError("Pedido nao encontrado.")
        if not row["resposta"]:
            raise ValueError("Grave a resposta antes de marcar como enviada.")
        conn.execute(
            """UPDATE pedidos_oracao
               SET resposta_enviada_em=datetime('now'), resposta_canal=?, atualizado_em=datetime('now')
               WHERE id_pedido=?""",
            (canal, int(id_pedido)),
        )
        return True


def listar_pedidos_do_membro(slug, id_cadastro, limite=50):
    """Somente os pedidos do proprio membro (identificado pelo CPF)."""
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_pedidos_oracao(conn)
        rows = conn.execute(
            """SELECT id_pedido, criado_em, tipo_pedido, motivo_oracao, pedido, status,
                      COALESCE(resposta,'') AS resposta, COALESCE(respondido_em,'') AS respondido_em
               FROM pedidos_oracao
               WHERE id_cadastro=?
               ORDER BY criado_em DESC, id_pedido DESC
               LIMIT ?""",
            (int(id_cadastro), int(limite)),
        ).fetchall()
    return [dict(r) for r in rows]


# ─── Boas-vindas para quem chega ────────────────────────────────────────
CHAVE_MODELO_BOAS_VINDAS = "boas_vindas_modelo"
CHAVE_BASE_BOAS_VINDAS = "boas_vindas_id_cadastro_base"
MODELO_BOAS_VINDAS_PADRAO = (
    "Paz do Senhor, {primeiro_nome}! Que alegria ter você conosco na {igreja}. "
    "Seja muito bem-vindo(a)! Conte com a nossa família na fé para o que precisar. Deus abençoe!"
)
CANAIS_BOAS_VINDAS = (
    "WhatsApp (link manual)",
    "WhatsApp da igreja (Evolution)",
    "Telefone",
    "Pessoalmente",
)
ORIGENS_BOAS_VINDAS = ("Visitante", "Membro")


def montar_mensagem_boas_vindas(modelo, nome, igreja=""):
    modelo = str(modelo or "").strip() or MODELO_BOAS_VINDAS_PADRAO
    nome = str(nome or "").strip()
    texto = modelo.replace("{primeiro_nome}", _primeiro_nome(nome) or "irmão(ã)")
    texto = texto.replace("{nome}", nome.title() if nome else "irmão(ã)")
    texto = texto.replace("{igreja}", str(igreja or "").strip() or "nossa igreja")
    return texto


def obter_modelo_boas_vindas(slug):
    with _conn(_db(slug)) as conn:
        _garantir_tabela_config_igreja(conn)
        row = conn.execute(
            "SELECT valor FROM config_igreja WHERE chave=?", (CHAVE_MODELO_BOAS_VINDAS,)
        ).fetchone()
    return (row["valor"] if row and row["valor"] else "") or MODELO_BOAS_VINDAS_PADRAO


def salvar_modelo_boas_vindas(slug, modelo):
    modelo = str(modelo or "").strip()
    if len(modelo) < 10:
        raise ValueError("Escreva a mensagem de boas-vindas.")
    if len(modelo) > 1500:
        raise ValueError("A mensagem de boas-vindas deve ter no maximo 1500 caracteres.")
    with _conn(_db(slug)) as conn:
        _garantir_tabela_config_igreja(conn)
        conn.execute(
            "INSERT OR REPLACE INTO config_igreja (chave, valor) VALUES (?, ?)",
            (CHAVE_MODELO_BOAS_VINDAS, modelo),
        )


def _base_novos_membros(conn):
    """Na primeira vez, guarda o maior id de cadastro: so quem for cadastrado DEPOIS
    entra como 'novo cadastro' (a membresia antiga nao recebe boas-vindas de uma vez)."""
    _garantir_tabela_config_igreja(conn)
    row = conn.execute(
        "SELECT valor FROM config_igreja WHERE chave=?", (CHAVE_BASE_BOAS_VINDAS,)
    ).fetchone()
    if row and str(row["valor"] or "").strip().isdigit():
        return int(row["valor"])
    maximo = conn.execute("SELECT COALESCE(MAX(id_cadastro), 0) AS m FROM cadastros").fetchone()["m"]
    conn.execute(
        "INSERT OR REPLACE INTO config_igreja (chave, valor) VALUES (?, ?)",
        (CHAVE_BASE_BOAS_VINDAS, str(int(maximo or 0))),
    )
    return int(maximo or 0)


def _tabela_existe(conn, nome):
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nome,)
    ).fetchone())


def listar_chegadas(slug, dias=60, hoje=None):
    """Quem chegou recentemente e merece boas-vindas.

    - Visitantes registrados nos ultimos <dias> dias.
    - Membros ativos com ocorrencia de ENTRADA no historico do membro nos ultimos <dias>
      dias (conversao, batismo, reconciliacao, retorno de afastamento, transferencia recebida).
    - Membros ativos cadastrados depois que este recurso foi aberto pela primeira vez.
    Cada linha traz se as boas-vindas ja foram registradas (e por qual canal).
    """
    dia_ref = datetime.date.fromisoformat(_hoje_iso(hoje))
    desde = (dia_ref - datetime.timedelta(days=int(dias))).isoformat()
    linhas = []
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_comunidade(conn)
        _garantir_tabelas_visitantes(conn)
        _garantir_colunas_cadastros(conn)
        base = _base_novos_membros(conn)
        for r in conn.execute(
            """SELECT id_visitante, data, nome_visitante, COALESCE(telefone,'') AS telefone, departamento
               FROM visitantes_cultos WHERE data>=? AND data<=?
               ORDER BY data DESC, id_visitante DESC""",
            (desde, dia_ref.isoformat()),
        ).fetchall():
            linhas.append({
                "origem": "Visitante",
                "id_ref": int(r["id_visitante"]),
                "nome": r["nome_visitante"],
                "telefone": r["telefone"],
                "data_chegada": r["data"],
                "motivo": f"Visitou o culto ({r['departamento']})" if r["departamento"] else "Visitou o culto",
                "opt_out": 0,
            })
        membros = {}
        if _tabela_existe(conn, "historico_membros"):
            for r in conn.execute(
                """SELECT h.id_cadastro, MAX(h.data_ocorrencia) AS data, c.nome, c.telefone,
                          COALESCE(c.opt_out_mensagens,0) AS opt_out,
                          (SELECT h2.ocorrencia FROM historico_membros h2
                            WHERE h2.id_cadastro=h.id_cadastro AND h2.categoria='Entrada'
                            ORDER BY h2.data_ocorrencia DESC, h2.id_historico DESC LIMIT 1) AS ocorrencia
                   FROM historico_membros h
                   JOIN cadastros c ON c.id_cadastro=h.id_cadastro
                   WHERE h.categoria='Entrada' AND h.data_ocorrencia>=? AND h.data_ocorrencia<=?
                         AND UPPER(TRIM(c.tipo_cadastro))='MEMBRO' AND UPPER(TRIM(c.situacao))='ATIVO'
                   GROUP BY h.id_cadastro""",
                (desde, dia_ref.isoformat()),
            ).fetchall():
                membros[int(r["id_cadastro"])] = {
                    "origem": "Membro",
                    "id_ref": int(r["id_cadastro"]),
                    "nome": r["nome"],
                    "telefone": r["telefone"] or "",
                    "data_chegada": r["data"],
                    "motivo": r["ocorrencia"] or "Entrada no histórico",
                    "opt_out": int(r["opt_out"] or 0),
                }
        for r in conn.execute(
            """SELECT id_cadastro, nome, telefone, COALESCE(opt_out_mensagens,0) AS opt_out
               FROM cadastros
               WHERE id_cadastro>? AND UPPER(TRIM(tipo_cadastro))='MEMBRO'
                     AND UPPER(TRIM(situacao))='ATIVO'""",
            (base,),
        ).fetchall():
            membros.setdefault(int(r["id_cadastro"]), {
                "origem": "Membro",
                "id_ref": int(r["id_cadastro"]),
                "nome": r["nome"],
                "telefone": r["telefone"] or "",
                "data_chegada": "",
                "motivo": "Novo cadastro de membro",
                "opt_out": int(r["opt_out"] or 0),
            })
        linhas.extend(membros.values())
        registros = {
            (r["origem"], int(r["id_ref"])): (r["criado_em"], r["canal"])
            for r in conn.execute("SELECT origem, id_ref, criado_em, canal FROM boas_vindas_registros").fetchall()
        }
    for linha in linhas:
        enviado, canal = registros.get((linha["origem"], linha["id_ref"]), ("", ""))
        linha["boas_vindas_em"] = enviado or ""
        linha["boas_vindas_canal"] = canal or ""
    colunas = ["origem", "id_ref", "nome", "telefone", "data_chegada", "motivo", "opt_out",
               "boas_vindas_em", "boas_vindas_canal"]
    df = pd.DataFrame(linhas, columns=colunas)
    if not df.empty:
        df = df.sort_values(["boas_vindas_em", "data_chegada"], ascending=[True, False]).reset_index(drop=True)
    return df


def registrar_boas_vindas(slug, origem, id_ref, nome="", canal="", observacao="", registrado_por=""):
    """Marca que a igreja deu as boas-vindas. Devolve False se ja estava registrado."""
    origem = str(origem or "").strip()
    canal = str(canal or "").strip()
    if origem not in ORIGENS_BOAS_VINDAS:
        raise ValueError("Origem invalida.")
    if canal not in CANAIS_BOAS_VINDAS:
        raise ValueError("Canal invalido.")
    with _conn(_db(slug)) as conn:
        _garantir_tabelas_comunidade(conn)
        try:
            conn.execute(
                """INSERT INTO boas_vindas_registros
                   (origem, id_ref, nome, canal, observacao, registrado_por)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (origem, int(id_ref), sanitizar(nome or ""), canal, sanitizar(observacao or ""),
                 sanitizar(registrado_por or "")),
            )
        except sqlite3.IntegrityError:
            return False
        return True


# ─── Area do membro ─────────────────────────────────────────────────────
def dados_area_membro(slug, id_cadastro, hoje=None):
    """Junta, para um membro ja identificado pelo CPF, a agenda, o mural e os proprios pedidos."""
    from data.repo_eventos import listar_eventos_publicos

    dia = _hoje_iso(hoje)
    return {
        "eventos": listar_eventos_publicos(slug, incluir_membros=True, data_inicio=dia),
        "avisos": listar_avisos(slug, somente_vigentes=True, incluir_membros=True, hoje=dia),
        "pedidos": listar_pedidos_do_membro(slug, id_cadastro),
    }
