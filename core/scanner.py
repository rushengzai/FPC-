from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import config

VERSION_RE = re.compile(r"^([A-Z])(\d+)$", re.IGNORECASE)


@dataclass
class ModelFiles:
    model: str
    version: str
    root: Path
    jg: list[Path] = field(default_factory=list)
    gerber: list[Path] = field(default_factory=list)
    drl: list[Path] = field(default_factory=list)


def _version_key(name: str):
    m = VERSION_RE.match(name)
    if m:
        return (m.group(1).upper(), int(m.group(2)))
    return None


def _latest_version(model_dir: Path) -> Path | None:
    versions = []
    for child in model_dir.iterdir():
        if not child.is_dir():
            continue
        key = _version_key(child.name)
        if key:
            versions.append((key, child))
    if not versions:
        return None
    return max(versions, key=lambda t: t[0])[1]


def _has_data_dirs(p: Path) -> bool:
    return any((p / d).is_dir() for d in ("JG", "GERBER", "DRL"))


def layer_tokens(name: str) -> set[str]:
    """提取 JG 文件名中的层别 token，避免把 contact 等普通单词误判成 CT。"""
    stem = name[:-4].lower() if name.lower().endswith(".dxf") else name.lower()
    parts = [part for part in re.split(r"[^a-z0-9]+", stem) if part]
    tokens = set(parts)
    for part in parts:
        if part in {"sct", "scb", "sym1", "sym2"}:
            tokens.add(part[1:])
    for index, part in enumerate(parts[:-1]):
        if part in {"ym", "sym"} and parts[index + 1] in {"1", "2"}:
            tokens.add("ym" + parts[index + 1])
        if part == "emi" and parts[index + 1] in {"top", "bottom", "t", "b"}:
            side = parts[index + 1]
            tokens.add("emi-" + ("top" if side in {"top", "t"} else "bottom"))
    return tokens


def is_gko_name(name: str) -> bool:
    """GKO 文件 token，可接受 gko、gko1、gko2 等编号变体。"""
    return any(token == "gko" or re.fullmatch(r"gko\d+", token)
               for token in layer_tokens(name))


def _is_excluded_gerber(path: Path) -> bool:
    """GKO 外形叠加层不进入 Gerber 检查列表。"""
    return is_gko_name(path.stem) and bool(layer_tokens(path.stem) & {"gtl", "gbl"})


def _collect_one(model: str, ver_dir: Path) -> ModelFiles:
    mf = ModelFiles(model=model, version=ver_dir.name, root=ver_dir)
    jg_dir = ver_dir / "JG"
    if jg_dir.is_dir():
        mf.jg = sorted(p for p in jg_dir.glob("*") if p.suffix.lower() == config.JG_EXT and p.is_file())
    gerber_dir = ver_dir / "GERBER"
    if gerber_dir.is_dir():
        mf.gerber = sorted(
            p for p in gerber_dir.rglob("*")
            if p.suffix.lower() == config.GERBER_EXT
            and p.is_file()
            and not _is_excluded_gerber(p)
        )
    drl_dir = ver_dir / "DRL"
    if drl_dir.is_dir():
        mf.drl = sorted(p for p in drl_dir.rglob("*") if p.suffix.lower() == config.DRILL_EXT and p.is_file())
    return mf


def collect_models(root: Path) -> list[ModelFiles]:
    r"""支持三种路径：
    1) 版本目录（含 JG/GERBER/DRL），如 ...\2S43142A0-S\A0
    2) 料号目录（含版本子目录），如 ...\2S43142A0-S
    3) 上级目录（含多个料号），如桌面
    """
    result: list[ModelFiles] = []
    if not root.is_dir():
        return result

    candidates: list[tuple[str, Path]] = []
    if _has_data_dirs(root):
        candidates.append((root.parent.name, root))
    else:
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            if child.name.startswith(".") or child.name in ("A0模板",):
                continue
            if _has_data_dirs(child):
                candidates.append((child.parent.name, child))
            else:
                ver = _latest_version(child)
                if ver is not None:
                    candidates.append((child.name, ver))

    for model, ver_dir in candidates:
        mf = _collect_one(model, ver_dir)
        if mf.jg or mf.gerber or mf.drl:
            result.append(mf)
    return result
