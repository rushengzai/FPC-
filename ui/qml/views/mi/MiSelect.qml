import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15

/* 自研高稳定性下拉选择器（基于 Item + Popup + 纯 ListView，完全替代 Qt ComboBox）：
   - 彻底消除 Qt ComboBox 悬停边缘项导致滚动条自动乱跳的问题；
   - 悬停仅切换柔和底色，绝不改变字号或字重，文字零抖动；
   - 选项超过 8 条时自动出现顶部搜索栏，快速定位长列表；
   - 支持只读模式（整块点击展开）与可编辑模式（左侧直填失焦自动提交，右侧箭头展开）。 */
Item {
    id: root
    property QtObject th
    property var model: []
    property string textRole: ""
    property string valueRole: ""
    property int currentIndex: -1
    property string currentValue: ""
    property bool editable: false
    property string editText: ""
    property string placeholderText: "请选择"
    property real popupMinWidth: 0

    signal selected(int index, var item, string value, string text)
    signal committed(string value)

    implicitWidth: 160
    implicitHeight: 36

    property string _searchText: ""
    property var _displayRows: []
    property real _autoPopupWidth: 0
    property var _pendingTipTarget: null
    property string _pendingTipText: ""

    function estimateTextWidth(str) {
        var s = String(str || "")
        var w = 0
        for (var i = 0; i < s.length; i++)
            w += (s.charCodeAt(i) > 255) ? 14.5 : 8.2
        return w
    }

    function itemText(item) {
        if (item === undefined || item === null)
            return ""
        if (textRole && typeof item === "object")
            return String(item[textRole] !== undefined && item[textRole] !== null ? item[textRole] : "")
        return String(item)
    }

    function itemValue(item) {
        if (item === undefined || item === null)
            return ""
        if (valueRole && typeof item === "object")
            return String(item[valueRole] !== undefined && item[valueRole] !== null ? item[valueRole] : "")
        return itemText(item)
    }

    function resolvedIndex() {
        var list = Array.isArray(model) ? model : []
        if (valueRole && currentValue !== "") {
            for (var i = 0; i < list.length; i++) {
                if (itemValue(list[i]) === currentValue)
                    return i
            }
        }
        if (currentIndex >= 0 && currentIndex < list.length)
            return currentIndex
        if (!valueRole && currentValue !== "") {
            for (var j = 0; j < list.length; j++) {
                if (itemText(list[j]) === currentValue)
                    return j
            }
        }
        return -1
    }

    function resolvedText() {
        if (editable)
            return editText || ""
        var list = Array.isArray(model) ? model : []
        var idx = resolvedIndex()
        if (idx >= 0 && idx < list.length)
            return itemText(list[idx])
        return ""
    }

    function rebuildDisplayRows() {
        var list = Array.isArray(model) ? model : []
        var kw = (_searchText || "").trim().toLowerCase()
        var out = []
        var maxEst = 0
        for (var i = 0; i < list.length; i++) {
            var label = itemText(list[i])
            if (kw && label.toLowerCase().indexOf(kw) === -1)
                continue
            var est = estimateTextWidth(label)
            if (est > maxEst) maxEst = est
            out.push({
                origIndex: i,
                rawItem: list[i],
                label: label,
                val: itemValue(list[i])
            })
        }
        _autoPopupWidth = Math.min(520, Math.ceil(maxEst + 64))
        _displayRows = out
    }

    function syncEditableInput() {
        if (!editable)
            return
        var next = editText || ""
        if (editField.text !== next)
            editField.text = next
    }

    function hostWindow() {
        return Window.window
    }

    function togglePopup() {
        if (dropPopup.visible) {
            dropPopup.close()
        } else {
            _searchText = ""
            searchInput.text = ""
            rebuildDisplayRows()
            dropPopup.open()
        }
    }

    onModelChanged: if (dropPopup.visible) rebuildDisplayRows()
    onEditTextChanged: if (!editField.activeFocus) syncEditableInput()
    Component.onCompleted: syncEditableInput()

    /* ---- 触发框 ---- */
    Rectangle {
        id: triggerBox
        anchors.fill: parent
        radius: root.th ? root.th.radiusControl : 10
        color: (!root.editable && triggerHover.containsMouse)
               ? (root.th ? root.th.surfaceHover : "#EEF8F1")
               : (root.th ? root.th.surface : "#FEFEFE")
        border.width: (dropPopup.visible || editField.activeFocus) ? 2 : 1
        border.color: (dropPopup.visible || editField.activeFocus)
                      ? (root.th ? root.th.brand : "#16A35B")
                      : (root.th ? root.th.borderStrong : "#C9CDD1")

        /* 只读展示文字 + 整块点击展开 */
        Text {
            id: triggerText
            visible: !root.editable
            anchors { fill: parent; leftMargin: 12; rightMargin: 30 }
            text: root.resolvedText() || root.placeholderText
            color: root.resolvedText()
                   ? (root.th ? root.th.textPrimary : "#151515")
                   : (root.th ? root.th.textTertiary : "#98999D")
            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
            font.pixelSize: root.th ? root.th.fsBody : 14
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        MouseArea {
            id: triggerHover
            visible: !root.editable
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: {
                root.hideHoverTip()
                root.togglePopup()
            }
            onEntered: {
                if (!dropPopup.visible && triggerText.truncated && triggerText.text !== "")
                    root.scheduleHoverTip(triggerBox, triggerText.text)
            }
            onExited: root.hideHoverTip()
        }

        /* 可编辑输入框 */
        TextInput {
            id: editField
            visible: root.editable
            enabled: root.editable
            anchors { fill: parent; leftMargin: 10; rightMargin: 32 }
            selectByMouse: true
            clip: true
            verticalAlignment: Text.AlignVCenter
            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
            font.pixelSize: root.th ? root.th.fsBodySmall : 13
            color: root.th ? root.th.textPrimary : "#151515"
            selectionColor: root.th ? root.th.brandSoft : "#E5F6EB"
            selectedTextColor: root.th ? root.th.textPrimary : "#151515"
            onEditingFinished: {
                if (root.editable)
                    root.committed(text)
            }
            onAccepted: {
                if (root.editable)
                    root.committed(text)
            }
        }

        /* 右侧箭头（可编辑模式下独立点击展开） */
        Item {
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
            width: 30
            Text {
                anchors.centerIn: parent
                text: dropPopup.visible ? "▴" : "▾"
                color: root.th ? root.th.textSecondary : "#66666A"
                font.pixelSize: 13
            }
            MouseArea {
                visible: root.editable
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.togglePopup()
            }
        }
    }

    function scheduleHoverTip(targetItem, fullText) {
        tipDelayTimer.stop()
        hoverTip.close()
        if (!targetItem || !fullText) {
            _pendingTipTarget = null
            _pendingTipText = ""
            return
        }
        _pendingTipTarget = targetItem
        _pendingTipText = fullText
        tipDelayTimer.restart()
    }

    function hideHoverTip() {
        tipDelayTimer.stop()
        _pendingTipTarget = null
        _pendingTipText = ""
        hoverTip.close()
    }

    function showHoverTipNow() {
        var targetItem = _pendingTipTarget
        var fullText = _pendingTipText
        if (!targetItem || !fullText)
            return
        hoverTip.text = fullText
        var pt = targetItem.mapToItem(root, 0, 0)
        var tipW = Math.min(440, tipMetrics.width + 24)
        var win = root.hostWindow()
        var globalPt = targetItem.mapToItem(null, 0, 0)
        var xPos = pt.x
        if (win && globalPt.x + tipW + 12 > win.width)
            xPos = pt.x - (globalPt.x + tipW + 12 - win.width)
        var estH = Math.max(30, hoverTip.implicitHeight)
        hoverTip.x = xPos
        hoverTip.y = (win && globalPt.y < estH + 14) ? (pt.y + targetItem.height + 6) : (pt.y - estH - 6)
        hoverTip.open()
    }

    Timer {
        id: tipDelayTimer
        interval: 420
        repeat: false
        onTriggered: root.showHoverTipNow()
    }

    TextMetrics {
        id: tipMetrics
        font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
        font.pixelSize: root.th ? root.th.fsCaption : 12
        text: hoverTip.text
    }

    /* 柔和轻卡片全文提示（固定挂在 root 下，420ms 停顿防抖，风格与全局浅色/深色工作面一致） */
    ToolTip {
        id: hoverTip
        z: 2000
        timeout: -1
        leftPadding: 10
        rightPadding: 10
        topPadding: 6
        bottomPadding: 6
        width: Math.min(440, tipMetrics.width + 24)
        enter: Transition { NumberAnimation { property: "opacity"; from: 0.0; to: 1.0; duration: 120 } }
        exit: Transition { NumberAnimation { property: "opacity"; from: 1.0; to: 0.0; duration: 90 } }
        contentItem: Text {
            text: hoverTip.text
            color: root.th ? root.th.textPrimary : "#151515"
            font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
            font.pixelSize: root.th ? root.th.fsCaption : 12
            wrapMode: Text.Wrap
        }
        background: Rectangle {
            radius: 8
            color: root.th ? root.th.surface : "#FFFFFF"
            border.width: 1
            border.color: root.th ? root.th.borderStrong : "#C9CDD1"
        }
    }

    /* ---- 弹出列表 ---- */
    Popup {
        id: dropPopup
        property bool showSearch: Array.isArray(root.model) && root.model.length > 8
        property real estHeight: Math.min(260, Math.max(38, root._displayRows.length * 36)) + (showSearch ? 50 : 14)
        y: root.height + 4
        width: {
            var win = root.hostWindow()
            var maxAllowed = win ? Math.max(240, win.width - 24) : 520
            return Math.min(maxAllowed, Math.max(root.width, root.popupMinWidth, root._autoPopupWidth, 160))
        }
        padding: 6
        z: 1000
        focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent

        onAboutToShow: {
            root.hideHoverTip()
            var win = root.hostWindow()
            if (win) {
                var pt = root.mapToItem(null, 0, 0)
                if (pt.y + root.height + estHeight + 16 > win.height && pt.y > estHeight + 16)
                    dropPopup.y = -estHeight - 4
                else
                    dropPopup.y = root.height + 4
                if (pt.x + dropPopup.width + 12 > win.width)
                    dropPopup.x = Math.max(-pt.x + 8, win.width - pt.x - dropPopup.width - 12)
                else
                    dropPopup.x = 0
            } else {
                dropPopup.x = 0
                dropPopup.y = root.height + 4
            }
        }

        onClosed: root.hideHoverTip()

        onOpened: {
            optionList.contentY = 0
            if (showSearch)
                searchInput.forceActiveFocus()
        }

        background: Rectangle {
            radius: root.th ? root.th.radiusMenu : 8
            color: root.th ? root.th.surface : "#FEFEFE"
            border.width: 1
            border.color: root.th ? root.th.borderStrong : "#C9CDD1"
        }

        contentItem: ColumnLayout {
            spacing: 6

            /* 选项超过 8 条时自动展示搜索框 */
            TextField {
                id: searchInput
                visible: dropPopup.showSearch
                Layout.fillWidth: true
                implicitHeight: 32
                selectByMouse: true
                placeholderText: "输入关键词快速筛选..."
                font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                font.pixelSize: root.th ? root.th.fsBodySmall : 13
                color: root.th ? root.th.textPrimary : "#151515"
                placeholderTextColor: root.th ? root.th.textTertiary : "#98999D"
                leftPadding: 10
                rightPadding: 10
                onTextChanged: {
                    root._searchText = text
                    root.rebuildDisplayRows()
                    optionList.contentY = 0
                }
                background: Rectangle {
                    radius: 6
                    color: root.th ? root.th.surfaceSubtle : "#F9FBFA"
                    border.width: searchInput.activeFocus ? 1.5 : 1
                    border.color: searchInput.activeFocus
                                  ? (root.th ? root.th.brand : "#16A35B")
                                  : (root.th ? root.th.border : "#E2E4E7")
                }
            }

            /* 纯 ListView：断开 hover 与 currentIndex 耦合，滚轮平滑跟手 */
            Item {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(260, Math.max(38, root._displayRows.length * 36))

                ListView {
                    id: optionList
                    anchors.fill: parent
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    flickDeceleration: 3500
                    maximumFlickVelocity: 2000
                    model: root._displayRows
                    onContentYChanged: root.hideHoverTip()
                    ScrollBar.vertical: ScrollBar {
                        id: vBar
                        policy: root._displayRows.length > 7 ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded
                    }

                    delegate: Rectangle {
                        id: rowBox
                        property bool isPicked: {
                            if (root.editable)
                                return (root.editText || "") !== "" && modelData.label === root.editText
                            return modelData.origIndex === root.resolvedIndex()
                        }
                        width: optionList.width - (vBar.visible ? 12 : 0)
                        height: 36
                        radius: 6
                        color: rowMouse.containsMouse
                               ? (root.th ? root.th.surfaceHover : "#EEF8F1")
                               : (isPicked ? (root.th ? root.th.brandSoft : "#E5F6EB") : "transparent")

                        RowLayout {
                            anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
                            spacing: 6
                            Text {
                                id: rowLabelText
                                Layout.fillWidth: true
                                text: modelData.label
                                color: rowBox.isPicked
                                       ? (root.th ? root.th.brand : "#16A35B")
                                       : (root.th ? root.th.textPrimary : "#151515")
                                font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                                font.pixelSize: root.th ? root.th.fsBody : 14
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                            }
                            Text {
                                visible: rowBox.isPicked
                                text: "✓"
                                color: root.th ? root.th.brand : "#16A35B"
                                font.pixelSize: 13
                            }
                        }

                        MouseArea {
                            id: rowMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onEntered: {
                                if (rowLabelText.truncated && rowLabelText.text !== "")
                                    root.scheduleHoverTip(rowBox, rowLabelText.text)
                                else
                                    root.hideHoverTip()
                            }
                            onExited: root.hideHoverTip()
                            onClicked: {
                                root.hideHoverTip()
                                var idx = modelData.origIndex
                                var raw = modelData.rawItem
                                var val = modelData.val
                                var txt = modelData.label
                                if (root.editable) {
                                    editField.text = txt
                                } else {
                                    root.currentIndex = idx
                                }
                                dropPopup.close()
                                root.selected(idx, raw, val, txt)
                                root.committed(val)
                            }
                        }
                    }
                }

                Text {
                    visible: root._displayRows.length === 0
                    anchors.centerIn: parent
                    text: "没有匹配的选项"
                    color: root.th ? root.th.textTertiary : "#98999D"
                    font.family: root.th ? root.th.fontFamily : "Microsoft YaHei UI"
                    font.pixelSize: root.th ? root.th.fsCaption : 12
                }
            }
        }
    }
}
