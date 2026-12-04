import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15

/* 双态条件开关，开关和当前生效值同时可见。 */
RowLayout {
    id: root
    property var th
    property alias checked: switchControl.checked
    property string valueText: ""
    signal toggled(bool checked)

    implicitHeight: 28
    spacing: th ? th.gapS : 8

    Switch {
        id: switchControl
        Layout.preferredWidth: 46
        Layout.preferredHeight: 26
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        onToggled: root.toggled(checked)

        indicator: Rectangle {
            x: switchControl.leftPadding
            y: parent.height / 2 - height / 2
            implicitWidth: 46
            implicitHeight: 26
            radius: height / 2
            color: switchControl.checked ? root.th.brand : root.th.naBg
            border.width: switchControl.activeFocus ? 2 : 1
            border.color: switchControl.checked ? root.th.brand : root.th.borderStrong

            Rectangle {
                x: switchControl.checked ? parent.width - width - 3 : 3
                y: 3
                width: 20
                height: 20
                radius: root.th.radiusMenu
                color: root.th.surface
                border.width: 1
                border.color: root.th.border
                Behavior on x { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
            }
        }

        contentItem: Item {}
    }

    Text {
        id: valueLabel
        Layout.alignment: Qt.AlignVCenter
        text: root.valueText
        color: root.th.textPrimary
        font.family: root.th.fontFamily
        font.pixelSize: root.th.fsBodySmall
        font.bold: true
        elide: Text.ElideRight
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: switchControl.toggle()
        }
    }
}
