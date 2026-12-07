# Panel e informes de despliegue

## Panel de Grafana en directo

En un host Linux con Docker Compose y Python 3, ejecuta `sh visibility/start.sh` desde el toolkit extraído. Inicia sesión como `admin` con la contraseña inicial de `visibility/.env`. Abre **TLS migration evidence** en `http://127.0.0.1:3000/d/pqtls-overview`. El script aprovisiona Grafana, Prometheus y un exportador de archivos de texto en loopback. Mantén privado el archivo de entorno. Los volúmenes persistentes conservan los datos de Grafana y Prometheus. Ejecuta `docker compose stop` en el directorio visibility para detener la pila.

Inicia el colector Rust en el mismo host que NGINX. Su dirección de scrape predeterminada es `127.0.0.1:9469`. Define las etiquetas de servicio/entorno en `visibility/prometheus/collectors.json` y las comprobaciones esperadas en `visibility/prometheus/expected.rules.yml`. Envía las instantáneas de fixture, endpoint y deriva a archivos `.prom` separados en `visibility/snapshots/`, o define `PQTLS_SNAPSHOT_DIR` con un directorio existente y legible antes de iniciar. Usa el mismo servicio y entorno al crear las instantáneas. Reinicia Prometheus tras editar sus reglas. El inventario de ejemplo es uploads-api/staging.

El panel cubre observaciones del fixture y endpoint, deriva de disco/runtime, antigüedad de evidencia, tráfico en directo, porcentaje clásico, salud de origen/scrape y comprobaciones esperadas ausentes. Los paneles necesitan evidencia de las fuentes configuradas. En una instancia Grafana existente, importa `grafana/dashboards/pqtls.json` desde este directorio, aprovisiona una fuente Prometheus con UID `pqtls-prom` y combina los trabajos de scrape y las reglas de inventario con Prometheus. Las URL loopback de la configuración compose incluida presuponen redes de host Linux.

## Un informe HTML y PDF por despliegue

Instala el wheel con el extra reports, incluido ReportLab. Reúne los siguientes archivos del mismo despliegue en un directorio de evidencia nuevo. Conserva los códigos de salida originales de los procesos, incluso para comprobaciones fallidas. Todas las fuentes opcionales se pueden omitir; las omisiones aparecen en ambos informes.

| Fuente | Archivos de entrada |
|---|---|
| Fixture | `fixture.prom` de pytest y `fixture.exit` con el código de salida de pytest |
| Sonda del endpoint | `probe.prom` y `probe.exit`; `probe.json` opcional de stdout |
| Comprobación de deriva | `drift.prom` y `drift.exit`; `drift.json` opcional de stdout |
| Colector | `collector.prom` de un scrape correcto del colector previsto y `collector.time` con la hora de captura en segundos Unix |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

Abre `report.html` en un navegador, comparte `report.pdf` o inspecciona `report.json`. El directorio de salida debe ser nuevo. Un informe completado puede mostrar evidencia ausente, obsoleta o incompleta. El estado del comando describe la generación de artefactos; los estados originales de las comprobaciones determinan la política del pipeline. La ventana de frescura predeterminada es de 1.800 segundos. Cambia el valor con `--max-age` y usa `--since` para exigir evidencia recopilada después de una marca temporal de despliegue específica. Los recuentos del colector cubren la vida del proceso actual; usa los paneles de Grafana por intervalo temporal para ver los cambios de tráfico.

En GitLab, define `PQTLS_REPORTS=1` en un trabajo que extienda la plantilla incluida `.pqtls-check` e instala el extra reports en su imagen de ejecución. El trabajo escribe HTML, PDF y JSON en sus artefactos retenidos `pqtls-result/`. Define `PQTLS_EXTRA_EVIDENCE` con el directorio de artefactos de trabajos de confianza de fixture, deriva y colector para ese mismo despliegue. El propio trabajo obtiene la evidencia del endpoint. Las plantillas e informes de ejemplo no envían mensajes a un espacio de trabajo externo.
