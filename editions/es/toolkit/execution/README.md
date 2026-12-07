# Ejecutar comprobaciones a partir de eventos

Instala el wheel en un entorno Python que pueda ejecutar las comprobaciones de sonda y deriva. Copia `runner.example.json`, sustituye el origen de ejemplo por uno administrado y proporciona la base revisada y las rutas de NGINX. Las rutas de los argumentos de destino son relativas al directorio del registro. El ejecutor usa su propio intérprete. El destino `fixture` ejecuta una suite pytest de confianza con el plugin cargado. Indica tus pruebas, instala sus dependencias y define `PQTLS_PYTHON` si hace falta otro intérprete auxiliar. Mantén el directorio de trabajo y las pruebas dentro del mismo límite de confianza que un trabajo CI.

## Elegir un modo de entrega

| Modo | Entrada y ejecución | Salida |
| --- | --- | --- |
| Activador de evento | Ejecuta `pqtls-run trigger` tras un despliegue o recarga correcta. Cada tipo se enruta a sus destinos configurados. | Un resultado JSON por destino; el código de salida puede condicionar el pipeline. |
| Flujo | Envía un objeto JSON por línea a `pqtls-run stream`; cada evento completo comienza de inmediato. | Un resultado por destino tras cada evento aunque stdin siga abierto. |
| Lote | Usa `pqtls-run batch --batch-size 25`; comienza al llenarse el lote o cerrarse la entrada. Destinos secuenciales. | Un JSON por lote, resultados agrupados por evento; EOF vacía el último lote parcial. |
| Cola | Añade `--queue /path/to/checks.sqlite` a cualquier modo. Las admisiones de un lote comparten una transacción. | El productor confirma tras el commit; un worker local separado ejecuta y guarda los resultados. |

Asigna a cada evento un ID estable del pipeline. Un hook de recarga solo lo envía cuando la recarga tiene éxito.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

Línea de entrada de ejemplo: `{"id":"reload-42","type":"nginx.reloaded"}`. El evento `ci.test` selecciona la suite de carga incluida si el registro está en el directorio `execution` original. El evento solo aporta su ID y tipo registrado. Los operadores controlan endpoints, argumentos y rutas mediante el registro. Puede invocarlo un paso CI, hook del servicio o consumidor de mensajes. Un receptor de eventos expuesto a la web requiere otro adaptador.

## Configuración de reintentos

Por defecto, las comprobaciones Python se ejecutan una vez. `retries` indica los intentos **adicionales**: 2 permite 3 intentos en total. Configura la política general en `retry`, la opción del tipo en `check_types` y un `retry` opcional en cada destino. Los diccionarios se fusionan en ese orden. La operación con nombre sustituye los valores efectivos. Un presupuesto por motivo puede reducir el total. `deadline` del destino limita toda la comprobación gestionada, incluidos reintentos y esperas (120 s por defecto).

| Campo | Significado | Predeterminado |
| --- | --- | --- |
| `retries` | Máximo de intentos adicionales por operación y trabajo | 0 |
| `delay`, `factor`, `cap` | Primera espera (s), multiplicador (1 = espera fija), espera máxima (s) | 0.25, 2, 10 |
| `jitter` | Fracción 0–1; cada espera se elige uniformemente entre `delay × (1 − jitter)` y el retardo actual limitado | 0 |
| `operations` | Opciones por operación: `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics`, `helper_start` | Heredado |
| `reason_limits` | Intentos adicionales por causa; 0 la desactiva. Causas: `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout`, `helper_busy` | Presupuesto de operación |

El ejemplo permite como máximo un reintento de la sonda API tras timeout, uno por causa DNS para todos los trabajos en `dns` y ninguno para el volcado de configuración NGINX. El resolver de deriva usa la causa `name_resolution`. En secuencias de errores transitorios se aplican tanto los topes por causa como el total por operación.

Para herramientas independientes, guarda la política interna en su propio JSON. Los valores de entorno de `PQTLS_RETRY_JSON` se fusionan con el archivo. `--retries` sustituye los recuentos generales y por operación, pero respeta los topes por causa. Los trabajos gestionados usan la política resuelta del registro.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

