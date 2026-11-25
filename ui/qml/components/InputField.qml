import QtQuick 2.15
import QtQuick.Controls 2.15

/* 可键入的单行输入框，颜色、焦点和错误状态由主题控制。 */
TextField {
    id: root
    property var th
    property bool invalid: false

    implicitHeight: 36
    selectByMouse: true
    activeFocusOnTab: true
    font.family: th ? th.fontFamily : "Microsoft YaHei UI"
    font.pixelSize: th ? th.fsBody : 14
    color: th ? th.textPrimary : "#151515"
    placeholderTextColor: th ? th.textTertiary : "#98999D"
    leftPadding: 12
    rightPadding: 12
    background: Rectangle {
        radius: root.th ? root.th.radiusControl : 10
        color: root.th ? root.th.surface : "#FEFEFE"
        border.width: root.invalid || root.activeFocus ? 2 : 1
        border.color: root.invalid ? root.th.badFg
                      : root.activeFocus ? root.th.brand
                      : root.th.borderStrong
    }
}
