# 鑫盈通达 FPC 工程自检工具

检查料号资料中的常见工艺错误：JG 实心/镜像/整板、GERBER 整板、DRL 比例、连片连接位、CT 镜像与文字方向、底层镜像。

当前版本：**0.9.7**（版本号唯一来源：`build/version.py`）

## 运行环境（重要）

为兼容 Windows 7，本项目锁定 **Python 3.8 + PySide2（Qt5）**，不要升级到 PySide6（Qt6 不支持 Win7）。

- 开发环境：`.venv38`
- 依赖版本见 `requirements.txt`（全部锁定）

## 使用（同事电脑）

双击安装包 `FPC工程自检工具_安装_v0.7.0.exe`，按向导安装。
- 安装目录：当前用户目录下，不需要管理员权限
- 桌面和开始菜单会生成快捷方式
- 控制面板可正常卸载（同时清理开机自启项）

## 升级

新的安装包直接双击覆盖安装即可，设置保留。

## 构建（可复现）

```bat
build\build_all.bat                 :: 等价于 python build\build.py
build\build.py --green-only          :: 只出绿色版
build\build.py --iscc "ISCC路径"      :: 指定 Inno Setup 编译器
```

构建流程：读版本 → 跑单元测试（失败中止）→ PyInstaller 打包 → 写 `version.json` → 编译安装包。
构建日志：`dist\build.log`（含 Python/PyInstaller/PySide2 等版本）。
Inno Setup 查找顺序：`--iscc` → 环境变量 `ISCC` → PATH → 卸载注册表 → 常见安装位置，不写死个人路径。

## 开发

```powershell
# 运行
.\.venv38\Scripts\python.exe app.py

# 测试
.\.venv38\Scripts\python.exe -m unittest discover tests -v
```

## 日志

程序日志：`%LOCALAPPDATA%\FPCInspect\logs\app.log`（UTF-8，1 MB × 5 轮转）。

## 判定规则参数

集中在 `config.py`：板宽阈值 230、1:1 钻带范围 244~250、比例系数 1.0001/1.0003、连接位 0.35mm、每单元至少 4 个。

## 镜像判定（两条并行）

- CT（顶层，正常应未镜像）：位置口径（图形全在 x 负区 = 镜像）+ 文字口径（料号文字在图形左侧 = 镜像）
- 底层 cb/ym-2（正常应已镜像）：位置口径（图形全在 x 正区 = 没镜像）+ 文字口径（料号文字在图形右侧 = 没镜像）
- 两条都正常才算合格；任一条不合格即不合格，说明里写清哪条正常、哪条不合格。

## 与实现对齐的约定

- 浏览图（红圈标注）只对 JG/DXF 文件生成；Gerber 和 DRL 不生成预览图。
- 出货方式（单 PCS / 连片）每份资料不同，不保存默认值，每次扫描时手动选择。
- 扫描结果判定：只有“扫描到文件 + 全部文件完成检查 + 无不合格”才显示全部合格；读取失败会明确提示结果不完整。
