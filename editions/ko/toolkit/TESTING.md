# TLS toolkit 검증 가이드 · 0.8.0

## 세 가지 측정값 읽기

| 도구 | 관측값 출처 | 양성 결과의 의미 | 예시로 확인할 수 없는 사항 |
|---|---|---|---|
| `pq_tls_server` | 임시 loopback 서버에 대해 완료된 GET 또는 고정 길이 POST 요청의 server-side 그룹. | 요청 하나 이상이 완료되고 관측된 그룹이 모두 X25519MLKEM768이며 fixture에 handshake 오류가 기록되지 않았습니다. | 프로덕션 CDN이 해당 그룹을 사용하는지 여부. |
| `pqtls-check` | probe가 시작한 인증서 및 hostname 검증이 완료된 TLS 1.3 handshake 하나. | 해당 네트워크 경로에서 endpoint가 probe offer 중 X25519MLKEM768을 선택했습니다. | 애플리케이션 client가 같은 offer를 하는지 또는 HTTP 요청이 성공하는지. |
| `pqtls-collector` | NGINX TLS terminator의 전용 access-log 기록. | `hybrid` 증가 하나는 기록된 그룹이 collector의 hybrid 허용 목록에 일치하는 HTTPS 요청 하나를 나타냅니다. | 고유 client나 handshake 수, 관측되지 않은 CDN 구간의 트래픽. |

**예:** fixture와 probe는 hybrid를 보고하는 반면 collector는 클래식 요청을 셀 수 있습니다. 두 테스트 모두 hybrid 지원 client를 사용했습니다. 같은 terminator에 도달하는 다른 client는 X25519를 협상할 수 있습니다. 측정값을 충돌로 간주하기 전에 관측한 네트워크 구간과 client 집합을 확인합니다.

fixture와 probe의 대상은 X25519MLKEM768입니다. collector는 SecP256r1MLKEM768, SecP384r1MLKEM1024와 세 hybrid 그룹 각각의 hex ID도 인식합니다. 증거가 없으면 Python 도구에서 `inconclusive`, collector에서는 로그 내용에 따라 별도 `missing`, `unknown` 또는 invalid-record metric으로 나타납니다.

## 재현할 수 있는 사례

| 구성 요소 및 사례 | 예상 증거 | 실행 방식 |
|---|---|---|
| Fixture, query GET, 빈 POST 및 140,000바이트 POST | 각 사례의 새 연결 두 개가 hybrid 관측 두 개를 생성합니다. 큰 본문은 여러 번 읽습니다. | 애플리케이션 HTTP client → 실제 loopback TLS helper. |
| Fixture, HTTP 거부 | PUT 및 chunked upload는 501을 받습니다. 음수 Content-Length는 400을 받습니다. 각각 완료된 요청 증거를 남기지 않습니다. 이후 유효한 업로드는 관측 하나를 추가합니다. | 표준 라이브러리 HTTPS client 및 helper. |
| Fixture, 실패하거나 idle인 TLS | TLS-1.2 전용 client는 handshake 오류를 남깁니다. HTTP 요청 없는 성공 handshake는 그룹 관측을 추가하지 않습니다. idle fixture의 pytest session은 inconclusive 결과를 export합니다. | 실제 TLS와 별도 pytest 실행 및 metrics-file 검사. |
| Fixture, 혼합 그룹 및 병렬 client | HTTP 성공과 classical 그룹 및 실패한 hybrid assertion이 함께 나타날 수 있습니다. 병렬 worker 관측은 한 번 집계됩니다. | 기존 urllib/HTTPX 및 pytest-xdist 회귀 검사. |
| Probe, classical server | 기본 모드는 classical JSON을 내고 종료 0을 반환합니다. enforcement는 같은 관측을 내고 1을 반환합니다. 검증된 성공 probe는 URL에 path가 있어도 HTTP bytes를 보내지 않습니다. | 로컬 TLS server를 대상으로 한 CLI subprocess. |
| Probe, 잘못된 hostname, 신뢰되지 않는 chain, TLS-1.2 전용 server | 잘못된 이름과 신뢰되지 않는 chain은 `certificate_verification`을 보고합니다. TLS 버전 불일치는 `tls_handshake`입니다. enforcement 종료 코드는 2입니다. | 로컬 인증서, 실제 TLS handshake 및 metrics-file 검사. |
| Probe, 연결 거부, 멈춘 TLS, CA 파일 없음 | 각각 `connection_error`, `timeout`, `local_tls_configuration`을 보고합니다. snapshot에는 inconclusive 측정 하나와 양성 측정 0개가 있습니다. | 예약된 loopback 포트, 응답 없는 로컬 listener 또는 없는 로컬 CA 파일. |
| Probe, 잘못된 인수 | 잘못된 URL, URL 자격 증명, 잘못된 포트, 0 이하 또는 유한하지 않은 timeout, 잘못된 metric label은 연결 전에 실패합니다. 기존 snapshot은 보존됩니다. | 연결 sentinel을 사용하는 CLI parser. |
| Probe, DNS, IPv6 URL parsing 및 구형 interpreter | resolver 실패는 `dns`로 매핑됩니다. 대괄호 IPv6 URL은 예상 host와 port를 전달합니다. 그룹 검사 부재는 `unsupported_runtime`입니다. | 결정적 테스트용 resolver 및 connection stub. Python 3.12도 실제 runtime capability 검사를 수행합니다. IPv6 networking은 이번 실행 범위 밖입니다. |
| Collector, 소스 수명 주기 | 기본적으로 신규 행을 추적하고 `--from-start`로 파일을 재생합니다. 재시작 시 counter를 초기화하고 시작 후 생성된 로그를 읽으며 rotation 중 이전 로그의 늦은 쓰기를 drain합니다. | 실제 임시 파일 및 HTTP scrape를 사용하는 release 실행 파일. |
| Collector, parsing 및 label | 대표 byte stream을 모든 경계에서 분할해도 동일한 총계가 나옵니다. 512바이트 기록은 수락, 513바이트는 invalid count를 한 번 증가시키고 다음 유효 행은 집계합니다. unknown 값은 하나의 series에 유지됩니다. | 잘못된 기록과 잘못된 UTF-8을 포함하는 Rust 단위 테스트. |
| Collector, 실시간 NGINX | 각 NGINX 로그 설정(unbuffered, buffered)은 hybrid 1개와 classical 99개 요청을 집계합니다. classical 중 98개는 동일한 TLS socket을 사용합니다. NGINX가 실행 중 flush한 뒤 buffered count를 확인합니다. 이 설정에서 일반 HTTP 요청 및 handshake만 수행한 연결은 항목을 추가하지 않습니다. | NGINX, OpenSSL, 표준 HTTPS client 및 패키지 실행 파일의 HTTP scrape. |
| Alert 규칙 | 정확히 5%인 classical 비율은 firing 조건보다 낮게 유지됩니다. missing-only 트래픽은 증거 알림을 발생시킬 수 있습니다. invalid-record 알림은 발생 후 복구됩니다. 이전 검사는 idle traffic, scrape 실패, 오래된 snapshot 및 regression을 다룹니다. | `promtool`의 합성 time series를 사용하는 두 Prometheus 규칙 suite. |

