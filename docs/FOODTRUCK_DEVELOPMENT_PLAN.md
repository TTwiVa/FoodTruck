# 푸드트럭 주문·결제 관리 웹서비스 — 개발 명세 v1.2

- 작성일: 2026-12-15 (v1.2: 운영 서버 t3.micro / Ubuntu 26.04 x86_64 반영)
- 대상: Codex (구현 에이전트)
- 배포 명세: `FOODTRUCK_AWS_DEPLOYMENT.md` (v1.4)
- 목표: 개인이 운영하는 푸드트럭 한 대의 현장/모바일 주문, 재고, 조리 상태, 결제 기록, 영업 이력을 **혼자 만들고 혼자 운영할 수 있는 수준**의 단순한 웹서비스로 관리한다.
- 본 문서는 구현 계약이다. 실제 메뉴·가격·계좌·도메인 등 미확정 데이터는 운영 설정으로 분리한다.

## 0. v1.0 → v1.1 변경 요약

| 항목 | v1.0 | v1.1 |
|---|---|---|
| 손님 화면 갱신 | SSE 전면 적용, 폴링 금지 | **화면이 보일 때만 짧은 주기 HTTP 조회**(폴링). 최종 상태에서 중단 |
| 운영자 화면 갱신 | SSE | SSE 유지, "변경 신호 → 목록 재조회" 방식으로 단순화 + 끊김 시 폴링 대체 |
| 주문 소유권 | 공개 ID + 조회 코드(PIN) + claim + 고객 세션 | **추측 불가능한 주문 URL(public_id)만 사용**. PIN/claim/고객 세션 제거 |
| 결제 | 손님 수단 선택 → PENDING → 운영자 확인, demo/manual 모드 | **운영자가 "결제됨(카드/계좌이체)" 기록 한 번**. 손님 화면은 계좌 안내만. 모드 제거 |
| 메뉴 | 5종 고정 | **N개 메뉴** + 활성/비활성 (개발 예시 데이터만 5종) |
| 테스트 | T01~T18 + Playwright 전면 + 부하 테스트 | 핵심 자동 테스트 12개 + 수동 체크리스트 |
| 장난/노쇼 주문 | 위험 인정만 | **조리 시작 = 운영자 수락**, 주문당 수량 상한, 모바일 주문 중단 스위치 |
| DB | SQLite | SQLite 유지(1인 트럭 규모에서 PostgreSQL 대비 운영이 단순, 검토 후 확정). SQLite 전용 코드는 DB 모듈 한 곳에 모아 추후 교체 가능하게 |
| 운영 서버 (v1.2) | t4g.micro ARM64 | **t3.micro, Ubuntu 26.04 LTS, x86_64(amd64)**. ARM64 호환은 유지 |

## 1. Codex 작업 지침

1. 먼저 현재 저장소와 기존 `AGENTS.md`를 읽는다. 빈 저장소면 본 문서의 구조로 초기화한다. 기존 구현이 있다면 무조건 덮어쓰지 않는다.
2. Phase 순서대로 구현한다. 각 Phase의 종료 조건을 통과한 후 다음 단계로 진행한다. 실패한 검증은 실패로 기록한다.
3. 개발 문서와 배포 문서의 API, 환경변수, 경로, Docker 서비스 이름을 일치시킨다. 변경이 필요하면 근거를 `docs/DEV_LOG.md`에 남긴다.
4. 실제 AWS 리소스 생성, 결제 연동, 운영 DB 초기화, 비밀정보 업로드는 사용자 승인 없이 하지 않는다.
5. **본 문서에 없는 기능을 추가하지 않는다.** 판단이 필요하면 더 단순한 쪽을 선택하고 DEV_LOG에 기록한다. 의존성은 안정 버전으로 잠금 파일을 커밋한다. 운영 대상은 AMD64(x86_64)이며, ARM64에서도 동작하도록 플랫폼을 강제하지 않는다.
6. 각 Phase 종료 시 변경 파일, 실행 명령, 테스트 결과(통과/실패/미실행), 남은 작업을 보고한다.

## 2. 범위 및 운영 가정

