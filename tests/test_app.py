import datetime


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_service_worker_served_at_root_for_full_scope(client):
    response = client.get("/service-worker.js")
    assert response.status_code == 200
    assert b"self.addEventListener" in response.data


def test_manifest_and_icons_served_as_static_files(client):
    manifest = client.get("/static/manifest.json")
    assert manifest.status_code == 200
    assert b'"start_url": "/"' in manifest.data

    assert client.get("/static/icon-192.png").status_code == 200
    assert client.get("/static/icon-512.png").status_code == 200


def test_base_page_links_manifest_and_registers_service_worker(client, seed_categories):
    response = client.get(f"/day/{datetime.date.today().isoformat()}")
    assert response.status_code == 200
    assert b'rel="manifest"' in response.data
    assert b"navigator.serviceWorker.register" in response.data
