import ssl
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener


def upload_document(url, ca_file, client_cert, client_key, contents):
    """Illustrative application client that authenticates with a client certificate."""
    context = ssl.create_default_context(cafile=ca_file)
    context.load_cert_chain(client_cert, client_key)
    client = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    with client.open(Request(url + "/documents", data=contents), timeout=5) as response:
        return response.status


def test_upload_with_client_certificate(pq_mtls_server):
    status = upload_document(pq_mtls_server.url, pq_mtls_server.ca_file, pq_mtls_server.client_cert_file,
                             pq_mtls_server.client_key_file, b"example")
    assert status == 200
    print(pq_mtls_server.assert_hybrid_key_exchange())
