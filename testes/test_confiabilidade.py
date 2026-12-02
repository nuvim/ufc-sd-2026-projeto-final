from datetime import date, timedelta
import os
import random
import shutil
import subprocess
import time
import uuid

import pytest
import requests

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/")
RAIZ_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIMEOUT_LENTO = 40.0

pytestmark = pytest.mark.skipif(shutil.which("docker") is None, reason="docker nao encontrado")


def _url(caminho: str) -> str:
    return f"{GATEWAY_URL}{caminho}"


def _cabecalho(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _compose(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "compose", *args],
        cwd=RAIZ_PROJETO,
        capture_output=True,
        text=True,
        check=True,
    )


def _criar_cliente_e_logar() -> str:
    sufixo = uuid.uuid4().hex[:8]
    email = f"confiab.{sufixo}@reservas.local"
    cad = requests.post(
        _url("/auth/cadastro"),
        json={"nome": f"Confiab {sufixo}", "email": email, "senha": "123456"},
        timeout=10,
    )
    assert cad.status_code == 201, cad.text
    login = requests.post(
        _url("/auth/login"), json={"email": email, "senha": "123456"}, timeout=10
    )
    assert login.status_code == 200, login.text
    return login.json()["token"]


def _buscar_reserva(token: str, data: str, hora: int, timeout: float = 30.0) -> dict:
    limite = time.time() + timeout
    while time.time() < limite:
        r = requests.get(_url("/reservas"), headers=_cabecalho(token), timeout=10)
        if r.status_code == 200:
            for item in r.json():
                if item["data"] == data and item["hora"] == hora:
                    return item
        time.sleep(1)
    pytest.fail("reserva nao foi criada")


def _reservar(token: str) -> dict:
    for _ in range(10):
        data = (date.today() + timedelta(days=random.randint(60, 300))).isoformat()
        hora = random.randint(8, 21)
        try:
            resp = requests.post(
                _url("/reservas"),
                json={"espaco_id": 1, "data": data, "hora": hora, "forma_pagamento": "PIX"},
                headers=_cabecalho(token),
                timeout=TIMEOUT_LENTO,
            )
            if resp.status_code == 409:
                continue
        except requests.RequestException:
            pass
        return _buscar_reserva(token, data, hora)
    pytest.fail("nao foi possivel achar um horario livre")


def _status_outbox(reserva_id: int) -> list[str]:
    saida = _compose(
        "exec", "-T", "postgres",
        "psql", "-U", "reservas_app", "-d", "reservas_db", "-tA",
        "-c",
        "SELECT status FROM eventos_outbox "
        f"WHERE (payload->>'reserva_id')::int = {int(reserva_id)} ORDER BY id",
    )
    return [linha.strip() for linha in saida.stdout.splitlines() if linha.strip()]


def _aguardar(condicao, timeout: float, intervalo: float = 2.0) -> bool:
    limite = time.time() + timeout
    while time.time() < limite:
        if condicao():
            return True
        time.sleep(intervalo)
    return False


@pytest.fixture
def garantir_servicos():
    yield
    _compose("start", "validacao_service", "rabbitmq")


def test_reserva_pendente_e_reprocessada_quando_validacao_volta(garantir_servicos):
    token = _criar_cliente_e_logar()

    _compose("stop", "validacao_service")
    reserva = _reservar(token)
    assert reserva["status"] == "PENDENTE", reserva
    reserva_id = reserva["id"]

    _compose("start", "validacao_service")

    def confirmada() -> bool:
        r = requests.get(_url("/reservas"), headers=_cabecalho(token), timeout=10)
        return r.status_code == 200 and any(
            i["id"] == reserva_id and i["status"] == "CONFIRMADA" for i in r.json()
        )

    assert _aguardar(confirmada, timeout=90), "reserva PENDENTE nao foi reprocessada"


def test_evento_fica_na_outbox_e_e_publicado_quando_rabbitmq_volta(garantir_servicos):
    token = _criar_cliente_e_logar()

    _compose("stop", "rabbitmq")
    reserva = _reservar(token)
    assert reserva["status"] == "CONFIRMADA", reserva
    reserva_id = reserva["id"]

    assert _aguardar(
        lambda: "PENDENTE" in _status_outbox(reserva_id), timeout=15
    ), "evento nao apareceu PENDENTE na outbox"

    _compose("start", "rabbitmq")

    assert _aguardar(
        lambda: _status_outbox(reserva_id) == ["ENVIADO"], timeout=120
    ), "evento da outbox nao foi republicado"

    def notificacao_chegou() -> bool:
        r = requests.get(_url("/notificacoes"), headers=_cabecalho(token), timeout=10)
        return r.status_code == 200 and any(n["reserva_id"] == reserva_id for n in r.json())

    assert _aguardar(notificacao_chegou, timeout=30), "notificacao nao chegou"