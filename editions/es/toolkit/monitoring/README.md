# Supervisar la migración TLS

El paquete ejecuta una comprobación única tras el despliegue o exporta evidencia de una ejecución pytest existente. Ambas fuentes usan etiquetas `check` distintas y publican una instantánea para un servicio y entorno estables. Los procesos de aplicación no necesitan agente ni SDK de monitorización.

## Probar en un servicio HTTPS desplegado

Ejecuta desde el entorno con el wheel instalado y Python 3.15+ enlazado a OpenSSL 3.5+ compatible con híbrido. Sustituye la URL de ejemplo por la del servicio. Añade `--ca-file` para una raíz privada.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

El comando realiza un handshake TLS 1.3, valida cadena de certificados y nombre de host, e imprime JSON con el grupo negociado, duración y código de motivo limitado. No envía solicitudes HTTP. Resultado clásico de ejemplo: `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. Fallos DNS, timeout, certificado inválido, error TLS y runtime local inadecuado tienen motivos distintos y resultado `inconclusive`. Un endpoint solo TLS 1.2 también produce un handshake TLS 1.3 inconcluso. La sonda ofrece un grupo híbrido, X25519MLKEM768, y tres grupos clásicos. El resultado describe el grupo elegido en la ruta probada, incluido cualquier terminador TLS.

De forma predeterminada, los resultados informados correctamente devuelven código 0. `--require-hybrid` devuelve 1 para resultado clásico y 2 para inconcluso. Los errores de entrada o salida siguen haciendo fallar el comando. El archivo de métricas se escribe antes de aplicar el código de política, para que CI pueda publicar evidencia del control fallido.

### Interpretar la salida de la sonda

| Resultado y motivo JSON | Significado y siguiente comprobación |
| --- | --- |
| `hybrid / negotiated` | La sonda negoció X25519MLKEM768; consulta `group`. |
| `classical / negotiated` | Endpoint y sonda seleccionaron un grupo clásico ofrecido. Revisa la política de grupos en el terminador alcanzado. |
| `inconclusive / certificate_verification` | Comprueba cadena de confianza y host de la URL. |
| `inconclusive / tls_handshake` | Falló la negociación; un endpoint solo TLS 1.2 es una causa reproducible. |
| `inconclusive / dns`, `connection_error`, `timeout` | Comprueba resolución, accesibilidad y respuesta al handshake desde el host de la sonda. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration`, `unrecognized_group` | Comprueba intérprete, archivo CA, compatibilidad de grupos y grupo notificado si está disponible. |

Con `--require-hybrid`, un código distinto de cero aún puede producir JSON e instantánea completos. Un argumento CLI inválido devuelve 2 antes de recopilar evidencia. Publica solo la instantánea escrita por la invocación actual. Consulta la [guía de validación](../TESTING.md).

