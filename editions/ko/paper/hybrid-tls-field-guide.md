# 실행 중인 서비스에서 hybrid TLS 검증

**플랫폼 엔지니어 및 서비스 소유자를 위한 실용 연구 논문**  
2026년 12월 4일 · 표준 및 구현 지침 · 모니터링 toolkit과 독립적

## 초록

서비스는 최신 client와 hybrid 그룹을 협상하면서도 classical 전용 client를 허용할 수 있습니다. 승인된 설정, 검증된 양성 handshake, classical 전용 control 및 요청 수준 관측을 사용해 운영자가 이 정책을 구분하는 방법을 설명합니다. 기본 표준 및 구현 매뉴얼을 NGINX 1.26.3과 OpenSSL 3.5.9의 loopback 테스트와 비교했습니다. 두 정책 모두 양성 검사를 통과했습니다. 두 프로필 matrix에서는 strict listener만 TLS 1.3 classical 전용 control을 거부했습니다. 별도 실험에서는 평평한 그룹 목록의 첫 번째에 hybrid 그룹을 둬도 classical 협상이 가능했습니다. 작업 절차에는 NGINX, OpenSSL 및 shell이 필요합니다.

### 표준이 정하는 내용

| 기관 | 정하는 내용 | 운영자에게 남겨진 결정 |
|---|---|---|
| NIST FIPS 203 [1] | ML-KEM 알고리즘 및 매개변수 집합. | 지원되는 구현 및 적용할 보증 요건 선택. |
| IETF RFC 9846 및 RFC 10024 [2, 3] | TLS 1.3 및 상호 운용 가능한 ECDHE/ML-KEM named group 세 개. | 허용 그룹, client 호환성 및 정책 적용 지점 선택. |
| IANA TLS Supported Groups [4] | wire identifier 및 registry 추천 상태. | 증거에서 unknown 또는 legacy 값을 구별해 유지. |
| NIST IR 8547 및 CSWP 39 Update 1 [5, 6] | 마이그레이션 및 암호 agility 지침. | 의존성 인벤토리, 담당자 지정 및 되돌릴 수 있는 변경 계획. |

검증된 새 handshake는 해당 TLS 구간에서 어떤 키 설정 그룹이 협상됐는지 보여줍니다. 인증서 chain, 서명 알고리즘 및 서비스 identity는 별도 제어입니다. 규제 배포에서는 구체적인 module, 버전 및 운영 모드를 적용 가능한 검증 및 보안 정책에 따라 확인합니다. 협상된 그룹 이름만으로는 그 상태를 입증할 수 없습니다. [1, 3, 7, 8]

**범위.** 이 예제는 HTTPS terminator까지의 새 TCP/TLS 연결을 다룹니다. 배포되어 있다면 QUIC, TLS interception, client certificate, session resumption 및 애플리케이션 authorization 각각에 별도 증거가 필요합니다. 로컬 측정은 특정 build 조합의 동작을 보여줄 뿐 프로덕션 처리량을 추정하지 않습니다.

<!-- page -->

## 1. 각 TLS 구간의 정책 선택

외부 또는 내부에서 접근 가능한 listener를 모두 나열합니다. 각 항목에 DNS 이름, port, TLS 종료 담당자, backend 또는 replica ID, client library, CA bundle, 인증서 담당자 및 rollback 연락처를 기록합니다. browser-CDN 및 CDN-origin 구간을 별도로 표시합니다. origin의 녹색 검사는 browser가 CDN과 무엇을 협상하는지 거의 말해주지 않습니다. health probe, 구형 SDK, service-mesh sidecar 및 batch client를 호환성 인벤토리에 포함합니다. 데이터 민감도와 비밀 유지가 필요한 기간에 따라 우선순위를 정합니다. [5, 6]