| 구분 | MVP 계약 |
|---|---|
| 매장 | 푸드트럭 1대, 관리자 계정 1개, 동시에 열린 영업 회차 최대 1개 |
| 메뉴 | N개(초기 운영 예상 5종), 이름·가격·판매 단위·표시 순서·활성 여부 설정 가능 |
| 주문 | 현장(운영자 입력) 및 모바일 웹, 동일한 주문 서비스와 번호 체계 |
| 조리 상태 | 접수 → 조리중 → 완료(음식 준비 완료), 예외 취소 |
| 결제 | 현장에서 카드 단말기 또는 계좌이체로 받고 **운영자가 앱에 기록**. 실제 PG/은행 API 미연동 |
| 기록 | 영업 회차·일자별 모든 주문과 최종 조리/결제 상태 보존, CSV |
| 손님 접근 | QR 또는 웹 주소, 회원가입 없음, 모바일 반응형 |
| 실시간 | 운영자: SSE / 손님: 화면 표시 중에만 주기 조회 |
| 저장 | SQLite 파일, Docker 호스트 EBS 경로 바인드 마운트 |
| 제외 | 온라인 결제, 카드정보 입력, 고객 개인정보 수집, 조회 PIN, 손님 결제 수단 선택 흐름, 푸시 알림, 다중 매장, Redis/RDS, 쿠폰, 자동 환불 |

초기 메뉴 예시 데이터(기본/매운/마라/소금/특제 양꼬치 등 5종)는 **개발 환경에만** 넣는다. 운영 가격과 재고를 임의 확정하지 않는다. 운영에서는 활성 메뉴가 1개 이상이고 모든 활성 메뉴의 이름/가격/판매 단위가 설정되어야 영업 시작이 가능하다. 재고는 회차별·메뉴별로 독립 관리한다. 금액은 정수 원(KRW)으로 저장한다.

## 3. 아키텍처 및 기술 스택

```mermaid
flowchart TD
  C[손님 모바일 웹] -->|REST 주기 조회| F[frontend: Caddy + React 정적 빌드]
  A[운영자 태블릿] -->|REST + SSE| F
  F -->|같은 Origin /api| B[backend: FastAPI 단일 worker]
  B --> D[(SQLite /data/orders.db)]
  B --> E[프로세스 내부 변경 신호 허브 - 운영자용]
  D --- H[호스트 EBS /var/lib/foodtruck/db]
```

- Frontend: React, TypeScript, Vite, React Router, CSS(또는 Tailwind 중 하나). 정적 빌드 결과를 Caddy가 제공한다.
- Backend: Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2, Alembic, Pydantic. **Uvicorn worker 1개 고정**(운영자 SSE 허브 공유 조건).
- Docker Compose: `frontend`, `backend` 두 개의 장기 실행 서비스. 마이그레이션/백업은 backend 이미지의 일회성 명령. 백엔드 8000은 내부 네트워크에서만 접근.
- 데이터: SQLite WAL, 외래키 제약, 명시적 쓰기 트랜잭션. DB가 유일한 진실 원천이며 SSE 허브는 데이터를 저장하지 않는다. `BEGIN IMMEDIATE`·PRAGMA 등 SQLite 전용 코드는 `app/db` 모듈 한 곳에만 둔다.
- 운영 서버: AWS EC2 t3.micro(RAM 1GiB), Ubuntu 26.04 LTS, x86_64. 런타임 메모리(backend + Caddy)는 합계 400MiB 이하를 목표로 한다.
- 테스트: pytest(실제 임시 파일 SQLite), Playwright는 핵심 흐름 1~2개만(선택).
- 운영 경로: `/opt/foodtruck`(코드), `/var/lib/foodtruck/db`(DB), `/var/lib/foodtruck/backups`(백업), `/var/lib/foodtruck/caddy`(TLS).

## 4. 화면 및 사용자 흐름

### 4.1 손님 화면

| 경로 | 화면 | 필수 동작 |
|---|---|---|
| `/` | 메뉴·주문 | 활성 메뉴, 가격, 판매 단위, 남은 수량, +/- 수량, 품절 비활성, 합계, 주문 버튼, 영업 상태 |
| `/orders/:publicId` | 내 주문 | 주문 번호(크게), 메뉴·수량·금액, 접수/조리중/완료/취소 단계, 결제 상태, 완료 시 결제 안내 |
| `/lookup` | 번호 조회 | 현재(또는 최근) 회차 + 주문 번호 입력 → **조리 상태만** 표시 (현장 주문 손님용) |

