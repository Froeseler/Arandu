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
    def installed_models(self) -> set[str]:
        # Descoberta envia apenas GET ao loopback, nunca o prompt.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            with opener.open("http://127.0.0.1:11434/api/tags", timeout=5) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("Resposta grande demais")
            entries = json.loads(raw)["models"]
            if not isinstance(entries, list):
                raise ValueError("Catálogo inválido")
            names = set()
            for entry in entries:
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                    raise ValueError("Entrada inválida")
                name = entry["name"]
                # Excluir indicadores conhecidos de modelos remotos; o servidor
                # local continua sendo parte da base de confiança.
                if (entry.get("remote_host") or entry.get("remote_model")
                        or name.endswith("-cloud") or name.endswith(":cloud")):
                    continue
                names.add(name)
            return names
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError("Não foi possível consultar os modelos do Ollama local. P2P desativado.") from exc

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
