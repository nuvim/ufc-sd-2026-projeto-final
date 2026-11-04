import json
import logging
import os
import socket
import threading

from regras import PedidoInvalidoError, validar

logging.basicConfig(
    level=logging.INFO,
    format="[validacao_service] %(asctime)s %(levelname)s: %(message)s",
)
logger = logging.getLogger("validacao_service")

HOST = "0.0.0.0"
PORTA = int(os.getenv("VALIDACAO_PORT", "5000"))
TIMEOUT_SEGUNDOS = 3.0


def atender_conexao(conn: socket.socket) -> None:
    with conn:
        conn.settimeout(TIMEOUT_SEGUNDOS)
        try:
            leitor = conn.makefile("r", encoding="utf-8")
            linha = leitor.readline()
            # ignora abertura vazia vinda do healthcheck tcp
            if not linha:
                return

            pedido = json.loads(linha)
            aprovado, motivo = validar(pedido)
            resposta = {
                "reserva_id": pedido["reserva_id"],
                "aprovado": aprovado,
                "motivo": motivo,
            }
            logger.info(
                "reserva_id=%s usuario_id=%s forma=%s aprovado=%s motivo=%s",
                pedido["reserva_id"],
                pedido["usuario_id"],
                pedido["forma_pagamento"],
                aprovado,
                motivo,
            )
        except json.JSONDecodeError:
            resposta = {"erro": "json malformado"}
            logger.warning("pedido recusado por json malformado")
        except PedidoInvalidoError as e:
            resposta = {"erro": str(e)}
            logger.warning("pedido invalido: %s", e)
        except socket.timeout:
            resposta = {"erro": "tempo de leitura esgotado"}
            logger.warning("timeout ao ler pedido no socket")
        except Exception as e:
            resposta = {"erro": "erro interno na validacao"}
            logger.error("falha inesperada: %s", e)

        try:
            conn.sendall((json.dumps(resposta) + "\n").encode("utf-8"))
        except Exception as e:
            logger.warning("falha ao enviar resposta pelo socket: %s", e)


def iniciar() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as servidor:
        servidor.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        servidor.bind((HOST, PORTA))
        servidor.listen()
        logger.info("servidor tcp escutando em %s:%s", HOST, PORTA)

        while True:
            conn, _ = servidor.accept()
            t = threading.Thread(target=atender_conexao, args=(conn,), daemon=True)
            t.start()


if __name__ == "__main__":
    iniciar()

