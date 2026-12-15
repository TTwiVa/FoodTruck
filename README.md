# FoodTruck

푸드트럭 한 대의 현장·모바일 주문을 하나의 대기열로 관리한다.

- 개발 명세 v1.3을 적용한다. SQLite WAL과 N개 메뉴를 사용한다. SQLite 연결·PRAGMA·쓰기 트랜잭션은 backend/app/db에서 관리한다. PostgreSQL·RDS 전환 금지.
- 손님은 Page Visibility API로 보이는 동안 주문 5초·메뉴 15초마다 조회한다. 복귀 즉시 조회하고 PAID/CANCELLED에서 주문 조회를 끝낸다. 오류 시 5→10→30초로 늘린다.
- 단일 worker에서 커밋 후 운영자 SSE 변경 신호만 발행한다. 수신 시 300ms 병합 후 REST 재조회, 연결·재연결 시 전체 갱신, 10초 이상 단절 시 복구까지 5초 폴링한다.
- 주문 소유권은 128비트 이상 난수 public_id URL로만 확인한다. PIN·claim·고객 세션·손님 결제 수단 선택·demo/manual은 제외한다. Phase 5의 모바일 선결제와 현장 결제 기록은 개발 명세 15장을 따른다.
- 운영 대상은 EC2 t3.micro의 Ubuntu 26.04 LTS AMD64다. ARM64 호환을 유지하며 Dockerfile과 Compose에서 플랫폼을 고정하지 않는다. 배포 명세 v1.5에 따라 EC2를 24시간 가동하고 암호화한 EBS gp3 16GiB를 사용하며 종료 시 삭제를 방지한다. 자동 할당 공인 IPv4와 도메인 A 레코드를 사용하고 Stop/Start 후 IP가 바뀌면 DNS를 수동 갱신한다.
- 운영 DB와 SQLite online backup은 저장소 밖 EBS에 둔다. SQLite 백업은 매일 04:10 KST에 생성해 14일 보관하고 DLM 스냅샷은 매일 04:40 KST에 시작하도록 예약해 최근 7개를 보존한다. 관리자 화면 CSV는 월 1회 별도 보관한다.
- Elastic IP, S3 업로드, EC2 인스턴스 역할, 서버 AWS CLI는 사용하지 않는다. DLM 서비스 역할은 스냅샷 정책에 사용한다.

**Phase 4**에서 운영자 실시간 대기열, 결제 기록, 영업 마감·종료, 매출 이력, CSV 내보내기와 운영 설정을 제공한다.

[개발 명세](docs/FOODTRUCK_DEVELOPMENT_PLAN.md) · [배포 명세](docs/FOODTRUCK_AWS_DEPLOYMENT.md) · [작업 규칙](AGENTS.md) · [검토 및 개발 기록](docs/DEV_LOG.md)

## 디렉터리와 의존성

아래는 단계별로 채울 구조다. 배포 스크립트는 후속 단계에서 추가한다.

```text
FoodTruck/
  AGENTS.md  README.md  .gitignore  .dockerignore
  .env.example  compose.yaml  compose.production.yaml
  frontend/
    .dockerignore  Dockerfile  Caddyfile  package.json  package-lock.json
    src/{pages,components,hooks,api,types}/
  backend/
    .dockerignore  Dockerfile  requirements.txt  alembic.ini
    migrations/  tests/
    app/{api,models,schemas,services,core,db}/
    app/main.py  app/cli.py
  scripts/{local-compose.ps1,deploy.sh,backup.sh,restore.sh}

  docs/{FOODTRUCK_DEVELOPMENT_PLAN.md,FOODTRUCK_AWS_DEPLOYMENT.md,DEV_LOG.md}
```

- frontend는 React, TypeScript, React Router와 Vite로 빌드한다. Caddy가 정적 파일 및 동일 출처 /api REST·SSE 요청을 처리한다. PUBLIC_BASE_URL은 QR 생성과 Origin 검증용이다.
- backend는 Python 3.12, FastAPI, Uvicorn 1 worker, SQLAlchemy 2, Alembic, Pydantic을 쓴다. 8000은 내부 전용이다. API 기준은 개발 명세 §8이며 구현 시 OpenAPI·프론트 타입을 함께 검증한다.
- Python 의존성은 requirements.txt, npm 의존성은 package-lock.json, 베이스 이미지는 digest로 고정한다. 장기 서비스는 위 두 개뿐이다.

