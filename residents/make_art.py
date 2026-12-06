"""주민 캐릭터 그림을 코덱스로 그려 web/art/<이름>/ 에 넣는다 (마을 그림 공방과 같은 방식).

    python3 residents/make_art.py sheets [이름 …] [--force] [--reuse] [--workers 3] [--artist codex|agy]   # 주민 시트(포즈 6칸)
    python3 residents/make_art.py poses <캐릭터> [포즈 …] [--force] [--artist codex|agy]                  # 덤 포즈(자는 모습·만세 …)
    python3 residents/make_art.py walk <캐릭터 …> [--artist codex|agy]                                    # 걷기 두 칸만 다시

- 그리는 일은 codex exec 의 이미지 생성 도구(기본) 또는 agy(안티그래비티)의 image-generator 서브에이전트가 한다.
  원본·프롬프트·기록은 art/raw/<이름>/ 에 남는다(깃에는 안 올림). --reuse 는 이미 받은 원본(out.png)을 다시 그리지 않고 자르기만 한다
- 자르기는 art/cut.py (art/.venv 의 파이썬). 이미 그린 캐릭터·포즈는 --force 없이는 건너뛴다
- 화풍 기준: 코덱스·제미나이 소년(사람 비율)
"""
import json, os, re, shutil, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import artist as ar      # POSES·EXTRA_POSES·POSE_BASE·POSE_TAIL 을 마을과 같게 쓴다
import plat

WEB_ART = os.path.join(ROOT, "web", "art")
RAW = os.path.join(ROOT, "art", "raw")
CUT = os.path.join(ROOT, "art", "cut.py")
PY = os.path.join(ROOT, "art", ".venv", "bin", "python")
STYLE_REFS = [os.path.join(WEB_ART, "codex", "idle.png"), os.path.join(WEB_ART, "gemini", "work.png")]

