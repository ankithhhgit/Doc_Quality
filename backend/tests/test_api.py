from app.config import settings
from tests.conftest import make_image_bytes


def test_health_reports_ocr(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["ocr"]["available"] is True
    assert body["ocr"]["osd_available"] is True


def test_valid_png_and_jpg_accepted(client):
    for name, fmt, expected in [("a.png", "PNG", "png"), ("b.JPG", "JPEG", "jpeg")]:
        r = client.post("/api/inspect", files={"file": (name, make_image_bytes(fmt), "image/x")})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["format"] == expected
        assert (body["width"], body["height"]) == (200, 100)
        # Stored file is retrievable through the safe image route.
        assert client.get(body["original_url"]).status_code == 200


def test_unsupported_extension_rejected(client):
    r = client.post("/api/inspect", files={"file": ("x.gif", b"GIF89a....", "image/gif")})
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_type"


def test_extension_content_mismatch_rejected(client):
    # A text file renamed to .png must not pass on its extension alone.
    r = client.post("/api/inspect", files={"file": ("fake.png", b"hello world", "image/png")})
    assert r.status_code == 415


def test_corrupted_image_rejected(client):
    truncated = make_image_bytes("PNG", size=(400, 400))[:60]
    r = client.post("/api/inspect", files={"file": ("broken.png", truncated, "image/png")})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "corrupted_image"


def test_empty_file_rejected(client):
    r = client.post("/api/inspect", files={"file": ("empty.png", b"", "image/png")})
    assert r.status_code == 400


def test_oversized_file_rejected(client):
    big = b"\x89PNG\r\n\x1a\n" + b"\0" * (settings.max_upload_bytes + 1)
    r = client.post("/api/inspect", files={"file": ("big.png", big, "image/png")})
    assert r.status_code == 413


def test_path_traversal_filename_is_neutralised(client):
    r = client.post("/api/inspect",
                    files={"file": ("../../../etc/evil.png", make_image_bytes(), "image/png")})
    assert r.status_code == 200
    body = r.json()
    assert body["filename"] == "evil.png"
    stored = list((settings.originals_dir).glob(f"{body['id']}.*"))
    assert len(stored) == 1 and stored[0].parent == settings.originals_dir


def test_image_route_rejects_bad_ids(client):
    assert client.get("/api/images/originals/..%2F..%2Fsecret").status_code == 404
    assert client.get("/api/images/originals/not-a-uuid").status_code == 404
    assert client.get("/api/images/secrets/" + "a" * 32).status_code == 404


def test_batch_isolates_bad_files(client):
    files = [
        ("files", ("good.png", make_image_bytes(), "image/png")),
        ("files", ("bad.png", b"not an image", "image/png")),
        ("files", ("good2.jpg", make_image_bytes("JPEG"), "image/jpeg")),
    ]
    r = client.post("/api/inspect/batch", files=files)
    assert r.status_code == 200
    body = r.json()
    assert (body["total"], body["succeeded"], body["failed"]) == (3, 2, 1)
    assert body["items"][1]["error"]["code"] == "unsupported_type"


def test_batch_too_many_files(client):
    files = [("files", (f"{i}.png", make_image_bytes(size=(10, 10)), "image/png"))
             for i in range(settings.max_batch_files + 1)]
    r = client.post("/api/inspect/batch", files=files)
    assert r.status_code == 400


def test_inspect_returns_all_checks_as_json(client):
    """End-to-end: a realistic photo goes through every check and serialises cleanly."""
    import io
    import numpy as np
    from dataset import synth as S
    rng = np.random.default_rng(1)
    img = S.add_glare(S.photograph(S.render_page("invoice"), rng), (600, 700), 260)
    buf = io.BytesIO(); img.save(buf, "PNG")
    r = client.post("/api/inspect", files={"file": ("glare.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    checks = r.json()["checks"]
    assert set(checks) == {"blur", "brightness", "glare", "boundary", "resolution",
                           "readability", "document"}
    assert checks["glare"]["status"] == "fail"
    assert r.json()["decision"] == "REJECTED"
    assert [x["code"] for x in r.json()["reasons"]] == ["glare"]
    assert all(c["message"] for c in checks.values())


def test_oversized_request_refused_before_body_is_parsed(client):
    """Content-Length far above the limit is refused by middleware (different error code)."""
    body = b"\x89PNG\r\n\x1a\n" + b"\0" * (settings.max_upload_bytes + 2 * 1024 * 1024)
    r = client.post("/api/inspect", files={"file": ("huge.png", body, "image/png")})
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "request_too_large"


def test_api_routes_take_priority_over_frontend_mount(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/images/originals/" + "0" * 32).status_code == 404
