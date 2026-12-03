"""Regras puras do agente: cooldown por pessoa/evento e escolha do evento."""


class Cooldown:
    """Evita registrar a mesma presenca a cada frame. Uma vez por chave a cada `segundos`."""

    def __init__(self, segundos: float):
        self._segundos = segundos
        self._ultimo = {}

    def pode(self, chave, agora: float) -> bool:
        ultimo = self._ultimo.get(chave)
        return ultimo is None or agora - ultimo >= self._segundos

    def marcar(self, chave, agora: float) -> None:
        self._ultimo[chave] = agora


def escolher_evento(eventos: list):
    """Com mais de um evento aberto, usa o primeiro da lista (a API ordena por data)."""
    return eventos[0] if eventos else None
