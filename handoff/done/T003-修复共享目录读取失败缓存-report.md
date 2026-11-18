# T003 完成报告

- 结果: 已完成
- commit: 1f40014
- 全量测试: 235 个全部通过（T002 后 233 + 新增 2 个用例，覆盖四种组合）

## 实际改动

| 文件 | 改动 |
|---|---|
| core/checks.py | 新增 `_TRANSIENT_WINERRORS = frozenset({64, 121})`；`_as_transient` 在原有异常类型之外，按 `exc.winerror` 识别 ERROR_NETNAME_DELETED（64）与 ERROR_SEM_TIMEOUT（121），转为 `TransientReadError`，复用 transient_io 与同指纹重试；不依赖异常消息文字 |
| tests/test_t002_fixes.py | 新增 `TestWindowsTransientErrors`（2 个用例、4 种组合） |

## 四种组合实测结果（Windows，项目 .venv38，错误注入）

| 文件类型 | 注入错误 | 首轮状态 | 首轮 error_kind | 次轮状态 | 正式读取调用次数 | 文件指纹 |
|---|---|---|---|---|---|---|
| DXF | ctypes.WinError(64) | error | transient_io | ok | 2 | 前后一致 |
| DXF | ctypes.WinError(121) | error | transient_io | ok | 2 | 前后一致 |
| Gerber | ctypes.WinError(64) | error | transient_io | ok | 2 | 前后一致 |
| Gerber | ctypes.WinError(121) | error | transient_io | ok | 2 | 前后一致 |

注入方式：预读 `_ensure_readable` 正常通过；正式读取入口（`_read_dxf` / `Gerbonara.GerberFile.open`）第一次抛对应 `ctypes.WinError(code)`，第二次调用真实解析器。两轮之间文件内容、大小、mtime 均不变。

## 既有行为回归

- `test_jg_formal_read_permission_error_is_retried`、`test_gerber_formal_read_permission_error_is_retried`（PermissionError）继续通过。
- `test_parse_failure_is_cached_and_invalidated_by_rewrite`（确定损坏同指纹缓存、改写后重算）继续通过。
- 其余 T001/T002 用例全部通过。

## 与计划的偏差

无。

## 未验证项

- **错误注入 vs 真实网络盘**：四种组合均为 `ctypes.WinError` 注入测试，未在真实共享目录断连/超时环境下实测。真实网络盘可能以其他 winerror 或 WSA 错误出现（如 53/59/1231），当前只覆盖任务指定的 64 与 121。
- 未做长时间监控运行验证；依赖的是结果缓存键与 transient_io 标记的既有流程。
- 非 Windows 平台 `winerror` 属性不存在，走原异常类型判断，行为不变。
