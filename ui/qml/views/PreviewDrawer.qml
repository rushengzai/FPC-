import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"

Drawer {
    id: root
    property QtObject th
    property var api
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool darkBackground: true
    signal toggleBackground()
    signal requestFullscreen()

    edge: Qt.RightEdge
    width: Math.min(520, Math.max(420, hostWidth * 0.38))
    height: hostHeight
    modal: false
    dim: false
    closePolicy: Popup.CloseOnEscape
    enter: Transition {
        NumberAnimation { property: "position"; from: 0; to: 1; duration: 220; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "position"; from: 1; to: 0; duration: 180; easing.type: Easing.InCubic }
    }
    property string drawerSource: ""
    property string incomingSource: ""
    property bool requested: false
    property bool switching: false
    property bool incomingReady: false
    property int transitionToken: 0

    function syncToCurrent() {
        if (!api || api.currentStatusKind !== "bad") {
            requested = false
            close()
            return
        }
        if (!requested) {
            drawerSource = api.previewSource
            requested = true
            open()
            return
        }
        switchPreview(api.previewSource)
    }

    function switchPreview(source) {
        if (!switching && source === drawerSource)
            return
        switching = false
        previewEnter.stop()
        transitionToken += 1
        incomingSource = source
        incomingReady = source === ""
        switching = true
        incomingCard.x = drawerPreview.width
        incomingCard.rotation = 1.2
        incomingCard.scale = 0.985
        incomingCard.opacity = 0.98
        if (incomingReady)
            startPreviewTransition(transitionToken)
    }

    function startPreviewTransition(token) {
        if (token !== transitionToken || !switching)
            return
        incomingCard.x = drawerPreview.width
        incomingCard.rotation = 1.2
        incomingCard.scale = 0.985
        incomingCard.opacity = 0.98
        previewEnter.start()
    }

    function finishPreviewTransition(token) {
        if (token !== transitionToken || !switching)
            return
        drawerSource = incomingSource
        incomingSource = ""
        incomingReady = false
        incomingCard.x = drawerPreview.width
        incomingCard.rotation = 0
        incomingCard.scale = 1
        incomingCard.opacity = 1
        switching = false
    }

    onOpened: requested = true
    onClosed: {
        requested = false
        switching = false
        previewEnter.stop()
        incomingSource = ""
        incomingReady = false
        incomingCard.rotation = 0
        incomingCard.scale = 1
        incomingCard.opacity = 1
    }
    background: Rectangle {
        color: root.th.surface
        border.width: 1
        border.color: root.th.borderStrong
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th.gapL
        spacing: root.th.gapM

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: "预览图"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            AppButton {
                th: root.th
                text: root.darkBackground ? "浅色背景" : "深色背景"
                onClicked: root.toggleBackground()
            }
            AppButton { th: root.th; text: "关闭"; onClicked: root.close() }
        }
        Text {
            Layout.fillWidth: true
            text: root.api ? root.api.currentTitle : ""
            color: root.th.textSecondary
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsBodySmall
            elide: Text.ElideMiddle
        }
        Rectangle {
            id: drawerPreview
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 360
            radius: root.th.radiusControl
            color: root.darkBackground ? root.th.previewCanvasDark : root.th.previewCanvasLight
            border.width: 1
            border.color: root.th.borderStrong
            clip: true

            Image {
                id: drawerImage
                anchors.fill: parent
                anchors.margins: root.th.gapS
                source: root.drawerSource
                fillMode: Image.PreserveAspectFit
                sourceSize.width: Math.max(1, Math.ceil(width * 6))
                smooth: false
                mipmap: false
                visible: root.drawerSource !== ""
                asynchronous: true
            }
            Text {
                anchors.centerIn: parent
                visible: root.drawerSource === ""
                text: "该文件没有预览图"
                color: root.darkBackground ? root.th.previewTextDark : root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
            }
            Item {
                id: incomingCard
                width: drawerPreview.width
                height: drawerPreview.height
                x: drawerPreview.width
                z: 2
                visible: root.switching
                transformOrigin: Item.Center

                Rectangle {
                    anchors.fill: parent
                    radius: root.th.radiusControl
                    color: root.darkBackground ? root.th.previewCanvasDark : root.th.previewCanvasLight
                }
                Image {
                    id: incomingDrawerImage
                    anchors.fill: parent
                    anchors.margins: root.th.gapS
                    source: root.incomingSource
                    fillMode: Image.PreserveAspectFit
                    sourceSize.width: Math.max(1, Math.ceil(width * 6))
                    smooth: false
                    mipmap: false
                    visible: root.incomingSource !== ""
                    asynchronous: true
                    onStatusChanged: {
                        if (status === Image.Ready || status === Image.Error) {
                            root.incomingReady = true
                            root.startPreviewTransition(root.transitionToken)
                        }
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: root.incomingSource === ""
                    text: "该文件没有预览图"
                    color: root.darkBackground ? root.th.previewTextDark : root.th.textSecondary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsBodySmall
                }
            }
            MouseArea {
                anchors.fill: parent
                enabled: root.drawerSource !== ""
                cursorShape: Qt.PointingHandCursor
                onClicked: root.requestFullscreen()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: root.api ? root.api.currentStatusText : ""
                color: root.api ? root.th.fg(root.api.currentStatusKind) : root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
                font.bold: true
            }
            Text { text: "点击图像进入全屏"; color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
        }
    }
    ParallelAnimation {
        id: previewEnter
        NumberAnimation { target: incomingCard; property: "x"; to: 0; duration: 260; easing.type: Easing.OutCubic }
        NumberAnimation { target: incomingCard; property: "rotation"; to: 0; duration: 220; easing.type: Easing.OutCubic }
        NumberAnimation { target: incomingCard; property: "scale"; to: 1; duration: 220; easing.type: Easing.OutCubic }
        NumberAnimation { target: incomingCard; property: "opacity"; to: 1; duration: 180; easing.type: Easing.OutCubic }
        onStopped: root.finishPreviewTransition(root.transitionToken)
    }
}
