"""여러 자동화 작업을 한 번에 실행한다. 하나가 실패해도 나머지는 계속한다.

    python ax/run.py --dry-run                 # 비밀값 없이 전체 시연(가짜 자료, 아무것도 안 씀)
    python ax/run.py mail --dry-run            # 메일 정리만 시연
    python ax/run.py mail formcheck taxmail    # 실제 실행(GitHub Actions가 매시간 이렇게 부른다)
    python ax/run.py --list                    # 작업 목록

필요한 비밀값이 없는 작업은 '건너뜀'으로 끝난다 → 하나씩 연결해 가며 켜면 된다.
원본 시스템에는 이런 작업이 80개 넘게 있다. 여기에는 뼈대를 보여 주는 6개만 남겼다.
"""
import importlib
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TASKS = {
    # 이름: (모듈, 필요한 비밀값, 설명)
    "mail": ("mail_intake", ["NOTION_TOKEN", "MAIL_USER", "MAIL_APP_PASSWORD"],
             "회사 메일 → 메일 보관함, 문의는 파이프라인 + 카톡"),
    "formcheck": ("form_mail_check", ["NOTION_TOKEN", "MAIL_USER", "MAIL_APP_PASSWORD"],
                  "홈페이지 문의 알림 메일이 끊기면 대표 카톡"),
    "bids": ("g2b_watch", ["NOTION_TOKEN", "G2B_SERVICE_KEY"],
             "나라장터 입찰공고 키워드 감시"),
    "taxmail": ("tax_mail", ["NOTION_TOKEN", "MAIL_USER", "MAIL_APP_PASSWORD", "HOMETAX_MAIL_PW"],
                "세금계산서 메일 → 거래 장부"),
    "kakao": ("kakao_intake", ["NOTION_TOKEN"],
              "카톡 대화 내보내기 → 날짜별 요약"),
    "daylog": ("daylog", ["NOTION_TOKEN"],
               "19:00 사람별 일간 업무일지"),
}


def main(names, dry):
    from lib import kakao
    from lib.env import LOG_LINES, log, secret
    from lib.mailer import MailServerBusy

    if dry:
        log("🧪 드라이런: 가짜 자료(ax/samples/)로 돌리고, 메일·카톡·노션에는 아무것도 쓰지 않습니다.")
    try:  # 지난 실행에서 카카오 서버 문제로 못 보낸 카톡부터 다시
        n = kakao.retry_pending()
        if n:
            log("지난번에 못 보낸 카톡 %d건 재발송" % n)
    except Exception as e:
        log("카톡 재발송 확인 실패(무시):", e)

    failed = []
    for name in names:
        module, needs, _ = TASKS[name]
        missing = [k for k in needs if not secret(k)]
        if missing and not dry:
            log("⏭  %s 건너뜀 (비밀값 없음: %s)" % (name, ", ".join(missing)))
            continue
        log("▶ %s 시작" % name)
        try:
            code = importlib.import_module(module).main()
            if code not in (None, 0):
                failed.append(name)
        except MailServerBusy as e:  # 메일 서버 일시 무응답 → 실패로 치지 않고 다음 실행 때 다시
            log("⏸  %s 보류 — %s (다음 실행 때 다시)" % (name, e))
        except Exception:
            traceback.print_exc()
            failed.append(name)
    if failed:
        log("실패한 작업:", ", ".join(failed))
        return 1
    log("✅ 끝 (%d개 작업, 로그 %d줄)" % (len(names), len(LOG_LINES)))
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--list" in args:
        for k, (_, needs, desc) in TASKS.items():
            print("%-10s %s  [%s]" % (k, desc, ", ".join(needs)))
        sys.exit(0)
    dry = "--dry-run" in args
    if dry:
        os.environ["AX_DRY_RUN"] = "1"  # lib가 불러지기 전에 켠다
    names = [a for a in args if not a.startswith("--")] or list(TASKS)
    unknown = [a for a in names if a not in TASKS]
    if unknown:
        raise SystemExit("알 수 없는 작업: %s (가능: %s)" % (unknown, ", ".join(TASKS)))
    sys.exit(main(names, dry))
