# pytest-pqtls

버전 0.8.0에는 [실시간 대시보드와 배포별 보고서](visibility/README.md)가 추가되었습니다.

버전 0.7.0은 [설정 가능한 재시도, batch, stream 및 내구성 있는 이벤트 큐](execution/README.md)를 추가합니다. 이름이 지정된 pytest suite, 배포 probe 및 drift 검사를 inline으로 실행하거나 로컬 worker에 제출합니다. 기존 명령은 각각 독립적으로 계속 사용할 수 있습니다.

[선택적 NGINX drift 검사](nginx/DRIFT.md)는 검토한 설정 fingerprint를 디스크 파일과 비교하고 endpoint가 수락하는 항목을 별도로 확인합니다. 정상 클라이언트가 여전히 hybrid를 협상해도 필수 endpoint가 클래식 연결을 조용히 허용하는 경우를 감지합니다. 기존 Prometheus 및 선택적 Slack 알림과 통합됩니다.

| 알아야 할 내용 | 실행 항목 | 증거 |
|---|---|---|
| 애플리케이션의 실제 HTTP client가 X25519MLKEM768을 협상할 수 있나요? | pytest fixture `pq_tls_server`. client를 해당 URL로 보내고 임시 CA를 신뢰합니다. | 완료된 테스트 요청의 그룹 및 fixture가 관측한 실패 handshake. |
| 배포된 TLS endpoint가 probe와 어떤 값을 협상하나요? | 동일한 wheel을 설치하고 `pqtls-check https://your-host`를 실행합니다. | 검증된 TLS 1.3 handshake 하나. probe는 HTTP 요청을 보내지 않습니다. |
| 이 NGINX 배포의 client는 무엇을 사용하나요? | HTTPS access log 옆에서 `pqtls-collector`를 실행하고 `/metrics`를 scrape합니다. | 해당 TLS terminator에서 협상된 그룹 분류별 요청 수. |

설정하려면 아래 [fixture 예제](#run-the-demo), [probe 및 telemetry 가이드](monitoring/README.md) 또는 [collector 빠른 시작](collector/README.md)을 따릅니다. 결과 비교, suite 재현 및 테스트 한계는 [검증 가이드](TESTING.md)를 참조합니다.

<a id="run-the-demo"></a>

## 데모 실행

아카이브를 풀고 `pytest-pqtls` 디렉터리에서 다음 명령을 실행합니다. 가장 간단한 설정은 hybrid 그룹이 있는 OpenSSL 3.5+에 연결된 Python 3.15+입니다.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

PowerShell에서는 `.venv\Scripts\Activate.ps1`로 환경을 활성화합니다. plugin은 pytest entry point를 통해 등록됩니다. 소스에서 설치하려면 `python -m pip install .`도 사용할 수 있습니다.

예상 결과는 업로드 통과와 `{'X25519MLKEM768': 1}`입니다. POSIX shell에서 *같은* 테스트의 회귀를 보이려면 다음을 실행합니다.

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

이 명령은 의도적으로 종료 코드 1을 반환합니다. 업로드는 200을 반환한 뒤 fixture가 관측한 클래식 그룹을 보고합니다. PowerShell에서는 pytest 전에 `$env:PQTLS_DEMO_CLASSICAL = "1"`을 설정하고 끝난 뒤 `Remove-Item Env:PQTLS_DEMO_CLASSICAL`로 제거합니다.

## 애플리케이션의 실제 Python runtime 사용

앱이 이전 Python 버전을 사용한다면 앱의 테스트 환경에 wheel을 설치합니다. helper는 별도의 호환 interpreter를 사용하도록 지정합니다. 서버만 해당 interpreter에서 실행됩니다.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON`은 CI job에서 같은 경로를 설정합니다. 앱 interpreter는 Python 3.10+에서 plugin을 로드할 수 있으며 양성 데모가 통과하려면 hybrid 그룹을 지원해야 합니다. 앱 runtime에 hybrid 지원이 없으면 assertion 실패가 예상 결과입니다. 개발 머신에 helper를 설치하는 한 방법은 `uv python install 3.15`를 실행한 뒤 `uv python find 3.15`의 경로를 사용하는 것입니다.

## 기존 테스트에 추가

애플리케이션의 일반 client와 새 연결을 사용합니다. fixture의 base URL과 임시 CA를 앱이 이미 사용하는 설정 경로로 전달합니다. 기존 key-exchange 설정을 유지합니다. 이 예제는 해당 옵션을 받는 client factory가 이미 있다고 가정합니다.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

fixture는 어떤 경로에서도 GET 및 고정 길이 POST를 수락하고 HTTP/1.x로 `200 ok`를 반환합니다. client는 loopback에 직접 연결할 수 있어야 하고 fixture CA를 신뢰해야 합니다. 애플리케이션별 응답, HTTP/2 또는 chunked upload가 필요한 테스트에는 확장이 필요합니다. 각 fixture 인스턴스는 자체 포트, CA, helper 및 관측값을 가집니다. 응답 후 연결을 닫고 요청 본문은 폐기합니다.

| 결과 | 의미 |
|---|---|
| 통과 | 요청 하나 이상이 완료되었고 관측한 요청 포함 연결마다 대상 hybrid 그룹을 협상했습니다. assertion은 그룹 수를 반환합니다. |
| 클래식 그룹 보고 | 클래식 key exchange로 HTTP 요청이 성공했습니다. client TLS 라이브러리 및 설정된 그룹을 확인합니다. |
| 완료 요청 없음, handshake 오류 또는 그룹 누락 | fixture에 신뢰할 만한 증거가 없습니다. assertion이 실패하고 이유를 보고합니다. |
| helper 설정 오류 | 선택한 interpreter, 연결된 OpenSSL 및 사용 가능한 그룹을 확인합니다. |

이는 테스트에서 사용한 연결을 측정합니다. 프로덕션 load balancer 또는 proxy는 다른 그룹을 협상할 수 있습니다. 임시 CA는 일반적인 인증서 서명을 사용합니다. 프로덕션 트래픽, 포스트 양자 서명 및 다른 애플리케이션 프로토콜은 각각 별도 검사가 필요합니다.

## 프로토타입 테스트 재현

pytest와 같은 환경에 추가 테스트 의존성을 설치한 뒤 실행합니다.

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

테스트는 urllib 및 HTTPX, hybrid 및 클래식 client, 혼합 연결, 요청 없음, 인증서 거부, 설정 실패 및 assertion 후 teardown을 다룹니다. 예제는 일반 client 기본 설정으로 업로드를 실행합니다. 포함된 wheel을 다시 만들려면 `python -m pip wheel --no-deps . -w dist`를 실행합니다.
