# 설정 및 runtime 정책 drift 감지

배포된 NGINX listener가 승인된 TLS 정책을 계속 따르는지 확인하려면 `pqtls-drift`를 사용합니다. hybrid 협상은 우선 프로필과 필수 프로필 모두에서 성공할 수 있습니다. 이 검사는 NGINX 파일을 승인된 fingerprint와 비교하고 클래식 전용 offer를 포함한 새 TLS 연결로 실행 중 endpoint를 테스트합니다. HTTP 요청을 보내지 않으며 NGINX를 reload하거나 정책을 수정하지 않습니다.

## 기준선 한 번 승인

toolkit wheel을 checker에 설치하고 runtime 테스트에 hybrid 지원 OpenSSL 3.5+와 연결된 Python 3.15+를 사용합니다. checker에는 배포를 검증할 때 사용한 것과 동일한 NGINX 실행 파일, 주 설정, prefix, 권한 및 파일 시스템 뷰가 필요합니다. 인스턴스가 사용자 정의 prefix를 사용하면 `--prefix`를 설정합니다. 소유한 listener의 HTTPS origin을 선택합니다.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

검토 완료된 정상 배포 또는 같은 경로에 마운트된 동등한 빌드에서 후보를 생성합니다. 의도한 정책, endpoint 및 digest를 검토합니다. 정상으로 알려진 listener에 대해 검사를 실행한 다음 승인한 JSON을 버전 관리 또는 읽기 전용 배포 아티팩트에 저장합니다. 승인 파일 교체는 별도의 운영자 작업입니다. 예약 검사는 승인 파일을 읽기만 합니다. 의도한 변경은 새 후보를 검토한 뒤 승인합니다.

JSON에는 origin, 예상 프로필, schema 버전 및 성공한 `nginx -T` 전체 출력의 SHA-256이 들어갑니다. 설정 덤프는 포함되지 않습니다. fingerprint는 주 설정 및 include된 설정 텍스트, 파일 이름과 순서를 포함합니다. 주석 또는 무관한 NGINX 지시어를 편집해도 디스크 drift로 표시됩니다. 참조된 인증서/키 내용, 외부 환경 및 대체 프로세스 시작 플래그는 fingerprint 범위 밖입니다. 설정이 없거나 유효하지 않으면 디스크 결과는 inconclusive입니다. [NGINX 명령줄 참조](https://nginx.org/en/docs/switches.html)

## 배포 후 및 주기적으로 실행

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

private trust root에는 `--ca-file /path/to/private-ca.pem`을 추가합니다. 특정 replica를 확인하려면 `--connect-ip 192.0.2.10`을 추가합니다. 클라이언트는 SNI와 인증서 검증에 승인된 origin의 hostname을 계속 사용합니다. 각 실행은 offer 대상 IP 하나를 선택합니다. load balancer는 TCP 연결마다 다른 backend를 선택할 수 있습니다. replica별 보장을 원하면 관련 backend를 각각 직접 대상으로 지정하고 metric 식별자와 파일을 분리합니다. 검사 경로는 대상 listener에서 TLS를 종료해야 합니다.

| 디스크 | Runtime | 해석 |
|---|---|---|
| 일치 | 일치 | 디스크 fingerprint가 일치하고 샘플링한 handshake가 예상대로 동작했습니다. |
| drift | 일치 | 파일이 바뀌었습니다. reload 대기 중인 편집, 무관한 편집 또는 probe 범위 밖의 동작일 수 있습니다. |
| drift | drift | 파일이 바뀌었고 샘플링한 handshake가 선언된 정책과 모순됩니다. |
| 일치 | drift | 파일은 기준선과 일치하지만 접속한 endpoint의 동작은 다릅니다. 로드된 worker, rollout 상태 및 실제 TLS 종료 지점을 확인합니다. |
| inconclusive | 임의 | 디스크 검사가 설정을 읽거나 검증하지 못했습니다. 기준선을 읽을 수 있으면 runtime 증거는 계속 제공됩니다. |
| 임의 | inconclusive | 연결, 신뢰 또는 runtime capability 실패 등으로 probe가 신뢰할 만한 결과를 얻지 못했습니다. |

JSON에는 전체 결과, 별도의 디스크/runtime 결과 및 사용 가능한 offer별 증거가 포함됩니다. 종료 코드 0은 두 검사 모두 일치함, 1은 확인된 차이가 하나 이상 있음, 2는 증거가 부족하거나 호출이 유효하지 않음을 뜻합니다. 한 차원이 inconclusive여도 확인된 차이가 있으면 그 결과가 우선합니다.

### Runtime 테스트가 확인하는 내용

두 프로필 모두 hybrid를 광고하지만 처음에는 클래식 key share를 보내는 검증된 TLS 1.3 클라이언트를 테스트합니다. 예상 선택은 X25519MLKEM768입니다. 또한 X25519, P-256 및 P-384를 제공하는 클래식 전용 TLS 1.3 클라이언트도 테스트합니다. 우선 endpoint는 해당 클라이언트를 제공해야 합니다. 필수 endpoint는 거부해야 합니다. 필수 프로필에서는 TLS 1.2 시도도 수행합니다. 이 endpoint에서 검증된 클래식 또는 TLS 1.2 성공은 정책 불일치의 직접 증거입니다.

예상되는 거부의 경우 checker는 접속 경로에서 받은 특정 TLS handshake-failure 또는 protocol-version alert를 허용합니다. 통과 판정에는 검증된 양성 제어도 필요합니다. timeout, DNS 실패, 연결 종료 또는 인증서 검증 실패는 증거 부족을 뜻합니다. TLS 거부만으로는 거부 peer를 인증하거나 정확히 어떤 지시어가 거부했는지 확인할 수 없습니다. 결과는 이 offer로 수행한 새 전체 handshake에 적용됩니다. 모든 그룹 조합, 세션 재개 또는 애플리케이션 계층 동작을 전부 검사하지는 않습니다.

## 알림 및 복구

기존 runner에서 예를 들어 10분마다 검사를 예약하고 Prometheus에 `monitoring/pqtls.rules.yml`을 로드합니다. 누락 실행 알림이 필요하면 기존 인벤토리의 예상 service/environment에 `check: policy_drift`를 등록합니다. 포함된 snapshot 최신성 기간은 30분입니다. fixture 및 endpoint probe와 별도의 metrics 파일을 사용합니다.

- `PQTLSPolicyDrift`는 최근 확인된 불일치에 대해 발생하며 `dimension="disk"` 또는 `dimension="runtime"`을 표시합니다.
- `PQTLSPolicyDriftInconclusive`는 해당 차원의 증거가 부족한 최근 검사를 알립니다.
- `PQTLSCheckMissing`은 등록된 검사가 최신 snapshot을 더 이상 생성하지 않는 경우를 다룹니다.

[선택적 Slack 경로](../monitoring/slack/README.md)는 새 알림 이름을 처리합니다. 업그레이드할 때 Prometheus 규칙과 Slack 조각을 모두 업데이트합니다. 최근의 일치하는 실행은 해당 차원의 drift 조건을 해제합니다. 복구 알림과 함께 최신성 및 inconclusive 알림을 확인합니다.

편집, reload, 되돌리기 및 복구 순서를 재현하려면 호환되는 interpreter에 wheel을 설치하고 toolkit 루트에서 `python nginx/test_drift.py --nginx /usr/sbin/nginx`를 실행합니다. 테스트는 임시 로컬 NGINX 인스턴스만 변경합니다.
