# Verificar TLS híbrido en un servicio en ejecución

**Artículo práctico de investigación para ingenieros de plataforma y responsables de servicios**  
4 de diciembre de 2026 · Estándares y guía de implementación · Independiente de cualquier toolkit de monitorización

## Resumen

Un servicio puede negociar un grupo híbrido con un cliente moderno y seguir aceptando clientes solo clásicos. Describimos cómo distinguir estas políticas mediante una configuración aprobada, un handshake positivo verificado, un control solo clásico y observaciones de solicitudes. Comparamos los estándares y manuales de implementación primarios con pruebas loopback en NGINX 1.26.3 y OpenSSL 3.5.9. Ambas políticas superaron la comprobación positiva. En esta matriz de dos perfiles, solo el listener estricto rechazó el control TLS 1.3 solo clásico. Otro experimento mostró que poner primero el grupo híbrido en una lista plana aún podía producir una negociación clásica. Los procedimientos requieren NGINX, OpenSSL y un shell.

### Qué establecen los estándares

| Autoridad | Qué establece | Decisión que corresponde al operador |
|---|---|---|
| NIST FIPS 203 [1] | El algoritmo ML-KEM y sus conjuntos de parámetros. | Elegir una implementación compatible y los requisitos de garantía aplicables. |
| IETF RFC 9846 y RFC 10024 [2, 3] | TLS 1.3 y tres grupos con nombre ECDHE/ML-KEM interoperables. | Elegir grupos aceptables, compatibilidad de clientes y dónde aplicar la política. |
| Grupos TLS Supported Groups de IANA [4] | Identificadores en el protocolo y estado de recomendación del registro. | Mantener distinguibles en la evidencia los valores desconocidos o antiguos. |
| NIST IR 8547 y CSWP 39 Update 1 [5, 6] | Guía de migración y agilidad criptográfica. | Inventariar dependencias, asignar responsables y planificar cambios reversibles. |

Un handshake nuevo y verificado muestra qué grupo de establecimiento de claves se negoció en esa conexión TLS. La cadena de certificados, los algoritmos de firma y la identidad del servicio son controles independientes. En despliegues regulados, verifica el módulo, versión y modo operativo concretos frente a la validación y política de seguridad aplicables. El nombre del grupo negociado por sí solo no demuestra ese estado. [1, 3, 7, 8]

**Alcance.** El ejemplo cubre conexiones TCP/TLS nuevas a un terminador HTTPS. QUIC, interceptación TLS, certificados de cliente, reanudación de sesión y autorización de aplicación requieren evidencia propia cuando se despliegan. Las mediciones locales establecen el comportamiento de una combinación de compilaciones; no estiman el rendimiento de producción.

<!-- page -->

## 1. Elegir una política para cada conexión TLS

Enumera cada listener accesible desde fuera o dentro. Para cada uno registra nombre DNS, puerto, responsable de terminar TLS, IDs de backend o réplica, bibliotecas cliente, bundle CA, responsable del certificado y contacto de reversión. Dibuja por separado las conexiones navegador-CDN y CDN-origen. Una marca correcta en el origen dice poco sobre lo que negocia un navegador con el CDN. Incluye sondas de estado, SDK antiguos, sidecars de service mesh y clientes por lotes en el inventario de compatibilidad. Prioriza según sensibilidad de datos y cuánto tiempo debe conservarse su confidencialidad. [5, 6]

**Preferir híbrido** cuando los clientes compatibles deban usar el grupo objetivo y todavía puedan conectarse clientes clásicos especificados. Registra cada fallback aprobado. **Exigir híbrido** cuando haya que rechazar clientes con otros grupos y el responsable acepte el coste de compatibilidad. Usa un listener de staging y un canario antes de cambiar la ruta pública. Son decisiones de despliegue. Los protocolos de aplicación nuevos que usan TLS tienen guía separada de versión TLS en RFC 9852. [2, 3, 9]

| Grupo TLS 1.3 | Decimal / hexadecimal | Recomendado por IANA |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

Los tres aparecen en RFC 10024. La N de IANA puede indicar una aplicación especializada. Nunca etiquetes un valor desconocido como clásico y mantén separados los antiguos grupos Kyber de borrador de los estandarizados. Este artículo usa X25519MLKEM768 como objetivo concreto. Un cliente que solo admita uno de los otros híbridos estandarizados queda fuera del ejemplo estricto. [3, 4]

