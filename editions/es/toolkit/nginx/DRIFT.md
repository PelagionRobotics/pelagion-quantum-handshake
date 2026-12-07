# Detectar deriva de configuración y de política en runtime

Usa `pqtls-drift` para comprobar si un listener NGINX desplegado sigue aplicando una política TLS aprobada. Una negociación híbrida puede tener éxito con los perfiles preferente y obligatorio. Esta comprobación compara los archivos NGINX con una huella aprobada y prueba el endpoint en ejecución con conexiones TLS nuevas, incluida una oferta solo clásica. No envía solicitudes HTTP, nunca recarga NGINX ni corrige la política.

## Aprobar una base una vez

Instala el wheel del toolkit en el verificador y usa Python 3.15+ enlazado con OpenSSL 3.5+ compatible con híbrido para las pruebas de runtime. El verificador necesita la misma ruta al ejecutable NGINX, configuración principal, prefijo, permisos y vista del sistema de archivos que se usan para validar el despliegue. Define `--prefix` si la instancia usa un prefijo personalizado. Elige el origen HTTPS del listener que administras.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Genera el candidato a partir de un despliegue revisado y conocido como correcto, o de una compilación equivalente montada en las mismas rutas. Revisa la política prevista, el endpoint y la huella. Ejecuta una comprobación contra ese listener, luego guarda el JSON aceptado en control de versiones o en un artefacto de despliegue de solo lectura. Sustituir el archivo aprobado es una acción separada del operador. Las comprobaciones programadas solo leen ese archivo. Ante un cambio intencionado, revisa un candidato nuevo antes de aprobarlo.

El JSON contiene el origen, el perfil esperado, la versión del esquema y SHA-256 de toda la salida correcta de `nginx -T`. No contiene un volcado de configuración. La huella incluye el texto de la configuración principal y de los includes, nombres de archivo y orden. Los cambios en comentarios o directivas NGINX no relacionadas también marcan deriva de disco. El contenido de certificados/claves referenciados, el entorno externo y otras opciones de inicio del proceso quedan fuera de esa huella. Si la configuración falta o es inválida, el resultado de disco es inconcluso. [Referencia de línea de comandos de NGINX](https://nginx.org/en/docs/switches.html)

## Ejecutar tras el despliegue y periódicamente

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Añade `--ca-file /path/to/private-ca.pem` para raíces de confianza privadas. Para comprobar una réplica concreta, añade `--connect-ip 192.0.2.10`. El cliente sigue usando el nombre de host del origen aprobado para SNI y verificar el certificado. Cada ejecución elige una IP de destino para sus ofertas. Un balanceador aún puede elegir distintos backends para cada conexión TCP. Para asegurar cada réplica, apunta directamente a cada backend pertinente y usa una identidad métrica y un archivo distintos. La ruta debe terminar TLS en el listener comprobado.

| Disco | Runtime | Interpretación |
| --- | --- | --- |
| coincide | coincide | La huella en disco coincide y los handshakes muestreados se comportaron según lo esperado. |
| deriva | coincide | Los archivos cambiaron. Puede explicarlo una edición pendiente de recarga, una edición no relacionada o un comportamiento fuera de las sondas. |
| deriva | deriva | Los archivos cambiaron y un handshake muestreado contradijo la política declarada. |
| coincide | deriva | Los archivos coinciden con la base, pero el endpoint contactado se comporta de otra manera. Comprueba workers cargados, estado del despliegue y el punto real de terminación TLS. |
| inconcluso | cualquiera | La comprobación de disco no pudo leer o validar la configuración. La evidencia de runtime sigue disponible si la base es legible. |
| cualquiera | inconcluso | La sonda no tiene un resultado fiable, por ejemplo tras un fallo de conexión, confianza o capacidad del runtime. |

El JSON incluye un resultado global, resultados independientes de disco/runtime y evidencia disponible por oferta. El código de salida 0 significa que ambas comprobaciones coinciden, 1 que se confirmó al menos una diferencia y 2 que la evidencia es insuficiente o la invocación no es válida. Una diferencia confirmada tiene prioridad sobre un resultado inconcluso en la otra dimensión.

### Qué establece la prueba de runtime

Ambos perfiles reciben un cliente TLS 1.3 verificado que anuncia híbrido pero envía primero una clave clásica. La selección esperada es X25519MLKEM768. Ambos reciben también un cliente TLS 1.3 solo clásico que ofrece X25519, P-256 y P-384. Un endpoint preferente debe atenderlo; uno obligatorio debe rechazarlo. El perfil obligatorio también intenta TLS 1.2. Un éxito clásico o TLS 1.2 verificado en ese endpoint demuestra directamente una discrepancia de política.

Para un rechazo esperado, el verificador acepta alertas TLS específicas de fallo de handshake o de versión de protocolo procedentes de la ruta contactada. La aprobación también requiere un control positivo verificado. Un timeout, error DNS, conexión cerrada o fallo de validación del certificado no constituye evidencia suficiente. Los rechazos TLS por sí solos no autentican al par que los envió ni revelan la directiva exacta que rechazó. Los resultados se aplican a nuevos handshakes completos con estas ofertas; no cubren todas las combinaciones de grupos, la reanudación de sesión ni el comportamiento de la aplicación.

## Alertar y recuperar

Programa la comprobación en el ejecutor existente, por ejemplo cada 10 minutos, y carga `monitoring/pqtls.rules.yml` en Prometheus. Registra `check: policy_drift` para el servicio/entorno esperado en el inventario existente si quieres alertas por falta de ejecuciones. La ventana de frescura incluida es de 30 minutos. Usa un archivo de métricas separado del fixture y la sonda de endpoint.

- `PQTLSPolicyDrift` se activa ante una discrepancia confirmada y reciente, con `dimension="disk"` o `dimension="runtime"`.
- `PQTLSPolicyDriftInconclusive` informa de una comprobación reciente sin evidencia para esa dimensión.
- `PQTLSCheckMissing` cubre comprobaciones registradas que dejan de generar instantáneas recientes.

La [ruta opcional de Slack](../monitoring/slack/README.md) gestiona los nuevos nombres de alerta. Actualiza las reglas de Prometheus y los fragmentos de Slack al actualizar. Una ejecución reciente y coincidente elimina la condición de deriva de esa dimensión. Revisa las alertas de frescura y de resultado inconcluso junto a las notificaciones de recuperación.

Para reproducir la secuencia de edición, recarga, reversión y recuperación, instala el wheel en un intérprete compatible y ejecuta `python nginx/test_drift.py --nginx /usr/sbin/nginx` desde la raíz del toolkit. La prueba solo modifica una instancia temporal local de NGINX.
