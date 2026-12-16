"""Loop do agente: le a camera, reconhece rostos e registra presenca na nuvem."""
import logging
import time

import cv2

from agente_facial import camera_remota
from agente_facial.api_cliente import ErroApi, RespostaInvalida
from agente_facial.regras import Cooldown, escolher_evento
from utils.reconhecimento_facial import identificar_membro
from utils.reconhecimento_facial_modelo import extrair_vetores

LOGGER = logging.getLogger("agente_facial")
INTERVALO_EVENTO_S = 30          # quanto tempo reaproveitar a consulta de eventos abertos
ESPERA_RECONEXAO_S = 5
INTERVALO_CAMERA_S = 120         # busca no site (e no config.json) se a camera mudou
INTERVALO_MINIMO_STATUS_S = 15   # mudanca de situacao e avisada antes, com este intervalo
ESPERA_RESPOSTA_INVALIDA_S = 60  # espera antes de tentar de novo quando a resposta nao e da API


def abrir_camera(url: str):
    cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    if not cap.isOpened():
        cap.release()
        return None
    return cap


def sincronizar(cfg, banco, api) -> None:
    """Apaga vetores de quem perdeu o consentimento. Em caso de falha de rede, nao apaga nada."""
    try:
        ids = api.consentimentos_ativos()
    except RespostaInvalida as ex:
        LOGGER.error("Sincronizacao adiada: %s", ex)
        return
    except (ErroApi, OSError) as ex:
        LOGGER.warning("Sincronizacao adiada (API indisponivel): %s", ex)
        return
    apagados = banco.manter_somente(ids)
    if apagados:
        LOGGER.info("Vetores apagados por revogacao de consentimento: %d", apagados)


def executar(cfg, banco, api, camera=abrir_camera, max_leituras=None) -> None:
    """Loop principal. `camera` e `max_leituras` existem para teste; em uso normal ficam padrao."""
    cooldown = Cooldown(cfg.cooldown_min * 60)
    leituras = 0
    sincronizar(cfg, banco, api)
    ultima_sync = time.monotonic()
    ultima_amostra = 0.0
    evento_cache = (0.0, None)
    pausa_api_ate = 0.0  # enquanto a resposta nao for da API, nao consulta de novo

    cap = None
    situacao, situacao_enviada, ultima_camera = "iniciando", None, None
    while True:
        if max_leituras is not None and leituras >= max_leituras:
            return
        if cfg.caminho:
            espera = INTERVALO_CAMERA_S if situacao == situacao_enviada else INTERVALO_MINIMO_STATUS_S
            if ultima_camera is None or time.monotonic() - ultima_camera >= espera:
                situacao_enviada = situacao
                if camera_remota.atualizar(cfg, api, situacao):
                    LOGGER.info("A camera mudou. Reconectando.")
                    if cap is not None:
                        cap.release()
                        cap = None
                    situacao = "iniciando"
                ultima_camera = time.monotonic()
        if cap is None:
            cap = camera(cfg.rtsp_url)
            if cap is None:
                situacao = "sem_imagem"
                LOGGER.warning("Camera indisponivel. Nova tentativa em %ds.", ESPERA_RECONEXAO_S)
                time.sleep(ESPERA_RECONEXAO_S)
                continue
            LOGGER.info("Camera conectada.")

        ok, frame = cap.read()
        leituras += 1
        if not ok or frame is None:
            situacao = "sem_imagem"
            LOGGER.warning("Falha ao ler a camera. Reconectando.")
            cap.release()
            cap = None
            time.sleep(ESPERA_RECONEXAO_S)
            continue

        situacao = "ok"
        agora = time.monotonic()
        if agora - ultima_amostra < cfg.intervalo_amostragem_s:
            continue
        ultima_amostra = agora

        if agora - ultima_sync >= cfg.intervalo_sincronizacao_min * 60:
            sincronizar(cfg, banco, api)
            ultima_sync = agora

        templates = banco.todos()
        if not templates:
            continue
        vetores = extrair_vetores(frame)
        if not vetores:
            continue

        if agora < pausa_api_ate:
            continue

        if agora - evento_cache[0] >= INTERVALO_EVENTO_S:
            try:
                evento_cache = (agora, escolher_evento(api.eventos_em_andamento(), cfg.id_evento))
            except RespostaInvalida as ex:
                LOGGER.error("%s Nova tentativa em %ds.", ex, ESPERA_RESPOSTA_INVALIDA_S)
                pausa_api_ate = agora + ESPERA_RESPOSTA_INVALIDA_S
                evento_cache = (agora, None)
            except (ErroApi, OSError) as ex:
                LOGGER.warning("Nao foi possivel consultar eventos: %s", ex)
                evento_cache = (agora, None)
        evento = evento_cache[1]
        if evento is None:
            continue

        for vetor in vetores:
            id_cadastro = identificar_membro(vetor, templates)
            if id_cadastro is None:
                continue
            chave = (id_cadastro, evento["id_evento"])
            if not cooldown.pode(chave, agora):
                continue
            try:
                resposta = api.registrar_presenca(id_cadastro, evento["id_evento"])
            except RespostaInvalida as ex:
                LOGGER.error("Presenca nao registrada (membro %s): %s Nova tentativa em %ds.",
                             id_cadastro, ex, ESPERA_RESPOSTA_INVALIDA_S)
                pausa_api_ate = time.monotonic() + ESPERA_RESPOSTA_INVALIDA_S
                break
            except ErroApi as ex:
                LOGGER.warning("Presenca nao registrada (membro %s): %s", id_cadastro, ex)
                continue
            except OSError as ex:
                LOGGER.warning("Sem conexao para registrar presenca: %s", ex)
                continue
            cooldown.marcar(chave, agora)
            LOGGER.info("Presenca registrada: membro %s, evento %s (%s)",
                        id_cadastro, evento["id_evento"], resposta.get("status", ""))
