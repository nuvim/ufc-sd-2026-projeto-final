import logging
import os
import secrets
import time
from concurrent import futures
from datetime import datetime, timedelta, timezone

import bcrypt
import grpc

import repositorio
import usuarios_pb2
import usuarios_pb2_grpc

logging.basicConfig(
    level=logging.INFO,
    format="[users_service] %(asctime)s %(levelname)s: %(message)s",
)
logger = logging.getLogger("users_service")

PLANOS_VALIDOS = {"NENHUM", "BASICO", "PREMIUM"}
SESSAO_HORAS = int(os.getenv("SESSAO_HORAS", "8"))


def _para_proto(u: dict) -> usuarios_pb2.Usuario:
    return usuarios_pb2.Usuario(
        id=u["id"],
        nome=u["nome"],
        email=u["email"],
        papel=u["papel"],
        plano=u["plano"],
        pendencia=u["pendencia"],
    )


class UsuariosServico(usuarios_pb2_grpc.UsuariosServicer):
    def Cadastrar(self, request, context):
        nome = request.nome.strip()
        email = request.email.strip().lower()
        senha = request.senha

        if not nome or not email or not senha:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "nome, email e senha sao obrigatorios")

        senha_hash = bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        try:
            criado = repositorio.criar_usuario(nome, email, senha_hash)
            logger.info("usuario cadastrado id=%s email=%s", criado["id"], criado["email"])
            return _para_proto(criado)
        except repositorio.EmailJaCadastradoError as e:
            context.abort(grpc.StatusCode.ALREADY_EXISTS, str(e))
        except Exception as e:
            logger.error("erro ao cadastrar usuario: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

    def Autenticar(self, request, context):
        email = request.email.strip().lower()
        senha = request.senha

        if not email or not senha:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "email e senha sao obrigatorios")

        try:
            usuario = repositorio.buscar_por_email(email)
        except Exception as e:
            logger.error("erro ao consultar usuario no login: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

        if not usuario or not bcrypt.checkpw(senha.encode("utf-8"), usuario["senha_hash"].encode("utf-8")):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "email ou senha invalidos")

        token = secrets.token_urlsafe(32)
        expira_em = datetime.now(timezone.utc) + timedelta(hours=SESSAO_HORAS)

        try:
            repositorio.criar_sessao(token, usuario["id"], expira_em)
        except Exception as e:
            logger.error("erro ao gravar sessao: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

        logger.info("login realizado usuario_id=%s papel=%s", usuario["id"], usuario["papel"])
        return usuarios_pb2.Sessao(
            token=token,
            usuario=_para_proto(usuario),
            expira_em=expira_em.isoformat(),
        )

    def Sair(self, request, context):
        if not request.token:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "token obrigatorio")
        try:
            repositorio.remover_sessao(request.token)
            logger.info("sessao encerrada prefixo=%s", request.token[:6])
            return usuarios_pb2.Vazio()
        except Exception as e:
            logger.error("erro ao encerrar sessao: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

    def ValidarToken(self, request, context):
        if not request.token:
            return usuarios_pb2.TokenInfo(valido=False, usuario_id=0, papel="")
        try:
            dados = repositorio.validar_sessao(request.token)
            if not dados:
                return usuarios_pb2.TokenInfo(valido=False, usuario_id=0, papel="")
            return usuarios_pb2.TokenInfo(
                valido=True,
                usuario_id=dados["usuario_id"],
                papel=dados["papel"],
            )
        except Exception as e:
            logger.error("erro ao validar token: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

    def ObterUsuario(self, request, context):
        try:
            usuario = repositorio.buscar_por_id(request.id)
        except Exception as e:
            logger.error("erro ao buscar usuario id=%s: %s", request.id, e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

        if not usuario:
            context.abort(grpc.StatusCode.NOT_FOUND, "usuario nao encontrado")
        return _para_proto(usuario)

    def ListarUsuarios(self, request, context):
        try:
            usuarios = repositorio.listar_usuarios()
            return usuarios_pb2.ListaUsuarios(usuarios=[_para_proto(u) for u in usuarios])
        except Exception as e:
            logger.error("erro ao listar usuarios: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

    def AtualizarUsuario(self, request, context):
        try:
            atual = repositorio.buscar_por_id(request.id)
        except Exception as e:
            logger.error("erro ao consultar usuario para atualizar: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

        if not atual:
            context.abort(grpc.StatusCode.NOT_FOUND, "usuario nao encontrado")

        # campos em branco mantem os valores atuais
        nome = request.nome.strip() if request.nome.strip() else atual["nome"]
        email = request.email.strip().lower() if request.email.strip() else atual["email"]
        plano = request.plano.strip().upper() if request.plano.strip() else atual["plano"]

        if plano not in PLANOS_VALIDOS:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "plano invalido")

        if request.senha:
            senha_hash = bcrypt.hashpw(request.senha.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        else:
            senha_hash = atual["senha_hash"]

        pendencia = request.pendencia if request.alterar_pendencia else atual["pendencia"]

        try:
            atualizado = repositorio.atualizar_usuario(
                request.id, nome, email, senha_hash, plano, pendencia
            )
            logger.info("usuario atualizado id=%s plano=%s pendencia=%s", request.id, plano, pendencia)
            return _para_proto(atualizado)
        except repositorio.EmailJaCadastradoError as e:
            context.abort(grpc.StatusCode.ALREADY_EXISTS, str(e))
        except repositorio.DadosInvalidosError as e:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        except Exception as e:
            logger.error("erro ao atualizar usuario: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

    def RemoverUsuario(self, request, context):
        try:
            apagou = repositorio.remover_usuario(request.id)
        except Exception as e:
            logger.error("erro ao remover usuario: %s", e)
            context.abort(grpc.StatusCode.INTERNAL, "erro interno no servidor")

        if not apagou:
            context.abort(grpc.StatusCode.NOT_FOUND, "usuario nao encontrado")

        logger.info("usuario removido id=%s", request.id)
        return usuarios_pb2.Vazio()


def aguardar_banco(tentativas: int = 15, intervalo: float = 2.0) -> None:
    for tentativa in range(1, tentativas + 1):
        try:
            conn = repositorio.obter_conexao()
            conn.close()
            logger.info("conexao com users_db estabelecida")
            return
        except Exception as e:
            logger.warning("aguardando users_db (%s/%s): %s", tentativa, tentativas, e)
            time.sleep(intervalo)
    raise RuntimeError("nao foi possivel conectar ao users_db")


def iniciar() -> None:
    aguardar_banco()
    porta = os.getenv("USERS_GRPC_PORT", "50051")
    servidor = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    usuarios_pb2_grpc.add_UsuariosServicer_to_server(UsuariosServico(), servidor)
    servidor.add_insecure_port(f"0.0.0.0:{porta}")
    servidor.start()
    logger.info("servidor grpc escutando na porta %s", porta)
    servidor.wait_for_termination()


if __name__ == "__main__":
    iniciar()

