# 개발 기록

## 2026-12-15 · Phase 0

Windows PowerShell에서 상위 폴더의 Git 조회는 저장소가 없어 실패했다. 하위 FoodTruck에서 git status, git remote -v, git branch --show-current 재실행 결과 main 최초 커밋 전, origin TTwiVa/FoodTruck, 미추적 명세 2개뿐이었다. git ls-remote origin은 성공했고 ref가 없었다.

Git 2.55.0.windows.5, docker version 28.4.0, docker compose version v2.39.4, docker info Linux x86_64. Get-Command에서 Node/npm을 찾지 못했고 Python은 WindowsApps 경로로 3.12 실행을 확인하지 못했다. Phase 1은 컨테이너 도구 체인으로 검증한다.

### 명세 전문 대조

개발 §3·8·11과 배포 §3·6~9의 서비스, 단일 worker, DB 경로, health·ready·영업 상태·메뉴 SSE 경로가 일치한다. 스택 변경은 없다. 다음은 구현 시 검증할 차이와 미결 사항이다.

- 배포 예시의 80/443 전체 바인딩은 로컬 전용 조건과 다르다. Phase 1에서 개발용은 루프백 HTTP로 제한하고 운영 HTTPS 설정과 분리한다.
- DATABASE_PATH와 TZ는 공통 변수지만 Compose 예시는 고정한다. Phase 1에서 환경값과 계약값 /data/orders.db 및 Asia/Seoul의 불일치를 검출한다. ACME_EMAIL도 예시 Caddyfile에서 사용되지 않아 운영 설정 반영을 별도 검증한다.
- frontend가 ready를 기다리므로 명시적으로 마이그레이션한 뒤 기동한다. 빈 경로 자동 생성과 운영 seed를 차단한다. 프록시 전체 신뢰는 backend 전용 네트워크에서만 허용한다.
- 개발 §4의 과거 회차 선택에 필요한 공개 회차 목록과 운영 메뉴 5종 최초 생성 방식은 §8에 명시되지 않았다. Phase 2 전에 공개 범위와 초기 설정 절차를 결정한다. PIN 해시만으로 응답 유실 시 코드를 재현할 수 없어 §10의 보호된 재현 또는 소유권 기반 재발급 방식을 선정하고 T05·13으로 검증한다.
- T18 외부 접속은 Phase 7 승인 후 검증한다. 요금, DDNS, 메뉴·가격·계좌는 미확정이다.

### 변경 및 검증

기존 docs/FOODTRUCK_DEVELOPMENT_PLAN.md와 docs/FOODTRUCK_AWS_DEPLOYMENT.md를 원문 그대로 최초 추적한다. AGENTS.md, README.md, docs/DEV_LOG.md, .gitignore 및 루트·backend·frontend의 .dockerignore를 추가했다.

- PASS · README의 구조와 Phase 0~7 종료 기준을 개발 §11~13 및 배포 §14와 대조했다.
- FAIL → PASS · 임시 디렉터리에서 FROM scratch와 COPY로 docker build --output type=local 실행. Dockerfile, 확장자로 끝나는 폴더의 일반 파일, backups 하위 소스가 포함되는 문제를 수정했다. 재검사에서 app/api/ok.py와 src/pages/ok.tsx만 각 컨텍스트에 남고 루트와 확장자 폴더 사례는 비었다.
- FAIL → PASS · git check-ignore --no-index 검사에서 backup*이 scripts/backup.sh도 제외하여 해당 경로만 예외로 지정했다. 민감 경로 17개와 정상 경로 5개를 재검증했다.
- 커밋 전 검사 범위는 git diff --check, git diff --cached --check, 스테이징 목록·내용 및 비밀 패턴 검사다. 실패 시 커밋과 Push를 중단한다.
- NOT_RUN · 앱 빌드·pytest·Vitest·Playwright·실제 DB 영속성·ARM64는 후속 단계 대상이다. AWS 작업, 운영 DB 접근, 실제 결제 연동은 수행하지 않았다.

## 2026-12-15 · Phase 0-R1

사용자 수정 명세 2개 전문에서 v1.1 확인. 위 Phase 0은 당시 기록이며 현행 기준은 v1.1이다. AGENTS.md와 README.md를 N개 메뉴, 손님 표시 중 조회, 운영자 SSE 신호와 장애 시 대체 조회, public_id URL, 운영자 결제 기록, 상시 EC2·EBS·EIP 및 자동 S3 백업으로 전환했다. 단계는 0~6, T01~T12와 M1~M5로 재배치했다.

.gitignore 및 backend/.dockerignore에서 새 app/db 경로의 Python 모듈을 허용했다. PASS · git check-ignore, git diff --check, git diff --cached --check, 변경 파일·비밀 패턴 검토. NOT_RUN · 기능 테스트 및 배포는 후속 단계다.

## 2026-12-15 · Phase 1

기준은 7d939b5의 v1.1이다. 구현 도중 로컬에서 추가 편집된 v1.2 두 파일은 보존하고 이번 커밋에서 제외했다. git status, git remote -v, git branch --show-current로 origin/main 확인.

