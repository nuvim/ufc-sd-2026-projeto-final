from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import os
import threading

import requests

TIMEOUT = 5.0


def _obter_destino_e_cabecalhos() -> tuple[str, dict]:
    url_interna = os.getenv("RESERVAS_INTERNO_URL", "").strip()
    if url_interna:
        return url_interna.rstrip("/"), {"X-Usuario-Id": "2", "X-Papel": "CLIENTE"}

    gateway = os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/")
    login = requests.post(
        f"{gateway}/auth/login",
        json={"email": "ana@reservas.local", "senha": "123456"},
        timeout=TIMEOUT,
    )
    assert login.status_code == 200, f"falha no login: {login.status_code} {login.text}"
    token = login.json()["token"]
    return gateway, {"Authorization": f"Bearer {token}"}


def test_dez_requisicoes_simultaneas_apenas_uma_reserva_vence():
    base_url, cabecalhos = _obter_destino_e_cabecalhos()
    data_alvo = (date.today() + timedelta(days=20)).isoformat()
    espaco_id = 1
    hora_alvo = 19

    # limpa eventual reserva ativa anterior para manter o teste repetivel
    existentes = requests.get(f"{base_url}/reservas", headers=cabecalhos, timeout=TIMEOUT)
    if existentes.status_code == 200:
        for item in existentes.json():
            if (
                item["espaco_id"] == espaco_id
                and item["data"] == data_alvo
                and item["hora"] == hora_alvo
                and item["status"] in ("PENDENTE", "CONFIRMADA")
            ):
                requests.delete(
                    f"{base_url}/reservas/{item['id']}",
                    headers=cabecalhos,
                    timeout=TIMEOUT,
                )

    barreira = threading.Barrier(10)
    carga = {
        "espaco_id": espaco_id,
        "data": data_alvo,
        "hora": hora_alvo,
        "forma_pagamento": "PIX",
        "dados_pagamento": "",
    }

    def disparar(_: int) -> tuple[int, dict]:
        barreira.wait(timeout=TIMEOUT)
        resp = requests.post(
            f"{base_url}/reservas",
            json=carga,
            headers=cabecalhos,
            timeout=TIMEOUT,
        )
        return resp.status_code, resp.json()

    with ThreadPoolExecutor(max_workers=10) as pool:
        resultados = list(pool.map(disparar, range(10)))

    codigos = [codigo for codigo, _ in resultados]
    assert codigos.count(201) == 1, f"esperava 1x 201, obteve: {codigos}"
    assert codigos.count(409) == 9, f"esperava 9x 409, obteve: {codigos}"

    vencedora = next(corpo for codigo, corpo in resultados if codigo == 201)
    limpeza = requests.delete(
        f"{base_url}/reservas/{vencedora['id']}",
        headers=cabecalhos,
        timeout=TIMEOUT,
    )
    assert limpeza.status_code == 200

