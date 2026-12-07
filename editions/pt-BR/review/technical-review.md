# Revisão adversarial do pytest-pqtls 0.7.0

**4 de dezembro de 2026 · Produto revisado e decisão de release**

O toolkit distingue seus perfis NGINX preferencial e obrigatório em testes controlados e observa troca de chaves híbrida em requisições reais. É adequado para um piloto supervisionado em staging. **Adie o uso do código de saída do runner ou das métricas da fixture como único gate de release de produção.** Ambos podem sinalizar sucesso após falha parcial da medição. As cinco constatações abaixo têm alto impacto nas condições descritas. As correções prioritárias tratam da gestão de evidências e supervisão de processos. Não se propõe alterar primitiva criptográfica.

O pacote desta entrega é exatamente o release revisado. Seu SHA-256 é `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0`. Referências como `jobs.py:85` apontam para `src/pytest_pqtls/` nesse arquivo, salvo indicação de outro diretório. Todas as correções listadas são propostas.

## Como a revisão foi conduzida

Quatro agentes GPT-6.2 Sol novos, cada um com raciocínio extra-high, receberam tarefas separadas. Um revisor técnico inspecionou TLS, fixtures, collector e evidências. O segundo inspecionou retries, fila e ciclo de vida do runner, Prometheus, CI e empacotamento. Dois revisores de pesquisa compararam o produto de forma independente com padrões oficiais e orientações de implementação. Um concentrou-se em IETF, IANA e NIST; o outro em NGINX, OpenSSL e procedimentos operacionais. O líder verificou caminhos do release, documentos-fonte, digest do arquivo e observações selecionadas, executou novamente as suítes distribuídas e repetiu a matriz manual de handshake. Esta é uma revisão interna de software com observações locais reproduzíveis.

**Convenção de prioridade.** Alta indica falso sucesso, substituição insegura de arquivo ou processo sem contenção com consequência operacional relevante. Média indica perda de evidência, diagnóstico enganoso ou falha operacional em condição mais restrita. Baixa indica defeito limitado de validação ou relatório de status. As prioridades descrevem impacto na implantação, não pontuações formais de vulnerabilidade.

## Constatações de alta prioridade

### H1. Uma probe interrompida pode aprovar o gate de implantação

**Observado.** Um handshake verificado terminou. A probe emitiu o resultado e recebeu SIGTERM antes de gravar o snapshot de métricas. O status filho foi −15 no Linux, o snapshot não existia e `pqtls-run trigger` retornou 0. O líder observou o mesmo resultado de forma independente. O grupo negociado no JSON era real. O sucesso geral do job estava incorreto. Drenagens da fila usam a mesma agregação de saída. O caso reproduzido usou trigger inline. Consulte `jobs.py:111–125` e `runner.py:56, 79–83`.

**Ação do operador.** Para verificação obrigatória, valide resultado do job e do filho, artefato recente esperado e sua identidade antes da promoção. Rejeite sinal ou publicação ausente. **Critério de correção.** Normalize saídas/sinais inesperados como erro operacional estruturado com saída 2, preserve status original do filho e evidência TLS e teste isso em jobs inline e enfileirados.

### H2. A fixture pode aprovar enquanto ainda registra um handshake com falha

**Observado.** A fixture recebeu primeiro uma requisição híbrida verificada. Uma tentativa TLS 1.2 posterior foi rejeitada. Uma asserção imediata podia ler o snapshot anterior antes que o helper gravasse o erro. O revisor técnico viu 19 falsos passes em 30 iterações. O líder viu 22 em outras 30. Essas contagens demonstram uma corrida de agendamento e não devem ser extrapoladas como frequência de produção. Dois testes existentes inserem outra requisição bem-sucedida antes da asserção, sincronizando com o helper sequencial. Consulte `_server.py:36–46`, `plugin.py:86–110` e `tests/test_fixture.py:52, 131`.

**Ação do operador.** Em testes que provocam rejeição intencionalmente, verifique diretamente o resultado do cliente rejeitado e preserve essa evidência. **Critério de correção.** Dê ao helper uma barreira explícita para todas as operações iniciadas e retorne snapshot consistente. Teste asserção imediata após rejeição, sem requisição extra nem espera arbitrária.

### H3. A perda de um worker xdist pode gerar snapshot recente de fixture totalmente híbrido

**Observado.** Um worker informou uma observação boa da fixture. Depois, um teste com fixture perdeu seu worker. Pytest informou falha, enquanto as métricas salvas mostravam hybrid 1, classical 0 e inconclusive 0. A regra Prometheus distribuída aceita essa combinação como híbrido verificado. O controller coleta relatórios de teardown e aceita saída 1 se recebeu quaisquer contagens. Consulte `plugin.py:59–72` e `monitoring/pqtls.rules.yml:9–16`.

