# Painel e relatórios de implantação

## Painel Grafana ao vivo

Em um host Linux com Docker Compose e Python 3, execute `sh visibility/start.sh` no toolkit extraído. Entre como `admin`, usando a senha inicial em `visibility/.env`. Abra **TLS migration evidence** (evidências da migração TLS) em `http://127.0.0.1:3000/d/pqtls-overview`. O script de inicialização provisiona Grafana, Prometheus e um exportador de arquivos de texto no loopback. Mantenha o arquivo de ambiente privado. Os volumes persistentes mantêm os dados do Grafana e do Prometheus. Use `docker compose stop` no diretório visibility para interromper a pilha.

Inicie o coletor Rust no mesmo host, junto ao NGINX. O endereço padrão de scrape é `127.0.0.1:9469`. Defina os rótulos de serviço/ambiente em `visibility/prometheus/collectors.json` e as verificações esperadas em `visibility/prometheus/expected.rules.yml`. Envie snapshots de fixture, endpoint e drift para arquivos `.prom` separados em `visibility/snapshots/`, ou defina `PQTLS_SNAPSHOT_DIR` como um diretório legível existente antes da inicialização. Use o mesmo serviço e ambiente ao criar os snapshots. Reinicie o Prometheus após editar as regras. O inventário de exemplo é uploads-api/staging.

O painel cobre observações da fixture e do endpoint, divergências de disco/runtime, idade das evidências, tráfego ao vivo, participação clássica, integridade da fonte/scrape e verificações esperadas ausentes. Os painéis precisam de evidências das fontes configuradas. Para uma instância Grafana existente, importe `grafana/dashboards/pqtls.json` deste diretório, provisione uma fonte Prometheus com UID `pqtls-prom` e mescle os trabalhos de scrape e as regras de inventário no Prometheus. As URLs de loopback na configuração compose fornecida pressupõem rede de host Linux.

## Um HTML e um PDF por implantação

Instale o wheel com o extra reports, incluindo ReportLab. Reúna os arquivos a seguir da mesma implantação em um diretório de evidências novo. Preserve os códigos de saída originais dos processos, inclusive para verificações com falha. Todas as fontes opcionais podem ser omitidas. As omissões aparecem nos dois relatórios.

| Fonte | Arquivos de entrada |
|---|---|
| Fixture | `fixture.prom` do pytest e `fixture.exit` com o código de saída do pytest |
| Sonda de endpoint | `probe.prom` e `probe.exit`; opcionalmente `probe.json` do stdout |
| Verificação de drift | `drift.prom` e `drift.exit`; opcionalmente `drift.json` do stdout |
| Coletor | `collector.prom` de um scrape bem-sucedido do coletor pretendido e `collector.time` com o horário de captura em segundos Unix |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

Abra `report.html` no navegador, compartilhe `report.pdf` ou inspecione `report.json`. O diretório de saída precisa ser novo. Um relatório concluído pode mostrar evidências ausentes, desatualizadas ou incompletas. O status do comando de relatório descreve a geração dos artefatos; os status das verificações originais determinam a política do pipeline. A janela padrão de atualidade é de 1,800 segundos. Defina `--max-age` para alterá-la e `--since` para exigir evidências coletadas após um horário de implantação específico. As contagens do coletor abrangem o tempo de vida do processo atual; use os painéis de janela temporal do Grafana para ver mudanças no tráfego.

No GitLab, defina `PQTLS_REPORTS=1` em um job que estenda o template `.pqtls-check` empacotado e instale o extra reports na imagem do runner. O job grava HTML, PDF e JSON nos artefatos retidos de `pqtls-result/`. Defina `PQTLS_EXTRA_EVIDENCE` como o diretório de artefatos dos jobs confiáveis de fixture, drift e coletor para essa mesma implantação. O próprio job obtém as evidências do endpoint. Os templates e relatórios de exemplo não exigem mensagens para um workspace externo.
