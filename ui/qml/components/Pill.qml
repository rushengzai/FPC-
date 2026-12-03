import QtQuick 2.15

/* 状态标签。kind: ok / bad / warn / na；开启 interactive 可作为筛选胶囊点击 */
Rectangle {
    id: pill
    property var th
    property string kind: "na"
    property string label: ""
    property bool interactive: false
    property bool active: false
    signal clicked()

    implicitWidth: textItem.implicitWidth + 22
    implicitHeight: 24
    radius: th ? th.radiusPill : 12
    color: {
        if (!th) return "#ECF1F5"
        if (active) return th.fg(kind)
        return th.bgFor(kind)
    }
    border.width: (interactive && (active || pillMouse.containsMouse)) ? 1.5 : 0
    border.color: th ? th.fg(kind) : "transparent"

    Text {
        id: textItem
        anchors.centerIn: parent
        text: pill.label
        color: {
            if (!pill.th) return "#647585"
            if (pill.active) return pill.th.dark ? pill.th.bg : pill.th.surface
            return pill.th.fg(pill.kind)
        }
        font.family: pill.th ? pill.th.fontFamily : "Microsoft YaHei UI"
        font.pixelSize: pill.th ? pill.th.fsMicro + 1 : 12
        font.bold: true
    }

    MouseArea {
        id: pillMouse
        anchors.fill: parent
        enabled: pill.interactive
        hoverEnabled: pill.interactive
        cursorShape: pill.interactive ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: pill.clicked()
    }
}
