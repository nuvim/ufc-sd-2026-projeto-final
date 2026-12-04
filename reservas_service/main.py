from contextlib import asynccontextmanager
from datetime import date, datetime
import logging
import os
import threading
import time
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import publicador
import repositorio
import usuarios_cliente
import validacao_cliente

logging.basicConfig(
    level=logging.INFO,
    format="[reservas_service] %(asctime)s %(levelname)s: %(message)s",
)
logger = logging.getLogger("reservas_service")

TIPOS_ESPACO = {"QUADRA_FUTSAL", "QUADRA_VOLEI", "SALA_ESTUDO", "SALA_REUNIAO", "LABORATORIO"}
FORMAS_PAGAMENTO = {"PIX", "CARTAO", "PLANO_SOCIO"}
STATUS_RESERVA = {"PENDENTE", "CONFIRMADA", "RECUSADA", "CANCELADA"}
FUSO = ZoneInfo(os.getenv("TZ", "America/Fortaleza"))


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

INTERVALO_WORKER_SEGUNDOS = 5.0

def _loop_worker(parar: threading.Event) -> None:
    """Reprocessa reservas PENDENTE e eventos PENDENTE da outbox periodicamente."""
    logger.info("worker de reprocessamento iniciado")
    while not parar.is_set():
        try:
            reprocessar_reservas_pendentes()
        except Exception as exc:
            logger.error("worker: falha ao reprocessar reservas pendentes: %s", exc)
        try:
            enviados = publicador.reprocessar_outbox()
            if enviados:
                logger.info("worker: %s evento(s) da outbox republicado(s)", enviados)
        except Exception as exc:
            logger.error("worker: falha ao reprocessar outbox: %s", exc)
        parar.wait(INTERVALO_WORKER_SEGUNDOS)
    logger.info("worker de reprocessamento encerrado")


@asynccontextmanager
async def lifespan(_: FastAPI):
    aguardar_banco()
    parar = threading.Event()
    worker = threading.Thread(
        target=_loop_worker,
        args=(parar,),
        daemon=True,
        name="worker-reprocessamento",
    )
    worker.start()
    yield
    parar.set()
    worker.join(timeout=5)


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


class ReservaCriar(BaseModel):
    espaco_id: int
    data: str
    hora: int
    forma_pagamento: str
    dados_pagamento: str = ""


class EsperaCriar(BaseModel):
    espaco_id: int
    data: str
    hora: int


def _exigir_usuario(x_usuario_id: int | None, x_papel: str | None) -> tuple[int, str]:
    papel = (x_papel or "").strip().upper()
    if x_usuario_id is None or x_usuario_id <= 0 or papel not in ("CLIENTE", "ADMIN"):
        raise HTTPException(status_code=401, detail="identificacao do usuario ausente")
    return x_usuario_id, papel


def _exigir_admin(x_papel: str | None) -> None:
    if (x_papel or "").strip().upper() != "ADMIN":
        raise HTTPException(status_code=403, detail="acesso restrito a administradores")


def _converter_data(texto: str) -> date:
    try:
        return date.fromisoformat(texto)
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail="data invalida; use o formato AAAA-MM-DD"
        ) from exc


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


@app.get("/espacos/{espaco_id}/disponibilidade")
def obter_disponibilidade(espaco_id: int, data: str):
    data_alvo = _converter_data(data)
    espaco = repositorio.buscar_espaco(espaco_id)
    if not espaco:
        raise HTTPException(status_code=404, detail="espaco nao encontrado")
    if not espaco["ativo"]:
        raise HTTPException(status_code=400, detail="espaco inativo")

    ocupadas = set(repositorio.listar_horas_ocupadas(espaco_id, data_alvo))
    grade = list(range(espaco["abre"], espaco["fecha"]))
    return {
        "espaco_id": espaco["id"],
        "espaco_nome": espaco["nome"],
        "data": data_alvo.isoformat(),
        "abre": espaco["abre"],
        "fecha": espaco["fecha"],
        "preco_hora": espaco["preco_hora"],
        "horas_livres": [h for h in grade if h not in ocupadas],
        "horas_ocupadas": sorted(ocupadas),
    }

