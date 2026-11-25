import QtQuick 2.15
import QtQuick.Controls 2.15

/* 轻量加载态，保持内容区可见并提供明确状态。 */
Row {
    id: root
    property var th
    property bool running: false
    property string label: "正在处理…"
    spacing: 8
    visible: running
    opacity: running ? 1 : 0

    BusyIndicator {
        running: root.running
        width: 22
        height: 22
    }
    Text {
        text: root.label
        color: root.th.textSecondary
        font.family: root.th.fontFamily
        font.pixelSize: root.th.fsBodySmall
        anchors.verticalCenter: parent.verticalCenter
    }
}
