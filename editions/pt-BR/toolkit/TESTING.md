# Guia de validação do toolkit TLS · 0.8.0

## Como interpretar as três medições

| Ferramenta | Origem da observação | O que significa um resultado positivo | O que um exemplo não comprova |
|---|---|---|---|
| `pq_tls_server` | Grupo no servidor em requisições GET ou POST de tamanho fixo concluídas contra servidor temporário em loopback. | Ao menos uma requisição foi concluída, todos os grupos observados foram X25519MLKEM768 e a fixture não registrou erro de handshake. | Se o CDN de produção usa esse grupo. |
| `pqtls-check` | Um handshake TLS 1.3 verificado por certificado e hostname, iniciado pela sonda. | O endpoint selecionou X25519MLKEM768 entre as ofertas da sonda nesse caminho de rede. | Se o cliente da aplicação oferece o mesmo grupo ou se sua requisição HTTP funciona. |
| `pqtls-collector` | Registros do access log dedicado no terminador TLS NGINX. | Cada incremento `hybrid` representa uma requisição HTTPS cujo grupo registrado correspondeu à lista híbrida permitida pelo coletor. | Número de clientes ou handshakes únicos, ou tráfego em um trecho de CDN não observado. |

**Exemplo:** fixture e probe podem informar híbrido enquanto o collector conta requisições clássicas. Ambos os testes usaram clientes compatíveis com híbrido. Outros clientes que chegam ao mesmo terminador podem negociar X25519. Verifique o trecho de rede e a população de clientes observados antes de tratar as medições como conflitantes.

Fixture e probe visam X25519MLKEM768. O coletor também reconhece SecP256r1MLKEM768 e SecP384r1MLKEM1024, além do ID hexadecimal de cada um dos três grupos híbridos. Evidência ausente permanece visível como `inconclusive` nas ferramentas Python e como métricas separadas `missing`, `unknown` ou de registro inválido no coletor, conforme o conteúdo do log.

## Casos que podem ser reproduzidos

| Componente e caso | Evidência esperada | Como foi exercitado |
|---|---|---|
| Fixture, GET com query, POST vazio e POST de 140,000 bytes | Duas conexões novas em cada caso geram duas observações híbridas. O corpo grande é lido em várias partes. | Cliente HTTP da aplicação → helper TLS real em loopback. |
| Fixture, rejeição HTTP | PUT e upload chunked recebem 501. Content-Length negativo recebe 400. Nenhum deixa evidência de requisição concluída. Um upload válido subsequente acrescenta uma observação. | Cliente HTTPS da biblioteca padrão e helper. |
| Fixture, TLS com falha ou ocioso | Cliente somente TLS 1.2 deixa erro de handshake. Handshake bem-sucedido sem requisição HTTP não acrescenta observação de grupo. Sessão pytest com fixture ociosa exporta resultado inconclusivo. | TLS real, mais chamada pytest separada e verificação do arquivo de métricas. |
| Fixture, grupos mistos e clientes paralelos | Sucesso HTTP pode coincidir com grupo clássico e asserção híbrida com falha. Observações de workers paralelos são agregadas uma vez. | Regressões existentes de urllib/HTTPX e pytest-xdist. |
| Probe, servidor clássico | Modo padrão emite JSON clássico e sai 0. Enforcement emite a mesma observação e sai 1. Probes verificadas bem-sucedidas não enviam bytes HTTP, mesmo com caminho na URL. | Subprocesso CLI contra servidor TLS local. |
| Probe, hostname incorreto, cadeia não confiável, servidor apenas TLS 1.2 | Nome incorreto e cadeia não confiável informam `certificate_verification`. Incompatibilidade de versão TLS informa `tls_handshake`. Enforcement sai 2. | Certificados locais, handshakes TLS reais e verificação de arquivo de métricas. |
| Probe, recusa, TLS parado, arquivo CA ausente | Informa `connection_error`, `timeout` ou `local_tls_configuration`, respectivamente. O snapshot contém uma medição inconclusiva e zero positivas. | Porta loopback reservada, listener local silencioso ou arquivo CA local ausente. |
| Probe, argumentos inválidos | URL inválida, credenciais na URL, porta inválida, timeout não positivo ou não finito e rótulos de métricas inválidos falham antes da conexão. Snapshot preexistente é preservado. | Parser CLI com sentinela de conexão. |
| Probe, DNS, parse de URL IPv6 e interpretador antigo | Falha do resolvedor resulta em `dns`. URL IPv6 entre colchetes transmite host e porta esperados. Inspeção de grupo ausente resulta em `unsupported_runtime`. | Stubs de resolvedor e conexão para testes determinísticos. Python 3.12 também executa a verificação real de capacidade do runtime. Rede IPv6 não fez parte desta execução. |
| Collector, ciclo de vida da fonte | Acompanha entradas novas por padrão, reproduz arquivo com `--from-start`, zera contadores ao reiniciar, lê log criado após o início e drena gravações tardias do log anterior na rotação. | Executável de release com arquivos temporários reais e scrapes HTTP. |
| Collector, parse e rótulos | Dividir um fluxo representativo de bytes em qualquer limite produz os mesmos totais. Registro de 512 bytes é aceito; 513 bytes incrementa o contador inválido uma vez; linha válida seguinte é contada. Valores desconhecidos permanecem em uma série. | Testes unitários Rust, incluindo registros malformados e UTF-8 inválido. |
| Collector, NGINX ao vivo | Cada predefinição de log NGINX (sem buffer e com buffer) produz 1 requisição híbrida e 99 clássicas. Destas, 98 clássicas usam o mesmo socket TLS. A contagem com buffer é verificada após flush enquanto o NGINX continua ativo. Requisição HTTP simples e conexão só de handshake acrescentam zero entradas nessa configuração. | NGINX, OpenSSL, cliente HTTPS da biblioteca padrão e scrape HTTP do executável empacotado. |
| Regras de alerta | Participação clássica exata de 5% fica abaixo da condição de disparo. Tráfego apenas ausente pode disparar alerta de evidência. Alertas de registro inválido disparam e se recuperam. Verificações anteriores cobrem tráfego ocioso, falhas de scrape, snapshots obsoletos e regressões. | Duas suítes de regras Prometheus com séries temporais sintéticas no `promtool`. |

