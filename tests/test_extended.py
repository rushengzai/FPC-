"""P1-28 / P1-33：目录扫描识别与监控快照纯逻辑测试。

- core.scanner.collect_models：版本目录 / 料号目录 / 上级目录三种入口，
  A0模板与隐藏目录跳过，版本选择（B0/C0 优先、A1/A2/A10 取数值最新）。
- ui.monitor：FileStamp / SnapshotEntry / plan_snapshot / MonitorState /
  prime_state / collect_snapshot 的差异计算，不启动 QApplication。

所有用例都用临时目录造小型文件，不依赖桌面上的真实样例。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from core.scanner import ModelFiles, _latest_version, collect_models

try:
    from ui import monitor
    MONITOR_IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - 环境缺少 PySide2 时整体跳过监控用例
    monitor = None
    MONITOR_IMPORT_ERROR = exc

try:
    from ui.monitor_service import MonitorService
    MONITOR_SERVICE_IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - 与 ui.monitor 同源
    MonitorService = None
    MONITOR_SERVICE_IMPORT_ERROR = exc

MONITOR_REQUIRED = unittest.skipUnless(
    monitor is not None, "ui.monitor 不可用：%s" % (MONITOR_IMPORT_ERROR,))
MONITOR_SERVICE_REQUIRED = unittest.skipUnless(
    MonitorService is not None,
    "ui.monitor_service 不可用：%s" % (MONITOR_SERVICE_IMPORT_ERROR,))


def _touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii")
    return path


def _layout(models) -> list:
    return [(m.model, m.version) for m in models]


class TestCollectModels(unittest.TestCase):
    """P1-28：collect_models 的三种输入路径与版本选择规则。"""

    def test_version_dir_collects_all_three_kinds(self):
        with tempfile.TemporaryDirectory() as td:
            ver = Path(td) / "2S43142A0-S" / "A0"
            jg = _touch(ver / "JG" / "a.dxf")
            gbr = _touch(ver / "GERBER" / "inner" / "b.gbr")
            drl = _touch(ver / "DRL" / "1-1" / "c.drl")

            models = collect_models(ver)

            self.assertEqual(len(models), 1)
            mf = models[0]
            self.assertEqual((mf.model, mf.version), ("2S43142A0-S", "A0"))
            self.assertEqual(mf.root, ver)
            self.assertEqual(mf.jg, [jg])
            self.assertEqual(mf.gerber, [gbr])
            self.assertEqual(mf.drl, [drl])

    def test_model_dir_returns_each_version(self):
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "M1"
            for version in ("A0", "B0", "C0"):
                _touch(model / version / "JG" / (version + ".dxf"))

            models = collect_models(model)

            self.assertEqual(_layout(models), [("M1", "A0"), ("M1", "B0"), ("M1", "C0")])
            self.assertEqual([m.root.name for m in models], ["A0", "B0", "C0"])

    def test_parent_dir_picks_newest_numeric_version(self):
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "M1"
            for version in ("A1", "A2", "A10"):
                _touch(model / version / "JG" / (version + ".dxf"))

            models = collect_models(Path(td))

            self.assertEqual(_layout(models), [("M1", "A10")])

    def test_parent_dir_prefers_letter_prefixed_versions(self):
        with tempfile.TemporaryDirectory() as td:
            for name, versions in (("M2", ("A0", "B0")), ("M3", ("A0", "B0", "C0"))):
                for version in versions:
                    _touch(Path(td) / name / version / "JG" / (version + ".dxf"))

            got = {m.model: m.version for m in collect_models(Path(td))}

            self.assertEqual(got, {"M2": "B0", "M3": "C0"})

    def test_parent_dir_skips_template_and_hidden_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _touch(root / "A0模板" / "JG" / "template.dxf")
            _touch(root / ".cache" / "JG" / "hidden.dxf")
            _touch(root / "M5" / "A0" / "JG" / "real.dxf")

            models = collect_models(root)

            self.assertEqual(_layout(models), [("M5", "A0")])

    def test_model_dir_with_empty_data_dirs_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "M1" / "A0" / "JG").mkdir(parents=True)
            (root / "M2" / "B0" / "GERBER").mkdir(parents=True)

            self.assertEqual(collect_models(root), [])

    def test_nested_dirs_and_case_insensitive_suffixes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ver = root / "M4" / "A0"
            jg = _touch(ver / "JG" / "UPPER.DXF")
            gbr = _touch(ver / "GERBER" / "deep" / "board.gbr")
            drl = _touch(ver / "DRL" / "deep" / "holes.DRL")
            _touch(ver / "JG" / "ignore.txt")

            models = collect_models(root)

            self.assertEqual(_layout(models), [("M4", "A0")])
            mf = models[0]
            self.assertEqual(mf.jg, [jg])
            self.assertEqual(mf.gerber, [gbr])
            self.assertEqual(mf.drl, [drl])

    def test_latest_version_ignores_non_version_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "M1"
            for version in ("A0", "B0", "C0"):
                (model / version / "JG").mkdir(parents=True)
            empty = Path(td) / "empty"
            empty.mkdir()

            self.assertEqual(_latest_version(model), model / "C0")
            self.assertIsNone(_latest_version(empty))

    def test_missing_root_returns_empty(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(collect_models(Path(td) / "missing"), [])


@MONITOR_REQUIRED
class TestMonitorEntryAndStamp(unittest.TestCase):
    """P1-33：指纹与快照条目。"""

    def test_file_stamp_from_stat_uses_ns_and_size(self):
        st = SimpleNamespace(st_mtime_ns=1_600_000_000_123_456_789, st_size=4096)

        stamp = monitor.FileStamp.from_stat(st)

        self.assertEqual(stamp, monitor.FileStamp(1_600_000_000_123_456_789, 4096))
        self.assertEqual((stamp.mtime_ns, stamp.size), (1_600_000_000_123_456_789, 4096))

    def test_snapshot_entry_item_converts_all_drl_to_list(self):
        drl = (Path("b.drl"), Path("c.drl"))
        entry = monitor.SnapshotEntry(
            model="M", version="A0", path=Path("x.dxf"), kind="jg",
            all_drl=drl, stamp=monitor.FileStamp(1, 2))

        item = entry.item()

        self.assertEqual(item[:4], ("M", "A0", Path("x.dxf"), "jg"))
        self.assertEqual(item[4], [Path("b.drl"), Path("c.drl")])
        self.assertIsInstance(item[4], list)


@MONITOR_REQUIRED
class TestMonitorPlanSnapshot(unittest.TestCase):
    """P1-33：plan_snapshot 的增量与稳定性判定。"""

    def _snapshot(self, stamps):
        return {
            key: monitor.SnapshotEntry(
                model="M", version="A0", path=Path(key), kind="jg",
                all_drl=(), stamp=stamp)
            for key, stamp in stamps.items()
        }

    def test_new_file_waits_for_second_snapshot(self):
        stamp = monitor.FileStamp(10, 1)
        snapshot = self._snapshot({"a.dxf": stamp})

        plan = monitor.plan_snapshot({}, {}, snapshot)

        self.assertEqual(plan.items, [])
        self.assertEqual(plan.stamps, {})
        self.assertEqual(plan.pending, {"a.dxf": stamp})
        self.assertEqual(plan.removed, [])
        self.assertEqual(plan.total, 1)

    def test_stable_file_in_two_snapshots_is_checked(self):
        stamp = monitor.FileStamp(10, 1)
        snapshot = self._snapshot({"a.dxf": stamp})

        plan = monitor.plan_snapshot({}, {"a.dxf": stamp}, snapshot)

        self.assertEqual(plan.items, [snapshot["a.dxf"].item()])
        self.assertEqual(plan.stamps, {"a.dxf": stamp})
        self.assertEqual(plan.pending, {"a.dxf": stamp})  # 检查成功后由 mark_checked 清理

    def test_known_unchanged_file_is_skipped(self):
        stamp = monitor.FileStamp(10, 1)
        snapshot = self._snapshot({"a.dxf": stamp})

        plan = monitor.plan_snapshot({"a.dxf": stamp}, {}, snapshot)

        self.assertEqual(plan.items, [])
        self.assertEqual(plan.stamps, {})
        self.assertEqual(plan.pending, {})
        self.assertEqual(plan.total, 1)

    def test_changed_known_file_goes_back_to_pending(self):
        old = monitor.FileStamp(10, 1)
        new = monitor.FileStamp(20, 2)
        snapshot = self._snapshot({"a.dxf": new})

        plan = monitor.plan_snapshot({"a.dxf": old}, {}, snapshot)

        self.assertEqual(plan.items, [])
        self.assertEqual(plan.pending, {"a.dxf": new})

    def test_changed_pending_file_waits_again(self):
        old = monitor.FileStamp(10, 1)
        new = monitor.FileStamp(12, 3)
        snapshot = self._snapshot({"a.dxf": new})

        plan = monitor.plan_snapshot({}, {"a.dxf": old}, snapshot)

        self.assertEqual(plan.items, [])
        self.assertEqual(plan.pending, {"a.dxf": new})

    def test_removed_known_file_is_reported(self):
        stay = monitor.FileStamp(10, 1)
        gone = monitor.FileStamp(11, 2)
        retry = monitor.FileStamp(12, 3)
        snapshot = self._snapshot({"stay.dxf": stay})

        plan = monitor.plan_snapshot(
            {"gone.dxf": gone, "stay.dxf": stay}, {"retry.dxf": retry}, snapshot)

        self.assertEqual(plan.removed, ["gone.dxf"])
        self.assertEqual(plan.pending, {})
        self.assertEqual(plan.items, [])

    def test_mixed_snapshot_counts_and_plan(self):
        known_stamp = monitor.FileStamp(1, 1)
        stable_stamp = monitor.FileStamp(2, 2)
        new_stamp = monitor.FileStamp(3, 3)
        snapshot = self._snapshot({
            "known.dxf": known_stamp,
            "stable.dxf": stable_stamp,
            "new.dxf": new_stamp,
        })

        plan = monitor.plan_snapshot(
            {"known.dxf": known_stamp}, {"stable.dxf": stable_stamp}, snapshot)

        self.assertEqual(plan.total, 3)
        self.assertEqual(len(plan.items), 1)
        self.assertEqual(plan.items[0][2], Path("stable.dxf"))
        self.assertEqual(set(plan.pending), {"stable.dxf", "new.dxf"})
        self.assertEqual(plan.removed, [])


@MONITOR_REQUIRED
class TestMonitorState(unittest.TestCase):
    """P1-33：known/pending 状态迁移。"""

    def test_apply_plan_removes_known_and_replaces_pending(self):
        a = monitor.FileStamp(1, 1)
        b = monitor.FileStamp(2, 2)
        c = monitor.FileStamp(3, 3)
        d = monitor.FileStamp(4, 4)
        state = monitor.MonitorState(known={"a": a, "b": b}, pending={"c": c})
        plan = monitor.MonitorPlan(pending={"d": d}, removed=["a"])

        state.apply_plan(plan)

        self.assertEqual(state.known, {"b": b})
        self.assertEqual(state.pending, {"d": d})

    def test_mark_checked_writes_known_and_clears_matching_pending(self):
        stamp = monitor.FileStamp(10, 1)
        state = monitor.MonitorState(pending={"a": stamp})

        state.mark_checked("a", stamp)

        self.assertEqual(state.known, {"a": stamp})
        self.assertEqual(state.pending, {})

    def test_mark_checked_keeps_pending_with_other_stamp(self):
        older = monitor.FileStamp(10, 1)
        newer = monitor.FileStamp(20, 2)
        state = monitor.MonitorState(pending={"a": newer})

        state.mark_checked("a", older)

        self.assertEqual(state.known, {"a": older})
        self.assertEqual(state.pending, {"a": newer})

    def test_reset_and_copies_are_independent(self):
        a = monitor.FileStamp(1, 1)
        b = monitor.FileStamp(2, 2)
        state = monitor.MonitorState(known={"a": a}, pending={"b": b})

        known_copy = state.known_copy()
        pending_copy = state.pending_copy()
        known_copy["x"] = a
        pending_copy["y"] = b

        self.assertEqual(state.known, {"a": a})
        self.assertEqual(state.pending, {"b": b})

        state.reset()

        self.assertEqual(state.known, {})
        self.assertEqual(state.pending, {})


@MONITOR_REQUIRED
class TestPrimeState(unittest.TestCase):
    """P1-33：启动基线只把历史文件放进 known，近期文件等下一张快照。"""

    def test_old_files_go_known_and_recent_go_pending(self):
        now_ns = 1_000_000_000_000_000_000
        old = monitor.FileStamp(now_ns - 3600 * 10 ** 9, 10)
        recent = monitor.FileStamp(now_ns - 60 * 10 ** 9, 10)
        boundary = monitor.FileStamp(now_ns - 600 * 10 ** 9, 10)  # 正好 10 分钟，算近期
        snapshot = {
            "old": monitor.SnapshotEntry("M", "A0", Path("old.dxf"), "jg", (), old),
            "recent": monitor.SnapshotEntry("M", "A0", Path("recent.dxf"), "jg", (), recent),
            "boundary": monitor.SnapshotEntry("M", "A0", Path("boundary.dxf"), "jg", (), boundary),
        }
        state = monitor.MonitorState()

        count = monitor.prime_state(state, snapshot, recent_minutes=10, now_ns=now_ns)

        self.assertEqual(count, 2)
        self.assertEqual(state.known, {"old": old})
        self.assertEqual(state.pending, {"recent": recent, "boundary": boundary})

    def test_prime_state_resets_previous_state(self):
        now_ns = 1_000_000_000_000_000_000
        old = monitor.FileStamp(now_ns - 3600 * 10 ** 9, 10)
        snapshot = {
            "old": monitor.SnapshotEntry("M", "A0", Path("old.dxf"), "jg", (), old),
        }
        stale = monitor.FileStamp(1, 1)
        state = monitor.MonitorState(known={"stale": stale}, pending={"stale2": stale})

        monitor.prime_state(state, snapshot, recent_minutes=10, now_ns=now_ns)

        self.assertEqual(state.known, {"old": old})
        self.assertEqual(state.pending, {})


@MONITOR_REQUIRED
class TestCollectSnapshot(unittest.TestCase):
    """P1-33：collect_snapshot 把扫描结果转成带指纹的条目。"""

    def _build_tree(self, td):
        ver = Path(td) / "M1" / "A0"
        jg = _touch(ver / "JG" / "a.dxf", "a")
        gbr = _touch(ver / "GERBER" / "sub" / "b.gbr", "bb")
        drl = _touch(ver / "DRL" / "c.drl", "ccc")
        return ver.parent, jg, gbr, drl

    def test_entries_carry_model_kind_and_stamp(self):
        with tempfile.TemporaryDirectory() as td:
            model_dir, jg, gbr, drl = self._build_tree(td)

            snapshot, diagnostics = monitor.collect_snapshot(model_dir)

            self.assertEqual(diagnostics, [])
            self.assertEqual(set(snapshot), {str(jg), str(gbr), str(drl)})
            entry = snapshot[str(jg)]
            self.assertEqual((entry.model, entry.version, entry.kind), ("M1", "A0", "jg"))
            self.assertEqual(entry.path, jg)
            self.assertEqual(entry.all_drl, (drl,))
            self.assertEqual(entry.stamp, monitor.FileStamp.from_stat(jg.stat()))
            self.assertEqual(entry.stamp.size, 1)
            self.assertEqual(snapshot[str(gbr)].kind, "gerber")
            self.assertEqual(snapshot[str(drl)].kind, "drl")
            self.assertEqual(snapshot[str(drl)].all_drl, (drl,))

    def test_stat_failure_goes_to_diagnostics_not_entries(self):
        """P2-5.2：stat 失败的文件必须进 diagnostics，不能静默消失。"""
        with tempfile.TemporaryDirectory() as td:
            model_dir, jg, gbr, drl = self._build_tree(td)
            mf = ModelFiles(model="M1", version="A0", root=model_dir / "A0",
                            jg=[jg], gerber=[gbr], drl=[drl])
            real_stat = Path.stat

            def flaky_stat(path, *args, **kwargs):
                if path == gbr:
                    raise OSError(13, "Permission denied")
                return real_stat(path, *args, **kwargs)

            with mock.patch.object(monitor, "collect_models", return_value=[mf]), \
                    mock.patch.object(Path, "stat", flaky_stat):
                entries, diagnostics = monitor.collect_snapshot(model_dir)

            self.assertEqual(set(entries), {str(jg), str(drl)})
            self.assertEqual([str(path) for path, _reason in diagnostics], [str(gbr)])
            self.assertIn("无法读取文件状态", diagnostics[0][1])

    def test_missing_root_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                monitor.collect_snapshot(Path(td) / "missing")

    def test_cancel_raises_monitor_cancelled(self):
        with tempfile.TemporaryDirectory() as td:
            model_dir, _jg, _gbr, _drl = self._build_tree(td)

            with self.assertRaises(monitor.MonitorCancelled):
                monitor.collect_snapshot(model_dir, should_cancel=lambda: True)

    def test_jg_stamp_includes_board_and_pair_dependencies(self):
        with tempfile.TemporaryDirectory() as td:
            ver = Path(td) / "M1" / "A0"
            ct = _touch(ver / "JG" / "M1-ct.dxf", "ct")
            cb = _touch(ver / "JG" / "M1-cb.dxf", "cb")
            gko = _touch(ver / "JG" / "M1-gko.dxf", "gko")

            before, diagnostics = monitor.collect_snapshot(ver.parent)
            self.assertEqual(diagnostics, [])
            ct_deps = before[str(ct)].stamp.deps
            self.assertTrue(any(dep[0] == "board" and dep[1] == str(gko) for dep in ct_deps))
            self.assertTrue(any(dep[0] == "pair" and dep[1] == str(cb) for dep in ct_deps))

            known = {key: entry.stamp for key, entry in before.items()}
            gko.write_text("changed", encoding="ascii")
            after, diagnostics = monitor.collect_snapshot(ver.parent)
            self.assertEqual(diagnostics, [])

            first = monitor.plan_snapshot(known, {}, after)
            second = monitor.plan_snapshot(known, first.pending, after)
            checked_paths = {item[2] for item in second.items}
            self.assertIn(ct, checked_paths)
            self.assertIn(cb, checked_paths)


@MONITOR_REQUIRED
class TestMonitorScanWorkerDiagnostics(unittest.TestCase):
    """P2-5.2：后台快照线程要把 diagnostics 原样带进 bundle（含 prime 路径）。"""

    def test_prime_run_carries_snapshot_diagnostics(self):
        worker = monitor.MonitorScanWorker("root", prime=True, scan_id=7)
        captured = {}

        def on_finished(scan_id, bundle):
            captured["scan_id"] = scan_id
            captured["bundle"] = bundle

        worker.finished.connect(on_finished)
        diagnostics = [(Path("bad.dxf"), "无法读取文件状态：拒绝访问")]
        with mock.patch.object(monitor, "collect_snapshot",
                               return_value=({}, diagnostics)):
            worker.run()

        self.assertEqual(captured["scan_id"], 7)
        self.assertEqual(captured["bundle"].diagnostics, diagnostics)
        self.assertIsNone(captured["bundle"].plan)


class _FakeScans:
    """MonitorService 用到的扫描调度器最小替身。"""

    def __init__(self):
        self.busy = False
        self.active_scan = 1
        self.task_kind = "monitor-tick"
        self.launched = None

    def next_scan_id(self):
        return 1

    def launch(self, worker, kind, on_ok, on_fail):
        self.launched = (worker, kind)
        return True

    def finish(self):
        pass


class _FakeStatusBar:
    def __init__(self):
        self.messages = []

    def showMessage(self, message):
        self.messages.append(message)


class _FakeResults:
    def __init__(self):
        self.batches = []

    def append(self, results, incremental=False):
        self.batches.append(list(results))


class _FakeMonitorHost:
    """只实现 MonitorService 会碰到的界面接口，避免启动 QApplication。"""

    def __init__(self):
        self._shutting_down = False
        self.path_edit = SimpleNamespace(text=lambda: "D:/scan")
        self.summary = SimpleNamespace(setText=lambda _text: None)
        self.preview = SimpleNamespace(setText=lambda _text: None)
        self.ship_combo = SimpleNamespace(currentData=lambda: False)
        self._preview_dir = "D:/tmp/preview"
        self._results = _FakeResults()
        self._status = _FakeStatusBar()
        self.balloons = []
        self.bad_notified = []

    def statusBar(self):
        return self._status

    def _show_loading(self, _message):
        pass

    def _hide_loading(self):
        pass

    def _tray_balloon(self, title, msg, icon=None, msecs=3000):
        self.balloons.append((title, msg))

    def _notify_bad_results(self, results):
        self.bad_notified.append(list(results))


@MONITOR_SERVICE_REQUIRED
class TestMonitorServiceDiagnostics(unittest.TestCase):
    """P2-5.2：读取失败在状态栏提示，error 结果单独聚合气泡。"""

    def _make(self):
        host = _FakeMonitorHost()
        scans = _FakeScans()
        svc = MonitorService(host, scans, SimpleNamespace(interval=lambda: 10000))
        svc.active = True
        svc.first_tick_done = True
        return svc, host

    def test_snapshot_diagnostics_show_in_status_bar(self):
        svc, host = self._make()
        bundle = SimpleNamespace(
            plan=monitor.MonitorPlan(items=[], stamps={}, pending={}, removed=[], total=3),
            diagnostics=[(Path("a.dxf"), "无法读取文件状态：拒绝访问"),
                         (Path("b.dxf"), "无法读取文件状态：拒绝访问")],
        )

        svc.on_snapshot(1, bundle)

        self.assertTrue(host._status.messages)
        self.assertEqual(host._status.messages[-1], "有 2 个文件暂时无法读取")

    def test_incremental_errors_send_one_aggregated_balloon(self):
        svc, host = self._make()
        svc.notify_on_results = True
        results = [
            SimpleNamespace(path=Path("a.dxf"), status="error"),
            SimpleNamespace(path=Path("b.dxf"), status="error"),
            SimpleNamespace(path=Path("c.dxf"), status="ok"),
        ]

        svc.on_incremental_done(1, results)

        self.assertEqual(len(host.balloons), 1)
        title, msg = host.balloons[0]
        self.assertIn("读取失败", title)
        self.assertEqual(msg, "发现读取失败：2 个文件")


if __name__ == "__main__":
    unittest.main()
