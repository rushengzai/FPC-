import QtQuick 2.15

/* 状态标签。kind: ok / bad / warn / na */
Rectangle {
    id: pill
    property var th
    property string kind: "na"
    property string label: ""

    implicitWidth: textItem.implicitWidth + 22
    implicitHeight: 22
    radius: th ? th.radiusPill : 11
    color: th ? th.bgFor(kind) : "#ECF1F5"

    Text {
        id: textItem
        anchors.centerIn: parent
        text: pill.label
        color: pill.th ? pill.th.fg(pill.kind) : "#647585"
        font.family: pill.th ? pill.th.fontFamily : "Microsoft YaHei UI"
        font.pixelSize: pill.th ? pill.th.fsMicro + 1 : 12
        font.bold: true
    }
}
