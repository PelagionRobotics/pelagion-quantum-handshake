# pqtls-collector 0.8.0

Executável Rust independente para observar os grupos de troca de chaves registrados pelo NGINX em requisições HTTPS. Ele acompanha um arquivo local dedicado e oferece métricas Prometheus por HTTP. A fixture Python e a sonda de implantação podem ser instaladas separadamente.

## Execute em um host Linux

Na raiz do toolkit extraído, use `bin/linux-x86_64/pqtls-collector` em Linux x86-64 com glibc 2.34+ e libgcc_s. Se o utilitário unzip removeu o bit executável, execute `chmod +x bin/linux-x86_64/pqtls-collector`. Em outros sistemas Unix, compile o crate localmente com Rust 1.70+.

1. Copie `collector/examples/nginx-http.conf` e o diretório `log-modes/` adjacente para `/etc/nginx/pqtls/` (ou outro diretório de configuração). No bloco NGINX `http`, adicione:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   Em cada servidor HTTPS a medir, adicione **um** include de modo junto aos logs de acesso normais. A configuração padrão usa:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   Para optar pelo buffer, substitua `unbuffered.conf` por `buffered.conf` nessa linha. Use o mesmo modo para cada servidor que grave no mesmo caminho de log TLS. Uma instalação existente também pode ativar buffering adicionando `buffer=4k flush=1s` à diretiva `access_log` TLS dedicada. Mantenha uma diretiva para esse log.

   | Modo | Quando o coletor pode ler cada registro |
   |---|---|
   | Sem buffer (padrão) | Assim que o NGINX grava o registro da requisição e o coletor lê o arquivo na próxima vez. |
   | Com buffer (opcional) | Depois que o NGINX descarrega seu buffer de 4 KiB. Com tráfego leve, isso acrescenta cerca de um segundo antes do próximo polling do coletor. Com tráfego mais intenso, o buffer pode encher antes. Uma saída abrupta do worker pode perder registros pendentes. |

   Para voltar, selecione `unbuffered.conf` (ou remova os dois parâmetros de buffering), valide e recarregue como no passo 2. Ambos os modos usam o mesmo caminho, comando do coletor e contadores Prometheus.

   Se o servidor herdar logs de acesso do pai, repita as diretivas herdadas no servidor ou adicione o log do coletor no nível pai. Verifique substituições de access log no nível location. Mantenha o writer NGINX e o reader do coletor apontados para o mesmo arquivo. Contêineres devem montar o diretório de logs para que o leitor veja os arquivos substitutos após a rotação.

2. Execute `nginx -t` e recarregue o NGINX pelo processo normal de implantação. NGINX 1.21.5+ com OpenSSL 3.0+ suporta a variável do grupo negociado. A negociação híbrida também requer um grupo suportado pelo cliente e pelo terminador. O teste ao vivo incluído usou NGINX 1.26.3 e OpenSSL 3.5.9.

