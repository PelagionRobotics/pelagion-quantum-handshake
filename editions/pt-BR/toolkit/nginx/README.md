# Habilite troca de chaves híbrida em um endpoint HTTPS do NGINX

O responsável pelo serviço pode alterar o que novas conexões negociam configurando a instância NGINX que termina TLS. A aplicação pode ser escrita em qualquer linguagem. Se o TLS público terminar em um CDN ou balanceador de carga gerenciado, configure esse serviço para alterar a conexão voltada ao cliente. Um perfil de origem do NGINX se aplica somente às conexões que chegam a essa origem.

Estes dois perfis opcionais usam a implementação TLS do OpenSSL. O coletor pode funcionar junto a qualquer um dos perfis ou de forma independente.

| Política do endpoint | Cliente TLS 1.3 compatível com híbrido | Cliente somente clássico |
|---|---|---|
| [Preferir híbrido](policies/prefer-hybrid.conf) | Prioriza X25519MLKEM768 em handshakes completos quando anunciado pelo cliente. Uma nova tentativa pode acrescentar uma ida e volta se o cliente inicialmente enviar apenas um key share clássico. | Pode conectar usando um grupo clássico permitido (X25519, P-256 ou P-384), sujeito à política de protocolo, certificado e cifra do endpoint. |
| [Exigir híbrido](policies/require-hybrid.conf) | Exige TLS 1.3 e X25519MLKEM768. O perfil desativa os tickets sem estado, o cache de sessões e os dados antecipados. O serviço testado continuou enviando mensagens de ticket. As tentativas de retomar a sessão resultaram em novos handshakes completos. O HTTP keep-alive permite várias requisições na mesma conexão. | O handshake TLS falha antes do HTTP. Isso também se aplica a clientes TLS 1.2 e a clientes que suportam apenas outros grupos híbridos. |

**Para uma API pública**, comece com a política preferencial em staging. Inclua SDKs, verificações de integridade e gateways no teste de compatibilidade dos clientes. Esse perfil define uma lista específica de grupos de fallback; verifique clientes que dependem de outros grupos. **Para uma API interna com frota de clientes gerenciada**, use a política obrigatória após verificar esses clientes. Conexões estabelecidas podem continuar durante um reload gracioso.

## Aplique um perfil

1. Use uma compilação NGINX HTTP SSL vinculada ao OpenSSL 3.5+ com suporte a X25519MLKEM768. Verifique com `nginx -V`. Um comando openssl instalado separadamente pode usar outra biblioteca TLS. O teste empacotado exercita o binário real do NGINX.
2. Copie o arquivo escolhido de `nginx/policies/` para um diretório gerenciado pela implantação, como `/etc/nginx/pqtls/policies/`. No bloco `server` HTTPS, adicione um include. Por exemplo:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   Para impor a política, escolha `require-hybrid.conf`. Mescle diretivas TLS sobrepostas nesse nível de configuração para que cada uma apareça uma vez. Inspecione as configurações herdadas de `ssl_conf_command` em busca de políticas de grupos conflitantes. Use um listener TLS dedicado para o perfil obrigatório ou configure e teste todos os hosts virtuais que o compartilham, inclusive o servidor padrão. Confirme que a aplicação não pode ser acessada por um caminho de entrada alternativo ou em texto simples não intencional.
3. Valide com `nginx -t`, recarregue pelo processo normal de implantação e teste conexões novas. Para reverter, restaure as diretivas anteriores e repita a validação e o reload. O toolkit distribui os perfis inativos.

## Verifique a política implantada

Execute `pqtls-check https://your-host --require-hybrid` com a raiz de confiança apropriada para confirmar um handshake híbrido bem-sucedido nesse caminho de cliente. Essa verificação positiva pode passar com qualquer perfil. Para verificar a imposição estrita, teste também um cliente somente clássico. Use o mesmo hostname, verificação de certificado e caminho de rede da verificação positiva. Confirme a rejeição do handshake TLS no endpoint estrito. Falha de DNS, recusa TCP ou erro de certificado são resultados diferentes.

O coletor informa grupos de requisições registradas concluídas. No arranjo testado, handshakes rejeitados antes do HTTP não produzem registro de access log. Use telemetria no nível do handshake no terminador quando precisar contar clientes rejeitados. Nenhum dos perfis oferece assinaturas de certificado pós-quânticas nem proteções na camada de aplicação. Mantenha a cadeia normal de certificados, autenticação e autorização do endpoint conforme o processo habitual.

## Detecte alterações posteriores de política

Use a [verificação de drift de disco e runtime](DRIFT.md) para comparar uma linha de base revisada com o comportamento efetivo de um endpoint em execução.

## Reproduza os testes locais

Na raiz do toolkit, use Python 3.15+ compatível com grupos, CLI do OpenSSL 3.5+ e NGINX compatível:

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

O teste valida cada configuração empacotada, executa um NGINX isolado no loopback com certificados de teste RSA e ECDSA P-256, verifica hostname e confiança do certificado, confere o grupo negociado no cliente e confirma quais requisições chegaram ao handler HTTP. Abrange um cliente somente híbrido, um cliente que anuncia híbrido mas inicialmente envia apenas um key share clássico, um cliente TLS 1.3 somente clássico e um cliente TLS 1.2. Essas verificações cobrem handshakes completos. Desempenho em produção, outros terminadores TLS e QUIC exigem medições separadas.

[Preferências de grupo do OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [Configuração HTTPS do NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [Seleção de servidor virtual do NGINX](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
