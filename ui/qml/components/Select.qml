import QtQuick 2.15
import QtQuick.Controls 2.15

/* 下拉选择：统一圆角、描边、弹层样式。 */
ComboBox {
    id: root
    property var th
    property int fieldWidth: 112

    implicitWidth: fieldWidth
    implicitHeight: 34
    font.family: th ? th.fontFamily : "Microsoft YaHei UI"
    font.pixelSize: th ? th.fsBody : 14

    background: Rectangle {
        radius: root.th ? root.th.radiusControl : 8
        color: root.th ? root.th.surface : "#FFFFFF"
        border.width: 1
        border.color: root.hovered ? root.th.brand : root.th.borderStrong
    }
    contentItem: Text {
        leftPadding: 11
        text: root.displayText
        color: root.th ? root.th.textPrimary : "#1B2F3A"
        font: root.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Text {
        x: root.width - width - 11
        y: (root.height - height) / 2 - 1
        text: "▾"
        color: root.th ? root.th.textSecondary : "#54697A"
        font.pixelSize: root.th ? root.th.fsIndicator : 10
    }
    popup: Popup {
        y: root.height + 4
        width: root.width
        padding: 4
        background: Rectangle {
            radius: root.th ? root.th.radiusControl : 10
            color: root.th ? root.th.surface : "#FFFFFF"
            border.width: 1
            border.color: root.th ? root.th.border : "#DCE6ED"
        }
        contentItem: ListView {
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            clip: true
            boundsBehavior: Flickable.StopAtBounds
        }
    }
    delegate: ItemDelegate {
        width: parent.width
        height: 30
        contentItem: Text {
            text: modelData
            font: root.font
            color: root.th ? root.th.textPrimary : "#1B2F3A"
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: root.th ? root.th.radiusMenu : 6
            color: hovered ? (root.th ? root.th.brandSoft : "#E4EEF4") : "transparent"
        }
    }
}
