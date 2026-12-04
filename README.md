# Sistema de Reserva de Quadras e Salas

Projeto final da disciplina de Sistemas Distribuidos (UFC, Campus de Crateus).

Aplicacao distribuida em microsservicos independentes para reserva de quadras esportivas, salas de estudo ou reuniao e laboratorios. O sistema integra quatro mecanismos de comunicacao (HTTP/REST, gRPC, Sockets TCP e RabbitMQ), adota isolamento de banco de dados por servico no PostgreSQL e e orquestrado integralmente via Docker Compose.

## Arquitetura

![Arquitetura da solucao](docs/arquitetura.png)

```text
cli --HTTP/REST--> gateway_service --gRPC--> users_service --> users_db
                        |    |                   ^
                        |    +--HTTP/REST--> notificacao_service --> notificacoes_db
                        |                         ^
                        +--HTTP/REST--> reservas_service --gRPC--+
                                         |   |   |
                                         |   |   +--> reservas_db
                                         |   +--Sockets TCP--> validacao_service
                                         +--AMQP publica--> rabbitmq --AMQP entrega--> notificacao_service
```

| Componente | Porta interna | Exposta ao host | Comunicacao | Persistencia |
|---|---|---|---|---|
| `cli` | n/a | nao (`profile: cli`) | Cliente HTTP/REST | Volume `sessao_cli` (`/root/.reservas`) |
| `gateway_service` | `8080` | `8080` | Servidor REST; cliente gRPC e REST | Sem banco |
| `users_service` | `50051` | nao | Servidor gRPC (`proto/usuarios.proto`) | `users_db` (`users_app`) |
| `reservas_service` | `8000` | nao | Servidor REST; cliente gRPC, Socket TCP e AMQP | `reservas_db` (`reservas_app`) |
| `validacao_service` | `5000` | nao | Servidor Sockets TCP (JSON terminado em `\n`) | Sem banco (stateless) |
| `notificacao_service` | `8001` | nao | Consumidor RabbitMQ + Servidor REST | `notificacoes_db` (`notificacoes_app`) |
| `rabbitmq` | `5672` / `15672` | `15672` (painel) | Broker AMQP (exchange `topic` `reservas`) | Fila duravel `notificacoes` |
| `postgres` | `5432` | nao | Driver SQL por servico | Volume `dados_postgres` (3 bancos isolados) |

## Como subir o ambiente

Pre-requisitos: Docker e Docker Compose instalados.

```powershell
docker compose up --build -d
docker compose ps
```

Todos os sete servicos de longa duracao possuem `healthcheck` proprio e sobem na rede isolada `interna`. Caso deseje alterar portas ou credenciais padrao de desenvolvimento, copie `.env.example` para `.env` antes de subir.

Enderecos disponiveis no host:
- Gateway HTTP/REST: `http://localhost:8080` (saude em `/saude` e especificacao OpenAPI em `/docs`)
- Painel de gerencia do RabbitMQ: `http://localhost:15672` (usuario `guest`, senha `guest`)

Observacao importante sobre os scripts SQL iniciais: o PostgreSQL executa os arquivos de `database/` apenas quando o volume `dados_postgres` esta vazio. Sempre que alterar qualquer `.sql` ou quiser restaurar os dados iniciais de demonstracao, derrube os containers removendo os volumes:

```powershell
docker compose down -v
docker compose up --build -d
```

## Contas iniciais de demonstracao

Todas as contas iniciais usam a senha `123456`:

| Email | Papel | Plano | Pendencia financeira |
|---|---|---|---|
| `gusttavo@reservas.local` | `ADMIN` | `PREMIUM` | nao |
| `ana@reservas.local` | `CLIENTE` | `NENHUM` | nao |
| `bruno@reservas.local` | `CLIENTE` | `BASICO` | nao |
| `carla@reservas.local` | `CLIENTE` | `PREMIUM` | nao |
| `davi@reservas.local` | `CLIENTE` | `BASICO` | sim |

