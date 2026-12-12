"""Parabens de aniversario por WhatsApp (Evolution API), sem custo extra e com seguranca contra banimento.

Regras:
- desligado por padrao; cada igreja liga/desliga na tela (config_igreja, no banco da propria igreja);
- so membros ATIVOS, sem opt-out, com telefone de celular valido; quem nao tem e ignorado;
- no maximo UMA mensagem por membro por ano (registrada no banco ANTES do envio: reiniciar o
  servidor nunca repete a mensagem);
- ritmo lento: pausa aleatoria de 20 a 60 s entre membros e limite diario (padrao 50);
- 3 falhas seguidas, WhatsApp desconectado ou chave invalida: o envio para na hora.
"""
import calendar
import datetime
import logging
import os
import random
import re
import threading
import time

from data import repo_aniversarios as repo
from data import repo_base as base
from utils.aniversarios import ASSINATURA_PADRAO, preparar_df_aniv, tratamento_por_sexo
from utils.evolution import ClienteEvolution, config_do_ambiente

LOGGER = logging.getLogger(__name__)

CHAVE_ATIVO = "wa_aniv_ativo"
CHAVE_MODELO = "wa_aniv_modelo"
CHAVE_LIMITE = "wa_aniv_limite_dia"
CHAVE_HORA = "wa_aniv_hora_inicio"
CHAVE_STATUS = "wa_aniv_ultimo_status"
CHAVE_ASSINATURA = "assinatura_mensagens"  # a mesma usada pela API /v1

LIMITE_DIA_PADRAO = 50
LIMITE_DIA_MAXIMO = 200
HORA_INICIO_PADRAO = 9
HORA_FIM = 20  # o envio automatico nao roda a noite
PAUSA_MIN_S = 20
PAUSA_MAX_S = 60
FALHAS_SEGUIDAS_MAX = 3
DIAS_ATRASO = 1  # alem do dia, recupera quem ficou pendente ontem (limite diario, servidor fora do ar)
TAMANHO_MAX_MODELO = 1000

MODELO_PADRAO = (
    "A paz do Senhor, {tratamento} {nome}!\n\n"
    "Neste dia especial, a família {igreja} se alegra por sua vida "
    "e deseja a você um feliz aniversário.\n\n"
    "Nossa oração é que Deus continue conduzindo seus passos, "
    "fortalecendo sua fé e concedendo saúde, paz e alegria.\n\n"
    "Parabéns por mais um ano de vida!\n\n"
    "{assinatura}."
)
VARIAVEIS = ("nome", "primeiro_nome", "tratamento", "igreja", "assinatura")

_PARTICULAS = {"da", "das", "de", "do", "dos", "e"}
_travas = {}
_travas_lock = threading.Lock()


# ── fuso e datas ────────────────────────────────────────────────────────────────

