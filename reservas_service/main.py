from contextlib import asynccontextmanager
import logging
import time

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import repositorio

logging.basicConfig(
    level=logging.INFO,
    format="[reservas_service] %(asctime)s %(levelname)s: %(message)s",
)
logger = logging.getLogger("reservas_service")

TIPOS_ESPACO = {"QUADRA_FUTSAL", "QUADRA_VOLEI", "SALA_ESTUDO", "SALA_REUNIAO"}


def aguardar_banco(tentativas: int = 15, intervalo: float = 2.0) -> None:
    for tentativa in range(1, tentativas + 1):
        try:
            conn = repositorio.obter_conexao()
            conn.close()
            logger.info("conexao com reservas_db estabelecida")
            return
        except Exception as exc:
            logger.warning("aguardando reservas_db (%s/%s): %s", tentativa, tentativas, exc)
            time.sleep(intervalo)
    raise RuntimeError("nao foi possivel conectar ao reservas_db")


@asynccontextmanager
async def lifespan(_: FastAPI):
    aguardar_banco()
    yield


app = FastAPI(title="reservas_service", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def tratar_http_exception(_: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"erro": str(exc.detail)})


@app.exception_handler(RequestValidationError)
async def tratar_erro_validacao(_: Request, __: RequestValidationError):
    # mantem 422 exclusivo para reserva recusada por regra de negocio
    return JSONResponse(status_code=400, content={"erro": "dados de entrada invalidos"})


class EspacoCriar(BaseModel):
    nome: str
    tipo: str
    capacidade: int
    preco_hora: float
    abre: int
    fecha: int


class EspacoAtualizar(BaseModel):
    nome: str | None = None
    tipo: str | None = None
    capacidade: int | None = None
    preco_hora: float | None = None
    abre: int | None = None
    fecha: int | None = None
    ativo: bool | None = None


def _exigir_admin(x_papel: str | None) -> None:
    if (x_papel or "").upper() != "ADMIN":
        raise HTTPException(status_code=403, detail="acesso restrito a administradores")


def _validar_dados_espaco(
    nome: str,
    tipo: str,
    capacidade: int,
    preco_hora: float,
    abre: int,
    fecha: int,
) -> None:
    if not nome.strip():
        raise HTTPException(status_code=400, detail="nome do espaco obrigatorio")
    if tipo not in TIPOS_ESPACO:
        raise HTTPException(status_code=400, detail="tipo de espaco invalido")
    if capacidade <= 0 or preco_hora <= 0:
        raise HTTPException(status_code=400, detail="capacidade e preco devem ser positivos")
    if abre < 0 or abre > 23 or fecha < 1 or fecha > 24 or abre >= fecha:
        raise HTTPException(status_code=400, detail="horario de funcionamento invalido")


@app.get("/saude")
def saude():
    return {"status": "ok", "servico": "reservas_service"}


@app.get("/espacos")
def listar_espacos(tipo: str | None = None):
    tipo_limpo = tipo.strip().upper() if tipo else None
    if tipo_limpo and tipo_limpo not in TIPOS_ESPACO:
        raise HTTPException(status_code=400, detail="tipo de espaco invalido")
    return repositorio.listar_espacos(tipo=tipo_limpo)


@app.get("/espacos/{espaco_id}")
def obter_espaco(espaco_id: int):
    espaco = repositorio.buscar_espaco(espaco_id)
    if not espaco:
        raise HTTPException(status_code=404, detail="espaco nao encontrado")
    return espaco


@app.post("/espacos", status_code=201)
def criar_espaco(
    dados: EspacoCriar,
    x_papel: str | None = Header(default=None),
):
    _exigir_admin(x_papel)
    nome = dados.nome.strip()
    tipo = dados.tipo.strip().upper()
    _validar_dados_espaco(nome, tipo, dados.capacidade, dados.preco_hora, dados.abre, dados.fecha)

    try:
        criado = repositorio.criar_espaco(
            nome, tipo, dados.capacidade, dados.preco_hora, dados.abre, dados.fecha
        )
        logger.info("espaco criado id=%s nome=%s", criado["id"], criado["nome"])
        return criado
    except repositorio.DadosEspacoInvalidosError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.put("/espacos/{espaco_id}")
def atualizar_espaco(
    espaco_id: int,
    dados: EspacoAtualizar,
    x_papel: str | None = Header(default=None),
):
    _exigir_admin(x_papel)
    atual = repositorio.buscar_espaco(espaco_id)
    if not atual:
        raise HTTPException(status_code=404, detail="espaco nao encontrado")

    nome = dados.nome.strip() if dados.nome is not None else atual["nome"]
    tipo = dados.tipo.strip().upper() if dados.tipo is not None else atual["tipo"]
    capacidade = dados.capacidade if dados.capacidade is not None else atual["capacidade"]
    preco_hora = dados.preco_hora if dados.preco_hora is not None else atual["preco_hora"]
    abre = dados.abre if dados.abre is not None else atual["abre"]
    fecha = dados.fecha if dados.fecha is not None else atual["fecha"]
    ativo = dados.ativo if dados.ativo is not None else atual["ativo"]

    _validar_dados_espaco(nome, tipo, capacidade, preco_hora, abre, fecha)

    try:
        atualizado = repositorio.atualizar_espaco(
            espaco_id, nome, tipo, capacidade, preco_hora, abre, fecha, ativo
        )
        logger.info("espaco atualizado id=%s ativo=%s", espaco_id, ativo)
        return atualizado
    except repositorio.DadosEspacoInvalidosError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/espacos/{espaco_id}")
def remover_espaco(
    espaco_id: int,
    x_papel: str | None = Header(default=None),
):
    _exigir_admin(x_papel)
    desativado = repositorio.desativar_espaco(espaco_id)
    if not desativado:
        raise HTTPException(status_code=404, detail="espaco nao encontrado")
    logger.info("espaco desativado id=%s", espaco_id)
    return desativado

