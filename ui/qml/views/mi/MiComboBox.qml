import QtQuick 2.15
import QtQuick.Controls 2.15

/* 主题化下拉框：
   - 只读模式使用纯 Text 渲染，彻底避免 TextInput 吞掉鼠标点击导致下拉列表打不开；
   - 可编辑模式使用 TextInput，支持直接输入并在失焦时自动提交，且右侧保留可点击下拉箭头；
   - 完整适配深浅主题与模态弹窗内的弹出层级。 */
ComboBox {
    id: root
    property QtObject th
    signal committed(string value)

    implicitHeight: 36
    font.family: th ? th.fontFamily : "Microsoft YaHei UI"
    font.pixelSize: th ? th.fsBody : 14
    hoverEnabled: true

    function currentDisplayValue() {
        if (root.editable)
            return root.editText
        if (root.textRole && root.model && root.currentIndex >= 0 && root.currentIndex < root.model.length) {
            var item = root.model[root.currentIndex]
            if (typeof item === "object" && item !== null)
                return String(item[root.textRole] || "")
        }
        return root.displayText || ""
    }

    function syncEditorText() {
        if (!root.editable)
            return
        var nextText = root.editText || ""
        if (editableInput.text !== nextText)
            editableInput.text = nextText
    }

    onEditTextChanged: if (!editableInput.activeFocus) syncEditorText()
    Component.onCompleted: syncEditorText()

    onActivated: {
        var val = currentText
        if (textRole && model && currentIndex >= 0 && currentIndex < model.length) {
            var item = model[currentIndex]
            if (typeof item === "object" && item !== null)
                val = String(item[textRole] || "")
        }
        if (root.editable)
            editableInput.text = val
        root.committed(val)
    }

    contentItem: Item {
        implicitWidth: 100
        implicitHeight: root.implicitHeight

        /* 只读模式：纯文本，不拦截鼠标，点击任意区域均可顺畅展开下拉列表 */
        Text {
            visible: !root.editable
            anchors { fill: parent; leftMargin: 10; rightMargin: 28 }
            text: root.currentDisplayValue()
            font.family: root.font.family
            font.pixelSize: root.font.pixelSize
            color: root.th ? root.th.textPrimary : "#151515"
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }

        /* 可编辑模式：仅在 editable=true 时启用输入框，右侧留出箭头点击热区 */
        TextInput {
            id: editableInput
            visible: root.editable
            enabled: root.editable
            anchors { fill: parent; leftMargin: 10; rightMargin: 30 }
            selectByMouse: true
            font.family: root.font.family
            font.pixelSize: root.font.pixelSize
            color: root.th ? root.th.textPrimary : "#151515"
            selectionColor: root.th ? root.th.brandSoft : "#E5F6EB"
            selectedTextColor: root.th ? root.th.textPrimary : "#151515"
            verticalAlignment: Text.AlignVCenter
            clip: true
            onEditingFinished: {
                if (root.editable)
                    root.committed(text)
            }
        }
    }

    indicator: Item {
        x: root.width - width
        y: 0
        width: 30
        height: root.height

        Text {
            anchors.centerIn: parent
            text: root.popup.visible ? "▴" : "▾"
            color: root.th ? root.th.textSecondary : "#66666A"
            font.pixelSize: 13
        }
    }

    background: Rectangle {
        radius: root.th ? root.th.radiusControl : 10
        color: root.hovered && !root.editable
               ? (root.th ? root.th.surfaceHover : "#EEF8F1")
               : (root.th ? root.th.surface : "#FEFEFE")
        border.width: root.activeFocus || root.popup.visible ? 2 : 1
        border.color: root.activeFocus || root.popup.visible
                      ? (root.th ? root.th.brand : "#16A35B")
                      : (root.th ? root.th.borderStrong : "#C9CDD1")
    }

    delegate: ItemDelegate {
        id: itemDel
        width: root.width
        implicitHeight: 36
        highlighted: root.highlightedIndex === index
        hoverEnabled: true
        contentItem: Text {
            leftPadding: 6
            rightPadding: 6
            text: root.textRole
                  ? (typeof modelData === "object" && modelData ? String(modelData[root.textRole] || "") : String(modelData || ""))
                  : String(modelData || "")
            color: itemDel.highlighted
                   ? (root.th ? root.th.brand : "#16A35B")
                   : (root.th ? root.th.textPrimary : "#151515")
            font.family: root.font.family
            font.pixelSize: root.font.pixelSize
            font.bold: itemDel.highlighted
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 4
            color: itemDel.highlighted
                   ? (root.th ? root.th.brandSoft : "#E5F6EB")
                   : (itemDel.hovered ? (root.th ? root.th.surfaceHover : "#EEF8F1") : "transparent")
        }
    }

    popup: Popup {
        y: root.height + 2
        width: Math.max(root.width, 140)
        implicitHeight: Math.min(280, contentItem.implicitHeight + 10)
        padding: 5
        z: 1000
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent

        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        }
        background: Rectangle {
            radius: root.th ? root.th.radiusMenu : 6
            color: root.th ? root.th.surface : "#FEFEFE"
            border.width: 1
            border.color: root.th ? root.th.borderStrong : "#C9CDD1"
        }
    }
}
