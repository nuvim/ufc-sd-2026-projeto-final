class PedidoInvalidoError(Exception):
    pass


CAMPOS_OBRIGATORIOS = {
    "tipo",
    "reserva_id",
    "usuario_id",
    "valor",
    "forma_pagamento",
    "plano",
    "pendencia",
    "reservas_semana",
}
FORMAS_PAGAMENTO = {"PIX", "CARTAO", "PLANO_SOCIO"}
PLANOS = {"NENHUM", "BASICO", "PREMIUM"}


def validar(pedido: dict) -> tuple[bool, str | None]:
    if not isinstance(pedido, dict) or not CAMPOS_OBRIGATORIOS.issubset(pedido.keys()):
        raise PedidoInvalidoError("campos obrigatorios ausentes no pedido")

    if pedido.get("tipo") != "validar_reserva":
        raise PedidoInvalidoError("tipo de mensagem desconhecido")

    forma = str(pedido["forma_pagamento"]).upper()
    plano = str(pedido["plano"]).upper()

    if forma not in FORMAS_PAGAMENTO:
        raise PedidoInvalidoError("forma de pagamento invalida")

    if plano not in PLANOS:
        raise PedidoInvalidoError("plano de socio invalido")

    try:
        valor = float(pedido["valor"])
        reservas_semana = int(pedido["reservas_semana"])
    except (TypeError, ValueError) as exc:
        raise PedidoInvalidoError("valor ou contagem semanal invalidos") from exc

    if bool(pedido["pendencia"]):
        return False, "usuario com pendencia financeira"

    if valor <= 0:
        return False, "valor da reserva invalido"

    tipo_espaco = str(pedido.get("tipo_espaco", "")).upper()
    if tipo_espaco == "LABORATORIO" and plano == "NENHUM":
        return False, "laboratorio exige plano de socio BASICO ou PREMIUM"

    if forma == "PLANO_SOCIO":
        if plano == "NENHUM":
            return False, "usuario nao possui plano de socio ativo"
        if plano == "BASICO" and reservas_semana >= 3:
            return False, "limite semanal do plano basico atingido"
        return True, None

    if forma == "CARTAO":
        dados = str(pedido.get("dados_pagamento", "")).strip()
        if len(dados) == 16 and dados.isdigit() and int(dados[-1]) % 2 == 0:
            return True, None
        return False, "pagamento no cartao recusado"

    return True, None

