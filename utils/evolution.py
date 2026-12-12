"""Cliente minimo da Evolution API (WhatsApp), usado pelos avisos de aniversario.

URL, chave e instancia vem SOMENTE de variaveis de ambiente (configuradas no Render):
    EVOLUTION_URL        endereco do servidor Evolution (ex.: https://servidor)
    EVOLUTION_API_KEY    chave da API (nunca vai para o codigo, banco, log ou tela)
    EVOLUTION_INSTANCIA  nome da instancia conectada ao WhatsApp da igreja

Nenhuma funcao daqui escreve a chave em log ou em mensagem de erro.
"""
import logging
import os
import re
from dataclasses import dataclass
from urllib.parse import quote

import requests

LOGGER = logging.getLogger(__name__)

TEMPO_LIMITE_S = 30
ATRASO_DIGITACAO_MS = 1500


@dataclass(frozen=True)
class ConfigEvolution:
    url: str
    api_key: str
    instancia: str

    @property
    def configurada(self) -> bool:
        return bool(self.url and self.api_key and self.instancia)

    def __repr__(self):  # nunca expor a chave em logs/tracebacks
        return f"ConfigEvolution(url={self.url!r}, instancia={self.instancia!r}, api_key=***)"


def config_do_ambiente(env=None) -> ConfigEvolution:
    env = os.environ if env is None else env
    return ConfigEvolution(
        url=str(env.get("EVOLUTION_URL", "") or "").strip().rstrip("/"),
        api_key=str(env.get("EVOLUTION_API_KEY", "") or "").strip(),
        instancia=str(env.get("EVOLUTION_INSTANCIA", "") or "").strip(),
    )


def _limpar(texto, cfg, limite=140):
    texto = re.sub(r"\s+", " ", str(texto or "")).strip()
    if cfg.api_key:
        texto = texto.replace(cfg.api_key, "***")
    return texto[:limite]


def _mensagem_de_erro(dados):
    if not isinstance(dados, dict):
        return ""
    resposta = dados.get("response")
    msg = dados.get("message") or (resposta.get("message") if isinstance(resposta, dict) else "")
    return msg if isinstance(msg, str) else str(msg or "")


def _cabecalhos(cfg):
    return {"apikey": cfg.api_key, "Content-Type": "application/json"}


class ClienteEvolution:
    """Fala com a Evolution API. Todos os metodos devolvem dados simples e nunca levantam erro de rede."""

    def __init__(self, cfg: ConfigEvolution, timeout=TEMPO_LIMITE_S):
        self.cfg = cfg
        self.timeout = timeout

    def estado(self) -> str:
        """Estado da conexao da instancia: 'open' (conectada), 'close', 'connecting' ou 'erro'."""
        url = f"{self.cfg.url}/instance/connectionState/{quote(self.cfg.instancia, safe='')}"
        try:
            r = requests.get(url, headers=_cabecalhos(self.cfg), timeout=self.timeout)
            dados = r.json() if r.status_code == 200 else {}
        except (requests.RequestException, ValueError):
            LOGGER.warning("Evolution: nao foi possivel consultar o estado da conexao.")
            return "erro"
        if not isinstance(dados, dict):
            return "erro"
        interno = dados.get("instance")
        origem = interno if isinstance(interno, dict) else dados
        return str(origem.get("state") or "erro")

    def enviar(self, numero: str, texto: str):
        """Envia texto. Devolve (ok, detalhe, fatal).

        fatal=True quando repetir nao adianta (chave invalida, instancia inexistente): quem chama deve parar.
        Sucesso = HTTP 2xx e resposta com "key".
        """
        url = f"{self.cfg.url}/message/sendText/{quote(self.cfg.instancia, safe='')}"
        corpo = {"number": numero, "text": texto, "delay": ATRASO_DIGITACAO_MS}
        try:
            r = requests.post(url, headers=_cabecalhos(self.cfg), json=corpo, timeout=self.timeout)
        except requests.RequestException as exc:
            return False, f"falha de rede ({type(exc).__name__})", False
        try:
            dados = r.json()
        except ValueError:
            dados = None
        if 200 <= r.status_code < 300 and (
            (isinstance(dados, dict) and "key" in dados) or (dados is None and '"key"' in (r.text or ""))
        ):
            return True, "enviado", False
        detalhe = f"HTTP {r.status_code}"
        msg = _mensagem_de_erro(dados)
        if msg:
            detalhe += f": {_limpar(msg, self.cfg)}"
        return False, detalhe, r.status_code in (401, 403, 404)