def _validar_reserva_pendente(reserva: dict) -> tuple[str, str | None] | None:
    """Decide o destino de uma reserva PENDENTE. None = tentar de novo depois."""
    data_reserva = date.fromisoformat(reserva["data"])
    inicio = datetime(
        data_reserva.year, data_reserva.month, data_reserva.day, reserva["hora"], tzinfo=FUSO
    )
    if inicio <= datetime.now(FUSO):
        return "RECUSADA", "prazo expirado antes da validacao"

    try:
        usuario = usuarios_cliente.obter_usuario(reserva["usuario_id"])
    except usuarios_cliente.UsuarioNaoEncontradoError:
        return "RECUSADA", "usuario nao encontrado"
    except usuarios_cliente.ServicoUsuariosIndisponivelError as exc:
        logger.warning("reprocessamento: usuarios indisponivel reserva_id=%s: %s", reserva["id"], exc)
        return None

    reservas_semana = repositorio.contar_reservas_semana_socio(reserva["usuario_id"], data_reserva)
    espaco = repositorio.buscar_espaco(reserva["espaco_id"])

    try:
        aprovado, motivo = validacao_cliente.solicitar_validacao(
            reserva_id=reserva["id"],
            usuario_id=reserva["usuario_id"],
            valor=reserva["valor"],
            forma_pagamento=reserva["forma_pagamento"],
            dados_pagamento=reserva["dados_pagamento"],
            plano=usuario["plano"],
            pendencia=usuario["pendencia"],
            reservas_semana=reservas_semana,
            tipo_espaco=espaco["tipo"],
        )
    except validacao_cliente.ValidacaoIndisponivelError as exc:
        logger.warning("reprocessamento: validacao indisponivel reserva_id=%s: %s", reserva["id"], exc)
        return None

    if not aprovado:
        return "RECUSADA", motivo
    return "CONFIRMADA", None

def reprocessar_reservas_pendentes() -> int:
    """Revalida reservas PENDENTE. Retorna quantas mudaram de status."""
    atualizadas = repositorio.processar_reservas_pendentes(_validar_reserva_pendente)
    for reserva in atualizadas:
        logger.info(
            "reserva pendente reprocessada id=%s status=%s", reserva["id"], reserva["status"]
        )
        publicador.publicar_evento_reserva(reserva)
    return len(atualizadas)

@app.post("/reservas")
def criar_reserva(
    dados: ReservaCriar,
    x_usuario_id: int | None = Header(default=None),
    x_papel: str | None = Header(default=None),
):
    usuario_id, _ = _exigir_usuario(x_usuario_id, x_papel)
    data_alvo = _converter_data(dados.data)
    hoje = datetime.now(FUSO).date()
    if data_alvo < hoje:
        raise HTTPException(status_code=400, detail="nao e permitido reservar em data passada")

    forma = dados.forma_pagamento.strip().upper()
    if forma not in FORMAS_PAGAMENTO:
        raise HTTPException(status_code=400, detail="forma de pagamento invalida")

    espaco = repositorio.buscar_espaco(dados.espaco_id)
    if not espaco:
        raise HTTPException(status_code=404, detail="espaco nao encontrado")
    if not espaco["ativo"]:
        raise HTTPException(status_code=400, detail="espaco inativo para novas reservas")
    if dados.hora < espaco["abre"] or dados.hora >= espaco["fecha"]:
        raise HTTPException(status_code=400, detail="hora fora do funcionamento do espaco")

    try:
        usuario = usuarios_cliente.obter_usuario(usuario_id)
    except usuarios_cliente.UsuarioNaoEncontradoError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except usuarios_cliente.ServicoUsuariosIndisponivelError as exc:
        logger.error("falha ao obter usuario id=%s via grpc: %s", usuario_id, exc)
        raise HTTPException(status_code=503, detail="servico de usuarios indisponivel") from exc

    reservas_semana = repositorio.contar_reservas_semana_socio(usuario_id, data_alvo)

    try:
        pendente = repositorio.criar_reserva_pendente(
            usuario_id=usuario_id,
            espaco_id=espaco["id"],
            data_alvo=data_alvo,
            hora=dados.hora,
            valor=espaco["preco_hora"],
            forma_pagamento=forma,
            dados_pagamento=dados.dados_pagamento,
        )
    except repositorio.HorarioIndisponivelError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    try:
        aprovado, motivo = validacao_cliente.solicitar_validacao(
            reserva_id=pendente["id"],
            usuario_id=usuario_id,
            valor=espaco["preco_hora"],
            forma_pagamento=forma,
            dados_pagamento=dados.dados_pagamento,
            plano=usuario["plano"],
            pendencia=usuario["pendencia"],
            reservas_semana=reservas_semana,
            tipo_espaco=espaco["tipo"],
        )
    except validacao_cliente.ValidacaoIndisponivelError as exc:
        logger.error("validacao indisponivel para reserva_id=%s: %s", pendente["id"], exc)
        resposta_pendente = dict(pendente)
        resposta_pendente["aviso"] = "servico de validacao indisponivel; reserva mantida pendente"
        return JSONResponse(status_code=202, content=resposta_pendente)

    if not aprovado:
        recusada = repositorio.atualizar_status_reserva(pendente["id"], "RECUSADA", motivo=motivo)
        logger.info(
            "reserva recusada id=%s usuario_id=%s motivo=%s",
            recusada["id"],
            usuario_id,
            motivo,
        )
        publicador.publicar_evento_reserva(recusada)
        return JSONResponse(status_code=422, content=recusada)

    confirmada = repositorio.atualizar_status_reserva(pendente["id"], "CONFIRMADA")
    logger.info(
        "reserva confirmada id=%s usuario_id=%s espaco_id=%s data=%s hora=%s",
        confirmada["id"],
        usuario_id,
        espaco["id"],
        data_alvo,
        dados.hora,
    )
    publicador.publicar_evento_reserva(confirmada)
    return JSONResponse(status_code=201, content=confirmada)


