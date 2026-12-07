# pytest-pqtls 0.7.0 적대적 검토

**2026년 12월 4일 · 제품 검토 및 release 결정**

toolkit은 통제된 테스트에서 NGINX의 우선 프로필과 필수 프로필을 구별하고 실제 요청에서 hybrid key exchange를 관찰할 수 있습니다. 감독되는 staging pilot에는 적합합니다. **runner 종료 코드나 fixture metrics를 유일한 프로덕션 release gate로 사용하는 것은 미룹니다.** 둘 다 측정 일부가 실패한 뒤 성공 신호를 낼 수 있습니다. 아래 다섯 발견은 명시된 조건에서 영향이 큽니다. 우선순위가 높은 해결책은 증거 처리와 프로세스 감독에 관한 것입니다. 암호 primitive 변경은 제안하지 않습니다.

이번 전달의 패키지는 검토된 release와 정확히 같습니다. SHA-256은 `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0`입니다. `jobs.py:85` 같은 참조는 다른 디렉터리가 표시되지 않는 한 해당 archive의 `src/pytest_pqtls/`를 가리킵니다. 기재된 해결책은 모두 제안 사항입니다.

## 검토 방법

새 GPT-6.2 Sol agent 네 명이 각각 extra-high reasoning으로 별도 과제를 받았습니다. 기술 검토자는 TLS, fixture, collector 및 증거를 조사했습니다. 두 번째 검토자는 retry, queue 및 runner 수명 주기, Prometheus, CI 및 packaging을 조사했습니다. 조사 담당 두 명은 공식 표준 및 구현 지침과 제품을 독립적으로 비교했습니다. 한 명은 IETF, IANA, NIST를, 다른 한 명은 NGINX, OpenSSL 및 운영 절차를 중점적으로 검토했습니다. lead는 release 경로, 원본 문서, archive digest 및 선택된 관측값을 확인하고 제공된 suite를 재실행한 뒤 수동 handshake matrix를 반복했습니다. 이는 재현 가능한 로컬 관측에 기반한 내부 소프트웨어 검토입니다.

**우선순위 기준.** 높음은 의미 있는 운영상 결과를 낳을 수 있는 false success, 안전하지 않은 파일 교체 또는 통제되지 않은 프로세스를 뜻합니다. 중간은 더 좁은 조건에서 증거 손실, 오해를 부르는 진단 또는 운영 실패를 뜻합니다. 낮음은 제한된 검증 또는 상태 보고 결함입니다. 우선순위는 정식 취약점 점수가 아니라 배포 영향을 설명합니다.

## 높은 우선순위 발견

### H1. 중단된 probe가 배포 gate를 통과할 수 있음

**관측.** 검증된 handshake가 완료되었습니다. probe가 결과를 내보낸 후 metrics snapshot을 쓰기 전에 SIGTERM을 받았습니다. Linux에서 자식 상태는 −15였고 snapshot은 없었지만 `pqtls-run trigger`는 0을 반환했습니다. lead도 독립적으로 같은 결과를 관찰했습니다. JSON의 협상 그룹은 실제였습니다. 전체 job 성공 상태가 잘못되었습니다. queued drain도 같은 종료 코드 집계를 사용합니다. 재현은 inline trigger를 사용했습니다. `jobs.py:111–125` 및 `runner.py:56, 79–83`을 참조합니다.

**운영자 조치.** 필수 검사에서는 promotion 전에 job 및 child 결과, 예상된 최신 artifact 및 그 ID를 검증합니다. signal 또는 필수 게시 누락은 거부합니다. **수정 기준.** 예상 밖 종료/signal을 종료 2의 구조화된 운영 오류로 정규화하고 원래 child 상태와 TLS 증거를 보존하며 inline 및 queued job 모두에서 동작을 검사합니다.

### H2. fixture가 실패한 handshake를 기록 중일 때 성공을 주장할 수 있음

**관측.** fixture가 검증된 hybrid 요청을 하나 받았습니다. 이후 TLS 1.2 시도가 거부되었습니다. helper가 오류를 쓰기 전에 즉시 assertion이 이전 snapshot을 읽을 수 있었습니다. 기술 검토자는 30회 반복 중 19번 false pass를 보았습니다. lead는 별도의 30회 중 22번을 확인했습니다. 이 수는 scheduling race를 입증하며 프로덕션 빈도로 일반화하면 안 됩니다. 기존 테스트 두 개는 assertion 전에 성공 요청을 더 보내 순차 helper와 동기화합니다. `_server.py:36–46`, `plugin.py:86–110`, `tests/test_fixture.py:52, 131`을 참조합니다.