변경 범위는 README, 이 기록, .env.example, compose.yaml과 compose.production.yaml, scripts/local-compose.ps1, backend의 Dockerfile·requirements·app·Alembic·tests, frontend의 Dockerfile·Caddyfile·npm 설정/잠금·HTML·TS 설정·src다. 최초 revision 0001은 Alembic 버전만 기록한다. CLI는 도움말과 인자만 제공한다. 장기 서비스는 두 개이며 운영 포트는 명시적인 override로 분리했다.

### 실행 및 결과

- PASS · Windows Docker Desktop Linux AMD64 Engine 28.4.0, Compose 2.39.4. docker compose config --quiet 및 -f compose.yaml -f compose.production.yaml 조합 검사. APP_VERSION=local. 운영 파일 조합은 README 참조.
- FAIL → PASS · npm/pip의 레지스트리 TLS 인증서 체인 오류는 Windows 신뢰 루트의 공개 CA를 저장소 밖에서 임시 마운트해 해결했다. npm install --package-lock-only 후 첫 감사 3건을 버전 조정 후 npm audit 0건으로 확인했다. pip freeze로 버전을 고정하고 pip check 통과.
- PASS · docker buildx build --load --secret id=build_ca,src=<PEM> 및 --platform linux/arm64로 두 서비스 각각 빌드, docker compose build --quiet 성공. Node 24.24.0, Caddy 2.11.9, Python 3.12.16. React 19.3.1, Router 7.18.7, TS 7.0.2, Vite 8.4.3. FastAPI 0.168.1, Uvicorn 0.57.0, SQLAlchemy 2.1.10, Alembic 1.20.1, Pydantic 2.14.4. ARM64는 에뮬레이션으로 app.main import 및 caddy validate 확인. 프론트 빌드에서 모듈 지시문 경고가 있었다.
- PASS · docker compose run --rm --no-deps frontend caddy validate --config /etc/caddy/Caddyfile 로컬 및 운영 예시 호스트 모두 유효. backend python -m app.cli --help 확인.
- PASS · docker compose run --rm --no-deps backend alembic upgrade head, docker compose up -d --wait, ps, exec -T backend alembic current 결과 0001 head와 양쪽 healthy. curl.exe로 /, /admin, /api/health, /api/ready 모두 200, API 상태 ok·ready. /api와 미구현 /api/admin/events는 JSON 404. 보안 헤더 3개 확인.
- FAIL → PASS · pytest 최초 8건 실패는 개발 fixture가 운영 환경을 덮어써 발생했다. 의존 순서 수정 후 README 명령으로 pytest 9.2.0 총 13건 통과. Starlette TestClient httpx 사용 중단 예정 경고 1건. DB 누락·revision 불일치 시 개발 ready 503, 운영 시작 거부, HTTPS·비밀 길이·경로·손상 DB 검사. APP_ENV=production에 로컬 HTTP를 전달한 Uvicorn도 시작 거부했다.
- PASS · docker inspect와 컨테이너 내 SQLAlchemy 조회로 10001:10001, worker 1, 8000 미게시, 127.0.0.1:80만 게시, /data 디렉터리 RW, WAL·foreign_keys 1·busy_timeout 5000·synchronous 2 확인.
- PASS · 별도 프로젝트 foodtruck-probe와 외부 probe DB에서 upgrade head 후 테스트 행 삽입. docker compose up -d --wait --force-recreate backend 전후 컨테이너 a2a1fc36 → 138452d7, 동일 revision 0001과 테스트 문자열 확인 후 해당 프로젝트만 down. 개발 DB에는 버전 테이블만 있다.
- FAIL → PASS(Windows 실행기) · Docker Desktop에서는 create_host_path=false에도 직접 create/run 시 없는 테스트 디렉터리가 생성됐다. scripts/local-compose.ps1로 먼저 경로를 검사해 missing3 생성 없이 거부하고 정상 probe2 마이그레이션·기동과 개발 기동·pytest 통과. 로컬 기본 스크립트 실행 제한은 프로세스 단위 RemoteSigned 사용. Windows에서 직접 Compose 호출 시 여전히 사전 검사 우회 가능.
- PASS · 이미지 검사 중 셸 인용 오류 수정 후 네 이미지의 /srv·데이터 경로 파일 목록, Node 및 임시 CA 부재를 확인했다. git check-ignore와 git diff --check, git diff --cached --check, 스테이징 경로 및 비밀 패턴 확인.
- NOT_RUN · T01~T12, M1~M5, 실제 주문·SSE·결제·백업, 브라우저 수동 흐름, 실기 ARM64 및 AWS 배포·실제 인증서 발급. 다음은 Phase 2 T01~T07이다.

## 2026-12-15 · v1.2 명세 동기화

사용자 수정 명세 전문과 git diff를 대조했다. AMD64 t3.micro 및 Ubuntu 26.04 LTS를 운영 대상으로 반영하고 ARM64 호환을 유지한다. SQLite 전용 코드는 app/db에 둔다. 주문 API와 T01~T07 기준은 동일하다. 배포 명세의 기존 리소스 미생성 문장과 상단 진행 상태가 상충하여 이번 작업에서는 사용자 원문을 보존했다. AGENTS.md, README.md, 두 명세서와 이 기록을 별도 커밋한다.

- PASS · git status, git remote -v, git branch --show-current, git diff 및 공백 검사로 변경 범위를 검토했다.
