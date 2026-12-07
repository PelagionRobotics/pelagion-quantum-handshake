# 이벤트 기반 검사 실행

probe와 drift 검사를 실행할 수 있는 Python 환경에 wheel을 설치합니다. `runner.example.json`을 복사하고 예제 origin을 운영하는 origin으로 바꾼 뒤 검토한 기준선과 NGINX 경로를 지정합니다. 대상 argument 목록의 경로는 registry가 있는 디렉터리를 기준으로 해석됩니다. runner는 검사에 자체 interpreter를 사용합니다. `fixture` 대상 유형은 plugin을 로드한 신뢰할 수 있는 pytest suite를 실행합니다. 인수를 자체 테스트에 맞추고 의존성을 설치합니다. 별도 helper interpreter가 필요하면 `PQTLS_PYTHON`을 설정합니다. fixture 대상의 작업 트리와 테스트를 CI job과 동일한 신뢰 경계에 둡니다.

## 전달 모드 선택

| 모드 | 입력 및 실행 | 출력 |
|---|---|---|
| 이벤트 trigger | 성공한 배포 또는 reload hook에서 `pqtls-run trigger`를 호출합니다. 이벤트 유형마다 설정된 대상에 라우팅됩니다. | 대상별 JSON 결과 하나. 종료 코드로 pipeline을 gate할 수 있습니다. |
| Stream | JSON 객체 한 개씩을 줄 단위로 `pqtls-run stream`에 전달합니다. 완성된 이벤트는 즉시 시작합니다. | 각 이벤트 처리 후 대상별 결과를 flush하며 stdin이 열린 동안 계속 동작합니다. |
| Batch | 같은 형식을 `pqtls-run batch --batch-size 25`에 전달합니다. batch가 차거나 입력이 닫히면 실행됩니다. 대상은 순차 실행됩니다. | 입력 이벤트별 결과를 묶은 batch당 JSON 객체 하나. EOF에서 마지막 부분 batch를 flush합니다. |
| Queued delivery | 입력 모드에 `--queue /path/to/checks.sqlite`를 추가합니다. batch 내 admission은 트랜잭션을 공유합니다. | commit 후 producer가 확인 응답을 줍니다. 별도의 로컬 worker가 검사를 실행하고 결과를 저장합니다. |

배포 pipeline에서는 각 이벤트에 해당 pipeline의 안정적인 ID를 부여합니다. reload hook은 reload 성공 후에만 제출합니다.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

입력 행 예시는 `{"id":"reload-42","type":"nginx.reloaded"}`입니다. registry가 원래 `execution` 디렉터리에 있을 때 fixture 예시의 `ci.test` 이벤트는 패키지에 포함된 upload suite를 선택합니다. 이벤트는 ID와 등록된 유형만 제공합니다. 운영자는 registry를 통해 endpoint, argument 및 라우팅을 제어합니다. CI 단계, 서비스 hook 또는 메시지 consumer가 CLI를 호출할 수 있습니다. 웹에 노출된 이벤트 receiver에는 별도 adapter가 필요합니다.

## 재시도 설정

기본적으로 Python 검사는 한 번 실행됩니다. `retries`는 **추가 시도 횟수**입니다. 예를 들어 2는 총 3회 시도를 허용합니다. runner 전체 정책은 `retry`, 검사 유형별 재정의는 `check_types`, 대상별 선택 재정의는 각 대상의 `retry`에 설정합니다. 사전은 이 순서대로 병합됩니다. 이어서 명명된 작업이 그 작업의 유효 설정을 덮어씁니다. 사유별 budget은 전체 횟수를 더 낮출 수 있습니다. 대상의 `deadline`은 재시도와 backoff를 포함한 관리 검사 전체를 제한합니다(기본 120초).

| 필드 | 의미 | 기본값 |
|---|---|---|
| `retries` | 한 job의 작업별 최대 추가 시도 | 0 |
| `delay`, `factor`, `cap` | 최초 대기 시간(초), 배수(고정 대기는 1), 최대 대기 시간(초) | 0.25, 2, 10 |
| `jitter` | 0부터 1까지의 비율. 각 대기를 `delay × (1 − jitter)`와 현재 상한 대기 시간 사이에서 균등 추출합니다. | 0 |
| `operations` | 개별 작업 재정의. 가능한 이름: `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics`, `helper_start`. | 상속 |
| `reason_limits` | 한 원인에 허용되는 추가 시도. 원인을 비활성화하려면 0을 사용합니다. 원인: `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout`, `helper_busy`. | 작업 budget |

예제에서는 API probe가 timeout 후 최대 한 번 재시도하고 모든 job의 probe `dns` 사유에 DNS 재시도를 최대 한 번 허용하며 NGINX 설정 dump 재시도는 끕니다. drift resolver는 별도 사유 `name_resolution`을 사용합니다. transient 오류가 섞여 발생하면 사유별 상한과 작업 전체 상한이 모두 적용됩니다.

독립 실행 도구는 내부 retry 정책을 별도 JSON 파일로 두고 아래 공개 옵션을 사용합니다. `PQTLS_RETRY_JSON`의 환경 기본값은 파일과 병합됩니다. 독립 실행 `--retries` 옵션은 일반 및 작업별 재시도 횟수를 재정의하지만 사유별 상한은 그대로 적용됩니다. 관리 job은 registry에서 해석된 정책을 사용합니다.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

