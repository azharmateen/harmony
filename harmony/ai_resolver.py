"""AI-assisted resolution: send conflict + context to LLM for suggested resolution."""

import json
import os
from dataclasses import dataclass
from typing import Optional

import httpx

from .conflict_parser import ConflictBlock
from .config import load_config


@dataclass
class AIResolution:
    """AI-generated conflict resolution."""
    resolved_lines: list[str]
    explanation: str
    confidence: float
    model: str
    error: Optional[str] = None


def _build_prompt(
    block: ConflictBlock,
    file_path: str,
    surrounding_context: str = "",
) -> str:
    """Build a prompt for the AI model to resolve the conflict."""
    parts = []
    parts.append("You are a code merge conflict resolver. Resolve the following git merge conflict.")
    parts.append("Output ONLY the resolved code, no explanations, no markers, no markdown fences.")
    parts.append("")

    file_ext = os.path.splitext(file_path)[1]
    parts.append(f"File: {os.path.basename(file_path)} ({file_ext})")
    parts.append("")

    if surrounding_context:
        parts.append("Surrounding context:")
        parts.append(surrounding_context)
        parts.append("")

    parts.append("OURS (current branch):")
    parts.append(block.ours_text)
    parts.append("")

    if block.is_three_way and block.base is not None:
        parts.append("BASE (common ancestor):")
        parts.append(block.base_text)
        parts.append("")

    parts.append("THEIRS (incoming branch):")
    parts.append(block.theirs_text)
    parts.append("")

    parts.append("Resolved code (preserve intent from both sides where possible):")

    return "\n".join(parts)


async def _call_openai(
    prompt: str, api_key: str, model: str = "gpt-4o-mini"
) -> tuple[str, str]:
    """Call OpenAI API."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 2000,
                "temperature": 0.2,
            },
        )
        data = response.json()
        if "error" in data:
            raise Exception(data["error"].get("message", str(data["error"])))
        content = data["choices"][0]["message"]["content"]
        return content, model


async def _call_anthropic(
    prompt: str, api_key: str, model: str = "claude-sonnet-4-5-20250514"
) -> tuple[str, str]:
    """Call Anthropic API."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 2000,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        data = response.json()
        if "error" in data:
            raise Exception(data["error"].get("message", str(data["error"])))
        content = data["content"][0]["text"]
        return content, model


async def _call_ollama(
    prompt: str, model: str = "llama3", base_url: str = "http://localhost:11434"
) -> tuple[str, str]:
    """Call Ollama local API."""
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(
            f"{base_url}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
            },
        )
        data = response.json()
        return data.get("response", ""), model


async def resolve_with_ai(
    block: ConflictBlock,
    file_path: str,
    surrounding_context: str = "",
    backend: Optional[str] = None,
    model: Optional[str] = None,
) -> AIResolution:
    """Resolve a conflict using AI.

    Args:
        block: The conflict block.
        file_path: Path to the file.
        surrounding_context: Lines around the conflict for context.
        backend: "openai", "anthropic", "ollama", or None (auto-detect from config/env).
        model: Specific model to use.

    Returns:
        AIResolution with resolved lines and explanation.
    """
    config = load_config()

    if not backend:
        backend = config.get("ai_backend", "openai")

    prompt = _build_prompt(block, file_path, surrounding_context)

    try:
        if backend == "openai":
            api_key = os.environ.get("OPENAI_API_KEY", config.get("openai_api_key", ""))
            if not api_key:
                return AIResolution(
                    resolved_lines=[],
                    explanation="",
                    confidence=0.0,
                    model="",
                    error="OPENAI_API_KEY not set",
                )
            content, used_model = await _call_openai(
                prompt, api_key, model or config.get("openai_model", "gpt-4o-mini")
            )

        elif backend == "anthropic":
            api_key = os.environ.get("ANTHROPIC_API_KEY", config.get("anthropic_api_key", ""))
            if not api_key:
                return AIResolution(
                    resolved_lines=[],
                    explanation="",
                    confidence=0.0,
                    model="",
                    error="ANTHROPIC_API_KEY not set",
                )
            content, used_model = await _call_anthropic(
                prompt, api_key, model or config.get("anthropic_model", "claude-sonnet-4-5-20250514")
            )

        elif backend == "ollama":
            ollama_url = config.get("ollama_url", "http://localhost:11434")
            content, used_model = await _call_ollama(
                prompt, model or config.get("ollama_model", "llama3"), ollama_url
            )

        else:
            return AIResolution(
                resolved_lines=[],
                explanation="",
                confidence=0.0,
                model="",
                error=f"Unknown backend: {backend}",
            )

        # Clean up the response
        lines = content.strip().split("\n")

        # Remove markdown code fences if present
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]

        return AIResolution(
            resolved_lines=lines,
            explanation=f"AI-resolved using {used_model}",
            confidence=0.7,
            model=used_model,
        )

    except Exception as e:
        return AIResolution(
            resolved_lines=[],
            explanation="",
            confidence=0.0,
            model="",
            error=str(e),
        )


def resolve_with_ai_sync(
    block: ConflictBlock,
    file_path: str,
    surrounding_context: str = "",
    backend: Optional[str] = None,
    model: Optional[str] = None,
) -> AIResolution:
    """Synchronous wrapper for resolve_with_ai."""
    import asyncio

    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # We're in an async context, create a new thread
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as executor:
                future = executor.submit(
                    asyncio.run,
                    resolve_with_ai(block, file_path, surrounding_context, backend, model),
                )
                return future.result(timeout=60)
        else:
            return loop.run_until_complete(
                resolve_with_ai(block, file_path, surrounding_context, backend, model)
            )
    except RuntimeError:
        return asyncio.run(
            resolve_with_ai(block, file_path, surrounding_context, backend, model)
        )
