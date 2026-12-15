# 푸드트럭 주문·결제 관리 웹서비스 — AWS 배포·운영 명세 v1.0

- 작성일: 2026-12-15
- 대상: Codex (배포 준비/검증), 실제 AWS 운영자
- 개발 명세: `FOODTRUCK_DEVELOPMENT_PLAN.md`
- 목표: AWS EC2 1대와 EBS만으로 Docker Compose 기반 웹서비스를 저비용 운영하고, 서버 중지/재시작 및 컨테이너 교체 이후에도 주문·재고·결제 확인 기록을 보존한다.
- 이 문서는 배포 계약 및 실행 절차이다. 실제 리소스는 아직 생성하지 않았으며 예시 명령은 구현된 저장소/계정에서 검증해야 한다.

## 1. Codex 작업 원칙

- 개발 명세의 Phase 0~6 완료 여부, 현재 Git 상태, Dockerfiles, Compose, 마이그레이션, 테스트를 먼저 검사한다. 개발 문서와 배포 문서의 경로/API/서비스명을 일치시킨다.
- AWS 비용 발생, EC2 생성·중지·삭제, DNS 변경, 방화벽 수정, DB 복원 등 실제 운영에 영향을 미치는 명령은 사용자 승인 이후 실행한다. 권한/접속 정보가 없으면 필요한 콘솔 절차와 명령만 제공한다. 성공했다고 추정하지 않는다.
- 작업 전 기존 DB 및 백업 존재 확인. 운영 데이터 삭제, `docker compose down -v`, `rm -rf` 데이터 경로, 무조건적인 `docker system prune -a --volumes`, 테스트 데이터 운영 주입 금지.
- 모든 단계의 실행 여부, 명령 결과, 로그, 위험 및 미검증 항목을 `docs/DEV_LOG.md`에 기록한다. 비밀정보와 주문 조회 코드는 보고서에서 마스킹한다.

## 2. 최소 비용 인프라

| 항목 | 선정안 |
|---|---|
| 리전 | 서울 `ap-northeast-2` |
| EC2 | `t4g.micro`(ARM64, RAM 1GiB) 초기 후보, 부족하면 부하 측정 후 증설 |
| OS | Ubuntu Server 24.04 LTS ARM64, 공식 AMI |
| 디스크 | EBS gp3 루트 볼륨 12~16GiB 권장, 기본 3000 IOPS / 125 MiB/s; 실제 AMI 최소 크기와 빌드 용량에 따라 결정 |
| 네트워크 | 기존 VPC/퍼블릭 서브넷 + Internet Gateway + 자동 할당 공인 IPv4 |
| 접속 주소 | 무료 DDNS 호스트명(외부 서비스) + Caddy 자동 HTTPS, 사용자 승인 후 선정 |
| 컨테이너 | `frontend`(React 정적 파일 + Caddy), `backend`(FastAPI/Uvicorn 1 worker) |
| DB | EBS 로컬 파일시스템에 SQLite, 별도 DB 컨테이너 없음 |
| 운영 | 영업 시간만 EC2 실행, 마감·백업·외부 복사 후 중지 |
| 제외 | Elastic IP, Route 53, RDS, ALB/ELB, NAT Gateway, ECS/EKS, Redis, S3, 별도 유료 모니터링 및 스냅샷 자동 정책 |

루트 EBS를 사용하므로 추가 데이터 볼륨 없이도 데이터를 영속화할 수 있다. OS·Docker 이미지·DB·백업이 같은 디스크 용량을 공유하므로 8GiB를 고정하지 않고 12~16GiB를 시작 후보로 둔다. 별도 데이터 EBS는 현재 범위에서 제외. `Delete on termination`을 비활성화하여 실수로 인스턴스를 삭제해도 볼륨을 보존하도록 설정한다. 필요 시 종료 보호 활성화. 보존된 볼륨은 삭제하지 않는 한 과금된다.

```mermaid
flowchart TD
  C[손님 모바일 / 운영자 태블릿] -->|HTTPS 443| H[무료 DDNS 호스트명]
  H -->|변동 공인 IPv4| F[EC2: frontend Caddy 컨테이너]
  F -->|/api REST 및 SSE| B[backend FastAPI 컨테이너 8000]
  B --> D[(SQLite)]
  D -->|bind mount| E[EBS gp3 루트 볼륨]
  E --> K[영업 종료 SQLite 백업]
  K -->|scp 등| O[운영자 PC 별도 보관]
```

