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

## 2026-12-15 · Phase 2

v1.2 동기화 커밋 e50e0c1 이후 핵심 백엔드를 추가했다. 0001 원문을 보존하고 0002에서 업무 테이블 11개, 외래키·유일성·CHECK·활성 회차 부분 유일 인덱스를 생성한다. SQLite 연결, WAL·PRAGMA, 트랜잭션, 버전 및 재고 조건부 갱신을 app/db에 둔다. 시각은 UTC, 영업일은 KST, 가격은 정수 KRW로 저장한다.

모바일과 현장 주문은 같은 엔진과 회차 번호를 쓴다. 멱등성 키를 채널별로 구분하며 품목 순서를 정규화한다. 주문 생성은 BEGIN IMMEDIATE에서 키를 먼저 조회하고 재고 차감부터 번호·스냅샷·이벤트·키 기록까지 함께 커밋한다. 잠금 대기가 5초를 넘으면 DB_BUSY 503으로 응답한다. 활성 회차에 재고 행이 없는 메뉴는 품절로 표시한다. 모바일 총수량 기본값은 20개다. 설정 UI와 API는 Phase 4 범위다.

T06·T07을 위해 상태 변경·취소 및 영업 종료 제약을 먼저 적용했다. 접수·조리 중에는 종료를 차단하고, 완료·미결제 시 명시적 확인을 요구한다. 결제 기록과 미결제 경고 화면은 Phase 4 범위다. 관리자 비밀번호는 Argon2id, 세션은 APP_SECRET 기반 HMAC을 저장한다. API 계약과 Windows 검증 명령을 docs/API_SPEC.md 및 README.md에 기록했다.

### 검증

- PASS · Windows 실행기로 개발 Compose 설정 확인, 운영 Compose 병합 설정 확인, AMD64 백엔드 빌드 후 pip check 통과. 이미지 빌드의 누락된 캐시 스냅샷 오류는 --no-cache 재빌드로 해결했다.
- PASS · 기존 Phase 1 DB에서 alembic current 0001 → alembic upgrade head → 0002. pytest로 신규 파일의 head 적용, 기존 0001 데이터 보존, 외래키와 OPEN/CLOSING 부분 유일 인덱스 확인.
- PASS · Windows 실행기를 통해 실제 파일 SQLite로 python -m pytest -q -p no:cacheprovider tests 실행. 기존 13 + 신규 15 = 28건 통과. 기존 Starlette TestClient의 HTTPX 사용 중단 예정 경고 1건.
- PASS · T01 0재고·수동 품절·비활성 노출 제한, T02 현장·모바일 번호 및 가격 스냅샷, T03 동시 마지막 재고 한 건 성공, T04 복수 품목 실패의 전량 롤백, T05 동일 키 동시 요청·다른 본문 충돌·마감 후 기존 주문 반환, T06 정방향·버전·중복·취소 재고 1회 복구, T07 회차 유일성·모바일 중단·마감·종료 조건.
- PASS · 동시 주문 8건 번호 1~8, idempotency INSERT 강제 실패 시 번호·재고·주문·품목·이벤트·키 롤백, SQLite 잠금 5초 대기 후 DB_BUSY 503. 관리자 미인증 401, Origin 검증, 로그인 제한, 운영 Secure, 세션 만료·폐기·비밀번호 변경·키 교체 검사. 운영 앱 import에서 OpenAPI 및 Swagger URL 비활성 확인.
- PASS · 별도 Windows 호스트 DB와 Compose 프로젝트의 Caddy(루프백 8082)를 통해 CLI 관리자 생성, 개발 seed, 로그인, 주문 2건, 조리 상태 변경. docker compose up -d --wait --no-deps --force-recreate backend로 96eb94366547 → 9eccc82c5924 교체 후 세션·회차·두 주문·재고 유지 및 다음 번호 3 확인. /, /admin, /api/health, /api/ready, /api/docs, /api/openapi.json HTTP 200과 프론트 정적 JS 제공 확인. 테스트 프로젝트 종료.
- PASS · ARM64 백엔드 이미지 빌드 및 에뮬레이션에서 Argon2id 해시·검증. 실제 AWS 및 ARM64 서버 실행은 미검증.
- PASS · 최종 이미지 내 앱·마운트 경로에서 테스트·DB·환경 파일 및 임시 CA 부재 확인. 최초 검사에서 이미지에 없는 경로를 find가 실패로 처리하여 존재 경로만 검사하도록 수정했다. git check-ignore, git diff --check, git diff --cached --check, 스테이징 파일 및 비밀 패턴 검사.
- NOT_RUN · 전체 손님 주문 화면·조회 API·폴링과 M1~M3, 운영자 SSE, 결제·CSV·백업, T08~T12 정식 인수, AWS 배포는 후속 단계다. 관리자 API 보안과 DB 재생성은 이 단계 범위에서 별도로 검증했다.
- PASS · 현재 개발 Compose에 0002를 적용하고 backend·frontend healthy, /, /admin, /api/health, /api/ready, /api/docs HTTP 200을 확인했다. 검증용 메뉴와 주문은 분리한 DB에 생성했다.

