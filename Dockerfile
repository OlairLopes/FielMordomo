FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /data/tenants /data/backups \
    && useradd --create-home --uid 1000 app \
    && chown -R app:app /app /data
ENV FIELMORDOMO_DATA_DIR=/data
# App instalável no celular (PWA): feito como root, pois o usuário app não grava no pacote
RUN python scripts/preparar_pwa.py
USER app
EXPOSE 8501
CMD ["sh", "-c", "python scripts/preparar_pwa.py; exec streamlit run servidor.py --server.port=8501 --server.address=0.0.0.0 --server.headless=true --browser.gatherUsageStats=false --server.fileWatcherType=none"]
