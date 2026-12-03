"""Testes da captura facial com os modelos YuNet/SFace do OpenCV.

Os modelos (~39 MB) sao baixados em modelos_faciais/ na primeira execucao.
O teste de ponta a ponta so roda se a variavel FIELMORDOMO_FOTO_TESTE apontar
para uma foto com um unico rosto (de pessoa que autorizou o uso). A foto nao
deve ser versionada no repositorio.
"""
import os
import pathlib

import numpy as np
import pytest

from utils import reconhecimento_facial_modelo as modelo
from utils.reconhecimento_facial import identificar_membro

FOTO_REFERENCIA = pathlib.Path(os.environ.get("FIELMORDOMO_FOTO_TESTE", ""))


def test_modelos_sao_baixados_e_conferem_o_hash():
    modelo.garantir_modelos()
    for chave in modelo.MODELOS:
        assert modelo._caminho(chave).exists()
        assert modelo._sha256(modelo._caminho(chave)) == modelo.MODELOS[chave]["sha256"]


def test_sem_imagem_nao_extrai_vetor():
    assert modelo.extrair_vetor(None) is None
    assert modelo.decodificar_imagem(b"") is None


def test_imagem_sem_rosto_nao_extrai_vetor():
    tela_preta = np.zeros((240, 320, 3), dtype=np.uint8)
    assert modelo.extrair_vetor(tela_preta) is None


def test_bytes_invalidos_nao_decodificam():
    assert modelo.decodificar_imagem(b"nao-e-imagem") is None


@pytest.mark.skipif(not FOTO_REFERENCIA.is_file(), reason="defina FIELMORDOMO_FOTO_TESTE com o caminho da foto")
def test_mesma_pessoa_casa_consigo_mesma():
    imagem = modelo.decodificar_imagem(FOTO_REFERENCIA.read_bytes())
    vetor = modelo.extrair_vetor(imagem)
    assert vetor is not None and len(vetor) == 128
    assert identificar_membro(vetor, {7: vetor}) == 7
