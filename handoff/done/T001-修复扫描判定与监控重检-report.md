# T001 完成报告

- 结果: 已完成
- commit: 86629b2
- 测试: `python -m unittest discover tests` → 224 个全部通过（原有 210 + 新增 14）

## 实际改动

| 文件 | 改动 |
|---|---|
| core/models.py | `Issue` 增加 `error_kind`（"" / parse / transient_io）结构化字段 |
| core/checks.py | 新增 `TransientReadError` 与 `_ensure_readable`（打开阶段的临时 I/O 标记）；`_parse_error` 按异常类型打 `error_kind`；`_solid_from_doc` / `_mirror_from_doc` / `_ct_mirror_from_doc` 错误分支统一返回 `(issues, evidence)` 二元组；`_gerber_fast_bbox` 弧分支改用绝对圆心（半径、端点外扩、外扩后圆心偏移）；新增 `is_ratio_drill` / `drill_base_for` / `sibling_dxf_names`；`check_board_gerber` 打开阶段失败标记 transient_io |
| core/service.py | `_combine_ct_issues` 透传 error；`_jg_checks` 接受 `connector_target`；`_result_cache_key` 用 `connector_target` 取代兄弟文件集合；`check_items` 单文件异常隔离、临时错误不写缓存、同批同目录兄弟文件只枚举一次 |
| ui/monitor.py | `FileStamp` 增加 `deps`；`collect_snapshot` 第二遍计算比例 DRL 的 1:1 基准依赖与连片 gko1 的 gko2 依赖；worker 透传 `connector_mode`；依赖文件只用第一遍指纹，不重复 stat |
| ui/monitor_service.py | start/tick 传当前出货模式；新增 `_connector_mode()` |
| tests/test_scan_perf.py | 圆弧断言改用几何真值（见偏差）；原有缓存用例继续通过 |
| tests/test_t001_fixes.py | 新增 14 个回归用例 |

## 与计划的偏差

1. **圆弧包围盒的对照基准**：gerbonara `graphic_primitives.Arc.bounding_box` 把“相对起点的圆心偏移”当绝对圆心参与半径与外扩计算，一般旋转弧会算错。原 `test_scan_perf` 以该库结果为真值，与任务书“不单独以当前库计算出的包围盒为真值”冲突。处理：实现按绝对圆心计算；测试新增 `_arc_truth_bbox` 几何真值（解析法），`test_line_and_multiquadrant_arc_match` 与随机批量改用真值断言。
2. **临时 I/O 的判定方式**：ezdxf 对格式损坏的 DXF 也抛裸 `OSError`，无法靠异常类型区分。改为只在“打开文件”阶段标记 `TransientReadError`，解析阶段异常一律按格式损坏缓存。

## 验收对照

1. 比例 DRL / gko2 依赖
   - `test_ratio_drill_depends_on_selected_base`：改写基准 → 第一张 pending、第二张重检；删除基准 → 依赖变“无基准”并重检；依赖未变 → 不排队。
   - `test_ratio_drill_switches_to_another_candidate_base`：主基准删除后换用同 lot 另一候选并重检。
   - `test_gko1_depends_on_gko2_presence_only_in_connector_mode`：连片模式 gko1 的 deps 随 gko2 增删变化并重检；单 PCS 模式无依赖。
2. 单个 DXF 错误隔离
   - `test_hidden_layer_cb_reports_error_without_breaking_batch`：全隐藏图层 CB + 正常 DXF 同批 → 前者 error（底层镜像项为 error），后者 ok。
   - `test_solid_read_failure_returns_pair`：实心检查读取实体异常返回二元组。
   - `test_combine_ct_issues_keeps_error`：顶层镜像合并保留原始 error。
3. 圆弧包围盒
   - `test_half_circle_width_240_2` / `test_translation_keeps_width` / `test_clockwise_half_circle_same_width`：半圆宽 240.2mm（容差 1e-6），平移不变，顺逆时针一致。
   - `test_parsed_gerber_is_full_board`：解析方向一致的 Gerber 文件，按 230mm 阈值判为整板。
4. 临时 I/O 重试
   - `test_jg_transient_open_error_is_retried` / `test_gerber_transient_open_error_is_retried`：首次 `PermissionError`、第二次成功；两次之间不改文件，第二次真实读取并得到新结果。
   - 确定性损坏缓存与改写失效：`test_parse_failure_is_cached_and_invalidated_by_rewrite` 继续通过。
5. 兄弟文件枚举计数
   - `test_plain_jg_never_enumerates_siblings`：3 个普通 JG，连片/单 PCS 两种模式的实际枚举计数均为 0。
   - `test_gko1_same_dir_enumerated_once_per_batch`：同目录 2 个 gko1 + 1 个 gko2，未命中批次 1 次、缓存命中批次 1 次。
   - 跨批增删 gko2 后结论正确：`test_sibling_file_set_invalidates_connector_result`（既有）继续通过。

## 遗留问题 / 待确认

- 监控依赖只覆盖比例 DRL 与连片 gko1；其余检查项的外部依赖未纳入（按任务书范围）。
- 比例 DRL 的基准选择仍沿用 `_find_drill_base` 原规则；依赖只记录“实际选中的基准”，不额外校验基准内容。
- 未在真实工程目录做监控长跑；验证基于临时夹具与全量单元测试。
