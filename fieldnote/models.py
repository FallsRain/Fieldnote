"""OpenAI-compatible Chat Completions for research, screening and writing."""

import math
import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import requests

DEEPSEEK = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
PRICES = {"deepseek-flash": (2, 8), "deepseek-v4-pro": (9, 27)}
PHASES = {"research": "调研", "screen": "初筛", "write": "写作"}


def capacity(funds, rate, cap):
    """Token allowance in a planning step, including free or unpriced calls."""
    if funds < 0:
        return 0
    return cap if funds >= cap * rate else int(funds / rate)


def spend(state):
    unknown = sum(c.get("unpriced", False) for c in state.get("calls", []))
    amount = f"¥{state.get('cost', 0):.4f}"
    return f"{amount}（另有 {unknown} 次未计价）" if unknown else amount


def endpoint(url):
    url = url.strip().rstrip("/").removesuffix("/chat/completions").rstrip("/")
    parts = urlsplit(url)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.query
        or parts.fragment
    ):
        raise ValueError("base_url 需要 HTTP(S) 服务地址，不含账号、密钥或查询参数。")
    return url


@dataclass
class Model:
    model: str = DEFAULT_MODEL
    base_url: str = DEEPSEEK
    api_key: str | None = field(default=None, repr=False)
    price: tuple[float, float] | None = None

    def __post_init__(self):
        self.base_url = endpoint(self.base_url)
        self.model = self.model.strip()
        if not self.model:
            raise ValueError("请指定模型名。")
        if self.price is None and self.deepseek:
            self.price = PRICES.get(self.model)

    @property
    def deepseek(self):
        return self.base_url in (DEEPSEEK, DEEPSEEK + "/v1")

    @property
    def rates(self):
        return self.price or (0, 0)

    def chat(self, state, phase, messages, limit, *, tools=None, as_json=False, stage=None):
        payload = dict(model=self.model, messages=messages, max_tokens=limit)
        if self.deepseek:
            payload["thinking"] = {"type": "disabled"}
        if tools:
            payload["tools"] = tools
        if as_json:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": "Bearer " + self.api_key} if self.api_key else {}
        response = requests.post(
            self.base_url + "/chat/completions",
            json=payload,
            headers=headers,
            timeout=(10, 300),
            allow_redirects=False,
        )
        response.raise_for_status()
        if response.is_redirect is True:
            raise ValueError("模型服务返回重定向，请将 base_url 设为最终地址。")
        result = response.json()
        usage = result.get("usage") or {}
        call = dict(model=self.model, phase=phase, usage=usage)
        if stage:
            call["stage"] = stage
        if self.price is None:
            call["unpriced"] = True
        elif self.price != (0, 0):
            if not all(isinstance(usage.get(k), int) for k in ("prompt_tokens", "completion_tokens")):
                raise ValueError("模型服务未返回完整 usage，无法按单价估算费用，已停止后续调用。")
            pin, pout = self.price
            state["cost"] += (pin * usage["prompt_tokens"] + pout * usage["completion_tokens"]) / 1e6
        state["calls"].append(call)
        return result["choices"][0]


def configured_models(args, key=None):
    """A stage can inherit a key only from the same endpoint, and prices from the same model."""

    def option(name):
        return getattr(args, name, None) or os.getenv("FIELDNOTE_" + name.upper())

    def secret_for(prefix, url):
        # A command-line endpoint override must not forward a key bound to another URL.
        bound = os.getenv("FIELDNOTE_" + prefix.upper() + "BASE_URL")
        if bound and endpoint(bound) != url:
            return getattr(args, prefix + "api_key", None)
        return option(prefix + "api_key")

    def price(name):
        raw = option(name)
        if not raw:
            return None
        try:
            pin, pout = map(float, raw.split(","))
            if all(math.isfinite(p) and p >= 0 for p in (pin, pout)):
                return pin, pout
        except ValueError:
            pass
        raise ValueError(
            f"--{name.replace('_', '-')} 需要每百万 token 的输入,输出单价（元），例如 2,8。"
        )

    base = endpoint(option("base_url") or DEEPSEEK)
    name = option("model") or DEFAULT_MODEL
    rates = price("price")
    models = {}
    for phase in PHASES:
        url = endpoint(option(phase + "_base_url") or base)
        model = option(phase + "_model") or name
        secret = secret_for(phase + "_", url)
        costs = price(phase + "_price")
        if url == base:
            secret = secret or secret_for("", url)
            if model == name and costs is None:
                costs = rates
        client = Model(model, url, secret, costs)
        if client.deepseek and not client.api_key:
            client.api_key = key or os.getenv("DEEPSEEK_API_KEY")
        models[phase] = client
    return models
