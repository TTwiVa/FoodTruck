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
