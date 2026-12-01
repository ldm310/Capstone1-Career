"""
회사에 맞춘 평가: 회사 사업 × 공고 직무로 '이 회사에서 더 볼 쪽'을 공고마다 최대 3개 만든다(2026-12-01 사용자 결정).
  ① companies: 회사마다 한 번 웹 검색으로 사업 요약(채용 사이트 기업정보는 쓰지 않음, 확신 없으면 '못 찾음').
  ② focus: 진행 중 백엔드·데이터 엔지니어 공고마다 LLM 이 더 볼 쪽·기준 한 줄·이유와 근거 구절 2개(회사 소개·공고)를 낸다.
     코드가 두 구절이 실제로 있는지 보고, 없거나 앞 항목과 같은 회사 구절이면 버린다. 회사 정보가 없으면 0개(LLM 안 부름).
  ③ html: 확인 페이지. ④ load: RDS 의 company_profile · posting_focus 에 넣는다(012 마이그레이션 필요).
  지원자 쪽(lv-stat)은 '기준 한 줄'을 보고 GitHub 코드에서 직접 확인한다(기술 목록을 넘기지 않음).
결과 파일: out/company_focus/ (로컬 전용 — 공고 글을 옮긴 것이라 밖에 올리지 않는다). 다시 돌리면 끝난 것은 건너뛴다.
실행(job-skill 폴더): py -3.12 company_focus.py companies [--only 이름,이름] [--limit N] | focus [--limit N] | html | load
환경변수 OPENAI_API_KEY 필요(companies·focus). DB 는 db_load.connect() 와 같음(load 만 쓴다).
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.getcwd())
import db_load

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out", "company_focus")
COMP = os.path.join(OUT, "companies.jsonl")
FOCUS = os.path.join(OUT, "focus.jsonl")
MODEL = "gpt-5.6-luna"
PRICE_IN, PRICE_OUT, PRICE_SEARCH = 0.20, 1.20, 10.0 / 1000   # USD: 1M 입력·1M 출력 토큰, 검색 1번
BUDGET = 25.0   # 이 돈을 넘으면 멈춤(사용자 승인 약 $16~20)
lock = threading.Lock()
spent = {"usd": 0.0, "search": 0, "in": 0, "out": 0}


def load_file(path):
    out = {}
    if os.path.exists(path):
        for ln in open(path, encoding="utf-8"):
            r = json.loads(ln)
            out[r["key"]] = r
    return out


def add_cost(resp):
    n = sum(1 for it in resp.output if getattr(it, "type", "") == "web_search_call")
    with lock:
        spent["search"] += n
        spent["in"] += resp.usage.input_tokens
        spent["out"] += resp.usage.output_tokens
        spent["usd"] += resp.usage.input_tokens * PRICE_IN / 1e6 + resp.usage.output_tokens * PRICE_OUT / 1e6 + n * PRICE_SEARCH


def targets():
    with db_load.connect() as c:
        rows = c.execute("""SELECT p.id, co.id, co.name, p.title FROM posting p JOIN company co ON co.id = p.company_id
            WHERE p.status = '진행' AND EXISTS (SELECT 1 FROM extraction_run r JOIN recruit_unit u ON u.run_id = r.id
                  WHERE r.posting_id = p.id AND r.is_current AND u.job IN ('백엔드', '데이터 엔지니어')) ORDER BY co.id, p.id""").fetchall()
    return rows


C_INSTR = """한국 회사의 사업을 웹에서 찾아 요약한다.
- 입력: 회사 이름과 이 회사가 낸 채용 공고 제목들(같은 이름의 다른 회사와 헷갈리지 않게 참고).
- 회사 공식 홈페이지, 뉴스 기사, 앱 스토어 소개 등을 찾는다. 채용 사이트(사람인·잡코리아·원티드·잡플래닛 등)의 기업정보는 쓰지 않는다.
- summary: 무엇을 만들거나 파는지, 주요 고객, 규모가 드러나는 숫자를 2~3문장으로. 출처에 있는 사실만.
- 이 회사가 맞다고 확신할 수 없거나 정보가 없으면 found=false, summary="".
- sources: 근거로 쓴 URL 1~3개.
JSON 으로만 답한다."""
C_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["found", "summary", "sources"],
            "properties": {"found": {"type": "boolean"}, "summary": {"type": "string"},
                           "sources": {"type": "array", "items": {"type": "string"}}}}


def step_companies(client, only=None, limit=None, workers=8):
    done = load_file(COMP)
    comps = {}
    for pid, cid, name, title in targets():
        comps.setdefault(cid, {"name": name, "titles": []})["titles"].append(title)
    todo = [(cid, v) for cid, v in comps.items() if str(cid) not in done and (not only or v["name"] in only)]
    if limit:
        todo = todo[:limit]
    print(f"회사 {len(comps)}곳 · 이미 함 {len(done)} · 이번 {len(todo)}", flush=True)

    def one(cid, v):
        body = {"회사 이름": v["name"], "공고 제목": v["titles"][:5]}
        for attempt in range(2):
            try:
                r = client.responses.create(model=MODEL, instructions=C_INSTR, tools=[{"type": "web_search"}],
                                            reasoning={"effort": "low"}, max_output_tokens=4000,
                                            input=json.dumps(body, ensure_ascii=False),
                                            text={"format": {"type": "json_schema", "name": "company", "schema": C_SCHEMA, "strict": True}})
                add_cost(r)
                d = json.loads(r.output_text)
                return {"key": str(cid), "name": v["name"], **d}
            except Exception as e:   # 한 번 더, 그래도 안 되면 정보 없음으로(다음에 다시 돌리면 다시 함 — 저장하지 않음)
                err = f"{type(e).__name__}: {e}"[:200]
        return {"key": str(cid), "name": v["name"], "error": err}

    with ThreadPoolExecutor(workers) as ex, open(COMP, "a", encoding="utf-8") as f:
        futs = [ex.submit(one, cid, v) for cid, v in todo]
        for n, fut in enumerate(as_completed(futs), 1):
            rec = fut.result()
            if "error" not in rec:
                with lock:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    f.flush()
            if n % 25 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)} · 검색 {spent['search']}번 · 약 ${spent['usd']:.2f}", flush=True)
            if spent["usd"] > BUDGET:
                print("예산을 넘어 멈춤", flush=True)
                for x in futs:
                    x.cancel()
                break


F_INSTR = """너는 채용 평가 기준을 회사에 맞게 만든다. 회사 소개와 공고 직무·공고 내용을 함께 보고,
'이 회사의 이 직무라서' 지원자 GitHub 에서 특히 더 확인할 것을 고른다.
회사 특징에 근거한 것을 1~3개 낸다. 회사 특징이 없으면 0개(빈 목록)로 낸다.
- 어느 회사에나 해당하는 기본기(언어·프레임워크 이름, 일반적인 DB 설계·API 개발)는 고르지 않는다.
- focus: 15자 안팎 쉬운 말. criterion: GitHub 코드를 보고 예/아니오로 판단할 수 있는 '~하는 코드를 짜 봤나' 한 줄.
- reason: '회사가 ~해서 → 이 직무는 ~' 한 줄.
- company_quote: 근거가 된 '회사 소개'의 구절을 글자 그대로 옮긴다(5자 이상). 공고 제목·공고 내용에서 가져오면 안 된다.
- posting_quote: 근거가 된 '공고 내용'의 구절을 글자 그대로 옮긴다(5자 이상).
- 두 구절을 댈 수 없는 항목은 내지 않는다. 서로 다른 항목은 서로 다른 회사 구절에 근거해야 한다.
JSON 으로만 답한다."""
F_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["items"], "properties": {"items": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["focus", "criterion", "reason", "company_quote", "posting_quote"],
    "properties": {k: {"type": "string"} for k in ("focus", "criterion", "reason", "company_quote", "posting_quote")}}}}}


def prompt_version(instr: str, schema: dict) -> str:
    return hashlib.sha256((instr + json.dumps(schema, ensure_ascii=False, sort_keys=True)).encode()).hexdigest()[:12]


def norm(s):
    return re.sub(r"[\s·,.()'\"‘’“”\-–—/]+", "", s or "").lower()


def check(biz, lines, items):
    b, body = norm(biz), norm(" ".join(sum(lines.values(), [])))
    kept, dropped, used = [], [], []
    for it in items:
        cq, pq = norm(it["company_quote"]), norm(it["posting_quote"])
        if not b or len(cq) < 4 or cq not in b:
            dropped.append({**it, "why": "회사 소개에 없는 구절"})
        elif len(pq) < 4 or pq not in body:
            dropped.append({**it, "why": "공고에 없는 구절"})
        elif any(cq in u or u in cq for u in used):
            dropped.append({**it, "why": "앞 항목과 같은 회사 근거"})
        else:
            used.append(cq)
            kept.append(it)
    return kept[:3], dropped


def step_focus(client, limit=None, workers=8):
    comps, done = load_file(COMP), load_file(FOCUS)
    rows = [r for r in targets() if str(r[0]) not in done]
    if limit:
        rows = rows[:limit]
    print(f"공고 이번 {len(rows)}개 (이미 함 {len(done)})", flush=True)
    with db_load.connect() as c:
        lines_of = {}
        for pid, job, sec, text in c.execute("""SELECT r.posting_id, u.job, i.category, i.text FROM extraction_run r
                JOIN posting p ON p.id = r.posting_id JOIN recruit_unit u ON u.run_id = r.id JOIN unit_item i ON i.unit_id = u.id
                WHERE r.is_current AND p.status = '진행' AND u.job IN ('백엔드','데이터 엔지니어') AND i.category IN ('필수','우대','업무')
                ORDER BY r.posting_id, u.seq, i.category, i.seq"""):
            d = lines_of.setdefault(pid, {"jobs": set(), "lines": {"업무": [], "필수": [], "우대": []}})
            d["jobs"].add(job)
            if text not in d["lines"][sec]:
                d["lines"][sec].append(text)

    def one(pid, cid, name, title):
        comp = comps.get(str(cid), {})
        biz = comp.get("summary", "") if comp.get("found") else ""
        d = lines_of.get(pid, {"jobs": set(), "lines": {"업무": [], "필수": [], "우대": []}})
        base = {"key": str(pid), "company_id": cid, "company": name, "title": title, "job": "·".join(sorted(d["jobs"])),
                "company_found": bool(biz)}
        if not biz:   # 회사 정보 없음 → LLM 안 부르고 0개
            return {**base, "kept": [], "dropped": []}
        body = {"회사": name, "회사 소개": biz, "공고 제목": title, "공고 직무": base["job"], "공고 내용": d["lines"]}
        r = client.responses.create(model=MODEL, instructions=F_INSTR, reasoning={"effort": "medium"}, max_output_tokens=6000,
                                    input=json.dumps(body, ensure_ascii=False),
                                    text={"format": {"type": "json_schema", "name": "f", "schema": F_SCHEMA, "strict": True}})
        add_cost(r)
        kept, dropped = check(biz, d["lines"], json.loads(r.output_text)["items"])
        return {**base, "kept": kept, "dropped": dropped}

    with ThreadPoolExecutor(workers) as ex, open(FOCUS, "a", encoding="utf-8") as f:
        futs = [ex.submit(one, *r) for r in rows]
        for n, fut in enumerate(as_completed(futs), 1):
            try:
                rec = fut.result()
            except Exception as e:
                print("  실패:", type(e).__name__, str(e)[:120], flush=True)
                continue
            with lock:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
            if n % 50 == 0 or n == len(rows):
                print(f"  {n}/{len(rows)} · 약 ${spent['usd']:.2f}", flush=True)
            if spent["usd"] > BUDGET:
                print("예산을 넘어 멈춤", flush=True)
                break


def load(conn, comp_path=COMP, focus_path=FOCUS) -> dict:
    """결과 파일을 RDS 에 넣는다(한 트랜잭션). 회사 정보는 회사마다 덮어쓰고, 더 볼 쪽은 그 공고의 줄을 지운 뒤 다시 넣는다.
    실행ID 는 넣는 순간의 현재 추출 실행(현재 실행이 없는 공고는 건너뜀). 여러 번 돌려도 같은 결과."""
    comps, focus = load_file(comp_path), load_file(focus_path)
    cv, fv = prompt_version(C_INSTR, C_SCHEMA), prompt_version(F_INSTR, F_SCHEMA)
    stat = {"회사": 0, "공고": 0, "더 볼 쪽": 0, "건너뜀(현재 실행 없음)": 0}
    with conn.transaction():
        for r in comps.values():
            summary = r["summary"].strip() if r["found"] else ""
            conn.execute("""INSERT INTO company_profile (company_id, found, summary, sources, model, prompt_version)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            ON CONFLICT (company_id) DO UPDATE SET found = EXCLUDED.found, summary = EXCLUDED.summary,
                                sources = EXCLUDED.sources, model = EXCLUDED.model, prompt_version = EXCLUDED.prompt_version,
                                searched_at = now()""",
                         (int(r["key"]), bool(summary), summary, r.get("sources", [])[:3], MODEL, cv))
            stat["회사"] += 1
        run_of = dict(conn.execute("SELECT posting_id, id FROM extraction_run WHERE is_current AND posting_id = ANY(%s)",
                                   ([int(k) for k in focus],)).fetchall())
        for k, r in focus.items():
            pid = int(k)
            if pid not in run_of:
                stat["건너뜀(현재 실행 없음)"] += 1
                continue
            conn.execute("DELETE FROM posting_focus WHERE posting_id = %s", (pid,))
            for seq, it in enumerate(r["kept"][:3], 1):
                conn.execute("""INSERT INTO posting_focus (posting_id, seq, run_id, focus, criterion, reason, company_quote,
                                                           posting_quote, model, prompt_version)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                             (pid, seq, run_of[pid], it["focus"].strip(), it["criterion"].strip(), it["reason"].strip(),
                              it["company_quote"], it["posting_quote"], MODEL, fv))
                stat["더 볼 쪽"] += 1
            stat["공고"] += 1
    return stat