모바일 주문 흐름: 메뉴 선택 → 주문 → 서버가 번호와 `public_id` 확정 → `/orders/:publicId`로 이동 → 화면이 보이는 동안 자동 갱신 → 음식 완료 시 "픽업하세요" + 결제 안내(계좌 정보와 금액, 카드는 현장 단말기) → 운영자가 결제 기록 → "결제 완료" 표시.

- `public_id`가 주문 소유 증명이다(URL을 아는 사람 = 주문자). 브라우저 `localStorage`에 최근 주문 `public_id` 목록을 저장해 "내 주문" 재방문 링크를 제공한다.
- 주문 화면에 "이 주소를 다른 사람과 공유하지 마세요" 안내를 표시한다.
- 현장 주문 손님은 운영자에게 번호를 안내받고 `/lookup`에서 조리 상태만 확인한다. 금액·결제는 현장에서 처리한다.
- **모바일 주문은 운영자가 "조리 시작"을 눌러야 조리가 시작된다**(= 수락). 접수 상태에서는 손님 화면에 "운영자 확인 대기"로 표시한다.

화면 요구: 360px 너비에서 가로 스크롤 없음, 주요 터치 영역 44px 이상, 상태를 색상 외 텍스트로도 구분. 주문 중 버튼 비활성. 품절/재고 부족/영업 종료/모바일 주문 중단/잘못된 번호/연결 오류 안내.

### 4.2 운영자 화면 (태블릿 기준)

| 경로 | 화면 | 필수 동작 |
|---|---|---|
| `/admin/login` | 로그인 | 비밀번호 인증, 로그아웃 |
| `/admin` | 통합 주문 대기열 | 번호 오름차순, 현장/모바일 표시, 메뉴·수량·금액·시간·조리 상태·결제 상태, 큰 상태 버튼(조리 시작/완료/결제 기록/취소), 신규 주문 강조 |
| `/admin/new-order` | 현장 주문 | 메뉴 수량 선택, 생성된 번호를 크게 표시 |
| `/admin/menus` | 메뉴·재고 | 메뉴 추가/수정/비활성, 가격·단위·순서, 회차 재고 조정, 수동 품절/해제 |
| `/admin/business` | 영업 관리 | 초기 재고 입력, 영업 시작, 모바일 주문 일시 중단/재개, 주문 마감, 종료 |
| `/admin/history` | 이력 | 일자/회차 선택, 모든 주문과 최종 상태, 합계(결제 수단별), CSV 다운로드 |
| `/admin/settings` | 설정 | 계좌 안내(은행/계좌/예금주), 모바일 주문당 최대 수량 |

대기열 기본 필터는 미처리(접수/조리중/완료·미결제). 완료·결제 및 취소도 필터로 조회 가능. 새 주문 알림음은 운영자가 한 번 탭해 활성화하는 선택 기능이며, 알림 실패가 주문 누락으로 이어지지 않게 목록 자체가 갱신되어야 한다. SSE 연결 상태(연결됨/재연결 중)를 화면 상단에 표시한다.

## 5. 상태 모델 및 운영 규칙

### 5.1 조리 상태 (`orders.status`)

```text
RECEIVED(접수) -> COOKING(조리중) -> COMPLETED(완료/음식 준비 완료)
    |                  |                    |
    +------------------+--------------------+--> CANCELLED(취소, 운영자만)
```

- `COMPLETED`는 음식 준비 완료이지 결제 완료가 아니다.
- 운영자만 순방향 변경. 같은 상태로의 중복 요청은 부작용 없이 성공 응답. 역방향/단계 건너뛰기는 409. `expected_version` 불일치도 409.
- 취소는 미결제 주문만, 사유 필수. `RECEIVED` 취소는 재고 자동 복구(1회만). `COOKING`/`COMPLETED` 취소는 자동 복구하지 않는다(필요하면 재고 수동 조정).
- 시각은 UTC로 저장하고 화면은 KST로 표시한다.

### 5.2 결제 상태 (`orders.payment_status`)

| 값 | 의미 |
|---|---|
| `UNPAID` | 미결제 |
| `PAID` | 운영자가 카드 단말기 승인 또는 계좌 입금을 확인하고 기록함 |
| `VOID` | 주문 취소로 결제 무효 |

