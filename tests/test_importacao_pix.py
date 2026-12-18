"""Importacao de dizimos via Pix: linhas sem valor nao sao importadas nem listadas."""
import pandas as pd
import pytest

from modules import lancamentos as mod


@pytest.mark.parametrize("texto, esperado", [
    ("100,00", 100.0), ("R$ 1.234,56", 1234.56), ("50.5", 50.5),
    ("", 0.0), (None, 0.0), ("0,00", 0.0), ("R$ -", 0.0), ("abc", 0.0),
    ("-100,00", -100.0), ("(30,00)", -30.0),
])
def test_valor_importacao(texto, esperado):
    assert mod._valor_importacao(texto) == esperado


def test_linhas_sem_valor_ficam_de_fora():
    membros = pd.DataFrame([{"id_cadastro": 1, "nome": "Ana Souza", "tipo_cadastro": "Membro"}])
    arquivo = pd.DataFrame([
        {"data": "04/06/2026", "membro": "Ana Souza", "valor": "100,00"},
        {"data": "05/06/2026", "membro": "Ana Souza", "valor": "0,00"},
        {"data": "06/06/2026", "membro": "Ana Souza", "valor": ""},
        {"data": "07/06/2026", "membro": "Ana Souza", "valor": None},
        {"data": "08/06/2026", "membro": "Ana Souza", "valor": "-20,00"},
        {"data": "09/06/2026", "membro": "Fulano", "valor": "10,00"},
    ])
    preview, lancamentos, sem_valor = mod._preparar_importacao_dizimos_pix(
        arquivo, membros, pd.DataFrame(), "data", "membro", "valor")
    assert sem_valor == 4
    assert list(preview["Linha"]) == [1, 6]
    assert list(preview["Status"]) == ["Pronto", "Ignorado"]
    assert [(l.valor, l.nome_cadastro) for l in lancamentos] == [(100.0, "Ana Souza")]


def test_arquivo_so_com_valores_zerados():
    preview, lancamentos, sem_valor = mod._preparar_importacao_dizimos_pix(
        pd.DataFrame([{"data": "04/06/2026", "membro": "Ana", "valor": "0"}]),
        pd.DataFrame(columns=["id_cadastro", "nome", "tipo_cadastro"]), pd.DataFrame(),
        "data", "membro", "valor")
    assert preview.empty and "Status" in preview.columns and lancamentos == [] and sem_valor == 1