### 2.1 비용 관리

월 비용(USD) = EC2 시간당 단가 × 가동 시간 + 공인 IPv4 시간당 단가 × 사용 시간 + EBS GB-월 단가 × 할당 용량 + 초과 CPU 크레딧/트래픽/기타 비용. 2026-12-15 확인한 AWS 공인 IPv4 공개 요금은 사용 중 주소 기준 $0.005/시간이다. 예: 월 240시간 가동 시 IPv4만 $1.20. EC2/EBS 단가는 실제 생성 직전 서울 리전 가격표와 AWS Pricing Calculator에서 재확인한다. 무료 크레딧/세금/환율은 계정별 차이가 있으므로 월 총액을 확정하지 않는다.

- EC2 Stop은 컴퓨팅 비용 절약 수단이며 EBS 비용은 계속 발생한다. Stop 후 Start 시 자동 할당 공인 IPv4는 변경될 수 있다. 재부팅과 구분한다.
- T 계열 CPU 크레딧 모드 확인: 비용 상한을 우선하면 Standard 모드로 검토. Unlimited 모드의 초과 크레딧 비용 주의. Standard 모드에서 지속 고부하 시 성능 저하 가능.
- 리전/AMI/스토리지/스냅샷 및 퍼블릭 IPv4 수를 확인한다. 계정 무료 예산 알림의 적용 여부 및 요금 정책은 AWS Billing 콘솔에서 확인하고 가능한 저비용 알림 설정을 사용한다. 알림 자체가 리소스를 자동 중지하는 것은 아니다.
- DB/로그 크기, 이미지 캐시, CPU/RAM을 수시 확인. 운영 서버에서 불필요한 개발용 Node 서버/빌드 감시 프로세스 금지. 장시간 빌드는 로컬 ARM64 빌드 또는 사전 이미지 생성으로 대체 가능(별도 유료 레지스트리 기본 사용 금지).

## 3. 배포 전 개발 산출물 확인

필수 파일:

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

- `docker compose config --quiet`, 전체 pytest 및 프론트 빌드, Playwright 테스트 통과.
- Python/Node/Caddy 베이스 이미지 ARM64 지원 확인, `linux/amd64` 강제 설정 금지. Python 의존성 중 ARM64 wheel/빌드 호환 확인.
- React 정적 빌드는 frontend 이미지의 multi-stage build. Caddy 런타임에는 소스/Node 개발 서버 불필요. 백엔드 non-root UID 10001, Uvicorn worker 1개.
- 애플리케이션 CLI 계약: `python -m app.cli create-admin` (비밀번호 대화형 입력), `python -m app.cli backup --output /backups/<name>.db`, `python -m app.cli check-db --path <path>`; 마이그레이션은 `alembic upgrade head`. Codex가 실제 CLI를 구현/테스트해야 한다.
- backend readiness는 DB와 현재 migration revision 확인. 운영 DB 자동 초기화 또는 테스트 seed 금지. 최초 빈 DB만 승인된 migration 및 메뉴 설정으로 초기화.
- `.env`, `.db`, `.db-wal`, `.db-shm`, 백업, SSH 키, TLS 인증서/키, 계좌 설정은 Git/Docker build context에서 제외. 로컬 테스트 DB 분리.

## 4. AWS 콘솔에서 EC2 생성 (사용자 승인 후)

1. AWS 콘솔 서울 리전 선택 → EC2 → Launch instance.
2. 이름 `foodtruck-order`, Ubuntu Server 24.04 LTS 64-bit ARM AMI, `t4g.micro` 선택(가용 여부/요금 확인).
3. 기존 키페어 또는 신규 키페어 사용. 다운로드된 개인키는 사용자 PC에만 안전하게 보관. Codex/저장소/서버 로그에 올리지 않는다.
4. Internet Gateway가 있는 퍼블릭 서브넷 선택, Auto-assign public IP 활성. Elastic IP를 만들지 않는다. NAT Gateway 생성 금지.
5. Security Group은 아래 인바운드만 허용. 아웃바운드는 초기 기본값 사용(HTTPS, DNS, 패키지 다운로드 필요).

| 포트 | 소스 | 용도 |
|---|---|---|
| TCP 22 | 운영자 공인 IP /32 (필요시 갱신) | SSH |
| TCP 80 | 0.0.0.0/0 | HTTPS 리다이렉트 및 ACME 검증 |
| TCP 443 | 0.0.0.0/0 | 실제 웹서비스 |

