# pytest-pqtls

A versão 0.8.0 inclui um [painel em tempo real e relatórios por implantação](visibility/README.md).

A versão 0.7.0 adiciona [tentativas configuráveis, lotes, streams e fila durável de eventos](execution/README.md). Acione suítes pytest nomeadas, probes de implantação e verificações de drift inline ou envie-as a um worker local. Os comandos existentes continuam funcionando individualmente.

A [verificação opcional de drift do NGINX](nginx/DRIFT.md) compara uma impressão digital de configuração revisada com os arquivos em disco e, separadamente, verifica o que o endpoint aceita. Ela detecta quando um endpoint obrigatório permite silenciosamente conexões clássicas, mesmo que clientes normais ainda negociem híbrido. A verificação integra-se aos alertas Prometheus existentes e aos alertas Slack opcionais.

| Comece aqui se precisar saber… | O que executar | Evidência |
|---|---|---|
| O cliente HTTP real da nossa aplicação negocia X25519MLKEM768? | A fixture pytest `pq_tls_server`. Aponte o cliente para sua URL e confie na CA temporária. | Grupos em requisições de teste concluídas, além de handshakes com falha observados pela fixture. |
| O que o endpoint TLS implantado negociará com nossa sonda? | Instale o mesmo wheel e execute `pqtls-check https://your-host`. | Um handshake TLS 1.3 verificado. A sonda não envia requisição HTTP. |
| O que os clientes usam nesta implantação NGINX? | Execute `pqtls-collector` junto ao log de acesso HTTPS e faça scrape de `/metrics`. | Contagens de requisições por classe de grupo negociado naquele terminador TLS. |

Para configuração, siga o [exemplo da fixture abaixo](#run-the-demo), o [guia de probe e telemetria](monitoring/README.md) ou o [início rápido do coletor](collector/README.md). Para comparar resultados, reproduzir suítes e ver limites testados, consulte o [guia de validação](TESTING.md).

<a id="run-the-demo"></a>

## Execute a demonstração

Extraia o arquivo, abra o diretório `pytest-pqtls` e execute estes comandos. A configuração mais simples usa Python 3.15+ vinculado a OpenSSL 3.5+ com o grupo híbrido disponível.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

No PowerShell, ative o ambiente com `.venv\Scripts\Activate.ps1`. O plugin é registrado pelo entry point do pytest. Também é possível instalar a partir do código-fonte com `python -m pip install .`.

O resultado esperado é um upload aprovado e `{'X25519MLKEM768': 1}`. Para demonstrar uma regressão no *mesmo* teste em um shell POSIX, execute:

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

Esse comando sai intencionalmente com código 1. O upload retorna 200 e, em seguida, a fixture informa o grupo clássico observado. No PowerShell, defina `$env:PQTLS_DEMO_CLASSICAL = "1"` antes do pytest e remova-o depois com `Remove-Item Env:PQTLS_DEMO_CLASSICAL`.

## Use o runtime Python real da aplicação

Se o app usa uma versão anterior do Python, instale o wheel no ambiente de teste do app. Aponte o helper para um interpretador capaz separado. Somente o servidor é executado nesse interpretador.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` define o mesmo caminho para um job CI. O interpretador da aplicação pode carregar o plugin em Python 3.10+ e precisa suportar o grupo híbrido para a demonstração positiva passar. Se o runtime do app não tiver suporte híbrido, a asserção com falha é o resultado esperado. Uma forma de instalar o helper em uma máquina de desenvolvimento é `uv python install 3.15`; depois use o caminho retornado por `uv python find 3.15`.

## Adicione a um teste existente

Use o cliente normal da aplicação e uma conexão nova. Informe a URL base e a CA temporária da fixture pelas mesmas configurações que sua aplicação já usa. Mantenha as configurações de troca de chaves habituais. Este exemplo pressupõe uma factory de cliente existente com essas opções.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

A fixture aceita GET e POST de tamanho fixo em qualquer caminho e retorna `200 ok` por HTTP/1.x. Os clientes devem poder acessar loopback diretamente e confiar na CA da fixture. Testes que precisem de resposta específica da aplicação, HTTP/2 ou uploads chunked exigem extensão. Cada instância da fixture tem porta, CA, helper e observações próprios. Ela fecha a conexão após cada resposta e descarta os corpos das requisições.

| Resultado | Significado |
|---|---|
| Passou | Pelo menos uma requisição foi concluída e cada conexão observada com requisição negociou o grupo híbrido alvo. A asserção retorna contagens de grupos. |
| Grupo clássico informado | A requisição HTTP funcionou com troca de chaves clássica. Verifique a biblioteca TLS do cliente e os grupos configurados. |
| Nenhuma requisição concluída, erro de handshake ou grupo ausente | A fixture não tem evidência limpa. A asserção falha e informa o motivo. |
| Erro na configuração do helper | Verifique o interpretador selecionado, OpenSSL vinculado e grupos disponíveis. |

Isso mede as conexões exercitadas pelo teste. Um balanceador de carga ou proxy de produção pode negociar outro grupo. A CA temporária usa assinaturas de certificado convencionais. Tráfego de produção, assinaturas pós-quânticas e outros protocolos da aplicação precisam de verificações próprias.

## Reproduza os testes do protótipo

Instale as dependências extras de teste no mesmo ambiente do pytest e execute:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

Os testes abrangem urllib e HTTPX, clientes híbridos e clássicos, conexões mistas, ausência de requisições, rejeição de certificado, falhas de configuração e teardown após uma asserção. O exemplo executa o upload com padrões normais do cliente. Para reconstruir o wheel incluído, execute `python -m pip wheel --no-deps . -w dist`.