**운영자 조치.** 의도적으로 거부를 유발하는 테스트에서는 거부된 client 결과를 직접 assertion하고 해당 증거를 보존합니다. **수정 기준.** 시작한 모든 작업에 대해 명시적인 barrier를 helper에 제공하고 일관된 snapshot을 반환합니다. 추가 요청이나 임의 대기 없이 거부 직후 즉시 assertion을 테스트합니다.

### H3. 손실된 xdist worker가 최신의 완전한 hybrid fixture snapshot을 만들 수 있음

**관측.** worker 하나가 정상 fixture 관측값을 보고했습니다. 이후 fixture 관련 테스트가 worker를 잃었습니다. pytest는 실패했지만 저장된 metrics는 hybrid 1, classical 0, inconclusive 0이었습니다. 제공된 Prometheus 규칙은 그 조합을 검증된 hybrid로 수락합니다. controller는 teardown report를 수집하고 count를 하나라도 받으면 종료 1도 수락합니다. `plugin.py:59–72` 및 `monitoring/pqtls.rules.yml:9–16` 참조.

**운영자 조치.** TLS snapshot이 최신이어도 worker 손실 보고를 불완전한 증거로 취급합니다. metrics와 함께 원래 pytest 결과를 요구합니다. **수정 기준.** 불완전한 fixture 관측과 worker 손실을 명시적으로 추적합니다. crash는 inconclusive 증거를 만들고, 완전한 TLS 관측을 포함하는 무관한 일반 테스트 실패와 구별되어야 합니다.

### H4. metrics 대상이 include된 NGINX 정책을 덮어쓸 수 있음

**관측.** 쓰기 권한이 있는 상태에서 metrics 대상이 임시 활성 정책 include를 가리킨 drift 검사가 0을 반환하고 include를 Prometheus 텍스트로 교체했습니다. 다음 NGINX 설정 검사는 실패했습니다. checker는 주 설정 및 기준선 경로를 보호하지만 마지막 atomic replace는 include 파일을 대상으로 할 수 있습니다. `drift.py:199–205, 224–229` 및 `metrics.py:63` 참조.

**운영자 조치.** checker에는 설정, 기준선 및 trust 입력의 읽기 권한만 부여합니다. 쓰기 권한은 별도 metrics 디렉터리에만 부여합니다. **수정 기준.** 측정 전에 설정 include와 명시적 입력을 포함해 대상을 제한하거나 검증합니다. 거부된 대상의 기존 byte가 보존되고 정상 metrics 디렉터리가 작동하는 테스트를 추가합니다.

### H5. fixture deadline이 TLS helper를 남겨 둘 수 있음

**관측.** 실제 fixture가 관리형 2초 deadline을 넘었습니다. runner는 `job_deadline`을 보고했지만 helper는 계속 로컬 연결을 받았습니다. deadline 처리는 직접 pytest 프로세스를 종료합니다. helper 정리는 보통 pytest 안에서 실행됩니다. 반복되면 listener, process 및 임시 파일이 남을 수 있습니다. `jobs.py:84–88`, `plugin.py:136, 157–164`, `_server.py:98` 참조.

**운영자 조치.** 관리형 fixture job 각각을 수명이 제한된 프로세스 scope 또는 container에서 실행하고 종료 때 전체 scope를 정리합니다. **수정 기준.** 지원 플랫폼에서 descendant를 감독하고 timeout 뒤 회수하며 helper process, open port 및 임시 credential이 없어졌는지 검증합니다.

## 추가 발견

