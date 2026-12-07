# Guía de validación del toolkit TLS · 0.8.0

## Cómo interpretar las tres mediciones

| Herramienta | Origen de observación | Qué significa un resultado positivo | Qué no demuestra |
| --- | --- | --- | --- |
| `pq_tls_server` | Grupo del servidor en GET o POST de longitud fija completados contra un servidor loopback temporal. | Se completó al menos una solicitud, todos los grupos observados fueron X25519MLKEM768 y el fixture no registró errores de handshake. | Si el CDN de producción usa ese grupo. |
| `pqtls-check` | Un handshake TLS 1.3 con certificado y nombre verificados, iniciado por la sonda. | El endpoint seleccionó X25519MLKEM768 entre las ofertas de la sonda en esa ruta. | Si el cliente de aplicación ofrece lo mismo o si su solicitud HTTP funciona. |
| `pqtls-collector` | Registros de acceso dedicados en el terminador TLS NGINX. | Cada incremento `hybrid` es una solicitud HTTPS cuyo grupo registrado coincide con la lista híbrida permitida del colector. | Clientes o handshakes únicos, ni tráfico en una conexión CDN no observada. |

**Ejemplo:** fixture y sonda pueden informar híbrido mientras el colector cuenta solicitudes clásicas. Ambos tests usaron clientes compatibles con híbrido; otros clientes que llegan al mismo terminador pueden negociar X25519. Comprueba la conexión observada y la población de clientes antes de interpretar una discrepancia.

Fixture y sonda apuntan a X25519MLKEM768. El colector también reconoce SecP256r1MLKEM768 y SecP384r1MLKEM1024, y el ID hexadecimal TLS de los tres grupos híbridos. La evidencia ausente sigue visible como `inconclusive` en las herramientas Python y como métricas separadas `missing`, `unknown` o registro inválido en el colector.

## Casos reproducibles

| Componente y caso | Evidencia esperada | Cómo se probó |
|---|---|---|
| Fixture: GET con query, POST vacío y POST de 140.000 bytes | Dos conexiones nuevas por caso producen dos observaciones híbridas; el cuerpo grande se lee en varias partes. | Cliente HTTP de aplicación → ayudante TLS real en loopback. |
| Fixture: rechazo HTTP | PUT y carga fragmentada reciben 501; Content-Length negativo recibe 400. No aportan evidencia de solicitud completada. Una carga válida posterior aporta una observación. | Cliente HTTPS de biblioteca estándar y ayudante. |
| Fixture: TLS fallido/inactivo | Cliente solo TLS 1.2 deja error; handshake exitoso sin HTTP no suma grupo; fixture inactivo exporta resultado inconcluso. | TLS real, pytest separado y comprobación del archivo métricas. |
| Fixture: grupos mixtos y paralelos | Éxito HTTP puede coincidir con grupo clásico y aserción híbrida fallida; observaciones de workers se agregan una sola vez. | Regresiones urllib/HTTPX y pytest-xdist. |
| Sonda: servidor clásico | Modo predeterminado emite JSON clásico y código 0; enforcement emite lo mismo y código 1. Sondas verificadas no envían bytes HTTP, aunque la URL tenga ruta. | Subproceso CLI contra servidor TLS local. |
| Sonda: hostname incorrecto, cadena no confiable, servidor solo TLS 1.2 | Nombre/cadena dan `certificate_verification`; versión TLS da `tls_handshake`; enforcement sale 2. | Certificados locales, handshakes reales y control de métricas. |
| Sonda: rechazo, TLS bloqueado, CA ausente | Informa `connection_error`, `timeout` o `local_tls_configuration`; instantánea con una medida inconclusa y cero positivas. | Puerto loopback reservado, listener silencioso o archivo CA ausente. |
| Sonda: argumentos inválidos | URL, credenciales en URL, puerto, timeout no positivo/no finito y etiquetas inválidas fallan antes de conectar; instantánea previa se conserva. | Analizador CLI con centinela de conexión. |
| Sonda: DNS, URL IPv6 y runtime anterior | Fallo del resolver → `dns`; URL IPv6 entre corchetes conserva host/puerto esperados; falta de inspección de grupo → `unsupported_runtime`. Python 3.12 también ejecuta comprobación real. IPv6 de red quedó fuera. | Dobles de resolver/conexión y control real de capacidad runtime. |
| Colector: ciclo de origen | Sigue entradas nuevas, reproduce con `--from-start`, reinicia contadores al reiniciar, lee archivo creado después del inicio y drena escrituras tardías al rotar. | Ejecutable release, archivos temporales reales y scrapes HTTP. |
| Colector: análisis y etiquetas | Dividir el flujo en cada frontera produce mismos totales. Registro de 512 bytes aceptado; 513 aumenta inválidos una vez y siguiente línea válida se cuenta. Desconocidos quedan en una serie. | Pruebas unitarias Rust, registros mal formados y UTF-8 inválido. |
| Colector: NGINX en vivo | Cada modo (con/sin búfer) cuenta 1 híbrida y 99 clásicas; 98 clásicas usan el mismo socket TLS. El modo con búfer se comprueba tras vaciado y con NGINX activo. HTTP sin TLS y conexión solo handshake añaden cero. | NGINX, OpenSSL, cliente HTTPS estándar y scrape del ejecutable. |
| Reglas de alertas | Proporción clásica exactamente 5 % no activa alerta; tráfico solo ausente puede activar alerta de evidencia; registros inválidos activan y recuperan. También se cubren tráfico silencioso, fallos de scrape, instantáneas obsoletas y regresiones. | Ambas suites Prometheus con series sintéticas `promtool`. |

