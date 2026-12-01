"""[formcheck] 홈페이지 문의는 들어왔는데 '폼 알림 메일'이 회사 메일함에 안 오면 대표에게 카톡.

왜 만들었나 (실제 사고):
  호스팅 쪽 설정이 바뀌어 폼 알림 메일이 '말없이' 끊긴 적이 있다. 문의는 노션에 쌓이는데 아무도 몰랐다.
  대표 요청: "홈페이지 문의 알림 메일이 끊기면 카톡으로 알려줘."

방법
  노션 문의 파이프라인에서 채널='홈페이지'이고 만든 지 grace_minutes(기본 60분) 지난 문의마다,
  받은편지함에 제목 'Form submission' 메일이 있고 그 안에 고객 이메일이 들어 있는지 본다.
  없으면 카톡(문의 한 건당 한 번만). 메일은 읽기만 한다.
"""
import sys
from datetime import datetime, timedelta

from lib import kakao, mailer, notion as N
from lib.env import CONFIG, log, now_kst
from lib.state import SeenSet

FC = CONFIG["form_mail_check"]


def has_notice(vals, bodies):
    """이 문의에 해당하는 알림 메일이 있나 — 고객 이메일, 없으면 고객사 이름으로 찾는다."""
    mail = (vals.get("이메일") or "").strip().lower()
    company = (vals.get("고객사") or "").strip()
    for b in bodies:
        if mail and mail in b.lower():
            return True
        if not mail and company and company in b:
            return True
    return False


def main():
    now = now_kst()
    grace = timedelta(minutes=FC["grace_minutes"])
    since = (now - timedelta(days=FC["lookback_days"])).date().isoformat()
    pages = N.query(CONFIG["notion"]["inquiry_db"], dry_sample="inquiries.json", filter={"and": [
        {"property": "채널", "multi_select": {"contains": "홈페이지"}},
        {"timestamp": "created_time", "created_time": {"on_or_after": since}},
    ]})
    done = SeenSet("form_mail_checked", keep=500)
    todo = []
    for p in pages:
        created = datetime.fromisoformat(p["created_time"].replace("Z", "+00:00"))
        if p["id"] not in done and now - created >= grace:  # 알림 메일이 올 시간을 조금 준다
            todo.append(p)
    if not todo:
        log("폼 알림 점검: 확인할 새 홈페이지 문의 없음")
        return 0
    notices = mailer.fetch_recent(24 * (FC["lookback_days"] + 1), subject=FC["subject"],
                                  dry_sample="form_notices.json")
    bodies = [n["body"] for n in notices]
    missing = []
    for p in todo:
        vals = {k: N.get(p, k) for k in ("이메일", "고객사", "건명")}
        if not has_notice(vals, bodies):
            missing.append(vals)
        done.add(p["id"])
    done.save()
    log("폼 알림 점검: 문의 %d건 중 알림 메일 없음 %d건" % (len(todo), len(missing)))
    if missing:
        names = "\n".join("• %s" % (v.get("건명") or v.get("고객사") or "홈페이지 문의")[:40] for v in missing)
        kakao.notify("⚠️ 홈페이지 문의가 들어왔는데 알림 메일이 회사 메일로 안 왔어요 (%d건)\n%s\n"
                     "폼 알림 설정(받는 주소 구독 해제 여부)을 확인해 주세요." % (len(missing), names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