클래식 협상, 인증서 검증 실패, 명시적 TLS 거부 및 확인된 drift는 해당 작업에서 재시도하지 않는 최종 관측입니다. helper 재시도는 시작 과정만 다룹니다. 일반 검사 재시도는 pytest assertion이나 애플리케이션 요청을 다시 실행하지 않습니다. crash recovery는 큐에 넣은 suite 전체를 재생할 수 있으므로 반복할 수 없는 효과가 있는 테스트에는 `--crash-retries 0`을 사용합니다. snapshot 쓰기의 일시적 오류는 handshake 재실행 없이 게시만 다시 시도할 수 있습니다. 독립 명령은 retry 경고와 소진 오류를 JSON으로 stderr에 씁니다. 관리 runner는 해당 진단을 결과에 포함합니다.

## 큐 작업 및 실패 처리

영구 로컬 저장소의 쓰기 가능한 디렉터리에 데이터베이스를 만들고 같은 호스트에서 worker를 실행합니다. producer는 각 검사 인수와 해석된 retry 정책을 저장합니다. 참조된 CA, 기준선 및 설정 파일을 worker가 사용할 수 있게 유지합니다.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- 데이터베이스는 동시 producer와 worker 하나를 허용합니다. 단일 이벤트의 모든 대상은 함께 큐에 들어갑니다. 용량 초과 이벤트는 `queue_full`과 종료 2를 반환합니다. producer의 capacity를 같게 설정하고 공간이 생기면 거부된 이벤트를 다시 제출합니다. 기본 capacity는 미완료 job 10,000개입니다.
- 이벤트가 보존되는 동안 같은 ID와 유형을 다시 제출하면 `duplicate`를 반환합니다. 유형이 충돌하면 `id_conflict`입니다. inline 실행은 반복 ID를 포함한 모든 입력을 실행합니다.
- worker는 완료 결과를 내보내기 전에 저장합니다. 결과 commit 전에 중단되면 job을 재실행할 수 있습니다. 기본값은 시작 한 번을 추가 허용합니다. 복구 시 `--crash-retries 0`은 중단된 job의 오류를 명시적으로 기록합니다. 검사 도중 종료된 프로세스의 자식은 해당 시도를 계속 마칠 수 있습니다. metrics 게시 같은 외부 효과는 반복 가능하게 다룹니다. 이 큐는 제한된 crash recovery를 제공하는 로컬 at-least-once 처리를 위해 설계되었습니다.
- `work`는 대기 중인 job을 처리하고 종료합니다. `--limit N`은 실행을 제한하고 `--follow`는 새 이벤트를 기다립니다. `result`는 pending/running/completed 상태, 시작 횟수 및 저장된 증거를 반환합니다. 이 명령의 종료 코드는 조회 결과를 나타냅니다. 검사 결과는 저장된 job 종료 코드를 확인합니다. prune은 완료 레코드와 중복 제거 이력을 제거합니다.
- 잘못된 이벤트는 행을 식별한 오류를 내며 이후 입력은 계속 처리합니다. 잘못된 runner 설정, 저장소 오류, job deadline 또는 검사 프로세스 실패는 오류를 냅니다. runner는 inconclusive 검사 또는 운영 실패에 2, enforcement 모드의 정책 위반에 1, 성공에 0을 사용합니다. report-only 모드 probe는 클래식 결과를 경고하며 종료 0을 반환할 수 있습니다. fixture 대상은 pytest 판정, 종료 코드 및 마지막 요약 줄을 보고합니다. 테스트 실패는 1, pytest 설정 또는 수집 오류는 2입니다. batch 또는 drain에서는 가장 큰 종료 코드가 적용됩니다. queued producer의 종료 0은 admission만 확인합니다.
- 완료된 probe 또는 drift job에는 metrics snapshot 게시가 실패해도 가능한 경우 TLS 증거가 포함됩니다. 엄격한 job deadline은 완전한 증거를 내기 전에 검사를 중단할 수 있습니다. 증거를 다루는 운영자만 데이터베이스와 로그에 접근하도록 제한합니다.

## Collector 및 통합

별도의 Rust 프로세스가 NGINX 로그를 계속 추적합니다. `--poll-ms`, `--retry-ms`, `--retry-max-ms`, `--max-retries` 옵션은 collector별 polling과 소스 복구를 제어합니다. 기본값은 100ms polling과 무제한 시도의 고정 100ms retry입니다. 읽기가 성공하면 연속 실패 budget이 초기화됩니다. 상한이 있는 exponential backoff에는 더 큰 최대 지연을 설정합니다. budget 소진 시 follower는 중지되지만 metrics endpoint는 유지되고 `pqtls_live_log_source_up 0`을 보고합니다. 소스를 수정한 뒤 재시작합니다. 부분 및 잘못된 로그 레코드는 기존의 제한된 parser와 counter를 계속 사용합니다.

GitLab Pushgateway 예제는 curl 전달을 위해 `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY`, `PQTLS_PUSH_TIMEOUT`을 제공합니다. Slack 알림 그룹화 및 전달은 계속 Alertmanager가 담당합니다. Job retry 설정은 검사에 적용됩니다. 알림 시간은 [Slack 통합](../monitoring/slack/README.md)에서 설정합니다.
