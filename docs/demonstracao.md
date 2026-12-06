# Roteiro de Demonstracao

Roteiro passo a passo para demonstrar o funcionamento integrado do sistema em menos de 12 minutos, cobrindo os quatro mecanismos de comunicacao (HTTP/REST, gRPC, Sockets TCP e RabbitMQ), controle de concorrencia, confiabilidade (outbox e reprocessamento automatico), laboratorios e lista de espera. Para executar em Kubernetes local (minikube), veja `k8s/README.md`.

## 1. Subida limpa dos containers (~1 min)

Na pasta raiz do repositorio:

```powershell
docker compose down -v
docker compose up --build -d
docker compose ps
```

Saida esperada: os sete servicos (`postgres`, `rabbitmq`, `users_service`, `validacao_service`, `reservas_service`, `notificacao_service` e `gateway_service`) aparecem com estado `healthy`, expondo ao host apenas as portas `8080` (gateway REST) e `15672` (painel do RabbitMQ, credenciais `guest` / `guest`).

Checagem rapida do gateway:

```powershell
Invoke-RestMethod http://localhost:8080/saude
```

Saida esperada: `status = ok` e `servico = gateway_service`. A especificacao interativa das rotas REST pode ser aberta no navegador em `http://localhost:8080/docs`.

## 2. Login, perfil e catalogo de espacos (~1 min)

Tentativa de operacao sem sessao ativa:

```powershell
docker compose run --rm cli eu
```

Saida esperada: aviso de que nao ha sessao ativa.

Autenticacao com conta de cliente sem plano (`ana@reservas.local`, senha `123456`):

```powershell
docker compose run --rm cli login --email ana@reservas.local --senha 123456
docker compose run --rm cli eu
docker compose run --rm cli espacos
docker compose run --rm cli disponibilidade --espaco 1 --data 2026-12-10
```

Saida esperada:
- `Login realizado: Ana (CLIENTE, plano NENHUM)` (validado no `users_service` via gRPC e salvo no volume `sessao_cli`).
- Tabela com os dados da usuaria autenticada.
- Tabela com os sete espacos iniciais e seus horarios de funcionamento.
- Grade do espaco `1` (`Quadra de futsal 1`) listando `08h` a `21h` como livres e nenhum horario ocupado.

## 3. Reserva confirmada ponta a ponta (~1 min)

```powershell
docker compose run --rm cli reservar --espaco 1 --data 2026-12-10 --hora 18 --pagamento PIX
docker compose run --rm cli disponibilidade --espaco 1 --data 2026-12-10
```

Saida esperada:
- `Reserva #1 CONFIRMADA: Quadra de futsal 1 em 2026-12-10 as 18h (R$ 80.00 via PIX)`.
- Nos bastidores, o pedido atravessou REST (`cli -> gateway -> reservas_service`), gRPC (`ValidarToken` e `ObterUsuario`), PostgreSQL (`PENDENTE` -> `CONFIRMADA`), Socket TCP (`validacao_service`) e RabbitMQ (`reserva.confirmada` -> `notificacao_service`).
- Na disponibilidade seguinte, `18h` passa para `Horarios ocupados`.

## 4. Regras de negocio e recusa via Socket TCP (~1.5 min)

Tentativa de usar `PLANO_SOCIO` sem possuir plano ativo:

```powershell
docker compose run --rm cli reservar --espaco 2 --data 2026-12-10 --hora 19 --pagamento PLANO_SOCIO
```

Saida esperada: `Reserva #2 recusada (422): usuario nao possui plano de socio ativo`.

Troca para o usuario `davi@reservas.local` (possui pendencia financeira cadastrada no banco inicial):

```powershell
docker compose run --rm cli login --email davi@reservas.local --senha 123456
docker compose run --rm cli reservar --espaco 3 --data 2026-12-10 --hora 10 --pagamento PIX
```

Saida esperada: `Reserva #3 recusada (422): usuario com pendencia financeira`.

Retorno para `ana@reservas.local` para inspecionar reservas e notificacoes gravadas:

```powershell
docker compose run --rm cli login --email ana@reservas.local --senha 123456
docker compose run --rm cli minhas-reservas
docker compose run --rm cli notificacoes
```

Saida esperada: listagem das reservas `#1` (`CONFIRMADA`) e `#2` (`RECUSADA`) e de suas respectivas mensagens persistidas pelo `notificacao_service`.

## 5. Conflito de horario e teste de concorrencia (~1 min)

Tentativa direta de reservar novamente o horario `18h` ja ocupado no espaco `1`:

```powershell
docker compose run --rm cli reservar --espaco 1 --data 2026-12-10 --hora 18 --pagamento PIX
```

Saida esperada: `Erro (409): horario ja reservado para este espaco`.

Disparo simultaneo real de 10 threads sincronizadas para a mesma vaga:

```powershell
pytest -v testes/test_concorrencia.py
```

Saida esperada: `1 passed`, comprovando que o indice unico parcial `uk_reserva_ativa` aceita exatamente `1` requisicao (`201`) e rejeita as outras `9` (`409`).

