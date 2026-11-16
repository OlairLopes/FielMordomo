"""Remetentes de mensagens da API.

RemetenteSimulado NAO envia nada: guarda as mensagens em memoria. E o padrao enquanto
o WhatsApp Cloud API nao estiver configurado e validado para a igreja.
"""


class RemetenteSimulado:
    def __init__(self):
        self.enviados = []

    def enviar(self, telefone: str, texto: str) -> bool:
        self.enviados.append((telefone, texto))
        return True


_REMETENTE = RemetenteSimulado()


def obter_remetente():
    return _REMETENTE
