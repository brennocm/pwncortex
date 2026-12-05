import inspect
import json

import httpx
import pytest

from src.data import models
from src.server.routers import ai as ai_router


class FakeOllama:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, url, json=None, timeout=None, headers=None):  # noqa: A002
        self.calls.append({"url": url, "json": json})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(200, json={"message": {"content": reply}}, request=httpx.Request("POST", url))


@pytest.fixture
def fake(monkeypatch):
    def install(*replies):
        f = FakeOllama(replies)
        monkeypatch.setattr(httpx, "post", f)
        return f

    return install


def test_chat_endpoint_is_sync():
    # B3: sync endpoints run in the threadpool, so a slow LLM never blocks the event loop
    assert not inspect.iscoroutinefunction(ai_router.chat)


def test_chat_stores_both_messages_only_on_success(client, project, fake, db):
    pid = project["id"]
    fake(httpx.ConnectError("down"))
    r = client.post(f"/projects/{pid}/chat", json={"content": "oi"})
    assert r.status_code == 502 and "Ollama inacessível" in r.json()["detail"]
    assert db.query(models.ChatMessage).count() == 0  # B10
    f = fake("Olá, operador")
    r = client.post(f"/projects/{pid}/chat", json={"content": "oi", "focus": "achado X"})
    assert [m["role"] for m in r.json()] == ["user", "assistant"]
    system = f.calls[0]["json"]["messages"][0]["content"]
    assert "<data>" in system and "Foco atual do operador: achado X" in system


def test_model_setting_is_used(client, project, fake):
    # B7: the model chosen in the UI is the one sent to Ollama
    client.patch("/settings", json={"ollama_model": "llama3.1:8b"})
    f = fake("ok")
    client.post(f"/projects/{project['id']}/chat", json={"content": "oi"})
    assert f.calls[0]["json"]["model"] == "llama3.1:8b"


def test_draft_finding_retries_invalid_json(client, project, fake):
    good = {
        "title": "Telnet exposto",
        "severity": "HIGH",
        "description_md": "d",
        "impact_md": "i",
        "recommendation_md": "r",
        "references": ["https://x.org", "not-a-url"],
    }
    f = fake("isto não é json", "```json\n" + json.dumps(good) + "\n```")
    r = client.post(f"/projects/{project['id']}/ai/draft-finding", json={"text": "telnet aberto no 10.0.0.9"})
    assert r.status_code == 200, r.text
    assert r.json()["severity"] == "high" and r.json()["references"] == ["https://x.org"]
    assert len(f.calls) == 2


def test_draft_finding_gives_up(client, project, fake):
    fake("x", "y", "z")
    r = client.post(f"/projects/{project['id']}/ai/draft-finding", json={"text": "abc"})
    assert r.status_code == 502 and "estruturada" in r.json()["detail"]


def test_openrouter_blocked_offline(client, project, monkeypatch):
    client.patch("/settings", json={"llm_provider": "openrouter", "openrouter_api_key": "sk-test"})
    client.patch("/settings", json={"offline": True})
    r = client.post(f"/projects/{project['id']}/chat", json={"content": "oi"})
    assert r.status_code == 502 and "offline" in r.json()["detail"].lower()


def test_api_keys_are_encrypted_and_never_returned(client, db):
    r = client.patch("/settings", json={"llm_provider": "openrouter", "openrouter_api_key": "sk-secret-123"})
    assert r.json()["openrouter_api_key_set"] is True and "sk-secret" not in r.text
    raw = db.get(models.AppSettings, "openrouter_api_key").value
    assert raw.startswith("enc:v1:") and "sk-secret" not in raw
    assert (
        client.patch("/settings", json={"llm_provider": "ollama", "openrouter_api_key": ""}).json()[
            "openrouter_api_key_set"
        ]
        is False
    )


def test_openrouter_requires_key(client):
    assert client.patch("/settings", json={"llm_provider": "openrouter"}).status_code == 422