## 데이터 경계

운영 코드는 /opt/foodtruck에 둔다. 아래 경로는 호스트 EBS에 미리 만들고 bind mount한다. 개발은 저장소 밖 별도 경로를 지정한다. 누락된 경로나 스키마를 자동 생성해 운영을 시작하지 않는다.

| 호스트 | 컨테이너 | 용도 |
|---|---|---|
| DB_DIR = /var/lib/foodtruck/db | backend /data | UID/GID 10001, orders.db와 WAL·SHM |
| BACKUP_DIR = /var/lib/foodtruck/backups | backend /backups | SQLite online backup 및 무결성 검사 |
| CADDY_DIR = /var/lib/foodtruck/caddy | frontend /data 및 /config | 각각 data, config 하위 경로 |

실제 .env는 운영에서 0600으로 제한한다. APP_SECRET은 런타임에만 주입한다. 관리자 비밀번호는 CLI에서 입력한다. 루트 빌드 입력은 차단하고 ./backend와 ./frontend에서 필요한 파일만 허용한다. 파일명 필터는 소스에 직접 적은 비밀을 검출하지 못하므로 커밋 전 내용도 검사한다.

## 단계별 완료 기준

테스트 ID는 개발 명세 §13을 따른다. 각 단계에서 기존 테스트도 다시 실행한다.

| Phase | 작업 및 통과 기준 |
|---|---|
| 0 | 명세 대조, 구조·의존성 계획 확정, Git 및 Docker 제외 규칙과 커밋 대상 검토 |
| 1 | 로컬 Compose 설정 검사와 빌드, Alembic upgrade head 후 기동, Caddy 경유 health·ready 200, 스키마 불일치 시 ready 503, 재생성 후 DB 유지 |
| 2 | 관리자 인증, 메뉴 CRUD, 회차·재고, 통합 주문 번호와 멱등성. T01~T07로 동시성·롤백·취소·마감 검증 |
| 3 | 손님 주문·조회 및 운영자 대기열·현장 주문·상태 전이. T08~T09, M1~M3으로 권한·모바일·연결 복구 확인 |
| 4 | 운영자 SSE, 결제 기록, 종료·이력·CSV·설정. T10, M4로 결제 제약과 재연결 확인 |
| 5 | 모바일 선결제. 개발 명세 15장, T13~T20 및 M6~M8 |
| 6 | 백업·복구 CLI와 보안·AMD64 빌드 및 ARM64 호환 확인. T11~T12로 영속성·복원 확인 |
| 7 | 승인 후 AWS 배포, HTTPS·재부팅·서버 백업과 DLM 스냅샷 검증, M5 실제 휴대폰 및 §13.3 부하 확인 |

## Windows 로컬 실행

Docker Desktop의 Linux 컨테이너와 Compose v2.39.4에서 검증했다. 호스트 Python이나 Node 설치는 필요 없다. 최초 설정에서만 아래 명령을 실행한다. 기존 .env나 데이터 폴더는 재사용 여부를 먼저 확인한다.

```powershell
$base = "$HOME/FoodTruckLocal".Replace('\','/')
if ((Test-Path .env) -or (Test-Path $base)) { throw 'Check existing settings and data first' }
foreach ($dir in 'db','backups','caddy/data','caddy/config') {
    New-Item -ItemType Directory "$base/$dir" | Out-Null
}
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$template = [IO.File]::ReadAllText((Join-Path $PWD '.env.example'))
[IO.File]::WriteAllText((Join-Path $PWD '.env'), $template.Replace('C:/FoodTruckLocal',$base).Replace('APP_SECRET=',"APP_SECRET=$([Convert]::ToBase64String($bytes))"))
```

Windows에서는 아래 실행기를 사용한다. Docker Desktop이 create_host_path=false에도 누락 경로를 생성하는 사례가 있어 실행기가 호스트 경로와 개발 설정을 먼저 확인한다. 원시 docker compose 명령은 이 확인을 건너뛴다.

