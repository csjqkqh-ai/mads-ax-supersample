"""회사 메일 읽기(IMAP)·보내기(SMTP).

메일은 '읽기만' 한다: 읽음 표시·이동·삭제를 하지 않는다(BODY.PEEK). 직원이 보는 메일함은 그대로.

IMAP 재시도 규칙(실제 운영에서 배운 것):
  - GitHub 실행 서버 ↔ 메일 서버가 가끔 잠깐 끊긴다 → 20초 쉬고 한 번 더.
  - 그래도 안 되면 MailServerBusy: run.py는 이걸 '실패'가 아니라 '다음 실행 때 다시'로 처리한다.
    다음 실행이 최근 N시간 메일을 다시 읽으므로 빠지는 메일은 없다.
  - 3번 연속이면 일시적인 게 아니므로 대표에게 카톡하고 진짜 실패로 남긴다.
"""
import email
import imaplib
import os
import smtplib
import time
from datetime import timedelta
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime

from .env import CONFIG, is_dry_run, log, now_kst, sample, secret
from .state import STATE_DIR

IMAP_RETRY_WAIT = 20
IMAP_ALERT_STREAK = 3
STREAK_FILE = os.path.join(STATE_DIR, "imap_fail_streak.txt")


class MailServerBusy(Exception):
    """메일 서버가 잠시 응답 없음 — 실패로 치지 않고 다음 실행 때 다시."""


def _bump_streak():
    try:
        with open(STREAK_FILE, encoding="utf-8") as f:
            n = int(f.read().strip() or 0) + 1
    except (OSError, ValueError):
        n = 1
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(STREAK_FILE, "w", encoding="utf-8") as f:
        f.write(str(n))
    return n


def imap_open(timeout=60):
    mc = CONFIG["mail"]
    last = None
    for i in range(2):
        try:
            box = imaplib.IMAP4_SSL(mc["imap_host"], mc["imap_port"], timeout=timeout)
            if os.path.exists(STREAK_FILE):
                os.remove(STREAK_FILE)
            return box
        except (TimeoutError, OSError) as e:
            last = e
            if i == 0:
                log("메일 서버 접속 시간 초과 — %d초 뒤 다시 시도" % IMAP_RETRY_WAIT)
                time.sleep(IMAP_RETRY_WAIT)
    streak = _bump_streak()
    if streak >= IMAP_ALERT_STREAK:
        if streak == IMAP_ALERT_STREAK:  # 딱 한 번만 알린다(매시간 같은 카톡 방지)
            from . import kakao
            kakao.notify("⚠️ 회사 메일 서버 접속이 %d번 연속 안 돼요. 메일·세금계산서 수집이 멈췄습니다. "
                         "메일 계정·앱 비밀번호를 확인해 주세요." % streak)
        raise last
    raise MailServerBusy("메일 서버 응답 없음(%d번째 연속): %s" % (streak, last))


def _text(msg):
    part = msg.get_body(preferencelist=("plain", "html"))
    try:
        return part.get_content() if part else ""
    except Exception:
        return ""


def fetch_recent(hours, folder="INBOX", subject=None, sender=None, dry_sample="inbox.json"):
    """최근 hours시간 메일 목록 → [{"id","from","subject","date","body","attachments"}].
    드라이런이면 ax/samples/ 의 가짜 메일을 같은 모양으로 돌려준다."""
    if is_dry_run():
        rows = sample(dry_sample)
        if subject:
            rows = [r for r in rows if subject in r["subject"]]
        if sender:
            rows = [r for r in rows if sender in r["from"]]
        return rows
    user, pw = secret("MAIL_USER", required=True), secret("MAIL_APP_PASSWORD", required=True)
    box = imap_open()
    box.login(user, "".join(pw.split()))  # 앱 비밀번호에 섞인 띄어쓰기 제거
    try:
        box.select(folder, readonly=True)
        crit = ["SINCE", (now_kst() - timedelta(hours=hours)).strftime("%d-%b-%Y")]
        if subject:
            crit += ["SUBJECT", '"%s"' % subject]
        if sender:
            crit += ["FROM", '"%s"' % sender]
        _, data = box.search(None, *crit)
        out = []
        for mid in data[0].split()[-300:]:
            _, parts = box.fetch(mid, "(BODY.PEEK[])")  # PEEK: 읽음 표시를 남기지 않는다
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            if not raw:
                continue
            msg = email.message_from_bytes(raw, policy=policy.default)
            try:
                when = parsedate_to_datetime(msg["Date"]).isoformat()
            except (TypeError, ValueError):
                when = None
            out.append({
                "id": (msg["Message-ID"] or mid.decode()).strip(),
                "from": parseaddr(msg["From"] or "")[1].lower(),
                "subject": str(msg["Subject"] or ""),
                "date": when,
                "body": _text(msg),
                "attachments": [(a.get_filename(), a.get_content()) for a in msg.iter_attachments()],
            })
        return out
    finally:
        try:
            box.logout()
        except Exception:
            pass


def send(to, subject, body):
    """회사 메일 계정으로 보낸다. 드라이런이면 출력만."""
    if is_dry_run():
        log("  [DRY] 메일 → %s | %s" % (to, subject))
        return
    user = secret("MAIL_USER", required=True)
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, to, subject
    msg.set_content(body)
    mc = CONFIG["mail"]
    with smtplib.SMTP_SSL(mc["smtp_host"], mc["smtp_port"], timeout=60) as s:
        s.login(user, "".join(secret("MAIL_APP_PASSWORD", required=True).split()))
        s.send_message(msg)
