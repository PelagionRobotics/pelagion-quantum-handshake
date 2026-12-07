# Execute verificações acionadas por eventos

Instale o wheel em um ambiente Python que execute as verificações de probe e drift. Copie `runner.example.json`, substitua a origem de exemplo por uma que você opera e informe os caminhos da linha de base revisada e do NGINX. Caminhos na lista de argumentos de um destino são resolvidos em relação ao diretório que contém o registro. O runner usa seu próprio interpretador para as verificações. O tipo de destino `fixture` executa uma suíte pytest confiável com o plugin carregado. Aponte seus argumentos para seus próprios testes, instale as dependências e defina `PQTLS_PYTHON` se for necessário um interpretador auxiliar separado. Mantenha a árvore de trabalho e os testes do destino fixture sob o mesmo limite de confiança de um job CI.

## Escolha um modo de entrega

| Modo | Entrada e execução | Saída |
|---|---|---|
| Gatilho de evento | Invoque `pqtls-run trigger` após uma implantação bem-sucedida ou em um hook de reload. Cada tipo de evento encaminha para seus destinos configurados. | Um resultado JSON por destino. O código de saída pode bloquear o pipeline. |
| Stream | Envie uma linha por objeto JSON para `pqtls-run stream`. Cada evento completo começa imediatamente. | Após processar cada evento, descarrega um resultado por destino enquanto stdin permanece aberto. |
| Lote | Envie o mesmo formato para `pqtls-run batch --batch-size 25`. A execução começa quando o lote enche ou a entrada fecha. Destinos são executados em sequência. | Um objeto JSON por lote, com resultados agrupados por evento de entrada. EOF descarrega o lote parcial final. |
| Entrega em fila | Adicione `--queue /path/to/checks.sqlite` a qualquer modo de entrada. Admissões de um lote compartilham uma transação. | O produtor confirma após o commit. Um worker local separado executa as verificações e salva os resultados. |

Em um pipeline de implantação, atribua a cada evento um ID estável desse pipeline. Em um hook de reload, envie somente após o reload ter sucesso.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

Uma linha de entrada de exemplo é `{"id":"reload-42","type":"nginx.reloaded"}`. No exemplo de fixture, o evento `ci.test` seleciona a suíte de upload empacotada quando o registro está no diretório `execution` original. Um evento fornece apenas seu ID e tipo registrado. Operadores controlam endpoints, argumentos e roteamento pelo registro. Um passo CI, hook de serviço ou consumidor de mensagens pode invocar a CLI. Um receptor de eventos exposto na web requer um adaptador separado.

## Configurações de repetição

Por padrão, as verificações Python são executadas uma vez. Defina `retries` como o número de **tentativas adicionais**. Por exemplo, 2 permite 3 tentativas no total. Configure uma política geral do runner em `retry`, uma substituição por tipo em `check_types` e uma `retry` opcional em cada destino. Os dicionários são mesclados nessa ordem. A operação nomeada substitui então as configurações efetivas dessa operação. Um limite por motivo pode reduzir o total. O `deadline` do destino limita toda a verificação gerenciada, incluindo tentativas e espera entre elas (padrão de 120 segundos).

| Campo | Significado | Padrão |
|---|---|---|
| `retries` | Máximo de tentativas adicionais por operação em um job | 0 |
| `delay`, `factor`, `cap` | Primeira espera em segundos, multiplicador (1 para espera fixa), espera máxima em segundos | 0.25, 2, 10 |
| `jitter` | Fração de 0 a 1. Amostra cada espera uniformemente entre `delay × (1 − jitter)` e a espera atual limitada. | 0 |
| `operations` | Substitui operações específicas. Nomes disponíveis: `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics` e `helper_start`. | Herdar |
| `reason_limits` | Tentativas adicionais permitidas para uma causa. Use 0 para desativá-la. Causas: `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout` e `helper_busy`. | Limite da operação |

Por exemplo, a amostra permite no máximo uma repetição da sonda da API após timeout, permite a todos os jobs no máximo uma repetição DNS para o motivo `dns` da sonda e desativa repetições do dump de configuração NGINX. O resolvedor drift usa o motivo separado `name_resolution`. Em uma sequência mista de erros transitórios, aplicam-se tanto o limite por motivo quanto o total da operação.

Para ferramentas independentes, coloque a política de repetição interna em um arquivo JSON próprio e use as opções públicas abaixo. Os padrões do ambiente de `PQTLS_RETRY_JSON` são mesclados ao arquivo. A opção independente `--retries` substitui as contagens gerais e por operação, mantendo os limites por motivo. Jobs gerenciados usam a política resolvida do registro.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