Una negociación clásica, un fallo de verificación del certificado, un rechazo TLS explícito y una deriva confirmada son observaciones terminales de su operación. Los reintentos del auxiliar solo cubren el inicio. Los reintentos normales no repiten aserciones pytest ni solicitudes de aplicación. La recuperación de fallos puede volver a ejecutar toda una suite en cola: usa `--crash-retries 0` para pruebas con efectos no repetibles. Un fallo transitorio al escribir la instantánea puede repetir la publicación sin repetir el handshake. Los comandos independientes escriben advertencias y errores de agotamiento en JSON a stderr; el ejecutor gestionado añade esos diagnósticos al resultado.

## Operaciones de cola y gestión de fallos

Crea la base en un directorio escribible de almacenamiento local persistente y ejecuta un worker en el mismo host. El productor guarda argumentos y política resuelta. Mantén disponibles para el worker los archivos CA, base y configuración referenciados.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- Una base acepta productores concurrentes y un worker. Los destinos de un evento entran juntos en la cola. Si supera la capacidad, devuelve `queue_full` y código 2; reenvía el evento rechazado cuando haya espacio. Capacidad predeterminada: 10.000 trabajos pendientes.
- Repetir ID y tipo devuelve `duplicate` mientras se conserve el evento; un tipo distinto devuelve `id_conflict`. Las ejecuciones en línea se realizan para cada entrada, incluso con ID repetidos.
- El worker guarda el resultado antes de emitirlo. Si se interrumpe antes del commit, puede repetir el trabajo; por defecto se permite un inicio adicional. `--crash-retries 0` guarda un error explícito de interrupción al recuperar. Un hijo puede acabar el intento después de matar el proceso padre. Trata la publicación de métricas como repetible. La cola está diseñada para procesamiento local al menos una vez con recuperación acotada.
- `work` vacía trabajos pendientes y termina; `--limit N` limita la ejecución y `--follow` espera eventos. `result` informa estado, número de inicios y evidencia; su código de salida describe la consulta. El código de salida guardado del trabajo indica el resultado de la comprobación. La poda elimina registros completados y su historial de deduplicación.
- Los eventos inválidos señalan la línea y luego continúa la entrada. La configuración inválida, errores de almacenamiento, vencimiento de plazo o proceso fallido producen errores. El ejecutor devuelve 2 por evidencia inconclusa o fallo operativo, 1 por infracción de política en modo enforcement y 0 por éxito. En modo informativo una advertencia clásica puede devolver 0. El destino fixture informa del resultado pytest, código y última línea de resumen; las pruebas fallidas devuelven 1 y los errores de configuración/recopilación 2. Para lotes o vaciado prevalece el código mayor. Código 0 del productor en cola solo confirma admisión.
- Cada trabajo de sonda o deriva completado conserva la evidencia TLS disponible aunque falle la publicación de métricas. Un plazo estricto puede interrumpir antes de generar evidencia completa. Limita el acceso a base y registros a los operadores que la gestionan.

## Colector e integraciones

El proceso Rust independiente sigue los registros de NGINX continuamente. `--poll-ms`, `--retry-ms`, `--retry-max-ms` y `--max-retries` controlan sondeo y recuperación de origen por colector. Por defecto sondeo de 100 ms y reintento fijo ilimitado de 100 ms. Una lectura correcta restablece el contador de fallos. Un máximo mayor permite backoff exponencial limitado. Al agotarse, el seguidor se detiene, el endpoint métrico sigue disponible y se informa `pqtls_live_log_source_up 0`. Reinicia tras reparar el origen. Los registros parciales o mal formados siguen usando el analizador acotado y contadores existentes.

El ejemplo GitLab Pushgateway expone `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` y `PQTLS_PUSH_TIMEOUT` para curl. Alertmanager sigue agrupando y entregando avisos Slack. Los reintentos de trabajos se aplican a las comprobaciones; configura los tiempos de notificación en la [integración Slack](../monitoring/slack/README.md).
