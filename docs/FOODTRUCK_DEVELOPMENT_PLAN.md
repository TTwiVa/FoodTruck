# 푸드트럭 주문·결제 관리 웹서비스 — 개발 명세 v1.0

- 작성일: 2026-12-15
- 대상: Codex (구현 에이전트)
- 배포 명세: `FOODTRUCK_AWS_DEPLOYMENT.md`
- 목표: 푸드트럭 한 대의 현장/모바일 주문, 재고, 조리, 결제 확인, 영업 이력을 하나의 저비용 웹서비스로 관리한다.
- 본 문서는 구현 계약이다. 실제 메뉴·가격·계좌·도메인 등 미확정 데이터는 운영 설정으로 분리한다.

## 1. Codex 작업 지침

1. 먼저 현재 저장소와 기존 `AGENTS.md`를 읽는다. 빈 저장소면 본 문서의 구조로 초기화한다. 기존 구현이 있다면 무조건 덮어쓰지 않는다.
2. Phase 순서대로 구현한다. 각 Phase의 테스트와 종료 조건을 통과한 후 다음 단계로 진행한다. 실패한 검증은 실패로 기록하고 원인을 해결한다.
3. 개발과 배포 문서의 API, 환경변수, 경로, Docker 서비스 이름을 일치시킨다. 변경이 필요하면 근거와 영향 범위를 `docs/DEV_LOG.md`에 남긴다.
4. 실제 AWS 리소스 생성, 결제 연동, 유료 서비스 연결, 운영 DB 초기화, 비밀정보 업로드는 사용자 승인 없이 하지 않는다. 개발용 데이터와 운영 데이터를 분리한다.
5. 의존성은 구현 시점의 호환 가능한 안정 버전을 선택하고 잠금 파일/버전 정보를 커밋한다. ARM64와 AMD64에서 동작해야 한다. 무관한 기능 및 대규모 리팩터링을 추가하지 않는다.
6. 각 단계 종료 시 변경 파일, 실행 명령, 테스트 결과(통과/실패/미실행 구분), 남은 작업을 보고한다. 마지막에는 전체 통합 테스트와 재시작 검증을 실시한다.

## 2. 범위 및 운영 가정

| 구분 | MVP 계약 |
|---|---|
| 매장 | 푸드트럭 1대, 관리자 계정 1개, 동시에 열린 영업 회차 최대 1개 |
| 메뉴 | 양꼬치 관련 5종, 메뉴명·가격·판매 단위·재고는 설정 가능 |
| 주문 | 현장 및 모바일 웹, 동일한 주문 서비스와 번호 체계 |
| 상태 | 접수 → 조리중 → 완료(음식 준비 완료), 예외 취소 |
| 결제 | 준비 완료 후 계좌이체/카드 선택, 운영자 확인, 실제 PG/은행 API 미연동 |
| 기록 | 영업 회차·일자별 모든 주문과 최종 조리/결제 상태 보존 |
| 손님 접근 | QR 또는 웹 주소, 회원가입 없음, 모바일 반응형 |
| 실시간 | SSE 이벤트 푸시, 주기적 HTTP 폴링 금지 |
| 저장 | SQLite 파일, Docker 호스트 EBS 경로 바인드 마운트 |
| 제외 | 실제 온라인 결제, 카드정보 입력, 고객 개인정보 수집, 푸시 알림(PWA/OS), 다중 매장, Redis/RDS, AI, 쿠폰, 자동 환불 |

초기 메뉴 데이터는 개발 환경에만 예시 5종을 넣는다(기본/매운/마라/소금/특제 양꼬치 등). 운영 가격과 초기 재고를 임의 확정하지 않는다. 운영에서는 5종의 이름/가격/판매 단위를 명시적으로 설정해야 영업 시작 가능. 재고는 메뉴 판매 단위별로 독립 관리하며 공용 원재료 재고 연동은 제외한다. 금액은 정수 원(KRW)으로 저장한다.

## 3. 아키텍처 및 기술 스택

```mermaid
flowchart TD
  C[손님 모바일 웹] --> F[frontend: Caddy + React 정적 빌드]
  A[운영자 웹] --> F
  F -->|REST / SSE 같은 Origin| B[backend: FastAPI 단일 worker]
  B --> D[(SQLite /data/orders.db)]
  B --> E[프로세스 내부 SSE 이벤트 허브]
  D --- H[호스트 EBS /var/lib/foodtruck/db]
  E -->|변경 이벤트| F
```

