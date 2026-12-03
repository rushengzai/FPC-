import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15

/* 文件复核页长列表顶部卡片堆叠层。
   特点：
   - 纯视图投影，只读 fileData.row_data(row)，不改后端接口；
   - 固定 4 槽位对象池（3 层常驻阶梯卡 + 1 层过渡卡），滚动 0 节点创建；
   - 以卡堆底沿为压入触发线，由 ListView.contentY 连续驱动，快滚直接收敛；
   - 仅在列表区域内部生效，绝不遮挡滚动条、预览抽屉与全屏弹窗。 */
Item {
    id: root

    property QtObject th
    property var listView: null
    property var fileData: null
    property int currentIndex: -1
    property string statusFilter: ""
    property bool enabled: true
    property int maxLayers: 3
    property int scrollBarReserve: 14
    property int colPartW: 104
    property int colVerW: 42
    property int colStatusMinW: 84
    property int colCheckW: 116

    signal cardActivated(int rowIndex)
    signal scrollTopRequested()

    // 布局常量（全部为 4 的倍数）
    readonly property int topPad: th ? th.gapS : 8
    readonly property int sidePad: th ? th.gapL : 16
    readonly property int cardHeight: 48
    readonly property int stepBack1: 8
    readonly property int stepBack2: 6
    readonly property int bottomFade: 12
    readonly property int maxDeckBottom: topPad + stepBack1 + stepBack2 + cardHeight // 70px

    // 供外部或测试观测的状态属性
    property int passedCount: 0
    property real transitionProgress: 0.0
    property int visibleLayerCount: 0
    property int hiddenCount: 0
    property int totalStackedCount: 0
    property bool stackActive: false
    property real currentDeckHeight: 0
    property real backdropOpacity: 0.0

    // 内部状态：4 个固定槽位的数据与布局
    property int _lastBaseCount: 0
    property var _slotItems: [{}, {}, {}, {}]
    property var _slotIndices: [-1, -1, -1, -1]
    property int _dataVersion: 0

    // 快捷平滑回滚的动画驱动
    property real _jumpTargetY: 0
    property bool _jumping: false

    height: stackActive ? (currentDeckHeight + bottomFade) : 0
    visible: stackActive
    clip: true

    function _clamp(v, lo, hi) {
        return Math.max(lo, Math.min(hi, v))
    }

    function _easeOutCubic(t) {
        var u = 1.0 - _clamp(t, 0.0, 1.0)
        return 1.0 - u * u * u
    }

    function _smoothstep(edge0, edge1, x) {
        var t = _clamp((x - edge0) / Math.max(0.0001, edge1 - edge0), 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)
    }

    function _rowDataSafe(idx) {
        if (!fileData || idx < 0 || !listView || idx >= listView.count)
            return null
        var d = fileData.row_data(idx)
        if (!d || !d.fileName)
            return null
        return d
    }

    function resetState() {
        scrollJumpAnim.stop()
        _jumping = false
        passedCount = 0
        transitionProgress = 0.0
        visibleLayerCount = 0
        hiddenCount = 0
        totalStackedCount = 0
        currentDeckHeight = 0
        backdropOpacity = 0.0
        stackActive = false
        _lastBaseCount = 0
        _slotIndices = [-1, -1, -1, -1]
        _slotItems = [{}, {}, {}, {}]
        _dataVersion += 1
    }

    // 滚轮停留在堆叠层上方时主动放行给下方 ListView
    function _forwardWheelToList(wheel) {
        if (!listView || !listView.interactive)
            return
        var dy = wheel.pixelDelta.y !== 0 ? wheel.pixelDelta.y : (wheel.angleDelta.y * 0.55)
        if (dy === 0)
            return
        scrollJumpAnim.stop()
        var origin = listView.originY
        var maxScroll = Math.max(0, listView.contentHeight - listView.height)
        var nextY = _clamp(listView.contentY - dy, origin, origin + maxScroll)
        listView.contentY = nextY
        wheel.accepted = true
    }

    // 键盘方向键滚动辅助：确保目标行既不在视口下方越界，也不被顶部卡堆遮挡
    function ensureRowVisible(targetIndex) {
        if (!listView || listView.count === 0)
            return
        var idx = _clamp(targetIndex, 0, listView.count - 1)
        if (idx <= 1) {
            scrollToRow(idx)
            return
        }
        var item = listView.itemAtIndex(idx)
        var origin = listView.originY
        if (!item) {
            scrollToRow(idx)
            return
        }
        var viewTop = item.y - listView.contentY
        var viewBottom = viewTop + item.height
        var safeTop = stackActive ? (currentDeckHeight + 4) : 0
        if (viewTop < safeTop) {
            scrollToRow(idx)
        } else if (viewBottom > listView.height) {
            var maxScroll = Math.max(0, listView.contentHeight - listView.height)
            var nextScroll = _clamp((item.y - origin) + item.height - listView.height, 0, maxScroll)
            _startSmoothScroll(origin + nextScroll)
        }
    }

    // 供外部触发：平滑滚回到目标行，使其恰好完整露在卡堆正下方（第 0/1 行直接顶格收起卡堆）
    function scrollToRow(targetIndex) {
        if (!listView || listView.count === 0)
            return
        var idx = _clamp(targetIndex, 0, listView.count - 1)
        var origin = listView.originY
        var maxScroll = Math.max(0, listView.contentHeight - listView.height)
        var targetScroll = 0

        if (idx <= 1) {
            targetScroll = 0
        } else {
            // 同步量取目标行的真实内容坐标（支持前方有展开行），同帧恢复旧位置不闪烁
            var savedY = listView.contentY
            var item = listView.itemAtIndex(idx)
            if (!item) {
                listView.positionViewAtIndex(idx, ListView.Beginning)
                item = listView.itemAtIndex(idx)
            }
            var rowTop = item ? (item.y - origin) : (idx * 64)
            listView.contentY = savedY

            var reserveLayers = Math.min(maxLayers, idx)
            var reserveHeight = topPad + cardHeight
                + (reserveLayers >= 2 ? stepBack1 : 0)
                + (reserveLayers >= 3 ? stepBack2 : 0)
                + 4
            targetScroll = _clamp(rowTop - reserveHeight, 0, maxScroll)
        }

        _startSmoothScroll(origin + targetScroll)
    }

    function scrollToTop() {
        if (!listView)
            return
        _startSmoothScroll(listView.originY)
    }

    function _startSmoothScroll(targetContentY) {
        if (!listView)
            return
        scrollJumpAnim.stop()
        if (Math.abs(listView.contentY - targetContentY) < 1.0) {
            listView.contentY = targetContentY
            syncFromList()
            return
        }
        _jumping = true
        scrollJumpAnim.from = listView.contentY
        scrollJumpAnim.to = targetContentY
        scrollJumpAnim.start()
    }

    NumberAnimation {
        id: scrollJumpAnim
        target: root.listView
        property: "contentY"
        duration: 185
        easing.type: Easing.OutCubic
        onStopped: {
            root._jumping = false
            root.syncFromList()
        }
    }

    // 核心状态同步：由 contentY / height / contentHeight / count 同步驱动
    function syncFromList() {
        if (!enabled || !listView || !fileData || listView.count <= 0) {
            if (stackActive || passedCount !== 0)
                resetState()
            return
        }

        var scrollable = listView.contentHeight > listView.height + 1.0
        var scrollY = listView.contentY - listView.originY
        if (!scrollable || scrollY <= 0.5) {
            if (stackActive || passedCount !== 0)
                resetState()
            return
        }

        // 以卡堆底沿为压入触发线：triggerDepth 在前 60px 随滚动线性展开，之后保持恒定，
        // 确保 probeY 随 scrollY 严格单调递增，彻底避免幽灵遮挡行与高度回跳抖动。
        var triggerDepth = Math.min(scrollY, 60.0)
        var probeY = listView.originY + scrollY + triggerDepth

        var hitIdx = listView.indexAt(16, probeY)
        if (hitIdx < 0)
            hitIdx = listView.indexAt(16, probeY + 2)
        if (hitIdx < 0)
            hitIdx = listView.indexAt(16, probeY - 2)

        var baseCount = 0
        var progress = 0.0

        if (hitIdx < 0) {
            if (probeY >= listView.originY + listView.contentHeight - 1.0) {
                baseCount = listView.count
                progress = 0.0
            } else {
                // 大跨度跳跃后 Qt 可能尚未在当前同步帧实例化新视口 delegate：
                // 先按平均行高稳健估算避免闪烁归零，再在下一帧精确校准。
                var avgH = Math.max(48.0, listView.contentHeight / Math.max(1, listView.count))
                var est = (scrollY + triggerDepth) / avgH
                baseCount = _clamp(Math.floor(est), 0, listView.count)
                progress = _clamp(est - baseCount, 0.0, 0.99)
                Qt.callLater(root.syncFromList)
            }
        } else {
            baseCount = hitIdx
            var hitItem = listView.itemAtIndex(hitIdx)
            if (hitItem && hitItem.height > 1) {
                progress = _clamp((probeY - hitItem.y) / hitItem.height, 0.0, 1.0)
            } else {
                progress = 0.0
            }
        }

        // 限制不超过总行数
        baseCount = _clamp(baseCount, 0, listView.count)
        if (baseCount >= listView.count)
            progress = 0.0

        // 计算 4 个槽位对应的行索引（兼容按 statusFilter 筛选）
        var effBaseCount = baseCount
        var nextIndices = [-1, -1, -1, -1]
        if (statusFilter === "") {
            nextIndices = [
                baseCount - 3,
                baseCount - 2,
                baseCount - 1,
                (progress > 0.03 && baseCount < listView.count) ? baseCount : -1
            ]
        } else {
            var matched = []
            for (var mi = 0; mi < baseCount; mi++) {
                var md = _rowDataSafe(mi)
                if (md && md.statusKind === statusFilter)
                    matched.push(mi)
            }
            effBaseCount = matched.length
            var transIdx = -1
            if (progress > 0.03 && baseCount < listView.count) {
                var td = _rowDataSafe(baseCount)
                if (td && td.statusKind === statusFilter)
                    transIdx = baseCount
                else
                    progress = 0.0
            }
            nextIndices = [
                effBaseCount >= 3 ? matched[effBaseCount - 3] : -1,
                effBaseCount >= 2 ? matched[effBaseCount - 2] : -1,
                effBaseCount >= 1 ? matched[effBaseCount - 1] : -1,
                transIdx
            ]
            if (effBaseCount === 0 && transIdx < 0) {
                if (stackActive || passedCount !== 0)
                    resetState()
                return
            }
        }

        var effectiveTotal = effBaseCount + (progress >= 0.5 ? 1 : 0)
        if (effBaseCount === 0 && progress <= 0.03) {
            if (stackActive || passedCount !== 0)
                resetState()
            return
        }

        // 快滚 / 拖动滚动条 / 翻页跳跃检测：跨越 >= 2 行时触发一帧轻阻尼落位，不排队放逐张动画
        var jumpDelta = Math.abs(effBaseCount - _lastBaseCount)
        if (jumpDelta >= 2 && !_jumping) {
            settleAnim.stop()
            deckContainer.settleOffset = effBaseCount > _lastBaseCount ? 5.0 : -5.0
            settleAnim.start()
        }
        _lastBaseCount = effBaseCount

        var changed = false
        for (var s = 0; s < 4; s++) {
            if (nextIndices[s] !== _slotIndices[s]) {
                changed = true
                break
            }
        }
        if (changed) {
            var nextItems = [{}, {}, {}, {}]
            for (var k = 0; k < 4; k++) {
                var rIdx = nextIndices[k]
                nextItems[k] = (rIdx >= 0) ? (_rowDataSafe(rIdx) || {}) : {}
            }
            _slotIndices = nextIndices
            _slotItems = nextItems
            _dataVersion += 1
        }

        // 连续层数高度（1 层 -> 56, 2 层 -> 64, 3+ 层 -> 70）
        var depthFloat = _clamp(effBaseCount + progress, 0.0, maxLayers)
        var extraBack = 0.0
        if (depthFloat > 1.0)
            extraBack += Math.min(1.0, depthFloat - 1.0) * stepBack1
        if (depthFloat > 2.0)
            extraBack += Math.min(1.0, depthFloat - 2.0) * stepBack2

        var openFactor = (effBaseCount === 0) ? _smoothstep(0.03, 0.55, progress) : 1.0
        currentDeckHeight = topPad + extraBack + cardHeight
        backdropOpacity = openFactor

        passedCount = effBaseCount
        transitionProgress = progress
        totalStackedCount = Math.max(effectiveTotal, effBaseCount > 0 ? effBaseCount : 1)
        visibleLayerCount = Math.min(maxLayers, totalStackedCount)
        hiddenCount = Math.max(0, totalStackedCount - maxLayers)
        stackActive = true
    }

    Connections {
        target: root.listView
        function onContentYChanged() { root.syncFromList() }
        function onOriginYChanged() { root.syncFromList() }
        function onHeightChanged() { root.syncFromList() }
        function onContentHeightChanged() { root.syncFromList() }
        function onCountChanged() { root.syncFromList() }
    }

    Connections {
        target: root.fileData
        function onModelReset() { root.resetState() }
        function onRowsInserted() { root.syncFromList() }
        function onRowsRemoved() { root.syncFromList() }
        function onDataChanged() {
            // 同源数据更新时刷新槽位缓存
            root._slotIndices = [-2, -2, -2, -2]
            root.syncFromList()
        }
    }

    onEnabledChanged: {
        if (!enabled)
            resetState()
        else
            syncFromList()
    }

    onStatusFilterChanged: {
        _slotIndices = [-2, -2, -2, -2]
        syncFromList()
    }

    // 顶部柔和托底遮罩：遮住卡堆圆角缝隙后的滚动文字，底沿 12px 渐隐自然衔接列表
    Item {
        anchors.fill: parent
        z: 0

        Rectangle {
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: Math.max(0, root.currentDeckHeight)
            color: root.th ? root.th.surface : "#FEFEFE"
            opacity: root.stackActive ? root.backdropOpacity : 0
        }

        Rectangle {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: root.bottomFade
            opacity: root.backdropOpacity
            gradient: Gradient {
                GradientStop { position: 0.0; color: root.th ? Qt.rgba(root.th.surface.r, root.th.surface.g, root.th.surface.b, 0.92) : "#EBFEFEFE" }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }
    }

    // 4 槽位卡片容器（右侧为垂直 ScrollBar 留白，绝不遮挡滚动条）
    Item {
        id: deckContainer
        property real settleOffset: 0
        anchors {
            left: parent.left
            right: parent.right
            top: parent.top
            leftMargin: root.sidePad
            rightMargin: root.sidePad + root.scrollBarReserve
        }
        height: root.currentDeckHeight
        y: settleOffset
        z: 2

        NumberAnimation {
            id: settleAnim
            target: deckContainer
            property: "settleOffset"
            to: 0
            duration: 120
            easing.type: Easing.OutCubic
        }

        Repeater {
            model: 4
            delegate: Item {
                id: cardSlot
                readonly property int slotId: index
                readonly property int rowIndex: (root._dataVersion >= 0 && root._slotIndices.length > slotId) ? root._slotIndices[slotId] : -1
                readonly property var rowObj: (root._dataVersion >= 0 && root._slotItems.length > slotId) ? root._slotItems[slotId] : ({})
                readonly property bool hasRow: rowIndex >= 0 && !!rowObj && !!rowObj.fileName
                readonly property bool isCurrent: hasRow && rowIndex === root.currentIndex
                readonly property string kind: hasRow ? (rowObj.statusKind || "na") : "na"
                readonly property bool isTopFront: (slotId === 3 && hasRow && root.transitionProgress >= 0.45) || (slotId === 2 && hasRow && !(root._slotIndices[3] >= 0 && root.transitionProgress >= 0.45))

                // 依据层深（depthFromFront: 0=最前主卡, 1=第2层, 2=第3层, 3=退场层）计算连续几何
                readonly property real p: root.transitionProgress
                readonly property real easeP: root._easeOutCubic(p)
                readonly property real depthFromFront: {
                    if (slotId === 3) return 0.0
                    if (slotId === 2) return easeP
                    if (slotId === 1) return 1.0 + easeP
                    return 2.0 + easeP
                }

                // 当前卡堆总厚度（随 1/2/3 层自然增长），保证 1 层时贴顶、多层时背后露边
                readonly property real frontY: Math.max(root.topPad, root.currentDeckHeight - root.cardHeight)

                readonly property real targetY: {
                    if (slotId === 3) {
                        // 正在从底沿压入最前位置
                        return frontY + (1.0 - easeP) * 16.0
                    }
                    var d = depthFromFront
                    var lift = 0.0
                    if (d <= 1.0)
                        lift = d * root.stepBack1
                    else if (d <= 2.0)
                        lift = root.stepBack1 + (d - 1.0) * root.stepBack2
                    else
                        lift = root.stepBack1 + root.stepBack2 + (d - 2.0) * 4.0
                    return Math.max(2, frontY - lift)
                }

                readonly property real targetScale: {
                    if (slotId === 3)
                        return 1.0 + (1.0 - easeP) * 0.01
                    return Math.max(0.90, 1.0 - depthFromFront * 0.03)
                }

                readonly property real targetOpacity: {
                    if (!hasRow) return 0.0
                    if (slotId === 3)
                        return root._smoothstep(0.03, 0.38, p)
                    if (depthFromFront <= 1.0)
                        return 1.0 - depthFromFront * 0.08
                    if (depthFromFront <= 2.0)
                        return 0.92 - (depthFromFront - 1.0) * 0.12
                    return Math.max(0.0, 0.80 * (1.0 - (depthFromFront - 2.0)))
                }

                // 悬停在背后第 2/3 层露出边缘时轻轻上探 4px
                readonly property bool isPeekHovered: cardMouse.containsMouse && !isTopFront && hasRow
                property real hoverLift: isPeekHovered ? -4 : 0
                Behavior on hoverLift { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }

                visible: hasRow && targetOpacity > 0.01
                z: slotId + 1
                width: deckContainer.width
                height: root.cardHeight
                y: targetY + hoverLift
                opacity: targetOpacity
                scale: targetScale
                transformOrigin: Item.Top

                // 轻量双层柔边底影（Win7 友好，全部派生自 Theme 令牌，零 DropShadow 着色器开销）
                Rectangle {
                    anchors {
                        left: parent.left; right: parent.right
                        top: parent.top; bottom: parent.bottom
                        leftMargin: 3; rightMargin: 3
                        topMargin: 2; bottomMargin: -3
                    }
                    radius: root.th ? root.th.radiusControl : 10
                    color: root.th
                           ? Qt.rgba(root.th.overlay.r, root.th.overlay.g, root.th.overlay.b, root.th.dark ? 0.34 : 0.09)
                           : "transparent"
                    visible: cardSlot.depthFromFront < 1.5
                }
                Rectangle {
                    anchors {
                        left: parent.left; right: parent.right
                        top: parent.top; bottom: parent.bottom
                        leftMargin: 1; rightMargin: 1
                        topMargin: 1; bottomMargin: -1
                    }
                    radius: root.th ? root.th.radiusControl : 10
                    color: root.th
                           ? Qt.rgba(root.th.overlay.r, root.th.overlay.g, root.th.overlay.b, root.th.dark ? 0.24 : 0.07)
                           : "transparent"
                }

                // 卡片本体
                Rectangle {
                    id: cardBody
                    anchors.fill: parent
                    radius: root.th ? root.th.radiusControl : 10
                    color: {
                        if (!root.th) return "#FEFEFE"
                        if (cardSlot.isCurrent) return root.th.brandSoft
                        if (cardMouse.containsMouse) return root.th.surfaceHover
                        if (cardSlot.depthFromFront > 0.6)
                            return root.th.dark ? root.th.surface : root.th.surfaceSubtle
                        return root.th.dark ? root.th.surfaceSubtle : root.th.surface
                    }
                    border.width: (cardSlot.isCurrent || cardSlot.isPeekHovered) ? 1.5 : 1
                    border.color: {
                        if (!root.th) return "#E2E4E7"
                        if (cardSlot.isCurrent || cardSlot.isPeekHovered)
                            return cardSlot.kind === "bad" ? root.th.badFg : root.th.brand
                        if (cardSlot.kind === "bad")
                            return root.th.dark ? root.th.badFg : Qt.rgba(root.th.badFg.r, root.th.badFg.g, root.th.badFg.b, 0.45)
                        return cardSlot.depthFromFront > 0.6 ? root.th.borderStrong : root.th.border
                    }
                    clip: true

                    // 左侧状态/选中语义色条（与列表行视觉血统统一）
                    Rectangle {
                        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                        width: cardSlot.isCurrent ? 4 : 3
                        color: {
                            if (!root.th) return "#16A35B"
                            if (cardSlot.isCurrent)
                                return cardSlot.kind === "bad" ? root.th.badFg : root.th.brand
                            return root.th.fg(cardSlot.kind)
                        }
                        opacity: cardSlot.isCurrent ? 1.0 : 0.72
                    }

                    // 卡片内容行（与表头、列表行共享同一列宽栅格，视觉垂直对齐）
                    RowLayout {
                        anchors {
                            left: parent.left
                            right: parent.right
                            verticalCenter: parent.verticalCenter
                            leftMargin: root.th ? root.th.gapM : 12
                            rightMargin: (cardSlot.isTopFront && root.hiddenCount > 0) ? 92 : (root.th ? root.th.gapM : 12)
                        }
                        spacing: root.th ? root.th.gapM : 12

                        Text {
                            Layout.preferredWidth: root.colPartW
                            text: cardSlot.hasRow ? (cardSlot.rowObj.partNo || "") : ""
                            color: root.th ? root.th.textPrimary : "#151515"
                            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                            font.pixelSize: root.th ? root.th.fsBodySmall : 13
                            font.bold: cardSlot.isCurrent
                            elide: Text.ElideRight
                        }
                        Text {
                            Layout.preferredWidth: root.colVerW
                            text: cardSlot.hasRow ? (cardSlot.rowObj.version || "") : ""
                            color: root.th ? root.th.textSecondary : "#66666A"
                            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                            font.pixelSize: root.th ? root.th.fsCaption : 12
                            elide: Text.ElideRight
                        }
                        Text {
                            Layout.fillWidth: true
                            text: cardSlot.hasRow ? (cardSlot.rowObj.fileName || "") : ""
                            color: root.th ? root.th.textPrimary : "#151515"
                            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                            font.pixelSize: root.th ? root.th.fsBodySmall : 13
                            font.bold: cardSlot.kind === "bad" || cardSlot.isCurrent
                            elide: Text.ElideMiddle
                        }
                        Pill {
                            Layout.minimumWidth: root.colStatusMinW
                            th: root.th
                            kind: cardSlot.kind
                            label: cardSlot.hasRow ? (cardSlot.rowObj.statusText || "") : ""
                        }
                        Text {
                            Layout.preferredWidth: root.colCheckW
                            visible: deckContainer.width >= 520
                            text: {
                                if (!cardSlot.hasRow) return ""
                                var issues = cardSlot.rowObj.issueTotal || 0
                                var total = cardSlot.rowObj.checkTotal || 0
                                return issues > 0 ? ("异常 " + issues + " 项") : ("共 " + total + " 项")
                            }
                            color: (cardSlot.hasRow && (cardSlot.rowObj.issueTotal || 0) > 0)
                                   ? (root.th ? root.th.badFg : "#D8323B")
                                   : (root.th ? root.th.textSecondary : "#66666A")
                            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                            font.pixelSize: root.th ? root.th.fsCaption : 12
                            horizontalAlignment: Text.AlignRight
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: cardMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onWheel: root._forwardWheelToList(wheel)
                        onClicked: {
                            if (cardSlot.hasRow) {
                                root.scrollToRow(cardSlot.rowIndex)
                                root.cardActivated(cardSlot.rowIndex)
                            }
                        }
                    }

                    ToolTip.visible: cardMouse.containsMouse && cardSlot.hasRow
                    ToolTip.delay: 350
                    ToolTip.text: cardSlot.hasRow
                        ? ((cardSlot.rowObj.partNo || "") + " · " + (cardSlot.rowObj.fileName || "") + "（" + (cardSlot.rowObj.statusText || "") + "）— 点击回到该行")
                        : ""
                }
            }
        }

        // 超限计数徽章（超过 3 层时显示在最前主卡右侧，点击一键回到顶部）
        Rectangle {
            id: overflowBadge
            z: 10
            visible: root.stackActive && root.hiddenCount > 0
            height: 24
            width: badgeLabel.implicitWidth + 18
            radius: root.th ? root.th.radiusPill : 999
            anchors.right: parent.right
            anchors.rightMargin: root.th ? root.th.gapS : 8
            y: Math.max(root.topPad, root.currentDeckHeight - root.cardHeight) + (root.cardHeight - height) / 2
            color: badgeMouse.containsMouse
                   ? (root.th ? root.th.brand : "#16A35B")
                   : (root.th ? root.th.brandSoft : "#E5F6EB")
            border.width: 1
            border.color: root.th ? root.th.brandLine : "#8ACFA4"

            Text {
                id: badgeLabel
                anchors.centerIn: parent
                text: "↑ +" + root.hiddenCount + " 条"
                color: badgeMouse.containsMouse
                       ? (root.th ? root.th.glassText : "#FFFFFF")
                       : (root.th ? root.th.brandStrong : "#2B2A24")
                font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                font.pixelSize: root.th ? root.th.fsMicro : 11
                font.bold: true
            }

            MouseArea {
                id: badgeMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onWheel: root._forwardWheelToList(wheel)
                onClicked: {
                    root.scrollToTop()
                    root.scrollTopRequested()
                }
            }

            ToolTip.visible: badgeMouse.containsMouse
            ToolTip.delay: 250
            ToolTip.text: "上方已收起共 " + root.totalStackedCount + " 条文件（另藏 " + root.hiddenCount + " 条），点击回到顶部"
        }
    }
}
