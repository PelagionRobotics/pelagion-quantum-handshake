# Monitore a migração TLS

O pacote executa uma verificação única após a implantação ou exporta evidências coletadas por uma execução pytest existente. As duas fontes têm rótulos `check` distintos. Cada uma publica um snapshot para serviço e ambiente estáveis. Processos da aplicação não exigem agente de monitoramento ou SDK.

## Experimente em um serviço HTTPS implantado

Execute no ambiente com o wheel instalado e Python 3.15+ vinculado a OpenSSL 3.5+ com suporte híbrido. Substitua a URL de exemplo pelo seu serviço. Informe `--ca-file` para uma raiz de confiança privada.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

O comando faz um handshake TLS 1.3, valida a cadeia de certificados e o hostname e imprime JSON com grupo negociado, duração e código de motivo limitado. Não envia requisição HTTP. Um resultado clássico representativo é `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. Falha DNS, timeout, certificado inválido, falha TLS e runtime local inadequado produzem códigos de motivo separados e resultado `inconclusive`. Um endpoint somente TLS 1.2 também resulta em handshake TLS 1.3 inconclusivo. A sonda oferece um grupo híbrido, X25519MLKEM768, e três grupos clássicos. O resultado descreve o grupo selecionado no caminho testado, incluindo qualquer terminador TLS.

Por padrão, resultados informados com sucesso retornam código 0. Adicione `--require-hybrid` para retornar 1 para resultado clássico ou 2 para inconclusivo. Erros de entrada e saída ainda falham o comando. O arquivo de métricas é gravado antes da saída por política para que o CI possa publicar evidência de uma verificação com falha.

### Interprete a saída da sonda

| Resultado e motivo JSON | Significado e próxima verificação |
|---|---|
| `hybrid / negotiated` | Esta sonda negociou X25519MLKEM768. Consulte o valor em `group`. |
| `classical / negotiated` | Endpoint e sonda selecionaram um grupo clássico oferecido. Inspecione a política de grupos no terminador alcançado pela sonda. |
| `inconclusive / certificate_verification` | Verifique a cadeia de confiança e o hostname da URL. |
| `inconclusive / tls_handshake` | A negociação falhou. Um endpoint somente TLS 1.2 é uma causa reproduzível. |
| `inconclusive / dns`, `connection_error` ou `timeout` | Verifique resolução de nomes, conectividade e resposta do handshake a partir do host da sonda. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration` ou `unrecognized_group` | Verifique interpretador da sonda, arquivo CA, suporte a grupos e grupo informado quando disponível. |

Uma saída diferente de zero com `--require-hybrid` ainda pode produzir resultado JSON e snapshot completos. Argumento CLI inválido sai com código 2 antes de coletar evidências. Publique somente o snapshot gravado pela invocação atual. Consulte o [guia de validação](../TESTING.md) para comandos de reprodução e resultados esperados.