| 우선순위 및 위치 | 증거와 결과 | 수정 및 회귀 기준 |
|---|---|---|
| 중간, 무감독 모니터링에서는 높을 수 있음 · `collector/src/follow.rs:22–30, 110–122` | rotation 중 교체 FIFO가 일반 파일 검사 전에 log open을 막았습니다. 일반 파일이 돌아온 뒤 신규 레코드 두 개가 집계되지 않았지만 source health는 1을 유지했습니다. | nonblocking open을 사용하고 열린 파일 유형을 검증하며 마지막 성공 poll 시각을 추적합니다. healthy file → FIFO → healthy file을 여러 poll에 걸쳐 테스트합니다. 수정 전까지 독립 log freshness를 모니터링합니다. |
| 중간 · `jobs.py:85–86`, `runner.py:79–80` | 완료된 테스트가 UTF-8이 아닌 byte 하나를 출력했습니다. worker의 strict decoding이 결과 저장 전에 실패했습니다. job은 실행 중 상태로 남아 복구가 효과를 반복할 수 있었습니다. | 정해진 decoding 정책으로 byte를 수집하고 적절한 경우 terminal job 오류를 저장합니다. binary 쓰기 테스트와 다음 queued job이 한 번씩 완료되어야 합니다. |
| 중간 · `runner.py:34–37`, `jobqueue.py:70–74` | route 삭제 후 보존 이벤트를 재생하자 duplicate 확인 대신 미설정 type 오류가 반환되었습니다. | 새 이벤트용 route를 확인하기 전에 envelope를 검증하고 transaction 안에서 보존된 ID/type을 조회합니다. route 변경과 type 충돌을 테스트합니다. |
| 중간 · `jobs.py:91–109`, `plugin.py:175–176` | helper 시작의 일시적 오류가 복구되었습니다. 기본 pytest capture에서는 관리 결과에 retry 진단이 없었으나 capture를 끈 동일 테스트에서는 드러났습니다. | pytest output capture와 무관하게 구조화된 진단을 보존합니다. 동일한 retry warning 및 verdict로 capture on/off를 테스트합니다. |
| 중간 · `monitoring/pqtls.rules.yml:9–30` | 마지막 hybrid 실행 24시간 10분 후 규칙이 high-severity regression을 보고했습니다. 반복 평가로 기록된 hybrid 상태가 더 최근처럼 보였습니다. 약속된 24시간 경계가 예상 경고를 밀어냈습니다. | 실제 검증 실행 완료 시각을 history query에 전달합니다. scrape가 계속되는 동안 24시간 직전과 직후를 테스트합니다. |
| 중간 · `drift.py:74, 94–101` | resolver가 첫 주소만 사용했습니다. 동작 중인 IPv4 전용 listener에서 첫 IPv6 응답은 pinned IPv4 검사가 일치해도 drift를 inconclusive로 만들었습니다. | 서로 다른 승인 주소를 평가하거나 도달 가능한 주소를 고르고 모든 offer에서 유지합니다. 검사하지 않은 경로를 기록하고 인증서 및 정책 실패를 표시합니다. |
| 낮음 · `probe.py:26, 63` | 매우 큰 유한 socket timeout이 검증을 통과한 뒤 포착되지 않은 overflow를 내고 JSON 없이 종료 1을 반환했습니다. 종료 1은 보통 classical TLS enforcement 결과입니다. | 연결 전에 플랫폼 지원 범위를 검증합니다. 너무 큰 값은 잘못된 입력으로 종료 2를 반환해야 합니다. |
| 낮음 · `ci/gitlab-pqtls.yml:16–24` | 입력이 잘못되고 snapshot도 없을 때 probe는 2, CI template은 1을 반환했습니다. pipeline은 실패했지만 reason code가 모호해졌습니다. | probe 오류를 보존하거나 게시 누락을 운영 실패로 명확히 분류합니다. artifact 누락 job을 테스트합니다. |

## 공식 지침과의 유효성

