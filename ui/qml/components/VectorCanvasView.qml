import QtQuick 2.15
import QtQuick.Layouts 1.15
import FPCInspect 1.0

/* 可复用的原生 Qt 矢量画布容器：封装 DxfCanvas、拖拽平移、滚轮定点缩放、双击复位与右上角工具浮条。 */
Item {
    id: root
    property QtObject th
    property var api: null
    property string sceneKey: ""
    property int revision: 0
    property bool darkBackground: true
    property int canvasMargin: 1
    property bool showToolbar: true
    property bool showFullscreenButton: true

    readonly property bool hasScene: canvas.hasScene
    readonly property real zoom: canvas.zoom

    signal toggleBackground()
    signal requestFullscreen()

    function resetView() {
        canvas.resetView()
    }

    function zoomAtCenter(factor) {
        canvas.zoomAtCenter(factor)
    }

    function zoomBy(factor, anchorX, anchorY) {
        canvas.zoomBy(factor, anchorX, anchorY)
    }

    function panBy(dx, dy) {
        canvas.panBy(dx, dy)
    }

    function playSwitchAnim() {
        switchAnim.restart()
    }

    function stopSwitchAnim() {
        switchAnim.stop()
        canvasWrap.x = 0
        canvasWrap.opacity = 1
    }

    Item {
        id: canvasWrap
        width: parent.width
        height: parent.height

        DxfCanvas {
            id: canvas
            anchors.fill: parent
            anchors.margins: root.canvasMargin
            bridge: root.api
            sceneKey: root.sceneKey
            revision: root.revision
            darkBackground: root.darkBackground
            visible: hasScene
        }

        MouseArea {
            id: interactionArea
            anchors.fill: parent
            enabled: root.visible && canvas.hasScene
            hoverEnabled: true
            preventStealing: true
            acceptedButtons: Qt.LeftButton
            property bool panning: false
            property real lastX: 0
            property real lastY: 0
            cursorShape: panning ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            onPressed: {
                panning = true
                lastX = mouse.x
                lastY = mouse.y
            }
            onPositionChanged: {
                if (!panning)
                    return
                canvas.panBy(mouse.x - lastX, mouse.y - lastY)
                lastX = mouse.x
                lastY = mouse.y
            }
            onReleased: panning = false
            onCanceled: panning = false
            onDoubleClicked: canvas.resetView()
            onWheel: {
                wheel.accepted = true
                var factor = wheel.angleDelta.y > 0 ? 1.2 : (1.0 / 1.2)
                canvas.zoomBy(factor, wheel.x, wheel.y)
            }
        }
    }

    Rectangle {
        id: toolbar
        visible: root.showToolbar && canvas.hasScene
        z: 2
        anchors { top: parent.top; right: parent.right; margins: root.th.gapS }
        height: 32
        width: toolbarRow.implicitWidth + root.th.gapM
        radius: root.th.radiusControl
        color: root.th.glassBg
        border.width: 1
        border.color: root.th.glassBorder

        RowLayout {
            id: toolbarRow
            anchors.centerIn: parent
            spacing: root.th.gapXs

            Text {
                text: Math.round(canvas.zoom * 100) + "%"
                color: root.th.glassText
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                font.bold: true
                Layout.leftMargin: root.th.gapXs
                Layout.rightMargin: root.th.gapXs
            }

            Repeater {
                model: root.showFullscreenButton
                    ? [
                        { label: "−", action: "out" },
                        { label: "+", action: "in" },
                        { label: "复位", action: "reset" },
                        { label: root.darkBackground ? "浅底" : "深底", action: "bg" },
                        { label: "全屏", action: "full" }
                    ]
                    : [
                        { label: "−", action: "out" },
                        { label: "+", action: "in" },
                        { label: "复位", action: "reset" },
                        { label: root.darkBackground ? "浅底" : "深底", action: "bg" }
                    ]
                delegate: Rectangle {
                    implicitWidth: Math.max(24, actionText.implicitWidth + root.th.gapS)
                    implicitHeight: 24
                    radius: root.th.radiusMenu
                    color: actionArea.containsMouse ? root.th.glassHighlight : "transparent"
                    Text {
                        id: actionText
                        anchors.centerIn: parent
                        text: modelData.label
                        color: root.th.glassText
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                    }
                    MouseArea {
                        id: actionArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (modelData.action === "out")
                                canvas.zoomAtCenter(1.0 / 1.25)
                            else if (modelData.action === "in")
                                canvas.zoomAtCenter(1.25)
                            else if (modelData.action === "reset")
                                canvas.resetView()
                            else if (modelData.action === "bg")
                                root.toggleBackground()
                            else if (modelData.action === "full")
                                root.requestFullscreen()
                        }
                    }
                }
            }
        }
    }

    ParallelAnimation {
        id: switchAnim
        NumberAnimation { target: canvasWrap; property: "x"; from: 24; to: 0; duration: 180; easing.type: Easing.OutCubic }
        NumberAnimation { target: canvasWrap; property: "opacity"; from: 0.72; to: 1.0; duration: 180; easing.type: Easing.OutCubic }
    }
}