## Uso da CLI

A interface de linha de comando roda sob demanda dentro da rede do Compose e conversa exclusivamente com o `gateway_service`:

```powershell
# criar conta e autenticar
docker compose run --rm cli cadastrar --nome "Helena" --email helena@reservas.local --senha 123456
docker compose run --rm cli login --email ana@reservas.local --senha 123456
docker compose run --rm cli eu

# listar espacos, verificar horarios e solicitar reserva de 1 hora
docker compose run --rm cli espacos
docker compose run --rm cli disponibilidade --espaco 1 --data 2026-12-10
docker compose run --rm cli reservar --espaco 1 --data 2026-12-10 --hora 18 --pagamento PIX

# acompanhar reservas, notificacoes assincronas e cancelamento
docker compose run --rm cli minhas-reservas
docker compose run --rm cli notificacoes
docker compose run --rm cli cancelar --id 1

# lista de espera de um horario ocupado
docker compose run --rm cli entrar-espera --espaco 1 --data 2026-12-10 --hora 18
docker compose run --rm cli minha-espera
docker compose run --rm cli sair-espera --id 1
docker compose run --rm cli logout

# comandos exclusivos para papel ADMIN
docker compose run --rm cli login --email gusttavo@reservas.local --senha 123456
docker compose run --rm cli usuarios
docker compose run --rm cli criar-espaco --nome "Quadra de Areia" --tipo QUADRA_VOLEI --capacidade 12 --preco 50 --abre 8 --fecha 20
docker compose run --rm cli remover-espaco --id 8
docker compose run --rm cli definir-plano --id 2 --plano BASICO
docker compose run --rm cli definir-pendencia --id 5 --ativa nao
```

## Laboratorios e lista de espera

- Novo tipo de espaco `LABORATORIO` (ids `6` e `7`). So pode reservar quem tem plano `BASICO` ou `PREMIUM`.
- Se o horario estiver ocupado, o cliente entra na lista de espera. Quando a reserva for cancelada, o primeiro da fila recebe uma notificacao de vaga liberada (evento `reserva.vaga_liberada`).

Um roteiro completo de apresentacao com a sequencia de comandos e saidas esperadas esta em `docs/demonstracao.md`.

## Estrutura do repositorio

```text
proto/usuarios.proto          contrato gRPC unico do servico de usuarios
gateway_service/              ponto de entrada REST (8080), autenticacao e roteamento
users_service/                servidor gRPC (50051), sessoes com validade e bcrypt
reservas_service/             nucleo de espacos e reservas (REST, gRPC, Socket TCP e AMQP)
validacao_service/            regras financeiras e de plano via Sockets TCP (5000)
notificacao_service/          consumidor RabbitMQ e historico REST (8001)
cli/                          cliente de linha de comando
database/                     scripts SQL dos tres bancos isolados e carga inicial
testes/                       testes unitarios, de fluxo ponta a ponta e de concorrencia
docs/                         roteiro de demonstracao e diagrama da arquitetura
docker-compose.yml            orquestracao completa dos containers, rede e volumes
.env.example                  variaveis de ambiente com valores padrao de desenvolvimento
```

## Como executar os testes

Instalacao das dependencias de teste (apenas `pytest` e `requests`):

```powershell
pip install -r testes/requirements.txt
```

1. Testes unitarios das regras de validacao (rodam isolados, sem precisar do Docker):

```powershell
pytest -v testes/test_regras.py
```

2. Testes de fluxo integrado e de concorrencia (com os containers em execucao):

```powershell
pytest -v testes/test_fluxo.py testes/test_concorrencia.py testes/test_lista_espera.py
```

Caso `GATEWAY_PORT` tenha sido alterada no ambiente, defina `GATEWAY_URL` apontando para o endereco correspondente antes de rodar o `pytest`.
