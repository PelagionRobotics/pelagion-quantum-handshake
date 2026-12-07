# TLS 마이그레이션 모니터링

패키지는 배포 후 일회성 검사를 실행하거나 기존 pytest 실행에서 수집한 증거를 export합니다. 두 소스는 서로 다른 `check` 레이블을 사용합니다. 각 소스는 안정된 서비스와 환경에 대한 snapshot을 게시합니다. 애플리케이션 프로세스에는 모니터링 agent나 SDK가 필요하지 않습니다.

## 배포된 HTTPS 서비스에서 실행

설치된 wheel과 hybrid 지원 OpenSSL 3.5+에 연결된 Python 3.15+ 환경에서 실행합니다. 예제 URL을 서비스 URL로 바꿉니다. private trust root에는 `--ca-file`을 지정합니다.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

명령은 TLS 1.3 handshake 하나를 수행하고 인증서 chain과 hostname을 검증한 다음 협상된 그룹, 시간 및 제한된 reason code가 포함된 JSON을 출력합니다. HTTP 요청은 보내지 않습니다. 대표적인 클래식 결과는 `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`입니다. DNS 실패, timeout, 잘못된 인증서, TLS 실패 및 부적절한 로컬 runtime은 각각 별도 reason code와 `inconclusive` 결과를 만듭니다. TLS-1.2만 지원하는 endpoint도 TLS 1.3 handshake의 inconclusive 결과를 냅니다. probe는 hybrid 그룹 X25519MLKEM768 하나와 classical 그룹 3개를 offer합니다. 결과는 TLS terminator를 포함해 테스트한 경로에서 선택된 그룹을 설명합니다.

기본적으로 성공적으로 보고한 결과는 모두 종료 코드 0입니다. 클래식 결과에는 1, inconclusive에는 2를 반환하려면 `--require-hybrid`를 추가합니다. 입력 및 출력 오류는 여전히 명령을 실패시킵니다. metrics 파일은 정책에 따른 종료 전에 기록하므로 CI가 실패한 검사의 증거도 게시할 수 있습니다.

### Probe 출력 해석

| JSON 결과 및 reason | 의미와 다음 확인 |
|---|---|
| `hybrid / negotiated` | 이 probe는 X25519MLKEM768을 협상했습니다. 값은 `group`에서 확인합니다. |
| `classical / negotiated` | endpoint와 probe가 offer한 classical 그룹을 선택했습니다. probe가 도달한 terminator의 그룹 정책을 확인합니다. |
| `inconclusive / certificate_verification` | trust chain 및 URL의 hostname을 확인합니다. |
| `inconclusive / tls_handshake` | 협상이 실패했습니다. TLS 1.2 전용 endpoint는 재현 가능한 원인 중 하나입니다. |
| `inconclusive / dns`, `connection_error` 또는 `timeout` | probe host에서 이름 해석, 도달성 및 handshake 응답을 확인합니다. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration` 또는 `unrecognized_group` | probe interpreter, CA 파일, 그룹 지원 및 사용 가능한 경우 보고된 그룹을 확인합니다. |

`--require-hybrid`에서 0이 아닌 종료 코드가 나도 완전한 JSON 결과와 snapshot이 생성될 수 있습니다. 잘못된 명령줄 인수는 증거를 수집하기 전에 종료 코드 2를 반환합니다. 현재 호출이 작성한 snapshot만 게시합니다. 재현 명령 및 예상 결과는 [검증 가이드](../TESTING.md)를 참조합니다.

## 기존 pytest 검사 export

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python`은 별도의 호환 helper interpreter를 가리킬 수 있습니다. `--pqtls-metrics-file`이 없으면 pytest는 telemetry를 내보내지 않습니다. 지정하면 xdist worker의 count를 포함해 controller만 최종 snapshot을 씁니다. workload를 나타내는 통합 테스트를 선택합니다. 포함된 경우 prototype 자체의 의도된 fallback 및 trust 실패 테스트도 해당 관측을 만듭니다. pytest 종료 코드는 계속 테스트 assertion에 따릅니다. handshake가 hybrid여도 무관한 애플리케이션 assertion은 실패할 수 있습니다.

## Metrics

| Metric | 샘플의 의미 |
|---|---|
| `pqtls_last_run_observations{service,environment,check,result}` | 마지막 실행의 관측 수를 세는 gauge. 결과는 hybrid, classical 또는 inconclusive입니다. endpoint 검사는 관측 하나를 냅니다. fixture에서는 요청이 포함된 완료 연결이 관측 하나입니다. handshake 실패와 증거가 없는 fixture는 inconclusive에 포함됩니다. 혼합 실행은 여러 결과를 보고할 수 있습니다. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix 완료 시각. 새로 완료된 검사와 아직 scrape되는 오래된 snapshot을 구분하는 데 사용합니다. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | 연결 설정을 포함한 endpoint 검사 시간 또는 fixture의 pytest session 경과 시간. |

