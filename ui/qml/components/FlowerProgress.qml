import QtQuick 2.15

/* 花枝生长进度组件（参考视觉精绘版）：
   - 完整态：顶部精致文档徽章 + 主副标题 + 有机渐变藤蔓/垂挂铃兰小花/立体萌蜜蜂 + 深森林绿大号百分比 + 进度明细
   - 紧凑态（compact: true）：无顶部徽章，左侧同款精绘花枝蜜蜂，右侧深绿百分比与状态文案，适配已有列表重扫
   - 完整保留 7 态：0% 空枝 / 真实生长沿途开花 / 0.9s 停滞采蜜 / 100% 四步钻苞绽放飞走 / 不确定态 / 取消定格 / 重置
   - 配色全部取自 Theme.qml 浅/深双主题令牌，Qt 5.15 / Win7 Canvas 全兼容；不拦截点击、不抢焦点 */
Item {
    id: root
    enabled: false
    focus: false

    property QtObject th
    property real progress: 0
    property bool active: false
    property bool indeterminate: false
    property bool cancelled: false
    property bool compact: false
    property bool lowPerf: false
    property int flowerCount: 8
    property int stallTimeoutMs: 900

    property string titleText: "文件复核中"
    property string subtitleText: "正在生成预览与检查结果"
    property string busyText: "处理中…"
    property string waitingText: "等待开始"
    property string indeterminateText: "正在扫描目录…"
    property string stallText: "等待响应…"
    property string doneText: "完成"
    property string cancelledText: "已取消"
    property string detailText: ""

    signal finaleFinished()

    property real shown: 0
    property real shownDuration: 90
    property real indeterminateWave: 0.14
    property real lastProgress: 0
    property bool stalled: false
    property bool completed: false
    property bool finaleRunning: false
    property bool pendingFinale: false
    property int paintNonce: 0

    implicitWidth: compact ? 520 : 420
    implicitHeight: compact ? 92 : 300

    readonly property bool simplified: lowPerf || stage.width < 320 || flowerCount <= 5
    readonly property real drawProgress: indeterminate ? indeterminateWave : shown
    readonly property real unitScale: Math.max(0.58, Math.min(1.0, stage.width / (compact ? 360 : 340)))

    // 全部取自 Theme.qml 现有浅/深双主题令牌
    readonly property color cSurface: th ? th.surface : "transparent"
    readonly property color cSurfaceSubtle: th ? th.surfaceSubtle : "transparent"
    readonly property color cBorder: th ? th.border : "transparent"
    readonly property color cBranch: th ? th.brand : "transparent"
    readonly property color cBranchLight: th ? th.brandLine : "transparent"
    readonly property color cPetalFill: th ? th.brandSoft : "transparent"
    readonly property color cPetalEdge: th ? th.brandLine : "transparent"
    readonly property color cPetalDeep: th ? th.brand : "transparent"
    readonly property color cCenter: th ? th.warnBg : "transparent"
    readonly property color cCenterEdge: th ? th.warnFg : "transparent"
    readonly property color cPercent: th ? th.okFg : "transparent"
    readonly property color cText: th ? th.textPrimary : "transparent"
    readonly property color cSub: th ? th.textSecondary : "transparent"
    readonly property color cBeeStroke: th ? (th.dark ? th.textPrimary : th.brandStrong) : "transparent"
    readonly property color cBeeBodyLight: th ? (th.dark ? th.warnFg : th.warnBg) : "transparent"
    readonly property color cBeeBodyDeep: th ? (th.dark ? th.warnBg : th.warnFg) : "transparent"
    readonly property color cWing: th ? th.glassText : "transparent"
    readonly property color cBadgeBg: th ? th.brandSoft : "transparent"
    readonly property color cBadgeStroke: th ? th.brandLine : "transparent"
    readonly property color cBadgeAccent: th ? th.brand : "transparent"

    // 7 朵沿途垂挂铃兰/钟形小花（大小递增） + 第 8 朵枝头最大花苞绽放
    readonly property var fullStops: [0.13, 0.25, 0.37, 0.49, 0.61, 0.73, 0.85]
    readonly property var fullSizes: [0.64, 0.70, 0.76, 0.82, 0.88, 0.94, 1.00]
    readonly property var slimStops: [0.18, 0.40, 0.62, 0.82]
    readonly property var slimSizes: [0.68, 0.78, 0.88, 1.00]
    readonly property var activeStops: simplified ? slimStops : fullStops
    readonly property var activeSizes: simplified ? slimSizes : fullSizes
    readonly property var leafStops: [0.19, 0.32, 0.45, 0.56, 0.68, 0.79]

    readonly property bool showTipBud: drawProgress > 0.01 && finalBloom.fs < 0.08
    readonly property real tipBudT: (completed || finaleRunning) ? 1.0 : drawProgress
    readonly property string headerSubLine: {
        if (cancelled) return cancelledText
        if (completed) return doneText
        if (stalled) return stallText
        if (indeterminate && active) return indeterminateText
        return subtitleText
    }
    readonly property string footerLine: {
        if (cancelled) return detailText || cancelledText
        if (completed || finaleRunning) return detailText || doneText
        if (indeterminate && active) return detailText || indeterminateText
        if (!active && progress <= 0.001) return waitingText
        if (stalled) return detailText ? (stallText + " · " + detailText) : stallText
        return detailText || busyText
    }

    // 参考图风格的柔和 S 型藤蔓曲线（左侧微垂起芽 -> 中段优雅起伏 -> 枝头轻扬）
    function pt(t) {
        var c = Math.max(0, Math.min(1, t))
        var w = Math.max(100, stage.width)
        var h = Math.max(64, stage.height)
        var padL = Math.max(18, 22 * unitScale)
        var padR = Math.max(38, 52 * unitScale)
        var span = Math.max(40, w - padL - padR)
        var p0x = padL
        var p0y = 0.54 * h
        var p1x = padL + 0.30 * span
        var p1y = 0.76 * h
        var p2x = padL + 0.66 * span
        var p2y = 0.24 * h
        var p3x = padL + span
        var p3y = 0.46 * h
        var m = 1 - c
        return {
            x: m * m * m * p0x + 3 * m * m * c * p1x + 3 * m * c * c * p2x + c * c * c * p3x,
            y: m * m * m * p0y + 3 * m * m * c * p1y + 3 * m * c * c * p2y + c * c * c * p3y
        }
    }

    function tangentAngle(t) {
        var a = pt(Math.max(0, t - 0.015))
        var b = pt(Math.min(1, t + 0.015))
        return Math.atan2(b.y - a.y, b.x - a.x)
    }

    function xAt(t) { return pt(t).x }
    function yAt(t) { return pt(t).y }

    function nearestOpenedFlowerT(v) {
        var best = -1
        for (var i = 0; i < activeStops.length; i++) {
            if (activeStops[i] <= v + 0.002)
                best = activeStops[i]
        }
        return best >= 0 ? best : Math.max(0.05, v)
    }

    function resetAll() {
        finale.stop()
        stallTimer.stop()
        finaleRunning = false
        pendingFinale = false
        completed = false
        stalled = false
        lastProgress = 0
        shownDuration = 90
        shownAnimation.enabled = false
        shown = 0
        shownAnimation.enabled = true
        indeterminateWave = 0.14
        bee.extraX = 0
        bee.extraY = 0
        bee.beeO = 1
        bee.beeS = 1
        bee.beeTilt = -5
        finalBloom.fs = 0
        finalBloom.glow = 0
        paintNonce += 1
        branchCanvas.requestPaint()
    }

    function maybeStartFinale() {
        if (cancelled || indeterminate || completed || finaleRunning)
            return
        if (lastProgress < 0.995)
            return
        stallTimer.stop()
        stalled = false
        if (shown < 0.985) {
            pendingFinale = true
            return
        }
        pendingFinale = false
        finaleRunning = true
        finale.restart()
    }

    onVisibleChanged: {
        if (visible) {
            paintNonce += 1
            branchCanvas.requestPaint()
            docBadge.requestPaint()
            waveDecor.requestPaint()
            budCanvas.requestPaint()
            bloomCanvas.requestPaint()
            beeBody.requestPaint()
            backWing.requestPaint()
            frontWing.requestPaint()
        }
    }

    onShownChanged: {
        if (pendingFinale && shown >= 0.985 && !cancelled && !indeterminate && !completed && !finaleRunning) {
            pendingFinale = false
            finaleRunning = true
            finale.restart()
        }
    }

    onProgressChanged: {
        var clamped = Math.max(0, Math.min(1, progress))
        if (cancelled)
            return
        if (clamped < 0.005 || clamped < lastProgress - 0.005) {
            resetAll()
            if (clamped < 0.005)
                return
        }
        // 实时紧贴后端真实扫描进度，不做额外人为拖慢
        shownDuration = 90
        lastProgress = clamped
        shown = clamped
        stalled = false
        if (!indeterminate && active && clamped > 0.005 && clamped < 0.995) {
            stallTimer.restart()
        } else {
            stallTimer.stop()
        }
        maybeStartFinale()
    }

    onIndeterminateChanged: {
        if (indeterminate) {
            stallTimer.stop()
            stalled = false
        } else {
            if (active && !cancelled && progress > 0.005 && progress < 0.995)
                stallTimer.restart()
            maybeStartFinale()
        }
        branchCanvas.requestPaint()
    }

    onCancelledChanged: {
        if (cancelled) {
            stallTimer.stop()
            finale.stop()
            pendingFinale = false
            finaleRunning = false
            completed = false
            stalled = false
        }
    }

    onActiveChanged: {
        if (active && !cancelled && progress < 0.005 && (completed || finaleRunning || pendingFinale))
            resetAll()
        if (!active && !finaleRunning && !pendingFinale && !completed)
            stallTimer.stop()
    }

    Behavior on shown {
        id: shownAnimation
        NumberAnimation { duration: root.shownDuration; easing.type: Easing.OutCubic }
    }

    SequentialAnimation on indeterminateWave {
        running: root.active && root.indeterminate && !root.cancelled
        loops: Animation.Infinite
        NumberAnimation { from: 0.10; to: 0.34; duration: 1500; easing.type: Easing.InOutSine }
        NumberAnimation { from: 0.34; to: 0.20; duration: 1100; easing.type: Easing.InOutSine }
    }

    Timer {
        id: stallTimer
        interval: Math.max(200, root.stallTimeoutMs)
        onTriggered: {
            if (root.active && !root.cancelled && !root.indeterminate
                && root.progress > 0.005 && root.progress < 0.995 && !root.finaleRunning) {
                root.stalled = true
            }
        }
    }

    // ------------------------------------------------------------ 完整态柔美卡片底面（参考图构图）
    Rectangle {
        id: cardBg
        anchors.fill: parent
        visible: !root.compact
        radius: root.th ? root.th.radiusCard : 20
        color: root.cSurface
        border.width: 1
        border.color: root.cBorder
        clip: true

        // 底部极浅的柔和弧形水纹底饰（克制雅致）
        Canvas {
            id: waveDecor
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 54
            opacity: root.th && root.th.dark ? 0.14 : 0.45
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                ctx.fillStyle = root.cPetalFill
                ctx.beginPath()
                ctx.moveTo(0, height * 0.55)
                ctx.bezierCurveTo(width * 0.35, height * 0.92, width * 0.70, height * 0.12, width, height * 0.28)
                ctx.lineTo(width, height)
                ctx.lineTo(0, height)
                ctx.closePath()
                ctx.fill()
            }
            Connections {
                target: root
                function onCPetalFillChanged() { waveDecor.requestPaint() }
            }
            onWidthChanged: requestPaint()
        }
    }

    // ------------------------------------------------------------ 完整态顶部：文档勾选徽章 + 主副标题
    Column {
        id: headerBlock
        visible: !root.compact
        anchors {
            top: parent.top
            left: parent.left
            right: parent.right
            topMargin: root.th ? root.th.gapL : 16
            leftMargin: root.th ? root.th.gapL : 16
            rightMargin: root.th ? root.th.gapL : 16
        }
        spacing: 4

        // 参考图同款：柔润文档卡片 + 右下角绿色勾选圆章
        Canvas {
            id: docBadge
            width: 48
            height: 48
            anchors.horizontalCenter: parent.horizontalCenter
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)

                // 文档主体（圆角折角矩形）
                ctx.save()
                ctx.fillStyle = root.cBadgeBg
                ctx.strokeStyle = root.cBadgeStroke
                ctx.lineWidth = 2.0
                ctx.beginPath()
                ctx.moveTo(10, 6)
                ctx.lineTo(27, 6)
                ctx.lineTo(35, 14)
                ctx.lineTo(35, 36)
                ctx.quadraticCurveTo(35, 40, 31, 40)
                ctx.lineTo(10, 40)
                ctx.quadraticCurveTo(6, 40, 6, 36)
                ctx.lineTo(6, 10)
                ctx.quadraticCurveTo(6, 6, 10, 6)
                ctx.closePath()
                ctx.fill()
                ctx.stroke()

                // 右上折角
                ctx.fillStyle = root.cBadgeStroke
                ctx.beginPath()
                ctx.moveTo(27, 6)
                ctx.lineTo(27, 14)
                ctx.lineTo(35, 14)
                ctx.closePath()
                ctx.fill()

                // 文档内部两条柔和横线
                ctx.strokeStyle = root.cBadgeStroke
                ctx.lineWidth = 2.2
                ctx.lineCap = "round"
                ctx.beginPath()
                ctx.moveTo(12, 19); ctx.lineTo(25, 19)
                ctx.moveTo(12, 26); ctx.lineTo(22, 26)
                ctx.stroke()

                // 右下角绿色圆形勾选徽章
                ctx.fillStyle = root.cSurface
                ctx.beginPath()
                ctx.arc(33, 33, 10.5, 0, Math.PI * 2)
                ctx.fill()

                ctx.fillStyle = root.cBadgeAccent
                ctx.beginPath()
                ctx.arc(33, 33, 8.8, 0, Math.PI * 2)
                ctx.fill()

                // 白色圆润对勾
                ctx.strokeStyle = root.cWing
                ctx.lineWidth = 2.2
                ctx.lineCap = "round"
                ctx.lineJoin = "round"
                ctx.beginPath()
                ctx.moveTo(29.2, 33.2)
                ctx.lineTo(31.8, 35.8)
                ctx.lineTo(37.2, 30.2)
                ctx.stroke()
                ctx.restore()
            }
            Connections {
                target: root
                function onCBadgeBgChanged() { docBadge.requestPaint() }
                function onCBadgeAccentChanged() { docBadge.requestPaint() }
            }
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.titleText
            color: root.cText
            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
            font.pixelSize: root.th ? root.th.fsSection + 2 : 20
            font.bold: true
            elide: Text.ElideRight
        }

        Text {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            text: root.headerSubLine
            color: root.cSub
            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
            font.pixelSize: root.th ? root.th.fsBodySmall : 13
            elide: Text.ElideRight
        }
    }

    // ------------------------------------------------------------ 中部舞台：有机藤蔓 + 垂挂小花 + 花苞 + 萌蜜蜂
    Item {
        id: stage
        anchors {
            left: parent.left
            top: root.compact ? parent.top : headerBlock.bottom
            right: root.compact ? readouts.left : parent.right
            bottom: root.compact ? parent.bottom : readouts.top
            leftMargin: root.compact ? 0 : (root.th ? root.th.gapM : 12)
            rightMargin: root.compact ? (root.th ? root.th.gapM : 12) : (root.th ? root.th.gapM : 12)
            topMargin: root.compact ? 0 : 4
            bottomMargin: root.compact ? 0 : 2
        }
        clip: true

        // 1. 有机粗细渐变藤蔓 + 嫩叶
        Canvas {
            id: branchCanvas
            anchors.fill: parent
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                var prog = root.drawProgress
                if (prog <= 0.001)
                    return

                var steps = root.simplified ? 30 : 48
                var sc = root.unitScale

                // 起笔小芽点
                var pStart = root.pt(0)
                ctx.save()
                ctx.fillStyle = root.cBranch
                ctx.beginPath()
                ctx.arc(pStart.x, pStart.y, 2.8 * sc, 0, Math.PI * 2)
                ctx.fill()
                ctx.restore()

                // 分段绘制粗细自然渐细的有机藤蔓（左根部约 4.2px -> 枝头约 2.0px）
                ctx.lineCap = "round"
                ctx.lineJoin = "round"
                for (var i = 0; i < steps; i++) {
                    var t0 = prog * i / steps
                    var t1 = prog * (i + 1) / steps
                    var a = root.pt(t0)
                    var b = root.pt(t1)
                    var wSeg = (4.0 - 1.9 * t0) * sc

                    // 柔和底影
                    ctx.strokeStyle = root.cPetalFill
                    ctx.lineWidth = wSeg + 2.0 * sc
                    ctx.beginPath()
                    ctx.moveTo(a.x, a.y + 1.2 * sc)
                    ctx.lineTo(b.x, b.y + 1.2 * sc)
                    ctx.stroke()

                    // 品牌绿主枝
                    ctx.strokeStyle = root.cBranch
                    ctx.lineWidth = wSeg
                    ctx.beginPath()
                    ctx.moveTo(a.x, a.y)
                    ctx.lineTo(b.x, b.y)
                    ctx.stroke()

                    // 顶部极细柔光高光线
                    if (!root.simplified) {
                        ctx.strokeStyle = root.cBranchLight
                        ctx.lineWidth = Math.max(0.8, wSeg * 0.30)
                        ctx.beginPath()
                        ctx.moveTo(a.x, a.y - 0.6 * sc)
                        ctx.lineTo(b.x, b.y - 0.6 * sc)
                        ctx.stroke()
                    }
                }

                // 沿途嫩绿尖叶（水滴叶形 + 细叶脉）
                if (!root.simplified && !root.indeterminate) {
                    var leafLen = 11.5 * sc
                    for (var k = 0; k < root.leafStops.length; k++) {
                        var lt = root.leafStops[k]
                        if (prog < lt)
                            continue
                        var q = root.pt(lt)
                        var ang = root.tangentAngle(lt)
                        var side = (k % 2 === 0) ? -1 : 1
                        ctx.save()
                        ctx.translate(q.x, q.y)
                        ctx.rotate(ang + side * 0.72)
                        var lg = ctx.createLinearGradient(0, 0, leafLen, 0)
                        lg.addColorStop(0, root.cBranch)
                        lg.addColorStop(1, root.cBranchLight)
                        ctx.fillStyle = lg
                        ctx.beginPath()
                        ctx.moveTo(0, 0)
                        ctx.quadraticCurveTo(leafLen * 0.45, -leafLen * 0.40, leafLen, 0)
                        ctx.quadraticCurveTo(leafLen * 0.45, leafLen * 0.34, 0, 0)
                        ctx.fill()
                        ctx.strokeStyle = root.cPetalFill
                        ctx.lineWidth = 0.8
                        ctx.beginPath()
                        ctx.moveTo(leafLen * 0.15, 0)
                        ctx.lineTo(leafLen * 0.78, 0)
                        ctx.stroke()
                        ctx.restore()
                    }
                }
            }
            Connections {
                target: root
                function onDrawProgressChanged() { branchCanvas.requestPaint() }
                function onSimplifiedChanged() { branchCanvas.requestPaint() }
                function onCBranchChanged() { branchCanvas.requestPaint() }
            }
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
        }

        // 2. 沿途 7 朵垂挂铃兰 / 柔美钟形小花（参考图造型，令牌柔和渐变）
        Repeater {
            model: root.activeStops.length
            delegate: Item {
                id: fl
                property real stopT: index < root.activeStops.length ? root.activeStops[index] : 0
                property real sizeRatio: index < root.activeSizes.length ? root.activeSizes[index] : 0
                property bool opened: !root.indeterminate && root.drawProgress >= stopT - 0.004
                property real sc: opened ? sizeRatio : 0
                property real tiltDeg: (index % 2 === 0 ? -7 : 6)
                property real baseW: (root.compact ? 24 : 30) * root.unitScale
                property real baseH: (root.compact ? 30 : 38) * root.unitScale

                width: baseW
                height: baseH
                x: root.xAt(stopT) - width * 0.5
                y: root.yAt(stopT) - 2 * root.unitScale
                transformOrigin: Item.Top
                rotation: tiltDeg
                scale: sc
                opacity: sc > 0.02 ? 1 : 0
                Behavior on sc { NumberAnimation { duration: 280; easing.type: Easing.OutBack } }

                Canvas {
                    id: flCanvas
                    anchors.fill: parent
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        var cx = width * 0.5
                        var topY = 2
                        var cupTop = height * 0.24
                        var cupBot = height * 0.82
                        var halfW = width * 0.36

                        // 细弯垂挂花梗
                        ctx.strokeStyle = root.cBranch
                        ctx.lineWidth = Math.max(1.2, 1.5 * root.unitScale)
                        ctx.lineCap = "round"
                        ctx.beginPath()
                        ctx.moveTo(cx, topY)
                        ctx.quadraticCurveTo(cx + 2, (topY + cupTop) * 0.5, cx, cupTop + 2)
                        ctx.stroke()

                        // 垂挂钟形柔美花冠（三瓣波浪裙边 + 渐变填充）
                        var fg = ctx.createLinearGradient(cx, cupTop, cx, cupBot)
                        fg.addColorStop(0.0, root.cPetalEdge)
                        fg.addColorStop(0.45, root.cPetalFill)
                        fg.addColorStop(1.0, root.cSurface)
                        ctx.fillStyle = fg
                        ctx.strokeStyle = root.cPetalEdge
                        ctx.lineWidth = Math.max(1.0, 1.2 * root.unitScale)
                        ctx.beginPath()
                        ctx.moveTo(cx, cupTop)
                        ctx.bezierCurveTo(cx - halfW * 0.9, cupTop + 2, cx - halfW * 1.15, cupBot - 6, cx - halfW, cupBot)
                        ctx.quadraticCurveTo(cx - halfW * 0.45, cupBot - 3.5, cx, cupBot + 2.5)
                        ctx.quadraticCurveTo(cx + halfW * 0.45, cupBot - 3.5, cx + halfW, cupBot)
                        ctx.bezierCurveTo(cx + halfW * 1.15, cupBot - 6, cx + halfW * 0.9, cupTop + 2, cx, cupTop)
                        ctx.closePath()
                        ctx.fill()
                        ctx.stroke()

                        // 花冠内部柔和立褶线
                        ctx.strokeStyle = root.cPetalEdge
                        ctx.globalAlpha = 0.38
                        ctx.lineWidth = 0.9
                        ctx.beginPath()
                        ctx.moveTo(cx - halfW * 0.25, cupTop + 3)
                        ctx.quadraticCurveTo(cx - halfW * 0.36, (cupTop + cupBot) * 0.55, cx - halfW * 0.32, cupBot - 2)
                        ctx.moveTo(cx + halfW * 0.25, cupTop + 3)
                        ctx.quadraticCurveTo(cx + halfW * 0.36, (cupTop + cupBot) * 0.55, cx + halfW * 0.32, cupBot - 2)
                        ctx.stroke()
                        ctx.globalAlpha = 1.0

                        // 花口探出的暖黄小花蕊
                        ctx.fillStyle = root.cCenter
                        ctx.strokeStyle = root.cCenterEdge
                        ctx.lineWidth = 1.0
                        ctx.beginPath()
                        ctx.arc(cx, cupBot + 2.2, Math.max(2.0, width * 0.085), 0, Math.PI * 2)
                        ctx.fill()
                        ctx.stroke()

                        // 顶部柔绿小花萼
                        ctx.fillStyle = root.cBranch
                        ctx.beginPath()
                        ctx.moveTo(cx - halfW * 0.48, cupTop + 3.5)
                        ctx.quadraticCurveTo(cx, cupTop - 3.0, cx + halfW * 0.48, cupTop + 3.5)
                        ctx.quadraticCurveTo(cx, cupTop + 6.0, cx - halfW * 0.48, cupTop + 3.5)
                        ctx.fill()
                    }
                    Connections {
                        target: root
                        function onCPetalFillChanged() { flCanvas.requestPaint() }
                        function onCPetalEdgeChanged() { flCanvas.requestPaint() }
                        function onCCenterChanged() { flCanvas.requestPaint() }
                        function onPaintNonceChanged() { flCanvas.requestPaint() }
                    }
                    onWidthChanged: requestPaint()
                }
            }
        }

        // 3. 枝头常驻娇嫩花苞（生长全程随枝头前进并逐渐丰满，100% 成为最大花苞供蜜蜂钻入）
        Item {
            id: tipBud
            property real growthScale: 0.70 + 0.55 * Math.min(1.0, root.tipBudT)
            property real baseSize: (root.compact ? 22 : 28) * root.unitScale
            width: baseSize
            height: baseSize
            x: root.xAt(root.tipBudT) - width * 0.28
            y: root.yAt(root.tipBudT) - height * 0.50
            rotation: root.tangentAngle(root.tipBudT) * 180 / Math.PI
            scale: root.showTipBud ? growthScale : 0
            opacity: scale > 0.05 ? 1 : 0
            Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }

            Canvas {
                id: budCanvas
                anchors.fill: parent
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var cx = width * 0.56
                    var cy = height * 0.50
                    var rx = width * 0.34
                    var ry = height * 0.26

                    // 圆润饱满花苞体（柔绿+暖心渐变，兼容 Qt 5.15 无 ellipse）
                    ctx.save()
                    ctx.translate(cx, cy)
                    ctx.scale(1.0, ry / rx)
                    var bg = ctx.createRadialGradient(-rx * 0.2, -rx * 0.25, rx * 0.1, 0, 0, rx)
                    bg.addColorStop(0.0, root.cCenter)
                    bg.addColorStop(0.55, root.cPetalFill)
                    bg.addColorStop(1.0, root.cPetalEdge)
                    ctx.fillStyle = bg
                    ctx.strokeStyle = root.cPetalEdge
                    ctx.lineWidth = 1.2
                    ctx.beginPath()
                    ctx.arc(0, 0, rx, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.stroke()
                    ctx.restore()

                    // 左侧包裹萼托
                    ctx.fillStyle = root.cBranch
                    ctx.beginPath()
                    ctx.moveTo(cx - rx * 1.10, cy)
                    ctx.quadraticCurveTo(cx - rx * 0.25, cy - ry * 1.05, cx + rx * 0.05, cy - ry * 0.42)
                    ctx.quadraticCurveTo(cx - rx * 0.35, cy, cx + rx * 0.05, cy + ry * 0.42)
                    ctx.quadraticCurveTo(cx - rx * 0.25, cy + ry * 1.05, cx - rx * 1.10, cy)
                    ctx.closePath()
                    ctx.fill()
                }
                Connections {
                    target: root
                    function onCPetalFillChanged() { budCanvas.requestPaint() }
                    function onCBranchChanged() { budCanvas.requestPaint() }
                    function onCCenterChanged() { budCanvas.requestPaint() }
                }
                onWidthChanged: requestPaint()
            }
        }

        // 4. 第 8 朵最大重瓣绽放花（仅 100% 时过冲绽放 + 一圈极淡品牌色柔光晕）
        Item {
            id: finalBloom
            property real fs: 0
            property real glow: 0
            property real baseSize: (root.compact ? 56 : 74) * root.unitScale
            width: baseSize
            height: baseSize
            x: root.xAt(1) - width * 0.50
            y: root.yAt(1) - height * 0.50
            scale: fs
            opacity: fs > 0.01 ? 1 : 0

            // 仅 100% 绽放时允许的极淡品牌光晕
            Rectangle {
                anchors.centerIn: parent
                width: parent.width * 1.22
                height: parent.height * 1.22
                radius: width / 2
                color: root.cBranch
                opacity: finalBloom.glow * 0.14
            }

            Canvas {
                id: bloomCanvas
                anchors.fill: parent
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var cx = width / 2
                    var cy = height / 2
                    var R = width * 0.40

                    // 外层 6 片舒展水滴花瓣
                    for (var i = 0; i < 6; i++) {
                        var a = i * Math.PI * 2 / 6 - Math.PI / 2
                        ctx.save()
                        ctx.translate(cx, cy)
                        ctx.rotate(a)
                        var pg = ctx.createLinearGradient(0, 0, 0, -R)
                        pg.addColorStop(0.0, root.cPetalEdge)
                        pg.addColorStop(0.45, root.cPetalFill)
                        pg.addColorStop(1.0, root.cSurface)
                        ctx.fillStyle = pg
                        ctx.strokeStyle = root.cPetalEdge
                        ctx.lineWidth = 1.2
                        ctx.beginPath()
                        ctx.moveTo(0, -R * 0.15)
                        ctx.bezierCurveTo(-R * 0.38, -R * 0.45, -R * 0.34, -R * 0.98, 0, -R)
                        ctx.bezierCurveTo(R * 0.34, -R * 0.98, R * 0.38, -R * 0.45, 0, -R * 0.15)
                        ctx.closePath()
                        ctx.fill()
                        ctx.stroke()
                        ctx.restore()
                    }

                    // 内层 6 片错位嫩瓣
                    for (var j = 0; j < 6; j++) {
                        var b = j * Math.PI * 2 / 6 - Math.PI / 2 + Math.PI / 6
                        ctx.save()
                        ctx.translate(cx, cy)
                        ctx.rotate(b)
                        ctx.fillStyle = root.cPetalFill
                        ctx.strokeStyle = root.cPetalEdge
                        ctx.lineWidth = 0.9
                        ctx.beginPath()
                        ctx.moveTo(0, -R * 0.12)
                        ctx.bezierCurveTo(-R * 0.24, -R * 0.32, -R * 0.20, -R * 0.66, 0, -R * 0.68)
                        ctx.bezierCurveTo(R * 0.20, -R * 0.66, R * 0.24, -R * 0.32, 0, -R * 0.12)
                        ctx.closePath()
                        ctx.fill()
                        ctx.stroke()
                        ctx.restore()
                    }

                    // 暖黄立体花心
                    var cg = ctx.createRadialGradient(cx - 2, cy - 2, 1, cx, cy, R * 0.28)
                    cg.addColorStop(0.0, root.cCenter)
                    cg.addColorStop(1.0, root.cCenterEdge)
                    ctx.fillStyle = cg
                    ctx.strokeStyle = root.cCenterEdge
                    ctx.lineWidth = 1.1
                    ctx.beginPath()
                    ctx.arc(cx, cy, R * 0.24, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.stroke()
                }
                Connections {
                    target: root
                    function onCPetalFillChanged() { bloomCanvas.requestPaint() }
                    function onCPetalEdgeChanged() { bloomCanvas.requestPaint() }
                    function onCCenterChanged() { bloomCanvas.requestPaint() }
                }
                onWidthChanged: requestPaint()
            }
        }

        // 5. 高精度 Canvas 立体萌蜜蜂（胖圆渐变身体 + 弧形条纹 + 眼神光小脸 + 薄纱扇动双翼）
        Item {
            id: bee
            property real extraX: 0
            property real extraY: 0
            property real beeO: 1
            property real beeS: 1
            property real beeTilt: -5
            property real boff: 0
            property real wingAngle: 0
            property real targetT: (root.completed || root.finaleRunning)
                ? 1.0
                : (root.stalled ? root.nearestOpenedFlowerT(root.drawProgress) : root.drawProgress)
            property real displayT: targetT
            property real beeLift: (root.stalled ? 18 : (root.compact ? 26 : 32)) * root.unitScale

            width: 44 * root.unitScale
            height: 36 * root.unitScale
            x: root.xAt(displayT) - width * 0.45 + extraX
            y: root.yAt(displayT) - beeLift + boff + extraY
            rotation: root.stalled ? 10 : beeTilt
            opacity: beeO
            scale: beeS
            visible: (root.active || root.finaleRunning || root.completed || root.cancelled) && root.drawProgress > 0.005

            Behavior on displayT { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Behavior on beeLift { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
            Behavior on rotation { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }

            // 正常跟随起伏
            SequentialAnimation on boff {
                running: bee.visible && !root.cancelled && !root.stalled && !root.finaleRunning && !root.completed
                loops: Animation.Infinite
                NumberAnimation { to: -4.0 * root.unitScale; duration: 520; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.4 * root.unitScale; duration: 520; easing.type: Easing.InOutSine }
            }
            // 停滞采蜜：更快更碎的小幅颤动
            SequentialAnimation on boff {
                running: bee.visible && root.stalled && !root.cancelled && !root.finaleRunning && !root.completed
                loops: Animation.Infinite
                NumberAnimation { to: -1.6 * root.unitScale; duration: 125; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.4 * root.unitScale; duration: 125; easing.type: Easing.InOutSine }
            }
            // 薄纱双翼轻盈扇动（低性能或取消时静止）
            SequentialAnimation on wingAngle {
                running: bee.visible && !root.simplified && !root.cancelled && !root.completed
                loops: Animation.Infinite
                NumberAnimation { to: -22; duration: root.stalled ? 60 : 88; easing.type: Easing.InOutSine }
                NumberAnimation { to: 8; duration: root.stalled ? 60 : 88; easing.type: Easing.InOutSine }
            }

            // 后薄纱翅膀
            Canvas {
                id: backWing
                x: parent.width * 0.30
                y: parent.height * 0.02
                width: parent.width * 0.34
                height: parent.height * 0.44
                transformOrigin: Item.Bottom
                rotation: -14 + bee.wingAngle * 0.8
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var wg = ctx.createLinearGradient(0, 0, width, height)
                    wg.addColorStop(0.0, root.cWing)
                    wg.addColorStop(1.0, root.cPetalFill)
                    ctx.fillStyle = wg
                    ctx.globalAlpha = 0.72
                    ctx.strokeStyle = root.cPetalEdge
                    ctx.lineWidth = 1.0
                    ctx.beginPath()
                    ctx.moveTo(width * 0.55, height * 0.92)
                    ctx.bezierCurveTo(width * 0.05, height * 0.62, width * 0.08, height * 0.08, width * 0.52, height * 0.08)
                    ctx.bezierCurveTo(width * 0.94, height * 0.08, width * 0.92, height * 0.64, width * 0.55, height * 0.92)
                    ctx.closePath()
                    ctx.fill()
                    ctx.stroke()
                }
                Connections {
                    target: root
                    function onCPetalEdgeChanged() { backWing.requestPaint() }
                }
                onWidthChanged: requestPaint()
            }

            // 蜜蜂胖圆立体身体 + 弧形条纹 + 萌脸大眼 + 触角（静态缓存一次绘制）
            Canvas {
                id: beeBody
                anchors.fill: parent
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var bx = width * 0.46
                    var by = height * 0.64
                    var rx = width * 0.28
                    var ry = height * 0.22

                    // 小尾针（左端）
                    ctx.fillStyle = root.cBeeStroke
                    ctx.beginPath()
                    ctx.moveTo(bx - rx * 1.18, by + ry * 0.08)
                    ctx.lineTo(bx - rx * 0.85, by - ry * 0.16)
                    ctx.lineTo(bx - rx * 0.85, by + ry * 0.24)
                    ctx.closePath()
                    ctx.fill()

                    // 胖椭球暖黄身体（clip 内部画弧形条纹，呈现圆滚滚立体感）
                    ctx.save()
                    ctx.translate(bx, by)
                    ctx.scale(1.0, ry / rx)
                    ctx.beginPath()
                    ctx.arc(0, 0, rx, 0, Math.PI * 2)
                    var bg = ctx.createRadialGradient(-rx * 0.15, -rx * 0.35, rx * 0.1, 0, 0, rx * 1.05)
                    bg.addColorStop(0.0, root.cBeeBodyLight)
                    bg.addColorStop(0.75, root.cBeeBodyLight)
                    bg.addColorStop(1.0, root.cBeeBodyDeep)
                    ctx.fillStyle = bg
                    ctx.fill()
                    ctx.save()
                    ctx.clip()

                    // 两道顺着球面弯曲的深棕条纹
                    ctx.strokeStyle = root.cBeeStroke
                    ctx.lineWidth = rx * 0.26
                    ctx.beginPath()
                    ctx.moveTo(-rx * 0.36, -rx * 1.1)
                    ctx.quadraticCurveTo(-rx * 0.56, 0, -rx * 0.36, rx * 1.1)
                    ctx.moveTo(rx * 0.14, -rx * 1.1)
                    ctx.quadraticCurveTo(-rx * 0.04, 0, rx * 0.14, rx * 1.1)
                    ctx.stroke()

                    // 顶部柔亮高光弧
                    ctx.fillStyle = root.cWing
                    ctx.globalAlpha = 0.42
                    ctx.beginPath()
                    ctx.arc(-rx * 0.08, -rx * 0.52, rx * 0.42, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.restore()

                    // 精致细描边
                    ctx.strokeStyle = root.cBeeStroke
                    ctx.lineWidth = 1.3
                    ctx.beginPath()
                    ctx.arc(0, 0, rx, 0, Math.PI * 2)
                    ctx.stroke()
                    ctx.restore()

                    // 圆圆小脑袋（右侧）
                    var hx = bx + rx * 0.95
                    var hy = by - ry * 0.12
                    var hr = height * 0.19
                    ctx.fillStyle = root.cBeeStroke
                    ctx.beginPath()
                    ctx.arc(hx, hy, hr, 0, Math.PI * 2)
                    ctx.fill()

                    // 俏皮触角
                    ctx.strokeStyle = root.cBeeStroke
                    ctx.lineWidth = 1.2
                    ctx.lineCap = "round"
                    ctx.beginPath()
                    ctx.moveTo(hx + hr * 0.15, hy - hr * 0.85)
                    ctx.quadraticCurveTo(hx + hr * 0.55, hy - hr * 1.65, hx + hr * 0.95, hy - hr * 1.35)
                    ctx.stroke()
                    ctx.fillStyle = root.cBeeStroke
                    ctx.beginPath()
                    ctx.arc(hx + hr * 0.95, hy - hr * 1.35, 1.4, 0, Math.PI * 2)
                    ctx.fill()

                    // 明亮圆眼睛（白眼白 + 深瞳孔 + 闪亮高光点）
                    var ex = hx + hr * 0.34
                    var ey = hy - hr * 0.12
                    ctx.fillStyle = root.cWing
                    ctx.beginPath()
                    ctx.arc(ex, ey, hr * 0.38, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.fillStyle = root.cBeeStroke
                    ctx.beginPath()
                    ctx.arc(ex + hr * 0.08, ey, hr * 0.21, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.fillStyle = root.cWing
                    ctx.beginPath()
                    ctx.arc(ex + hr * 0.16, ey - hr * 0.10, hr * 0.09, 0, Math.PI * 2)
                    ctx.fill()
                }
                Connections {
                    target: root
                    function onCBeeStrokeChanged() { beeBody.requestPaint() }
                    function onCBeeBodyLightChanged() { beeBody.requestPaint() }
                }
                onWidthChanged: requestPaint()
            }

            // 前薄纱翅膀（更通透，位于身体前上方）
            Canvas {
                id: frontWing
                x: parent.width * 0.42
                y: parent.height * 0.08
                width: parent.width * 0.30
                height: parent.height * 0.38
                transformOrigin: Item.Bottom
                rotation: 12 + bee.wingAngle
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var wg = ctx.createLinearGradient(0, 0, width, height)
                    wg.addColorStop(0.0, root.cWing)
                    wg.addColorStop(1.0, root.cPetalFill)
                    ctx.fillStyle = wg
                    ctx.globalAlpha = 0.84
                    ctx.strokeStyle = root.cPetalEdge
                    ctx.lineWidth = 1.0
                    ctx.beginPath()
                    ctx.moveTo(width * 0.42, height * 0.92)
                    ctx.bezierCurveTo(width * 0.04, height * 0.62, width * 0.10, height * 0.08, width * 0.50, height * 0.08)
                    ctx.bezierCurveTo(width * 0.92, height * 0.08, width * 0.94, height * 0.62, width * 0.42, height * 0.92)
                    ctx.closePath()
                    ctx.fill()
                    ctx.stroke()
                }
                Connections {
                    target: root
                    function onCPetalEdgeChanged() { frontWing.requestPaint() }
                }
                onWidthChanged: requestPaint()
            }
        }
    }

    // ------------------------------------------------------------ 100% 四步收尾序列（节奏紧凑，与扫描完成对齐）
    SequentialAnimation {
        id: finale
        // 步骤 1：蜜蜂飞向末端最大花苞、钻进去并消失
        ParallelAnimation {
            NumberAnimation { target: bee; property: "extraX"; to: 8 * root.unitScale; duration: 140; easing.type: Easing.OutCubic }
            NumberAnimation { target: bee; property: "extraY"; to: 14 * root.unitScale; duration: 140; easing.type: Easing.InOutCubic }
            NumberAnimation { target: bee; property: "beeTilt"; to: 14; duration: 140; easing.type: Easing.OutCubic }
        }
        ParallelAnimation {
            NumberAnimation { target: bee; property: "beeS"; to: 0.12; duration: 140; easing.type: Easing.InCubic }
            NumberAnimation { target: bee; property: "beeO"; to: 0; duration: 140 }
        }
        // 步骤 2：最大花苞整朵绽放（先过冲再回落 + 一圈极淡品牌光晕）
        ParallelAnimation {
            NumberAnimation { target: finalBloom; property: "fs"; from: 0; to: 1.16; duration: 240; easing.type: Easing.OutBack }
            NumberAnimation { target: finalBloom; property: "glow"; from: 0; to: 1.0; duration: 240; easing.type: Easing.OutCubic }
        }
        ParallelAnimation {
            NumberAnimation { target: finalBloom; property: "fs"; to: 1.0; duration: 140; easing.type: Easing.OutCubic }
            NumberAnimation { target: finalBloom; property: "glow"; to: 0.40; duration: 160; easing.type: Easing.OutCubic }
        }
        // 步骤 3：蜜蜂从花心飞出、向右上方飞走并淡出
        ParallelAnimation {
            NumberAnimation { target: bee; property: "beeO"; to: 1; duration: 80 }
            NumberAnimation { target: bee; property: "beeS"; to: 1; duration: 80 }
            NumberAnimation { target: bee; property: "beeTilt"; to: -18; duration: 80 }
            NumberAnimation { target: bee; property: "extraY"; to: -2 * root.unitScale; duration: 80 }
        }
        ParallelAnimation {
            NumberAnimation { target: bee; property: "extraX"; to: 42 * root.unitScale; duration: 180; easing.type: Easing.OutCubic }
            NumberAnimation { target: bee; property: "extraY"; to: -32 * root.unitScale; duration: 180; easing.type: Easing.OutCubic }
        }
        ParallelAnimation {
            NumberAnimation { target: bee; property: "extraX"; to: 108 * root.unitScale; duration: 260; easing.type: Easing.InQuad }
            NumberAnimation { target: bee; property: "extraY"; to: -98 * root.unitScale; duration: 260; easing.type: Easing.InQuad }
            NumberAnimation { target: bee; property: "beeO"; to: 0; duration: 260 }
        }
        // 步骤 4：定格 100% 完成态并通知外部
        ScriptAction {
            script: {
                root.finaleRunning = false
                root.completed = true
                root.finaleFinished()
            }
        }
    }

    // ------------------------------------------------------------ 底部 / 右侧读数区（深森林绿百分比 + 进度明细）
    Column {
        id: readouts
        anchors {
            right: root.compact ? parent.right : undefined
            horizontalCenter: root.compact ? undefined : parent.horizontalCenter
            verticalCenter: root.compact ? parent.verticalCenter : undefined
            bottom: root.compact ? undefined : parent.bottom
            bottomMargin: root.compact ? 0 : (root.th ? root.th.gapL : 16)
            rightMargin: root.compact ? (root.th ? root.th.gapS : 8) : 0
        }
        width: root.compact ? Math.min(184, parent.width * 0.34) : Math.min(parent.width - 32, 360)
        spacing: 2

        Text {
            id: pctText
            width: parent.width
            horizontalAlignment: root.compact ? Text.AlignRight : Text.AlignHCenter
            visible: !root.indeterminate && (root.active || root.finaleRunning || root.completed || root.cancelled || root.progress > 0.001)
            text: (root.completed || root.finaleRunning ? 100 : Math.round(root.shown * 100)) + "%"
            color: root.cPercent
            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
            font.pixelSize: root.th ? (root.compact ? root.th.fsSection + 2 : root.th.fsKpi + 4) : 32
            font.bold: true
        }
        Text {
            width: parent.width
            horizontalAlignment: root.compact ? Text.AlignRight : Text.AlignHCenter
            text: root.footerLine
            color: root.cSub
            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
            font.pixelSize: root.th ? (root.compact ? root.th.fsCaption : root.th.fsBodySmall) : 13
            elide: Text.ElideRight
        }
    }
}
