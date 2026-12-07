# Verifique TLS híbrido em um serviço em execução

**Artigo de pesquisa prático para engenheiros de plataforma e responsáveis por serviços**  
4 de dezembro de 2026 · Padrões e orientações de implementação · Independente de qualquer toolkit de monitoramento

## Resumo

Um serviço pode negociar um grupo híbrido com um cliente moderno e ainda aceitar clientes somente clássicos. Descrevemos como um operador pode distinguir essas políticas usando configuração aprovada, handshake positivo verificado, controle somente clássico e observações no nível de requisição. Comparamos os padrões primários e manuais de implementação com testes loopback em NGINX 1.26.3 e OpenSSL 3.5.9. Ambas as políticas passaram na verificação positiva. Nesta matriz de dois perfis, somente o listener estrito rejeitou o controle clássico somente TLS 1.3. Um experimento separado mostrou que colocar o grupo híbrido primeiro em uma lista plana de grupos ainda podia resultar em negociação clássica. Os procedimentos requerem NGINX, OpenSSL e um shell.

### O que os padrões estabelecem

| Autoridade | O que estabelece | Decisão deixada ao operador |
|---|---|---|
| NIST FIPS 203 [1] | Algoritmo ML-KEM e conjuntos de parâmetros. | Selecionar implementação compatível e requisitos de garantia aplicáveis. |
| IETF RFC 9846 e RFC 10024 [2, 3] | TLS 1.3 e três grupos nomeados interoperáveis ECDHE/ML-KEM. | Escolher grupos aceitáveis, compatibilidade de cliente e ponto de imposição da política. |
| IANA TLS Supported Groups [4] | Identificadores no protocolo e estado de recomendação do registro. | Manter valores desconhecidos ou legados distinguíveis nas evidências. |
| NIST IR 8547 e CSWP 39 Update 1 [5, 6] | Orientação de migração e agilidade criptográfica. | Inventariar dependências, atribuir responsáveis e planejar mudanças reversíveis. |

Um handshake novo verificado mostra qual grupo de estabelecimento de chaves foi negociado naquele trecho TLS. Cadeia de certificado, algoritmos de assinatura e identidade do serviço continuam sendo controles separados. Em implantação regulamentada, verifique módulo, versão e modo de operação específicos diante da política de segurança e validação aplicável. O nome do grupo negociado, isoladamente, não estabelece esse status. [1, 3, 7, 8]

**Escopo.** O exemplo cobre conexões TCP/TLS novas até um terminador HTTPS. QUIC, interceptação TLS, certificados de cliente, retomada de sessão e autorização da aplicação precisam de evidências próprias quando implantados. As medições locais estabelecem o comportamento de uma combinação de builds; não fornecem estimativa de vazão de produção.

<!-- page -->

## 1. Escolha uma política para cada trecho TLS

Liste cada listener alcançável externa ou internamente. Para cada um, registre nome DNS, porta, responsável pela terminação TLS, IDs de backend ou réplica, bibliotecas cliente, bundle CA, responsável pelo certificado e contato de rollback. Desenhe separadamente os trechos navegador-CDN e CDN-origem. Uma marca verde na origem pouco informa sobre o que o navegador negocia com o CDN. Inclua probes de integridade, SDKs antigos, sidecars de service mesh e clientes batch no inventário de compatibilidade. Defina prioridades segundo sensibilidade dos dados e tempo durante o qual a confidencialidade deve durar. [5, 6]

**Preferir híbrido** quando clientes compatíveis devem usar o grupo alvo, mas clientes clássicos especificados ainda podem conectar. Registre cada fallback aprovado. **Exigir híbrido** quando clientes que usam outros grupos devem ser recusados e o responsável aceita o custo de compatibilidade. Use listener em staging e canário antes de trocar a rota pública. São escolhas de implantação. Protocolos de aplicação novos que usam TLS têm orientação separada de versão TLS na RFC 9852. [2, 3, 9]

| Grupo TLS 1.3 | Decimal / hexadecimal | Recomendado pela IANA |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

Os três aparecem na RFC 10024. N da IANA pode indicar aplicação especializada. Nunca classifique valor não reconhecido como clássico e mantenha grupos históricos de rascunho Kyber separados dos padronizados. Este artigo usa X25519MLKEM768 como alvo concreto. Cliente que suporta somente um dos outros híbridos padronizados fica fora do exemplo estrito. [3, 4]

### Faça pré-verificação dos binários reais

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

