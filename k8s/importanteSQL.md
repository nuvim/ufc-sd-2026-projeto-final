## Quando mudar os scripts SQL

Os scripts de `database/` só rodam na primeira inicialização do Postgres, quando o volume está vazio. Por isso, depois de uma mudança, é preciso atualizar o ConfigMap e recriar o volume.

1. Traga o SQL novo para a sua branch:
   ```
   git pull origin main
   ```
2. Atualize o ConfigMap com os scripts:
   ```
   kubectl create configmap postgres-init --from-file=database/ --dry-run=client -o yaml | kubectl apply -f -
   ```
3. Apague o Postgres e o volume. Confira o nome do volume com `kubectl get pvc` (deve ser `dados-postgres-0`):
   ```
   kubectl delete statefulset postgres
   kubectl delete pvc dados-postgres-0
   ```
4. Recrie o banco e espere ficar pronto (`1/1 Running`):
   ```
   kubectl apply -f k8s/02-postgres.yaml
   kubectl get pods -w
   ```
5. Confirme que as tabelas novas existem:
   ```
   kubectl exec postgres-0 -- psql -U reservas_app -d reservas_db -c "\dt"
   ```
   Depois da mudança do Integrante 1 deve aparecer `eventos_outbox`, e depois da do Integrante 2 deve aparecer `lista_espera`.
6. Quando os outros serviços já estiverem no cluster (passos seguintes), reinicie-os para reconectarem ao banco novo:
   ```
   kubectl rollout restart deployment users-service reservas-service notificacao-service gateway-service
   ```

## O que acontece com os dados

Tudo que estava no banco é apagado: usuários criados, reservas e notificações. O banco volta com os dados iniciais dos scripts (espaços e contas de demonstração). Em desenvolvimento isso não é problema, mas avisar o grupo se alguém estiver testando no cluster naquele momento.

## Se mudou código Python, e não só SQL

O cluster usa imagens que você construiu localmente. Código novo exige reconstruir e recarregar:

```
docker build -t reservas-service:local -f reservas_service/Dockerfile .
minikube image load reservas-service:local
kubectl rollout restart deployment reservas-service
```

Troque `reservas-service` e o caminho do Dockerfile pelo serviço que mudou. Quando chegarmos nos serviços eu monto um script que faz isso para todos de uma vez.
