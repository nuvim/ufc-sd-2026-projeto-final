from datetime import date, timedelta
import os
import random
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
    resp = requests.post(_url("/auth/login"), json={"email": email, "senha": senha}, timeout=TIMEOUT)
    assert resp.status_code == 200
    return resp.json()["token"], resp.json()["usuario"]


def _criar_cliente() -> tuple[str, dict]:
    sufixo = uuid.uuid4().hex[:8]
    email = f"espera.{sufixo}@reservas.local"
    cad = requests.post(
        _url("/auth/cadastro"),
        json={"nome": f"Espera {sufixo}", "email": email, "senha": "123456"},
        timeout=TIMEOUT,
    )
    assert cad.status_code == 201
    return _login(email)


def _reservar(token: str, espaco_id: int, dia: str, hora: int) -> requests.Response:
    return requests.post(
        _url("/reservas"),
        headers=_cabecalho(token),
        json={"espaco_id": espaco_id, "data": dia, "hora": hora, "forma_pagamento": "PIX"},
        timeout=TIMEOUT,
    )


def _entrar_espera(token: str, espaco_id: int, dia: str, hora: int) -> requests.Response:
    return requests.post(
        _url("/lista-espera"),
        headers=_cabecalho(token),
        json={"espaco_id": espaco_id, "data": dia, "hora": hora},
        timeout=TIMEOUT,
    )


def _notificacoes(token: str, status: str, tentativas: int = 40) -> list[dict]:
    achadas = []
    for _ in range(tentativas):
        resp = requests.get(_url("/notificacoes"), headers=_cabecalho(token), timeout=TIMEOUT)
        achadas = [n for n in resp.json() if n["status"] == status]
        if achadas:
            break
        time.sleep(0.5)
    return achadas


def test_lista_espera_e_vaga_liberada():
    token_a, _ = _criar_cliente()
    token_b, cli_b = _criar_cliente()
    token_c, _ = _criar_cliente()
    dia = (date.today() + timedelta(days=random.randint(60, 360))).isoformat()
    hora = random.randint(7, 20)

    assert _entrar_espera(token_b, 3, dia, hora).status_code == 409

    reserva_a = _reservar(token_a, 3, dia, hora)
    assert reserva_a.status_code == 201
    assert _reservar(token_b, 3, dia, hora).status_code == 409
    assert _entrar_espera(token_a, 3, dia, hora).status_code == 409

    espera_b = _entrar_espera(token_b, 3, dia, hora)
    assert espera_b.status_code == 201
    assert _entrar_espera(token_b, 3, dia, hora).status_code == 409

    espera_c = _entrar_espera(token_c, 3, dia, hora)
    assert espera_c.status_code == 201

    outro = requests.delete(
        _url(f"/lista-espera/{espera_b.json()['id']}"), headers=_cabecalho(token_c), timeout=TIMEOUT
    )
    assert outro.status_code == 403

    canc = requests.delete(
        _url(f"/reservas/{reserva_a.json()['id']}"), headers=_cabecalho(token_a), timeout=TIMEOUT
    )
    assert canc.status_code == 200

    avisos = _notificacoes(token_b, "VAGA_LIBERADA")
    assert len(avisos) == 1
    assert avisos[0]["usuario_id"] == cli_b["id"]
    assert _notificacoes(token_a, "VAGA_LIBERADA", tentativas=2) == []
    assert _notificacoes(token_c, "VAGA_LIBERADA", tentativas=2) == []

    reserva_b = _reservar(token_b, 3, dia, hora)
    assert reserva_b.status_code == 201

    saida = requests.delete(
        _url(f"/lista-espera/{espera_c.json()['id']}"), headers=_cabecalho(token_c), timeout=TIMEOUT
    )
    assert saida.json()["status"] == "CANCELADO"
    fila_c = requests.get(_url("/lista-espera"), headers=_cabecalho(token_c), timeout=TIMEOUT)
    assert fila_c.json() == []

    requests.delete(
        _url(f"/reservas/{reserva_b.json()['id']}"), headers=_cabecalho(token_b), timeout=TIMEOUT
    )


def test_laboratorio_exige_plano():
    token, cliente = _criar_cliente()
    dia = (date.today() + timedelta(days=random.randint(60, 360))).isoformat()
    hora = random.randint(8, 17)

    recusada = _reservar(token, 6, dia, hora)
    assert recusada.status_code == 422
    assert "laboratorio" in recusada.json()["motivo"]

    token_adm, _ = _login("gusttavo@reservas.local")
    requests.put(
        _url(f"/usuarios/{cliente['id']}"),
        headers=_cabecalho(token_adm),
        json={"plano": "BASICO"},
        timeout=TIMEOUT,
    )

    aprovada = _reservar(token, 6, dia, hora)
    assert aprovada.status_code == 201
    requests.delete(_url(f"/reservas/{aprovada.json()['id']}"), headers=_cabecalho(token), timeout=TIMEOUT)
