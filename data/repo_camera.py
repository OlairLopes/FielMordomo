"""Dominio: camera da entrada (reconhecimento facial).

Guarda so o endereco da camera na rede da igreja e o ultimo aviso do agente. A
chave de acesso da camera nunca passa por aqui: fica no computador da igreja."""
import datetime
import json

from agente_facial.camera import normalizar_mac, validar_ip, validar_porta
from data.repo_base import LOGGER, obter_config_igreja, salvar_config_igreja

CHAVE_CAMERA = "camera_entrada"
CHAVE_CAMERA_STATUS = "camera_entrada_status"
SITUACOES_CAMERA = ("iniciando", "ok", "sem_imagem", "falta_chave", "erro")


def _agora_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _ler(slug: str, chave: str) -> dict:
    try:
        dados = json.loads(obter_config_igreja(slug, chave, "") or "{}")
    except ValueError:
        LOGGER.warning("Configuracao %s invalida.", chave)
        return {}
    return dados if isinstance(dados, dict) else {}


def obter_camera_entrada(slug: str) -> dict:
    return _ler(slug, CHAVE_CAMERA)


def salvar_camera_entrada(slug, ip, mac, rtmp=False, porta="", alta_resolucao=False, ip_computador="") -> dict:
    ip, mac = validar_ip(ip), normalizar_mac(mac)
    if not mac:
        raise ValueError("Informe o endereço MAC. Ele confirma que é a mesma câmera quando o IP muda.")
    if rtmp:
        try:
            ip_computador = validar_ip(ip_computador)
        except ValueError:
            raise ValueError("IP do computador inválido. Use o IP dele na rede local da igreja.") from None
        if ip_computador == ip:
            raise ValueError("O IP do computador não pode ser igual ao da câmera.")
    dados = {
        "ip": ip, "mac": mac, "rtmp": bool(rtmp), "porta": validar_porta(porta),
        "alta_resolucao": bool(alta_resolucao), "ip_computador": ip_computador if rtmp else "",
        "versao": _agora_iso(),
    }
    salvar_config_igreja(slug, CHAVE_CAMERA, json.dumps(dados))
    return dados


def obter_status_camera(slug: str) -> dict:
    return _ler(slug, CHAVE_CAMERA_STATUS)


def registrar_status_camera(slug, situacao, versao="", ip="", mac="") -> None:
    if situacao not in SITUACOES_CAMERA:
        raise ValueError("Situacao da camera invalida.")
    salvar_config_igreja(slug, CHAVE_CAMERA_STATUS, json.dumps({
        "situacao": situacao, "versao": versao, "ip": ip, "mac": mac, "em": _agora_iso(),
    }))
