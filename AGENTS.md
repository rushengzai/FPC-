# AGENTS.md

## 项目

鑫盈通达 FPC 工程自检工具。检查 FPC 工程资料（DXF/JG、Gerber、钻孔）中的常见工艺问题，输出文件清单、状态、问题摘要与检查项明细。

## 硬约束

| 项 | 值 | 说明 |
|---|---|---|
| Python | 3.8.10 | 不要升级，也不要使用 3.9+ 语法 |
| Qt | PySide2 5.15.2.1 | 现场需支持 Windows 7，**不要升级到 PySide6 / Qt6** |
| 虚拟环境 | `.venv38` | 项目里没有 `.venv`，别照抄旧脚本 |
| 依赖 | 见 `requirements.txt` | 均为 Win7 兼容锁定版本 |

## 分层

| 路径 | 职责 | 改动约束 |
|---|---|---|
| `core/` | 检查规则、调度、渲染 | 与 UI 无关，改动需配测试 |
| `ui/` | QWidget 界面（现行） | 业务逻辑在 `core/service.py`，界面只做展示 |
| `ui/qml_bridge/` | QML 数据模型与命令 | 角色名是接口契约，改动需同步 QML |
| `ui/qml/` | QML 视图层 | 设计可自由改，不碰数据和逻辑 |
| `tests/` | 单元与回归测试 | 新增规则必须补测试 |

## 命令

    ..venv38Scriptspython.exe app.py          # QWidget 界面
    ..venv38Scriptspython.exe app_qml.py      # QML 界面
    ..venv38Scriptspython.exe -m unittest discover tests

## 交付要求

整体工作流：需求澄清 → 实现 → 代码质量审查 → BUG 测试 → 修复回归 → 交付说明。

1. 改动后跑全量测试，报告实际通过/失败/跳过数量，不引用历史数字。
2. 说明改了哪些文件、验证了什么、没验证什么、剩余风险。
3. 测试未运行不得描述为通过。
4. 每次改动完成后创建对应 git commit。

## 禁止

- 不要把 PySide2 升级到 PySide6（Qt6 不支持 Windows 7）。
- 不要静默吞异常；解析失败必须报错。
- 不要在 `ui/` 层直接读写文件或跑检查逻辑，走 `core/service.py`。
- 不要往 `docs/` 堆临时截图，过程产物放 `D:\dsh_work\`。
