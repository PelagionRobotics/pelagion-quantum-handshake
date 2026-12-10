import os
import ssl
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener


def upload_document(url, ca_file, contents):
    """Illustrative application client, with normal certificate verification."""
    context = ssl.create_default_context(cafile=ca_file)
    if os.environ.get("PQTLS_DEMO_CLASSICAL") == "1":
        # This switch belongs to the demo client, never to the fixture.
        if hasattr(context, "set_groups"):
            context.set_groups("X25519")
        else:
            try:
                context.set_ecdh_curve("X25519")
            except ssl.SSLError as exc:
                raise RuntimeError("PQTLS_DEMO_CLASSICAL=1 cannot force X25519 on this client Python; "
                                   "run the classical demo with Python 3.12 or later") from exc
    client = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    with client.open(Request(url + "/documents", data=contents), timeout=5) as response:
        return response.status


def test_upload(pq_tls_server):
    assert upload_document(pq_tls_server.url, pq_tls_server.ca_file, b"example") == 200
    print(pq_tls_server.assert_hybrid_key_exchange())
