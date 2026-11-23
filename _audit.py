# -*- coding: utf-8 -*-
import io, re, tokenize, pathlib, collections

ROOT = pathlib.Path(r"D:\dsh_work\FPCInspect")
files = sorted(list(ROOT.glob("core/*.py")) + list(ROOT.glob("ui/*.py")) +
               list(ROOT.glob("ui/qml_bridge/*.py")) + [ROOT / "app.py", ROOT / "app_qml.py", ROOT / "config.py"])

rows = []
for f in files:
    if not f.exists():
        continue
    src = f.read_text(encoding="utf-8")
    lines = src.splitlines()
    comment_lines = 0
    doc_lines = 0
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
        prev_was_doc = False
        for t in toks:
            if t.type == tokenize.COMMENT:
                comment_lines += 1
            elif t.type == tokenize.STRING and not prev_was_doc:
                span = t.end[0] - t.start[0] + 1
                if span >= 1 and ('"""' in t.string or "'''" in t.string):
                    doc_lines += span
    except Exception:
        pass
    total = len(lines)
    code = total - comment_lines - doc_lines
    rows.append((str(f.relative_to(ROOT)), total, comment_lines, doc_lines, max(code, 0)))

rows.sort(key=lambda r: -r[1])
print("%-28s %6s %6s %6s %6s" % ("file", "total", "cmt", "doc", "code"))
for r in rows:
    print("%-28s %6d %6d %6d %6d" % r)

# 注释与紧随其后的代码高度重复的候选
print("\n--- 可能的重复注释 ---")
dup = 0
for f in files:
    if not f.exists():
        continue
    lines = f.read_text(encoding="utf-8").splitlines()
    for i in range(len(lines) - 1):
        s = lines[i].strip()
        if not s.startswith("#") or s.startswith("#!") or len(s) < 8:
            continue
        body = s.lstrip("#").strip().lower()
        nxt = lines[i + 1].strip().lower()
        if not body or not nxt:
            continue
        a = re.sub(r"[^\w\u4e00-\u9fff]", "", body)
        b = re.sub(r"[^\w\u4e00-\u9fff]", "", nxt.split("(")[0])
        if a and b and (a in b or b in a) and len(a) >= 4:
            dup += 1
            if dup <= 12:
                print("%s:%d  # %s  ||  %s" % (f.relative_to(ROOT), i + 1, body[:40], nxt[:50]))
print("候选总数:", dup)
