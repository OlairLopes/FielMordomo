"""Captura facial local com os modelos YuNet (deteccao) e SFace (reconhecimento)
do OpenCV. Nada sai do computador da igreja, exceto o download dos modelos.

Os arquivos ONNX (~39 MB) ficam em modelos_faciais/ e nao vao para o git.
Na primeira utilizacao sao baixados e verificados por SHA-256.
"""
import functools
import hashlib
import logging
import os
import pathlib
import urllib.request

import cv2
import numpy as np

LOGGER = logging.getLogger(__name__)

PASTA_MODELOS = pathlib.Path(__file__).resolve().parents[1] / "modelos_faciais"

_BASE_URL = "https://github.com/opencv/opencv_zoo/raw/main/models"
MODELOS = {
    "deteccao": {
        "arquivo": "face_detection_yunet_2023mar.onnx",
        "url": f"{_BASE_URL}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "sha256": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    },
    "reconhecimento": {
        "arquivo": "face_recognition_sface_2021dec.onnx",
        "url": f"{_BASE_URL}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "sha256": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    },
}

# Confianca minima para considerar que ha um rosto na imagem.
CONFIANCA_ROSTO = 0.9


def _caminho(chave):
    return PASTA_MODELOS / MODELOS[chave]["arquivo"]


def _sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def garantir_modelos():
    """Baixa os modelos que faltam e confere o SHA-256 de cada um.
    Levanta RuntimeError se o arquivo baixado nao bater com o esperado."""
    PASTA_MODELOS.mkdir(parents=True, exist_ok=True)
    for chave, info in MODELOS.items():
        destino = _caminho(chave)
        if destino.exists() and _sha256(destino) == info["sha256"]:
            continue
        LOGGER.info("Baixando modelo facial (%s)...", chave)
        temporario = destino.with_suffix(".download")
        urllib.request.urlretrieve(info["url"], temporario)
        if _sha256(temporario) != info["sha256"]:
            os.remove(temporario)
            raise RuntimeError(f"Modelo facial '{chave}' com SHA-256 divergente.")
        os.replace(temporario, destino)


@functools.lru_cache(maxsize=1)
def _detector():
    garantir_modelos()
    return cv2.FaceDetectorYN.create(str(_caminho("deteccao")), "", (320, 320), CONFIANCA_ROSTO)


@functools.lru_cache(maxsize=1)
def _reconhecedor():
    garantir_modelos()
    return cv2.FaceRecognizerSF.create(str(_caminho("reconhecimento")), "")


def decodificar_imagem(bytes_imagem):
    """Converte bytes de uma imagem (ex.: st.camera_input) em matriz BGR."""
    if not bytes_imagem:
        return None
    return cv2.imdecode(np.frombuffer(bytes_imagem, np.uint8), cv2.IMREAD_COLOR)


def _reduzir(imagem_bgr, lado_maximo=640):
    """Reduz fotos grandes: rostos muito grandes (selfies de celular) nao sao
    detectados com confianca na resolucao original."""
    altura, largura = imagem_bgr.shape[:2]
    maior = max(altura, largura)
    if maior <= lado_maximo:
        return imagem_bgr
    escala = lado_maximo / maior
    return cv2.resize(imagem_bgr, None, fx=escala, fy=escala, interpolation=cv2.INTER_AREA)


def extrair_vetores(imagem_bgr):
    """Retorna um vetor facial para cada rosto detectado na imagem (pode ser lista vazia).

    Usado pelo agente da entrada, onde pode haver mais de uma pessoa no frame.
    """
    if imagem_bgr is None:
        return []
    imagem_bgr = _reduzir(imagem_bgr)
    altura, largura = imagem_bgr.shape[:2]
    detector = _detector()
    detector.setInputSize((largura, altura))
    _, rostos = detector.detect(imagem_bgr)
    if rostos is None or len(rostos) == 0:
        return []
    reconhecedor = _reconhecedor()
    vetores = []
    for rosto in rostos:
        alinhado = reconhecedor.alignCrop(imagem_bgr, rosto)
        caracteristicas = reconhecedor.feature(alinhado)
        vetores.append([float(x) for x in caracteristicas.flatten()])
    return vetores


def extrair_vetor(imagem_bgr):
    """Retorna o vetor facial de uma imagem com exatamente um rosto.

    Retorna None quando nao ha rosto ou ha mais de um (a captura deve ser refeita).
    """
    vetores = extrair_vetores(imagem_bgr)
    return vetores[0] if len(vetores) == 1 else None
