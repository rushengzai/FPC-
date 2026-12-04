import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 管理端规则配置面板：0=物料→工艺绑定, 1=产品板类主框架, 2=客户编号规则与试算预览 */
Item {
    id: root
    property QtObject th
    property var miApi
    property var libraryData: ({})
    property int mode: 0 // 0=bindings, 1=frameworks, 2=customers

    signal toastRequested(string message)

    // 板类框架编辑态
    property string selectedBoardType: ""
    property var editingFramework: null

    // 客户规则编辑态
    property string selectedCustomerCode: ""
    property var editingCustomer: null

    // 试算预览结果
    property var previewSteps: []
    property var previewLog: []
    property bool previewFallback: false

    function deepClone(obj) { return JSON.parse(JSON.stringify(obj)) }

    function callSave(raw) {
        var res = JSON.parse(raw)
        if (!res.ok) toastRequested(res.error || "保存失败")
        return res
    }

    function materialTypes() { return (libraryData && Array.isArray(libraryData.material_types)) ? libraryData.material_types : [] }
    function officialModules() {
        var all = (libraryData && Array.isArray(libraryData.process_modules)) ? libraryData.process_modules : []
        var out = []
        for (var i = 0; i < all.length; i++) if (all[i].scope === "official") out.push(all[i])
        return out
    }
    function bindingsList() { return (libraryData && Array.isArray(libraryData.material_bindings)) ? libraryData.material_bindings : [] }
    function frameworksList() { return (libraryData && Array.isArray(libraryData.board_frameworks)) ? libraryData.board_frameworks : [] }
    function customerRulesList() { return (libraryData && Array.isArray(libraryData.customer_rules)) ? libraryData.customer_rules : [] }

    function findModuleName(modId) {
        var list = officialModules()
        for (var i = 0; i < list.length; i++) if (list[i].id === modId) return list[i].name
        return modId || "-"
    }

    function findMatTypeName(key) {
        var list = materialTypes()
        for (var i = 0; i < list.length; i++) if (list[i].key === key) return list[i].name
        return key || "-"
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
        var bt = previewBoardCombo.currentText || "通用基础"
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

        /* ==================== 0: 物料 → 工艺绑定 ==================== */
        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.fillHeight: true

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.th.gapL
                spacing: root.th.gapM

                Text {
                    text: "物料 → 工艺模块绑定（勾选对应辅料时，自动按锚点注入该工艺模块；同类多份默认去重注 1 次）"
                    color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true
                }

                /* 新增绑定条 */
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 56
                    radius: root.th.radiusControl
                    color: root.th.surfaceSubtle
                    border.width: 1
                    border.color: root.th.border
                    RowLayout {
                        anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                        spacing: root.th.gapS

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
                            id: bindPosCombo
                            th: root.th
                            Layout.preferredWidth: 88
                            model: ["after", "before"]
                        }
                        InputField {
                            id: bindAnchorField
                            Layout.preferredWidth: 140; implicitHeight: 34; th: root.th
                            placeholderText: "锚点Key(可空)"
                        }
                        AppButton {
                            th: root.th; primary: true; implicitWidth: 96; implicitHeight: 34; text: "+ 添加绑定"
                            onClicked: {
                                if (!root.miApi) return
                                var t = root.materialTypes()[bindTypeCombo.currentIndex]
                                var m = root.officialModules()[bindModCombo.currentIndex]
                                if (!t || !m) return
                                var res = root.callSave(root.miApi.saveMaterialBinding(JSON.stringify({
                                    id: "",
                                    material_type_key: t.key,
                                    module_id: m.id,
                                    insert_position: bindPosCombo.currentText || "after",
                                    anchor_key: bindAnchorField.text.trim(),
                                    sort_order: (root.bindingsList().length + 1) * 10
                                })))
                                if (res.ok) {
                                    bindAnchorField.text = ""
                                    root.toastRequested("已新增物料工艺绑定")
                                }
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
                        implicitHeight: 46
                        radius: 8
                        color: root.th.surfaceSubtle
                        border.width: 1
                        border.color: root.th.border
                        RowLayout {
                            anchors { fill: parent; leftMargin: 12; rightMargin: 10 }
                            spacing: root.th.gapM
                            Pill { th: root.th; kind: "info"; label: root.findMatTypeName(modelData.material_type_key) }
                            Text {
                                Layout.fillWidth: true
                                text: "注入模块：「" + root.findModuleName(modelData.module_id) + "」    位置：" +
                                      (modelData.anchor_key ? ((modelData.insert_position === "before" ? "在 [" : "在 [") + modelData.anchor_key + (modelData.insert_position === "before" ? "] 之前" : "] 之后")) : "追加至 FQC 之前 / 末尾")
                                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                                elide: Text.ElideRight
                            }
                            AppButton {
                                th: root.th; implicitWidth: 56; implicitHeight: 28; text: "删除"
                                onClicked: {
                                    if (!root.miApi) return
                                    var res = root.callSave(root.miApi.deleteMaterialBinding(modelData.id))
                                    if (res.ok) root.toastRequested("已删除绑定")
                                }
                            }
                        }
                    }
                }
            }
        }

        /* ==================== 1: 产品板类主框架 ==================== */
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: root.th.gapM

            /* 左侧板类列表 */
            Card {
                th: root.th
                Layout.preferredWidth: 240
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS
                    Text { text: "产品板类框架"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 4
                        InputField { id: newBoardField; Layout.fillWidth: true; implicitHeight: 32; th: root.th; placeholderText: "新版类名称" }
                        AppButton {
                            th: root.th; implicitWidth: 54; implicitHeight: 32; primary: true; text: "+建"
                            onClicked: {
                                var bt = newBoardField.text.trim()
                                if (!bt || !root.miApi) return
                                var res = root.callSave(root.miApi.saveBoardFramework(JSON.stringify({
                                    board_type: bt, display_name: bt + "框架", is_default: false, module_ids: []
                                })))
                                if (res.ok) {
                                    newBoardField.text = ""
                                    root.selectedBoardType = bt
                                    root.toastRequested("已创建板类框架：" + bt)
                                }
                            }
                        }
                    }
                    ListView {
                        id: fwListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                        model: root.frameworksList()
                        delegate: Rectangle {
                            property bool active: root.selectedBoardType === modelData.board_type
                            width: fwListView.width - 4; implicitHeight: 42; radius: 8
                            color: active ? root.th.brandSoft : root.th.surfaceSubtle
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectFramework(modelData) }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 10; rightMargin: 8 }
                                Text { Layout.fillWidth: true; text: modelData.board_type; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: active; elide: Text.ElideRight }
                                Pill { visible: !!modelData.is_default; th: root.th; kind: "ok"; label: "兜底" }
                            }
                        }
                    }
                }
            }

            /* 右侧编排模块序列 */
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
                            text: "编辑框架：" + (root.editingFramework ? root.editingFramework.board_type : "") +
                                  "（共 " + (root.editingFramework && root.editingFramework.module_ids ? root.editingFramework.module_ids.length : 0) + " 个模块）"
                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
                        }
                        AppButton {
                            visible: root.editingFramework && !root.editingFramework.is_default
                            th: root.th; implicitWidth: 80; text: "删除框架"
                            onClicked: {
                                if (!root.miApi || !root.editingFramework) return
                                var res = root.callSave(root.miApi.deleteBoardFramework(root.editingFramework.board_type))
                                if (res.ok) { root.selectedBoardType = ""; root.editingFramework = null; root.toastRequested("已删除板类框架") }
                            }
                        }
                        AppButton {
                            th: root.th; primary: true; implicitWidth: 96; text: "保存框架"
                            onClicked: {
                                if (!root.miApi || !root.editingFramework) return
                                var res = root.callSave(root.miApi.saveBoardFramework(JSON.stringify(root.editingFramework)))
                                if (res.ok) root.toastRequested("已保存板类框架：" + root.editingFramework.board_type)
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true; spacing: root.th.gapS
                        MiComboBox {
                            id: fwAddModCombo
                            th: root.th
                            Layout.fillWidth: true
                            model: root.officialModules()
                            textRole: "name"
                        }
                        AppButton {
                            th: root.th; implicitWidth: 112; implicitHeight: 34; text: "+ 追加到末尾"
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
                            width: fwModListView.width - 8; implicitHeight: 40; radius: 8
                            color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                spacing: 6
                                Text { text: (mIdx + 1) + "."; color: root.th.brand; font.bold: true; Layout.preferredWidth: 28 }
                                Text { Layout.fillWidth: true; text: root.findModuleName(modelData) + "  (" + modelData + ")"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; elide: Text.ElideRight }
                                AppButton {
                                    th: root.th; implicitWidth: 30; implicitHeight: 26; text: "↑"; enabled: mIdx > 0
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        var it = next.module_ids.splice(mIdx, 1)[0]
                                        next.module_ids.splice(mIdx - 1, 0, it)
                                        root.editingFramework = next
                                    }
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 30; implicitHeight: 26; text: "↓"; enabled: root.editingFramework && mIdx < root.editingFramework.module_ids.length - 1
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        var it = next.module_ids.splice(mIdx, 1)[0]
                                        next.module_ids.splice(mIdx + 1, 0, it)
                                        root.editingFramework = next
                                    }
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 44; implicitHeight: 26; text: "删"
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

        /* ==================== 2: 客户编号专属规则 + 规则试算预览 ==================== */
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: root.th.gapM

            /* 左侧客户编码列表 */
            Card {
                th: root.th
                Layout.preferredWidth: 220
                Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS
                    Text { text: "客户专属规则"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 4
                        InputField { id: newCustCodeField; Layout.fillWidth: true; implicitHeight: 32; th: root.th; placeholderText: "客户编码(如206)" }
                        AppButton {
                            th: root.th; implicitWidth: 50; implicitHeight: 32; primary: true; text: "+建"
                            onClicked: {
                                var cc = newCustCodeField.text.trim()
                                if (!cc || !root.miApi) return
                                var res = root.callSave(root.miApi.saveCustomerRule(JSON.stringify({
                                    id: "", customer_code: cc, customer_label: cc + "客户", rules: []
                                })))
                                if (res.ok) {
                                    newCustCodeField.text = ""
                                    root.selectedCustomerCode = cc
                                    root.toastRequested("已新增客户规则集：" + cc)
                                }
                            }
                        }
                    }
                    ListView {
                        id: custListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                        model: root.customerRulesList()
                        delegate: Rectangle {
                            property bool active: root.selectedCustomerCode === modelData.customer_code
                            width: custListView.width - 4; implicitHeight: 44; radius: 8
                            color: active ? root.th.brandSoft : root.th.surfaceSubtle
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectCustomer(modelData) }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 10; rightMargin: 8 }
                                Text { Layout.fillWidth: true; text: modelData.customer_code + "  " + (modelData.customer_label || ""); color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: active; elide: Text.ElideRight }
                                Text { text: (modelData.rules ? modelData.rules.length : 0) + "条"; color: root.th.textTertiary; font.pixelSize: root.th.fsMicro }
                            }
                        }
                    }
                }
            }

            /* 中间：规则动作编辑器 + 右下：实时试算预览 */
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
                        spacing: root.th.gapS
                        visible: !!root.editingCustomer

                        RowLayout {
                            Layout.fillWidth: true; spacing: root.th.gapS
                            Text { text: "客户 " + (root.editingCustomer ? root.editingCustomer.customer_code : "") + " 叠加规则"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                            InputField {
                                Layout.preferredWidth: 160; implicitHeight: 30; th: root.th
                                text: root.editingCustomer ? (root.editingCustomer.customer_label || "") : ""
                                placeholderText: "客户标签"
                                onEditingFinished: if (root.editingCustomer) { var n = root.deepClone(root.editingCustomer); n.customer_label = text; root.editingCustomer = n }
                            }
                            Item { Layout.fillWidth: true }
                            AppButton {
                                th: root.th; implicitWidth: 86; implicitHeight: 30; text: "+ 加动作"
                                onClicked: {
                                    var n = root.deepClone(root.editingCustomer)
                                    n.rules.push({ uid: "", action: "append_note", anchor_key: "enig", position: "after", module_id: "", target_field: "remark", text_payload: "" })
                                    root.editingCustomer = n
                                }
                            }
                            AppButton {
                                th: root.th; implicitWidth: 74; implicitHeight: 30; text: "删客户"
                                onClicked: {
                                    if (!root.miApi || !root.editingCustomer) return
                                    var res = root.callSave(root.miApi.deleteCustomerRule(root.editingCustomer.customer_code))
                                    if (res.ok) { root.selectedCustomerCode = ""; root.editingCustomer = null; root.toastRequested("已删除客户规则") }
                                }
                            }
                            AppButton {
                                th: root.th; primary: true; implicitWidth: 88; implicitHeight: 30; text: "保存规则"
                                onClicked: {
                                    if (!root.miApi || !root.editingCustomer) return
                                    var res = root.callSave(root.miApi.saveCustomerRule(JSON.stringify(root.editingCustomer)))
                                    if (res.ok) root.toastRequested("已保存客户规则：" + root.editingCustomer.customer_code)
                                }
                            }
                        }

                        ListView {
                            id: ruleActionsList
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                            model: root.editingCustomer ? root.editingCustomer.rules : []
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                property int rIdx: index
                                width: ruleActionsList.width - 8; implicitHeight: 46; radius: 8
                                color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                                RowLayout {
                                    anchors { fill: parent; leftMargin: 8; rightMargin: 8 }
                                    spacing: 6
                                    MiComboBox {
                                        th: root.th
                                        Layout.preferredWidth: 120; implicitHeight: 32
                                        model: ["append_note", "override_param", "insert_module"]
                                        currentIndex: Math.max(0, model.indexOf(modelData.action))
                                        onActivated: {
                                            var n = root.deepClone(root.editingCustomer)
                                            n.rules[rIdx].action = currentText
                                            if (currentText === "insert_module" && !n.rules[rIdx].module_id && root.officialModules().length > 0)
                                                n.rules[rIdx].module_id = root.officialModules()[0].id
                                            root.editingCustomer = n
                                        }
                                    }
                                    InputField {
                                        Layout.preferredWidth: 112; implicitHeight: 32; th: root.th
                                        text: modelData.anchor_key || ""; placeholderText: "锚点Key"
                                        onEditingFinished: { var n = root.deepClone(root.editingCustomer); n.rules[rIdx].anchor_key = text.trim(); root.editingCustomer = n }
                                    }
                                    MiComboBox {
                                        th: root.th
                                        visible: modelData.action === "insert_module"
                                        Layout.preferredWidth: 74; implicitHeight: 32
                                        model: ["after", "before"]
                                        currentIndex: modelData.position === "before" ? 1 : 0
                                        onActivated: { var n = root.deepClone(root.editingCustomer); n.rules[rIdx].position = currentText; root.editingCustomer = n }
                                    }
                                    MiComboBox {
                                        th: root.th
                                        visible: modelData.action === "insert_module"
                                        Layout.fillWidth: true; implicitHeight: 32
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
                                    MiComboBox {
                                        th: root.th
                                        visible: modelData.action !== "insert_module"
                                        Layout.preferredWidth: 96; implicitHeight: 32
                                        model: ["remark", "description", "extra_param"]
                                        currentIndex: Math.max(0, model.indexOf(modelData.target_field || "remark"))
                                        onActivated: { var n = root.deepClone(root.editingCustomer); n.rules[rIdx].target_field = currentText; root.editingCustomer = n }
                                    }
                                    InputField {
                                        visible: modelData.action !== "insert_module"
                                        Layout.fillWidth: true; implicitHeight: 32; th: root.th
                                        text: modelData.text_payload || ""; placeholderText: "追加备注或覆盖参数文本"
                                        onEditingFinished: { var n = root.deepClone(root.editingCustomer); n.rules[rIdx].text_payload = text; root.editingCustomer = n }
                                    }
                                    AppButton {
                                        th: root.th; implicitWidth: 44; implicitHeight: 28; text: "删"
                                        onClicked: { var n = root.deepClone(root.editingCustomer); n.rules.splice(rIdx, 1); root.editingCustomer = n }
                                    }
                                }
                            }
                        }
                    }
                }

                /* 规则试算预览卡片 */
                Card {
                    th: root.th
                    Layout.fillWidth: true
                    Layout.preferredHeight: 210
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: root.th.gapM
                        spacing: root.th.gapS

                        RowLayout {
                            Layout.fillWidth: true; spacing: root.th.gapS
                            Text { text: "规则试算预览"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                            MiComboBox {
                                id: previewBoardCombo; th: root.th; Layout.preferredWidth: 120; implicitHeight: 30
                                model: (root.libraryData && root.libraryData.param_dicts && root.libraryData.param_dicts.board_types) ? root.libraryData.param_dicts.board_types : ["双面板", "单面板", "通用基础"]
                            }
                            InputField { id: previewCustField; Layout.preferredWidth: 100; implicitHeight: 30; th: root.th; text: root.selectedCustomerCode; placeholderText: "客户编码" }
                            ToggleField { id: previewPiCheck; th: root.th; valueText: "PI"; checked: true }
                            ToggleField { id: previewEmiCheck; th: root.th; valueText: "电磁膜×2"; checked: true }
                            ToggleField { id: previewSteelCheck; th: root.th; valueText: "钢片"; checked: false }
                            ToggleField { id: previewTapeCheck; th: root.th; valueText: "双面胶"; checked: false }
                            Item { Layout.fillWidth: true }
                            AppButton { th: root.th; primary: true; implicitWidth: 84; implicitHeight: 30; text: "立即试算"; onClicked: root.runPreview() }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: (root.previewFallback ? "[已回退通用基础框架] " : "") +
                                  (root.previewLog.length > 0 ? ("命中规则：" + root.previewLog.join(" | ")) : "点击「立即试算」查看合成顺序与命中日志")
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
                                font.pixelSize: root.th.fsCaption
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
