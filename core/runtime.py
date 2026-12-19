"""Adaptadores de inferência; apenas demonstração e Ollama no loopback."""
from typing import Protocol
import json
import urllib.request

class Backend(Protocol):
    def generate(self, model: str, instructions: str, prompt: str) -> str: ...

class Demo:
    def generate(self, model: str, instructions: str, prompt: str) -> str:
        return "[DEMO — sem IA] Fluxo local executado. Suas instruções e pergunta foram encaminhadas ao backend de demonstração."

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Ollama:
    def generate(self, model: str, instructions: str, prompt: str) -> str:
        body = json.dumps({"model": model, "stream": False, "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": prompt},
        ]}).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=body,
                                     headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            with opener.open(req, timeout=120) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("Resposta grande demais")
            result = json.loads(raw)["message"]["content"]
            if not isinstance(result, str):
                raise ValueError("Resposta inválida")
            return result
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError("Ollama local indisponível ou resposta inválida. Verifique o serviço e o modelo instalado.") from exc
