from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import httpx
from starlette import status

from app.core.config import Settings
from app.core.errors import AppError


@dataclass(frozen=True)
class VllmGenerationResult:
    content: str
    completion_tokens: int | None = None


class InferenceClient(Protocol):
    async def generate(
        self,
        *,
        base_model: str,
        lora_name: str,
        lora_path: str,
        lora_id: str,
        artifact_version: str,
        artifact_sha256: str,
        messages: list[dict[str, str]],
    ) -> VllmGenerationResult: ...


class HttpVllmClient:
    """Call the configured vLLM OpenAI-compatible HTTP server.

    Resources come from ``VLLM_BASE_URL``, optional ``VLLM_API_KEY``, timeout,
    and generation settings.  With runtime loading enabled, the client first
    calls vLLM ``POST /v1/load_lora_adapter`` and then
    ``POST /v1/chat/completions`` using the LoRA id as the model name.

    Integration note: ``lora_path`` is currently the worker callback's saved
    adapter URI.  The GPU host must be able to resolve that value.  If workers
    continue returning an ``s3://`` URI, add a GPU-side download/materialization
    step (or a shared mounted path) before calling the load-adapter endpoint.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def generate(
        self,
        *,
        base_model: str,
        lora_name: str,
        lora_path: str,
        lora_id: str,
        artifact_version: str,
        artifact_sha256: str,
        messages: list[dict[str, str]],
    ) -> VllmGenerationResult:
        if self.settings.vllm_runtime_lora_loading:
            await self._load_lora(
                lora_name=lora_name,
                lora_path=lora_path,
                lora_id=lora_id,
                artifact_version=artifact_version,
                artifact_sha256=artifact_sha256,
                model_id=base_model,
            )
        response = await self._request(
            method="POST",
            path="/v1/chat/completions",
            json_body={
                "model": lora_name if self.settings.vllm_runtime_lora_loading else base_model,
                "messages": messages,
                "max_tokens": self.settings.generation_max_tokens,
                "temperature": self.settings.generation_temperature,
            },
        )
        try:
            payload = response.json()
            content = payload["choices"][0]["message"]["content"]
            completion_tokens = (payload.get("usage") or {}).get("completion_tokens")
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AppError(
                "VLLM_RESPONSE_INVALID",
                "vLLM returned an invalid chat completion response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc
        if not isinstance(content, str) or not content.strip():
            raise AppError(
                "VLLM_RESPONSE_INVALID",
                "vLLM returned an empty chat completion.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        return VllmGenerationResult(
            content=content,
            completion_tokens=(
                int(completion_tokens) if isinstance(completion_tokens, int) else None
            ),
        )

    async def _load_lora(
        self,
        *,
        lora_name: str,
        lora_path: str,
        lora_id: str,
        artifact_version: str,
        artifact_sha256: str,
        model_id: str,
    ) -> None:
        # Adapter Manager validates the immutable S3 prefix, materializes the
        # complete PEFT directory, and passes only its local path to vLLM.
        response = await self._request(
            method="POST",
            path="/v1/load_lora_adapter",
            json_body={
                "lora_name": lora_name,
                "lora_path": lora_path,
                "loraId": lora_id,
                "artifactVersion": artifact_version,
                "artifactSha256": artifact_sha256,
                "modelId": model_id,
            },
            allow_already_loaded=True,
        )
        _ = response

    async def _request(
        self,
        *,
        method: str,
        path: str,
        json_body: dict[str, object],
        allow_already_loaded: bool = False,
    ) -> httpx.Response:
        base_url = self.settings.vllm_base_url
        if base_url is None or not base_url.strip():
            raise AppError(
                "VLLM_NOT_CONFIGURED",
                "VLLM_BASE_URL is not configured.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        headers = {"Content-Type": "application/json"}
        if self.settings.vllm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.vllm_api_key}"
        try:
            async with httpx.AsyncClient(timeout=self.settings.vllm_timeout_seconds) as client:
                response = await client.request(
                    method,
                    f"{base_url.rstrip('/')}{path}",
                    headers=headers,
                    json=json_body,
                )
        except httpx.TimeoutException as exc:
            raise AppError(
                "VLLM_TIMEOUT",
                "vLLM did not respond before the generation timeout.",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            ) from exc
        except httpx.HTTPError as exc:
            raise AppError(
                "VLLM_UNAVAILABLE",
                "The vLLM service could not be reached.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.is_success:
            return response
        if allow_already_loaded and response.status_code == status.HTTP_400_BAD_REQUEST:
            message = response.text.lower()
            if "already" in message and "load" in message:
                return response
        raise AppError(
            "VLLM_REQUEST_FAILED",
            "vLLM rejected the inference request.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            details={"upstreamStatus": response.status_code},
        )
