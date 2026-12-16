"""API do FielMordomo: membros, aniversariantes e envio de mensagens de aniversario.

Autenticacao: cabecalho X-API-Key com a chave da igreja (ver api/chaves.py).
Escopos:
  leitura       -> membros e aniversariantes, sem telefone
  aniversarios  -> alem disso: telefones, previa e envio das mensagens de aniversario

Regras do envio: somente membros ATIVOS, sem opt-out, com telefone valido, e no maximo
uma mensagem por membro por dia. Sem confirmar=true nada e enviado.
"""
import datetime
import hashlib
import threading
import time

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Request
from pydantic import BaseModel, Field

from api.chaves import ESCOPOS, verificar_chave
from api.envio import obter_remetente
from data import repo_base as base
from data import repository as repo
from utils.aniversarios import (
    ASSINATURA_PADRAO,
    aniversariantes_do_mes,
    montar_mensagem_aniversario,
    normalizar_telefone,
    preparar_df_aniv,
)

app = FastAPI(
    title="FielMordomo API",
    version="1.1.0",
    description="Membros, aniversariantes e envio de mensagens de aniversario.",
)

LIMITE_REQUISICOES = 60          # por chave, por janela
JANELA_SEGUNDOS = 60
# Chaves erradas: cada verificacao custa caro (PBKDF2), entao as falhas tem
# limite por IP e por igreja ANTES de verificar a chave.
LIMITE_FALHAS_IP = 10
LIMITE_FALHAS_IGREJA = 30
JANELA_FALHAS_SEGUNDOS = 300
MAX_ENTRADAS_MEMORIA = 10_000
CHAVE_ASSINATURA = "assinatura_mensagens"

_contadores = {}
_falhas = {}
# Chaves ja verificadas: resumo da chave -> (slug, escopo, hash salvo). A cada
# uso confere so se o hash salvo continua o mesmo (consulta barata); gerar uma
# chave nova troca o hash e invalida a antiga na hora.
_chaves_validas = {}
_trava = threading.Lock()


def _resumo(chave: str) -> str:
    return hashlib.sha256(chave.encode("utf-8", "replace")).hexdigest()


def _podar(tabela: dict, janela: float, agora: float) -> None:
    if len(tabela) < MAX_ENTRADAS_MEMORIA:
        return
    for chave in [c for c, (inicio, _) in tabela.items() if agora - inicio >= janela]:
        del tabela[chave]
    if len(tabela) >= MAX_ENTRADAS_MEMORIA:
        tabela.clear()


def _contar(tabela: dict, chave: str, janela: float, somar: bool) -> int:
    """Quantidade na janela atual (somando 1 se somar=True)."""
    agora = time.monotonic()
    with _trava:
        inicio, quantidade = tabela.get(chave, (agora, 0))
        if agora - inicio >= janela:
            inicio, quantidade = agora, 0
        if somar:
            quantidade += 1
            _podar(tabela, janela, agora)
            tabela[chave] = (inicio, quantidade)
        return quantidade


def _limitar(chave: str) -> None:
    if _contar(_contadores, _resumo(chave), JANELA_SEGUNDOS, somar=True) > LIMITE_REQUISICOES:
        raise HTTPException(status_code=429, detail="Limite de requisicoes excedido. Tente em instantes.")


def _ip_requisicao(request: Request) -> str:
    ip = request.headers.get("cf-connecting-ip", "") or request.headers.get("true-client-ip", "")
    if not ip and request.client:
        ip = request.client.host or ""
    return ip.strip()


def _chave_em_cache(chave: str):
    resumo = _resumo(chave)
    with _trava:
        item = _chaves_validas.get(resumo)
    if not item:
        return None
    slug, escopo, hash_salvo = item
    if base.obter_config_igreja(slug, ESCOPOS[escopo], "") == hash_salvo and base.buscar_igreja_por_slug(slug):
        return slug, escopo
    with _trava:
        _chaves_validas.pop(resumo, None)
    return None


def _guardar_chave_valida(chave: str, slug: str, escopo: str) -> None:
    hash_salvo = base.obter_config_igreja(slug, ESCOPOS[escopo], "")
    with _trava:
        if len(_chaves_validas) >= MAX_ENTRADAS_MEMORIA:
            _chaves_validas.clear()
        _chaves_validas[_resumo(chave)] = (slug, escopo, hash_salvo)


