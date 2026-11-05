from datetime import date, timedelta
import os
import time
import uuid

import requests

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/")
TIMEOUT = 5.0


def _url(caminho: str) -> str:
    return f"{GATEWAY_URL}{caminho}"


def _cabecalho(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _login(email: str, senha: str = "123456") -> tuple[str, dict]:
    resp = requests.post(
        _url("/auth/login"),
        json={"email": email, "senha": senha},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 200, f"falha no login de {email}: {resp.status_code} {resp.text}"
    corpo = resp.json()
    return corpo["token"], corpo["usuario"]


def _criar_cliente_temporario() -> tuple[str, dict]:
    sufixo = uuid.uuid4().hex[:8]
    email = f"cliente.{sufixo}@reservas.local"
    cad = requests.post(
        _url("/auth/cadastro"),
        json={"nome": f"Cliente {sufixo}", "email": email, "senha": "123456"},
        timeout=TIMEOUT,
    )
    assert cad.status_code == 201, f"falha no cadastro: {cad.status_code} {cad.text}"
    return _login(email)


def _aguardar_notificacoes(token: str, minimo: int, tentativas: int = 15) -> list[dict]:
    itens = []
    for _ in range(tentativas):
        resp = requests.get(_url("/notificacoes"), headers=_cabecalho(token), timeout=TIMEOUT)
        assert resp.status_code == 200
        itens = resp.json()
        if len(itens) >= minimo:
            return itens
        time.sleep(0.2)
    return itens


def test_saude_e_bloqueio_sem_token():
    saude = requests.get(_url("/saude"), timeout=TIMEOUT)
    assert saude.status_code == 200
    assert saude.json()["status"] == "ok"

    sem_token = requests.get(_url("/espacos"), timeout=TIMEOUT)
    assert sem_token.status_code == 401

    token_falso = requests.get(
        _url("/usuarios/eu"),
        headers=_cabecalho("token-inexistente"),
        timeout=TIMEOUT,
    )
    assert token_falso.status_code == 401


def test_cadastro_login_perfil_e_logout():
    sufixo = uuid.uuid4().hex[:8]
    email = f"fluxo.{sufixo}@reservas.local"

    cad = requests.post(
        _url("/auth/cadastro"),
        json={"nome": "Marina Alves", "email": email, "senha": "123456"},
        timeout=TIMEOUT,
    )
    assert cad.status_code == 201
    assert cad.json()["papel"] == "CLIENTE"
    assert cad.json()["plano"] == "NENHUM"

    duplicado = requests.post(
        _url("/auth/cadastro"),
        json={"nome": "Marina Alves", "email": email, "senha": "123456"},
        timeout=TIMEOUT,
    )
    assert duplicado.status_code == 409

    senha_errada = requests.post(
        _url("/auth/login"),
        json={"email": email, "senha": "errada"},
        timeout=TIMEOUT,
    )
    assert senha_errada.status_code == 401

    token, usuario = _login(email)
    eu = requests.get(_url("/usuarios/eu"), headers=_cabecalho(token), timeout=TIMEOUT)
    assert eu.status_code == 200
    assert eu.json()["id"] == usuario["id"]

    saida = requests.post(_url("/auth/logout"), headers=_cabecalho(token), timeout=TIMEOUT)
    assert saida.status_code == 200

    pos_logout = requests.get(_url("/usuarios/eu"), headers=_cabecalho(token), timeout=TIMEOUT)
    assert pos_logout.status_code == 401


def test_autorizacao_por_papel_e_gestao_de_espacos():
    token_cli, cli = _criar_cliente_temporario()

    criar_negado = requests.post(
        _url("/espacos"),
        headers=_cabecalho(token_cli),
        json={
            "nome": "Sala Restrita",
            "tipo": "SALA_ESTUDO",
            "capacidade": 6,
            "preco_hora": 20.0,
            "abre": 8,
            "fecha": 18,
        },
        timeout=TIMEOUT,
    )
    assert criar_negado.status_code == 403

    listar_usrs_negado = requests.get(_url("/usuarios"), headers=_cabecalho(token_cli), timeout=TIMEOUT)
    assert listar_usrs_negado.status_code == 403

    alterar_plano_negado = requests.put(
        _url(f"/usuarios/{cli['id']}"),
        headers=_cabecalho(token_cli),
        json={"plano": "PREMIUM"},
        timeout=TIMEOUT,
    )
    assert alterar_plano_negado.status_code == 403

    token_adm, _ = _login("gusttavo@reservas.local")
    criado = requests.post(
        _url("/espacos"),
        headers=_cabecalho(token_adm),
        json={
            "nome": "Sala Temporaria E2E",
            "tipo": "SALA_REUNIAO",
            "capacidade": 10,
            "preco_hora": 35.0,
            "abre": 8,
            "fecha": 18,
        },
        timeout=TIMEOUT,
    )
    assert criado.status_code == 201
    espaco_id = criado.json()["id"]

    desativado = requests.delete(
        _url(f"/espacos/{espaco_id}"),
        headers=_cabecalho(token_adm),
        timeout=TIMEOUT,
    )
    assert desativado.status_code == 200
    assert desativado.json()["ativo"] is False


def test_fluxo_completo_reserva_conflito_recusa_cancelamento_e_notificacoes():
    token, usuario = _criar_cliente_temporario()
    data_alvo = (date.today() + timedelta(days=25)).isoformat()

    espacos = requests.get(_url("/espacos"), headers=_cabecalho(token), timeout=TIMEOUT)
    assert espacos.status_code == 200
    assert len(espacos.json()) >= 5

    disp_antes = requests.get(
        _url("/espacos/3/disponibilidade"),
        params={"data": data_alvo},
        headers=_cabecalho(token),
        timeout=TIMEOUT,
    )
    assert disp_antes.status_code == 200
    hora_livre = disp_antes.json()["horas_livres"][0]

    confirmada = requests.post(
        _url("/reservas"),
        headers=_cabecalho(token),
        json={
            "espaco_id": 3,
            "data": data_alvo,
            "hora": hora_livre,
            "forma_pagamento": "PIX",
            "dados_pagamento": "",
        },
        timeout=TIMEOUT,
    )
    assert confirmada.status_code == 201
    reserva_id = confirmada.json()["id"]
    assert confirmada.json()["status"] == "CONFIRMADA"

    # mesmo espaco, data e hora deve bater no indice unico parcial e responder 409
    conflito = requests.post(
        _url("/reservas"),
        headers=_cabecalho(token),
        json={
            "espaco_id": 3,
            "data": data_alvo,
            "hora": hora_livre,
            "forma_pagamento": "PIX",
            "dados_pagamento": "",
        },
        timeout=TIMEOUT,
    )
    assert conflito.status_code == 409

    outra_hora = disp_antes.json()["horas_livres"][1]
    recusada = requests.post(
        _url("/reservas"),
        headers=_cabecalho(token),
        json={
            "espaco_id": 3,
            "data": data_alvo,
            "hora": outra_hora,
            "forma_pagamento": "PLANO_SOCIO",
            "dados_pagamento": "",
        },
        timeout=TIMEOUT,
    )
    assert recusada.status_code == 422
    assert recusada.json()["status"] == "RECUSADA"
    assert "plano" in recusada.json()["motivo"]

    # cancelamento idempotente: duas chamadas devolvem 200 sem duplicar evento
    canc1 = requests.delete(_url(f"/reservas/{reserva_id}"), headers=_cabecalho(token), timeout=TIMEOUT)
    assert canc1.status_code == 200
    assert canc1.json()["status"] == "CANCELADA"

    canc2 = requests.delete(_url(f"/reservas/{reserva_id}"), headers=_cabecalho(token), timeout=TIMEOUT)
    assert canc2.status_code == 200
    assert canc2.json()["status"] == "CANCELADA"

    disp_depois = requests.get(
        _url("/espacos/3/disponibilidade"),
        params={"data": data_alvo},
        headers=_cabecalho(token),
        timeout=TIMEOUT,
    )
    assert hora_livre in disp_depois.json()["horas_livres"]

    notifs = _aguardar_notificacoes(token, minimo=3)
    status_notifs = [n["status"] for n in notifs]
    assert status_notifs.count("CONFIRMADA") == 1
    assert status_notifs.count("RECUSADA") == 1
    assert status_notifs.count("CANCELADA") == 1
    assert all(n["usuario_id"] == usuario["id"] for n in notifs)


def test_regras_pendencia_e_cota_semanal_via_gateway():
    token_davi, _ = _login("davi@reservas.local")
    data_futura = (date.today() + timedelta(days=28)).isoformat()

    pend = requests.post(
        _url("/reservas"),
        headers=_cabecalho(token_davi),
        json={
            "espaco_id": 4,
            "data": data_futura,
            "hora": 10,
            "forma_pagamento": "PIX",
            "dados_pagamento": "",
        },
        timeout=TIMEOUT,
    )
    assert pend.status_code == 422
    assert "pendencia" in pend.json()["motivo"]

    # cria usuario novo e promove para BASICO para testar a cota semanal de forma isolada
    token_socio, socio = _criar_cliente_temporario()
    token_adm, _ = _login("gusttavo@reservas.local")
    promocao = requests.put(
        _url(f"/usuarios/{socio['id']}"),
        headers=_cabecalho(token_adm),
        json={"plano": "BASICO"},
        timeout=TIMEOUT,
    )
    assert promocao.status_code == 200

    # escolhe uma segunda-feira futura para manter as reservas na mesma semana iso
    hoje = date.today()
    dias_ate_segunda = (7 - hoje.weekday()) % 7 or 7
    segunda = hoje + timedelta(days=dias_ate_segunda + 21)
    criadas = []

    for deslocamento in range(3):
        dia = (segunda + timedelta(days=deslocamento)).isoformat()
        ok = requests.post(
            _url("/reservas"),
            headers=_cabecalho(token_socio),
            json={
                "espaco_id": 4,
                "data": dia,
                "hora": 9,
                "forma_pagamento": "PLANO_SOCIO",
                "dados_pagamento": "",
            },
            timeout=TIMEOUT,
        )
        assert ok.status_code == 201
        criadas.append(ok.json()["id"])

    quarta_dia = (segunda + timedelta(days=3)).isoformat()
    bloqueada = requests.post(
        _url("/reservas"),
        headers=_cabecalho(token_socio),
        json={
            "espaco_id": 4,
            "data": quarta_dia,
            "hora": 9,
            "forma_pagamento": "PLANO_SOCIO",
            "dados_pagamento": "",
        },
        timeout=TIMEOUT,
    )
    assert bloqueada.status_code == 422
    assert "limite semanal" in bloqueada.json()["motivo"]

    avulsa = requests.post(
        _url("/reservas"),
        headers=_cabecalho(token_socio),
        json={
            "espaco_id": 4,
            "data": quarta_dia,
            "hora": 9,
            "forma_pagamento": "PIX",
            "dados_pagamento": "",
        },
        timeout=TIMEOUT,
    )
    assert avulsa.status_code == 201
    criadas.append(avulsa.json()["id"])

    for rid in criadas:
        requests.delete(_url(f"/reservas/{rid}"), headers=_cabecalho(token_socio), timeout=TIMEOUT)

