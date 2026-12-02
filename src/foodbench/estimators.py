"""Estimators: a model at a provider, optionally with grounding tools or web search.

They are listed in estimators.toml. Every estimator gets the same instructions and returns the same
JSON, so the only differences between two rows of the report are the ones named in the config."""

from __future__ import annotations

import base64
import json
import os
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foodbench import tools as tool_registry
from foodbench.dataset import Meal

MAX_ROUNDS = 10
MAX_OUTPUT_TOKENS = 4000
PROVIDERS = ("anthropic", "openai", "openrouter")
KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "openrouter": "OPENROUTER_API_KEY"}

INSTRUCTIONS = """You estimate the nutrients of a meal for a person with type 1 diabetes who doses \
insulin by it: the carbohydrates for the meal dose, fat and protein for a later surcharge. You get photos \
of the meal, a short description, or both; descriptions are often in German.

Estimate, in grams, the available carbohydrates (total carbohydrates minus fiber), the fat and the \
protein of everything that is eaten. Split the meal into its components, estimate each component's amount \
and its nutrients, and add them up. Give your best single estimate and an honest range for the \
carbohydrates.

Answer with one JSON object and nothing else:
{"items": [{"name": "...", "amount": "...", "carbs_g": 0, "fat_g": 0, "protein_g": 0}], \
"carbs_g": 0, "carbs_low_g": 0, "carbs_high_g": 0, "fat_g": 0, "protein_g": 0}"""


class EstimateError(RuntimeError):
    pass


@dataclass
class Estimator:
    name: str
    provider: str
    model: str
    tools: list[str] = field(default_factory=list)
    web_search: bool = False
    # USD per million tokens, for the cost column where the provider reports no cost.
    price_input: float | None = None
    price_output: float | None = None

    def estimate(self, meal: Meal, mode: str) -> dict[str, Any]:
        """One estimate: {carbs_g, carbs_low_g, carbs_high_g, fat_g, protein_g, items, usage, tool_calls, seconds}."""
        text, images = prompt(meal, mode)
        started = time.monotonic()
        call = {"anthropic": _anthropic, "openai": _openai, "openrouter": _openrouter}[self.provider]
        answer = call(self, text, images)
        data = answer["data"]
        carbs = data.get("carbs_g")
        if isinstance(carbs, bool) or not isinstance(carbs, (int, float)):
            raise EstimateError(f"answer without carbs_g: {json.dumps(data)[:300]}")
        usage = answer["usage"]
        if usage.get("cost_usd") is None and self.price_input is not None and self.price_output is not None:
            usage["cost_usd"] = (
                usage["input_tokens"] * self.price_input + usage["output_tokens"] * self.price_output
            ) / 1_000_000
        return {
            "carbs_g": float(carbs),
            "carbs_low_g": _float(data.get("carbs_low_g")),
            "carbs_high_g": _float(data.get("carbs_high_g")),
            "fat_g": _float(data.get("fat_g")),
            "protein_g": _float(data.get("protein_g")),
            "items": data.get("items") if isinstance(data.get("items"), list) else [],
            "usage": usage,
            "tool_calls": answer["tool_calls"],
            "seconds": round(time.monotonic() - started, 1),
        }


def _float(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def load(path: Path) -> list[Estimator]:
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    result, names = [], set()
    for entry in raw.get("estimator") or []:
        estimator = Estimator(
            name=str(entry["name"]),
            provider=str(entry["provider"]),
            model=str(entry["model"]),
            tools=[str(name) for name in entry.get("tools") or []],
            web_search=bool(entry.get("web_search", False)),
            price_input=entry.get("price_input"),
            price_output=entry.get("price_output"),
        )
        if estimator.provider not in PROVIDERS:
            raise ValueError(f"{estimator.name}: provider must be one of {', '.join(PROVIDERS)}")
        if estimator.name in names:
            raise ValueError(f"estimator name {estimator.name!r} is used twice")
        tool_registry.get(estimator.tools)
        names.add(estimator.name)
        result.append(estimator)
    return result


def prompt(meal: Meal, mode: str) -> tuple[str, list[str]]:
    """The user message for a mode: its text and base64 JPEGs."""
    images = [base64.b64encode(path.read_bytes()).decode() for path in meal.photos] if "photo" in mode else []
    if mode == "photo":
        text = "Estimate the nutrients of the meal in the photos."
    elif mode == "photo_text":
        text = f"Estimate the nutrients of the meal in the photos. The person wrote:\n{meal.text}"
    else:
        text = f"Estimate the nutrients of this meal. The person wrote:\n{meal.text}"
    return text, images


def parse_json(text: str) -> dict:
    """The JSON object of an answer, also when the model wrapped it in a code fence or prose."""
    text = (text or "").strip()
    for candidate in (text, text[text.find("{") : text.rfind("}") + 1]):
        try:
            value = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise EstimateError(f"answer is not a JSON object: {text[:300]}")


def _key(provider: str) -> str:
    key = os.environ.get(KEYS[provider])
    if not key:
        raise EstimateError(f"{KEYS[provider]} is not set")
    return key


def _field(item: Any, name: str, default: Any = None) -> Any:
    return item.get(name, default) if isinstance(item, dict) else getattr(item, name, default)


def _run_tool(tools: dict[str, tool_registry.Tool], name: str, raw_args: Any) -> tuple[dict, str]:
    args = raw_args if isinstance(raw_args, dict) else json.loads(raw_args or "{}")
    tool = tools.get(name)
    return args, tool.run(args) if tool else json.dumps({"error": f"unknown tool {name}"})


def _anthropic(estimator: Estimator, text: str, images: list[str]) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=_key("anthropic"), max_retries=3)
    tools = {tool.name: tool for tool in tool_registry.get(estimator.tools)}
    tool_specs: list[dict[str, Any]] = [
        {"name": tool.name, "description": tool.description, "input_schema": tool.parameters} for tool in tools.values()
    ]
    if estimator.web_search:
        tool_specs.append({"type": "web_search_20260209", "name": "web_search", "max_uses": 5})
    content: list[dict[str, Any]] = [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image}} for image in images
    ]
    conversation: list[dict[str, Any]] = [{"role": "user", "content": [*content, {"type": "text", "text": text}]}]
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": None}
    calls = []
    for _ in range(MAX_ROUNDS):
        params: dict[str, Any] = {
            "model": estimator.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "system": INSTRUCTIONS,
            "messages": conversation,
        }
        if tool_specs:
            params["tools"] = tool_specs
        response = client.messages.create(**params)
        usage["input_tokens"] += response.usage.input_tokens
        usage["output_tokens"] += response.usage.output_tokens
        for block in response.content:
            if block.type == "server_tool_use":
                calls.append({"name": block.name, "args": block.input})
        if response.stop_reason == "pause_turn":
            conversation.append({"role": "assistant", "content": response.content})
            continue
        if response.stop_reason != "tool_use":
            break
        conversation.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type == "tool_use":
                args, output = _run_tool(tools, block.name, block.input)
                calls.append({"name": block.name, "args": args})
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})
        conversation.append({"role": "user", "content": results})
    else:
        raise EstimateError("too many tool rounds")
    answer = "".join(block.text for block in response.content if block.type == "text")
    return {"data": parse_json(answer), "usage": usage, "tool_calls": calls}


