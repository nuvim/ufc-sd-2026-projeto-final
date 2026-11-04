import os
from datetime import datetime, timezone
import psycopg2
from psycopg2 import errors


class EmailJaCadastradoError(Exception):
    pass


class DadosInvalidosError(Exception):
    pass


def obter_conexao():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "postgres"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "users_db"),
        user=os.getenv("DB_USER", "users_app"),
        password=os.getenv("DB_PASSWORD", "users_dev"),
    )


def _linha_para_usuario(linha) -> dict:
    return {
        "id": linha[0],
        "nome": linha[1],
        "email": linha[2],
        "papel": linha[3],
        "plano": linha[4],
        "pendencia": linha[5],
    }


def criar_usuario(nome: str, email: str, senha_hash: str) -> dict:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO usuarios (nome, email, senha_hash, papel, plano, pendencia)
            VALUES (%s, %s, %s, 'CLIENTE', 'NENHUM', FALSE)
            RETURNING id, nome, email, papel, plano, pendencia
            """,
            (nome, email, senha_hash),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_usuario(linha)
    except errors.UniqueViolation:
        conn.rollback()
        raise EmailJaCadastradoError("email ja cadastrado")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def buscar_por_email(email: str) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, nome, email, papel, plano, pendencia, senha_hash
            FROM usuarios
            WHERE email = %s
            """,
            (email,),
        )
        linha = cur.fetchone()
        if not linha:
            return None
        usuario = _linha_para_usuario(linha[:6])
        usuario["senha_hash"] = linha[6]
        return usuario
    finally:
        cur.close()
        conn.close()


def buscar_por_id(usuario_id: int) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, nome, email, papel, plano, pendencia, senha_hash
            FROM usuarios
            WHERE id = %s
            """,
            (usuario_id,),
        )
        linha = cur.fetchone()
        if not linha:
            return None
        usuario = _linha_para_usuario(linha[:6])
        usuario["senha_hash"] = linha[6]
        return usuario
    finally:
        cur.close()
        conn.close()


def listar_usuarios() -> list[dict]:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, nome, email, papel, plano, pendencia
            FROM usuarios
            ORDER BY id
            """
        )
        return [_linha_para_usuario(linha) for linha in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def atualizar_usuario(
    usuario_id: int,
    nome: str,
    email: str,
    senha_hash: str,
    plano: str,
    pendencia: bool,
) -> dict:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE usuarios
            SET nome = %s, email = %s, senha_hash = %s, plano = %s, pendencia = %s
            WHERE id = %s
            RETURNING id, nome, email, papel, plano, pendencia
            """,
            (nome, email, senha_hash, plano, pendencia, usuario_id),
        )
        linha = cur.fetchone()
        conn.commit()
        return _linha_para_usuario(linha)
    except errors.UniqueViolation:
        conn.rollback()
        raise EmailJaCadastradoError("email ja cadastrado")
    except errors.CheckViolation:
        conn.rollback()
        raise DadosInvalidosError("plano invalido")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def remover_usuario(usuario_id: int) -> bool:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM usuarios WHERE id = %s", (usuario_id,))
        apagou = cur.rowcount > 0
        conn.commit()
        return apagou
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def criar_sessao(token: str, usuario_id: int, expira_em: datetime) -> None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO sessoes (token, usuario_id, expira_em)
            VALUES (%s, %s, %s)
            """,
            (token, usuario_id, expira_em),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def validar_sessao(token: str) -> dict | None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT s.usuario_id, u.papel, s.expira_em
            FROM sessoes s
            JOIN usuarios u ON u.id = s.usuario_id
            WHERE s.token = %s
            """,
            (token,),
        )
        linha = cur.fetchone()
        if not linha:
            return None
        usuario_id, papel, expira_em = linha
        # remove sessao vencida ao tentar validar
        if expira_em <= datetime.now(timezone.utc):
            cur.execute("DELETE FROM sessoes WHERE token = %s", (token,))
            conn.commit()
            return None
        return {"usuario_id": usuario_id, "papel": papel}
    finally:
        cur.close()
        conn.close()


def remover_sessao(token: str) -> None:
    conn = obter_conexao()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM sessoes WHERE token = %s", (token,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()

