FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --gid 10001 trustlayer && useradd --uid 10001 --gid 10001 --no-create-home trustlayer \
    && install -d -m 0700 -o trustlayer -g trustlayer /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY trustlayer ./trustlayer
COPY evals/scenarios.json ./evals/scenarios.json
RUN chmod -R a+rX /app/trustlayer /app/evals
ENV TRUSTLAYER_DATA_DIR=/data
USER 10001:10001
EXPOSE 3000
CMD ["python", "-m", "uvicorn", "trustlayer.api:app", "--host", "0.0.0.0", "--port", "3000", "--no-access-log"]
