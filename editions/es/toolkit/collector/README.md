# pqtls-collector 0.8.0

Ejecutable Rust independiente para observar los grupos de intercambio de claves que NGINX registra en solicitudes HTTPS. Sigue un archivo local dedicado y sirve métricas Prometheus por HTTP. El fixture Python y la sonda de despliegue pueden instalarse por separado.

## Ejecutar en Linux

Desde la raíz del toolkit extraído, usa `bin/linux-x86_64/pqtls-collector` en Linux x86-64 con glibc 2.34+ y libgcc_s. Si unzip eliminó el bit ejecutable, ejecuta `chmod +x bin/linux-x86_64/pqtls-collector`. Para otros Unix, compila localmente con Rust 1.70+.

1. Copia `collector/examples/nginx-http.conf` y el directorio adyacente `log-modes/` a `/etc/nginx/pqtls/` o el directorio elegido. En el bloque `http` de NGINX añade:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   En cada servidor HTTPS que quieras medir, añade **un** include de modo junto a los registros de acceso normales. Configuración predeterminada:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   Para activar el buffering, sustituye `unbuffered.conf` por `buffered.conf`. Usa el mismo modo en cada servidor que escriba en la misma ruta de registro TLS. Una instalación existente también puede añadir `buffer=4k flush=1s` a su directiva dedicada `access_log` TLS; deja una sola directiva para ese registro.

   | Modo | Cuándo puede leer el colector cada registro |
   | --- | --- |
   | Sin búfer (predeterminado) | Cuando NGINX escribe el registro de solicitud y el colector vuelve a leer el archivo. |
   | Con búfer (opcional) | Tras vaciar el búfer NGINX de 4 KiB. Con poco tráfico añade aproximadamente un segundo antes del siguiente sondeo; con más tráfico el búfer puede llenarse antes. La salida abrupta de un worker puede perder registros pendientes. |

   Para volver, selecciona `unbuffered.conf` (o quita ambos parámetros), valida y recarga como en el paso 2. Ambos modos usan la misma ruta, comando y contadores Prometheus. Si el servidor hereda registros de acceso, repite las directivas en el servidor o añade el registro del colector en el nivel padre. Revisa las anulaciones en location. Apunta escritor NGINX y lector al mismo archivo. En contenedores monta el directorio de registros para que el lector vea archivos reemplazados tras la rotación.
2. Ejecuta `nginx -t` y recarga mediante el proceso habitual. NGINX 1.21.5+ con OpenSSL 3.0+ admite la variable del grupo negociado. La negociación híbrida también requiere un grupo compatible con cliente y terminador. La prueba incluida usó NGINX 1.26.3 con OpenSSL 3.5.9.
3. Inicia el colector con un usuario que pueda leer el registro:

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```
4. Envía una solicitud HTTPS e inspecciona el resultado desde otra terminal:

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` significa que el archivo era accesible en el último sondeo. Una muestra válida se parece a `pqtls_live_requests_total{class="hybrid"} 1`. Conecta Prometheus con `examples/prometheus.yml` del directorio collector. El listener predeterminado acepta scrapes locales. Para scrapes remotos usa `--listen PRIVATE_IP:9469` en una red de monitorización confiable. El endpoint sirve HTTP sin cifrado ni autenticación.

## Qué se cuenta

Cada línea completa del registro de acceso incrementa un contador de solicitudes. La reutilización de conexión y la multiplexación HTTP/2 pueden producir varias líneas para un handshake. No se incluyen handshakes fallidos ni tráfico TLS sin entrada en el registro de acceso. Limita el registro dedicado al terminador TLS que atiende a los clientes objetivo. Si un CDN termina el TLS público, el colector del origen observa la conexión de origen.