### Comprobar los binarios reales antes de empezar

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

Registra las versiones del build y de las bibliotecas de runtime. La CLI y el servidor pueden enlazar bibliotecas distintas. Comprueba que la CLI enumera el objetivo, prueba la configuración con el build NGINX desplegado y confirma el resultado con una conexión. Restricciones del provider o selección de certificado pueden cambiar qué combinaciones funcionan. Conserva requisitos existentes de cadena, nombre de host y autenticación de cliente. [7, 10, 11, 12]

<!-- page -->

## 2. Configurar y desplegar un canario

Los fragmentos siguientes pertenecen a un servicio HTTPS existente con certificado y clave privada operativos. Usa un listener de prueba dedicado o coordina su servidor predeterminado y todos los hosts virtuales que comparten la dirección. Algunas directivas TLS surten efecto antes de elegir el nombre del servidor. Confirma primero cómo inicia NGINX el responsable del servicio: binario, ruta de configuración, prefijo y opciones de línea de comandos. [10, 13, 14]

**Perfil preferente.** Verifica que el listener efectivo habilite TLS 1.3 y coloca el grupo híbrido en su propia primera tupla de preferencia. Conserva el mínimo de protocolo aprobado y los certificados existentes. Este ejemplo permite tres grupos clásicos de fallback.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

En OpenSSL 3.5 la barra separa niveles de preferencia; los dos puntos separan miembros del mismo nivel. Un cliente que anuncia híbrido pero inicialmente envía una clave clásica puede recibir un HelloRetryRequest para el híbrido preferente. Eso añade un viaje de ida y vuelta a ese handshake. El control de la siguiente página ejercita esta distinción. [2, 10, 11]

**Perfil estricto.** Para un listener dedicado y administrado que exige un intercambio nuevo X25519MLKEM768, una configuración de ejemplo es:

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

Confirma el comportamiento tras una recarga gradual. Las conexiones existentes pueden finalizar en workers antiguos. Para exigir handshakes nuevos, prueba si una sesión guardada, anterior o nueva, realmente se reanuda. En nuestra prueba estricta, el servidor emitió mensajes de ticket TLS 1.3, pero el intento de reutilización acabó en un handshake nuevo. OpenSSL distingue tickets con estado y sin estado. [10, 15, 16]

**Desplegar.** Conserva la configuración aprobada anterior y su revisión. Ejecuta `nginx -t` con binario, prefijo y ruta de configuración desplegados. Si funciona, recarga mediante el procedimiento habitual, inspecciona el registro de errores y prueba conexiones nuevas por réplica canario. Para revertir, restaura la revisión previa, valida, recarga y repite las mediciones. Coordina con el responsable cualquier relajación de política estricta. [13, 14, 15]

<!-- page -->

## 3. Demostrar qué negoció realmente un cliente

En Bash, sustituye los valores de ejemplo por el hostname del certificado, la IP y puerto de un endpoint administrado y un archivo CA de confianza. Mantén fijo el hostname al fijar una réplica. SNI selecciona el host virtual. La verificación del hostname comprueba la identidad del certificado. La opción explícita de error hace que los fallos de verificación terminen la prueba. [7, 17]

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

Usa un proceso nuevo por fila y conserva stdout, stderr y código de salida por separado para cada ejecución. Registra fecha, destino, SNI, oferta, validación de certificado, protocolo, grupo y alertas TLS. El grupo se informa aparte de la suite de cifrado. En OpenSSL 3.5.9, la prueba híbrida mostró “Negotiated TLS1.3 group” y la clásica, “Peer Temp Key”. Timeout, error DNS, desconexión genérica o fallo de certificado no bastan como prueba de aplicación de política. Una alerta TLS temprana no autentica por sí sola a quien la envió; acompáñala con control positivo verificado en la misma ruta. [2, 7, 11, 17]

| Oferta nueva del cliente | Canario preferente, TLS 1.2 permitido | Canario estricto |
|---|---|---|
| TLS 1.3 solo híbrido | Híbrido verificado | Híbrido verificado |
| TLS 1.3 ambos, primero envía share X25519 | Híbrido verificado | Híbrido verificado |
| TLS 1.3 solo clásico | X25519 verificado | Fallo de handshake, alerta 40 |
| TLS 1.2 solo clásico | X25519 verificado | Versión de protocolo, alerta 70 |