호환 client가 대상 그룹을 사용해야 하고 명시된 classical client는 연결을 유지할 수 있어야 하면 **hybrid 우선**을 선택합니다. 승인된 fallback을 모두 기록합니다. 다른 그룹을 쓰는 client를 거부해야 하고 서비스 소유자가 호환성 비용을 받아들이면 **hybrid 필수**를 선택합니다. 공개 route를 바꾸기 전에 staging listener와 canary를 사용합니다. 이는 배포 선택입니다. TLS를 사용하는 새 애플리케이션 protocol에는 RFC 9852의 별도 TLS 버전 지침이 있습니다. [2, 3, 9]

| TLS 1.3 그룹 | 십진수 / 16진수 | IANA 추천 |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

세 그룹은 모두 RFC 10024에 있습니다. IANA의 N은 특수 애플리케이션을 뜻할 수 있습니다. 인식되지 않는 값을 classical로 재분류하지 말고 과거 Kyber draft 그룹을 표준 그룹과 분리합니다. 이 논문은 구체적 대상으로 X25519MLKEM768을 사용합니다. 표준화된 다른 hybrid 중 하나만 지원하는 client는 strict 예제 범위 밖입니다. [3, 4]

### 실제 바이너리 사전 점검

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

build 및 runtime library 버전을 기록합니다. CLI와 server는 서로 다른 library를 링크할 수 있습니다. CLI가 목표 그룹을 나열하는지 확인하고 배포 NGINX build로 설정 검사를 수행하며 실제 연결로 결과를 확인합니다. provider 제한 또는 인증서 선택에 따라 동작하는 조합이 달라질 수 있습니다. 기존 인증서 chain, hostname 및 client 인증 요구사항을 유지합니다. [7, 10, 11, 12]

<!-- page -->

## 2. Canary 설정 및 rollout

아래 조각은 정상 인증서와 private key가 있는 기존 HTTPS 서비스에 넣습니다. 전용 테스트 listener를 쓰거나 해당 주소를 공유하는 기본 server와 모든 virtual host를 맞춥니다. 일부 TLS 지시어는 server name 선택 전에 적용됩니다. 먼저 binary, 설정 경로, prefix 및 명령줄 override를 포함해 서비스 소유자가 NGINX를 시작하는 방식을 확인합니다. [10, 13, 14]

**우선 프로필.** 유효 listener에서 TLS 1.3이 활성화되었는지 확인한 뒤 hybrid 그룹을 독립된 첫 preference tuple에 둡니다. 승인된 프로토콜 최저 버전과 기존 인증서 설정을 유지합니다. 이 예제는 classical fallback 그룹 세 개를 허용합니다.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

OpenSSL 3.5에서 slash는 preference tier를 분리하고 colon은 같은 tier의 구성원을 분리합니다. hybrid를 광고하면서 처음에는 classical key share를 보내는 client는 우선 hybrid를 위한 HelloRetryRequest를 받을 수 있습니다. 해당 handshake에 왕복이 한 번 추가됩니다. 다음 페이지의 control이 이 차이를 검사합니다. [2, 10, 11]

**Strict 프로필.** 새 X25519MLKEM768 교환을 요구하는 전용 관리 listener의 설정 예는 다음과 같습니다.

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

graceful reload 이후 동작을 확인합니다. 기존 연결은 이전 worker에서 끝날 수 있습니다. 새 handshake가 필수라면 이전 또는 새로 저장한 session이 실제 재개 가능한지 테스트합니다. strict 테스트에서 server는 TLS 1.3 ticket 메시지를 보냈지만 재사용 시도는 새 handshake로 대체되었습니다. OpenSSL은 stateful 및 stateless ticket을 구별합니다. [10, 15, 16]

**배포.** 승인된 이전 설정 및 revision을 보존합니다. 배포된 binary, prefix 및 설정 경로로 `nginx -t`를 실행합니다. 성공하면 서비스의 일반 절차로 reload하고 error log를 검사한 다음 canary replica별 새 연결을 테스트합니다. rollback에는 이전 revision 복원, 검증, reload 및 측정 반복이 필요합니다. strict 정책 완화는 담당자와 조정합니다. [13, 14, 15]

<!-- page -->

## 3. 실제 client 협상 결과 입증

