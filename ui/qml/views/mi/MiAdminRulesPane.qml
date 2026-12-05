import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 管理端双视图规则工作台（基于预计算 libraryCache 与自研 MiSelect）：
   mode === 0: 流程模板与工序库（三栏合一：左选产品类型 / 中排默认流程 / 右直接搜工序一键加入或原地新建编辑）
   mode === 1: 客户特殊要求（纯净全屏配置，无假试算与多余开关） */
Item {
    id: root
    property QtObject th
    property var miApi
    property var libraryData: ({})
    property var libraryCache: ({})
    property int mode: 0

    signal requestEditModule(var modObj)
    signal toastRequested(string message)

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
    property bool frameworkDirty: false
    property string moduleSearch: ""
    property var filteredOfficialModules: []

    property string selectedCustomerCode: ""
    property var editingCustomer: null
    property bool customerDirty: false
    property string pendingSwitchKind: "" // "framework" | "customer"
    property var pendingSwitchTarget: null

    function deepClone(obj) { return JSON.parse(JSON.stringify(obj)) }

    function callApi(raw) {
        var res = JSON.parse(raw)
        if (!res.ok && res.error) toastRequested(res.error)
        return res
    }

    function frameworksList() {
        return (libraryData && Array.isArray(libraryData.board_frameworks)) ? libraryData.board_frameworks : []
    }

    function customerRulesList() {
        return (libraryData && Array.isArray(libraryData.customer_rules)) ? libraryData.customer_rules : []
    }

    function officialModules() {
        return (libraryCache && Array.isArray(libraryCache.officialModules)) ? libraryCache.officialModules : []
    }

    function anchorOptions() {
        return (libraryCache && Array.isArray(libraryCache.anchorOptions)) ? libraryCache.anchorOptions : []
    }

    function moduleName(modId) {
        var map = (libraryCache && libraryCache.moduleNameMap) ? libraryCache.moduleNameMap : null
        return (map && map[modId]) ? map[modId] : "未知工序"
    }

    function moduleStepsSummary(mod) {
        var st = (mod && Array.isArray(mod.steps)) ? mod.steps : []
        var names = []
        for (var i = 0; i < Math.min(st.length, 4); i++)
            names.push(st[i].name || "工序")
        return names.join(" → ") + (st.length > 4 ? " ..." : "")
    }

    function rebuildFilteredModules() {
        var list = officialModules()
        var kw = (moduleSearch || "").trim().toLowerCase()
        if (!kw) {
            filteredOfficialModules = list
            return
        }
        var out = []
        for (var i = 0; i < list.length; i++) {
            var m = list[i]
            var hay = ((m.name || "") + " " + (m.category || "")).toLowerCase()
            if (hay.indexOf(kw) !== -1)
                out.push(m)
        }
        filteredOfficialModules = out
    }

    function selectFramework(fw) {
        selectedBoardType = fw ? fw.board_type : ""
        editingFramework = fw ? deepClone(fw) : null
        frameworkDirty = false
    }

    function requestSelectFramework(fw) {
        if (!fw || fw.board_type === selectedBoardType)
            return
        if (frameworkDirty && editingFramework) {
            pendingSwitchKind = "framework"
            pendingSwitchTarget = fw
            rulesUnsavedDialog.open()
            return
        }
        selectFramework(fw)
    }

    function selectCustomer(cr) {
        selectedCustomerCode = cr ? cr.customer_code : ""
        editingCustomer = cr ? deepClone(cr) : null
        customerDirty = false
    }

    function requestSelectCustomer(cr) {
        if (!cr || cr.customer_code === selectedCustomerCode)
            return
        if (customerDirty && editingCustomer) {
            pendingSwitchKind = "customer"
            pendingSwitchTarget = cr
            rulesUnsavedDialog.open()
            return
        }
        selectCustomer(cr)
    }

    function hasUnsavedChanges() {
        return !!(frameworkDirty || customerDirty)
    }

    function saveUnsavedChanges() {
        if (!root.miApi) return false
        if (frameworkDirty && editingFramework) {
            var fwRes = callApi(root.miApi.saveBoardFramework(JSON.stringify(editingFramework)))
            if (!fwRes.ok) return false
            frameworkDirty = false
        }
        if (customerDirty && editingCustomer) {
            var crRes = callApi(root.miApi.saveCustomerRule(JSON.stringify(editingCustomer)))
            if (!crRes.ok) return false
            customerDirty = false
        }
        return true
    }

    function discardUnsavedChanges() {
        frameworkDirty = false
        customerDirty = false
        syncSelections()
    }

    function syncSelections() {
        rebuildFilteredModules()
        var fws = frameworksList()
        if (fws.length > 0 && (!editingFramework || !selectedBoardType)) {
            selectFramework(fws[0])
        } else if (selectedBoardType) {
            for (var i = 0; i < fws.length; i++) {
                if (fws[i].board_type === selectedBoardType) {
                    if (!frameworkDirty) selectFramework(fws[i])
                    break
                }
            }
        }
        var crs = customerRulesList()
        if (crs.length > 0 && (!editingCustomer || !selectedCustomerCode)) {
            selectCustomer(crs[0])
        } else if (selectedCustomerCode) {
            for (var j = 0; j < crs.length; j++) {
                if (crs[j].customer_code === selectedCustomerCode) {
                    if (!customerDirty) selectCustomer(crs[j])
                    break
                }
            }
        }
    }

    onLibraryCacheChanged: syncSelections()
    onLibraryDataChanged: syncSelections()
    Component.onCompleted: syncSelections()

    StackLayout {
        anchors.fill: parent
        currentIndex: root.mode

        /* ==================== 0: 流程模板与工序库（三栏合一，步骤砍半） ==================== */
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: root.th.gapM

            /* 左栏：产品类型列表 */
            Card {
                th: root.th
                Layout.preferredWidth: 215
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS

                    Text { text: "产品类型"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                    RowLayout {
                        Layout.fillWidth: true; spacing: 6
                        InputField { id: newBoardField; Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "新产品类型名" }
                        AppButton {
                            th: root.th; implicitWidth: 56; implicitHeight: 34; primary: true; text: "+ 建"
                            onClicked: {
                                var bt = newBoardField.text.trim()
                                if (!bt || !root.miApi) { root.toastRequested("请先输入产品类型名称"); return }
                                var res = root.callApi(root.miApi.saveBoardFramework(JSON.stringify({
                                    board_type: bt, display_name: bt + "流程", is_default: false, module_ids: []
                                })))
                                if (res.ok) {
                                    newBoardField.text = ""
                                    root.frameworkDirty = false
                                    root.selectedBoardType = bt
                                    root.toastRequested("已新建产品模板：" + bt)
                                }
                            }
                        }
                    }

                    ListView {
                        id: fwListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.frameworksList()
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            property bool active: root.selectedBoardType === modelData.board_type
                            width: fwListView.width - 4; implicitHeight: 42; radius: 8
                            color: active ? root.th.brandSoft : (fwHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border
                            MouseArea { id: fwHover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.requestSelectFramework(modelData) }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 10; rightMargin: 8 }
                                Text { Layout.fillWidth: true; text: modelData.board_type; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: active; elide: Text.ElideRight }
                                Pill { visible: !!modelData.is_default; th: root.th; kind: "ok"; label: "兜底" }
                            }
                        }
                    }
                }
            }

            /* 中栏：当前产品类型的默认工艺顺序 */
            Card {
                th: root.th
                Layout.fillWidth: true
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS
                    visible: !!root.editingFramework

                    RowLayout {
                        Layout.fillWidth: true; spacing: root.th.gapS
                        Text {
                            Layout.fillWidth: true
                            text: "「" + (root.editingFramework ? root.editingFramework.board_type : "") + "」默认流程（" +
                                  (root.editingFramework && root.editingFramework.module_ids ? root.editingFramework.module_ids.length : 0) + " 步）"
                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true
                            elide: Text.ElideRight
                        }
                        Pill { visible: root.frameworkDirty; th: root.th; kind: "warn"; label: "待保存" }
                        AppButton {
                            visible: root.editingFramework && !root.editingFramework.is_default
                            th: root.th; implicitWidth: 74; implicitHeight: 32; text: "删模板"
                            onClicked: {
                                if (!root.miApi || !root.editingFramework) return
                                var res = root.callApi(root.miApi.deleteBoardFramework(root.editingFramework.board_type))
                                if (res.ok) { root.selectedBoardType = ""; root.editingFramework = null; root.frameworkDirty = false; root.toastRequested("已删除该产品模板") }
                            }
                        }
                        AppButton {
                            th: root.th; primary: true; implicitWidth: 96; implicitHeight: 32; text: "保存流程"
                            onClicked: {
                                if (!root.miApi || !root.editingFramework) return
                                var res = root.callApi(root.miApi.saveBoardFramework(JSON.stringify(root.editingFramework)))
                                if (res.ok) { root.frameworkDirty = false; root.toastRequested("已保存「" + root.editingFramework.board_type + "」默认流程") }
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: "点右侧工序库里的「+ 加入」即可排进这里，调整完点「保存流程」生效"
                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                    }

                    ListView {
                        id: fwModListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.editingFramework ? root.editingFramework.module_ids : []
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            property int mIdx: index
                            width: fwModListView.width - 10; implicitHeight: 42; radius: 8
                            color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                spacing: 6
                                Text { text: (mIdx + 1) + "."; color: root.th.brand; font.pixelSize: root.th.fsBody; font.bold: true; Layout.preferredWidth: 30 }
                                Text { Layout.fillWidth: true; text: root.moduleName(modelData); color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; elide: Text.ElideRight }
                                AppButton {
                                    th: root.th; implicitWidth: 48; implicitHeight: 28; text: "上移"; enabled: mIdx > 0
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        var it = next.module_ids.splice(mIdx, 1)[0]
                                        next.module_ids.splice(mIdx - 1, 0, it)
                                        root.editingFramework = next
                                        root.frameworkDirty = true
                                    }
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 48; implicitHeight: 28; text: "下移"; enabled: root.editingFramework && mIdx < root.editingFramework.module_ids.length - 1
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        var it = next.module_ids.splice(mIdx, 1)[0]
                                        next.module_ids.splice(mIdx + 1, 0, it)
                                        root.editingFramework = next
                                        root.frameworkDirty = true
                                    }
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 48; implicitHeight: 28; text: "移除"
                                    onClicked: {
                                        var next = root.deepClone(root.editingFramework)
                                        next.module_ids.splice(mIdx, 1)
                                        root.editingFramework = next
                                        root.frameworkDirty = true
                                    }
                                }
                            }
                        }
                    }
                }
            }

            /* 右栏：标准工序模块库（原地搜索、一键加入流程、原地新建/编辑/删除，无需切页与长下拉） */
            Card {
                th: root.th
                Layout.preferredWidth: 355
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS

                    RowLayout {
                        Layout.fillWidth: true
                        Text { Layout.fillWidth: true; text: "标准工序库（" + root.officialModules().length + "）"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                        AppButton { th: root.th; primary: true; implicitWidth: 96; implicitHeight: 30; text: "+ 新建工序"; onClicked: root.requestEditModule(null) }
                    }

                    InputField {
                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                        text: root.moduleSearch
                        placeholderText: "搜工序名或分组..."
                        onTextChanged: { root.moduleSearch = text; root.rebuildFilteredModules() }
                    }

                    ListView {
                        id: modLibListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.filteredOfficialModules
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            width: modLibListView.width - 10
                            implicitHeight: modItemCol.implicitHeight + 16
                            radius: 8
                            color: modRowHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle
                            border.width: 1
                            border.color: modRowHover.containsMouse ? root.th.brand : root.th.border

                            MouseArea { id: modRowHover; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }

                            ColumnLayout {
                                id: modItemCol
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8 }
                                spacing: 4
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    Text { Layout.fillWidth: true; text: modelData.name || ""; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true; elide: Text.ElideRight }
                                    Pill { th: root.th; kind: "info"; label: (modelData.steps ? modelData.steps.length : 0) + "步" }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: root.moduleStepsSummary(modelData)
                                    color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro; elide: Text.ElideRight
                                }
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 4
                                    AppButton {
                                        th: root.th; primary: true; implicitWidth: 74; implicitHeight: 26; text: "+ 加入流程"
                                        enabled: !!root.editingFramework
                                        onClicked: {
                                            if (!root.editingFramework) return
                                            var next = root.deepClone(root.editingFramework)
                                            next.module_ids.push(modelData.id)
                                            root.editingFramework = next
                                            root.frameworkDirty = true
                                        }
                                    }
                                    Item { Layout.fillWidth: true }
                                    AppButton { th: root.th; implicitWidth: 48; implicitHeight: 26; text: "编辑"; onClicked: root.requestEditModule(modelData) }
                                    AppButton {
                                        th: root.th; implicitWidth: 48; implicitHeight: 26; text: "删除"
                                        onClicked: {
                                            if (!root.miApi) return
                                            var res = root.callApi(root.miApi.deleteOfficialModule(modelData.id))
                                            if (res.ok) root.toastRequested("已删除工序模块：" + modelData.name)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        /* ==================== 1: 客户特殊要求（纯净全屏，无假试算与多余开关） ==================== */
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: root.th.gapM

            /* 左侧客户列表 */
            Card {
                th: root.th
                Layout.preferredWidth: 250
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS

                    Text { text: "客户编码列表"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                    Text {
                        Layout.fillWidth: true
                        text: "新建 MI 时填了对应客户编码，这里设的要求会自动加上"
                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro; wrapMode: Text.WordWrap
                    }

                    RowLayout {
                        Layout.fillWidth: true; spacing: 6
                        InputField { id: newCustCodeField; Layout.fillWidth: true; implicitHeight: 36; th: root.th; placeholderText: "客户编码(如206)" }
                        AppButton {
                            th: root.th; implicitWidth: 64; implicitHeight: 36; primary: true; text: "+ 新建"
                            onClicked: {
                                var cc = newCustCodeField.text.trim()
                                if (!cc || !root.miApi) { root.toastRequested("请先输入客户编码"); return }
                                var res = root.callApi(root.miApi.saveCustomerRule(JSON.stringify({
                                    id: "", customer_code: cc, customer_label: cc + "客户", rules: []
                                })))
                                if (res.ok) {
                                    newCustCodeField.text = ""
                                    root.customerDirty = false
                                    root.selectedCustomerCode = cc
                                    root.toastRequested("已新建客户：" + cc)
                                }
                            }
                        }
                    }

                    ListView {
                        id: custListView
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.customerRulesList()
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            property bool active: root.selectedCustomerCode === modelData.customer_code
                            width: custListView.width - 4; implicitHeight: 46; radius: 8
                            color: active ? root.th.brandSoft : (custHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border
                            MouseArea { id: custHover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.requestSelectCustomer(modelData) }
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                Text { Layout.fillWidth: true; text: modelData.customer_code + "  " + (modelData.customer_label || ""); color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: active; elide: Text.ElideRight }
                                Text { text: (modelData.rules ? modelData.rules.length : 0) + "条"; color: root.th.textTertiary; font.pixelSize: root.th.fsCaption }
                            }
                        }
                    }
                }
            }

            /* 右侧：占满整屏的客户特殊要求卡片列表 */
            Card {
                th: root.th
                Layout.fillWidth: true
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapL
                    spacing: root.th.gapM
                    visible: !!root.editingCustomer

                    RowLayout {
                        Layout.fillWidth: true; spacing: root.th.gapS
                        Text {
                            text: "客户「" + (root.editingCustomer ? root.editingCustomer.customer_code : "") + "」的特殊要求"
                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
                        }
                        InputField {
                            Layout.preferredWidth: 160; implicitHeight: 34; th: root.th
                            text: root.editingCustomer ? (root.editingCustomer.customer_label || "") : ""
                            placeholderText: "客户简称"
                            onEditingFinished: if (root.editingCustomer) { var n = root.deepClone(root.editingCustomer); n.customer_label = text; root.editingCustomer = n; root.customerDirty = true }
                        }
                        Pill { visible: root.customerDirty; th: root.th; kind: "warn"; label: "待保存" }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            th: root.th; implicitWidth: 120; implicitHeight: 34; text: "+ 添加一条要求"
                            onClicked: {
                                var n = root.deepClone(root.editingCustomer)
                                var anchors = root.anchorOptions()
                                var firstAnchor = anchors.length > 0 ? anchors[0].key : "enig"
                                n.rules.push({ uid: "", action: "append_note", anchor_key: firstAnchor, position: "after", module_id: "", target_field: "remark", text_payload: "" })
                                root.editingCustomer = n
                                root.customerDirty = true
                            }
                        }
                        AppButton {
                            th: root.th; implicitWidth: 84; implicitHeight: 34; text: "删除客户"
                            onClicked: {
                                if (!root.miApi || !root.editingCustomer) return
                                var res = root.callApi(root.miApi.deleteCustomerRule(root.editingCustomer.customer_code))
                                if (res.ok) { root.selectedCustomerCode = ""; root.editingCustomer = null; root.customerDirty = false; root.toastRequested("已删除该客户") }
                            }
                        }
                        AppButton {
                            th: root.th; primary: true; implicitWidth: 96; implicitHeight: 34; text: "保存修改"
                            onClicked: {
                                if (!root.miApi || !root.editingCustomer) return
                                var res = root.callApi(root.miApi.saveCustomerRule(JSON.stringify(root.editingCustomer)))
                                if (res.ok) { root.customerDirty = false; root.toastRequested("已保存客户「" + root.editingCustomer.customer_code + "」的特殊要求") }
                            }
                        }
                    }

                    ListView {
                        id: ruleActionsList
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 10
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.editingCustomer ? root.editingCustomer.rules : []
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            property int rIdx: index
                            width: ruleActionsList.width - 10
                            implicitHeight: ruleCardCol.implicitHeight + 24
                            radius: 10
                            color: root.th.surfaceSubtle
                            border.width: 1
                            border.color: root.th.border

                            ColumnLayout {
                                id: ruleCardCol
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
                                spacing: 10

                                /* 第 1 行：针对哪道工序 + 执行什么操作 */
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 8
                                    Text { text: "针对工序："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                    MiSelect {
                                        th: root.th
                                        Layout.preferredWidth: 180
                                        popupMinWidth: 220
                                        model: root.anchorOptions()
                                        textRole: "label"
                                        valueRole: "key"
                                        currentValue: modelData.anchor_key || ""
                                        onSelected: {
                                            var n = root.deepClone(root.editingCustomer)
                                            n.rules[rIdx].anchor_key = value
                                            root.editingCustomer = n
                                            root.customerDirty = true
                                        }
                                    }

                                    Text { text: "要做什么："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                    MiSelect {
                                        th: root.th
                                        Layout.preferredWidth: 196
                                        model: root.ruleActionOptions
                                        textRole: "label"
                                        valueRole: "key"
                                        currentValue: modelData.action || "append_note"
                                        onSelected: {
                                            var n = root.deepClone(root.editingCustomer)
                                            n.rules[rIdx].action = value
                                            if (value === "insert_module" && !n.rules[rIdx].module_id && root.officialModules().length > 0)
                                                n.rules[rIdx].module_id = root.officialModules()[0].id
                                            root.editingCustomer = n
                                            root.customerDirty = true
                                        }
                                    }

                                    Item { Layout.fillWidth: true }
                                    AppButton {
                                        th: root.th; implicitWidth: 68; implicitHeight: 32; text: "删这条"
                                        onClicked: {
                                            var n = root.deepClone(root.editingCustomer)
                                            n.rules.splice(rIdx, 1)
                                            root.editingCustomer = n
                                            root.customerDirty = true
                                        }
                                    }
                                }

                                /* 第 2 行：具体内容或插入工序 */
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 8

                                    Text { visible: modelData.action === "insert_module"; text: "插在哪儿："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                    MiSelect {
                                        th: root.th
                                        visible: modelData.action === "insert_module"
                                        Layout.preferredWidth: 168
                                        model: root.positionOptions
                                        textRole: "label"
                                        valueRole: "key"
                                        currentValue: modelData.position || "after"
                                        onSelected: {
                                            var n = root.deepClone(root.editingCustomer)
                                            n.rules[rIdx].position = value
                                            root.editingCustomer = n
                                            root.customerDirty = true
                                        }
                                    }
                                    Text { visible: modelData.action === "insert_module"; text: "插入工序："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                    MiSelect {
                                        th: root.th
                                        visible: modelData.action === "insert_module"
                                        Layout.fillWidth: true
                                        popupMinWidth: 240
                                        model: root.officialModules()
                                        textRole: "name"
                                        valueRole: "id"
                                        currentValue: modelData.module_id || ""
                                        onSelected: {
                                            var n = root.deepClone(root.editingCustomer)
                                            n.rules[rIdx].module_id = value
                                            root.editingCustomer = n
                                            root.customerDirty = true
                                        }
                                    }

                                    Text { visible: modelData.action !== "insert_module"; text: "写入位置："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                    MiSelect {
                                        th: root.th
                                        visible: modelData.action !== "insert_module"
                                        Layout.preferredWidth: 140
                                        model: root.targetFieldOptions
                                        textRole: "label"
                                        valueRole: "key"
                                        currentValue: modelData.target_field || "remark"
                                        onSelected: {
                                            var n = root.deepClone(root.editingCustomer)
                                            n.rules[rIdx].target_field = value
                                            root.editingCustomer = n
                                            root.customerDirty = true
                                        }
                                    }
                                    Text { visible: modelData.action !== "insert_module"; text: "内容："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                    InputField {
                                        visible: modelData.action !== "insert_module"
                                        Layout.fillWidth: true; implicitHeight: 36; th: root.th
                                        text: modelData.text_payload || ""; placeholderText: "填写要提醒或改写的具体文字（如：206客户发鼎盛）"
                                        onEditingFinished: {
                                            if (text !== (modelData.text_payload || "")) {
                                                var n = root.deepClone(root.editingCustomer)
                                                n.rules[rIdx].text_payload = text
                                                root.editingCustomer = n
                                                root.customerDirty = true
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    /* ---- 切换板类 / 客户时未保存修改拦截弹窗 ---- */
    ModalDialog {
        id: rulesUnsavedDialog
        th: root.th
        preferredWidth: 420
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "当前有未保存的配置修改"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: root.pendingSwitchKind === "framework"
                      ? ("产品类型「" + (root.editingFramework ? root.editingFramework.board_type : "") + "」的默认流程尚未保存，切换后未保存改动将丢失。")
                      : ("客户「" + (root.editingCustomer ? root.editingCustomer.customer_code : "") + "」的特殊要求尚未保存，切换后未保存改动将丢失。")
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: rulesUnsavedDialog.close() }
                AppButton {
                    th: root.th; text: "放弃修改"
                    onClicked: {
                        var kind = root.pendingSwitchKind
                        var target = root.pendingSwitchTarget
                        rulesUnsavedDialog.close()
                        if (kind === "framework") root.selectFramework(target)
                        else if (kind === "customer") root.selectCustomer(target)
                    }
                }
                AppButton {
                    th: root.th; primary: true; text: "保存并切换"
                    onClicked: {
                        if (!root.saveUnsavedChanges()) return
                        var kind = root.pendingSwitchKind
                        var target = root.pendingSwitchTarget
                        rulesUnsavedDialog.close()
                        if (kind === "framework") root.selectFramework(target)
                        else if (kind === "customer") root.selectCustomer(target)
                        root.toastRequested("已保存修改并切换")
                    }
                }
            }
        }
    }
}
