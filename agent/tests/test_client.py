import json
from unittest.mock import patch

import pytest
import requests

from ollama_mech_agent.client import OllamaClient, OllamaError, OllamaHTTPError


class FakeResponse:
    def __init__(self, payload, status_code=200, text=None):
        self.payload = payload
        self.status_code = status_code
        self.text = text if text is not None else json.dumps(payload)
        self.closed = False

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def close(self):
        self.closed = True


def test_chat_payload_and_response():
    client = OllamaClient("http://127.0.0.1:11434", retries=0)
    response = FakeResponse(
        {"message": {"role": "assistant", "content": "Bonjour"}}
    )
    with patch.object(client.session, "request", return_value=response) as request:
        data = client.chat(
            "qwen3.5:9b",
            [{"role": "user", "content": "Salut"}],
            tools=[{"type": "function", "function": {"name": "x"}}],
            options={"temperature": 0.2, "num_ctx": 32768},
            keep_alive="10m",
        )

    assert data["message"]["content"] == "Bonjour"
    payload = request.call_args.kwargs["json"]
    assert payload["model"] == "qwen3.5:9b"
    assert payload["stream"] is False
    assert payload["tools"][0]["function"]["name"] == "x"
    assert payload["options"]["num_ctx"] == 32768
    assert payload["keep_alive"] == "10m"


def test_chat_http_400_gives_actionable_message():
    client = OllamaClient("http://127.0.0.1:11434", retries=0)
    response = FakeResponse({"error": "model does not support tools"}, status_code=400)
    with patch.object(client.session, "request", return_value=response):
        with pytest.raises(OllamaError) as exc_info:
            client.chat("bad-model", [{"role": "user", "content": "test"}])
    assert "outils" in str(exc_info.value).lower()


def test_connection_error_is_wrapped():
    client = OllamaClient("http://127.0.0.1:11434", retries=0)
    with patch.object(client.session, "request", side_effect=requests.ConnectionError("refused")):
        with pytest.raises(OllamaError) as exc_info:
            client.chat("qwen3.5:9b", [{"role": "user", "content": "test"}])
    assert "Impossible de joindre" in str(exc_info.value)


def test_tags_and_ping():
    client = OllamaClient("http://127.0.0.1:11434", retries=0)
    tags = FakeResponse({"models": [{"name": "qwen3.5:9b", "size": 6_600_000_000}]})
    ping = FakeResponse({}, text="Ollama is running")
    with patch.object(client.session, "request", side_effect=[tags, ping]):
        assert client.tags()["models"][0]["name"] == "qwen3.5:9b"
        assert client.ping() == "Ollama is running"


def test_show_posts_model():
    client = OllamaClient("http://127.0.0.1:11434", retries=0)
    response = FakeResponse({"capabilities": ["tools", "completion"]})
    with patch.object(client.session, "request", return_value=response) as request:
        assert client.show("qwen3.5:9b")["capabilities"] == ["tools", "completion"]
    assert request.call_args.kwargs["json"] == {"model": "qwen3.5:9b"}
