"""Regra de presenca pelo reconhecimento facial na entrada (sem camera)."""
import datetime

from modules.geo_frequencia import _resultado_reconhecimento_facial


def _evento(**extra):
    base = {"ativo": 1, "captura_habilitada": 1, "latitude": -16.0, "longitude": -49.0}
    base.update(extra)
    return base


def test_evento_ativo_e_habilitado_registra_presenca():
    presente, status, _ = _resultado_reconhecimento_facial(_evento())
    assert presente is True
    assert status.startswith("Presente por reconhecimento facial")


def test_evento_inativo_nao_registra():
    presente, status, _ = _resultado_reconhecimento_facial(_evento(ativo=0))
    assert presente is False
    assert status == "Evento inativo"


def test_captura_desabilitada_nao_registra():
    presente, status, _ = _resultado_reconhecimento_facial(_evento(captura_habilitada=0))
    assert presente is False
    assert status == "Captura desabilitada"
