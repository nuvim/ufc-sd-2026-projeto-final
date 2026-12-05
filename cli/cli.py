import argparse
import json
import os
from pathlib import Path
import sys

import requests

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/")
PASTA_SESSAO = Path(os.getenv("SESSAO_DIR", str(Path.home() / ".reservas")))
ARQUIVO_SESSAO = PASTA_SESSAO / "sessao.json"
TIMEOUT = 5.0


def salvar_sessao(dados: dict) -> None:
    PASTA_SESSAO.mkdir(parents=True, exist_ok=True)
    ARQUIVO_SESSAO.write_text(json.dumps(dados, indent=2), encoding="utf-8")


def carregar_sessao() -> dict | None:
    if not ARQUIVO_SESSAO.exists():
        return None
    try:
        return json.loads(ARQUIVO_SESSAO.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def limpar_sessao() -> None:
    if ARQUIVO_SESSAO.exists():
        ARQUIVO_SESSAO.unlink()


def cabecalhos_autenticados() -> dict:
    sessao = carregar_sessao()
    if not sessao or not sessao.get("token"):
        print("Nenhuma sessao ativa. Faca login primeiro com: login --email ... --senha ...")
        sys.exit(1)
    return {"Authorization": f"Bearer {sessao['token']}"}


def chamar_gateway(
    metodo: str,
    caminho: str,
    params: dict | None = None,
    corpo: dict | None = None,
    autenticado: bool = True,
) -> tuple[int, dict | list]:
    cabecalhos = cabecalhos_autenticados() if autenticado else {}
    try:
        resp = requests.request(
            method=metodo,
            url=f"{GATEWAY_URL}{caminho}",
            params=params,
            json=corpo,
            headers=cabecalhos,
            timeout=TIMEOUT,
        )
    except requests.RequestException as exc:
        print(f"Falha de comunicacao com o gateway ({GATEWAY_URL}): {exc}")
        sys.exit(1)

    try:
        dados = resp.json()
    except ValueError:
        dados = {"erro": resp.text or "resposta sem conteudo json"}
    return resp.status_code, dados


def tratar_erro(codigo: int, dados: dict | list) -> None:
    if isinstance(dados, dict) and dados.get("status") == "RECUSADA":
        motivo = dados.get("motivo") or "regra de negocio"
        print(f"Reserva #{dados.get('id')} recusada ({codigo}): {motivo}")
        sys.exit(1)
    detalhe = dados.get("erro") if isinstance(dados, dict) else str(dados)
    print(f"Erro ({codigo}): {detalhe}")
    sys.exit(1)


def imprimir_tabela(colunas: list[str], linhas: list[list[str]]) -> None:
    if not linhas:
        print("Nenhum registro encontrado.")
        return
    larguras = [len(c) for c in colunas]
    for linha in linhas:
        for idx, valor in enumerate(linha):
            larguras[idx] = max(larguras[idx], len(valor))

    formato = " | ".join(f"{{:<{larg}}}" for larg in larguras)
    separador = "-+-".join("-" * larg for larg in larguras)
    print(formato.format(*colunas))
    print(separador)
    for linha in linhas:
        print(formato.format(*linha))


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cli",
        description="Cliente de linha de comando do sistema de reserva de quadras e salas",
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    p_cad = sub.add_parser("cadastrar", help="Cria uma nova conta de cliente")
    p_cad.add_argument("--nome", required=True)
    p_cad.add_argument("--email", required=True)
    p_cad.add_argument("--senha", required=True)

    p_login = sub.add_parser("login", help="Autentica e salva a sessao local")
    p_login.add_argument("--email", required=True)
    p_login.add_argument("--senha", required=True)

    sub.add_parser("logout", help="Encerra a sessao atual")
    sub.add_parser("eu", help="Mostra os dados do usuario autenticado")

    p_esp = sub.add_parser("espacos", help="Lista os espacos ativos")
    p_esp.add_argument("--tipo", default=None)

    p_disp = sub.add_parser("disponibilidade", help="Lista horarios livres e ocupados de um espaco")
    p_disp.add_argument("--espaco", type=int, required=True)
    p_disp.add_argument("--data", required=True, help="Data no formato AAAA-MM-DD")

    p_res = sub.add_parser("reservar", help="Solicita uma reserva de 1 hora")
    p_res.add_argument("--espaco", type=int, required=True)
    p_res.add_argument("--data", required=True, help="Data no formato AAAA-MM-DD")
    p_res.add_argument("--hora", type=int, required=True, help="Hora inteira de inicio (0 a 23)")
    p_res.add_argument("--pagamento", required=True, choices=["PIX", "CARTAO", "PLANO_SOCIO"])
    p_res.add_argument("--dados-pagamento", default="")

    p_minhas = sub.add_parser("minhas-reservas", help="Lista reservas visiveis ao usuario")
    p_minhas.add_argument("--status", default=None)

    p_canc = sub.add_parser("cancelar", help="Cancela uma reserva pelo identificador")
    p_canc.add_argument("--id", "--reserva", dest="id", type=int, required=True)

    sub.add_parser("notificacoes", help="Lista as notificacoes recebidas")

    p_ent_esp = sub.add_parser(
        "entrar-espera", help="Entra na lista de espera de um horario ja ocupado"
    )
    p_ent_esp.add_argument("--espaco", type=int, required=True)
    p_ent_esp.add_argument("--data", required=True, help="Data no formato AAAA-MM-DD")
    p_ent_esp.add_argument("--hora", type=int, required=True, help="Hora inteira de inicio (0 a 23)")

    sub.add_parser("minha-espera", help="Lista suas inscricoes ativas na lista de espera")

    p_sair_esp = sub.add_parser("sair-espera", help="Sai da lista de espera pelo identificador")
    p_sair_esp.add_argument("--id", "--espera", dest="id", type=int, required=True)

    p_criar_esp = sub.add_parser("criar-espaco", help="[ADMIN] Cadastra um novo espaco")
    p_criar_esp.add_argument("--nome", required=True)
    p_criar_esp.add_argument(
        "--tipo",
        required=True,
        choices=["QUADRA_FUTSAL", "QUADRA_VOLEI", "SALA_ESTUDO", "SALA_REUNIAO", "LABORATORIO"],
    )
    p_criar_esp.add_argument("--capacidade", type=int, required=True)
    p_criar_esp.add_argument("--preco", type=float, required=True)
    p_criar_esp.add_argument("--abre", type=int, required=True)
    p_criar_esp.add_argument("--fecha", type=int, required=True)

    p_rem_esp = sub.add_parser("remover-espaco", help="[ADMIN] Desativa um espaco")
    p_rem_esp.add_argument("--id", "--espaco", dest="id", type=int, required=True)

    sub.add_parser("usuarios", help="[ADMIN] Lista todos os usuarios")

    p_plano = sub.add_parser("definir-plano", help="[ADMIN] Altera o plano de socio de um usuario")
    p_plano.add_argument("--id", "--usuario", dest="id", type=int, required=True)
    p_plano.add_argument("--plano", required=True, choices=["NENHUM", "BASICO", "PREMIUM"])

    p_pend = sub.add_parser("definir-pendencia", help="[ADMIN] Marca ou limpa pendencia financeira")
    p_pend.add_argument("--id", "--usuario", dest="id", type=int, required=True)
    p_pend.add_argument("--ativa", required=True, choices=["sim", "nao"])

    return parser


def executar() -> None:
    args = construir_parser().parse_args()

    match args.comando:
        case "cadastrar":
            codigo, dados = chamar_gateway(
                "POST",
                "/auth/cadastro",
                corpo={"nome": args.nome, "email": args.email, "senha": args.senha},
                autenticado=False,
            )
            if codigo != 201:
                tratar_erro(codigo, dados)
            print(f"Conta criada com sucesso: id={dados['id']} nome={dados['nome']} email={dados['email']}")

        case "login":
            codigo, dados = chamar_gateway(
                "POST",
                "/auth/login",
                corpo={"email": args.email, "senha": args.senha},
                autenticado=False,
            )
            if codigo != 200:
                tratar_erro(codigo, dados)
            salvar_sessao(dados)
            u = dados["usuario"]
            print(f"Login realizado: {u['nome']} ({u['papel']}, plano {u['plano']})")

        case "logout":
            sessao = carregar_sessao()
            if sessao and sessao.get("token"):
                chamar_gateway("POST", "/auth/logout")
            limpar_sessao()
            print("Sessao encerrada.")

        case "eu":
            codigo, u = chamar_gateway("GET", "/usuarios/eu")
            if codigo != 200:
                tratar_erro(codigo, u)
            pend = "sim" if u["pendencia"] else "nao"
            imprimir_tabela(
                ["ID", "NOME", "EMAIL", "PAPEL", "PLANO", "PENDENCIA"],
                [[str(u["id"]), u["nome"], u["email"], u["papel"], u["plano"], pend]],
            )

        case "espacos":
            params = {"tipo": args.tipo} if args.tipo else None
            codigo, itens = chamar_gateway("GET", "/espacos", params=params)
            if codigo != 200:
                tratar_erro(codigo, itens)
            linhas = [
                [
                    str(e["id"]),
                    e["nome"],
                    e["tipo"],
                    str(e["capacidade"]),
                    f"R$ {e['preco_hora']:.2f}",
                    f"{e['abre']:02d}h-{e['fecha']:02d}h",
                ]
                for e in itens
            ]
            imprimir_tabela(["ID", "NOME", "TIPO", "CAP", "PRECO/H", "FUNCIONAMENTO"], linhas)

        case "disponibilidade":
            codigo, d = chamar_gateway(
                "GET",
                f"/espacos/{args.espaco}/disponibilidade",
                params={"data": args.data},
            )
            if codigo != 200:
                tratar_erro(codigo, d)
            livres = ", ".join(f"{h:02d}h" for h in d["horas_livres"]) or "nenhum"
            ocupadas = ", ".join(f"{h:02d}h" for h in d["horas_ocupadas"]) or "nenhum"
            print(f"Espaco: {d['espaco_nome']} (R$ {d['preco_hora']:.2f}/h) em {d['data']}")
            print(f"Horarios livres:   {livres}")
            print(f"Horarios ocupados: {ocupadas}")

        case "reservar":
            codigo, r = chamar_gateway(
                "POST",
                "/reservas",
                corpo={
                    "espaco_id": args.espaco,
                    "data": args.data,
                    "hora": args.hora,
                    "forma_pagamento": args.pagamento,
                    "dados_pagamento": args.dados_pagamento,
                },
            )
            if codigo not in (201, 202):
                tratar_erro(codigo, r)
            print(
                f"Reserva #{r['id']} {r['status']}: {r['espaco_nome']} em {r['data']} "
                f"as {r['hora']:02d}h (R$ {r['valor']:.2f} via {r['forma_pagamento']})"
            )
            if r.get("aviso"):
                print(f"Aviso: {r['aviso']}")

        case "minhas-reservas":
            params = {"status": args.status} if args.status else None
            codigo, itens = chamar_gateway("GET", "/reservas", params=params)
            if codigo != 200:
                tratar_erro(codigo, itens)
            linhas = [
                [
                    str(r["id"]),
                    str(r["usuario_id"]),
                    r["espaco_nome"],
                    r["data"],
                    f"{r['hora']:02d}h",
                    f"R$ {r['valor']:.2f}",
                    r["forma_pagamento"],
                    r["status"],
                    r["motivo"] or "-",
                ]
                for r in itens
            ]
            imprimir_tabela(
                ["ID", "USR", "ESPACO", "DATA", "HORA", "VALOR", "PAGAMENTO", "STATUS", "MOTIVO"],
                linhas,
            )

        case "cancelar":
            codigo, r = chamar_gateway("DELETE", f"/reservas/{args.id}")
            if codigo != 200:
                tratar_erro(codigo, r)
            print(f"Reserva #{r['id']} com status: {r['status']}")

        case "notificacoes":
            codigo, itens = chamar_gateway("GET", "/notificacoes")
            if codigo != 200:
                tratar_erro(codigo, itens)
            linhas = [
                [
                    str(n["id"]),
                    str(n["reserva_id"]),
                    n["status"],
                    n["criada_em"][:19].replace("T", " "),
                    n["mensagem"],
                ]
                for n in itens
            ]
            imprimir_tabela(["ID", "RESERVA", "STATUS", "QUANDO", "MENSAGEM"], linhas)

        case "entrar-espera":
            codigo, e = chamar_gateway(
                "POST",
                "/lista-espera",
                corpo={"espaco_id": args.espaco, "data": args.data, "hora": args.hora},
            )
            if codigo != 201:
                tratar_erro(codigo, e)
            print(
                f"Inscricao #{e['id']} na lista de espera: {e['espaco_nome']} em {e['data']} "
                f"as {e['hora']:02d}h"
            )

        case "minha-espera":
            codigo, itens = chamar_gateway("GET", "/lista-espera")
            if codigo != 200:
                tratar_erro(codigo, itens)
            linhas = [
                [
                    str(e["id"]),
                    str(e["usuario_id"]),
                    e["espaco_nome"],
                    e["data"],
                    f"{e['hora']:02d}h",
                    e["status"],
                ]
                for e in itens
            ]
            imprimir_tabela(["ID", "USR", "ESPACO", "DATA", "HORA", "STATUS"], linhas)

        case "sair-espera":
            codigo, e = chamar_gateway("DELETE", f"/lista-espera/{args.id}")
            if codigo != 200:
                tratar_erro(codigo, e)
            print(f"Inscricao #{e['id']} na lista de espera com status: {e['status']}")

        case "criar-espaco":
            codigo, criado = chamar_gateway(
                "POST",
                "/espacos",
                corpo={
                    "nome": args.nome,
                    "tipo": args.tipo,
                    "capacidade": args.capacidade,
                    "preco_hora": args.preco,
                    "abre": args.abre,
                    "fecha": args.fecha,
                },
            )
            if codigo != 201:
                tratar_erro(codigo, criado)
            print(f"Espaco criado: id={criado['id']} nome={criado['nome']}")

        case "remover-espaco":
            codigo, desativado = chamar_gateway("DELETE", f"/espacos/{args.id}")
            if codigo != 200:
                tratar_erro(codigo, desativado)
            print(f"Espaco id={desativado['id']} desativado (ativo={desativado['ativo']})")

        case "usuarios":
            codigo, itens = chamar_gateway("GET", "/usuarios")
            if codigo != 200:
                tratar_erro(codigo, itens)
            linhas = [
                [
                    str(u["id"]),
                    u["nome"],
                    u["email"],
                    u["papel"],
                    u["plano"],
                    "sim" if u["pendencia"] else "nao",
                ]
                for u in itens
            ]
            imprimir_tabela(["ID", "NOME", "EMAIL", "PAPEL", "PLANO", "PENDENCIA"], linhas)

        case "definir-plano":
            codigo, u = chamar_gateway(
                "PUT",
                f"/usuarios/{args.id}",
                corpo={"plano": args.plano},
            )
            if codigo != 200:
                tratar_erro(codigo, u)
            print(f"Plano atualizado: usuario id={u['id']} ({u['nome']}) -> {u['plano']}")

        case "definir-pendencia":
            pend = args.ativa == "sim"
            codigo, u = chamar_gateway(
                "PUT",
                f"/usuarios/{args.id}",
                corpo={"pendencia": pend},
            )
            if codigo != 200:
                tratar_erro(codigo, u)
            print(
                f"Pendencia atualizada: usuario id={u['id']} ({u['nome']}) -> "
                f"{'ativa' if u['pendencia'] else 'regular'}"
            )


if __name__ == "__main__":
    executar()

