# T002 完成报告

- 结果: 已完成
- commit: 2c8f8c5
- 测试: 全量 233 个全部通过（T001 后 224 + 新增 9）

## 实际改动

| 文件 | 改动 |
|---|---|
| core/checks.py | 新增 `_TRANSIENT_READ_TYPES` / `_as_transient`：正式读取阶段抛 PermissionError / TimeoutError / BlockingIOError / InterruptedError 时转成 `TransientReadError`，跳过结果缓存；`_gerber_fast_bbox` 增加整圆分支（起点终点重合时按绝对圆心 ±（弧半径 + 光圈半径）计算）；`check_board_gerber` 的解析异常同样经过 `_as_transient` |
| core/service.py | `check_items` 兄弟目录枚举条件从“连片模式所有 gko”缩小为“连片模式 gko1” |
| ui/monitor.py | `collect_snapshot` 第二遍依赖计算改用 `entries.get`，第一遍 stat 失败的文件跳过附加依赖，不再 KeyError |
| tests/test_t002_fixes.py | 新增 9 个回归用例 |

## 四项针对性测试

1. 整圆 Gerber（G02/G03、圆光圈 0.2mm、半径 120mm）
   - `test_full_circle_both_directions`：两种转向包围盒宽均 240.2mm（容差 1e-6）。
   - `test_parsed_full_circle_is_full_board`：经正式解析入口，G02/G03 均 240.2mm 且判整板。
   - 已有半圆、平移测试（`test_half_circle_width_240_2`、`test_translation_keeps_width`）继续通过。
2. 正式读取的临时 I/O 错误
   - `test_jg_formal_read_permission_error_is_retried`：预读成功后 `_read_dxf` 首次抛 PermissionError、第二次成功；断言第二次确实调用正式读取入口，结果从 error 变 ok。
   - `test_gerber_formal_read_permission_error_is_retried`：同样方式验证 `GerberFile.open`。
   - 已有确定性损坏缓存与改写失效测试继续通过。
3. 快照 stat 失败
   - `test_gko1_stat_failure_keeps_diagnostics_and_recovers`：枚举后 gko1 消失，快照正常返回，诊断含该路径，可读文件仍在快照内；恢复后两张稳定快照把它排进检查。
   - `test_ratio_drill_stat_failure_keeps_diagnostics_and_recovers`：比例 DRL 消失时同样正常返回；恢复后依赖指纹重新指向 1:1 基准。
4. 兄弟目录枚举范围
   - `test_gko2_and_plain_gko_do_not_enumerate`：仅有 gko2 / 普通 gko 时额外枚举为 0。
   - `test_single_pcs_gko1_does_not_enumerate`：单 PCS 下 gko1 枚举为 0。
   - `test_connector_mode_gko1_still_detects_gko2_changes`：连片模式 gko1 每批枚举 1 次；删除 gko2 后连接位明细由 skip 变 fail。

## 与计划的偏差

无。四项均按计划清单实现。

## 未验证项

- 未在真实工程目录做长时间监控；第 3 项用“枚举后删除文件”模拟 stat 失败，未模拟网络盘间歇性 I/O 超时。
- 整圆判定以起点终点距离 ≤ 1e-9mm 为容差；真实 CAM 输出若整圆起终点有微小偏差（>1e-9mm），仍按普通弧段处理。
