import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiAlignUtil.js" as AlignUtil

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

    // 材料分组与三级绑定聚焦态
    property string selectedGroupFilter: "__all__" // "__all__" | "__ungrouped__" | <groupId>
    property string focusedMaterialId: "" // 非空时顶部绑定区切换为该单个型号专属配置
    property string materialSearchText: ""

    // 分组新建 / 改名 / 删除弹窗态
    property string editingGroupId: ""
    property string pendingDeleteGroupId: ""
    property string pendingDeleteGroupName: ""
    property int pendingDeleteGroupMatCount: 0

    // 批量归组弹窗态
    property string batchSearchText: ""
    property string batchTargetGroupKey: "__ungrouped__"
    property var batchSelectedMap: ({})
    property int batchVersion: 0

    // 原物料种类 / 下拉选项种类 弹窗态
    property string editingMatTypeKey: ""
    property bool editingMatTypeMulti: true
    property bool editingMatTypeLot: false
    property string pendingDeleteMatTypeKey: ""
    property string pendingDeleteMatTypeName: ""
    property string editingParamCatKey: ""
    property bool editingParamCatBuiltin: false
    property string pendingDeleteParamCatKey: ""
    property int adminDescEditStepIdx: -1
    property string pendingLeaveAction: "" // "back" | "logout"
    property string pendingDeleteParamCatLabel: ""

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

    function currentGroups() {
        var byType = (libraryCache && libraryCache.groupsByType) ? libraryCache.groupsByType : null
        return (byType && Array.isArray(byType[selectedTypeKey])) ? byType[selectedTypeKey] : []
    }

    function currentGroupObj() {
        if (selectedGroupFilter === "__all__" || selectedGroupFilter === "__ungrouped__")
            return null
        var map = (libraryCache && libraryCache.groupById) ? libraryCache.groupById : null
        return (map && map[selectedGroupFilter]) ? map[selectedGroupFilter] : null
    }

    function focusedMaterialObj() {
        if (!focusedMaterialId)
            return null
        var map = (libraryCache && libraryCache.materialById) ? libraryCache.materialById : null
        return (map && map[focusedMaterialId]) ? map[focusedMaterialId] : null
    }

    function groupName(gid) {
        if (!gid) return "未分组"
        var map = (libraryCache && libraryCache.groupNameMap) ? libraryCache.groupNameMap : null
        return (map && map[gid]) ? map[gid] : "未分组"
    }

    function groupSelectOptions() {
        var out = [{ key: "__ungrouped__", label: "未分组" }]
        var list = currentGroups()
        for (var i = 0; i < list.length; i++)
            out.push({ key: list[i].id, label: list[i].name })
        return out
    }

    function countMaterialsInGroup(gid) {
        var mats = currentMaterials()
        var total = 0
        for (var i = 0; i < mats.length; i++) {
            var mg = mats[i].group_id || ""
            if (gid === "__all__")
                total += 1
            else if (gid === "__ungrouped__") {
                if (!mg) total += 1
            } else if (mg === gid) {
                total += 1
            }
        }
        return total
    }

    function filteredMaterials() {
        var mats = currentMaterials()
        var kw = (materialSearchText || "").trim().toLowerCase()
        var out = []
        for (var i = 0; i < mats.length; i++) {
            var m = mats[i]
            var mg = m.group_id || ""
            if (selectedGroupFilter === "__ungrouped__" && mg !== "")
                continue
            if (selectedGroupFilter !== "__all__" && selectedGroupFilter !== "__ungrouped__" && mg !== selectedGroupFilter)
                continue
            if (kw && (m.name || "").toLowerCase().indexOf(kw) === -1)
                continue
            out.push(m)
        }
        return out
    }

    function activeScopeInfo() {
        var typeObj = currentTypeObj()
        var typeName = typeObj ? typeObj.name : ""
        var matObj = focusedMaterialObj()
        if (matObj) {
            return {
                scopeType: "material",
                targetId: matObj.id,
                title: "仅对「" + matObj.name + "」自动加入的工序",
                badgeKind: "ok",
                badgeText: "最高优先 · 覆盖分组与全部",
                emptyHint: "当前未给该型号单绑工序（系统会自动使用所在分组或全部的默认工序）",
                isMaterialFocused: true
            }
        }
        var grpObj = currentGroupObj()
        if (grpObj) {
            return {
                scopeType: "group",
                targetId: grpObj.id,
                title: "对「" + grpObj.name + "」整组自动加入的工序",
                badgeKind: "info",
                badgeText: "整组优先 · 覆盖全部默认",
                emptyHint: "当前未给该分组绑工序（组内材料会自动使用「全部」的默认工序）",
                isMaterialFocused: false
            }
        }
        return {
            scopeType: "type",
            targetId: "",
            title: "对全部「" + typeName + "」自动加入的工序（默认兜底）",
            badgeKind: "warn",
            badgeText: "全部兜底 · 未设单绑/组绑时生效",
            emptyHint: "当前未设置默认自动加工序（勾选此材料时不会自动插入额外工序）",
            isMaterialFocused: false
        }
    }

    function activeBindings() {
        var scope = activeScopeInfo()
        var map = (libraryCache && libraryCache.bindingsByScope) ? libraryCache.bindingsByScope : null
        var key = selectedTypeKey + "|" + scope.scopeType + "|" + scope.targetId
        return (map && Array.isArray(map[key])) ? map[key] : []
    }

    function typeBindCount(typeKey) {
        var map = (libraryCache && libraryCache.bindingCountByType) ? libraryCache.bindingCountByType : null
        return (map && map[typeKey]) ? map[typeKey] : 0
    }

    function groupBindCount(groupId) {
        var map = (libraryCache && libraryCache.bindingCountByGroup) ? libraryCache.bindingCountByGroup : null
        return (map && map[groupId]) ? map[groupId] : 0
    }

    function materialBindCount(matId) {
        var map = (libraryCache && libraryCache.bindingCountByMaterial) ? libraryCache.bindingCountByMaterial : null
        return (map && map[matId]) ? map[matId] : 0
    }

    function switchMaterialType(nextKey) {
        selectedTypeKey = nextKey
        selectedGroupFilter = "__all__"
        focusedMaterialId = ""
        materialSearchText = ""
        matSearchInput.text = ""
    }

    function openCreateGroupDialog() {
        editingGroupId = ""
        groupNameInput.text = ""
        groupEditDialog.open()
        groupNameInput.forceActiveFocus()
    }

    function openRenameGroupDialog(grp) {
        if (!grp) return
        editingGroupId = grp.id || ""
        groupNameInput.text = grp.name || ""
        groupEditDialog.open()
        groupNameInput.forceActiveFocus()
    }

    function openDeleteGroupDialog(grp) {
        if (!grp) return
        pendingDeleteGroupId = grp.id || ""
        pendingDeleteGroupName = grp.name || ""
        pendingDeleteGroupMatCount = countMaterialsInGroup(grp.id)
        groupDeleteDialog.open()
    }

    function openBatchGroupDialog() {
        var groups = currentGroups()
        batchSearchText = ""
        batchSearchInput.text = ""
        batchSelectedMap = ({})
        batchVersion += 1
        if (selectedGroupFilter !== "__all__" && selectedGroupFilter !== "__ungrouped__")
            batchTargetGroupKey = selectedGroupFilter
        else if (groups.length > 0)
            batchTargetGroupKey = groups[0].id
        else
            batchTargetGroupKey = "__ungrouped__"
        batchGroupDialog.open()
        batchSearchInput.forceActiveFocus()
    }

    function batchFilteredMaterials() {
        var mats = currentMaterials()
        var kw = (batchSearchText || "").trim().toLowerCase()
        var out = []
        for (var i = 0; i < mats.length; i++) {
            var m = mats[i]
            if (kw && (m.name || "").toLowerCase().indexOf(kw) === -1)
                continue
            out.push(m)
        }
        return out
    }

    function isBatchSelected(matId) {
        var dummy = batchVersion
        return !!(batchSelectedMap && batchSelectedMap[matId])
    }

    function toggleBatchSelect(matId) {
        var next = deepClone(batchSelectedMap || {})
        if (next[matId]) delete next[matId]
        else next[matId] = true
        batchSelectedMap = next
        batchVersion += 1
    }

    function batchSelectedIds() {
        var dummy = batchVersion
        var ids = []
        var map = batchSelectedMap || {}
        for (var k in map) {
            if (map.hasOwnProperty(k) && map[k])
                ids.push(k)
        }
        return ids
    }

    function selectAllBatchFiltered(flag) {
        var next = deepClone(batchSelectedMap || {})
        var list = batchFilteredMaterials()
        for (var i = 0; i < list.length; i++) {
            if (flag) next[list[i].id] = true
            else delete next[list[i].id]
        }
        batchSelectedMap = next
        batchVersion += 1
    }

    function assignSingleMaterialGroup(matObj, targetKey) {
        if (!root.miApi || !matObj) return
        var nextGroupId = (targetKey === "__ungrouped__") ? "" : (targetKey || "")
        if ((matObj.group_id || "") === nextGroupId) return
        var res = root.callApi(root.miApi.saveOfficialMaterial(JSON.stringify({
            id: matObj.id,
            material_type_key: matObj.material_type_key,
            name: matObj.name,
            group_id: nextGroupId,
            default_spec: matObj.default_spec || "",
            default_thickness: matObj.default_thickness || "",
            sort_order: matObj.sort_order || 0
        })))
        if (res.ok) {
            root.toastRequested(nextGroupId ? ("已移入「" + groupName(nextGroupId) + "」分组") : "已移回未分组")
        }
    }

    function currentParamItems() {
        var byKey = (libraryCache && libraryCache.paramItemsByKey) ? libraryCache.paramItemsByKey : null
        return (byKey && Array.isArray(byKey[selectedParamKey])) ? byKey[selectedParamKey] : []
    }

    function paramCategories() {
        return (libraryCache && Array.isArray(libraryCache.paramCategories)) ? libraryCache.paramCategories : []
    }

    function currentParamCategory() {
        var map = (libraryCache && libraryCache.paramCategoryByKey) ? libraryCache.paramCategoryByKey : null
        return (map && map[selectedParamKey]) ? map[selectedParamKey] : null
    }

    function openMaterialTypeDialog(existing) {
        if (existing) {
            editingMatTypeKey = existing.key || ""
            matTypeNameInput.text = existing.name || ""
            editingMatTypeMulti = !!existing.allow_multiple
            editingMatTypeLot = !!existing.has_lot_card
            matTypePanelInput.text = existing.default_panel_size || ""
            matTypeUsageInput.text = existing.default_unit_usage || ""
        } else {
            editingMatTypeKey = ""
            matTypeNameInput.text = ""
            editingMatTypeMulti = true
            editingMatTypeLot = false
            matTypePanelInput.text = ""
            matTypeUsageInput.text = ""
        }
        materialTypeDialog.open()
        matTypeNameInput.forceActiveFocus()
    }

    function openDeleteMaterialTypeDialog(existing) {
        if (!existing || existing.key === "soft_board") return
        pendingDeleteMatTypeKey = existing.key
        pendingDeleteMatTypeName = existing.name || ""
        deleteMatTypeDialog.open()
    }

    function openParamCatDialog(existing) {
        if (existing) {
            editingParamCatKey = existing.key || ""
            editingParamCatBuiltin = !!existing.is_builtin
            paramCatLabelInput.text = existing.label || ""
            paramCatKeywordsInput.text = Array.isArray(existing.keywords) ? existing.keywords.join("、") : ""
        } else {
            editingParamCatKey = ""
            editingParamCatBuiltin = false
            paramCatLabelInput.text = ""
            paramCatKeywordsInput.text = ""
        }
        paramCatDialog.open()
        paramCatLabelInput.forceActiveFocus()
    }

    function openDeleteParamCatDialog(existing) {
        if (!existing) return
        pendingDeleteParamCatKey = existing.key
        pendingDeleteParamCatLabel = existing.label || ""
        deleteParamCatDialog.open()
    }

    function matchedKeywordCategories(stepName, stepDesc) {
        var cats = (libraryCache && Array.isArray(libraryCache.keywordParamCategories))
                   ? libraryCache.keywordParamCategories : []
        if (cats.length === 0) return []
        var hay = (String(stepName || "") + " " + String(stepDesc || "")).toLowerCase()
        if (!hay.trim()) return []
        var out = []
        for (var i = 0; i < cats.length; i++) {
            var cat = cats[i]
            var kws = Array.isArray(cat.keywords) ? cat.keywords : []
            for (var j = 0; j < kws.length; j++) {
                var kw = String(kws[j] || "").trim().toLowerCase()
                if (kw && hay.indexOf(kw) !== -1) { out.push(cat); break }
            }
        }
        return out
    }

    function applyAdminStepInlineAlign(sIdx, textAreaItem, targetAlign) {
        if (!Array.isArray(root.editingModSteps) || sIdx < 0 || sIdx >= root.editingModSteps.length || !textAreaItem)
            return
        var fullText = textAreaItem.text || ""
        if (!fullText.trim()) {
            root.toastRequested("请先输入工艺说明文字再设置对齐")
            return
        }
        var s = textAreaItem.selectionStart
        var e = textAreaItem.selectionEnd
        if (e <= s && textAreaItem.lastSelEnd > textAreaItem.lastSelStart && textAreaItem.lastSelEnd <= fullText.length) {
            s = textAreaItem.lastSelStart
            e = textAreaItem.lastSelEnd
        }
        var next = root.deepClone(root.editingModSteps)
        next[sIdx].description = fullText
        next[sIdx].desc_segments = AlignUtil.applySelectionAlign(fullText, next[sIdx].desc_segments, s, e, targetAlign)
        root.editingModSteps = next
    }

    function openAdminDescEditor(sIdx, startFullScreen) {
        if (!Array.isArray(root.editingModSteps) || sIdx < 0 || sIdx >= root.editingModSteps.length)
            return
        var st = root.editingModSteps[sIdx]
        root.adminDescEditStepIdx = sIdx
        var title = "编辑第 " + (sIdx + 1) + " 道工序「" + (st.name || "未命名") + "」工艺说明"
        var cats = root.matchedKeywordCategories(st.name, st.description)
        adminDescEditorDialog.openEditor(title, st.description || "", st.desc_segments || [], cats, !!startFullScreen, !!st.model_placeholder)
    }

    function requestLeaveAdmin(actionName) {
        if (adminRulesPane.hasUnsavedChanges()) {
            root.pendingLeaveAction = actionName
            adminUnsavedLeaveDialog.open()
            return
        }
        if (actionName === "logout") root.requestLogout()
        else root.requestBackToClient()
    }

    function moveAdminModStep(sIdx, delta) {
        var nextIdx = sIdx + delta
        if (nextIdx < 0 || nextIdx >= root.editingModSteps.length) return
        var arr = root.deepClone(root.editingModSteps)
        var item = arr.splice(sIdx, 1)[0]
        arr.splice(nextIdx, 0, item)
        root.editingModSteps = arr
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
                name: "", anchor_key: "", description: "", desc_segments: [], model_placeholder: false,
                file_suffix: "", extra_param: "", remark: "", sub_rows: []
            }]
        }
        officialModuleDialog.open()
    }

    onLibraryCacheChanged: {
        var mods = officialModules()
        if (!newBindModuleId && mods.length > 0)
            newBindModuleId = mods[0].id
        if (selectedGroupFilter !== "__all__" && selectedGroupFilter !== "__ungrouped__") {
            var gmap = (libraryCache && libraryCache.groupById) ? libraryCache.groupById : null
            if (!gmap || !gmap[selectedGroupFilter])
                selectedGroupFilter = "__all__"
        }
        if (focusedMaterialId) {
            var mmap = (libraryCache && libraryCache.materialById) ? libraryCache.materialById : null
            if (!mmap || !mmap[focusedMaterialId])
                focusedMaterialId = ""
        }
        var tmap = (libraryCache && libraryCache.materialTypeMap) ? libraryCache.materialTypeMap : null
        var tlist = materialTypes()
        if (tlist.length > 0 && (!tmap || !tmap[selectedTypeKey]))
            switchMaterialType(tlist[0].key)
        var cmap = (libraryCache && libraryCache.paramCategoryByKey) ? libraryCache.paramCategoryByKey : null
        var clist = paramCategories()
        if (clist.length > 0 && (!cmap || !cmap[selectedParamKey]))
            selectedParamKey = clist[0].key
        else if (clist.length === 0)
            selectedParamKey = ""
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th.gapXl
        spacing: root.th.gapM

        /* ================= 顶栏 ================= */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            AppButton { th: root.th; implicitWidth: 108; text: "← 返回写卡"; onClicked: root.requestLeaveAdmin("back") }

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
            AppButton { th: root.th; text: "退出管理端"; onClicked: root.requestLeaveAdmin("logout") }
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
                    th: root.th; Layout.preferredWidth: 260; Layout.fillHeight: true
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: root.th.gapM; spacing: root.th.gapS
                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Pill { th: root.th; kind: "ok"; label: "原物料管理"; interactive: true; active: root.selectedDictMode === "material"; onClicked: root.selectedDictMode = "material" }
                            Pill { th: root.th; kind: "info"; label: "常用下拉选项"; interactive: true; active: root.selectedDictMode === "param"; onClicked: root.selectedDictMode = "param" }
                        }

                        /* 原物料种类快捷操作栏 */
                        RowLayout {
                            visible: root.selectedDictMode === "material"
                            Layout.fillWidth: true; spacing: 4
                            AppButton {
                                th: root.th; primary: true; Layout.fillWidth: true; implicitHeight: 30; text: "+ 新增材料种类"
                                onClicked: root.openMaterialTypeDialog(null)
                            }
                            AppButton {
                                visible: root.currentTypeObj() !== null
                                th: root.th; implicitWidth: 42; implicitHeight: 30; text: "改"
                                onClicked: root.openMaterialTypeDialog(root.currentTypeObj())
                            }
                            AppButton {
                                visible: root.currentTypeObj() !== null && root.selectedTypeKey !== "soft_board"
                                th: root.th; implicitWidth: 42; implicitHeight: 30; text: "删"
                                onClicked: root.openDeleteMaterialTypeDialog(root.currentTypeObj())
                            }
                        }

                        /* 常用下拉选项种类快捷操作栏 */
                        RowLayout {
                            visible: root.selectedDictMode === "param"
                            Layout.fillWidth: true; spacing: 4
                            AppButton {
                                th: root.th; primary: true; Layout.fillWidth: true; implicitHeight: 30; text: "+ 新增下拉种类"
                                onClicked: root.openParamCatDialog(null)
                            }
                            AppButton {
                                visible: root.currentParamCategory() !== null
                                th: root.th; implicitWidth: 42; implicitHeight: 30; text: "改"
                                onClicked: root.openParamCatDialog(root.currentParamCategory())
                            }
                            AppButton {
                                visible: root.currentParamCategory() !== null
                                th: root.th; implicitWidth: 42; implicitHeight: 30; text: "删"
                                onClicked: root.openDeleteParamCatDialog(root.currentParamCategory())
                            }
                        }

                        ListView {
                            visible: root.selectedDictMode === "material"
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            boundsBehavior: Flickable.StopAtBounds
                            model: root.materialTypes()
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                id: matTypeRow
                                property bool active: root.selectedTypeKey === modelData.key
                                width: ListView.view.width - 4; implicitHeight: 42; radius: 8
                                color: active ? root.th.brandSoft : (matTypeHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { id: matTypeHover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.switchMaterialType(modelData.key) }
                                RowLayout {
                                    anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                    Text { Layout.fillWidth: true; text: modelData.name; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: matTypeRow.active; elide: Text.ElideRight }
                                    Text { text: modelData.key === "soft_board" ? "主基材" : (modelData.allow_multiple ? "可多份" : "单份"); color: root.th.textTertiary; font.pixelSize: root.th.fsMicro }
                                }
                            }
                        }

                        ListView {
                            visible: root.selectedDictMode === "param"
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            boundsBehavior: Flickable.StopAtBounds
                            model: root.paramCategories()
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                            delegate: Rectangle {
                                id: paramCatRow
                                property bool active: root.selectedParamKey === modelData.key
                                property bool hasKw: Array.isArray(modelData.keywords) && modelData.keywords.length > 0
                                width: ListView.view.width - 4; implicitHeight: 44; radius: 8
                                color: active ? root.th.brandSoft : (paramHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border
                                MouseArea { id: paramHover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.selectedParamKey = modelData.key }
                                ColumnLayout {
                                    anchors { fill: parent; leftMargin: 12; rightMargin: 8; topMargin: 4; bottomMargin: 4 }
                                    spacing: 1
                                    Text { Layout.fillWidth: true; text: modelData.label || modelData.key; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: paramCatRow.active; elide: Text.ElideRight }
                                    Text {
                                        Layout.fillWidth: true
                                        text: paramCatRow.hasKw ? ("关键词：" + modelData.keywords.join(" / ")) : (modelData.is_builtin ? "固定字段下拉" : "未设触发关键词")
                                        color: paramCatRow.hasKw ? root.th.okFg : root.th.textTertiary
                                        font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro; elide: Text.ElideRight
                                    }
                                }
                            }
                        }
                    }
                }

                /* 右侧：上半块原地绑定自动加工序 + 下半块标准型号列表 */
                ColumnLayout {
                    Layout.fillWidth: true; Layout.fillHeight: true; spacing: root.th.gapM

                    /* 选中具体原物料时，顶部直接展示并配置当前范围（单个型号 > 分组 > 全部）的自动加入工序 */
                    Card {
                        id: autoBindCard
                        th: root.th
                        visible: root.selectedDictMode === "material"
                        Layout.fillWidth: true
                        implicitHeight: autoBindCol.implicitHeight + root.th.gapL * 2

                        property var scopeInfo: root.activeScopeInfo()
                        property var scopeBindings: root.activeBindings()

                        ColumnLayout {
                            id: autoBindCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                            spacing: root.th.gapS

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: root.th.gapS
                                Text {
                                    Layout.fillWidth: true
                                    text: autoBindCard.scopeInfo.title
                                    color: root.th.textPrimary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBody
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Pill {
                                    th: root.th
                                    kind: autoBindCard.scopeInfo.badgeKind
                                    label: autoBindCard.scopeInfo.badgeText
                                }
                                AppButton {
                                    visible: autoBindCard.scopeInfo.isMaterialFocused
                                    th: root.th
                                    implicitWidth: 112
                                    implicitHeight: 28
                                    text: "← 返回上级配置"
                                    onClicked: root.focusedMaterialId = ""
                                }
                            }

                            /* 当前范围尚无绑定时的温和提示 */
                            Text {
                                visible: autoBindCard.scopeBindings.length === 0
                                Layout.fillWidth: true
                                text: autoBindCard.scopeInfo.emptyHint
                                color: root.th.textTertiary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsCaption
                            }

                            /* 已绑定的规则列表 */
                            Repeater {
                                model: autoBindCard.scopeBindings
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
                                        var sc = root.activeScopeInfo()
                                        var res = root.callApi(root.miApi.saveMaterialBinding(JSON.stringify({
                                            id: "",
                                            material_type_key: root.selectedTypeKey,
                                            scope_type: sc.scopeType,
                                            target_id: sc.targetId,
                                            module_id: root.newBindModuleId,
                                            insert_position: root.newBindPosition || "after",
                                            anchor_key: root.newBindAnchorKey || "",
                                            sort_order: (autoBindCard.scopeBindings.length + 1) * 10
                                        })))
                                        if (res.ok) root.toastRequested("已绑定自动加入工序")
                                    }
                                }
                            }
                        }
                    }

                    /* 选中常用下拉选项时，顶部展示该种类的触发关键词与配置入口 */
                    Card {
                        th: root.th
                        visible: root.selectedDictMode === "param" && root.currentParamCategory() !== null
                        Layout.fillWidth: true
                        implicitHeight: paramMetaRow.implicitHeight + root.th.gapL * 2

                        RowLayout {
                            id: paramMetaRow
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                            spacing: root.th.gapS
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 3
                                RowLayout {
                                    spacing: 8
                                    Text {
                                        text: root.currentParamCategory() ? (root.currentParamCategory().label || "") : ""
                                        color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true
                                    }
                                    Pill {
                                        visible: !!(root.currentParamCategory() && root.currentParamCategory().is_builtin)
                                        th: root.th; kind: "info"; label: "系统内置"
                                    }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: {
                                        var c = root.currentParamCategory()
                                        var kws = (c && Array.isArray(c.keywords)) ? c.keywords : []
                                        return kws.length > 0
                                               ? ("写流程卡时，工序名称或说明里包含【" + kws.join(" / ") + "】将自动弹出下方选项供一键选择")
                                               : "未设置触发关键词（仅用于固定表头或辅料下拉；点右侧可添加关键词让主件流程也能自动弹出）"
                                    }
                                    color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; elide: Text.ElideRight
                                }
                            }
                            AppButton {
                                th: root.th; implicitWidth: 118; implicitHeight: 32; text: "改名称 / 关键词"
                                onClicked: root.openParamCatDialog(root.currentParamCategory())
                            }
                            AppButton {
                                th: root.th; implicitWidth: 84; implicitHeight: 32; text: "删除种类"
                                onClicked: root.openDeleteParamCatDialog(root.currentParamCategory())
                            }
                        }
                    }

                    /* 标准材料型号（含分组管理） / 常用选项列表 */
                    Card {
                        th: root.th; Layout.fillWidth: true; Layout.fillHeight: true
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: root.th.gapL; spacing: root.th.gapS

                            /* ---- 材料分组胶囊条（仅原物料模式显示） ---- */
                            RowLayout {
                                visible: root.selectedDictMode === "material"
                                Layout.fillWidth: true
                                spacing: root.th.gapS

                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 6

                                    /* 全部（默认） */
                                    Rectangle {
                                        id: allChip
                                        property bool active: root.selectedGroupFilter === "__all__" && !root.focusedMaterialId
                                        property int bCnt: root.typeBindCount(root.selectedTypeKey)
                                        implicitWidth: allChipRow.implicitWidth + 20
                                        implicitHeight: 30
                                        radius: 15
                                        color: active ? root.th.brandSoft : (allChipHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                                        border.width: active ? 1.5 : 1
                                        border.color: active ? root.th.brand : root.th.border
                                        MouseArea {
                                            id: allChipHover
                                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: { root.selectedGroupFilter = "__all__"; root.focusedMaterialId = "" }
                                        }
                                        RowLayout {
                                            id: allChipRow
                                            anchors.centerIn: parent; spacing: 5
                                            Text {
                                                text: "全部 (" + root.currentMaterials().length + ")"
                                                color: allChip.active ? root.th.brand : root.th.textPrimary
                                                font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: allChip.active
                                            }
                                            Text {
                                                visible: allChip.bCnt > 0
                                                text: "已绑" + allChip.bCnt
                                                color: root.th.okFg
                                                font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro; font.bold: true
                                            }
                                        }
                                    }

                                    /* 各自定义分组 */
                                    Repeater {
                                        model: root.currentGroups()
                                        delegate: Rectangle {
                                            id: grpChip
                                            property bool active: root.selectedGroupFilter === modelData.id && !root.focusedMaterialId
                                            property int bCnt: root.groupBindCount(modelData.id)
                                            property int mCnt: root.countMaterialsInGroup(modelData.id)
                                            implicitWidth: grpChipRow.implicitWidth + 20
                                            implicitHeight: 30
                                            radius: 15
                                            color: active ? root.th.brandSoft : (grpChipHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                                            border.width: active ? 1.5 : 1
                                            border.color: active ? root.th.brand : root.th.border
                                            MouseArea {
                                                id: grpChipHover
                                                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                                onClicked: { root.selectedGroupFilter = modelData.id; root.focusedMaterialId = "" }
                                            }
                                            RowLayout {
                                                id: grpChipRow
                                                anchors.centerIn: parent; spacing: 5
                                                Text {
                                                    text: modelData.name + " (" + grpChip.mCnt + ")"
                                                    color: grpChip.active ? root.th.brand : root.th.textPrimary
                                                    font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: grpChip.active
                                                }
                                                Text {
                                                    visible: grpChip.bCnt > 0
                                                    text: "已绑" + grpChip.bCnt
                                                    color: root.th.okFg
                                                    font.family: root.th.fontFamily; font.pixelSize: root.th.fsMicro; font.bold: true
                                                }
                                            }
                                        }
                                    }

                                    /* 未分组 */
                                    Rectangle {
                                        id: ungChip
                                        visible: root.currentGroups().length > 0
                                        property bool active: root.selectedGroupFilter === "__ungrouped__" && !root.focusedMaterialId
                                        implicitWidth: ungChipText.implicitWidth + 20
                                        implicitHeight: 30
                                        radius: 15
                                        color: active ? root.th.brandSoft : (ungChipHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                                        border.width: active ? 1.5 : 1
                                        border.color: active ? root.th.brand : root.th.border
                                        MouseArea {
                                            id: ungChipHover
                                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: { root.selectedGroupFilter = "__ungrouped__"; root.focusedMaterialId = "" }
                                        }
                                        Text {
                                            id: ungChipText
                                            anchors.centerIn: parent
                                            text: "未分组 (" + root.countMaterialsInGroup("__ungrouped__") + ")"
                                            color: ungChip.active ? root.th.brand : root.th.textSecondary
                                            font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: ungChip.active
                                        }
                                    }

                                    /* + 新建分组 */
                                    AppButton {
                                        th: root.th
                                        implicitWidth: 94
                                        implicitHeight: 30
                                        text: "+ 新建分组"
                                        onClicked: root.openCreateGroupDialog()
                                    }
                                }

                                /* 选中具体分组时显示改名/删组操作 */
                                AppButton {
                                    visible: root.currentGroupObj() !== null
                                    th: root.th; implicitWidth: 68; implicitHeight: 30; text: "改组名"
                                    onClicked: root.openRenameGroupDialog(root.currentGroupObj())
                                }
                                AppButton {
                                    visible: root.currentGroupObj() !== null
                                    th: root.th; implicitWidth: 68; implicitHeight: 30; text: "删此组"
                                    onClicked: root.openDeleteGroupDialog(root.currentGroupObj())
                                }
                            }

                            /* ---- 添加型号 / 搜索筛选 / 批量归组 ---- */
                            RowLayout {
                                Layout.fillWidth: true; spacing: root.th.gapS
                                InputField {
                                    id: newDictValueField; Layout.fillWidth: true; implicitHeight: 36; th: root.th
                                    placeholderText: {
                                        if (root.selectedDictMode !== "material")
                                            return "输入要添加的常用下拉选项..."
                                        var grp = root.currentGroupObj()
                                        return grp
                                            ? ("输入新材料型号（将自动加入「" + grp.name + "」分组）...")
                                            : "输入要添加的公司标准材料型号全称..."
                                    }
                                }
                                AppButton {
                                    th: root.th; primary: true; implicitWidth: 96; implicitHeight: 36; text: "+ 添加"
                                    onClicked: {
                                        var val = newDictValueField.text.trim()
                                        if (!val || !root.miApi) return
                                        var curGrp = root.currentGroupObj()
                                        var res = root.selectedDictMode === "material"
                                            ? root.callApi(root.miApi.saveOfficialMaterial(JSON.stringify({
                                                id: "", material_type_key: root.selectedTypeKey, name: val,
                                                group_id: curGrp ? curGrp.id : "",
                                                default_spec: "", default_thickness: "", sort_order: root.currentMaterials().length + 1
                                              })))
                                            : root.callApi(root.miApi.saveParamDictItem(JSON.stringify({
                                                id: "", dict_key: root.selectedParamKey, value: val,
                                                sort_order: root.currentParamItems().length + 1
                                              })))
                                        if (res.ok) {
                                            newDictValueField.text = ""
                                            root.toastRequested(curGrp && root.selectedDictMode === "material"
                                                                ? ("已添加到「" + curGrp.name + "」分组")
                                                                : "已添加到标准库")
                                        }
                                    }
                                }
                                InputField {
                                    id: matSearchInput
                                    visible: root.selectedDictMode === "material"
                                    Layout.preferredWidth: 180
                                    implicitHeight: 36
                                    th: root.th
                                    placeholderText: "搜型号关键词..."
                                    onTextChanged: root.materialSearchText = text
                                }
                                AppButton {
                                    visible: root.selectedDictMode === "material" && root.currentGroups().length > 0
                                    th: root.th
                                    implicitWidth: 88
                                    implicitHeight: 36
                                    text: "批量归组"
                                    onClicked: root.openBatchGroupDialog()
                                }
                            }

                            ListView {
                                id: dictItemsList
                                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                                boundsBehavior: Flickable.StopAtBounds
                                model: root.selectedDictMode === "material" ? root.filteredMaterials() : root.currentParamItems()
                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                                delegate: Rectangle {
                                    id: dictRow
                                    property bool isFocusedMat: root.selectedDictMode === "material" && root.focusedMaterialId === modelData.id
                                    property int singleBindCount: root.selectedDictMode === "material" ? root.materialBindCount(modelData.id) : 0
                                    width: dictItemsList.width - 10; implicitHeight: 44; radius: 8
                                    color: isFocusedMat ? root.th.brandSoft : root.th.surfaceSubtle
                                    border.width: isFocusedMat ? 1.5 : 1
                                    border.color: isFocusedMat ? root.th.brand : root.th.border
                                    RowLayout {
                                        anchors { fill: parent; leftMargin: 12; rightMargin: 8 }
                                        spacing: 8
                                        Text {
                                            Layout.fillWidth: true
                                            text: root.selectedDictMode === "material" ? (modelData.name || "") : (modelData.value || "")
                                            color: root.th.textPrimary
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsBodySmall
                                            font.bold: dictRow.isFocusedMat
                                            elide: Text.ElideRight
                                        }
                                        /* 行内快速切分组（有分组时才显示，零视觉干扰） */
                                        MiSelect {
                                            visible: root.selectedDictMode === "material" && root.currentGroups().length > 0
                                            th: root.th
                                            Layout.preferredWidth: 138
                                            implicitHeight: 30
                                            popupMinWidth: 160
                                            model: root.groupSelectOptions()
                                            textRole: "label"
                                            valueRole: "key"
                                            currentValue: (modelData.group_id && modelData.group_id !== "") ? modelData.group_id : "__ungrouped__"
                                            onSelected: root.assignSingleMaterialGroup(modelData, value)
                                        }
                                        /* 单个型号专属绑工序入口 */
                                        AppButton {
                                            visible: root.selectedDictMode === "material"
                                            th: root.th
                                            primary: dictRow.isFocusedMat || dictRow.singleBindCount > 0
                                            implicitWidth: dictRow.singleBindCount > 0 ? 106 : 86
                                            implicitHeight: 30
                                            text: dictRow.singleBindCount > 0
                                                  ? ("已单绑 " + dictRow.singleBindCount + " 道")
                                                  : "单绑工序"
                                            onClicked: {
                                                root.focusedMaterialId = (root.focusedMaterialId === modelData.id) ? "" : modelData.id
                                            }
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 54; implicitHeight: 30; text: "删除"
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
                id: adminRulesPane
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

    /* ---- 标准工序模块编辑器弹窗（与客户端主件流程对齐：宽屏多行 + 选中对齐 + 全屏写） ---- */
    ModalDialog {
        id: officialModuleDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: Math.min(980, Math.max(760, root.hostWidth - 60))
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: root.editingModId ? "编辑标准工序模块" : "新建标准工序模块"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
                AppButton { th: root.th; implicitWidth: 64; implicitHeight: 30; text: "关闭"; onClicked: officialModuleDialog.close() }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Text { text: "模块名称 *"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    InputField { id: modNameField; Layout.fillWidth: true; th: root.th; placeholderText: "如：贴PI补强套装 或 等离子清洗" }
                }
                ColumnLayout {
                    Layout.preferredWidth: 200; spacing: 4
                    Text { text: "所属分组"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    InputField { id: modCatField; Layout.fillWidth: true; th: root.th; placeholderText: "如：补强与辅料" }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "包含的工序列表（支持多行直接输入、选中文字设左/右对齐，或点「全屏」大屏专注编写）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                AppButton {
                    th: root.th; implicitWidth: 112; implicitHeight: 30; text: "+ 加一道工序"
                    onClicked: {
                        var arr = root.deepClone(root.editingModSteps)
                        arr.push({ name: "", anchor_key: "", description: "", desc_segments: [], model_placeholder: false, file_suffix: "", extra_param: "", remark: "", sub_rows: [] })
                        root.editingModSteps = arr
                    }
                }
            }
            Flickable {
                Layout.fillWidth: true; Layout.preferredHeight: Math.min(440, Math.max(280, root.hostHeight - 320))
                contentWidth: width; contentHeight: offModStepsCol.implicitHeight; clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                ColumnLayout {
                    id: offModStepsCol; width: parent.width - 10; spacing: 10
                    Repeater {
                        model: root.editingModSteps
                        delegate: Rectangle {
                            id: adminStepCard
                            property int sIdx: index
                            property var descPreview: AlignUtil.previewGroups(modelData.description || "", modelData.desc_segments || [], !!modelData.model_placeholder)
                            Layout.fillWidth: true
                            implicitHeight: adminStepCol.implicitHeight + 20
                            radius: root.th.radiusControl
                            color: root.th.surfaceSubtle
                            border.width: 1
                            border.color: root.th.border

                            ColumnLayout {
                                id: adminStepCol
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
                                spacing: 8

                                /* 第 1 行：序号 / 工序名 / 带型号 / 文件后缀 / 参数规格 / 排序删 */
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    Rectangle {
                                        implicitWidth: 28; implicitHeight: 34; radius: 6
                                        color: root.th.surface; border.width: 1; border.color: root.th.border
                                        Text { anchors.centerIn: parent; text: String(adminStepCard.sIdx + 1); color: root.th.brand; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true }
                                    }
                                    InputField {
                                        Layout.preferredWidth: 140; implicitHeight: 34; th: root.th
                                        text: modelData.name || ""; placeholderText: "工序名称（如 贴钢片补强）"
                                        onTextChanged: if (activeFocus && root.editingModSteps[adminStepCard.sIdx]) root.editingModSteps[adminStepCard.sIdx].name = text
                                    }
                                    ToggleField {
                                        th: root.th
                                        checked: !!modelData.model_placeholder; valueText: "带型号"
                                        onToggled: {
                                            var a = root.deepClone(root.editingModSteps)
                                            a[adminStepCard.sIdx].model_placeholder = checked
                                            root.editingModSteps = a
                                        }
                                    }
                                    InputField {
                                        Layout.preferredWidth: 112; implicitHeight: 34; th: root.th
                                        text: modelData.file_suffix || ""; placeholderText: "文件/层别"
                                        onTextChanged: if (activeFocus && root.editingModSteps[adminStepCard.sIdx]) root.editingModSteps[adminStepCard.sIdx].file_suffix = text
                                    }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                        text: modelData.extra_param || ""; placeholderText: "关键参数/规格（如 最小孔径）"
                                        onTextChanged: if (activeFocus && root.editingModSteps[adminStepCard.sIdx]) root.editingModSteps[adminStepCard.sIdx].extra_param = text
                                    }
                                    AppButton {
                                        th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↑"
                                        enabled: adminStepCard.sIdx > 0
                                        onClicked: root.moveAdminModStep(adminStepCard.sIdx, -1)
                                    }
                                    AppButton {
                                        th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↓"
                                        enabled: adminStepCard.sIdx < root.editingModSteps.length - 1
                                        onClicked: root.moveAdminModStep(adminStepCard.sIdx, 1)
                                    }
                                    AppButton {
                                        th: root.th; implicitWidth: 44; implicitHeight: 30; text: "删"; enabled: root.editingModSteps.length > 1
                                        onClicked: { var a = root.deepClone(root.editingModSteps); a.splice(adminStepCard.sIdx, 1); root.editingModSteps = a }
                                    }
                                }

                                /* 第 2 行：全宽多行自适应工艺说明 + 选中对齐快捷钮 + 全屏编辑 */
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    Rectangle {
                                        Layout.fillWidth: true
                                        implicitHeight: Math.max(44, Math.min(140, adminDescArea.contentHeight + 14))
                                        radius: root.th.radiusControl
                                        color: root.th.surface
                                        border.width: adminDescArea.activeFocus ? 2 : 1
                                        border.color: adminDescArea.activeFocus ? root.th.brand : root.th.borderStrong
                                        Flickable {
                                            anchors.fill: parent; anchors.margins: 2; clip: true
                                            contentWidth: width; contentHeight: adminDescArea.contentHeight + 10
                                            boundsBehavior: Flickable.StopAtBounds
                                            interactive: contentHeight > height
                                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                                            TextArea {
                                                id: adminDescArea
                                                property int lastSelStart: 0
                                                property int lastSelEnd: 0
                                                width: parent.width
                                                text: modelData.description || ""
                                                placeholderText: "填写默认工艺说明（支持回车多行，拖选文字点右侧 左/右 对齐，未选中默认居中；点「全屏」大框编辑）"
                                                placeholderTextColor: root.th.textTertiary
                                                color: root.th.textPrimary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsBodySmall
                                                wrapMode: TextEdit.Wrap
                                                selectByMouse: true
                                                leftPadding: 10; rightPadding: 10; topPadding: 6; bottomPadding: 6
                                                background: null
                                                onSelectionStartChanged: if (selectionEnd > selectionStart) { lastSelStart = selectionStart; lastSelEnd = selectionEnd }
                                                onSelectionEndChanged: if (selectionEnd > selectionStart) { lastSelStart = selectionStart; lastSelEnd = selectionEnd }
                                                onTextChanged: {
                                                    if (activeFocus && root.editingModSteps[adminStepCard.sIdx]) {
                                                        var curStep = root.editingModSteps[adminStepCard.sIdx]
                                                        var oldTxt = String(curStep.description || "")
                                                        if (Array.isArray(curStep.desc_segments) && curStep.desc_segments.length > 0)
                                                            curStep.desc_segments = AlignUtil.syncSegmentsOnTextEdit(oldTxt, text, curStep.desc_segments)
                                                        curStep.description = text
                                                    }
                                                }
                                            }
                                        }
                                    }
                                    RowLayout {
                                        Layout.alignment: Qt.AlignTop
                                        spacing: 4
                                        Rectangle {
                                            implicitWidth: 32; implicitHeight: 36; radius: 6
                                            color: maAdmL.containsMouse ? root.th.brandSoft : root.th.surface
                                            border.width: 1; border.color: maAdmL.containsMouse ? root.th.brand : root.th.borderStrong
                                            Text { anchors.centerIn: parent; text: "左"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                                            MouseArea { id: maAdmL; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onPressed: root.applyAdminStepInlineAlign(adminStepCard.sIdx, adminDescArea, "left") }
                                        }
                                        Rectangle {
                                            implicitWidth: 32; implicitHeight: 36; radius: 6
                                            color: maAdmC.containsMouse ? root.th.brandSoft : root.th.surface
                                            border.width: 1; border.color: maAdmC.containsMouse ? root.th.brand : root.th.borderStrong
                                            Text { anchors.centerIn: parent; text: "中"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                                            MouseArea { id: maAdmC; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onPressed: root.applyAdminStepInlineAlign(adminStepCard.sIdx, adminDescArea, "center") }
                                        }
                                        Rectangle {
                                            implicitWidth: 32; implicitHeight: 36; radius: 6
                                            color: maAdmR.containsMouse ? root.th.brandSoft : root.th.surface
                                            border.width: 1; border.color: maAdmR.containsMouse ? root.th.brand : root.th.borderStrong
                                            Text { anchors.centerIn: parent; text: "右"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                                            MouseArea { id: maAdmR; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onPressed: root.applyAdminStepInlineAlign(adminStepCard.sIdx, adminDescArea, "right") }
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 58; implicitHeight: 36; text: "全屏"
                                            onClicked: root.openAdminDescEditor(adminStepCard.sIdx, false)
                                        }
                                    }
                                }

                                /* 自定义对齐实时并排预览条 */
                                Rectangle {
                                    visible: adminStepCard.descPreview.hasCustom
                                    Layout.fillWidth: true
                                    implicitHeight: Math.max(30, admPrevRow.implicitHeight + 10)
                                    radius: 4; color: "#FFFFFF"; border.width: 1; border.color: root.th.brand
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.openAdminDescEditor(adminStepCard.sIdx, false) }
                                    RowLayout {
                                        id: admPrevRow
                                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 8; rightMargin: 8 }
                                        spacing: 8
                                        Text { visible: adminStepCard.descPreview.left !== ""; Layout.fillWidth: true; text: adminStepCard.descPreview.left; color: "#111111"; font.family: "SimSun"; font.pixelSize: 12; horizontalAlignment: Text.AlignLeft; wrapMode: Text.WordWrap }
                                        Text { visible: adminStepCard.descPreview.center !== ""; Layout.fillWidth: true; text: adminStepCard.descPreview.center; color: "#111111"; font.family: "SimSun"; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap }
                                        Text { visible: adminStepCard.descPreview.right !== ""; Layout.fillWidth: true; text: adminStepCard.descPreview.right; color: "#111111"; font.family: "SimSun"; font.pixelSize: 12; horizontalAlignment: Text.AlignRight; wrapMode: Text.WordWrap }
                                    }
                                }

                                /* 第 3 行：默认备注栏 */
                                InputField {
                                    Layout.fillWidth: true; implicitHeight: 30; th: root.th
                                    text: modelData.remark || ""; placeholderText: "默认备注（选填，导出显示在最右侧「备注」列，如：合格标签可手写）"
                                    onTextChanged: if (activeFocus && root.editingModSteps[adminStepCard.sIdx]) root.editingModSteps[adminStepCard.sIdx].remark = text
                                }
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

    /* ---- 管理端共用全屏工艺说明编辑器弹窗 ---- */
    MiDescEditorDialog {
        id: adminDescEditorDialog
        th: root.th
        hostWidth: root.hostWidth
        hostHeight: root.hostHeight
        onSaved: {
            if (root.adminDescEditStepIdx >= 0 && root.adminDescEditStepIdx < root.editingModSteps.length) {
                var arr = root.deepClone(root.editingModSteps)
                arr[root.adminDescEditStepIdx].description = description
                arr[root.adminDescEditStepIdx].desc_segments = descSegments
                root.editingModSteps = arr
            }
        }
    }

    /* ---- 新建 / 重命名材料分组弹窗 ---- */
    ModalDialog {
        id: groupEditDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 420
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: root.editingGroupId ? "修改材料分组名称" : ("新建「" + (root.currentTypeObj() ? root.currentTypeObj().name : "") + "」材料分组")
                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "可将工艺要求相同的材料分到同一组，再按组统一绑定自动加工序（优先级高于全部默认，低于单型号绑定）。"
                color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; wrapMode: Text.WordWrap
            }
            InputField {
                id: groupNameInput; Layout.fillWidth: true; th: root.th
                placeholderText: "如：无胶软板 / 有胶软板 / 特殊补强"
                onAccepted: groupEditConfirmBtn.clicked()
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: groupEditDialog.close() }
                AppButton {
                    id: groupEditConfirmBtn
                    th: root.th; primary: true; text: root.editingGroupId ? "保存改名" : "创建分组"
                    onClicked: {
                        var gName = groupNameInput.text.trim()
                        if (!gName) { root.toastRequested("请先填写分组名称"); return }
                        if (!root.miApi) return
                        var curGrp = root.editingGroupId ? root.currentGroupObj() : null
                        var res = root.callApi(root.miApi.saveMaterialGroup(JSON.stringify({
                            id: root.editingGroupId,
                            material_type_key: root.selectedTypeKey,
                            name: gName,
                            sort_order: curGrp ? (curGrp.sort_order || 10) : ((root.currentGroups().length + 1) * 10)
                        })))
                        if (res.ok && res.data) {
                            groupEditDialog.close()
                            root.selectedGroupFilter = res.data.id
                            root.focusedMaterialId = ""
                            root.toastRequested(root.editingGroupId ? ("分组已改名为「" + gName + "」") : ("已创建分组「" + gName + "」"))
                        }
                    }
                }
            }
        }
    }

    /* ---- 删除分组确认弹窗 ---- */
    ModalDialog {
        id: groupDeleteDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 440
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "确认删除分组「" + root.pendingDeleteGroupName + "」？"
                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "分组内的 " + root.pendingDeleteGroupMatCount + " 个标准材料型号会完整保留并自动归回「未分组」，绝不会删除材料；仅会清除绑定在该分组上的自动加工序。"
                color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: groupDeleteDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: "确认删除分组"
                    onClicked: {
                        if (!root.miApi || !root.pendingDeleteGroupId) return
                        var res = root.callApi(root.miApi.deleteMaterialGroup(root.pendingDeleteGroupId))
                        if (res.ok) {
                            groupDeleteDialog.close()
                            root.selectedGroupFilter = "__all__"
                            root.toastRequested("已删除分组，组内材料已归回未分组")
                        }
                    }
                }
            }
        }
    }

    /* ---- 批量归组弹窗（按关键词快筛 + 一键全选归组） ---- */
    ModalDialog {
        id: batchGroupDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 660; height: 540
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            RowLayout {
                Layout.fillWidth: true
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 2
                    Text {
                        text: "批量调整「" + (root.currentTypeObj() ? root.currentTypeObj().name : "") + "」材料分组"
                        color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
                    }
                    Text {
                        text: "小技巧：先搜关键词（如“无胶”或“压延”），点「全选当前筛选」即可一键批量归入目标分组"
                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                    }
                }
                AppButton { th: root.th; implicitWidth: 64; implicitHeight: 30; text: "关闭"; onClicked: batchGroupDialog.close() }
            }

            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                InputField {
                    id: batchSearchInput; Layout.fillWidth: true; implicitHeight: 34; th: root.th
                    placeholderText: "输入关键词筛选材料型号（如：无胶、有胶、电解、压延）..."
                    onTextChanged: root.batchSearchText = text
                }
                AppButton {
                    th: root.th; implicitWidth: 112; implicitHeight: 34; text: "全选当前筛选"
                    onClicked: root.selectAllBatchFiltered(true)
                }
                AppButton {
                    th: root.th; implicitWidth: 78; implicitHeight: 34; text: "取消全选"
                    onClicked: root.selectAllBatchFiltered(false)
                }
            }

            ListView {
                id: batchListView
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                boundsBehavior: Flickable.StopAtBounds
                model: root.batchFilteredMaterials()
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                delegate: Rectangle {
                    id: batchRow
                    property bool checked: root.isBatchSelected(modelData.id)
                    width: batchListView.width - 10; implicitHeight: 38; radius: 8
                    color: checked ? root.th.brandSoft : (batchRowHover.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle)
                    border.width: checked ? 1.5 : 1
                    border.color: checked ? root.th.brand : root.th.border
                    MouseArea {
                        id: batchRowHover
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: root.toggleBatchSelect(modelData.id)
                    }
                    RowLayout {
                        anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
                        spacing: 8
                        Rectangle {
                            width: 18; height: 18; radius: 4
                            color: batchRow.checked ? root.th.brand : root.th.surface
                            border.width: 1.5
                            border.color: batchRow.checked ? root.th.brand : root.th.borderStrong
                            Text {
                                visible: batchRow.checked
                                anchors.centerIn: parent
                                text: "✓"
                                color: "#FFFFFF"
                                font.pixelSize: 12; font.bold: true
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: modelData.name || ""
                            color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall
                            elide: Text.ElideRight
                        }
                        Pill {
                            th: root.th
                            kind: modelData.group_id ? "info" : "ok"
                            label: root.groupName(modelData.group_id)
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: root.th.border }

            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Text {
                    text: "已勾选 " + root.batchSelectedIds().length + " 个材料，移入："
                    color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true
                }
                MiSelect {
                    th: root.th
                    Layout.preferredWidth: 200
                    implicitHeight: 36
                    model: root.groupSelectOptions()
                    textRole: "label"
                    valueRole: "key"
                    currentValue: root.batchTargetGroupKey
                    onSelected: root.batchTargetGroupKey = value
                }
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: batchGroupDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: "确认批量归组"
                    enabled: root.batchSelectedIds().length > 0
                    onClicked: {
                        if (!root.miApi) return
                        var ids = root.batchSelectedIds()
                        if (ids.length === 0) return
                        var gid = (root.batchTargetGroupKey === "__ungrouped__") ? "" : root.batchTargetGroupKey
                        var res = root.callApi(root.miApi.batchAssignMaterialGroup(JSON.stringify(ids), gid))
                        if (res.ok) {
                            batchGroupDialog.close()
                            root.toastRequested("已将 " + ids.length + " 个材料" + (gid ? ("移入「" + root.groupName(gid) + "」分组") : "移回未分组"))
                        }
                    }
                }
            }
        }
    }

    /* ---- 新增 / 编辑原物料种类弹窗 ---- */
    ModalDialog {
        id: materialTypeDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 460
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: root.editingMatTypeKey ? "编辑原物料种类" : "新增原物料种类"
                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Text { text: "材料种类名称 *"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                InputField { id: matTypeNameInput; Layout.fillWidth: true; th: root.th; placeholderText: "如：导电胶 / 铝片补强 / 离型膜" }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapL
                ToggleField {
                    th: root.th
                    enabled: root.editingMatTypeKey !== "soft_board"
                    checked: root.editingMatTypeMulti
                    valueText: checked ? "允许选多份（如补强1/2）" : "仅限单份"
                    onToggled: root.editingMatTypeMulti = checked
                }
                ToggleField {
                    th: root.th
                    checked: root.editingMatTypeLot
                    valueText: checked ? "自动出辅料 LOT 卡" : "仅写入 BOM"
                    onToggled: root.editingMatTypeLot = checked
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Text { text: "默认生产板/开料尺寸（选填）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    InputField { id: matTypePanelInput; Layout.fillWidth: true; th: root.th; placeholderText: "如：外购 或 250*255mm" }
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Text { text: "默认单元数/用量（选填）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    InputField { id: matTypeUsageInput; Layout.fillWidth: true; th: root.th; placeholderText: "如：一张板共需4条" }
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: materialTypeDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: root.editingMatTypeKey ? "保存修改" : "创建种类"
                    onClicked: {
                        var tName = matTypeNameInput.text.trim()
                        if (!tName) { root.toastRequested("请先填写材料种类名称"); return }
                        if (!root.miApi) return
                        var old = root.editingMatTypeKey ? root.currentTypeObj() : null
                        var payload = old ? root.deepClone(old) : {
                            key: "", default_count: 0, default_third_op: "", default_file_pattern: "",
                            default_single_file: "", default_orientation: "", default_pi_ad: "",
                            default_third_steps: [], sort_order: (root.materialTypes().length + 1) * 10
                        }
                        payload.name = tName
                        payload.allow_multiple = root.editingMatTypeKey === "soft_board" ? false : root.editingMatTypeMulti
                        payload.has_lot_card = root.editingMatTypeLot
                        payload.default_panel_size = matTypePanelInput.text.trim()
                        payload.default_unit_usage = matTypeUsageInput.text.trim()
                        var res = root.callApi(root.miApi.saveMaterialType(JSON.stringify(payload)))
                        if (res.ok && res.data) {
                            materialTypeDialog.close()
                            root.switchMaterialType(res.data.key)
                            root.toastRequested(root.editingMatTypeKey ? ("已更新材料种类「" + tName + "」") : ("已新增材料种类「" + tName + "」"))
                        }
                    }
                }
            }
        }
    }

    /* ---- 删除原物料种类确认弹窗 ---- */
    ModalDialog {
        id: deleteMatTypeDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 440
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text { text: "确认删除原物料种类「" + root.pendingDeleteMatTypeName + "」？"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
            Text { Layout.fillWidth: true; text: "删除后，该种类下的分组、标准型号与自动加工序规则将一并移除；已保存的历史 MI 单据不受影响。"; color: root.th.warnFg; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; wrapMode: Text.WordWrap }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: deleteMatTypeDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: "确认删除"
                    onClicked: {
                        if (!root.miApi || !root.pendingDeleteMatTypeKey) return
                        var res = root.callApi(root.miApi.deleteMaterialType(root.pendingDeleteMatTypeKey))
                        if (res.ok) {
                            deleteMatTypeDialog.close()
                            root.toastRequested("已删除材料种类「" + root.pendingDeleteMatTypeName + "」")
                        }
                    }
                }
            }
        }
    }

    /* ---- 新增 / 编辑下拉选项种类弹窗 ---- */
    ModalDialog {
        id: paramCatDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 480
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: root.editingParamCatKey ? "修改下拉选项种类" : "新增下拉选项种类"
                color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Text { text: "种类名称 *"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                InputField { id: paramCatLabelInput; Layout.fillWidth: true; th: root.th; placeholderText: "如：压合条件 / 烘烤参数 / 丝印字符颜色" }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Text { text: "自动弹出下拉的触发关键词（多个用顿号或逗号隔开，选填）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                InputField { id: paramCatKeywordsInput; Layout.fillWidth: true; th: root.th; placeholderText: "如：油墨、丝印、绿油、黑油" }
                Text {
                    Layout.fillWidth: true
                    text: "写流程卡时，只要某道工序的名称或说明里包含这里任意一个关键词，系统就会自动给出这组下拉选项供工程师一键选取。"
                    color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; wrapMode: Text.WordWrap
                }
            }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: paramCatDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: root.editingParamCatKey ? "保存修改" : "创建种类"
                    onClicked: {
                        var lbl = paramCatLabelInput.text.trim()
                        if (!lbl) { root.toastRequested("请先填写下拉种类名称"); return }
                        if (!root.miApi) return
                        var old = root.editingParamCatKey ? root.currentParamCategory() : null
                        var res = root.callApi(root.miApi.saveParamDictCategory(JSON.stringify({
                            key: root.editingParamCatKey,
                            label: lbl,
                            keywords: paramCatKeywordsInput.text.trim(),
                            is_builtin: root.editingParamCatBuiltin,
                            sort_order: old ? (old.sort_order || 10) : ((root.paramCategories().length + 1) * 10)
                        })))
                        if (res.ok && res.data) {
                            paramCatDialog.close()
                            root.selectedParamKey = res.data.key
                            root.toastRequested(root.editingParamCatKey ? ("已保存「" + lbl + "」设置") : ("已新增下拉种类「" + lbl + "」"))
                        }
                    }
                }
            }
        }
    }

    /* ---- 删除自定义下拉种类确认弹窗 ---- */
    ModalDialog {
        id: deleteParamCatDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 420
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text { text: "确认删除下拉种类「" + root.pendingDeleteParamCatLabel + "」？"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
            Text { Layout.fillWidth: true; text: "删除后该种类下的所有下拉选项也将一起清除，已保存的历史 MI 单据不受影响。"; color: root.th.warnFg; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; wrapMode: Text.WordWrap }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: deleteParamCatDialog.close() }
                AppButton {
                    th: root.th; primary: true; text: "确认删除"
                    onClicked: {
                        if (!root.miApi || !root.pendingDeleteParamCatKey) return
                        var res = root.callApi(root.miApi.deleteParamDictCategory(root.pendingDeleteParamCatKey))
                        if (res.ok) {
                            deleteParamCatDialog.close()
                            root.toastRequested("已删除下拉种类「" + root.pendingDeleteParamCatLabel + "」")
                        }
                    }
                }
            }
        }
    }

    /* ---- 离开管理端时未保存修改确认弹窗 ---- */
    ModalDialog {
        id: adminUnsavedLeaveDialog
        th: root.th; hostWidth: root.hostWidth; preferredWidth: 420
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text { text: "管理端有未保存的配置修改"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
            Text { Layout.fillWidth: true; text: "流程模板或客户特殊要求还有未保存的改动，直接离开将丢失本次未保存内容。"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; wrapMode: Text.WordWrap }
            RowLayout {
                Layout.fillWidth: true; spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: adminUnsavedLeaveDialog.close() }
                AppButton {
                    th: root.th; text: "放弃修改"
                    onClicked: {
                        var act = root.pendingLeaveAction
                        adminRulesPane.discardUnsavedChanges()
                        adminUnsavedLeaveDialog.close()
                        if (act === "logout") root.requestLogout()
                        else root.requestBackToClient()
                    }
                }
                AppButton {
                    th: root.th; primary: true; text: "保存并离开"
                    onClicked: {
                        if (!adminRulesPane.saveUnsavedChanges()) return
                        var act = root.pendingLeaveAction
                        adminUnsavedLeaveDialog.close()
                        root.toastRequested("已保存管理端修改")
                        if (act === "logout") root.requestLogout()
                        else root.requestBackToClient()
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
