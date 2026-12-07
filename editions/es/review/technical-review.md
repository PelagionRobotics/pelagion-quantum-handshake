# Revisión adversarial de pytest-pqtls 0.7.0

**4 de diciembre de 2026 · Producto revisado y decisión de lanzamiento**

El toolkit distingue los perfiles NGINX preferente y obligatorio en pruebas controladas y observa intercambio híbrido en solicitudes reales. Es adecuado para un piloto de staging supervisado. **Aplazar el uso del código de salida del runner o las métricas fixture como único gate de producción.** Ambos pueden dar una señal de éxito aunque haya fallado parte de la medición. Cinco hallazgos tienen alto impacto bajo las condiciones descritas. Las correcciones prioritarias se refieren a manejo de evidencia y supervisión de procesos; no se propone cambiar primitivas criptográficas.

El paquete entregado es exactamente la versión revisada. SHA-256: `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0`. Referencias como `jobs.py:85` apuntan a `src/pytest_pqtls/` en ese archivo salvo indicación distinta. Las soluciones indicadas son propuestas.

## Método

Cuatro agentes GPT-6.2 Sol, con razonamiento extra alto, recibieron tareas separadas: revisión técnica de TLS, fixtures, colector y evidencia; reintentos, cola y ciclo de vida runner, Prometheus, CI y empaquetado; y dos análisis independientes de estándares y guías oficiales, uno IETF/IANA/NIST y otro NGINX/OpenSSL/operaciones. El responsable verificó rutas de lanzamiento, fuentes, hash del archivo y observaciones seleccionadas, volvió a ejecutar las suites distribuidas y repitió la matriz manual de handshakes. Es una revisión interna del software con observaciones locales reproducibles.

**Prioridades.** Alta: éxito falso, sustitución insegura de archivos o proceso no contenido con consecuencia operativa importante. Media: pérdida de evidencia, diagnóstico engañoso o fallo operativo en condiciones más restringidas. Baja: defecto acotado de validación o estado. Describen impacto del despliegue, no puntuaciones formales de vulnerabilidad.

## Hallazgos de prioridad alta

### H1. Una sonda interrumpida puede superar el gate de despliegue

**Observado.** Terminó un handshake verificado. La sonda emitió el resultado y recibió SIGTERM antes de escribir las métricas. El estado del hijo fue −15 en Linux, no había instantánea y `pqtls-run trigger` devolvió 0. El responsable reprodujo lo mismo. El grupo en JSON era real, pero el éxito del trabajo era incorrecto. Los vaciados de cola usan la misma agregación. Caso reproducido mediante activación en línea. Véanse `jobs.py:111–125` y `runner.py:56, 79–83`.

**Acción.** Para comprobaciones obligatorias, valida resultado del trabajo e hijo, artefacto reciente requerido e identidad antes de promover; rechaza señal o publicación ausente. **Corrección:** convertir salidas/señales inesperadas en error operativo estructurado, código 2, conservar estado original y evidencia TLS, y probar tanto ejecución en línea como en cola.

### H2. El fixture puede declarar éxito mientras aún se registra un handshake fallido

**Observado.** Tras una solicitud híbrida verificada, se rechazó un intento TLS 1.2. Una aserción inmediata podía leer la instantánea anterior antes de que el auxiliar escribiera el error. El revisor técnico observó 19 falsos éxitos de 30 iteraciones y el responsable 22 de otras 30. Esto demuestra una carrera de planificación, no su frecuencia en producción. Dos pruebas existentes añaden otra solicitud exitosa, que sincroniza con el auxiliar secuencial. Véanse `_server.py:36–46`, `plugin.py:86–110` y `tests/test_fixture.py:52, 131`.

**Acción:** en pruebas que provoquen rechazo, comprueba directamente el resultado del cliente rechazado y conserva esa evidencia. **Corrección:** barrera explícita para todas las operaciones iniciadas y una instantánea coherente; probar aserción inmediata tras rechazo sin solicitud adicional ni espera arbitraria.

### H3. La pérdida de un worker xdist puede dejar una instantánea fixture reciente completamente híbrida

**Observado.** Un worker comunicó observación correcta; luego se perdió el worker de una prueba con fixture. Pytest informó fallo, pero las métricas guardadas indicaban híbrido 1, clásico 0 e inconcluso 0, combinación aceptada como híbrido verificado por la regla Prometheus incluida. El controlador recopila informes de teardown y acepta salida 1 si recibió algún recuento. Véanse `plugin.py:59–72` y `monitoring/pqtls.rules.yml:9–16`.

