"""Casamento de vetores faciais (regra de decisao), sem dependencia de camera.

A captura da imagem e a geracao do vetor ficam em
utils/reconhecimento_facial_modelo.py. Aqui so se decide qual membro o vetor
representa, ou se nenhum.

Metrica: distancia de cosseno (1 - similaridade). O modelo SFace e calibrado
para similaridade de cosseno com limiar 0.363 (recomendacao do OpenCV), o que
equivale a distancia maxima de 1 - 0.363.
"""
import math

SIMILARIDADE_MINIMA = 0.363
LIMIAR_PADRAO = 1.0 - SIMILARIDADE_MINIMA


def distancia_cosseno(a, b):
    if len(a) != len(b):
        raise ValueError("Vetores de tamanhos diferentes.")
    norma_a = math.sqrt(sum(x * x for x in a))
    norma_b = math.sqrt(sum(y * y for y in b))
    if norma_a == 0 or norma_b == 0:
        return 1.0
    produto = sum(x * y for x, y in zip(a, b))
    return 1.0 - produto / (norma_a * norma_b)


def identificar_membro(vetor, templates, limiar=LIMIAR_PADRAO):
    """Retorna o id_cadastro do membro cujo vetor esta mais proximo de `vetor`.

    Retorna None quando:
      - nao ha templates;
      - a melhor distancia passa do limiar (rosto desconhecido);
      - dois membros empatam na melhor distancia (ambiguo, nao decide).
    """
    if not templates:
        return None

    melhores = []
    for id_cadastro, referencia in templates.items():
        if len(referencia) != len(vetor):
            continue
        melhores.append((distancia_cosseno(vetor, referencia), id_cadastro))

    if not melhores:
        return None

    melhores.sort()
    dist, id_cadastro = melhores[0]
    if dist > limiar:
        return None
    if len(melhores) > 1 and melhores[1][0] == dist:
        return None
    return id_cadastro
