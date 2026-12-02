import os
import threading

import grpc

import usuarios_pb2
import usuarios_pb2_grpc

ENDERECO_GRPC = os.getenv("USERS_GRPC_ADDR", "users_service:50051")
TIMEOUT_SEGUNDOS = 3.0

_stub_lock = threading.Lock()
_stub_usuarios_unico = None


def _stub_usuarios():
    """Canal gRPC unico, criado uma vez e reaproveitado por todas as chamadas."""
    global _stub_usuarios_unico
    if _stub_usuarios_unico is None:
        with _stub_lock:
            if _stub_usuarios_unico is None:
                canal = grpc.insecure_channel(ENDERECO_GRPC)
                _stub_usuarios_unico = usuarios_pb2_grpc.UsuariosStub(canal)
    return _stub_usuarios_unico


class UsuarioNaoEncontradoError(Exception):
    pass


class ServicoUsuariosIndisponivelError(Exception):
    pass


def obter_usuario(usuario_id: int) -> dict:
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
        raise ServicoUsuariosIndisponivelError(
            f"servico de usuarios indisponivel: {exc.code().name}"
        ) from exc

