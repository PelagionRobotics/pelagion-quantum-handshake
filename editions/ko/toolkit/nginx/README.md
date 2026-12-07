# NGINX HTTPS endpoint에서 hybrid 키 교환 활성화

서비스 소유자는 TLS를 종료하는 NGINX 인스턴스를 설정해 새 연결의 협상 방식을 바꿀 수 있습니다. 애플리케이션은 어떤 언어로든 작성할 수 있습니다. 공개 TLS가 CDN 또는 관리형 load balancer에서 종료된다면 클라이언트 방향 연결을 변경하도록 해당 서비스를 설정합니다. NGINX origin 프로필은 그 origin에 도달하는 연결에만 적용됩니다.

두 선택적 프로필은 OpenSSL의 TLS 구현을 사용합니다. collector는 각 프로필과 함께 또는 독립적으로 실행할 수 있습니다.

| Endpoint 정책 | Hybrid 지원 TLS 1.3 클라이언트 | 클래식 전용 클라이언트 |
|---|---|---|
| [Hybrid 우선](policies/prefer-hybrid.conf) | 클라이언트가 광고하면 전체 handshake에서 X25519MLKEM768을 우선합니다. 클라이언트가 처음에 클래식 key share만 보낸 경우 재시도로 handshake 왕복이 한 번 추가될 수 있습니다. | endpoint의 프로토콜, 인증서 및 cipher 정책에 따라 허용된 클래식 그룹(X25519, P-256 또는 P-384)으로 연결할 수 있습니다. |
| [Hybrid 필수](policies/require-hybrid.conf) | TLS 1.3과 X25519MLKEM768이 필요합니다. 이 프로필은 무상태 티켓, 세션 캐시, 조기 데이터를 비활성화합니다. 테스트한 리스너는 여전히 티켓 메시지를 보냈으며, 세션 재개를 시도할 때마다 새로운 전체 핸드셰이크가 이루어졌습니다. HTTP keep-alive를 사용하면 한 연결에서 여러 요청을 보낼 수 있습니다. | HTTP 전에 TLS handshake가 실패합니다. TLS 1.2 클라이언트와 다른 hybrid 그룹만 지원하는 클라이언트에도 적용됩니다. |

**공개 API**는 staging에서 우선 정책으로 시작합니다. SDK, health check 및 gateway를 클라이언트 호환성 테스트에 포함합니다. 이 프로필은 특정 fallback 그룹 목록을 설정하므로 다른 그룹에 의존하는 클라이언트를 확인합니다. **관리되는 클라이언트 집합을 둔 내부 API**는 클라이언트를 확인한 후 필수 정책을 사용합니다. 정상적인 graceful reload 중에는 이미 설정된 연결이 계속 유지될 수 있습니다.

## 프로필 적용

1. X25519MLKEM768을 지원하고 OpenSSL 3.5+에 연결된 NGINX HTTP SSL 빌드를 사용합니다. `nginx -V`를 확인합니다. 별도로 설치된 openssl 명령은 다른 TLS 라이브러리를 사용할 수 있습니다. 패키지 테스트는 실제 NGINX 바이너리를 실행합니다.
2. `nginx/policies/`에서 선택한 파일을 `/etc/nginx/pqtls/policies/`와 같이 배포가 관리하는 디렉터리에 복사합니다. HTTPS `server` 블록에 include 하나를 추가합니다. 예를 들면 다음과 같습니다.

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   강제하려면 `require-hybrid.conf`를 선택합니다. 같은 설정 수준에서 중복되는 TLS 지시어를 병합해 각 지시어가 한 번만 나타나게 합니다. 그룹 정책이 충돌하는지 상속된 `ssl_conf_command` 설정을 살펴봅니다. 필수 프로필에는 전용 TLS listener를 사용하거나 기본 서버를 포함해 해당 listener를 공유하는 모든 virtual host를 구성하고 테스트합니다. 의도하지 않은 평문 경로나 다른 ingress 경로로도 애플리케이션에 접근할 수 없는지 확인합니다.
3. `nginx -t`로 검증하고 평소 배포 절차로 reload한 뒤 새 연결을 테스트합니다. 롤백하려면 이전 지시어를 복원하고 검증과 reload를 반복합니다. toolkit에 포함된 프로필은 비활성 상태입니다.

## 배포된 정책 검증

적절한 trust root를 사용해 `pqtls-check https://your-host --require-hybrid`를 실행하면 해당 클라이언트 경로에서 hybrid handshake가 성공하는지 확인할 수 있습니다. 이 양성 검사는 두 프로필 모두에서 통과할 수 있습니다. 엄격한 적용 여부를 검증하려면 클래식 전용 클라이언트도 테스트합니다. 양성 검사와 같은 hostname, 인증서 검증 및 네트워크 경로를 사용합니다. 엄격 endpoint에서 TLS handshake가 거부되는지 확인합니다. DNS 실패, TCP 거부 또는 인증서 오류는 다른 결과입니다.

collector는 완료되어 로그에 기록된 요청의 그룹을 보고합니다. 테스트된 설정에서는 HTTP 전에 거부된 handshake가 access log 레코드를 만들지 않습니다. 거부된 클라이언트 수를 알아야 한다면 terminator의 handshake 수준 telemetry를 사용합니다. 어느 프로필도 포스트 양자 인증서 서명 또는 애플리케이션 계층 보호를 제공하지 않습니다. 일반적인 배포 절차에 따라 endpoint의 인증서 체인, 인증 및 권한 부여를 유지합니다.

## 이후 정책 변경 감지

[디스크 및 runtime drift 검사](DRIFT.md)를 사용해 검토된 기준선과 실행 중인 endpoint의 실제 동작을 비교합니다.

## 로컬 테스트 재현

toolkit 루트에서 그룹을 인식하는 Python 3.15+, OpenSSL 3.5+ CLI 및 호환되는 NGINX를 사용합니다.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

테스트는 패키지에 포함된 각 설정을 검증하고 RSA 및 ECDSA P-256 테스트 인증서로 loopback에서 격리된 NGINX를 실행합니다. hostname과 인증서 신뢰를 확인하고 클라이언트에서 협상된 그룹을 점검하며 어떤 요청이 HTTP handler에 도달했는지 확인합니다. hybrid 전용 클라이언트, hybrid를 광고하지만 처음에는 클래식 key share만 보내는 클라이언트, 클래식 전용 TLS 1.3 클라이언트, TLS 1.2 클라이언트를 다룹니다. 이 검사는 전체 handshake를 다룹니다. 프로덕션 성능, 다른 TLS terminator 및 QUIC은 별도 측정이 필요합니다.

[OpenSSL 그룹 우선순위](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX HTTPS 설정](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [NGINX virtual server 선택](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
