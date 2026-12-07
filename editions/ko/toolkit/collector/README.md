# pqtls-collector 0.8.0

NGINX가 HTTPS 요청에 대해 기록하는 키 교환 그룹을 관찰하는 독립 Rust 실행 파일입니다. 전용 로컬 파일을 tail하고 HTTP로 Prometheus metrics를 제공합니다. Python fixture와 배포 probe는 별도로 설치할 수 있습니다.

## Linux 호스트에서 실행

압축을 푼 toolkit 루트에서 glibc 2.34+와 libgcc_s를 사용하는 x86-64 Linux의 `bin/linux-x86_64/pqtls-collector`를 사용합니다. unzip 유틸리티가 실행 권한을 제거했다면 `chmod +x bin/linux-x86_64/pqtls-collector`를 실행합니다. 다른 Unix 대상에서는 Rust 1.70+로 crate를 로컬 빌드합니다.

1. `collector/examples/nginx-http.conf`와 인접한 `log-modes/` 디렉터리를 `/etc/nginx/pqtls/`(또는 선택한 설정 디렉터리)에 복사합니다. NGINX `http` 블록에 다음을 추가합니다.

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   측정할 각 HTTPS server에 일반 access log와 함께 모드 include를 **하나** 추가합니다. 기본 설정은 다음과 같습니다.

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   buffering을 선택하려면 해당 줄의 `unbuffered.conf`를 `buffered.conf`로 바꿉니다. 같은 TLS 로그 경로에 쓰는 모든 server에서 동일한 모드를 사용합니다. 기존 설치에서도 전용 TLS `access_log` 지시어에 `buffer=4k flush=1s`를 추가하면 buffering을 활성화할 수 있습니다. 해당 로그에는 지시어 하나만 유지합니다.

   | 모드 | collector가 각 레코드를 읽을 수 있는 시점 |
   |---|---|
   | Unbuffered(기본값) | NGINX가 요청 레코드를 쓰고 collector가 다음에 파일을 읽는 즉시. |
   | Buffered(선택) | NGINX가 4 KiB 버퍼를 flush한 뒤. 트래픽이 적으면 다음 collector poll 전까지 약 1초 추가됩니다. 트래픽이 많으면 버퍼가 더 빨리 찰 수 있습니다. worker가 갑자기 종료되면 대기 레코드가 손실될 수 있습니다. |

   되돌리려면 `unbuffered.conf`를 선택하거나 두 buffering 매개변수를 제거하고 2단계처럼 검증하고 reload합니다. 두 모드는 같은 경로, collector 명령 및 Prometheus counter를 사용합니다.

   server가 부모에서 access log를 상속하면 상속된 지시어를 server에 반복하거나 부모 수준에서 collector log를 함께 추가합니다. location 수준의 access-log 재정의를 확인합니다. NGINX writer와 collector reader가 동일한 파일을 가리키게 합니다. 교체 파일을 rotation 후에도 읽을 수 있도록 컨테이너에 로그 디렉터리를 mount합니다.

2. `nginx -t`를 실행하고 평소 배포 절차로 NGINX를 reload합니다. OpenSSL 3.0+와 함께 쓰는 NGINX 1.21.5+는 협상된 그룹 변수를 지원합니다. 실제 hybrid 협상에는 클라이언트와 terminator가 모두 지원하는 그룹도 필요합니다. 포함된 실시간 테스트는 OpenSSL 3.5.9 기반 NGINX 1.26.3을 사용했습니다.