## Verificar la política del endpoint

La suite NGINX de loopback prueba ambos perfiles opcionales. Con certificados RSA y ECDSA P-256, un cliente solo híbrido y uno que anuncia híbrido pero envía primero una clave clásica negocian X25519MLKEM768. El perfil preferente también atiende clientes TLS 1.3 clásicos y TLS 1.2; el perfil obligatorio rechaza ambos antes de HTTP.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

Consulta la [guía de políticas](nginx/README.md) para compatibilidad y despliegue.

## Verificar deriva de disco y runtime

Desde un entorno con wheel instalado y Python compatible con grupos, ejecuta `python nginx/test_drift.py --nginx /usr/sbin/nginx`. La prueba inicia un endpoint obligatorio, edita el include para preferir híbrido, recarga, restaura el archivo estricto y verifica cada combinación de disco y runtime. También comprueba una base preferente, evidencia ilegible/inválida, certificado no confiable y métricas por dimensión. [Interpretar resultados](nginx/DRIFT.md)

## Verificar Slack localmente

La [prueba smoke de Slack](monitoring/slack/README.md#verify-locally) utiliza el receiver Slack nativo de Alertmanager y un sustituto loopback del webhook. Espera cuatro avisos activos y cuatro resueltos, además de conservar entrega a un destino anterior. Una alerta de control no relacionada llega solo al destino existente.

## Ejecutar las suites

Descomprime el release y trabaja desde `pytest-pqtls`. Los comandos presuponen shell POSIX y Python 3.15+ compatible con híbrido enlazado con OpenSSL 3.5+; instalar dependencias puede requerir red. Pruebas TLS usan loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

Para un intérprete de aplicación anterior, instala el mismo wheel con extras de prueba en un Python 3.12 separado y ejecuta pytest con `--pqtls-python=/absolute/path/to/the/3.15/python`. El cliente sigue usando Python 3.12 y su propia pila TLS. Los casos híbridos positivos necesitan una biblioteca TLS compatible.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

El smoke test requiere host con loopback, CLI OpenSSL y build NGINX HTTP SSL compatible con híbrido. Omite `--nginx` para escenarios de seguimiento de archivos. Para otra arquitectura Unix, compila con `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` y usa `collector/target/release/pqtls-collector`.

## Alcance de validación

La suite Python también cubre presupuestos de reintento, retención de evidencia, salida por flujo/lotes, admisión transaccional en cola, identidad de eventos, recuperación tras reinicio y plazos de trabajo. La suite del ejecutable colector prueba su límite configurable de reintentos de origen. Consulta la [guía de ejecución](execution/README.md).

Las pruebas del release usaron Linux x86-64, Python 3.15.2 y 3.12.16 con auxiliar 3.15.2, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 y promtool 2.53.3. Las suites validan esas configuraciones. Rendimiento de producción, sobrecarga de registros, tráfico HTTP/2 o HTTP/3 y otros terminadores TLS requieren mediciones separadas.