IPv6는 별도로 구성할 때만 허용. 백엔드 8000, DB, Vite 5173을 외부에 열지 않는다. UDP 443은 HTTP/3 사용 시에만 선택. SSH 비밀번호 인증은 사용하지 않는다.

6. EBS gp3 12~16GiB 시작 후보, AMI 최소 요구량 확인. 암호화 활성화, Delete on termination 비활성화, 기본 IOPS/처리량 유지. 인스턴스 시작 및 EC2 상태 검사 통과 확인. IMDSv2 필수 설정.
7. 인스턴스 ID, 공인 IP, 리전, 볼륨 ID를 운영 기록에 남긴다(비밀 키 제외).

## 5. 초기 서버 환경 구축

운영자 PC에서 접속:

```bash
# 경로/IP는 실제 값으로 치환. Windows에서는 OpenSSH 사용 가능.
chmod 400 ~/keys/foodtruck.pem
ssh -i ~/keys/foodtruck.pem ubuntu@<PUBLIC_IP>
```

Ubuntu에서 다음을 실행한다. Docker 공식 apt 저장소 설치 방식이며 기존 충돌 패키지가 있을 때는 공식 문서에 따라 점검 후 처리한다.

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git openssl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' "$(dpkg --print-architecture)" "${UBUNTU_CODENAME:-$VERSION_CODENAME}" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker version
sudo docker compose version
uname -m   # t4g: aarch64
lsblk
free -h
df -h /
```

Docker 명령은 본 문서에서 `sudo docker compose`로 통일한다. docker 그룹 추가는 root 수준 권한 부여이므로 기본으로 하지 않는다.

### 5.1 영속 디렉터리

```bash
sudo install -d -m 0750 -o ubuntu -g ubuntu /opt/foodtruck
sudo install -d -m 0755 /var/lib/foodtruck
sudo install -d -m 0750 -o 10001 -g 10001 /var/lib/foodtruck/db
sudo install -d -m 0750 -o 10001 -g 10001 /var/lib/foodtruck/backups
sudo install -d -m 0700 /var/lib/foodtruck/caddy
sudo install -d -m 0700 /var/lib/foodtruck/caddy/data /var/lib/foodtruck/caddy/config
findmnt -T /var/lib/foodtruck/db
```

Caddy 공식 이미지 런타임 사용자에 맞춰 TLS 디렉터리 권한을 검증한다. backend UID/GID 10001 계약을 Dockerfile과 맞춘다. 별도 볼륨을 도입할 경우 UUID 기반 fstab과 부팅 시 마운트 확인을 추가하고, 마운트 실패 시 빈 DB로 부팅하지 않게 한다. 루트 EBS 기본안에서는 별도 포맷/마운트 작업 불필요.

### 5.2 RAM 및 디스크 관리

1GiB RAM은 개발 의존성 빌드 시 부족할 수 있다. `free -h`, `swapon --show`, `df -h /`로 확인 후 필요한 경우에만 1GiB swap을 EBS에 설정한다. 이미 swap이 있으면 중복 생성 금지. 아래는 `/swapfile` 미존재를 확인한 경우에만 실행할 예시.

```bash
sudo fallocate -l 1G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
# 아래 행은 fstab에 동일 항목이 없는 경우에만 추가
printf '/swapfile none swap sw 0 0\n' | sudo tee -a /etc/fstab
swapon --show
```

Swap은 RAM 증설을 대체하지 않으며 디스크를 소모한다. 빌드 OOM 시 무조건 재시도하지 말고 빌드 직렬화/로컬 빌드/인스턴스 조정 검토.

## 6. 저장소 및 운영 환경변수

```bash
# /opt/foodtruck가 빈 디렉터리일 때 최초 1회
cd /opt/foodtruck
git clone <REPOSITORY_URL> .
git status --short
git rev-parse HEAD
umask 077
cp .env.example .env
chmod 600 .env
openssl rand -hex 32  # APP_SECRET 생성, 사용자만 보관
```

비공개 GitHub 저장소는 읽기 전용 deploy key 등 승인된 인증 수단 사용. 토큰을 URL에 포함하거나 로그에 출력하지 않는다. `.env` 예시(치환 후 사용):

```dotenv
APP_ENV=production
PUBLIC_HOST=<DDNS_HOSTNAME>
PUBLIC_BASE_URL=https://<DDNS_HOSTNAME>
ACME_EMAIL=<OPERATOR_EMAIL>
DB_DIR=/var/lib/foodtruck/db
BACKUP_DIR=/var/lib/foodtruck/backups
CADDY_DIR=/var/lib/foodtruck/caddy
DATABASE_PATH=/data/orders.db
APP_SECRET=<GENERATED_RANDOM_SECRET>
PAYMENT_MODE=demo
TZ=Asia/Seoul
```

운영 환경에서는 URL HTTPS 필수, 비밀번호/계좌 데이터/조회 코드 하드코딩 금지. `PAYMENT_MODE=manual` 전환은 운영자가 실제 외부 계좌이체·카드 단말기 확인을 수행할 경우에만 승인 후 변경. 실제 PG는 없다. 기존 결제 확인의 demo/manual 구분은 DB에서 유지.

## 7. Docker Compose 배포 계약

다음은 구현해야 할 `compose.yaml`의 기준 예시다. 실제 Dockerfile/CLI/healthcheck와 대조하고 `docker compose config --quiet` 및 테스트로 검증한다. Caddyfile은 frontend 이미지에 포함한다. 운영용 경로를 호스트에 영속화한다. `create_host_path: false`로 경로 오타 시 빈 디렉터리가 자동 생성되는 문제를 방지한다.

```yaml
name: foodtruck
services:
  backend:
    build: ./backend
    user: '10001:10001'
    restart: unless-stopped
    environment:
      APP_ENV: ${APP_ENV:?required}
      DATABASE_PATH: /data/orders.db
      PUBLIC_BASE_URL: ${PUBLIC_BASE_URL:?required}
      APP_SECRET: ${APP_SECRET:?required}
      PAYMENT_MODE: ${PAYMENT_MODE:-demo}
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
    build: ./frontend
    restart: unless-stopped
    depends_on:
      backend:
        condition: service_healthy
    environment:
      PUBLIC_HOST: ${PUBLIC_HOST:?required}
      ACME_EMAIL: ${ACME_EMAIL:-}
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

