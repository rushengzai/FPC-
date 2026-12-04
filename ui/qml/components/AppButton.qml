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
        color: !root.enabled ? root.th.textTertiary
             : (root.primary ? root.th.surface : root.th.textPrimary)
        font: root.font
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }

    background: Rectangle {
        radius: root.th ? root.th.radiusControl : 10
        color: !root.enabled ? root.th.surfaceSubtle
             : root.primary ? (root.pressed ? root.th.brand : root.th.brandStrong)
             : (root.pressed ? root.th.brandSoft : (root.hovered ? root.th.surfaceHover : root.th.surface))
        border.width: !root.enabled ? 1
                    : (root.primary ? (root.activeFocus ? 2 : 0) : (root.activeFocus ? 2 : 1))
        border.color: !root.enabled ? root.th.border
                      : (root.hovered || root.activeFocus ? root.th.brand : root.th.borderStrong)
    }

    Keys.onReturnPressed: clicked()
    Keys.onSpacePressed: clicked()
}
