# Reconstroi as imagens dos servicos, carrega no minikube e reinicia os pods.
#
# Uso (a partir de qualquer pasta do repositorio):
#   .\k8s\rebuild.ps1                        -> todos os servicos
#   .\k8s\rebuild.ps1 reservas gateway       -> so os servicos informados
#
# Servicos validos: users, validacao, reservas, notificacao, gateway
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Servicos
)

$validos = @("users", "validacao", "reservas", "notificacao", "gateway")
if (-not $Servicos -or $Servicos.Count -eq 0) { $Servicos = $validos }

foreach ($s in $Servicos) {
    if ($validos -notcontains $s) {
        Write-Host "Servico invalido: $s (use: $($validos -join ', '))" -ForegroundColor Red
        exit 1
    }
}

# vai para a raiz do repositorio (a pasta acima de k8s/)
Set-Location (Split-Path -Parent $PSScriptRoot)

$reiniciados = @()

foreach ($s in $Servicos) {
    $imagem = "$s-service:local"
    $dockerfile = "${s}_service/Dockerfile"

    Write-Host ""
    Write-Host "==> [$s] construindo $imagem" -ForegroundColor Cyan
    docker build -t $imagem -f $dockerfile .
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Falha no build de $s" -ForegroundColor Red
        exit 1
    }

    Write-Host "==> [$s] carregando no minikube" -ForegroundColor Cyan
    minikube image load $imagem --overwrite=true
    if ($LASTEXITCODE -ne 0) {
        # versoes antigas do minikube nao tem a flag --overwrite
        minikube image load $imagem
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Falha ao carregar $imagem no minikube" -ForegroundColor Red
            exit 1
        }
    }

    kubectl get "deployment/$s-service" -n reservas *> $null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "==> [$s] reiniciando o deployment" -ForegroundColor Cyan
        kubectl rollout restart "deployment/$s-service" -n reservas
        $reiniciados += $s
    }
    else {
        Write-Host "==> [$s] deployment ainda nao existe (aplique os manifestos com kubectl apply -f k8s/)" -ForegroundColor Yellow
    }
}

foreach ($s in $reiniciados) {
    Write-Host ""
    Write-Host "==> [$s] aguardando ficar pronto" -ForegroundColor Cyan
    kubectl rollout status "deployment/$s-service" -n reservas --timeout=180s
}

Write-Host ""
Write-Host "Pronto. Confira com: kubectl get pods -n reservas" -ForegroundColor Green