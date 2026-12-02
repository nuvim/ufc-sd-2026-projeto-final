# Kubernetes: como rodar o projeto

Esta pasta contém os manifestos para executar todo o sistema (5 microsserviços, Postgres e RabbitMQ) em um cluster Kubernetes local, usando **minikube**. O Docker Compose da raiz do repositório continua funcionando normalmente; use um ou outro, não os dois ao mesmo tempo (ambos usam a porta 8080 da máquina).

## O que tem aqui

| Arquivo | O que cria |
|---|---|
| `00-namespace.yaml` | Namespace `reservas`, que agrupa todos os recursos |
| `01-config.yaml` | ConfigMap `app-config` (portas e endereços) e Secret `app-secrets` (credenciais de desenvolvimento) |
| `02-postgres.yaml` | Postgres 16 como StatefulSet, com volume persistente e os scripts de `database/` |
| `03-rabbitmq.yaml` | RabbitMQ com painel de administração |
| `04-users.yaml` | `users-service` (gRPC, porta 50051) |
| `05-validacao.yaml` | `validacao-service` (Sockets TCP, porta 5000) |
| `06-reservas.yaml` | `reservas-service` (REST, porta 8000) |
| `07-notificacao.yaml` | `notificacao-service` (REST na porta 8001 e consumidor RabbitMQ) |
| `08-gateway.yaml` | `gateway-service` (REST, porta 8080), a única porta de entrada |
| `rebuild.sh` | Reconstrói as imagens, carrega no minikube e reinicia os pods |
| `reset-banco.sh` | Atualiza os scripts SQL e recria o banco do zero |

## Pré-requisitos

- Docker, `kubectl` e `minikube`, instalados no mesmo terminal Linux (por exemplo, o Ubuntu do WSL). Confira com `docker --version`, `kubectl version --client` e `minikube version`.
- Python com `requests` para rodar a CLI e os testes (`pip install requests`), em qualquer terminal que alcance `localhost:8080`.

Os comandos de Docker, minikube e kubectl abaixo são executados na raiz do repositório, no terminal Linux. Os comandos `python` podem ser executados em outro terminal (por exemplo, o PowerShell do Windows), porque o `port-forward` publica a porta em `localhost`.

## Primeira execução

1. Suba o cluster local:
   ```
   minikube start --driver=docker
   ```
2. Construa as imagens e carregue no minikube (os deployments ainda não existem, então o script só avisa isso):
   ```
   bash k8s/rebuild.sh
   ```
3. Crie o namespace, a configuração e o ConfigMap com os scripts SQL:
   ```
   kubectl apply -f k8s/00-namespace.yaml
   kubectl apply -f k8s/01-config.yaml
   kubectl create configmap postgres-init --from-file=database/ -n reservas
   ```
4. Aplique o restante:
   ```
   kubectl apply -f k8s/
   ```
5. Aguarde os 7 pods ficarem `1/1 Running` (alguns serviços podem reiniciar uma vez enquanto esperam o banco e o RabbitMQ):
   ```
   kubectl get pods -n reservas -w
   ```

   Na primeira vez, o cluster baixa as imagens do Postgres e do RabbitMQ, o que pode levar vários minutos. Enquanto o Postgres não está pronto, é normal `users-service`, `reservas-service` e `notificacao-service` ficarem em `CrashLoopBackOff`; eles se estabilizam sozinhos depois.

   Use sempre `-n reservas` nos comandos `kubectl` (um `kubectl get pods` sem o namespace olha o lugar errado e não mostra nada). Para não repetir, defina o namespace padrão: `kubectl config set-context --current --namespace=reservas`.

## Acessar o sistema

O cluster não expõe portas diretamente. Use `port-forward`, cada um em um terminal que fica aberto:

```
kubectl port-forward svc/gateway-service 8080:8080 -n reservas
kubectl port-forward svc/rabbitmq 15672:15672 -n reservas
```

- Gateway: http://localhost:8080/saude e a documentação das rotas em http://localhost:8080/docs.
- Painel do RabbitMQ: http://localhost:15672 (usuário `guest`, senha `guest`).

Se o painel mostrar "conexão recusada", o `port-forward` do RabbitMQ não está rodando (ele precisa ficar ativo no terminal). Como o painel abre várias conexões e pode derrubar o túnel, uma alternativa é reabri-lo automaticamente:

```
while true; do kubectl port-forward svc/rabbitmq 15672:15672 -n reservas; sleep 1; done
```

## Testar

Instale as dependências da CLI e dos testes uma vez (no terminal onde roda o Python):

```
python -m pip install -r cli/requirements.txt
python -m pip install -r testes/requirements.txt
```

Com o port-forward do gateway ativo, a CLI e os testes já apontam para `http://localhost:8080`:

```
python cli/cli.py login --email ana@reservas.local --senha 123456
python cli/cli.py espacos
python cli/cli.py reservar --espaco 1 --data 2026-12-10 --hora 18 --pagamento PIX
python cli/cli.py notificacoes
pytest testes/test_fluxo.py
```

A reserva deve sair `CONFIRMADA` e, em seguida, a notificação deve aparecer. Isso percorre REST, gRPC, Sockets TCP e RabbitMQ no cluster.

## Quando o código mudar

As imagens são locais, então código novo exige reconstruir, recarregar e reiniciar. O script faz tudo:

```
bash k8s/rebuild.sh                    # todos os serviços
bash k8s/rebuild.sh reservas gateway   # só os informados
```

Serviços válidos: `users`, `validacao`, `reservas`, `notificacao`, `gateway`. Como o pod do gateway é recriado, o port-forward dele cai e precisa ser iniciado de novo.

## Quando os scripts SQL mudarem

Os arquivos de `database/` só rodam na primeira inicialização do Postgres, com o volume vazio. Para aplicar mudanças:

```
bash k8s/reset-banco.sh
```

O script pede confirmação, porque **apaga todos os dados** (usuários criados, reservas e notificações) e volta com os dados iniciais.

## Limpar tudo

```
kubectl delete namespace reservas
```

Remove todos os recursos do projeto, inclusive o volume do banco. Para apagar o cluster inteiro: `minikube delete`.

## Como o Compose foi traduzido

| Docker Compose | Kubernetes |
|---|---|
| Serviço `users_service` | Deployment + Service `users-service` (Services não aceitam `_` no nome) |
| `environment` | ConfigMap `app-config` (via `envFrom`) e Secret `app-secrets` |
| `healthcheck` | `readinessProbe` e `livenessProbe` |
| `depends_on` | Sem equivalente direto: os pods reiniciam até as dependências ficarem prontas |
| Volume `dados_postgres` | PersistentVolumeClaim do StatefulSet `postgres` |
| `./database` montado em `initdb.d` | ConfigMap `postgres-init` montado no mesmo caminho |
| `ports: 8080:8080` | `kubectl port-forward` |

Detalhe importante: o Kubernetes injeta sozinho variáveis de ambiente para cada Service (por exemplo `RABBITMQ_PORT=tcp://...`), o que quebraria o código. Por isso os pods usam `enableServiceLinks: false` e o ConfigMap define `RABBITMQ_PORT` explicitamente.

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| CLI ou testes com "conexão recusada" na porta 8080 | O `port-forward` do gateway caiu ou foi fechado. Suba de novo. |
| `ErrImagePull` ou `ImagePullBackOff` | A imagem não está no minikube. Rode `bash k8s/rebuild.sh`. |
| Pod com código antigo depois do rebuild | Rode `kubectl rollout restart deployment/NOME-service -n reservas`. |
| `CrashLoopBackOff` | Veja o motivo com `kubectl logs deployment/NOME-service -n reservas`. |
| `kubectl` não conecta ao servidor | O minikube parou. Rode `minikube start`; os dados do banco continuam lá. |
| Tabelas novas não aparecem | Rode `bash k8s/reset-banco.sh`. |
| `ModuleNotFoundError: No module named 'requests'` | Instale as dependências: `python -m pip install -r cli/requirements.txt`. |
| `kubectl get pods` não mostra nada | Falta o namespace: use `-n reservas`. |
| Pods em `CrashLoopBackOff` logo após subir | Normal enquanto o Postgres baixa a imagem e inicia; aguarde alguns minutos. |
| Painel do RabbitMQ com "conexão recusada" | Suba o `port-forward` do RabbitMQ (veja "Acessar o sistema"). |
| Erro `$'\r': command not found` ao rodar um `.sh` | O arquivo ficou com quebras de linha do Windows. Rode `sed -i 's/\r$//' k8s/*.sh` e tente de novo. |