- Frontend: React, TypeScript, Vite, React Router, CSS 또는 Tailwind. 정적 빌드 결과를 Caddy에서 제공한다. Caddy는 기존 Nginx 후보 대신 자동 HTTPS 및 설정 단순화를 위해 선택한 기본안이다.
- Backend: Python 3.12 계열, FastAPI, Uvicorn, SQLAlchemy 2 계열, Alembic, Pydantic. Uvicorn worker 1개 고정(메모리 SSE 허브 공유를 위한 조건). SQLite 이외 별도 DB 서비스 없음.
- Docker Compose: `frontend`, `backend` 두 개의 장기 실행 서비스. 마이그레이션/백업 등은 backend 이미지를 이용하는 일회성 명령. 백엔드 8000은 내부 네트워크에서만 접근.
- 데이터: SQLite WAL, 외래키 제약, 명시적 쓰기 트랜잭션, 영속 파일. DB가 유일한 진실 원천이고 이벤트 허브는 데이터 저장소가 아니다.
- 테스트: pytest, 실제 임시 파일 SQLite, Vitest(필요한 UI 로직), Playwright(모바일/관리자/SSE 통합).
- 운영 경로: `/opt/foodtruck`(코드), `/var/lib/foodtruck/db`(DB), `/var/lib/foodtruck/backups`(백업), `/var/lib/foodtruck/caddy`(TLS).

## 4. 화면 및 사용자 흐름

### 4.1 손님 화면

| 경로 | 화면 | 필수 동작 |
|---|---|---|
| `/` | 메뉴·주문 | 5종 메뉴, 가격, 판매 단위, 남은 수량, +/- 수량, 품절 비활성, 합계, 주문 접수 버튼, 영업 상태 |
| `/lookup` | 주문 조회 | 현재 또는 최근 영업 회차의 주문 번호 입력; 과거는 날짜/회차 선택; 최소 상태 표시 |
| `/orders/:publicId` | 주문 현황 | 주문 번호, 접수/조리중/완료 단계, 연결 상태, 결제 진입 조건 |
| `/orders/:publicId/payment` | 결제 | 주문 소유 확인, 주문 금액, 계좌이체/카드 선택, 선택 확정, 운영자 확인 대기, 결제 완료 |

모바일 주문: 메뉴 선택 → 주문 접수 → 서버 확정 번호 및 조회 코드 표시 → 주문 현황으로 이동 → SSE로 자동 갱신 → 준비 완료 시 결제 버튼 활성화 → 결제 수단 선택 → 현장 결제/운영자 확인 대기 → 결제 완료. 화면 갱신 또는 네트워크 재연결 시 새 주문이 생성되지 않는다.

현장 주문도 번호와 조회 코드(PIN)를 발급한다. 운영자가 이를 손님에게 안내하며 손님은 QR을 통해 번호를 조회할 수 있다. 조회 코드 없이도 최소 조리 상태를 볼 수 있으나 상세 주문 금액 및 결제 변경은 코드 또는 주문 소유 세션이 필요하다. 번호/PIN을 영수증 프린터로 인쇄하는 기능은 제외한다.

화면 요구: 모바일 너비 360px부터 가로 스크롤 없이 작동, 44px 이상의 주요 터치 영역, 색상 이외 텍스트로 상태 구분. 주문 중 버튼 비활성, 성공 시 주문 번호 크게 표시. 연결 끊김/품절/재고 부족/영업 종료/잘못된 번호 안내. 결제 완료 또는 취소 시 종료 상태 표시. 자동 결제 페이지 이동 대신 사용자에게 진입 버튼을 제공한다.

### 4.2 운영자 화면

| 경로 | 화면 | 필수 동작 |
|---|---|---|
| `/admin/login` | 관리자 로그인 | 비밀번호 인증, 로그아웃 |
| `/admin` | 통합 주문 대기열 | 접수 번호 오름차순, 현장/모바일 구분, 메뉴·수량·금액·접수 시간·상태·결제 상태, 신규 주문 SSE 표시 |
| `/admin/new-order` | 현장 주문 | 메뉴 수량 선택, 번호 및 조회 코드 표시 |
| `/admin/inventory` | 메뉴/재고 | 5종 이름·가격·판매 단위, 영업 중 재고 조정, 수동 품절/해제 |
| `/admin/business` | 영업 관리 | 초기 재고 입력, 영업 시작, 모바일만 일시 중단, 주문 마감, 종료 |
| `/admin/history` | 주문 이력 | 일자/영업 회차 선택, 모든 주문과 최종 조리·결제 상태, 합계 및 CSV 다운로드 |

대기열은 경로별로 분리하지 않고 하나의 순서로 표시한다. 기본 화면은 미처리 주문(접수/조리중/완료·미결제) 중심으로 표시하되 완료·결제 및 취소도 필터로 조회 가능. 상태 버튼은 큰 크기로 제공한다. 새 주문 알림 소리는 브라우저 제약으로 운영자의 사용자 제스처 이후 활성화하는 선택 기능이다. 알림 실패가 주문 누락으로 이어져서는 안 된다.

