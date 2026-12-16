"""Aplica neste computador a camera cadastrada no site (Monitoramento Geo > Camera).

A chave de acesso fica so aqui. Ela e reaproveitada apenas quando o site indica
a mesma camera (mesmo MAC, ou mesmo IP se o MAC nao foi salvo aqui)."""
import logging

from agente_facial import camera
from agente_facial.api_cliente import ErroApi

LOGGER = logging.getLogger("agente_facial")


def _aplicar(caminho, dados: dict, remoto: dict) -> str:
    """Grava a camera do site no config.json. Devolve '' ou o motivo de nao aplicar."""
    atual = camera.dados_da_camera(dados)
    ip, mac = camera.validar_ip(remoto.get("ip")), camera.normalizar_mac(remoto.get("mac"))
    ip_computador = ""
    if remoto.get("rtmp"):
        ip_computador = camera.validar_ip_computador(remoto.get("ip_computador"), ip)
        if not camera.configurar_mediamtx(ip):
            LOGGER.error("MediaMTX nao encontrado em %s: a camera RTMP nao foi aplicada.", camera.PASTA_MEDIAMTX)
            return "erro"
        url = camera.URL_LOCAL_RTMP
    else:
        mesma = atual["mac"] == mac if atual["mac"] else atual["ip"] == ip
        if atual["rtmp"] or not atual["chave"] or not mesma:
            return "falta_chave"
        url = camera.montar_url(
            ip, atual["chave"], bool(remoto.get("alta_resolucao")), atual["usuario"],
            camera.validar_porta(remoto.get("porta")))
    camera.salvar_camera(caminho, url, mac, ip, ip_computador, versao=str(remoto["versao"]))
    LOGGER.info("Camera atualizada pelo site: IP %s.", ip)
    return ""


def atualizar(cfg, api, situacao: str) -> bool:
    """Busca a camera do site, aplica e informa a situacao. True se a camera mudou
    (pelo site ou pela tela deste computador) e o agente deve reconectar."""
    try:
        dados = camera.ler_config(cfg.caminho)
    except (OSError, ValueError) as ex:
        LOGGER.warning("Nao foi possivel reler a configuracao: %s", type(ex).__name__)
        return False

    pendencia, falha = "", None
    try:
        remoto = api.camera()
        if remoto and remoto.get("versao") != dados.get("camera_versao", ""):
            try:
                pendencia = _aplicar(cfg.caminho, dados, remoto)
            except (OSError, ValueError, KeyError) as ex:
                LOGGER.error("Camera do site nao aplicada: %s", ex)
                pendencia = "erro"
            dados = camera.ler_config(cfg.caminho)
    except (ErroApi, OSError) as ex:
        falha = ex
        LOGGER.warning("Nao foi possivel consultar a camera no site: %s", ex)

    mudou = dados.get("rtsp_url") != cfg.rtsp_url
    cfg.rtsp_url = dados.get("rtsp_url")
    if falha is None:
        atual = camera.dados_da_camera(dados)
        try:
            api.informar_camera(
                pendencia or ("iniciando" if mudou else situacao),
                str(dados.get("camera_versao") or ""), atual["ip"], atual["mac"])
        except (ErroApi, OSError) as ex:
            LOGGER.warning("Nao foi possivel informar a situacao da camera: %s", ex)
    return mudou
