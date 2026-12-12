# 정리 (EKS)

순서가 중요합니다. **쿠버네티스가 만든 AWS 리소스(ALB, 노드, EBS)를 먼저 지우고** 스택을 지워야 VPC 삭제가 막히지 않습니다.

```bash
source scripts/env.sh
# 1) 쿠버네티스가 만든 ALB·타깃 그룹·보안 그룹 정리 (Ingress 를 지우면 컨트롤러가 ALB 를 지운다)
kubectl delete -k k8s/overlays/workshop --wait=true
kubectl get ingress -A                       # 비어야 함
# 2) 노드 정리 (파드가 없으면 Auto Mode 가 노드를 줄인다. NodePool 을 지우면 즉시)
kubectl delete -k k8s/overlays/workshop-platform
kubectl get nodeclaims                       # 비어야 함 (system NodePool 노드는 클러스터 삭제 시 정리)
# 3) 스택 삭제 (역순)
cd cdk && npx cdk destroy EksDd-GameDay EksDd-Compliance EksDd-Cluster EksDd-Foundation --force
```

남을 수 있는 것

| 리소스 | 확인 | 이유 |
|---|---|---|
| `k8s-*` 보안 그룹 / ALB | `aws elbv2 describe-load-balancers` | 1번을 건너뛰고 스택부터 지운 경우 |
| ENI (`aws-K8S-*`) | `aws ec2 describe-network-interfaces --filters Name=vpc-id,Values=<vpc>` | 노드가 정리되기 전에 VPC 를 지운 경우. 몇 분 뒤 다시 시도 |
| EBS 볼륨 | `aws ec2 describe-volumes --filters Name=tag-key,Values=eks:eks-cluster-name` | PVC 를 만들었다면 |
| KMS 키 | 삭제 대기 7일 | 정상 |
| ECR `eksdd/app` | `emptyOnDelete` 로 함께 삭제 | |
| buildx 빌더·로컬 이미지 | `docker buildx rm ecsdd-builder` | ECS 와 공유 |
| kind 클러스터 | `kind get clusters` | `KEEP=1` 로 로컬 시험을 남긴 경우 `kind delete cluster --name eksdd-policy-test` |
