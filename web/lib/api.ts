/** Public serverless demo: the browser carries its own history, see api/routes/replay.py. */
const STATELESS = process.env.NEXT_PUBLIC_QP_STATELESS === "1";
export const API = STATELESS ? "" : process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** Random per-browser id so each user gets separate research state on the API.
 *  Also stored as a cookie, which download links send automatically. */
function sessionId(): string {
  if (typeof window === "undefined") return "default";
  let id = localStorage.getItem("qp_sid");
  if (!id) {
    id = crypto.randomUUID?.() ?? Math.random().toString(36).slice(2) + Date.now().toString(36); // randomUUID needs https or localhost
    localStorage.setItem("qp_sid", id);
  }
  document.cookie = `qp_sid=${id}; path=/; SameSite=Lax; max-age=31536000`;
  return id;
}

const STEPS = "qp_steps";
let queue: Promise<unknown> = Promise.resolve(); // one at a time, so every request sees the latest history

async function runStateless<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch("/api/run", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Session": sessionId() },
    body: JSON.stringify({ steps: JSON.parse(localStorage.getItem(STEPS) ?? "[]"), method: body === undefined ? "GET" : "POST", path, body }),
    cache: "no-store",
  });
  const j = await r.json().catch(() => null);
  if (!r.ok || !j) {
    if (r.status === 410 || r.status === 422) localStorage.removeItem(STEPS); // unusable history: start again
    throw new Error(typeof j?.detail === "string" ? j.detail : `${r.status} ${r.statusText}`);
  }
  localStorage.setItem(STEPS, JSON.stringify(j.steps));
  const data = String(j.type).includes("json") ? JSON.parse(j.text) : j.text;
  if (j.status >= 400) throw new Error(typeof data?.detail === "string" ? data.detail : `${j.status}`);
  return data as T;
}

/** Props for a link that downloads an API file, in either hosting mode. */
export function download(path: string, name: string) {
  if (!STATELESS) return { href: API + path, download: name };
  return {
    href: "#",
    onClick: async (e: { preventDefault: () => void }) => {
      e.preventDefault();
      try {
        const data = await api<any>(path);
        const url = URL.createObjectURL(new Blob([typeof data === "string" ? data : JSON.stringify(data, null, 2)]));
        Object.assign(document.createElement("a"), { href: url, download: name }).click();
        setTimeout(() => URL.revokeObjectURL(url), 10_000);
      } catch (err: any) {
        alert(err?.message ?? "Download failed.");
      }
    },
  };
}

export async function api<T = any>(path: string, body?: unknown): Promise<T> {
  if (STATELESS) {
    const next = queue.then(() => runStateless<T>(path, body));
    queue = next.catch(() => {});
    return next;
  }
  const sid = sessionId();
  const r = await fetch(API + path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? { "X-Session": sid } : { "Content-Type": "application/json", "X-Session": sid },
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : msg;
    } catch {}
    throw new Error(msg);
  }
  const ct = r.headers.get("content-type") ?? "";
  return (ct.includes("json") ? r.json() : r.text()) as Promise<T>;
}

/** Where the loaded prices came from; synthetic demo data must never look like market data. */
export const sourceLabel = (d: any): string =>
  String(d?.source).startsWith("demo") ? "Synthetic demo" : d?.is_snapshot ? "Snapshot" : "Live";

const nil = (v: any) => v === null || v === undefined || Number.isNaN(v);
export const fmt = {
  pct: (v: any, d = 2) => (nil(v) ? "—" : `${(v * 100).toFixed(d)}%`),
  spct: (v: any, d = 2) => (nil(v) ? "—" : `${v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`),
  num: (v: any, d = 2) => (nil(v) ? "—" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d })),
  money: (v: any) => (nil(v) ? "—" : `${v < 0 ? "−" : ""}$${Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 0 })}`),
  int: (v: any) => (nil(v) ? "—" : Number(v).toLocaleString("en-US")),
  p: (v: any) => (nil(v) ? "—" : v < 0.0001 ? "<0.0001" : Number(v).toFixed(4)),
};
export const tone = (v: any): "pos" | "neg" | undefined => (nil(v) || v === 0 ? undefined : v > 0 ? "pos" : "neg");