- 결제 기록은 **운영자만**, `COMPLETED` 상태에서만 가능하다. 요청: `method`(`BANK_TRANSFER` | `CARD`) + `expected_version`. 저장: 수단, 금액(주문 총액 그대로), 기록 시각, 기록자.
- 이미 `PAID`/`VOID`인 주문에 다시 기록하면 409. 결제 기록 취소(되돌리기)는 MVP 밖이다. 잘못 눌렀을 때를 대비해 확인 대화상자를 띄운다.
- 손님 API로는 결제 상태를 바꿀 수 없다. 손님 화면은 `COMPLETED` 이후 계좌 안내(설정된 경우)와 금액을 보여 준다. 계좌 미설정 시 "현장에서 문의하세요"를 표시하고 계좌를 지어내지 않는다.
- 카드번호/CVC/유효기간 입력·저장 금지. 앱은 결제를 처리하지 않으며 정산을 보증하지 않는다(이력 화면에 "운영자 기록 기준" 표시).

### 5.3 영업 회차

`OPEN -> CLOSING -> CLOSED`.

- `OPEN`에서만 신규 주문 가능. 모바일 일시 중단은 현장 주문에 영향 없음. `CLOSING`에서는 기존 주문 처리·조회만 가능. `CLOSED`는 읽기 전용.
- 회차 시작 시 활성 메뉴의 초기 재고를 입력한다. 같은 날짜에 여러 회차 가능, 활성 회차(OPEN/CLOSING)는 최대 1개.
- 주문 번호는 회차마다 1부터 증가(화면은 `001` 형식, 999 초과 시 자릿수 확장). 조회는 회차+번호.
- 종료는 접수/조리중 주문이 없을 때만 허용. 완료·미결제 주문이 남아 있으면 목록과 경고를 보여 주고 별도 확인 후 종료. 미결제는 그대로 기록하며 임의로 PAID 처리하지 않는다.
- 재시작해도 회차·다음 번호·재고·주문 상태를 초기화하지 않는다. 자정이 지나도 기존 회차를 유지한다.

## 6. DB 스키마 계약

정확한 타입/인덱스는 Alembic 마이그레이션으로 구현한다. 시간은 UTC, 금액은 정수, enum은 CHECK 제약으로 DB에도 선언한다.

| 테이블 | 주요 컬럼 및 제약 |
|---|---|
| `menus` | id PK, name, unit_label, price >= 0, active, display_order, version |
| `business_sessions` | id PK, business_date(KST), status, mobile_enabled, next_order_number >= 1, opened_at, closing_at, closed_at, version; 활성 회차 1개 partial unique index |
| `menu_inventory` | PK(session_id, menu_id), initial_quantity >= 0, remaining_quantity >= 0, manual_sold_out, version, updated_at |
| `orders` | id PK, public_id UNIQUE(128bit 이상 암호학적 난수, URL-safe), session_id FK, order_number, source(WALK_IN/MOBILE), status, payment_status, payment_method nullable, total_price >= 0, version, created_at, cooking_at, completed_at, cancelled_at, cancel_reason, paid_at, paid_by; UNIQUE(session_id, order_number) |
| `order_items` | id PK, order_id FK, menu_id FK, menu_name·unit_label·unit_price 스냅샷, quantity > 0; UNIQUE(order_id, menu_id) |
| `idempotency_keys` | scope, key, request_hash, order_id FK, created_at; UNIQUE(scope, key). 재시도 응답은 order_id로 재구성 |
| `order_events` | id PK, order_id FK, actor_type, action, before_state, after_state, created_at (감사 기록, 민감정보 금지) |
| `inventory_adjustments` | session_id, menu_id, delta, reason, created_at |
| `admins` / `admin_sessions` | 비밀번호 해시, 세션 토큰 해시, 만료·폐기 시각 |
| `shop_settings` | 계좌 안내, 모바일 주문당 최대 수량 등(비밀 토큰 저장 금지) |

인덱스: orders(session_id, status), order_events(order_id, id). 주문 상세는 메뉴 스냅샷을 보관하여 메뉴 수정이 과거 기록을 바꾸지 않게 한다.

## 7. 주문 트랜잭션과 동시성

