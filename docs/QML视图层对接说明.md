# QML 视图层对接说明

> 面向：视觉设计 / 前端改版同学
> 版本：v0.9.8（以 `ui/qml_bridge/bridge.py` 与 `ui/qml/Theme.qml` 为准）
> 一句话：你只改 ui/qml/，数据从三个入口读，不要碰 ui/qml_bridge/ 和 core/。

---

## 1. 分层与边界

| 目录 | 职责 | 谁负责 |
|---|---|---|
| core/ | DXF、Gerber、钻孔检查规则 | 后端，不要动 |
| ui/qml_bridge/ | 把检查结果转换成 QML 可读的数据模型与命令 | 后端，不要动 |
| ui/qml/ | 布局、配色、组件、动效 | **设计，随便改** |
| app_qml.py | 启动入口 | 一般不用动 |

QML 文件里通过三个名字拿数据：

- **api** —— 应用状态与命令（扫描、选择、跳转等）
- **fileData** —— 文件清单列表
- **checkData** —— 当前文件的检查项明细

这三个由 Main.qml 根节点的 Component.onCompleted 挂载。**不要删除这段代码**，删除后界面会读不到数据（PySide2 的 context property 有时序问题，必须先挂载再绑定）。

---

## 2. 数据接口

### 2.1 可写属性（界面直接赋值）

| 属性 | 类型 | 说明 |
|---|---|---|
| api.scanDir | string | 扫描目录绝对路径 |
| api.shippingMode | string | "panel" 连片出货 / "single" 单 PCS |
| api.boardWidth | real | 订单板宽（250 / 260） |
| api.timeRange | int | 0 全部时间，7 / 30 为天数 |
| api.settingsDefaultPath | string | 设置页默认扫描目录 |
| api.settingsNotifyIndex | int | 通知方式索引（0 气泡 / 1 弹窗 / 2 关闭） |
| api.settingsAutoStart | bool | 是否开机自启 |

### 2.2 只读属性（用于展示）

| 属性 | 类型 | 说明 |
|---|---|---|
| api.scanning | bool | 扫描进行中 |
| api.scanButtonText | string | 按钮文案：扫描 / 重新扫描 / 扫描中… |
| api.summary | string | 底部汇总，如“共扫描 12 个文件，合格 11 个，不合格 1 个” |
| api.scannedAt | string | 本轮扫描时间，如 15:20:17 |
| api.totalFiles | int | 文件总数 |
| api.countOk / countBad / countWarn / countNa | int | 四类状态计数 |
| api.currentIndex | int | 当前选中行，-1 表示未选中 |
| api.hasSelection | bool | 是否有选中文件 |
| api.currentTitle | string | 详情标题：检查项明细 · 料号 版本 文件名 |
| api.currentBreadcrumb | string | 料号 / 版本 |
| api.currentStatusText | string | 当前文件状态文案 |
| api.currentStatusKind | string | 当前状态语义：ok / bad / warn / na |
| api.previewSource | string | 预览图 URL（file:///...），空表示无图 |
| api.appVersion | string | 应用版本号（来自 `build/version.py` / `version.json`） |
| api.introAvailable | bool | 当前版本是否待显示首次功能介绍 |
| api.nestingSource | string | 拼版单件 DXF 路径 |
| api.nestingPreview / nestingPreviewPng | string | 拼版预览图 URL（优先 SVG，回退 PNG） |
| api.nestingUnitWidth / nestingUnitHeight | real | 单件外形宽 / 高（mm） |
| api.nestingResultText | string | 拼版结果摘要文案 |
| api.nestingReady | bool | 是否已生成可导出的拼版方案 |

### 2.3 命令（直接调用）

| 调用 | 作用 |
|---|---|
| api.startScan() | 开始扫描 scanDir |
| api.browseScanDir() | 弹目录选择框 |
| api.selectRow(n) | 选中第 n 行 |
| api.nextAbnormal() | 跳到下一个待复核文件 |
| api.openInFolder() | 在资源管理器中定位当前文件 |
| api.openScanDir() | 打开扫描目录 |
| api.browseDefaultScanDir() | 设置页弹目录选择框 |
| api.saveSettings(path, notifyIndex, autoStart) | 保存设置并同步开机自启 |
| api.markIntroSeen() | 记录当前版本已完成首次功能介绍 |
| api.chooseNestingFile() / setNestingSource(path) | 选择或设置单件拼版 DXF |
| api.runNesting(...) | 执行单件拼版并生成预览图 |
| api.exportNesting() | 将当前拼版方案覆盖导出 |

### 2.4 信号（提示反馈）

| 信号 | 时机 |
|---|---|
| api.errorOccurred(message) | 路径无效、扫描失败 |
| api.noticeOccurred(message) | 扫描完成、无待复核文件等提示 |

### 2.5 fileData 的角色

ListView 的 delegate 里直接按名字取：

| 角色 | 说明 |
|---|---|
| partNo | 料号 |
| version | 版本（A0 / B0） |
| fileName | 文件名 |
| statusText | 状态文案（合格 / 不合格 / 读取失败 / 无法判定 / 不适用） |
| statusKind | 状态语义：ok / bad / warn / na，**配色用它，不要判断中文** |
| summary | 问题摘要（合格显示覆盖项，不合格显示失败项） |
| path | 完整路径 |
| preview | 预览图路径，可能为空 |
| kind | 文件类型：jg / gerber / drl |

