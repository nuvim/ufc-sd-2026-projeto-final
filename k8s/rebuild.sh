#!/usr/bin/env bash
# Reconstroi as imagens dos servicos, carrega no minikube e reinicia os pods.
#
# Uso (a partir de qualquer pasta do repositorio, no terminal onde rodam
# docker, minikube e kubectl):
#   bash k8s/rebuild.sh                      -> todos os servicos
#   bash k8s/rebuild.sh reservas gateway     -> so os servicos informados
#
# Servicos validos: users, validacao, reservas, notificacao, gateway

VALIDOS=(users validacao reservas notificacao gateway)

if [ "$#" -eq 0 ]; then
  SERVICOS=("${VALIDOS[@]}")
else
  SERVICOS=("$@")
fi

for s in "${SERVICOS[@]}"; do
  ok=0
  for v in "${VALIDOS[@]}"; do
    if [ "$s" = "$v" ]; then ok=1; fi
  done
  if [ "$ok" -ne 1 ]; then
    echo "Servico invalido: $s (use: ${VALIDOS[*]})"
    exit 1
  fi
done

# vai para a raiz do repositorio (a pasta acima de k8s/)
cd "$(dirname "$0")/.." || exit 1

REINICIADOS=()

for s in "${SERVICOS[@]}"; do
  imagem="${s}-service:local"
  dockerfile="${s}_service/Dockerfile"

  echo
  echo "==> [$s] construindo $imagem"
  if ! docker build -t "$imagem" -f "$dockerfile" .; then
    echo "Falha no build de $s"
    exit 1
  fi

  echo "==> [$s] carregando no minikube"
  if ! minikube image load "$imagem" --overwrite=true; then
    # versoes antigas do minikube nao tem a flag --overwrite
    if ! minikube image load "$imagem"; then
      echo "Falha ao carregar $imagem no minikube"
      exit 1
    fi
  fi

  if kubectl get "deployment/${s}-service" -n reservas >/dev/null 2>&1; then
    echo "==> [$s] reiniciando o deployment"
    kubectl rollout restart "deployment/${s}-service" -n reservas
    REINICIADOS+=("$s")
  else
    echo "==> [$s] deployment ainda nao existe (aplique os manifestos com: kubectl apply -f k8s/)"
  fi
done

for s in "${REINICIADOS[@]}"; do
  echo
  echo "==> [$s] aguardando ficar pronto"
  kubectl rollout status "deployment/${s}-service" -n reservas --timeout=180s
done

echo
echo "Pronto. Confira com: kubectl get pods -n reservas"