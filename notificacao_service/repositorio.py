import os
import psycopg2


def obter_conexao():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "postgres"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "notificacoes_db"),
        user=os.getenv("DB_USER", "notificacoes_app"),
        password=os.getenv("DB_PASSWORD", "notificacoes_dev"),
    )


def _linha_para_notificacao(linha) -> dict:
    return {
        "id": linha[0],
        "usuario_id": linha[1],
        "reserva_id": linha[2],
        "status": linha[3],
        "mensagem": linha[4],
        "criada_em": linha[5].isoformat(),
    }


def gravar_notificacao(
    usuario_id: int,
    reserva_id: int,
    status: str,
    mensagem: str,
) -> dict:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO notificacoes (usuario_id, reserva_id, status, mensagem)
            VALUES (%s, %s, %s, %s)
            RETURNING id, usuario_id, reserva_id, status, mensagem, criada_em
            """,
            (usuario_id, reserva_id, status, mensagem),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_notificacao(linha)
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def listar_por_usuario(usuario_id: int) -> list[dict]:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, usuario_id, reserva_id, status, mensagem, criada_em
            FROM notificacoes
            WHERE usuario_id = %s
            ORDER BY criada_em DESC, id DESC
            """,
            (usuario_id,),
        )
        return [_linha_para_notificacao(linha) for linha in cur.fetchall()]
    finally:
        cur.close()
        conn.close()
