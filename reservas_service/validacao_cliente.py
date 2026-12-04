import json
import os
import socket

HOST = os.getenv("VALIDACAO_HOST", "validacao_service")
PORTA = int(os.getenv("VALIDACAO_PORT", "5000"))
TIMEOUT_SEGUNDOS = 3.0


class ValidacaoIndisponivelError(Exception):
    pass


def solicitar_validacao(
    reserva_id: int,
    usuario_id: int,
    valor: float,
    forma_pagamento: str,
    dados_pagamento: str,
    plano: str,
    pendencia: bool,
    reservas_semana: int,
    tipo_espaco: str = "",
) -> tuple[bool, str | None]:
    pedido = {
        "tipo": "validar_reserva",
        "reserva_id": reserva_id,
        "usuario_id": usuario_id,
        "valor": valor,
        "forma_pagamento": forma_pagamento,
        "dados_pagamento": dados_pagamento,
        "plano": plano,
        "pendencia": pendencia,
        "reservas_semana": reservas_semana,
        "tipo_espaco": tipo_espaco,
    }
    carga = (json.dumps(pedido) + "\n").encode("utf-8")

    try:
        with socket.create_connection((HOST, PORTA), timeout=TIMEOUT_SEGUNDOS) as conn:
            conn.settimeout(TIMEOUT_SEGUNDOS)
            conn.sendall(carga)
            leitor = conn.makefile("r", encoding="utf-8")
            linha = leitor.readline()
    except OSError as exc:
        raise ValidacaoIndisponivelError(f"falha de comunicacao tcp: {exc}") from exc

    if not linha:
        raise ValidacaoIndisponivelError("resposta vazia do servico de validacao")

    try:
        resposta = json.loads(linha)
    except json.JSONDecodeError as exc:
        raise ValidacaoIndisponivelError("json invalido recebido na validacao") from exc

    if "erro" in resposta:
        raise ValidacaoIndisponivelError(f"erro retornado pela validacao: {resposta['erro']}")

    return bool(resposta["aprovado"]), resposta.get("motivo")