Registre versões de build e biblioteca em runtime. CLI e servidor podem estar vinculados a bibliotecas distintas. Confirme que a CLI lista o alvo, teste a configuração com o build NGINX implantado e confirme o resultado com uma conexão. Restrição de provider ou escolha de certificado pode alterar as combinações que funcionam. Preserve requisitos existentes de cadeia de certificados, hostname e autenticação de cliente. [7, 10, 11, 12]

<!-- page -->

## 2. Configure e implante um canário

Os fragmentos abaixo pertencem a um serviço HTTPS existente, com certificado e chave privada funcionais. Use listener de teste dedicado ou alinhe seu servidor padrão e todos os hosts virtuais que compartilham o endereço. Algumas diretivas TLS têm efeito antes da seleção por nome de servidor. Primeiro confirme como o responsável inicia NGINX, incluindo binário, caminho de configuração, prefixo e substituições de linha de comando. [10, 13, 14]

**Perfil preferencial.** Verifique que o listener efetivo habilita TLS 1.3 e coloque o grupo híbrido em sua própria primeira tupla de preferência. Mantenha o piso de protocolo aprovado e as configurações de certificado existentes. Este exemplo permite três grupos clássicos de fallback.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

No OpenSSL 3.5, a barra separa níveis de preferência; dois-pontos separam membros do mesmo nível. Um cliente que anuncia híbrido enquanto inicialmente envia key share clássico pode receber HelloRetryRequest para o híbrido preferencial. Isso custa uma ida e volta adicional nesse handshake. O controle da página seguinte exercita essa diferença. [2, 10, 11]

**Perfil estrito.** Para um listener dedicado e gerenciado que exige troca X25519MLKEM768 nova, uma configuração de trabalho é:

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

Confirme o comportamento após reload gracioso. Conexões existentes podem terminar em workers antigos. Para requisito de handshake novo, teste se uma sessão salva antiga ou nova consegue retomar. No nosso teste estrito, o servidor emitiu mensagens de ticket TLS 1.3, mas a tentativa de reutilização recuou para handshake novo. OpenSSL distingue tickets stateful e stateless. [10, 15, 16]

**Implante.** Preserve configuração anterior aprovada e sua revisão. Execute `nginx -t` com binário, prefixo e caminho de configuração implantados. Se passar, recarregue pelo mecanismo normal do serviço, inspecione o error log e teste conexões novas por réplica canário. Para rollback, restaure revisão anterior, valide, recarregue e repita as medições. Coordene com o responsável qualquer relaxamento de política estrita. [13, 14, 15]

<!-- page -->

## 3. Comprove o que um cliente realmente negociou

No Bash, substitua os exemplos pelo hostname do certificado, IP e porta de um endpoint operado por você e um arquivo CA confiável. Mantenha o hostname fixo ao fixar uma réplica. SNI seleciona o host virtual. A verificação de hostname verifica a identidade do certificado. A opção explícita de falha diante de erro faz falhas de verificação encerrarem o teste. [7, 17]

```bash
tls_host=api.example.test
tls_peer=192.0.2.10:443
tls_ca=/path/to/trusted-ca.pem
offer() {
  openssl s_client -connect "$tls_peer" -servername "$tls_host" \
    -verify_hostname "$tls_host" -verify_return_error \
    -verifyCAfile "$tls_ca" -brief -no_ign_eof "$@" </dev/null
}

offer -tls1_3 -groups X25519MLKEM768
offer -tls1_3 -groups '*X25519:X25519MLKEM768'
offer -tls1_3 -groups X25519:P-256:P-384
offer -tls1_2 -groups X25519:P-256:P-384
```

Use um processo novo por linha e retenha stdout, stderr e código de saída separadamente para cada chamada. Registre data, destino, SNI, oferta, verificação do certificado, protocolo, grupo e qualquer alerta TLS. O grupo é informado separadamente da cifra. No OpenSSL 3.5.9, a execução híbrida mostrou “Negotiated TLS1.3 group” e a clássica “Peer Temp Key”. Timeout, erro DNS, desconexão genérica ou falha de certificado não são evidência suficiente de imposição. Um alerta TLS antecipado não autentica quem o enviou; associe-o ao controle positivo verificado no mesmo caminho. [2, 7, 11, 17]

| Oferta do cliente novo | Canário preferencial, TLS 1.2 permitido | Canário estrito |
|---|---|---|
| Somente híbrido TLS 1.3 | Híbrido verificado | Híbrido verificado |
| TLS 1.3 ambos, envia share X25519 primeiro | Híbrido verificado | Híbrido verificado |
| Somente clássico TLS 1.3 | X25519 verificado | Falha de handshake, alerta 40 |
| Somente clássico TLS 1.2 | X25519 verificado | Versão de protocolo, alerta 70 |