`--forwarded-allow-ips '*'`는 backend가 외부에 게시되지 않고 신뢰 가능한 frontend만 접근하는 전용 Compose 네트워크라는 전제에서만 허용한다. 다른 컨테이너를 같은 네트워크에 연결하지 않는다. 추가 접속 경로가 생기면 신뢰 프록시 범위를 좁힌다. backend가 직접 게시되면 안 된다. Caddy가 전달 헤더를 안전하게 설정하는지 테스트한다. 로그는 제한된 크기로 유지하며 요청의 비밀/조회 코드/세션 값을 기록하지 않는다. DB 백업과 Caddy 인증서 데이터는 컨테이너 이미지 밖에서 유지한다.

### 7.1 Caddy 및 SSE

`frontend/Caddyfile` 운영 예시. React 빌드 출력은 이미지 내부 `/srv`로 복사한다.

```caddyfile
{$PUBLIC_HOST} {
    root * /srv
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

Codex는 `ACME_EMAIL`이 설정된 운영 환경에서 ACME 연락처를 Caddy 글로벌 설정 또는 검증된 설정 방식으로 반영한다. 개발 환경은 `http://localhost`로 TLS 없이 로컬 접속(운영 쿠키/보안 정책과 구분). Caddy의 자동 HTTPS는 공개 DNS/인증서 발급 조건이 충족될 때 활성화된다. API 경로를 SPA fallback으로 보내지 않는다. SSE에 gzip/응답 버퍼링/짧은 전체 요청 timeout을 적용하지 않는다. Caddy는 `text/event-stream` 스트리밍을 지원하며 위 예시는 flush를 명시한다. SSE heartbeat와 브라우저 재연결을 실제 프록시 경유로 검증한다.

## 8. 공인 IP, 무료 DDNS 및 HTTPS

Elastic IP와 Route 53을 쓰지 않으므로 EC2 Start 후 공인 IP가 달라질 수 있다. 손님용 QR을 매번 변경하지 않기 위해 무료 DDNS 서비스의 고정 호스트명을 사용한다(예: DuckDNS 후보; 서비스 가입/무료 정책/가용성은 운영자가 확인). 유료 DNS를 생성하지 않는다.

1. 사용자 승인 후 DDNS 호스트명을 등록. 서비스 공식 API로 현재 공인 IPv4를 반영하는 스크립트를 구현한다. DDNS 토큰은 root 소유 0600 파일, Git/로그에 저장 금지.
2. IMDSv2로 EC2 공인 IPv4를 가져오는 예시(서버 내부에서 실행):