Bash에서 예제 값을 인증서 hostname, 직접 운영하는 endpoint의 IP와 port 및 신뢰된 CA 파일로 바꿉니다. replica를 pinning할 때 hostname은 고정합니다. SNI가 virtual host를 선택합니다. hostname 검증이 인증서 identity를 확인합니다. 명시적 오류 반환 옵션은 검증 실패 시 테스트를 종료시킵니다. [7, 17]

```bash
tls_host=api.example.test
tls_peer=192.0.2.10:443
tls_ca=/path/to/trusted-ca.pem
offer() {
  openssl s_client -connect "$tls_peer" -servername "$tls_host" \
    -verify_hostname "$tls_host" -verify_return_error \
    -verifyCAfile "$tls_ca" -brief -no_ign_eof "$@" </dev/null
}

offer -tls1_3 -groups X25519MLKEM768
offer -tls1_3 -groups '*X25519:X25519MLKEM768'
offer -tls1_3 -groups X25519:P-256:P-384
offer -tls1_2 -groups X25519:P-256:P-384
```

행마다 새 process를 사용하고 각 호출의 stdout, stderr 및 종료 코드를 따로 보존합니다. 날짜, 대상, SNI, offer, 인증서 검증, protocol, 그룹 및 TLS alert를 기록합니다. 그룹은 cipher suite와 별도로 보고됩니다. OpenSSL 3.5.9에서 hybrid 실행은 “Negotiated TLS1.3 group”, classical 실행은 “Peer Temp Key”를 표시했습니다. timeout, DNS 오류, 일반 disconnect 또는 인증서 실패만으로는 enforcement 증거가 부족합니다. 초기 TLS alert는 발신자를 인증하지 않으므로 같은 경로의 검증된 양성 control과 함께 확인합니다. [2, 7, 11, 17]

| 새 client offer | 우선 canary, TLS 1.2 허용 | Strict canary |
|---|---|---|
| TLS 1.3 hybrid만 | 검증된 hybrid | 검증된 hybrid |
| TLS 1.3 모두, X25519 share 먼저 전송 | 검증된 hybrid | 검증된 hybrid |
| TLS 1.3 classical만 | 검증된 X25519 | handshake 실패, alert 40 |
| TLS 1.2 classical만 | 검증된 X25519 | protocol version, alert 70 |

이는 테스트 build에서 측정한 결과입니다. server 목록이 colon만 쓰는 별도 control에서는 둘째 행이 X25519를 협상했습니다. SNI를 고정했을 때 잘못된 검증 hostname은 identity 확인에 실패했습니다. 상호 사용 가능한 ECDHE 그룹이 없는 TLS 1.2 listener도 TLS 1.2 offer를 alert 40으로 거부했습니다. 버전이 비활성화되었다고 선언하기 전에 유효 protocol 설정을 확인합니다. IP family, client stack 및 replica를 바꿔 반복합니다.

<!-- page -->

## 4. 트래픽, drift 및 복구 관찰

**요청.** `http` scope에 간단한 log format을 추가하고 TLS listener에서 참조합니다. 새 `access_log` 설정이 상속된 값을 덮어쓰면 서비스의 일반 access log를 명시적으로 보존합니다. 실제 logging location을 테스트합니다. 레코드는 관측 구간에서 로그에 남은 완료 요청 하나를 뜻합니다. keep-alive로 handshake 하나에 여러 record가 생길 수 있습니다. 거부된 handshake는 record를 만들지 않을 수 있습니다. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

선택된 `$ssl_curve` 필드를 사용합니다. `$ssl_curves`는 client가 제시한 그룹을 설명합니다. 알려진 client의 완료 요청으로 로그를 확인합니다. 이름뿐 아니라 16진수 ID도 허용합니다. 테스트 NGINX는 hybrid를 `0x11ec`로 기록했습니다. `$ssl_session_reused`로 재개 요청을 별도 분류합니다. 보고된 그룹은 이전 handshake의 그룹일 수 있습니다. 누락 필드, unknown ID, 문법 오류, classical 및 인식된 hybrid를 구분합니다. process uptime과 별도로 log freshness와 counter 변화를 모니터링합니다. 선택적인 `buffer=4k flush=1s`는 쓰기를 합쳐 노출을 지연합니다. 측정된 요청량에 맞춰 rotation과 보존 기간을 정합니다. [4, 10, 18]