def _verificar_com_limites(chave: str, slug: str, ip: str):
    verificado = _chave_em_cache(chave)
    if verificado is not None:
        return verificado
    chave_ip, chave_igreja = f"ip:{ip}", f"igreja:{slug}"
    if (_contar(_falhas, chave_ip, JANELA_FALHAS_SEGUNDOS, somar=False) >= LIMITE_FALHAS_IP
            or _contar(_falhas, chave_igreja, JANELA_FALHAS_SEGUNDOS, somar=False) >= LIMITE_FALHAS_IGREJA):
        raise HTTPException(status_code=429, detail="Muitas chaves invalidas. Tente mais tarde.")
    verificado = verificar_chave(chave)
    if verificado is None:
        _contar(_falhas, chave_ip, JANELA_FALHAS_SEGUNDOS, somar=True)
        _contar(_falhas, chave_igreja, JANELA_FALHAS_SEGUNDOS, somar=True)
        return None
    _guardar_chave_valida(chave, *verificado)
    return verificado


def _exige(*escopos):
    """Dependencia: exige chave de um dos escopos informados para a igreja do caminho."""

    def autenticar(
        request: Request,
        slug: str = Path(..., min_length=1, max_length=40),
        x_api_key: str = Header(default=""),
    ) -> str:
        if not x_api_key:
            raise HTTPException(status_code=401, detail="Informe a chave no cabecalho X-API-Key.")
        _limitar(x_api_key)
        verificado = _verificar_com_limites(
            x_api_key, slug.strip().lower(), _ip_requisicao(request)
        )
        if verificado is None:
            raise HTTPException(status_code=401, detail="Chave invalida.")
        slug_chave, escopo = verificado
        if slug_chave != slug.strip().lower():
            raise HTTPException(status_code=403, detail="Esta chave nao pertence a esta igreja.")
        if escopo not in escopos:
            raise HTTPException(status_code=403, detail="Esta chave nao tem permissao para este recurso.")
        return slug_chave

    return autenticar


autenticar_leitura = _exige("leitura", "aniversarios")
autenticar_aniversarios = _exige("aniversarios")
autenticar_biometria = _exige("biometria")


def _data_referencia(dia: str) -> datetime.date:
    if not dia:
        return datetime.date.today()
    try:
        return datetime.date.fromisoformat(dia)
    except ValueError:
        raise HTTPException(status_code=400, detail="Data invalida. Use AAAA-MM-DD.")


def _mascarar_telefone(telefone: str) -> str:
    return f"{'*' * (len(telefone) - 4)}{telefone[-4:]}" if telefone else ""


def _destinatarios(slug: str, dia: datetime.date):
    """Membros ativos com aniversario na data, sem opt-out e ainda sem envio no dia."""
    df = base.carregar_cadastros(slug)
    if df.empty:
        return [], []
    df = df[df["situacao"].fillna("").astype(str).str.upper() == "ATIVO"]
    if "opt_out_mensagens" in df.columns:
        df = df[df["opt_out_mensagens"].fillna(0).astype(int) != 1]
    aniv = preparar_df_aniv(df)
    if aniv.empty:
        return [], []
    do_dia = aniv[(aniv["dia_aniv"] == dia.day) & (aniv["mes_aniv"] == dia.month)]
    ja_enviados = repo.ids_ja_enviados(slug, dia.isoformat())

    igreja = base.buscar_igreja_por_slug(slug) or {}
    nome_igreja = igreja.get("nome", "")
    assinatura = base.obter_config_igreja(slug, CHAVE_ASSINATURA, ASSINATURA_PADRAO) or ASSINATURA_PADRAO

    prontos, ignorados = [], []
    for _, r in do_dia.sort_values("nome").iterrows():
        id_c = int(r["id_cadastro"])
        nome = str(r.get("nome", "") or "")
        if id_c in ja_enviados:
            continue
        telefone = normalizar_telefone(r.get("telefone", ""))
        if telefone is None:
            ignorados.append({"id_cadastro": id_c, "nome": nome, "motivo": "sem telefone valido"})
            continue
        texto = montar_mensagem_aniversario(nome, nome_igreja, str(r.get("sexo", "") or ""), assinatura)
        prontos.append({"id_cadastro": id_c, "nome": nome, "telefone": telefone, "mensagem": texto})
    return prontos, ignorados


class PresencaFacial(BaseModel):
    id_cadastro: int = Field(..., ge=1)
    id_evento: int = Field(..., ge=1)


@app.get("/v1/igrejas/{slug}/biometria/consentimentos-ativos", tags=["biometria"])
def biometria_consentimentos_ativos(
    slug: str = Path(..., min_length=1, max_length=40),
    slug_autenticado: str = Depends(autenticar_biometria),
):
    """Ids dos membros com consentimento vigente. O agente apaga os vetores dos demais."""
    return {"ids": repo.listar_consentimentos_ativos(slug_autenticado)}


