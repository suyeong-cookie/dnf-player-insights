"""리포트 생성: LLM 으로 쓰고, 숫자·표현을 검증하고, 틀리면 한 번 다시 쓰게 한다."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from dnfi.report.verify import verify_report

PROMPT = Path(__file__).with_name("prompt.md")


@dataclass
class Report:
    date: str
    markdown: str
    verified: bool
    problems: list[str] = field(default_factory=list)
    model: str | None = None
    skipped: bool = False


def _user_message(payload: dict) -> str:
    body = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True)
    return f"오늘의 집계 묶음이다. 이 값만으로 리포트를 써라.\n\n```json\n{body}\n```"


def _retry_message(payload: dict, draft: str, problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems)
    return (f"{_user_message(payload)}\n\n아래는 앞서 쓴 초안이다. 검증에서 다음 문제가 나왔다.\n{listed}\n\n"
            f"문제가 된 숫자는 입력에 있는 값으로 바꾸거나 빼고, 금지 표현은 고쳐서 리포트 전체를 다시 써라.\n\n"
            f"--- 초안 ---\n{draft}")


def generate_report(payload: dict, llm: Callable[[str, str], str] | None, *, model: str, date: str) -> Report:
    if llm is None:
        return Report(date=date, markdown="", verified=False, problems=["Claude 키가 없어 건너뜀"], skipped=True)
    system = PROMPT.read_text(encoding="utf-8")
    try:
        text = llm(system, _user_message(payload))
    except Exception as e:  # 오류 내용에는 요청 정보가 섞일 수 있어 종류 이름만 남긴다
        return Report(date=date, markdown="", verified=False, problems=[f"생성 실패: {type(e).__name__}"],
                      skipped=True)
    problems = verify_report(text, payload)
    if problems:
        try:
            second = llm(system, _retry_message(payload, text, problems))
        except Exception as e:
            problems = problems + [f"다시 쓰기 실패: {type(e).__name__}"]
        else:
            text, problems = second, verify_report(second, payload)
    return Report(date=date, markdown=text, verified=not problems, problems=problems, model=model)
