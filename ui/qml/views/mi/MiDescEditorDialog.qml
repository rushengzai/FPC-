import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiAlignUtil.js" as AlignUtil

/* 客户端与管理端共用的工艺说明大框 / 全屏编辑器：支持选中文字左对齐 / 右对齐（未选中默认居中）与实时 Excel 并排预览 */
Popup {
    id: root
    property QtObject th
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool isFullScreen: false
    property string dialogTitle: "编辑工艺说明"
    property var matchedCategories: []
    property bool modelPlaceholderMode: false

    signal saved(string description, var descSegments)

    // 内部字符级对齐引擎（零代码符号、任意增删改不漂移）
    property var charAligns: []
    property string prevText: ""
    property bool internalUpdating: false
    property int lastSelStart: 0
    property int lastSelEnd: 0
    property var computedSegments: []
    property var previewGroups: ({ left: "", center: "", right: "" })
    property int selectionLength: 0

    parent: Overlay.overlay
    modal: true
    dim: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    width: isFullScreen ? Math.max(720, hostWidth - 28) : Math.min(820, Math.max(600, hostWidth - 80))
    height: isFullScreen ? Math.max(520, hostHeight - 28) : Math.min(580, Math.max(460, hostHeight - 100))
    x: Math.round(((parent ? parent.width : hostWidth) - width) / 2)
    y: Math.round(((parent ? parent.height : hostHeight) - height) / 2)
    padding: 0

    Overlay.modal: Rectangle {
        color: root.th ? Qt.rgba(root.th.overlay.r, root.th.overlay.g, root.th.overlay.b, root.th.dark ? 0.56 : 0.36) : "#5C000000"
    }

    background: Rectangle {
        radius: root.isFullScreen ? 8 : (root.th ? root.th.radiusCard : 16)
        color: root.th ? root.th.surface : "#FFFFFF"
        border.width: 1
        border.color: root.th ? root.th.borderStrong : "#D0D7DE"
    }

    function rebuildComputed() {
        var txt = editorArea.text || ""
        var finalSegs = AlignUtil.segmentsFromAligns(txt, root.charAligns)
        root.computedSegments = finalSegs
        root.previewGroups = AlignUtil.previewGroups(txt, finalSegs, root.modelPlaceholderMode)
    }

    function syncTextDiff(newText) {
        root.charAligns = AlignUtil.syncCharAlignsDiff(root.prevText, newText, root.charAligns)
        root.prevText = newText
        rebuildComputed()
    }

    function applyAlign(targetAlign) {
        var txt = editorArea.text || ""
        if (txt.length === 0) return
        var s = editorArea.selectionStart
        var e = editorArea.selectionEnd
        if (e <= s && root.lastSelEnd > root.lastSelStart && root.lastSelEnd <= txt.length) {
            s = root.lastSelStart
            e = root.lastSelEnd
        }
        var next = root.charAligns.slice(0)
        while (next.length < txt.length) next.push("center")
        if (e > s) {
            for (var i = s; i < e; i++)
                next[i] = targetAlign
        } else {
            for (var j = 0; j < txt.length; j++)
                next[j] = targetAlign
        }
        root.charAligns = next
        rebuildComputed()
        editorArea.forceActiveFocus()
        if (e > s)
            editorArea.select(s, e)
    }

    function resetAllCenter() {
        var txt = editorArea.text || ""
        var next = []
        for (var i = 0; i < txt.length; i++)
            next.push("center")
        root.charAligns = next
        rebuildComputed()
        editorArea.forceActiveFocus()
    }

    function openEditor(title, initialText, initialSegments, matchedCats, startFullScreen, isModelPlaceholder) {
        root.dialogTitle = title || "编辑工艺说明"
        root.matchedCategories = Array.isArray(matchedCats) ? matchedCats : []
        root.isFullScreen = !!startFullScreen
        root.modelPlaceholderMode = !!isModelPlaceholder

        var validSegs = AlignUtil.parseSegments(initialSegments)
        var fullText = String(initialText || "")
        if (!fullText && validSegs.length > 0) {
            var parts = []
            for (var k = 0; k < validSegs.length; k++) {
                if (validSegs[k] && typeof validSegs[k].text === "string" && validSegs[k].text.trim())
                    parts.push(validSegs[k].text)
            }
            fullText = parts.join("\n")
        }
        var aligns = AlignUtil.buildCharAligns(fullText, validSegs)

        root.internalUpdating = true
        editorArea.text = fullText
        root.prevText = fullText
        root.charAligns = aligns
        root.lastSelStart = 0
        root.lastSelEnd = 0
        root.selectionLength = 0
        root.internalUpdating = false
        rebuildComputed()
        root.open()
        editorArea.forceActiveFocus()
    }

    function appendSnippet(snippet) {
        var cur = editorArea.text
        var nextText = cur.trim().length > 0 ? (cur + "\n" + snippet) : snippet
        editorArea.text = nextText
        editorArea.cursorPosition = editorArea.text.length
        editorArea.forceActiveFocus()
    }

    contentItem: ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th ? root.th.gapL : 16
        spacing: root.th ? root.th.gapM : 12

        /* ---- 顶栏：标题 + 全屏切换 + 关闭 ---- */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            Text {
                Layout.fillWidth: true
                text: root.dialogTitle
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
                elide: Text.ElideRight
            }

            AppButton {
                th: root.th
                implicitWidth: 96
                implicitHeight: 30
                text: root.isFullScreen ? "退出全屏" : "全屏编辑"
                onClicked: root.isFullScreen = !root.isFullScreen
            }

            AppButton {
                th: root.th
                implicitWidth: 64
                implicitHeight: 30
                text: "关闭"
                onClicked: root.close()
            }
        }

        /* ---- 对齐排版工具栏（不抢焦点，选中哪段就改哪段对齐） ---- */
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 42
            radius: root.th.radiusControl
            color: root.th.surfaceSubtle
            border.width: 1
            border.color: root.th.border

            RowLayout {
                anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
                spacing: 8

                Text {
                    text: root.selectionLength > 0
                          ? ("已选 " + root.selectionLength + " 字，点按钮设置对齐：")
                          : "拖选文字点左/右对齐（未选中则设整段，默认居中）："
                    color: root.selectionLength > 0 ? root.th.brand : root.th.textSecondary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                    font.bold: root.selectionLength > 0
                }

                Rectangle {
                    id: btnAlignLeft
                    implicitWidth: 92; implicitHeight: 28; radius: 6
                    color: maAlignLeft.containsMouse ? root.th.brandSoft : root.th.surface
                    border.width: 1
                    border.color: maAlignLeft.containsMouse ? root.th.brand : root.th.borderStrong
                    Text {
                        anchors.centerIn: parent
                        text: "⫷ 左对齐"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                        font.bold: true
                    }
                    MouseArea {
                        id: maAlignLeft
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onPressed: root.applyAlign("left")
                    }
                }

                Rectangle {
                    id: btnAlignCenter
                    implicitWidth: 86; implicitHeight: 28; radius: 6
                    color: maAlignCenter.containsMouse ? root.th.brandSoft : root.th.surface
                    border.width: 1
                    border.color: maAlignCenter.containsMouse ? root.th.brand : root.th.borderStrong
                    Text {
                        anchors.centerIn: parent
                        text: "≡ 居中"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                        font.bold: true
                    }
                    MouseArea {
                        id: maAlignCenter
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onPressed: root.applyAlign("center")
                    }
                }

                Rectangle {
                    id: btnAlignRight
                    implicitWidth: 92; implicitHeight: 28; radius: 6
                    color: maAlignRight.containsMouse ? root.th.brandSoft : root.th.surface
                    border.width: 1
                    border.color: maAlignRight.containsMouse ? root.th.brand : root.th.borderStrong
                    Text {
                        anchors.centerIn: parent
                        text: "⫸ 右对齐"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                        font.bold: true
                    }
                    MouseArea {
                        id: maAlignRight
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onPressed: root.applyAlign("right")
                    }
                }

                Item { Layout.fillWidth: true }

                Rectangle {
                    visible: root.computedSegments.length > 0
                    implicitWidth: 102; implicitHeight: 28; radius: 6
                    color: maResetAlign.containsMouse ? root.th.surfaceHover : "transparent"
                    border.width: 1
                    border.color: root.th.border
                    Text {
                        anchors.centerIn: parent
                        text: "全部恢复居中"
                        color: root.th.textSecondary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                    }
                    MouseArea {
                        id: maResetAlign
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onPressed: root.resetAllCenter()
                    }
                }
            }
        }

        /* ---- 命中关键词时的常用下拉快选 ---- */
        Flow {
            visible: root.matchedCategories.length > 0
            Layout.fillWidth: true
            spacing: 8
            Repeater {
                model: root.matchedCategories
                delegate: MiSelect {
                    th: root.th
                    implicitWidth: 280
                    implicitHeight: 32
                    popupMinWidth: 340
                    placeholderText: "快捷选择" + modelData.label + "（点击填入）"
                    model: modelData.options
                    onSelected: root.appendSnippet(text)
                }
            }
        }

        /* ---- 主多行编辑区 ---- */
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: root.th.radiusControl
            color: root.th.surface
            border.width: editorArea.activeFocus ? 2 : 1
            border.color: editorArea.activeFocus ? root.th.brand : root.th.borderStrong

            Flickable {
                anchors.fill: parent
                anchors.margins: 4
                clip: true
                contentWidth: width
                contentHeight: editorArea.contentHeight + 20
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                TextArea {
                    id: editorArea
                    width: parent.width
                    height: Math.max(parent.height, contentHeight + 20)
                    placeholderText: "输入完整工艺说明（回车直接换行）。例如输入两段文字后，选中前半段点「⫷ 左对齐」，未选中的后半段默认居中，导出即自动左右并排。"
                    placeholderTextColor: root.th.textTertiary
                    color: root.th.textPrimary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsBody
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    leftPadding: 12
                    rightPadding: 12
                    topPadding: 10
                    bottomPadding: 10
                    background: null
                    onTextChanged: {
                        if (!root.internalUpdating)
                            root.syncTextDiff(text)
                    }
                    onSelectionStartChanged: {
                        if (selectionEnd > selectionStart) {
                            root.lastSelStart = selectionStart
                            root.lastSelEnd = selectionEnd
                        }
                        root.selectionLength = Math.max(0, selectionEnd - selectionStart)
                    }
                    onSelectionEndChanged: {
                        if (selectionEnd > selectionStart) {
                            root.lastSelStart = selectionStart
                            root.lastSelEnd = selectionEnd
                        }
                        root.selectionLength = Math.max(0, selectionEnd - selectionStart)
                    }
                }
            }
        }

        /* ---- 实时 Excel 导出排版效果预览（模拟 C:G 无竖线单元格） ---- */
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 4

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text {
                    text: "Excel 导出排版实时预览"
                    color: root.th.textSecondary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                    font.bold: true
                }
                Pill {
                    th: root.th
                    kind: root.computedSegments.length > 0 ? "info" : "ok"
                    label: root.computedSegments.length > 0 ? "已启用自定义对齐" : "默认整体居中"
                }
                Item { Layout.fillWidth: true }
                Text {
                    visible: root.computedSegments.length > 0 || root.modelPlaceholderMode
                    text: root.modelPlaceholderMode
                          ? "（带型号工序说明栏仅占 2 列，最多自动分为左右两栏）"
                          : "（左 / 中 / 右自动无缝分列，中间无黑竖线）"
                    color: root.modelPlaceholderMode ? root.th.warnFg : root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsMicro
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: Math.max(46, previewRow.implicitHeight + 16)
                radius: 4
                color: "#FFFFFF"
                border.width: 1
                border.color: "#222222"

                RowLayout {
                    id: previewRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 12; rightMargin: 12 }
                    spacing: 12

                    Text {
                        visible: root.previewGroups.left !== ""
                        Layout.fillWidth: true
                        Layout.preferredWidth: root.previewGroups.center !== "" || root.previewGroups.right !== "" ? 38 : 100
                        text: root.previewGroups.left
                        color: "#111111"
                        font.family: "SimSun"
                        font.pixelSize: 13
                        horizontalAlignment: Text.AlignLeft
                        verticalAlignment: Text.AlignVCenter
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        visible: root.previewGroups.center !== "" || (root.previewGroups.left === "" && root.previewGroups.right === "")
                        Layout.fillWidth: true
                        Layout.preferredWidth: (root.previewGroups.left !== "" && root.previewGroups.right !== "") ? 34 : 62
                        text: root.previewGroups.center || "（空）"
                        color: root.previewGroups.center ? "#111111" : "#999999"
                        font.family: "SimSun"
                        font.pixelSize: 13
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        visible: root.previewGroups.right !== ""
                        Layout.fillWidth: true
                        Layout.preferredWidth: root.previewGroups.left !== "" || root.previewGroups.center !== "" ? 38 : 100
                        text: root.previewGroups.right
                        color: "#111111"
                        font.family: "SimSun"
                        font.pixelSize: 13
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                        wrapMode: Text.WordWrap
                    }
                }
            }
        }

        /* ---- 底部保存栏 ---- */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS
            Text {
                Layout.fillWidth: true
                text: "提示：若需呈现「左说明 + 右手写参数」效果，只需选中左侧文字点「⫷ 左对齐」，未选中的右侧文字保持默认居中或设右对齐即可"
                color: root.th.textTertiary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                elide: Text.ElideRight
            }
            AppButton { th: root.th; text: "取消"; onClicked: root.close() }
            AppButton {
                th: root.th
                primary: true
                text: "确认保存"
                onClicked: {
                    root.rebuildComputed()
                    root.saved(editorArea.text, root.computedSegments)
                    root.close()
                }
            }
        }
    }
}
