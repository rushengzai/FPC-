import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 管理端工作台（3 页签极简重构版）：
   1. 材料与自动加工序（原物料型号 + 选它自动加哪套工序，原地一页闭环）
   2. 流程模板与工序库（左选产品类型 / 中排流程 / 右直接搜工序一键加入或新建编辑）
   3. 客户特殊要求（纯净全屏配置） */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool darkMode: false
    property var libraryData: ({})
    property var libraryCache: ({})

    signal toggleDarkMode(bool nextDark, var originItem)
    signal requestBackToClient()
    signal requestLogout()
    signal toastRequested(string message)

    property int activeTab: 0 // 0=材料与自动加工序, 1=流程模板与工序库, 2=客户特殊要求
    property string selectedDictMode: "material" // "material" | "param"
    property string selectedTypeKey: "soft_board"
    property string selectedParamKey: "inks"

    // 新绑定行的下拉选定值
    property string newBindModuleId: ""
    property string newBindAnchorKey: ""
    property string newBindPosition: "after"

    // 工序模块编辑弹窗态
    property string editingModId: ""
    property string editingModAnchorKey: ""
    property var editingModSteps: []

    readonly property var positionOptions: [
        { key: "after", label: "放在该工序后面" },
        { key: "before", label: "放在该工序前面" }
    ]

    function deepClone(obj) { return JSON.parse(JSON.stringify(obj)) }

    function callApi(raw) {
        var res = JSON.parse(raw)
        if (!res.ok && res.error) toastRequested(res.error)
        return res
    }

    function friendlyLibraryVersion() {
        var v = (libraryData && libraryData.library_version) ? String(libraryData.library_version) : ""
        return (!v || v === "seed-1.0") ? "默认标准库" : v
    }

    function materialTypes() {
        return (libraryData && Array.isArray(libraryData.material_types)) ? libraryData.material_types : []
    }

    function currentTypeObj() {
        var map = (libraryCache && libraryCache.materialTypeMap) ? libraryCache.materialTypeMap : null
        return (map && map[selectedTypeKey]) ? map[selectedTypeKey] : null
    }

    function currentMaterials() {
        var byType = (libraryCache && libraryCache.materialsByType) ? libraryCache.materialsByType : null
        return (byType && Array.isArray(byType[selectedTypeKey])) ? byType[selectedTypeKey] : []
    }

    function currentBindings() {
        var byType = (libraryCache && libraryCache.bindingsByType) ? libraryCache.bindingsByType : null
        return (byType && Array.isArray(byType[selectedTypeKey])) ? byType[selectedTypeKey] : []
    }

    function currentParamItems() {
        var byKey = (libraryCache && libraryCache.paramItemsByKey) ? libraryCache.paramItemsByKey : null
        return (byKey && Array.isArray(byKey[selectedParamKey])) ? byKey[selectedParamKey] : []
    }

    function officialModules() {
        return (libraryCache && Array.isArray(libraryCache.officialModules)) ? libraryCache.officialModules : []
    }

    function anchorOptionsWithEnd() {
        return (libraryCache && Array.isArray(libraryCache.anchorOptionsWithEnd))
               ? libraryCache.anchorOptionsWithEnd
               : [{ key: "", label: "自动放到流程末尾（FQC之前）" }]
    }

    function moduleName(modId) {
        var map = (libraryCache && libraryCache.moduleNameMap) ? libraryCache.moduleNameMap : null
        return (map && map[modId]) ? map[modId] : "未知工序"
    }

    function anchorLabel(key) {
        if (!key) return "流程末尾（FQC之前）"
        var map = (libraryCache && libraryCache.anchorLabelMap) ? libraryCache.anchorLabelMap : null
        return (map && map[key]) ? map[key] : key
    }

    function openOfficialModuleEditor(mod) {
        if (mod) {
            editingModId = mod.id || ""
            editingModAnchorKey = mod.anchor_key || ""
            modNameField.text = mod.name || ""
            modCatField.text = mod.category || ""
            editingModSteps = deepClone(mod.steps || [])
        } else {
            editingModId = ""
            editingModAnchorKey = ""
            modNameField.text = ""
            modCatField.text = "常用工序"
            editingModSteps = [{
                name: "", anchor_key: "", description: "", model_placeholder: false,
                file_suffix: "", extra_param: "", remark: "", sub_rows: []
            }]
        }
        officialModuleDialog.open()
    }

    onLibraryCacheChanged: {
        var mods = officialModules()
        if (!newBindModuleId && mods.length > 0)
            newBindModuleId = mods[0].id
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th.gapXl
        spacing: root.th.gapM

        /* ================= 顶栏 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            AppButton { th: root.th; implicitWidth: 108; text: "← 返回写卡"; onClicked: root.requestBackToClient() }

            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                RowLayout {
                    spacing: root.th.gapS
                    Text { text: "MI 工艺库管理端"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
                    Pill { th: root.th; kind: "warn"; label: "管理员模式" }
                    Pill { th: root.th; kind: "info"; label: root.friendlyLibraryVersion() }
                }
                Text {
                    text: "维护公司标准材料、产品默认流程与客户要求；改完点右上角「导出工艺库文件」发给同事导入即可同步"
                    color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                }
            }

            ThemeSwitch { id: adminThemeSwitch; th: root.th; checked: root.darkMode; onToggled: root.toggleDarkMode(checked, adminThemeSwitch) }
            AppButton { th: root.th; text: "修改密码"; onClicked: { oldPwdField.text = ""; newPwd1Field.text = ""; newPwd2Field.text = ""; pwdErrorText.text = ""; changePwdDialog.open() } }
            AppButton {
                th: root.th; primary: true; text: "导出工艺库文件"
                onClicked: {
                    if (!root.miApi) return
                    var res = root.callApi(root.miApi.chooseAndExportPack())
                    if (res.ok && res.data && res.data.file_path)
                        root.toastRequested("工艺库文件已导出：" + res.data.file_path)
                }
            }
            AppButton { th: root.th; text: "退出管理端"; onClicked: root.requestLogout() }
        }

        /* ================= 3 个直觉页签（原 5 页精简为 3 页） ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS
            Repeater {
                model: [
                    { idx: 0, label: "1. 材料与自动加工序" },
                    { idx: 1, label: "2. 流程模板与工序库" },
                    { idx: 2, label: "3. 客户特殊要求" }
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

        /* ================= 内容区 ================= */
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.activeTab === 0 ? 0 : 1

            /* ---------- 页签 1：材料与自动加工序（原地闭环，告别跨页跳转） ---------- */
            RowLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; spacing: root.th.gapM

                Card {
                    th: root.th; Layout.preferredWidth: 245; Layout.fillHeight: true
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: root.th.gapM; spacing: root.th.gapS
                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Pill { th: root.th; kind: "ok"; label: "原物料管理"; interactive: true; active: root.selectedDictMode === "material"; onClicked: root.selectedDictMode = "material" }
                            Pill { th: root.th; kind: "info"; label: "常用下拉选项"; interactive: true; active: root.selectedDictMode === "param"; onClicked: root.selectedDictMode = "param" }
                        }

                        ListView {
                            visible: root.selectedDictMode === "material"
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            boundsBehavior: Flickable.StopAtBounds
                            model: root.materialTypes()
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                property bool active: root.selectedTypeKey === modelData.key
                                width: ListView.view.width - 4; implicitHeight: 42; radius: 8
                                color: active ? root.th.brandSoft : (matTypeHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { id: matTypeHover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.selectedTypeKey = modelData.key }
                                RowLayout {
                                    anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                    Text { Layout.fillWidth: true; text: modelData.name; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: active; elide: Text.ElideRight }
                                    Text { text: modelData.allow_multiple ? "可多份" : "单份"; color: root.th.textTertiary; font.pixelSize: root.th.fsMicro }
                                }
                            }
                        }

                        ListView {
                            visible: root.selectedDictMode === "param"
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            boundsBehavior: Flickable.StopAtBounds
                            model: [
                                { key: "inks", label: "油墨型号" },
                                { key: "immersion_gold", label: "沉镍金规格" },
                                { key: "aux_third_ops", label: "辅料加工方式" },
                                { key: "aux_files", label: "辅料文件 / 模具" },
                                { key: "aux_orientations", label: "辅料加工朝向" },
                                { key: "board_types", label: "产品板类选项" },
                                { key: "customer_levels", label: "客户级别选项" }
                            ]
                            delegate: Rectangle {
                                property bool active: root.selectedParamKey === modelData.key
                                width: ListView.view.width - 4; implicitHeight: 40; radius: 8
                                color: active ? root.th.brandSoft : (paramHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { id: paramHover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.selectedParamKey = modelData.key }
                                Text { anchors { fill: parent; leftMargin: 12 } verticalAlignment: Text.AlignVCenter; text: modelData.label; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: active }
                            }
                        }
                    }
                }

                /* 右侧：上半块原地绑定自动加工序 + 下半块标准型号列表 */
                ColumnLayout {
                    Layout.fillWidth: true; Layout.fillHeight: true; spacing: root.th.gapM

                    /* 选中具体原物料时，顶部直接展示并配置「勾选此材料时自动加哪套工序」 */
                    Card {
                        th: root.th
                        visible: root.selectedDictMode === "material"
                        Layout.fillWidth: true
                        implicitHeight: autoBindCol.implicitHeight + root.th.gapL * 2

                        ColumnLayout {
                            id: autoBindCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                            spacing: root.th.gapS

                            Text {
                                text: "勾选「" + (root.currentTypeObj() ? root.currentTypeObj().name : "") + "」时自动加入的工序（同一材料选多份只加一次）"
                                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true
                            }

                            /* 已绑定的规则列表 */
                            Repeater {
                                model: root.currentBindings()
                                delegate: Rectangle {
                                    Layout.fillWidth: true; implicitHeight: 40; radius: 8
                                    color: root.th.brandSoft; border.width: 1; border.color: root.th.brand
                                    RowLayout {
                                        anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                        Text {
                                            Layout.fillWidth: true
                                            text: "自动加入「" + root.moduleName(modelData.module_id) + "」    位置：" +
                                                  (modelData.anchor_key
                                                   ? ("放在「" + root.anchorLabel(modelData.anchor_key) + "」" + (modelData.insert_position === "before" ? "前面" : "后面"))
                                                   : "自动放到流程末尾（FQC之前）")
                                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                                            elide: Text.ElideRight
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 56; implicitHeight: 26; text: "移除"
                                            onClicked: {
                                                if (!root.miApi) return
                                                var res = root.callApi(root.miApi.deleteMaterialBinding(modelData.id))
                                                if (res.ok) root.toastRequested("已取消该自动加工序")
                                            }
                                        }
                                    }
                                }
                            }

                            /* 一行极简新增绑定 */
                            RowLayout {
                                Layout.fillWidth: true; spacing: root.th.gapS
                                MiSelect {
                                    th: root.th
                                    Layout.fillWidth: true
                                    popupMinWidth: 240
                                    placeholderText: "选择自动加入的工序"
                                    model: root.officialModules()
                                    textRole: "name"
                                    valueRole: "id"
                                    currentValue: root.newBindModuleId
                                    onSelected: root.newBindModuleId = value
                                }
                                MiSelect {
                                    th: root.th
                                    Layout.preferredWidth: 210
                                    popupMinWidth: 240
                                    model: root.anchorOptionsWithEnd()
                                    textRole: "label"
                                    valueRole: "key"
                                    currentValue: root.newBindAnchorKey
                                    onSelected: root.newBindAnchorKey = value
                                }
                                MiSelect {
                                    th: root.th
                                    visible: root.newBindAnchorKey !== ""
                                    Layout.preferredWidth: 152
                                    model: root.positionOptions
                                    textRole: "label"
                                    valueRole: "key"
                                    currentValue: root.newBindPosition
                                    onSelected: root.newBindPosition = value
                                }
                                AppButton {
                                    th: root.th; primary: true; implicitWidth: 108; implicitHeight: 36; text: "+ 绑定工序"
                                    onClicked: {
                                        if (!root.miApi || !root.newBindModuleId) { root.toastRequested("请先选择要加入的工序"); return }
                                        var res = root.callApi(root.miApi.saveMaterialBinding(JSON.stringify({
                                            id: "",
                                            material_type_key: root.selectedTypeKey,
                                            module_id: root.newBindModuleId,
                                            insert_position: root.newBindPosition || "after",
                                            anchor_key: root.newBindAnchorKey || "",
                                            sort_order: (root.currentBindings().length + 1) * 10
                                        })))
                                        if (res.ok) root.toastRequested("已绑定自动加入工序")
                                    }
                                }
                            }
                        }
                    }

                    /* 标准材料型号 / 常用选项列表 */
                    Card {
                        th: root.th; Layout.fillWidth: true; Layout.fillHeight: true
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: root.th.gapL; spacing: root.th.gapM

                            RowLayout {
                                Layout.fillWidth: true; spacing: root.th.gapS
                                InputField {
                                    id: newDictValueField; Layout.fillWidth: true; implicitHeight: 38; th: root.th
                                    placeholderText: root.selectedDictMode === "material" ? "输入要添加的公司标准材料型号全称..." : "输入要添加的常用下拉选项..."
                                }
                                AppButton {
                                    th: root.th; primary: true; implicitWidth: 108; implicitHeight: 38; text: "+ 添加"
                                    onClicked: {
                                        var val = newDictValueField.text.trim()
                                        if (!val || !root.miApi) return
                                        var res = root.selectedDictMode === "material"
                                            ? root.callApi(root.miApi.saveOfficialMaterial(JSON.stringify({
                                                id: "", material_type_key: root.selectedTypeKey, name: val,
                                                default_spec: "", default_thickness: "", sort_order: root.currentMaterials().length + 1
                                              })))
                                            : root.callApi(root.miApi.saveParamDictItem(JSON.stringify({
                                                id: "", dict_key: root.selectedParamKey, value: val,
                                                sort_order: root.currentParamItems().length + 1
                                              })))
                                        if (res.ok) { newDictValueField.text = ""; root.toastRequested("已添加到标准库") }
                                    }
                                }
                            }

                            ListView {
                                id: dictItemsList
                                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                                boundsBehavior: Flickable.StopAtBounds
                                model: root.selectedDictMode === "material" ? root.currentMaterials() : root.currentParamItems()
                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                                delegate: Rectangle {
                                    width: dictItemsList.width - 10; implicitHeight: 42; radius: 8
                                    color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                                    RowLayout {
                                        anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                        Text {
                                            Layout.fillWidth: true
                                            text: root.selectedDictMode === "material" ? (modelData.name || "") : (modelData.value || "")
                                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; elide: Text.ElideRight
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 58; implicitHeight: 30; text: "删除"
                                            onClicked: {
                                                if (!root.miApi) return
                                                var res = root.selectedDictMode === "material"
                                                    ? root.callApi(root.miApi.deleteOfficialMaterial(modelData.id))
                                                    : root.callApi(root.miApi.deleteParamDictItem(modelData.id))
                                                if (res.ok) root.toastRequested("已删除该选项")
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            /* ---------- 页签 2 & 3：流程模板与工序库 / 客户特殊要求 ---------- */
            MiAdminRulesPane {
                Layout.fillWidth: true; Layout.fillHeight: true
                th: root.th
                miApi: root.miApi
                libraryData: root.libraryData
                libraryCache: root.libraryCache
                mode: Math.max(0, root.activeTab - 1)
                onRequestEditModule: root.openOfficialModuleEditor(modObj)
                onToastRequested: root.toastRequested(message)
            }
        }
    }

    /* ---- 标准工序模块编辑器弹窗 ---- */
    ModalDialog {
        id: officialModuleDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 760
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text { text: root.editingModId ? "编辑标准工序模块" : "新建标准工序模块"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Text { text: "模块名称 *"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    InputField { id: modNameField; Layout.fillWidth: true; th: root.th; placeholderText: "如：贴PI补强套装 或 等离子清洗" }
                }
                ColumnLayout {
                    Layout.preferredWidth: 180; spacing: 4
                    Text { text: "所属分组"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    InputField { id: modCatField; Layout.fillWidth: true; th: root.th; placeholderText: "如：补强与辅料" }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "包含的工序列表（可点右侧“+ 加一道工序”组成套装）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                AppButton {
                    th: root.th; implicitWidth: 112; implicitHeight: 30; text: "+ 加一道工序"
                    onClicked: {
                        var arr = root.deepClone(root.editingModSteps)
                        arr.push({ name: "", anchor_key: "", description: "", model_placeholder: false, file_suffix: "", extra_param: "", remark: "", sub_rows: [] })
                        root.editingModSteps = arr
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: 6
                Text { Layout.preferredWidth: 120; text: "工序名称"; color: root.th.textTertiary; font.pixelSize: root.th.fsCaption }
                Text { Layout.fillWidth: true; text: "工艺说明 / 默认参数"; color: root.th.textTertiary; font.pixelSize: root.th.fsCaption }
                Text { Layout.preferredWidth: 96; text: "附带文件后缀"; color: root.th.textTertiary; font.pixelSize: root.th.fsCaption }
                Text { Layout.preferredWidth: 112; text: "自动填生产型号"; color: root.th.textTertiary; font.pixelSize: root.th.fsCaption }
                Text { Layout.preferredWidth: 46; text: "操作"; color: root.th.textTertiary; font.pixelSize: root.th.fsCaption }
            }
            Flickable {
                Layout.fillWidth: true; Layout.preferredHeight: 260
                contentWidth: width; contentHeight: offModStepsCol.implicitHeight; clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                ColumnLayout {
                    id: offModStepsCol; width: parent.width - 8; spacing: 8
                    Repeater {
                        model: root.editingModSteps
                        delegate: RowLayout {
                            property int sIdx: index
                            Layout.fillWidth: true; spacing: 6
                            InputField {
                                Layout.preferredWidth: 120; implicitHeight: 36; th: root.th
                                text: modelData.name || ""; placeholderText: "如 钻孔"
                                onEditingFinished: { var a = root.deepClone(root.editingModSteps); a[sIdx].name = text; root.editingModSteps = a }
                            }
                            InputField {
                                Layout.fillWidth: true; implicitHeight: 36; th: root.th
                                text: modelData.description || ""; placeholderText: "填写默认工艺要求"
                                onEditingFinished: { var a = root.deepClone(root.editingModSteps); a[sIdx].description = text; root.editingModSteps = a }
                            }
                            InputField {
                                Layout.preferredWidth: 96; implicitHeight: 36; th: root.th
                                text: modelData.file_suffix || ""; placeholderText: "如 F01.DRL"
                                onEditingFinished: { var a = root.deepClone(root.editingModSteps); a[sIdx].file_suffix = text; root.editingModSteps = a }
                            }
                            ToggleField {
                                Layout.preferredWidth: 112
                                th: root.th
                                checked: !!modelData.model_placeholder; valueText: checked ? "自动带" : "不带"
                                onToggled: { var a = root.deepClone(root.editingModSteps); a[sIdx].model_placeholder = checked; root.editingModSteps = a }
                            }
                            AppButton {
                                th: root.th; implicitWidth: 46; implicitHeight: 34; text: "删"; enabled: root.editingModSteps.length > 1
                                onClicked: { var a = root.deepClone(root.editingModSteps); a.splice(sIdx, 1); root.editingModSteps = a }
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: officialModuleDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: "保存模块"
                    onClicked: {
                        if (!root.miApi) return
                        var mName = modNameField.text.trim()
                        if (!mName) { root.toastRequested("请先填写模块名称"); return }
                        var stepsCopy = root.deepClone(root.editingModSteps)
                        var anchor = root.editingModAnchorKey
                        if (!anchor && stepsCopy.length > 0 && stepsCopy[0].name)
                            anchor = "custom_" + Date.now()
                        var res = root.callApi(root.miApi.saveOfficialModule(JSON.stringify({
                            id: root.editingModId,
                            name: mName,
                            category: modCatField.text.trim() || "常用工序",
                            anchor_key: anchor,
                            steps: stepsCopy,
                            sort_order: 100
                        })))
                        if (res.ok) { officialModuleDialog.close(); root.toastRequested("已保存标准工序模块：" + mName) }
                    }
                }
            }
        }
    }

    /* ---- 修改管理员密码弹窗 ---- */
    ModalDialog {
        id: changePwdDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 420
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text { text: "修改管理员密码"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
            InputField { id: oldPwdField; Layout.fillWidth: true; th: root.th; echoMode: TextInput.Password; placeholderText: "请输入当前旧密码" }
            InputField { id: newPwd1Field; Layout.fillWidth: true; th: root.th; echoMode: TextInput.Password; placeholderText: "请输入新密码（至少 4 位）" }
            InputField { id: newPwd2Field; Layout.fillWidth: true; th: root.th; echoMode: TextInput.Password; placeholderText: "请再输入一次新密码" }
            Text { id: pwdErrorText; visible: text !== ""; color: root.th.badFg; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: changePwdDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: "确认修改"
                    onClicked: {
                        if (newPwd1Field.text !== newPwd2Field.text) { pwdErrorText.text = "两次输入的新密码不一致"; return }
                        if (!root.miApi) return
                        var res = JSON.parse(root.miApi.changeAdminPassword(oldPwdField.text, newPwd1Field.text))
                        if (res.ok) { changePwdDialog.close(); root.toastRequested("管理员密码已修改") }
                        else pwdErrorText.text = res.error || "修改失败"
                    }
                }
            }
        }
    }
}
