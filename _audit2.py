# -*- coding: utf-8 -*-
import ast, re, pathlib

ROOT = pathlib.Path(r"D:\dsh_work\FPCInspect")
files = [p for p in list(ROOT.glob("core/*.py")) + list(ROOT.glob("ui/*.py")) +
         list(ROOT.glob("ui/qml_bridge/*.py")) + [ROOT/"app.py", ROOT/"app_qml.py", ROOT/"config.py"] if p.exists()]
print("--- 疑似未使用导入 ---")
hits = 0
for f in files:
    src = f.read_text(encoding="utf-8")
    try:
        tree = ast.parse(src)
    except Exception:
        continue
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported.append((a.asname or a.name.split(".")[0], node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            for a in node.names:
                if a.name == "*":
                    continue
                imported.append((a.asname or a.name, node.lineno))
    body = re.sub(r"^\s*(from|import)\s.*$", "", src, flags=re.M)
    for name, ln in imported:
        if not re.search(r"\b%s\b" % re.escape(name), body):
            hits += 1
            print("%s:%d  %s" % (f.relative_to(ROOT), ln, name))
print("合计:", hits)
