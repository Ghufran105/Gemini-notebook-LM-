"""Groq client over plain HTTPS (OpenAI-compatible). No SDK needed."""
import json
import re
import time

import requests

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-20b"]


class LLMError(Exception):
    pass


class LLM:
    def __init__(self, api_key: str = "", model: str = MODELS[0]):
        self.api_key = (api_key or "").strip()
        self.model = model

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def chat(self, messages, temperature=0.3, max_tokens=1800, json_mode=False) -> str:
        if not self.available:
            raise LLMError("No API key")
        body = {"model": self.model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        last = None
        for attempt in range(2):
            try:
                r = requests.post(GROQ_URL, headers=headers, json=body, timeout=90)
            except requests.RequestException as e:
                last = LLMError(f"Network error talking to Groq: {e}")
                time.sleep(1)
                continue
            if r.status_code == 200:
                try:
                    return r.json()["choices"][0]["message"]["content"] or ""
                except Exception:
                    raise LLMError("Unexpected response format from Groq.")
            if r.status_code == 401:
                raise LLMError("Groq rejected the API key (401). Check it.")
            if r.status_code == 429:
                last = LLMError("Groq rate limit reached (429). Wait a minute or lower 'Context size'.")
                time.sleep(2)
                continue
            if r.status_code == 413:
                raise LLMError("Request too large for this model. Lower 'Context size' in the sidebar.")
            raise LLMError(f"Groq error {r.status_code}: {r.text[:200]}")
        raise last or LLMError("Unknown Groq error")


def parse_json(text: str):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    raise LLMError("The model did not return valid JSON. Try again.")