**Drift.** listener와 replica별 예상 정책을 기록합니다. 동일한 binary, prefix, 설정 경로 및 시작 flag를 사용합니다. 성공한 `nginx -T` 출력과 같은 prefix의 승인 설정을 비교합니다. 정확한 digest는 주석과 파일 이름이 바뀌어도 달라집니다. 원본 dump는 비공개로 유지합니다. 명령 성공 후에만 hash합니다. matrix를 사용해 실시간 동작도 별도로 테스트합니다. 디스크 fingerprint 변경과 일치하는 handshake는 reload 대기 중인 편집일 수 있습니다. strict listener에서 디스크는 일치하지만 검증된 classical 성공이 나오면 조치가 필요한 drift입니다. replica 선택, reload 오류 및 이전 worker를 확인합니다. 다른 replica의 timestamp와 성공 검사는 빠진 증거를 대신하지 못합니다. [13, 15]

**운영.** 서비스 수준 목표가 요청인지 handshake인지 결정합니다. classical-share 알림 분모에는 분류된 요청을 사용하고 증거 coverage는 별도로 추적합니다. 운영 환경에 맞게 최소 트래픽, 유지 시간 및 freshness를 설정합니다. 처음 확인된 정책 위반을 보존합니다. transient transport 오류는 제한된 지연으로 재시도하고 시도 기록을 유지하며 “inconclusive”를 표시합니다. alert 복구는 최신의 귀속 가능한 증거를 요구해야 합니다. [19]

**승격 기록.** 승인 revision, binary, trust 설정, peer별 matrix, 요청 수 및 coverage를 저장합니다. 대표 부하에서 rollback, 장기 연결, session 재사용, client 호환성 및 latency를 시험합니다. session 테스트에는 보호된 임시 파일을 사용하는 `s_client -sess_out` 및 `-sess_in`을 쓰고 New/Reused 결과를 확인합니다. 재개 가능한 양성 control도 포함합니다. 저장된 session 자료는 민감하게 취급합니다. [16, 17]

<!-- page -->

## 5. 감사 가능한 기록 수동 작성

**검토된 디스크 설정 비교.** Bash에서 서비스와 같은 binary, prefix, config 및 권한을 사용합니다. 정상으로 알려진 canary에서 한 번 실행합니다. 설정과 handshake 결과 검토 후 출력 digest를 승인 revision과 함께 저장합니다. 이후 검사는 승인 값을 별도로 보존하고 명령을 반복합니다. stdout만 hash합니다. NGINX 진단은 stderr로 갑니다. Bash `pipefail`은 설정 dump 실패를 전달합니다. [13]

```bash
set -o pipefail
nginx_bin=/usr/sbin/nginx
nginx_prefix=/etc/nginx/
nginx_conf=/etc/nginx/nginx.conf
disk_digest() {
  "$nginx_bin" -p "$nginx_prefix" -c "$nginx_conf" -T |
    sha256sum | cut -d ' ' -f 1
}
if digest=$(disk_digest); then
  printf '%s\n' "$digest"
else
  printf '%s\n' 'Disk check inconclusive' >&2
fi
```

일치하는 digest는 같은 경로의 설정 텍스트를 다룹니다. 참조 인증서 내용, process가 로드한 버전 및 외부 terminator identity는 별도 확인이 필요합니다. 선택적 NGINX 1.31.5+ Control API가 활성화된 build에서는 승인된 로컬 운영자가 `GET /1/control/config`로 master의 메모리 설정을 비교할 수 있습니다. socket 권한 및 민감한 응답에 주의합니다. 이전 테스트 build에는 이 기능이 없었습니다. [13, 20]