@app.get("/v1/igrejas/{slug}/biometria/eventos-em-andamento", tags=["biometria"])
def biometria_eventos_em_andamento(
    slug: str = Path(..., min_length=1, max_length=40),
    slug_autenticado: str = Depends(autenticar_biometria),
):
    """Eventos ativos com captura habilitada e dentro da janela de check-in agora."""
    from modules.geo_frequencia import _ler_config_evento, _resultado_reconhecimento_facial

    eventos = repo.listar_geo_eventos(slug_autenticado, incluir_inativos=False)
    abertos = []
    for _, ev in eventos.iterrows():
        dados = ev.to_dict()
        config = _ler_config_evento(slug_autenticado, dados.get("id_evento"))
        presente, status, _ = _resultado_reconhecimento_facial(dados, config)
        if presente:
            abertos.append({
                "id_evento": int(dados["id_evento"]),
                "nome": str(dados.get("nome", "") or ""),
                "hora_inicio": str(config.get("hora_inicio", "") or ""),
                "status": status,
            })
    return {"eventos": abertos}


@app.post("/v1/igrejas/{slug}/biometria/presencas", tags=["biometria"], status_code=201)
def biometria_registrar_presenca(
    corpo: PresencaFacial,
    slug: str = Path(..., min_length=1, max_length=40),
    slug_autenticado: str = Depends(autenticar_biometria),
):
    """Registra presenca reconhecida pelo agente.

    Exige membro ativo, consentimento vigente e evento aberto.
    """
    from modules.geo_frequencia import _ler_config_evento, _resultado_reconhecimento_facial

    cadastros = base.carregar_cadastros(slug_autenticado)
    linha = cadastros[cadastros["id_cadastro"].astype(int) == corpo.id_cadastro] if not cadastros.empty else cadastros
    if linha.empty:
        raise HTTPException(status_code=404, detail="Cadastro nao encontrado.")
    registro = linha.iloc[0]
    if str(registro.get("tipo_cadastro", "") or "").strip().upper() != "MEMBRO":
        raise HTTPException(status_code=403, detail="Cadastro nao e de membro.")
    if str(registro.get("situacao", "") or "").strip().upper() != "ATIVO":
        raise HTTPException(status_code=403, detail="Membro inativo.")

    if corpo.id_cadastro not in repo.listar_consentimentos_ativos(slug_autenticado):
        raise HTTPException(status_code=403, detail="Membro sem consentimento biometrico vigente.")

    evento = repo.obter_geo_evento(slug_autenticado, corpo.id_evento)
    if not evento:
        raise HTTPException(status_code=404, detail="Evento nao encontrado.")
    config = _ler_config_evento(slug_autenticado, corpo.id_evento)
    presente, status, _ = _resultado_reconhecimento_facial(evento, config)
    if not presente:
        raise HTTPException(status_code=409, detail=status)

    repo.registrar_geo_presenca(
        slug=slug_autenticado,
        id_evento=corpo.id_evento,
        id_cadastro=corpo.id_cadastro,
        latitude=float(evento.get("latitude", 0) or 0),
        longitude=float(evento.get("longitude", 0) or 0),
        distancia_m=0.0,
        dentro_raio=True,
        presente=True,
        status=status,
    )
    return {"ok": True, "status": status}


class StatusCamera(BaseModel):
    situacao: str = Field(..., pattern="^(iniciando|ok|sem_imagem|falta_chave|erro)$")
    versao: str = Field(default="", max_length=40, pattern=r"^[0-9T:.+\-]*$")
    ip: str = Field(default="", max_length=15, pattern=r"^[0-9.]*$")
    mac: str = Field(default="", max_length=17, pattern="^[0-9A-F:]*$")


@app.get("/v1/igrejas/{slug}/biometria/camera", tags=["biometria"])
def biometria_camera(
    slug: str = Path(..., min_length=1, max_length=40),
    slug_autenticado: str = Depends(autenticar_biometria),
):
    """Endereco da camera cadastrado no site. Nao inclui a chave de acesso, que o site nao tem."""
    return {"camera": repo.obter_camera_entrada(slug_autenticado)}


@app.post("/v1/igrejas/{slug}/biometria/camera/status", tags=["biometria"])
def biometria_status_camera(
    corpo: StatusCamera,
    slug: str = Path(..., min_length=1, max_length=40),
    slug_autenticado: str = Depends(autenticar_biometria),
):
    repo.registrar_status_camera(slug_autenticado, corpo.situacao, corpo.versao, corpo.ip, corpo.mac)
    return {"ok": True}


@app.get("/v1/saude", tags=["sistema"])
def saude():
    return {"ok": True}


