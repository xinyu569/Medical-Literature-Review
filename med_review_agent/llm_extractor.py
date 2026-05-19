from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .controversy import DirectionExtractor, RuleBasedDirectionExtractor
from .grounding import GroundingStatus, ground_quote
from .models import Article, ConclusionDirection, Extraction, PICO


DEEPSEEK_BASE_URL = "https://api.deepseek.com"
AIHUBMIX_BASE_URL = "https://aihubmix.com/v1"
DEFAULT_MODEL = "deepseek-chat"


PROVIDER_PRESETS: dict[str, dict] = {
    "deepseek": {
        "base_url": DEEPSEEK_BASE_URL,
        "default_model": "deepseek-chat",
        "env_var": "DEEPSEEK_API_KEY",
        "cache_dir": Path(".cache/deepseek"),
    },
    "aihubmix": {
        "base_url": AIHUBMIX_BASE_URL,
        "default_model": "gpt-4o-mini",
        "env_var": "AIHUBMIX_API_KEY",
        "cache_dir": Path(".cache/aihubmix"),
    },
}

SYSTEM_PROMPT = (
    "You are a careful biomedical evidence assistant. "
    "Given the title and abstract of a single study, extract a structured judgment "
    "about whether the study supports, contradicts, or is unclear about the stated intervention. "
    "Quote text verbatim from the abstract; do not paraphrase the quote. "
    "If the abstract is missing or insufficient, return direction='unclear' with low confidence. "
    "Reply with a single JSON object and nothing else."
)

USER_TEMPLATE = """Extract a structured judgment for this study.

Title: {title}
Abstract: {abstract}

Return JSON with this exact schema:
{{
  "direction": "supportive" | "contrary" | "unclear",
  "confidence": <float 0-1>,
  "supporting_quote": <verbatim quote from abstract, or empty string>,
  "effect_summary": <<= 25 word plain-language summary of the effect, or empty string>,
  "pico": {{
    "population": <string or empty>,
    "intervention": <string or empty>,
    "comparator": <string or empty>,
    "outcome": <string or empty>
  }},
  "reason": <<= 25 word justification for the direction label>
}}"""


class DeepSeekAuthError(RuntimeError):
    pass


class DeepSeekTransientError(RuntimeError):
    pass


class LLMChatClient(Protocol):
    def chat_json(self, messages: list[dict], cache_key: str) -> dict | None:
        pass


@dataclass
class DeepSeekClient:
    api_key: str
    model: str = DEFAULT_MODEL
    base_url: str = DEEPSEEK_BASE_URL
    cache_dir: Path | None = Path(".cache/deepseek")
    max_retries: int = 3
    retry_delay_seconds: float = 1.5
    timeout_seconds: float = 120.0
    temperature: float = 0.0

    def chat_json(self, messages: list[dict], cache_key: str) -> dict | None:
        cached = self._read_cache(cache_key)
        if cached is not None:
            return cached

        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "temperature": self.temperature,
                "response_format": {"type": "json_object"},
            }
        ).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "medical-review-agent/0.1",
        }
        url = f"{self.base_url}/chat/completions"

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                request = urllib.request.Request(url, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                content = _extract_content(payload)
                parsed = _parse_json_content(content)
                self._write_cache(cache_key, parsed)
                return parsed
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    raise DeepSeekAuthError(
                        f"DeepSeek API rejected the request (HTTP {exc.code}). Check DEEPSEEK_API_KEY."
                    ) from exc
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    last_exc = exc
                    time.sleep(self.retry_delay_seconds * (attempt + 1))
                    continue
                raise DeepSeekTransientError(f"DeepSeek API HTTP error {exc.code}.") from exc
            except urllib.error.URLError as exc:
                if attempt < self.max_retries:
                    last_exc = exc
                    time.sleep(self.retry_delay_seconds * (attempt + 1))
                    continue
                raise DeepSeekTransientError("DeepSeek API transient network error.") from exc
            except (TimeoutError, ConnectionError) as exc:
                if attempt < self.max_retries:
                    last_exc = exc
                    time.sleep(self.retry_delay_seconds * (attempt + 1))
                    continue
                raise DeepSeekTransientError(f"DeepSeek API socket-level error: {exc}") from exc

        if last_exc:
            raise DeepSeekTransientError("DeepSeek API failed after retries.") from last_exc
        return None

    def _read_cache(self, cache_key: str) -> dict | None:
        path = self._cache_path(cache_key)
        if path is None or not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload["data"]

    def _write_cache(self, cache_key: str, payload: dict | None) -> None:
        path = self._cache_path(cache_key)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"data": payload}, ensure_ascii=False, indent=2), encoding="utf-8")

    def _cache_path(self, cache_key: str) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / f"{cache_key}.json"


