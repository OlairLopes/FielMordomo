"""Horario das respostas da comunidade exibido no horario de Brasilia.

O SQLite grava respondido_em e resposta_enviada_em com datetime('now'), que e UTC.
A exibicao (Area do membro e tela de resposta da lideranca) converte para Brasilia (UTC-3),
sem mudar o que fica gravado no banco.
"""
import datetime

from tests.test_comunidade import _igreja, banco  # noqa: F401  (fixture banco)
from data import repository as repo
from utils.helpers import horario_utc_para_brasilia


def test_converte_utc_para_brasilia():
    assert horario_utc_para_brasilia("2026-12-15 22:30:00") == "2026-12-15 19:30:00"
    assert horario_utc_para_brasilia("2026-12-15 22:30:00", 16) == "2026-12-15 19:30"
    # vira o dia para tras
    assert horario_utc_para_brasilia("2026-12-16 01:10:05") == "2026-12-15 22:10:05"


def test_valores_vazios_ou_invalidos_nao_quebram():
    assert horario_utc_para_brasilia("") == ""
    assert horario_utc_para_brasilia(None) == ""
    assert horario_utc_para_brasilia("-") == "-"


def test_area_do_membro_mostra_resposta_no_horario_de_brasilia(banco):
    from modules.area_membro import html_pedidos

    slug = _igreja()
    pid = repo.registrar_pedido_oracao(slug, None, "Oracao pela minha mae no hospital",
                                       nome_manual="Rita", telefone_manual="62999990000")
    repo.responder_pedido_oracao(slug, pid, "A igreja orou por voce.", respondido_por="Pastor")
    pedido = dict(repo.obter_pedido_oracao(slug, pid))
    gravado = pedido["respondido_em"]
    esperado = (datetime.datetime.strptime(gravado, "%Y-%m-%d %H:%M:%S")
                - datetime.timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")

    html = html_pedidos([pedido])
    assert f"Resposta da igreja ({esperado})" in html
    if esperado != gravado[:16]:
        assert f"({gravado[:16]})" not in html
    # o banco continua em UTC, como foi gravado
    assert repo.obter_pedido_oracao(slug, pid)["respondido_em"] == gravado


def test_area_do_membro_converte_registro_antigo_em_utc():
    from modules.area_membro import html_pedidos

    html = html_pedidos([{"tipo_pedido": "Pedido de oracao", "pedido": "p", "status": "Orado",
                          "resposta": "Oramos", "respondido_em": "2026-12-15 13:00:00",
                          "criado_em": "2026-12-14 09:00:00", "motivo_oracao": ""}])
    assert "Resposta da igreja (2026-12-15 10:00)" in html
