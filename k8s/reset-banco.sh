#!/usr/bin/env bash
# Atualiza os scripts SQL no cluster e RECRIA o banco do zero.
# Use quando alguem alterar os arquivos de database/*.sql.
#
# ATENCAO: apaga todos os dados do Postgres (usuarios criados, reservas e
# notificacoes). O banco volta com os dados iniciais dos scripts.
#
# Uso (a partir de qualquer pasta do repositorio):
#   bash k8s/reset-banco.sh

cd "$(dirname "$0")/.." || exit 1

read -r -p "Isso apaga TODOS os dados do banco no cluster. Digite SIM para continuar: " resposta
if [ "$resposta" != "SIM" ]; then
  echo "Cancelado."
  exit 0
fi

echo "==> atualizando o ConfigMap postgres-init"
if ! kubectl create configmap postgres-init --from-file=database/ -n reservas --dry-run=client -o yaml | kubectl apply -f -; then
  echo "Falha ao atualizar o ConfigMap"
  exit 1
fi

echo "==> apagando o Postgres e o volume"
kubectl delete statefulset postgres -n reservas --ignore-not-found
kubectl delete pvc dados-postgres-0 -n reservas --ignore-not-found

echo "==> recriando o Postgres"
kubectl apply -f k8s/02-postgres.yaml
if ! kubectl rollout status statefulset/postgres -n reservas --timeout=180s; then
  echo "O Postgres nao ficou pronto a tempo"
  exit 1
fi

echo "==> reiniciando os servicos que usam o banco"
kubectl rollout restart deployment users-service reservas-service notificacao-service gateway-service -n reservas

echo
echo "Pronto. Confira as tabelas com:"
echo "  kubectl exec postgres-0 -n reservas -- psql -U reservas_app -d reservas_db -c '\\dt'"