@app.get("/reservas")
def listar_reservas(
    status: str | None = None,
    x_usuario_id: int | None = Header(default=None),
    x_papel: str | None = Header(default=None),
):
    usuario_id, papel = _exigir_usuario(x_usuario_id, x_papel)
    status_limpo = status.strip().upper() if status else None
    if status_limpo and status_limpo not in STATUS_RESERVA:
        raise HTTPException(status_code=400, detail="status de filtro invalido")

    filtro_usuario = None if papel == "ADMIN" else usuario_id
    return repositorio.listar_reservas(usuario_id=filtro_usuario, status=status_limpo)


@app.get("/reservas/{reserva_id}")
def obter_reserva(
    reserva_id: int,
    x_usuario_id: int | None = Header(default=None),
    x_papel: str | None = Header(default=None),
):
    usuario_id, papel = _exigir_usuario(x_usuario_id, x_papel)
    reserva = repositorio.buscar_reserva(reserva_id)
    if not reserva:
        raise HTTPException(status_code=404, detail="reserva nao encontrada")
    if papel != "ADMIN" and reserva["usuario_id"] != usuario_id:
        raise HTTPException(status_code=403, detail="acesso negado a reserva de outro usuario")
    return reserva


@app.delete("/reservas/{reserva_id}")
def cancelar_reserva(
    reserva_id: int,
    x_usuario_id: int | None = Header(default=None),
    x_papel: str | None = Header(default=None),
):
    usuario_id, papel = _exigir_usuario(x_usuario_id, x_papel)
    atual = repositorio.buscar_reserva(reserva_id)
    if not atual:
        raise HTTPException(status_code=404, detail="reserva nao encontrada")
    if papel != "ADMIN" and atual["usuario_id"] != usuario_id:
        raise HTTPException(status_code=403, detail="acesso negado a reserva de outro usuario")

    try:
        cancelada, mudou = repositorio.cancelar_reserva(reserva_id)
    except repositorio.ReservaRecusadaNaoCancelavelError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if mudou:
        logger.info("reserva cancelada id=%s por usuario_id=%s", reserva_id, usuario_id)
        publicador.publicar_evento_reserva(cancelada)
        espera = repositorio.notificar_proximo_da_fila(
            cancelada["espaco_id"], date.fromisoformat(cancelada["data"]), cancelada["hora"]
        )
        if espera:
            logger.info("vaga liberada, avisando usuario_id=%s da lista de espera", espera["usuario_id"])
            publicador.publicar_vaga_liberada(cancelada, espera)
    return cancelada


@app.post("/lista-espera", status_code=201)
def entrar_lista_espera(
    dados: EsperaCriar,
    x_usuario_id: int | None = Header(default=None),
    x_papel: str | None = Header(default=None),
):
    usuario_id, _ = _exigir_usuario(x_usuario_id, x_papel)
    data_alvo = _converter_data(dados.data)
    if data_alvo < datetime.now(FUSO).date():
        raise HTTPException(status_code=400, detail="data passada")

    espaco = repositorio.buscar_espaco(dados.espaco_id)
    if not espaco:
        raise HTTPException(status_code=404, detail="espaco nao encontrado")
    if not espaco["ativo"]:
        raise HTTPException(status_code=400, detail="espaco inativo")
    if dados.hora < espaco["abre"] or dados.hora >= espaco["fecha"]:
        raise HTTPException(status_code=400, detail="hora fora do funcionamento do espaco")

    try:
        espera = repositorio.entrar_lista_espera(usuario_id, espaco["id"], data_alvo, dados.hora)
    except repositorio.ListaEsperaError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    logger.info("usuario_id=%s entrou na lista de espera id=%s", usuario_id, espera["id"])
    return espera


@app.get("/lista-espera")
def listar_lista_espera(
    x_usuario_id: int | None = Header(default=None),
    x_papel: str | None = Header(default=None),
):
    usuario_id, papel = _exigir_usuario(x_usuario_id, x_papel)
    filtro_usuario = None if papel == "ADMIN" else usuario_id
    return repositorio.listar_lista_espera(usuario_id=filtro_usuario)


@app.delete("/lista-espera/{espera_id}")
def sair_lista_espera(
    espera_id: int,
    x_usuario_id: int | None = Header(default=None),
    x_papel: str | None = Header(default=None),
):
    usuario_id, papel = _exigir_usuario(x_usuario_id, x_papel)
    atual = repositorio.buscar_espera(espera_id)
    if not atual:
        raise HTTPException(status_code=404, detail="inscricao na lista de espera nao encontrada")
    if papel != "ADMIN" and atual["usuario_id"] != usuario_id:
        raise HTTPException(status_code=403, detail="acesso negado a inscricao de outro usuario")

    return repositorio.sair_lista_espera(espera_id)