3. 로그 읽기 권한을 가진 사용자로 collector를 시작합니다.

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. HTTPS 요청을 보내고 두 번째 terminal에서 결과를 확인합니다.

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1`은 마지막 poll에서 파일에 접근할 수 있었음을 뜻합니다. 유효한 샘플은 `pqtls_live_requests_total{class="hybrid"} 1`과 같습니다. collector 디렉터리의 `examples/prometheus.yml`로 Prometheus를 연결합니다. 기본 listener는 로컬 scrape를 허용합니다. 원격 scrape에는 신뢰된 모니터링 네트워크에서 `--listen PRIVATE_IP:9469`를 사용합니다. endpoint는 인증 없는 평문 HTTP를 제공합니다.

## 집계 항목

완료된 access-log 항목마다 요청 counter 하나가 증가합니다. 연결 재사용과 HTTP/2 multiplexing으로 handshake 하나에서 여러 항목이 생길 수 있습니다. 실패한 handshake와 access-log 항목을 만들지 않는 TLS 트래픽은 이 metric에 포함되지 않습니다. 관심 클라이언트를 제공하는 TLS terminator의 로그만 전용 log로 지정합니다. CDN에서 공개 TLS를 종료하면 origin 측 collector는 origin 구간을 관찰합니다.

| Metric 또는 클래스 | 의미 |
|---|---|
| `hybrid` | 이름 또는 할당된 TLS hex ID 기준 허용 목록의 X25519MLKEM768, SecP256r1MLKEM768, SecP384r1MLKEM1024. |
| `classical` | 일반 alias와 TLS hex ID를 포함한 허용 목록의 X25519, X448, NIST P-256/P-384/P-521 또는 FFDHE 그룹. |
| `missing` | 로그에 빈 그룹 또는 NGINX 누락값 표시가 있음. |
| `unknown` | 그룹 필드가 위 목록에 없는 값. 매핑이 추가되기 전까지 다른 hybrid, experimental 및 단독 PQ 그룹도 여기에 포함됩니다. |
| `pqtls_live_invalid_records_total` | 예상하지 않은 schema, 잘못된 encoding 또는 512바이트 초과 길이를 가진 완전한 행. |
| `pqtls_live_log_source_up` | 마지막 poll에서 파일 추적 상태. 소스가 없거나 읽을 수 없으면 0. |

전용 형식은 `pqtls1|$ssl_protocol|$ssl_curve`입니다. 클라이언트 주소, URL, 요청 본문 또는 사용자 지정 레이블은 포함하지 않습니다. NGINX는 협상된 그룹을 이름 또는 16진수로 기록할 수 있습니다. 복수형 변수 `$ssl_curves`는 클라이언트가 제공한 그룹을 설명합니다. [NGINX SSL 변수](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## 알림 및 운영 한계

[선택적 Slack 통합](../monitoring/slack/README.md)은 실시간 트래픽 및 collector 상태 알림을 Alertmanager로 전달합니다.

예제 정책은 10분 rolling window에 분류된 요청이 최소 100개일 때, 5분 동안 클래식 트래픽이 분류된 요청의 5%를 초과하면 알립니다. 별도 규칙은 그룹 증거의 공백을 추적합니다. 임계값은 배포 설정으로 취급합니다. 로그를 읽을 수 있어도 endpoint가 완전히 idle이면 그룹 비율 경고는 발생하지 않습니다. idle 중 독립 신호가 필요하면 toolkit의 활성 배포 probe를 사용합니다.

collector는 idle 파일을 100ms마다 poll하고 고정된 series 집합을 노출합니다. NGINX 로그를 추가하면 기록된 요청마다 서식화된 레코드 하나와 관련 I/O가 추가됩니다. 처리량 및 proxy 영향은 해당 workload로 benchmark해야 합니다.

rename-and-create rotation에서는 새 파일을 다시 열도록 NGINX를 설정합니다. collector는 이전 파일을 모두 읽고 5초간 idle 상태가 되거나 다음 rotation이 일어날 때까지 이전 inode 하나에서 늦은 쓰기를 확인합니다. 이 rotation 방식이 권장됩니다. poll 사이에 truncate-and-regrow가 끝나면 copytruncate로 일부 byte가 건너뛸 수 있습니다. 기존 로그의 기본 시작 위치는 끝입니다. counter는 메모리에 있으며 프로세스 재시작 시 초기화됩니다. 중단 중 기록된 항목은 놓칠 수 있습니다. 의도적인 replay에는 현재 파일을 byte 0부터 읽는 `--from-start`를 사용합니다. replay metrics는 실시간 scrape와 분리합니다.

## 빌드 및 검사 재현

`collector` 디렉터리에서 Rust 빌드와 단위 테스트는 타사 crate를 필요로 하지 않습니다.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

NGINX 테스트는 같은 collector 바이너리로 제공된 두 log mode를 모두 검사합니다. 각 모드에 hybrid HTTPS 요청 하나와 클래식 HTTPS 요청 99개를 보내며, 그중 98개는 단일 keep-alive 연결에서 보냅니다. 테스트는 일반 HTTP도 보내고 HTTP 요청 없이 TLS 연결도 엽니다. buffering 설정의 timed flush를 검사하기 위해 NGINX가 실행 중인 동안 전체 count를 기다립니다. 이 테스트에는 NGINX와 OpenSSL CLI 모두 X25519MLKEM768 지원이 필요합니다.

endpoint에 연결할 수 있지만 요청 수가 모두 0이면 파일 상태 gauge를 확인하고 collector 시작 후 HTTPS 요청을 보낸 뒤 해당 NGINX server 또는 location이 전용 로그를 내보내는지 확인합니다. 테스트 설정에서는 handshake만 하는 probe가 요청 샘플을 생성하지 않습니다. 시작, replay 및 경고 사례는 [검증 가이드](../TESTING.md)를 참조합니다.

### 로그 소스 재시도 설정

한 번만 시도하려면 `--max-retries 0`, 제한된 복구 기간에는 `--max-retries 5 --retry-ms 100 --retry-max-ms 2000`을 사용합니다. retry 횟수를 생략하면 복구를 계속 시도합니다. poll이 성공하면 연속 실패 횟수를 초기화합니다. idle polling 간격은 `--poll-ms`로 변경합니다. retry budget이 소진되면 metrics listener는 유지되고 source 상태는 0이 됩니다. 로그 소스를 복구한 뒤 collector를 재시작합니다. [재시도 및 전달 옵션](../execution/README.md)
