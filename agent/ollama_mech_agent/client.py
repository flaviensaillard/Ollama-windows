"""Client HTTP léger pour l'API locale d'Ollama."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import requests


class OllamaError(RuntimeError):
    """Erreur générale lors de l'échange avec Ollama."""


class OllamaHTTPError(OllamaError):
    """Erreur HTTP renvoyée par Ollama."""

    def __init__(self, status_code: int, body: str = "") -> None:
        self.status_code = status_code
        self.body = body
        detail = f" — {body}" if body else ""
        super().__init__(f"HTTP {status_code}{detail}")


class OllamaClient:
    """Client pour ``http://localhost:11434`` (API native d'Ollama)."""

    def __init__(
        self,
        host: str = "http://127.0.0.1:11434",
        *,
        timeout: float = 600.0,
        retries: int = 2,
    ) -> None:
        self.host = host.rstrip("/")
        self.timeout = float(timeout)
        self.retries = max(0, int(retries))
        self.session = requests.Session()

    def close(self) -> None:
        try:
            self.session.close()
        except Exception:
            pass

    def _url(self, path: str) -> str:
        if not path.startswith("/"):
            path = "/" + path
        return f"{self.host}{path}"

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[Dict[str, Any]] = None,
        stream: bool = False,
    ) -> requests.Response:
        url = self._url(path)
        last_error: Optional[Exception] = None

        for attempt in range(self.retries + 1):
            try:
                response = self.session.request(
                    method,
                    url,
                    json=json_body,
                    timeout=self.timeout,
                    stream=stream,
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt >= self.retries:
                    break
                time.sleep(1.0 + attempt)
                continue

            if response.status_code >= 500 and attempt < self.retries:
                last_error = OllamaHTTPError(response.status_code, response.text[:500])
                response.close()
                time.sleep(1.0 + attempt)
                continue

            try:
                response.raise_for_status()
            except requests.HTTPError as exc:
                body = response.text[:1000] if response.text else ""
                raise OllamaHTTPError(response.status_code, body) from exc
            return response

        raise OllamaError(
            "Impossible de joindre Ollama à l'adresse "
            f"{self.host}. Le service est-il démarré ?"
        ) from last_error

    @staticmethod
    def _json(response: requests.Response) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise OllamaError(
                "Ollama a renvoyé une reponse qui n'est pas du JSON valide."
            ) from exc

    def ping(self) -> str:
        response = self._request("GET", "/")
        return response.text.strip()

    def version(self) -> Dict[str, Any]:
        response = self._request("GET", "/api/version")
        return self._json(response)

    def tags(self) -> Dict[str, Any]:
        response = self._request("GET", "/api/tags")
        return self._json(response)

    def show(self, model: str) -> Dict[str, Any]:
        response = self._request(
            "POST", "/api/show", json_body={"model": model}
        )
        return self._json(response)

    def chat(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        *,
        tools: Optional[List[Dict[str, Any]]] = None,
        options: Optional[Dict[str, Any]] = None,
        keep_alive: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Effectue un appel non streamé de ``/api/chat``.

        ``stream=False`` est explicitement demandé : l'agent doit connaître
        l'intégralité de la réponse avant de décider s'il y a lieu d'exécuter
        un outil. Le mode streaming de l'API est plus adapté à une interface
        de chat qu'à une boucle d'outils.
        """

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        if options:
            payload["options"] = options
        if keep_alive:
            payload["keep_alive"] = keep_alive

        try:
            response = self._request("POST", "/api/chat", json_body=payload)
            data = self._json(response)
        except OllamaHTTPError as exc:
            if exc.status_code == 400:
                raise OllamaError(
                    "Ollama a refusé la requête (HTTP 400). Le modèle "
                    "choisi ne prend probablement pas en charge les outils "
                    "(tool calling), ou le contexte est trop grand. Choisissez "
                    "un modèle marqué « tools » (par exemple qwen3.5:9b ou "
                    "qwen3-coder:30b), ou réduisez le contexte."
                ) from exc
            raise

        if not isinstance(data, dict):
            raise OllamaError("Réponse Ollama inattendue (JSON invalide).")
        if data.get("error"):
            raise OllamaError(str(data["error"]))
        return data
