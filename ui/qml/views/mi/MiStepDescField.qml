import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiAlignUtil.js" as AlignUtil

/* 客户端主件流程与管理端模块编辑共用的「多行工艺说明 + 选中左/中/右快捷对齐 + 全屏按钮 + 实时并排微预览条」组件 */
ColumnLayout {
    id: root
    property QtObject th
    property string textValue: ""
    property var segmentsValue: []
    property bool modelPlaceholder: false
    property string placeholderText: "填写工艺要求（拖选文字可点右侧 左/右 对齐，未选中默认居中；长内容点「全屏」）"
    property int minBoxHeight: 36
    property int maxBoxHeight: 132
    property color quickBtnBg: th ? th.surfaceSubtle : "#F6F8FA"

    signal focused()
    signal textEdited(string newText)
    signal alignRequested(int selStart, int selEnd, string targetAlign)
    signal fullScreenRequested()

    property var descPreview: AlignUtil.previewGroups(root.textValue, root.segmentsValue, root.modelPlaceholder)

    spacing: 6

    function triggerAlign(targetAlign) {
        var txt = descArea.text || ""
        var s = descArea.selectionStart
        var e = descArea.selectionEnd
        if (e <= s && descArea.lastSelEnd > descArea.lastSelStart && descArea.lastSelEnd <= txt.length) {
            s = descArea.lastSelStart
            e = descArea.lastSelEnd
        }
        root.alignRequested(s, e, targetAlign)
        descArea.forceActiveFocus()
        if (e > s && e <= descArea.text.length)
            descArea.select(s, e)
    }

    function setDisplayText(val) {
        descArea.text = String(val || "")
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: root.th.gapS

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Math.max(root.minBoxHeight, Math.min(root.maxBoxHeight, descArea.contentHeight + 14))
            radius: root.th.radiusControl
            color: root.th.surface
            border.width: descArea.activeFocus ? 2 : 1
            border.color: descArea.activeFocus ? root.th.brand : root.th.borderStrong

            Flickable {
                anchors.fill: parent
                anchors.margins: 2
                clip: true
                contentWidth: width
                contentHeight: descArea.contentHeight + 10
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                TextArea {
                    id: descArea
                    property string syncedVal: root.textValue
                    property int lastSelStart: 0
                    property int lastSelEnd: 0
                    width: parent.width
                    placeholderText: root.placeholderText
                    placeholderTextColor: root.th.textTertiary
                    color: root.th.textPrimary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsBodySmall
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    leftPadding: 10
                    rightPadding: 10
                    topPadding: 6
                    bottomPadding: 6
                    background: null
                    Component.onCompleted: text = syncedVal
                    onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                    onActiveFocusChanged: if (activeFocus) root.focused()
                    onSelectionStartChanged: if (selectionEnd > selectionStart) { lastSelStart = selectionStart; lastSelEnd = selectionEnd }
                    onSelectionEndChanged: if (selectionEnd > selectionStart) { lastSelStart = selectionStart; lastSelEnd = selectionEnd }
                    onTextChanged: if (activeFocus) root.textEdited(text)
                }
            }
        }

        /* 选中文字对齐快捷钮（不抢焦点）+ 全屏按钮 */
        RowLayout {
            Layout.alignment: Qt.AlignTop
            spacing: 4

            Rectangle {
                implicitWidth: 32; implicitHeight: 36; radius: 6
                color: maLeft.containsMouse ? root.th.brandSoft : root.quickBtnBg
                border.width: 1
                border.color: maLeft.containsMouse ? root.th.brand : root.th.borderStrong
                Text { anchors.centerIn: parent; text: "左"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                MouseArea {
                    id: maLeft; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onPressed: root.triggerAlign("left")
                }
            }
            Rectangle {
                implicitWidth: 32; implicitHeight: 36; radius: 6
                color: maCenter.containsMouse ? root.th.brandSoft : root.quickBtnBg
                border.width: 1
                border.color: maCenter.containsMouse ? root.th.brand : root.th.borderStrong
                Text { anchors.centerIn: parent; text: "中"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                MouseArea {
                    id: maCenter; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onPressed: root.triggerAlign("center")
                }
            }
            Rectangle {
                implicitWidth: 32; implicitHeight: 36; radius: 6
                color: maRight.containsMouse ? root.th.brandSoft : root.quickBtnBg
                border.width: 1
                border.color: maRight.containsMouse ? root.th.brand : root.th.borderStrong
                Text { anchors.centerIn: parent; text: "右"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                MouseArea {
                    id: maRight; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onPressed: root.triggerAlign("right")
                }
            }
            AppButton {
                th: root.th
                implicitWidth: 58
                implicitHeight: 36
                text: "全屏"
                onClicked: root.fullScreenRequested()
            }
        }
    }

    /* 已设局部对齐时的实时并排微预览条（点击直接进全屏细调） */
    Rectangle {
        visible: root.descPreview.hasCustom
        Layout.fillWidth: true
        implicitHeight: Math.max(30, prevRow.implicitHeight + 10)
        radius: 4
        color: "#FFFFFF"
        border.width: 1
        border.color: root.th.brand
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: root.fullScreenRequested()
        }
        RowLayout {
            id: prevRow
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 8; rightMargin: 8 }
            spacing: 8
            Text {
                visible: root.descPreview.left !== ""
                Layout.fillWidth: true
                text: root.descPreview.left
                color: "#111111"
                font.family: "SimSun"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignLeft
                wrapMode: Text.WordWrap
            }
            Text {
                visible: root.descPreview.center !== ""
                Layout.fillWidth: true
                text: root.descPreview.center
                color: "#111111"
                font.family: "SimSun"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
            }
            Text {
                visible: root.descPreview.right !== ""
                Layout.fillWidth: true
                text: root.descPreview.right
                color: "#111111"
                font.family: "SimSun"
                font.pixelSize: 12
                horizontalAlignment: Text.AlignRight
                wrapMode: Text.WordWrap
            }
        }
    }
}
