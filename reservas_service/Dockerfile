FROM python:3.12-slim

WORKDIR /app

COPY reservas_service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto/ ./proto/
RUN python -m grpc_tools.protoc -I proto --python_out=. --grpc_python_out=. proto/usuarios.proto

COPY reservas_service/*.py ./

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

