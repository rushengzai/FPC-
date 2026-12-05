import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 页签三：辅料 LOT 卡逐张微调（联动显示 BOM 只读参数，支持多道第3步工序及加工文件/模具/朝向微调） */
Item {
    id: root
    property QtObject th
    property var libraryData: ({})
    property var header: ({})
    property var bomItems: []
    property var auxCards: []

    signal auxCardsChangedRequested(var nextCards)

    property int selectedCardIndex: 0

    function deepClone(obj) {
        return JSON.parse(JSON.stringify(obj))
    }

    function dictList(key, fallback) {
        var dicts = (libraryData && libraryData.param_dicts) ? libraryData.param_dicts : null
        return (dicts && Array.isArray(dicts[key]) && dicts[key].length > 0) ? dicts[key] : fallback
    }

    function findBomForCard(card) {
        if (!card || !Array.isArray(bomItems))
            return null
        for (var i = 0; i < bomItems.length; i++) {
            if (bomItems[i].uid === card.bom_uid)
                return bomItems[i]
        }
        return null
    }

    function currentCard() {
        if (!Array.isArray(auxCards) || auxCards.length === 0)
            return null
        var idx = Math.max(0, Math.min(auxCards.length - 1, selectedCardIndex))
        return auxCards[idx]
    }

    function updateCardField(field, value) {
        var next = deepClone(auxCards || [])
        var idx = Math.max(0, Math.min(next.length - 1, selectedCardIndex))
        if (idx < 0 || idx >= next.length)
            return
        next[idx][field] = value
        auxCardsChangedRequested(next)
    }

    function updateThirdStepField(stepIdx, field, value) {
        var next = deepClone(auxCards || [])
        var idx = Math.max(0, Math.min(next.length - 1, selectedCardIndex))
        if (idx < 0 || idx >= next.length)
            return
        if (!Array.isArray(next[idx].third_steps))
            next[idx].third_steps = []
        if (stepIdx < 0 || stepIdx >= next[idx].third_steps.length)
            return
        next[idx].third_steps[stepIdx][field] = value
        auxCardsChangedRequested(next)
    }

    function addThirdStep() {
        var next = deepClone(auxCards || [])
        var idx = Math.max(0, Math.min(next.length - 1, selectedCardIndex))
        if (idx < 0 || idx >= next.length)
            return
        if (!Array.isArray(next[idx].third_steps))
            next[idx].third_steps = []
        next[idx].third_steps.push({ op_type: "激光", file_or_mold: "", orientation: "膜面朝上" })
        auxCardsChangedRequested(next)
    }

    function removeThirdStep(stepIdx) {
        var next = deepClone(auxCards || [])
        var idx = Math.max(0, Math.min(next.length - 1, selectedCardIndex))
        if (idx < 0 || idx >= next.length)
            return
        var arr = next[idx].third_steps || []
        if (arr.length <= 1 || stepIdx < 0 || stepIdx >= arr.length)
            return
        arr.splice(stepIdx, 1)
        auxCardsChangedRequested(next)
    }

    onAuxCardsChanged: {
        if (!auxCards || auxCards.length === 0)
            selectedCardIndex = 0
        else if (selectedCardIndex >= auxCards.length)
            selectedCardIndex = auxCards.length - 1
    }

    /* 空状态 */
    Card {
        th: root.th
        visible: !root.auxCards || root.auxCards.length === 0
        anchors.fill: parent
        ColumnLayout {
            anchors.centerIn: parent
            spacing: root.th.gapS
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: "当前没有需要出辅料 LOT 卡的物料"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Text {
                Layout.alignment: Qt.AlignHCenter
                text: "在「表头与 BOM」页签中添加覆盖膜、PI 补强、电磁膜、纯胶、FR4、双面胶或高温胶后，将自动在此同步生成独立 LOT 卡。"
                color: root.th.textTertiary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
            }
        }
    }

    RowLayout {
        visible: root.auxCards && root.auxCards.length > 0
        anchors.fill: parent
        spacing: root.th.gapM

        /* 左侧：辅料 LOT 卡列表 */
        Card {
            th: root.th
            Layout.preferredWidth: 260
            Layout.fillHeight: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.th.gapM
                spacing: root.th.gapS

                Text {
                    text: "已同步辅料 LOT 卡（" + (root.auxCards ? root.auxCards.length : 0) + " 张）"
                    color: root.th.textPrimary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsBody
                    font.bold: true
                }

                ListView {
                    id: cardNavList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: root.th.gapXs
                    model: root.auxCards
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        property bool active: root.selectedCardIndex === index
                        property var linkedBom: root.findBomForCard(modelData)
                        width: cardNavList.width - 4
                        implicitHeight: 62
                        radius: root.th.radiusControl
                        color: active ? root.th.brandSoft : (navArea.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                        border.width: active ? 1.5 : 1
                        border.color: active ? root.th.brand : root.th.border

                        MouseArea {
                            id: navArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.selectedCardIndex = index
                        }

                        ColumnLayout {
                            anchors { fill: parent; margins: 10 }
                            spacing: 2
                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    Layout.fillWidth: true
                                    text: (index + 1) + ". " + (modelData.title || "辅料卡")
                                    color: root.th.textPrimary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBodySmall
                                    font.bold: active
                                    elide: Text.ElideRight
                                }
                                Text {
                                    text: (modelData.third_steps ? modelData.third_steps.length : 0) + "步"
                                    color: root.th.infoFg
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsMicro
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: linkedBom ? (linkedBom.material_name || "未选材料型号") : "未关联 BOM"
                                color: root.th.textTertiary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsMicro
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }

        /* 右侧：当前选中 LOT 卡详情 */
        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.fillHeight: true

            Flickable {
                anchors.fill: parent
                anchors.margins: root.th.gapL
                contentWidth: width
                contentHeight: cardDetailCol.implicitHeight + root.th.gapL
                clip: true
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: cardDetailCol
                    property var card: root.currentCard()
                    property var bom: root.findBomForCard(card)
                    width: parent.width - 8
                    spacing: root.th.gapL
                    visible: !!card

                    /* 标题与自动同步提示 */
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: (cardDetailCol.card ? cardDetailCol.card.title : "") + " — LOT 卡参数微调"
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsSection
                            font.bold: true
                        }
                        Pill { th: root.th; kind: "ok"; label: "已与 BOM 实时联动" }
                        Item { Layout.fillWidth: true }
                    }

                    /* BOM 联动只读信息条 */
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: syncGrid.implicitHeight + root.th.gapM * 2
                        radius: root.th.radiusControl
                        color: root.th.surfaceSubtle
                        border.width: 1
                        border.color: root.th.border

                        GridLayout {
                            id: syncGrid
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                            columns: 3
                            columnSpacing: root.th.gapL
                            rowSpacing: root.th.gapS

                            Text {
                                Layout.fillWidth: true
                                text: {
                                    var out = []
                                    var mainNo = (root.header && root.header.model_no) ? String(root.header.model_no).trim() : ""
                                    if (mainNo) out.push(mainNo)
                                    var shared = (root.header && Array.isArray(root.header.shared_models)) ? root.header.shared_models : []
                                    for (var i = 0; i < shared.length; i++) {
                                        var m = String(shared[i].model_no || "").trim()
                                        if (m && out.indexOf(m) === -1) out.push(m)
                                    }
                                    return "生产型号：" + (out.length > 0 ? out.join(" / ") : "-")
                                }
                                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true
                                wrapMode: Text.WordWrap
                            }
                            Text {
                                Layout.fillWidth: true
                                text: "开料尺寸：" + (cardDetailCol.bom && cardDetailCol.bom.panel_size ? cardDetailCol.bom.panel_size : "-")
                                color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                            }
                            Text {
                                Layout.fillWidth: true
                                text: "拼板/用量：" + (cardDetailCol.bom && cardDetailCol.bom.unit_usage ? cardDetailCol.bom.unit_usage : "-")
                                color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                            }
                            Text {
                                Layout.columnSpan: 3
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                text: "1. 备料型号（同步自 BOM）：" + (cardDetailCol.bom && cardDetailCol.bom.material_name ? cardDetailCol.bom.material_name : "（未填写）")
                                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                            }
                        }
                    }

                    /* 卡面可调参数 */
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 3
                        columnSpacing: root.th.gapM
                        rowSpacing: root.th.gapM

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "卡面名称（可同步调整）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                            InputField {
                                Layout.fillWidth: true; th: root.th
                                text: cardDetailCol.card ? (cardDetailCol.card.title || "") : ""
                                onEditingFinished: if (cardDetailCol.card && text !== (cardDetailCol.card.title || "")) root.updateCardField("title", text)
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "代码"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                            InputField {
                                Layout.fillWidth: true; th: root.th
                                text: cardDetailCol.card ? (cardDetailCol.card.code || "") : ""
                                placeholderText: "如材料代码"
                                onEditingFinished: if (cardDetailCol.card && text !== (cardDetailCol.card.code || "")) root.updateCardField("code", text)
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "PI / AD 规格"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                            InputField {
                                Layout.fillWidth: true; th: root.th
                                text: cardDetailCol.card ? (cardDetailCol.card.pi_ad_spec || "") : ""
                                placeholderText: "如 12.5/15UM"
                                onEditingFinished: if (cardDetailCol.card && text !== (cardDetailCol.card.pi_ad_spec || "")) root.updateCardField("pi_ad_spec", text)
                            }
                        }
                    }

                    /* 第 3 步加工工序（支持多道，如 FR4 钻孔 + 激光 + 锣板） */
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: root.th.gapS

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: "第 3 道加工工序（激光 / 钻孔 / 切割 / 冲切 / 锣板）"
                                color: root.th.textPrimary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsBody
                                font.bold: true
                            }
                            AppButton {
                                th: root.th
                                implicitWidth: 112
                                implicitHeight: 30
                                text: "+ 新增加工步"
                                onClicked: root.addThirdStep()
                            }
                        }

                        Repeater {
                            model: cardDetailCol.card ? (cardDetailCol.card.third_steps || []) : []
                            delegate: Rectangle {
                                property int sIdx: index
                                Layout.fillWidth: true
                                implicitHeight: 92
                                radius: root.th.radiusControl
                                color: root.th.surfaceSubtle
                                border.width: 1
                                border.color: root.th.border

                                GridLayout {
                                    anchors { fill: parent; margins: root.th.gapM }
                                    columns: 4
                                    columnSpacing: root.th.gapS
                                    rowSpacing: 4

                                    Text { text: "工序类型"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    Text { text: "使用文件 / 模具（可手填或右选字典）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    Text { text: "加工朝向（可手填或右选字典）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    Text { text: "操作"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }

                                    MiSelect {
                                        th: root.th
                                        Layout.preferredWidth: 108
                                        editable: true
                                        model: root.dictList("aux_third_ops", ["激光", "钻孔", "切割", "冲切", "锣板"])
                                        editText: modelData.op_type || ""
                                        onCommitted: if (value !== (modelData.op_type || "")) root.updateThirdStepField(sIdx, "op_type", value)
                                    }

                                    MiSelect {
                                        th: root.th
                                        Layout.fillWidth: true
                                        editable: true
                                        model: root.dictList("aux_files", ["CT.DXF", "CB.DXF", "PI.DXF", "YM-1", "AD", "A", "GWJ"])
                                        editText: modelData.file_or_mold || ""
                                        onCommitted: if (value !== (modelData.file_or_mold || "")) root.updateThirdStepField(sIdx, "file_or_mold", value)
                                    }

                                    MiSelect {
                                        th: root.th
                                        Layout.fillWidth: true
                                        editable: true
                                        model: root.dictList("aux_orientations", ["膜面朝上", "膜面朝下", "易撕面向上", "易撕面向下", "PI面向上", "FR4面向下"])
                                        editText: modelData.orientation || ""
                                        onCommitted: if (value !== (modelData.orientation || "")) root.updateThirdStepField(sIdx, "orientation", value)
                                    }

                                    AppButton {
                                        th: root.th
                                        implicitWidth: 52
                                        implicitHeight: 32
                                        text: "删除"
                                        enabled: cardDetailCol.card && cardDetailCol.card.third_steps && cardDetailCol.card.third_steps.length > 1
                                        onClicked: root.removeThirdStep(sIdx)
                                    }
                                }
                            }
                        }
                    }

                    /* 其它特别注意事项 */
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        Text { text: "其它特别注意事项"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField {
                            Layout.fillWidth: true
                            th: root.th
                            text: cardDetailCol.card ? (cardDetailCol.card.special_note || "") : ""
                            placeholderText: "可留空，填写后将同步打印在该张辅料 LOT 卡底部"
                            onEditingFinished: if (cardDetailCol.card && text !== (cardDetailCol.card.special_note || "")) root.updateCardField("special_note", text)
                        }
                    }
                }
            }
        }
    }
}