1. 요청 검증: 메뉴 ID, 양의 정수 수량, 주문당 최대 수량(설정값), 같은 메뉴 중복은 **거절(422)**로 고정, 요청 크기 제한. 가격/금액/상태는 클라이언트가 정하지 않는다.
2. `BEGIN IMMEDIATE`로 쓰기 트랜잭션을 연다(SQLAlchemy 암묵 트랜잭션과 충돌하지 않는지 통합 테스트). 같은 idempotency key가 있으면 **영업 상태 검사보다 먼저** 기존 주문을 반환한다. 같은 키 + 다른 payload는 409.
3. 활성 회차, 주문 가능 여부(OPEN, 모바일이면 mobile_enabled) 검사.
4. 메뉴별 조건부 UPDATE(`remaining_quantity >= 요청 수량 AND manual_sold_out = 0`)와 변경 행 수 검사. 하나라도 실패하면 전체 롤백(409 OUT_OF_STOCK).
5. 번호 카운터 증가, 주문·상세·이벤트·idempotency 기록을 같은 트랜잭션에 저장 → COMMIT → **COMMIT 이후에만** 운영자 SSE 변경 신호 발행.
6. 상태/결제/재고 변경도 `BEGIN IMMEDIATE` + `version` 조건부 UPDATE로 처리한다.

SQLite 설정: `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000`, `synchronous=FULL`. SQLITE_BUSY가 계속되면 503(재시도 안내), 무한 재시도 금지. 연결은 요청 단위로 해제한다. 동기 DB 작업은 스레드풀에서 실행해 이벤트 루프(SSE)를 막지 않는다. 테스트는 `:memory:`가 아닌 임시 파일 + 독립 연결을 사용한다.

## 8. REST API 계약

Base `/api`, JSON, same-origin. `{id}`는 내부 주문 ID(관리자용), `{publicId}`는 손님용 난수 ID.

| Method / Path | 권한 | 계약 |
|---|---|---|
| GET `/api/health` | 공개 | liveness |
| GET `/api/ready` | 공개 | DB 읽기 + 마이그레이션 revision 확인, 실패 시 503 |
| GET `/api/business/status` | 공개 | 회차 ID/일자/상태/모바일 허용 |
| GET `/api/menus` | 공개 | 활성 메뉴, 남은 수량/품절, 회차 ID |
| POST `/api/orders` | 공개(제한) | 모바일 주문. `Idempotency-Key` 필수. 201 `{public_id, order_number, session_id, status}` |
| GET `/api/orders/{publicId}` | public_id 소지자 | 번호, 메뉴·금액, 조리/결제 상태, version, (COMPLETED 이후) 결제 안내 |
| POST `/api/orders/lookup` | 공개(제한) | `{session_id, order_number}` → 번호·조리 상태만. **public_id·금액 미포함** |
| POST `/api/admin/login`, `/api/admin/logout` | - | 세션 쿠키 발급/폐기 |
| GET `/api/admin/me` | 관리자 | 세션 확인 |
| GET `/api/admin/orders` | 관리자 | 현재 회차 목록(필터) |
| POST `/api/admin/orders` | 관리자 | 현장 주문(동일 idempotency 계약) |
| PATCH `/api/admin/orders/{id}/status` | 관리자 | `status` + `expected_version` |
| POST `/api/admin/orders/{id}/cancel` | 관리자 | `reason` + `expected_version` |
| POST `/api/admin/orders/{id}/payment` | 관리자 | `method` + `expected_version`, COMPLETED·UNPAID만 |
| GET/POST/PATCH `/api/admin/menus[/{id}]` | 관리자 | 메뉴 목록/추가/수정(version 검사) |
| PATCH `/api/admin/inventory/{menuId}` | 관리자 | 재고 증감/수동 품절, 사유, version |
| POST `/api/admin/business/open` | 관리자 | 활성 메뉴 초기 재고, 활성 회차 없음 검증 |
| PATCH `/api/admin/business/mobile` | 관리자 | 모바일 주문 중단/재개 |
| POST `/api/admin/business/close-orders` | 관리자 | 신규 주문 마감(CLOSING) |
| POST `/api/admin/business/close` | 관리자 | 종료 조건 + 미결제 확인 플래그 |
| GET `/api/admin/history` | 관리자 | date/session_id 필터, 페이지네이션 |
| GET `/api/admin/history.csv` | 관리자 | UTF-8 BOM, 수식 주입 방지(`=`,`+`,`-`,`@` 접두 처리) |
| GET/PATCH `/api/admin/settings` | 관리자 | 계좌 안내, 주문당 최대 수량 |
| GET `/api/admin/events` | 관리자 | SSE 변경 신호 |