class LLMDirectionExtractor:
    name = "llm_deepseek"

    def __init__(self, client: LLMChatClient, model_label: str | None = None) -> None:
        self.client = client
        if model_label:
            self.name = f"llm_{model_label}"

    def extract(self, article: Article) -> Extraction:
        title = article.title or ""
        abstract = article.abstract or ""
        if not abstract.strip():
            return Extraction(
                direction=ConclusionDirection.UNCLEAR,
                reason="Abstract missing; LLM extraction skipped.",
                extractor=self.name,
                confidence=0.0,
            )

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_TEMPLATE.format(title=title, abstract=abstract)},
        ]
        cache_key = _cache_key(article.pmid, title, abstract)

        try:
            parsed = self.client.chat_json(messages, cache_key=cache_key)
        except DeepSeekAuthError:
            raise
        except DeepSeekTransientError as exc:
            return Extraction(
                direction=ConclusionDirection.UNCLEAR,
                reason=f"LLM call failed: {exc}",
                extractor=self.name,
                confidence=0.0,
            )

        if not isinstance(parsed, dict):
            return Extraction(
                direction=ConclusionDirection.UNCLEAR,
                reason="LLM returned non-JSON or empty payload.",
                extractor=self.name,
                confidence=0.0,
            )

        return _build_extraction(parsed, extractor_name=self.name, abstract=abstract)


def build_deepseek_extractor(
    api_key: str | None = None,
    model: str = DEFAULT_MODEL,
    cache_dir: Path | None = Path(".cache/deepseek"),
) -> LLMDirectionExtractor:
    resolved = api_key or os.environ.get("DEEPSEEK_API_KEY")
    if not resolved:
        raise DeepSeekAuthError(
            "DEEPSEEK_API_KEY is not set. Pass --deepseek-api-key or export DEEPSEEK_API_KEY."
        )
    client = DeepSeekClient(api_key=resolved, model=model, cache_dir=cache_dir)
    return LLMDirectionExtractor(client=client, model_label=model.replace("/", "_"))


def build_openai_compatible_client(
    provider: str = "deepseek",
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    cache_dir: Path | None = None,
) -> "DeepSeekClient":
    preset = PROVIDER_PRESETS.get(provider)
    if preset is None:
        if base_url is None:
            raise ValueError(
                f"Unknown provider '{provider}' and no base_url override given. "
                f"Known providers: {sorted(PROVIDER_PRESETS)}."
            )
        env_var = "LLM_API_KEY"
        resolved_base = base_url
        resolved_model = model or DEFAULT_MODEL
        resolved_cache = cache_dir or Path(f".cache/{provider}")
    else:
        env_var = preset["env_var"]
        resolved_base = base_url or preset["base_url"]
        resolved_model = model or preset["default_model"]
        resolved_cache = cache_dir or preset["cache_dir"]
    resolved_key = api_key or os.environ.get(env_var)
    if not resolved_key:
        raise DeepSeekAuthError(
            f"API key not provided. Pass --api-key/--deepseek-api-key or export {env_var}."
        )
    return DeepSeekClient(
        api_key=resolved_key,
        model=resolved_model,
        base_url=resolved_base,
        cache_dir=resolved_cache,
    )


def build_openai_compatible_extractor(
    provider: str = "deepseek",
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    cache_dir: Path | None = None,
) -> LLMDirectionExtractor:
    client = build_openai_compatible_client(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
        cache_dir=cache_dir,
    )
    label = (model or client.model).replace("/", "_")
    return LLMDirectionExtractor(client=client, model_label=label)


