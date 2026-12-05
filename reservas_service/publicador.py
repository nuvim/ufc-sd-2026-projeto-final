from datetime import datetime, timezone
import json
import logging
import os
import pika
import threading
import repositorio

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

def _parametros_conexao() -> pika.ConnectionParameters:
    return pika.ConnectionParameters(
        host=HOST,
        port=PORTA,
        credentials=pika.PlainCredentials(USUARIO, SENHA),
        socket_timeout=3.0,
        blocked_connection_timeout=3.0,
        connection_attempts=1,
    )


def _publicar_no_rabbit(routing_key: str, evento: dict) -> None:
    conexao = pika.BlockingConnection(_parametros_conexao())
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
            routing_key=routing_key,
            body=json.dumps(evento).encode("utf-8"),
            properties=pika.BasicProperties(
                delivery_mode=2,
                content_type="application/json",
            ),
        )
    finally:
        if conexao.is_open:
            conexao.close()


def _tentar_publicar(routing_key: str, evento: dict, evento_id: int) -> None:
    try:
        _publicar_no_rabbit(routing_key, evento)
    except Exception as exc:
        logger.error(
            "falha ao publicar evento %s (outbox id=%s), ficara PENDENTE: %s",
            routing_key,
            evento_id,
            exc,
        )
        try:
            repositorio.registrar_falha_outbox(evento_id, str(exc))
        except Exception as exc_db:
            logger.error("falha ao registrar erro na outbox id=%s: %s", evento_id, exc_db)
        return

    try:
        repositorio.marcar_outbox_enviado(evento_id)
    except Exception as exc_db:
        logger.error("falha ao marcar outbox id=%s como ENVIADO: %s", evento_id, exc_db)
    logger.info("evento publicado chave=%s outbox_id=%s", routing_key, evento_id)


def publicar_evento(routing_key: str, evento: dict) -> None:
    try:
        evento_id = repositorio.gravar_evento_outbox(routing_key, evento)
    except Exception as exc:
        logger.error("falha ao gravar evento %s na outbox: %s", routing_key, exc)
        try:
            _publicar_no_rabbit(routing_key, evento)
        except Exception as exc_rabbit:
            logger.error("falha ao publicar evento %s: %s", routing_key, exc_rabbit)
        return

    threading.Thread(
        target=_tentar_publicar,
        args=(routing_key, evento, evento_id),
        daemon=True,
    ).start()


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
    publicar_evento(chave, evento)


def reprocessar_outbox() -> int:
    return repositorio.processar_outbox_pendentes(_publicar_no_rabbit)


def publicar_vaga_liberada(reserva: dict, espera: dict) -> None:
    evento = {
        "reserva_id": reserva["id"],
        "usuario_id": espera["usuario_id"],
        "status": "VAGA_LIBERADA",
        "espaco": reserva["espaco_nome"],
        "data": reserva["data"],
        "hora": reserva["hora"],
        "motivo": "vaga liberada por cancelamento",
        "quando": datetime.now(timezone.utc).isoformat(),
    }
    publicar_evento("reserva.vaga_liberada", evento)
