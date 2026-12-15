# FoodTruck Phase 4 API

같은 Origin의 JSON API이며 기본 경로는 `/api`다. 개발 환경의 [Swagger UI](http://localhost/api/docs)와 [OpenAPI JSON](http://localhost/api/openapi.json)에서 요청 스키마를 확인할 수 있다.

## 공개

| 메서드와 경로 | 요청 및 응답 |
|---|---|
| GET /health | 200 `{"status":"ok"}` |
| GET /ready | 200 `{"status":"ready"}` 또는 DB·revision 검사 실패로 503 |
| GET /business/status | `session_id`, `business_date`(KST), `status`, `mobile_enabled`, `mobile_max_quantity`. 활성 회차가 없으면 ID와 날짜는 null, 상태는 CLOSED |
| GET /business/sessions | 현재 회차 우선, 최근 회차 포함 최대 10개. `items`에는 `session_id,business_date,status`만 포함 |
| GET /menus | `session_id`와 `items`. 활성 메뉴만 표시한다. 항목에 `id,name,unit_label,price,active,display_order,version,remaining_quantity,manual_sold_out,sold_out` 포함 |
| POST /orders | 주문 생성, 201. 아래 공통 주문 형식 사용 |
| GET /orders/{publicId} | `order_number,status,payment_status,total_price,version,items,payment_instructions`. 품목의 `menu_name,unit_label,unit_price,quantity`는 주문 시 스냅샷. 주문 없음 404 |
| POST /orders/lookup | `session_id,order_number` → `order_number,status`만 반환. 주문 없음 404 |

재고 행이 없으면 남은 재고와 수동 품절은 null, 품절 표시는 true다. 가격은 KRW 정수다. 상세 응답 및 오류에 Cache-Control: no-store를 적용한다. 준비 완료·미결제 주문에 등록된 계좌 정보 전체가 있으면 `payment_instructions`에 `bank_name,bank_account,account_holder`를 반환하고 그 외에는 null을 반환한다. 번호 조회에는 주문 URL, 금액, 결제 정보, 품목, 내부 ID가 포함되지 않는다.

## 관리자 인증

| 메서드와 경로 | 요청 및 응답 |
|---|---|
| POST /admin/login | `{"password":"…"}` → 200 `{"authenticated":true}`, 세션 쿠키 발급 |
| GET /admin/me | 200 `{"id":1,"authenticated":true}` |
| POST /admin/logout | 200 `{"authenticated":false}`, 세션 폐기와 쿠키 제거 |

로그인과 모든 관리자 쓰기 요청은 Origin이 PUBLIC_BASE_URL과 같아야 한다. Origin이 없으면 Referer의 origin을 검사한다. 업무 API와 me, logout은 유효한 관리자 쿠키 `foodtruck_admin`이 필요하다. 세션은 12시간이며 HttpOnly, SameSite=Lax, 운영 Secure를 적용한다. 로그아웃과 비밀번호 재설정은 서버의 기존 세션을 폐기한다. APP_SECRET을 바꾸면 기존 쿠키도 무효가 된다.

## 관리자 업무

| 메서드와 경로 | 요청 및 응답 |
|---|---|
| GET /admin/menus | 공개 목록 형태에 비활성 메뉴 및 `inventory_version` 포함 |
| POST /admin/menus | `name,unit_label,price` 필수, `active` 기본 true, `display_order` 기본 0. 201 메뉴 레코드 |
| PATCH /admin/menus/{id} | 수정할 메뉴 필드와 `expected_version`, 200 수정된 레코드 |
| PATCH /admin/inventory/{menuId} | `expected_version,reason`과 `delta` 또는 `manual_sold_out`. OPEN 회차에서만 적용하며 200 재고 레코드 |
| POST /admin/business/open | `{"inventory":[{"menu_id":1,"quantity":10}]}`. 모든 활성 메뉴를 한 번씩 지정. 201 영업 상태 |
| PATCH /admin/business/mobile | `{"mobile_enabled":false}`, 200 영업 상태 |
| POST /admin/business/close-orders | OPEN → CLOSING, 200 영업 상태 |
| POST /admin/business/close | CLOSING → CLOSED, 200 영업 상태. 접수·조리 중 주문이 있으면 409. 완료·미결제 주문이 있으면 `{"confirm_unpaid":true}` 필요. 선택 필드 `confirmed_unpaid_ids`가 현재 미결제 완료 주문과 다르면 409 |
| GET /admin/business/close-review | `session_id,pending_count,unpaid,unpaid_total`. 미결제 항목에는 내부 ID, 주문 번호, 금액 포함 |
| GET /admin/orders | 활성 회차의 `session_id` 및 `items`, 회차 내 주문 번호순. 선택 쿼리 `status`. 각 주문에 세부 품목 스냅샷 포함 |
| POST /admin/orders | 현장 주문, 201. 공통 주문 형식 사용 |
| PATCH /admin/orders/{id}/status | `status,expected_version`, 200 주문 상태 |
| POST /admin/orders/{id}/cancel | `reason,expected_version`, 200 주문 상태 |
| POST /admin/orders/{id}/payment | `method`(`CARD` 또는 `BANK_TRANSFER`), `expected_version`. 완료·미결제와 활성 회차 조건을 검사. 200 주문 상태 및 `payment_method,paid_at,paid_by,total_price` |
| GET /admin/settings | `bank_name,bank_account,account_holder,mobile_max_quantity` |
| PATCH /admin/settings | 부분 수정. 저장 결과는 계좌 세 항목이 모두 채워지거나 모두 비어야 한다. 모바일 한도는 1~10000의 정수 |
| GET /admin/history | 날짜·기간·회차 필터, 페이지별 주문과 조회 범위 전체 집계 |
| GET /admin/history.csv | 같은 필터의 모든 주문을 UTF-8 BOM CSV로 다운로드 |
| GET /admin/events | 관리자 쿠키로 인증, `text/event-stream`, `Cache-Control: no-cache` |

주문 상태 변경 응답은 `id,order_number,status,payment_status,version`이다. RECEIVED → COOKING → COMPLETED만 가능하다. 최신 version으로 같은 상태를 요청하면 변화 없이 성공한다. 미결제 주문 취소 시 VOID가 되며 RECEIVED에서만 재고를 복구한다. 회차가 종료되면 기존 주문도 읽기 전용이다.

## 실시간 변경과 결제

스트림은 `retry: 3000`을 먼저 보내고 `: heartbeat`를 20초마다 보낸다. `event: changed`의 데이터는 `{"kind":"orders"}`, `inventory`, `business` 중 한 종류의 신호다. 여러 종류는 구독자별 크기 1 큐에서 병합한 뒤 각각 한 프레임으로 전송한다. 커밋한 변경만 발행하며 클라이언트는 300ms 단위로 REST를 다시 조회한다. SSE 재연결 전까지는 단절 10초 후부터 5초 간격으로 조회한다. 연결 중 세션 유효성을 최대 2초 간격과 알림 직전에 검사한다.

결제 기록은 운영자가 확인한 결제 사실을 저장한다. 기존 주문의 정수 원화 총액을 사용하며 시각·운영자·수단·버전과 감사 이벤트를 같은 트랜잭션에 남긴다. 취소·조리 전·중복·이전 버전·종료된 회차의 결제 요청은 409다.

## 이력과 내보내기

`date=YYYY-MM-DD` 또는 `start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`를 지정할 수 있다. 기간의 양쪽 날짜가 포함되며 기준은 KST 영업일이다. 선택적인 `session_id`를 함께 사용하면 그 회차로 좁힌다. JSON의 `page`는 1부터 시작하며 `page_size`는 기본 25, 최대 100이다. 응답에는 `items,summary,sessions,page,page_size`가 있다. 같은 날짜의 여러 회차가 선택 범위에 포함되면 함께 집계한다.

- `order_count`와 `order_total`은 취소를 포함한 전체 주문 건수와 주문 당시 총액이다.
- `paid_count`와 `paid_total`은 취소를 제외한 PAID 주문이다. `card_total`과 `bank_transfer_total`은 해당 PAID 금액을 수단별로 나눈다.
- `unpaid_count`와 `unpaid_total`은 취소를 제외한 UNPAID 주문이다. VOID는 결제 완료와 미결제에 포함하지 않는다.
- `cancelled_count`와 `cancelled_total`은 CANCELLED 주문과 취소 전 주문 금액이다.

CSV는 페이지 파라미터를 무시하고 필터 전체를 주문당 한 행으로 내보낸다. 품목은 주문 당시 이름·단위·수량·단가를 기록하며 시각은 UTC다. 스프레드시트의 수식으로 실행될 수 있는 데이터에는 텍스트 접두어를 붙인다. 주문 URL, 인증 정보, 계좌 정보는 CSV에 포함되지 않는다.

## 주문 형식

`Idempotency-Key` 헤더에 1~128자의 영문, 숫자 또는 `._:-`를 전달한다. 요청은 `{"items":[{"menu_id":1,"quantity":2}]}`다. 수량은 양의 정수이며 중복 메뉴는 422다. 모바일 주문 한도는 DB 설정을 우선하고 기본은 전체 20개다. POST·PATCH 요청 본문 한도는 32KiB다.

201 응답에는 `public_id,order_number,session_id,status`가 포함된다. 같은 주문 채널에서 같은 키와 품목·수량을 재전송하면 마감 뒤에도 기존 주문 번호와 현재 상태를 반환한다. 같은 키의 품목·수량이 다르면 409다. `public_id` 전체를 공유하거나 로그에 남기지 않는다.

## 오류

오류는 `{"error":{"code":"OUT_OF_STOCK","message":"재고가 부족합니다."}}` 구조다. 401은 인증, 403은 출처, 404는 리소스, 409는 재고·상태·버전·멱등성, 413은 크기, 422는 입력, 429는 요청 제한, 503은 DB 또는 일시적 서버 제약이다. IP별 기본 제한은 로그인 5회/분, 모바일 주문 10회/분, 공개 읽기 120회/분, 번호 조회 30회/분이며 `RATE_LIMIT_LOGIN`, `RATE_LIMIT_ORDER`, `RATE_LIMIT_READ`, `RATE_LIMIT_LOOKUP`으로 조정한다.