def step_html():
    comps, focus = load_file(COMP), load_file(FOCUS)
    recs = sorted(focus.values(), key=lambda r: (-len(r["kept"]), r["company"]))
    n = len(recs)
    found = sum(1 for r in recs if r["company_found"])
    dist = {k: sum(1 for r in recs if len(r["kept"]) == k) for k in range(4)}
    dropped = sum(len(r["dropped"]) for r in recs)
    data = [{"c": r["company"], "t": r["title"], "j": r["job"], "f": r["company_found"],
             "k": [{"f": i["focus"], "cr": i["criterion"], "cq": i["company_quote"], "pq": i["posting_quote"]} for i in r["kept"]],
             "s": comps.get(str(r["company_id"]), {}).get("summary", "")} for r in recs]
    page = PAGE.replace("__N__", f"{n:,}").replace("__FOUND__", f"{found:,}").replace("__D0__", f"{dist[0]:,}") \
        .replace("__D1__", f"{dist[1]:,}").replace("__D2__", f"{dist[2]:,}").replace("__D3__", f"{dist[3]:,}") \
        .replace("__DROP__", f"{dropped:,}").replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    path = os.path.join(OUT, "focus.html")
    open(path, "w", encoding="utf-8").write(page)
    print(os.path.abspath(path), f"공고 {n} · 회사 정보 있음 {found} · 0개 {dist[0]} · 1개 {dist[1]} · 2개 {dist[2]} · 3개 {dist[3]} · 코드가 버림 {dropped}")