注意：角色名没有用 model，而是 partNo，因为 model 在 ListView delegate 里是保留字。

### 2.6 checkData 的角色

| 角色 | 说明 |
|---|---|
| name | 检查项名称（实心检查、整板检查…） |
| verdict | 结论文案（通过 / 不通过 / 无法判定 / 不适用） |
| verdictKind | 结论文义：ok / bad / warn / na |
| evidence | 判定依据或未执行原因 |

---

## 3. 设计令牌（Theme.qml）

所有颜色、字号、间距、圆角集中在 ui/qml/Theme.qml，组件里不要写死数值。

| 分类 | 令牌 |
|---|---|
| 主题模式 | dark（false 浅薄荷 / true 深色模式） |
| 品牌 | brand / brandStrong / brandSoft / brandLine |
| 表面 | bg / surface / surfaceSubtle / surfaceHover / overlay / glassBg / border / borderStrong |
| 文本 | textPrimary / textSecondary / textTertiary |
| 语义 | infoFg infoBg / okFg okBg / badFg badBg / warnFg warnBg / naFg naBg |
| 字号 | fsPageTitle / fsSection / fsCardTitle / fsBody / fsBodySmall / fsCaption / fsMicro / fsKpi |
| 间距 | gapXs(4) / gapS(8) / gapM(12) / gapL(16) / gapXl(24) / gap2Xl(32) |
| 圆角 | radiusCard(20) / radiusControl(10) / radiusMenu(6) / radiusPill(999) |
| 字体 | fontFamily（Microsoft YaHei UI） |
| 助手 | fg(kind) 、 bgFor(kind) —— 传入语义名返回颜色 |

**换肤只需改这一个文件。** 当前采用浅薄荷与深色双主题，设计规范见根目录 `design.md`。

---

## 4. 现有组件

| 组件 | 属性 / 用途 |
|---|---|
| Pill | th 主题、kind 语义、label 文案 |
| Card | th 主题，子元素直接放 |
| AppButton | th、text、primary（主按钮）、enabled、clicked() |
| Select | th、model、currentIndex、onActivated |
| InputField | th、text、placeholder 等，支持键盘输入与粘贴 |
| LoadingIndicator | th、running、text，扫描加载提示 |
| NavButton / NavIcon | 侧边导航入口与矢量图标 |
| ToggleField | 双态开关控件（出货方式、板宽、拼版参数） |
| ThemeSwitch | 浅色/深色主题切换开关 |

用法示例（QML）：

    Pill      { th: win.theme; kind: "bad"; label: "不合格" }
    AppButton { th: win.theme; primary: true; text: "扫描"; onClicked: api.startScan() }

传给组件的主题参数统一写 th: win.theme。不要写 th: th，会和组件自身的 th 属性自引用，QML 会报 binding loop。

---

## 5. 能改 / 不能改

### 可以

- Theme.qml 里所有令牌值
- Main.qml 的布局结构、区块顺序、留白
- components/ 下组件的视觉表现，或新增组件
- 动效、hover、过渡、滚动样式
- 窗口尺寸策略

### 不可以

- 删除 Main.qml 根节点的 Component.onCompleted 挂载块
- 改 fileData / checkData 的角色名
- 在 QML 里直接读文件、跑检查逻辑（必须走 api 命令和模型）
- 修改 ui/qml_bridge/ 与 core/

---

## 6. 三个常见改法

### 换主色

只改 Theme.qml 里的 brand / brandStrong / brandSoft / brandLine 四个值，其余自动跟随。

### 新增一列（例如“修改时间”）

这属于**数据接口变更**，需要后端配合：

1. 后端在 FileResult 上有对应字段；
2. 在 ui/qml_bridge/models.py 的 roleNames() 和 data() 里加 role；
3. 设计师在 Main.qml 的表头与 delegate 里引用新角色名。

先提需求，不要指望 QML 层自己变出来。

### 调整行高 / 密度

改 Main.qml 里 delegate 的 height 与 y 偏移；字号用 Theme.qml 的阶梯，不要临时写 pixelSize。

---

## 7. 验证方式

改完必须跑：

    .\.venv38\Scripts\python.exe app_qml.py

自测清单：

1. 空状态 —— 刚启动时“尚未扫描”是否居中、不溢出
2. 有结果 —— 扫描一个料号目录，左右两栏是否等高、滚动是否跟手
3. 选中态 —— 点击行后左侧高亮、右侧详情是否同步
4. 长文本 —— 文件名很长、摘要很长时是否截断或换行正常
5. 缩放 —— 窗口拉大到 1920、缩小到最小宽度，是否有遮挡

app_qml.py 是当前正式界面入口，公共启动支持位于 app_common.py。

---

## 8. 当前已知问题

| 问题 | 说明 | 归属 |
|---|---|---|
| 预览图可能为空 | `core/service.py` 预览图生成失败时会回退为空预览并在日志记录原因 | 后端 |
| 窗口标题栏 | 仍是系统默认，未做无边框自绘 | 设计可提 |
| Select 弹层 | 已自绘基础样式，键盘导航待完善 | 设计 |

---

## 9. 提交前

- 只提交 ui/qml/ 下的改动，不要带上 ui/qml_bridge/ 或 core/ 的无关修改
- 提交信息写清楚改了哪个页面或组件
- 附一张改动前后的截图
