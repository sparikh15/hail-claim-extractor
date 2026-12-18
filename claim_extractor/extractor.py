"""Ask the model to pull raw claim fields out of one email."""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "meta/muse-ember-1.1"
FIELDS = ("policy_number", "street", "city", "state", "zip", "incident_date", "date_phrase")

SYSTEM_PROMPT = (Path(__file__).parent / "prompt.md").read_text(encoding="utf-8")


class ConfigError(Exception):
    """Settings or credentials are wrong, so no email can succeed."""


class ExtractionError(Exception):
    """This email could not be extracted."""


def email_text(email):
    return f"{email['subject']}\n{email['body']}"


def build_messages(email):
    received = datetime.fromisoformat(email["received_at"])
    user = (f"Received: {received:%A %d %B %Y, %H:%M}\n"
            f"Subject: {email['subject']}\n\n{email['body']}")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def parse_reply(content):
    """Read the JSON object from a reply, tolerating code fences or surrounding prose."""
    if not isinstance(content, str) or "{" not in content:
        raise ExtractionError("model reply contained no JSON")
    try:
        data, _ = json.JSONDecoder().raw_decode(content[content.index("{"):])
    except ValueError:
        raise ExtractionError("model reply was not valid JSON")
    missing = [f for f in FIELDS if f not in data]
    if missing:
        raise ExtractionError("model reply is missing " + ", ".join(missing))
    return {f: str(data[f]).strip() if data[f] is not None else "" for f in FIELDS}


class Extractor:
    def __init__(self, base_url=None, api_key=None, model=None, timeout=60, retries=3, backoff=2):
        self.base_url = (base_url or os.environ.get("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = api_key or os.environ.get("LLM_API_KEY", "")
        self.model = model or os.environ.get("LLM_MODEL") or DEFAULT_MODEL
        self.timeout, self.retries, self.backoff = timeout, retries, backoff
        if not self.api_key:
            raise ConfigError("Set LLM_API_KEY in .env to your OpenRouter key (see .env.example).")

    def extract(self, email):
        reply = self._post({"model": self.model, "messages": build_messages(email)})
        try:
            content = reply["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ExtractionError("unexpected response shape from the model API")
        return parse_reply(content)

    def _post(self, payload):
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        for attempt in range(self.retries):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.load(response)
            except urllib.error.HTTPError as error:
                if error.code in (400, 401, 402, 403, 404):
                    detail = error.read(300).decode(errors="replace")
                    raise ConfigError(f"model API returned HTTP {error.code}: {detail}")
                problem = f"model API returned HTTP {error.code}"
                if error.code != 429 and error.code < 500:
                    break
            except (OSError, ValueError) as error:
                problem = f"model API call failed: {error}"
            if attempt + 1 < self.retries:
                time.sleep(self.backoff * 2 ** attempt)
        raise ExtractionError(problem)