```bash
TOKEN=$(curl --fail --silent --show-error --connect-timeout 3 -X PUT \
  'http://169.254.169.254/latest/api/token' \
  -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')
PUBLIC_IP=$(curl --fail --silent --show-error --connect-timeout 3 \
  -H "X-aws-ec2-metadata-token: $TOKEN" \
  'http://169.254.169.254/latest/meta-data/public-ipv4')
printf '%s\n' "$PUBLIC_IP"
```

3. 부팅 시 DDNS 갱신용 systemd oneshot 및 주기적 재시도 timer를 준비한다. 이는 DNS 갱신이며 주문 화면 polling과 무관하다. DNS 변경 실패 또는 공인 IP 없음은 오류로 기록, 정상 운영 판정 금지. 토큰을 URL 로그에 출력하지 않는다.
4. DNS A 레코드가 EC2 IP와 일치하는지 확인하고 TCP 80/443 접근 가능 여부 확인. Caddy에서 TLS 발급 및 인증서 유효성 확인. TLS 데이터는 `/var/lib/foodtruck/caddy`에 유지해 재시작 때 매번 신규 발급하지 않도록 한다.
5. HTTPS 접속이 확인되면 `PUBLIC_BASE_URL`로 손님 QR을 생성. 손님용 공개 URL과 관리자 경로 구분. QR을 실제 스마트폰으로 스캔.
6. DDNS 가용성/TTL과 TLS 발급에 따라 재시작 직후 접속 지연이 가능. DNS/TLS 실패 시 영업 시작하지 않는다. DDNS 미확정이면 개발용 로컬/SSH 터널로만 테스트하며 공인 HTTP에서 로그인·주문 운영을 진행하지 않는다.

직접 IP로 접근하는 방식을 선택하면 QR 재생성이 필요하며 브라우저에서 신뢰 가능한 HTTPS를 별도로 확보해야 한다. 기본 운영 방식은 DDNS + HTTPS이며 아직 호스트명은 확정하지 않았다.

## 9. 최초 배포 및 실행

```bash
cd /opt/foodtruck
sudo docker compose config --quiet
sudo docker compose --parallel 1 build
# 새 DB에 한해서 최초 마이그레이션. 기존 DB라면 먼저 백업.
sudo docker compose run --rm --no-deps backend alembic upgrade head
# 최초 관리자 생성(비밀번호 대화형 입력; 기존 관리자 재생성 금지)
sudo docker compose run --rm --no-deps backend python -m app.cli create-admin
sudo docker compose up -d
sudo docker compose ps
sudo docker compose logs --tail=80 backend frontend
```

Compose 버전에서 글로벌 `--parallel` 옵션 지원 여부를 확인한다. 지원되지 않으면 `COMPOSE_PARALLEL_LIMIT=1` 환경변수를 사용하거나 서비스별로 순차 빌드한다. 이미지 빌드에 실패하면 컨테이너를 억지로 올리지 않는다.

```bash
curl -fsS https://<DDNS_HOSTNAME>/api/health
curl -fsS https://<DDNS_HOSTNAME>/api/ready
curl -fsS https://<DDNS_HOSTNAME>/api/business/status
# 영업 세션이 없어도 메뉴 SSE가 초기 스냅샷을 반환해야 함
curl -N --max-time 30 https://<DDNS_HOSTNAME>/api/events/menus
```

SSE는 장기 연결이므로 위 curl의 max-time 종료는 정상일 수 있다. 초기 snapshot/heartbeat가 도착하는지 확인한다. 실제 운영 전 로그인, 메뉴 5종 설정, 판매 단위/가격, 계좌 안내, 결제 모드 설정. 실제 운영 DB에서 테스트용 주문을 남기지 않는다(별도 테스트 환경/회차 사용, 초기 테스트 DB와 운영 DB 명확히 구분).

자동 재시작: Docker daemon `systemctl enable`, Compose `restart: unless-stopped`. 정상 운영 중 EC2 Stop/Start 시 자동 기동을 검증한다. `compose down`이나 명시적으로 stop한 서비스는 자동 시작을 가정하지 말고 필요 시 `compose up -d` 실행. DDNS 갱신 및 readiness 확인 이후 영업 시작.

## 10. 업데이트 및 롤백

