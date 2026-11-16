# 鑫盈通达 FPC 工程自检工具

检查料号资料中的常见工艺错误：JG 实心/镜像/整板、GERBER 整板、DRL 比例、连片连接位。

## 使用（同事电脑）

双击安装包 `FPC工程自检工具_安装_v0.3.0.exe`，按向导安装。
- 安装目录：当前用户目录下，不需要管理员权限
- 桌面和开始菜单会生成快捷方式
- 控制面板可正常卸载

## 升级

以后发布新版本时：
1. 修改 `build/installer.iss` 里的 `MyAppVersion`
2. 双击 `build/build_all.bat` 一键打包
3. 把新的安装包发给同事，双击覆盖安装即可（设置会保留）

## 开发

```powershell
# 运行
.\.venv\Scripts\python.exe app.py

# 测试
.\.venv\Scripts\python.exe -m unittest discover tests -v

# 一键打包（绿色版 + 安装包）
build\build_all.bat
```

## 判定规则参数

集中在 `config.py`：板宽阈值 230、1:1 钻带范围 244~250、比例系数 1.0001/1.0003、连接位 0.35mm、每单元至少 4 个。
