# 푸드트럭 주문·결제 관리 웹서비스 — AWS 배포·운영 명세 v1.5

- 작성일: 2026-12-15 (v1.2: 실제 인스턴스 사양 / v1.3: Elastic IP 제거 / v1.4: S3·IAM 제거, EBS 스냅샷 자동화 / v1.5: 토스페이먼츠 모바일 선결제 운영 항목, EBS 암호화 재생성 절차)
- 대상: Codex (배포 준비/검증), 실제 AWS 운영자(본인)
- 개발 명세: `FOODTRUCK_DEVELOPMENT_PLAN.md` (v1.3)
- **현재 상태**: EC2 `FoodTruck`(t3.micro, Ubuntu 26.04 LTS x86_64) 생성, 보안그룹 80/443(전체)·22(내 IP), 서버 전용 SSH 키(ed25519)로 교체, EBS 16GiB 확장, Docker·영속 디렉터리·swap 2GiB 설정 완료. **기존 루트 볼륨이 암호화되지 않은 것을 확인** → 기본 EBS 암호화 활성화 후 AMI로 인스턴스 재생성 예정(4.1-8, 진행 여부는 사용자 확인). 상세는 4.0 체크리스트.
- 목표: EC2 1대 + EBS로 Docker Compose 서비스를 **24시간 켜 두고**, 운영자가 매일 서버를 만질 필요 없이 주문·재고·결제 기록을 보존하며 백업은 자동으로 남긴다(서버 내 SQLite 백업 + EBS 스냅샷).
- 이 문서는 배포 계약 및 실행 절차다. 실제 리소스는 아직 생성하지 않았으며 예시 명령은 구현된 저장소/계정에서 검증해야 한다.

## 0. v1.0 → v1.1 변경 요약

| 항목 | v1.0 | v1.1 |
|---|---|---|
| 가동 방식 | 영업 시간만 Start, 마감 후 Stop | **24시간 가동** (월 차이 약 $8, 매일 작업·장애 지점 제거) |
| 주소 | 자동 할당 IP + 무료 DDNS + 갱신 스크립트/timer | **자동 할당 공인 IP + 도메인 A 레코드**. 24시간 가동이라 IP는 Stop/Start 때만 바뀌며, 그때 DNS를 수동 수정(4.2). Elastic IP·DDNS 스크립트 미사용 |
| 백업 외부 보관 | 수동 scp로 운영자 PC 복사 | **EBS 스냅샷 자동화**(Data Lifecycle Manager, 매일 1회·7개 보관) + 월 1회 CSV 다운로드 (v1.4) |
| 이미지 빌드 | 서버(1GiB)에서 빌드 | 로컬 PC에서 빌드 → 서버로 전송 권장, 서버 빌드는 swap 2GiB와 함께 대안 |
| 결제 모드 | `PAYMENT_MODE=demo/manual` | 제거 (운영자 기록 방식) |
| 손님 SSE | 메뉴/주문 SSE | 손님은 주기 조회, SSE는 운영자 화면만 |

**v1.2 변경**: 실제 생성 인스턴스에 맞춰 `t4g.micro / Ubuntu 24.04 ARM64` → **`t3.micro / Ubuntu 26.04 LTS x86_64(amd64)`**. 운영 이미지는 amd64로 빌드한다(대부분의 개발 PC와 같은 구조라 크로스 빌드 불필요). 코드는 ARM64 호환을 유지해 나중에 t4g로 옮길 수 있게 한다. 비용표와 진행 체크리스트(4.0)를 갱신했다.

**v1.3 변경**: Elastic IP 제거. 24시간 가동 시 자동 할당 공인 IP와 요금이 같고, 손님 QR은 도메인을 가리키므로 IP가 바뀌는 드문 경우(유형 변경, AWS 점검, 수동 Stop/Start)에만 DNS A 레코드를 고치면 된다. 서버를 자주 껐다 켜게 되면 그때 DDNS 자동 갱신을 추가한다.

**v1.4 변경**: S3 버킷·IAM 역할·서버 AWS CLI 제거. 서버 밖 백업은 콘솔에서 정책 하나로 설정하는 **EBS 스냅샷 자동화**로 대체한다. 서버에는 AWS 자격 증명이 전혀 없으므로 서버가 침해돼도 스냅샷을 지울 수 없다. 백업은 3층 구조(10장): ① 서버 내 매일 SQLite 백업(14일) ② 매일 EBS 스냅샷(7개) ③ 월 1회 관리자 화면 CSV 다운로드.

**v1.5 변경**: 개발 명세 v1.3의 Phase 5(모바일 선결제, 토스페이먼츠) 운영 항목 추가 — 결제 환경변수(6.1), 토스페이먼츠 준비 절차(4.5), 테스트→라이브 전환, 결제 장애 대응·비상 manual 전환(12장), 인수 게이트(13장). 토스페이먼츠는 AWS 밖 외부 서비스이며 AWS 리소스 추가는 없다. 개발 Phase 번호 변경(5 선결제 / 6 백업·보안 / 7 배포). EBS 암호화 미적용 인스턴스를 AMI로 재생성하는 절차(4.1-8) 추가.

## 1. Codex 작업 원칙

- 개발 명세 Phase 0~6 완료 여부, Git 상태, Dockerfiles, Compose, 마이그레이션, 테스트를 먼저 검사한다. 두 문서의 경로/API/서비스명을 일치시킨다.
- AWS 비용이 발생하거나 운영에 영향을 주는 작업(EC2 생성·삭제, 스냅샷 정책·볼륨 생성·삭제, 인스턴스 Stop/Start, DNS 변경, 방화벽 수정, DB 복원, **토스페이먼츠 라이브 키 전환·웹훅 등록·`PAYMENT_PROVIDER` 변경**)은 **사용자 승인 이후**에만 실행한다. 권한이 없으면 콘솔 절차와 명령만 제공하고 성공했다고 추정하지 않는다.
- 작업 전 기존 DB와 백업 존재를 확인한다. 금지: 운영 데이터 삭제, `docker compose down -v`, 데이터 경로 `rm -rf`, 무조건적인 `docker system prune -a --volumes`, 운영 DB에 테스트 데이터 주입.
- 모든 단계의 실행 여부, 결과, 위험, 미검증 항목을 `docs/DEV_LOG.md`에 기록한다. 비밀정보(특히 `TOSS_SECRET_KEY`), 계좌번호, `public_id`·paymentKey 전체는 마스킹한다.

## 2. 인프라 구성