Esses resultados foram medidos nos builds testados. Com lista do servidor separada apenas por dois-pontos, a segunda linha negociou X25519 em um controle separado. Mantendo SNI fixo, hostname de verificação incorreto falhou na verificação de identidade. Um listener TLS 1.2 sem grupo ECDHE mutuamente utilizável também rejeitou a oferta TLS 1.2 com alerta 40. Verifique configuração efetiva de protocolo antes de declarar versão desativada. Repita em famílias IP, stacks de cliente e réplicas diferentes.

<!-- page -->

## 4. Observe tráfego, drift e recuperação

**Requisições.** Adicione um formato de log pequeno no escopo `http` e referencie-o no listener TLS. Preserve explicitamente o access log normal do serviço se definir novo `access_log` substituir um herdado. Teste o location final usado para logging. Um registro representa requisição concluída e registrada no trecho observado. Keep-alive pode produzir vários registros por handshake. Handshake rejeitado pode não gerar nenhum. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

Use o campo selecionado `$ssl_curve`. `$ssl_curves` descreve as ofertas do cliente. Verifique o log com requisição concluída de cliente conhecido. Aceite IDs hexadecimais e nomes; o NGINX testado gravou `0x11ec` para híbrido. Separe requisições retomadas usando `$ssl_session_reused`; o grupo informado pode ser de handshake anterior. Separe campos ausentes, IDs desconhecidos, erros de sintaxe, clássicos e híbridos reconhecidos. Monitore atualidade do log e mudanças de contador independentemente do uptime do processo. O `buffer=4k flush=1s` opcional agrupa escritas e atrasa sua visibilidade. Dimensione rotação e retenção para volumes medidos. [4, 10, 18]

**Drift.** Registre a política esperada por listener e réplica. Use o mesmo binário, prefixo, caminho de configuração e flags de inicialização. Compare saída bem-sucedida de `nginx -T` com configuração aprovada do mesmo prefixo; digest exato também muda por comentários e nomes de arquivo. Mantenha dumps brutos privados. Faça hash somente após sucesso do comando. Teste o comportamento ao vivo separadamente com a matriz. Fingerprint de disco alterado com handshakes correspondentes pode indicar edição aguardando reload. Disco correspondente com sucesso clássico verificado em listener estrito é drift acionável. Verifique seleção de réplica, erros de reload e workers antigos. Timestamp e teste bem-sucedido de outra réplica não fornecem a evidência ausente. [13, 15]

**Operação.** Decida se o objetivo de nível de serviço diz respeito a requisições ou handshakes. Use requisições classificadas como denominador do alerta de participação clássica e acompanhe cobertura de evidência separadamente. Defina tráfego mínimo, duração e atualidade para o ambiente operacional. Preserve a primeira violação de política confirmada. Repita erros transitórios de transporte com atraso limitado, retenha o histórico de tentativas e torne “inconclusive” visível. Recuperação de alerta deve exigir evidência recente e atribuível. [19]

**Registro de promoção.** Salve revisão aprovada, binários, configurações de confiança, matriz por peer, contagem de requisições e cobertura. Exercite rollback, conexões longas, reutilização de sessão, compatibilidade de cliente e latência sob carga representativa. Para teste de sessão, use `s_client -sess_out` e `-sess_in` em arquivo temporário protegido e verifique resultado New/Reused. Inclua controle positivo retomável. Trate material de sessão salvo como sensível. [16, 17]

<!-- page -->

## 5. Mantenha manualmente um registro auditável

**Compare uma configuração de disco revisada.** No Bash, use o mesmo binário, prefixo, configuração e permissões do serviço. Execute uma vez em canário conhecido como bom. Após revisar sua configuração e resultados de handshake, armazene o digest impresso junto à revisão aprovada. Para verificações subsequentes, retenha o valor aprovado separadamente e repita o comando. Faça hash somente do stdout. Diagnósticos NGINX vão para stderr. `pipefail` do Bash propaga falha do dump de configuração. [13]

```bash
set -o pipefail
nginx_bin=/usr/sbin/nginx
nginx_prefix=/etc/nginx/
nginx_conf=/etc/nginx/nginx.conf
disk_digest() {
  "$nginx_bin" -p "$nginx_prefix" -c "$nginx_conf" -T |
    sha256sum | cut -d ' ' -f 1
}
if digest=$(disk_digest); then
  printf '%s\n' "$digest"
else
  printf '%s\n' 'Disk check inconclusive' >&2
fi
```