## Verifique a imposição no endpoint

Os dois perfis NGINX opcionais têm uma suíte de integração separada em loopback. Com certificados RSA e ECDSA P-256, tanto o cliente somente híbrido quanto o cliente que inicialmente envia key share clássico, mas anuncia híbrido, negociaram X25519MLKEM768. O perfil preferencial também atendeu clientes somente clássicos TLS 1.3 e TLS 1.2 no listener de teste. O perfil obrigatório rejeitou ambos antes que qualquer requisição HTTP chegasse ao handler. Consulte o [guia de política](nginx/README.md) para detalhes de compatibilidade e rollout.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## Verifique drift de disco e runtime

Execute `python nginx/test_drift.py --nginx /usr/sbin/nginx` em ambiente com wheel instalado e Python compatível com grupos. O teste começa com endpoint obrigatório, altera a política incluída para preferencial, recarrega, restaura o arquivo estrito antes de recarregar novamente e verifica cada combinação dos resultados de disco e runtime. Também verifica linha de base preferencial, evidência ilegível/inválida, caso de certificado não confiável e métricas exportadas por dimensão. [Interprete os resultados](nginx/DRIFT.md)

## Verifique a entrega Slack localmente

O [smoke test da integração Slack](monitoring/slack/README.md#verify-locally) usa o receiver Slack nativo do Alertmanager e um substituto loopback do webhook. O teste espera quatro notificações Slack disparadas e quatro resolvidas, além de entrega separada a um receiver preexistente. Um alerta de controle não relacionado chega somente ao receiver existente.

## Execute as suítes

Descompacte o release e comece no diretório `pytest-pqtls`. Os comandos a seguir pressupõem shell POSIX e Python 3.15+ compatível com híbrido, vinculado a OpenSSL 3.5+. A instalação das dependências de teste pode exigir acesso à rede. Testes de verificação TLS usam loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

Para testar um interpretador de aplicação antigo, instale o mesmo wheel com extras de teste em um ambiente Python 3.12 separado. Execute o pytest dele com `--pqtls-python=/absolute/path/to/the/3.15/python`. O cliente continua usando Python 3.12 e sua própria pilha TLS. Os casos híbridos positivos exigem biblioteca TLS compatível com híbrido.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

O harness smoke precisa de host compatível com loopback, CLI OpenSSL e compilação NGINX HTTP SSL com suporte ao grupo híbrido. Omita `--nginx` para executar cenários de acompanhamento de arquivo. Em outra arquitetura Unix, compile com `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` e use `collector/target/release/pqtls-collector` como executável.

## Escopo da verificação

A suíte Python também cobre budgets de repetição, retenção de evidências, saídas stream e batch, admissão transacional na fila, identidade de eventos, recuperação após reinício e deadlines de jobs. A suíte do executável coletor exercita o limite configurável de tentativas da fonte. Consulte o [guia de execução](execution/README.md).

As execuções do release usaram Linux x86-64, Python 3.15.2 e Python 3.12.16 com helper separado 3.15.2, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 e promtool 2.53.3. As suítes validam o comportamento nessas configurações. Vazão em produção, overhead de logging, tráfego HTTP/2 ou HTTP/3 e outros terminadores TLS exigem medições separadas.
