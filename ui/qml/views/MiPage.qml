import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"
import "mi"

/* MI 流程卡主容器：协调历史列表、新建向导、四页签编辑工作台、管理端工作台与全局弹窗。 */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool darkMode: false
    signal toggleDarkMode(bool nextDark, var originItem)
    signal toastRequested(string message)

    // viewMode: "list" | "editor" | "admin"
    property string viewMode: "list"
    property var libraryData: ({})
    property var libraryCache: ({
        officialModules: [],
        moduleNameMap: {},
        anchorOptions: [],
        anchorOptionsWithEnd: [{ key: "", label: "自动放到流程末尾（FQC之前）" }],
        anchorLabelMap: {},
        materialTypeMap: {},
        groupsByType: {},
        groupById: {},
        groupNameMap: {},
        materialsByType: {},
        materialById: {},
        bindingsByType: {},
        bindingsByScope: {},
        bindingCountByType: {},
        bindingCountByGroup: {},
        bindingCountByMaterial: {},
        paramCategories: [],
        paramCategoryByKey: {},
        keywordParamCategories: [],
        paramItemsByKey: {}
    })
    property var documentsList: []
    property var currentDoc: null
    property bool docDirty: false
    property string searchKeyword: ""
    property string filterBoardType: ""

    // 弹窗暂存状态
    property var pendingPackInfo: null
    property string pendingDeleteDocId: ""
    property string pendingDeleteDocLabel: ""
    property string pendingDupDocId: ""
    property string pendingDupSourceModel: ""

    function deepClone(obj) {
        return JSON.parse(JSON.stringify(obj))
    }

    function parseResult(raw) {
        try {
            var res = JSON.parse(raw)
            if (res && !res.ok && res.error) {
                root.toastRequested(res.error)
            }
            return res
        } catch (e) {
            root.toastRequested("返回数据解析失败：" + e)
            return { ok: false, error: String(e), data: null }
        }
    }

    function buildLibraryCache(lib) {
        var data = lib || {}
        var officialModules = []
        var moduleNameMap = {}
        var anchorOptions = []
        var anchorOptionsWithEnd = [{ key: "", label: "自动放到流程末尾（FQC之前）" }]
        var anchorLabelMap = {}
        var seenAnchor = {}
        var allMods = Array.isArray(data.process_modules) ? data.process_modules : []
        for (var i = 0; i < allMods.length; i++) {
            var m = allMods[i]
            if (m.scope !== "official")
                continue
            officialModules.push(m)
            moduleNameMap[m.id] = m.name || "未命名工序"
            var steps = Array.isArray(m.steps) ? m.steps : []
            for (var j = 0; j < steps.length; j++) {
                var ak = (steps[j].anchor_key || "").trim()
                if (ak && !seenAnchor[ak]) {
                    seenAnchor[ak] = true
                    var lbl = steps[j].name || m.name || ak
                    var opt = { key: ak, label: lbl }
                    anchorOptions.push(opt)
                    anchorOptionsWithEnd.push(opt)
                    anchorLabelMap[ak] = lbl
                }
            }
            var mak = (m.anchor_key || "").trim()
            if (mak && !seenAnchor[mak]) {
                seenAnchor[mak] = true
                var mlbl = m.name || mak
                var mopt = { key: mak, label: mlbl }
                anchorOptions.push(mopt)
                anchorOptionsWithEnd.push(mopt)
                anchorLabelMap[mak] = mlbl
            }
        }
        var materialTypeMap = {}
        var mtypes = Array.isArray(data.material_types) ? data.material_types : []
        for (var t = 0; t < mtypes.length; t++)
            materialTypeMap[mtypes[t].key] = mtypes[t]

        var groupsByType = {}
        var groupById = {}
        var groupNameMap = {}
        var groups = Array.isArray(data.material_groups) ? data.material_groups : []
        for (var g = 0; g < groups.length; g++) {
            var grp = groups[g]
            var gk = grp.material_type_key || ""
            if (!groupsByType[gk]) groupsByType[gk] = []
            groupsByType[gk].push(grp)
            groupById[grp.id] = grp
            groupNameMap[grp.id] = grp.name || "未命名分组"
        }

        var materialsByType = {}
        var materialById = {}
        var mats = Array.isArray(data.official_materials) ? data.official_materials : []
        for (var k = 0; k < mats.length; k++) {
            var mk = mats[k].material_type_key || ""
            if (!materialsByType[mk]) materialsByType[mk] = []
            materialsByType[mk].push(mats[k])
            if (mats[k].id) materialById[mats[k].id] = mats[k]
        }

        var bindingsByType = {}
        var bindingsByScope = {}
        var bindingCountByType = {}
        var bindingCountByGroup = {}
        var bindingCountByMaterial = {}
        var binds = Array.isArray(data.material_bindings) ? data.material_bindings : []
        for (var b = 0; b < binds.length; b++) {
            var bind = binds[b]
            var bk = bind.material_type_key || ""
            var st = bind.scope_type || "type"
            var tid = st === "type" ? "" : (bind.target_id || "")
            var sk = bk + "|" + st + "|" + tid
            if (!bindingsByType[bk]) bindingsByType[bk] = []
            bindingsByType[bk].push(bind)
            if (!bindingsByScope[sk]) bindingsByScope[sk] = []
            bindingsByScope[sk].push(bind)
            if (st === "type")
                bindingCountByType[bk] = (bindingCountByType[bk] || 0) + 1
            else if (st === "group" && tid)
                bindingCountByGroup[tid] = (bindingCountByGroup[tid] || 0) + 1
            else if (st === "material" && tid)
                bindingCountByMaterial[tid] = (bindingCountByMaterial[tid] || 0) + 1
        }

        var paramItemsByKey = {}
        var pitems = Array.isArray(data.param_dict_items) ? data.param_dict_items : []
        for (var p = 0; p < pitems.length; p++) {
            var pk = pitems[p].dict_key || ""
            if (!paramItemsByKey[pk]) paramItemsByKey[pk] = []
            paramItemsByKey[pk].push(pitems[p])
        }

        var paramCategories = Array.isArray(data.param_dict_categories) ? data.param_dict_categories : []
        var paramCategoryByKey = {}
        var keywordParamCategories = []
        var paramDicts = (data.param_dicts && typeof data.param_dicts === "object") ? data.param_dicts : {}
        for (var pc = 0; pc < paramCategories.length; pc++) {
            var cat = paramCategories[pc]
            paramCategoryByKey[cat.key] = cat
            var kws = Array.isArray(cat.keywords) ? cat.keywords : []
            var opts = Array.isArray(paramDicts[cat.key]) ? paramDicts[cat.key] : []
            if (kws.length > 0 && opts.length > 0) {
                keywordParamCategories.push({
                    key: cat.key,
                    label: cat.label || cat.key,
                    keywords: kws,
                    options: opts
                })
            }
        }

        return {
            officialModules: officialModules,
            moduleNameMap: moduleNameMap,
            anchorOptions: anchorOptions,
            anchorOptionsWithEnd: anchorOptionsWithEnd,
            anchorLabelMap: anchorLabelMap,
            materialTypeMap: materialTypeMap,
            groupsByType: groupsByType,
            groupById: groupById,
            groupNameMap: groupNameMap,
            materialsByType: materialsByType,
            materialById: materialById,
            bindingsByType: bindingsByType,
            bindingsByScope: bindingsByScope,
            bindingCountByType: bindingCountByType,
            bindingCountByGroup: bindingCountByGroup,
            bindingCountByMaterial: bindingCountByMaterial,
            paramCategories: paramCategories,
            paramCategoryByKey: paramCategoryByKey,
            keywordParamCategories: keywordParamCategories,
            paramItemsByKey: paramItemsByKey
        }
    }

    function syncLibraryFromApi() {
        if (!miApi)
            return
        try {
            var parsed = JSON.parse(miApi.libraryJson || "{}")
            root.libraryData = parsed || {}
            root.libraryCache = buildLibraryCache(root.libraryData)
        } catch (e) {
            root.libraryData = {}
            root.libraryCache = buildLibraryCache({})
        }
    }

    function syncDocumentsFromApi() {
        if (!miApi)
            return
        try {
            var parsed = JSON.parse(miApi.documentsJson || "[]")
            root.documentsList = Array.isArray(parsed) ? parsed : []
        } catch (e) {
            root.documentsList = []
        }
    }

    function refreshDocuments(keyword, boardType) {
        root.searchKeyword = keyword !== undefined ? keyword : root.searchKeyword
        root.filterBoardType = boardType !== undefined ? boardType : root.filterBoardType
        if (!miApi)
            return
        miApi.refreshDocuments(root.searchKeyword, root.filterBoardType)
    }

    function openDocument(docId) {
        if (!miApi || !docId)
            return
        var res = parseResult(miApi.loadDocument(docId))
        if (res.ok && res.data) {
            root.currentDoc = res.data
            root.docDirty = false
            root.viewMode = "editor"
        }
    }

    function saveCurrentDocument(docObj, silent) {
        if (!miApi || !docObj)
            return null
        var res = parseResult(miApi.saveDocument(JSON.stringify(docObj)))
        if (res.ok && res.data) {
            root.currentDoc = res.data
            root.docDirty = false
            if (!silent)
                root.toastRequested("MI 单据已保存：" + res.data.header.model_no)
            return res.data
        }
        return null
    }

    function exportCurrentDocument(docObj) {
        if (!miApi || !docObj)
            return
        if (!docObj.header || !String(docObj.header.model_no || "").trim()) {
            root.toastRequested("请先填写生产型号后再导出 Excel")
            return
        }
        var res = parseResult(miApi.chooseAndExportExcel(JSON.stringify(docObj)))
        if (res.ok && res.data && res.data.file_path) {
            root.toastRequested("已导出 Excel：" + res.data.file_path)
        }
    }

    function startImportPack() {
        if (!miApi)
            return
        var res = parseResult(miApi.chooseAndInspectPack())
        if (res.ok && res.data) {
            root.pendingPackInfo = res.data
            importPackDialog.open()
        }
    }

    function openAdminOrLogin() {
        if (miApi && miApi.isAdmin) {
            root.viewMode = "admin"
        } else {
            adminUserField.text = "admin"
            adminPassField.text = ""
            adminLoginError.text = ""
            adminLoginDialog.open()
            adminPassField.forceActiveFocus()
        }
    }

    Component.onCompleted: {
        syncLibraryFromApi()
        syncDocumentsFromApi()
    }

    Connections {
        target: miApi
        function onLibraryChanged() { root.syncLibraryFromApi() }
        function onDocumentsChanged() { root.syncDocumentsFromApi() }
        function onAdminStateChanged() {
            if (!miApi.isAdmin && root.viewMode === "admin")
                root.viewMode = "list"
        }
    }

    StackLayout {
        anchors.fill: parent
        currentIndex: root.viewMode === "editor" ? 1 : (root.viewMode === "admin" ? 2 : 0)

        MiListView {
            id: listView
            Layout.fillWidth: true
            Layout.fillHeight: true
            th: root.th
            miApi: root.miApi
            darkMode: root.darkMode
            libraryData: root.libraryData
            documentsList: root.documentsList
            searchKeyword: root.searchKeyword
            filterBoardType: root.filterBoardType
            onToggleDarkMode: root.toggleDarkMode(nextDark, originItem)
            onRequestNewMi: wizardDialog.openFresh()
            onRequestImportPack: root.startImportPack()
            onRequestAdminMode: root.openAdminOrLogin()
            onRequestRefresh: root.refreshDocuments(keyword, boardType)
            onRequestOpenDoc: root.openDocument(docId)
            onRequestDuplicateDoc: {
                root.pendingDupDocId = docId
                root.pendingDupSourceModel = modelNo
                dupModelField.text = modelNo + "-COPY"
                duplicateDialog.open()
                dupModelField.forceActiveFocus()
            }
            onRequestDeleteDoc: {
                root.pendingDeleteDocId = docId
                root.pendingDeleteDocLabel = modelNo
                deleteDocDialog.open()
            }
        }

        MiEditorView {
            id: editorView
            Layout.fillWidth: true
            Layout.fillHeight: true
            th: root.th
            miApi: root.miApi
            hostWidth: root.hostWidth
            hostHeight: root.hostHeight
            darkMode: root.darkMode
            libraryData: root.libraryData
            libraryCache: root.libraryCache
            doc: root.currentDoc
            dirty: root.docDirty
            onToggleDarkMode: root.toggleDarkMode(nextDark, originItem)
            onDocModified: {
                root.currentDoc = updatedDoc
                root.docDirty = true
            }
            onDocMutatedInPlace: root.docDirty = true
            onRequestBack: {
                root.viewMode = "list"
                root.refreshDocuments()
            }
            onRequestSave: root.saveCurrentDocument(updatedDoc, false)
            onRequestExport: root.exportCurrentDocument(updatedDoc)
            onToastRequested: root.toastRequested(message)
        }

        MiAdminView {
            id: adminView
            Layout.fillWidth: true
            Layout.fillHeight: true
            th: root.th
            miApi: root.miApi
            hostWidth: root.hostWidth
            hostHeight: root.hostHeight
            darkMode: root.darkMode
            libraryData: root.libraryData
            libraryCache: root.libraryCache
            onToggleDarkMode: root.toggleDarkMode(nextDark, originItem)
            onRequestBackToClient: root.viewMode = "list"
            onRequestLogout: {
                if (miApi) {
                    miApi.logoutAdmin()
                    root.toastRequested("已退出管理端，切回普通用户模式")
                }
                root.viewMode = "list"
            }
            onToastRequested: root.toastRequested(message)
        }
    }

    /* ---- 新建 MI 向导弹窗 ---- */
    MiWizardDialog {
        id: wizardDialog
        th: root.th
        miApi: root.miApi
        hostWidth: root.hostWidth
        hostHeight: root.hostHeight
        libraryData: root.libraryData
        onDraftGenerated: {
            root.currentDoc = draftDoc
            root.docDirty = true
            root.viewMode = "editor"
            root.toastRequested("已自动合成 MI 草稿，可继续拖拽调整后保存或导出")
        }
        onToastRequested: root.toastRequested(message)
    }

    /* ---- 管理员登录弹窗 ---- */
    ModalDialog {
        id: adminLoginDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 420
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "切换至管理端"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "输入管理员账号与密码进入工艺库管理端（默认账号 admin，初始密码 xytd1234）。"
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                wrapMode: Text.WordWrap
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: root.th.gapXs
                Text { text: "管理员账号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                InputField { id: adminUserField; Layout.fillWidth: true; th: root.th; text: "admin" }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: root.th.gapXs
                Text { text: "管理员密码"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                InputField {
                    id: adminPassField
                    Layout.fillWidth: true
                    th: root.th
                    echoMode: TextInput.Password
                    placeholderText: "请输入管理员密码"
                    onAccepted: adminLoginConfirmBtn.clicked()
                }
            }
            Text {
                id: adminLoginError
                Layout.fillWidth: true
                visible: text !== ""
                color: root.th.badFg
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: root.th.gapS
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: adminLoginDialog.close() }
                AppButton {
                    id: adminLoginConfirmBtn
                    th: root.th
                    primary: true
                    text: "进入管理端"
                    onClicked: {
                        if (!root.miApi)
                            return
                        var res = JSON.parse(root.miApi.loginAdmin(adminUserField.text, adminPassField.text))
                        if (res.ok) {
                            adminLoginDialog.close()
                            root.viewMode = "admin"
                            root.toastRequested("已进入管理端模式")
                        } else {
                            adminLoginError.text = res.error || "登录失败"
                        }
                    }
                }
            }
        }
    }

    /* ---- 一键导入官方数据包确认弹窗 ---- */
    ModalDialog {
        id: importPackDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 500
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "确认导入官方工艺数据包"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: packSummaryCol.implicitHeight + root.th.gapL * 2
                radius: root.th.radiusControl
                color: root.th.surfaceSubtle
                border.width: 1
                border.color: root.th.border
                ColumnLayout {
                    id: packSummaryCol
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                    spacing: root.th.gapXs
                    Text {
                        Layout.fillWidth: true
                        text: "文件：" + (root.pendingPackInfo ? (root.pendingPackInfo.file_path || "") : "")
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                        elide: Text.ElideMiddle
                    }
                    Text {
                        text: "版本：" + (root.pendingPackInfo ? (root.pendingPackInfo.library_version || "-") : "-") +
                              "    导出时间：" + (root.pendingPackInfo ? (root.pendingPackInfo.exported_at || "-") : "-")
                        color: root.th.textSecondary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: {
                            var c = (root.pendingPackInfo && root.pendingPackInfo.counts) ? root.pendingPackInfo.counts : null
                            if (!c) return ""
                            return "包含内容：物料类型 " + (c.material_types || 0) +
                                   " 类 · 官方材料 " + (c.official_materials || 0) +
                                   " 条 · 官方模块 " + (c.official_modules || 0) +
                                   " 个 · 物料绑定 " + (c.material_bindings || 0) +
                                   " 条 · 板类框架 " + (c.board_frameworks || 0) +
                                   " 套 · 客户规则 " + (c.customer_rules || 0) + " 条"
                        }
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                text: "导入将仅更新官方字典、模块、框架与客户规则；你本地自定义的工艺模块与所有已保存的历史 MI 单据将完整保留。"
                color: root.th.okFg
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: importPackDialog.close() }
                AppButton {
                    th: root.th
                    primary: true
                    text: "确认导入更新"
                    onClicked: {
                        if (!root.miApi || !root.pendingPackInfo)
                            return
                        var res = root.parseResult(root.miApi.importPackFromPath(root.pendingPackInfo.file_path))
                        if (res.ok) {
                            importPackDialog.close()
                            root.toastRequested("官方工艺库已成功更新至 " + (root.pendingPackInfo.library_version || "最新版本"))
                        }
                    }
                }
            }
        }
    }

    /* ---- 复制为新 MI 弹窗 ---- */
    ModalDialog {
        id: duplicateDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 420
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "复制为新 MI 单据"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Text {
                text: "源型号：" + root.pendingDupSourceModel
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
            }
            InputField {
                id: dupModelField
                Layout.fillWidth: true
                th: root.th
                placeholderText: "请输入新的生产型号"
                onAccepted: dupConfirmBtn.clicked()
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: duplicateDialog.close() }
                AppButton {
                    id: dupConfirmBtn
                    th: root.th
                    primary: true
                    text: "复制并打开"
                    onClicked: {
                        if (!root.miApi)
                            return
                        var res = root.parseResult(root.miApi.duplicateDocument(root.pendingDupDocId, dupModelField.text))
                        if (res.ok && res.data) {
                            duplicateDialog.close()
                            root.currentDoc = res.data
                            root.docDirty = false
                            root.viewMode = "editor"
                            root.toastRequested("已复制生成新 MI：" + res.data.header.model_no)
                        }
                    }
                }
            }
        }
    }

    /* ---- 删除单据确认弹窗 ---- */
    ModalDialog {
        id: deleteDocDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 400
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: "确认删除 MI 存档"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "确定删除型号为「" + root.pendingDeleteDocLabel + "」的本地 MI 存档？此操作不可撤销。"
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBody
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: deleteDocDialog.close() }
                AppButton {
                    th: root.th
                    primary: true
                    text: "确认删除"
                    onClicked: {
                        if (!root.miApi)
                            return
                        var res = root.parseResult(root.miApi.deleteDocument(root.pendingDeleteDocId))
                        if (res.ok) {
                            deleteDocDialog.close()
                            root.toastRequested("已删除 MI 存档")
                        }
                    }
                }
            }
        }
    }
}
