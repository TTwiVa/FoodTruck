# FoodTruck 작업 규칙

## 모든 Phase의 시작

1. 저장소 루트에서 `git status`, `git remote -v`, `git branch --show-current`를 실행한다. origin이 https://github.com/TTwiVa/FoodTruck.git 이고 main인지 확인한다. 기존 변경을 보존한다.
2. 이 파일과 docs/FOODTRUCK_DEVELOPMENT_PLAN.md, docs/FOODTRUCK_AWS_DEPLOYMENT.md 전문 및 docs/DEV_LOG.md를 읽는다. 요청된 Phase만 수행하며 이전 단계의 종료 조건을 확인한다.
3. 개발 명세 §8의 API와 §11의 경로·환경변수, 배포 명세 §7의 서비스명을 유지한다. 충돌이나 변경 필요 시 근거와 영향을 기록하고 보고한다. 임의로 계약이나 스택을 바꾸지 않는다.

## 구현과 데이터

- 호환되는 안정 버전과 잠금 파일을 함께 커밋한다. 운영 대상은 AMD64(t3.micro, Ubuntu 26.04 LTS)이며 ARM64 호환을 유지한다. Dockerfile과 Compose에서 아키텍처를 고정하지 않는다. SQLite 연결·PRAGMA·쓰기 트랜잭션은 app/db에 둔다.
- 개발 명세 v1.3을 적용한다. SQLite WAL과 N개 메뉴를 사용한다. PostgreSQL·RDS 전환 금지.
- 손님은 Page Visibility API로 보이는 동안 주문 5초·메뉴 15초마다 조회한다. 복귀 즉시 조회하고 PAID/CANCELLED에서 주문 조회를 끝낸다. 오류 시 5→10→30초로 늘린다.
- 단일 worker에서 커밋 후 운영자 SSE 변경 신호만 발행한다. 수신 시 300ms 병합 후 REST 재조회, 연결·재연결 시 전체 갱신, 10초 이상 단절 시 복구까지 5초 폴링한다.
- 주문 소유권은 128비트 이상 난수 public_id URL로만 확인한다. PIN·claim·고객 세션·손님 결제 수단 선택·demo/manual은 제외한다. Phase 5의 모바일 선결제와 현장 결제 기록은 개발 명세 15장을 따른다.
- 배포 명세 v1.5에 따라 EC2를 24시간 가동하고 암호화한 EBS gp3 16GiB를 사용하며 종료 시 삭제를 방지한다. 자동 할당 공인 IPv4와 도메인 A 레코드를 사용하고 Stop/Start 후 IP가 바뀌면 DNS를 수동 갱신한다.
- 운영 DB와 SQLite online backup은 저장소 밖 EBS에 둔다. SQLite 백업은 매일 04:10 KST에 생성해 14일 보관하고 DLM 스냅샷은 매일 04:40 KST에 시작하도록 예약해 최근 7개를 보존한다. 관리자 화면 CSV는 월 1회 별도 보관한다.
- Elastic IP, S3 업로드, EC2 인스턴스 역할, 서버 AWS CLI는 사용하지 않는다. DLM 서비스 역할은 스냅샷 정책에 사용한다.
- 운영 DB·백업·TLS는 저장소 밖 호스트 디렉터리에 둔다. 테스트는 독립된 임시 SQLite 파일을 쓴다. 운영 seed, 데이터 삭제, 볼륨 삭제, 무차별 정리를 금지한다.
- 실제 AWS 작업, 유료 연결, DNS 변경, 운영 초기화·복원은 별도 승인 후에만 수행한다. Phase 5의 토스 검증은 테스트 키만 사용한다. 실제 결제와 카드정보 수집은 이번 개발 검증 범위에서 제외한다.
- 환경 파일, 키, 계좌, 전체 public_id, 세션, DB와 내보내기 파일을 코드·로그·Git·이미지에 넣지 않는다. 루트 .env.example은 가짜 값만 허용한다. 서비스별 빌드 컨텍스트와 COPY 대상을 제한한다. 새 파일 형식은 제외 규칙과 함께 검증한다.

## 모든 Phase의 종료 및 GitHub 관리

1. README와 개발 명세 §12~13의 Phase 0~7에 해당하는 T01~T20 및 M1~M8를 실행하고 변경 내용을 검토한다. docs/DEV_LOG.md에 변경 파일, 명령, PASS/FAIL/NOT_RUN, 원인·해결·남은 위험을 기록한다.
2. `git diff --check`와 `git status --short`를 확인한다. 해당 Phase 파일만 경로별로 git add 한다. 일괄 추가와 강제 추가를 금지한다.
3. `git diff --cached --check`, `git diff --cached --name-status`, `git diff --cached`로 신규 파일까지 검토한다. 비밀정보·운영 데이터와 무관한 변경이 없는지 확인한다. 실패, 필수 검증 누락 또는 미완료 상태에서는 Push하지 않는다.
4. 변경 목적이 드러나는 메시지로 커밋한다. 최초에는 `git push -u origin main`, 이후에는 `git push origin main`을 실행한다. 강제 Push 금지. 실패하면 원인을 확인하고 원격 이력을 보존한다. 인증·권한 문제는 필요한 사용자 조치를 안내한다.
5. 로컬 HEAD와 원격 main 해시, 작업 트리를 확인한다. 커밋 메시지·해시, Push 결과, 테스트와 다음 작업을 보고한다.