Son resultados medidos en los builds de prueba. Con una lista de servidor separada solo por dos puntos, la segunda fila negoció X25519 en un control aparte. Manteniendo SNI fijo, el hostname de verificación incorrecto falló la identidad. Un listener TLS 1.2 sin grupo ECDHE mutuamente utilizable también rechazó TLS 1.2 con alerta 40. Revisa el protocolo efectivo antes de declarar deshabilitada una versión. Repite en familias IP, pilas cliente y réplicas.

<!-- page -->

## 4. Observar tráfico, deriva y recuperación

**Solicitudes.** Añade un formato de registro pequeño en ámbito `http` y úsalo en el listener TLS. Si un nuevo `access_log` anula el heredado, conserva explícitamente el registro normal del servicio. Comprueba la location final usada para registrar. Un registro representa una solicitud completada en la conexión observada. Keep-alive puede generar muchos registros por handshake y un handshake rechazado puede no generar ninguno. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

Usa el campo `$ssl_curve`; `$ssl_curves` describe ofertas del cliente. Comprueba el registro con una solicitud completada de un cliente conocido. Acepta IDs hexadecimales además de nombres; el NGINX probado escribió `0x11ec` para híbrido. Separa solicitudes reanudadas con `$ssl_session_reused`: el grupo indicado puede corresponder a un handshake anterior. Distingue campos ausentes, IDs desconocidos, errores de sintaxis, grupos clásicos e híbridos reconocidos. Supervisa por separado frescura del registro y cambios del contador, no solo uptime del proceso. El `buffer=4k flush=1s` opcional agrupa escrituras y retrasa su visibilidad. Dimensiona rotación y retención según el volumen medido. [4, 10, 18]

**Deriva.** Registra política esperada por listener y réplica. Usa mismo binario, prefijo, configuración y flags de arranque. Compara una salida correcta de `nginx -T` con la configuración aprobada del mismo prefijo; un hash exacto también cambia por comentarios y nombres de archivo. Mantén privados los dumps. Calcula el hash solo si el comando tuvo éxito. Prueba por separado el comportamiento vivo con la matriz. Huella en disco cambiada con handshakes coincidentes puede indicar una edición pendiente de recarga. Disco coincidente más éxito clásico verificado en listener estricto es deriva accionable. Revisa selección de réplica, errores de recarga y workers antiguos. Una marca temporal y prueba correcta de otra réplica no aportan la evidencia faltante. [13, 15]

**Operación.** Decide si el objetivo de nivel de servicio se refiere a solicitudes o handshakes. Usa solicitudes clasificadas como denominador de alerta de porcentaje clásico y controla la cobertura de evidencia por separado. Fija tráfico mínimo, tiempo de retención y frescura para el entorno. Conserva la primera infracción confirmada. Reintenta errores transitorios de transporte con espera limitada, conserva el historial y muestra los resultados “inconclusive”. La recuperación de alerta debe exigir evidencia reciente y atribuible. [19]

**Registro de promoción.** Guarda revisión aprobada, binarios, confianza, matriz por par, recuentos de solicitudes y cobertura. Prueba rollback, conexiones de larga duración, reanudación de sesión, compatibilidad cliente y latencia con carga representativa. Para probar sesión, usa `s_client -sess_out` y `-sess_in` con archivo temporal protegido y comprueba el resultado New/Reused. Incluye control positivo reanudable. Trata el material de sesión guardado como sensible. [16, 17]

<!-- page -->

## 5. Mantener un registro auditable manual

**Comparar configuración de disco revisada.** En Bash, usa el mismo binario, prefijo, configuración y permisos del servicio. Ejecuta esto una vez en un canario conocido como correcto. Tras revisar configuración y handshakes, guarda el hash impreso junto a la revisión aprobada. Para controles posteriores, conserva por separado el valor aprobado y repite. Calcula el hash solo de stdout; los diagnósticos NGINX van a stderr. `pipefail` de Bash propaga fallos del volcado. [13]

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