| 항목 | 선정안 |
|---|---|
| 리전 | 서울 `ap-northeast-2` |
| EC2 | `t3.micro`(x86_64, 2 vCPU, RAM 1GiB), 이름 `FoodTruck`, **CPU 크레딧 Standard 모드** |
| OS | Ubuntu Server 26.04 LTS (x86_64) 공식 AMI — Docker 공식 지원 버전 |
| 디스크 | EBS gp3 루트 16GiB, 암호화, Delete on termination **비활성** |
| 공인 주소 | **자동 할당 공인 IPv4**(Elastic IP 미사용). 재부팅 시 유지, Stop/Start 시 변경 |
| 도메인 | 개인 도메인(등록업체 기본 DNS 사용) 권장. 무료 대안: DuckDNS 호스트명. IP 변경 시 A 레코드 수동 수정 |
| HTTPS | Caddy 자동 HTTPS(Let's Encrypt) |
| 컨테이너 | `frontend`(React 정적 + Caddy), `backend`(FastAPI/Uvicorn 1 worker) |
| DB | EBS의 SQLite 파일(bind mount) |
| 백업 | 서버 내 SQLite 백업 14일 + EBS 스냅샷 매일 1회 7개 보관(Data Lifecycle Manager) + 월 1회 CSV |
| 온라인 결제 (외부) | 토스페이먼츠 결제창(카드·간편결제). backend → `api.tosspayments.com` HTTPS 아웃바운드(보안그룹 기본 아웃바운드로 허용). AWS 리소스 아님 |
| 제외 | Elastic IP, S3, Route 53, RDS, ALB/ELB, NAT Gateway, ECS/EKS, Redis, 유료 레지스트리, 유료 모니터링 |

```mermaid
flowchart TD
  C[손님 휴대폰 / 운영자 태블릿] -->|HTTPS 443| H[도메인 A 레코드]
  H -->|자동 할당 공인 IPv4| F[EC2: frontend Caddy]
  F -->|/api REST, 운영자 SSE| B[backend FastAPI :8000 내부]
  B --> D[(SQLite)]
  D -->|bind mount| E[EBS gp3 루트 볼륨]
  E --> K[매일 04:10 SQLite online backup - 같은 EBS]
  E -->|매일 04:40 Data Lifecycle Manager| S[EBS 스냅샷 7개 보관]
  B -.->|월 1회 관리자 화면 CSV| O[운영자 PC]
  C -->|결제창| T[토스페이먼츠]
  B -->|승인·조회·취소 API, 시크릿 키| T
```

루트 EBS 하나에 OS·Docker 이미지·DB·백업이 같이 있으므로 16GiB로 시작한다. 실수로 인스턴스를 종료해도 볼륨이 남도록 Delete on termination을 끄고 **종료 보호(Termination protection)를 켠다**. 남은 볼륨은 삭제 전까지 과금된다.

### 2.1 비용 (2026-12-15 기준 추정, 생성 직전 공식 가격표로 재확인)

| 항목 | 산식 | 월 예상(USD) |
|---|---|---|
| EC2 t3.micro | 약 $0.013/시간 × 730시간 | 약 9.5 |
| 공인 IPv4(자동 할당) | $0.005/시간 × 730시간 | 약 3.65 |
| EBS gp3 16GiB | 서울 GB-월 단가 × 16 | 약 1.5 내외 |
| EBS 스냅샷 | 증분 저장(사용 중인 약 5GB 기준 첫 스냅샷 + 일일 변경분) × 스냅샷 GB-월 단가 | 약 0.3~0.5 |
| 도메인 | 연 1~2만 원(등록업체·TLD별) | 약 1 내외 |
| **합계** | 세금·환율 별도 | **약 $15~16** |

- 토스페이먼츠 결제 수수료는 AWS 비용과 별도이며 결제 금액에 비례한다. 가맹 계약 시 수수료율을 확인하고, 현장 카드 단말기 수수료와 비교해 둔다.

- 비용을 더 줄이려면 같은 x86인 `t3a.micro`(AMD, 약 $0.0117/시간)로 **Stop → 인스턴스 유형 변경**만으로 전환할 수 있다. `t4g.micro`(ARM, 약 $0.010/시간)는 CPU 구조가 달라 **새 인스턴스를 만들어야** 한다(데이터는 백업으로 이전).
- 개발 기간에는 인스턴스를 **Stop**해 둘 수 있다(선택). Stop 중에는 EBS 비용만 발생하고 자동 할당 IP는 반납된다. 다시 Start하면 새 IP가 붙으므로 SSH 접속 주소를 콘솔에서 확인한다.
- 자동 할당 공인 IP는 실행 중에만 과금되며 Elastic IP와 요금이 같다. Elastic IP는 쓰지 않는다(Stop 중에도 과금되고, 이 구성에서는 도메인이 고정 주소 역할을 한다).
- t3 계열은 기본값이 Unlimited 모드라 직접 Standard로 바꿔야 한다. Standard 크레딧 모드는 초과 과금이 없고, 크레딧 소진 시 성능이 기본 수준으로 제한된다. 이 규모에서는 충분하다.
- AWS Budgets에서 월 예산 알림(예: $20)을 설정한다. 알림은 리소스를 자동으로 멈추지 않는다. 계정의 무료 혜택 적용 여부는 Billing 콘솔에서 확인한다.

## 3. 배포 전 개발 산출물 확인

```text
compose.yaml
.env.example
frontend/Dockerfile
frontend/Caddyfile
backend/Dockerfile
backend/requirements.txt
backend/alembic.ini
backend/migrations/
backend/app/cli.py
scripts/deploy.sh
scripts/backup.sh
scripts/restore.sh
README.md
```

- `docker compose config --quiet`, 전체 pytest, 프론트 빌드 통과.
- 운영 대상은 amd64. 베이스 이미지는 amd64/arm64 멀티 아키텍처 공식 이미지를 쓰고 Dockerfile·Compose에 플랫폼을 강제하지 않는다(나중에 ARM 인스턴스로 이전 가능하게).
- frontend는 multi-stage(Node 빌드 → Caddy 런타임). backend는 비root UID 10001, Uvicorn worker 1개.
- CLI: `create-admin`, `reset-admin-password`, `backup --output`, `check-db --path`, 마이그레이션은 `alembic upgrade head`.
- readiness는 DB 연결과 마이그레이션 revision 확인. 운영 DB 자동 초기화/seed 금지.
- `.env`, `*.db`, `*.db-wal`, `*.db-shm`, 백업, SSH 키, 인증서는 `.gitignore`와 `.dockerignore`에 포함.

## 4. AWS 리소스 생성 (사용자 승인 후, 콘솔 기준)

### 4.0 진행 체크리스트

| 상태 | 작업 | 위치 |
|---|---|---|
| ✅ 완료 | EC2 `FoodTruck` 생성(t3.micro, Ubuntu 26.04 x86_64) | 4.1 |
| ✅ 완료 | 보안그룹 TCP 80, 443 ← 0.0.0.0/0 | 4.1-4 |
| ✅ 완료 | 보안그룹 TCP 22 ← 내 IP /32 (+ EC2 Instance Connect 접두사 목록, 비상용) | 4.1-4 |
| ✅ 완료 | 서버 전용 SSH 키(ed25519)로 교체, 기존 키 제거 | 5장 |
| ✅ 완료 | EBS 16GiB 확장(볼륨 수정 + `growpart`/`resize2fs`) | 4.1-5 |
| ✅ 완료 | 서버 기본 설정(업데이트, Docker, 영속 디렉터리, swap 2GiB) | 5장 |
| ⬜ 사용자 확인 | 루트 볼륨 미암호화 → 기본 EBS 암호화 활성화 + AMI로 재생성(새 키 페어 `foodtruck` 등록) + 기존 인스턴스·볼륨·AMI·스냅샷 정리 | 4.1-8 |
| ⬜ 선택 | AWS Budgets 월 예산 알림 | 2.1 |
| ⬜ 선택 | 인스턴스 Stop 해 두기(개발 기간 비용 절감) | 2.1 |
| ⬜ 배포 직전 | 종료 방지, CPU 크레딧 Standard, IMDSv2 필수, EBS 종료 시 삭제 해제, gp3·암호화 확인 | 4.1-5, 4.1-6 |
| ⬜ 배포 직전 | 루트 볼륨 태그 `Backup=daily` + EBS 스냅샷 정책 생성 | 4.3 |
| ⬜ 배포 직전 | 도메인 A 레코드 → 현재 공인 IP | 4.4 |
| ⬜ 배포 직전 | 저장소·`.env`·이미지·마이그레이션·관리자·기동 | 6~8장 |
| ⬜ 배포 직전 | 백업 timer 등록·1회 테스트, 인수 게이트 | 10.1, 13장 |
| ⬜ 개발 중 | 토스페이먼츠 개발자센터 가입, 테스트 키 발급(로컬 `.env`에만) | 4.5 |
| ⬜ 실영업 전 | 사업자등록·전자결제 신청·카드사 심사 → 라이브 키 → 소액 실결제·환불 검증 | 4.5 |

### 4.1 EC2

1. (완료) 서울 리전 → EC2 → Launch instance. 이름 `FoodTruck`, Ubuntu Server 26.04 LTS **64-bit (x86)**, `t3.micro`. 세부 정보 탭에서 유형·아키텍처(`x86_64`)·AMI를 다시 확인한다.
2. 키 페어: 개인키는 운영자 PC에만 보관하고 저장소/로그/Codex에 올리지 않는다.
3. 네트워크: 기본 VPC 퍼블릭 서브넷, **Auto-assign public IP 활성화**(이 주소를 서비스 주소로 사용). NAT Gateway 만들지 않음.
4. Security Group 인바운드 (80/443 완료, **22 추가 필요**):

| 포트 | 소스 | 용도 |
|---|---|---|
| TCP 22 | 운영자 공인 IP /32 (바뀌면 갱신) | SSH |
| TCP 80 | 0.0.0.0/0 | HTTP→HTTPS 리다이렉트, ACME 검증 |
| TCP 443 | 0.0.0.0/0 | 웹서비스 |

   8000/DB는 열지 않는다. SSH 비밀번호 인증 사용 안 함. 아웃바운드는 기본값.
5. 스토리지(스토리지 탭에서 확인): gp3 16GiB, 암호화. "종료 시 삭제"가 **예**이면 CloudShell에서 해제한다(장치명은 스토리지 탭의 루트 장치 이름, 보통 `/dev/sda1`):

   ```bash
   aws ec2 modify-instance-attribute --region ap-northeast-2 --instance-id <INSTANCE_ID> \
     --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"DeleteOnTermination":false}}]'
   ```

   용량이 16GiB보다 작으면 볼륨 → 수정으로 늘리고, 서버에서 `df -h /`로 반영 여부를 확인한다(Ubuntu는 보통 재부팅 시 자동 확장, 안 되면 `growpart`/`resize2fs`).
6. 인스턴스 선택 → 작업 → 인스턴스 설정:
   - **종료 방지 변경 → 활성화**
   - **크레딧 사양 변경 → Standard** (t3 기본값은 Unlimited)
   - **인스턴스 메타데이터 옵션 수정 → IMDSv2 필수(Required)**
   - IAM 역할(인스턴스 프로파일)은 연결하지 않는다. 서버에는 AWS 자격 증명을 두지 않는다.
7. 상태 검사 2/2 통과 확인. 인스턴스 ID, 볼륨 ID를 운영 기록에 남긴다.
8. **루트 볼륨이 암호화되지 않은 경우(현재 해당)**: 기존 볼륨은 그대로 암호화할 수 없으므로 AMI로 인스턴스를 재생성한다. 서버 설정(Docker, swap, 디렉터리, SSH 공개키)은 AMI에 포함되어 그대로 옮겨진다.
   1. EC2 대시보드 → 계정 속성 → 데이터 보호 및 보안 → **EBS 기본 암호화 활성화**(서울 리전).
   2. EC2 → 키 페어 → **키 페어 가져오기**: 이름 `foodtruck`, 서버 전용 ed25519 공개키 붙여넣기.
   3. 기존 인스턴스 → 작업 → 이미지 및 템플릿 → **이미지 생성**(`foodtruck-base-<날짜>`, 재부팅 발생) → AMI `사용 가능` 대기.
   4. AMI → **AMI로 인스턴스 시작**: 이름 `FoodTruck`, t3.micro, 키 페어 `foodtruck`, 기존 보안그룹, 퍼블릭 IP 자동 할당, 스토리지 16GiB gp3 **암호화됨**, 종료 시 삭제 해제, 고급: 종료 방지·크레딧 Standard·IMDSv2 필수.
   5. 새 공인 IP로 SSH 접속 → `df -h /`, `swapon --show`, `sudo docker run --rm hello-world`, `ls -ld /var/lib/foodtruck/*` 확인, 콘솔에서 새 볼륨 암호화됨=예 확인.
   6. 확인 후 정리: 기존 인스턴스 종료(종료 방지 해제 후) → 남은 미암호화 볼륨 삭제 → AMI 등록 취소 → 그 스냅샷 삭제. 이름이 같으므로 **인스턴스 ID와 볼륨 암호화 여부**로 구분한다. 도메인을 이미 연결했다면 4.2 절차로 DNS 갱신.

### 4.2 공인 IP와 IP 변경 시 절차 (Elastic IP 미사용)

- 현재 공인 IP: EC2 → 인스턴스 → `FoodTruck` → "퍼블릭 IPv4 주소". 서버 안에서는 IMDSv2로 확인 가능:

  ```bash
  TOKEN=$(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')
  curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4; echo
  ```

- IP가 **유지**되는 경우: 재부팅(`sudo reboot`, 콘솔 "재부팅"), 컨테이너/Docker 재시작.
- IP가 **바뀌는** 경우: Stop → Start, 인스턴스 유형 변경(Stop 필요), AWS 예정 이벤트(하드웨어 점검)로 인한 Stop/Start.
- 바뀌었을 때 할 일(영업 시간 외에 진행):
  1. 콘솔에서 새 퍼블릭 IPv4 확인
  2. 도메인 DNS의 A 레코드를 새 IP로 수정(TTL 300)
  3. `nslookup <HOSTNAME>`(Windows) 또는 `dig +short <HOSTNAME>`로 새 IP가 나오는지 확인
  4. `https://<HOSTNAME>/api/ready` 확인 후 영업. 손님 QR은 도메인 기준이라 재발급 불필요
  5. 운영자 PC의 SSH 접속 주소를 새 IP로 변경
- AWS 예정 이벤트 메일(계정 이메일, Health Dashboard)을 받으면 영업 없는 시간에 직접 Stop/Start하고 위 절차를 수행한다.
- 서버를 자주 껐다 켜는 운영으로 바뀌면, 부팅 시 DDNS에 IP를 등록하는 systemd oneshot을 추가한다(그때 별도 설계).

### 4.3 EBS 스냅샷 자동화 (Data Lifecycle Manager)

서버 밖 백업이다. 스냅샷은 볼륨과 별도로 보관되어 디스크 손상, 인스턴스·볼륨 실수 삭제, 서버 침해에도 남는다. 서버 쪽 설정·코드·자격 증명은 필요 없다.

1. **볼륨 태그**: EC2 → Elastic Block Store → 볼륨 → `FoodTruck` 루트 볼륨 선택 → 태그 → 태그 관리 → `Backup` = `daily` 추가.
2. **정책 생성**: EC2 → Elastic Block Store → **수명 주기 관리자(Lifecycle Manager)** → 수명 주기 정책 생성 → **EBS 스냅샷 정책**(사용자 지정 정책).
   - 대상 리소스 유형: **볼륨**, 대상 태그: `Backup` = `daily`
   - 설명: `foodtruck daily snapshot`
   - IAM 역할: **기본 역할**(콘솔이 자동 생성하는 `AWSDataLifecycleManagerDefaultRole`, 직접 정책을 쓸 필요 없음)
   - 정책 상태: **활성화**
3. **일정**: 빈도 **매일**, 24시간마다, 시작 시각 **19:40 UTC**(= 한국 04:40, 서버 내 SQLite 백업 04:10 이후). 보존: **개수 기준 7개**. "볼륨의 태그 복사" 체크.
4. **확인**: 다음 날 EC2 → 스냅샷 목록에 `foodtruck daily snapshot` 설명의 스냅샷이 생성되었는지, 상태가 `완료됨`인지 확인한다. 실행 시각은 지정 시각 이후 최대 1시간 이내로 시작될 수 있다.
5. 배포 직후 수동으로도 1회 생성해 둔다: 볼륨 선택 → 작업 → 스냅샷 생성(설명 `foodtruck manual <날짜>`). 수동 스냅샷은 정책이 지우지 않으므로 필요 없어지면 직접 삭제한다.

주의:
- 스냅샷은 실행 중인 디스크의 순간 사본이다. 그 시점의 `orders.db` 원본보다 **같은 스냅샷 안의 `/var/lib/foodtruck/backups/` 백업 파일**(online backup으로 만든 일관된 사본)을 복원에 사용한다.
- 스냅샷은 AWS 계정 안에 있다. 계정 자체를 잃는 경우에 대비해 월 1회 CSV를 운영자 PC에 보관한다(11장).

### 4.4 도메인과 DNS

- 개인 도메인: 등록업체 DNS 관리에서 `A` 레코드(예: `order.<도메인>`)를 **현재 공인 IP**로 설정, TTL 300(변경 시 빠른 반영).
- 무료 대안(DuckDNS 등): 호스트명을 만들고 웹에서 현재 공인 IP를 입력. 토큰은 서버에 둘 필요가 없다. 서비스 가용성은 외부 업체에 의존한다.
- 확인: `dig +short <HOSTNAME>` 결과가 콘솔의 퍼블릭 IPv4와 같아야 한다.

### 4.5 토스페이먼츠 준비 (AWS 밖, 운영자 작업)

**개발·시연용 (지금 가능, 계약 불필요)**
1. 토스페이먼츠 개발자센터 회원가입 → 로그인 → **테스트 API 키**(클라이언트 키 `test_ck_...`, 시크릿 키 `test_sk_...`) 확인.
2. 키는 **로컬 개발 `.env`와 서버 `.env`(0600)에만** 넣는다. 저장소, 이슈, 채팅, 스크린샷, DEV_LOG에 붙이지 않는다. 유출 의심 시 개발자센터에서 재발급.
3. 테스트 결제는 실제로 청구되지 않으며, 결과는 개발자센터의 테스트 결제내역에서 확인한다.

**실영업용 (계약 필요)**
1. 사업자등록(해당 업종·과세 유형 확인), 필요 시 통신판매업 신고.
2. 토스페이먼츠 전자결제 신청 → 서류 제출 → 계약 → **카드사 심사**(영업일 기준 1~2주 이상 걸릴 수 있음). 심사에는 실제 접속 가능한 서비스 URL과 판매 상품(메뉴·가격) 정보가 필요할 수 있으므로 배포 후 신청하는 것이 유리하다.
3. 심사 완료 후 상점관리자에서 **라이브 키** 확인 → 사용자 승인 후 서버 `.env` 교체 → `docker compose up -d backend` → 13장 라이브 소액 실결제·환불 검증.
4. 계약 전에는 `PAYMENT_PROVIDER=manual`로 실영업하거나, `toss`+테스트 키로 시연만 한다(테스트 키 운영 시 화면에 "테스트 결제" 배너 표시).
5. (선택) 웹훅 URL `https://<HOSTNAME>/api/payments/toss/webhook`을 개발자센터에 등록. 등록하지 않아도 앱의 대사 작업이 결제 상태를 확정한다.

서버 측 요구 사항: backend 컨테이너가 `https://api.tosspayments.com`으로 HTTPS 아웃바운드 가능해야 한다(보안그룹 기본 아웃바운드 허용, 별도 인바운드 불필요). 서버 시각이 정확해야 한다(Ubuntu 기본 `systemd-timesyncd` 동작 확인: `timedatectl`).

## 5. 초기 서버 환경 구축

운영자 PC(Windows 명령 프롬프트)에서. 서버 전용 키는 `%USERPROFILE%\.ssh\foodtruck_ed25519`(개인키, 공유·커밋 금지)이며 서버의 `~/.ssh/authorized_keys`에는 이 키의 공개키만 등록되어 있다:

```bat
ssh -i "%USERPROFILE%\.ssh\foodtruck_ed25519" ubuntu@<PUBLIC_IP>
```

키 분실 시: 콘솔 → 연결 → EC2 Instance Connect(보안그룹의 `com.amazonaws.ap-northeast-2.ec2-instance-connect` 규칙 필요)로 들어가 새 공개키를 등록한다.

서버에서 Docker 공식 저장소 설치(Ubuntu 26.04 LTS는 Docker 공식 지원 대상이며, 아래 명령은 OS 코드명을 자동으로 읽는다). 기존에 `docker.io` 등 배포판 패키지를 설치했다면 Docker 공식 문서의 충돌 패키지 제거 절차를 먼저 따른다:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git openssl sqlite3
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' "$(dpkg --print-architecture)" "${UBUNTU_CODENAME:-$VERSION_CODENAME}" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version && sudo docker compose version
uname -m   # x86_64
sudo apt-get upgrade -y   # 최초 보안 업데이트, 필요 시 재부팅
df -h / && free -h
```

Docker 명령은 `sudo docker compose`로 통일한다. 사용자를 docker 그룹에 넣지 않는다(root 권한과 동등).

### 5.1 영속 디렉터리

```bash
sudo install -d -m 0750 -o ubuntu -g ubuntu /opt/foodtruck
sudo install -d -m 0755 /var/lib/foodtruck
sudo install -d -m 0750 -o 10001 -g 10001 /var/lib/foodtruck/db
sudo install -d -m 0750 -o 10001 -g 10001 /var/lib/foodtruck/backups
sudo install -d -m 0700 /var/lib/foodtruck/caddy/data /var/lib/foodtruck/caddy/config
```

backend UID/GID 10001은 Dockerfile과 일치해야 한다. Caddy 공식 이미지는 root로 실행되므로 caddy 디렉터리는 root 소유 0700으로 둔다(이미지 사용자 변경 시 재검증).

### 5.2 Swap

`swapon --show`로 기존 swap이 없을 때만 2GiB swap을 만든다. 런타임에는 거의 쓰이지 않지만 서버 빌드(6.2 대안)와 갑작스런 메모리 피크에 대비한다.

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
grep -q '^/swapfile ' /etc/fstab || printf '/swapfile none swap sw 0 0\n' | sudo tee -a /etc/fstab
swapon --show
```

## 6. 저장소, 환경변수, 이미지 준비

### 6.1 저장소와 `.env`

```bash
cd /opt/foodtruck
git clone <REPOSITORY_URL> .     # 비공개 저장소는 읽기 전용 deploy key 사용, 토큰을 URL에 넣지 않음
git rev-parse HEAD
umask 077
cp .env.example .env
chmod 600 .env
openssl rand -hex 32   # APP_SECRET 값
```

`.env` (치환 후 사용):

```dotenv
APP_ENV=production
APP_VERSION=<GIT_SHORT_SHA>
PAYMENT_PROVIDER=toss            # 계약 전 실영업이면 manual
TOSS_CLIENT_KEY=<test_ck_... 또는 live_ck_...>
TOSS_SECRET_KEY=<test_sk_... 또는 live_sk_...>   # 비밀, 절대 커밋·로그 금지
PAYMENT_HOLD_MINUTES=10
PAYMENT_MAX_PENDING_PER_IP=2
PUBLIC_HOST=<HOSTNAME>
PUBLIC_BASE_URL=https://<HOSTNAME>
ACME_EMAIL=<OPERATOR_EMAIL>
DB_DIR=/var/lib/foodtruck/db
BACKUP_DIR=/var/lib/foodtruck/backups
CADDY_DIR=/var/lib/foodtruck/caddy
DATABASE_PATH=/data/orders.db
APP_SECRET=<GENERATED_RANDOM_SECRET>
TZ=Asia/Seoul
```

백업 스크립트의 로컬 보존 기간은 스크립트 기본값 14일을 사용한다(변경 시 `LOCAL_RETENTION_DAYS` 환경변수).

`APP_SECRET`은 운영자가 별도로 안전하게 보관한다(분실 시 관리자 세션만 무효화되며 주문 데이터에는 영향 없음 — 개발 측에서 이 정책을 확인해 README에 명시).

### 6.2 이미지 준비

t3.micro(1GiB)에서 React 빌드는 메모리 부족이 날 수 있다.

**권장 A — 운영자 PC에서 amd64 빌드 후 전송** (Docker Desktop 필요, 레지스트리 불필요). Windows/Intel PC는 서버와 구조가 같아 그대로 빌드된다. Apple Silicon Mac은 `--platform linux/amd64`가 필요하다(에뮬레이션이라 느릴 수 있음).

```bash
# 운영자 PC, 저장소 루트
TAG=$(git rev-parse --short HEAD)
docker buildx build --platform linux/amd64 -t foodtruck-backend:$TAG --load ./backend
docker buildx build --platform linux/amd64 -t foodtruck-frontend:$TAG --load ./frontend
docker save foodtruck-backend:$TAG foodtruck-frontend:$TAG | gzip | \
  ssh -i ~/.ssh/foodtruck_ed25519 ubuntu@<PUBLIC_IP> 'gunzip | sudo docker load'
# Windows에서는 Git Bash 또는 WSL에서 실행(파이프 처리 때문)
```

**대안 B — 서버 빌드** (swap 2GiB 확인 후, 서비스 순차 빌드):

```bash
cd /opt/foodtruck
sudo docker compose build backend
sudo docker compose build frontend
```

빌드가 OOM으로 실패하면 반복 재시도하지 말고 A로 전환한다. 어느 방식이든 이미지 태그는 Git short SHA(`APP_VERSION`)로 맞춰 롤백에 사용한다.

## 7. Docker Compose 배포 계약

```yaml
name: foodtruck
services:
  backend:
    image: foodtruck-backend:${APP_VERSION:?required}
    build: ./backend
    user: '10001:10001'
    restart: unless-stopped
    environment:
      APP_ENV: ${APP_ENV:?required}
      DATABASE_PATH: /data/orders.db
      PUBLIC_BASE_URL: ${PUBLIC_BASE_URL:?required}
      APP_SECRET: ${APP_SECRET:?required}
      PAYMENT_PROVIDER: ${PAYMENT_PROVIDER:-manual}
      TOSS_CLIENT_KEY: ${TOSS_CLIENT_KEY:-}
      TOSS_SECRET_KEY: ${TOSS_SECRET_KEY:-}
      PAYMENT_HOLD_MINUTES: ${PAYMENT_HOLD_MINUTES:-10}
      PAYMENT_MAX_PENDING_PER_IP: ${PAYMENT_MAX_PENDING_PER_IP:-2}
      TZ: Asia/Seoul
    command: [uvicorn, app.main:app, --host, '0.0.0.0', --port, '8000', --workers, '1', --proxy-headers, --forwarded-allow-ips, '*']
    expose: ['8000']
    volumes:
      - type: bind
        source: ${DB_DIR:?required}
        target: /data
        bind:
          create_host_path: false
      - type: bind
        source: ${BACKUP_DIR:?required}
        target: /backups
        bind:
          create_host_path: false
    healthcheck:
      test: [CMD, python, -c, "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/ready', timeout=3).read()"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 20s
    logging:
      driver: json-file
      options: {max-size: '10m', max-file: '3'}
  frontend:
    image: foodtruck-frontend:${APP_VERSION:?required}
    build: ./frontend
    restart: unless-stopped
    depends_on:
      backend:
        condition: service_healthy
    environment:
      PUBLIC_HOST: ${PUBLIC_HOST:?required}
      ACME_EMAIL: ${ACME_EMAIL:?required}
    ports: ['80:80', '443:443']
    volumes:
      - type: bind
        source: ${CADDY_DIR:?required}/data
        target: /data
        bind:
          create_host_path: false
      - type: bind
        source: ${CADDY_DIR:?required}/config
        target: /config
        bind:
          create_host_path: false
    logging:
      driver: json-file
      options: {max-size: '10m', max-file: '3'}
```

- `--forwarded-allow-ips '*'`는 backend가 외부에 게시되지 않고 frontend만 접근하는 전용 Compose 네트워크라는 전제에서만 허용한다. 다른 컨테이너를 이 네트워크에 붙이지 않는다.
- 로그에 비밀번호, 세션 토큰, `public_id` 전체, 계좌번호를 남기지 않는다.
- 개발 환경은 `.env`에서 `PUBLIC_HOST=http://localhost`, `ACME_EMAIL`은 임의 값(인증서 발급 안 됨)으로 사용한다.

### 7.1 Caddyfile

```caddyfile
{
    email {$ACME_EMAIL}
}

{$PUBLIC_HOST} {
    root * /srv
    encode @notsse gzip
    @notsse not path /api/admin/events

    @api path /api /api/*
    handle @api {
        reverse_proxy backend:8000 {
            flush_interval -1
        }
    }
    handle {
        try_files {path} /index.html
        file_server
    }
    header {
        X-Content-Type-Options nosniff
        Referrer-Policy no-referrer
        X-Frame-Options DENY
    }
}
```

- `/api`를 SPA fallback으로 보내지 않는다. 운영자 SSE(`/api/admin/events`)는 압축·버퍼링하지 않는다(`flush_interval -1`).
- Caddy는 `PUBLIC_HOST`가 공개 도메인이고 80/443이 열려 있으면 자동으로 인증서를 발급·갱신한다. 인증서는 `/var/lib/foodtruck/caddy`에 유지되어 재시작 때 재발급하지 않는다.
- Codex는 위 설정을 `caddy validate`로 검증하고, 실제 프록시 경유로 SSE heartbeat가 지연 없이 도착하는지 확인한다.

## 8. 최초 배포

```bash
cd /opt/foodtruck
sudo docker compose config --quiet
sudo docker image ls | grep foodtruck          # APP_VERSION 태그 이미지 존재 확인
# 새 DB 생성(최초 1회). 기존 DB가 있으면 먼저 백업.
sudo docker compose run --rm --no-deps backend alembic upgrade head
# 최초 관리자 생성(대화형). 이미 있으면 CLI가 거절한다.
sudo docker compose run --rm --no-deps backend python -m app.cli create-admin
sudo docker compose up -d
sudo docker compose ps
sudo docker compose logs --tail=80 backend frontend
```

외부 확인(운영자 PC 또는 휴대폰):

```bash
curl -fsS https://<HOSTNAME>/api/health
curl -fsS https://<HOSTNAME>/api/ready
curl -fsS https://<HOSTNAME>/api/business/status
curl -sI http://<HOSTNAME>/ | head -n 3        # 308/301 → https
```

그다음 관리자 로그인 → 메뉴 등록(이름·가격·단위) → 계좌 안내·주문당 최대 수량 설정 → `PUBLIC_BASE_URL`로 QR 생성 → 실제 휴대폰(LTE/5G)으로 스캔.

결제 확인(`PAYMENT_PROVIDER=toss`, 테스트 키): 휴대폰으로 주문 → 토스 테스트 결제창 → 승인 → 주문 번호 표시 → 운영자 대기열 등장 → 운영자 취소 → 환불 표시. 토스 개발자센터의 테스트 결제내역과 일치하는지 확인한다.

**운영 DB에 테스트 주문을 남기지 않는다.** 실제 기기 테스트가 필요하면 영업 회차를 하나 열어 테스트 후 해당 주문을 취소하고 회차를 종료하거나(기록은 남음), 배포 전에 별도 DB 디렉터리로 테스트한 뒤 정식 DB로 새로 마이그레이션한다. 어느 쪽을 택했는지 DEV_LOG에 기록한다.

자동 기동: Docker `systemctl enable` + `restart: unless-stopped`. 재부팅 후 `compose ps`로 확인한다. `compose down`이나 `stop`한 서비스는 자동 시작되지 않으므로 `compose up -d`를 실행한다.

## 9. 업데이트 및 롤백

`scripts/deploy.sh` 구현 규칙: 영업 중 실행 거부(활성 회차가 있으면 확인 요구), clean tree 확인, 현재 `APP_VERSION` 기록, 백업 실행 및 `check-db` 통과, 새 이미지 존재 확인, 마이그레이션, `up -d`, readiness·smoke test, 실패 시 중단하고 안내. `git reset --hard` 금지, `git pull --ff-only`만 사용. 이전 버전 이미지는 최소 1개 보존한다.

예시 순서(영업 종료 후):

```bash
cd /opt/foodtruck
git status --short
sudo ./scripts/backup.sh              # SQLite 백업 + 무결성 검사 성공 확인
# (권장) 콘솔에서 루트 볼륨 수동 스냅샷 1개 생성
git pull --ff-only
# 6.2 방식으로 새 태그 이미지 준비 후 .env의 APP_VERSION 변경
sudo docker compose run --rm --no-deps backend alembic upgrade head
sudo docker compose up -d
sudo docker compose ps
curl -fsS https://<HOSTNAME>/api/ready
```

롤백: 마이그레이션이 없었던 배포는 `.env`의 `APP_VERSION`을 이전 값으로 바꾸고 `compose up -d`. 스키마가 바뀐 배포는 이전 이미지가 새 스키마와 호환되는지 먼저 확인한다. 파괴적 downgrade 금지. DB 복원은 마지막 백업 이후 주문을 잃을 수 있으므로 운영자 승인 필수. 운영 DB를 지우고 새로 만드는 것은 롤백이 아니다.

## 10. 백업 및 복구

### 10.0 백업 3층 구조

| 층 | 방식 | 주기/보존 | 대응하는 상황 | 복원 난이도 |
|---|---|---|---|---|
| ① | 서버 내 SQLite online backup (`/var/lib/foodtruck/backups`) | 매일 04:10 + 영업 종료·배포 전 수동, 14일 | 잘못된 처리, 업데이트 후 DB 이상 | 쉬움(10.2) |
| ② | EBS 스냅샷 (Data Lifecycle Manager) | 매일 04:40, 7개 | 디스크 손상, 인스턴스·볼륨 삭제, 서버 침해 | 보통(10.3) |
| ③ | 관리자 화면 이력 CSV → 운영자 PC | 월 1회(월말 정산 시) | AWS 계정 문제 등 최악의 경우 장부 보존 | 기록 열람용 |

### 10.1 서버 내 자동 백업

`scripts/backup.sh` (root 실행) 동작:

1. `STAMP=$(TZ=Asia/Seoul date +%Y%m%d-%H%M%S)`
2. `docker compose exec -T backend python -m app.cli backup --output /backups/orders-${STAMP}.db` (SQLite online backup API, 무결성 검사, 원자적 이름 변경, 0600)
3. `check-db --path` 재검사
4. 성공한 경우에만: `/var/lib/foodtruck/backups/LAST_SUCCESS`에 시각 기록, 보존 기간(`LOCAL_RETENTION_DAYS`, 기본 14일)보다 오래된 `orders-*.db` 삭제. **새 백업 검증 전에는 이전 백업을 지우지 않는다.**
5. 실패 시 0이 아닌 종료 코드와 원인을 journal에 남긴다. 비밀값은 출력하지 않는다.
6. 디스크 여유가 1GiB 미만이면 백업을 중단하고 실패로 기록한다(DB/백업 자동 삭제 금지).

systemd timer로 매일 새벽 실행(영업 종료 후, 스냅샷 30분 전):

```ini
# /etc/systemd/system/foodtruck-backup.service
[Unit]
Description=Foodtruck SQLite online backup
After=docker.service
[Service]
Type=oneshot
WorkingDirectory=/opt/foodtruck
ExecStart=/opt/foodtruck/scripts/backup.sh
```

```ini
# /etc/systemd/system/foodtruck-backup.timer
[Unit]
Description=Daily foodtruck backup
[Timer]
OnCalendar=*-*-* 04:10:00 Asia/Seoul
Persistent=true
[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now foodtruck-backup.timer
sudo systemctl start foodtruck-backup.service     # 즉시 1회 테스트
sudo journalctl -u foodtruck-backup.service -n 50 --no-pager
cat /var/lib/foodtruck/backups/LAST_SUCCESS
```

- 영업 종료 직후와 배포 전에는 `sudo ./scripts/backup.sh`를 수동으로도 실행한다.
- 백업 DB에는 주문 이력과 계좌 안내가 들어 있으므로 민감 데이터로 다룬다.

### 10.2 서버 내 백업으로 복구 (`scripts/restore.sh`)

기본 dry-run. 백업 파일 경로, `check-db` 결과, revision, 현재 DB 크기/주문 수를 보여 주고 운영자 확인을 받는다.

1. 영업 중 복원 금지. 가능하면 먼저 별도 디렉터리에서 백업을 열어 내용 확인.
2. 사용할 백업 파일을 고른다: `/var/lib/foodtruck/backups/orders-<STAMP>.db`(또는 10.3에서 꺼낸 파일).
3. `sudo docker compose stop frontend backend`로 모든 SQLite 연결 종료.
4. 현재 `orders.db`, `orders.db-wal`, `orders.db-shm`을 함께 `/var/lib/foodtruck/db/pre-restore-<STAMP>/`로 이동(삭제 금지).
5. 백업을 `orders.db`로 복사(임시 이름 → `mv`로 원자적 교체), 소유자 10001:10001, 권한 0600.
6. `check-db` → 필요 시 `alembic upgrade head` → `compose up -d`.
7. 주문 수, 회차, 마지막 번호, 재고, 결제 상태, 관리자 로그인 확인. 손실 가능 시간대(백업 시각 ~ 복원 시각)를 기록한다.

### 10.3 EBS 스냅샷에서 복구

**A. 백업 파일만 꺼내기** (서버는 살아 있고, 서버 내 백업이 없거나 손상된 경우)

1. EC2 → 스냅샷 → 원하는 날짜의 `foodtruck daily snapshot` 선택 → 작업 → **스냅샷에서 볼륨 생성**: 유형 gp3, **가용 영역은 인스턴스와 동일**(인스턴스 세부 정보에서 확인).
2. 새 볼륨 선택 → 작업 → **볼륨 연결** → 인스턴스 `FoodTruck`, 장치 `/dev/sdf`.
3. 서버에서:

   ```bash
   lsblk                                   # 새 디스크 확인(예: nvme1n1, 루트 파티션 nvme1n1p1)
   sudo mkdir -p /mnt/snap
   sudo mount -o ro,noload /dev/nvme1n1p1 /mnt/snap
   sudo ls -l /mnt/snap/var/lib/foodtruck/backups/
   sudo install -m 0600 -o 10001 -g 10001 \
     /mnt/snap/var/lib/foodtruck/backups/orders-<STAMP>.db /var/lib/foodtruck/backups/restored-orders-<STAMP>.db
   sudo umount /mnt/snap
   ```

4. 콘솔에서 임시 볼륨 **분리 → 삭제**(남겨 두면 과금).
5. 꺼낸 파일로 10.2 절차를 진행한다.

**B. 서버 디스크 전체 되돌리기** (OS·디스크가 망가졌지만 인스턴스는 남아 있는 경우)

- EC2 → 인스턴스 → `FoodTruck` → 작업 → 모니터링 및 문제 해결 → **루트 볼륨 교체** → 원하는 스냅샷 선택. 인스턴스가 재부팅되며 디스크 전체가 그 시점으로 돌아간다. 이후 그 시점 이후의 주문은 없으므로 손실 시간대를 기록하고, 필요 시 10.2로 더 정확한 백업 파일을 적용한다.

**C. 인스턴스까지 없어진 경우**

- 스냅샷 선택 → 작업 → **스냅샷에서 이미지(AMI) 생성**(아키텍처 x86_64, 부트 모드는 원본과 동일) → 그 AMI로 인스턴스 시작(t3.micro, 기존 보안그룹, 서버 전용 키) → 공인 IP가 새로 붙으므로 4.2 절차로 DNS 갱신.

## 11. 일상 운영 절차

서버는 항상 켜 둔다. 운영자가 매일 할 일은 앱 안의 영업 관리뿐이다.

**영업 시작 전 (태블릿)**
- 관리자 화면 접속 → 상단 연결 상태 "연결됨" 확인.
- 이전 회차가 열려 있으면 정리 후 새 회차 시작, 초기 재고 입력, 모바일 주문 허용.
- 손님 QR 한 번 스캔해 메뉴가 뜨는지 확인.

**영업 중**
- `toss` 모드: 모바일 주문은 결제가 끝난 것만 대기열에 들어온다. 결제 확인·입금 확인은 필요 없다. 취소하면 전액 환불되므로 취소 사유를 정확히 입력한다.
- 대기열 상단의 "결제 확인 필요", "환불 실패" 표시가 있으면 처리한다(12장).
- `manual` 모드: 모바일 주문은 "조리 시작"을 눌러야 접수 확정. 의심스러운 주문은 접수 상태에서 취소(재고 자동 복구).
- 장난 주문이 몰리면 모바일 주문 일시 중단.
- **현장 인터넷이 끊기면 종이 주문서로 전환**하고, 복구 후 필요하면 현장 주문으로 입력한다.

**영업 종료 후**
- 주문 마감 → 남은 주문 처리/취소 → 현장 주문 결제 기록 확인 → 미결제 주문 확인 → (toss) 결제 대기 주문이 만료될 때까지 대기 → 영업 종료.
- 이력 화면에서 당일 합계 확인(필요 시 CSV).
- 백업은 새벽 timer가 처리한다. 배포를 앞두었다면 수동 백업.

**주 1회**: `cat /var/lib/foodtruck/backups/LAST_SUCCESS` 시각 확인, EC2 콘솔 스냅샷 목록에 최근 스냅샷이 있는지 확인, `df -h /` 확인.
**월 1회**: 관리자 화면에서 이력 CSV 다운로드 → 운영자 PC 보관(월말 정산 겸), 온라인 결제 합계를 토스페이먼츠 상점관리자 정산 내역과 대조, Ubuntu 보안 업데이트(`sudo apt-get update && sudo apt-get upgrade`, 영업 없는 시간에, 이후 `compose ps` 확인), AWS 청구서 확인.
**분기 1회(권장)**: 10.3-A 절차로 스냅샷에서 백업 파일 꺼내기 리허설 → `check-db` 확인 → 임시 볼륨 삭제.

## 12. 장애 대응

| 증상 | 우선 확인 및 조치 |
|---|---|
| 외부 접속 불가 | EC2 Running/상태 검사, **공인 IP가 바뀌었는지**(콘솔 IP와 `dig` 결과 비교 → 다르면 4.2 절차), SG 80/443, frontend 로그, 인증서 발급 상태 |
| SSH 접속 안 됨 | 공인 IP 변경 여부, 내 PC 공인 IP 변경(보안그룹 22 규칙 갱신), 키 파일 경로 |
| 502/503 | backend health/ready, DB 경로 권한, migration revision, 디스크 용량, OOM |
| 운영자 화면 실시간 안 됨 | 상단 연결 상태, 브라우저 EventStream, Caddy flush/압축 제외, heartbeat; 폴링 대체가 동작하는지 |
| 손님 화면 갱신 안 됨 | 화면이 백그라운드였는지, 429(요청 제한) 여부, 네트워크 |
| DB locked/503 | 장기 트랜잭션, worker 1개 여부, busy_timeout; **DB 파일 삭제 금지** |
| 주문 번호 초기화/데이터 없음 | bind mount source 확인(`docker inspect`), 새 DB 생성 여부, `/var/lib/foodtruck/db` 내용, 백업 확인 |
| 디스크 부족 | `df -h`, `docker system df`; 오래된 이미지(현재·직전 버전 제외)와 빌드 캐시만 정리. DB/백업/TLS 삭제 금지 |
| 메모리 부족 | `free -h`, `docker stats --no-stream`, `journalctl -k`(OOM); 빌드를 6.2-A로 전환, 그래도 부족하면 t3.small(또는 t3a.small) 검토 |
| 서버 내 백업 실패 | `journalctl -u foodtruck-backup`, `systemctl list-timers`, backend 컨테이너 실행 여부, 디스크 여유 |
| 스냅샷이 안 생김 | 수명 주기 정책 상태(활성화), 볼륨 태그 `Backup=daily` 존재, 정책 대상 리전(서울), 기본 IAM 역할 생성 여부 |
| 온라인 결제가 전부 실패 | `docker compose logs backend`에서 토스 오류 코드 확인(시크릿 키 출력 금지), 키 모드(test/live) 불일치·만료, 서버 시각, 아웃바운드 HTTPS, 토스페이먼츠 장애 공지. **영업 중 복구가 안 되면 `.env`의 `PAYMENT_PROVIDER=manual`로 바꾸고 `docker compose up -d backend`** → 모바일 주문은 현장 결제로 전환(이미 결제된 주문은 그대로 처리됨) |
| "결제 확인 필요" 주문이 남음 | 대사 작업 로그 확인 → 토스 상점관리자(또는 테스트 결제내역)에서 해당 주문 결제 상태 확인. 결제 완료인데 앱이 대기면 backend 재시작(시작 시 대사 1회 실행) 후 재확인 |
| 환불 실패 | 운영자 화면에서 재시도 → 계속 실패하면 토스 상점관리자에서 직접 취소 후 대사로 반영 확인. 손님에게 환불 처리 안내 |
| 관리자 비밀번호 분실 | `docker compose run --rm --no-deps backend python -m app.cli reset-admin-password` |

진단 명령:

```bash
cd /opt/foodtruck
sudo docker compose ps
sudo docker compose logs --tail=100 backend frontend
sudo docker stats --no-stream
sudo docker system df
free -h; df -h /
sudo journalctl -u docker --since '1 hour ago' --no-pager
sudo journalctl -k --since '1 hour ago' --no-pager
```

readiness 실패 상태에서는 영업을 시작하지 않는다. `restart: unless-stopped`는 프로세스 종료만 복구하며 unhealthy 상태를 고쳐 주지 않는다. 원인을 확인한 뒤 재시작한다.

## 13. 배포 인수 게이트

- [ ] 서울 리전 요금 재확인 및 리소스 생성 승인. EC2/EBS/EBS 스냅샷/공인 IPv4 외 유료 리소스 없음(Elastic IP 미할당, 복원 테스트용 임시 볼륨 삭제 확인). 예산 알림 설정.
- [ ] amd64 이미지 준비(6.2 A 또는 B), backend 1 worker, 로그 회전 설정. CPU 크레딧 Standard, 종료 방지, 종료 시 삭제 해제 확인.
- [ ] 도메인 → 현재 공인 IP, HTTPS 유효, HTTP 리다이렉트, 8000 외부 차단, 운영자 로그인·Origin 검사 동작.
- [ ] 실제 휴대폰 LTE/5G로 QR 접속 → 주문 → 내 주문 화면 갱신. `manual`: 운영자 결제 기록 → 결제 완료 표시. `toss`(테스트 키): 결제창 승인 → 주문 번호·대기열 등장 → 운영자 취소 → 환불 표시, 토스 테스트 결제내역과 일치.
- [ ] 현장 주문 결제 기록(카드/계좌이체) 정상.
- [ ] 시크릿 키가 저장소·이미지·로그·프론트 번들에 없음(`grep`으로 확인, 결과는 마스킹해 기록).
- [ ] (실영업 전, 계약 완료 후·사용자 승인) 라이브 키 전환 → 소액 실결제 1건 → 운영자 취소로 실환불 확인 → 상점관리자 내역 대조.
- [ ] 운영자 화면 SSE 실시간 반영, 백엔드 재시작 후 자동 재연결.
- [ ] 컨테이너 재생성 후 동일 DB(회차·번호·재고·결제 상태 유지).
- [ ] EC2 재부팅 후 같은 IP, 자동 기동, HTTPS, 데이터 유지. (승인 시) Stop/Start 후 4.2 절차로 DNS 갱신 → HTTPS 재접속까지 1회 리허설.
- [ ] 서버 내 백업 timer 1회 성공(`LAST_SUCCESS`), 스냅샷 정책으로 스냅샷 1개 이상 생성, 10.3-A 절차로 스냅샷에서 백업 파일 꺼내기 리허설 후 임시 볼륨 삭제, 별도 경로에서 `check-db` 통과. 운영 DB는 건드리지 않음.
- [ ] 관리자 화면에서 CSV 다운로드 확인.
- [ ] 개발 명세 13.3 간단 부하 확인 결과와 CPU/RAM/디스크 여유 기록.

보고서에는 인스턴스 유형, EBS 용량, 공인 IP(배포 시점), 배포 Git SHA, URL, 테스트별 PASS/FAIL/NOT_RUN, 리소스 사용량, 미해결 사항을 기록한다. 승인이나 접속 정보 부족으로 못 한 단계는 NOT_RUN으로 남긴다.

## 14. Codex 배포 시작 프롬프트

> `docs/FOODTRUCK_DEVELOPMENT_PLAN.md`(v1.3)와 `docs/FOODTRUCK_AWS_DEPLOYMENT.md`(v1.5)를 읽어라. 운영 서버는 이미 생성된 EC2 `FoodTruck`(t3.micro, Ubuntu 26.04 LTS, x86_64)이다. 4.0 진행 체크리스트에서 남은 항목을 확인하라. 개발 종료 게이트를 확인하고 배포 산출물(amd64 운영·ARM64 호환 Dockerfiles, 버전 태그를 쓰는 compose.yaml, Caddyfile, .env.example, deploy/backup/restore 스크립트, 백업 systemd unit/timer)을 구현 또는 점검하라. 구성은 24시간 가동 EC2 1대(자동 할당 공인 IP + 도메인 A 레코드) + EBS 루트 볼륨 + 서버 내 매일 SQLite 백업 + 콘솔에서 설정하는 EBS 스냅샷 자동화(Data Lifecycle Manager)다. Elastic IP, DDNS 갱신 스크립트, S3 업로드, 서버의 AWS CLI·자격 증명은 만들지 마라. 결제는 `PAYMENT_PROVIDER`와 토스 테스트 키로 검증하고, 라이브 키 전환·웹훅 등록은 사용자 승인 후에만 안내하라. Route 53/RDS/ALB/NAT 등 다른 유료 리소스는 만들지 마라. AWS 콘솔에서 사용자가 할 설정과 입력값을 단계별로 안내하고, 실제 클라우드 변경은 사용자 승인 이후에만 실행하라. 기존 운영 DB 삭제 금지. 마지막에 배포 명령, 검증 결과, 비용 항목, 남은 설정을 보고하라.

## 15. 공식 참고 자료

- EC2 공인 IPv4 주소(변경 조건): https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-instance-addressing.html
- EC2 예정 이벤트: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/monitoring-instances-status-check_sched.html
- EC2 인스턴스 유형 변경(같은 아키텍처만 가능): https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-resize.html
- EC2 burstable 크레딧(Standard 모드): https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-performance-instances-standard-mode.html
- EBS 삭제 정책: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configure-root-volume-delete-on-termination.html
- EBS 스냅샷 자동화(Data Lifecycle Manager): https://docs.aws.amazon.com/ebs/latest/userguide/snapshot-lifecycle.html
- 스냅샷에서 볼륨 생성: https://docs.aws.amazon.com/ebs/latest/userguide/ebs-creating-volume.html
- 루트 볼륨 교체: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/replace-root.html
- EBS 스냅샷 요금: https://aws.amazon.com/ebs/pricing/
- AWS IPv4 요금: https://aws.amazon.com/vpc/pricing/
- EC2 요금: https://aws.amazon.com/ec2/pricing/on-demand/
- EBS 요금: https://aws.amazon.com/ebs/pricing/
- AWS Pricing Calculator: https://calculator.aws/
- Docker Ubuntu 설치: https://docs.docker.com/engine/install/ubuntu/
- Docker bind mounts: https://docs.docker.com/engine/storage/bind-mounts/
- 토스페이먼츠 개발자센터(테스트 키, 결제창 SDK, 승인·취소 API, 웹훅): https://docs.tosspayments.com/
- EBS 기본 암호화: https://docs.aws.amazon.com/ebs/latest/userguide/encryption-by-default.html
- Caddy 자동 HTTPS: https://caddyserver.com/docs/automatic-https
- Caddy reverse proxy: https://caddyserver.com/docs/caddyfile/directives/reverse_proxy
- SQLite online backup: https://www.sqlite.org/backup.html
