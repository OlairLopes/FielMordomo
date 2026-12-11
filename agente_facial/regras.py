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


def escolher_evento(eventos: list, id_fixo=None):
    """Escolhe o evento para registrar presenca.

    - Com `id_fixo` (configurado no config.json): usa esse evento, se estiver aberto.
    - Sem ele: usa o evento aberto que comecou mais recentemente (hora_inicio mais tarde).
    Eventos sem hora_inicio ficam por ultimo.
    """
    if not eventos:
        return None
    if id_fixo is not None:
        return next((e for e in eventos if int(e["id_evento"]) == int(id_fixo)), None)
    return sorted(eventos, key=lambda e: str(e.get("hora_inicio", "") or ""), reverse=True)[0]
