import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 管理端规则配置面板（全中文通俗版）：
   0 = 选材料自动加工序（物料→工艺绑定）
   1 = 产品默认流程（产品板类主框架）
   2 = 客户特殊要求与效果预览（客户规则与试算） */
Item {
    id: root
    property QtObject th
    property var miApi
    property var libraryData: ({})
    property int mode: 0

    signal toastRequested(string message)

    // 固定中英映射表：界面只给老师傅看大白话中文，保存时自动转为后端字段值
    readonly property var positionOptions: [
        { key: "after", label: "放在该工序后面" },
        { key: "before", label: "放在该工序前面" }
    ]
    readonly property var ruleActionOptions: [
        { key: "append_note", label: "在工序加提醒文字" },
        { key: "override_param", label: "改写工序默认说明" },
        { key: "insert_module", label: "在这里多插一道工序" }
    ]
    readonly property var targetFieldOptions: [
        { key: "remark", label: "备注栏" },
        { key: "description", label: "工艺说明栏" },
        { key: "extra_param", label: "规格参数栏" }
    ]

    property string selectedBoardType: ""
    property var editingFramework: null

    property string selectedCustomerCode: ""
    property var editingCustomer: null

    property var previewSteps: []
    property var previewLog: []
    property bool previewFallback: false

    function deepClone(obj) { return JSON.parse(JSON.stringify(obj)) }

    function callSave(raw) {
        var res = JSON.parse(raw)
        if (!res.ok) toastRequested(res.error || "保存失败")
        return res
    }

    function materialTypes() {
        return (libraryData && Array.isArray(libraryData.material_types)) ? libraryData.material_types : []
    }

    function officialModules() {
        var all = (libraryData && Array.isArray(libraryData.process_modules)) ? libraryData.process_modules : []
        var out = []
        for (var i = 0; i < all.length; i++) if (all[i].scope === "official") out.push(all[i])
        return out
    }

    function bindingsList() {
        return (libraryData && Array.isArray(libraryData.material_bindings)) ? libraryData.material_bindings : []
    }

    function frameworksList() {
        return (libraryData && Array.isArray(libraryData.board_frameworks)) ? libraryData.board_frameworks : []
    }

    function customerRulesList() {
        return (libraryData && Array.isArray(libraryData.customer_rules)) ? libraryData.customer_rules : []
    }

    /* 从所有标准工序模块中提取中文工序列表，彻底告别手填英文锚点 */
    function anchorOptions(includeEndOption) {
        var out = []
        if (includeEndOption)
            out.push({ key: "", label: "自动放到流程末尾（FQC之前）" })
        var seen = {}
        var mods = officialModules()
        for (var i = 0; i < mods.length; i++) {
            var m = mods[i]
            var steps = Array.isArray(m.steps) ? m.steps : []
            for (var j = 0; j < steps.length; j++) {
                var st = steps[j]
                var k = (st.anchor_key || "").trim()
                if (k && !seen[k]) {
                    seen[k] = true
                    var label = (st.name || m.name || k)
                    out.push({ key: k, label: label })
                }
            }
            var mk = (m.anchor_key || "").trim()
            if (mk && !seen[mk]) {
                seen[mk] = true
                out.push({ key: mk, label: m.name || mk })
            }
        }
        return out
    }

    function findIndexByKey(options, key) {
        for (var i = 0; i < options.length; i++) {
            if (options[i].key === key)
                return i
        }
        return 0
    }

    function findAnchorLabel(key) {
        if (!key)
            return "流程末尾（FQC之前）"
        var opts = anchorOptions(false)
        for (var i = 0; i < opts.length; i++) {
            if (opts[i].key === key)
                return opts[i].label
        }
        return key
    }

    function findModuleName(modId) {
        var list = officialModules()
        for (var i = 0; i < list.length; i++) if (list[i].id === modId) return list[i].name
        return "未知工序"
    }

    function findMatTypeName(key) {
        var list = materialTypes()
        for (var i = 0; i < list.length; i++) if (list[i].key === key) return list[i].name
        return key || "-"
    }

    function boardTypeNamesForPreview() {
        var out = []
        var fws = frameworksList()
        for (var i = 0; i < fws.length; i++) {
            if (out.indexOf(fws[i].board_type) === -1)
                out.push(fws[i].board_type)
        }
        var dicts = (libraryData && libraryData.param_dicts) ? libraryData.param_dicts : null
        var bt = dicts && Array.isArray(dicts.board_types) ? dicts.board_types : []
        for (var j = 0; j < bt.length; j++) {
            if (out.indexOf(bt[j]) === -1)
                out.push(bt[j])
        }
        return out.length > 0 ? out : ["双面板", "单面板", "通用基础"]
    }

    function selectFramework(fw) {
        root.selectedBoardType = fw ? fw.board_type : ""
        root.editingFramework = fw ? deepClone(fw) : null
    }

    function selectCustomer(cr) {
        root.selectedCustomerCode = cr ? cr.customer_code : ""
        root.editingCustomer = cr ? deepClone(cr) : null
    }

    function runPreview() {
        if (!miApi) return
        var bt = previewBoardCombo.currentDisplayValue() || "通用基础"
        var cc = previewCustField.text.trim()
        var counts = {}
        if (previewPiCheck.checked) counts["pi_stiffener"] = 1
        if (previewEmiCheck.checked) counts["emi_film"] = 2
        if (previewSteelCheck.checked) counts["steel_stiffener"] = 1
        if (previewTapeCheck.checked) counts["double_tape"] = 1
        var res = callSave(miApi.previewSynthesis(bt, JSON.stringify(counts), cc))
        if (res.ok && res.data) {
            root.previewSteps = res.data.process_steps || []
            root.previewLog = res.data.applied_rules || []
            root.previewFallback = !!res.data.used_fallback
        }
    }

    onLibraryDataChanged: {
        var fws = frameworksList()
        if (fws.length > 0 && (!editingFramework || !selectedBoardType)) {
            selectFramework(fws[0])
        } else if (selectedBoardType) {
            for (var i = 0; i < fws.length; i++) {
                if (fws[i].board_type === selectedBoardType) { selectFramework(fws[i]); break }
            }
        }
        var crs = customerRulesList()
        if (crs.length > 0 && (!editingCustomer || !selectedCustomerCode)) {
            selectCustomer(crs[0])
        } else if (selectedCustomerCode) {
            for (var j = 0; j < crs.length; j++) {
                if (crs[j].customer_code === selectedCustomerCode) { selectCustomer(crs[j]); break }
            }
        }
    }

    StackLayout {
        anchors.fill: parent
        currentIndex: root.mode

        /* ==================== 0: 选材料自动加工序 ==================== */
        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.fillHeight: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.th.gapL
                spacing: root.th.gapM

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        text: "选材料自动加工序"
                        color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
                    }
                    Text {
                        text: "配置新建 MI 勾选某种辅料后，系统自动往主流程里加入哪套工序（同一辅料选多份时只自动加一次，避免重复）"
                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                    }
                }

                /* 新增自动加入规则（全中文下拉，无需手填代码） */
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: bindAddGrid.implicitHeight + root.th.gapM * 2
                    radius: root.th.radiusControl
                    color: root.th.surfaceSubtle
                    border.width: 1
                    border.color: root.th.border

                    GridLayout {
                        id: bindAddGrid
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                        columns: 5
                        columnSpacing: root.th.gapS
                        rowSpacing: 4

                        Text { text: "1. 当勾选哪种材料"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        Text { text: "2. 自动加入哪套工序"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        Text { text: "3. 参考哪道工序"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        Text { text: "4. 放前还是放后"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        Text { text: ""; font.pixelSize: root.th.fsCaption }

                        MiComboBox {
                            id: bindTypeCombo
                            th: root.th
                            Layout.preferredWidth: 150
                            model: root.materialTypes()
                            textRole: "name"
                        }
                        MiComboBox {
                            id: bindModCombo
                            th: root.th
                            Layout.fillWidth: true
                            model: root.officialModules()
                            textRole: "name"
                        }
                        MiComboBox {
                            id: bindAnchorCombo
                            th: root.th
                            Layout.preferredWidth: 200
                            model: root.anchorOptions(true)
                            textRole: "label"
                        }
                        MiComboBox {
                            id: bindPosCombo
                            th: root.th
                            Layout.preferredWidth: 144
                            model: root.positionOptions
                            textRole: "label"
                        }
                        AppButton {
                            th: root.th; primary: true; implicitWidth: 108; implicitHeight: 36; text: "+ 添加规则"
                            onClicked: {
                                if (!root.miApi) return
                                var t = root.materialTypes()[bindTypeCombo.currentIndex]
                                var m = root.officialModules()[bindModCombo.currentIndex]
                                var aOpts = root.anchorOptions(true)
                                var a = aOpts[bindAnchorCombo.currentIndex]
                                var p = root.positionOptions[bindPosCombo.currentIndex]
                                if (!t || !m) return
                                var res = root.callSave(root.miApi.saveMaterialBinding(JSON.stringify({
                                    id: "",
                                    material_type_key: t.key,
                                    module_id: m.id,
                                    insert_position: p ? p.key : "after",
                                    anchor_key: a ? a.key : "",
                                    sort_order: (root.bindingsList().length + 1) * 10
                                })))
                                if (res.ok) root.toastRequested("已添加自动加工序规则")
                            }
                        }
                    }
                }

                ListView {
                    id: bindListView
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: root.th.gapS
                    model: root.bindingsList()
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    delegate: Rectangle {
                        width: bindListView.width - 8
                        implicitHeight: 50
                        radius: 8
                        color: root.th.surfaceSubtle
                        border.width: 1
                        border.color: root.th.border
                        RowLayout {
                            anchors { fill: parent; leftMargin: 12; rightMargin: 10 }
                            spacing: root.th.gapM
                            Pill { th: root.th; kind: "info"; label: "勾选：" + root.findMatTypeName(modelData.material_type_key) }
                            Text {
                                Layout.fillWidth: true
                                text: "自动加入「" + root.findModuleName(modelData.module_id) + "」    位置：" +
                                      (modelData.anchor_key
                                       ? ("放在「" + root.findAnchorLabel(modelData.anchor_key) + "」" + (modelData.insert_position === "before" ? "前面" : "后面"))
                                       : "自动放到流程末尾（FQC之前）")
                                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody
                                elide: Text.ElideRight
                            }
                            AppButton {
                                th: root.th; implicitWidth: 64; implicitHeight: 30; text: "删除"
                                onClicked: {
                                    if (!root.miApi) return
                                    var res = root.callSave(root.miApi.deleteMaterialBinding(modelData.id))
                                    if (res.ok) root.toastRequested("已删除规则")
                                }
                            }
                        }
                    }
                }
            }
        }

        /* ==================== 1: 产品默认流程 ==================== */
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: root.th.gapM

            /* 左侧产品板类列表 */
            Card {
                th: root.th
                Layout.preferredWidth: 250
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS
                    Text { text: "产品类型列表"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                    Text {
                        Layout.fillWidth: true
                        text: "新建 MI 时选哪种产品，就按对应顺序自动排工序"
                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro
                        wrapMode: Text.WordWrap
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 6
                        InputField { id: newBoardField; Layout.fillWidth: true; implicitHeight: 36; th: root.th; placeholderText: "输入新产品类型名" }
                        AppButton {
                            th: root.th; implicitWidth: 66; implicitHeight: 36; primary: true; text: "+ 新建"
                            onClicked: {
                                var bt = newBoardField.text.trim()
                                if (!bt || !root.miApi) {
                                    root.toastRequested("请先输入新的产品类型名称")
                                    return
                                }
                                var res = root.callSave(root.miApi.saveBoardFramework(JSON.stringify({
                                    board_type: bt, display_name: bt + "流程", is_default: false, module_ids: []
                                })))
                                if (res.ok) {
                                    newBoardField.text = ""
                                    root.selectedBoardType = bt
                                    root.toastRequested("已新建产品流程模板：" + bt)
                                }
                            }
                        }
                    }
                    ListView {
                        id: fwListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        model: root.frameworksList()
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            property bool active: root.selectedBoardType === modelData.board_type
                            width: fwListView.width - 4; implicitHeight: 44; radius: 8
                            color: active ? root.th.brandSoft : root.th.surfaceSubtle
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectFramework(modelData) }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                Text { Layout.fillWidth: true; text: modelData.board_type; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: active; elide: Text.ElideRight }
                                Pill { visible: !!modelData.is_default; th: root.th; kind: "ok"; label: "默认兜底" }
                            }
                        }
                    }
                }
            }

            /* 右侧编排默认工序顺序（彻底隐藏英文 ID） */
            Card {
                th: root.th
                Layout.fillWidth: true
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapL
                    spacing: root.th.gapM
                    visible: !!root.editingFramework

                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: "「" + (root.editingFramework ? root.editingFramework.board_type : "") + "」默认工艺顺序（共 " +
                                  (root.editingFramework && root.editingFramework.module_ids ? root.editingFramework.module_ids.length : 0) + " 步）"
                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
                        }
                        AppButton {
                            visible: root.editingFramework && !root.editingFramework.is_default
                            th: root.th; implicitWidth: 92; text: "删除此模板"
                            onClicked: {
                                if (!root.miApi || !root.editingFramework) return
                                var res = root.callSave(root.miApi.deleteBoardFramework(root.editingFramework.board_type))
                                if (res.ok) { root.selectedBoardType = ""; root.editingFramework = null; root.toastRequested("已删除该产品流程模板") }
                            }
                        }
                        AppButton {
                            th: root.th; primary: true; implicitWidth: 112; text: "保存这套流程"
                            onClicked: {
                                if (!root.miApi || !root.editingFramework) return
                                var res = root.callSave(root.miApi.saveBoardFramework(JSON.stringify(root.editingFramework)))
                                if (res.ok) root.toastRequested("已保存「" + root.editingFramework.board_type + "」默认流程")
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true; spacing: root.th.gapS
                        Text { text: "从标准工序中选用："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                        MiComboBox {
                            id: fwAddModCombo
                            th: root.th
                            Layout.fillWidth: true
                            model: root.officialModules()
                            textRole: "name"
                        }
                        AppButton {
                            th: root.th; primary: true; implicitWidth: 126; implicitHeight: 36; text: "+ 加到流程末尾"
                            onClicked: {
                                var m = root.officialModules()[fwAddModCombo.currentIndex]
                                if (!m || !root.editingFramework) return
                                var next = root.deepClone(root.editingFramework)
                                next.module_ids.push(m.id)
                                root.editingFramework = next
                            }
                        }
                    }

                    ListView {
                        id: fwModListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        model: root.editingFramework ? root.editingFramework.module_ids : []
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            property int mIdx: index
                            width: fwModListView.width - 8; implicitHeight: 44; radius: 8
                            color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                            RowLayout {
                                anchors { fill: parent; leftMargin: 14; rightMargin: 10 }
                                spacing: 8
                                Text { text: (mIdx + 1) + "."; color: root.th.brand; font.pixelSize: root.th.fsBody; font.bold: true; Layout.preferredWidth: 32 }
                                Text { Layout.fillWidth: true; text: root.findModuleName(modelData); color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; elide: Text.ElideRight }
                                AppButton {
                                    th: root.th; implicitWidth: 54; implicitHeight: 30; text: "上移"; enabled: mIdx > 0
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        var it = next.module_ids.splice(mIdx, 1)[0]
                                        next.module_ids.splice(mIdx - 1, 0, it)
                                        root.editingFramework = next
                                    }
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 54; implicitHeight: 30; text: "下移"; enabled: root.editingFramework && mIdx < root.editingFramework.module_ids.length - 1
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        var it = next.module_ids.splice(mIdx, 1)[0]
                                        next.module_ids.splice(mIdx + 1, 0, it)
                                        root.editingFramework = next
                                    }
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 54; implicitHeight: 30; text: "移除"
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        next.module_ids.splice(mIdx, 1)
                                        root.editingFramework = next
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        /* ==================== 2: 客户特殊要求 + 效果预览 ==================== */
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: root.th.gapM

            /* 左侧客户列表 */
            Card {
                th: root.th
                Layout.preferredWidth: 240
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS
                    Text { text: "客户特殊要求"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                    Text {
                        Layout.fillWidth: true
                        text: "输入客户编码新建后，在右侧点「+ 添加一条要求」即可"
                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro
                        wrapMode: Text.WordWrap
                    }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 6
                        InputField { id: newCustCodeField; Layout.fillWidth: true; implicitHeight: 36; th: root.th; placeholderText: "客户编码(如206)" }
                        AppButton {
                            th: root.th; implicitWidth: 62; implicitHeight: 36; primary: true; text: "+ 新建"
                            onClicked: {
                                var cc = newCustCodeField.text.trim()
                                if (!cc || !root.miApi) {
                                    root.toastRequested("请先输入客户编码")
                                    return
                                }
                                var res = root.callSave(root.miApi.saveCustomerRule(JSON.stringify({
                                    id: "", customer_code: cc, customer_label: cc + "客户", rules: []
                                })))
                                if (res.ok) {
                                    newCustCodeField.text = ""
                                    root.selectedCustomerCode = cc
                                    root.toastRequested("已新增客户：" + cc)
                                }
                            }
                        }
                    }
                    ListView {
                        id: custListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        model: root.customerRulesList()
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            property bool active: root.selectedCustomerCode === modelData.customer_code
                            width: custListView.width - 4; implicitHeight: 46; radius: 8
                            color: active ? root.th.brandSoft : root.th.surfaceSubtle
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectCustomer(modelData) }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                Text { Layout.fillWidth: true; text: modelData.customer_code + "  " + (modelData.customer_label || ""); color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: active; elide: Text.ElideRight }
                                Text { text: (modelData.rules ? modelData.rules.length : 0) + "条"; color: root.th.textTertiary; font.pixelSize: root.th.fsCaption }
                            }
                        }
                    }
                }
            }

            /* 右侧：通俗中文规则卡 + 效果试算 */
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: root.th.gapM

                Card {
                    th: root.th
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: root.th.gapM
                        spacing: root.th.gapM
                        visible: !!root.editingCustomer

                        RowLayout {
                            Layout.fillWidth: true; spacing: root.th.gapS
                            Text {
                                text: "客户「" + (root.editingCustomer ? root.editingCustomer.customer_code : "") + "」的特殊要求"
                                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true
                            }
                            InputField {
                                Layout.preferredWidth: 160; implicitHeight: 34; th: root.th
                                text: root.editingCustomer ? (root.editingCustomer.customer_label || "") : ""
                                placeholderText: "客户简称"
                                onEditingFinished: if (root.editingCustomer) { var n = root.deepClone(root.editingCustomer); n.customer_label = text; root.editingCustomer = n }
                            }
                            Item { Layout.fillWidth: true }
                            AppButton {
                                th: root.th; implicitWidth: 118; implicitHeight: 34; text: "+ 添加一条要求"
                                onClicked: {
                                    var n = root.deepClone(root.editingCustomer)
                                    var anchors = root.anchorOptions(false)
                                    var firstAnchor = anchors.length > 0 ? anchors[0].key : "enig"
                                    n.rules.push({ uid: "", action: "append_note", anchor_key: firstAnchor, position: "after", module_id: "", target_field: "remark", text_payload: "" })
                                    root.editingCustomer = n
                                }
                            }
                            AppButton {
                                th: root.th; implicitWidth: 84; implicitHeight: 34; text: "删除客户"
                                onClicked: {
                                    if (!root.miApi || !root.editingCustomer) return
                                    var res = root.callSave(root.miApi.deleteCustomerRule(root.editingCustomer.customer_code))
                                    if (res.ok) { root.selectedCustomerCode = ""; root.editingCustomer = null; root.toastRequested("已删除该客户特殊要求") }
                                }
                            }
                            AppButton {
                                th: root.th; primary: true; implicitWidth: 96; implicitHeight: 34; text: "保存修改"
                                onClicked: {
                                    if (!root.miApi || !root.editingCustomer) return
                                    var res = root.callSave(root.miApi.saveCustomerRule(JSON.stringify(root.editingCustomer)))
                                    if (res.ok) root.toastRequested("已保存客户「" + root.editingCustomer.customer_code + "」的特殊要求")
                                }
                            }
                        }

                        ListView {
                            id: ruleActionsList
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 8
                            model: root.editingCustomer ? root.editingCustomer.rules : []
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                property int rIdx: index
                                property var anchorList: root.anchorOptions(false)
                                width: ruleActionsList.width - 8
                                implicitHeight: ruleCardCol.implicitHeight + 20
                                radius: 10
                                color: root.th.surfaceSubtle
                                border.width: 1
                                border.color: root.th.border

                                ColumnLayout {
                                    id: ruleCardCol
                                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
                                    spacing: 8

                                    /* 第 1 行：针对哪道工序 + 要做什么 + 删除 */
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8

                                        Text { text: "针对工序："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                        MiComboBox {
                                            th: root.th
                                            Layout.preferredWidth: 168
                                            model: anchorList
                                            textRole: "label"
                                            currentIndex: root.findIndexByKey(anchorList, modelData.anchor_key)
                                            onActivated: {
                                                if (anchorList[currentIndex]) {
                                                    var n = root.deepClone(root.editingCustomer)
                                                    n.rules[rIdx].anchor_key = anchorList[currentIndex].key
                                                    root.editingCustomer = n
                                                }
                                            }
                                        }

                                        Text { text: "执行操作："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                        MiComboBox {
                                            th: root.th
                                            Layout.preferredWidth: 186
                                            model: root.ruleActionOptions
                                            textRole: "label"
                                            currentIndex: root.findIndexByKey(root.ruleActionOptions, modelData.action)
                                            onActivated: {
                                                var act = root.ruleActionOptions[currentIndex]
                                                if (!act) return
                                                var n = root.deepClone(root.editingCustomer)
                                                n.rules[rIdx].action = act.key
                                                if (act.key === "insert_module" && !n.rules[rIdx].module_id && root.officialModules().length > 0)
                                                    n.rules[rIdx].module_id = root.officialModules()[0].id
                                                root.editingCustomer = n
                                            }
                                        }

                                        Item { Layout.fillWidth: true }
                                        AppButton {
                                            th: root.th; implicitWidth: 68; implicitHeight: 32; text: "删这条"
                                            onClicked: { var n = root.deepClone(root.editingCustomer); n.rules.splice(rIdx, 1); root.editingCustomer = n }
                                        }
                                    }

                                    /* 第 2 行：根据所选动作显示直白的中文配置 */
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 8

                                        Text {
                                            visible: modelData.action === "insert_module"
                                            text: "插入位置："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                                        }
                                        MiComboBox {
                                            th: root.th
                                            visible: modelData.action === "insert_module"
                                            Layout.preferredWidth: 156
                                            model: root.positionOptions
                                            textRole: "label"
                                            currentIndex: root.findIndexByKey(root.positionOptions, modelData.position || "after")
                                            onActivated: {
                                                var pos = root.positionOptions[currentIndex]
                                                if (pos) {
                                                    var n = root.deepClone(root.editingCustomer)
                                                    n.rules[rIdx].position = pos.key
                                                    root.editingCustomer = n
                                                }
                                            }
                                        }
                                        Text {
                                            visible: modelData.action === "insert_module"
                                            text: "插入工序："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                                        }
                                        MiComboBox {
                                            th: root.th
                                            visible: modelData.action === "insert_module"
                                            Layout.fillWidth: true
                                            model: root.officialModules()
                                            textRole: "name"
                                            currentIndex: {
                                                var ms = root.officialModules()
                                                for (var i = 0; i < ms.length; i++) if (ms[i].id === modelData.module_id) return i
                                                return 0
                                            }
                                            onActivated: {
                                                var ms = root.officialModules()
                                                if (ms[currentIndex]) {
                                                    var n = root.deepClone(root.editingCustomer)
                                                    n.rules[rIdx].module_id = ms[currentIndex].id
                                                    root.editingCustomer = n
                                                }
                                            }
                                        }

                                        Text {
                                            visible: modelData.action !== "insert_module"
                                            text: "写入位置："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                                        }
                                        MiComboBox {
                                            th: root.th
                                            visible: modelData.action !== "insert_module"
                                            Layout.preferredWidth: 132
                                            model: root.targetFieldOptions
                                            textRole: "label"
                                            currentIndex: root.findIndexByKey(root.targetFieldOptions, modelData.target_field || "remark")
                                            onActivated: {
                                                var tf = root.targetFieldOptions[currentIndex]
                                                if (tf) {
                                                    var n = root.deepClone(root.editingCustomer)
                                                    n.rules[rIdx].target_field = tf.key
                                                    root.editingCustomer = n
                                                }
                                            }
                                        }
                                        Text {
                                            visible: modelData.action !== "insert_module"
                                            text: "内容："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                                        }
                                        InputField {
                                            visible: modelData.action !== "insert_module"
                                            Layout.fillWidth: true; implicitHeight: 36; th: root.th
                                            text: modelData.text_payload || ""; placeholderText: "填写要提醒或替换的文字（如：206客户发鼎盛）"
                                            onEditingFinished: { var n = root.deepClone(root.editingCustomer); n.rules[rIdx].text_payload = text; root.editingCustomer = n }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                /* 效果试算预览卡片 */
                Card {
                    th: root.th
                    Layout.fillWidth: true
                    Layout.preferredHeight: 205
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: root.th.gapM
                        spacing: root.th.gapS

                        RowLayout {
                            Layout.fillWidth: true; spacing: root.th.gapS
                            Text { text: "生成效果检查"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                            MiComboBox {
                                id: previewBoardCombo; th: root.th; Layout.preferredWidth: 132; implicitHeight: 32
                                model: root.boardTypeNamesForPreview()
                            }
                            InputField { id: previewCustField; Layout.preferredWidth: 100; implicitHeight: 32; th: root.th; text: root.selectedCustomerCode; placeholderText: "客户编码" }
                            ToggleField { id: previewPiCheck; th: root.th; valueText: "带PI"; checked: true }
                            ToggleField { id: previewEmiCheck; th: root.th; valueText: "电磁膜×2"; checked: true }
                            ToggleField { id: previewSteelCheck; th: root.th; valueText: "钢片"; checked: false }
                            ToggleField { id: previewTapeCheck; th: root.th; valueText: "双面胶"; checked: false }
                            Item { Layout.fillWidth: true }
                            AppButton { th: root.th; primary: true; implicitWidth: 104; implicitHeight: 32; text: "查看效果"; onClicked: root.runPreview() }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: (root.previewFallback ? "【未找到专属模板，已自动使用通用基础流程】 " : "") +
                                  (root.previewLog.length > 0 ? ("已自动生效：" + root.previewLog.join("；")) : "选好左侧条件后点「查看效果」，可立刻预览生成的完整工序顺序")
                            color: root.previewFallback ? root.th.warnFg : root.th.infoFg
                            font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                            elide: Text.ElideRight
                        }

                        Flickable {
                            Layout.fillWidth: true; Layout.fillHeight: true
                            contentWidth: width; contentHeight: previewText.implicitHeight
                            clip: true
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            Text {
                                id: previewText
                                width: parent.width
                                wrapMode: Text.WordWrap
                                color: root.th.textSecondary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsBodySmall
                                text: {
                                    var lines = []
                                    for (var i = 0; i < root.previewSteps.length; i++) {
                                        var s = root.previewSteps[i]
                                        var mark = s.is_customer_highlight ? " ★" : ""
                                        lines.push(s.seq_no + ". " + s.name + (s.remark ? (" [" + s.remark + "]") : "") + mark)
                                    }
                                    return lines.join("   →   ")
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
