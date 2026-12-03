import QtQuick 2.15
import QtQuick.Controls 2.15

/* 按钮：主操作、次操作和文字操作共用键盘/悬停/按下反馈。 */
Button {
    id: root
    property var th
    property bool primary: false

    implicitWidth: Math.max(88, contentItem.implicitWidth + 28)
    implicitHeight: 36
    font.family: th ? th.fontFamily : "Microsoft YaHei UI"
    font.pixelSize: th ? th.fsBody : 14
    font.bold: primary
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus

    contentItem: Text {
        text: root.text
        color: !root.enabled ? root.th.textSecondary
             : (root.primary ? root.th.surface : root.th.textSecondary)
        font: root.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }

    background: Rectangle {
        radius: root.th ? root.th.radiusControl : 10
        color: !root.enabled ? root.th.surfaceSubtle
             : root.primary ? (root.pressed ? root.th.brand : root.th.brandStrong)
             : (root.pressed ? root.th.brandSoft : "transparent")
        border.width: (root.primary && root.enabled) ? 0 : 1
        border.color: !root.enabled ? root.th.border
                      : (root.hovered || root.activeFocus ? root.th.brand : root.th.borderStrong)
        opacity: root.enabled ? 1.0 : 0.88
    }

    Keys.onReturnPressed: clicked()
    Keys.onSpacePressed: clicked()
}