오류 형식: `{"error":{"code":"OUT_OF_STOCK","message":"재고가 부족합니다"}}`. 401 인증, 403 권한/Origin, 404 없음, 409 재고/상태/회차/version 충돌, 422 입력 오류, 429 요청 제한, 503 DB 일시 불가.

## 9. 실시간 갱신 계약

### 9.1 손님 화면: 화면 표시 중 주기 조회

- `/orders/:publicId`: 화면이 보이는 동안(`document.visibilityState === 'visible'`) **5초 간격**으로 `GET /api/orders/{publicId}`. 화면 복귀 시 즉시 1회 조회.
- 최종 상태(`PAID` 또는 `CANCELLED`)가 되면 조회를 중단한다.
- 오류 시 5초 → 10초 → 30초로 늘리고 "연결 확인 중" 배너와 마지막 갱신 시각을 표시한다.
- `/` 메뉴: 진입 시, 화면 복귀 시, 표시 중 **15초 간격**으로 `GET /api/menus`. 최종 판단은 주문 시 서버가 한다.
- 언마운트 시 타이머를 반드시 정리한다(중복 타이머 금지).

### 9.2 운영자 화면: SSE 변경 신호

- `GET /api/admin/events`: `text/event-stream`, `Cache-Control: no-cache`, 연결 시 `retry: 3000`.
- 이벤트는 데이터가 아니라 **신호**다: `event: changed` + `data: {"kind":"orders"|"inventory"|"business"}`. 클라이언트는 신호를 받으면 해당 목록을 REST로 다시 조회한다(짧은 debounce 300ms).
- 연결/재연결 직후 항상 전체 재조회한다. 20초마다 `: heartbeat` 주석 전송.
- 허브: 구독자별 크기 1 큐(신호 병합), 느린 구독자가 다른 요청을 막지 않음, 연결 종료 시 정리. COMMIT 이후 발행.
- SSE가 10초 이상 끊겨 있으면 재연결될 때까지 5초 간격 폴링으로 대체한다.
- 관리자 세션 만료/로그아웃 시 스트림을 종료한다.

### 9.3 검증

운영자 화면과 손님 화면 2개를 열고: 모바일 주문 → 운영자 목록에 2초 내 표시. 운영자 상태 변경 → 해당 손님 화면은 다음 조회 주기(≤5초) 내 반영, 다른 손님 화면에는 그 주문 정보가 없음. 백엔드 재시작 후 운영자 SSE 자동 재연결 및 목록 일치. 손님 화면을 백그라운드로 보내면 요청이 멈추는지 네트워크 탭으로 확인.

## 10. 보안 및 운영 안전성

- 관리자: Argon2id 해시, 난수 세션 토큰(DB에는 해시), 서버측 만료(예: 12시간)·폐기, `HttpOnly; SameSite=Lax; Secure(운영)` 쿠키. 초기 관리자는 CLI로 생성, 기본 비밀번호 금지. 로그인 실패 제한.
- 쿠키 인증 변경 요청은 `Origin`(없으면 `Referer`) 헤더가 `PUBLIC_BASE_URL`과 일치해야 한다(CSRF 방어). CORS 미허용.
- `public_id`는 `secrets.token_urlsafe(16)` 이상. 로그에 `public_id` 전체를 남기지 않는다(앞 4자만).
- 공개 엔드포인트 요청 제한(프로세스 내 IP별 토큰 버킷, env로 조정). 통신사 NAT를 고려해 넉넉하게 시작: 주문 POST 10회/분, lookup 30회/분, 주문/메뉴 GET 120회/분.
- 장난/노쇼 대응: 주문당 최대 수량, 조리 시작 = 운영자 수락, 접수 상태 취소 시 재고 복구, 모바일 주문 일시 중단 스위치. 결제 전 조리 구조라 위험을 완전히 없앨 수는 없다(운영자 판단).
- 가격·총액·상태 위조, 상태 건너뛰기, 손님의 결제 상태 변경, 중복 취소/결제 기록을 서버에서 차단. SQL 바인딩, HTML escaping.
- 고객 이름·전화번호·카드정보 수집 금지. 로그에 비밀번호/토큰/계좌번호 전체를 남기지 않는다.

