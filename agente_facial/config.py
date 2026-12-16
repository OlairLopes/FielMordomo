"""Configuracao do agente. O arquivo config.json contem a chave da API e a senha
da camera: nao versionar (ver config.exemplo.json)."""
import json
from dataclasses import dataclass


@dataclass
class Config:
    slug: str
    api_url: str
    chave: str
    rtsp_url: str
    banco_local: str = "agente_facial/vetores.db"
    intervalo_amostragem_s: float = 1.0
    cooldown_min: int = 10
    intervalo_sincronizacao_min: int = 10
    id_evento: int | None = None
    caminho: str = ""  # de onde foi lido; permite aplicar a camera cadastrada no site


OBRIGATORIOS = ("slug", "api_url", "chave", "rtsp_url")


def carregar(caminho: str) -> Config:
    with open(caminho, encoding="utf-8") as f:
        dados = json.load(f)
    faltando = [c for c in OBRIGATORIOS if not str(dados.get(c, "")).strip()]
    if faltando:
        raise ValueError(f"Configuracao incompleta: {', '.join(faltando)}")
    campos = {k: v for k, v in dados.items() if k in Config.__dataclass_fields__}
    campos["caminho"] = str(caminho)
    return Config(**campos)