**Ação do operador.** Trate perda de worker como evidência incompleta, mesmo se o snapshot TLS for recente. Exija o resultado pytest original junto às métricas. **Critério de correção.** Acompanhe explicitamente observações incompletas e perda de worker. Um crash deve gerar evidência inconclusiva; uma falha comum não relacionada com observações TLS completas deve permanecer distinguível.

### H4. Um destino de métricas pode sobrescrever uma política NGINX incluída

**Observado.** Com permissão de escrita, uma verificação drift cujo destino de métricas apontava para include temporário de política ativa retornou 0 e substituiu esse include por texto Prometheus. O teste de configuração NGINX seguinte falhou. O checker protege os caminhos da configuração principal e da linha de base, mas sua substituição atômica final ainda pode atingir um arquivo incluído. Consulte `drift.py:199–205, 224–229` e `metrics.py:63`.

**Ação do operador.** Dê ao checker acesso somente leitura a configuração, linha de base e entradas de confiança. Conceda escrita apenas a um diretório de métricas separado. **Critério de correção.** Restrinja ou valide destinos antes da medição, incluindo includes de configuração e entradas explícitas. Acrescente teste que confirme preservação dos bytes originais após rejeição do destino e funcionamento de diretório de métricas válido.

### H5. O prazo da fixture pode deixar o helper TLS ativo

**Observado.** Uma fixture real excedeu o prazo gerenciado de dois segundos. O runner informou `job_deadline`, mas o helper ainda aceitava conexões locais. O tratamento do prazo encerra o processo pytest direto. A limpeza do helper normalmente ocorre dentro do pytest. Repetir isso pode deixar listeners, processos e arquivos temporários. Consulte `jobs.py:84–88`, `plugin.py:136, 157–164` e `_server.py:98`.

**Ação do operador.** Execute cada job fixture gerenciado em escopo de processo ou contêiner com duração limitada e limpe todo o escopo quando encerrado. **Critério de correção.** Supervisione descendentes nas plataformas suportadas, recolha-os após timeout e verifique que processo helper, porta aberta e credenciais temporárias desapareceram.

## Constatações adicionais

| Prioridade e local | Evidência e consequência | Correção e critério de regressão |
|---|---|---|
| Média, potencialmente alta para monitoramento sem supervisão · `collector/src/follow.rs:22–30, 110–122` | Durante rotação, um FIFO substituto bloqueou a abertura do log antes da verificação de arquivo regular. Depois que um arquivo regular voltou, dois registros novos não foram contados e a saúde da fonte continuou 1. | Use abertura não bloqueante, verifique o tipo do arquivo aberto e acompanhe a idade do último polling bem-sucedido. Teste arquivo saudável → FIFO → arquivo saudável em vários pollings. Monitore atualidade independente do log até correção. |
| Média · `jobs.py:85–86`, `runner.py:79–80` | Um teste concluído emitiu um byte não UTF-8. A decodificação estrita do worker falhou antes de salvar o resultado. O job permaneceu em execução e a recuperação poderia repetir seus efeitos. | Capture bytes com política de decodificação definida e persista erro terminal por job quando apropriado. Um teste que grava binário e seu sucessor enfileirado devem concluir uma vez. |
| Média · `runner.py:34–37`, `jobqueue.py:70–74` | Evento retido reproduzido após remoção da rota retornou erro de tipo não configurado, em vez da confirmação de duplicata. | Valide envelope e procure ID/tipo retidos na transação antes de resolver rotas para novos eventos. Teste mudanças de rota e conflitos de tipo. |
| Média · `jobs.py:91–109`, `plugin.py:175–176` | Falha transitória de início do helper foi recuperada. Com captura padrão do pytest, o resultado gerenciado não continha diagnóstico de retry. O mesmo teste sem captura o exibiu. | Preserve diagnósticos estruturados independentemente da captura de saída pytest. Teste captura ligada/desligada com avisos e vereditos de retry idênticos. |
| Média · `monitoring/pqtls.rules.yml:9–30` | As regras informaram regressão de alta gravidade 24 h 10 min após a última execução híbrida. Avaliação repetida fez o status híbrido parecer mais recente. O limite prometido de 24 horas substituiu o aviso esperado. | Propague o horário real de conclusão da última execução verificada pela consulta de histórico. Teste logo antes e depois de 24 h enquanto scrapes continuam. |
| Média · `drift.py:74, 94–101` | O resolver usou somente o primeiro endereço. Em listener funcional apenas IPv4, primeira resposta IPv6 tornou drift inconclusivo enquanto verificação IPv4 fixada correspondia. | Avalie endereços aprovados distintos ou selecione um endereço alcançável e mantenha-o em todas as ofertas. Registre caminhos não testados; mantenha visíveis falhas de certificado e política. |
| Baixa · `probe.py:26, 63` | Timeout de socket finito muito grande passou validação, causou overflow não capturado, não produziu JSON e retornou 1, saída usual de enforcement para TLS clássico. | Valide limites suportados pela plataforma antes de conectar. Valores excessivos devem sair com 2 como entrada inválida. |
| Baixa · `ci/gitlab-pqtls.yml:16–24` | Com entrada inválida e sem snapshot, a probe retornou 2 e o template CI retornou 1. O pipeline falhou, mas o código de motivo ficou ambíguo. | Preserve o erro da probe ou classifique explicitamente publicação ausente como falha operacional. Teste job com artefato ausente. |