## 6. Queda do `notificacao_service` e recuperacao pela fila duravel (~1.5 min)

Interrompe o consumidor de notificacoes:

```powershell
docker compose stop notificacao_service
```

Solicita uma nova reserva enquanto o `notificacao_service` esta desligado:

```powershell
docker compose run --rm cli reservar --espaco 2 --data 2026-12-10 --hora 20 --pagamento PIX
```

Saida esperada: a reserva e confirmada normalmente (`CONFIRMADA`), pois a publicacao no RabbitMQ e assincrona. No painel `http://localhost:15672` (`Queues -> notificacoes`), o evento permanece retido em disco na fila duravel.

Tentativa de listar notificacoes com o servico parado:

```powershell
docker compose run --rm cli notificacoes
```

Saida esperada: `Erro (503): servico de notificacoes indisponivel`.

Religa o servico e lista novamente apos alguns segundos:

```powershell
docker compose start notificacao_service
Start-Sleep -Seconds 5
docker compose run --rm cli notificacoes
```

Saida esperada: o `notificacao_service` reconecta ao RabbitMQ, drena a fila pendente, grava a notificacao em `notificacoes_db` e exibe o evento da reserva das `20h` no topo da tabela.

## 7. Degradacao graciosa e reprocessamento com `validacao_service` parado (~1.5 min)

```powershell
docker compose stop validacao_service
docker compose run --rm cli reservar --espaco 5 --data 2026-12-10 --hora 15 --pagamento PIX
docker compose start validacao_service
Start-Sleep -Seconds 18
docker compose run --rm cli minhas-reservas
```

Saida esperada: com o servico parado, o `reservas_service` detecta a indisponibilidade do socket TCP em ate 3 segundos, mantem o registro como `PENDENTE` e devolve `HTTP 202` com `Aviso: servico de validacao indisponivel; reserva mantida pendente`. Apos religar, o worker periodico (ciclo de 5 segundos, apos janela inicial de 10 segundos) revalida a reserva automaticamente e altera o status para `CONFIRMADA` (ou `RECUSADA`, caso viole alguma regra ou o prazo ja tenha expirado), gravando o evento na outbox.

## 8. Cancelamento idempotente e operacoes de administrador (~1 min)

```powershell
docker compose run --rm cli cancelar --id 1
docker compose run --rm cli cancelar --id 1
```

Saida esperada: ambas as chamadas respondem `Reserva #1 com status: CANCELADA`, liberando o horario `18h` e publicando `reserva.cancelada` apenas na primeira vez.

Controle de acesso por papel (`403` para cliente e `200` para administrador):

```powershell
docker compose run --rm cli usuarios
docker compose run --rm cli login --email gusttavo@reservas.local --senha 123456
docker compose run --rm cli usuarios
docker compose run --rm cli logout
```

Saida esperada:
- Com `ana@reservas.local`: `Erro (403): acesso restrito a administradores`.
- Com `gusttavo@reservas.local` (`ADMIN`): tabela completa de usuarios cadastrados, planos e situacao financeira, seguida do encerramento da sessao.

## 9. Laboratorios e lista de espera (~2 min)

```powershell
docker compose run --rm cli login --email ana@reservas.local --senha 123456
docker compose run --rm cli reservar --espaco 6 --data 2026-12-11 --hora 10 --pagamento PIX
docker compose run --rm cli reservar --espaco 1 --data 2026-12-11 --hora 18 --pagamento PIX
```

A reserva no laboratorio e recusada (Ana nao tem plano) e a da quadra e confirmada.

```powershell
docker compose run --rm cli login --email bruno@reservas.local --senha 123456
docker compose run --rm cli entrar-espera --espaco 1 --data 2026-12-11 --hora 18
```

Bruno entra na fila. Depois Ana cancela a reserva (`cancelar --id N`) e o Bruno ve a vaga liberada em `notificacoes`.

## 10. Outbox com `rabbitmq` parado (~1.5 min)

```powershell
docker compose stop rabbitmq
docker compose run --rm cli login --email ana@reservas.local --senha 123456
docker compose run --rm cli reservar --espaco 5 --data 2026-12-11 --hora 14 --pagamento PIX
docker compose exec postgres psql -U reservas_app -d reservas_db -c "SELECT id, routing_key, status, tentativas FROM eventos_outbox ORDER BY id DESC LIMIT 5;"
docker compose start rabbitmq
Start-Sleep -Seconds 20
docker compose exec postgres psql -U reservas_app -d reservas_db -c "SELECT id, routing_key, status, tentativas FROM eventos_outbox ORDER BY id DESC LIMIT 5;"
docker compose run --rm cli notificacoes
```

Saida esperada: a reserva e confirmada normalmente (`201 CONFIRMADA`) mesmo com o broker fora do ar; o evento fica registrado como `PENDENTE` na tabela `eventos_outbox` e, apos o retorno do RabbitMQ, o worker periodico republica a mensagem, atualiza o registro para `ENVIADO` e a notificacao aparece em `notificacoes`. O mesmo fluxo vale para `reserva.vaga_liberada` da lista de espera.