## 5. 상태 모델 및 운영 규칙

### 5.1 조리 상태 (order.status)

```text
RECEIVED(접수) -> COOKING(조리중) -> COMPLETED(완료/음식 준비 완료)
    |                  |                    |
    +------------------+--------------------+--> CANCELLED(취소, 운영자만)
```

- `COMPLETED`는 음식 준비 완료이지 결제 완료를 의미하지 않는다.
- 운영자만 순방향 변경. 중복 동일 상태 요청은 부작용 없이 응답. 역방향/단계 건너뛰기는 409. 버전 충돌도 409 및 최신 조회.
- 취소는 미결제 주문만 허용. `RECEIVED` 취소는 해당 회차 재고 복구, `COOKING`/`COMPLETED` 취소는 자동 복구하지 않음(필요하면 별도 재고 조정). 사유 필수, 중복 복구 금지. 결제 확인 이후 취소/환불은 MVP 밖.
- 접수/조리 시작/완료/취소 시각을 UTC로 기록하고 화면은 KST로 표시한다.

### 5.2 결제 상태 (order.payment_status)

| 값 | 의미 |
|---|---|
| `UNPAID` | 미결제(수단 미선택) |
| `PENDING` | 계좌이체 또는 카드 선택, 운영자 확인 대기 |
| `PAID` | 운영자가 결제 확인함 |
| `VOID` | 주문 취소에 따른 결제 무효 |

```text
RECEIVED / COOKING: UNPAID, 결제 불가
COMPLETED: UNPAID -> PENDING -> PAID
                        ^ 수단 변경 가능(확인 전)
CANCELLED: VOID
```

- `payment_method`: `BANK_TRANSFER`, `CARD` 또는 null. 결제 수단 선택 및 변경은 음식 준비 완료 이후, 미확인 상태에서만 허용. 운영자도 손님 대신 수단을 선택할 수 있다(현장 결제 지원).
- 손님이 계좌이체를 선택하면 운영자가 등록한 은행명/계좌/예금주와 확정 금액을 표시한다. 미설정 시 계좌를 지어내지 말고 현장에서 운영자에게 문의하도록 표시. 카드 선택 시 현장 카드 단말기로 결제할 것을 안내한다. 두 화면 모두 결제 진행 요청/확인 대기 UI를 구현한다.
- 실제 은행 송금, 카드 승인, 결제창/PG 호출은 구현하지 않는다. 카드번호, CVC, 유효기간 입력 또는 저장 금지. 데모에서는 실제 결제가 발생하지 않는다고 명확히 표시한다.
- 운영자는 현장 단말기 승인 또는 계좌 입금을 확인한 뒤 `결제 확인` 버튼을 누른다. 확인 전에는 결제 성공 메시지를 표시하지 않는다. 손님 API로 `PAID`를 설정할 수 없다. 운영자 확인은 중복 처리되지 않으며 수단·금액·확인 시각을 기록한다. `PENDING` 상태의 수단 변경과 확인은 같은 버전 검사를 사용한다.
- 운영 설정 `PAYMENT_MODE=demo|manual`: demo는 모든 화면과 기록에서 모의 확인임을 표시, manual은 운영자가 외부 결제를 실제로 확인하는 모드(자동 검증 없음). 기존 주문의 확인 모드를 기록에 보존한다. 기본은 demo. 운영자 확인 금액 통계는 demo와 manual 구분, 자동 정산/실매출 보증 아님.
- 결제 `PAID`/`VOID` 후 수단 변경 금지. 주문 총액은 결제 과정에서 변경하지 않는다.

### 5.3 영업 회차

`OPEN -> CLOSING -> CLOSED`. `OPEN`에서만 신규 주문 가능; 모바일 일시 중단은 현장 주문에는 영향을 주지 않는다. `CLOSING`에서는 기존 조리·결제·취소 및 조회 가능. `CLOSED`는 기록 읽기 전용.

- 새 영업 회차 시작 시 운영자가 5종 초기 재고 입력. 같은 날짜에 여러 회차 가능, 동시에 활성 회차(OPEN/CLOSING)는 하나.
- 주문 번호는 회차마다 001부터 증가(999 이후에도 자릿수 제한 없이 증가). 조회는 회차+번호를 사용하여 중복 방지. 최근 회차 자동 선택 시 다른 회차로 바꾸는 UI 제공.
- 마감/주문 생성은 동일 쓰기 트랜잭션 정책으로 경쟁 상태를 방지한다.
- 종료는 접수/조리중 주문이 없을 때만 허용한다. 준비 완료·미결제 주문이 남아 있으면 목록과 경고를 표시하고 별도 확인을 거쳐 종료 가능. 종료 당시 결제 미확인 기록을 유지하며 임의로 PAID 처리하지 않는다. 과거 주문 변경/정산 조정은 MVP에서 제외(종료 전 확인하도록 UI 강조).
- 재시작해도 회차, 다음 번호, 재고, 주문 상태를 초기화하지 않는다. 날짜가 자정을 넘겨도 기존 회차는 유지한다.