@app.get("/v1/igrejas/{slug}/membros", tags=["membros"])
def listar_membros(
    slug: str = Path(..., min_length=1, max_length=40),
    situacao: str = Query("", description="Filtra por situacao (ex.: ATIVO). Vazio = todas."),
    slug_autenticado: str = Depends(autenticar_leitura),
):
    df = base.carregar_cadastros(slug_autenticado)
    if df.empty:
        return {"igreja": slug_autenticado, "total": 0, "itens": []}
    df = df[df["tipo_cadastro"].fillna("").astype(str).str.upper() == "MEMBRO"]
    if situacao.strip():
        df = df[df["situacao"].fillna("").astype(str).str.upper() == situacao.strip().upper()]
    itens = [
        {
            "id_cadastro": int(r["id_cadastro"]),
            "nome": str(r.get("nome", "") or ""),
            "funcao": str(r.get("funcao", "") or ""),
            "situacao": str(r.get("situacao", "") or ""),
        }
        for _, r in df.iterrows()
    ]
    return {"igreja": slug_autenticado, "total": len(itens), "itens": itens}


@app.get("/v1/igrejas/{slug}/aniversariantes", tags=["membros"])
def listar_aniversariantes(
    slug: str = Path(..., min_length=1, max_length=40),
    mes: int = Query(default=0, ge=0, le=12, description="1 a 12. Zero = mes atual."),
    slug_autenticado: str = Depends(autenticar_leitura),
):
    mes_ref = mes or datetime.date.today().month
    df = preparar_df_aniv(base.carregar_cadastros(slug_autenticado))
    do_mes = aniversariantes_do_mes(df, mes_ref)
    itens = [
        {
            "id_cadastro": int(r["id_cadastro"]),
            "nome": str(r.get("nome", "") or ""),
            "dia": int(r["dia_aniv"]),
            "data": str(r["aniv_str"]),
            "idade": int(r["idade"]),
        }
        for _, r in do_mes.iterrows()
    ] if not do_mes.empty else []
    return {"igreja": slug_autenticado, "mes": mes_ref, "total": len(itens), "itens": itens}


@app.get("/v1/igrejas/{slug}/aniversarios/destinatarios", tags=["aniversarios"])
def destinatarios(
    slug: str = Path(..., min_length=1, max_length=40),
    dia: str = Query("", description="Data AAAA-MM-DD. Vazio = hoje."),
    slug_autenticado: str = Depends(autenticar_aniversarios),
):
    data_ref = _data_referencia(dia)
    prontos, ignorados = _destinatarios(slug_autenticado, data_ref)
    return {
        "igreja": slug_autenticado,
        "data": data_ref.isoformat(),
        "total": len(prontos),
        "itens": prontos,
        "ignorados": ignorados,
    }


@app.post("/v1/igrejas/{slug}/aniversarios/envios", tags=["aniversarios"])
def enviar_aniversarios(
    slug: str = Path(..., min_length=1, max_length=40),
    dia: str = Query("", description="Data AAAA-MM-DD. Vazio = hoje."),
    confirmar: bool = Query(False, description="So envia se for true. Padrao: somente previa."),
    slug_autenticado: str = Depends(autenticar_aniversarios),
    remetente=Depends(obter_remetente),
):
    data_ref = _data_referencia(dia)
    prontos, ignorados = _destinatarios(slug_autenticado, data_ref)

    if not confirmar:
        return {
            "modo": "previa",
            "igreja": slug_autenticado,
            "data": data_ref.isoformat(),
            "total": len(prontos),
            "itens": [
                {"id_cadastro": i["id_cadastro"], "nome": i["nome"],
                 "telefone": _mascarar_telefone(i["telefone"]), "mensagem": i["mensagem"]}
                for i in prontos
            ],
            "ignorados": ignorados,
            "aviso": "Nada foi enviado. Repita com confirmar=true para enviar.",
        }

    resultados = []
    for item in prontos:
        if not repo.reservar_envio(slug_autenticado, item["id_cadastro"], data_ref.isoformat(), item["telefone"]):
            resultados.append({"id_cadastro": item["id_cadastro"], "nome": item["nome"], "status": "ja_enviado"})
            continue
        try:
            ok = remetente.enviar(item["telefone"], item["mensagem"])
        except Exception:
            ok = False
        if not ok:
            repo.cancelar_reserva_envio(slug_autenticado, item["id_cadastro"], data_ref.isoformat())
        resultados.append({"id_cadastro": item["id_cadastro"], "nome": item["nome"],
                           "status": "enviado" if ok else "falhou"})

    return {
        "modo": "envio",
        "igreja": slug_autenticado,
        "data": data_ref.isoformat(),
        "enviados": sum(1 for r in resultados if r["status"] == "enviado"),
        "falhas": sum(1 for r in resultados if r["status"] == "falhou"),
        "ja_enviados": sum(1 for r in resultados if r["status"] == "ja_enviado"),
        "ignorados": ignorados,
        "itens": resultados,
    }
