"""Ponto de entrada do Fiel Mordomo: sistema (Streamlit) + API /v1 no MESMO serviço.

As telas do sistema ficam em sistema.py (era o antigo app.py, sem mudanças).

Este arquivo existe para que o comando de sempre continue valendo:
    streamlit run app.py --server.port=10000 ...
Assim funciona com o startCommand do render.yaml e também com o comando de
início configurado no painel do Render, sem precisar mudar nada lá.

Como funciona: o Streamlit (>= 1.57) roda sobre Starlette/uvicorn. Quando o
script passado ao `streamlit run` define um `st.App`, o Streamlit sobe esse App
em vez do modo tradicional. O App abaixo serve sistema.py e só acrescenta um
middleware que desvia os caminhos /v1/... para a API (api/main.py).

- Um processo e uma porta só: nenhum serviço novo, nenhum custo novo.
- A API lê e grava os MESMOS arquivos SQLite, no MESMO disco do sistema
  (FIELMORDOMO_DATA_DIR). O banco continua um só para app, web e API.
- Tudo que não começa com /v1 (telas, websocket /_stcore/stream, /app/static,
  arquivos enviados etc.) segue para o Streamlit exatamente como antes.
- Se a API falhar ao carregar, o sistema sobe assim mesmo, só sem /v1.
- O app instalável (PWA) é preparado aqui também, então não depende de o
  comando de início rodar scripts/preparar_pwa.py antes.
"""
import logging

import streamlit as st
from starlette.middleware import Middleware

from api.roteamento import EncaminharApi

_LOGGER = logging.getLogger(__name__)

try:  # app instalável: idempotente e nunca derruba a inicialização
    from scripts import preparar_pwa

    preparar_pwa.main()
except Exception:
    _LOGGER.exception("PWA: index.html nao preparado; o sistema sobe assim mesmo.")

_middleware = []
try:
    from api.main import app as _api

    _middleware.append(Middleware(EncaminharApi, api_app=_api))
except Exception:  # nunca derrubar o sistema por causa da API
    _LOGGER.exception("API /v1 nao carregada; o sistema sobe sem ela.")

try:  # parabens de aniversario por WhatsApp (Evolution): so sobe se EVOLUTION_* estiver configurado
    from utils import agendador_aniversarios

    agendador_aniversarios.iniciar()
except Exception:
    _LOGGER.exception("Agendador de aniversarios nao iniciado; o sistema sobe assim mesmo.")

app = st.App("sistema.py", middleware=_middleware)