## 6. DB 스키마 계약

아래는 최소 논리 스키마이며 정확한 SQL/ORM 타입, 인덱스는 마이그레이션으로 구현한다. ID는 내부 PK, 시간은 UTC ISO 8601 또는 일관된 UTC timestamp, money는 정수, enum/check 제약 적용.

| 테이블 | 주요 컬럼 및 제약 |
|---|---|
| `menus` | id PK, name, unit_label, price >= 0, active, display_order, version |
| `business_sessions` | id PK, business_date(KST), status, mobile_enabled, next_order_number >= 1, opened_at, closing_at, closed_at, version; 활성 회차 최대 1개 partial unique index |
| `menu_inventory` | session_id FK, menu_id FK, initial_quantity >= 0, remaining_quantity >= 0, manual_sold_out, version, updated_at; PK(session_id,menu_id) |
| `orders` | id PK, public_id UNIQUE(암호학적 난수), session_id FK, order_number, source(WALK_IN/MOBILE), status, payment_status, payment_method nullable, payment_mode_at_confirmation nullable, total_price >= 0, lookup_code_hash, version, created_at, cooking_at, completed_at, cancelled_at, cancel_reason, payment_selected_at, paid_at, paid_by nullable; UNIQUE(session_id,order_number) |
| `order_items` | id PK, order_id FK, menu_id FK, menu_name, unit_label, quantity > 0, unit_price >= 0; UNIQUE(order_id,menu_id) |
| `idempotency_keys` | scope, key, request_hash, order_id FK, created_at; UNIQUE(scope,key). 중복 응답의 영속 재현(필요 시 보호된 응답/소유 세션 정보 보관) |
| `order_events` | id PK, order_id FK, actor_type, actor_id nullable, action, before_state, after_state, created_at, metadata; 상태/결제 변경 감사 기록(민감정보 금지) |
| `admins` / `admin_sessions` | 관리자 비밀번호 해시, 세션 토큰 해시, 만료·폐기 시간 |
| `customer_sessions` | 주문 ID FK, 세션 토큰 해시, 만료·폐기 시간(주문별 소유 권한) |
| `inventory_adjustments` | session_id FK, menu_id FK, delta, reason, actor_id, created_at |
| `shop_settings` | 계좌 안내, 기타 운영 설정(비밀 토큰 저장 금지) |

인덱스: orders(session_id,order_number), orders(session_id,status), order_items(order_id), events(order_id,id). PK/FK/UNIQUE와 체크 제약은 DB에도 선언. 조회 코드 재발급이나 운영자 초기화는 명시적 관리 명령으로만 수행. 기존 주문의 이름/단가/판매 단위 스냅샷을 보관하여 메뉴 변경으로 과거 기록이 바뀌지 않게 한다.

## 7. 주문 트랜잭션과 동시성

1. 요청 유효성: 메뉴 ID, 정수 수량(양수 및 서버 상한), 중복 메뉴 병합 또는 거절(한 정책으로 고정), 요청 크기 제한. 가격/금액/상태는 클라이언트가 결정하지 않는다.
2. DB 쓰기 `BEGIN IMMEDIATE`를 읽기 검증 전에 실제 실행(SQLAlchemy implicit transaction과 충돌하지 않도록 통합 테스트). 동일 idempotency key의 재시도는 영업 종료 여부보다 먼저 기존 결과를 확인한다. 다른 payload에 같은 키 사용 시 409. 클라이언트는 응답 유실 시 같은 키를 유지한다.
3. 활성 회차와 주문 가능 여부 검사. 메뉴별 수동 품절/재고 확인. 여러 품목 중 하나라도 부족하면 주문 전체 롤백.
4. 재고 조건부 UPDATE(`remaining_quantity >= requested`, 수동 품절 아님)와 변경 행 수 검사. 회차 번호 카운터 증가, 주문·상세·이벤트·idempotency 기록을 같은 트랜잭션에 저장.
5. COMMIT 후에만 SSE 변경 이벤트 전송. 오류 시 ROLLBACK 후 명확한 오류 응답. 네트워크 대기 또는 SSE 전송 동안 DB 락을 보유하지 않는다.
6. 상태/결제/재고 변경도 `BEGIN IMMEDIATE` 및 version 기반 조건부 UPDATE로 처리. 조회·결제 확인·취소가 경쟁해도 이중 처리 금지.

