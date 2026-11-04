from datetime import datetime, timezone
import json
import logging
import os

import pika

logger = logging.getLogger("reservas_service")

HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
PORTA = int(os.getenv("RABBITMQ_PORT", "5672"))
USUARIO = os.getenv("RABBITMQ_USER", "guest")
SENHA = os.getenv("RABBITMQ_PASSWORD", "guest")

EXCHANGE = "reservas"
FILA_NOTIFICACOES = "notificacoes"
CHAVES_POR_STATUS = {
    "CONFIRMADA": "reserva.confirmada",
    "RECUSADA": "reserva.recusada",
    "CANCELADA": "reserva.cancelada",
}


def publicar_evento_reserva(reserva: dict) -> None:
    chave = CHAVES_POR_STATUS.get(reserva["status"])
    if not chave:
        return

    evento = {
        "reserva_id": reserva["id"],
        "usuario_id": reserva["usuario_id"],
        "status": reserva["status"],
        "espaco": reserva["espaco_nome"],
        "data": reserva["data"],
        "hora": reserva["hora"],
        "motivo": reserva["motivo"],
        "quando": datetime.now(timezone.utc).isoformat(),
    }

    # abre conexao dedicada por chamada pois blockingconnection nao e segura entre threads
    parametros = pika.ConnectionParameters(
        host=HOST,
        port=PORTA,
        credentials=pika.PlainCredentials(USUARIO, SENHA),
        socket_timeout=3.0,
        blocked_connection_timeout=3.0,
        connection_attempts=3,
        retry_delay=1.0,
    )

    try:
        conexao = pika.BlockingConnection(parametros)
        try:
            canal = conexao.channel()
            canal.exchange_declare(exchange=EXCHANGE, exchange_type="topic", durable=True)
            canal.queue_declare(queue=FILA_NOTIFICACOES, durable=True)
            canal.queue_bind(
                exchange=EXCHANGE,
                queue=FILA_NOTIFICACOES,
                routing_key="reserva.*",
            )
            canal.basic_publish(
                exchange=EXCHANGE,
                routing_key=chave,
                body=json.dumps(evento).encode("utf-8"),
                properties=pika.BasicProperties(
                    delivery_mode=2,
                    content_type="application/json",
                ),
            )
            logger.info("evento publicado chave=%s reserva_id=%s", chave, reserva["id"])
        finally:
            if conexao.is_open:
                conexao.close()
    except Exception as exc:
        logger.error(
            "falha ao publicar evento %s para reserva_id=%s: %s",
            chave,
            reserva["id"],
            exc,
        )