def build_extractor(
    name: str,
    deepseek_api_key: str | None = None,
    llm_model: str = DEFAULT_MODEL,
    provider: str = "deepseek",
    base_url: str | None = None,
) -> DirectionExtractor:
    if name == "rule":
        return RuleBasedDirectionExtractor()
    if name == "llm":
        if provider == "deepseek" and base_url is None:
            return build_deepseek_extractor(api_key=deepseek_api_key, model=llm_model)
        return build_openai_compatible_extractor(
            provider=provider,
            api_key=deepseek_api_key,
            model=llm_model,
            base_url=base_url,
        )
    raise ValueError(f"Unsupported direction extractor: {name}")


def _extract_content(payload: dict) -> str:
    choices = payload.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    return message.get("content") or ""


def _parse_json_content(content: str) -> dict | None:
    if not content:
        return None
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        start = content.find("{")
        end = content.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return None
        try:
            return json.loads(content[start : end + 1])
        except json.JSONDecodeError:
            return None


def _build_extraction(parsed: dict, extractor_name: str, abstract: str) -> Extraction:
    raw_direction = str(parsed.get("direction", "")).strip().lower()
    direction = _DIRECTION_MAP.get(raw_direction, ConclusionDirection.UNCLEAR)
    confidence = _coerce_confidence(parsed.get("confidence"))
    reason = _trim(parsed.get("reason"), 240) or "No reason provided by LLM."
    quote = _trim(parsed.get("supporting_quote"), 600) or None
    effect = _trim(parsed.get("effect_summary"), 240) or None
    pico = _build_pico(parsed.get("pico"))
    grounding = ground_quote(quote, abstract)

    if grounding.status == GroundingStatus.HALLUCINATED:
        if confidence is not None:
            confidence = round(confidence * 0.5, 4)
        reason = f"[UNGROUNDED QUOTE] {reason}"

    if direction != ConclusionDirection.UNCLEAR and confidence is not None and confidence < 0.4:
        return Extraction(
            direction=ConclusionDirection.UNCLEAR,
            reason=f"Low LLM confidence ({confidence:.2f}); demoting from {direction.value}. Original reason: {reason}",
            extractor=extractor_name,
            confidence=confidence,
            supporting_quote=quote,
            effect_summary=effect,
            pico=pico,
            grounding=grounding,
        )

    return Extraction(
        direction=direction,
        reason=reason,
        extractor=extractor_name,
        confidence=confidence,
        supporting_quote=quote,
        effect_summary=effect,
        pico=pico,
        grounding=grounding,
    )


_DIRECTION_MAP = {
    "supportive": ConclusionDirection.SUPPORTIVE,
    "support": ConclusionDirection.SUPPORTIVE,
    "positive": ConclusionDirection.SUPPORTIVE,
    "contrary": ConclusionDirection.CONTRARY,
    "contradicts": ConclusionDirection.CONTRARY,
    "negative": ConclusionDirection.CONTRARY,
    "against": ConclusionDirection.CONTRARY,
    "unclear": ConclusionDirection.UNCLEAR,
    "mixed": ConclusionDirection.UNCLEAR,
    "inconclusive": ConclusionDirection.UNCLEAR,
}


def _build_pico(raw: object) -> PICO | None:
    if not isinstance(raw, dict):
        return None
    population = _trim(raw.get("population"), 240) or None
    intervention = _trim(raw.get("intervention"), 240) or None
    comparator = _trim(raw.get("comparator"), 240) or None
    outcome = _trim(raw.get("outcome"), 240) or None
    if not any([population, intervention, comparator, outcome]):
        return None
    return PICO(
        population=population,
        intervention=intervention,
        comparator=comparator,
        outcome=outcome,
    )


def _coerce_confidence(value: object) -> float | None:
    try:
        coerced = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if coerced < 0:
        return 0.0
    if coerced > 1:
        return 1.0
    return coerced


def _trim(value: object, limit: int) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _cache_key(pmid: str, title: str, abstract: str) -> str:
    digest = hashlib.sha1(f"{title}\n{abstract}".encode("utf-8")).hexdigest()[:16]
    safe_pmid = "".join(ch if ch.isalnum() else "-" for ch in (pmid or "no-pmid"))[:40]
    return f"{safe_pmid}-{digest}"
