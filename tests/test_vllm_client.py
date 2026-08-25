from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

import app.services.vllm_client as vllm_module
from app.core.config import Settings
from app.core.errors import AppError
from app.services.vllm_client import HttpVllmClient


class FakeAsyncClient:
    responses: list[httpx.Response | Exception] = []
    requests: list[dict[str, Any]] = []

    def __init__(self, *, timeout: float) -> None:
        self.timeout = timeout

    async def __aenter__(self) -> FakeAsyncClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, object],
    ) -> httpx.Response:
        self.requests.append(
            {"method": method, "url": url, "headers": headers, "json": json},
        )
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture(autouse=True)
def reset_fake_client(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeAsyncClient.responses = []
    FakeAsyncClient.requests = []
    monkeypatch.setattr(vllm_module.httpx, "AsyncClient", FakeAsyncClient)


def test_vllm_client_loads_lora_then_generates() -> None:
    FakeAsyncClient.responses = [
        httpx.Response(200, json={"status": "success"}),
        httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "Generated locally."}}],
                "usage": {"completion_tokens": 4},
            },
        ),
    ]
    client = HttpVllmClient(
        Settings(
            vllm_base_url="http://127.0.0.1:18081/",
            vllm_api_key="local-key",
            generation_max_tokens=321,
            generation_temperature=0.2,
        ),
    )

    result = asyncio.run(
        client.generate(
            base_model="base-model",
            lora_name="lora-00000000-0000-4000-8000-000000000003-aaaaaaaaaaaa",
            lora_path=(
                "s3://bucket/adapters/00000000-0000-4000-8000-000000000002/"
                "00000000-0000-4000-8000-000000000001/v1/"
            ),
            lora_id="00000000-0000-4000-8000-000000000003",
            artifact_version="v1",
            artifact_sha256="a" * 64,
            messages=[{"role": "user", "content": "Hello"}],
        ),
    )

    assert result.content == "Generated locally."
    assert result.completion_tokens == 4
    assert FakeAsyncClient.requests == [
        {
            "method": "POST",
            "url": "http://127.0.0.1:18081/v1/load_lora_adapter",
            "headers": {
                "Content-Type": "application/json",
                "Authorization": "Bearer local-key",
            },
            "json": {
                "lora_name": "lora-00000000-0000-4000-8000-000000000003-aaaaaaaaaaaa",
                "lora_path": (
                    "s3://bucket/adapters/00000000-0000-4000-8000-000000000002/"
                    "00000000-0000-4000-8000-000000000001/v1/"
                ),
                "loraId": "00000000-0000-4000-8000-000000000003",
                "artifactVersion": "v1",
                "artifactSha256": "a" * 64,
                "modelId": "base-model",
            },
        },
        {
            "method": "POST",
            "url": "http://127.0.0.1:18081/v1/chat/completions",
            "headers": {
                "Content-Type": "application/json",
                "Authorization": "Bearer local-key",
            },
            "json": {
                "model": "lora-00000000-0000-4000-8000-000000000003-aaaaaaaaaaaa",
                "messages": [{"role": "user", "content": "Hello"}],
                "max_tokens": 321,
                "temperature": 0.2,
            },
        },
    ]


def test_vllm_client_accepts_already_loaded_adapter() -> None:
    FakeAsyncClient.responses = [
        httpx.Response(400, text="LoRA adapter is already loaded"),
        httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Still generated."}}]},
        ),
    ]
    client = HttpVllmClient(Settings(vllm_base_url="http://vllm.local"))

    result = asyncio.run(
        client.generate(
            base_model="base-model",
            lora_name="lora-id",
            lora_path="/adapters/lora-id",
            lora_id="00000000-0000-4000-8000-000000000003",
            artifact_version="v1",
            artifact_sha256="a" * 64,
            messages=[{"role": "user", "content": "Hello"}],
        ),
    )

    assert result.content == "Still generated."
    assert len(FakeAsyncClient.requests) == 2


def test_vllm_client_maps_timeout_to_stable_error() -> None:
    FakeAsyncClient.responses = [httpx.ReadTimeout("simulated timeout")]
    client = HttpVllmClient(Settings(vllm_base_url="http://vllm.local"))

    with pytest.raises(AppError) as error:
        asyncio.run(
            client.generate(
                base_model="base-model",
                lora_name="lora-id",
                lora_path="/adapters/lora-id",
                lora_id="00000000-0000-4000-8000-000000000003",
                artifact_version="v1",
                artifact_sha256="a" * 64,
                messages=[{"role": "user", "content": "Hello"}],
            ),
        )

    assert error.value.code == "VLLM_TIMEOUT"
    assert error.value.status_code == 504
