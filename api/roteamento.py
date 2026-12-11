"""Roteamento do serviço único: /v1/... vai para a API; o resto, para o Streamlit.

Usado por servidor.py (ponto de entrada de produção). Fica separado para poder
ser testado sem subir o Streamlit.
"""

PREFIXO_API = "/v1"


def eh_rota_api(caminho: str) -> bool:
    """True para /v1 e /v1/...; False para todo o resto (inclusive /v10, /v1x, /_stcore/...)."""
    caminho = caminho or ""
    return caminho == PREFIXO_API or caminho.startswith(PREFIXO_API + "/")


class EncaminharApi:
    """Middleware ASGI.

    Requisições HTTP cujo caminho começa com /v1 são atendidas pela API
    (FastAPI, api/main.py). Todo o resto, inclusive o websocket do Streamlit
    (/_stcore/stream), segue para o app interno sem nenhuma alteração.
    """

    def __init__(self, app, api_app):
        self.app = app
        self.api_app = api_app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and eh_rota_api(scope.get("path", "")):
            await self.api_app(scope, receive, send)
            return
        await self.app(scope, receive, send)
