"""마을 주민 후보 뽑기 — 이 컴퓨터의 AI 세션 기록을 읽어 작업 폴더별로 묶어 보여 준다.

    python3 residents/suggest.py [--days 30] [--json]

AI(클로드 코드 등)에게 이 출력을 읽혀 residents/template.json 을 채우게 한다 (README 「AI로 처음 마을 꾸리기」).
읽기만 하고 아무 데도 보내지 않는다. 세션 제목·첫 요청에 개인 정보가 있을 수 있으니 출력을 공개된 곳에 붙이지 않는다.

읽는 곳 (없는 곳은 건너뛴다)
  클로드 앱 코드 탭   ~/Library/Application Support/Claude/claude-code-sessions/**/local_*.json   제목·요약·폴더
  클로드 코드         ~/.claude/projects/*/*.jsonl                                              폴더·첫 요청
  코덱스              ~/.codex/sessions/**/*.jsonl                                               폴더·첫 요청
  마을 명부           data/natives.json (또는 --data 폴더)                                       이미 있는 주민
"""
import glob, json, os, sys, time
from collections import defaultdict

HOME = os.path.expanduser("~")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _short(s, n):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1] + "…"


def _home(p):
    return p.replace(HOME, "~", 1) if p and p.startswith(HOME) else p


def _text(content):
    """메시지 내용에서 사람이 쓴 글만 뽑는다 (문자열 또는 [{type:text|input_text, text}])."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(x.get("text", "") for x in content if isinstance(x, dict) and x.get("type") in ("text", "input_text"))
    return ""


def _useful(t):
    t = t.strip()
    # 도구가 끼워 넣은 글(안내문·마을이 전한 지시)은 그 폴더에서 하는 일을 잘 보여 주지 않아 건너뛴다
    return t and not t.startswith(("<", "[Request interrupted", "Caveat:", "# AGENTS.md", "【")) and "<command-name>" not in t


def claude_app(since):
    out = []
    for p in glob.glob(os.path.join(HOME, "Library/Application Support/Claude/claude-code-sessions/**/local_*.json"), recursive=True):
        try:
            if os.path.getmtime(p) < since:
                continue
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("isArchived"):
            continue
        s = d.get("postTurnSummary")
        s = (s.get("status_detail") or s.get("summary") or "") if isinstance(s, dict) else s
        out.append({"source": "claude-app", "cwd": d.get("cwd") or d.get("originCwd") or "", "title": d.get("title") or "",
                    "summary": s or "", "at": (d.get("lastActivityAt") or 0) / 1000 or os.path.getmtime(p)})
    return out


def _first_lines(p, n=80):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i >= n:
                    break
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


def claude_code(since):
    out = []
    for p in glob.glob(os.path.join(HOME, ".claude/projects/*/*.jsonl")):
        if os.path.getmtime(p) < since:
            continue
        cwd, ask = "", ""
        for d in _first_lines(p):
            cwd = cwd or d.get("cwd") or ""
            if not ask and d.get("type") == "user" and not d.get("isSidechain"):
                t = _text((d.get("message") or {}).get("content"))
                if _useful(t):
                    ask = t
            if cwd and ask:
                break
        if cwd:
            out.append({"source": "claude-code", "cwd": cwd, "title": "", "summary": ask, "at": os.path.getmtime(p)})
    return out


def codex(since):
    out = []
    for p in glob.glob(os.path.join(HOME, ".codex/sessions/**/*.jsonl"), recursive=True):
        if os.path.getmtime(p) < since:
            continue
        cwd, ask = "", ""
        for d in _first_lines(p, 200):
            pl = d.get("payload") or {}
            if d.get("type") == "session_meta":
                cwd = cwd or pl.get("cwd") or ""
            if not ask and d.get("type") == "response_item" and pl.get("type") == "message" and pl.get("role") == "user":
                t = _text(pl.get("content"))
                if _useful(t):
                    ask = t
            if cwd and ask:
                break
        if cwd:
            out.append({"source": "codex", "cwd": cwd, "title": "", "summary": ask, "at": os.path.getmtime(p)})
    return out


def residents(data):
    try:
        reg = json.load(open(os.path.join(data, "natives.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{"title": v.get("title"), "cwd": _home(v.get("cwd") or ""), "role": _short(v.get("role"), 120)}
            for v in reg.values() if not v.get("archived")]


def arts():
    out = []
    for d in sorted(glob.glob(os.path.join(ROOT, "web", "art", "*", "idle.png"))):
        key = os.path.basename(os.path.dirname(d))
        if key in ("codex", "gemini", "props"):
            continue
        try:
            about = json.load(open(os.path.join(os.path.dirname(d), "about.json"), encoding="utf-8"))
        except (OSError, ValueError):
            about = {}
        out.append({"art": key, "name": about.get("name") or key, "look": _short(about.get("desc"), 90)})
    return out


def main():
    args = sys.argv[1:]
    days = int(args[args.index("--days") + 1]) if "--days" in args else 30
    data = os.path.expanduser(args[args.index("--data") + 1]) if "--data" in args else os.path.join(ROOT, "data")
    since = time.time() - days * 86400
    sessions = claude_app(since) + claude_code(since) + codex(since)
    groups = defaultdict(list)
    for s in sessions:
        groups[_home(s["cwd"])].append(s)
    folders = []
    for cwd, ss in groups.items():
        ss.sort(key=lambda x: x["at"], reverse=True)
        seen, samples = set(), []
        for s in ss:
            line = _short(s["title"] + (" — " if s["title"] and s["summary"] else "") + s["summary"], 110)
            if line and line not in seen:
                seen.add(line)
                samples.append(line)
            if len(samples) >= 6:
                break
        folders.append({"cwd": cwd, "sessions": len(ss), "sources": sorted({s["source"] for s in ss}),
                        "last": time.strftime("%Y-%m-%d", time.localtime(ss[0]["at"])), "samples": samples})
    folders.sort(key=lambda f: (-f["sessions"], f["cwd"]))
    out = {"days": days, "folders": folders[:40], "residents": residents(data), "arts": arts()}
    if "--json" in args:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    print(f"# 마을 주민 후보 (최근 {days}일 세션 {len(sessions)}개, 작업 폴더 {len(folders)}곳)\n")
    print("## 작업 폴더별 세션 (많이 쓴 순)")
    for f in out["folders"]:
        print(f"\n### {f['cwd'] or '(폴더 모름)'}  — 세션 {f['sessions']}개 · {', '.join(f['sources'])} · 마지막 {f['last']}")
        for s in f["samples"]:
            print(f"- {s}")
    print("\n## 이미 마을에 있는 주민")
    print("\n".join(f"- {r['title']} ({r['cwd']}): {r['role']}" for r in out["residents"]) or "- (없음)")
    print("\n## 고를 수 있는 캐릭터 그림 (art)")
    print("\n".join(f"- {a['art']}: {a['name']} — {a['look']}" for a in out["arts"]))


if __name__ == "__main__":
    main()
