"""Local-only vLLM-compatible HTTP fake for end-to-end smoke testing."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

app = FastAPI(title="local-fake-vllm")
loaded_adapters: list[dict[str, Any]] = []
chat_requests: list[dict[str, Any]] = []


@app.post("/v1/load_lora_adapter")
async def load_lora_adapter(payload: dict[str, Any]) -> dict[str, str]:
    loaded_adapters.append(payload)
    return {"status": "success"}


@app.post("/v1/chat/completions")
async def chat_completions(payload: dict[str, Any]) -> dict[str, object]:
    chat_requests.append(payload)
    return {
        "id": "local-chat-completion",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "Local vLLM fake generated this LoRA-styled reply.",
                },
                "finish_reason": "stop",
            },
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 9, "total_tokens": 21},
    }


@app.get("/__test__/state")
async def get_local_vllm_state() -> dict[str, object]:
    return {
        "loadedAdapters": list(loaded_adapters),
        "chatRequests": list(chat_requests),
    }
