"""
Definicao dos planos do FielMordomo e regras de acesso.
"""

PLANOS = {
    "basico": {
        "nome": "Basico",
        "preco_mensal": 29.90,
        "limite_membros": 50,
        "lancamento_lote": False,
        "backup_automatico": False,
        "cor": "#64748B",
        "cor_fim": "#475569",
    },
    "profissional": {
        "nome": "Profissional",
        "preco_mensal": 59.90,
        "limite_membros": 250,
        "lancamento_lote": True,
        "backup_automatico": True,
        "cor": "#1D9E75",
        "cor_fim": "#0F6E56",
    },
    "premium": {
        "nome": "Premium",
        "preco_mensal": 90.90,
        "limite_membros": None,
        "lancamento_lote": True,
        "backup_automatico": True,
        "cor": "#D4AF37",
        "cor_fim": "#9C7317",
    },
}


def _slug_plano(plano) -> str:
    return str(plano or "basico").strip().lower()


# Preco mensal ajustavel no Painel do Administrador (aba Planos), guardado em
# config_sistema. Sem ajuste, vale o preco_mensal acima. Cache curto para nao
# ir ao banco a cada tela.
_CHAVE_PRECO = "preco_plano_{}"
_CACHE_SEGUNDOS = 30
_cache_precos = {"ate": 0.0, "valores": {}}


def formatar_preco(valor) -> str:
    texto = f"{float(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}/mês"


def _precos_ajustados() -> dict:
    import time
    agora = time.monotonic()
    if agora < _cache_precos["ate"]:
        return _cache_precos["valores"]
    valores = {}
    try:
        from data.repo_acesso import obter_config
        for slug in PLANOS:
            bruto = str(obter_config(_CHAVE_PRECO.format(slug), "") or "").strip()
            if bruto:
                valores[slug] = float(bruto)
    except Exception:  # banco indisponivel: usa os precos padrao
        valores = {}
    _cache_precos.update(ate=agora + _CACHE_SEGUNDOS, valores=valores)
    return valores


def preco_mensal(slug_plano) -> float:
    slug = _slug_plano(slug_plano)
    slug = slug if slug in PLANOS else "basico"
    return _precos_ajustados().get(slug, PLANOS[slug]["preco_mensal"])


def definir_preco_plano(slug_plano, valor):
    """Ajusta o preco mensal do plano. Valor None volta ao preco padrao."""
    from data.repo_acesso import salvar_config
    slug = _slug_plano(slug_plano)
    if slug not in PLANOS:
        raise ValueError("Plano invalido.")
    if valor is None:
        texto = ""
    else:
        valor = round(float(valor), 2)
        if valor < 0:
            raise ValueError("O preco nao pode ser negativo.")
        texto = f"{valor:.2f}"
    salvar_config(_CHAVE_PRECO.format(slug), texto)
    _cache_precos["ate"] = 0.0


def obter_plano(slug_plano):
    slug = _slug_plano(slug_plano)
    slug = slug if slug in PLANOS else "basico"
    return {**PLANOS[slug], "preco": formatar_preco(preco_mensal(slug))}


def pode_cadastrar_membro(plano, qtd_atual):
    limite = obter_plano(plano)["limite_membros"]
    if limite is None:
        return True
    return max(0, int(qtd_atual or 0)) < limite


def texto_limite(plano):
    limite = obter_plano(plano)["limite_membros"]
    return "ilimitado" if limite is None else str(limite)


def tem_lancamento_lote(plano):
    return obter_plano(plano)["lancamento_lote"]


def tem_backup_automatico(plano):
    return obter_plano(plano)["backup_automatico"]


def proximo_plano(plano):
    slug = _slug_plano(plano)
    if slug == "basico":
        return "profissional"
    return "premium"
