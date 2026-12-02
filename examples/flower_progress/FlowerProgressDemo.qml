import QtQuick 2.15
import QtQuick.Controls 2.15
import "../../ui/qml"
import "../../ui/qml/components"

ApplicationWindow {
    id: win
    width: 900
    height: 560
    visible: true
    color: th.bg
    title: "花枝进度条 · 演示"

    Theme { id: th }
    property real p: 0

    Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width - 80, 720)
        height: 260
        radius: th.radiusCard
        color: th.surface
        border.width: 1
        border.color: th.border

        Column {
            anchors.fill: parent
            anchors.margins: th.gapXl
            spacing: th.gapM

            Text {
                text: "扫描进度"
                color: th.textPrimary
                font.family: th.fontFamily
                font.pixelSize: th.fsSection
                font.bold: true
            }
            FlowerProgress {
                width: parent.width
                height: 156
                th: th
                progress: win.p
                active: win.p > 0 && win.p < 0.999
                busyText: "正在扫描…"
                stallText: "等待响应…"
                doneText: "扫描完成"
            }
            Row {
                spacing: th.gapS
                AppButton { th: th; text: "重播"; onClicked: timeline.restart() }
                AppButton { th: th; text: "跳到 48% 卡顿"; onClicked: { timeline.stop(); win.p = 0.48 } }
                AppButton { th: th; text: "直接完成"; onClicked: { timeline.stop(); win.p = 1 } }
            }
        }
    }

    SequentialAnimation {
        id: timeline
        running: true
        NumberAnimation { target: win; property: "p"; from: 0; to: 0.46; duration: 4200; easing.type: Easing.InOutSine }
        PauseAnimation { duration: 2200 }
        NumberAnimation { target: win; property: "p"; from: 0.46; to: 1.0; duration: 3400; easing.type: Easing.InOutSine }
    }
}