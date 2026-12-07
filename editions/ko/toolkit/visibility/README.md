# 대시보드 및 배포 보고서

## 실시간 Grafana 대시보드

Docker Compose와 Python 3가 설치된 Linux 호스트에서 압축을 푼 toolkit 디렉터리에서 `sh visibility/start.sh`를 실행합니다. `visibility/.env`의 초기 암호를 사용해 `admin`으로 로그인합니다. `http://127.0.0.1:3000/d/pqtls-overview`에서 **TLS migration evidence**(TLS 마이그레이션 증거)를 엽니다. 시작 스크립트는 loopback에서 Grafana, Prometheus 및 텍스트 파일 exporter를 설정합니다. 환경 파일을 비공개로 유지하세요. 영구 볼륨은 Grafana와 Prometheus 데이터를 보존합니다. 스택을 중지하려면 visibility 디렉터리에서 `docker compose stop`을 실행합니다.

NGINX와 함께 같은 호스트에서 Rust collector를 시작합니다. 기본 scrape 주소는 `127.0.0.1:9469`입니다. `visibility/prometheus/collectors.json`에서 service/environment 레이블을 설정하고 `visibility/prometheus/expected.rules.yml`에서 예상 검사를 설정합니다. fixture, endpoint 및 drift 스냅샷을 `visibility/snapshots/`의 별도 `.prom` 파일로 보내거나, 시작 전에 `PQTLS_SNAPSHOT_DIR`을 읽을 수 있는 기존 디렉터리로 지정합니다. 스냅샷을 만들 때 동일한 서비스와 환경을 사용하세요. 규칙을 편집한 뒤 Prometheus를 다시 시작합니다. 예제 인벤토리는 uploads-api/staging입니다.

대시보드는 fixture와 endpoint 관측값, 디스크/runtime 차이, 증거의 경과 시간, 실시간 트래픽, 클래식 방식 비율, 소스/scrape 상태, 누락된 예상 검사를 표시합니다. 각 패널은 설정된 소스의 증거를 필요로 합니다. 기존 Grafana 인스턴스에서는 이 디렉터리의 `grafana/dashboards/pqtls.json`을 가져오고 UID가 `pqtls-prom`인 Prometheus 소스를 구성한 뒤 scrape 작업과 인벤토리 규칙을 Prometheus에 병합합니다. 제공된 compose 설정의 loopback URL은 Linux 호스트 네트워킹을 전제로 합니다.

## 배포당 HTML 하나와 PDF 하나

ReportLab을 포함한 reports extra와 함께 wheel을 설치합니다. 동일한 배포에서 다음 파일을 새 증거 디렉터리에 모읍니다. 실패한 검사도 포함해 원래 프로세스 종료 코드를 보존합니다. 선택적 소스는 모두 생략할 수 있으며, 생략 항목은 두 보고서에 나타납니다.

| 소스 | 입력 파일 |
|---|---|
| Fixture | pytest의 `fixture.prom` 및 pytest 종료 코드가 담긴 `fixture.exit` |
| Endpoint probe | `probe.prom`, `probe.exit`; 선택적으로 stdout의 `probe.json` |
| Drift 검사 | `drift.prom`, `drift.exit`; 선택적으로 stdout의 `drift.json` |
| Collector | 의도한 collector에서 성공적으로 scrape한 `collector.prom` 및 캡처 시각을 Unix 초로 담은 `collector.time` |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

브라우저에서 `report.html`을 열고, `report.pdf`를 공유하거나 `report.json`을 확인합니다. 출력 디렉터리는 새 디렉터리여야 합니다. 완료된 보고서에도 증거 누락, 오래된 증거 또는 불완전한 증거가 표시될 수 있습니다. 보고서 명령의 상태는 아티팩트 생성 결과를 나타내며, 파이프라인 정책은 원래 검사들의 상태로 결정합니다. 기본 최신성 기간은 1,800초입니다. `--max-age`로 기간을 바꾸고 `--since`로 특정 배포 시각 이후에 수집된 증거를 요구합니다. collector 카운트는 현재 프로세스 수명 동안의 값입니다. 트래픽 변화를 보려면 Grafana의 시간 구간 패널을 사용합니다.

GitLab에서는 패키지에 포함된 `.pqtls-check` 템플릿을 확장하는 job에 `PQTLS_REPORTS=1`을 설정하고 runner 이미지에 reports extra를 설치합니다. job은 보존되는 `pqtls-result/` 아티팩트 아래에 HTML, PDF 및 JSON을 씁니다. 같은 배포를 위한 신뢰된 fixture, drift 및 collector job의 아티팩트 디렉터리를 `PQTLS_EXTRA_EVIDENCE`로 지정합니다. endpoint 증거는 job이 직접 수집합니다. 템플릿과 예제 보고서는 외부 workspace로 메시지를 보내지 않습니다.
