import os
import threading

import grpc

import usuarios_pb2
import usuarios_pb2_grpc

ENDERECO_GRPC = os.getenv("USERS_GRPC_ADDR", "users_service:50051")
TIMEOUT_SEGUNDOS = 3.0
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
                    ENDERECO_GRPC,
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


class UsuarioNaoEncontradoError(Exception):
    pass


class ServicoUsuariosIndisponivelError(Exception):
    pass


def obter_usuario(usuario_id: int) -> dict:
    for tentativa in range(2):
        try:
            stub = _stub_usuarios()
            resp = stub.ObterUsuario(
                usuarios_pb2.UsuarioIdPedido(id=usuario_id),
                timeout=TIMEOUT_SEGUNDOS,
            )
            return {
                "id": resp.id,
                "nome": resp.nome,
                "email": resp.email,
                "papel": resp.papel,
                "plano": resp.plano,
                "pendencia": resp.pendencia,
            }
        except grpc.RpcError as exc:
            if exc.code() == grpc.StatusCode.NOT_FOUND:
                raise UsuarioNaoEncontradoError("usuario nao encontrado") from exc
            if exc.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                _resetar_stub()
                # tenta uma vez com canal novo quando o socket antigo fechou apos reinicio
                if exc.code() == grpc.StatusCode.UNAVAILABLE and tentativa == 0:
                    continue
            raise ServicoUsuariosIndisponivelError(
                f"servico de usuarios indisponivel: {exc.code().name}"
            ) from exc