## 11. 저장소 구조 및 환경변수

```text
foodtruck-order/
├── AGENTS.md
├── README.md
├── .env.example
├── .gitignore / .dockerignore
├── compose.yaml
├── frontend/
│   ├── Dockerfile
│   ├── Caddyfile
│   ├── package.json / package-lock.json
│   └── src/ (pages, components, hooks, api, types)
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt (버전 고정)
│   ├── alembic.ini / migrations/
│   ├── app/ (api, models, schemas, services, core, db, main.py, cli.py)
│   └── tests/
├── scripts/ (deploy.sh, backup.sh, restore.sh)
└── docs/ (FOODTRUCK_DEVELOPMENT_PLAN.md, FOODTRUCK_AWS_DEPLOYMENT.md, DEV_LOG.md)
```

환경변수(컨테이너용): `APP_ENV=development|production`, `PUBLIC_HOST`(개발 `http://localhost`, 운영 도메인), `PUBLIC_BASE_URL`, `ACME_EMAIL`, `DB_DIR`, `BACKUP_DIR`, `CADDY_DIR`, `DATABASE_PATH=/data/orders.db`, `APP_SECRET`(32바이트 이상 난수), `TZ=Asia/Seoul`, `RATE_LIMIT_*`(선택). 브라우저 API 주소는 상대 경로 `/api`만 사용한다. `PUBLIC_BASE_URL`은 QR 생성과 Origin 검증에만 사용한다. 도메인/IP를 코드에 하드코딩하지 않는다.

운영 모드(`APP_ENV=production`)에서 `PUBLIC_BASE_URL`이 https가 아니거나, `APP_SECRET`이 짧거나, DB 디렉터리가 없거나, 마이그레이션 revision이 head가 아니면 **시작 거부(fail closed)**. 빈 DB를 자동 생성·초기화하지 않는다(마이그레이션 명령으로만 생성). backend는 비root UID 10001로 실행. frontend는 multi-stage 빌드, 런타임에 Node 없음.

CLI 계약 (`python -m app.cli`):
- `create-admin` — 비밀번호 대화형 입력, 관리자가 이미 있으면 거절
- `reset-admin-password` — 대화형, 기존 세션 전부 폐기
- `backup --output /backups/<name>.db` — SQLite online backup API → 임시 파일 → `integrity_check`/`foreign_key_check` → 원자적 이름 변경, 권한 0600
- `check-db --path <path>` — 무결성·외래키·revision 출력, 실패 시 종료 코드 1

## 12. Phase별 구현 및 종료 게이트

| Phase | 작업 | 종료 조건 |
|---|---|---|
| 0 | 저장소 점검, 문서 배치, AGENTS/README, 구조 | 계획·API 계약 일치, 기존 변경 보존 |
| 1 | Compose, Dockerfiles, Caddy, FastAPI/React 기본, SQLite/Alembic, CLI 골격 | 로컬 `compose up`, health/ready, 마이그레이션, 영속 경로 확인 |
| 2 | 관리자 인증, 메뉴 CRUD, 영업/재고, 주문 생성·번호·idempotency | T01~T07 통과 |
| 3 | 손님 화면(메뉴/주문/내 주문/번호 조회, 주기 조회), 운영자 대기열·상태 전이·취소·현장 주문 | T08~T09 통과, 수동 체크 M1~M3 |
| 4 | 운영자 SSE, 결제 기록, 마감·종료, 이력/CSV, 설정 | T10 통과, 수동 체크 M4 |
| 5 | backup/check-db CLI, restore 절차, 보안 점검, 배포 문서와 일치, amd64 빌드 | T11~T12 통과, amd64 빌드 확인, ARM64 빌드는 가능하면 확인(또는 미검증 명시) |
| 6 | 배포 문서에 따른 AWS 배포 지원 | 사용자 승인 후에만 리소스 생성, 외부 접속·재시작 검증 |

## 13. 테스트 및 인수 기준

### 13.1 자동 테스트 (pytest, 필수)