`check`는 `deployed_endpoint` 또는 `client_fixture`입니다. 서비스/환경/check ID마다 producer와 target을 하나씩 둡니다. 별도로 모니터링하는 endpoint는 안정된 서비스 이름을 분리합니다. hostname, URL, pipeline ID, commit, 사용자 및 원시 오류 메시지는 metric label에서 제외됩니다. 자세한 진단은 JSON job artifact에 보관합니다. 이 샘플은 합성 검사와 테스트 트래픽을 나타냅니다. 실제 최종 사용자 hybrid 도입률에는 TLS terminator의 별도 트래픽 측정이 필요합니다.

## Drift 모니터링

독립적인 디스크 및 runtime 정책 알림은 [선택적 drift 검사](../nginx/DRIFT.md)를 설치합니다. 누락 실행 알림을 위해 예상 검사를 안정된 `policy_drift` ID로 등록합니다.

## Prometheus 및 Alertmanager 연결

toolkit 알림을 채널로 전달하고 복구 메시지를 받으려면 [선택적 Slack 설정](slack/README.md)을 따릅니다.

**지속 실행 runner.** host에서 이미 Node Exporter를 실행한다면 설정된 textfile collector 디렉터리에 고유한 `.prom` 파일 경로를 지정합니다. 도구가 파일을 원자적으로 대체합니다. 서비스, 환경, 검사마다 다른 경로를 사용합니다. 공유 파일 시스템에서는 ID별 쓰기를 직렬화합니다.

**임시 CI runner.** 포함된 [GitLab 템플릿](../ci/gitlab-pqtls.yml)은 각 결과를 HTTPS PUT으로 Prometheus Pushgateway에 게시할 수 있습니다. `PQTLS_PUSHGATEWAY`가 없으면 로컬 CI artifact만 보관합니다. runner의 gateway 접근과 trust root를 설정합니다. Prometheus가 gateway를 scrape하도록 설정한 후 아래 규칙 파일을 로드합니다. 플랫폼 팀은 공용 CI 이미지에 설치된 wheel, Python runtime 및 curl을 넣을 수 있습니다. 템플릿을 포함한 뒤의 job 예시:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

staging 배포와 promotion 사이에 `verify` stage를 선언합니다. deploy job은 dotenv report로 `DEPLOYED_URL`을 export합니다. 플랫폼 설정에서 gateway URL을 지정합니다. 적절한 경우 `PQTLS_ENFORCE=1`로 gate를 활성화합니다. 매 실행에서 runner 네트워크 경로와 인증을 일관되게 유지합니다. 서비스를 폐기할 때 inventory 규칙과 gateway 그룹 또는 textfile을 제거합니다.

Prometheus `rule_files`를 통해 [pqtls.rules.yml](pqtls.rules.yml)을 로드합니다. 예약 검사는 [expected.example.yml](expected.example.yml)을 복사하고 실제 기대하는 서비스/환경/check ID를 등록합니다. Prometheus를 기존 Alertmanager에 연결하고 `severity` 및 `service`별로 알림을 라우팅합니다.

| 알림 | 조건 및 운영자 조치 |
|---|---|
| `PQTLSHybridRegression` | 높음. 같은 ID에 대해 지난 24시간 내 기록된 hybrid 전용 실행 뒤에 최근 검사가 classical exchange를 관측했습니다. 배포와 TLS 설정을 검사합니다. |
| `PQTLSClassicalObserved` | 경고. 최근 검사에서 최근 검증 기준선 없이 classical exchange가 관측되었습니다. 마이그레이션 범위를 검토합니다. regression 알림이 적용되는 동안 억제됩니다. |
| `PQTLSCheckInconclusive` | 경고. 최근 실행에 handshake 실패 또는 증거 누락이 있습니다. 원인은 probe JSON 또는 pytest 실패를 확인합니다. |
| `PQTLSCheckMissing` | 경고. 기대 검사의 30분 이내 샘플이 연속 5분 동안 없습니다. 한 번도 보고하지 않은 등록 검사도 포함됩니다. runner, 게시 및 scrape를 확인합니다. |

포함된 임계값은 약 10분마다 수행되는 주기 검사를 전제로 합니다. 배포 전용 job은 며칠간 조용할 수 있습니다. 정기 주기도 줄 때만 missing-data 알림에 등록하거나 schedule에 맞춰 기간을 조정합니다. 새 관측이 규칙 평가에서 조건을 해제합니다. snapshot 수집은 scrape 사이의 짧은 전환을 놓칠 수 있지만 CI JSON artifact는 실행마다 보존합니다.

## 규칙 검증

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

시나리오는 최초 classical 관측, 확인된 regression, recovery, inconclusive 관측, 오래된 snapshot 및 한 번도 보고하지 않은 서비스를 다룹니다. Grafana에서 현재 coverage를 그리려면 Prometheus 표에 `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`을 사용합니다. 초 단위 검사 경과 시간은 `time() - pqtls_last_run_timestamp_seconds`입니다.

참조: [Prometheus batch-job metrics](https://prometheus.io/docs/practices/pushing/), [alerting rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
