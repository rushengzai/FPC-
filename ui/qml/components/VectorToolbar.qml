import QtQuick 2.15
import QtQuick.Layouts 1.15

/* 矢量画布通用玻璃操作条（缩放比例、放大/缩小、复位、深浅底、可选全屏），
   供 VectorCanvasView（紧凑态）与 PreviewFullscreenPopup（常规态）复用。 */
Rectangle {
    id: root
    property QtObject th
    property real zoom: 1.0
    property bool darkBackground: true
    property bool compact: true
    property bool showFullscreenButton: true

    signal zoomOut()
    signal zoomIn()
    signal resetView()
    signal toggleBackground()
    signal requestFullscreen()

    readonly property int textSize: compact ? th.fsCaption : th.fsBodySmall
    readonly property int itemMinSize: compact ? 24 : 28
    readonly property int itemPad: compact ? th.gapS : th.gapM

    height: compact ? 32 : 40
    width: toolbarRow.implicitWidth + (compact ? th.gapM : th.gapL)
    radius: th.radiusControl
    color: th.glassBg
    border.width: 1
    border.color: th.glassBorder

    RowLayout {
        id: toolbarRow
        anchors.centerIn: parent
        spacing: root.th.gapXs

        Text {
            text: Math.round(root.zoom * 100) + "%"
            color: root.th.glassText
            font.family: root.th.fontFamily
            font.pixelSize: root.textSize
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
                implicitWidth: Math.max(root.itemMinSize, actionText.implicitWidth + root.itemPad)
                implicitHeight: root.itemMinSize
                radius: root.th.radiusMenu
                color: actionArea.containsMouse ? root.th.glassHighlight : "transparent"

                Text {
                    id: actionText
                    anchors.centerIn: parent
                    text: modelData.label
                    color: root.th.glassText
                    font.family: root.th.fontFamily
                    font.pixelSize: root.textSize
                }

                MouseArea {
                    id: actionArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (modelData.action === "out")
                            root.zoomOut()
                        else if (modelData.action === "in")
                            root.zoomIn()
                        else if (modelData.action === "reset")
                            root.resetView()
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
