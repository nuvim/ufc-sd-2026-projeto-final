import os

import grpc

import usuarios_pb2
import usuarios_pb2_grpc

ENDERECO_GRPC = os.getenv("USERS_GRPC_ADDR", "users_service:50051")
TIMEOUT_SEGUNDOS = 3.0


class UsuarioNaoEncontradoError(Exception):
    pass


class ServicoUsuariosIndisponivelError(Exception):
    pass


def obter_usuario(usuario_id: int) -> dict:
    try:
        with grpc.insecure_channel(ENDERECO_GRPC) as canal:
            stub = usuarios_pb2_grpc.UsuariosStub(canal)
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