## 2026-12-15 · Phase 3

기준은 v1.2와 Phase 2 커밋 2fa66bd다. 기존 주문 쓰기 트랜잭션과 migration 0002를 사용한다. 손님 메뉴·수량·합계, 접수 및 내 주문, 회차별 번호 조회와 관리자 로그인·대기열·현장 주문·메뉴·재고·영업 화면을 구현했다. 운영자 대기열은 진입·수동 새로고침·처리 후 다시 조회한다.

- 번호 조회는 선택한 회차의 조리 상태와 주문 번호만 반환한다. 기존 영업 상태 API에는 종료된 회차가 없어서 최근 회차 10개를 공개하는 GET /api/business/sessions를 추가했다. 응답은 ID, 영업일, 영업 상태로 제한했다. GET /api/business/status의 모바일 수량 한도는 기존 주문 엔진과 같은 설정에서 읽는다.
- 주문 상세는 난수 URL로 접근하며 품목 스냅샷과 상태를 반환한다. 준비 완료 뒤 등록된 계좌 정보가 있는 경우만 결제 안내에 포함한다. API 응답은 no-store이며 Caddy 오류 로그에서 요청 URI와 헤더를 제외한다.
- 손님 메뉴 15초와 주문 5초 조회는 visibility 이벤트에서 중지·재개하며 요청 오류에는 5/10/30초 간격을 적용한다. 미확정 주문의 품목·키는 같은 탭의 sessionStorage에서 복구한다. 손님 최근 주문 URL은 localStorage에 최대 8개만 보관한다.

### 검증

- FAIL → PASS · 첫 pytest에서 앱 진입점의 RateLimits import가 누락되어 기동이 실패했다. 기존 import를 복원하고 최종 이미지에서 pytest를 다시 실행했다. 기존 28건과 신규 2건, 총 30건 통과. 기존 Starlette TestClient 경고 1건.
- PASS · T08은 번호 조회 범위 제한, 접근 URL로 상세 조회, 미존재 404, 손님 상태 변경 차단, 조회별 요청 제한, no-store 검증. T09는 미인증 401, 출처 403, 만료·로그아웃과 브라우저의 운영 경로 인증 및 401 재로그인 검증.
- PASS · M1은 Chrome 360px에서 수량 증감, 품절 비활성, 실제 주문과 상세, 가로 스크롤 없음 및 표시된 주요 버튼 높이 44px 이상 확인.
- PASS · M2는 Chrome 네트워크 요청에서 15초 메뉴와 5초 주문 간격, 화면 복귀 즉시 갱신, SPA 이동 후 정리, 준비 완료·미결제 조회 유지와 취소·결제 완료 시 중단 확인. Headless Chrome의 탭 전환·창 최소화가 native visibility 상태를 변경하지 않아 백그라운드 전환은 브라우저 테스트에서 visibility 이벤트로 재현했다. 결제 완료만 응답 fixture로 검증했다.
- PASS · M3은 오프라인 배너와 자동 복구, 동일 화면 연속 클릭에서 POST 1건, POST가 DB에 커밋된 뒤 응답이 유실된 채 새로고침, 같은 키와 본문 재시도 후 주문 1건 유지 확인.
- PASS · 독립 Compose 프로젝트와 저장소 밖 SQLite에서 Chrome으로 관리자 로그인, 예시 메뉴 5개 등록, 영업 시작, 모바일 중단·재개, 모바일·현장 번호 001·002 연속 접수, 조리 시작·완료와 결제 안내, 품절 차단, 번호 조회, 취소 후 재고 복구를 확인했다. 추가 실행에서는 메뉴 가격 수정, 재고 증감 및 수동 품절 토글도 검증했다. 테스트 화면 3장을 저장소 밖에 캡처했다.
- PASS · Windows local-compose 실행기로 개발·운영 Compose 구성을 검사하고 두 이미지를 빌드했다. tsc --noEmit 및 Vite production 빌드 통과. 기존 React Router 모듈 지시문 경고 1건. 로컬 개발 Compose 양쪽 healthy, 직접 SPA 경로 7개와 Caddy health·ready HTTP 200, 기존 개발 DB 건수·revision 유지. 이미지 경로 및 Git 제외 규칙에서 DB·WAL·백업·비밀 미포함 확인.
- PASS · 독립 백엔드를 중지해 Caddy의 실제 502 오류를 발생시켰다. Caddy와 Uvicorn 로그에 테스트 주문 public_id 전체가 없고 200 상세는 no-store임을 확인했다.
- NOT_RUN · 운영자 SSE, 실제 결제 기록과 연동, 영업 마감·종료 UX, 이력·CSV, 백업·복구 및 AWS 배포.

