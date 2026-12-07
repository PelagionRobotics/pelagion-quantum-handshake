# Envie alertas do toolkit para o Slack

Ative esta integração se sua equipe quiser receber uma mensagem do Slack quando um alerta TLS disparar e outra quando ele for resolvido. O Prometheus avalia as regras do toolkit. O Alertmanager agrupa as notificações e as entrega ao canal selecionado para um webhook de entrada do Slack. A entrega pelo Slack funciona independentemente do caminho de requisição do NGINX. O coletor, a sonda e a fixture podem funcionar com o Slack desativado.

## Conecte um canal

1. Ative Incoming Webhooks em um app do Slack no seu workspace. Escolha **Add New Webhook to Workspace**, selecione o canal de destino e autorize o app. Um webhook de entrada moderno está vinculado a esse canal. [Configuração de webhook de entrada do Slack](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. Armazene a URL completa do webhook como segredo e monte-a como arquivo legível pelo Alertmanager em `/run/secrets/pqtls-slack-webhook`. O arquivo contém apenas a URL. Se o segredo for montado em outro local, altere `api_url_file` no receiver. Mantenha a URL fora do Git e dos artefatos de CI.
3. Mescle [receiver.yml](receiver.yml) à lista **receivers** da configuração existente do Alertmanager. Altere o nome do canal de exemplo para corresponder ao canal autorizado para esse webhook. Mescle [route.yml](route.yml) em **route.routes**, antes dos filhos existentes que poderiam consumir os mesmos alertas. Os dois arquivos são fragmentos de listas YAML. [Configuração do Alertmanager](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. Execute `amtool check-config /path/to/alertmanager.yml` na configuração completa e recarregue o Alertmanager pelo processo de implantação habitual. Em uma instalação existente, verifique também o roteamento dos rótulos do serviço com `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`.
5. Carregue no Prometheus as [regras de fixture e probe](../pqtls.rules.yml) e/ou as [regras do collector ativo](../../collector/examples/pqtls-live.rules.yml). Verifique se o Prometheus encaminha alertas ao Alertmanager. Se essa conexão já existir, reutilize-a. Um exemplo mínimo do Prometheus para serviços no mesmo host é:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

Para contêineres ou máquinas separados, use o endereço de serviço do Alertmanager acessível pelo Prometheus. Silêncios, regras de inibição e janelas de notificação existentes continuam valendo.

## O que aparece no Slack

| Fonte | Exemplo de alerta | Contexto na mensagem |
|---|---|---|
| Sonda de implantação | `PQTLSHybridRegression` | Serviço, ambiente, verificação e resumo da regra |
| Fixture pytest com métricas ativadas | `PQTLSClassicalObserved` | Serviço, ambiente, verificação e resumo da regra |
| Drift de política | `PQTLSPolicyDrift` | Serviço, ambiente, verificação e dimensão afetada (disco ou runtime) |
| Collector NGINX ativo | `PqTlsLiveClassicalShareHigh` | Job e instância quando disponíveis, além do resumo da regra |

Durante um incidente, o título da mensagem começa com `FIRING`. Quando o grupo é resolvido, começa com `RESOLVED`. Uma notificação de resolução significa que a condição da regra foi desfeita. Por exemplo, ela não comprova que todos os clientes agora negociam o modo híbrido.

A rota corresponde aos prefixos de nomes de alerta do toolkit `PQTLS` e `PqTlsLive`. Ela aguarda 30 segundos por um grupo inicial, agrupa mudanças subsequentes em intervalos de cinco minutos e envia lembretes a cada quatro horas para alertas persistentes. Operadores podem ajustar essas configurações. Com `continue: true`, rotas irmãs correspondentes posteriores também podem notificar. Um receiver pai usado apenas como fallback é ignorado quando um filho corresponde. Se o destino existente também precisar receber esses alertas, torne-o uma rota irmã correspondente explícita ou adicione a configuração Slack ao receiver existente apropriado. Verifique um alerta do toolkit e outro não relacionado na árvore de roteamento mesclada.

Remova a rota filha do Slack e seu receiver, depois recarregue para desativar. Para mudar de canal, crie um webhook autorizado para o novo canal e atualize o segredo montado e a configuração do receiver.

<a id="verify-locally"></a>

## Verifique localmente

Com Alertmanager e amtool disponíveis, execute isto na raiz do toolkit extraído:

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

O teste valida uma configuração mesclada, inicia um Alertmanager real, envia alertas sintéticos pela API e inspeciona os payloads de anexos do Slack entregues a um servidor HTTP local. Verifica notificações disparadas e resolvidas para as quatro fontes, preserva um destino anterior e exclui do Slack um alerta não relacionado. O teste encurta os intervalos de agrupamento e não precisa de credenciais Slack. A entrega real ao Slack exige o webhook do seu canal e uma implantação habilitada.
