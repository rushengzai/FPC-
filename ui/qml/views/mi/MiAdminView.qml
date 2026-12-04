import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 管理端工作台（仅单管理员密码登录后可见）：材料与参数字典 / 官方工艺模块 / 物料绑定 / 板类框架 / 客户规则 / 数据包导出与改密 */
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

    property int activeTab: 0 // 0=字典, 1=官方模块, 2=物料绑定, 3=板类框架, 4=客户规则
    property string selectedDictMode: "material" // "material" | "param"
    property string selectedTypeKey: "soft_board"
    property string selectedParamKey: "inks"

    // 官方模块编辑态
    property string editingModId: ""
    property var editingModSteps: []

    function deepClone(obj) { return JSON.parse(JSON.stringify(obj)) }

    function callApi(raw) {
        var res = JSON.parse(raw)
        if (!res.ok && res.error) toastRequested(res.error)
        return res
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

    function openOfficialModuleEditor(mod) {
        if (mod) {
            root.editingModId = mod.id || ""
            modNameField.text = mod.name || ""
            modCatField.text = mod.category || ""
            modAnchorField.text = mod.anchor_key || ""
            root.editingModSteps = deepClone(mod.steps || [])
        } else {
            root.editingModId = ""
            modNameField.text = ""
            modCatField.text = "通用工序"
            modAnchorField.text = ""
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
                th: root.th; implicitWidth: 96; text: "← 用户列表"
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
                    Pill { th: root.th; kind: "info"; label: "库版本 " + ((root.libraryData && root.libraryData.library_version) ? root.libraryData.library_version : "-") }
                }
                Text {
                    text: "维护官方材料字典、单/多行工艺模块、板类框架与客户规则；完成后导出 .mipack.json 下发客户端一键导入"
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
                th: root.th; primary: true; text: "导出官方数据包"
                onClicked: {
                    if (!root.miApi) return
                    var res = root.callApi(root.miApi.chooseAndExportPack())
                    if (res.ok && res.data && res.data.file_path)
                        root.toastRequested("官方数据包已导出：" + res.data.file_path)
                }
            }

            AppButton {
                th: root.th; text: "退出管理端"
                onClicked: root.requestLogout()
            }
        }

        /* ================= 5 个管理子页签 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS
            Repeater {
                model: [
                    { idx: 0, label: "1. 材料与参数字典" },
                    { idx: 1, label: "2. 官方工艺模块库" },
                    { idx: 2, label: "3. 物料 → 工艺绑定" },
                    { idx: 3, label: "4. 产品板类主框架" },
                    { idx: 4, label: "5. 客户规则与试算" }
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

            /* ---------- 0: 材料与参数字典 ---------- */
            RowLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; spacing: root.th.gapM

                Card {
                    th: root.th; Layout.preferredWidth: 250; Layout.fillHeight: true
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: root.th.gapM; spacing: root.th.gapS
                        RowLayout {
                            Layout.fillWidth: true; spacing: 4
                            Pill { th: root.th; kind: "ok"; label: "BOM材料库"; interactive: true; active: root.selectedDictMode === "material"; onClicked: root.selectedDictMode = "material" }
                            Pill { th: root.th; kind: "info"; label: "工艺/辅料字典"; interactive: true; active: root.selectedDictMode === "param"; onClicked: root.selectedDictMode = "param" }
                        }

                        ListView {
                            visible: root.selectedDictMode === "material"
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            model: root.materialTypes()
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                property bool active: root.selectedTypeKey === modelData.key
                                width: ListView.view.width - 4; implicitHeight: 40; radius: 8
                                color: active ? root.th.brandSoft : root.th.surfaceSubtle
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectedTypeKey = modelData.key }
                                RowLayout {
                                    anchors { fill: parent; leftMargin: 10; rightMargin: 8 }
                                    Text { Layout.fillWidth: true; text: modelData.name; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: active; elide: Text.ElideRight }
                                    Text { text: modelData.allow_multiple ? "多份" : "单份"; color: root.th.textTertiary; font.pixelSize: root.th.fsMicro }
                                }
                            }
                        }

                        ListView {
                            visible: root.selectedDictMode === "param"
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            model: [
                                { key: "inks", label: "油墨型号" },
                                { key: "immersion_gold", label: "沉镍金规格" },
                                { key: "aux_third_ops", label: "辅料加工工序" },
                                { key: "aux_files", label: "辅料文件/模具" },
                                { key: "aux_orientations", label: "辅料加工朝向" },
                                { key: "board_types", label: "产品板类" },
                                { key: "customer_levels", label: "客户级别" }
                            ]
                            delegate: Rectangle {
                                property bool active: root.selectedParamKey === modelData.key
                                width: ListView.view.width - 4; implicitHeight: 38; radius: 8
                                color: active ? root.th.brandSoft : root.th.surfaceSubtle
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.selectedParamKey = modelData.key }
                                Text { anchors { fill: parent; leftMargin: 10 } verticalAlignment: Text.AlignVCenter; text: modelData.label; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: active }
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
                                id: newDictValueField; Layout.fillWidth: true; implicitHeight: 36; th: root.th
                                placeholderText: root.selectedDictMode === "material" ? "输入新增官方材料型号全称..." : "输入新增字典选项值..."
                            }
                            AppButton {
                                th: root.th; primary: true; implicitWidth: 112; implicitHeight: 36; text: "+ 新增条目"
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
                                    if (res.ok) { newDictValueField.text = ""; root.toastRequested("已新增官方字典项") }
                                }
                            }
                        }

                        ListView {
                            id: dictItemsList
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            model: root.selectedDictMode === "material" ? root.materialsForSelectedType() : root.paramItemsForSelectedKey()
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                width: dictItemsList.width - 8; implicitHeight: 38; radius: 8
                                color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                                RowLayout {
                                    anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                    Text {
                                        Layout.fillWidth: true
                                        text: root.selectedDictMode === "material" ? (modelData.name || "") : (modelData.value || "")
                                        color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; elide: Text.ElideRight
                                    }
                                    AppButton {
                                        th: root.th; implicitWidth: 52; implicitHeight: 26; text: "删除"
                                        onClicked: {
                                            if (!root.miApi) return
                                            var res = root.selectedDictMode === "material"
                                                ? root.callApi(root.miApi.deleteOfficialMaterial(modelData.id))
                                                : root.callApi(root.miApi.deleteParamDictItem(modelData.id))
                                            if (res.ok) root.toastRequested("已删除字典项")
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            /* ---------- 1: 官方工艺模块库 ---------- */
            Card {
                th: root.th; Layout.fillWidth: true; Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: root.th.gapL; spacing: root.th.gapM
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: "官方工艺模块库（共 " + root.officialModules().length + " 个，支持单道工序与多行组合套装）"
                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true
                        }
                        AppButton { th: root.th; primary: true; text: "+ 新建官方模块"; onClicked: root.openOfficialModuleEditor(null) }
                    }
                    ListView {
                        id: offModList
                        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
                        model: root.officialModules()
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        delegate: Rectangle {
                            width: offModList.width - 8; implicitHeight: 54; radius: 8
                            color: root.th.surfaceSubtle; border.width: 1; border.color: root.th.border
                            RowLayout {
                                anchors { fill: parent; leftMargin: 12; rightMargin: 10 }
                                spacing: root.th.gapM
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 2
                                    RowLayout {
                                        spacing: 6
                                        Text { text: modelData.name || ""; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true }
                                        Pill { th: root.th; kind: "info"; label: (modelData.steps ? modelData.steps.length : 0) + " 道工序" }
                                        Text { visible: !!modelData.anchor_key; text: "锚点: " + modelData.anchor_key; color: root.th.textTertiary; font.pixelSize: root.th.fsMicro }
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        text: "[" + (modelData.category || "未分类") + "] ID: " + modelData.id
                                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro; elide: Text.ElideRight
                                    }
                                }
                                AppButton { th: root.th; implicitWidth: 64; implicitHeight: 30; text: "编辑"; onClicked: root.openOfficialModuleEditor(modelData) }
                                AppButton {
                                    th: root.th; implicitWidth: 64; implicitHeight: 30; text: "删除"
                                    onClicked: {
                                        if (!root.miApi) return
                                        var res = root.callApi(root.miApi.deleteOfficialModule(modelData.id))
                                        if (res.ok) root.toastRequested("已删除官方模块：" + modelData.name)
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

    /* ---- 官方工艺模块编辑器弹窗 ---- */
    ModalDialog {
        id: officialModuleDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 740
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text { text: root.editingModId ? "编辑官方工艺模块" : "新建官方工艺模块"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                InputField { id: modNameField; Layout.fillWidth: true; th: root.th; placeholderText: "模块名称" }
                InputField { id: modCatField; Layout.preferredWidth: 140; th: root.th; placeholderText: "分类" }
                InputField { id: modAnchorField; Layout.preferredWidth: 150; th: root.th; placeholderText: "锚点Key(如 enig)" }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "模块内工序行（支持多行套装）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                AppButton {
                    th: root.th; implicitWidth: 96; implicitHeight: 28; text: "+ 新增工序"
                    onClicked: {
                        var arr = root.deepClone(root.editingModSteps)
                        arr.push({ name: "", anchor_key: "", description: "", model_placeholder: false, file_suffix: "", extra_param: "", remark: "", sub_rows: [] })
                        root.editingModSteps = arr
                    }
                }
            }
            Flickable {
                Layout.fillWidth: true; Layout.preferredHeight: 260
                contentWidth: width; contentHeight: offModStepsCol.implicitHeight; clip: true
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                ColumnLayout {
                    id: offModStepsCol; width: parent.width - 8; spacing: 6
                    Repeater {
                        model: root.editingModSteps
                        delegate: RowLayout {
                            property int sIdx: index
                            Layout.fillWidth: true; spacing: 4
                            InputField {
                                Layout.preferredWidth: 105; implicitHeight: 32; th: root.th
                                text: modelData.name || ""; placeholderText: "工序名"
                                onEditingFinished: { var a = root.deepClone(root.editingModSteps); a[sIdx].name = text; root.editingModSteps = a }
                            }
                            InputField {
                                Layout.preferredWidth: 95; implicitHeight: 32; th: root.th
                                text: modelData.anchor_key || ""; placeholderText: "锚点Key"
                                onEditingFinished: { var a = root.deepClone(root.editingModSteps); a[sIdx].anchor_key = text.trim(); root.editingModSteps = a }
                            }
                            InputField {
                                Layout.fillWidth: true; implicitHeight: 32; th: root.th
                                text: modelData.description || ""; placeholderText: "工艺说明"
                                onEditingFinished: { var a = root.deepClone(root.editingModSteps); a[sIdx].description = text; root.editingModSteps = a }
                            }
                            InputField {
                                Layout.preferredWidth: 80; implicitHeight: 32; th: root.th
                                text: modelData.file_suffix || ""; placeholderText: "后缀"
                                onEditingFinished: { var a = root.deepClone(root.editingModSteps); a[sIdx].file_suffix = text; root.editingModSteps = a }
                            }
                            ToggleField {
                                th: root.th
                                checked: !!modelData.model_placeholder; valueText: "型号"
                                onToggled: { var a = root.deepClone(root.editingModSteps); a[sIdx].model_placeholder = checked; root.editingModSteps = a }
                            }
                            AppButton {
                                th: root.th; implicitWidth: 40; implicitHeight: 30; text: "删"; enabled: root.editingModSteps.length > 1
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
                    th: root.th; primary: true; text: "保存官方模块"
                    onClicked: {
                        if (!root.miApi) return
                        var res = root.callApi(root.miApi.saveOfficialModule(JSON.stringify({
                            id: root.editingModId,
                            name: modNameField.text.trim(),
                            category: modCatField.text.trim(),
                            anchor_key: modAnchorField.text.trim(),
                            steps: root.editingModSteps,
                            sort_order: 100
                        })))
                        if (res.ok) { officialModuleDialog.close(); root.toastRequested("已保存官方工艺模块") }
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
            InputField { id: oldPwdField; Layout.fillWidth: true; th: root.th; echoMode: TextInput.Password; placeholderText: "当前旧密码" }
            InputField { id: newPwd1Field; Layout.fillWidth: true; th: root.th; echoMode: TextInput.Password; placeholderText: "新密码（至少 4 位）" }
            InputField { id: newPwd2Field; Layout.fillWidth: true; th: root.th; echoMode: TextInput.Password; placeholderText: "再次确认新密码" }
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
