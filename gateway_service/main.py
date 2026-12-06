import logging
import os
import threading

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import grpc
from pydantic import BaseModel
import requests

import usuarios_pb2
import usuarios_pb2_grpc

logging.basicConfig(
    level=logging.INFO,
    format="[gateway_service] %(asctime)s %(levelname)s: %(message)s",
)
logger = logging.getLogger("gateway_service")

USERS_GRPC_ADDR = os.getenv("USERS_GRPC_ADDR", "users_service:50051")
RESERVAS_URL = os.getenv("RESERVAS_URL", "http://reservas_service:8000").rstrip("/")
NOTIFICACAO_URL = os.getenv("NOTIFICACAO_URL", "http://notificacao_service:8001").rstrip("/")

GRPC_TIMEOUT = 3.0
HTTP_TIMEOUT = 5.0
GRPC_OPCOES = [
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.min_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 2000),
    ("grpc.dns_min_time_between_resolutions_ms", 1000),
]

_stub_lock = threading.Lock()
_canal_usuarios_unico = None
_stub_usuarios_unico = None


def _stub_usuarios():
    """Canal gRPC unico, criado uma vez e reaproveitado por todas as chamadas."""
    global _canal_usuarios_unico, _stub_usuarios_unico
    if _stub_usuarios_unico is None:
        with _stub_lock:
            if _stub_usuarios_unico is None:
                _canal_usuarios_unico = grpc.insecure_channel(
                    USERS_GRPC_ADDR,
                    options=GRPC_OPCOES,
                )
                _stub_usuarios_unico = usuarios_pb2_grpc.UsuariosStub(_canal_usuarios_unico)
    return _stub_usuarios_unico


def _resetar_stub() -> None:
    # descarta o canal preso apos queda do servico para forcar nova conexao
    global _canal_usuarios_unico, _stub_usuarios_unico
    with _stub_lock:
        canal_antigo = _canal_usuarios_unico
        _canal_usuarios_unico = None
        _stub_usuarios_unico = None
    if canal_antigo is not None:
        try:
            canal_antigo.close()
        except Exception:
            pass


app = FastAPI(title="gateway_service")


@app.exception_handler(HTTPException)
async def tratar_http_exception(_: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"erro": str(exc.detail)})


@app.exception_handler(RequestValidationError)
async def tratar_erro_validacao(_: Request, __: RequestValidationError):
    return JSONResponse(status_code=400, content={"erro": "dados de entrada invalidos"})


class CadastroEntrada(BaseModel):
    nome: str
    email: str
    senha: str


class LoginEntrada(BaseModel):
    email: str
    senha: str


class UsuarioAtualizarEntrada(BaseModel):
    nome: str | None = None
    email: str | None = None
    senha: str | None = None
    plano: str | None = None
    pendencia: bool | None = None


class EspacoCriarEntrada(BaseModel):
    nome: str
    tipo: str
    capacidade: int
    preco_hora: float
    abre: int
    fecha: int


class EspacoAtualizarEntrada(BaseModel):
    nome: str | None = None
    tipo: str | None = None
    capacidade: int | None = None
    preco_hora: float | None = None
    abre: int | None = None
    fecha: int | None = None
    ativo: bool | None = None


class ReservaCriarEntrada(BaseModel):
    espaco_id: int
    data: str
    hora: int
    forma_pagamento: str
    dados_pagamento: str = ""


class EsperaCriarEntrada(BaseModel):
    espaco_id: int
    data: str
    hora: int


def _usuario_dict(u: usuarios_pb2.Usuario) -> dict:
    return {
        "id": u.id,
        "nome": u.nome,
        "email": u.email,
        "papel": u.papel,
        "plano": u.plano,
        "pendencia": u.pendencia,
    }


def _traduzir_erro_grpc(exc: grpc.RpcError) -> HTTPException:
    codigo = exc.code()
    detalhe = exc.details() or "erro na comunicacao com servico de usuarios"
    mapa = {
        grpc.StatusCode.INVALID_ARGUMENT: 400,
        grpc.StatusCode.UNAUTHENTICATED: 401,
        grpc.StatusCode.NOT_FOUND: 404,
        grpc.StatusCode.ALREADY_EXISTS: 409,
    }
    if codigo in mapa:
        return HTTPException(status_code=mapa[codigo], detail=detalhe)
    if codigo in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        _resetar_stub()
        logger.error("users_service indisponivel (%s): %s", codigo.name, detalhe)
        return HTTPException(status_code=503, detail="servico de usuarios indisponivel")
    logger.error("falha inesperada no grpc (%s): %s", codigo.name, detalhe)
    return HTTPException(status_code=500, detail="erro interno no servico de usuarios")


def _autenticar(authorization: str | None) -> tuple[str, int, str]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="token de autenticacao ausente")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="token de autenticacao ausente")

    for tentativa in range(2):
        try:
            stub = _stub_usuarios()
            info = stub.ValidarToken(
                usuarios_pb2.TokenPedido(token=token),
                timeout=GRPC_TIMEOUT,
            )
            break
        except grpc.RpcError as exc:
            if exc.code() == grpc.StatusCode.UNAVAILABLE and tentativa == 0:
                _resetar_stub()
                continue
            raise _traduzir_erro_grpc(exc) from exc

    if not info.valido:
        raise HTTPException(status_code=401, detail="token invalido ou expirado")
    return token, info.usuario_id, info.papel


