"""Adaptadores de inferência; apenas demonstração e Ollama no loopback."""
from typing import Protocol
import json
import math
import urllib.request

class Backend(Protocol):
    def generate(self, model: str, instructions: str, prompt: str, *, response_schema=None) -> str: ...

class Demo:
    def generate(self, model: str, instructions: str, prompt: str, *, response_schema=None) -> str:
        return "[DEMO — sem IA] Fluxo local executado. Suas instruções e pergunta foram encaminhadas ao backend de demonstração."

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Ollama:
    def local_catalog(self) -> dict[str, str]:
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
            names = {}
            for entry in entries:
                if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                    raise ValueError("Entrada inválida")
                name = entry["name"]
                # Excluir indicadores conhecidos de modelos remotos; o servidor
                # local continua sendo parte da base de confiança.
                if (entry.get("remote_host") or entry.get("remote_model")
                        or name.lower().endswith(("-cloud", ":cloud"))):
                    continue
                names[name] = entry.get("digest", "")
            return names
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise RuntimeError("Não foi possível consultar os modelos do Ollama local.") from exc

    def installed_models(self) -> set[str]:
        return set(self.local_catalog())

    def model_digest(self, model: str) -> str:
        digest = self.local_catalog().get(model)
        if not isinstance(digest, str) or not digest:
            raise RuntimeError("Modelo de embeddings local não instalado ou sem digest.")
        return digest

    def embed(self, model: str, inputs: list[str], *, keep_alive: str = "0s") -> list[list[float]]:
        if not inputs or len(inputs) > 65 or any(not isinstance(t, str) or not t.strip() for t in inputs):
            raise ValueError("Entradas de embeddings inválidas")
        if model.lower().endswith(("-cloud", ":cloud")):
            raise PermissionError("Embeddings em nuvem desativados.")
        body = json.dumps({"model": model, "input": inputs, "truncate": False,
                           "keep_alive": keep_alive}).encode("utf-8")
        req = urllib.request.Request("http://127.0.0.1:11434/api/embed", data=body,
                                     headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            with opener.open(req, timeout=120) as response:
                raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise ValueError("Resposta de embeddings grande demais")
            vectors = json.loads(raw)["embeddings"]
            if not isinstance(vectors, list) or len(vectors) != len(inputs):
                raise ValueError("Quantidade de embeddings inválida")
            dim = len(vectors[0]) if isinstance(vectors[0], list) else 0
            if not 1 <= dim <= 8192 or any(
                not isinstance(v, list) or len(v) != dim or
                any(type(x) not in (int, float) or not math.isfinite(x) for x in v)
                for v in vectors
            ):
                raise ValueError("Formato de embeddings inválido")
            return vectors
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            raise RuntimeError("Embeddings locais indisponíveis ou inválidos.") from exc

    def generate(self, model: str, instructions: str, prompt: str, *, response_schema=None) -> str:
        payload={"model":model,"stream":False,"messages":[
            {"role":"system","content":instructions},
            {"role":"user","content":prompt},
        ]}
        if response_schema is not None:
            payload["format"]=response_schema
            payload["options"]={"temperature":0,"num_predict":640 if "answer" in response_schema.get("properties",{}) else 256}
        body=json.dumps(payload).encode("utf-8")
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
