"""APIs opcionais, HTTPS fixo, credenciais somente no ambiente. Sem descoberta externa."""
import json
import os
import re
import urllib.request
from .runtime import NoRedirect

PROVIDERS={
    "openai":("OPENAI_API_KEY","ARANDU_OPENAI_MODEL"),
    "anthropic":("ANTHROPIC_API_KEY","ARANDU_ANTHROPIC_MODEL"),
    "gemini":("GEMINI_API_KEY","ARANDU_GEMINI_MODEL"),
}
MODEL_NAME=re.compile(r"[A-Za-z0-9_.:-]{1,120}")

def configuration(provider):
    key_name,model_name=PROVIDERS[provider]
    key=os.environ.get(key_name,"").strip()
    model=os.environ.get(model_name,"").strip()
    if not key or not MODEL_NAME.fullmatch(model):
        raise ValueError(f"Configure {key_name} e {model_name} no ambiente.")
    return key,model

def status(provider):
    try:
        _,model=configuration(provider)
        return {"configured":True,"model":model}
    except ValueError:
        return {"configured":False,"model":None}

class Remote:
    def __init__(self,provider):
        if provider not in PROVIDERS: raise ValueError("Provedor inválido.")
        self.provider=provider

    def generate(self,model,instructions,prompt,*,response_schema=None):
        key,name=configuration(self.provider)
        headers={"Content-Type":"application/json"}
        if response_schema is not None:
            instructions+="\nRespeite este esquema JSON: "+json.dumps(response_schema,ensure_ascii=False)
        if self.provider=="openai":
            url="https://api.openai.com/v1/chat/completions"
            headers["Authorization"]="Bearer "+key
            payload={"model":name,"messages":[{"role":"system","content":instructions},{"role":"user","content":prompt}],
                     "max_completion_tokens":2048,"store":False}
            if response_schema is not None: payload["response_format"]={"type":"json_object"}
        elif self.provider=="anthropic":
            url="https://api.anthropic.com/v1/messages"
            headers.update({"x-api-key":key,"anthropic-version":"2023-06-01"})
            payload={"model":name,"system":instructions,"messages":[{"role":"user","content":prompt}],"max_tokens":2048}
        else:
            url="https://generativelanguage.googleapis.com/v1beta/models/"+name+":generateContent"
            headers["x-goog-api-key"]=key
            config={"maxOutputTokens":2048}
            if response_schema is not None: config["responseMimeType"]="application/json"
            payload={"systemInstruction":{"parts":[{"text":instructions}]},
                     "contents":[{"role":"user","parts":[{"text":prompt}]}],"generationConfig":config}
        try:
            request=urllib.request.Request(url,data=json.dumps(payload,ensure_ascii=False).encode("utf-8"),headers=headers)
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
            with opener.open(request,timeout=120) as response:
                raw=response.read(4*1024*1024+1)
            if len(raw)>4*1024*1024: raise ValueError("Resposta excessiva.")
            data=json.loads(raw)
            if self.provider=="openai": result=data["choices"][0]["message"]["content"]
            elif self.provider=="anthropic": result="\n".join(p["text"] for p in data["content"] if p.get("type")=="text")
            else: result="\n".join(p["text"] for p in data["candidates"][0]["content"]["parts"] if "text" in p and not p.get("thought"))
            if not isinstance(result,str) or not result.strip(): raise ValueError("Resposta vazia.")
            return result
        except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError):
            # Nunca divulga corpo de erro, cabeçalhos, chave ou payload.
            raise RuntimeError(f"Falha na API {self.provider}. Verifique chave, modelo, acesso, cobrança e conexão.") from None