SQLite 운영 설정: `PRAGMA journal_mode=WAL`(초기화 시 확인), `foreign_keys=ON`, `busy_timeout=5000`, `synchronous=FULL`(연결별 적절히 적용). SQLITE_BUSY 시 제한된 대기 후 503/재시도 안내, 무한 재시도 금지. 운영 DB는 로컬 EBS 파일시스템에 둔다. 쓰기 트랜잭션을 짧게 유지하고 연결/세션을 요청 단위로 해제한다. 테스트는 `:memory:`가 아닌 임시 파일에 독립 연결을 사용한다. 백엔드가 동기 SQLite를 사용하면 스레드풀에서 DB 작업을 수행하여 SSE 이벤트 루프를 막지 않는다.

## 8. REST API 계약

Base: `/api`, JSON, same-origin. FastAPI OpenAPI와 프론트 타입을 동기화한다. 아래 경로의 `{id}`는 내부 주문 ID(관리자), `{publicId}`는 난수 공개 ID(손님)이다.

| Method / Path | 권한 | 계약 |
|---|---|---|
| GET `/api/health` | 공개 | liveness, 민감정보 없음 |
| GET `/api/ready` | 공개 | DB 읽기/스키마 확인, 오류 시 503 |
| GET `/api/business/status` | 공개 | 회차 ID/일자/영업 상태/모바일 허용 |
| GET `/api/menus` | 공개 | 판매 가능한 5종 및 남은 수량/품절, current session/version |
| POST `/api/orders` | 공개 제한 | 모바일 주문, Idempotency-Key 필수, 확정 번호·조회 코드 및 소유 세션 |
| POST `/api/orders/lookup` | 공개 제한 | 회차/주문 번호로 최소 상태 및 public_id 조회 |
| GET `/api/orders/{publicId}/status` | 공개 제한 | 번호, 조리 상태, 회차, version; 상세 금액·개인/결제 정보 제외 |
| POST `/api/orders/{publicId}/claim` | 공개 제한 | 조회 코드 검증, 주문 소유 세션 발급 |
| GET `/api/orders/{publicId}/detail` | 주문 소유자 | 메뉴·금액·조리/결제 상태·결제 안내 |
| PUT `/api/orders/{publicId}/payment-method` | 주문 소유자 | method + expected_version, 완료 이후만 허용 |
| GET `/api/events/menus` | 공개 | 메뉴/영업 SSE |
| GET `/api/orders/{publicId}/events` | 공개 제한 | 조리 상태 SSE; 소유자 인증된 경우 자기 주문 결제 상태도 전달, 권한 없으면 최소 상태만 |
| POST `/api/admin/login` / POST `/api/admin/logout` | 인증 | 세션 쿠키 발급/폐기 |
| GET `/api/admin/me` | 관리자 | 세션 검사 |
| GET / POST `/api/admin/orders` | 관리자 | 통합 목록 / 현장 주문(동일 idempotency 계약) |
| PATCH `/api/admin/orders/{id}/status` | 관리자 | status + expected_version |
| POST `/api/admin/orders/{id}/cancel` | 관리자 | reason + expected_version |
| PUT `/api/admin/orders/{id}/payment-method` | 관리자 | 손님 대신 수단 선택 |
| POST `/api/admin/orders/{id}/confirm-payment` | 관리자 | expected_version, 운영자 확인 동작, 저장된 총액·수단 검증 |
| PATCH `/api/admin/menus/{id}` | 관리자 | 이름·가격·단위 설정, version 검사 |
| PATCH `/api/admin/inventory/{menuId}` | 관리자 | 회차 재고 조정/수동 품절, 사유, version 검사 |
| POST `/api/admin/business/open` | 관리자 | 5종 초기 재고, 현재 활성 회차 없음 검증 |
| PATCH `/api/admin/business/mobile` | 관리자 | 모바일 주문만 중단/재개 |
| POST `/api/admin/business/close-orders` | 관리자 | 신규 주문 마감 |
| POST `/api/admin/business/close` | 관리자 | 종료 조건 및 미결제 명시 확인 |
| GET `/api/admin/history` | 관리자 | date/session_id 필터, 페이지네이션 |
| GET `/api/admin/history.csv` | 관리자 | UTF-8 BOM CSV, 수식 주입 방지 |
| GET/PATCH `/api/admin/settings` | 관리자 | 계좌 안내 설정 |
| GET `/api/admin/events` | 관리자 | 통합 주문/영업/재고 SSE |

예시 주문 요청: `POST /api/orders`, 헤더 `Idempotency-Key: <UUID>`, body `{"session_id":1,"items":[{"menu_id":1,"quantity":2}]}`. 성공 201(재시도 시 같은 주문 반환). 오류 형식 `{"error":{"code":"OUT_OF_STOCK","message":"재고가 부족합니다"}}`. 401 인증, 403 권한, 404 없음, 409 재고/상태/회차/version 충돌, 422 입력 오류, 429 제한, 503 DB 일시 사용 불가. 실패를 성공으로 포장하지 않는다.

