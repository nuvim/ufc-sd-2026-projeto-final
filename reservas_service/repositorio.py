from datetime import date, timedelta
import os
import psycopg2
from psycopg2 import errors


class DadosEspacoInvalidosError(Exception):
    pass


class HorarioIndisponivelError(Exception):
    pass


class ReservaRecusadaNaoCancelavelError(Exception):
    pass


def obter_conexao():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "postgres"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "reservas_db"),
        user=os.getenv("DB_USER", "reservas_app"),
        password=os.getenv("DB_PASSWORD", "reservas_dev"),
    )


def _linha_para_espaco(linha) -> dict:
    return {
        "id": linha[0],
        "nome": linha[1],
        "tipo": linha[2],
        "capacidade": linha[3],
        "preco_hora": float(linha[4]),
        "abre": linha[5],
        "fecha": linha[6],
        "ativo": linha[7],
    }


def _linha_para_reserva(linha) -> dict:
    return {
        "id": linha[0],
        "usuario_id": linha[1],
        "espaco_id": linha[2],
        "espaco_nome": linha[3],
        "data": linha[4].isoformat(),
        "hora": linha[5],
        "valor": float(linha[6]),
        "forma_pagamento": linha[7],
        "status": linha[8],
        "motivo": linha[9],
        "criado_em": linha[10].isoformat(),
    }


def listar_espacos(tipo: str | None = None, incluir_inativos: bool = False) -> list[dict]:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        filtros = []
        parametros = []
        if not incluir_inativos:
            filtros.append("ativo = TRUE")
        if tipo:
            filtros.append("tipo = %s")
            parametros.append(tipo)

        clausula = f"WHERE {' AND '.join(filtros)}" if filtros else ""
        cur.execute(
            f"""
            SELECT id, nome, tipo, capacidade, preco_hora, abre, fecha, ativo
            FROM espacos
            {clausula}
            ORDER BY id
            """,
            tuple(parametros),
        )
        return [_linha_para_espaco(linha) for linha in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def buscar_espaco(espaco_id: int) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, nome, tipo, capacidade, preco_hora, abre, fecha, ativo
            FROM espacos
            WHERE id = %s
            """,
            (espaco_id,),
        )
        linha = cur.fetchone()
        return _linha_para_espaco(linha) if linha else None
    finally:
        cur.close()
        conn.close()


def criar_espaco(
    nome: str,
    tipo: str,
    capacidade: int,
    preco_hora: float,
    abre: int,
    fecha: int,
) -> dict:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO espacos (nome, tipo, capacidade, preco_hora, abre, fecha, ativo)
            VALUES (%s, %s, %s, %s, %s, %s, TRUE)
            RETURNING id, nome, tipo, capacidade, preco_hora, abre, fecha, ativo
            """,
            (nome, tipo, capacidade, preco_hora, abre, fecha),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_espaco(linha)
    except errors.CheckViolation as exc:
        conn.rollback()
        raise DadosEspacoInvalidosError("dados do espaco violam as restricoes") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def atualizar_espaco(
    espaco_id: int,
    nome: str,
    tipo: str,
    capacidade: int,
    preco_hora: float,
    abre: int,
    fecha: int,
    ativo: bool,
) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE espacos
            SET nome = %s, tipo = %s, capacidade = %s, preco_hora = %s,
                abre = %s, fecha = %s, ativo = %s
            WHERE id = %s
            RETURNING id, nome, tipo, capacidade, preco_hora, abre, fecha, ativo
            """,
            (nome, tipo, capacidade, preco_hora, abre, fecha, ativo, espaco_id),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_espaco(linha) if linha else None
    except errors.CheckViolation as exc:
        conn.rollback()
        raise DadosEspacoInvalidosError("dados do espaco violam as restricoes") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def desativar_espaco(espaco_id: int) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE espacos
            SET ativo = FALSE
            WHERE id = %s
            RETURNING id, nome, tipo, capacidade, preco_hora, abre, fecha, ativo
            """,
            (espaco_id,),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_espaco(linha) if linha else None
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def listar_horas_ocupadas(espaco_id: int, data_alvo: date) -> list[int]:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT hora
            FROM reservas
            WHERE espaco_id = %s AND data = %s AND status IN ('PENDENTE', 'CONFIRMADA')
            ORDER BY hora
            """,
            (espaco_id, data_alvo),
        )
        return [linha[0] for linha in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def contar_reservas_semana_socio(usuario_id: int, data_alvo: date) -> int:
    inicio_semana = data_alvo - timedelta(days=data_alvo.weekday())
    fim_semana = inicio_semana + timedelta(days=6)
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM reservas
            WHERE usuario_id = %s
              AND status = 'CONFIRMADA'
              AND forma_pagamento = 'PLANO_SOCIO'
              AND data BETWEEN %s AND %s
            """,
            (usuario_id, inicio_semana, fim_semana),
        )
        return int(cur.fetchone()[0])
    finally:
        cur.close()
        conn.close()


