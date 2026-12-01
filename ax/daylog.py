"""[daylog] 평일 19:00 — 오늘의 메일·카톡·통화 요약을 모아 '사람별' 일간 업무일지를 쓴다.

재료: 노션 메일 보관함 · 카톡 대화 보관함 · 통화녹음 보관함 (오늘 날짜, 아직 업무일지에 안 쓴 것)
작성: Claude가 같은 현장·같은 건끼리 묶어 '건명·거래처·내용·유형·상태'로 정리
      → 업무일지 DB에 새 줄(AI 자동작성 표시) → 그 사람 카톡으로 "오늘 N건 작성됨, 확인해 주세요"

핵심 아이디어: 직원은 일지를 '쓰는' 사람이 아니라 '고치는' 사람이 된다.
"""
import sys
from collections import defaultdict

from lib import kakao, llm, notion as N
from lib.env import CONFIG, is_dry_run, log, sample, today_kst

DB = CONFIG["notion"]
SOURCES = [("메일", "mail_db"), ("카톡", "kakao_db"), ("통화", "call_db")]


def collect(day):
    """오늘 재료를 사람별로. 드라이런이면 샘플."""
    if is_dry_run():
        rows = sample("daylog_sources.json")
    else:
        rows = []
        for kind, key in SOURCES:
            if key not in DB:
                continue
            for p in N.query(DB[key], filter={"and": [
                {"property": "날짜", "date": {"equals": day.isoformat()}},
                {"property": "일간활동기록", "relation": {"is_empty": True}},
            ]}):
                rows.append({"kind": kind, "staff": N.get(p, "담당직원"), "summary": N.get(p, "요약"),
                             "type": N.get(p, "분류")})
    by = defaultdict(list)
    for r in rows:
        by[r["staff"]].append(r)
    return by


def write(staff, items, day):
    """AI가 있으면 같은 건끼리 묶고, 없으면 재료 한 줄 = 일지 한 줄."""
    fallback = {"entries": [{"건명": r["summary"][:40], "유형": r.get("type") or "기타",
                             "내용": "[%s] %s" % (r["kind"], r["summary"]), "상태": "진행"} for r in items]}
    got = llm.ask_json(
        "%s의 %s 업무 재료다. 같은 현장·같은 건끼리 묶어 업무일지 항목으로. "
        "키: entries=[{건명, 유형, 내용, 상태}]\n\n%s" % (
            staff, day, "\n".join("- [%s] %s" % (r["kind"], r["summary"]) for r in items)),
        heavy=True, fallback=fallback)
    entries = got.get("entries") or fallback["entries"]
    for e in entries:
        N.create_page(DB["daylog_db"], {
            "건명": N.title(e["건명"]), "날짜": N.date(day.isoformat()), "담당": N.select(staff),
            "유형": N.select(e.get("유형")), "내용": N.text(e.get("내용")), "상태": N.select(e.get("상태")),
            "AI 자동작성": N.checkbox(True),
        })
    return entries


def main():
    day = today_kst()
    by = collect(day)
    for staff in CONFIG["daylog"]["staff"]:
        items = by.get(staff) or []
        if not items:
            log("%s: 오늘 재료 없음" % staff)
            continue
        entries = write(staff, items, day)
        kakao.notify("📝 %s 오늘 업무일지 %d건 작성됨. 틀린 곳만 고쳐 주세요.\n%s" % (
            staff, len(entries), "\n".join("• " + e["건명"] for e in entries[:6])), to=[staff])
        log("%s: 재료 %d개 → 일지 %d건" % (staff, len(items), len(entries)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
