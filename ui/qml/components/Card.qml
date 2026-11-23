import QtQuick 2.15

/* 卡片容器：统一圆角、描边、投影。内容用默认属性放入。 */
Rectangle {
    id: card
    property var th
    default property alias content: inner.data

    radius: th ? th.radiusCard : 12
    color: th ? th.surface : "#FFFFFF"
    border.width: 1
    border.color: th ? th.border : "#DCE6ED"

    Item {
        id: inner
        anchors.fill: parent
    }
}