def criar_reserva_pendente(
    usuario_id: int,
    espaco_id: int,
    data_alvo: date,
    hora: int,
    valor: float,
    forma_pagamento: str,
    dados_pagamento: str = "",
) -> dict:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO reservas (usuario_id, espaco_id, data, hora, valor, forma_pagamento, dados_pagamento, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'PENDENTE')
            RETURNING id
            """,
            (usuario_id, espaco_id, data_alvo, hora, valor, forma_pagamento, dados_pagamento),
        )
        reserva_id = cur.fetchone()[0]
        cur.execute(
            """
            SELECT r.id, r.usuario_id, r.espaco_id, e.nome, r.data, r.hora,
                   r.valor, r.forma_pagamento, r.status, r.motivo, r.criado_em
            FROM reservas r
            JOIN espacos e ON e.id = r.espaco_id
            WHERE r.id = %s
            """,
            (reserva_id,),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_reserva(linha)
    except errors.UniqueViolation as exc:
        conn.rollback()
        raise HorarioIndisponivelError("horario ja reservado para este espaco") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def atualizar_status_reserva(
    reserva_id: int,
    novo_status: str,
    motivo: str | None = None,
) -> dict:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE reservas r
            SET status = %s, motivo = %s
            FROM espacos e
            WHERE r.id = %s AND e.id = r.espaco_id
            RETURNING r.id, r.usuario_id, r.espaco_id, e.nome, r.data, r.hora,
                      r.valor, r.forma_pagamento, r.status, r.motivo, r.criado_em
            """,
            (novo_status, motivo, reserva_id),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_reserva(linha)
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

def processar_reservas_pendentes(processar, limite: int = 20, atraso_segundos: int = 10) -> list[dict]:
    conn = obter_conexao()
    cur = conn.cursor()
    atualizadas = []
    try:
        cur.execute(
            """
            SELECT r.id, r.usuario_id, r.espaco_id, e.nome, r.data, r.hora,
                   r.valor, r.forma_pagamento, r.status, r.motivo, r.criado_em,
                   r.dados_pagamento
            FROM reservas r
            JOIN espacos e ON e.id = r.espaco_id
            WHERE r.status = 'PENDENTE'
              AND r.criado_em < NOW() - make_interval(secs => %s)
            ORDER BY r.criado_em, r.id
            LIMIT %s
            FOR UPDATE OF r SKIP LOCKED
            """,
            (atraso_segundos, limite),
        )
        for linha in cur.fetchall():
            reserva = _linha_para_reserva(linha)
            reserva["dados_pagamento"] = linha[11]

            resultado = processar(reserva)
            if resultado is None:
                continue

            novo_status, motivo = resultado
            cur.execute(
                "UPDATE reservas SET status = %s, motivo = %s WHERE id = %s",
                (novo_status, motivo, reserva["id"]),
            )
            reserva["status"] = novo_status
            reserva["motivo"] = motivo
            reserva.pop("dados_pagamento")
            atualizadas.append(reserva)
        conn.commit()
        return atualizadas
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