## 2026-12-15 · 배포 명세 v1.4 동기화

사용자가 갱신한 개발 v1.2와 배포 v1.4를 반영했다. AGENTS.md 및 README의 현재 정책을 자동 공인 IPv4와 수동 DNS, EBS gp3 16GiB, 04:10 KST 서버 내 SQLite 백업(14일), 04:40 KST DLM 스냅샷(7개), 월 1회 CSV로 동기화했다. DLM 서비스 역할은 EC2 인스턴스 역할과 별개다. 실행 설정과 예제 환경변수에서 Elastic IP, S3 업로드와 서버 AWS CLI 사용 지시가 없음을 확인했다.

배포 명세 상단과 4.0은 EC2 생성과 SSH 22 설정을 완료로 표시하지만 상단의 기존 문장에는 리소스 미생성, 4.1에는 SSH 22 추가 필요가 남아 있다. 사용자 문구와 체크리스트를 보존했다. AWS는 조회 또는 변경하지 않았으며 실제 상태는 미검증이다.

- PASS · git diff, git diff --check, 스테이징 파일과 비밀 패턴 검토.

## 2026-12-15 · Phase 4

배포 v1.4 동기화 커밋 0cf5cc6 이후 운영자 SSE, 카드·계좌이체 기록, 마감·종료, 주문·매출 이력·CSV 및 운영 설정을 구현했다. SQLite WAL, Uvicorn 1 worker와 Alembic 0002를 유지했다. 기존 스키마의 주문 당시 총액, 결제 상태·수단·시각·기록자를 사용한다.

