# FoodTruck

푸드트럭 한 대의 현장·모바일 주문을 하나의 대기열로 관리한다. 조리 완료 후 손님이 이체 또는 카드를 선택하고 운영자가 확인한다. 기본 모드는 demo이며 실제 결제 API는 사용하지 않는다.

**Phase 0**에서 구조와 검증 기준을 확정했다. 실행 가능한 앱과 Compose 설정은 Phase 1에서 추가한다.

[개발 명세](docs/FOODTRUCK_DEVELOPMENT_PLAN.md) · [배포 명세](docs/FOODTRUCK_AWS_DEPLOYMENT.md) · [작업 규칙](AGENTS.md) · [검토 및 개발 기록](docs/DEV_LOG.md)

## 디렉터리와 의존성

아래는 단계별로 채울 구조다. 현재 두 서비스 폴더에는 빌드 입력 제한 규칙만 있다.

```text
FoodTruck/
  AGENTS.md  README.md  .gitignore  .dockerignore
  .env.example  compose.yaml
  frontend/
    .dockerignore  Dockerfile  Caddyfile  package.json  package-lock.json
    src/{pages,components,hooks,api,types}/
  backend/
    .dockerignore  Dockerfile  requirements.txt  alembic.ini
    migrations/  tests/
    app/{api,models,schemas,services,core,database}/
    app/main.py  app/cli.py
  scripts/{deploy.sh,backup.sh,restore.sh}
  tests/e2e/
  docs/{FOODTRUCK_DEVELOPMENT_PLAN.md,FOODTRUCK_AWS_DEPLOYMENT.md,DEV_LOG.md,API_SPEC.md}
```

- frontend는 React, TypeScript, React Router와 Vite로 빌드한다. Caddy가 정적 파일 및 동일 출처 /api REST·SSE 요청을 처리한다. PUBLIC_BASE_URL은 QR용이다.
- backend는 Python 3.12, FastAPI, Uvicorn 1 worker, SQLAlchemy 2, Alembic, Pydantic을 쓴다. 8000은 내부 전용이다. API 기준은 개발 명세 §8이며 구현 시 OpenAPI·프론트 타입·API_SPEC.md를 함께 검증한다.
- Phase 1에서 양쪽 아키텍처의 호환성을 확인하고 Python 버전 고정 목록과 npm 잠금 파일을 추가한다. 장기 서비스는 위 두 개뿐이다.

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
| 2 | 인증·메뉴·회차·주문 API를 pytest 및 임시 파일 독립 연결로 검증. T01~05·07의 서버 조건, 마지막 재고 1건 성공, 전체 롤백, 마감 후 재시도 중복 0건 |
| 3 | 손님·관리자 화면과 PIN 소유권 구현. Vitest와 Playwright로 T01·02·06·13의 주문·조회·취소·접근 제한, 360px 화면 확인 |
| 4 | T08~10. 손님 A/B와 관리자 간 정보 분리, 재고 갱신, 프록시 heartbeat, 단절·재시작 복구, 폴링 없음, 로컬 반영 2초 이내 목표 실측 |
| 5 | T11~14·17. 준비 후 두 수단 선택, 관리자만 확인, 중복 차단, 미결제 종료 경고, 가격 스냅샷과 CSV, 모바일 전 과정 확인 |
| 6 | T01~17 전체 회귀 및 T18 로컬 항목. 컨테이너 교체, WAL 중 백업과 별도 복원, 배포 스크립트·보안·빌드 검사. ARM64 미검증 시 명시. SSE 손님 30·관리자 2와 동시 주문 10건의 오류·지연·자원 기록 |
| 7 | 별도 승인 후 배포 명세 §14 및 T18. HTTPS·휴대폰 QR·8000 차단, EC2 Stop/Start 후 DDNS·자동 기동·데이터 유지 확인 |