# (이름, 주민, 성별, 겉모습, 일하는 모습)
CHARS = [
    ("ios_main", "iOS 메인 개발자", "boy",
     "short neat black hair, round black-rimmed glasses, navy blue zip hoodie over a white tee, dark grey shorts, white sneakers, calm confident smile",
     "typing on an open silver laptop held in one arm, the laptop lid has a small crescent-moon sticker"),
    ("ios_sub1", "iOS 서브 개발자1", "boy",
     "fluffy light-brown hair, big over-ear headphones around the neck, sky-blue hoodie, beige cargo shorts, blue sneakers, cheerful grin",
     "tapping on a tablet with a stylus, headphones on"),
    ("ios_sub2", "iOS 서브 개발자2", "boy",
     "spiky ginger hair with a short orange beanie, freckles, orange bomber jacket over a cream sweater, navy shorts, brown boots, energetic expression",
     "carrying a small mechanical keyboard and pressing keys with a determined look"),
    ("ios_design", "iOS 디자인 검수", "boy",
     "neat ash-brown side-parted hair with a small pencil tucked behind one ear, mint-green cardigan over a white collared shirt, beige chinos, white sneakers, attentive friendly look",
     "holding up a smartphone screen mockup beside a small color swatch card and checking the spacing with a little ruler"),
    ("cleaner", "기록 청소부", "boy",
     "tidy dark-brown hair under a slate-blue cap, freckles, slate-blue work overalls with many pockets over a white shirt, yellow rubber gloves, grey boots, kind smile",
     "sweeping with a wooden broom while holding a small dustpan full of paper scraps"),
    ("ios_review", "iOS 리뷰어", "girl",
     "long wine-red hair in a neat bun with a pencil stuck in it, thin gold glasses, burgundy cardigan over a white blouse, grey pleated skirt, loafers, focused gentle look",
     "inspecting a sheet of code paper closely through a big brass magnifying glass"),
    ("ios_qa", "iOS QA", "girl",
     "pink twin-tail hair with red ribbons, white lab coat over a coral dress, mint-colored sneakers, bright determined eyes",
     "holding a clipboard with checkmarks and a cute ladybug plush, ticking a checkbox with a pen"),
    ("ios_release", "iOS 배포 담당자", "girl",
     "short blonde bob, aviator goggles on her head, brown leather pilot jacket over a cream turtleneck, navy shorts, tall brown boots, adventurous smile",
     "launching a small toy rocket from her hands with a little puff of cloud"),
    ("obs_android", "안드로이드 코드 관찰자", "girl",
     "wavy chestnut hair with an olive beret, olive-brown pinafore dress over a cream blouse, brown boots, curious eyes",
     "looking through small binoculars while hugging a round friendly robot plush with antenna"),
    ("obs_backend", "백엔드 코드 관찰자", "girl",
     "long silver-grey ponytail, deep slate-blue turtleneck sweater, charcoal skirt, black boots, calm analytical expression",
     "holding a small glowing database cylinder with tiny gears, peering at it thoughtfully"),
    ("obs_front", "프론트 코드 관찰자", "girl",
     "short wavy lavender-purple hair with a star clip, coral hoodie dress, white leggings, pink sneakers, playful smile",
     "arranging floating pastel rounded window cards (blank web page shapes) with a stylus"),
    ("data_inv", "데이터 조사관", "girl",
     "brown curly hair under a beige deerstalker detective hat, beige trench coat with a belt, brown shorts, brown boots, sharp clever look",
     "writing in a notebook that shows a hand-drawn bar chart, with a thinking expression"),
    ("ext_metrics", "외부 데이터 지표 담당자", "girl",
     "long navy-blue hair with a yellow hairband, mustard-yellow raincoat over a white dress, yellow rain boots, bright eyes",
     "looking through a small brass telescope with a folded star chart under her arm"),
    ("slack_comm", "슬랙 커뮤 담당자", "girl",
     "long dark-plum hair in a side braid with a pink ribbon, plum knit sweater, cream skirt, pink flats, warm friendly smile",
     "holding a big round speech-bubble cushion and ringing a small golden hand bell"),
    ("jira_mgr", "Jira 담당자", "girl",
     "black high ponytail, cobalt-blue blazer over a white shirt, navy skirt, black loafers, organized confident look",
     "sticking colorful square sticky-note cards onto a small handheld board with three columns"),
    ("wiki_keeper", "Wiki 담당자", "girl",
     "long straight dark-brown hair, round glasses, navy long skirt, cream knit vest over a white blouse, brown shoes, gentle librarian look",
     "writing with a feather quill while carrying a tall stack of books"),
    ("google_tools", "구글 도구 담당자", "girl",
     "orange-brown shoulder-length hair with a red flower clip, striped scarf in red, yellow and blue, white sweater, denim overall skirt, cheerful look",
     "holding an open calendar notebook in one hand and a rolled grid spreadsheet scroll in the other"),
    ("researcher", "자료 조사자", "girl",
     "short auburn hair under a khaki safari hat, khaki explorer shirt and shorts, small brown backpack, brown hiking boots, eager explorer smile",
     "studying an unfolded paper map with a brass compass in her other hand"),
    ("artifact_maker", "아티팩트 담당자", "girl",
     "teal-blue bob hair with a dark red beret, cream painter smock with paint spots over a light-blue dress, red shoes, creative smile",
     "holding up a small framed poster with a simple pastel chart drawing and a paintbrush"),
    ("figma_designer", "피그마 담당자", "girl",
     "long pastel rainbow-gradient hair (pink, peach, lilac, sky blue), lilac oversized hoodie, white shorts, pastel sneakers, dreamy creative smile",
     "drawing in the air with a big vector pen nib, floating simple pastel shapes (circle, square, triangle) around her"),
]

