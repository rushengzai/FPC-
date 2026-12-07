import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiShared.js" as MiShared

/* 管理端双视图规则工作台（基于预计算 libraryCache 与自研 MiSelect，支持脏状态切换拦截）：
   mode === 0: 产品板类默认流程框架（左选板类 / 中排顺序 / 右搜官方工序库一键加入或编辑）
   mode === 1: 客户特殊要求规则配置（按客户编码维护专属备注、参数覆盖与追加模块） */
Item {
    id: root
    property QtObject th
    property var miApi
    property var libraryData: ({})
    property var libraryCache: ({})
    property var templateSchema: null
    property int mode: 0
    readonly property bool isGenericEdition: !!(miApi && miApi.isGenericEdition)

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

    function effectiveTargetFieldOptions() {
        if (root.isGenericEdition && root.templateSchema && root.templateSchema.flow_table && Array.isArray(root.templateSchema.flow_table.columns)) {
            var cols = root.templateSchema.flow_table.columns
            var out = []
            for (var i = 0; i < cols.length; i++) {
                if (cols[i].role === "custom" && cols[i].input_type !== "auto_seq")
                    out.push({ key: "custom:" + cols[i].key, label: cols[i].label || cols[i].key })
            }
            if (out.length > 0)
                return out
        }
        return targetFieldOptions
    }

    property string selectedBoardType: ""
    property var editingFramework: null
    property bool frameworkDirty: false
    property string moduleSearch: ""
    property var filteredOfficialModules: []

    // 默认流程拖拽状态："" | "reorder" | "module"
    property string fwDragMode: ""
    property var fwDragPayload: null
    property int fwDragSourceIndex: -1
    property int fwDropInsertIndex: -1
    property string fwDragGhostTitle: ""
    property real fwDragGhostX: 0
    property real fwDragGhostY: 0
    property real _fwDragLastGlobalX: 0
    property real _fwDragLastGlobalY: 0

    property string selectedCustomerCode: ""
    property var editingCustomer: null
    property bool customerDirty: false
    property string pendingSwitchKind: "" // "framework" | "customer"
    property var pendingSwitchTarget: null

    /* 原生 ListModel 驱动默认流程：拖拽/上移/下移/增删 0 重建、0 跳顶，并支持平滑补位动画 */
    ListModel {
        id: fwStepModel
    }

    function deepClone(obj) { return MiShared.deepClone(obj) }

    function callApi(raw) {
        return MiShared.callBridge(raw, root.toastRequested)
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

    function rebuildFwStepModel(keepScrollY) {
        fwStepModel.clear()
        var ids = (root.editingFramework && Array.isArray(root.editingFramework.module_ids))
                  ? root.editingFramework.module_ids : []
        for (var i = 0; i < ids.length; i++)
            fwStepModel.append({ modId: String(ids[i]) })
        if (keepScrollY !== undefined && keepScrollY > 0) {
            var maxY = Math.max(0, fwModListView.contentHeight - fwModListView.height)
            fwModListView.contentY = Math.min(keepScrollY, maxY)
        }
    }

    function moveFrameworkStep(fromIdx, toIdx) {
        if (!root.editingFramework || !Array.isArray(root.editingFramework.module_ids))
            return
        var ids = root.editingFramework.module_ids
        if (fromIdx < 0 || fromIdx >= ids.length)
            return
        var target = Math.max(0, Math.min(ids.length, toIdx))
        if (target === fromIdx || target === fromIdx + 1)
            return
        var moved = ids.splice(fromIdx, 1)[0]
        var finalIdx = target > fromIdx ? target - 1 : target
        ids.splice(finalIdx, 0, moved)
        fwStepModel.move(fromIdx, finalIdx, 1)
        root.frameworkDirty = true
    }

    function insertFrameworkModule(modId, insertIdx) {
        if (!root.editingFramework || !modId)
            return
        if (!Array.isArray(root.editingFramework.module_ids))
            root.editingFramework.module_ids = []
        var ids = root.editingFramework.module_ids
        var pos = (insertIdx >= 0 && insertIdx <= ids.length) ? insertIdx : ids.length
        ids.splice(pos, 0, modId)
        fwStepModel.insert(pos, { modId: String(modId) })
        root.frameworkDirty = true
    }

    function removeFrameworkStep(idx) {
        if (!root.editingFramework || !Array.isArray(root.editingFramework.module_ids))
            return
        var ids = root.editingFramework.module_ids
        if (idx < 0 || idx >= ids.length)
            return
        ids.splice(idx, 1)
        fwStepModel.remove(idx, 1)
        root.frameworkDirty = true
    }

    function isNoOpFwDrop(insertIdx) {
        return root.fwDragMode === "reorder" &&
               (insertIdx === root.fwDragSourceIndex || insertIdx === root.fwDragSourceIndex + 1)
    }

    function updateFwDragTarget(globalX, globalY) {
        root._fwDragLastGlobalX = globalX
        root._fwDragLastGlobalY = globalY
        root.fwDragGhostX = globalX + 14
        root.fwDragGhostY = globalY - 16
        var pt = fwModListView.mapFromItem(root, globalX, globalY)
        if (pt.x < 0 || pt.x > fwModListView.width || pt.y < 0 || pt.y > fwModListView.height) {
            root.fwDropInsertIndex = -1
            return
        }
        if (fwStepModel.count === 0) {
            root.fwDropInsertIndex = 0
            return
        }
        var probeX = Math.max(12, Math.min(pt.x, fwModListView.width - 20))
        var contentY = pt.y + fwModListView.contentY
        var idx = fwModListView.indexAt(probeX, contentY)
        if (idx === -1) {
            var nextIdx = fwModListView.indexAt(probeX, contentY + fwModListView.spacing + 2)
            if (nextIdx !== -1)
                root.fwDropInsertIndex = nextIdx
            else
                root.fwDropInsertIndex = (contentY <= 8) ? 0 : fwStepModel.count
        } else {
            var item = fwModListView.itemAtIndex(idx)
            if (item && contentY > item.y + item.height * 0.5)
                root.fwDropInsertIndex = idx + 1
            else
                root.fwDropInsertIndex = idx
        }
    }

    function finishFwDrag() {
        fwEdgeScrollTimer.stop()
        var dragKind = root.fwDragMode
        var insertAt = root.fwDropInsertIndex
        var payload = root.fwDragPayload
        var srcIdx = root.fwDragSourceIndex
        root.fwDragMode = ""
        root.fwDragPayload = null
        root.fwDragSourceIndex = -1
        root.fwDropInsertIndex = -1
        if (insertAt < 0)
            return
        if (dragKind === "reorder" && srcIdx >= 0) {
            moveFrameworkStep(srcIdx, insertAt)
        } else if (dragKind === "module" && payload) {
            insertFrameworkModule(payload, insertAt)
        }
    }

    function cancelFwDrag() {
        fwEdgeScrollTimer.stop()
        root.fwDragMode = ""
        root.fwDragPayload = null
        root.fwDragSourceIndex = -1
        root.fwDropInsertIndex = -1
    }

    Timer {
        id: fwEdgeScrollTimer
        interval: 25
        repeat: true
        running: root.fwDragMode !== ""
        onTriggered: {
            var pt = fwModListView.mapFromItem(root, root._fwDragLastGlobalX, root._fwDragLastGlobalY)
            if (pt.x < 0 || pt.x > fwModListView.width)
                return
            var maxY = Math.max(0, fwModListView.contentHeight - fwModListView.height)
            if (maxY <= 0)
                return
            var delta = 0
            if (pt.y >= 0 && pt.y < 44)
                delta = -Math.max(6, Math.round((44 - pt.y) * 0.45))
            else if (pt.y > fwModListView.height - 44 && pt.y <= fwModListView.height)
                delta = Math.max(6, Math.round((pt.y - (fwModListView.height - 44)) * 0.45))
            if (delta !== 0) {
                fwModListView.contentY = Math.max(0, Math.min(maxY, fwModListView.contentY + delta))
                root.updateFwDragTarget(root._fwDragLastGlobalX, root._fwDragLastGlobalY)
            }
        }
    }

    function selectFramework(fw) {
        cancelFwDrag()
        var sameBoard = !!(fw && fw.board_type === selectedBoardType)
        var keepY = sameBoard ? fwModListView.contentY : 0
        selectedBoardType = fw ? fw.board_type : ""
        editingFramework = fw ? deepClone(fw) : null
        frameworkDirty = false
        rebuildFwStepModel(keepY)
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

    onModeChanged: if (mode !== 0) cancelFwDrag()
    onLibraryCacheChanged: syncSelections()
    onLibraryDataChanged: syncSelections()
    Component.onCompleted: syncSelections()

    StackLayout {
        anchors.fill: parent
        currentIndex: root.mode

        /* ==================== 0: 流程模板与工序库 ==================== */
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
                                  fwStepModel.count + " 步）"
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
                                if (res.ok) { root.cancelFwDrag(); root.selectedBoardType = ""; root.editingFramework = null; root.frameworkDirty = false; fwStepModel.clear(); root.toastRequested("已删除该产品模板") }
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
                        text: "拖动工序条可调顺序，也可从右侧工序库直接拖入指定位置，改完点「保存流程」生效"
                        color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
                    }

                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true

                        ListView {
                            id: fwModListView
                            anchors.fill: parent
                            clip: true
                            spacing: 2
                            cacheBuffer: 3000
                            interactive: root.fwDragMode === ""
                            boundsBehavior: Flickable.StopAtBounds
                            model: fwStepModel
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                            moveDisplaced: Transition {
                                NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
                            }
                            removeDisplaced: Transition {
                                NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
                            }
                            addDisplaced: Transition {
                                NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
                            }

                            delegate: Item {
                                id: fwRowWrap
                                property int mIdx: index
                                property bool isDraggingSelf: root.fwDragMode === "reorder" && root.fwDragSourceIndex === mIdx
                                width: fwModListView.width - 10
                                height: 48

                                /* 顶部插入指示线 */
                                Rectangle {
                                    visible: root.fwDragMode !== "" && root.fwDropInsertIndex === fwRowWrap.mIdx && !root.isNoOpFwDrop(root.fwDropInsertIndex)
                                    anchors { left: parent.left; right: parent.right; top: parent.top }
                                    height: 3
                                    radius: 2
                                    color: root.th.brand
                                    z: 10
                                }

                                /* 底部插入指示线（仅最后一项） */
                                Rectangle {
                                    visible: root.fwDragMode !== "" && fwRowWrap.mIdx === fwStepModel.count - 1 && root.fwDropInsertIndex === fwStepModel.count && !root.isNoOpFwDrop(root.fwDropInsertIndex)
                                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                                    height: 3
                                    radius: 2
                                    color: root.th.brand
                                    z: 10
                                }

                                Rectangle {
                                    id: fwRowCard
                                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                                    height: 42
                                    radius: 8
                                    opacity: fwRowWrap.isDraggingSelf ? 0.42 : 1.0
                                    color: (rowDragArea.containsMouse && root.fwDragMode === "") ? root.th.surfaceHover : root.th.surfaceSubtle
                                    border.width: 1
                                    border.color: (rowDragArea.containsMouse && root.fwDragMode === "") ? root.th.brandLine : root.th.border

                                    /* 整行抓手拖拽（按钮区位于上层，点击按钮不受影响） */
                                    MouseArea {
                                        id: rowDragArea
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        preventStealing: true
                                        cursorShape: dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                                        property point pressPt: Qt.point(0, 0)
                                        property bool dragging: false
                                        onPressed: {
                                            pressPt = Qt.point(mouse.x, mouse.y)
                                            dragging = false
                                        }
                                        onPositionChanged: {
                                            if (!pressed) return
                                            if (!dragging && (Math.abs(mouse.y - pressPt.y) > 5 || Math.abs(mouse.x - pressPt.x) > 5)) {
                                                dragging = true
                                                root.fwDragMode = "reorder"
                                                root.fwDragSourceIndex = fwRowWrap.mIdx
                                                root.fwDragGhostTitle = "移动 #" + (fwRowWrap.mIdx + 1) + " " + root.moduleName(model.modId)
                                            }
                                            if (dragging) {
                                                var g = rowDragArea.mapToItem(root, mouse.x, mouse.y)
                                                root.updateFwDragTarget(g.x, g.y)
                                            }
                                        }
                                        onReleased: {
                                            if (dragging) {
                                                dragging = false
                                                root.finishFwDrag()
                                            }
                                        }
                                        onCanceled: {
                                            if (dragging) {
                                                dragging = false
                                                root.cancelFwDrag()
                                            }
                                        }
                                    }

                                    RowLayout {
                                        anchors { fill: parent; leftMargin: 10; rightMargin: 8 }
                                        spacing: 6
                                        Text {
                                            text: "⋮⋮"
                                            color: rowDragArea.containsMouse ? root.th.brand : root.th.textTertiary
                                            font.pixelSize: 13
                                            Layout.preferredWidth: 16
                                            horizontalAlignment: Text.AlignHCenter
                                        }
                                        Text { text: (fwRowWrap.mIdx + 1) + "."; color: root.th.brand; font.pixelSize: root.th.fsBody; font.bold: true; Layout.preferredWidth: 30 }
                                        Text { Layout.fillWidth: true; text: root.moduleName(model.modId); color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; elide: Text.ElideRight }
                                        AppButton {
                                            th: root.th; implicitWidth: 48; implicitHeight: 28; text: "上移"; enabled: fwRowWrap.mIdx > 0
                                            onClicked: root.moveFrameworkStep(fwRowWrap.mIdx, fwRowWrap.mIdx - 1)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 48; implicitHeight: 28; text: "下移"; enabled: fwRowWrap.mIdx < fwStepModel.count - 1
                                            onClicked: root.moveFrameworkStep(fwRowWrap.mIdx, fwRowWrap.mIdx + 2)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 48; implicitHeight: 28; text: "移除"
                                            onClicked: root.removeFrameworkStep(fwRowWrap.mIdx)
                                        }
                                    }
                                }
                            }
                        }

                        /* 空流程拖放引导 */
                        Rectangle {
                            visible: fwStepModel.count === 0
                            anchors.centerIn: parent
                            width: Math.min(parent.width - 24, 340)
                            height: 96
                            radius: root.th.radiusControl
                            color: root.fwDragMode === "module" ? root.th.brandSoft : root.th.surfaceSubtle
                            border.width: root.fwDragMode === "module" ? 2 : 1
                            border.color: root.fwDragMode === "module" ? root.th.brand : root.th.border
                            ColumnLayout {
                                anchors.centerIn: parent
                                spacing: 4
                                Text {
                                    Layout.alignment: Qt.AlignHCenter
                                    text: root.fwDragMode === "module" ? "松手加入默认流程" : "当前默认流程为空"
                                    color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBody; font.bold: true
                                }
                                Text {
                                    Layout.alignment: Qt.AlignHCenter
                                    text: "从右侧标准工序库拖入，或点击「+ 加入流程」"
                                    color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption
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
                        interactive: root.fwDragMode === ""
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

                            MouseArea {
                                id: modRowHover
                                anchors.fill: parent
                                hoverEnabled: true
                                preventStealing: true
                                cursorShape: root.editingFramework ? (dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor) : Qt.ArrowCursor
                                property point pressPt: Qt.point(0, 0)
                                property bool dragging: false
                                onPressed: {
                                    pressPt = Qt.point(mouse.x, mouse.y)
                                    dragging = false
                                }
                                onPositionChanged: {
                                    if (!pressed || !root.editingFramework) return
                                    if (!dragging && (Math.abs(mouse.x - pressPt.x) > 5 || Math.abs(mouse.y - pressPt.y) > 5)) {
                                        dragging = true
                                        root.fwDragMode = "module"
                                        root.fwDragPayload = modelData.id
                                        root.fwDragGhostTitle = "拖入：" + (modelData.name || "工序")
                                    }
                                    if (dragging) {
                                        var g = modRowHover.mapToItem(root, mouse.x, mouse.y)
                                        root.updateFwDragTarget(g.x, g.y)
                                    }
                                }
                                onReleased: {
                                    if (dragging) {
                                        dragging = false
                                        root.finishFwDrag()
                                    }
                                }
                                onCanceled: {
                                    if (dragging) {
                                        dragging = false
                                        root.cancelFwDrag()
                                    }
                                }
                            }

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
                                            root.insertFrameworkModule(modelData.id, fwStepModel.count)
                                            fwModListView.positionViewAtEnd()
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

        /* ==================== 1: 客户特殊要求 ==================== */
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
                                var fieldOpts = root.effectiveTargetFieldOptions()
                                var firstField = fieldOpts.length > 0 ? fieldOpts[0].key : "remark"
                                n.rules.push({ uid: "", action: "append_note", anchor_key: firstAnchor, position: "after", module_id: "", target_field: firstField, text_payload: "" })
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
                                        model: root.effectiveTargetFieldOptions()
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

    /* ---- 拖拽跟手悬浮预览 ---- */
    Rectangle {
        visible: root.fwDragMode !== ""
        x: Math.max(0, Math.min(root.width - width, root.fwDragGhostX))
        y: Math.max(0, Math.min(root.height - height, root.fwDragGhostY))
        width: fwGhostText.implicitWidth + 28
        height: 34
        radius: root.th.radiusControl
        color: root.th.brandStrong
        opacity: 0.92
        z: 999
        Text {
            id: fwGhostText
            anchors.centerIn: parent
            text: root.fwDragGhostTitle
            color: root.th.surface
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsBodySmall
            font.bold: true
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