## Exporte a verificação pytest existente

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` ainda pode apontar para um interpretador helper separado e compatível. Sem `--pqtls-metrics-file`, pytest não emite telemetria. Com ele, somente o controller grava o snapshot final, incluindo contagens dos workers xdist. Selecione os testes de integração que representam a carga. Os testes do protótipo que provocam fallback e falha de confiança gerarão essas observações caso incluídos. O código de saída pytest continua regido pelas asserções. Uma asserção não relacionada da aplicação pode falhar mesmo se o handshake foi híbrido.

## Métricas

| Métrica | O que uma amostra significa |
|---|---|
| `pqtls_last_run_observations{service,environment,check,result}` | Gauge que conta observações da última execução. Resultado: hybrid, classical ou inconclusive. Uma verificação de endpoint gera uma observação. Na fixture, uma conexão concluída com requisição gera uma observação. Handshakes com falha e fixtures sem evidência contam como inconclusivos. Uma execução mista pode informar vários resultados. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Horário de conclusão Unix. Use este gauge para distinguir uma verificação recém-concluída de snapshot antigo ainda em scrape. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Tempo decorrido da verificação de endpoint, incluindo conexão, ou duração da sessão pytest para a fixture. |

`check` é `deployed_endpoint` ou `client_fixture`. Mantenha um produtor e um destino por identidade serviço/ambiente/check. Use nomes estáveis distintos para endpoints monitorados independentemente. Hostnames, URLs, IDs de pipeline, commits, usuários e mensagens brutas de erro não aparecem nos rótulos. Mantenha diagnósticos detalhados no artefato JSON do job. Essas amostras representam verificações sintéticas e tráfego de teste. A adoção real de híbrido por usuários exige medições separadas de tráfego no terminador TLS.

## Monitore drift

Para alertas independentes de política em disco e runtime, instale a [verificação opcional de drift](../nginx/DRIFT.md). Registre verificações esperadas sob a identidade estável `policy_drift` para alertas de execução ausente.

## Conecte ao Prometheus e Alertmanager

Para encaminhar alertas do toolkit a um canal e receber mensagens de recuperação, siga a [configuração opcional do Slack](slack/README.md).

**Runner persistente.** Se o host já executa Node Exporter, defina o caminho de métricas como arquivo `.prom` exclusivo no diretório configurado do coletor textfile. A ferramenta substitui o arquivo atomicamente. Use caminho distinto por serviço, ambiente e verificação. Em sistema de arquivos compartilhado, serialize gravações por identidade.

**Runner CI efêmero.** O [template GitLab](../ci/gitlab-pqtls.yml) incluído pode publicar cada resultado em um Prometheus Pushgateway por HTTPS PUT. Sem `PQTLS_PUSHGATEWAY`, mantém somente artefatos CI locais. Configure acesso do runner ao gateway e raízes confiáveis. Configure o Prometheus para fazer scrape do gateway e então carregue os arquivos de regras abaixo. A equipe de plataforma pode colocar wheel, runtime Python e curl na imagem CI compartilhada. Exemplo de job após incluir o template:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

Declare o estágio `verify` entre a implantação em staging e a promoção. O job de deploy exporta `DEPLOYED_URL` por relatório dotenv. Informe a URL do gateway pela configuração da plataforma. Ative o bloqueio com `PQTLS_ENFORCE=1` quando apropriado. Mantenha caminho de rede e autenticação do runner consistentes entre execuções. Ao desativar um serviço, remova sua regra de inventário e grupo do gateway ou arquivo textfile.

Carregue [pqtls.rules.yml](pqtls.rules.yml) por `rule_files` do Prometheus. Para verificações agendadas, copie [expected.example.yml](expected.example.yml) e registre as identidades serviço/ambiente/check realmente esperadas. Conecte o Prometheus ao Alertmanager existente e encaminhe alertas por `severity` e `service`.

| Alerta | Disparo e ação do operador |
|---|---|
| `PQTLSHybridRegression` | Alto. Uma verificação recente observou troca clássica após uma execução híbrida exclusiva registrada para a mesma identidade nas últimas 24 horas. Inspecione a implantação e a configuração TLS. |
| `PQTLSClassicalObserved` | Aviso. Uma verificação recente viu troca clássica sem essa linha de base verificada recente. Revise a cobertura de migração. O alerta fica suprimido enquanto se aplicar o alerta de regressão. |
| `PQTLSCheckInconclusive` | Aviso. Uma execução recente inclui handshake com falha ou evidência ausente. Leia o JSON da sonda ou a falha pytest. |
| `PQTLSCheckMissing` | Aviso. Uma verificação esperada não tem amostra com menos de 30 minutos, continuamente por 5 minutos. Inclui verificação registrada que nunca informou. Verifique runner, publicação e scrape. |

Os limites incluídos pressupõem verificação periódica aproximadamente a cada 10 minutos. Um job somente de deploy pode ficar legitimamente sem atividade por dias. Registre-o para alertas de ausência apenas se também tiver cadência regular, ou ajuste as janelas ao cronograma. Observações recentes limpam a condição na avaliação da regra. A coleta de snapshots pode perder transição de curta duração entre scrapes; artefatos JSON de CI preservam cada execução.

## Verifique as regras

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

Os cenários cobrem primeira observação clássica, regressão confirmada, recuperação, observação inconclusiva, snapshot obsoleto e serviço que nunca informou. Para visualizar cobertura atual no Grafana, use uma tabela Prometheus com `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`. Para idade da verificação em segundos, use `time() - pqtls_last_run_timestamp_seconds`.

Referências: [métricas Prometheus para jobs em lote](https://prometheus.io/docs/practices/pushing/), [regras de alerta](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [testes de regras](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