def _exigir_admin(papel: str) -> None:
    if papel != "ADMIN":
        raise HTTPException(status_code=403, detail="acesso restrito a administradores")


def _repassar_http(
    metodo: str,
    url: str,
    nome_servico: str,
    params: dict | None = None,
    corpo: dict | None = None,
    usuario_id: int | None = None,
    papel: str | None = None,
) -> JSONResponse:
    cabecalhos = {}
    if usuario_id is not None:
        cabecalhos["X-Usuario-Id"] = str(usuario_id)
    if papel is not None:
        cabecalhos["X-Papel"] = papel

    try:
        resp = requests.request(
            method=metodo,
            url=url,
            params=params,
            json=corpo,
            headers=cabecalhos,
            timeout=HTTP_TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.error("falha ao chamar %s (%s %s): %s", nome_servico, metodo, url, exc)
        raise HTTPException(
            status_code=503,
            detail=f"servico de {nome_servico} indisponivel",
        ) from exc

    try:
        conteudo = resp.json()
    except ValueError:
        conteudo = {"erro": "resposta invalida do servico interno"}
    return JSONResponse(status_code=resp.status_code, content=conteudo)


@app.get("/saude")
def saude():
    return {"status": "ok", "servico": "gateway_service"}


@app.post("/auth/cadastro", status_code=201)
def cadastrar(dados: CadastroEntrada):
    try:
        stub = _stub_usuarios()
        criado = stub.Cadastrar(
            usuarios_pb2.CadastrarPedido(
                nome=dados.nome,
                email=dados.email,
                senha=dados.senha,
            ),
            timeout=GRPC_TIMEOUT,
        )
        return _usuario_dict(criado)
    except grpc.RpcError as exc:
        raise _traduzir_erro_grpc(exc) from exc


@app.post("/auth/login")
def login(dados: LoginEntrada):
    try:
        stub = _stub_usuarios()
        sessao = stub.Autenticar(
            usuarios_pb2.AutenticarPedido(email=dados.email, senha=dados.senha),
            timeout=GRPC_TIMEOUT,
        )
        return {
            "token": sessao.token,
            "expira_em": sessao.expira_em,
            "usuario": _usuario_dict(sessao.usuario),
        }
    except grpc.RpcError as exc:
        raise _traduzir_erro_grpc(exc) from exc


@app.post("/auth/logout")
def logout(authorization: str | None = Header(default=None)):
    token, _, _ = _autenticar(authorization)
    try:
        stub = _stub_usuarios()
        stub.Sair(usuarios_pb2.TokenPedido(token=token), timeout=GRPC_TIMEOUT)
        return {"mensagem": "sessao encerrada"}
    except grpc.RpcError as exc:
        raise _traduzir_erro_grpc(exc) from exc


@app.get("/usuarios/eu")
def obter_perfil_proprio(authorization: str | None = Header(default=None)):
    _, usuario_id, _ = _autenticar(authorization)
    try:
        stub = _stub_usuarios()
        usuario = stub.ObterUsuario(
            usuarios_pb2.UsuarioIdPedido(id=usuario_id),
            timeout=GRPC_TIMEOUT,
        )
        return _usuario_dict(usuario)
    except grpc.RpcError as exc:
        raise _traduzir_erro_grpc(exc) from exc


@app.get("/usuarios")
def listar_usuarios(authorization: str | None = Header(default=None)):
    _, _, papel = _autenticar(authorization)
    _exigir_admin(papel)
    try:
        stub = _stub_usuarios()
        lista = stub.ListarUsuarios(usuarios_pb2.Vazio(), timeout=GRPC_TIMEOUT)
        return [_usuario_dict(u) for u in lista.usuarios]
    except grpc.RpcError as exc:
        raise _traduzir_erro_grpc(exc) from exc


@app.put("/usuarios/{alvo_id}")
def atualizar_usuario(
    alvo_id: int,
    dados: UsuarioAtualizarEntrada,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    if papel != "ADMIN" and alvo_id != usuario_id:
        raise HTTPException(status_code=403, detail="acesso negado para alterar outro usuario")
    if papel != "ADMIN" and (dados.plano is not None or dados.pendencia is not None):
        raise HTTPException(
            status_code=403,
            detail="apenas administradores podem alterar plano ou pendencia",
        )

    try:
        stub = _stub_usuarios()
        atualizado = stub.AtualizarUsuario(
            usuarios_pb2.AtualizarPedido(
                id=alvo_id,
                nome=dados.nome or "",
                email=dados.email or "",
                senha=dados.senha or "",
                plano=dados.plano or "",
                pendencia=bool(dados.pendencia) if dados.pendencia is not None else False,
                alterar_pendencia=(dados.pendencia is not None),
            ),
            timeout=GRPC_TIMEOUT,
        )
        return _usuario_dict(atualizado)
    except grpc.RpcError as exc:
        raise _traduzir_erro_grpc(exc) from exc


@app.delete("/usuarios/{alvo_id}")
def remover_usuario(alvo_id: int, authorization: str | None = Header(default=None)):
    _, _, papel = _autenticar(authorization)
    _exigir_admin(papel)
    try:
        stub = _stub_usuarios()
        stub.RemoverUsuario(
            usuarios_pb2.UsuarioIdPedido(id=alvo_id),
            timeout=GRPC_TIMEOUT,
        )
        return {"mensagem": "usuario removido"}
    except grpc.RpcError as exc:
        raise _traduzir_erro_grpc(exc) from exc


@app.get("/espacos")
def listar_espacos(
    tipo: str | None = None,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    params = {"tipo": tipo} if tipo else None
    return _repassar_http(
        "GET",
        f"{RESERVAS_URL}/espacos",
        "reservas",
        params=params,
        usuario_id=usuario_id,
        papel=papel,
    )


@app.get("/espacos/{espaco_id}")
def obter_espaco(
    espaco_id: int,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "GET",
        f"{RESERVAS_URL}/espacos/{espaco_id}",
        "reservas",
        usuario_id=usuario_id,
        papel=papel,
    )


@app.post("/espacos")
def criar_espaco(
    dados: EspacoCriarEntrada,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    _exigir_admin(papel)
    return _repassar_http(
        "POST",
        f"{RESERVAS_URL}/espacos",
        "reservas",
        corpo=dados.model_dump(),
        usuario_id=usuario_id,
        papel=papel,
    )


@app.put("/espacos/{espaco_id}")
def atualizar_espaco(
    espaco_id: int,
    dados: EspacoAtualizarEntrada,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    _exigir_admin(papel)
    return _repassar_http(
        "PUT",
        f"{RESERVAS_URL}/espacos/{espaco_id}",
        "reservas",
        corpo=dados.model_dump(exclude_none=True),
        usuario_id=usuario_id,
        papel=papel,
    )


@app.delete("/espacos/{espaco_id}")
def remover_espaco(
    espaco_id: int,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    _exigir_admin(papel)
    return _repassar_http(
        "DELETE",
        f"{RESERVAS_URL}/espacos/{espaco_id}",
        "reservas",
        usuario_id=usuario_id,
        papel=papel,
    )


@app.get("/espacos/{espaco_id}/disponibilidade")
def obter_disponibilidade(
    espaco_id: int,
    data: str,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "GET",
        f"{RESERVAS_URL}/espacos/{espaco_id}/disponibilidade",
        "reservas",
        params={"data": data},
        usuario_id=usuario_id,
        papel=papel,
    )


@app.post("/reservas")
def criar_reserva(
    dados: ReservaCriarEntrada,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "POST",
        f"{RESERVAS_URL}/reservas",
        "reservas",
        corpo=dados.model_dump(),
        usuario_id=usuario_id,
        papel=papel,
    )


@app.get("/reservas")
def listar_reservas(
    status: str | None = None,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    params = {"status": status} if status else None
    return _repassar_http(
        "GET",
        f"{RESERVAS_URL}/reservas",
        "reservas",
        params=params,
        usuario_id=usuario_id,
        papel=papel,
    )


@app.get("/reservas/{reserva_id}")
def obter_reserva(
    reserva_id: int,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "GET",
        f"{RESERVAS_URL}/reservas/{reserva_id}",
        "reservas",
        usuario_id=usuario_id,
        papel=papel,
    )


@app.delete("/reservas/{reserva_id}")
def cancelar_reserva(
    reserva_id: int,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "DELETE",
        f"{RESERVAS_URL}/reservas/{reserva_id}",
        "reservas",
        usuario_id=usuario_id,
        papel=papel,
    )


@app.post("/lista-espera")
def entrar_lista_espera(
    dados: EsperaCriarEntrada,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "POST",
        f"{RESERVAS_URL}/lista-espera",
        "reservas",
        corpo=dados.model_dump(),
        usuario_id=usuario_id,
        papel=papel,
    )


@app.get("/lista-espera")
def listar_lista_espera(authorization: str | None = Header(default=None)):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "GET",
        f"{RESERVAS_URL}/lista-espera",
        "reservas",
        usuario_id=usuario_id,
        papel=papel,
    )


@app.delete("/lista-espera/{espera_id}")
def sair_lista_espera(
    espera_id: int,
    authorization: str | None = Header(default=None),
):
    _, usuario_id, papel = _autenticar(authorization)
    return _repassar_http(
        "DELETE",
        f"{RESERVAS_URL}/lista-espera/{espera_id}",
        "reservas",
        usuario_id=usuario_id,
        papel=papel,
    )


@app.get("/notificacoes")
def listar_notificacoes(authorization: str | None = Header(default=None)):
    _, usuario_id, _ = _autenticar(authorization)
    # injeta o usuario_id validado no token para impedir leitura de terceiros
    return _repassar_http(
        "GET",
        f"{NOTIFICACAO_URL}/notificacoes",
        "notificacoes",
        params={"usuario_id": usuario_id},
    )