def buscar_reserva(reserva_id: int) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT r.id, r.usuario_id, r.espaco_id, e.nome, r.data, r.hora,
                   r.valor, r.forma_pagamento, r.status, r.motivo, r.criado_em
            FROM reservas r
            JOIN espacos e ON e.id = r.espaco_id
            WHERE r.id = %s
            """,
            (reserva_id,),
        )
        linha = cur.fetchone()
        return _linha_para_reserva(linha) if linha else None
    finally:
        cur.close()
        conn.close()


def listar_reservas(
    usuario_id: int | None = None,
    status: str | None = None,
) -> list[dict]:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        filtros = []
        parametros = []
        if usuario_id is not None:
            filtros.append("r.usuario_id = %s")
            parametros.append(usuario_id)
        if status:
            filtros.append("r.status = %s")
            parametros.append(status)

        clausula = f"WHERE {' AND '.join(filtros)}" if filtros else ""
        cur.execute(
            f"""
            SELECT r.id, r.usuario_id, r.espaco_id, e.nome, r.data, r.hora,
                   r.valor, r.forma_pagamento, r.status, r.motivo, r.criado_em
            FROM reservas r
            JOIN espacos e ON e.id = r.espaco_id
            {clausula}
            ORDER BY r.data DESC, r.hora DESC, r.id DESC
            """,
            tuple(parametros),
        )
        return [_linha_para_reserva(linha) for linha in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def cancelar_reserva(reserva_id: int) -> tuple[dict | None, bool]:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute("SELECT status FROM reservas WHERE id = %s FOR UPDATE", (reserva_id,))
        atual = cur.fetchone()
        if not atual:
            conn.rollback()
            return None, False

        status_atual = atual[0]
        if status_atual == "RECUSADA":
            conn.rollback()
            raise ReservaRecusadaNaoCancelavelError("reserva recusada nao pode ser cancelada")

        mudou_agora = False
        if status_atual in ("PENDENTE", "CONFIRMADA"):
            cur.execute(
                "UPDATE reservas SET status = 'CANCELADA' WHERE id = %s",
                (reserva_id,),
            )
            mudou_agora = True

        cur.execute(
            """
            SELECT r.id, r.usuario_id, r.espaco_id, e.nome, r.data, r.hora,
                   r.valor, r.forma_pagamento, r.status, r.motivo, r.criado_em
            FROM reservas r
            JOIN espacos e ON e.id = r.espaco_id
            WHERE r.id = %s
            """,
            (reserva_id,),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_reserva(linha), mudou_agora
    except ReservaRecusadaNaoCancelavelError:
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

def gravar_evento_outbox(routing_key: str, payload: dict) -> int:
    import json

    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO eventos_outbox (routing_key, payload)
            VALUES (%s, %s::jsonb)
            RETURNING id
            """,
            (routing_key, json.dumps(payload)),
        )
        evento_id = cur.fetchone()[0]
        conn.commit()
        return evento_id
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def marcar_outbox_enviado(evento_id: int) -> None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE eventos_outbox
            SET status = 'ENVIADO', enviado_em = NOW()
            WHERE id = %s
            """,
            (evento_id,),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def registrar_falha_outbox(evento_id: int, erro: str) -> None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE eventos_outbox
            SET tentativas = tentativas + 1, ultimo_erro = %s
            WHERE id = %s
            """,
            (erro[:500], evento_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def processar_outbox_pendentes(publicar, limite: int = 50, atraso_segundos: int = 10) -> int:
    conn = obter_conexao()
    cur = conn.cursor()
    enviados = 0
    try:
        cur.execute(
            """
            SELECT id, routing_key, payload
            FROM eventos_outbox
            WHERE status = 'PENDENTE'
              AND criado_em < NOW() - make_interval(secs => %s)
            ORDER BY criado_em, id
            LIMIT %s
            FOR UPDATE SKIP LOCKED
            """,
            (atraso_segundos, limite),
        )
        for evento_id, routing_key, payload in cur.fetchall():
            try:
                publicar(routing_key, payload)
                cur.execute(
                    """
                    UPDATE eventos_outbox
                    SET status = 'ENVIADO', enviado_em = NOW()
                    WHERE id = %s
                    """,
                    (evento_id,),
                )
                enviados += 1
            except Exception as exc:
                cur.execute(
                    """
                    UPDATE eventos_outbox
                    SET tentativas = tentativas + 1, ultimo_erro = %s
                    WHERE id = %s
                    """,
                    (str(exc)[:500], evento_id),
                )
        conn.commit()
        return enviados
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()



class ListaEsperaError(Exception):
    pass


SELECT_ESPERA = """
    SELECT l.id, l.usuario_id, l.espaco_id, e.nome, l.data, l.hora, l.status, l.criado_em
    FROM lista_espera l
    JOIN espacos e ON e.id = l.espaco_id
"""


def _linha_para_espera(linha) -> dict:
    return {
        "id": linha[0],
        "usuario_id": linha[1],
        "espaco_id": linha[2],
        "espaco_nome": linha[3],
        "data": linha[4].isoformat(),
        "hora": linha[5],
        "status": linha[6],
        "criado_em": linha[7].isoformat(),
    }


def entrar_lista_espera(usuario_id: int, espaco_id: int, data_alvo: date, hora: int) -> dict:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT usuario_id
            FROM reservas
            WHERE espaco_id = %s AND data = %s AND hora = %s
              AND status IN ('PENDENTE', 'CONFIRMADA')
            FOR SHARE
            """,
            (espaco_id, data_alvo, hora),
        )
        ocupante = cur.fetchone()
        if not ocupante:
            raise ListaEsperaError("horario livre, faca a reserva diretamente")
        if ocupante[0] == usuario_id:
            raise ListaEsperaError("voce ja possui a reserva deste horario")

        cur.execute(
            """
            INSERT INTO lista_espera (usuario_id, espaco_id, data, hora)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (usuario_id, espaco_id, data_alvo, hora),
        )
        espera_id = cur.fetchone()[0]
        cur.execute(SELECT_ESPERA + " WHERE l.id = %s", (espera_id,))
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_espera(linha)
    except errors.UniqueViolation as exc:
        conn.rollback()
        raise ListaEsperaError("voce ja esta na lista de espera deste horario") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def listar_lista_espera(usuario_id: int | None = None) -> list[dict]:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        if usuario_id is None:
            cur.execute(SELECT_ESPERA + " WHERE l.status = 'AGUARDANDO' ORDER BY l.data, l.hora, l.id")
        else:
            cur.execute(
                SELECT_ESPERA
                + " WHERE l.status = 'AGUARDANDO' AND l.usuario_id = %s ORDER BY l.data, l.hora, l.id",
                (usuario_id,),
            )
        return [_linha_para_espera(linha) for linha in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def buscar_espera(espera_id: int) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(SELECT_ESPERA + " WHERE l.id = %s", (espera_id,))
        linha = cur.fetchone()
        return _linha_para_espera(linha) if linha else None
    finally:
        cur.close()
        conn.close()


def sair_lista_espera(espera_id: int) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE lista_espera SET status = 'CANCELADO' WHERE id = %s AND status = 'AGUARDANDO'",
            (espera_id,),
        )
        cur.execute(SELECT_ESPERA + " WHERE l.id = %s", (espera_id,))
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_espera(linha) if linha else None
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def notificar_proximo_da_fila(espaco_id: int, data_alvo: date, hora: int) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id
            FROM lista_espera
            WHERE espaco_id = %s AND data = %s AND hora = %s AND status = 'AGUARDANDO'
            ORDER BY criado_em ASC, id ASC
            LIMIT 1
            FOR UPDATE
            """,
            (espaco_id, data_alvo, hora),
        )
        primeiro = cur.fetchone()
        if not primeiro:
            conn.rollback()
            return None
        cur.execute("UPDATE lista_espera SET status = 'NOTIFICADO' WHERE id = %s", (primeiro[0],))
        cur.execute(SELECT_ESPERA + " WHERE l.id = %s", (primeiro[0],))
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_espera(linha)
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()
