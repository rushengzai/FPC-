import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"

Drawer {
    id: root
    property QtObject th
    property var api
    property var checkData: null
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool darkBackground: true
    signal toggleBackground()
    signal requestFullscreen()
    signal requestVectorFullscreen(string sceneKey, int revision)

    edge: Qt.RightEdge
    width: Math.min(540, Math.max(440, hostWidth * 0.40))
    height: hostHeight
    interactive: false
    modal: false
    dim: false
    closePolicy: Popup.CloseOnEscape
    enter: Transition {
        NumberAnimation { property: "position"; from: 0; to: 1; duration: 220; easing.type: Easing.OutCubic }
    }
    exit: Transition {
        NumberAnimation { property: "position"; from: 1; to: 0; duration: 180; easing.type: Easing.InCubic }
    }

    property string overrideSource: ""
    readonly property string drawerSource: overrideSource !== "" ? overrideSource : (root.api ? root.api.previewSource : "")
    property bool requested: false
    readonly property bool previewLoading: !!root.api && !!root.api.previewLoading
    readonly property bool vectorAvailable: !!root.api && !!root.api.hasPreviewScene
    readonly property int vectorRevision: root.api ? root.api.previewSceneRevision : 0
    readonly property bool hasAnyPreview: (vectorAvailable && drawerVectorCanvas.hasScene) || (!vectorAvailable && drawerSource !== "")

    function syncToCurrent() {
        if (!api || (api.currentStatusKind !== "bad" && api.currentStatusKind !== "warn")) {
            requested = false
            close()
            return
        }
        overrideSource = ""
        api.requestPreviewScene()
        if (!requested) {
            requested = true
            open()
            return
        }
        if (vectorAvailable && drawerVectorCanvas.hasScene)
            drawerVectorCanvas.playSwitchAnim()
    }

    Connections {
        target: root.api
        function onPreviewSceneChanged() {
            if (root.requested && root.vectorAvailable && !root.previewLoading && drawerVectorCanvas.hasScene)
                drawerVectorCanvas.resetView()
        }
    }

    onOpened: {
        requested = true
        if (root.api)
            root.api.requestPreviewScene()
        if (vectorAvailable && drawerVectorCanvas.hasScene)
            drawerVectorCanvas.resetView()
    }
    onClosed: {
        requested = false
        drawerVectorCanvas.stopSwitchAnim()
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
            spacing: root.th.gapS
            Text {
                Layout.fillWidth: true
                text: "预览图"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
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

        // 同屏展示当前文件的异常 / 待复核检查项原因，看图无需折返列表
        Rectangle {
            id: issueSummaryBox
            readonly property bool isBad: !!root.api && root.api.currentStatusKind === "bad"
            Layout.fillWidth: true
            implicitHeight: issueSummaryCol.implicitHeight + root.th.gapM
            visible: issueSummaryCol.implicitHeight > 0
            radius: root.th.radiusControl
            color: isBad ? root.th.badBg : root.th.warnBg
            border.width: 1
            border.color: isBad
                          ? Qt.rgba(root.th.badFg.r, root.th.badFg.g, root.th.badFg.b, 0.45)
                          : Qt.rgba(root.th.warnFg.r, root.th.warnFg.g, root.th.warnFg.b, 0.45)

            ColumnLayout {
                id: issueSummaryCol
                anchors {
                    left: parent.left; right: parent.right
                    verticalCenter: parent.verticalCenter
                    leftMargin: root.th.gapM; rightMargin: root.th.gapM
                }
                spacing: root.th.gapXs

                Repeater {
                    model: root.checkData
                    delegate: RowLayout {
                        readonly property bool isAbnormal: verdictKind === "bad" || verdictKind === "warn"
                        visible: isAbnormal
                        Layout.fillWidth: true
                        Layout.maximumHeight: isAbnormal ? 48 : 0
                        spacing: root.th.gapS

                        Text {
                            text: name + "："
                            color: root.th.fg(verdictKind)
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsCaption
                            font.bold: true
                            Layout.alignment: Qt.AlignTop
                        }
                        Text {
                            Layout.fillWidth: true
                            text: evidence || verdict
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsCaption
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                    }
                }
            }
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

            // 原生 Qt 矢量画布（带屏幕恒定红圈标错，仅抽屉打开/请求时按需加载）
            VectorCanvasView {
                id: drawerVectorCanvas
                anchors.fill: parent
                visible: root.vectorAvailable
                th: root.th
                api: root.api
                sceneKey: (root.opened || root.requested) && root.vectorAvailable ? "preview" : ""
                revision: root.vectorRevision
                darkBackground: root.darkBackground
                onToggleBackground: root.toggleBackground()
                onRequestFullscreen: if (root.api) root.requestVectorFullscreen("preview", root.vectorRevision)
            }

            // 位图回退路径（非矢量场景但存在静态预览文件时）
            Image {
                id: drawerImage
                anchors.fill: parent
                anchors.margins: root.th.gapS
                source: !root.vectorAvailable ? root.drawerSource : ""
                fillMode: Image.PreserveAspectFit
                smooth: true
                mipmap: true
                visible: !root.vectorAvailable && root.drawerSource !== ""
                asynchronous: true
            }

            MouseArea {
                anchors.fill: parent
                enabled: !root.vectorAvailable && root.drawerSource !== ""
                cursorShape: Qt.PointingHandCursor
                onClicked: root.requestFullscreen()
            }

            Text {
                anchors.centerIn: parent
                visible: !root.hasAnyPreview
                text: root.previewLoading ? "正在加载预览图…" : "该文件没有预览图"
                color: root.darkBackground ? root.th.previewTextDark : root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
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
            AppButton {
                th: root.th
                text: "全屏查看"
                visible: root.hasAnyPreview
                onClicked: {
                    if (root.vectorAvailable && drawerVectorCanvas.hasScene)
                        root.requestVectorFullscreen("preview", root.vectorRevision)
                    else
                        root.requestFullscreen()
                }
            }
        }
    }
}
