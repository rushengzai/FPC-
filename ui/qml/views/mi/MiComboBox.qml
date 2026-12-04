import QtQuick 2.15
import QtQuick.Controls 2.15

/* 主题化下拉框：兼容深浅主题，支持只读/可编辑模式；选择或失焦均通过 committed(value) 提交。 */
ComboBox {
    id: root
    property QtObject th
    signal committed(string value)

    implicitHeight: 34
    font.family: th ? th.fontFamily : "Microsoft YaHei UI"
    font.pixelSize: th ? th.fsBodySmall : 13

    function syncEditorText() {
        var nextText = root.editable ? root.editText : root.displayText
        if (editor.text !== nextText)
            editor.text = nextText
    }

    onEditTextChanged: if (!editor.activeFocus) syncEditorText()
    onDisplayTextChanged: if (!root.editable || !editor.activeFocus) syncEditorText()
    Component.onCompleted: syncEditorText()

    onActivated: {
        var val = currentText
        if (textRole && model && currentIndex >= 0 && currentIndex < model.length) {
            var item = model[currentIndex]
            if (typeof item === "object" && item !== null)
                val = item[textRole] || ""
        }
        if (root.editable)
            editor.text = val
        root.committed(val)
    }

    contentItem: TextInput {
        id: editor
        leftPadding: 10
        rightPadding: 26
        readOnly: !root.editable
        selectByMouse: root.editable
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

    indicator: Text {
        x: root.width - width - 10
        y: (root.height - height) / 2
        text: "▾"
        color: root.th ? root.th.textSecondary : "#66666A"
        font.pixelSize: 12
    }

    background: Rectangle {
        radius: root.th ? root.th.radiusControl : 10
        color: root.th ? root.th.surface : "#FEFEFE"
        border.width: root.activeFocus ? 2 : 1
        border.color: root.activeFocus
                      ? (root.th ? root.th.brand : "#16A35B")
                      : (root.th ? root.th.borderStrong : "#C9CDD1")
    }

    delegate: ItemDelegate {
        id: itemDel
        width: root.width
        implicitHeight: 34
        highlighted: root.highlightedIndex === index
        contentItem: Text {
            text: root.textRole
                  ? (typeof modelData === "object" && modelData ? (modelData[root.textRole] || "") : String(modelData || ""))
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
            color: itemDel.highlighted
                   ? (root.th ? root.th.brandSoft : "#E5F6EB")
                   : (itemDel.hovered ? (root.th ? root.th.surfaceHover : "#EEF8F1") : "transparent")
        }
    }

    popup: Popup {
        y: root.height + 2
        width: root.width
        implicitHeight: Math.min(260, contentItem.implicitHeight + 8)
        padding: 4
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