## Exportar la prueba pytest existente

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` aún puede apuntar a un asistente capaz separado. Sin `--pqtls-metrics-file`, pytest no emite telemetría. Con esa opción, solo el controlador escribe la instantánea final, incluidos los recuentos de workers xdist. Selecciona pruebas de integración representativas de la carga. Las pruebas intencionadas de reserva y fallo de confianza del prototipo generan esas observaciones si se incluyen. El código de salida de pytest sigue dependiendo de las aserciones; otra aserción de la aplicación puede fallar aunque el handshake haya sido híbrido.

## Métricas

| Métrica | Significado de la muestra |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | Número de observaciones de la última ejecución; resultado hybrid, classical o inconclusive. La sonda de endpoint produce una. Para el fixture, cada conexión con solicitud completada produce una. Fallos de handshake y fixture sin evidencia cuentan como inconclusive. Una ejecución mixta puede informar varios resultados. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Hora de finalización Unix, para distinguir un control reciente de una instantánea antigua que aún se scrapea. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Duración de la comprobación de endpoint con conexión, o de la sesión pytest del fixture. |

`check` es `deployed_endpoint` o `client_fixture`. Mantén un productor y destino por identidad servicio/entorno/check. Usa nombres de servicio distintos para endpoints supervisados por separado. Hostnames, URL, IDs de pipeline, commits, usuarios y mensajes de error sin procesar no son etiquetas; guarda diagnósticos en el artefacto JSON. Estas muestras representan comprobaciones sintéticas y tráfico de prueba. La adopción híbrida de usuarios reales requiere medidas distintas del terminador TLS.

## Supervisar deriva

Para alertas independientes sobre política en disco y runtime, instala la [comprobación opcional de deriva](../nginx/DRIFT.md). Registra las comprobaciones esperadas con la identidad estable `policy_drift` para alertas de ejecución ausente.

## Conectar Prometheus y Alertmanager

Para enrutar alertas del toolkit a un canal y recibir mensajes de recuperación, sigue la [configuración opcional de Slack](slack/README.md).

**Ejecutor persistente.** Si el host ejecuta Node Exporter, escribe en un archivo `.prom` único dentro de su directorio textfile. La herramienta sustituye el archivo de forma atómica. Usa una ruta distinta por servicio, entorno y comprobación; serializa escrituras para la misma identidad en un sistema de archivos compartido.

**Ejecutor CI efímero.** La [plantilla GitLab](../ci/gitlab-pqtls.yml) puede publicar cada resultado a Prometheus Pushgateway mediante PUT HTTPS. Sin `PQTLS_PUSHGATEWAY`, solo conserva artefactos CI locales. Configura acceso y raíces de confianza del gateway; configura Prometheus para recolectarlo y carga las reglas siguientes. El equipo de plataforma puede incluir wheel, runtime Python y curl en la imagen CI compartida. Ejemplo tras incluir la plantilla:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

Declara la etapa `verify` entre despliegue de staging y promoción. El trabajo de despliegue exporta `DEPLOYED_URL` como informe dotenv. Configura la URL del gateway en la plataforma. Activa el gate con `PQTLS_ENFORCE=1` cuando corresponda. Mantén coherentes la ruta de red y autenticación del runner. Al retirar un servicio, elimina su regla de inventario y grupo del gateway o archivo textfile.

Carga [pqtls.rules.yml](pqtls.rules.yml) mediante `rule_files` de Prometheus. Para comprobaciones programadas, copia [expected.example.yml](expected.example.yml) y registra las identidades servicio/entorno/check esperadas. Conecta Prometheus al Alertmanager existente y enruta por `severity` y `service`.

| Alerta | Activación y acción |
| --- | --- |
| `PQTLSHybridRegression` | Alta. Un control reciente observa intercambio clásico después de un resultado híbrido únicamente registrado durante las 24 h previas para esa identidad. Revisa despliegue y configuración TLS. |
| `PQTLSClassicalObserved` | Aviso. Un control reciente ve intercambio clásico sin base híbrida verificada reciente. Revisa cobertura de migración. Se suprime mientras aplique la regresión. |
| `PQTLSCheckInconclusive` | Aviso. La ejecución reciente incluye fallo de handshake o evidencia ausente. Consulta JSON de la sonda o fallo pytest. |
| `PQTLSCheckMissing` | Aviso. No hay muestra esperada de menos de 30 min durante 5 min; incluye comprobaciones nunca notificadas. Revisa ejecución, publicación y scrape. |

Los umbrales suponen una comprobación periódica cada unos 10 min. Un trabajo solo al desplegar puede permanecer inactivo días. Regístralo para alerta de ausencia solo si también tiene una frecuencia regular, o ajusta las ventanas. Las observaciones recientes despejan la condición en la siguiente evaluación. Los scrapes pueden perder transiciones breves; los artefactos JSON de CI conservan cada ejecución.

## Verificar las reglas

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

Los escenarios cubren primera observación clásica, regresión confirmada, recuperación, resultado inconcluso, instantánea obsoleta y servicio nunca notificado. Para visualizar cobertura en Grafana, usa una tabla Prometheus de `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`; para antigüedad en segundos: `time() - pqtls_last_run_timestamp_seconds`.

Referencias: [métricas Prometheus para tareas por lotes](https://prometheus.io/docs/practices/pushing/), [reglas de alertas](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [pruebas de reglas](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