**Acción:** trata pérdida de worker como evidencia incompleta aunque la instantánea TLS sea reciente; exige también el resultado pytest original. **Corrección:** representar explícitamente observaciones incompletas y pérdida de worker; un crash debe ser inconcluso, distinguible de un fallo de prueba ordinario con observaciones TLS completas.

### H4. El destino de métricas puede sobrescribir un include de política NGINX

**Observado.** Con permisos de escritura, una comprobación cuyo destino métrico apuntaba a un include temporal activo devolvió 0 y lo sustituyó por texto Prometheus; la siguiente prueba de configuración NGINX falló. El verificador protege configuración principal y base, pero el reemplazo atómico final aún puede afectar un include. Véanse `drift.py:199–205, 224–229` y `metrics.py:63`.

**Acción:** concede acceso de solo lectura a configuración, base y confianza; permite escritura solo en otro directorio de métricas. **Corrección:** restringir o validar destinos antes de medir, incluidos includes y entradas explícitas. Probar que una ruta rechazada conserva bytes originales y que el directorio válido funciona.

### H5. El plazo del fixture puede dejar vivo el auxiliar TLS

**Observado.** Un fixture real superó un plazo gestionado de 2 s. El runner informó `job_deadline`, pero el auxiliar siguió aceptando conexiones locales. El plazo termina el proceso pytest directo y la limpieza normal se ejecuta dentro de pytest; la repetición puede dejar listeners, procesos y material temporal. Véanse `jobs.py:84–88`, `plugin.py:136, 157–164` y `_server.py:98`.

**Acción:** ejecuta cada fixture gestionado en un ámbito de procesos o contenedor con duración limitada y elimina todo el ámbito al terminar. **Corrección:** supervisar descendientes en plataformas admitidas, recolectarlos tras timeout y verificar que desaparecen proceso, puerto y credenciales temporales.

## Hallazgos adicionales

| Prioridad / ubicación | Evidencia y consecuencia | Corrección y criterio |
|---|---|---|
| Media, potencialmente alta en supervisión no atendida · `collector/src/follow.rs:22–30, 110–122` | Durante rotación, un FIFO de reemplazo bloqueó apertura antes de comprobar archivo regular. Tras volver a un archivo, dos registros no se contaron y salud siguió en 1. | Apertura no bloqueante, verificar tipo y antigüedad de último sondeo correcto; probar archivo sano → FIFO → archivo sano. Vigilar frescura independiente. |
| Media · `jobs.py:85–86`, `runner.py:79–80` | Un test emitió un byte no UTF-8 y decodificación estricta falló antes de guardar el resultado; el trabajo quedó activo y recuperación podía repetir efectos. | Capturar bytes con política de decodificación definida y guardar error terminal por trabajo cuando corresponda; comprobar que prueba binaria y sucesor en cola terminan una vez. |
| Media · `runner.py:34–37`, `jobqueue.py:70–74` | Reproducir evento retenido tras quitar ruta devuelve error de tipo no configurado en lugar de acuse de duplicado. | Validar sobre y buscar ID/tipo retenidos en transacción antes de resolver rutas nuevas; probar cambios de ruta y conflictos. |
| Media · `jobs.py:91–109`, `plugin.py:175–176` | Fallo temporal al iniciar auxiliar se recuperó, pero con captura pytest por defecto el resultado no incluyó diagnóstico; con captura desactivada sí. | Preservar diagnósticos estructurados aparte de la captura; probar captura activa/inactiva. |
| Media · `monitoring/pqtls.rules.yml:9–30` | Reglas notificaron regresión alta 24 h 10 min tras última ejecución híbrida; evaluaciones repetidas rejuvenecieron estado y desplazaron límite esperado de 24 h. | Mantener hora real de finalización verificada; probar justo dentro/fuera de 24 h con scrapes continuos. |
| Media · `drift.py:74, 94–101` | Resolver usó solo primera dirección; primera respuesta IPv6 volvió inconclusa una deriva aunque la comprobación IPv4 fijada coincidiera con el listener IPv4 funcional. | Evaluar direcciones aprobadas o elegir una accesible y mantenerla para todas las ofertas; registrar rutas no probadas y mantener visibles fallos de certificado/política. |
| Baja · `probe.py:26, 63` | Timeout finito enorme pasó validación y causó overflow no capturado; no produjo JSON y salió 1, igual que resultado clásico en enforcement. | Validar límites de plataforma; exceso debe salir 2 como entrada inválida. |
| Baja · `ci/gitlab-pqtls.yml:16–24` | Entrada inválida sin instantánea: sonda devolvió 2, plantilla CI 1; pipeline falló con motivo ambiguo. | Preservar error de sonda o clasificar publicación ausente como fallo operativo; probar artefacto ausente. |