SHEET_PROMPT = (
    "Use case: create a production game character sprite sheet for a cozy village game. Images 1 and 2 are the exact "
    "illustration style and body proportion references: chibi kids about 4 heads tall, clean dark-brown outlines, soft cel "
    "shading, warm pastel anime game illustration. Do NOT copy faces, hair, outfits "
    "or items from the references; this is a brand-new original character.\n"
    "Character: a {gender} ({gender_ko}). Look: {look}. Same face, hair, outfit and colors in every sprite.\n"
    "Exactly SIX isolated sprites in an evenly spaced 3-column 2-row grid, wide 3:2 canvas. Top row: portrait head and "
    "shoulders smiling front; full body idle standing front; full body working: {work}. Bottom row: full body walking "
    "toward right left foot forward; full body walking toward right right foot forward; full body raising one hand high "
    "eagerly to ask a question. Full bodies consistent scale and the same height, feet on the same baseline, complete "
    "silhouettes with no cropping, ample gaps between sprites. Flat pure #00FF00 chroma-key background with no gradients, "
    "no ground shadows, and no bright pure green anywhere on the character. No text, letters, labels, logos, borders or "
    "watermark.")
NON_HUMAN = (" The character is a NON-HUMAN round furry lavender moon creature with paws and tiny feet; keep it non-human, "
             "do not turn it into a human. Use paws wherever the description says hands.")


SHEET_LOCK = threading.Lock()


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def codex_draw(d, prompt, refs):
    """codex 로 그림 한 장을 d/out.png 에 만든다."""
    args = [plat.find_exe("codex"), "exec", "--skip-git-repo-check", "-s", "workspace-write", "-C", d,
            "-o", os.path.join(d, "last.txt"),
            "이미지 생성 도구로 그림 한 장을 만들어 이 폴더에 out.png 로 저장하세요. 다른 파일은 만들지 마세요. "
            "첨부한 그림은 설명에 적힌 용도로만 참고하세요. 그림 설명: " + prompt]
    for r in refs:
        args += ["-i", r]
    with open(os.path.join(d, "log.txt"), "w") as f:
        subprocess.run(args, stdin=subprocess.DEVNULL, stdout=f, stderr=f, env=plat.tool_env(args[0]), timeout=900)
    if not os.path.exists(os.path.join(d, "out.png")):
        raise RuntimeError(f"코덱스가 그림을 못 만들었습니다 ({d}/log.txt)")


ARTIST = "codex"        # main 이 --artist 로 바꾼다


