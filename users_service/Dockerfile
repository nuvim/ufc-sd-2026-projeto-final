FROM python:3.12-slim

WORKDIR /app

COPY users_service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY proto/ ./proto/
RUN python -m grpc_tools.protoc -I proto --python_out=. --grpc_python_out=. proto/usuarios.proto

COPY users_service/repositorio.py users_service/servidor.py ./

CMD ["python", "-u", "servidor.py"]

