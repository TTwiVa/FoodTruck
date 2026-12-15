# FoodTruck

푸드트럭 한 대의 현장·모바일 주문을 하나의 대기열로 관리한다.

- v1.1만 적용한다. SQLite WAL과 N개 메뉴를 사용한다. PostgreSQL·RDS 전환 금지.
- 손님은 Page Visibility API로 보이는 동안 주문 5초·메뉴 15초마다 조회한다. 복귀 즉시 조회하고 PAID/CANCELLED에서 주문 조회를 끝낸다. 오류 시 5→10→30초로 늘린다.
- 단일 worker에서 커밋 후 운영자 SSE 변경 신호만 발행한다. 수신 시 300ms 병합 후 REST 재조회, 연결·재연결 시 전체 갱신, 10초 이상 단절 시 복구까지 5초 폴링한다.
- 주문 소유권은 128비트 이상 난수 public_id URL로만 확인한다. PIN·claim·고객 세션·손님 결제 수단 선택·demo/manual은 제외한다. 준비 완료 후 운영자만 카드 또는 계좌이체 사실을 기록한다.
- 승인 후 배포 계획은 24시간 EC2, EBS, Elastic IP, 매일 S3 자동 백업이다.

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
    app/{api,models,schemas,services,core,db}/
    app/main.py  app/cli.py
  scripts/{deploy.sh,backup.sh,restore.sh}

  docs/{FOODTRUCK_DEVELOPMENT_PLAN.md,FOODTRUCK_AWS_DEPLOYMENT.md,DEV_LOG.md}
```

- frontend는 React, TypeScript, React Router와 Vite로 빌드한다. Caddy가 정적 파일 및 동일 출처 /api REST·SSE 요청을 처리한다. PUBLIC_BASE_URL은 QR 생성과 Origin 검증용이다.
- backend는 Python 3.12, FastAPI, Uvicorn 1 worker, SQLAlchemy 2, Alembic, Pydantic을 쓴다. 8000은 내부 전용이다. API 기준은 개발 명세 §8이며 구현 시 OpenAPI·프론트 타입을 함께 검증한다.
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
| 2 | 관리자 인증, 메뉴 CRUD, 회차·재고, 통합 주문 번호와 멱등성. T01~T07로 동시성·롤백·취소·마감 검증 |
| 3 | 손님 주문·조회 및 운영자 대기열·현장 주문·상태 전이. T08~T09, M1~M3으로 권한·모바일·연결 복구 확인 |
| 4 | 운영자 SSE, 결제 기록, 종료·이력·CSV·설정. T10, M4로 결제 제약과 재연결 확인 |
| 5 | 백업·복구 CLI와 보안·ARM64 빌드. T11~T12로 영속성·복원 확인 |
| 6 | 승인 후 AWS 배포, HTTPS·재부팅·S3 자동 백업 검증, M5 실제 휴대폰 및 §13.3 부하 확인 |
