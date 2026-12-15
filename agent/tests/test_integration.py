"""Test de bout en bout contre un faux serveur Ollama minimal."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ollama_mech_agent.agent import MechanicalAgent
from ollama_mech_agent.client import OllamaClient
from ollama_mech_agent.config import Config
from ollama_mech_agent.tools import ToolContext, execute_tool


class Handler(BaseHTTPRequestHandler):
    calls = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path == "/api/chat":
            type(self).calls += 1
            if type(self).calls == 1:
                payload = {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "calculator",
                                    "arguments": {"expression": "6 * 7"},
                                }
                            }
                        ],
                    }
                }
            else:
                payload = {
                    "message": {
                        "role": "assistant",
                        "content": "Le produit vaut 42.",
                    }
                }
        else:
            payload = {"error": "not found"}
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200 if self.path == "/api/chat" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def test_agent_loop_with_stub_server(tmp_path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host = f"http://127.0.0.1:{server.server_port}"
    try:
        config = Config(
            host=host,
            model="test-model",
            num_ctx=4096,
            max_steps=3,
            workspace=tmp_path,
        )
        context = ToolContext(tmp_path)
        agent = MechanicalAgent(
            client=OllamaClient(host, timeout=5, retries=0),
            config=config,
            tool_executor=lambda name, args: execute_tool(name, args, context),
        )
        answer = agent.run("Combien font 6 × 7 ?")
        assert answer == "Le produit vaut 42."
        assert Handler.calls == 2
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