3. Inicie o coletor como usuário com acesso de leitura ao log.

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. Envie uma requisição HTTPS e inspecione o resultado em outro terminal.

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` significa que o arquivo estava acessível no último polling. Uma amostra válida se parece com `pqtls_live_requests_total{class="hybrid"} 1`. Conecte o Prometheus usando `examples/prometheus.yml` no diretório do coletor. O listener padrão aceita scrapes locais. Para scrape remoto, use `--listen PRIVATE_IP:9469` em uma rede de monitoramento confiável. O endpoint oferece HTTP sem autenticação.

## O que é contado

Cada entrada completa do access log incrementa um contador de requisição. Reutilização de conexão e multiplexação HTTP/2 podem produzir muitas entradas para um handshake. Handshakes com falha e tráfego TLS sem entrada no access log não fazem parte dessa métrica. Restrinja o log dedicado ao terminador TLS que atende os clientes de interesse. Se um CDN terminar o TLS público, um coletor na origem observa o trecho até a origem.

| Métrica ou classe | Significado |
|---|---|
| `hybrid` | X25519MLKEM768, SecP256r1MLKEM768 ou SecP384r1MLKEM1024 permitidos por nome ou ID TLS hexadecimal atribuído. |
| `classical` | Grupos permitidos X25519, X448, NIST P-256/P-384/P-521 ou FFDHE, incluindo aliases comuns e seus IDs TLS hexadecimais. |
| `missing` | O log inclui um grupo vazio ou marcador de valor ausente do NGINX. |
| `unknown` | O campo de grupo tem valor fora dessas listas. Inclui outros grupos híbridos, experimentais e PQ independentes até que sejam adicionados mapeamentos. |
| `pqtls_live_invalid_records_total` | Linhas completas com schema inesperado, codificação inválida ou comprimento acima de 512 bytes. |
| `pqtls_live_log_source_up` | Saúde do acompanhamento de arquivo no último polling. Zero quando a fonte está ausente ou ilegível. |

O formato dedicado é `pqtls1|$ssl_protocol|$ssl_curve`. Não inclui endereços de cliente, URLs, corpos de requisição nem rótulos fornecidos pelo usuário. O NGINX pode registrar o grupo negociado pelo nome ou em hexadecimal. A variável `$ssl_curves` no plural descreve os grupos oferecidos pelo cliente. [Variáveis SSL do NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [Grupos TLS suportados pela IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## Alertas e limites operacionais

A [integração opcional com Slack](../monitoring/slack/README.md) encaminha alertas de tráfego ao vivo e saúde do coletor pelo Alertmanager.

A política de exemplo alerta quando tráfego clássico excede 5% das requisições classificadas durante cinco minutos, com pelo menos 100 requisições classificadas em uma janela móvel de dez minutos. Uma regra separada acompanha lacunas nas evidências de grupo. Trate os limites como configurações de implantação. Um endpoint totalmente ocioso com logs legíveis não gera alerta de participação de grupos. Use a sonda ativa de implantação do toolkit quando precisar de um sinal independente durante períodos ociosos.

O coletor consulta um arquivo ocioso a cada 100 ms e expõe um conjunto fixo de séries. Adicionar o log NGINX implica um registro formatado adicional por requisição registrada e a E/S associada. Vazão e impacto no proxy exigem benchmark específico da carga de trabalho.

Para rotação rename-and-create, configure o NGINX para reabrir o arquivo novo. O coletor drena o arquivo antigo e monitora um inode anterior para gravações tardias até cinco segundos de inatividade ou a próxima rotação. Prefira esse estilo. truncate-and-regrow que ocorre inteiramente entre pollings pode pular bytes com copytruncate. A posição inicial padrão é o fim de um log existente. Contadores ficam em memória e são zerados ao reiniciar o processo. Entradas gravadas durante a indisponibilidade podem ser perdidas. Para uma reprodução deliberada, use `--from-start`, que lê o arquivo atual desde o byte zero. Mantenha métricas de reprodução separadas dos scrapes ao vivo.

## Compile e reproduza as verificações

No diretório `collector`, compilação Rust e testes unitários não precisam de crates de terceiros.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

O teste NGINX exercita os dois modos de log distribuídos com o mesmo binário coletor. Cada modo recebe uma requisição HTTPS híbrida e 99 clássicas, incluindo 98 em uma conexão keep-alive. O teste também envia HTTP simples e abre uma conexão TLS sem enviar HTTP. Ele espera a contagem completa enquanto o NGINX está em execução; assim, a predefinição com buffer exercita o flush temporizado. NGINX e CLI OpenSSL devem suportar X25519MLKEM768 para este teste.

Se o endpoint estiver acessível mas todas as contagens forem zero, verifique o indicador de saúde do arquivo, envie uma requisição HTTPS após iniciar o coletor e confirme que o servidor ou location NGINX relevante emite o log dedicado. Na configuração testada, uma sonda só de handshake não gera amostra de requisição. Consulte o [guia de validação](../TESTING.md) para casos de inicialização, replay e alertas.

### Configure tentativas para a fonte de log

Use `--max-retries 0` para uma tentativa ou `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` para uma janela limitada de recuperação. Se a contagem de tentativas for omitida, a recuperação continua indefinidamente. Uma consulta bem-sucedida zera a contagem de falhas consecutivas. Use `--poll-ms` para mudar o intervalo de polling ocioso. Quando o orçamento de tentativas se esgota, o listener de métricas continua disponível e a saúde da fonte fica em zero. Após reparar a fonte de log, reinicie o coletor. [Opções de retry e entrega](../execution/README.md)
