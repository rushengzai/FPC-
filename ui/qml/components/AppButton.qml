import QtQuick 2.15

/* 按钮：primary 主操作，ghost 次操作。 */
Rectangle {
    id: root
    property var th
    property string text: ""
    property bool primary: false
    property bool enabled: true
    signal clicked()

    implicitWidth: label.implicitWidth + (primary ? 40 : 30)
    implicitHeight: 34
    radius: th ? th.radiusControl : 8
    color: !enabled ? "#E8EEF2"
         : primary ? (mouse.containsMouse ? th.brandStrong : th.brand) : "#FFFFFF"
    border.width: primary ? 0 : 1
    border.color: primary ? "transparent" : (mouse.containsMouse ? th.brand : th.borderStrong)
    opacity: enabled ? 1.0 : 0.7

    Text {
        id: label
        anchors.centerIn: parent
        text: root.text
        color: root.primary ? "#FFFFFF" : root.th.textSecondary
        font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
        font.pixelSize: 14
        font.bold: root.primary
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        enabled: root.enabled
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
