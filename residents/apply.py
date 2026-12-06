"""주민 구성 파일(residents/*.json)을 마을 명부(data/natives.json)에 넣는다.

    python3 residents/apply.py residents/template.json [--data ~/Documents/agent-village/data] [--dry-run]

- 처음엔 residents/template.json 을 복사해 title(세션 이름)과 role(하는 일)을 채운다. title 이 빈 주민은 건너뛴다
- leader 가 true 인 주민이 대장이다. 다른 주민의 parent 에 "@leader" 를 쓰면 그 대장을 상관으로 둔다

- 이름(title)이 같은 주민이 있으면 역할·폴더·모델·상관만 고치고 대화 기록(cli·started)은 그대로 둔다.
  이름을 바꿨으면 구성에 "was": ["옛 이름", …] 를 적는다. 명부에 옛 이름으로 남은 주민을 찾아 이름만 바꾼다(새로 등록하지 않음)
  단 폴더(cwd)가 바뀌면 새 대화로 시작한다 — claude 는 대화를 폴더별로 저장해서, 새 폴더에서 옛 대화를 이어 붙이지 못한다
- 없으면 새로 등록한다. 등록만 하고 실행하지는 않는다 — 첫 지시를 받을 때 새 세션으로 시작한다 (토큰을 쓰지 않음)
- artifacts 가 true 면 세션을 CLAUDE_CODE_ARTIFACT=1 로 띄워 Artifact 도구와 artifact-design 스킬을 켠다
- art 가 있으면 그 캐릭터 그림을 주민에게 입힌다 (data/art/cast.json). web/art/<art>/ 에 그림이 아직 없으면 경고만 하고 건너뛴다
- 마을 서버가 켜져 있으면 멈춘다(앱 8791, 개발용 8790, VILLAGE_PORT). 켜진 서버가 명부를 들고 있다가 덮어쓸 수 있어서다
"""
import json, os, shutil, sys, time, urllib.request, uuid

MODELS = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5", "fable": "claude-fable-5-2"}   # natives.MODELS 와 같게
EFFORTS = ("low", "medium", "high", "xhigh", "max")
ROLE_MAX = 2000          # server.py 의 spawn 이 role 을 자르는 길이와 같다
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_ART = os.path.join(ROOT, "web", "art")


def village_running():
    ports = {8791, 8790}           # 앱, server.py 기본값
    if os.environ.get("VILLAGE_PORT", "").isdigit():
        ports.add(int(os.environ["VILLAGE_PORT"]))
    for port in sorted(ports):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/roster", timeout=2)
            return port
        except Exception:
            pass
    return None


def sync_art(src, dst, ar):
    """앱 그림 폴더(web/art/<key>)를 마을 그림 폴더(data/art/<key>)에 맞춘다.
    - 기본 그림(idle)이 새로 그려졌으면 한 벌로 바꾼다: 기본 포즈 6장과 크기 정보를 모두 가져오고,
      앱 쪽에 없는 덤 포즈는 옛 얼굴이라 png 와 크기 항목을 지운다
    - 같은 그림이면 더 새 파일만 가져온다. 마을이 구운 덤 포즈는 앱 쪽에 없어도 남긴다"""
    os.makedirs(dst, exist_ok=True)
    si, di = os.path.join(src, "idle.png"), os.path.join(dst, "idle.png")
    redrawn = os.path.exists(si) and (not os.path.exists(di) or os.path.getmtime(si) > os.path.getmtime(di))
    for fn in os.listdir(src):
        s_, d_ = os.path.join(src, fn), os.path.join(dst, fn)
        if not os.path.isfile(s_):
            continue
        # 새 그림이면 시각과 상관없이 sheet.json 을 반영한다 (마을 쪽 sheet.json 이 더 새것이어도 기본 포즈 크기는 바뀌었다)
        if not (redrawn and fn == "sheet.json") and os.path.exists(d_) and os.path.getmtime(s_) <= os.path.getmtime(d_):
            continue
        if fn.endswith(".json") and os.path.exists(d_):
            _merge_json(s_, d_)
        else:
            shutil.copy2(s_, d_)
    if redrawn:
        stale = [p for p in ar.EXTRA_POSES if not os.path.exists(os.path.join(src, p + ".png"))]
        for p in stale:
            try:
                os.remove(os.path.join(dst, p + ".png"))
            except OSError:
                pass
        sp = os.path.join(dst, "sheet.json")
        if stale and os.path.exists(sp):
            meta = json.load(open(sp, encoding="utf-8"))
            with open(sp + ".tmp", "w", encoding="utf-8") as f:
                json.dump({k: v for k, v in meta.items() if k not in stale}, f, ensure_ascii=False)
            os.replace(sp + ".tmp", sp)
    return redrawn


