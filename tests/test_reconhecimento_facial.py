"""Regra de decisao do casamento facial (sem camera nem modelo)."""
from utils.reconhecimento_facial import LIMIAR_PADRAO, distancia_cosseno, identificar_membro


def test_distancia_cosseno_de_vetores_iguais_e_zero():
    assert abs(distancia_cosseno([1.0, 2.0], [2.0, 4.0])) < 1e-9


def test_distancia_cosseno_de_vetores_ortogonais_e_um():
    assert abs(distancia_cosseno([1.0, 0.0], [0.0, 1.0]) - 1.0) < 1e-9


def test_vetor_nulo_nao_casa():
    assert distancia_cosseno([0.0, 0.0], [1.0, 0.0]) == 1.0


def test_identifica_o_membro_mais_proximo():
    templates = {1: [1.0, 0.0], 2: [0.0, 1.0]}
    assert identificar_membro([0.9, 0.1], templates) == 1


def test_rosto_desconhecido_retorna_none():
    templates = {1: [1.0, 0.0]}
    # Quase ortogonal ao template: similaridade abaixo do limiar.
    assert identificar_membro([0.1, 1.0], templates) is None


def test_limiar_corresponde_a_similaridade_do_sface():
    assert abs(LIMIAR_PADRAO - (1 - 0.363)) < 1e-9


def test_sem_templates_retorna_none():
    assert identificar_membro([1.0, 0.0], {}) is None


def test_empate_entre_membros_retorna_none():
    templates = {1: [1.0, 0.0], 2: [1.0, 0.0]}
    assert identificar_membro([1.0, 0.0], templates) is None


def test_vetor_de_outro_tamanho_e_ignorado():
    templates = {1: [1.0, 0.0, 0.0], 2: [1.0, 0.0]}
    assert identificar_membro([1.0, 0.0], templates) == 2