| Métrica/clase | Significado |
| --- | --- |
| `hybrid` | X25519MLKEM768, SecP256r1MLKEM768 o SecP384r1MLKEM1024 permitidos, por nombre o ID hexadecimal TLS. |
| `classical` | X25519, X448, NIST P-256/P-384/P-521 o grupos FFDHE permitidos, incluidos alias habituales e IDs hex TLS. |
| `missing` | El registro contiene un grupo vacío o marcador NGINX de valor ausente. |
| `unknown` | Valor fuera de las listas, incluidos grupos híbridos, experimentales y PQ independientes hasta añadir asignaciones. |
| `pqtls_live_invalid_records_total` | Líneas completas con esquema inesperado, codificación inválida o longitud superior a 512 bytes. |
| `pqtls_live_log_source_up` | Salud del seguimiento del archivo en el último sondeo; cero si el origen falta o no se puede leer. |

El formato dedicado es `pqtls1|$ssl_protocol|$ssl_curve`. No incluye direcciones de cliente, URL, cuerpos de solicitud ni etiquetas proporcionadas por usuarios. NGINX puede registrar el grupo por nombre o en hexadecimal. `$ssl_curves` en plural describe los grupos ofrecidos por el cliente. [Variables SSL de NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [Grupos TLS de IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## Alertas y límites operativos

La [integración opcional con Slack](../monitoring/slack/README.md) enruta alertas de tráfico en vivo y de salud del colector mediante Alertmanager.

La política de ejemplo alerta si el tráfico clásico supera el 5 % de las solicitudes clasificadas durante 5 min, con al menos 100 solicitudes clasificadas en una ventana móvil de 10 min. Otra regla detecta ausencia de evidencia de grupos. Ajusta estos umbrales al despliegue. Un endpoint completamente inactivo con registros legibles no genera alerta de proporción. Usa la sonda activa del toolkit para una señal independiente durante la inactividad.

El colector sondea un archivo inactivo cada 100 ms y expone un conjunto fijo de series. El registro NGINX añade un registro formateado por solicitud y las E/S asociadas. Mide el rendimiento e impacto en el proxy con una carga representativa.

Para rotación por renombrar y crear, configura NGINX para reabrir el archivo nuevo. El colector drena el anterior y sigue un inode previo por escrituras tardías hasta cinco segundos sin actividad o hasta la siguiente rotación. Se recomienda ese estilo. Una truncación y ampliación que ocurra entre sondeos puede omitir bytes con copytruncate. Al iniciar, la posición predeterminada es el final del archivo existente. Los contadores residen en memoria y se reinician al reiniciar el proceso; pueden perderse líneas durante la parada. Para releer, usa `--from-start`, que comienza en el byte cero del archivo actual. Mantén las métricas de reproducción separadas de los scrapes en vivo.

## Compilar y reproducir comprobaciones

Desde `collector`, compilación y pruebas unitarias de Rust no necesitan crates de terceros.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

La prueba NGINX ejerce ambos modos con el mismo binario. Cada modo recibe una solicitud HTTPS híbrida y 99 clásicas, 98 de estas en la misma conexión keep-alive. También envía HTTP sin cifrar y abre una conexión TLS sin enviar HTTP. Espera el recuento completo mientras NGINX sigue activo, comprobando así el vaciado temporizado del modo con búfer. NGINX y la CLI OpenSSL deben admitir X25519MLKEM768.

Si el endpoint es accesible pero todos los recuentos son cero, comprueba el indicador de salud del archivo, envía una solicitud HTTPS después de iniciar el colector y verifica que el servidor o location correspondiente de NGINX emita el registro dedicado. Una sonda que solo realiza handshake no genera muestra de solicitud en esta configuración. Consulta la [guía de validación](../TESTING.md) para casos de inicio, reproducción y alertas.

### Configurar reintentos del origen

Usa `--max-retries 0` para un solo intento o `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` para una ventana limitada. Si se omite el número, la recuperación es continua. Una lectura correcta restablece el contador de fallos consecutivos. `--poll-ms` cambia el intervalo en reposo. Al agotarse el presupuesto, el listener de métricas sigue disponible y la salud queda en cero. Reinicia el colector tras reparar el origen. [Opciones de reintento y entrega](../execution/README.md)
