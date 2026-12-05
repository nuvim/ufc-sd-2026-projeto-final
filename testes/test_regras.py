import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validacao_service"))

from regras import PedidoInvalidoError, validar


def _pedido_base(**alteracoes) -> dict:
    base = {
        "tipo": "validar_reserva",
        "reserva_id": 1,
        "usuario_id": 2,
        "valor": 80.0,
        "forma_pagamento": "PIX",
        "dados_pagamento": "",
        "plano": "BASICO",
        "pendencia": False,
        "reservas_semana": 0,
    }
    base.update(alteracoes)
    return base


def test_recusa_usuario_com_pendencia():
    pedido = _pedido_base(pendencia=True, forma_pagamento="PIX")

    aprovado, motivo = validar(pedido)

    assert aprovado is False
    assert motivo == "usuario com pendencia financeira"


def test_recusa_valor_zero_ou_negativo():
    pedido = _pedido_base(valor=0.0)

    aprovado, motivo = validar(pedido)

    assert aprovado is False
    assert motivo == "valor da reserva invalido"


def test_recusa_plano_socio_sem_plano_ativo():
    pedido = _pedido_base(forma_pagamento="PLANO_SOCIO", plano="NENHUM")

    aprovado, motivo = validar(pedido)

    assert aprovado is False
    assert motivo == "usuario nao possui plano de socio ativo"


def test_recusa_plano_basico_no_limite_semanal():
    pedido = _pedido_base(forma_pagamento="PLANO_SOCIO", plano="BASICO", reservas_semana=3)

    aprovado, motivo = validar(pedido)

    assert aprovado is False
    assert motivo == "limite semanal do plano basico atingido"


def test_aprova_plano_basico_abaixo_do_limite():
    pedido = _pedido_base(forma_pagamento="PLANO_SOCIO", plano="BASICO", reservas_semana=2)

    aprovado, motivo = validar(pedido)

    assert aprovado is True
    assert motivo is None


def test_aprova_plano_premium_sem_limite_semanal():
    pedido = _pedido_base(forma_pagamento="PLANO_SOCIO", plano="PREMIUM", reservas_semana=10)

    aprovado, motivo = validar(pedido)

    assert aprovado is True
    assert motivo is None


def test_aprova_socio_basico_pagando_pix_mesmo_com_cota_cheia():
    pedido = _pedido_base(forma_pagamento="PIX", plano="BASICO", reservas_semana=3)

    aprovado, motivo = validar(pedido)

    assert aprovado is True
    assert motivo is None


def test_aprova_cartao_com_dezesseis_digitos_e_final_par():
    pedido = _pedido_base(forma_pagamento="CARTAO", dados_pagamento="4111222233334442")

    aprovado, motivo = validar(pedido)

    assert aprovado is True
    assert motivo is None


def test_recusa_cartao_com_final_impar_ou_curto():
    pedido_impar = _pedido_base(forma_pagamento="CARTAO", dados_pagamento="4111222233334443")
    pedido_curto = _pedido_base(forma_pagamento="CARTAO", dados_pagamento="1234")

    aprovado_impar, motivo_impar = validar(pedido_impar)
    aprovado_curto, _ = validar(pedido_curto)

    assert aprovado_impar is False
    assert motivo_impar == "pagamento no cartao recusado"
    assert aprovado_curto is False


def test_aprova_pagamento_pix():
    pedido = _pedido_base(forma_pagamento="PIX", plano="NENHUM")

    aprovado, motivo = validar(pedido)

    assert aprovado is True
    assert motivo is None


def test_levanta_erro_para_tipo_ou_forma_invalida():
    pedido_tipo = _pedido_base(tipo="outro_evento")
    pedido_forma = _pedido_base(forma_pagamento="BOLETO")

    with pytest.raises(PedidoInvalidoError):
        validar(pedido_tipo)

    with pytest.raises(PedidoInvalidoError):
        validar(pedido_forma)



def test_recusa_laboratorio_sem_plano():
    pedido = _pedido_base(tipo_espaco="LABORATORIO", plano="NENHUM")

    aprovado, motivo = validar(pedido)

    assert aprovado is False
    assert motivo == "laboratorio exige plano de socio BASICO ou PREMIUM"


def test_aprova_laboratorio_com_plano_basico():
    pedido = _pedido_base(tipo_espaco="LABORATORIO", plano="BASICO")

    aprovado, motivo = validar(pedido)

    assert aprovado is True
    assert motivo is None
