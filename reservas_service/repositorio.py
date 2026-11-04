import os
import psycopg2
from psycopg2 import errors


class DadosEspacoInvalidosError(Exception):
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

