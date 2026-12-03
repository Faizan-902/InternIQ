"""Test bootstrap: actual app/worker + synthetic Neon identity + real local PG bridge.

This module is never imported by production entry points. It rejects real DSNs
and uses a local certificate rather than disabling TLS verification.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.persistence import NeonPostgresBackend

bridge = os.environ.get("INTERNIQ_TEST_SQL_BRIDGE", "")
expected = "postgresql://synthetic@ep-test.interniq.invalid/postgres"
if not bridge.startswith("http://127.0.0.1:") or os.environ.get("DATABASE_URL") != expected:
    raise RuntimeError("Disposable backend requires the synthetic local database configuration")

original = NeonPostgresBackend.__init__


def local_transport(self, database_url, **kwargs):
    if database_url != expected:
        raise RuntimeError("External databases are forbidden in this integration test")
    original(self, database_url, **kwargs)
    self.endpoint = bridge + "/sql"


NeonPostgresBackend.__init__ = local_transport

if os.environ.get("INTERNIQ_TEST_STRICT_SOURCE_VERIFICATION") == "1":
    # Test-only provider transport. Production entry points never import this file.
    import socket

    import httpx

    from backend import workflows
    from tools.source_freshness import check_source_freshness

    graph_builder = workflows.build_application_graph

    def checked_source(listing, **kwargs):
        def provider(request):
            if request.url.host == "careers.interniq-fixture.example.com" and request.url.path == "/openings" and request.url.params.get("gh_jid") == "131":
                return httpx.Response(200, text='<iframe src="https://boards.greenhouse.io/embed/job_app?for=interniq_test_fixture&amp;token=131"></iframe>', headers={"content-type": "text/html"})
            prefix = "/v1/boards/interniq_test_fixture/jobs/"
            if request.url.host != "boards-api.greenhouse.io" or not request.url.path.startswith(prefix):
                raise RuntimeError("External provider access is forbidden by this fixture")
            record = request.url.path[len(prefix):]
            if not record.isdigit():
                raise RuntimeError("Invalid fixture record")
            response = httpx.get(bridge + "/ats/" + record, timeout=4, follow_redirects=False)
            return httpx.Response(response.status_code, content=response.content, headers=dict(response.headers))

        def public_dns(host, port):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

        with httpx.Client(transport=httpx.MockTransport(provider)) as client:
            return check_source_freshness(listing, client=client, resolve_fn=public_dns, sleep_fn=lambda _: None, **kwargs)

    def strict_graph(*args, **kwargs):
        return graph_builder(*args, **kwargs, source_verifier=checked_source)

    workflows.build_application_graph = strict_graph

if "--worker" in sys.argv:
    from backend.worker import main
    main()
else:
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=int(os.environ["INTERNIQ_TEST_BACKEND_PORT"]),
                ssl_keyfile=os.environ["INTERNIQ_TEST_TLS_KEY"], ssl_certfile=os.environ["INTERNIQ_TEST_TLS_CERT"])
