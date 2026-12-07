# Detecte divergências de configuração e política em runtime

Use `pqtls-drift` para verificar se um listener NGINX implantado ainda segue uma política TLS aprovada. Uma negociação híbrida pode ter sucesso tanto no perfil preferencial quanto no obrigatório. Esta verificação compara os arquivos NGINX com uma impressão digital aprovada e testa o endpoint em execução com conexões TLS novas, incluindo uma oferta somente clássica. Ela não envia requisições HTTP, não recarrega o NGINX e não corrige a política.

## Aprove uma linha de base uma vez

Instale o wheel do toolkit no verificador e use Python 3.15+ vinculado a OpenSSL 3.5+ com suporte híbrido nos testes em runtime. O verificador precisa do mesmo executável NGINX, configuração principal, prefixo, permissões e visão do sistema de arquivos usados para validar a implantação. Defina `--prefix` se sua instância usar um prefixo personalizado. Escolha a origem HTTPS do listener que você administra.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Gere o candidato a partir de uma implantação conhecida como boa e revisada, ou de uma compilação equivalente montada nos mesmos caminhos. Revise a política pretendida, o endpoint e o digest. Execute uma verificação nesse listener conhecido como bom e armazene o JSON aceito em controle de versão ou artefato de implantação somente leitura. Substituir o arquivo aprovado é uma ação separada do operador. As verificações agendadas apenas leem o arquivo aprovado. Para uma mudança intencional, revise um novo candidato antes de aceitá-lo.

O JSON contém a origem, o perfil esperado, a versão do schema e SHA-256 de toda a saída bem-sucedida de `nginx -T`. Não contém dump da configuração. A impressão digital inclui o texto da configuração principal e das inclusões, nomes de arquivos e ordenação. Alterações em comentários ou diretivas NGINX não relacionadas também sinalizam drift de disco. Conteúdo de certificados/chaves referenciados, ambiente externo e flags alternativas de inicialização do processo não fazem parte dessa impressão. Configuração ausente ou inválida produz resultado inconclusivo para disco. [Referência de linha de comando do NGINX](https://nginx.org/en/docs/switches.html)

## Execute após a implantação e periodicamente

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Adicione `--ca-file /path/to/private-ca.pem` para raízes de confiança privadas. Para verificar uma réplica específica, adicione `--connect-ip 192.0.2.10`. O cliente continua usando o hostname da origem aprovada para SNI e verificação de certificado. Cada execução seleciona um endereço IP de destino para suas ofertas. Um balanceador ainda pode escolher backends diferentes por conexão TCP. Para garantia por réplica, direcione cada backend relevante diretamente e mantenha identidade métrica e arquivo distintos. O caminho deve terminar TLS no listener verificado.

| Disco | Runtime | Interpretação |
|---|---|---|
| corresponde | corresponde | A impressão digital em disco corresponde, e os handshakes amostrados se comportaram como esperado. |
| drift | corresponde | Os arquivos mudaram. Uma edição aguardando reload, uma edição não relacionada ou comportamento fora das sondas pode explicar isso. |
| drift | drift | Os arquivos mudaram e um handshake amostrado contradiz a política declarada. |
| corresponde | drift | Os arquivos correspondem à linha de base, mas o endpoint contatado se comporta de outra forma. Verifique workers carregados, estado do rollout e o ponto real de terminação TLS. |
| inconclusivo | qualquer | A verificação de disco não conseguiu ler ou validar a configuração. A evidência de runtime ainda fica disponível quando a linha de base pode ser lida. |
| qualquer | inconclusivo | A sonda não tem resultado confiável, por exemplo após falha de conexão, confiança ou capacidade de runtime. |

O JSON inclui resultado geral, resultados independentes de disco/runtime e evidências disponíveis por oferta. Código de saída 0 significa que ambos correspondem; 1 significa ao menos uma diferença confirmada; 2 significa evidência insuficiente ou invocação inválida. Uma diferença confirmada tem prioridade sobre um resultado inconclusivo na outra dimensão.

### O que o teste em runtime estabelece

Ambos os perfis recebem um cliente TLS 1.3 verificado que anuncia híbrido, mas envia primeiro um key share clássico. A seleção esperada é X25519MLKEM768. Ambos também recebem um cliente TLS 1.3 somente clássico, oferecendo X25519, P-256 e P-384. Um endpoint preferencial deve atender esse cliente. Um endpoint obrigatório deve rejeitá-lo. O perfil obrigatório também recebe uma tentativa TLS 1.2. Sucesso clássico ou TLS 1.2 verificado nesse endpoint é evidência direta de incompatibilidade da política.

Para uma rejeição esperada, o verificador aceita alertas específicos de falha de handshake TLS ou versão de protocolo recebidos pelo caminho contatado. A aprovação também requer um controle positivo verificado. Timeout, falha DNS, conexão fechada ou falha na validação de certificado são evidências insuficientes. Rejeições TLS isoladas não autenticam o peer que rejeitou nem revelam a diretiva exata que o causou. Os resultados se aplicam a novos handshakes completos com essas ofertas. Eles não esgotam todas as combinações de grupos, retomada de sessão ou comportamento da camada de aplicação.

## Gere alertas e recupere

Agende a verificação no runner existente, por exemplo a cada 10 minutos, e carregue `monitoring/pqtls.rules.yml` no Prometheus. Registre `check: policy_drift` para o serviço/ambiente esperado no inventário existente quando quiser alertas de execução ausente. A janela de atualidade do snapshot empacotado é de 30 minutos. Use um arquivo de métricas separado dos da fixture e da sonda de endpoint.

- `PQTLSPolicyDrift` dispara com uma incompatibilidade confirmada recente e `dimension="disk"` ou `dimension="runtime"`.
- `PQTLSPolicyDriftInconclusive` informa uma verificação recente sem evidência para essa dimensão.
- `PQTLSCheckMissing` cobre verificações registradas que deixam de produzir snapshots recentes.

A [rota opcional Slack](../monitoring/slack/README.md) processa os novos nomes de alerta. Atualize as regras do Prometheus e os fragmentos do Slack ao fazer upgrade. Uma execução recente correspondente limpa a condição de drift dessa dimensão. Verifique a atualidade e os alertas inconclusivos junto às notificações de recuperação.

Para reproduzir a sequência de alteração, reload, reversão e recuperação, instale o wheel em um interpretador compatível e execute `python nginx/test_drift.py --nginx /usr/sbin/nginx` na raiz do toolkit. O teste altera apenas uma instância NGINX local temporária.
