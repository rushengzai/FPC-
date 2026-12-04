import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* MI 四页签编辑工作台：表头与BOM（含官方搜索选型 + 临时手填材料专门入口） / 主件流程拖拽 / 辅料LOT卡 / 变更履历与反馈 */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool darkMode: false
    property var libraryData: ({})
    property var doc: null
    property bool dirty: false

    signal toggleDarkMode(bool nextDark, var originItem)
    signal docModified(var updatedDoc)
    signal requestBack()
    signal requestSave(var updatedDoc)
    signal requestExport(var updatedDoc)
    signal toastRequested(string message)

    property int activeTab: 0 // 0=表头与BOM, 1=主件流程, 2=辅料LOT卡, 3=变更履历与异常反馈单

    // 官方材料选型弹窗 & 临时手填材料弹窗状态
    property int pickerBomIndex: -1
    property string pickerTypeKey: ""
    property string pickerSearch: ""
    property int customMatBomIndex: -1

    function deepClone(obj) {
        return JSON.parse(JSON.stringify(obj))
    }

    function genUid(prefix) {
        return (prefix || "b") + "_" + Date.now() + "_" + Math.floor(Math.random() * 100000)
    }

    function dictList(key, fallback) {
        var dicts = (libraryData && libraryData.param_dicts) ? libraryData.param_dicts : null
        return (dicts && Array.isArray(dicts[key]) && dicts[key].length > 0) ? dicts[key] : fallback
    }

    function materialTypes() {
        return (libraryData && Array.isArray(libraryData.material_types)) ? libraryData.material_types : []
    }

    function findMaterialType(key) {
        var list = materialTypes()
        for (var i = 0; i < list.length; i++) {
            if (list[i].key === key)
                return list[i]
        }
        return null
    }

    function officialMaterialsForType(typeKey, keyword) {
        var list = (libraryData && Array.isArray(libraryData.official_materials)) ? libraryData.official_materials : []
        var kw = (keyword || "").trim().toLowerCase()
        var out = []
        for (var i = 0; i < list.length; i++) {
            var m = list[i]
            if (typeKey && m.material_type_key !== typeKey)
                continue
            if (kw && (m.name || "").toLowerCase().indexOf(kw) === -1)
                continue
            out.push(m)
        }
        return out
    }

    function emitDocWithAuxSync(nextDoc) {
        if (miApi) {
            var res = JSON.parse(miApi.syncAuxCards(JSON.stringify(nextDoc)))
            if (res.ok && res.data) {
                nextDoc.aux_cards = res.data
            }
        }
        docModified(nextDoc)
    }

    function updateHeaderField(field, value) {
        if (!doc) return
        var next = deepClone(doc)
        next.header[field] = value
        docModified(next)
    }

    function updateBomField(idx, field, value) {
        if (!doc || !Array.isArray(doc.bom_items) || idx < 0 || idx >= doc.bom_items.length) return
        var next = deepClone(doc)
        next.bom_items[idx][field] = value
        if (field === "display_name")
            emitDocWithAuxSync(next)
        else
            docModified(next)
    }

    function applyOfficialMaterial(idx, mat) {
        if (!doc || idx < 0 || idx >= doc.bom_items.length) return
        var next = deepClone(doc)
        next.bom_items[idx].material_name = mat.name || ""
        next.bom_items[idx].is_custom_material = false
        if (mat.default_spec && !next.bom_items[idx].spec_type)
            next.bom_items[idx].spec_type = mat.default_spec
        if (mat.default_thickness && !next.bom_items[idx].thickness)
            next.bom_items[idx].thickness = mat.default_thickness
        docModified(next)
    }

    function applyCustomMaterial(idx, customText) {
        if (!doc || idx < 0 || idx >= doc.bom_items.length) return
        var trimmed = (customText || "").trim()
        if (!trimmed) {
            toastRequested("临时材料型号不能为空")
            return
        }
        var next = deepClone(doc)
        next.bom_items[idx].material_name = trimmed
        next.bom_items[idx].is_custom_material = true
        docModified(next)
        toastRequested("已录入临时材料（仅当前 MI 生效，不写入官方字典）")
    }

    function addBomByTypeKey(typeKey) {
        if (!doc) return
        var t = findMaterialType(typeKey)
        if (!t) return
        var next = deepClone(doc)
        if (!Array.isArray(next.bom_items))
            next.bom_items = []
        var sameCount = 0
        var maxIdx = 0
        for (var i = 0; i < next.bom_items.length; i++) {
            if (next.bom_items[i].material_type_key === typeKey) {
                sameCount += 1
                if ((next.bom_items[i].instance_index || 1) > maxIdx)
                    maxIdx = next.bom_items[i].instance_index || 1
            }
        }
        if (!t.allow_multiple && sameCount >= 1) {
            toastRequested("「" + t.name + "」在物料定义中为单份类型，如需多份请在管理端开启允许复数")
            return
        }
        var nextInstance = sameCount === 0 ? 1 : (maxIdx + 1)
        // 如果从 1 份变成 2 份，帮第 1 份补上编号 1 以便区分
        if (sameCount === 1) {
            for (var j = 0; j < next.bom_items.length; j++) {
                if (next.bom_items[j].material_type_key === typeKey && next.bom_items[j].display_name === t.name) {
                    next.bom_items[j].display_name = t.name + "1"
                }
            }
        }
        var defaultMats = officialMaterialsForType(typeKey, "")
        var firstMat = defaultMats.length > 0 ? defaultMats[0] : null
        next.bom_items.push({
            uid: genUid("bom"),
            material_type_key: t.key,
            display_name: nextInstance > 1 ? (t.name + nextInstance) : t.name,
            material_name: firstMat ? (firstMat.name || "") : "",
            is_custom_material: false,
            spec_type: firstMat ? (firstMat.default_spec || "") : "",
            thickness: firstMat ? (firstMat.default_thickness || "") : "",
            panel_size: t.default_panel_size || "",
            unit_usage: t.default_unit_usage || "",
            remark: "",
            has_lot_card: !!t.has_lot_card,
            instance_index: nextInstance
        })
        emitDocWithAuxSync(next)
        toastRequested("已添加物料「" + (nextInstance > 1 ? (t.name + nextInstance) : t.name) + "」并同步辅料 LOT 卡")
    }

    function removeBomRow(idx) {
        if (!doc || !Array.isArray(doc.bom_items) || idx < 0 || idx >= doc.bom_items.length) return
        var next = deepClone(doc)
        var removed = next.bom_items.splice(idx, 1)[0]
        emitDocWithAuxSync(next)
        toastRequested("已移除物料「" + (removed.display_name || "") + "」并同步更新辅料 LOT 卡")
    }

    function openMaterialPicker(bomIdx, typeKey) {
        root.pickerBomIndex = bomIdx
        root.pickerTypeKey = typeKey
        root.pickerSearch = ""
        materialPickerSearch.text = ""
        materialPickerDialog.open()
        materialPickerSearch.forceActiveFocus()
    }

    function openCustomMaterialDialog(bomIdx) {
        if (!doc || bomIdx < 0 || bomIdx >= doc.bom_items.length) return
        root.customMatBomIndex = bomIdx
        customMatInput.text = doc.bom_items[bomIdx].material_name || ""
        customMaterialDialog.open()
        customMatInput.forceActiveFocus()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th.gapXl
        spacing: root.th.gapM

        /* ================= 顶部操作栏 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            AppButton {
                th: root.th
                implicitWidth: 86
                text: "← 列表"
                onClicked: root.requestBack()
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                RowLayout {
                    spacing: root.th.gapS
                    Text {
                        text: (root.doc && root.doc.header && root.doc.header.model_no) ? root.doc.header.model_no : "未命名 MI"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsSection
                        font.bold: true
                    }
                    Pill {
                        th: root.th
                        kind: "ok"
                        label: (root.doc && root.doc.header && root.doc.header.board_type) ? root.doc.header.board_type : "通用基础"
                    }
                    Pill {
                        th: root.th
                        kind: "info"
                        label: "版本 " + ((root.doc && root.doc.version) ? root.doc.version : "A0")
                    }
                    Pill {
                        th: root.th
                        visible: root.dirty
                        kind: "warn"
                        label: "有未保存修改"
                    }
                }
                Text {
                    text: "客户编码：" + ((root.doc && root.doc.header && root.doc.header.customer_code) ? root.doc.header.customer_code : "-") +
                          "    客户名称：" + ((root.doc && root.doc.header && root.doc.header.customer_name) ? root.doc.header.customer_name : "-")
                    color: root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                }
            }

            ThemeSwitch {
                id: editorThemeSwitch
                th: root.th
                checked: root.darkMode
                onToggled: root.toggleDarkMode(checked, editorThemeSwitch)
            }

            AppButton {
                th: root.th
                text: "保存存档"
                enabled: !!root.doc
                onClicked: root.requestSave(root.doc)
            }

            AppButton {
                th: root.th
                primary: true
                text: "导出 Excel (.xlsx)"
                enabled: !!root.doc
                onClicked: root.requestExport(root.doc)
            }
        }

        /* ================= 4 页签切换条 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            Repeater {
                model: [
                    { idx: 0, label: "1. 表头与 BOM（" + ((root.doc && root.doc.bom_items) ? root.doc.bom_items.length : 0) + "）" },
                    { idx: 1, label: "2. 主件流程（" + ((root.doc && root.doc.process_steps) ? root.doc.process_steps.length : 0) + " 序）" },
                    { idx: 2, label: "3. 辅料 LOT 卡（" + ((root.doc && root.doc.aux_cards) ? root.doc.aux_cards.length : 0) + " 张）" },
                    { idx: 3, label: "4. 变更履历与异常反馈单" }
                ]
                delegate: AppButton {
                    th: root.th
                    primary: root.activeTab === modelData.idx
                    text: modelData.label
                    onClicked: root.activeTab = modelData.idx
                }
            }
            Item { Layout.fillWidth: true }
        }

        /* ================= 4 页签内容容器 ================= */
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.activeTab

            /* ---------- 页签 1：表头与 BOM ---------- */
            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: width
                contentHeight: tab1Col.implicitHeight + root.th.gapL
                clip: true
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: tab1Col
                    width: parent.width - 10
                    spacing: root.th.gapL

                    /* 表头卡片 */
                    Card {
                        th: root.th
                        Layout.fillWidth: true
                        implicitHeight: headerCol.implicitHeight + root.th.gapL * 2

                        ColumnLayout {
                            id: headerCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                            spacing: root.th.gapM

                            Text {
                                text: "MI 流程卡表头信息（修改生产型号将实时联动所有工序与四张工作表）"
                                color: root.th.textPrimary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsBody
                                font.bold: true
                            }

                            GridLayout {
                                Layout.fillWidth: true
                                columns: 4
                                columnSpacing: root.th.gapM
                                rowSpacing: root.th.gapS

                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "生产型号 *"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.model_no || "") : ""
                                        onEditingFinished: if (root.doc && text !== (root.doc.header.model_no || "")) root.updateHeaderField("model_no", text.trim())
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "产品板类"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.board_type || "") : ""
                                        onEditingFinished: if (root.doc && text !== (root.doc.header.board_type || "")) root.updateHeaderField("board_type", text.trim())
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "客户编码"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.customer_code || "") : ""
                                        onEditingFinished: if (root.doc && text !== (root.doc.header.customer_code || "")) root.updateHeaderField("customer_code", text.trim())
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "客户名称"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.customer_name || "") : ""
                                        onEditingFinished: if (root.doc && text !== (root.doc.header.customer_name || "")) root.updateHeaderField("customer_name", text)
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "客户级别"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    MiComboBox {
                                        th: root.th
                                        Layout.fillWidth: true
                                        editable: true
                                        model: root.dictList("customer_levels", ["A类客户", "B类客户", "C类客户"])
                                        editText: root.doc ? (root.doc.header.customer_level || "") : ""
                                        onCommitted: if (root.doc && value !== (root.doc.header.customer_level || "")) root.updateHeaderField("customer_level", value)
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "样品 / 量产"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    MiComboBox {
                                        th: root.th
                                        Layout.fillWidth: true
                                        editable: true
                                        model: root.dictList("stages", ["样  品", "量  产"])
                                        editText: root.doc ? (root.doc.header.stage || "") : ""
                                        onCommitted: if (root.doc && value !== (root.doc.header.stage || "")) root.updateHeaderField("stage", value)
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "首批 / 返单"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    MiComboBox {
                                        th: root.th
                                        Layout.fillWidth: true
                                        editable: true
                                        model: root.dictList("batch_types", ["首批", "返单"])
                                        editText: root.doc ? (root.doc.header.batch_type || "") : ""
                                        onCommitted: if (root.doc && value !== (root.doc.header.batch_type || "")) root.updateHeaderField("batch_type", value)
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "环保标识"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.rohs_hf || "") : ""
                                        onEditingFinished: root.updateHeaderField("rohs_hf", text)
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "批号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.lot_no || "") : ""; onEditingFinished: root.updateHeaderField("lot_no", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "卡号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.card_no || "") : ""; onEditingFinished: root.updateHeaderField("card_no", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "订单数量 / 下料数量"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    RowLayout {
                                        spacing: 4
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "订单"; text: root.doc ? (root.doc.header.order_qty || "") : ""; onEditingFinished: root.updateHeaderField("order_qty", text) }
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "下料"; text: root.doc ? (root.doc.header.cut_qty || "") : ""; onEditingFinished: root.updateHeaderField("cut_qty", text) }
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "交货数量 / 交货日期"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    RowLayout {
                                        spacing: 4
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "交货量"; text: root.doc ? (root.doc.header.delivery_qty || "") : ""; onEditingFinished: root.updateHeaderField("delivery_qty", text) }
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "日期"; text: root.doc ? (root.doc.header.delivery_date || "") : ""; onEditingFinished: root.updateHeaderField("delivery_date", text) }
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "编制 / 日期"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    RowLayout {
                                        spacing: 4
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "编制"; text: root.doc ? (root.doc.header.author || "") : ""; onEditingFinished: root.updateHeaderField("author", text) }
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "日期"; text: root.doc ? (root.doc.header.author_date || "") : ""; onEditingFinished: root.updateHeaderField("author_date", text) }
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "审核"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.reviewer || "") : ""; onEditingFinished: root.updateHeaderField("reviewer", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "核准"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.approver || "") : ""; onEditingFinished: root.updateHeaderField("approver", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "文件编号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.doc_code || "XYTD-QW-BD-68") : "XYTD-QW-BD-68"; onEditingFinished: root.updateHeaderField("doc_code", text) }
                                }
                            }
                        }
                    }

                    /* 原物料清单（BOM）卡片 */
                    Card {
                        th: root.th
                        Layout.fillWidth: true
                        implicitHeight: bomCol.implicitHeight + root.th.gapL * 2

                        ColumnLayout {
                            id: bomCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                            spacing: root.th.gapM

                            RowLayout {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text {
                                        text: "原物料清单（BOM）"
                                        color: root.th.textPrimary
                                        font.family: root.th.fontFamily
                                        font.pixelSize: root.th.fsSection
                                        font.bold: true
                                    }
                                    Text {
                                        text: "默认从官方字典选型；若遇库外新材料，点击行内「临时手填」专门入口录入（仅本次 MI 生效，不修改官方字典）"
                                        color: root.th.textTertiary
                                        font.family: root.th.fontFamily
                                        font.pixelSize: root.th.fsCaption
                                    }
                                }
                                AppButton {
                                    th: root.th
                                    primary: true
                                    implicitWidth: 112
                                    implicitHeight: 32
                                    text: "+ 添加物料"
                                    onClicked: addBomDialog.open()
                                }
                            }

                            Repeater {
                                model: (root.doc && Array.isArray(root.doc.bom_items)) ? root.doc.bom_items : []
                                delegate: Rectangle {
                                    property int bIdx: index
                                    property var matType: root.findMaterialType(modelData.material_type_key)
                                    Layout.fillWidth: true
                                    implicitHeight: bomRowCol.implicitHeight + root.th.gapM * 2
                                    radius: root.th.radiusControl
                                    color: root.th.surfaceSubtle
                                    border.width: 1
                                    border.color: modelData.is_custom_material ? root.th.warnFg : root.th.border

                                    ColumnLayout {
                                        id: bomRowCol
                                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                                        spacing: root.th.gapS

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: root.th.gapS

                                            InputField {
                                                Layout.preferredWidth: 150
                                                implicitHeight: 34
                                                th: root.th
                                                text: modelData.display_name || ""
                                                placeholderText: "物料显示名"
                                                onEditingFinished: if (text !== (modelData.display_name || "")) root.updateBomField(bIdx, "display_name", text)
                                            }

                                            /* 官方材料只读展示框（点即选型，用户不可直接改库） */
                                            Rectangle {
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: 34
                                                radius: root.th.radiusControl
                                                color: root.th.surface
                                                border.width: 1
                                                border.color: matBoxHover.containsMouse ? root.th.brand : root.th.borderStrong
                                                MouseArea {
                                                    id: matBoxHover
                                                    anchors.fill: parent
                                                    hoverEnabled: true
                                                    cursorShape: Qt.PointingHandCursor
                                                    onClicked: root.openMaterialPicker(bIdx, modelData.material_type_key)
                                                }
                                                RowLayout {
                                                    anchors { fill: parent; leftMargin: 10; rightMargin: 8 }
                                                    spacing: 6
                                                    Pill {
                                                        visible: !!modelData.is_custom_material
                                                        th: root.th
                                                        kind: "warn"
                                                        label: "临时"
                                                    }
                                                    Text {
                                                        Layout.fillWidth: true
                                                        text: modelData.material_name || "点击从官方库选择材料型号..."
                                                        color: modelData.material_name ? root.th.textPrimary : root.th.textTertiary
                                                        font.family: root.th.fontFamily
                                                        font.pixelSize: root.th.fsBodySmall
                                                        elide: Text.ElideRight
                                                    }
                                                    Text {
                                                        text: "▾ 选型"
                                                        color: root.th.brand
                                                        font.family: root.th.fontFamily
                                                        font.pixelSize: root.th.fsCaption
                                                        font.bold: true
                                                    }
                                                }
                                            }

                                            /* 专门的临时手填入口 */
                                            AppButton {
                                                th: root.th
                                                implicitWidth: 82
                                                implicitHeight: 34
                                                text: "临时手填"
                                                onClicked: root.openCustomMaterialDialog(bIdx)
                                            }

                                            /* 同类增份按钮（复数辅料专属） */
                                            AppButton {
                                                visible: !!(matType && matType.allow_multiple)
                                                th: root.th
                                                implicitWidth: 74
                                                implicitHeight: 34
                                                text: "+ 增份"
                                                onClicked: root.addBomByTypeKey(modelData.material_type_key)
                                            }

                                            AppButton {
                                                th: root.th
                                                implicitWidth: 50
                                                implicitHeight: 34
                                                text: "删"
                                                onClicked: root.removeBomRow(bIdx)
                                            }
                                        }

                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: root.th.gapS

                                            InputField {
                                                Layout.preferredWidth: 110; implicitHeight: 30; th: root.th
                                                text: modelData.spec_type || ""; placeholderText: "规格(卷料等)"
                                                onEditingFinished: if (text !== (modelData.spec_type || "")) root.updateBomField(bIdx, "spec_type", text)
                                            }
                                            InputField {
                                                Layout.preferredWidth: 100; implicitHeight: 30; th: root.th
                                                text: modelData.thickness || ""; placeholderText: "厚度/型号"
                                                onEditingFinished: if (text !== (modelData.thickness || "")) root.updateBomField(bIdx, "thickness", text)
                                            }
                                            InputField {
                                                Layout.preferredWidth: 180; implicitHeight: 30; th: root.th
                                                text: modelData.panel_size || ""; placeholderText: "生产板/开料尺寸"
                                                onEditingFinished: if (text !== (modelData.panel_size || "")) root.updateBomField(bIdx, "panel_size", text)
                                            }
                                            InputField {
                                                Layout.preferredWidth: 180; implicitHeight: 30; th: root.th
                                                text: modelData.unit_usage || ""; placeholderText: "单元数/PNL 或条数"
                                                onEditingFinished: if (text !== (modelData.unit_usage || "")) root.updateBomField(bIdx, "unit_usage", text)
                                            }
                                            InputField {
                                                Layout.fillWidth: true; implicitHeight: 30; th: root.th
                                                text: modelData.remark || ""; placeholderText: "备注"
                                                onEditingFinished: if (text !== (modelData.remark || "")) root.updateBomField(bIdx, "remark", text)
                                            }
                                            Pill {
                                                visible: !!modelData.has_lot_card
                                                th: root.th
                                                kind: "info"
                                                label: "同步LOT卡"
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            /* ---------- 页签 2：主件流程拖拽 ---------- */
            MiProcessTab {
                Layout.fillWidth: true
                Layout.fillHeight: true
                th: root.th
                miApi: root.miApi
                hostWidth: root.hostWidth
                libraryData: root.libraryData
                modelNo: root.doc ? (root.doc.header.model_no || "") : ""
                steps: (root.doc && Array.isArray(root.doc.process_steps)) ? root.doc.process_steps : []
                onStepsChangedRequested: {
                    if (!root.doc) return
                    var next = root.deepClone(root.doc)
                    next.process_steps = nextSteps
                    root.docModified(next)
                }
                onToastRequested: root.toastRequested(message)
            }

            /* ---------- 页签 3：辅料 LOT 卡 ---------- */
            MiAuxTab {
                Layout.fillWidth: true
                Layout.fillHeight: true
                th: root.th
                libraryData: root.libraryData
                header: root.doc ? root.doc.header : ({})
                bomItems: (root.doc && Array.isArray(root.doc.bom_items)) ? root.doc.bom_items : []
                auxCards: (root.doc && Array.isArray(root.doc.aux_cards)) ? root.doc.aux_cards : []
                onAuxCardsChangedRequested: {
                    if (!root.doc) return
                    var next = root.deepClone(root.doc)
                    next.aux_cards = nextCards
                    root.docModified(next)
                }
            }

            /* ---------- 页签 4：变更履历与异常反馈单 ---------- */
            MiHistoryFeedbackTab {
                Layout.fillWidth: true
                Layout.fillHeight: true
                th: root.th
                modelNo: root.doc ? (root.doc.header.model_no || "") : ""
                revisions: (root.doc && Array.isArray(root.doc.revisions)) ? root.doc.revisions : []
                feedback: (root.doc && root.doc.feedback) ? root.doc.feedback : ({})
                onRevisionsChangedRequested: {
                    if (!root.doc) return
                    var next = root.deepClone(root.doc)
                    next.revisions = nextRevisions
                    if (nextRevisions.length > 0 && nextRevisions[nextRevisions.length - 1].version)
                        next.version = nextRevisions[nextRevisions.length - 1].version
                    root.docModified(next)
                }
                onFeedbackChangedRequested: {
                    if (!root.doc) return
                    var next = root.deepClone(root.doc)
                    next.feedback = nextFeedback
                    root.docModified(next)
                }
            }
        }
    }

    /* ---- 官方材料字典搜索选型弹窗 ---- */
    ModalDialog {
        id: materialPickerDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 640
        height: 520
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: "从官方字典选择材料型号"
                    color: root.th.textPrimary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsSection
                    font.bold: true
                }
                AppButton { th: root.th; implicitWidth: 64; implicitHeight: 30; text: "关闭"; onClicked: materialPickerDialog.close() }
            }
            InputField {
                id: materialPickerSearch
                Layout.fillWidth: true
                th: root.th
                placeholderText: "输入关键词筛选材料型号（品牌、厚度、规格）..."
                onTextChanged: root.pickerSearch = text
            }
            ListView {
                id: pickerListView
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                model: root.officialMaterialsForType(root.pickerTypeKey, root.pickerSearch)
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                delegate: Rectangle {
                    width: pickerListView.width - 8
                    implicitHeight: 40
                    radius: 8
                    color: pickArea.containsMouse ? root.th.brandSoft : root.th.surfaceSubtle
                    border.width: 1
                    border.color: pickArea.containsMouse ? root.th.brand : root.th.border
                    MouseArea {
                        id: pickArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            root.applyOfficialMaterial(root.pickerBomIndex, modelData)
                            materialPickerDialog.close()
                        }
                    }
                    Text {
                        anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                        verticalAlignment: Text.AlignVCenter
                        text: modelData.name || ""
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                        elide: Text.ElideRight
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: root.th.border }
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: "官方库里找不到这种特殊材料？"
                    color: root.th.textSecondary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                }
                AppButton {
                    th: root.th
                    primary: true
                    text: "+ 临时手填材料（仅当前 MI 生效）"
                    onClicked: {
                        var idx = root.pickerBomIndex
                        materialPickerDialog.close()
                        root.openCustomMaterialDialog(idx)
                    }
                }
            }
        }
    }

    /* ---- 临时手填材料专门入口弹窗 ---- */
    ModalDialog {
        id: customMaterialDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 500
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "临时手动填写材料型号"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "该入口用于打样或特殊物料的临时录入：仅对当前 MI 单据有效，行内会显示「临时」徽标，绝不会修改管理端官方材料字典。"
                color: root.th.warnFg
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                wrapMode: Text.WordWrap
            }
            InputField {
                id: customMatInput
                Layout.fillWidth: true
                th: root.th
                placeholderText: "请输入完整的临时材料型号与规格"
                onAccepted: customMatConfirmBtn.clicked()
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: customMaterialDialog.close() }
                AppButton {
                    id: customMatConfirmBtn
                    th: root.th
                    primary: true
                    text: "确认使用临时材料"
                    onClicked: {
                        root.applyCustomMaterial(root.customMatBomIndex, customMatInput.text)
                        customMaterialDialog.close()
                    }
                }
            }
        }
    }

    /* ---- 添加 BOM 物料类型弹窗 ---- */
    ModalDialog {
        id: addBomDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 560
        height: 460
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "添加物料到 BOM（同步生成辅料 LOT 卡）"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
                AppButton { th: root.th; implicitWidth: 64; implicitHeight: 30; text: "关闭"; onClicked: addBomDialog.close() }
            }
            Flickable {
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: width
                contentHeight: addBomGrid.implicitHeight
                clip: true
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                GridLayout {
                    id: addBomGrid
                    width: parent.width - 8
                    columns: 2
                    columnSpacing: root.th.gapS
                    rowSpacing: root.th.gapS
                    Repeater {
                        model: root.materialTypes()
                        delegate: AppButton {
                            th: root.th
                            Layout.fillWidth: true
                            implicitHeight: 40
                            text: modelData.name + (modelData.has_lot_card ? "（含LOT卡）" : "")
                            onClicked: {
                                root.addBomByTypeKey(modelData.key)
                                addBomDialog.close()
                            }
                        }
                    }
                }
            }
        }
    }
}