Un hash coincidente cubre texto de configuración en las mismas rutas. El contenido de certificados/claves, versión cargada en proceso e identidad del terminador externo requieren otras comprobaciones. En builds que ya tengan habilitada la API opcional Control de NGINX 1.31.5+, un operador local autorizado puede comparar configuración en memoria del master con `GET /1/control/config`. Protege permisos del socket y respuesta sensible. El build de prueba anterior no tenía esta función. [13, 20]

**Contar una muestra acotada de solicitudes.** Para el formato de tres columnas anterior, usa un intervalo cerrado, por ejemplo un segmento rotado y vaciado de un solo listener. El comando agrupa protocolo, grupo negociado y reutilización sin presuponer una lista completa de grupos.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

Registra explícitamente filas con valores ausentes, registros inválidos y nombres desconocidos. Normaliza IDs de grupo con IANA y calcula solicitudes clásicas dividido por clásicas reconocidas más híbridas reconocidas. Anota el número clasificado y total junto a la proporción. Si el denominador es cero, informa tráfico insuficiente. Una solicitud HTTP sintética y verificada puede comprobar por separado si la ruta de registros sigue guardando observaciones. [4, 10, 18]

**Una fila por ruta probada.** Guarda revisión, versiones del binario y provider, hora, réplica/IP, SNI, oferta, resultado de cadena/hostname y versión y grupo elegidos o motivo de fallo. Para cambios añade resultados anteriores y posteriores, decisión operativa y revisión de rollback. Esto permite distinguir cambios de política de cambios en cliente o ruta.

<!-- page -->

## Referencias y método

Fuentes revisadas el 4 de diciembre de 2026. Las recomendaciones operativas sintetizan estándares, comportamiento de proveedores y controles loopback descritos. Requisitos RFC, comportamiento de implementación y decisiones locales tienen alcances distintos. Esta guía técnica se basa en fuentes primarias y revisión adversarial interna.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). Estándar ML-KEM, agosto de 2024; la página enlaza erratas aplicables.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, julio de 2026, Standards Track. Secciones 4.1–4.4 tratan negociación y autenticación. Sustituye RFC 8446.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Mecanismos híbridos de acuerdo de claves, agosto de 2026, Standards Track. Secciones 4–7 cubren grupos, contexto, seguridad y asignaciones.
4. [Grupos TLS Supported Groups de IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). Entradas 4587–4589 e históricos borradores.
5. [NIST IR 8547, final](https://csrc.nist.gov/pubs/ir/8547/final). Transición a estándares de criptografía poscuántica, octubre de 2026.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). Consideraciones para lograr agilidad criptográfica, junio de 2026.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). Identidad de servicio en TLS, noviembre de 2023, Standards Track. Secciones 4–6.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). Módulos validados y políticas de seguridad publicadas.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). Los protocolos nuevos que usan TLS deben exigir TLS 1.3, julio de 2026, BCP 195.
10. [Módulo SSL HTTP de NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). Selección de grupos, variables de grupo ofrecido/negociado, protocolo, tickets y sesiones.
11. [Configuración de grupos OpenSSL 3.5](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). Tuplas, preferencias y shares iniciales.
12. [Lista OpenSSL 3.5](https://docs.openssl.org/3.5/man1/openssl-list/). Enumeración de grupos admitidos.
13. [Parámetros de línea de comandos NGINX](https://nginx.org/en/docs/switches.html). Flags de configuración, prefijo, pruebas y volcados.
14. [Selección de servidor virtual NGINX](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). Etapas de dirección, servidor predeterminado y selección SNI.
15. [Controlar NGINX](https://nginx.org/en/docs/control.html). Validación de recarga, transición de workers y cambios fallidos.
16. [Opciones SSL de OpenSSL 3.5](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). Tickets TLS 1.3 y SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). Verificación del par, SNI, grupos, entrada/salida de sesiones e inspección de resultado.
18. [Módulo de registros HTTP NGINX](https://nginx.org/en/docs/http/ngx_http_log_module.html). Registro de solicitudes, selección de location, buffering y vaciado.
19. [Funciones de consulta Prometheus](https://prometheus.io/docs/prometheus/latest/querying/functions/). Incrementos de contador, muestras ausentes y ventanas de rango. Umbrales de alerta en este artículo son decisiones del operador.
20. [API de control NGINX](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). Interfaz opcional de configuración en memoria y recarga, añadida en 1.31.5.
