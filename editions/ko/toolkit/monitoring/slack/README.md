# toolkit 알림을 Slack으로 보내기

TLS 알림이 발생할 때와 해제될 때 Slack 메시지를 받으려면 이 통합을 활성화합니다. Prometheus가 toolkit 규칙을 평가합니다. Alertmanager는 알림을 그룹화하고 Slack incoming webhook용으로 선택한 채널에 전달합니다. Slack 전달은 NGINX 요청 경로와 독립적으로 실행됩니다. Slack을 비활성화한 상태에서도 collector, probe 및 fixture를 실행할 수 있습니다.

## 채널 연결

1. workspace의 Slack 앱에서 Incoming Webhooks를 활성화합니다. **Add New Webhook to Workspace**를 선택하고 대상 채널을 지정한 후 앱을 승인합니다. 최신 incoming webhook은 해당 채널에 연결됩니다. [Slack incoming webhook 설정](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. 전체 webhook URL을 secret으로 저장하고 Alertmanager가 읽을 수 있는 파일로 `/run/secrets/pqtls-slack-webhook`에 마운트합니다. 파일에는 URL만 들어 있어야 합니다. secret을 다른 경로에 마운트한다면 receiver의 `api_url_file`을 변경합니다. URL을 Git 및 CI 아티팩트에 넣지 마세요.
3. 기존 Alertmanager 설정의 **receivers** 목록에 [receiver.yml](receiver.yml)을 병합합니다. 예제 채널 이름을 webhook에 승인된 채널 이름으로 바꿉니다. 같은 알림을 처리할 수 있는 기존 하위 항목보다 앞선 **route.routes**에 [route.yml](route.yml)을 병합합니다. 두 파일은 YAML 목록 조각입니다. [Alertmanager 설정](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. 완성된 설정에서 `amtool check-config /path/to/alertmanager.yml`을 실행한 뒤 일반적인 배포 절차로 Alertmanager를 reload합니다. 기존 설치에서는 `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`로 서비스 레이블에 대한 라우팅도 확인합니다.
5. toolkit의 [fixture 및 probe 규칙](../pqtls.rules.yml) 및/또는 [실시간 collector 규칙](../../collector/examples/pqtls-live.rules.yml)을 Prometheus에 로드합니다. Prometheus가 Alertmanager로 알림을 전달하는지 확인합니다. 이미 연결되어 있다면 기존 구성을 재사용합니다. 같은 호스트의 서비스에 대한 최소 Prometheus 예시는 다음과 같습니다.

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

컨테이너나 머신이 분리되어 있다면 Prometheus에서 도달 가능한 Alertmanager 서비스 주소를 사용합니다. 기존 silence, inhibition 규칙 및 알림 시간대는 계속 적용됩니다.

## Slack에 표시되는 내용

| 소스 | 알림 예시 | 메시지 맥락 |
|---|---|---|
| 배포 probe | `PQTLSHybridRegression` | 서비스, 환경, 검사 및 규칙 요약 |
| metrics가 활성화된 pytest fixture | `PQTLSClassicalObserved` | 서비스, 환경, 검사 및 규칙 요약 |
| 정책 drift | `PQTLSPolicyDrift` | 서비스, 환경, 검사 및 영향받은 차원(디스크 또는 runtime) |
| 실시간 NGINX collector | `PqTlsLiveClassicalShareHigh` | 있으면 job 및 instance, 그리고 규칙 요약 |

인시던트 중 메시지 제목은 `FIRING`으로 시작합니다. 그룹이 해제되면 `RESOLVED`로 시작합니다. resolved 알림은 규칙 조건이 해제되었다는 뜻입니다. 예를 들어 모든 클라이언트가 이제 hybrid를 협상한다는 뜻은 아닙니다.

이 경로는 toolkit 알림 이름의 `PQTLS`, `PqTlsLive` 접두사와 일치합니다. 최초 그룹에 30초를 기다리고 이후 변경은 5분 간격으로 묶으며 지속 알림에는 4시간 후 다시 알립니다. 운영자는 이 설정을 조정할 수 있습니다. `continue: true`이면 나중에 일치하는 형제 경로도 알림을 보낼 수 있습니다. fallback 전용으로 사용되는 부모 receiver는 자식 경로가 일치하면 건너뜁니다. 기존 대상도 이 알림을 받아야 한다면 일치하는 형제 경로를 명시적으로 만들거나 적절한 기존 receiver에 Slack 설정을 추가합니다. 병합된 라우팅 트리에서 toolkit 알림과 관련 없는 알림을 각각 확인합니다.

비활성화하려면 Slack 하위 경로와 receiver를 제거한 뒤 reload합니다. 채널을 바꾸려면 새 채널에 승인된 webhook을 만들고 마운트된 secret과 receiver 설정을 업데이트합니다.

<a id="verify-locally"></a>

## 로컬에서 검증

Alertmanager와 amtool을 사용할 수 있는 상태에서 압축을 푼 toolkit 루트에서 실행합니다.

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

이 테스트는 병합된 설정을 검증하고 실제 Alertmanager를 시작한 뒤 API로 합성 알림을 제출하고 로컬 HTTP 서버에 전달된 Slack attachment payload를 검사합니다. 네 소스 모두에 대해 firing 및 resolved 알림을 확인하고 이전 대상을 유지하며 관련 없는 알림은 Slack 전달에서 제외합니다. 테스트는 그룹화 간격을 단축하며 Slack 자격 증명이 필요하지 않습니다. 실제 Slack 전달에는 채널 webhook과 활성화된 배포가 필요합니다.
