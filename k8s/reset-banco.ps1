# Atualiza os scripts SQL no cluster e RECRIA o banco do zero.
# Usar quando alguem alterar os arquivos de database/*.sql.
#
# ATENCAO: apaga todos os dados do Postgres (usuarios criados, reservas e
# notificacoes). O banco volta com os dados iniciais dos scripts.
#
# Uso (a partir de qualquer pasta do repositorio):
#   .\k8s\reset-banco.ps1

Set-Location (Split-Path -Parent $PSScriptRoot)

$resposta = Read-Host "Isso apaga TODOS os dados do banco no cluster. Digite SIM para continuar"
if ($resposta -ne "SIM") {
    Write-Host "Cancelado."
    exit 0
}

Write-Host "==> atualizando o ConfigMap postgres-init" -ForegroundColor Cyan
kubectl create configmap postgres-init --from-file=database/ -n reservas --dry-run=client -o yaml | kubectl apply -f -
if ($LASTEXITCODE -ne 0) { Write-Host "Falha ao atualizar o ConfigMap" -ForegroundColor Red; exit 1 }

Write-Host "==> apagando o Postgres e o volume" -ForegroundColor Cyan
kubectl delete statefulset postgres -n reservas --ignore-not-found
kubectl delete pvc dados-postgres-0 -n reservas --ignore-not-found

Write-Host "==> recriando o Postgres" -ForegroundColor Cyan
kubectl apply -f k8s/02-postgres.yaml
kubectl rollout status statefulset/postgres -n reservas --timeout=180s
if ($LASTEXITCODE -ne 0) { Write-Host "O Postgres nao ficou pronto a tempo" -ForegroundColor Red; exit 1 }

Write-Host "==> reiniciando os servicos que usam o banco" -ForegroundColor Cyan
kubectl rollout restart deployment users-service reservas-service notificacao-service gateway-service -n reservas

Write-Host ""
Write-Host "Pronto. Confira as tabelas com:" -ForegroundColor Green
Write-Host "  kubectl exec postgres-0 -n reservas -- psql -U reservas_app -d reservas_db -c `"\dt`""