def _merge_json(src, dst):
    """그림 정보 파일(sheet.json·about.json)은 통째로 덮지 않고 합친다. 마을에서 구운 덤 포즈의 크기 같은,
    마을 쪽에만 있는 항목을 지키려고 앱 쪽 값은 같은 항목만 바꾼다."""
    try:
        cur = json.load(open(dst, encoding="utf-8"))
    except (OSError, ValueError):
        cur = {}
    cur.update(json.load(open(src, encoding="utf-8")))
    with open(dst + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False)
    os.replace(dst + ".tmp", dst)


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        sys.exit(__doc__)
    spec_path, dry = args[0], "--dry-run" in args
    data = os.path.expanduser(args[args.index("--data") + 1] if "--data" in args else "~/Documents/agent-village/data")
    spec = json.load(open(spec_path, encoding="utf-8"))
    common = spec.get("common", "").strip()
    skipped = [r for r in spec["residents"] if not str(r.get("title") or "").strip()]
    spec["residents"] = [r for r in spec["residents"] if str(r.get("title") or "").strip()]
    if skipped:
        print(f"이름(title)이 빈 주민 {len(skipped)}명은 건너뜁니다 — 세션 이름과 하는 일(role)을 채우면 함께 들어갑니다")
    if not spec["residents"]:
        sys.exit("넣을 주민이 없습니다. 구성 파일에서 먼저 대장(leader)의 title 과 role 을 채워 주세요")
    leader = next((r["title"] for r in spec["residents"] if r.get("leader")), None)
    for r in spec["residents"]:
        if r.get("parent") == "@leader":
            r["parent"] = leader if leader and leader != r["title"] else None
        r["role"] = str(r.get("role") or "").strip()
        if not r["role"]:
            print(f"경고: {r['title']}: 하는 일(role)이 비었습니다 — 마을에서 첫 지시로 알려 주세요")

    errs = []
    titles = [r["title"] for r in spec["residents"]]
    if len(set(titles)) != len(titles):
        errs.append("이름이 겹치는 주민이 있습니다")
    for r in spec["residents"]:
        cwd = os.path.expanduser(r["cwd"])
        if not os.path.isdir(cwd):
            errs.append(f"{r['title']}: 폴더 없음 {cwd}")
        if r.get("parent") and r["parent"] not in titles:
            errs.append(f"{r['title']}: 상관 「{r['parent']}」 이 구성에 없음")
        if r.get("model", "sonnet") not in MODELS or r.get("effort", "medium") not in EFFORTS:
            errs.append(f"{r['title']}: 모델·노력 값이 맞지 않음")
        if r.get("art") and not os.path.isfile(os.path.join(WEB_ART, r["art"], "idle.png")):
            # 그림은 나중에 그려도 된다 → 멈추지 않고 이번엔 그림만 건너뛴다 (도트로 보임)
            print(f"경고: {r['title']}: 그림 web/art/{r['art']}/idle.png 없음 — 이번엔 그림을 입히지 않습니다")
            r["art"] = None
        if len(r["role"] + "\n" + common) > ROLE_MAX:
            errs.append(f"{r['title']}: 역할 글이 {ROLE_MAX}자를 넘음")
    if errs:
        sys.exit("구성 오류:\n  " + "\n  ".join(errs))
    port = None if dry else village_running()
    if port:
        sys.exit(f"마을이 켜져 있습니다({port}). 마을을 끈 뒤 다시 실행하세요 (켜진 마을이 명부를 덮어쓸 수 있습니다).")

    reg_path = os.path.join(data, "natives.json")
    try:
        reg = json.load(open(reg_path, encoding="utf-8"))
    except (OSError, ValueError):
        reg = {}
    by_title = {v.get("title"): k for k, v in reg.items() if not v.get("archived")}

    ids, added, updated = {}, [], []
    for r in spec["residents"]:
        nid = by_title.get(r["title"]) or next((by_title[w] for w in r.get("was") or [] if w in by_title), None)
        if nid and reg[nid].get("title") != r["title"]:
            print(f"  이름 바꿈: {reg[nid].get('title')} → {r['title']}")
        if not nid:
            nid = "native_" + uuid.uuid4().hex[:12]
            reg[nid] = {"engine": "claude", "cli": str(uuid.uuid4()), "created": int(time.time() * 1000), "archived": False}
            added.append(r["title"])
        else:
            updated.append(r["title"])
        ids[r["title"]] = nid
    for r in spec["residents"]:
        rec = reg[ids[r["title"]]]
        if rec.get("cwd") and rec["cwd"] != os.path.expanduser(r["cwd"]):
            rec.update(cli=str(uuid.uuid4()))
            rec.pop("started", None)
            print(f"  {r['title']}: 폴더가 바뀌어 새 대화로 시작합니다 ({rec['cwd']} → {os.path.expanduser(r['cwd'])})")
        rec.update({
            "title": r["title"], "cwd": os.path.expanduser(r["cwd"]),
            "parent": ids.get(r.get("parent")) if r.get("parent") else None,
            "role": (r["role"] + "\n" + common).strip(),
            "model": MODELS[r.get("model", "sonnet")], "effort": r.get("effort", "medium"),
        })
        if r.get("artifacts"):
            rec["artifacts"] = True
        else:
            rec.pop("artifacts", None)

    print(f"명부: {reg_path}")
    print(f"새로 등록 {len(added)}명, 고침 {len(updated)}명")
    for t in titles:
        rec = reg[ids[t]]
        boss = next((x for x, i in ids.items() if i == rec["parent"]), "")
        art = next((r.get("art") for r in spec["residents"] if r["title"] == t), None)
        print(f"  {ids[t]}  {t}  ← {boss or '-'}  [{rec['model'].replace('claude-', '')}/{rec['effort']}]  {rec['cwd'].replace(os.path.expanduser('~'), '~')}" + (f"  🎨{art}" if art else ""))
    if dry:
        print("(--dry-run: 저장하지 않음)")
        return
    os.makedirs(data, exist_ok=True)
    if os.path.exists(reg_path):
        shutil.copy2(reg_path, reg_path + time.strftime(".bak-%Y%m%d%H%M%S"))
    tmp = reg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, reg_path)
    print("저장했습니다.")
    arts = [(ids[r["title"]], r["art"]) for r in spec["residents"] if r.get("art")]
    if arts:
        # 마을과 같은 코드로 그림 자료 폴더를 만든다 (처음이면 앱 기본 그림 전체를 씨앗으로, 있으면 새 캐릭터만 더함)
        sys.path.insert(0, ROOT)
        import artist as ar
        ar.DATA, ar.WEB_ART = data, WEB_ART
        adir = ar.art_dir()
        for nid, key in arts:
            # 마을은 처음 보는 캐릭터만 복사한다 → 이미 있는 캐릭터에 새로 그린 포즈(덤 포즈 등)는 여기서 맞춘다 (앱 쪽이 더 새것일 때만)
            sync_art(os.path.join(WEB_ART, key), os.path.join(adir, key), ar)
            ar.set_cast(nid, key)
        print(f"그림 입힘 {len(arts)}명: {os.path.join(ar.art_dir(), 'cast.json')}")


if __name__ == "__main__":
    main()
