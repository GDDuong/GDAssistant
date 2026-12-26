"""Gemini adapter for Code Mode's streaming tool protocol."""

from __future__ import annotations

import json
from typing import Any, Iterator


class GeminiProvider:
    name = "gemini"

    def __init__(self, client: Any, model: str) -> None:
        self.client = client
        self.model = model

    def stream(
        self,
        history: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        system_instruction: str,
        stop_event=None,
    ) -> Iterator[dict[str, Any]]:
        from google.genai import errors, types

        contents = []
        previous_tool = False
        for message in history:
            role = message.get("role")
            if role == "tool":
                try:
                    payload = json.loads(message.get("content", "{}"))
                except (TypeError, ValueError):
                    payload = message.get("content", "")
                part = types.Part(function_response=types.FunctionResponse(
                    id=message.get("tool_call_id"), name=message.get("name") or "tool",
                    response=payload if isinstance(payload, dict) else {"result": payload},
                ))
                if previous_tool:
                    contents[-1].parts.append(part)
                else:
                    contents.append(types.Content(role="user", parts=[part]))
                previous_tool = True
                continue

            previous_tool = False
            original = (message.get("provider_content") or {}).get(self.name)
            if role == "assistant" and original:
                parts = [types.Part.model_validate(part) for part in original]
            else:
                # Plain chat seeds and older checkpoints have no ordered part list.
                parts = [types.Part(text=str(message["content"]))] if message.get("content") else []
                parts.extend(message.get("extra_parts") or [])
                for call in message.get("tool_calls") or []:
                    if call.get("provider_part") is not None:
                        parts.append(types.Part.model_validate(call["provider_part"]))
                    else:
                        parts.append(types.Part(function_call=types.FunctionCall(
                            id=call.get("id"), name=call["name"], args=call.get("arguments") or {},
                        )))
            if parts:
                contents.append(types.Content(role="model" if role == "assistant" else "user", parts=parts))

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=[types.Tool(function_declarations=tools)] if tools else [],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
        )
        request = dict(model=self.model, contents=contents, config=config)
        originals = []

        def responses():
            try:
                yield from self.client.models.generate_content_stream(**request)
            except errors.APIError:
                # A rejected request must surface unchanged, including signature errors.
                raise
            except Exception:
                if stop_event is not None and stop_event.is_set():
                    return
                if originals:
                    raise
                yield self.client.models.generate_content(**request)

        for chunk in responses():
            if stop_event is not None and stop_event.is_set():
                return
            candidates = chunk.candidates or []
            content = candidates[0].content if candidates else None
            for part in (content.parts if content else None) or []:
                # SDK JSON mode round-trips binary signatures, including parts
                # without a visible text delta or function call.
                originals.append(part.model_dump(mode="json", exclude_unset=True))
                if part.text and not part.thought:
                    yield {"type": "text", "text": part.text}
                call = part.function_call
                if call is not None:
                    yield {
                        "type": "tool_call", "id": call.id, "name": call.name,
                        "arguments": dict(call.args or {}),
                    }
        if originals:
            yield {"type": "provider_content", "content": {self.name: originals}}
