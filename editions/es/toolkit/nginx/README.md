# Habilitar el intercambio híbrido de claves en un endpoint HTTPS de NGINX

El responsable del servicio puede cambiar lo que negocian las nuevas conexiones configurando la instancia de NGINX que termina TLS. La aplicación puede estar escrita en cualquier lenguaje. Si el TLS público termina en un CDN o balanceador administrado, configura ese servicio para cambiar la conexión orientada al cliente. Un perfil de origen de NGINX solo se aplica a las conexiones que llegan a ese origen.

Estos dos perfiles opcionales usan la implementación TLS de OpenSSL. El colector puede ejecutarse junto a cualquiera de ellos o por separado.

| Política del endpoint | Cliente TLS 1.3 compatible con híbrido | Cliente solo clásico |
| --- | --- | --- |
| [Preferir híbrido](policies/prefer-hybrid.conf) | Da prioridad a X25519MLKEM768 en handshakes completos cuando el cliente lo anuncia. Un reintento puede añadir un viaje de ida y vuelta si inicialmente el cliente solo envió una clave clásica. | Puede conectarse con un grupo clásico permitido (X25519, P-256 o P-384), sujeto a las políticas de protocolo, certificado y cifrado del endpoint. |
| [Exigir híbrido](policies/require-hybrid.conf) | Requiere TLS 1.3 y X25519MLKEM768. El perfil desactiva los tickets sin estado, la caché de sesiones y los datos tempranos. El servicio probado siguió enviando mensajes de ticket. En los intentos de reanudación se completaron negociaciones nuevas y completas. HTTP keep-alive permite varias solicitudes en una misma conexión. | El handshake TLS falla antes de HTTP. Esto también se aplica a clientes TLS 1.2 y a los que solo admiten otros grupos híbridos. |

**Para una API pública**, empieza con la política preferente en staging. Incluye SDK, comprobaciones de estado y pasarelas en las pruebas de compatibilidad. Este perfil fija una lista concreta de grupos de reserva; comprueba los clientes que dependan de otros grupos. **Para una API interna con una flota de clientes administrada**, usa la política obligatoria tras verificar esos clientes. Las conexiones ya establecidas pueden continuar tras una recarga gradual.

## Aplicar un perfil

1. Usa una compilación NGINX HTTP SSL enlazada con OpenSSL 3.5+ que admita X25519MLKEM768. Comprueba `nginx -V`. Un comando openssl instalado por separado puede usar otra biblioteca TLS. La prueba incluida ejercita el binario real de NGINX.
2. Copia el archivo elegido de `nginx/policies/` a un directorio administrado por el despliegue, por ejemplo `/etc/nginx/pqtls/policies/`. En el bloque HTTPS `server`, añade un include. Ejemplo:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   Para aplicar la política estricta, elige `require-hybrid.conf`. Combina directivas TLS superpuestas en el nivel de configuración correspondiente para que cada una aparezca una sola vez. Revisa los ajustes heredados `ssl_conf_command` por si hay políticas de grupos en conflicto. Usa un listener TLS dedicado para el perfil obligatorio, o configura y prueba todos los hosts virtuales que lo comparten, incluido el servidor predeterminado. Confirma que no se pueda acceder a la aplicación por una ruta de entrada alternativa o en texto claro no prevista.
3. Valida con `nginx -t`, recarga mediante el proceso habitual y prueba conexiones nuevas. Para revertir, restaura las directivas anteriores y repite la validación y recarga. Los perfiles del toolkit vienen inactivos.

## Verificar la política desplegada

Ejecuta `pqtls-check https://your-host --require-hybrid` con la raíz de confianza adecuada para confirmar un handshake híbrido correcto desde esa ruta de cliente. Esta comprobación positiva puede pasar con ambos perfiles. Para verificar la aplicación estricta, prueba también un cliente solo clásico. Usa el mismo nombre de host, verificación de certificado y ruta de red que en la comprobación positiva. Confirma el rechazo del handshake TLS en el endpoint estricto. Un error DNS, un rechazo TCP o un error de certificado son resultados distintos.

El colector informa de los grupos de las solicitudes completadas que se registraron. En la configuración probada, los handshakes rechazados antes de HTTP no generan registros de acceso. Para contar clientes rechazados, utiliza telemetría de handshake en el terminador. Ningún perfil ofrece firmas de certificados poscuánticas ni protecciones de capa de aplicación. Mantén la cadena de certificados, autenticación y autorización habituales del endpoint.

## Detectar cambios posteriores de política

Usa la [comprobación de deriva de disco y runtime](DRIFT.md) para comparar una base revisada con el comportamiento efectivo de un endpoint en ejecución.

## Reproducir las pruebas locales

Desde la raíz del toolkit, usa Python 3.15+ compatible con grupos, CLI de OpenSSL 3.5+ y NGINX compatible:

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

La prueba valida cada configuración incluida, ejecuta un NGINX aislado en loopback con certificados de prueba RSA y ECDSA P-256, verifica el nombre de host y la confianza del certificado, comprueba el grupo negociado en el cliente y confirma qué solicitudes llegaron al controlador HTTP. Cubre un cliente solo híbrido, uno que anuncia híbrido pero envía primero una clave clásica, un cliente TLS 1.3 solo clásico y uno TLS 1.2. Estas comprobaciones cubren handshakes completos. El rendimiento de producción, otros terminadores TLS y QUIC requieren mediciones aparte.

[Preferencias de grupos de OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [Configuración HTTPS de NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [Selección de servidores virtuales de NGINX](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
