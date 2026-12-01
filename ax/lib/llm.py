"""Claude API 호출(요약·분류). 키가 없거나 드라이런이면 규칙 기반 '간이 요약'으로 대신한다.

비용 아끼는 원칙(원본 운영 설정):
  - 단순 요약(메일·카톡)은 summary_model, 판단이 필요한 일(문의 분석·일간 업무일지)만 model.
  - 고객에게 나가는 글에 원가·마진·내부 규칙을 쓰지 않는다(SYSTEM에 못 박아 둔다).
"""
import json
import re

from . import http
from .env import CONFIG, is_dry_run, log, secret

API = "https://api.anthropic.com/v1/messages"
SYSTEM = ("너는 소방·자동소화장치 회사의 업무 비서다. 사실만 짧게 정리하고, 모르는 것은 '확인 필요'라고 쓴다. "
          "원가·마진·내부 판단 기준은 어떤 출력에도 쓰지 않는다.")


def ask(prompt, heavy=False, max_tokens=1200):
    """Claude에게 묻고 글자를 돌려준다. heavy=True면 판단용 모델."""
    if is_dry_run() or not secret("ANTHROPIC_API_KEY"):
        return None
    lc = CONFIG["llm"]
    data = http.request("POST", API, timeout=120, headers={
        "x-api-key": secret("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01"}, json_body={
        "model": lc["model"] if heavy else lc["summary_model"], "max_tokens": max_tokens,
        "system": SYSTEM, "messages": [{"role": "user", "content": prompt}]})
    return "".join(b.get("text", "") for b in data.get("content", []))


def ask_json(prompt, heavy=False, fallback=None):
    """JSON으로 답을 받는다. 실패하거나 키가 없으면 fallback."""
    out = ask(prompt + "\n\nJSON 하나만 출력해.", heavy=heavy)
    if not out:
        return fallback
    m = re.search(r"\{.*\}", out, re.S)
    try:
        return json.loads(m.group(0)) if m else fallback
    except ValueError:
        log("AI 답이 JSON이 아님 — 간이 규칙으로 대신")
        return fallback


def quick_summary(text, limit=60):
    """AI 없이 쓰는 간이 요약: 첫 의미 있는 줄을 limit자로."""
    for line in (text or "").splitlines():
        line = line.strip(" -•\t")
        if len(line) >= 6:
            return line[:limit] + ("…" if len(line) > limit else "")
    return (text or "").strip()[:limit]
