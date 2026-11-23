# QML 组件补齐清单

> 面向：视觉设计 / 前端改版
> 配套：[QML视图层对接说明](QML视图层对接说明.md)
> 原则：**补组件，不引库**。第三方 QML 库均需编译 C++ 插件，Win7 下不划算。

---

## 一、现状

| 文件 | 职责 | 状态 |
|---|---|---|
| Theme.qml | 设计令牌（颜色/字号/间距/圆角） | 完整 |
| components/Pill.qml | 状态标签 | 完整 |
| components/Card.qml | 卡片容器 | 完整 |
| components/AppButton.qml | 按钮（主/次） | 完整 |
| components/Select.qml | 下拉选择 | 基本完整 |

主界面里还有大量**内联拼装**的元素：表头、表格行、输入框、Toast、空态文案。这些是本次要抽出来的。

---

## 二、P0 · 功能缺口（影响正确性，优先做）

### 1. TextField · 输入框

**现状问题**：扫描目录用的是 `Rectangle + Text` 模拟，**根本不能输入**，用户只能点「浏览…」选目录。

| 项 | 要求 |
|---|---|
| 属性 | th、text、placeholder、readOnly、clearButton（可选） |
| 交互态 | 默认 / hover（边框 brandLine）/ focus（边框 brand + focus ring）/ disabled |
| 验收 | 可键入、可粘贴、`Ctrl+A` 全选、`Ctrl+C/V` 正常、中文输入法候选框位置正确 |

### 2. LoadingIndicator · 加载态

**现状问题**：扫描期间只有按钮文字变「扫描中…」，列表区域没有任何反馈。

| 项 | 要求 |
|---|---|
| 属性 | th、running、text |
| 用法 | 文件清单空态居中、按钮内联（小型） |
| 验收 | 扫描期间可见、不阻塞交互、结束后立即消失；连续两次扫描不叠加 |

### 3. Toast · 轻提示

**现状问题**：内联在 Main.qml，样式和动画跟布局耦合，改一次要动主界面。

| 项 | 要求 |
|---|---|
| 属性 | th、message、kind（ok / warn / err） |
| 行为 | 2.6s 自动消失；新消息覆盖旧消息而不是叠加 |
| 位置 | 底部居中，距底 76 |
| 验收 | 连续触发 3 条只显示最后一条；长文本自动换行不溢出 |

---

## 三、P1 · 重复代码（影响改版效率）

### 4. TableHeader · 表头

左右两张表各写了一遍列头（料号/版本/文件名/状态/问题摘要、检查项/结论/判定依据）。

| 项 | 要求 |
|---|---|
| 输入 | columns: [{ label, width }] |
| 用途 | 以后增减列只改一处 |

### 5. DataRow · 数据行

文件清单的 delegate 是内联的：62px 高、hover、选中左侧 3px 条、pill、摘要两行截断。

| 项 | 要求 |
|---|---|
| 属性 | th、selected、hovered、各字段文本、statusKind |
| 交互态 | 默认 / hover（底色 surfaceAlt）/ selected（brandSoft + 左条）/ 键盘焦点 |
| 验收 | 100 行滚动不卡；键盘上下键移动选中 |

### 6. SectionHeader · 区块标题

卡片顶部「标题 + 右侧说明/操作」的组合，左卡、右卡各写一遍。

| 项 | 要求 |
|---|---|
| 属性 | th、title、caption、action（可选插槽） |

### 7. EmptyState · 空态

三处散落的文案（尚未扫描、该文件没有预览图、无检查明细）应统一。

| 项 | 要求 |
|---|---|
| 属性 | th、text、hint（可选）、icon（可选） |
| 验收 | 不同容器高度下都垂直居中 |

---

## 四、P2 · 体验增强（有余力再做）

| 组件 | 用途 | 要点 |
|---|---|---|
| Dialog | 设置、关于、错误详情 | 目前 QML 侧没有任何对话框能力 |
| Tooltip | 长文件名、完整判定依据 | hover 800ms 后出现，跟随鼠标 |
| Icon | 整体图标体系 | 推荐 SVG 资源，别用字体图标（Win7 渲染会糊） |
| ScrollBar | 滚动条样式 | 现在是系统默认，与卡片风格不搭 |
| Divider | 分隔线 | 目前用 1px Rectangle 硬写 |

---

## 五、新增组件的约定

1. **第一个属性永远是 `th`**，调用方写 `th: win.theme`
2. **不写死颜色、字号、间距**，全部取 `th.*`
3. **状态用语义名**：`ok / bad / warn / na`，不判断中文文案
4. **不改 `fileData` / `checkData` 的角色名**（那是后端接口）
5. **不删除 Main.qml 根节点的 `Component.onCompleted` 挂载块**
6. 组件放 `ui/qml/components/`，文件名 PascalCase 且与类型名一致（QML 按文件名识别类型）

---

## 六、建议顺序

1. **第一周**：P0 三个（TextField、Loading、Toast）——直接解决「不能输入」这个功能缺陷
2. **第二周**：P1 四个（TableHeader、DataRow、SectionHeader、EmptyState）——把重复布局收口
3. **按需**：P2 逐个补，Dialog 最优先（设置页迟早要）

每完成一个组件，跑一次 `app_qml.py` 并截图，按对接说明第 7 节的 5 条自测清单过一遍。