Digest correspondente cobre texto de configuração nos mesmos caminhos. Conteúdo de certificados referenciados, versão carregada pelo processo e identidade do terminador externo precisam de outras verificações. Em builds com Control API opcional NGINX 1.31.5+ já ativada, operador local autorizado pode comparar configuração em memória do master com `GET /1/control/config`. Tenha cuidado com permissões do socket e resposta sensível. Build de teste anterior não tinha esse recurso. [13, 20]

**Conte uma amostra limitada de requisições.** Para o formato de três colunas da página anterior, use intervalo fechado, como um segmento de log rotacionado e descarregado de um listener. Este comando agrupa protocolo, grupo negociado e status de reutilização sem presumir lista completa de grupos permitidos.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

Registre explicitamente linhas com valores ausentes, registros inválidos e nomes não reconhecidos. Normalize IDs dos grupos usando IANA e então calcule requisições clássicas divididas pela soma de requisições clássicas e híbridas reconhecidas. Registre contagem classificada e total junto à proporção. Se o denominador for zero, informe tráfego insuficiente. Requisição HTTP sintética verificada pode confirmar independentemente se o caminho do log ainda registra observações novas. [4, 10, 18]

**Mantenha uma linha por caminho de teste.** Salve revisão, versões de binário e provider, horário, réplica/IP, SNI, oferta, resultado de cadeia/hostname, versão e grupo selecionados ou motivo da falha. Para mudanças, acrescente resultados antes e depois, decisão do operador e revisão de rollback. Esse registro permite ao próximo engenheiro distinguir mudança de política de mudança no cliente ou rota.

<!-- page -->

## Referências e método

As fontes foram verificadas em 4 de dezembro de 2026. As recomendações operacionais sintetizam padrões, mecanismos dos fornecedores e controles loopback descritos. Requisitos RFC, comportamento de implementação e escolhas de política local têm escopos diferentes. Este é um guia técnico baseado em fontes primárias e revisão adversarial interna.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). Padrão ML-KEM, agosto de 2024. A página da publicação liga erratas aplicáveis.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, julho de 2026, Standards Track. Seções 4.1–4.4 cobrem negociação e autenticação. Substitui RFC 8446.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Mecanismos híbridos de acordo de chaves, agosto de 2026, Standards Track. Seções 4–7 cobrem grupos, contexto, segurança e atribuições.
4. [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). Entradas do registro 4587–4589 e entradas históricas de rascunho.
5. [NIST IR 8547, final](https://csrc.nist.gov/pubs/ir/8547/final). Transição para padrões de criptografia pós-quântica, outubro de 2026.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). Considerações para obter agilidade criptográfica, junho de 2026.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). Identidade de serviço em TLS, novembro de 2023, Standards Track. Seções 4–6.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). Módulos validados e políticas de segurança publicadas.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). Novos protocolos com TLS devem exigir TLS 1.3, julho de 2026, BCP 195.
10. [Módulo HTTP SSL do NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). Seleção de grupos, variáveis negociadas e oferecidas, protocolo, ticket e diretivas de sessão.
11. [Configuração de grupos OpenSSL 3.5](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). Tuplas de grupos, preferências e key shares iniciais.
12. [Lista OpenSSL 3.5](https://docs.openssl.org/3.5/man1/openssl-list/). Listagem de grupos suportados.
13. [Parâmetros de linha de comando NGINX](https://nginx.org/en/docs/switches.html). Flags de configuração, prefixo, teste e dump.
14. [Seleção de servidor virtual NGINX](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). Etapas de seleção por endereço, servidor padrão e SNI.
15. [Controle do NGINX](https://nginx.org/en/docs/control.html). Validação de reload, troca de workers e alterações com falha.
16. [Opções SSL OpenSSL 3.5](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). Tickets de sessão TLS 1.3 e SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). Verificação de peer, SNI, grupos, entrada/saída de sessão e inspeção de resultado.
18. [Módulo de log HTTP NGINX](https://nginx.org/en/docs/http/ngx_http_log_module.html). Registro de requisições, seleção de location, buffering e flush.
19. [Funções de consulta Prometheus](https://prometheus.io/docs/prometheus/latest/querying/functions/). Incrementos de contador, amostras ausentes e janelas. Limites de alerta neste artigo são escolhas operacionais.
20. [NGINX Control API](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). Interface opcional de configuração em memória e reload, introduzida em 1.31.5.
