"""[mail] 회사 메일 → 노션 '메일 보관함' + 견적·발주 문의면 '문의 파이프라인' + 담당자 카톡.

흐름
  1. 최근 N시간 받은 메일을 IMAP으로 '읽기만' 한다(읽음 표시·이동·삭제 안 함).
  2. 광고·자동발송(noreply 등)은 건너뛴다.
  3. 이미 처리한 메일(Message-ID)은 SeenSet으로 건너뛴다 → 매시간 돌아도 중복 없음.
  4. Claude가 분류·한 줄 요약·할 일을 정리한다(키가 없으면 키워드 규칙으로 대신).
  5. 메일 보관함에 한 줄. 견적·발주 문의면 문의 파이프라인에도 한 줄 + 카톡.
  6. 저녁 19:00 daylog.py가 이 보관함을 재료로 직원별 업무일지를 쓴다.

원본과 다른 점: 원본은 보낸 메일함도 읽어 '우리가 회신했는지'까지 연결하고, PDF·사진 도면을 AI가 같이 읽는다.
"""
import sys

from lib import kakao, llm, mailer, notion as N
from lib.env import CONFIG, log
from lib.state import SeenSet

MC = CONFIG["mail"]
DB = CONFIG["notion"]


def classify(m):
    """메일 한 통 → {"분류", "요약", "할일", "문의"}. AI가 없으면 키워드로."""
    words = m["subject"] + m["body"]
    kind = "점검" if "점검" in words else ("문의" if any(w in words for w in MC["inquiry_words"]) else "기타")
    fallback = {"분류": kind, "요약": llm.quick_summary(m["body"].split("\n", 1)[-1]), "할일": ""}
    got = llm.ask_json(
        "아래 업무 메일을 분류해. 분류는 문의/발주/점검/세금계산서/기타 중 하나. "
        "키: 분류, 요약(40자), 할일(없으면 빈칸)\n\n제목: %s\n본문:\n%s" % (m["subject"], m["body"][:4000]),
        fallback=fallback)
    got["문의"] = got.get("분류") in ("문의", "발주")  # 점검·기타는 보관함에만
    return got


def main():
    seen = SeenSet("mail_seen")
    mails = mailer.fetch_recent(MC["lookback_hours"])
    new = 0
    for m in mails:
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        if any(s in m["from"] for s in MC["skip_senders"]):
            log("  건너뜀(광고·자동발송): %s" % m["subject"][:40])
            continue
        c = classify(m)
        N.create_page(DB["mail_db"], {
            "제목": N.title(m["subject"]), "보낸사람": N.text(m["from"]), "수신일": N.date(m["date"]),
            "분류": N.select(c["분류"]), "요약": N.text(c["요약"]), "할일": N.text(c.get("할일")),
            "원본ID": N.text(m["id"]),
        })
        new += 1
        if c["문의"]:
            page = N.create_page(DB["inquiry_db"], {
                "건명": N.title(m["subject"]), "채널": N.multi(["메일"]), "이메일": N.text(m["from"]),
                "상태": N.select("신규"), "현장정보": N.text(m["body"][:1500]),
            })
            kakao.notify("📩 새 문의 메일\n%s\n→ %s" % (m["subject"][:60], c["요약"]),
                         to=CONFIG["inquiry_alert_to"], link=page.get("url") or None)
    seen.save()
    log("메일 %d통 확인, 새로 정리 %d통" % (len(mails), new))
    return 0


if __name__ == "__main__":
    sys.exit(main())