**제한된 요청 표본 집계.** 이전 페이지의 세 열 형식은 listener 하나에 대한 종료된 구간, 예를 들어 rotation 및 flush가 끝난 로그 segment를 사용합니다. 이 명령은 전체 그룹 허용 목록을 가정하지 않고 protocol, 협상 그룹 및 재사용 상태를 묶습니다.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

누락값, 잘못된 record 및 인식되지 않는 이름이 있는 행을 명시적으로 기록합니다. IANA를 사용해 그룹 ID를 정규화한 뒤 classical 요청 수를 인식된 classical 및 hybrid 요청 수의 합으로 나눕니다. 분류된 count와 전체 count도 그 비율과 함께 기록합니다. 분모가 0이면 트래픽 부족으로 보고합니다. 합성 검증 HTTP 요청은 log 경로가 새 관측을 기록하는지도 독립적으로 확인할 수 있습니다. [4, 10, 18]

**테스트 경로마다 한 행 유지.** revision, binary 및 provider 버전, 시각, replica/IP, SNI, offer, chain/hostname 결과, 선택된 version 및 그룹 또는 실패 사유를 저장합니다. 변경 시 전후 결과, 운영자 결정 및 rollback revision을 추가합니다. 이 기록으로 다음 엔지니어가 정책 변경과 client 또는 route 변경을 구별할 수 있습니다.

<!-- page -->

## 참고 자료 및 방법

출처는 2026년 12월 4일 확인했습니다. 운영자 권장사항은 표준, 공급업체 동작 및 명시된 loopback 제어를 종합합니다. RFC 요구사항, 구현 동작 및 로컬 정책 선택은 적용 범위가 다릅니다. 이 문서는 기본 출처와 내부 적대적 검토를 기반으로 한 기술 현장 가이드입니다.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). ML-KEM 표준, 2024년 8월. 발행 페이지에 해당 errata가 연결되어 있습니다.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, 2026년 7월, Standards Track. 4.1–4.4절은 협상과 인증을 다룹니다. RFC 8446을 대체합니다.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Hybrid key agreement mechanism, 2026년 8월, Standards Track. 4–7절은 그룹, 문맥, 보안 및 할당을 다룹니다.
4. [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). Registry 항목 4587–4589 및 과거 draft 항목.
5. [NIST IR 8547, final](https://csrc.nist.gov/pubs/ir/8547/final). 포스트 양자 암호 표준으로의 전환, 2026년 10월.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). 암호 agility 구현을 위한 고려사항, 2026년 6월.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). TLS의 서비스 identity, 2023년 11월, Standards Track. 4–6절.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). 검증된 모듈과 공개 보안 정책.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). TLS를 쓰는 새 protocol은 TLS 1.3을 요구해야 함, 2026년 7월, BCP 195.
10. [NGINX HTTP SSL module](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). 그룹 선택, 협상 및 offer 변수, protocol, ticket 및 session 지시어.
11. [OpenSSL 3.5 그룹 설정](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). 그룹 tuple, 우선순위 및 초기 key share.
12. [OpenSSL 3.5 목록](https://docs.openssl.org/3.5/man1/openssl-list/). 지원 그룹 목록.
13. [NGINX 명령줄 매개변수](https://nginx.org/en/docs/switches.html). config, prefix, 테스트 및 dump flag.
14. [NGINX virtual server 선택](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). 주소, 기본 server 및 SNI 선택 단계.
15. [NGINX 제어](https://nginx.org/en/docs/control.html). reload 검증, worker 전환 및 실패한 변경.
16. [OpenSSL 3.5 SSL 옵션](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). TLS 1.3 session ticket 및 SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). peer 검증, SNI, 그룹, session 입출력 및 결과 확인.
18. [NGINX HTTP log module](https://nginx.org/en/docs/http/ngx_http_log_module.html). 요청 logging, location 선택, buffering 및 flush 동작.
19. [Prometheus query function](https://prometheus.io/docs/prometheus/latest/querying/functions/). counter 증가, 누락 sample 및 범위 window. 이 논문의 alert 임계값은 운영자 선택입니다.
20. [NGINX Control API](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). 1.31.5에 도입된 선택적 메모리 내 설정 및 reload 인터페이스.