`deploy.sh` 구현 규칙: 운영자 승인, clean tree 확인, 기존 Git revision/이미지 식별자 기록, 백업·무결성 검사, 새 revision 빌드, 마이그레이션, readiness, smoke test. 영업 중 배포 금지(긴급 장애 제외). 임의 `git reset --hard` 금지. Git pull은 fast-forward only 또는 승인한 태그/커밋 적용. 이전 이미지/커밋 보존, 디스크 공간 확인.

예시 순서(영업 종료 및 기존 DB 백업 후):

```bash
cd /opt/foodtruck
git status --short
git rev-parse HEAD
# 백업 및 외부 복사 완료 후 진행
sudo docker compose stop frontend backend
git pull --ff-only
sudo docker compose --parallel 1 build
sudo docker compose run --rm --no-deps backend alembic upgrade head
sudo docker compose up -d
sudo docker compose ps
curl -fsS https://<DDNS_HOSTNAME>/api/ready
```

실패 시 이전 이미지/커밋으로 되돌리기 전에 스키마 호환성 확인. 파괴적인 downgrade 금지. DB 복원은 마지막 백업 이후 발생한 신규 주문을 잃을 수 있으므로 운영자 승인 필수. 복구 시점과 손실 범위 명시. 운영 DB를 삭제하고 처음부터 생성하는 방식은 롤백이 아니다.

## 11. SQLite 백업 및 복구

### 11.1 백업

- SQLite WAL 상태에서는 실행 중 `orders.db`만 단순 복사하지 않는다. `sqlite3.Connection.backup()` 등 SQLite online backup API를 사용해 일관된 단일 백업 파일을 만든다.
- `backup` CLI는 임시 파일에 백업, `PRAGMA integrity_check` 결과 `ok` 및 외래키 검사, 성공 시 최종 파일 이름으로 원자적 변경. 권한 0600 또는 제한된 권한. 주문 조회 코드와 해시가 담긴 DB는 민감 데이터로 취급한다.
- 백업 이름 `orders-YYYYMMDD-HHMMSS.db`(KST 파일명, 기록 UTC). 영업 종료 및 배포 전 필수, 장시간 영업 시 추가 백업. 로컬 EBS 보존 기본 14일(용량 확인 후 운영자가 조정). 새 백업 검증 전 이전 백업 삭제 금지.
- 같은 EBS 내부 백업은 컨테이너 오류/논리 손상 대응에 유용하지만 EBS 전체 손실에는 대응하지 못한다. 영업 종료 후 운영자 PC에 별도 복사. S3는 비용 최소화로 사용하지 않는다. 앱 비밀키/필요 설정은 DB와 분리해 운영자가 안전하게 보관(복원 시 동일 키가 필요한 데이터 정책 문서화).

```bash
cd /opt/foodtruck
STAMP=$(TZ=Asia/Seoul date +%Y%m%d-%H%M%S)
sudo docker compose exec -T backend python -m app.cli backup --output "/backups/orders-${STAMP}.db"
sudo docker compose exec -T backend python -m app.cli check-db --path "/backups/orders-${STAMP}.db"
sudo ls -lh "/var/lib/foodtruck/backups/orders-${STAMP}.db"
# 운영자 PC로 scp하기 위해 개인 홈에 제한된 임시 파일 복사
sudo install -m 0600 -o ubuntu -g ubuntu "/var/lib/foodtruck/backups/orders-${STAMP}.db" "/home/ubuntu/orders-${STAMP}.db"
```

운영자 PC에서 실행:

```bash
scp -i ~/keys/foodtruck.pem ubuntu@<CURRENT_PUBLIC_IP>:/home/ubuntu/orders-<STAMP>.db ./
# 수신 파일이 열리는지/해시가 동일한지 검증 후 서버 임시 복사본만 삭제
```

원본 백업은 보존. 외부 복사와 무결성 확인에 실패했다면 운영 기록에 남기고 가능하면 중지 전에 해결한다. 자동 백업 timer를 추가하는 경우 영업 마감 직후 명시적 백업은 유지하며 실패 로그와 보존 정책을 검증한다.

### 11.2 복구

`restore.sh`는 기본 dry-run, 백업 경로/대상 경로/무결성/DB revision 확인, 사용자 확인, 활성 컨테이너 중지 여부 검사, 복원 전 현재 DB 보존, UID/GID 복원, 복원 후 확인 순으로 구현한다.