| 제품 주장 또는 전제 | 검토 결과 | 사용상 결과 |
|---|---|---|
| 대상은 표준화된 hybrid 그룹이다. | 부합. RFC 10024는 ECDHE/ML-KEM TLS 1.3 그룹 세 개를 정의합니다. collector가 인식하는 group ID는 IANA와 일치합니다. | probe, fixture 및 strict profile은 X25519MLKEM768을 중심으로 합니다. collector는 나머지 둘도 셉니다. 대시보드에서 구분을 유지합니다. [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| 우선 정책은 처음에 classical share를 보내는 client를 업그레이드한다. | 테스트한 build와 offer에서는 부합. slash 구분 첫 tuple은 hybrid를 협상했습니다. hybrid 그룹을 앞에 둔 평평한 colon 목록은 같은 control에서 X25519를 선택했습니다. | crypto library 또는 listener를 바꾸면 advertised group/initial share 조합을 테스트합니다. [OpenSSL 그룹 우선순위](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| 거부된 TLS 1.2 offer는 버전 비활성화를 입증한다. | 일반 주장으로는 불충분. TLS 1.2는 켜졌으나 ECDHE 매개변수가 호환되지 않는 변경 listener가 offer를 거부했습니다. 정확한 release는 디스크 drift 및 runtime 일치를 반환했습니다. | runtime 일치는 샘플 offer의 결과로 해석합니다. 유효 listener 설정으로 버전 비활성화를 추가 확인합니다. [NGINX HTTPS](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| strict 설정은 session reuse를 막는다. | strict 로컬 테스트에서 새 session과 이전에 저장된 session 모두 새 handshake를 수행했습니다. TLS 1.3 ticket 메시지는 여전히 나타났습니다. preferred control은 재개되었습니다. | 변경 전후 양쪽에서 New/Reused를 확인하고 ticket 발급에 관한 표현을 한정합니다. [OpenSSL ticket 동작](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| access log로 프로덕션 hybrid 사용량을 알 수 있다. | 관측된 경로의 로그된 HTTP 요청을 측정합니다. 여러 요청이 TLS 연결 하나를 공유할 수 있습니다. 거부된 handshake는 항목을 만들지 않을 수 있습니다. `collector/src/metrics.rs:26–37`도 protocol/group 조합을 신뢰해 TLS 1.3 이전의 내부 불일치 기록이 hybrid ID로 표시되면 셉니다. | 분모를 정하고 unknown, invalid, freshness와 독립 성공 신호를 추적합니다. 불가능한 조합에 consistency 검사를 추가합니다. [NGINX logging](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| 성공한 그룹 검사는 광범위한 PQ 마이그레이션 또는 compliance를 증명한다. | 이 검사는 key establishment에 대한 특정 관측을 제공합니다. 인증, PQ 서명, module 검증, 데이터 인벤토리, 다른 종료 지점 및 조직 정책에는 추가 증거가 필요합니다. | 결과를 서비스 owner, leg, build 및 데이터 범위에 연결합니다. 수동 절차는 논문을 별도로 사용합니다. [NIST 전환 지침](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## 기준선 검증 및 release 경계

- **Python 테스트 85개가 두 차례 통과했습니다.** Python 3.15.2에서 한 번, 3.15.2 helper를 사용한 Python 3.12.16에서 한 번입니다. Rust 단위 테스트 일곱 개가 통과했습니다. 실행 파일 smoke test에서 두 NGINX log 설정 모두 요청 100개를 집계했습니다. native NGINX drift 검사, Prometheus 규칙 suite 두 개 및 로컬 Slack 호환 receiver로의 Alertmanager firing/recovery가 통과했습니다.
- Clean DB stress test는 동시 제출 8개 중 1개를 수락하고 열 번의 각 반복에서 중복 7개를 확인했습니다. DB당 worker 한 개 제한 및 제한된 crash replay는 중요한 배포 제약입니다.
- 패키지 NGINX 정책 검사와 독립 OpenSSL matrix가 loopback에서 통과했습니다. 프로덕션 처리량 및 tail latency, target service-discovery 변경, 다양한 client/replica 및 QUIC 같은 transport에 대한 증거는 부족합니다. 로컬 Slack receiver는 해당 설정의 메시지 형식/라우팅만 검증합니다.
- **오픈소스 공개는 owner 결정이 필요합니다.** 항목 51개짜리 ZIP에는 소스, wheel, Linux x86-64 collector 및 문서가 있습니다. 최상위 LICENSE가 없고 Python/Rust manifest도 license를 선언하지 않습니다. 오픈소스 release로 홍보하기 전에 재배포 조건을 정하고 해당 텍스트와 metadata를 추가합니다. [Open Source Definition](https://opensource.org/osd)
- **Release promotion.** 먼저 H1–H5를 해결하고 제공된 suite와 함께 acceptance test를 재실행합니다. 그 후 실제 애플리케이션 client, 읽기 전용 설정 입력, replica별 ID 및 측정된 rollback으로 staging합니다. collector를 무감독 알림 소스로 사용하기 전 freshness 제한을 문서화합니다. 프로덕션 성능 및 enforcement pair의 hosted CI 실행은 별도 검증 작업입니다.