## Endpoint enforcement 검증

선택적 NGINX 프로필 두 개에는 별도의 loopback 통합 suite가 있습니다. RSA 및 ECDSA P-256 인증서에서 hybrid 전용 client와 처음에는 classical key share를 보내지만 hybrid를 광고하는 client 모두 X25519MLKEM768을 협상했습니다. 우선 프로필은 테스트 listener에서 classical 전용 TLS 1.3 및 TLS 1.2 client도 제공했습니다. 필수 프로필은 HTTP 요청이 handler에 도달하기 전에 둘 다 거부했습니다. 호환성과 rollout은 [정책 가이드](nginx/README.md)를 참조합니다.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## 디스크 및 runtime drift 검증

wheel이 설치되어 있고 그룹을 인식하는 Python을 쓰는 환경에서 `python nginx/test_drift.py --nginx /usr/sbin/nginx`를 실행합니다. 테스트는 필수 endpoint로 시작해 include된 정책을 hybrid 우선으로 편집하고 reload한 뒤 다시 엄격 설정을 복원하고 reload하여 디스크/runtime 결과의 각 조합을 확인합니다. 우선 기준선, 읽을 수 없거나 유효하지 않은 증거, 신뢰되지 않는 인증서 사례 및 차원별로 export된 metrics도 검사합니다. [결과 해석](nginx/DRIFT.md)

## 로컬 Slack 전달 검증

[Slack 통합 smoke test](monitoring/slack/README.md#verify-locally)는 Alertmanager 기본 Slack receiver와 webhook의 loopback 대체물을 사용합니다. 테스트는 firing Slack 알림 4개와 resolved 알림 4개, 기존 receiver로의 별도 전달을 예상합니다. 관련 없는 제어 알림은 기존 receiver에만 도달합니다.

## Suite 실행

release를 풀고 `pytest-pqtls` 디렉터리에서 시작합니다. 아래 명령은 POSIX shell 및 OpenSSL 3.5+에 연결된 hybrid 지원 Python 3.15+를 전제로 합니다. 테스트 의존성 설치에는 network 접근이 필요할 수 있습니다. TLS 검증 테스트는 loopback을 사용합니다.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

구형 애플리케이션 interpreter를 테스트하려면 별도 Python 3.12 환경에 같은 wheel과 test extra를 설치합니다. `--pqtls-python=/absolute/path/to/the/3.15/python`을 지정해 해당 pytest를 실행합니다. client는 Python 3.12와 자체 TLS stack을 계속 사용합니다. 양성 hybrid 사례에는 hybrid 지원 TLS 라이브러리가 필요합니다.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

smoke harness는 loopback을 지원하는 host, OpenSSL CLI 및 hybrid 그룹을 지원하는 NGINX HTTP SSL 빌드가 필요합니다. 파일 추적 사례만 실행하려면 `--nginx`를 생략합니다. 다른 Unix 아키텍처는 `cargo build --manifest-path collector/Cargo.toml --release --locked --offline`로 빌드하고 `collector/target/release/pqtls-collector`를 실행 파일로 사용합니다.

## 검증 범위

Python suite는 retry budget, 증거 보존, stream 및 batch 출력, 트랜잭션 큐 admission, 이벤트 ID, 재시작 복구 및 job deadline도 다룹니다. collector 실행 파일 suite는 설정 가능한 소스 retry limit을 시험합니다. [실행 가이드](execution/README.md)를 참조합니다.

release 실행은 x86-64 Linux, Python 3.15.2 및 별도 3.15.2 helper를 사용한 Python 3.12.16, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 및 promtool 2.53.3에서 수행했습니다. Suite는 해당 설정의 동작을 검증합니다. 프로덕션 처리량, logging overhead, HTTP/2 또는 HTTP/3 트래픽 및 다른 TLS terminator는 별도 측정이 필요합니다.
