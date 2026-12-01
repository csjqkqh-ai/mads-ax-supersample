// [백업 실행] GitHub 예약 실행(ax.yml)은 GitHub가 붐비면 늦거나 빠진다(실제로 아침에 몇 시간 연속 빠진 날이 있었다).
// 그래서 홈페이지를 올려 둔 Netlify의 '예약 함수'가 15분마다 확인해, 마지막 실행 후 70분이 지났으면
// GitHub에 '수동 실행(tasks=auto)'을 건다. 수동 실행은 GitHub가 빼먹지 않는다.
// ax.yml에 concurrency가 있어서 두 실행이 겹쳐도 차례로 돈다 → 메일 중복 처리 없음.
//
// Netlify 환경변수 (값은 Netlify 화면에서만 넣는다):
//   GH_DISPATCH_TOKEN  이 저장소 하나에 Actions 읽기·쓰기 권한만 준 GitHub 토큰
//   GH_REPO            "내계정/내저장소" 형태

const WORKFLOW = "ax.yml";
const GAP_MIN = 70;

export function shouldDispatch(runs, now = new Date()) {
  if (runs.some((r) => r.status !== "completed")) return false; // 이미 실행 중·대기 중
  const latest = Math.max(0, ...runs.map((r) => Date.parse(r.created_at) || 0));
  return now - latest > GAP_MIN * 60 * 1000;
}

async function gh(path, init = {}) {
  const res = await fetch(`https://api.github.com/repos/${process.env.GH_REPO}/${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${process.env.GH_DISPATCH_TOKEN}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "ax-backup",
    },
  });
  if (!res.ok) throw new Error(`GitHub ${res.status}`);
  return res.status === 204 ? null : res.json();
}

export default async () => {
  if (!process.env.GH_DISPATCH_TOKEN || !process.env.GH_REPO) return new Response("off");
  try {
    const { workflow_runs: runs = [] } = await gh(`actions/workflows/${WORKFLOW}/runs?per_page=10`);
    if (!shouldDispatch(runs)) return new Response("ok");
    await gh(`actions/workflows/${WORKFLOW}/dispatches`, {
      method: "POST",
      body: JSON.stringify({ ref: "main", inputs: { tasks: "auto" } }),
    });
    console.log("예약 실행이 밀려 백업 실행을 걸었음");
    return new Response("dispatched");
  } catch (e) {
    console.error("백업 실행 확인 실패:", e.message);
    return new Response("error", { status: 500 });
  }
};

export const config = { schedule: "*/15 * * * *" };
