"""Ponto de entrada de produção: sistema (Streamlit) + API (FastAPI) no MESMO serviço.

Uso (Render):
    streamlit run servidor.py --server.port=10000 --server.address=0.0.0.0 ...

O Streamlit (>= 1.57) já roda sobre Starlette/uvicorn. Quando o script passado
ao `streamlit run` define um `st.App`, o Streamlit sobe esse App em vez do modo
tradicional. Aqui o App serve o mesmo app.py de sempre e só acrescenta um
middleware que desvia os caminhos /v1/... para a API (api/main.py).

Por que assim:
- Um único processo e uma única porta: nenhum serviço novo, nenhum custo novo.
- A API lê e grava os MESMOS arquivos SQLite, no MESMO disco persistente do
  sistema (FIELMORDOMO_DATA_DIR). O banco continua um só para app, web e API.
- Tudo que não começa com /v1 (telas, websocket /_stcore/stream, /app/static,
  arquivos enviados etc.) segue para o Streamlit exatamente como antes.
- Se a API falhar ao carregar, o sistema sobe assim mesmo, só sem /v1.
"""
import logging

import streamlit as st
from starlette.middleware import Middleware

from api.roteamento import EncaminharApi

_middleware = []
try:
    from api.main import app as _api

    _middleware.append(Middleware(EncaminharApi, api_app=_api))
except Exception:  # nunca derrubar o sistema por causa da API
    logging.getLogger(__name__).exception("API /v1 nao carregada; o sistema sobe sem ela.")

app = st.App("app.py", middleware=_middleware)