| ID | 테스트 | 성공 조건 |
|---|---|---|
| T01 | 메뉴/품절 | 수량 0 또는 수동 품절 메뉴 주문 거절, 비활성 메뉴 미노출 |
| T02 | 번호 통합 | 현장+모바일 주문이 같은 회차에서 유일·연속 번호 |
| T03 | 동시 마지막 재고 | 독립 연결 2개 동시 주문 → 하나만 성공, 음수 재고 없음 |
| T04 | 복수 품목 롤백 | 하나 부족 시 재고·번호·주문 모두 변경 없음 |
| T05 | idempotency | 같은 키+같은 요청 = 같은 주문, 다른 payload = 409, 마감 이후 재시도도 기존 주문 반환 |
| T06 | 상태 전이 | 순방향만, stale version 409, RECEIVED 취소 재고 복구 정확히 1회 |
| T07 | 회차/마감 | 활성 회차 중복 불가, CLOSING 이후 신규 주문 거절, 조리중 주문 있으면 종료 거절 |
| T08 | 손님 접근 범위 | lookup 응답에 public_id/금액 없음, 존재하지 않는 public_id 404, 손님 API로 결제 변경 경로 없음 |
| T09 | 관리자 보안 | 미인증 401, Origin 불일치 403, 로그아웃 후 세션 무효 |
| T10 | 결제 기록 | COMPLETED 전 409, 중복 기록 409, 취소 주문 VOID, 수단·시각·금액 저장 |
| T11 | 영속성 | 백엔드 컨테이너 재생성 후 회차·번호·재고·결제 상태 동일 |
| T12 | 백업/복구 | WAL 사용 중 online backup, check-db 통과, 별도 경로에서 열어 주문 수 일치 |

### 13.2 수동 체크리스트 (결과를 DEV_LOG에 기록)

- M1. 360px 모바일 화면에서 메뉴 선택 → 주문 → 내 주문 화면까지 가로 스크롤 없음.
- M2. 손님 화면 백그라운드 전환 시 요청 중단, 복귀 시 즉시 갱신, 최종 상태에서 조회 중단.
- M3. 네트워크 차단 → 오류 배너 → 복구 후 자동 갱신. 주문 버튼 연타 시 주문 1건만 생성.
- M4. 운영자 화면에 모바일 주문이 2초 내 표시, 백엔드 재시작 후 SSE 자동 재연결.
- M5. (배포 후) 실제 휴대폰 LTE/5G로 QR 접속·주문·조회.

### 13.3 간단 부하 확인

손님 화면 30개 주기 조회 + 운영자 2개 SSE + 동시 주문 10건에서 누락·중복·음수 재고 없음, 오류율 0. 측정 환경과 CPU/RAM을 기록한다. 목표 미달 시 코드부터 개선하고 인스턴스 증설은 마지막에 검토한다.

## 14. Codex 시작 프롬프트

> 현재 저장소의 AGENTS.md와 `docs/FOODTRUCK_DEVELOPMENT_PLAN.md`(v1.2), `docs/FOODTRUCK_AWS_DEPLOYMENT.md`(v1.4)를 모두 읽어라. 운영 서버는 t3.micro(RAM 1GiB), Ubuntu 26.04 LTS, x86_64이다. 개발 명세를 기준으로 Phase 0부터 구현하라. 기존 변경을 보존하고, 문서에 없는 기능은 추가하지 마라. 핵심은 현장/모바일 통합 주문, SQLite 원자적 재고·번호 처리, idempotency, 운영자 SSE + 손님 화면 주기 조회, 운영자 결제 기록, 영업 이력/CSV, 백업 CLI, Docker Compose다. 손님 소유권은 public_id URL로만 처리하고 PIN/claim/손님 결제 수단 선택은 구현하지 마라. 실제 결제와 AWS 리소스 생성은 하지 마라. 각 Phase마다 테스트, DEV_LOG 기록, 종료 게이트를 확인하고 실패/미실행 항목을 숨기지 마라.

## 15. 공식 기술 참고

- MDN SSE: https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events
- MDN Page Visibility API: https://developer.mozilla.org/en-US/docs/Web/API/Page_Visibility_API
- SQLite transactions: https://www.sqlite.org/lang_transaction.html
- SQLite WAL: https://www.sqlite.org/wal.html
- SQLite online backup: https://www.sqlite.org/backup.html
- Docker Compose: https://docs.docker.com/reference/compose-file/services/
- Caddy reverse proxy: https://caddyserver.com/docs/caddyfile/directives/reverse_proxy