PAGE = r"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>이 회사에서 더 볼 쪽</title><style>
:root{--bg:#fff;--fg:#191919;--mute:#666;--line:#d8d8d8;--acc:#257de0;--chip:#eef4fd}
@media (prefers-color-scheme:dark){:root{--bg:#191919;--fg:#efefef;--mute:#9c9c9c;--line:#3d3d3d;--acc:#338ced;--chip:#1d2b3d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14.5px/1.55 "Malgun Gothic","Apple SD Gothic Neo",system-ui,sans-serif}
main{max-width:1000px;margin:0 auto;padding:28px 16px 48px}h1{font-size:22px;margin:0 0 4px}.sub{color:var(--mute);margin:0 0 14px}
.stats{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:14px}.stat{border:1px solid var(--line);border-radius:8px;padding:8px 12px;min-width:120px}
.stat .n{font-size:20px;font-weight:700}.stat .l{font-size:12.5px;color:var(--mute)}
.bar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;position:sticky;top:0;background:var(--bg);padding:8px 0}
input{flex:1;min-width:200px;padding:7px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);font:inherit}
button{padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);font:inherit;cursor:pointer}button.on{background:var(--fg);color:var(--bg)}
.card{border-top:1px solid var(--line);padding:12px 2px}.co{font-weight:700}.ti{color:var(--mute);font-size:13.5px}
.biz{background:var(--chip);border-radius:6px;padding:4px 8px;font-size:13px;margin:6px 0}
ul{margin:4px 0 0;padding:0;list-style:none}li{padding:4px 0}li b{color:var(--acc)}.cr{display:block;font-size:13.5px}.q{display:block;font-size:12px;color:var(--mute)}
.none{color:var(--mute);font-size:13.5px}
</style></head><body><main>
<h1>이 회사에서 더 볼 쪽 — 진행 중 공고 전체</h1>
<p class="sub">회사 정보는 웹 검색(채용 사이트 기업정보 제외) · 회사 구절 + 공고 구절이 실제로 있어야 남김 · 공고마다 최대 3개 · 로컬 전용</p>
<div class="stats"><div class="stat"><div class="n">__N__</div><div class="l">공고</div></div>
<div class="stat"><div class="n">__FOUND__</div><div class="l">회사 정보 찾음</div></div>
<div class="stat"><div class="n">__D0__</div><div class="l">0개</div></div><div class="stat"><div class="n">__D1__</div><div class="l">1개</div></div>
<div class="stat"><div class="n">__D2__</div><div class="l">2개</div></div><div class="stat"><div class="n">__D3__</div><div class="l">3개</div></div>
<div class="stat"><div class="n">__DROP__</div><div class="l">코드가 버린 항목</div></div></div>
<div class="bar"><input id="q" placeholder="회사·제목·더 볼 쪽으로 찾기"><button data-f="all" class="on">전체</button><button data-f="has">있음</button><button data-f="none">없음</button><span id="cnt" class="none"></span></div>
<div id="list"></div></main>
<script>
const D = __DATA__; let F = "all";
const e = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function r() {
  const q = document.getElementById("q").value.trim().toLowerCase();
  const rows = D.filter(d => (F === "all" || (F === "has") === (d.k.length > 0)) && (!q || [d.c, d.t, ...d.k.map(k => k.f)].join(" ").toLowerCase().includes(q)));
  document.getElementById("cnt").textContent = rows.length + "개";
  document.getElementById("list").innerHTML = rows.slice(0, 300).map(d => `<div class="card"><span class="co">${e(d.c)}</span> <span class="ti">· ${e(d.j)} · ${e(d.t)}</span>
    ${d.s ? `<div class="biz">${e(d.s)}</div>` : ""}
    ${d.k.length ? `<ul>${d.k.map(k => `<li><b>${e(k.f)}</b><span class="cr">${e(k.cr)}</span><span class="q">회사: “${e(k.cq)}” · 공고: “${e(k.pq)}”</span></li>`).join("")}</ul>`
      : `<div class="none">${d.f ? "회사 특징과 이어지는 것 없음" : "회사 정보를 찾지 못함"}</div>`}</div>`).join("") + (rows.length > 300 ? `<p class="none">앞 300개만 — 검색으로 좁혀 보세요</p>` : "");
}
document.getElementById("q").oninput = r;
document.querySelectorAll("button[data-f]").forEach(b => b.onclick = () => { F = b.dataset.f; document.querySelectorAll("button[data-f]").forEach(x => x.classList.toggle("on", x === b)); r(); });
r();
</script></body></html>"""

if __name__ == "__main__":
    if sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["companies", "focus", "html", "load"])
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if a.step == "html":
        step_html()
    elif a.step == "load":
        with db_load.connect() as conn:
            print(load(conn))
    else:
        from openai import OpenAI
        client = OpenAI(max_retries=4, timeout=300)
        if a.step == "companies":
            step_companies(client, only=set(filter(None, a.only.split(","))) or None, limit=a.limit)
        else:
            step_focus(client, limit=a.limit)
        print(f"이번 실행: 검색 {spent['search']}번 · 토큰 {spent['in']}/{spent['out']} · 약 ${spent['usd']:.2f}")