```powershell
function Invoke-FoodTruckCompose {
    powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\local-compose.ps1 @args
    if ($LASTEXITCODE) { throw 'Compose failed' }
}
Invoke-FoodTruckCompose config --quiet
Invoke-FoodTruckCompose build
Invoke-FoodTruckCompose run --rm --no-deps backend alembic upgrade head
Invoke-FoodTruckCompose up -d --wait
Invoke-FoodTruckCompose ps
Invoke-FoodTruckCompose run --rm --no-deps -v "${PWD}/backend/tests:/srv/tests:ro" backend python -m pytest -q -p no:cacheprovider tests
```

사내 TLS 인증서가 필요한 환경은 build 단계에서만 다음 명령으로 대체한다. 신뢰한 공개 CA의 PEM 경로를 $ca에 지정한다. 빌드 비밀 마운트는 이미지에 저장되지 않는다.

```powershell
foreach ($service in 'backend','frontend') {
    docker buildx build --load --secret "id=build_ca,src=$ca" -t "foodtruck-${service}:local" "./$service"
    if ($LASTEXITCODE) { throw 'Build failed' }
}
```

[손님](http://localhost/)과 [운영자](http://localhost/admin) 경로에서 주문과 운영 화면을 연다. /api/health는 프로세스 생존 여부를, /api/ready는 기존 WAL DB와 Alembic head 일치를 검사한다. 실패 시 ready는 503이다. 최초 마이그레이션 전에는 frontend가 backend 준비를 기다리므로 먼저 마이그레이션한다. CLI로 관리자를 생성하거나 비밀번호를 변경할 수 있다. 백업과 DB 무결성 명령은 Phase 6에서 구현한다.

## 화면과 테스트

| 화면 | 경로 |
|---|---|
| 손님 메뉴 및 모바일 주문 | `/` |
| 주문 상세 및 상태 갱신 | `/orders/:publicId` |
| 현장 주문 번호 조회 | `/lookup` |
| 관리자 로그인 | `/admin/login` |
| 통합 주문 대기열 | `/admin` |
| 현장 주문 | `/admin/new-order` |
| 메뉴·재고 관리 | `/admin/menus` |
| 영업 시작·마감·종료 | `/admin/business` |
| 주문·매출 이력 및 CSV | `/admin/history` |
| 계좌 안내·주문 수량 한도 | `/admin/settings` |

위 Windows 절차의 기본 주소는 [http://localhost/](http://localhost/)다. 관리자 비밀번호는 CLI에서 직접 입력한다. 관리자 계정이 이미 있으면 기존 비밀번호로 로그인한다. 비밀번호를 잊었을 때는 `python -m app.cli reset-admin-password`를 사용한다.

### 별도 DB에서 전체 흐름 확인

위의 `Invoke-FoodTruckCompose` 함수를 정의한 별도 PowerShell 창에서 미리보기 프로젝트를 실행한다. 이 창에서만 DB와 포트를 지정한다. 기존 미리보기 프로젝트의 데이터를 보존하려면 새 이름과 경로를 사용한다.

```powershell
$preview = "$HOME/FoodTruckPhase4Preview".Replace('\','/')
if (Test-Path $preview) { throw 'Choose a new preview directory' }
foreach ($directory in 'db','backups','caddy/data','caddy/config') {
    New-Item -ItemType Directory "$preview/$directory" | Out-Null
}
$env:COMPOSE_PROJECT_NAME = 'foodtruck-preview'
$env:DB_DIR = "$preview/db"
$env:BACKUP_DIR = "$preview/backups"
$env:CADDY_DIR = "$preview/caddy"
$previewConfig = "$preview/compose.preview.yaml"
@(
    'services:'
    '  frontend:'
    "    ports: !override ['127.0.0.1:8084:80']"
    '  backend:'
    '    environment:'
    '      PUBLIC_BASE_URL: http://localhost:8084'
) | Set-Content -Encoding ascii $previewConfig

Invoke-FoodTruckCompose -f $previewConfig config --quiet
Invoke-FoodTruckCompose -f $previewConfig run --rm --no-deps backend alembic upgrade head
Invoke-FoodTruckCompose -f $previewConfig run --rm --no-deps backend python -m app.cli create-admin
Invoke-FoodTruckCompose -f $previewConfig up -d --wait
```

1. [운영자 로그인](http://localhost:8084/admin/login) 후 **메뉴·재고**에서 예시 메뉴를 추가한다. **영업 관리**에서 활성 메뉴별 초기 재고를 입력하고 영업을 시작한다. 품절을 확인할 메뉴의 초기 재고는 0으로 입력한다.
2. [손님 메뉴](http://localhost:8084/)에서 수량을 조절해 주문하고, 운영자 화면의 **현장 주문**에서 두 번째 주문을 접수한다.
3. 운영자 **주문 대기열**에서 연결 상태가 **연결됨**인지 확인한다. 별도 손님 탭에서 주문하면 목록에 **새 주문**으로 표시된다. **조리 시작**, **조리 완료** 후 운영자가 테스트용으로 **결제 기록 → 수단 선택 → 결제 기록 확인**을 누르면 손님 주문 화면이 다음 조회에서 결제 완료로 바뀐다.
4. **영업 관리 → 주문 마감**을 누른다. 접수·조리 중 주문을 처리하고 완료·미결제 주문이 있으면 목록과 합계를 확인한 뒤 **영업 종료**를 누른다.
5. **종료 회차 이력 열기**로 매출을 확인한다. 월말에는 시작·종료 영업일을 그 달의 첫날과 마지막 날로 선택하고 **전체 회차 → CSV 다운로드**를 사용한다. CSV는 운영자 장부 보존용이다. SQLite 데이터 복구에는 online backup 파일을 사용한다.

작업이 끝나면 그 창에서 `Invoke-FoodTruckCompose -f $previewConfig down`으로 미리보기 프로젝트를 종료한다. DB는 외부 디렉터리에 보존된다.

브라우저 자동화는 `tests/browser/phase3.cjs`의 M1~M3과 `tests/browser/phase4.cjs`의 M4 및 운영 흐름으로 나뉜다. Phase 4 자동화는 별도 테스트 Compose 프로젝트의 backend만 다루는 PowerShell 제어 파일(`FOODTRUCK_TEST_CONTROL`)이 필요하다. 제어 파일은 `restart`, `recreate`, `snapshot`, `expire`를 지원한다. 수동 검수는 위 절차를 사용한다. Node.js와 `playwright-core`, Chrome이 있는 검증 환경에서 빈 메뉴 테이블과 테스트 관리자가 있는 별도 루프백 프로젝트를 사용한다. `FOODTRUCK_TEST_URL`, `FOODTRUCK_TEST_PASSWORD`, `FOODTRUCK_TEST_CAPTURES`를 설정하고 `node tests/browser/phase3.cjs`를 실행한다. Chrome 경로가 필요한 환경에서는 `FOODTRUCK_CHROME`도 지정한다. 활성 회차 도중 추가·재활성화한 메뉴의 재고가 아직 없으면 품절로 표시된다. 다음 회차에 초기 재고를 지정할 수 있다.

## 운영 설정 차이

배포 명세 §6의 운영 .env에 `COMPOSE_FILE=compose.yaml:compose.production.yaml`을 추가한다(Linux). 또는 모든 운영 명령에 `-f compose.yaml -f compose.production.yaml`을 사용한다. 기본 구성은 127.0.0.1:80이며 운영 구성은 80/443을 게시한다. APP_VERSION은 Git short SHA, PUBLIC_HOST는 도메인, PUBLIC_BASE_URL은 해당 HTTPS origin, ACME_EMAIL은 운영자 주소로 지정한다. 전용 네트워크에 다른 서비스를 연결하지 않는다.

APP_SECRET은 32바이트 이상 난수로 생성해 별도 보관한다. 키를 교체하면 관리자 세션이 무효화되며 주문 데이터는 보존된다. 운영에서는 잘못된 HTTPS 주소·비밀 길이·DB 경로·revision을 거부한다. 마이그레이션은 명시적 명령으로만 실행한다.