def agora_local():
    """Hora de Sao Paulo (ou do fuso em FIELMORDOMO_TZ), sem depender do fuso do servidor."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.datetime.now(ZoneInfo(os.environ.get("FIELMORDOMO_TZ", "America/Sao_Paulo"))).replace(tzinfo=None)
    except Exception:
        return datetime.datetime.utcnow() - datetime.timedelta(hours=3)


def _iso(agora):
    return agora.isoformat(timespec="seconds")


def faz_aniversario_em(nascimento, data):
    """True se 'nascimento' (date) faz aniversario em 'data'. Quem nasceu em 29/02 comemora em 28/02 nos anos comuns."""
    dia, mes = nascimento.day, nascimento.month
    if (mes, dia) == (2, 29) and not calendar.isleap(data.year):
        dia = 28
    return (data.month, data.day) == (mes, dia)


# ── telefone e mensagem ─────────────────────────────────────────────────────────

def _normalizar_um(parte):
    digitos = "".join(c for c in str(parte) if c.isdigit()).lstrip("0")
    if digitos.startswith("55") and len(digitos) in (12, 13):
        digitos = digitos[2:]
    if len(digitos) == 10 and digitos[2] in "6789":  # celular antigo sem o nono digito
        digitos = digitos[:2] + "9" + digitos[2:]
    if len(digitos) != 11:
        return None
    if not (11 <= int(digitos[:2]) <= 99) or digitos[1] == "0":  # DDD invalido
        return None
    if digitos[2] != "9":  # fixo nao tem WhatsApp
        return None
    if len(set(digitos[2:])) == 1:  # 999999999, 900000000...
        return None
    return "55" + digitos


def normalizar_whatsapp_br(telefone):
    """Devolve '55DDNNNNNNNNN' (celular com WhatsApp) ou None. Aceita varios numeros no campo (usa o 1o valido)."""
    for parte in re.split(r"[/;,|]|\s+ou\s+", str(telefone or "")):
        numero = _normalizar_um(parte)
        if numero:
            return numero
    return None


def mascarar(numero):
    numero = str(numero or "")
    return f"{'*' * max(len(numero) - 4, 0)}{numero[-4:]}"


def _nome_bonito(nome):
    nome = re.sub(r"\s+", " ", str(nome or "")).strip()
    if nome and (nome.isupper() or nome.islower()):
        palavras = [p.lower() if i and p.lower() in _PARTICULAS else p.capitalize()
                    for i, p in enumerate(nome.split(" "))]
        return " ".join(palavras)
    return nome


def validar_modelo(modelo):
    """Devolve mensagem de erro (str) ou '' se o modelo e valido. Precisa conter {nome} ou {primeiro_nome}."""
    modelo = str(modelo or "")
    if not modelo.strip():
        return "O modelo da mensagem não pode ficar vazio."
    if len(modelo) > TAMANHO_MAX_MODELO:
        return f"O modelo passou de {TAMANHO_MAX_MODELO} caracteres."
    if "{nome}" not in modelo and "{primeiro_nome}" not in modelo:
        return "O modelo precisa ter {nome} (ou {primeiro_nome}) para a mensagem sair personalizada."
    return ""


def montar_mensagem(modelo, nome, sexo="", igreja="", assinatura=ASSINATURA_PADRAO):
    """Preenche as variaveis {nome}, {primeiro_nome}, {tratamento}, {igreja}, {assinatura}. Outras chaves ficam como estao."""
    nome = _nome_bonito(nome)
    valores = {
        "nome": nome,
        "primeiro_nome": nome.split(" ")[0] if nome else "",
        "tratamento": tratamento_por_sexo(sexo),
        "igreja": str(igreja or ""),
        "assinatura": str(assinatura or ASSINATURA_PADRAO),
    }
    return re.sub(r"\{(" + "|".join(VARIAVEIS) + r")\}", lambda m: valores[m.group(1)], str(modelo or MODELO_PADRAO))


# ── configuracao por igreja ─────────────────────────────────────────────────────

def _inteiro(texto, padrao, minimo, maximo):
    try:
        valor = int(str(texto).strip())
    except (TypeError, ValueError):
        return padrao
    return max(minimo, min(maximo, valor))


def ler_config(slug):
    return {
        "ativo": base.obter_config_igreja(slug, CHAVE_ATIVO, "0") == "1",
        "modelo": base.obter_config_igreja(slug, CHAVE_MODELO, "") or MODELO_PADRAO,
        "limite_dia": _inteiro(base.obter_config_igreja(slug, CHAVE_LIMITE, ""), LIMITE_DIA_PADRAO, 1, LIMITE_DIA_MAXIMO),
        "hora_inicio": _inteiro(base.obter_config_igreja(slug, CHAVE_HORA, ""), HORA_INICIO_PADRAO, 0, HORA_FIM - 1),
        "ultimo_status": base.obter_config_igreja(slug, CHAVE_STATUS, ""),
    }


def salvar_config(slug, ativo, modelo, limite_dia, hora_inicio):
    """Salva a configuracao. Devolve '' se salvou ou a mensagem de erro de validacao."""
    erro = validar_modelo(modelo)
    if erro:
        return erro
    base.salvar_config_igreja(slug, CHAVE_ATIVO, "1" if ativo else "0")
    base.salvar_config_igreja(slug, CHAVE_MODELO, str(modelo))
    base.salvar_config_igreja(slug, CHAVE_LIMITE, str(_inteiro(limite_dia, LIMITE_DIA_PADRAO, 1, LIMITE_DIA_MAXIMO)))
    base.salvar_config_igreja(slug, CHAVE_HORA, str(_inteiro(hora_inicio, HORA_INICIO_PADRAO, 0, HORA_FIM - 1)))
    return ""


def _registrar_status(slug, agora, texto):
    try:
        base.salvar_config_igreja(slug, CHAVE_STATUS, f"{agora.strftime('%d/%m %H:%M')} - {texto}")
    except Exception:
        LOGGER.exception("WhatsApp aniversarios: nao foi possivel gravar o status.")


# ── quem recebe ─────────────────────────────────────────────────────────────────

def montar_fila(slug, agora=None, modelo=None):
    """Aniversariantes de hoje (e pendentes de ontem) que ainda podem receber a mensagem este ano.

    Devolve (fila, ignorados). fila: lista de dicts com id_cadastro, nome, telefone (55...), mensagem,
    data_ref, ano. Nao toca na rede e nao grava nada.
    """
    agora = agora or agora_local()
    hoje = agora.date()
    df = base.carregar_cadastros(slug)
    if df.empty or "situacao" not in df.columns:
        return [], []
    df = df[df["situacao"].fillna("").astype(str).str.upper() == "ATIVO"]
    if "opt_out_mensagens" in df.columns:
        df = df[df["opt_out_mensagens"].fillna(0).astype(int) != 1]
    aniv = preparar_df_aniv(df)
    if aniv.empty:
        return [], []

    igreja = (base.buscar_igreja_por_slug(slug) or {}).get("nome", "")
    assinatura = base.obter_config_igreja(slug, CHAVE_ASSINATURA, ASSINATURA_PADRAO) or ASSINATURA_PADRAO
    modelo = modelo or ler_config(slug)["modelo"]
    bloqueados = repo.ids_whatsapp_bloqueados(slug, hoje.year, _iso(agora))

    fila, ignorados, vistos = [], [], set()
    for atraso in range(DIAS_ATRASO + 1):
        data = hoje - datetime.timedelta(days=atraso)
        if data.year != hoje.year:  # virada de ano: nao mistura os registros de anos diferentes
            continue
        for _, r in aniv.sort_values("nome").iterrows():
            id_c = int(r["id_cadastro"])
            if id_c in bloqueados or id_c in vistos or not faz_aniversario_em(r["dt_nasc"], data):
                continue
            vistos.add(id_c)
            nome = str(r.get("nome", "") or "").strip()
            telefone = normalizar_whatsapp_br(r.get("telefone", ""))
            if not telefone:
                ignorados.append({"id_cadastro": id_c, "nome": nome, "motivo": "sem celular válido"})
                continue
            fila.append({
                "id_cadastro": id_c, "nome": nome, "telefone": telefone, "data_ref": data.isoformat(),
                "ano": data.year,
                "mensagem": montar_mensagem(modelo, nome, str(r.get("sexo", "") or ""), igreja, assinatura),
            })
    return fila, ignorados


# ── envio ───────────────────────────────────────────────────────────────────────

def cliente_do_ambiente():
    cfg = config_do_ambiente()
    return ClienteEvolution(cfg) if cfg.configurada else None


def _trava_da_igreja(slug):
    with _travas_lock:
        return _travas.setdefault(slug, threading.Lock())


def executar_envio(slug, *, agora=None, cliente=None, dormir=time.sleep, sortear=random.uniform, parar=None):
    """Envia os parabens pendentes da igreja, devagar. Bloqueia durante as pausas: rode fora da tela.

    Devolve um resumo: enviados, falhas, restantes (ainda na fila), ignorados e parada (motivo, se parou antes do fim).
    """
    agora_fixo = agora  # em producao e None: cada envio usa a hora real (as pausas passam o tempo)
    agora = agora or agora_local()
    resumo = {"enviados": 0, "falhas": 0, "restantes": 0, "ignorados": [], "parada": ""}
    cfg = ler_config(slug)
    if not cfg["ativo"]:
        resumo["parada"] = "Envio desligado para esta igreja."
        return resumo
    cliente = cliente or cliente_do_ambiente()
    if cliente is None:
        resumo["parada"] = "Evolution API não configurada no servidor (EVOLUTION_URL, EVOLUTION_API_KEY, EVOLUTION_INSTANCIA)."
        return resumo

    trava = _trava_da_igreja(slug)
    if not trava.acquire(blocking=False):
        resumo["parada"] = "Já existe um envio em andamento."
        return resumo
    try:
        fila, resumo["ignorados"] = montar_fila(slug, agora, cfg["modelo"])
        if not fila:
            return resumo
        vagas = cfg["limite_dia"] - repo.contar_whatsapp_no_dia(slug, agora.date().isoformat())
        if vagas <= 0:
            resumo["restantes"] = len(fila)
            resumo["parada"] = f"Limite diário de {cfg['limite_dia']} mensagens atingido."
            _registrar_status(slug, agora, resumo["parada"])
            return resumo
        estado = cliente.estado()
        if estado != "open":
            resumo["restantes"] = len(fila)
            resumo["parada"] = f"WhatsApp não está conectado na Evolution (estado: {estado})."
            _registrar_status(slug, agora, resumo["parada"])
            return resumo

        tentados, seguidas, primeiro = 0, 0, True
        for item in fila[:vagas]:
            if parar and parar():
                resumo["parada"] = "Envio interrompido."
                break
            if not primeiro:
                dormir(sortear(PAUSA_MIN_S, PAUSA_MAX_S))
            agora_item = agora_fixo or agora_local()
            if not repo.reservar_whatsapp(slug, item["id_cadastro"], item["ano"], item["data_ref"],
                                          item["telefone"], _iso(agora_item)):
                tentados += 1
                continue
            primeiro = False
            tentados += 1
            try:
                ok, detalhe, fatal = cliente.enviar(item["telefone"], item["mensagem"])
            except Exception:
                LOGGER.exception("WhatsApp aniversarios: erro inesperado ao enviar.")
                ok, detalhe, fatal = False, "erro inesperado", False
            if ok:
                repo.marcar_whatsapp(slug, item["id_cadastro"], item["ano"], repo.STATUS_ENVIADO, "enviado", _iso(agora_item))
                resumo["enviados"] += 1
                seguidas = 0
                LOGGER.info("WhatsApp aniversarios: enviado para %s.", mascarar(item["telefone"]))
                continue
            LOGGER.warning("WhatsApp aniversarios: falha para %s (%s).", mascarar(item["telefone"]), detalhe)
            if fatal:
                repo.liberar_whatsapp(slug, item["id_cadastro"], item["ano"])
                resumo["parada"] = f"Evolution recusou o envio ({detalhe}). Confira as variáveis no Render."
                break
            repo.marcar_whatsapp(slug, item["id_cadastro"], item["ano"], repo.STATUS_FALHOU, detalhe, _iso(agora_item))
            resumo["falhas"] += 1
            seguidas += 1
            if seguidas >= FALHAS_SEGUIDAS_MAX:
                resumo["parada"] = f"{FALHAS_SEGUIDAS_MAX} falhas seguidas ({detalhe}). Envio pausado."
                break
        resumo["restantes"] = max(len(fila) - tentados, 0)
        if not resumo["parada"] and resumo["restantes"] > 0:
            resumo["parada"] = f"Limite diário de {cfg['limite_dia']} mensagens atingido."
        _registrar_status(
            slug, agora,
            f"{resumo['enviados']} enviada(s), {resumo['falhas']} falha(s), {resumo['restantes']} na fila"
            + (f". {resumo['parada']}" if resumo["parada"] else "."),
        )
        return resumo
    finally:
        trava.release()


def envio_em_andamento(slug):
    trava = _trava_da_igreja(slug)
    if trava.acquire(blocking=False):
        trava.release()
        return False
    return True


def iniciar_envio_em_segundo_plano(slug, **kwargs):
    """Dispara executar_envio numa thread (a tela nao fica travada nas pausas). False se ja ha envio rodando."""
    if envio_em_andamento(slug):
        return False

    def _rodar():
        try:
            executar_envio(slug, **kwargs)
        except Exception:
            LOGGER.exception("WhatsApp aniversarios: envio em segundo plano falhou.")

    threading.Thread(target=_rodar, name=f"aniv-whatsapp-{slug}", daemon=True).start()
    return True