- SSE는 실제 쓰기의 커밋 후에만 발행한다. 구독자마다 크기 1 큐와 변경 종류 집합을 사용하며 스레드에서 이벤트 루프로 깨우기 신호를 보낸다. 구독 중 DB 연결을 유지하지 않으며 최대 2초 간격과 프레임 전송 직전에 세션을 확인한다. 운영자 레이아웃은 내부 이동 시 EventSource 하나를 유지한다. 변경 신호를 300ms 동안 모아 REST를 재조회하고, 10초 단절 후 5초 대체 조회를 시작한다.
- Caddy의 SSE 경로는 압축을 제외하고 text/event-stream 자동 flush를 사용한다. v1.4 예시의 음수 flush_interval은 클라이언트 연결이 끝나도 업스트림 요청을 취소하지 않을 수 있어 SSE 경로에 적용하지 않았다. 실제 프록시로 첫 프레임과 heartbeat를 검증했다. [Caddy 스트리밍 문서](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#streaming)
- 영업 종료 화면에는 접수·조리 중 건수와 완료·미결제 목록 및 금액이 표시된다. 확인 후 미결제 목록이 바뀌면 종료 요청을 409로 거절한다. 결제 완료 주문의 손님 화면에서 이체 안내를 제거한다.
- 월 1회 장부 보존 지침을 지원하기 위해 KST 영업일의 양 끝을 포함하는 기간 필터를 추가했다. JSON과 CSV가 같은 범위를 사용하며 JSON 페이지와 전체 합계는 독립적이다. CSV는 주문당 한 행과 품목 스냅샷을 기록하고 UTF-8 BOM 및 수식 방어를 적용한다. 필터·합계 정의는 API_SPEC.md에 기록했다.

### 검증 결과

- PASS · 전체 pytest 35건. 기존 30개와 T10 두 건, 이력·CSV·설정, 커밋 이후 발행, 스레드 안전 병합 검사. T10은 조리 전·취소·중복·stale·CLOSED·미인증·Origin 불일치 거절, 두 수단, 금액·시각·기록자, 동시 결제 한 건, 감사 실패 롤백을 검증했다.
- PASS · 8085의 별도 SQLite와 Chrome·Caddy에서 M4 검증. 최종 모바일 주문 반영 461ms, SSE 첫 프레임 35ms, 압축 없는 heartbeat 20.050초. 백엔드 재시작 및 SSE 차단 뒤 10초 후 대체 조회, 차단 해제 후 2.939초에 재연결, 재연결 직후 전체 목록 복구와 대체 조회 중단 확인. 운영자 화면 간 이동 시 연결 요청 한 개. 로그아웃과 만료 후 Caddy 스트림 종료는 각각 1.964초 및 1.702초였다.
- FAIL → PASS · 첫 브라우저 실행에서 Windows 제어 실행기의 경로 구분자 비교가 재시작을 거절했다. 비교 경로를 정규화하고 새 테스트 DB에서 전체 시나리오를 재실행했다.
- PASS · 예시 메뉴 등록, 설정 저장, 모바일·현장 주문, 취소, 두 수단 기록, 실제 PAID 이후 손님 폴링 종료, 마감 이후 신규 주문 409, 처리 중 주문과 확인 전 미결제의 종료 차단, 폐회 후 읽기 전용 기록 확인. Chrome 다운로드에서 UTF-8 BOM, 파일명, 주문 4행을 확인했고 pytest에서 DB 원본과 필드별 대조 및 수식 주입 방어를 검증했다.
- PASS · 테스트 백엔드 컨테이너 재생성 및 SSE 재접속·재조회 검증은 12.117초. 전후 주문 번호·회차·재고·조리·결제 상태·수단·금액과 이력 응답이 동일했다. 주문 4건 총 10,700원, PAID 2건 5,700원(카드 2,500원·계좌이체 3,200원), 미결제 2,500원, 취소 2,500원.
- PASS · 8086 별도 SQLite의 기존 M1~M3 Chrome 회귀. 화면 가시성 전환은 브라우저 이벤트로 재현했다. Phase 4에서 실제 결제 기록에 따른 PAID 조회 종료도 추가 검증했다.
- PASS · Windows 실행기의 개발 Compose 및 운영 override 검사, Caddy HTTP·HTTPS 구성 검증, Docker 이미지 빌드와 tsc·Vite 성공. 기존 Starlette TestClient와 React Router 빌드 경고는 남아 있다. 실제 Caddy 502와 Uvicorn 로그에 주문 URL 토큰·쿠키 값 미포함, 이미지·Git의 DB·백업·비밀 파일 제외 확인.
- PASS · 기본 localhost Compose 갱신 후 기존 개발 DB 경로·건수·revision 0002 유지. 두 서비스 healthy, /admin, /admin/history, /admin/settings, /api/health, /api/ready HTTP 200. 화면 캡처 3장을 저장소 밖에 저장하고 별도 테스트 컨테이너를 종료했다.
- NOT_RUN · 실제 AWS·공개 HTTPS 인증서·DLM 정책, 결제 연동, Excel GUI 검증, Phase 5 백업·복원과 T11~T12 정식 인수.

## 2026-12-15 · 개발 v1.3 및 배포 v1.5 동기화

사용자가 교체한 양쪽 명세 원문을 보존했다. Phase 5는 토스 모바일 선결제, Phase 6은 백업·복구·보안·배포 스크립트, Phase 7은 AWS 배포다. Phase 5 계약은 개발 명세 15장을 우선한다. API_SPEC의 기존 Phase 4 실구현 계약을 대조했고 구현 커밋에서 선결제 API를 갱신한다. .env.example에는 공개 설정 기본값과 빈 키 자리표시자만 추가했다.

로컬 .env의 테스트 키 쌍은 확인되지 않았으며 라이브 키는 발견되지 않았다. 키 값은 출력하지 않았다. 실제 키가 필요한 M6~M8은 NOT_RUN이다. AWS 상태 조회 및 변경은 수행하지 않았다.
