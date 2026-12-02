import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../ui/qml"
import "../../ui/qml/components"

ApplicationWindow {
    id: win
    width: 960
    height: 700
    visible: true
    color: th.bg
    title: "花枝生长进度条 · 验收演示"

    Theme { id: th; dark: false }
    property QtObject theme: th
    property real p: 0
    property bool activeFlag: false
    property bool indeterminateFlag: false
    property bool cancelledFlag: false
    property bool compactFlag: false
    property bool lowPerfFlag: false
    property bool narrowFlag: false
    property string stageNote: ""

    function startFullRun() {
        timeline.stop()
        indeterminateFlag = false
        cancelledFlag = false
        stageNote = ""
        p = 0
        flower.resetAll()
        activeFlag = true
        timeline.restart()
    }

    function startIndeterminate() {
        timeline.stop()
        cancelledFlag = false
        p = 0
        flower.resetAll()
        stageNote = "正在扫描目录…"
        indeterminateFlag = true
        activeFlag = true
    }

    function pauseForStall() {
        timeline.stop()
        indeterminateFlag = false
        cancelledFlag = false
        activeFlag = true
        p = 0.52
        stageNote = "正在检查 25 / 48 个文件"
    }

    function resumeFromStall() {
        if (!activeFlag || cancelledFlag)
            return
        indeterminateFlag = false
        resumeAnim.from = p
        resumeAnim.to = 1.0
        resumeAnim.restart()
    }

    function cancelNow() {
        timeline.stop()
        resumeAnim.stop()
        indeterminateFlag = false
        cancelledFlag = true
        activeFlag = false
        stageNote = "已取消扫描"
    }

    function finishNow() {
        timeline.stop()
        resumeAnim.stop()
        indeterminateFlag = false
        cancelledFlag = false
        activeFlag = true
        stageNote = "扫描完成"
        p = 1.0
    }

    function resetDemo() {
        timeline.stop()
        resumeAnim.stop()
        indeterminateFlag = false
        cancelledFlag = false
        activeFlag = false
        stageNote = ""
        p = 0
        flower.resetAll()
    }

    Rectangle {
        anchors.centerIn: parent
        width: narrowFlag ? 340 : Math.min(parent.width - 64, 780)
        height: contentCol.implicitHeight + th.gapXl * 2
        radius: th.radiusCard
        color: th.surface
        border.width: 1
        border.color: th.border
        Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        ColumnLayout {
            id: contentCol
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: th.gapXl }
            spacing: th.gapL

            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: "花枝进度 · 8 项验收台"
                    color: th.textPrimary
                    font.family: th.fontFamily
                    font.pixelSize: th.fsSection
                    font.bold: true
                }
                ThemeSwitch {
                    th: win.theme
                    checked: th.dark
                    onToggled: th.dark = checked
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: compactFlag ? 96 : 324

                Rectangle {
                    anchors.fill: parent
                    visible: compactFlag
                    radius: th.radiusControl
                    color: th.surfaceSubtle
                    border.width: 1
                    border.color: th.border
                }

                FlowerProgress {
                    id: flower
                    anchors.centerIn: parent
                    width: compactFlag ? (parent.width - th.gapL * 2) : Math.min(parent.width, narrowFlag ? 308 : 380)
                    height: compactFlag ? 88 : 316
                    th: win.theme
                    progress: win.p
                    active: win.activeFlag
                    indeterminate: win.indeterminateFlag
                    cancelled: win.cancelledFlag
                    compact: win.compactFlag
                    lowPerf: win.lowPerfFlag
                    titleText: "文件复核中"
                    subtitleText: "正在生成预览与检查结果"
                    detailText: win.stageNote
                    busyText: "正在检查文件…"
                    indeterminateText: "正在扫描目录…"
                    stallText: "等待响应…"
                    doneText: "扫描完成"
                    cancelledText: "已取消扫描"
                    onFinaleFinished: {
                        win.activeFlag = false
                        win.stageNote = "扫描完成"
                    }
                }
            }

            Flow {
                Layout.fillWidth: true
                spacing: th.gapS
                AppButton { th: win.theme; primary: true; text: "完整流程（含卡顿）"; onClicked: win.startFullRun() }
                AppButton { th: win.theme; text: "不确定态"; onClicked: win.startIndeterminate() }
                AppButton { th: win.theme; text: "停在 52% 测采蜜"; onClicked: win.pauseForStall() }
                AppButton { th: win.theme; text: "恢复到 100%"; onClicked: win.resumeFromStall() }
                AppButton { th: win.theme; text: "中途取消"; onClicked: win.cancelNow() }
                AppButton { th: win.theme; text: "直接 100%"; onClicked: win.finishNow() }
                AppButton { th: win.theme; text: "完全重置"; onClicked: win.resetDemo() }
            }

            Flow {
                Layout.fillWidth: true
                spacing: th.gapS
                ToggleField { th: win.theme; width: 136; checked: win.compactFlag; valueText: checked ? "紧凑横条" : "完整居中"; onToggled: win.compactFlag = checked }
                ToggleField { th: win.theme; width: 136; checked: win.narrowFlag; valueText: checked ? "窄窗 340px" : "正常宽度"; onToggled: win.narrowFlag = checked }
                ToggleField { th: win.theme; width: 146; checked: win.lowPerfFlag; valueText: checked ? "低性能简化" : "标准 8 花位"; onToggled: win.lowPerfFlag = checked }
            }
        }
    }

    SequentialAnimation {
        id: timeline
        ScriptAction { script: win.stageNote = "正在检查 12 / 48 个文件" }
        NumberAnimation { target: win; property: "p"; from: 0.01; to: 0.48; duration: 3200; easing.type: Easing.InOutSine }
        PauseAnimation { duration: 2200 }
        ScriptAction { script: win.stageNote = "正在检查 38 / 48 个文件" }
        NumberAnimation { target: win; property: "p"; from: 0.48; to: 1.0; duration: 2800; easing.type: Easing.InOutSine }
    }

    NumberAnimation {
        id: resumeAnim
        target: win
        property: "p"
        duration: 2400
        easing.type: Easing.InOutSine
    }

    Component.onCompleted: startFullRun()
}