## 9. SSE 구현 계약 (폴링 대체)

### 9.1 이벤트 흐름

- 고객 메뉴 SSE: 메뉴 재고/품절/영업 상태 업데이트. 관리자 SSE: 현장/모바일 신규 주문, 상태/결제/재고 변경. 고객 주문 SSE: 해당 주문에 대한 변경만 전달한다.
- 이벤트는 DB COMMIT 이후 발생한다. `EventSource`는 브라우저에서 동일 origin GET 연결, 서버는 `text/event-stream`, `Cache-Control: no-cache, no-store`를 반환. Caddy의 streaming 응답을 버퍼링하지 않도록 구성한다.
- SSE 허브는 단일 worker 이벤트 루프에서 관리. 동기 DB 작업이 끝나면 async route가 publish. 구독별 bounded queue(예: 변경 신호 1개, 병합 가능), 느린 연결로 전체 요청이 막히지 않게 한다. 구독 해제/브라우저 종료 시 자원 정리.
- 최초 연결/재연결마다 **구독 먼저 등록 → DB 최신 스냅샷 조회 → snapshot 전송 → 대기 중 변경 신호 처리**. 이벤트 유실/재시작/연결 경계 경쟁 시에도 DB 상태로 복구한다. 장기 DB 트랜잭션을 SSE 스트림에 유지하지 않는다.
- 변경 신호는 데이터 자체가 아닌 최신 스냅샷 갱신 트리거로 사용해 커밋/발행 순서 뒤바뀜에도 과거 상태를 덮어쓰지 않는다. 주문 version과 동일 스트림 세대 검사, 새 연결 이전 콜백 무효화. 이벤트 처리 실패 시 연결을 종료하여 재연결 스냅샷으로 복구. 프로세스 장애의 경우 새 연결에서 최신 상태를 수신한다.
- 서버는 15~25초마다 SSE comment heartbeat(`: heartbeat\n\n`)만 전송한다. 주문 상태를 주기적으로 조회하지 않는다. 브라우저의 자동 재연결 사용, `retry: 3000` 기본. 연결 끊김 배너와 마지막 갱신 시각 표시. `visibilitychange`로 화면 복귀 시 필요하면 SSE 재연결 및 단발 조회. 화면 전환/언마운트 시 close. 완료+결제 확인 또는 취소는 해당 손님 스트림 종료 가능(재방문은 최신 스냅샷 조회).
- 관리자 세션 및 고객 권한 만료/로그아웃 시 스트림도 무효화. 권한 검증을 연결 시작 및 이벤트 발행 시 적용하고 만료 시 종료. 공개 스트림에는 다른 주문/결제 정보 노출 금지. 고객이 claim 후에는 기존 스트림을 닫고 소유권으로 재연결.
- SSE 이벤트 예시: `event: snapshot` + `data: {"status":"COMPLETED","version":3,...}`. 이벤트 payload는 구독 권한에 따라 제한한다. 모든 고객에게 전체 주문 목록을 방송하지 않는다.
- SSE는 열려 있는 웹 화면의 실시간 갱신이다. 닫힌 앱이나 백그라운드 브라우저에 OS 푸시를 보장하지 않는다. 별도 Web Push는 범위 밖.

### 9.2 검증

손님 A, 손님 B, 운영자 브라우저를 동시에 열고 A의 조리 상태를 변경하면 A만 자신의 주문 이벤트를 수신한다. 운영자에게는 모바일 주문이 즉시 추가되고 다른 손님 메뉴의 재고가 갱신된다. 네트워크 차단 후 조리/결제 변경, 서버 재시작 후 재연결에서도 최신 스냅샷과 일치해야 한다. 정상 연결/소규모 로컬 환경에서 상태 변경 반영 목표 2초 이내(실측). 고정 주기의 fetch/XHR polling이 없는지 네트워크 로그로 확인한다.

## 10. 보안 및 운영 안전성

