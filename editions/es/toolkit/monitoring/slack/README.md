# Enviar alertas del toolkit a Slack

Activa esta integración si el equipo quiere recibir un mensaje de Slack cuando se active una alerta TLS y otro cuando se resuelva. Prometheus evalúa las reglas del toolkit. Alertmanager agrupa las notificaciones y las envía al canal elegido para el webhook entrante de Slack. La entrega de Slack funciona independientemente de la ruta de solicitudes de NGINX. El colector, la sonda y el fixture pueden ejecutarse con Slack deshabilitado.

## Conectar un canal

1. Activa Incoming Webhooks en una aplicación Slack de tu espacio de trabajo. Elige **Add New Webhook to Workspace**, selecciona el canal de destino y autoriza la aplicación. Un webhook entrante moderno queda ligado a ese canal. [Configuración de webhook de Slack](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. Guarda la URL completa del webhook como secreto y móntala en un archivo legible por Alertmanager en `/run/secrets/pqtls-slack-webhook`. El archivo contiene solo la URL. Si el secreto se monta en otra ruta, cambia `api_url_file` en el receiver. No incluyas la URL en Git ni en artefactos CI.
3. Combina [receiver.yml](receiver.yml) con la lista **receivers** de tu configuración actual de Alertmanager. Cambia el nombre de canal de ejemplo por el autorizado para el webhook. Combina [route.yml](route.yml) con **route.routes**, antes de los hijos existentes que podrían consumir las mismas alertas. Ambos archivos son fragmentos de listas YAML. [Configuración de Alertmanager](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. Ejecuta `amtool check-config /path/to/alertmanager.yml` sobre la configuración completa y recarga Alertmanager mediante tu proceso habitual. En instalaciones existentes comprueba también las rutas para las etiquetas de servicio con `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`.
5. Carga en Prometheus las [reglas de fixture y sonda](../pqtls.rules.yml) y/o las [reglas del colector en vivo](../../collector/examples/pqtls-live.rules.yml). Asegúrate de que Prometheus reenvíe alertas a Alertmanager. Si ya existe esa conexión, reutilízala. Ejemplo mínimo de Prometheus para servicios del mismo host:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

Para contenedores o máquinas separados, usa la dirección del servicio Alertmanager accesible desde Prometheus. Silencios, reglas de inhibición y ventanas de notificación existentes siguen vigentes.

## Qué aparece en Slack

| Origen | Alerta de ejemplo | Contexto del mensaje |
| --- | --- | --- |
| Sonda de despliegue | `PQTLSHybridRegression` | Servicio, entorno, comprobación y resumen de la regla |
| Fixture pytest con métricas | `PQTLSClassicalObserved` | Servicio, entorno, comprobación y resumen de la regla |
| Deriva de política | `PQTLSPolicyDrift` | Servicio, entorno, comprobación y dimensión afectada (disco o runtime) |
| Colector NGINX en vivo | `PqTlsLiveClassicalShareHigh` | Job e instancia si existen, además del resumen |

Durante un incidente, el título empieza por `FIRING`; al despejarse el grupo empieza por `RESOLVED`. Una notificación resuelta indica que se aclaró la condición de la regla, pero no demuestra que todos los clientes negocien híbrido.

La ruta coincide con los prefijos de alerta `PQTLS` y `PqTlsLive`. Espera 30 s para el grupo inicial, agrupa cambios posteriores en intervalos de 5 min y recuerda cada 4 h si la alerta persiste. El operador puede ajustar estos valores. Con `continue: true`, también pueden notificar rutas hermanas coincidentes posteriores. Un receiver padre usado solo como reserva se omite si coincide un hijo. Para notificar también un destino existente, añádelo como ruta hermana coincidente explícita o agrega Slack al receiver correspondiente. Verifica una alerta del toolkit y otra ajena en el árbol de rutas combinado.

Para desactivar, elimina la ruta hija de Slack y su receiver y recarga. Para cambiar de canal, crea un webhook autorizado para el nuevo canal y actualiza el secreto montado y la configuración del receiver.

<a id="verify-locally"></a>

## Verificación local

Con Alertmanager y amtool instalados, ejecuta desde la raíz del toolkit extraído:

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

La prueba valida una configuración combinada, inicia Alertmanager, envía alertas sintéticas por su API e inspecciona los adjuntos de Slack recibidos por un servidor HTTP local. Comprueba notificaciones activas y resueltas para los cuatro orígenes, conserva un destino previo y excluye de Slack una alerta no relacionada. Acorta los intervalos de agrupación y no necesita credenciales de Slack. La entrega real requiere el webhook del canal y un despliegue habilitado.
