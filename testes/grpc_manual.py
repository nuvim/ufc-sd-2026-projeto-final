import os
import sys

sys.path.insert(0, os.getcwd())

import grpc

import usuarios_pb2
import usuarios_pb2_grpc

ENDERECO = os.getenv("USERS_GRPC_ADDR", "localhost:50051")
TIMEOUT = 3.0


def executar() -> None:
    with grpc.insecure_channel(ENDERECO) as canal:
        stub = usuarios_pb2_grpc.UsuariosStub(canal)

        lista = stub.ListarUsuarios(usuarios_pb2.Vazio(), timeout=TIMEOUT)
        assert len(lista.usuarios) >= 5, "seed inicial nao carregou os cinco usuarios"

        novo = stub.Cadastrar(
            usuarios_pb2.CadastrarPedido(
                nome="Usuario Teste",
                email="teste.grpc@reservas.local",
                senha="senha_segura",
            ),
            timeout=TIMEOUT,
        )
        assert novo.papel == "CLIENTE"
        assert novo.plano == "NENHUM"

        sessao = stub.Autenticar(
            usuarios_pb2.AutenticarPedido(
                email="teste.grpc@reservas.local",
                senha="senha_segura",
            ),
            timeout=TIMEOUT,
        )
        assert len(sessao.token) >= 32
        assert sessao.usuario.id == novo.id

        info_ativa = stub.ValidarToken(
            usuarios_pb2.TokenPedido(token=sessao.token),
            timeout=TIMEOUT,
        )
        assert info_ativa.valido is True
        assert info_ativa.usuario_id == novo.id
        assert info_ativa.papel == "CLIENTE"

        atualizado = stub.AtualizarUsuario(
            usuarios_pb2.AtualizarPedido(
                id=novo.id,
                plano="BASICO",
                pendencia=True,
                alterar_pendencia=True,
            ),
            timeout=TIMEOUT,
        )
        assert atualizado.plano == "BASICO"
        assert atualizado.pendencia is True

        stub.Sair(usuarios_pb2.TokenPedido(token=sessao.token), timeout=TIMEOUT)

        info_apos_sair = stub.ValidarToken(
            usuarios_pb2.TokenPedido(token=sessao.token),
            timeout=TIMEOUT,
        )
        assert info_apos_sair.valido is False

        stub.RemoverUsuario(usuarios_pb2.UsuarioIdPedido(id=novo.id), timeout=TIMEOUT)
        print("fluxo grpc de usuarios verificado com sucesso")


if __name__ == "__main__":
    executar()