- 관리자 로그인: Argon2id 등 검증된 해시, 난수 세션, 서버측 만료/폐기, HttpOnly + SameSite + 운영 HTTPS Secure 쿠키. 초기 관리자 생성은 CLI 입력으로 하고 기본 비밀번호 금지. 운영 환경에서 HTTPS 미설정 시 공개 사용 금지.
- 고객 주문 소유권: 주문 번호만으로 결제 금액/수단 변경 불가. 난수 공개 ID와 별도 조회 코드(최소 6자리 암호학적 난수; 해시/서버 pepper, 조회/claim 실패 제한), 주문별 소유 세션. 모바일 주문은 자동 claim, 현장 손님은 코드 입력. 조회 코드는 공개 로그/URL/CSV에 남기지 않는다. 중복 주문 응답에 필요한 코드 재현은 별도 서버 키로 암호화 저장하거나 동일 요청 소유권 기반의 재발급 정책을 문서화하고 테스트한다. 원문 DB 저장 금지.
- 쿠키 인증 변경 API는 Origin 검증 및 CSRF 방어. same-origin만 허용. 운영 CORS wildcard 금지. 공개 조회 응답은 개인정보/메뉴 내역/금액 제외. 관리자 조회/이벤트는 인증 필수.
- 공개 주문·조회·claim·SSE에 요청/연결 제한, 주문 최대 수량 및 전체 요청 크기 제한. 초기 제한값은 env로 조정 가능하게 하고 공유 모바일망을 고려한다. 관리자 모바일 주문 중단 스위치 제공. 결제 전 선조리 서비스이므로 장난 주문 위험은 완전히 제거할 수 없음.
- 가격/총액 위조, 역할 위조, 상태 건너뛰기, 타인 주문 결제, 중복 취소 등은 서버에서 차단. SQL 바인딩, HTML escaping, 안전한 CSV 처리.
- 운영 계좌 설정 외 고객 이름, 전화번호, 카드정보, 주민번호 등 수집 금지. 로그에 비밀번호/토큰/조회 코드/계좌번호 전체를 기록하지 않는다.

## 11. 저장소 구조 및 환경변수

```text
foodtruck-order/
├── AGENTS.md
├── README.md
├── .env.example
├── .gitignore
├── compose.yaml
├── frontend/
│   ├── Dockerfile
│   ├── Caddyfile
│   ├── package.json / package-lock.json
│   └── src/ (pages, components, hooks, api, types)
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini / migrations/
│   ├── app/ (api, models, schemas, services, core, database, main, cli)
│   └── tests/
├── scripts/ (deploy.sh, backup.sh, restore.sh)
├── tests/e2e/
└── docs/ (FOODTRUCK_DEVELOPMENT_PLAN.md, FOODTRUCK_AWS_DEPLOYMENT.md, DEV_LOG.md, API_SPEC.md)
```

공통 env: `APP_ENV=development|production`, `PUBLIC_HOST`(로컬 `http://localhost`, 운영 DNS 이름), `PUBLIC_BASE_URL`, `DB_DIR`(호스트 DB 디렉터리), `BACKUP_DIR`, `CADDY_DIR`, `DATABASE_PATH=/data/orders.db`, `APP_SECRET`(충분한 난수), `PAYMENT_MODE=demo|manual`, `TZ=Asia/Seoul`, `ACME_EMAIL`(운영 TLS). 운영자 비밀번호는 CLI로 입력; 이미지/환경 예제에 평문 저장 금지. 운영 secrets는 로컬 .env(0600), Git 제외. 모든 브라우저 API 주소는 상대 경로 `/api`를 사용한다. `PUBLIC_BASE_URL`은 QR에만 사용한다. 도메인 또는 IP를 빌드 코드에 하드코딩하지 않는다.

개발 기본 host는 로컬 전용; 운영 배포 시 APP_ENV/HTTPS, APP_SECRET, DB_DIR 존재, 스키마 검증 실패는 fail closed. `backend`는 `/data` 쓰기 권한을 가진 비root UID 10001로 실행한다. `frontend` 빌드는 multi-stage, 런타임에 Node 개발 서버를 사용하지 않는다. 이미지/컨테이너 내부에 영속 DB 저장 금지.

## 12. Phase별 구현 및 종료 게이트

| Phase | 작업 | 종료 조건 |
|---|---|---|
| 0 | 저장소 점검, 문서 배치, AGENTS/README, 의존성 및 구조 | 계획·스택·API 계약 일치, 기존 변경 보존 |
| 1 | Compose, Dockerfiles, Caddy 로컬 설정, FastAPI/React 기본, SQLite/Alembic | 로컬 compose up, health/ready, 마이그레이션 성공, 영속 경로 확인 |
| 2 | 관리자 인증, 메뉴 5종, 영업/재고, 주문 생성/번호/중복 처리 | 백엔드 단위 및 실제 SQLite 동시성 테스트 통과 |
| 3 | 손님·운영자 UI, 상태 전이, 취소, 조회 코드·주문 소유 세션 | 두 경로 주문 및 조회 E2E 성공 |
| 4 | SSE 허브, 세 화면 구독, 재연결/heartbeat/권한 | A/B 분리, 재고·주문 갱신, 재시작/단절 테스트 통과 |
| 5 | 결제 화면, 운영자 확인, 영업 종료/기록/CSV | 준비 전 결제 불가, 두 결제 수단, 이중 확인 방지, 종료 기록 검증 |
| 6 | 통합 검수/보안, 백업·복구 CLI, 배포용 설정 및 문서 일치 | 모든 필수 테스트, 빌드, ARM64 호환 확인 또는 명시적 미검증 보고 |
| 7 | 별도 배포 문서에 따라 AWS 배포 지원 | 사용자 승인 이후만 리소스 생성, 실제 외부 접속·재시작 검증 |