def _openai(estimator: Estimator, text: str, images: list[str]) -> dict:
    import openai

    client = openai.OpenAI(api_key=_key("openai"), max_retries=3)
    tools = {tool.name: tool for tool in tool_registry.get(estimator.tools)}
    tool_specs: list[dict[str, Any]] = [
        {"type": "function", "name": t.name, "description": t.description, "parameters": t.parameters, "strict": False}
        for t in tools.values()
    ]
    if estimator.web_search:
        tool_specs.append({"type": "web_search"})
    current: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": [{"type": "input_image", "image_url": "data:image/jpeg;base64," + image} for image in images]
            + [{"type": "input_text", "text": text}],
        }
    ]
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": None}
    calls, previous = [], None
    for _ in range(MAX_ROUNDS):
        params: dict[str, Any] = {
            "model": estimator.model,
            "instructions": INSTRUCTIONS,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "input": current,
        }
        if tool_specs:
            params["tools"] = tool_specs
        if previous:
            params["previous_response_id"] = previous
        response = client.responses.create(**params)
        usage["input_tokens"] += int(_field(response.usage, "input_tokens", 0) or 0)
        usage["output_tokens"] += int(_field(response.usage, "output_tokens", 0) or 0)
        pending = [item for item in response.output if item.type == "function_call"]
        calls += [{"name": "web_search", "args": {}} for item in response.output if item.type == "web_search_call"]
        if not pending:
            break
        current = []
        for item in pending:
            args, output = _run_tool(tools, item.name, item.arguments)
            calls.append({"name": item.name, "args": args})
            current.append({"type": "function_call_output", "call_id": item.call_id, "output": output})
        previous = response.id
    else:
        raise EstimateError("too many tool rounds")
    return {"data": parse_json(response.output_text), "usage": usage, "tool_calls": calls}


def _openrouter(estimator: Estimator, text: str, images: list[str]) -> dict:
    import openai

    client = openai.OpenAI(api_key=_key("openrouter"), base_url="https://openrouter.ai/api/v1", max_retries=3)
    tools = {tool.name: tool for tool in tool_registry.get(estimator.tools)}
    tool_specs = [
        {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
        for t in tools.values()
    ]
    content: list[dict[str, Any]] = [{"type": "text", "text": text}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image}} for image in images
    ]
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": INSTRUCTIONS},
        {"role": "user", "content": content},
    ]
    model = estimator.model + (":online" if estimator.web_search else "")
    usage: dict[str, Any] = {"input_tokens": 0, "output_tokens": 0, "cost_usd": None}
    calls = []
    for _ in range(MAX_ROUNDS):
        params: dict[str, Any] = {
            "model": model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "messages": messages,
            "extra_body": {"usage": {"include": True}},
        }
        if tool_specs:
            params["tools"] = tool_specs
        response = client.chat.completions.create(**params)
        if not response.choices:
            raise EstimateError("OpenRouter returned no answer")
        usage["input_tokens"] += int(_field(response.usage, "prompt_tokens", 0) or 0)
        usage["output_tokens"] += int(_field(response.usage, "completion_tokens", 0) or 0)
        cost = _field(response.usage, "cost")
        if isinstance(cost, (int, float)):
            usage["cost_usd"] = (usage["cost_usd"] or 0) + float(cost)
        message = response.choices[0].message
        if not message.tool_calls:
            break
        messages.append(message.model_dump(exclude_none=True))
        for call in message.tool_calls:
            function = _field(call, "function")
            args, output = _run_tool(tools, _field(function, "name"), _field(function, "arguments"))
            calls.append({"name": _field(function, "name"), "args": args})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": output})
    else:
        raise EstimateError("too many tool rounds")
    return {"data": parse_json(message.content or ""), "usage": usage, "tool_calls": calls}
