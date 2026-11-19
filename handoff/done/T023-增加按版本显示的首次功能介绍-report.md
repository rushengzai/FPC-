# T023 完成报告：增加按版本显示的首次功能介绍

## 状态

已完成实现，未修改版本号，未生成安装包。

## 实现内容

- 新增 `ui/welcome_dialog.py`，提供标题、副标题、2×2 功能卡片和“开始使用”按钮。
- 固定展示四项功能介绍，内容来自 T023 任务书。
- 使用现有用户配置文件 `C:\Users\Administrator\AppData\Roaming\FPCInspect\config.json` 保存 `seen_intro_versions`。
- 应用版本优先读取 `QApplication.applicationVersion()`，源码入口回退到 `build/version.py`。
- 版本号缺失时不写入永久已查看状态，每次启动继续显示，并在状态栏提示实际行为。
- 只有“开始使用”按钮完成确认且配置写入成功后才记录版本。右上角关闭、窗口关闭和异常关闭均不记录。
- 保持扫描、监控、镜像、阵列缺图、连接位和订单板宽逻辑不变。

## 涉及文件

- `config.py`
- `ui/settings_repo.py`
- `ui/main_window.py`
- `ui/welcome_dialog.py`
- `tests/test_t023_welcome.py`

## 验证结果

- T023 专项测试：4 通过。
- 编译检查：通过。
- 全量测试：318 项，共 4 项失败、12 项跳过。
- 4 项失败来自现有 GKO 图层逻辑，涉及 `test_service.py` 和 `test_t024_connector_layer.py`，与 T023 弹窗和配置持久化无关。
- 其余测试结果已通过。

## 关闭与版本切换验证

- 首次启动未找到当前版本记录时显示弹窗。
- 点击“开始使用”后写入当前版本。
- 直接关闭弹窗不写入版本记录。
- 同一版本记录存在时不重复显示。
- 新版本键不在记录中时会再次显示。
- 旧配置缺少 `seen_intro_versions` 时按空列表兼容读取。

## 代码状态

当前工作区尚未创建 T023 独立提交。执行任务时的基线 HEAD 为 `e0c049e0635d780fb0f405a63588965d8788acd9`。

## 未验证项

未在两个独立 Windows 用户账户之间进行真实桌面登录切换验证。配置字段使用现有用户配置目录，逻辑上按配置目录隔离。
