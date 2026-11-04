FROM python:3.12-slim

WORKDIR /app

COPY notificacao_service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY notificacao_service/*.py ./

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