1. 검증된 백업 파일로 별도의 테스트 디렉터리에서 먼저 복원 테스트. 영업 중 복원 금지.
2. `sudo docker compose stop frontend backend`로 모든 SQLite 연결을 종료. 다른 DB 프로세스가 없는지 확인. 기존 DB와 WAL/SHM을 함께 보호 경로에 보존한다. 실행 중 WAL/SHM 삭제 금지.
3. 선택된 일관된 백업 DB를 `/var/lib/foodtruck/db/orders.db`에 원자적으로 교체하고, 이전 DB의 WAL/SHM은 새 DB와 섞이지 않도록 기존 파일 세트와 함께 격리. UID/GID 10001 및 쓰기 권한 복구.
4. 무결성/외래키/스키마 검사. 필요 시 승인된 마이그레이션 수행. `compose up -d` 실행.
5. 주문 수, 영업 회차, 마지막 번호, 메뉴 재고, 조리/결제 상태, 운영자 로그인 및 SSE 확인. 복구 결과 및 데이터 손실 가능 시간대를 기록. 운영자 확인 후 재개.

## 12. 일일 영업 운영 절차

### 영업 시작 전

- EC2 콘솔에서 Start → 상태 검사 → DDNS 갱신 → HTTPS 확인 → `compose ps` 및 ready 확인.
- 손님 QR 실제 스캔. 관리자 로그인. 이전 회차가 아직 열려 있으면 신규 회차 생성 전 상태 확인.
- 메뉴 5종과 가격/판매 단위, 초기 재고, 결제 안내 설정. 영업 시작 및 모바일 주문 허용.
- 영업 중 네트워크 단절 시 화면이 오래된 데이터를 표시할 수 있으므로 재연결 배너 확인. 확인되지 않은 주문은 임의 중복 접수하지 않고 동일 idempotency key 재시도. 모바일 주문 과다/장난 주문 발생 시 모바일 일시 중단.

### 영업 종료 후

- 주문 마감 → 접수/조리중 주문 처리 또는 취소 → 결제 확인 → 미결제 주문 확인/기록 → 영업 종료.
- 일일 주문 기록/CSV 확인, SQLite online backup 및 무결성 검사, 운영자 PC 복사 완료.
- 손님에게 더 이상 온라인 상태 조회가 필요하지 않은 시점에 EC2 콘솔에서 Stop (Terminate 금지). EC2가 꺼져 있으면 고객 조회와 기록 확인도 중단되며, 다음 Start 이후 다시 조회 가능. 24시간 조회가 필요할 경우 가동 시간을 늘려야 함.
- 다음 영업일 Start 시 변경 IP/HTTPS/DB 복원 확인. 기존 DB 또는 영업 상태 자동 삭제 금지.

## 13. 장애 대응

| 증상 | 우선 확인 및 조치 |
|---|---|
| 외부 접속 불가 | EC2 Running/status checks, 현재 공인 IP, DDNS A 레코드, SG 80/443, frontend 로그, TLS 발급 상태 |
| 502/503 | backend health/ready, DB 경로 권한, migration revision, 디스크 용량, OOM |
| SSE 즉시 반영 안 됨 | 브라우저 EventStream, 단일 worker, Caddy flush, content-type, heartbeat, 연결 재시도/스냅샷, commit 이후 publish |
| DB locked | 장기 트랜잭션/동시 쓰기, busy_timeout, 단일 worker 여부, DB 연결 해제; DB 파일 삭제 금지 |
| 주문 번호 초기화/데이터 없음 | 실제 mount/source 확인, 영업 상태 확인, 새 DB 생성 차단, 이전 EBS/백업 확인 |
| 디스크 부족 | `df -h`, `docker system df`, 로그 및 이미지 확인; DB/백업/TLS 파일 삭제 금지, 필요한 캐시만 검토 후 제거 |
| RAM 부족 | `free -h`, `docker stats --no-stream`, OOM 로그, swap 확인; 빌드 분리, 필요 시 증설 |
| 결제 화면 오류 | 조리 COMPLETED, 고객 소유권, expected_version, 결제 모드 확인. 실제 결제 자동 승인 기능이 아님 |

진단 명령:

```bash
cd /opt/foodtruck
sudo docker compose ps
sudo docker compose logs --tail=100 backend frontend
sudo docker stats --no-stream
sudo docker system df
free -h
df -h /
sudo journalctl -u docker --since '1 hour ago' --no-pager
sudo journalctl -k --since '1 hour ago' --no-pager
```

