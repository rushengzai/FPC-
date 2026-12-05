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
    property var libraryCache: ({})
    property var doc: null
    property bool dirty: false

    signal toggleDarkMode(bool nextDark, var originItem)
    signal docModified(var updatedDoc)
    signal docMutatedInPlace()
    signal requestBack()
    signal requestSave(var updatedDoc)
    signal requestExportDocFile(var updatedDoc)
    signal requestExport(var updatedDoc)
    signal toastRequested(string message)

    property int activeTab: 0 // 0=表头与BOM, 1=主件流程, 2=辅料LOT卡, 3=变更履历与异常反馈单
    property int stepCountVersion: 0

    // 官方材料选型弹窗 & 临时手填材料弹窗状态
    property int pickerBomIndex: -1
    property string pickerTypeKey: ""
    property string pickerSearch: ""
    property string pickerGroupFilter: "__all__" // "__all__" | "__ungrouped__" | <groupId>
    property int customMatBomIndex: -1

    // 换料/增删料后主件流程同步确认弹窗态
    property var pendingSyncPlan: null
    property string pendingSyncTriggerLabel: ""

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

    function bomLibraryStatus(item) {
        if (!item || item.is_custom_material)
            return ""
        var typeKey = item.material_type_key || ""
        var typeMap = (libraryCache && libraryCache.materialTypeMap) ? libraryCache.materialTypeMap : null
        if (!typeMap || !typeMap[typeKey])
            return "missing_type"
        var matId = (item.material_id || "").trim()
        var matName = (item.material_name || "").trim()
        if (!matId && !matName)
            return ""
        var byId = (libraryCache && libraryCache.materialById) ? libraryCache.materialById : null
        if (matId && byId && byId[matId] && byId[matId].material_type_key === typeKey)
            return ""
        var byType = (libraryCache && libraryCache.materialsByType) ? libraryCache.materialsByType : null
        var list = (byType && Array.isArray(byType[typeKey])) ? byType[typeKey] : []
        for (var i = 0; i < list.length; i++) {
            if ((list[i].name || "").trim() === matName)
                return ""
        }
        return "missing_material"
    }

    function groupsForType(typeKey) {
        var byType = (libraryCache && libraryCache.groupsByType) ? libraryCache.groupsByType : null
        return (byType && Array.isArray(byType[typeKey])) ? byType[typeKey] : []
    }

    function groupNameById(gid) {
        if (!gid) return ""
        var map = (libraryCache && libraryCache.groupNameMap) ? libraryCache.groupNameMap : null
        return (map && map[gid]) ? map[gid] : ""
    }

    function materialRuleHint(mat) {
        if (!mat) return ""
        var mMap = (libraryCache && libraryCache.bindingCountByMaterial) ? libraryCache.bindingCountByMaterial : null
        if (mMap && mMap[mat.id] > 0)
            return "单型号工序"
        var gMap = (libraryCache && libraryCache.bindingCountByGroup) ? libraryCache.bindingCountByGroup : null
        if (mat.group_id && gMap && gMap[mat.group_id] > 0)
            return "分组工序"
        return ""
    }

    function officialMaterialsForType(typeKey, keyword, groupFilter) {
        var byType = (libraryCache && libraryCache.materialsByType) ? libraryCache.materialsByType : null
        var list = (byType && typeKey && Array.isArray(byType[typeKey]))
                   ? byType[typeKey]
                   : ((libraryData && Array.isArray(libraryData.official_materials)) ? libraryData.official_materials : [])
        var kw = (keyword || "").trim().toLowerCase()
        var gf = groupFilter || "__all__"
        var out = []
        for (var i = 0; i < list.length; i++) {
            var m = list[i]
            if (typeKey && m.material_type_key !== typeKey)
                continue
            var mg = m.group_id || ""
            if (gf === "__ungrouped__" && mg !== "")
                continue
            if (gf !== "__all__" && gf !== "__ungrouped__" && mg !== gf)
                continue
            if (kw && (m.name || "").toLowerCase().indexOf(kw) === -1)
                continue
            out.push(m)
        }
        return out
    }

    function formatModuleNames(list) {
        if (!Array.isArray(list) || list.length === 0)
            return ""
        var names = []
        for (var i = 0; i < list.length; i++)
            names.push("「" + (list[i].name || "未命名工序") + "」")
        return names.join("、")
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

    function applyBomChangeWithProcessSync(nextDoc, triggerLabel, fallbackToast) {
        var prevDoc = doc
        var oldBom = (prevDoc && Array.isArray(prevDoc.bom_items)) ? prevDoc.bom_items : []
        var newBom = Array.isArray(nextDoc.bom_items) ? nextDoc.bom_items : []
        if (miApi) {
            var auxRes = JSON.parse(miApi.syncAuxCards(JSON.stringify(nextDoc)))
            if (auxRes.ok && auxRes.data)
                nextDoc.aux_cards = auxRes.data
            var planRes = JSON.parse(miApi.planMaterialProcessSync(
                JSON.stringify(prevDoc || nextDoc),
                JSON.stringify(oldBom),
                JSON.stringify(newBom)
            ))
            if (planRes.ok && planRes.data) {
                if (planRes.data.has_changes) {
                    docModified(nextDoc)
                    root.pendingSyncPlan = planRes.data
                    root.pendingSyncTriggerLabel = triggerLabel || "调整材料"
                    processSyncDialog.open()
                    return
                }
                if (Array.isArray(planRes.data.process_steps))
                    nextDoc.process_steps = planRes.data.process_steps
            } else if (!planRes.ok && planRes.error) {
                toastRequested(planRes.error)
            }
        }
        docModified(nextDoc)
        if (fallbackToast)
            toastRequested(fallbackToast)
    }

    // 空白点击焦点吸收器
    Item { id: editorFocusSink }

    function mutateHeaderInPlace(field, value) {
        if (!doc || !doc.header) return
        if (doc.header[field] === value) return
        doc.header[field] = value
        docMutatedInPlace()
    }

    function mutateBomFieldInPlace(idx, field, value) {
        if (!doc || !Array.isArray(doc.bom_items) || idx < 0 || idx >= doc.bom_items.length) return
        if (doc.bom_items[idx][field] === value) return
        doc.bom_items[idx][field] = value
        docMutatedInPlace()
    }

    function updateHeaderField(field, value) {
        if (!doc) return
        var next = deepClone(doc)
        next.header[field] = value
        docModified(next)
    }

    function sharedModelsList() {
        return (doc && doc.header && Array.isArray(doc.header.shared_models)) ? doc.header.shared_models : []
    }

    function allModelNumbers() {
        if (!doc || !doc.header) return []
        var out = []
        var mainNo = String(doc.header.model_no || "").trim()
        if (mainNo) out.push(mainNo)
        var list = sharedModelsList()
        for (var i = 0; i < list.length; i++) {
            var m = String(list[i].model_no || "").trim()
            if (m && out.indexOf(m) === -1) out.push(m)
        }
        return out
    }

    function inlineModels() {
        return allModelNumbers().join(" / ")
    }

    function inlineCustomers() {
        if (!doc || !doc.header) return ""
        var out = []
        var mainC = String(doc.header.customer_name || "").trim()
        if (mainC) out.push(mainC)
        var list = sharedModelsList()
        for (var i = 0; i < list.length; i++) {
            var c = String(list[i].customer_name || "").trim()
            if (c && out.indexOf(c) === -1) out.push(c)
        }
        return out.join(" / ")
    }

    function addSharedModel() {
        if (!doc) return
        var next = deepClone(doc)
        if (!Array.isArray(next.header.shared_models))
            next.header.shared_models = []
        next.header.shared_models.push({ model_no: "", customer_name: "" })
        docModified(next)
    }

    function updateSharedModel(idx, field, value) {
        if (!doc) return
        var next = deepClone(doc)
        if (!Array.isArray(next.header.shared_models) || idx < 0 || idx >= next.header.shared_models.length)
            return
        next.header.shared_models[idx][field] = String(value || "").trim()
        docModified(next)
    }

    function removeSharedModel(idx) {
        if (!doc) return
        var next = deepClone(doc)
        if (!Array.isArray(next.header.shared_models) || idx < 0 || idx >= next.header.shared_models.length)
            return
        next.header.shared_models.splice(idx, 1)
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
        if (!findMaterialType(next.bom_items[idx].material_type_key) && mat.material_type_key)
            next.bom_items[idx].material_type_key = mat.material_type_key
        next.bom_items[idx].material_id = mat.id || ""
        next.bom_items[idx].material_name = mat.name || ""
        next.bom_items[idx].is_custom_material = false
        if (mat.default_spec && !next.bom_items[idx].spec_type)
            next.bom_items[idx].spec_type = mat.default_spec
        if (mat.default_thickness && !next.bom_items[idx].thickness)
            next.bom_items[idx].thickness = mat.default_thickness
        applyBomChangeWithProcessSync(next, "切换「" + (next.bom_items[idx].display_name || "材料") + "」型号", "")
    }

    function applyCustomMaterial(idx, customText) {
        if (!doc || idx < 0 || idx >= doc.bom_items.length) return
        var trimmed = (customText || "").trim()
        if (!trimmed) {
            toastRequested("临时材料型号不能为空")
            return
        }
        var next = deepClone(doc)
        next.bom_items[idx].material_id = ""
        next.bom_items[idx].material_name = trimmed
        next.bom_items[idx].is_custom_material = true
        applyBomChangeWithProcessSync(
            next,
            "将「" + (next.bom_items[idx].display_name || "材料") + "」改为临时材料",
            "已录入临时材料（仅当前 MI 生效，不写入官方字典）"
        )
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
        var defaultMats = officialMaterialsForType(typeKey, "", "__all__")
        var firstMat = defaultMats.length > 0 ? defaultMats[0] : null
        var dispName = nextInstance > 1 ? (t.name + nextInstance) : t.name
        next.bom_items.push({
            uid: genUid("bom"),
            material_type_key: t.key,
            material_id: firstMat ? (firstMat.id || "") : "",
            display_name: dispName,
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
        applyBomChangeWithProcessSync(
            next,
            "添加物料「" + dispName + "」",
            "已添加物料「" + dispName + "」并同步辅料 LOT 卡"
        )
    }

    function removeBomRow(idx) {
        if (!doc || !Array.isArray(doc.bom_items) || idx < 0 || idx >= doc.bom_items.length) return
        var next = deepClone(doc)
        var removed = next.bom_items.splice(idx, 1)[0]
        var label = removed.display_name || ""
        applyBomChangeWithProcessSync(
            next,
            "移除物料「" + label + "」",
            "已移除物料「" + label + "」并同步更新辅料 LOT 卡"
        )
    }

    function openMaterialPicker(bomIdx, typeKey) {
        root.pickerBomIndex = bomIdx
        root.pickerTypeKey = typeKey
        root.pickerSearch = ""
        root.pickerGroupFilter = "__all__"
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

    /* 全编辑页空白处点击自动清除输入框焦点 */
    MouseArea {
        anchors.fill: parent
        z: -1
        onPressed: editorFocusSink.forceActiveFocus()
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
                        text: root.inlineModels() || "未命名 MI"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsSection
                        font.bold: true
                        elide: Text.ElideRight
                        Layout.maximumWidth: 460
                    }
                    Pill {
                        th: root.th
                        visible: root.allModelNumbers().length > 1
                        kind: "info"
                        label: "共用 MI · " + root.allModelNumbers().length + " 个型号"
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
                          "    客户名称：" + (root.inlineCustomers() || "-")
                    color: root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                    elide: Text.ElideRight
                    Layout.fillWidth: true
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
                text: "导出 MI 文件"
                enabled: !!root.doc
                onClicked: root.requestExportDocFile(root.doc)
            }

            AppButton {
                th: root.th
                primary: true
                text: "导出 Excel 流程卡"
                enabled: !!root.doc
                onClicked: root.requestExport(root.doc)
            }
        }

        /* ================= 4 页签切换条 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            Repeater {
                model: [0, 1, 2, 3]
                delegate: AppButton {
                    th: root.th
                    primary: root.activeTab === modelData
                    text: {
                        var _v = root.stepCountVersion
                        if (modelData === 0) return "1. 表头与 BOM（" + ((root.doc && root.doc.bom_items) ? root.doc.bom_items.length : 0) + "）"
                        if (modelData === 1) return "2. 主件流程（" + ((root.doc && root.doc.process_steps) ? root.doc.process_steps.length : 0) + " 序）"
                        if (modelData === 2) return "3. 辅料 LOT 卡（" + ((root.doc && root.doc.aux_cards) ? root.doc.aux_cards.length : 0) + " 张）"
                        return "4. 变更履历与异常反馈单"
                    }
                    onClicked: root.activeTab = modelData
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
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                MouseArea {
                    anchors.fill: parent
                    z: -1
                    onPressed: editorFocusSink.forceActiveFocus()
                }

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
                                        onTextChanged: if (activeFocus) root.mutateHeaderInPlace("model_no", text.trim())
                                        onEditingFinished: if (root.doc) root.updateHeaderField("model_no", text.trim())
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "产品板类"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.board_type || "") : ""
                                        onTextChanged: if (activeFocus) root.mutateHeaderInPlace("board_type", text.trim())
                                        onEditingFinished: if (root.doc) root.updateHeaderField("board_type", text.trim())
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "客户编码"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.customer_code || "") : ""
                                        onTextChanged: if (activeFocus) root.mutateHeaderInPlace("customer_code", text.trim())
                                        onEditingFinished: if (root.doc) root.updateHeaderField("customer_code", text.trim())
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "客户名称"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: root.doc ? (root.doc.header.customer_name || "") : ""
                                        onTextChanged: if (activeFocus) root.mutateHeaderInPlace("customer_name", text)
                                        onEditingFinished: if (root.doc) root.updateHeaderField("customer_name", text)
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "客户级别"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    MiSelect {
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
                                    MiSelect {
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
                                    MiSelect {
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
                                        onTextChanged: if (activeFocus) root.mutateHeaderInPlace("rohs_hf", text)
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "批号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.lot_no || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("lot_no", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "卡号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.card_no || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("card_no", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "订单数量 / 下料数量"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    RowLayout {
                                        spacing: 4
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "订单"; text: root.doc ? (root.doc.header.order_qty || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("order_qty", text) }
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "下料"; text: root.doc ? (root.doc.header.cut_qty || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("cut_qty", text) }
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "交货数量 / 交货日期"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    RowLayout {
                                        spacing: 4
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "交货量"; text: root.doc ? (root.doc.header.delivery_qty || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("delivery_qty", text) }
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "日期"; text: root.doc ? (root.doc.header.delivery_date || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("delivery_date", text) }
                                    }
                                }

                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "编制 / 日期"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    RowLayout {
                                        spacing: 4
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "编制"; text: root.doc ? (root.doc.header.author || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("author", text) }
                                        InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; placeholderText: "日期"; text: root.doc ? (root.doc.header.author_date || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("author_date", text) }
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "审核"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.reviewer || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("reviewer", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "核准"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.approver || "") : ""; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("approver", text) }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 3
                                    Text { text: "文件编号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                    InputField { Layout.fillWidth: true; implicitHeight: 34; th: root.th; text: root.doc ? (root.doc.header.doc_code || "XYTD-QW-BD-68") : "XYTD-QW-BD-68"; onTextChanged: if (activeFocus) root.mutateHeaderInPlace("doc_code", text) }
                                }
                            }

                            /* 共用型号与客户名称管理条 */
                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: sharedHeaderCol.implicitHeight + root.th.gapM * 2
                                radius: root.th.radiusControl
                                color: root.th.surfaceSubtle
                                border.width: 1
                                border.color: root.th.border

                                ColumnLayout {
                                    id: sharedHeaderCol
                                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                                    spacing: root.th.gapS

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: root.th.gapS
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 2
                                            Text {
                                                text: root.sharedModelsList().length > 0
                                                      ? ("共用型号（已添加 " + root.sharedModelsList().length + " 个，共 " + root.allModelNumbers().length + " 个型号合写在同一张流程卡）")
                                                      : "多个型号共用同一份 MI（工艺完全一样，仅型号和客户名称不同）"
                                                color: root.th.textPrimary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsBodySmall
                                                font.bold: true
                                            }
                                            Text {
                                                text: "导出 Excel 时：表头自动并列展示全部型号与客户名称，工序与辅料卡里的窄料号栏自动按行竖排、绝不断字"
                                                color: root.th.textTertiary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsCaption
                                                elide: Text.ElideRight
                                                Layout.fillWidth: true
                                            }
                                        }
                                        AppButton {
                                            th: root.th
                                            implicitWidth: 126
                                            implicitHeight: 32
                                            text: "+ 添加共用型号"
                                            onClicked: root.addSharedModel()
                                        }
                                    }

                                    Repeater {
                                        model: root.sharedModelsList()
                                        delegate: RowLayout {
                                            property int sIdx: index
                                            Layout.fillWidth: true
                                            spacing: root.th.gapS
                                            Text {
                                                Layout.preferredWidth: 56
                                                text: "共用 " + (sIdx + 1)
                                                color: root.th.textSecondary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsCaption
                                                font.bold: true
                                            }
                                            InputField {
                                                Layout.fillWidth: true
                                                implicitHeight: 34
                                                th: root.th
                                                text: modelData.model_no || ""
                                                placeholderText: "输入共用生产型号（如 2S43463A0）"
                                                onTextChanged: {
                                                    if (activeFocus && root.doc && root.doc.header && Array.isArray(root.doc.header.shared_models) && root.doc.header.shared_models[sIdx]) {
                                                        root.doc.header.shared_models[sIdx].model_no = text.trim()
                                                        root.docMutatedInPlace()
                                                    }
                                                }
                                                onEditingFinished: if (text.trim() !== (modelData.model_no || "")) root.updateSharedModel(sIdx, "model_no", text)
                                            }
                                            InputField {
                                                Layout.fillWidth: true
                                                implicitHeight: 34
                                                th: root.th
                                                text: modelData.customer_name || ""
                                                placeholderText: "对应客户名称（与主客户相同时可留空）"
                                                onTextChanged: {
                                                    if (activeFocus && root.doc && root.doc.header && Array.isArray(root.doc.header.shared_models) && root.doc.header.shared_models[sIdx]) {
                                                        root.doc.header.shared_models[sIdx].customer_name = text.trim()
                                                        root.docMutatedInPlace()
                                                    }
                                                }
                                                onEditingFinished: if (text.trim() !== (modelData.customer_name || "")) root.updateSharedModel(sIdx, "customer_name", text)
                                            }
                                            AppButton {
                                                th: root.th
                                                implicitWidth: 50
                                                implicitHeight: 34
                                                text: "删"
                                                onClicked: root.removeSharedModel(sIdx)
                                            }
                                        }
                                    }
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
                                    id: bomCard
                                    property int bIdx: index
                                    property var matType: root.findMaterialType(modelData.material_type_key)
                                    property string missingState: root.bomLibraryStatus(modelData)
                                    Layout.fillWidth: true
                                    implicitHeight: bomRowCol.implicitHeight + root.th.gapM * 2
                                    radius: root.th.radiusControl
                                    color: root.th.surfaceSubtle
                                    border.width: 1
                                    border.color: (modelData.is_custom_material || bomCard.missingState !== "") ? root.th.warnFg : root.th.border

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
                                                    onClicked: root.openMaterialPicker(bIdx, bomCard.matType ? modelData.material_type_key : "")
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
                                                    Pill {
                                                        visible: !modelData.is_custom_material && bomCard.missingState !== ""
                                                        th: root.th
                                                        kind: "warn"
                                                        label: bomCard.missingState === "missing_type" ? "种类不在当前库" : "不在当前工艺库"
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
                                                        text: bomCard.missingState !== "" ? "▾ 换标准料" : "▾ 选型"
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
                                                onTextChanged: if (activeFocus) root.mutateBomFieldInPlace(bIdx, "spec_type", text)
                                            }
                                            InputField {
                                                Layout.preferredWidth: 100; implicitHeight: 30; th: root.th
                                                text: modelData.thickness || ""; placeholderText: "厚度/型号"
                                                onTextChanged: if (activeFocus) root.mutateBomFieldInPlace(bIdx, "thickness", text)
                                            }
                                            InputField {
                                                Layout.preferredWidth: 180; implicitHeight: 30; th: root.th
                                                text: modelData.panel_size || ""; placeholderText: "生产板/开料尺寸"
                                                onTextChanged: if (activeFocus) root.mutateBomFieldInPlace(bIdx, "panel_size", text)
                                            }
                                            InputField {
                                                Layout.preferredWidth: 180; implicitHeight: 30; th: root.th
                                                text: modelData.unit_usage || ""; placeholderText: "单元数/PNL 或条数"
                                                onTextChanged: if (activeFocus) root.mutateBomFieldInPlace(bIdx, "unit_usage", text)
                                            }
                                            InputField {
                                                Layout.fillWidth: true; implicitHeight: 30; th: root.th
                                                text: modelData.remark || ""; placeholderText: "备注"
                                                onTextChanged: if (activeFocus) root.mutateBomFieldInPlace(bIdx, "remark", text)
                                            }
                                            Pill {
                                                visible: !!modelData.has_lot_card
                                                th: root.th
                                                kind: "info"
                                                label: "自动出辅料卡"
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
                hostHeight: root.hostHeight
                libraryData: root.libraryData
                libraryCache: root.libraryCache
                modelNo: root.inlineModels()
                steps: (root.doc && Array.isArray(root.doc.process_steps)) ? root.doc.process_steps : []
                onStepsChangedRequested: {
                    if (!root.doc) return
                    var next = root.deepClone(root.doc)
                    next.process_steps = nextSteps
                    root.docModified(next)
                }
                onStepsMutatedInPlace: {
                    root.stepCountVersion += 1
                    root.docMutatedInPlace()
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
                modelNo: root.inlineModels()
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
            /* 按材料分组快速筛选（该材料大类存在分组时自动出现） */
            Flow {
                visible: root.groupsForType(root.pickerTypeKey).length > 0
                Layout.fillWidth: true
                spacing: 6

                Rectangle {
                    id: pickAllChip
                    property bool active: root.pickerGroupFilter === "__all__"
                    implicitWidth: pickAllText.implicitWidth + 18
                    implicitHeight: 28
                    radius: 14
                    color: active ? root.th.brandSoft : root.th.surfaceSubtle
                    border.width: active ? 1.5 : 1
                    border.color: active ? root.th.brand : root.th.border
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.pickerGroupFilter = "__all__" }
                    Text {
                        id: pickAllText
                        anchors.centerIn: parent
                        text: "全部"
                        color: pickAllChip.active ? root.th.brand : root.th.textPrimary
                        font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: pickAllChip.active
                    }
                }

                Repeater {
                    model: root.groupsForType(root.pickerTypeKey)
                    delegate: Rectangle {
                        id: pickGrpChip
                        property bool active: root.pickerGroupFilter === modelData.id
                        implicitWidth: pickGrpText.implicitWidth + 18
                        implicitHeight: 28
                        radius: 14
                        color: active ? root.th.brandSoft : root.th.surfaceSubtle
                        border.width: active ? 1.5 : 1
                        border.color: active ? root.th.brand : root.th.border
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.pickerGroupFilter = modelData.id }
                        Text {
                            id: pickGrpText
                            anchors.centerIn: parent
                            text: modelData.name || ""
                            color: pickGrpChip.active ? root.th.brand : root.th.textPrimary
                            font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: pickGrpChip.active
                        }
                    }
                }

                Rectangle {
                    id: pickUngChip
                    property bool active: root.pickerGroupFilter === "__ungrouped__"
                    implicitWidth: pickUngText.implicitWidth + 18
                    implicitHeight: 28
                    radius: 14
                    color: active ? root.th.brandSoft : root.th.surfaceSubtle
                    border.width: active ? 1.5 : 1
                    border.color: active ? root.th.brand : root.th.border
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.pickerGroupFilter = "__ungrouped__" }
                    Text {
                        id: pickUngText
                        anchors.centerIn: parent
                        text: "未分组"
                        color: pickUngChip.active ? root.th.brand : root.th.textSecondary
                        font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: pickUngChip.active
                    }
                }
            }
            ListView {
                id: pickerListView
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 4
                boundsBehavior: Flickable.StopAtBounds
                model: root.officialMaterialsForType(root.pickerTypeKey, root.pickerSearch, root.pickerGroupFilter)
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                delegate: Rectangle {
                    id: pickRow
                    property string grpLabel: root.groupNameById(modelData.group_id)
                    property string ruleTag: root.materialRuleHint(modelData)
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
                            var idx = root.pickerBomIndex
                            materialPickerDialog.close()
                            root.applyOfficialMaterial(idx, modelData)
                        }
                    }
                    RowLayout {
                        anchors { fill: parent; leftMargin: 12; rightMargin: 10 }
                        spacing: 6
                        Text {
                            Layout.fillWidth: true
                            text: modelData.name || ""
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsBodySmall
                            elide: Text.ElideRight
                        }
                        Pill {
                            visible: pickRow.grpLabel !== ""
                            th: root.th
                            kind: "info"
                            label: pickRow.grpLabel
                        }
                        Pill {
                            visible: pickRow.ruleTag !== ""
                            th: root.th
                            kind: "ok"
                            label: pickRow.ruleTag
                        }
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

    /* ---- 换料 / 增删料后主件流程同步确认弹窗 ---- */
    ModalDialog {
        id: processSyncDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 500
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "该材料对应的自动工序有变化，是否同步更新主件流程？"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            Text {
                Layout.fillWidth: true
                text: "触发操作：" + (root.pendingSyncTriggerLabel || "调整 BOM 材料")
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: syncDetailCol.implicitHeight + root.th.gapM * 2
                radius: root.th.radiusControl
                color: root.th.surfaceSubtle
                border.width: 1
                border.color: root.th.border
                ColumnLayout {
                    id: syncDetailCol
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                    spacing: 6
                    Text {
                        visible: !!(root.pendingSyncPlan && Array.isArray(root.pendingSyncPlan.added_modules) && root.pendingSyncPlan.added_modules.length > 0)
                        Layout.fillWidth: true
                        text: "+ 将自动新增：" + root.formatModuleNames(root.pendingSyncPlan ? root.pendingSyncPlan.added_modules : [])
                        color: root.th.okFg
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                        font.bold: true
                        wrapMode: Text.WordWrap
                    }
                    Text {
                        visible: !!(root.pendingSyncPlan && Array.isArray(root.pendingSyncPlan.removed_modules) && root.pendingSyncPlan.removed_modules.length > 0)
                        Layout.fillWidth: true
                        text: "- 将自动移除：" + root.formatModuleNames(root.pendingSyncPlan ? root.pendingSyncPlan.removed_modules : [])
                        color: root.th.warnFg
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                        font.bold: true
                        wrapMode: Text.WordWrap
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: "说明：仅调整由该材料自动带入的工序，绝不会影响板类默认工序、客户专属要求或您手工添加的工序。"
                color: root.th.textTertiary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton {
                    th: root.th
                    text: "保持原流程不动"
                    onClicked: {
                        root.pendingSyncPlan = null
                        processSyncDialog.close()
                        root.toastRequested("已更新材料，主件流程保持不变")
                    }
                }
                AppButton {
                    th: root.th
                    primary: true
                    text: "同步更新主件流程"
                    onClicked: {
                        if (root.doc && root.pendingSyncPlan && Array.isArray(root.pendingSyncPlan.process_steps)) {
                            var next = root.deepClone(root.doc)
                            next.process_steps = root.pendingSyncPlan.process_steps
                            root.docModified(next)
                            root.toastRequested("主件流程已同步：" + (root.pendingSyncPlan.summary || "更新完成"))
                        }
                        root.pendingSyncPlan = null
                        processSyncDialog.close()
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
