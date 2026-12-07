# pytest-pqtls

La versión 0.8.0 incorpora un [panel en tiempo real e informes por despliegue](visibility/README.md).

La versión 0.7.0 añade [reintentos configurables, lotes, flujos y una cola de eventos duradera](execution/README.md). Activa suites pytest con nombre, sondas de despliegue y comprobaciones de deriva en línea, o envíalas a un worker local. Los comandos existentes siguen funcionando por separado.

La [comprobación opcional de deriva de NGINX](nginx/DRIFT.md) compara una huella de configuración revisada con los archivos del disco y comprueba por separado qué acepta el endpoint. Detecta cuando un endpoint de política obligatoria permite silenciosamente conexiones clásicas aunque los clientes habituales sigan negociando híbrido. La comprobación se integra con las alertas existentes de Prometheus y las alertas opcionales de Slack.

| Empieza aquí para averiguar… | Qué ejecutar | Evidencia |
| --- | --- | --- |
| Si el cliente HTTP real de nuestra aplicación puede negociar X25519MLKEM768 | El fixture pytest `pq_tls_server`. Dirige el cliente a su URL y confía en su CA temporal. | Grupos de solicitudes de prueba completadas y handshakes fallidos observados por el fixture. |
| Qué negociará el endpoint TLS desplegado con nuestra sonda | Instala el mismo wheel y ejecuta `pqtls-check https://your-host`. | Un handshake TLS 1.3 verificado. La sonda no envía solicitudes HTTP. |
| Qué usan los clientes en este despliegue de NGINX | Ejecuta `pqtls-collector` junto al registro de acceso HTTPS y consulta `/metrics`. | Recuento de solicitudes por clase de grupo negociado en ese terminador TLS. |

Para configurar, consulta el [ejemplo del fixture](#run-the-demo), la [guía de sondas y telemetría](monitoring/README.md) o el [inicio rápido del colector](collector/README.md). Para comparar resultados, reproducir las suites y conocer los límites probados, usa la [guía de validación](TESTING.md).

<a id="run-the-demo"></a>

## Ejecutar la demostración

Extrae el archivo, abre el directorio `pytest-pqtls` y ejecuta estos comandos. La configuración más sencilla usa Python 3.15+ enlazado con OpenSSL 3.5+ y el grupo híbrido disponible.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

En PowerShell, activa el entorno con `.venv\Scripts\Activate.ps1`. El plugin se registra mediante el punto de entrada de pytest. También se puede instalar desde el código fuente con `python -m pip install .`.

El resultado esperado es una carga correcta y `{'X25519MLKEM768': 1}`. Para mostrar una regresión en la *misma* prueba desde un shell POSIX, ejecuta:

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

Este comando termina intencionadamente con el código 1. La carga devuelve 200 y luego el fixture informa del grupo clásico observado. En PowerShell define `$env:PQTLS_DEMO_CLASSICAL = "1"` antes de ejecutar pytest y elimínalo después con `Remove-Item Env:PQTLS_DEMO_CLASSICAL`.

## Usa el entorno Python real de tu aplicación

Si la aplicación usa una versión anterior de Python, instala el wheel en el entorno de pruebas de la aplicación. Indica al asistente un intérprete distinto que sí sea compatible. Solo el servidor se ejecuta con ese intérprete.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` establece la misma ruta para un trabajo de CI. El intérprete de la aplicación puede cargar el plugin con Python 3.10+ y debe admitir el grupo híbrido para que pase la demostración positiva. Si el entorno de la aplicación no admite híbrido, el fallo de la aserción es lo esperado. Para instalar el asistente en un equipo de desarrollo, una opción es `uv python install 3.15`; usa después la ruta indicada por `uv python find 3.15`.

## Añádelo a una prueba existente

Usa el cliente habitual de la aplicación y una conexión nueva. Proporciona la URL base del fixture y su CA temporal mediante las mismas rutas de configuración que ya utiliza la aplicación. Conserva sus parámetros normales de intercambio de claves. Este ejemplo supone que ya existe una fábrica de clientes con esas opciones.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

El fixture acepta GET y POST de longitud fija en cualquier ruta, y responde `200 ok` por HTTP/1.x. Los clientes deben poder acceder directamente a loopback y confiar en la CA del fixture. Las pruebas que necesiten una respuesta específica de la aplicación, HTTP/2 o cargas fragmentadas requerirán una ampliación. Cada instancia del fixture tiene su propio puerto, CA, asistente y observaciones. Cierra la conexión tras cada respuesta y descarta los cuerpos de las solicitudes.

| Resultado | Significado |
| --- | --- |
| Correcto | Se completó al menos una solicitud y todas las conexiones observadas que llevaron solicitudes negociaron el grupo híbrido objetivo. La aserción devuelve el recuento por grupo. |
| Grupo clásico notificado | La solicitud HTTP funcionó con intercambio de claves clásico. Comprueba la biblioteca TLS del cliente y los grupos configurados. |
| Sin solicitud completada, error de handshake o grupo ausente | El fixture carece de evidencia fiable. La aserción falla e informa del motivo. |
| Error al configurar el asistente | Comprueba el intérprete seleccionado, su OpenSSL enlazado y los grupos disponibles. |

Esta medición cubre las conexiones ejercitadas por la prueba. Un balanceador de carga o proxy de producción puede negociar otro grupo. La CA temporal usa firmas de certificado convencionales. El tráfico de producción, las firmas poscuánticas y otros protocolos de aplicación requieren sus propias comprobaciones.

## Reproducir las pruebas del prototipo

Instala las dependencias de prueba adicionales en el mismo entorno que pytest y ejecuta:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

Las pruebas cubren urllib y HTTPX, clientes híbridos y clásicos, conexiones mixtas, ausencia de solicitudes, rechazo de certificados, errores de configuración y limpieza tras una aserción. El ejemplo realiza la carga con los valores normales del cliente. Para reconstruir el wheel incluido, ejecuta `python -m pip wheel --no-deps . -w dist`.
