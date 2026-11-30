import QtQuick 2.15
import QtQuick.Controls 2.15

/* 侧边导航项，图标和文字同时可见。 */
Button {
    id: root
    property var th
    property bool active: false
    property string iconText: ""
    property string iconKind: ""

    implicitHeight: 40
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    contentItem: Row {
        spacing: root.th.gapM
        leftPadding: 12
        NavIcon {
            th: root.th
            kind: root.iconKind
            active: root.active
            width: root.iconKind === "" ? 0 : 24
            height: 24
            visible: root.iconKind !== ""
        }
        Text {
            text: root.iconText
            color: root.active ? root.th.brand : root.th.textSecondary
            font.pixelSize: root.th.fsIcon
            anchors.verticalCenter: parent.verticalCenter
            visible: root.iconKind === ""
        }
        Text {
            text: root.text
            color: root.active ? root.th.textPrimary : root.th.textSecondary
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsBody
            font.bold: root.active
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    background: Rectangle {
        radius: root.th.radiusControl
        color: root.active ? root.th.brandSoft
             : root.hovered || root.activeFocus ? root.th.surfaceSubtle : "transparent"
        border.width: root.activeFocus ? 2 : 0
        border.color: root.th.brand
    }
}
