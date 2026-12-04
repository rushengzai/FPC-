import QtQuick 2.15

/* 侧边导航图标，使用简单线稿保持 Qt5/Windows 7 下的字体和渲染稳定。 */
Canvas {
    id: root
    property var th
    property string kind: "review"
    property bool active: false

    width: 24
    height: 24

    function repaint() {
        requestPaint()
    }

    onPaint: {
        var ctx = getContext("2d")
        ctx.clearRect(0, 0, width, height)
        var color = active ? th.brand : th.textSecondary
        ctx.strokeStyle = color
        ctx.fillStyle = color
        ctx.lineWidth = 1.6
        ctx.lineCap = "round"
        ctx.lineJoin = "round"

        if (kind === "mi") {
            ctx.strokeRect(4, 3, 16, 18)
            ctx.beginPath()
            ctx.moveTo(7.5, 7.5)
            ctx.lineTo(16.5, 7.5)
            ctx.moveTo(7.5, 11.5)
            ctx.lineTo(13.5, 11.5)
            ctx.moveTo(7.5, 15.5)
            ctx.lineTo(16.5, 15.5)
            ctx.stroke()
            ctx.beginPath()
            ctx.arc(16, 11.5, 1.2, 0, Math.PI * 2)
            ctx.fill()
            return
        }

        if (kind === "nesting") {
            ctx.beginPath()
            ctx.arc(6.5, 5.5, 2.5, 0, Math.PI * 2)
            ctx.stroke()
            ctx.beginPath()
            ctx.moveTo(2.5, 15.5)
            ctx.lineTo(4.5, 11.5)
            ctx.lineTo(8.5, 10.5)
            ctx.lineTo(11.5, 13.5)
            ctx.stroke()
            ctx.strokeRect(12.5, 7.5, 9, 12)
            ctx.beginPath()
            ctx.moveTo(15, 11)
            ctx.lineTo(19, 11)
            ctx.moveTo(15, 14)
            ctx.lineTo(19, 14)
            ctx.moveTo(10, 13)
            ctx.lineTo(14, 16)
            ctx.stroke()
            return
        }

        ctx.strokeRect(2.5, 4, 19, 6)
        ctx.beginPath()
        ctx.moveTo(3.5, 10)
        ctx.lineTo(3.5, 19.5)
        ctx.lineTo(20.5, 19.5)
        ctx.lineTo(20.5, 10)
        ctx.moveTo(5.5, 14.5)
        ctx.lineTo(18.5, 14.5)
        ctx.stroke()
        ctx.beginPath()
        ctx.moveTo(7.5, 17)
        ctx.lineTo(16.5, 17)
        ctx.stroke()
    }

    onKindChanged: repaint()
    onActiveChanged: repaint()
    onThChanged: repaint()

    Connections {
        target: root.th
        function onBrandChanged() { root.repaint() }
        function onTextSecondaryChanged() { root.repaint() }
    }
}
