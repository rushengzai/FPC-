import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 管理端工作台（通俗易懂全中文版）：材料与选项库 / 标准工序模块 / 选材料自动加工序 / 产品默认流程 / 客户特殊要求 */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool darkMode: false
    property var libraryData: ({})

    signal toggleDarkMode(bool nextDark, var originItem)
    signal requestBackToClient()
    signal requestLogout()
    signal toastRequested(string message)

    property int activeTab: 0
    property string selectedDictMode: "material"
    property string selectedTypeKey: "soft_board"
    property string selectedParamKey: "inks"

    property string editingModId: ""
    property string editingModAnchorKey: ""
    property var editingModSteps: []

    function deepClone(obj) { return JSON.parse(JSON.stringify(obj)) }

    function callApi(raw) {
        var res = JSON.parse(raw)
        if (!res.ok && res.error) toastRequested(res.error)
        return res
    }

    function friendlyLibraryVersion() {
        var v = (root.libraryData && root.libraryData.library_version) ? String(root.libraryData.library_version) : ""
        if (!v || v === "seed-1.0")
            return "默认标准库"
        return v
    }

    function materialTypes() { return (libraryData && Array.isArray(libraryData.material_types)) ? libraryData.material_types : [] }
    function materialsForSelectedType() {
        var list = (libraryData && Array.isArray(libraryData.official_materials)) ? libraryData.official_materials : []
        var out = []
        for (var i = 0; i < list.length; i++) if (list[i].material_type_key === selectedTypeKey) out.push(list[i])
        return out
    }
    function paramItemsForSelectedKey() {
        var list = (libraryData && Array.isArray(libraryData.param_dict_items)) ? libraryData.param_dict_items : []
        var out = []
        for (var i = 0; i < list.length; i++) if (list[i].dict_key === selectedParamKey) out.push(list[i])
        return out
    }
    function officialModules() {
        var list = (libraryData && Array.isArray(libraryData.process_modules)) ? libraryData.process_modules : []
        var out = []
        for (var i = 0; i < list.length; i++) if (list[i].scope === "official") out.push(list[i])
        return out
    }

    function moduleStepsPreview(mod) {
        var st = (mod && Array.isArray(mod.steps)) ? mod.steps : []
        var names = []
        for (var i = 0; i < st.length; i++)
            names.push(st[i].name || "未命名工序")
        return names.join(" → ")
    }

    function openOfficialModuleEditor(mod) {
        if (mod) {
            root.editingModId = mod.id || ""
            root.editingModAnchorKey = mod.anchor_key || ""
            modNameField.text = mod.name || ""
            modCatField.text = mod.category || ""
            root.editingModSteps = deepClone(mod.steps || [])
        } else {
            root.editingModId = ""
            root.editingModAnchorKey = ""
            modNameField.text = ""
            modCatField.text = "常用工序"
            root.editingModSteps = [{
                name: "", anchor_key: "", description: "", model_placeholder: false,
                file_suffix: "", extra_param: "", remark: "", sub_rows: []
            }]
        }
        officialModuleDialog.open()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th.gapXl
        spacing: root.th.gapM

        /* ================= 顶栏 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            AppButton {
                th: root.th; implicitWidth: 108; text: "← 返回写卡"
                onClicked: root.requestBackToClient()
            }

            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                RowLayout {
                    spacing: root.th.gapS
                    Text {
                        text: "MI 工艺库管理端"
                        color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
                    }
                    Pill { th: root.th; kind: "warn"; label: "管理员模式" }
                    Pill { th: root.th; kind: "info"; label: root.friendlyLibraryVersion() }
                }
                Text {
                    text: "在这里维护公司标准材料、工序模块和客户要求；改完点右上角「导出工艺库文件」发给同事导入即可同步"
                    color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                }
            }

            ThemeSwitch {
                id: adminThemeSwitch; th: root.th; checked: root.darkMode
                onToggled: root.toggleDarkMode(checked, adminThemeSwitch)
            }

            AppButton {
                th: root.th; text: "修改密码"
                onClicked: { oldPwdField.text = ""; newPwd1Field.text = ""; newPwd2Field.text = ""; pwdErrorText.text = ""; changePwdDialog.open() }
            }

            AppButton {
                th: root.th; primary: true; text: "导出工艺库文件"
                onClicked: {
                    if (!root.miApi) return
                    var res = root.callApi(root.miApi.chooseAndExportPack())
                    if (res.ok && res.data && res.data.file_path)
                        root.toastRequested("工艺库文件已导出：" + res.data.file_path)
                }
            }

            AppButton {
                th: root.th; text: "退出管理端"
                onClicked: root.requestLogout()
            }
        }

        /* ================= 5 个大白话管理页签 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS
            Repeater {
                model: [
                    { idx: 0, label: "1. 材料与选项库" },
                    { idx: 1, label: "2. 标准工序模块" },
                    { idx: 2, label: "3. 选材料自动加工序" },
                    { idx: 3, label: "4. 产品默认流程" },
                    { idx: 4, label: "5. 客户特殊要求" }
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
            currentIndex: root.activeTab <= 1 ? root.activeTab : 2

            /* ---------- 0: 材料与选项库 ---------- */
            RowLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; spacing: root.th.gapM

                Card {
                    th: root.th; Layout.preferredWidth: 250; Layout.fillHeight: true
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: root.th.gapM; spacing: root.th.gapS
                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Pill { th: root.th; kind: "ok"; label: "原物料型号"; interactive: true; active: root.selectedDictMode === "material"; onClicked: root.selectedDictMode = "material" }
                            Pill { th: root.th; kind: "info"; label: "常用下拉选项"; interactive: true; active: root.selectedDictMode === "param"; onClicked: root.selectedDictMode = "param" }
                        }

                        ListView {
                            visible: root.selectedDictMode === "material"
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            model: root.materialTypes()
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                property bool active: root.selectedTypeKey === modelData.key
                                width: ListView.view.width - 4; implicitHeight: 42; radius: 8
                                color: active ? root.th.brandSoft : root.th.surfaceSubtle
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectedTypeKey = modelData.key }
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
                                color: active ? root.th.brandSoft : root.th.surfaceSubtle
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectedParamKey = modelData.key }
                                Text { anchors { fill: parent; leftMargin: 12 } verticalAlignment: Text.AlignVCenter; text: modelData.label; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: active }
                            }
                        }
                    }
                }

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
                                th: root.th; primary: true; implicitWidth: 112; implicitHeight: 38; text: "+ 添加"
                                onClicked: {
                                    var val = newDictValueField.text.trim()
                                    if (!val || !root.miApi) return
                                    var res
                                    if (root.selectedDictMode === "material") {
                                        res = root.callApi(root.miApi.saveOfficialMaterial(JSON.stringify({
                                            id: "", material_type_key: root.selectedTypeKey, name: val,
                                            default_spec: "", default_thickness: "", sort_order: root.materialsForSelectedType().length + 1
                                        })))
                                    } else {
                                        res = root.callApi(root.miApi.saveParamDictItem(JSON.stringify({
                                            id: "", dict_key: root.selectedParamKey, value: val,
                                            sort_order: root.paramItemsForSelectedKey().length + 1
                                        })))
                                    }
                                    if (res.ok) { newDictValueField.text = ""; root.toastRequested("已添加到标准库") }
                                }
                            }
                        }

                        ListView {
                            id: dictItemsList
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            model: root.selectedDictMode === "material" ? root.materialsForSelectedType() : root.paramItemsForSelectedKey()
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                width: dictItemsList.width - 8; implicitHeight: 42; radius: 8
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

            /* ---------- 1: 标准工序模块（彻底隐藏英文 ID 和锚点） ---------- */
            Card {
                th: root.th; Layout.fillWidth: true; Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: root.th.gapL; spacing: root.th.gapM
                    RowLayout {
                        Layout.fillWidth: true
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            Text {
                                text: "标准工序模块（共 " + root.officialModules().length + " 个）"
                                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
                            }
                            Text {
                                text: "既可以建单个工序，也可以把一组常用工序打包成套装（例如：贴PI补强 → 压合 → 烘烤 → 检查）供同事直接拖入"
                                color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                            }
                        }
                        AppButton { th: root.th; primary: true; text: "+ 新建工序模块"; onClicked: root.openOfficialModuleEditor(null) }
                    }
                    ListView {
                        id: offModList
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        model: root.officialModules()
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            width: offModList.width - 8; implicitHeight: 58; radius: 8
                            color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                            RowLayout {
                                anchors { fill: parent; leftMargin: 14; rightMargin: 10 }
                                spacing: root.th.gapM
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    RowLayout {
                                        spacing: 8
                                        Text { text: modelData.name || ""; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true }
                                        Pill { th: root.th; kind: "info"; label: (modelData.steps ? modelData.steps.length : 0) + " 道工序" }
                                        Pill { visible: !!(modelData.category); th: root.th; kind: "na"; label: modelData.category || "" }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "包含流程：" + root.moduleStepsPreview(modelData)
                                        color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; elide: Text.ElideRight
                                    }
                                }
                                AppButton { th: root.th; implicitWidth: 68; implicitHeight: 32; text: "编辑"; onClicked: root.openOfficialModuleEditor(modelData) }
                                AppButton {
                                    th: root.th; implicitWidth: 68; implicitHeight: 32; text: "删除"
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

            /* ---------- 2/3/4: 规则配置面板 ---------- */
            MiAdminRulesPane {
                Layout.fillWidth: true; Layout.fillHeight: true
                th: root.th
                miApi: root.miApi
                libraryData: root.libraryData
                mode: Math.max(0, root.activeTab - 2)
                onToastRequested: root.toastRequested(message)
            }
        }
    }

    /* ---- 标准工序模块编辑器弹窗（简化免填英文锚点） ---- */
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
