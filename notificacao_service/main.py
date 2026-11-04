from contextlib import asynccontextmanager
import logging
import threading
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import consumidor
import repositorio

logging.basicConfig(
    level=logging.INFO,
    format="[notificacao_service] %(asctime)s %(levelname)s: %(message)s",
)
logger = logging.getLogger("notificacao_service")


def aguardar_banco(tentativas: int = 15, intervalo: float = 2.0) -> None:
    for tentativa in range(1, tentativas + 1):
        try:
            conn = repositorio.obter_conexao()
            conn.close()
            logger.info("conexao com notificacoes_db estabelecida")
            return
        except Exception as exc:
            logger.warning("aguardando notificacoes_db (%s/%s): %s", tentativa, tentativas, exc)
            time.sleep(intervalo)
    raise RuntimeError("nao foi possivel conectar ao notificacoes_db")


@asynccontextmanager
async def lifespan(_: FastAPI):
    aguardar_banco()
    parada = threading.Event()
    tarefa = threading.Thread(target=consumidor.executar_loop, args=(parada,), daemon=True)
    tarefa.start()
    yield
    parada.set()
    tarefa.join(timeout=3.0)


app = FastAPI(title="notificacao_service", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def tratar_http_exception(_: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"erro": str(exc.detail)})


@app.exception_handler(RequestValidationError)
async def tratar_erro_validacao(_: Request, __: RequestValidationError):
    return JSONResponse(status_code=400, content={"erro": "parametros de entrada invalidos"})


@app.get("/saude")
def saude():
    return {"status": "ok", "servico": "notificacao_service"}


@app.get("/notificacoes")
def listar_notificacoes(usuario_id: int):
    if usuario_id <= 0:
        raise HTTPException(status_code=400, detail="usuario_id invalido")
    return repositorio.listar_por_usuario(usuario_id)