Uma negociação clássica, falha de verificação de certificado, rejeição TLS explícita e drift confirmado são observações terminais para suas respectivas operações. Repetições do helper cobrem somente a inicialização. Repetições normais não executam novamente uma asserção pytest ou uma requisição da aplicação. A recuperação de falha pode reproduzir uma suíte inteira na fila; use `--crash-retries 0` para testes com efeitos não repetíveis. Um erro transitório ao gravar um snapshot pode repetir a publicação sem repetir o handshake. Comandos independentes escrevem avisos de repetição e erros por esgotamento como JSON em stderr. O runner gerenciado inclui esses diagnósticos no resultado.

## Operações de fila e tratamento de falhas

Crie o banco de dados em um diretório gravável em armazenamento local persistente e execute um worker no mesmo host. O produtor salva argumentos de cada verificação e política de repetição resolvida. Mantenha arquivos CA, linha de base e configuração referenciados disponíveis para o worker.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- O banco aceita produtores simultâneos e um worker. Todos os destinos de um evento entram na fila juntos. Um evento que excede a capacidade retorna `queue_full` e saída 2. Configure produtores com a mesma capacidade e reenvie um evento rejeitado quando houver espaço. A capacidade padrão é 10,000 jobs pendentes.
- Reapresentar o mesmo ID e tipo enquanto o evento estiver retido retorna `duplicate`. Um tipo conflitante retorna `id_conflict`. Execuções inline processam cada entrada, inclusive IDs repetidos.
- O worker salva o resultado concluído antes de emiti-lo. Se for interrompido antes do commit, pode repetir o job. O padrão permite uma inicialização extra. `--crash-retries 0` registra erro explícito de job interrompido durante a recuperação. Um processo encerrado durante uma verificação pode deixar o processo filho concluir a tentativa. Considere efeitos externos, como publicação de métricas, repetíveis. A fila foi projetada para processamento local pelo menos uma vez, com recuperação de falhas limitada.
- `work` drena os jobs pendentes e sai. `--limit N` limita uma execução e `--follow` aguarda novos eventos. `result` retorna o estado pendente, em execução ou concluído, a contagem de inicializações e qualquer evidência salva. Seu código de saída descreve a consulta; leia o código armazenado do job para o resultado da verificação. A limpeza remove registros concluídos e o histórico de deduplicação.
- Eventos inválidos geram erro com a linha identificada, e as entradas seguintes continuam. Configuração inválida, erro de armazenamento, prazo por job ou falha do processo de verificação geram erros. O runner usa saída 2 para verificação inconclusiva ou falha operacional, 1 para violação de política em modo de imposição e 0 para execução bem-sucedida. Em modo somente relatório, uma probe pode avisar sobre resultado clássico com saída 0. Um destino fixture informa veredito pytest, código de saída e linha final do resumo. Testes com falha saem com 1; erros de configuração ou coleta do pytest resultam em 2. Em lote ou drenagem, prevalece o maior código de saída. Saída 0 do produtor em fila confirma somente a admissão.
- Cada job concluído de probe ou drift contém evidências TLS quando disponíveis, mesmo se a publicação do snapshot de métricas falhar. Um prazo rígido pode interromper uma verificação antes da emissão de evidência completa. Restrinja o acesso ao banco e aos logs aos operadores responsáveis por essas evidências.

## Collector e integrações

O processo Rust separado acompanha continuamente os logs NGINX. As opções `--poll-ms`, `--retry-ms`, `--retry-max-ms` e `--max-retries` controlam polling e recuperação da fonte por coletor. O padrão é polling de 100 ms e nova tentativa fixa de 100 ms sem limite de tentativas. Uma leitura bem-sucedida zera o orçamento de falhas consecutivas. Defina um atraso máximo maior para backoff exponencial limitado. Quando esgotadas, as tentativas param; o endpoint de métricas continua disponível e informa `pqtls_live_log_source_up 0`. Após corrigir a fonte, reinicie-o. Registros parciais e malformados continuam usando o parser limitado e os contadores existentes.

O exemplo GitLab Pushgateway expõe `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` e `PQTLS_PUSH_TIMEOUT` para entrega via curl. Alertmanager continua responsável por agrupar e entregar notificações Slack. As configurações de retry dos jobs se aplicam às verificações. Configure o tempo das notificações na [integração Slack](../monitoring/slack/README.md).