## Correspondencia con guías oficiales

| Afirmación/supuesto | Resultado | Consecuencia |
|---|---|---|
| Grupo híbrido objetivo estandarizado | Alineado: RFC 10024 define tres grupos TLS 1.3 ECDHE/ML-KEM y sus IDs coinciden con IANA. | Sonda, fixture y perfil estricto centran X25519MLKEM768; colector cuenta también los otros dos. Mantén esta distinción en paneles. [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| Política preferente actualiza cliente que envía primero clave clásica | Alineada para versiones/oferta probadas: tupla separada por barra negoció híbrido; lista plana separada por dos puntos eligió X25519. | Repetir combinación de grupo anunciado y clave inicial tras cambios de biblioteca o listener. [Preferencias OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| Rechazo de TLS 1.2 demuestra versión deshabilitada | No es una afirmación general válida: listener con TLS 1.2 habilitado pero ECDHE incompatible rechazó oferta; release informó deriva de disco y runtime coincidente. | “Coincide” solo describe ofertas muestreadas; verifica ajustes efectivos para declarar versión deshabilitada. [HTTPS NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| Ajustes estrictos evitan reanudación | Sesiones nuevas y guardadas hicieron nuevos handshakes en pruebas estrictas; seguían apareciendo mensajes de ticket TLS 1.3. El control preferente reanudó. | Comprobar New/Reused antes y después; matizar afirmación de emisión de tickets. [Tickets OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| Registros de acceso revelan uso híbrido de producción | Miden solicitudes HTTP registradas en la ruta observada; varias solicitudes pueden compartir handshake y handshakes rechazados no generan entradas. `collector/src/metrics.rs:26–37` también cuenta como híbrido un registro anterior a TLS 1.3 marcado con ID de grupo híbrido, porque confía en el par protocolo/grupo. | Definir denominador y vigilar desconocidos, inválidos, frescura y señal independiente; añadir control de pares imposibles. [Registro NGINX](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| Grupo correcto prueba migración PQ o cumplimiento | Solo observa un establecimiento de clave específico. Autenticación, firmas PQ, validación de módulo, inventario de datos, otros terminadores y políticas requieren evidencia adicional. | Asociar resultado a responsable, conexión, build y ámbito; consultar también la guía de campo. [Transición NIST](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## Verificación y límites del lanzamiento

- **85 pruebas Python pasaron dos veces**, con Python 3.15.2 y 3.12.16 más auxiliar 3.15.2. Pasaron siete pruebas Rust. Ambos modos de registro NGINX contaron 100 solicitudes. Pasaron pruebas nativas de deriva NGINX, dos suites Prometheus y alertas/recuperación Alertmanager hacia receptor local compatible con Slack.
- Una prueba de concurrencia en base limpia admitió uno de ocho envíos concurrentes y reconoció siete duplicados en cada una de diez rondas. La limitación documentada de un worker por base y la recuperación acotada tras crash son restricciones reales.
- Pasaron pruebas de política NGINX incluidas y matriz OpenSSL independiente en loopback. Faltan mediciones de rendimiento y latencia de producción, cambios de descubrimiento de servicios, clientes/réplicas heterogéneos y QUIC. El receptor Slack local acredita formato y rutas en esa configuración.
- **La publicación open source requiere decisión del responsable.** El ZIP de 51 entradas incluye fuente, wheel, colector Linux x86-64 y documentación. No incluye LICENSE en raíz, y los manifiestos Python/Rust no declaran licencia. Elige términos de redistribución y añade texto y metadatos antes de anunciarlo como código abierto. [Definición Open Source](https://opensource.org/osd)
- **Promoción:** cerrar H1–H5 y repetir sus criterios junto a las suites. Después probar clientes reales, entradas de configuración de solo lectura, identidades por réplica y rollback medido. Documentar la limitación de frescura del colector antes de alertas desatendidas. Rendimiento de producción y ejecución CI alojada del par enforcement requieren validación aparte.
