import json
import logging
import os
import threading
import time

import pika

import repositorio

logger = logging.getLogger("notificacao_service")

HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
PORTA = int(os.getenv("RABBITMQ_PORT", "5672"))
USUARIO = os.getenv("RABBITMQ_USER", "guest")
SENHA = os.getenv("RABBITMQ_PASSWORD", "guest")

EXCHANGE = "reservas"
FILA = "notificacoes"
CAMPOS_EVENTO = {"reserva_id", "usuario_id", "status", "espaco", "data", "hora"}


def _montar_texto(evento: dict) -> str:
    reserva_id = int(evento["reserva_id"])
    espaco = str(evento["espaco"])
    data = str(evento["data"])
    hora = int(evento["hora"])
    status = str(evento["status"]).upper()
    motivo = evento.get("motivo")

    if status == "CONFIRMADA":
        return f"Reserva #{reserva_id} confirmada: {espaco} em {data} as {hora}h"
    if status == "RECUSADA":
        detalhe = motivo if motivo else "regra de validacao"
        return f"Reserva #{reserva_id} recusada ({espaco} em {data} as {hora}h): {detalhe}"
    if status == "CANCELADA":
        return f"Reserva #{reserva_id} cancelada: {espaco} em {data} as {hora}h"
    if status == "VAGA_LIBERADA":
        return (
            f"Vaga liberada! {espaco} em {data} as {hora}h ficou disponivel "
            f"(origem: reserva #{reserva_id})"
        )
    return f"Reserva #{reserva_id} atualizada para {status}: {espaco} em {data} as {hora}h"


def _processar_mensagem(canal, metodo, _propriedades, corpo: bytes) -> None:
    try:
        evento = json.loads(corpo.decode("utf-8"))
        if not isinstance(evento, dict) or not CAMPOS_EVENTO.issubset(evento.keys()):
            raise ValueError("campos obrigatorios ausentes no evento")

        usuario_id = int(evento["usuario_id"])
        reserva_id = int(evento["reserva_id"])
        status = str(evento["status"]).upper()
        texto = _montar_texto(evento)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
        logger.warning("mensagem invalida descartada da fila: %s", exc)
        # descarta sem recolocar na fila para evitar loop infinito
        canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=False)
        return

    try:
        gravada = repositorio.gravar_notificacao(usuario_id, reserva_id, status, texto)
        canal.basic_ack(delivery_tag=metodo.delivery_tag)
        logger.info(
            "notificacao gravada id=%s usuario_id=%s reserva_id=%s status=%s",
            gravada["id"],
            usuario_id,
            reserva_id,
            status,
        )
    except Exception as exc:
        logger.error("falha ao gravar notificacao no banco: %s", exc)
        time.sleep(1.0)
        canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)


def executar_loop(evento_parada: threading.Event) -> None:
    while not evento_parada.is_set():
        conexao = None
        try:
            parametros = pika.ConnectionParameters(
                host=HOST,
                port=PORTA,
                credentials=pika.PlainCredentials(USUARIO, SENHA),
                heartbeat=30,
                blocked_connection_timeout=10,
            )
            conexao = pika.BlockingConnection(parametros)
            canal = conexao.channel()
            canal.exchange_declare(exchange=EXCHANGE, exchange_type="topic", durable=True)
            canal.queue_declare(queue=FILA, durable=True)
            canal.queue_bind(exchange=EXCHANGE, queue=FILA, routing_key="reserva.*")
            canal.basic_qos(prefetch_count=1)
            canal.basic_consume(
                queue=FILA,
                on_message_callback=_processar_mensagem,
                auto_ack=False,
            )
            logger.info("consumidor conectado ao rabbitmq aguardando eventos em %s", FILA)

            while not evento_parada.is_set() and conexao.is_open:
                conexao.process_data_events(time_limit=1.0)
        except Exception as exc:
            if not evento_parada.is_set():
                logger.warning("conexao com rabbitmq indisponivel, tentando novamente em 3s: %s", exc)
                evento_parada.wait(3.0)
        finally:
            if conexao is not None and conexao.is_open:
                try:
                    conexao.close()
                except Exception:
                    pass
