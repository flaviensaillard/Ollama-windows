#!/usr/bin/env python3
"""Petit serveur de téléchargement (session Arena) — ne sert QUE le patch."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATCH = ROOT / "assistant-flavien-fr.patch"

PAGE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Télécharger le patch — Assistant Solidworks Flavien</title>
<style>
 body{font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;
      display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}
 .card{background:#1e293b;border:1px solid #334155;border-radius:16px;
       padding:40px;max-width:520px;text-align:center}
 h1{font-size:22px;margin:0 0 8px} p{color:#94a3b8;line-height:1.6}
 a.btn{display:inline-block;margin-top:18px;padding:14px 28px;border-radius:10px;
       background:#3b82f6;color:#fff;text-decoration:none;font-weight:600;font-size:16px}
 a.btn:hover{background:#2563eb}
 .meta{font-size:12px;color:#64748b;margin-top:14px}
 code{background:#0f172a;padding:2px 6px;border-radius:4px;color:#7dd3fc}
</style></head><body>
<div class="card">
 <h1>🇫🇷 Patch « Assistant Solidworks Flavien »</h1>
 <p>Interface en français + renommage de l'application.<br>
    <strong>27 fichiers · +418/−172 · commit validé</strong></p>
 <a class="btn" href="/assistant-flavien-fr.patch" download>⬇ Télécharger assistant-flavien-fr.patch</a>
 <p class="meta">Ensuite : Git Bash → <code>git am ~/Downloads/assistant-flavien-fr.patch</code><br>
    puis <code>git push origin master</code> (guide complet dans la conversation)</p>
</div></body></html>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/assistant-flavien-fr.patch":
            data = PATCH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="assistant-flavien-fr.patch"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_error(404)

    def log_message(self, *a):
        pass


HTTPServer(("0.0.0.0", 8042), H).serve_forever()
