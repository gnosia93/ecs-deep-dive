

# Hardened Amazon ECS & EKS Deep Dive Workshops

#### Zero-Trust Architecture · RCE Defense · ISMS-P Compliance (Lab 00–11, Level 300–400)

One sample app, deployed at the same security bar on both Amazon ECS (Fargate) and Amazon EKS (Auto Mode), fully in AWS CDK.

- Zero trust: VPC with no NAT, per-service security groups and default-deny NetworkPolicies, no implicit cluster admins, IAM + RBAC + admission policies
- RCE(Remote Code Execution) defense: distroless images with no shell, read-only root filesystem, non-root user, no egress path, digest-pinned images from approved registries only
- Container login blocked: 4 access paths closed on ECS, 13 on EKS (cluster-admin exec included), attempts detected from audit logs, MFA break-glass for emergencies
- Scale and safe deploys: autoscaling, blue/green and canary releases, FIS GameDays
- ISMS-P: control-by-control mapping, ECS vs EKS comparison, automated evidence collection and verdicts

## Background: why "Zero Trust Containers"?

### The problem with the castle-and-moat model

Traditional security draws a hard line around the network: firewalls and VPNs keep attackers out, and everything inside is trusted. Containers break this model in three ways.

1. **The perimeter is already open.** A public web service *must* accept requests from the internet. One application bug, such as a remote code execution (RCE) flaw in a library (Log4Shell, CVE-2021-44228, is the classic example), lets an attacker run code *inside* the trusted zone without crossing any firewall.
2. **Inside is crowded and flat.** Dozens of services share the same VPC, subnets, and often the same nodes. If one container is compromised and the network trusts "anything inside", the attacker can move sideways to databases, other services, and cloud credentials.
3. **Everything changes constantly.** Containers are rebuilt and redeployed many times a day, pulling base images and libraries from public registries. Trust that was checked once at build time is not enough. What actually runs must be verified every time.

So the real question is not *"how do we keep attackers out?"* but **"when an attacker gets in, and they will, what can they do?"**

### What Zero Trust means

Zero Trust (see NIST SP 800-207) removes implicit trust based on network location. Every request, workload, and person must prove who they are and what they are allowed to do, every time, with the smallest possible permissions. It rests on three principles:

| Principle | In plain words |
|---|---|
| **Always verify** | Being "inside the network" or "built by our team" earns no trust. Check identity, image, and policy on every request and every deployment. |
| **Least privilege** | Give each container, role, and person only what they need, and nothing that would help an attacker. |
| **Assume breach** | Design as if the attacker is already inside, so that a single compromise cannot become a full takeover, and every attempt is seen. |

### What this repository does

This repository applies those principles to the two main AWS container platforms, **Amazon ECS (Fargate)** and **Amazon EKS (Auto Mode)**, using the same sample application at the same security bar on both:

- **Supply chain:** only scanned, approved, digest-pinned images can run.
- **Network:** no internet egress (zero NAT), and default-deny between services.
- **Workload:** distroless, non-root, read-only, no shell, no tokens.
- **Access:** every way into a container or node is closed, including for admins. A monitored break-glass role covers emergencies.
- **Detection:** denied attempts are still logged and raise alarms.
- **Compliance:** each control is mapped to the Korean **ISMS-P** certification items, and evidence is collected automatically.

It is also honest about the differences. ECS has fewer doors to lock. EKS gives finer-grained controls but more things to secure. [`isms-p/ecs-vs-eks.md`](isms-p/ecs-vs-eks.md) compares them item by item.

Everything is deployed with AWS CDK and was tested on a real AWS account. The numbers and the problems found along the way are recorded in each workshop's `docs/measurements.md` ([ECS](ecs/docs/measurements.md), [EKS](eks/docs/measurements.md)).

## Why this architecture is "Zero Trust"

Every part of the container architecture in this repository implements one of the three core principles of Zero Trust.

### 1. Always verify

- **Never trust an image, even your own.** External images enter through a pull-through cache (`ingest/*`), are scanned, and only then promoted to `approved/*`, optionally signed with ECR Managed Signing. Right before a deployment shifts traffic, a gate checks the scan results of the exact image digest, per platform.
  - On EKS, a `ValidatingAdmissionPolicy` rejects any pod whose image is not from the approved registry and pinned by `@sha256` digest.
- **Never trust the network, even inside the VPC.** `api` and `backend` in the same VPC do not trust each other by default:
  - **ECS:** `backend` accepts port 8080 only from the `api` security group. Service Connect traffic can additionally be encrypted with TLS (optional, AWS Private CA).
  - **EKS:** a default-deny `NetworkPolicy` in the namespace; only `api` pods may reach `backend` on 8080.
- **Never trust an identity just because it is an admin.** On EKS, even a cluster admin's `kubectl exec` is rejected by an admission policy. Only an MFA-protected, time-limited (1 hour), alerted break-glass role can open a session.

### 2. Least privilege

- The container runs as **non-root (`USER 65532`)** on a **read-only root filesystem**, with all Linux capabilities dropped.
- The **task role (ECS)** or **Pod Identity role (EKS)** grants almost nothing beyond what the app needs. The ECS task role even explicitly denies `ssmmessages:*`, so an Exec session cannot open even if someone turns Exec on.
- On EKS, the deployer role can roll out workloads but cannot `exec` into pods or read Secrets. The service account token is not mounted into pods.

### 3. Assume breach

We assume an **RCE vulnerability has already been exploited and an attacker is inside the container**, then make sure there is nothing useful they can do:

| Attacker wants to… | Blocked by |
|---|---|
| Run a shell or tools | **Distroless image**: no shell, no package manager |
| Drop files or persist | **Read-only root filesystem** |
| Download payloads or exfiltrate data | **Zero NAT**: no route to the internet, AWS APIs only via VPC endpoints |
| Get an interactive session from outside | **Exec OFF** (ECS) / 13 access paths blocked (EKS): exec, attach, port-forward, debug, nodes/proxy, SSM, SSH, … |
| Steal node or cluster credentials | IMDSv2 with hop limit 1, no service account token, Pod Identity only |
| Do it quietly | Every attempt, even a denied one, is recorded in audit logs and raises an alarm within minutes |

Every control above was deployed and verified on real AWS.

## Contents 

* [Amazon ECS(Fargate) 심화 워크샵](ecs/README.md) - CDK 6개 스택, Lab 00–11, 강의 자료(PPT), 현장 사례

* [Amazon EKS(Auto Mode) 심화 워크샵](eks/README.md) - CDK 4개 스택, 쿠버네티스 매니페스트(승인 정책·네트워크 정책·RBAC), Lab 00–11 

* [isms-p](isms-p/README.md) - 보안 배경 지식, ECS 대응표, EKS 대응표, **ECS↔EKS 기능 비교와 우회 방법** 


## 공통

- 샘플 앱(`ecs/app/`, Go 표준 라이브러리만)은 두 워크샵이 같이 씁니다. ECS 메타데이터 엔드포인트가 없으면 쿠버네티스 Downward API 값을 씁니다.
- 기본 리전은 서울(`ap-northeast-2`), NAT 없는 VPC 가 기본입니다.
- 계정 단위 설정(Config 기록기, CloudTrail 추적, GuardDuty)은 만들지 않고 이미 있는 것을 씁니다.

## 면책

기술 구현을 위한 참고 자료입니다. ISMS-P 관련 내용은 통제를 구현하고 증적을 준비하는 방법을 다루며, 인증 결함 판단은 인증기관과 심사원의 권한입니다.