def agy_draw(d, prompt, refs):
    """agy 로 그림 한 장을 d/out.png 에 만든다.
    agy 는 결과를 자기 아티팩트 폴더(~/.gemini/antigravity-cli/brain/…)에 jpg 로 둔다. 비대화 모드에서는 셸 명령이 막혀
    옮기지 못하므로, 셸 없이 그리게만 하고 답에 적힌 경로의 그림을 여기서 png 로 바꿔 둔다."""
    names = []
    for i, r in enumerate(refs, 1):
        n = f"ref{i}.png"
        shutil.copy2(r, os.path.join(d, n))
        names.append(n)
    ask = ("셸 명령은 쓰지 마세요. image-generator 서브에이전트를 불러 그림 한 장을 만드세요. "
           f"이 폴더의 {', '.join(names)} 를 참고 이미지로 넘기세요. 끝나면 만든 그림 파일의 전체 경로를 답에 적으세요. 그림 설명:\n" + prompt)
    with open(os.path.join(d, "log.txt"), "w") as f:
        subprocess.run([shutil.which("agy") or plat.find_exe("agy"), "-p", ask, "--mode", "accept-edits", "--sandbox",
                        "--print-timeout", "12m"], cwd=d, stdin=subprocess.DEVNULL, stdout=f, stderr=f,
                       env=os.environ.copy(), timeout=900)
    text = open(os.path.join(d, "log.txt"), encoding="utf-8", errors="replace").read()
    brain = os.path.realpath(os.path.expanduser("~/.gemini/antigravity-cli/brain"))   # ~/.gemini 가 바로가기여도 맞게
    found = [p for p in re.findall(r"(/[^\s)\]`'\"]+\.(?:png|jpe?g|webp))", text)
             if os.path.realpath(p).startswith(brain + os.sep) and os.path.isfile(p)]
    if not found:
        raise RuntimeError(f"agy 가 그림 경로를 남기지 않았습니다 ({d}/log.txt)")
    r = subprocess.run([PY, "-c", "import sys;from PIL import Image;Image.open(sys.argv[1]).convert('RGB').save(sys.argv[2])",
                        found[-1], os.path.join(d, "out.png")], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("png 바꾸기 실패: " + r.stderr[-300:])
    with open(os.path.join(d, "source.txt"), "w") as f:
        f.write(found[-1] + "\n")


def draw(d, prompt, refs):
    (agy_draw if ARTIST == "agy" else codex_draw)(d, prompt, refs)


def cut(key, rows, labels, src, outd):
    r = subprocess.run([PY, CUT, key, str(rows), ",".join(labels), src, outd], capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not all(os.path.exists(os.path.join(outd, f"{x}.png")) for x in labels):
        raise RuntimeError("자르기 실패: " + (r.stderr or r.stdout)[-400:])


def grid_cut(key, src, tmp):
    """조각끼리 붙어서 자르기가 실패할 때: 3x2 칸으로 먼저 나눈 뒤 칸마다 하나씩 자른다."""
    r = subprocess.run([PY, "-c", (
        "import sys;from PIL import Image;im=Image.open(sys.argv[1]);W,H=im.size;"
        "[im.crop((c*W//3,r*H//2,(c+1)*W//3,(r+1)*H//2)).save(f'{sys.argv[2]}/cell{r*3+c}.png') for r in range(2) for c in range(3)]"),
        src, tmp], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("칸 나누기 실패: " + r.stderr[-300:])
    meta = {}
    for i, pose in enumerate(ar.POSES):
        one = os.path.join(tmp, f"one_{pose}")
        cut(key, 1, [pose], os.path.join(tmp, f"cell{i}.png"), one)
        shutil.copy2(os.path.join(one, f"{pose}.png"), os.path.join(tmp, f"{pose}.png"))
        meta.update(json.load(open(os.path.join(one, "sheet.json"), encoding="utf-8")))
    with open(os.path.join(tmp, "sheet.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)


def make_sheet(c, force=False, reuse=False):
    key, title, gender, look, work = c
    outd = os.path.join(WEB_ART, key)
    if os.path.exists(os.path.join(outd, "idle.png")) and not force:
        return f"건너뜀 {key}"
    d = os.path.join(RAW, key)
    reuse = reuse and os.path.exists(os.path.join(d, "out.png"))
    if os.path.isdir(d) and not reuse:
        shutil.rmtree(d)
    os.makedirs(d, exist_ok=True)
    prompt = SHEET_PROMPT.format(gender=gender, gender_ko="male" if gender == "boy" else "female", look=look, work=work)
    with open(os.path.join(d, "prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt)
    if not reuse:
        log(f"그리기 시작 {key} ({title}) — {ARTIST}")
        draw(d, prompt, STYLE_REFS)
    tmp = os.path.join(d, "cut")
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        cut(key, 2, ar.POSES, os.path.join(d, "out.png"), tmp)
    except RuntimeError as e:
        log(f"{key}: 통째 자르기 실패 → 칸마다 자르기 ({str(e).splitlines()[0][:60]})")
        os.makedirs(tmp, exist_ok=True)
        grid_cut(key, os.path.join(d, "out.png"), tmp)
    os.makedirs(outd, exist_ok=True)
    meta = json.load(open(os.path.join(tmp, "sheet.json"), encoding="utf-8"))
    old = os.path.join(outd, "sheet.json")
    old = json.load(open(old, encoding="utf-8")) if os.path.exists(old) else {}
    extras = [p for p in ar.EXTRA_POSES if os.path.exists(os.path.join(outd, p + ".png"))]
    if reuse:
        # 같은 그림을 다시 자른 것뿐이면 덤 포즈는 그대로 맞다 → 그 크기 정보를 살린다
        meta.update({p: old[p] for p in extras if p in old})
    else:
        # 새로 그렸으면 덤 포즈는 옛 얼굴이다 → 지우고 다시 그리게 알린다 (남기면 다른 캐릭터 포즈가 섞인다)
        for p in extras:
            os.remove(os.path.join(outd, p + ".png"))
        if extras:
            log(f"{key}: 새 그림이라 옛 덤 포즈 {len(extras)}장을 지웠습니다 → poses {key} 로 다시 그리세요")
    for x in ar.POSES:
        shutil.copy2(os.path.join(tmp, f"{x}.png"), os.path.join(outd, f"{x}.png"))
    with open(os.path.join(outd, "sheet.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    with open(os.path.join(outd, "about.json"), "w", encoding="utf-8") as f:
        json.dump({"name": title, "desc": f"{title} 주민 캐릭터 ({'남자' if gender == 'boy' else '여자'}). {work}",
                   "made": int(time.time()), "style": "default"}, f, ensure_ascii=False, indent=1)
    return f"완료 {key}"


def make_pose(key, pose, force=False):
    """덤 포즈 한 장: artist._bake_pose 와 같은 프롬프트·크기 맞춤을 web/art/<key>/ 에 한다."""
    cd = os.path.join(WEB_ART, key)
    if os.path.exists(os.path.join(cd, pose + ".png")) and not force:
        return f"건너뜀 {key}/{pose}"
    desc, ratio = ar.EXTRA_POSES[pose]
    about = json.load(open(os.path.join(cd, "about.json"), encoding="utf-8")) if os.path.exists(os.path.join(cd, "about.json")) else {}
    # 그 캐릭터를 그린 화풍으로 (artist._bake_pose 와 같다). 기본 문구가 붙으면 짱구풍 캐릭터가 파스텔 RPG 로 바뀐다
    tail = ar.POSE_TAIL.replace(ar.STYLE, ar.style_text(about.get("style")))
    prompt = ar.POSE_BASE + desc + tail + (NON_HUMAN if "NON-HUMAN" in about.get("desc", "") else "")
    d = os.path.join(RAW, f"{key}_{pose}")
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d)
    ref = os.path.join(d, "ref.png")
    shutil.copy2(os.path.join(cd, "idle.png"), ref)
    with open(os.path.join(d, "prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt)
    log(f"포즈 그리기 시작 {key}/{pose} — {ARTIST}")
    draw(d, prompt, [ref])
    tmp = os.path.join(d, "cut")
    cut(key, 1, [pose], os.path.join(d, "out.png"), tmp)
    piece = os.path.join(tmp, pose + ".png")
    with SHEET_LOCK:   # 포즈를 여럿 동시에 그리면 sheet.json 읽고-고치고-쓰기가 서로 덮어쓴다
        return _merge_pose(key, pose, cd, tmp, piece, ratio)


WALK_PROMPT = (
    "Exactly TWO isolated full body sprites side by side, evenly spaced on a wide 2:1 canvas, on a perfectly flat pure "
    "green chroma-key background (#00FF00) with no shadows, no text, no letters, no frame, no watermark. Draw the SAME "
    "character as in the attached reference image — same face, hair, outfit, colors, accessories, same art style, same "
    "chibi proportions and same head size. Both sprites are a smooth two-frame walk cycle seen from the side, the whole "
    "body and face turned toward the RIGHT: left sprite = mid-stride with the LEFT foot forward and the right arm swinging "
    "forward; right sprite = mid-stride with the RIGHT foot forward and the left arm swinging forward. Hands are empty and "
    "swing naturally (no held items). Same height, same scale and feet on the same baseline in both sprites, complete "
    "silhouettes with no cropping, ample gap between them. Do NOT use bright pure green on the character. ")


def make_walk(key):
    """걷기 두 칸(walkA·walkB)만 서 있는 그림을 보고 다시 그린다. 두 칸을 한 장에 그려야 얼굴·크기가 서로 맞는다."""
    cd = os.path.join(WEB_ART, key)
    about = json.load(open(os.path.join(cd, "about.json"), encoding="utf-8")) if os.path.exists(os.path.join(cd, "about.json")) else {}
    prompt = WALK_PROMPT + ar.style_text(about.get("style")) + (NON_HUMAN if "NON-HUMAN" in about.get("desc", "") else "")
    d = os.path.join(RAW, f"{key}_walk")
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d)
    ref = os.path.join(d, "ref.png")
    shutil.copy2(os.path.join(cd, "idle.png"), ref)
    with open(os.path.join(d, "prompt.txt"), "w", encoding="utf-8") as f:
        f.write(prompt)
    log(f"걷기 그리기 시작 {key} — {ARTIST}")
    draw(d, prompt, [ref])
    tmp = os.path.join(d, "cut")
    cut(key, 1, ["walkA", "walkB"], os.path.join(d, "out.png"), tmp)
    with SHEET_LOCK:
        for pose in ("walkA", "walkB"):
            _merge_pose(key, pose, cd, tmp, os.path.join(tmp, pose + ".png"), 1.0)
    return f"완료 {key}/walk"


def _merge_pose(key, pose, cd, tmp, piece, ratio):
    meta = json.load(open(os.path.join(cd, "sheet.json"), encoding="utf-8"))
    sm = json.load(open(os.path.join(tmp, "sheet.json"), encoding="utf-8")).get(pose) or {}
    ih = (meta.get("idle") or {}).get("h")
    if ih and sm.get("h"):
        # 따로 그린 그림이라 크기가 제각각 → 서 있는 그림 키에 맞춘다 (앉으면 낮게, 팔 들면 조금 높게)
        th = int(ih * ratio)
        plat.reencode_image(piece, piece, "png", height=th)
        sm = {"w": int(round(sm["w"] * th / sm["h"])), "h": th}
    shutil.copy2(piece, os.path.join(cd, pose + ".png"))
    meta[pose] = sm
    with open(os.path.join(cd, "sheet.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    return f"완료 {key}/{pose}"


def run_all(jobs, workers):
    ok, bad = [], []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(fn, *a): a for fn, a in jobs}
        for fu in futs:
            try:
                msg = fu.result()
                ok.append(msg)
                log(msg)
            except Exception as e:
                bad.append(f"{futs[fu][0] if not isinstance(futs[fu][0], tuple) else futs[fu][0][0]}: {e}")
                log("실패 " + bad[-1])
    print(f"\n끝: 성공 {len(ok)}, 실패 {len(bad)}")
    for b in bad:
        print("  실패", b)
    return not bad


def main():
    a = sys.argv[1:]
    global ARTIST
    force, reuse = "--force" in a, "--reuse" in a
    if "--artist" in a:
        ARTIST = a[a.index("--artist") + 1]
        if ARTIST not in ("codex", "agy"):
            sys.exit("--artist 는 codex 또는 agy")
    workers = int(a[a.index("--workers") + 1]) if "--workers" in a else 3
    names = [x for i, x in enumerate(a[1:], 1) if not x.startswith("--") and a[i - 1] not in ("--workers", "--artist")]
    if not a or a[0] not in ("sheets", "poses", "walk"):
        sys.exit(__doc__)
    if not os.path.exists(PY):
        sys.exit(f"자르기 파이썬이 없습니다: cd art && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt")
    if a[0] == "sheets":
        pick = [c for c in CHARS if not names or c[0] in names]
        if names and len(pick) != len(names):
            sys.exit("모르는 이름: " + ", ".join(set(names) - {c[0] for c in CHARS}))
        ok = run_all([(make_sheet, (c, force, reuse)) for c in pick], workers)
    elif a[0] == "walk":
        if not names:
            sys.exit(__doc__)
        ok = run_all([(make_walk, (k,)) for k in names], workers)
    else:
        if not names:
            sys.exit(__doc__)
        key, poses = names[0], names[1:] or list(ar.EXTRA_POSES)
        ok = run_all([(make_pose, (key, p, force)) for p in poses], workers)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