## Validade perante orientações oficiais

| Alegação ou premissa do produto | Resultado da revisão | Consequência para uso |
|---|---|---|
| O alvo é um grupo híbrido padronizado. | Alinhado. RFC 10024 define três grupos TLS 1.3 ECDHE/ML-KEM. IDs reconhecidos pelo collector correspondem à IANA. | Probe, fixture e perfil estrito focam X25519MLKEM768. Collector também conta os outros dois. Preserve distinção nos painéis. [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| A política preferencial atualiza cliente que envia primeiro share clássico. | Alinhado nos builds e oferta testados. Tupla separada por barra negociou híbrido. Lista plana separada por dois-pontos, com grupo híbrido primeiro, selecionou X25519 no controle equivalente. | Teste combinação de grupo anunciado e share inicial após mudanças da biblioteca criptográfica ou listener. [Preferências de grupo OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| Oferta TLS 1.2 rejeitada comprova desativação da versão. | Insuficiente como alegação geral. Listener alterado com TLS 1.2 habilitado, mas parâmetros ECDHE incompatíveis, rejeitou a oferta. O release exato retornou drift de disco e runtime correspondente. | Interprete runtime correspondente como resultado das ofertas amostradas. Confirme desativação da versão por configurações efetivas do listener. [HTTPS NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| Configuração estrita impede reutilização de sessão. | Sessões novas e previamente salvas produziram novos handshakes nos testes locais estritos. Mensagens de ticket TLS 1.3 ainda apareceram. O controle preferencial retomou a sessão. | Verifique New/Reused antes e depois da alteração e qualifique afirmações sobre emissão de tickets. [Comportamento de ticket OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| Logs de acesso revelam uso híbrido em produção. | Medem requisições HTTP registradas no trecho observado. Várias podem compartilhar conexão TLS. Handshakes rejeitados podem gerar zero entradas. `collector/src/metrics.rs:26–37` também confia no par protocolo/grupo e contaria registro internamente inconsistente pré-TLS-1.3 marcado com ID híbrido. | Defina denominador; acompanhe desconhecidos, inválidos, atualidade e sinal independente de sucesso. Adicione verificação de consistência para pares impossíveis. [Logging NGINX](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| Verificação de grupo bem-sucedida comprova migração PQ ou conformidade ampla. | A verificação fornece observação específica de estabelecimento de chaves. Autenticação, assinaturas PQ, validação do módulo, inventário de dados, outros pontos de terminação e políticas organizacionais exigem outras evidências. | Mapeie resultado a responsável, trecho, build e escopo dos dados. Use o artigo separadamente para procedimento manual. [Transição NIST](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## Verificação da linha de base e limites do release

- **85 testes Python passaram duas vezes**, uma no Python 3.15.2 e outra no Python 3.12.16 com helper 3.15.2. Sete testes unitários Rust passaram. As duas configurações de log NGINX contaram 100 requisições nos smoke tests do executável. Testes nativos de drift NGINX, ambas as suítes de regras Prometheus e Alertmanager com firing/recuperação para receiver local compatível com Slack passaram.
- Um teste de estresse em banco limpo admitiu um de oito envios simultâneos e confirmou sete duplicatas em cada uma de dez rodadas. A limitação publicada de um worker por banco e o replay de crash limitado são restrições relevantes de implantação.
- Testes de política NGINX empacotados e matriz OpenSSL independente passaram em loopback. Ainda faltam evidências de vazão de produção e latência de cauda, mudanças de descoberta de serviços-alvo, clientes e réplicas heterogêneos e transportes como QUIC. O receiver Slack local comprova formato/roteamento de mensagens nessa configuração.
- **Publicação open-source requer decisão do responsável.** O ZIP com 51 entradas contém fontes, wheel, collector Linux x86-64 e documentos. Não contém LICENSE na raiz, e manifestos Python e Rust não declaram licença. Escolha termos de redistribuição e adicione texto e metadados correspondentes antes de anunciar o release como open source. [Definição Open Source](https://opensource.org/osd)
- **Promoção do release.** Primeiro resolva H1–H5 e execute novamente seus testes de aceitação junto às suítes distribuídas. Depois faça staging com clientes reais, entradas de configuração somente leitura, identidades por réplica e rollback medido. Documente a limitação de atualidade do collector antes de usá-lo como fonte de alerta sem supervisão. Desempenho de produção e execução do par enforcement em CI hospedado continuam validações separadas.
