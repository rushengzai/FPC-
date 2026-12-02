import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import FPCInspect 1.0

Popup {
    id: root
    property QtObject th
    property var api: null
    property string source: ""
    property string sceneKey: ""
    property int sceneRevision: 0
    readonly property bool vectorMode: sceneKey !== ""
    property bool darkBackground: true
    property real hostWidth: 1360
    property real hostHeight: 860
    signal toggleBackground()

    modal: true
    focus: true
    x: 0
    y: 0
    width: hostWidth
    height: hostHeight
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    opacity: 1
    scale: 1
    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180; easing.type: Easing.OutCubic }
            NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 220; easing.type: Easing.OutCubic }
        }
    }
    exit: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 140; easing.type: Easing.InCubic }
            NumberAnimation { property: "scale"; from: 1; to: 0.98; duration: 160; easing.type: Easing.InCubic }
        }
    }
    onOpened: {
        if (root.vectorMode) {
            fullVectorCanvas.resetView()
        } else {
            fullImageViewport.zoom = 1.0
            fullImageViewport.contentX = 0
            fullImageViewport.contentY = 0
        }
    }
    background: Rectangle {
        color: root.darkBackground ? root.th.previewCanvasDark : root.th.previewCanvasLight
        MouseArea {
            anchors.fill: parent
            onClicked: root.close()
        }
    }

    Item {
        id: fullVectorViewport
        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: fullActionBar.top; margins: root.th.gapXl }
        visible: root.vectorMode
        clip: true

        DxfCanvas {
            id: fullVectorCanvas
            anchors.fill: parent
            bridge: root.api
            sceneKey: root.vectorMode ? root.sceneKey : ""
            revision: root.vectorMode ? root.sceneRevision : 0
            darkBackground: root.darkBackground
        }

        MouseArea {
            anchors.fill: parent
            enabled: root.vectorMode && fullVectorCanvas.hasScene
            hoverEnabled: true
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
                fullVectorCanvas.panBy(mouse.x - lastX, mouse.y - lastY)
                lastX = mouse.x
                lastY = mouse.y
            }
            onReleased: panning = false
            onCanceled: panning = false
            onDoubleClicked: fullVectorCanvas.resetView()
            onWheel: {
                wheel.accepted = true
                var factor = wheel.angleDelta.y > 0 ? 1.2 : (1.0 / 1.2)
                fullVectorCanvas.zoomBy(factor, wheel.x, wheel.y)
            }
        }
    }

    Flickable {
        id: fullImageViewport
        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: fullActionBar.top; margins: root.th.gapXl }
        visible: !root.vectorMode
        clip: true
        interactive: false
        property real baseImageWidth: {
            var sourceW = fullPreviewImage.implicitWidth
            var sourceH = fullPreviewImage.implicitHeight
            if (sourceW <= 0 || sourceH <= 0)
                return width
            return sourceW / sourceH > width / height ? width : height * sourceW / sourceH
        }
        property real baseImageHeight: {
            var sourceW = fullPreviewImage.implicitWidth
            var sourceH = fullPreviewImage.implicitHeight
            if (sourceW <= 0 || sourceH <= 0)
                return height
            return sourceW / sourceH > width / height ? width * sourceH / sourceW : height
        }
        contentWidth: Math.max(width, baseImageWidth * zoom)
        contentHeight: Math.max(height, baseImageHeight * zoom)
        boundsBehavior: Flickable.StopAtBounds
        property real zoom: 1.0
        property bool zoomAnchorActive: false
        property real zoomAnchorX: 0.5
        property real zoomAnchorY: 0.5
        property real zoomAnchorViewportX: 0
        property real zoomAnchorViewportY: 0

        onZoomChanged: updateZoomAnchor()

        function imageRect(zoomValue) {
            var imageW = baseImageWidth * zoomValue
            var imageH = baseImageHeight * zoomValue
            return {
                x: (Math.max(width, imageW) - imageW) / 2,
                y: (Math.max(height, imageH) - imageH) / 2,
                width: imageW,
                height: imageH
            }
        }

        function updateZoomAnchor() {
            if (!zoomAnchorActive)
                return
            var rect = imageRect(zoom)
            var maxX = Math.max(0, width * zoom - width)
            var maxY = Math.max(0, height * zoom - height)
            contentX = Math.max(0, Math.min(maxX,
                rect.x + zoomAnchorX * rect.width - zoomAnchorViewportX))
            contentY = Math.max(0, Math.min(maxY,
                rect.y + zoomAnchorY * rect.height - zoomAnchorViewportY))
        }

        function animateZoom(newZoom) {
            zoomAnimation.from = zoom
            zoomAnimation.to = newZoom
            zoomAnimation.restart()
        }

        Image {
            id: fullPreviewImage
            width: fullImageViewport.baseImageWidth * fullImageViewport.zoom
            height: fullImageViewport.baseImageHeight * fullImageViewport.zoom
            x: (fullImageViewport.contentWidth - width) / 2
            y: (fullImageViewport.contentHeight - height) / 2
            source: root.source
            // SVG 默认按 576pt 左右的固有尺寸栅格化，放大后会变糊。
            // 预先按视口的 4 倍栅格化，覆盖当前最大 4 倍缩放。
            sourceSize.width: Math.max(1, Math.ceil(Math.max(fullImageViewport.width,
                                                              fullImageViewport.height) * 4))
            fillMode: Image.Stretch
            asynchronous: true
        }
        MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton
            property bool panning: false
            property bool moved: false
            property real pressX: 0
            property real pressY: 0
            property real startContentX: 0
            property real startContentY: 0
            cursorShape: panning ? Qt.ClosedHandCursor : (fullImageViewport.zoom > 1 ? Qt.OpenHandCursor : Qt.ArrowCursor)
            onPressed: {
                if (fullImageViewport.zoom <= 1) {
                    mouse.accepted = false
                    return
                }
                panning = true
                moved = false
                pressX = mouse.x
                pressY = mouse.y
                startContentX = fullImageViewport.contentX
                startContentY = fullImageViewport.contentY
            }
            onPositionChanged: {
                if (!panning)
                    return
                var dx = mouse.x - pressX
                var dy = mouse.y - pressY
                if (Math.abs(dx) > 2 || Math.abs(dy) > 2)
                    moved = true
                var maxX = Math.max(0, fullImageViewport.contentWidth - fullImageViewport.width)
                var maxY = Math.max(0, fullImageViewport.contentHeight - fullImageViewport.height)
                fullImageViewport.contentX = Math.max(0, Math.min(maxX, startContentX - dx))
                fullImageViewport.contentY = Math.max(0, Math.min(maxY, startContentY - dy))
            }
            onReleased: {
                panning = false
                if (!moved)
                    mouse.accepted = false
            }
            onWheel: {
                wheel.accepted = true
                var oldZoom = fullImageViewport.zoom
                var direction = wheel.angleDelta.y > 0 ? 1.15 : (1 / 1.15)
                var newZoom = Math.max(1.0, Math.min(4.0, oldZoom * direction))
                if (newZoom === oldZoom) return
                var oldRect = fullImageViewport.imageRect(oldZoom)
                var pointerX = fullImageViewport.contentX + wheel.x
                var pointerY = fullImageViewport.contentY + wheel.y
                fullImageViewport.zoomAnchorX = Math.max(0, Math.min(1, (pointerX - oldRect.x) / Math.max(1, oldRect.width)))
                fullImageViewport.zoomAnchorY = Math.max(0, Math.min(1, (pointerY - oldRect.y) / Math.max(1, oldRect.height)))
                fullImageViewport.zoomAnchorViewportX = wheel.x
                fullImageViewport.zoomAnchorViewportY = wheel.y
                fullImageViewport.zoomAnchorActive = true
                fullImageViewport.updateZoomAnchor()
                fullImageViewport.animateZoom(newZoom)
            }
        }

        NumberAnimation {
            id: zoomAnimation
            target: fullImageViewport
            property: "zoom"
            duration: 140
            easing.type: Easing.OutCubic
        }
    }

    RowLayout {
        id: fullActionBar
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: root.th.gapXl }
        spacing: root.th.gapS

        Rectangle {
            visible: root.vectorMode && fullVectorCanvas.hasScene
            height: 40
            width: fullVectorControls.implicitWidth + root.th.gapL
            radius: root.th.radiusControl
            color: root.th.glassBg
            border.width: 1
            border.color: root.th.glassBorder
            RowLayout {
                id: fullVectorControls
                anchors.centerIn: parent
                spacing: root.th.gapXs
                Text {
                    text: Math.round(fullVectorCanvas.zoom * 100) + "%"
                    color: root.th.glassText
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsBodySmall
                    font.bold: true
                    Layout.leftMargin: root.th.gapXs
                    Layout.rightMargin: root.th.gapXs
                }
                Repeater {
                    model: [
                        { label: "−", action: "out" },
                        { label: "+", action: "in" },
                        { label: "复位", action: "reset" },
                        { label: root.darkBackground ? "浅底" : "深底", action: "bg" }
                    ]
                    delegate: Rectangle {
                        implicitWidth: Math.max(28, fullCtrlText.implicitWidth + root.th.gapM)
                        implicitHeight: 28
                        radius: root.th.radiusMenu
                        color: fullCtrlArea.containsMouse ? root.th.glassHighlight : "transparent"
                        Text {
                            id: fullCtrlText
                            anchors.centerIn: parent
                            text: modelData.label
                            color: root.th.glassText
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsBodySmall
                        }
                        MouseArea {
                            id: fullCtrlArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (modelData.action === "out")
                                    fullVectorCanvas.zoomAtCenter(1.0 / 1.25)
                                else if (modelData.action === "in")
                                    fullVectorCanvas.zoomAtCenter(1.25)
                                else if (modelData.action === "reset")
                                    fullVectorCanvas.resetView()
                                else if (modelData.action === "bg")
                                    root.toggleBackground()
                            }
                        }
                    }
                }
            }
        }

        Rectangle {
            id: fullCloseButton
            width: 124
            height: 40
            radius: root.th.radiusControl
            color: root.th.glassBg
            border.width: 1
            border.color: root.th.glassBorder
            focus: true
            Text {
                anchors.centerIn: parent
                text: "关闭预览"
                color: root.th.glassText
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
                font.bold: true
            }
            Rectangle {
                anchors { left: parent.left; right: parent.right; top: parent.top }
                height: 1
                color: root.th.glassHighlight
                opacity: 0.8
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.close()
            }
            Keys.onReturnPressed: root.close()
            Keys.onSpacePressed: root.close()
        }
    }
}
