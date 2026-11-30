import QtQuick 2.15

/* 花枝生长进度：枝干随进度生长，沿途开花，蜜蜂跟随；停滞时停在花上采蜜；100% 时钻进花苞、绽放、飞走。
   颜色全部来自 Theme 令牌；不拦截鼠标、不改变布局。 */
Item {
    id: root
    property var th
    property real progress: 0
    property bool active: false
    property string busyText: "正在处理…"
    property string waitingText: "等待开始"
    property string stallText: "等待响应…"
    property string doneText: "处理完成"

    property real shown: 0
    property bool stalled: false
    property bool completed: false
    property bool finaleRunning: false

    implicitWidth: 560
    implicitHeight: 156

    readonly property color cBranch: th ? th.brand : "#16A35B"
    readonly property color cPetal: th ? th.brandSoft : "#E5F6EB"
    readonly property color cPetalEdge: th ? th.brandLine : "#8ACFA4"
    readonly property color cCenter: th ? th.warnBg : "#FFF7D9"
    readonly property color cCenterEdge: th ? th.warnFg : "#775B00"
    readonly property color cText: th ? th.textPrimary : "#151515"
    readonly property color cSub: th ? th.textSecondary : "#66666A"
    readonly property color cBee: th ? th.brandStrong : "#2B2A24"
    readonly property color cStripe: th ? th.warnBg : "#FFF7D9"
    readonly property color cWing: "#D9FFFFFF"
    readonly property color cBeeBody: th && th.dark ? "#E9DCB0" : (th ? th.warnBg : "#FFF7D9")

    property var fT: [0.14, 0.26, 0.38, 0.50, 0.62, 0.74, 0.86]
    property var fS: [0.60, 0.70, 0.80, 0.72, 0.86, 0.78, 0.92]
    property var leafT: [0.20, 0.34, 0.56, 0.69, 0.80]

    function pt(t) {
        var w = width, h = height * 0.64
        var p0x = 0.05 * w, p0y = 0.70 * h
        var p1x = 0.33 * w, p1y = 0.20 * h
        var p2x = 0.63 * w, p2y = 0.98 * h
        var p3x = 0.94 * w, p3y = 0.46 * h
        var m = 1 - t
        return {
            x: m*m*m*p0x + 3*m*m*t*p1x + 3*m*t*t*p2x + t*t*t*p3x,
            y: m*m*m*p0y + 3*m*m*t*p1y + 3*m*t*t*p2y + t*t*t*p3y
        }
    }
    function xAt(t) { return pt(t).x }
    function yAt(t) { return pt(t).y }
    function nearestT(v) {
        var best = 0
        for (var i = 0; i < fT.length; i++) if (fT[i] <= v + 0.002) best = fT[i]
        return best
    }

    onProgressChanged: {
        shown = Math.max(0, Math.min(1, progress))
        stalled = false
        stallTimer.restart()
        if (progress >= 0.995 && !completed && !finaleRunning) {
            finaleRunning = true
            finale.restart()
        }
        if (progress < 0.005) resetAll()
    }
    function resetAll() {
        finaleRunning = false
        completed = false
        stalled = false
        shown = 0
        bee.extraX = 0
        bee.extraY = 0
        bee.beeO = 1
        bee.beeS = 1
        finalBloom.fs = 0
        finalBloom.glow = 0
    }

    Behavior on shown { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }

    Timer {
        id: stallTimer
        interval: 900
        onTriggered: if (root.progress > 0.01 && root.progress < 0.995 && !root.finaleRunning) root.stalled = true
    }

    Canvas {
        id: branchCanvas
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            if (root.shown <= 0) return
            ctx.strokeStyle = root.cBranch
            ctx.lineWidth = 3.2
            ctx.lineCap = "round"
            ctx.beginPath()
            var steps = 72
            for (var i = 0; i <= steps; i++) {
                var t = root.shown * i / steps
                var p = root.pt(t)
                if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y)
            }
            ctx.stroke()
            for (var k = 0; k < root.leafT.length; k++) {
                var lt = root.leafT[k]
                if (root.shown < lt) continue
                var q = root.pt(lt)
                ctx.save()
                ctx.translate(q.x, q.y)
                ctx.rotate(k % 2 === 0 ? -0.7 : 0.7)
                ctx.fillStyle = root.cBranch
                ctx.beginPath()
                ctx.moveTo(0, 0)
                ctx.quadraticCurveTo(4.5, -5, 0, -11)
                ctx.quadraticCurveTo(-4.5, -5, 0, 0)
                ctx.fill()
                ctx.restore()
            }
        }
        Connections {
            target: root
            function onShownChanged() { branchCanvas.requestPaint() }
            function onWidthChanged() { branchCanvas.requestPaint() }
            function onHeightChanged() { branchCanvas.requestPaint() }
        }
    }

    Repeater {
        model: root.fT.length
        delegate: Item {
            id: fl
            property real t: root.fT[index]
            property real target: root.shown >= root.fT[index] - 0.004 ? root.fS[index] : 0
            property real sc: target
            property int petalCount: index % 2 === 0 ? 5 : 6
            width: 44
            height: 44
            x: root.xAt(t) - width / 2
            y: root.yAt(t) - height / 2 - 7
            scale: sc
            opacity: sc > 0.01 ? 1 : 0
            Behavior on sc { NumberAnimation { duration: 240; easing.type: Easing.OutBack } }
            Canvas {
                anchors.fill: parent
                onPaint: {
                    var ctx = getContext("2d")
                    ctx.clearRect(0, 0, width, height)
                    var cx = width / 2, cy = height / 2, r = width * 0.19
                    ctx.strokeStyle = root.cBranch
                    ctx.lineWidth = 1.3
                    for (var i = 0; i < fl.petalCount; i++) {
                        var a = i * Math.PI * 2 / 5 - Math.PI / 2
                        ctx.save()
                        ctx.translate(cx + Math.cos(a) * r * 1.15, cy + Math.sin(a) * r * 1.15)
                        ctx.fillStyle = root.cPetal
                        ctx.beginPath()
                        ctx.arc(0, 0, r * 0.95, 0, Math.PI * 2)
                        ctx.fill()
                        ctx.stroke()
                        ctx.restore()
                    }
                    ctx.fillStyle = root.cCenter
                    ctx.strokeStyle = root.cCenterEdge
                    ctx.beginPath()
                    ctx.arc(cx, cy, r * 0.64, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.stroke()
                }
            }
        }
    }

    Item {
        id: finalBloom
        property real fs: 0
        property real glow: 0
        width: 96
        height: 96
        x: root.xAt(1) - width / 2
        y: root.yAt(1) - height / 2 - 16
        scale: fs
        opacity: fs > 0.01 ? 1 : 0
        Rectangle {
            anchors.centerIn: parent
            width: 96
            height: 96
            radius: 48
            color: root.cPetal
            opacity: finalBloom.glow * 0.38
        }
        Canvas {
            anchors.fill: parent
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                var cx = width / 2, cy = height / 2, r = width * 0.17
                ctx.strokeStyle = root.cBranch
                ctx.lineWidth = 1.8
                for (var i = 0; i < 6; i++) {
                    var a = i * Math.PI * 2 / 6 - Math.PI / 2
                    ctx.save()
                    ctx.translate(cx + Math.cos(a) * r * 1.25, cy + Math.sin(a) * r * 1.25)
                    ctx.fillStyle = root.cPetal
                    ctx.beginPath()
                    ctx.arc(0, 0, r * 1.05, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.stroke()
                    ctx.restore()
                }
                ctx.fillStyle = root.cCenter
                ctx.strokeStyle = root.cCenterEdge
                ctx.lineWidth = 1.5
                ctx.beginPath()
                ctx.arc(cx, cy, r * 0.64, 0, Math.PI * 2)
                ctx.fill()
                ctx.stroke()
            }
        }
    }

    Item {
        id: bee
        property real extraX: 0
        property real extraY: 0
        property real beeO: 1
        property real beeS: 1
        property real boff: 0
        property real wingPhase: 1
        property real t: root.completed ? 1 : (root.stalled ? root.nearestT(root.shown) : root.shown)
        property real beeLift: root.stalled ? 12 : 34
        width: 44
        height: 30
        x: root.xAt(t) - width * 0.38 + extraX
        y: root.yAt(t) - beeLift + boff + extraY
        opacity: beeO
        scale: beeS
        visible: root.active || root.completed
        Behavior on beeLift { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        SequentialAnimation on boff {
            loops: Animation.Infinite
            NumberAnimation { to: -3.4; duration: root.stalled ? 240 : 560; easing.type: Easing.InOutSine }
            NumberAnimation { to: 0; duration: root.stalled ? 240 : 560; easing.type: Easing.InOutSine }
        }
        SequentialAnimation on wingPhase {
            loops: Animation.Infinite
            NumberAnimation { to: 0.5; duration: 90 }
            NumberAnimation { to: 1.0; duration: 90 }
        }

        Rectangle {
            x: 14
            y: 12
            width: 22
            height: 14
            radius: 7
            color: root.cBeeBody
            border.width: 1
            border.color: root.cBee
        }
        Rectangle { x: 19; y: 12; width: 3.5; height: 14; color: root.cBee }
        Rectangle { x: 26; y: 12; width: 3.5; height: 14; color: root.cBee }
        Rectangle { x: 6; y: 14; width: 10; height: 10; radius: 5; color: root.cBee }
        Rectangle { x: 35; y: 18; width: 6; height: 2; color: root.cBee; rotation: 10 }
        Rectangle {
            x: 18; y: 2; width: 13; height: 8; radius: 4
            color: root.cWing; rotation: -18
            border.width: 1
            border.color: root.cPetalEdge
            transform: Scale { origin.x: 0; origin.y: 8; yScale: bee.wingPhase }
        }
        Rectangle {
            x: 27; y: 4; width: 10; height: 7; radius: 3.5
            color: root.cWing; rotation: 14
            border.width: 1
            border.color: root.cPetalEdge
            transform: Scale { origin.x: 0; origin.y: 7; yScale: bee.wingPhase }
        }
    }

    SequentialAnimation {
        id: finale
        PauseAnimation { duration: 320 }
        ParallelAnimation {
            NumberAnimation { target: bee; property: "beeS"; to: 0.15; duration: 260; easing.type: Easing.InCubic }
            NumberAnimation { target: bee; property: "beeO"; to: 0; duration: 260 }
        }
        ParallelAnimation {
            NumberAnimation { target: finalBloom; property: "fs"; from: 0; to: 1.18; duration: 420; easing.type: Easing.OutBack }
            NumberAnimation { target: finalBloom; property: "glow"; from: 0; to: 1; duration: 420 }
        }
        NumberAnimation { target: finalBloom; property: "fs"; to: 1.0; duration: 200; easing.type: Easing.OutCubic }
        ParallelAnimation {
            NumberAnimation { target: bee; property: "beeO"; to: 1; duration: 120 }
            NumberAnimation { target: bee; property: "beeS"; to: 1; duration: 120 }
        }
        ParallelAnimation {
            NumberAnimation { target: bee; property: "extraX"; to: 58; duration: 380; easing.type: Easing.OutCubic }
            NumberAnimation { target: bee; property: "extraY"; to: -46; duration: 380; easing.type: Easing.OutCubic }
        }
        ParallelAnimation {
            NumberAnimation { target: bee; property: "extraX"; to: 150; duration: 620; easing.type: Easing.InQuad }
            NumberAnimation { target: bee; property: "extraY"; to: -150; duration: 620; easing.type: Easing.InQuad }
            NumberAnimation { target: bee; property: "beeO"; to: 0; duration: 620 }
        }
        ScriptAction { script: root.completed = true }
    }

    Text {
        id: pct
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 26 }
        text: Math.round(root.shown * 100) + "%"
        color: root.cText
        font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
        font.pixelSize: 30
        font.bold: true
    }
    Text {
        anchors { horizontalCenter: parent.horizontalCenter; top: pct.bottom; topMargin: 2 }
        text: {
            if (!root.active && root.progress <= 0) return root.waitingText
            if (root.completed || root.progress >= 0.995) return root.doneText
            if (root.stalled) return root.stallText
            return root.busyText
        }
        color: root.cSub
        font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
        font.pixelSize: 13
    }
}