로그에는 운영 비밀을 남기지 않는다. readiness 실패 시 고객 신규 주문을 정상 수락하지 않는다. 자동 재시작 정책은 프로세스 종료 복구용이며 unhealthy 자체를 자동 수리하지 않는다. 원인을 파악한 후 재시작.

## 14. 배포 인수 게이트

- [ ] 실제 서울 리전 요금 확인 및 사용자가 리소스 생성 승인. EC2/EBS 외 유료 리소스 불필요 생성 없음.
- [ ] ARM64 이미지 빌드 성공, backend 1 worker, Docker Compose 자동 기동, 로그 회전 확인.
- [ ] HTTPS 유효, HTTP 리다이렉트, QR LTE/5G 접속, backend 8000 외부 차단, 운영자 인증/CSRF 동작.
- [ ] 현장/모바일 주문 번호 통합, 동시 마지막 재고 한 건만 성공, 품절 표시, idempotency 테스트.
- [ ] 모바일에서 SSE 실시간 재고/상태 확인, 다른 주문 이벤트 미노출, 연결 끊김 후 재연결, 폴링 없음.
- [ ] 조리 완료 이후 두 결제 수단 선택 UI, 운영자만 확인 가능, 실제 카드 정보 없음, demo/manual 명확히 표시.
- [ ] 마감/종료 후 당일 주문/조리/결제 최종 상태 확인, 미결제 기록 유지.
- [ ] 컨테이너 재생성 후 동일 SQLite, 같은 회차/번호/재고/결제 상태 유지.
- [ ] EC2 Stop/Start 후 공인 IP/DDNS/HTTPS/자동 기동 및 기존 DB 데이터 유지(사용자 승인 후 실제 테스트).
- [ ] 백업 생성/무결성 검사/외부 복사, 별도 경로 복원 성공. 운영 DB는 파괴하지 않음.
- [ ] 실제 인스턴스 자원 및 디스크 여유, 예상 SSE 연결 부하 테스트. 실패하면 비용 증액 전 최적화 검토.

보고서에는 실제 인스턴스 유형, EBS 용량, 배포 Git SHA, URL, 테스트별 PASS/FAIL/NOT_RUN, 리소스 사용량, 미해결 제한을 기록한다. 사용자 승인 또는 SSH/계정 정보 부족으로 수행하지 못한 단계는 NOT_RUN으로 남긴다.

## 15. Codex 배포 시작 프롬프트

> `docs/FOODTRUCK_DEVELOPMENT_PLAN.md`와 `docs/FOODTRUCK_AWS_DEPLOYMENT.md`를 읽어라. 개발 종료 게이트를 검증하고 배포 산출물(ARM64 호환 Dockerfiles, compose.yaml, Caddyfile, 환경변수 예제, deploy/backup/restore 스크립트)을 실제 저장소에 구현 또는 점검하라. EC2 1대와 EBS 루트 볼륨만 사용하며 SQLite는 호스트 영속 디렉터리에 둔다. SSE 프록시 및 재연결, 주문/결제 상태, 백업/복원을 검증하라. RDS/Elastic IP/Route 53/S3 등 별도 유료 리소스는 생성하지 마라. AWS 콘솔에서 사용자가 해야 할 설정과 필요한 입력을 단계별로 안내하고, 실제 클라우드 변경은 사용자 승인 이후에만 실행하라. 기존 운영 DB 삭제 금지. 마지막에 배포 명령, 검증 결과, 비용 항목, 남은 설정을 보고하라.

## 16. 공식 참고 자료

- EC2 Stop/Start: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/Stop_Start.html
- EBS 삭제 정책: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configure-root-volume-delete-on-termination.html
- AWS IPv4 요금: https://aws.amazon.com/vpc/pricing/
- EC2 요금: https://aws.amazon.com/ec2/pricing/on-demand/
- EBS 요금: https://aws.amazon.com/ebs/pricing/
- AWS Pricing Calculator: https://calculator.aws/
- Docker Ubuntu: https://docs.docker.com/engine/install/ubuntu/
- Docker bind mounts: https://docs.docker.com/engine/storage/bind-mounts/
- Caddy 자동 HTTPS: https://caddyserver.com/docs/automatic-https
- Caddy reverse proxy: https://caddyserver.com/docs/caddyfile/directives/reverse_proxy
- SQLite WAL: https://www.sqlite.org/wal.html
- SQLite online backup: https://www.sqlite.org/backup.html