## 13. 필수 테스트 및 인수 기준

| ID | 테스트 | 성공 조건 |
|---|---|---|
| T01 | 메뉴/품절 | 5종 표시, 수량 0/수동 품절 모두 UI 및 API에서 차단 |
| T02 | 현장+모바일 주문 | 동일 회차 번호 유일, 한 대기열에 오름차순 |
| T03 | 동시 마지막 재고 | 독립 연결로 2건 동시 요청, 하나만 성공, 음수 재고 없음 |
| T04 | 복수 품목 실패 | 하나 부족 시 모든 재고/번호/주문 변경 롤백 |
| T05 | 중복/응답 유실 | 동일 키/동일 요청은 원 주문 반환, 다른 payload 충돌, 마감 이후 재시도에도 중복 없음 |
| T06 | 상태 전이 | 정방향만 가능, stale version 거절, 취소 재고 복구 1회 |
| T07 | 회차/마감 경쟁 | 회차 중복 불가, 마감 이후 새 주문 차단, 동일 날짜 회차 구분 |
| T08 | SSE 주문 | 관리자 신규 주문 및 손님 상태 즉시 갱신, 다른 주문 데이터 미노출 |
| T09 | SSE 재고 | 주문/취소/수동 변경 후 다른 고객 메뉴 갱신 |
| T10 | SSE 복구 | 초기 연결 경계 경쟁, 네트워크 끊김, 프로세스 재시작 후 최신 DB 상태 확인, 폴링 없음 |
| T11 | 결제 전제 | 준비 전/취소 후 선택 불가, 완료 후만 카드/이체 선택 가능 |
| T12 | 결제 확인 | 수단 선택은 PENDING, 관리자만 PAID, 경쟁 변경·중복 확인 차단, 실제 결제 없음 명시 |
| T13 | 주문 소유권 | 번호만으로 결제 변경 및 상세 조회 불가, PIN 제한, 관리자 세션·CSRF 검증 |
| T14 | 종료 기록 | 조리중 종료 차단, 미결제 경고, 주문별 조리/결제 상태·과거 가격·CSV 보존 |
| T15 | 영속성 | compose down/up, backend 재생성, 동일 DB 번호·재고·결제 복원 |
| T16 | 백업 복구 | WAL 중 online backup, 무결성 검사, 별도 테스트 경로에서 복원/조회 |
| T17 | 모바일 UI | 360px 이상, 수량/주문/조회/결제 전 과정, 연결 오류 표시 |
| T18 | 배포 보안 | 외부 HTTPS, 8000 직접 접속 불가, 운영 secrets 미포함, 실제 휴대폰 LTE/5G 검증 |

부하 테스트 초기 목표(사용자 규모 미확정이므로 가정): 손님 SSE 30개 + 관리자 2개 연결, 동시 주문 10건에서 누락·중복·음수 재고 없음, SSE 정상 연결 시 상태 반영 2초 이내 목표. 측정 환경/RAM/CPU/오류율/지연을 기록한다. 목표 미달 시 병목을 수정하고 인스턴스 증설은 마지막에 검토한다.

## 14. Codex 시작 프롬프트

> 현재 저장소의 AGENTS.md와 `docs/FOODTRUCK_DEVELOPMENT_PLAN.md`, `docs/FOODTRUCK_AWS_DEPLOYMENT.md`를 모두 읽어라. 개발 명세를 기준으로 Phase 0부터 구현하라. 먼저 저장소 현황을 확인하고 기존 변경을 보존하라. 각 Phase별 코드 구현, 테스트, DEV_LOG 기록, 완료 게이트 검증을 순서대로 수행하라. 핵심 기능은 현장/모바일 통합 주문, SQLite 원자적 재고·번호 처리, SSE 푸시, 준비 완료 후 계좌이체/카드 선택 및 운영자 결제 확인, 영업 이력, Docker Compose이다. 실제 결제와 AWS 리소스 생성은 하지 마라. 실제 메뉴·계좌·도메인은 설정값으로 남겨라. 실패/미실행 테스트를 숨기지 말고 최종 실행 명령, 검증 결과, 남은 운영 설정을 보고하라.

## 15. 공식 기술 참고

- MDN SSE: https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events
- SQLite transactions: https://www.sqlite.org/lang_transaction.html
- SQLite WAL: https://www.sqlite.org/wal.html
- Docker Compose: https://docs.docker.com/reference/compose-file/services/
- Caddy reverse proxy: https://caddyserver.com/docs/caddyfile/directives/reverse_proxy
