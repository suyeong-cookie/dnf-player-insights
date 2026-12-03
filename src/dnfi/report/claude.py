"""Claude API 호출. (system, user) → 본문 텍스트."""
from __future__ import annotations

from typing import Callable


def make_claude_llm(api_key: str, model: str, max_tokens: int = 16000, *, effort: str = "medium",
                    _client=None) -> Callable[[str, str], str]:
    """Haiku 5.5 는 생각(adaptive thinking)이 기본으로 켜져 있고 그 토큰도 max_tokens 에 들어가므로 넉넉히 둔다."""
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=300.0)

    def call(system: str, user: str) -> str:
        resp = _client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": effort},
        )
        if resp.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"응답이 끝나지 않음: {resp.stop_reason}")
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        if not text:
            raise RuntimeError("빈 응답")
        return text

    return call
