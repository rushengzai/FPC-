import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 主件流程编排工作台（底层重构版）：
   - 拖拽防列表抢断（preventStealing + 锁滚动 + 上下边缘自动滚动）；
   - 文字输入原地实时生效免回车，结构改动精准锚定滚动位置绝不跳回顶部；
   - 工序说明整行全宽多行自适应 + 一键大框专注编辑；
   - 点击空白自动取消输入框焦点与选中高亮，聚焦输入框自动联动当前行高亮；
   - 按管理端配置的触发关键词自动弹出常用下拉选词器（如油墨、沉镍金等）。 */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property var libraryData: ({})
    property var libraryCache: ({})
    property string modelNo: ""
    property var steps: []

    signal stepsChangedRequested(var nextSteps)
    signal stepsMutatedInPlace()
    signal toastRequested(string message)

    property bool drawerOpen: true
    property string moduleScopeFilter: "all" // all | official | local
    property string moduleSearch: ""
    property int selectedStepIndex: -1

    // 滚动位置锚定（仅结构变化后精确恢复，彻底告别删/插跳回顶部）
    property real _savedScrollY: -1

    // 统一拖拽状态：mode = "" | "module" | "reorder"
    property string dragMode: ""
    property var dragPayload: null
    property int dragSourceIndex: -1
    property int dropInsertIndex: -1
    property string dragGhostTitle: ""
    property real dragGhostX: 0
    property real dragGhostY: 0
    property real _dragLastGlobalX: 0
    property real _dragLastGlobalY: 0

    // 工序说明大框编辑弹窗状态
    property int bigEditStepIdx: -1
    property int bigEditSubIdx: -1 // -1 表示编辑主行说明，>=0 表示编辑连体子行说明
    property string bigEditTitle: ""
    property var bigEditMatchedCats: []

    // 本地模块新建/编辑弹窗暂存
    property string editingLocalModuleId: ""
    property var editingLocalSteps: []

    // 空白点击焦点吸收器
    Item { id: focusSink }

    function clearSelectionAndFocus() {
        root.selectedStepIndex = -1
        focusSink.forceActiveFocus()
    }

    function deepClone(obj) {
        return JSON.parse(JSON.stringify(obj))
    }

    function genUid(prefix) {
        return (prefix || "u") + "_" + Date.now() + "_" + Math.floor(Math.random() * 100000)
    }

    function allModules() {
        return (libraryData && Array.isArray(libraryData.process_modules)) ? libraryData.process_modules : []
    }

    function filteredModules() {
        var list = allModules()
        var kw = (moduleSearch || "").trim().toLowerCase()
        var out = []
        for (var i = 0; i < list.length; i++) {
            var m = list[i]
            if (moduleScopeFilter !== "all" && m.scope !== moduleScopeFilter)
                continue
            if (kw) {
                var hay = ((m.name || "") + " " + (m.category || "")).toLowerCase()
                if (hay.indexOf(kw) === -1)
                    continue
            }
            out.push(m)
        }
        return out
    }

    /* 根据工序名与说明实时匹配管理端配置了触发关键词的下拉种类（如油墨、沉镍金等） */
    function matchedKeywordCategories(stepName, stepDesc) {
        var cats = (libraryCache && Array.isArray(libraryCache.keywordParamCategories))
                   ? libraryCache.keywordParamCategories : []
        if (cats.length === 0)
            return []
        var hay = (String(stepName || "") + " " + String(stepDesc || "")).toLowerCase()
        if (!hay.trim())
            return []
        var out = []
        for (var i = 0; i < cats.length; i++) {
            var cat = cats[i]
            var kws = Array.isArray(cat.keywords) ? cat.keywords : []
            var hit = false
            for (var j = 0; j < kws.length; j++) {
                var kw = String(kws[j] || "").trim().toLowerCase()
                if (kw && hay.indexOf(kw) !== -1) {
                    hit = true
                    break
                }
            }
            if (hit)
                out.push(cat)
        }
        return out
    }

    function restoreScrollLater() {
        if (_savedScrollY < 0)
            return
        var targetY = _savedScrollY
        _savedScrollY = -1
        Qt.callLater(function() {
            var maxY = Math.max(0, stepListView.contentHeight - stepListView.height)
            stepListView.contentY = Math.max(0, Math.min(targetY, maxY))
        })
    }

    onStepsChanged: restoreScrollLater()

    function commitSteps(nextSteps) {
        _savedScrollY = stepListView.contentY
        var cloned = deepClone(nextSteps || [])
        if (miApi) {
            var res = JSON.parse(miApi.resequenceSteps(JSON.stringify(cloned)))
            if (res.ok && res.data) {
                stepsChangedRequested(res.data)
                return
            }
        }
        for (var i = 0; i < cloned.length; i++)
            cloned[i].seq_no = i + 1
        stepsChangedRequested(cloned)
    }

    /* 原地即时修改字段：不重建 ListView，不丢焦点，不跳顶，无需按回车 */
    function mutateStepFieldInPlace(idx, field, value) {
        if (!Array.isArray(root.steps) || idx < 0 || idx >= root.steps.length)
            return
        if (root.steps[idx][field] === value)
            return
        root.steps[idx][field] = value
        stepsMutatedInPlace()
    }

    function mutateSubRowFieldInPlace(stepIdx, subIdx, field, value) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        var subs = root.steps[stepIdx].sub_rows
        if (!Array.isArray(subs) || subIdx < 0 || subIdx >= subs.length)
            return
        if (subs[subIdx][field] === value)
            return
        subs[subIdx][field] = value
        stepsMutatedInPlace()
    }

    function buildStepsFromModule(mod) {
        var out = []
        var tplSteps = (mod && Array.isArray(mod.steps)) ? mod.steps : []
        for (var i = 0; i < tplSteps.length; i++) {
            var st = deepClone(tplSteps[i])
            st.uid = genUid("step")
            st.source_module_id = mod.id || ""
            st.is_customer_highlight = !!st.is_customer_highlight
            st.sub_rows = Array.isArray(st.sub_rows) ? st.sub_rows : []
            for (var j = 0; j < st.sub_rows.length; j++) {
                st.sub_rows[j].uid = genUid("sub")
            }
            out.push(st)
        }
        return out
    }

    function insertModuleAt(mod, insertIdx) {
        var toInsert = buildStepsFromModule(mod)
        if (toInsert.length === 0)
            return
        var next = deepClone(root.steps || [])
        var pos = (insertIdx >= 0 && insertIdx <= next.length) ? insertIdx : next.length
        for (var i = 0; i < toInsert.length; i++) {
            next.splice(pos + i, 0, toInsert[i])
        }
        root.selectedStepIndex = pos
        commitSteps(next)
        toastRequested("已插入模块「" + mod.name + "」（" + toInsert.length + " 道工序）")
    }

    function moveStep(fromIdx, toIdx) {
        var next = deepClone(root.steps || [])
        if (fromIdx < 0 || fromIdx >= next.length)
            return
        var target = Math.max(0, Math.min(next.length, toIdx))
        if (target === fromIdx || target === fromIdx + 1)
            return
        var item = next.splice(fromIdx, 1)[0]
        var finalIdx = target > fromIdx ? target - 1 : target
        next.splice(finalIdx, 0, item)
        root.selectedStepIndex = finalIdx
        commitSteps(next)
    }

    function updateStepFieldStructural(idx, field, value) {
        var next = deepClone(root.steps || [])
        if (idx < 0 || idx >= next.length)
            return
        next[idx][field] = value
        commitSteps(next)
    }

    function updateSubRowFieldStructural(stepIdx, subIdx, field, value) {
        var next = deepClone(root.steps || [])
        if (stepIdx < 0 || stepIdx >= next.length)
            return
        var subs = next[stepIdx].sub_rows || []
        if (subIdx < 0 || subIdx >= subs.length)
            return
        subs[subIdx][field] = value
        commitSteps(next)
    }

    function removeStep(idx) {
        var next = deepClone(root.steps || [])
        if (idx < 0 || idx >= next.length)
            return
        next.splice(idx, 1)
        if (root.selectedStepIndex === idx)
            root.selectedStepIndex = -1
        else if (root.selectedStepIndex > idx)
            root.selectedStepIndex -= 1
        commitSteps(next)
    }

    function addBlankStep(afterIdx) {
        var next = deepClone(root.steps || [])
        var pos = (afterIdx >= 0 && afterIdx < next.length) ? (afterIdx + 1) : next.length
        next.splice(pos, 0, {
            uid: genUid("step"),
            seq_no: pos + 1,
            anchor_key: "",
            name: "新工序",
            description: "",
            model_placeholder: false,
            file_suffix: "",
            extra_param: "",
            remark: "",
            is_customer_highlight: false,
            source_module_id: "",
            sub_rows: []
        })
        root.selectedStepIndex = pos
        commitSteps(next)
    }

    function addSubRow(stepIdx) {
        var next = deepClone(root.steps || [])
        if (stepIdx < 0 || stepIdx >= next.length)
            return
        if (!Array.isArray(next[stepIdx].sub_rows))
            next[stepIdx].sub_rows = []
        next[stepIdx].sub_rows.push({
            uid: genUid("sub"),
            description: "",
            model_placeholder: false,
            file_suffix: "",
            extra_param: "",
            remark: ""
        })
        commitSteps(next)
    }

    function removeSubRow(stepIdx, subIdx) {
        var next = deepClone(root.steps || [])
        if (stepIdx < 0 || stepIdx >= next.length)
            return
        var subs = next[stepIdx].sub_rows || []
        if (subIdx < 0 || subIdx >= subs.length)
            return
        subs.splice(subIdx, 1)
        commitSteps(next)
    }

    function openBigDescriptionEditor(stepIdx, subIdx) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        var st = root.steps[stepIdx]
        root.bigEditStepIdx = stepIdx
        root.bigEditSubIdx = subIdx
        if (subIdx >= 0) {
            var subs = st.sub_rows || []
            if (subIdx >= subs.length) return
            root.bigEditTitle = "编辑 #" + (stepIdx + 1) + "「" + (st.name || "工序") + "」连体子行说明"
            bigDescTextArea.text = subs[subIdx].description || ""
        } else {
            root.bigEditTitle = "编辑 #" + (stepIdx + 1) + "「" + (st.name || "工序") + "」工艺说明"
            bigDescTextArea.text = st.description || ""
        }
        root.bigEditMatchedCats = root.matchedKeywordCategories(st.name, st.description)
        longTextDialog.open()
        bigDescTextArea.forceActiveFocus()
    }

    /* ---- 拖拽落点计算 + 跨屏边缘自动滚动 ---- */
    function updateDragTarget(globalX, globalY) {
        root._dragLastGlobalX = globalX
        root._dragLastGlobalY = globalY
        root.dragGhostX = globalX + 14
        root.dragGhostY = globalY - 16
        var pt = stepListContainer.mapFromItem(root, globalX, globalY)
        if (pt.x < 0 || pt.x > stepListContainer.width || pt.y < 0 || pt.y > stepListContainer.height) {
            root.dropInsertIndex = -1
            return
        }
        var contentY = pt.y + stepListView.contentY
        var idx = stepListView.indexAt(Math.max(12, Math.min(pt.x, stepListView.width - 20)), contentY)
        if (idx === -1) {
            root.dropInsertIndex = (pt.y < 28 && root.steps.length > 0) ? 0 : root.steps.length
        } else {
            var item = stepListView.itemAtIndex(idx)
            if (item && contentY > item.y + item.height * 0.5)
                root.dropInsertIndex = idx + 1
            else
                root.dropInsertIndex = idx
        }
    }

    function finishDrag() {
        edgeScrollTimer.stop()
        var mode = root.dragMode
        var insertAt = root.dropInsertIndex
        var payload = root.dragPayload
        var srcIdx = root.dragSourceIndex
        root.dragMode = ""
        root.dragPayload = null
        root.dragSourceIndex = -1
        root.dropInsertIndex = -1
        if (insertAt < 0)
            return
        if (mode === "module" && payload) {
            insertModuleAt(payload, insertAt)
        } else if (mode === "reorder" && srcIdx >= 0) {
            moveStep(srcIdx, insertAt)
        }
    }

    function cancelDrag() {
        edgeScrollTimer.stop()
        root.dragMode = ""
        root.dragPayload = null
        root.dragSourceIndex = -1
        root.dropInsertIndex = -1
    }

    Timer {
        id: edgeScrollTimer
        interval: 25
        repeat: true
        running: root.dragMode !== ""
        onTriggered: {
            var pt = stepListContainer.mapFromItem(root, root._dragLastGlobalX, root._dragLastGlobalY)
            if (pt.x < 0 || pt.x > stepListContainer.width)
                return
            var maxY = Math.max(0, stepListView.contentHeight - stepListView.height)
            if (maxY <= 0)
                return
            var delta = 0
            if (pt.y >= 0 && pt.y < 48)
                delta = -Math.max(6, Math.round((48 - pt.y) * 0.45))
            else if (pt.y > stepListContainer.height - 48 && pt.y <= stepListContainer.height)
                delta = Math.max(6, Math.round((pt.y - (stepListContainer.height - 48)) * 0.45))
            if (delta !== 0) {
                stepListView.contentY = Math.max(0, Math.min(maxY, stepListView.contentY + delta))
                root.updateDragTarget(root._dragLastGlobalX, root._dragLastGlobalY)
            }
        }
    }

    function openLocalModuleDialog(existingMod, seedStep) {
        if (existingMod) {
            root.editingLocalModuleId = existingMod.id || ""
            localModNameField.text = existingMod.name || ""
            localModCatField.text = existingMod.category || "本地自定义"
            root.editingLocalSteps = deepClone(existingMod.steps || [])
        } else if (seedStep) {
            root.editingLocalModuleId = ""
            localModNameField.text = seedStep.name || "自定义工序"
            localModCatField.text = "本地自定义"
            root.editingLocalSteps = [deepClone(seedStep)]
        } else {
            root.editingLocalModuleId = ""
            localModNameField.text = ""
            localModCatField.text = "本地自定义"
            root.editingLocalSteps = [{
                name: "",
                anchor_key: "",
                description: "",
                model_placeholder: false,
                file_suffix: "",
                extra_param: "",
                remark: "",
                sub_rows: []
            }]
        }
        localModuleDialog.open()
    }

    /* 外层空白点击清除焦点与选中 */
    MouseArea {
        anchors.fill: parent
        z: -1
        onPressed: root.clearSelectionAndFocus()
    }

    RowLayout {
        anchors.fill: parent
        spacing: root.th.gapM

        /* ================= 左侧：工艺模块库抽屉 ================= */
        Card {
            id: moduleDrawer
            th: root.th
            visible: root.drawerOpen
            Layout.preferredWidth: 300
            Layout.fillHeight: true

            MouseArea {
                anchors.fill: parent
                z: -1
                onPressed: root.clearSelectionAndFocus()
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.th.gapM
                spacing: root.th.gapS

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: "工艺模块库"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBody
                        font.bold: true
                    }
                    AppButton {
                        th: root.th
                        implicitWidth: 86
                        implicitHeight: 28
                        text: "+ 本地模块"
                        onClicked: root.openLocalModuleDialog(null, null)
                    }
                }

                InputField {
                    Layout.fillWidth: true
                    implicitHeight: 32
                    th: root.th
                    text: root.moduleSearch
                    placeholderText: "搜索模块名或分类..."
                    onTextChanged: root.moduleSearch = text
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.th.gapXs
                    Pill {
                        th: root.th; kind: "info"; label: "全部"
                        interactive: true; active: root.moduleScopeFilter === "all"
                        onClicked: root.moduleScopeFilter = "all"
                    }
                    Pill {
                        th: root.th; kind: "ok"; label: "官方"
                        interactive: true; active: root.moduleScopeFilter === "official"
                        onClicked: root.moduleScopeFilter = "official"
                    }
                    Pill {
                        th: root.th; kind: "warn"; label: "本地"
                        interactive: true; active: root.moduleScopeFilter === "local"
                        onClicked: root.moduleScopeFilter = "local"
                    }
                    Item { Layout.fillWidth: true }
                }

                Text {
                    Layout.fillWidth: true
                    text: "按住模块直接拖入右侧流程（支持滚轮翻页），或点「+ 插入」"
                    color: root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsMicro
                    wrapMode: Text.WordWrap
                }

                ListView {
                    id: moduleListView
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: root.th.gapS
                    interactive: root.dragMode === ""
                    boundsBehavior: Flickable.StopAtBounds
                    model: root.filteredModules()
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        id: modCard
                        width: moduleListView.width - 8
                        implicitHeight: modCol.implicitHeight + root.th.gapM * 2
                        radius: root.th.radiusControl
                        color: modArea.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle
                        border.width: 1
                        border.color: modArea.containsMouse ? root.th.brand : root.th.border

                        MouseArea {
                            id: modArea
                            anchors.fill: parent
                            hoverEnabled: true
                            preventStealing: true
                            cursorShape: dragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                            property point pressPt: Qt.point(0, 0)
                            property bool dragging: false
                            onPressed: {
                                focusSink.forceActiveFocus()
                                pressPt = Qt.point(mouse.x, mouse.y)
                                dragging = false
                            }
                            onPositionChanged: {
                                if (!pressed)
                                    return
                                if (!dragging && (Math.abs(mouse.x - pressPt.x) > 5 || Math.abs(mouse.y - pressPt.y) > 5)) {
                                    dragging = true
                                    root.dragMode = "module"
                                    root.dragPayload = modelData
                                    root.dragGhostTitle = "拖入：" + modelData.name + "（" + (modelData.steps ? modelData.steps.length : 1) + "序）"
                                }
                                if (dragging) {
                                    var g = modArea.mapToItem(root, mouse.x, mouse.y)
                                    root.updateDragTarget(g.x, g.y)
                                }
                            }
                            onReleased: {
                                if (dragging) {
                                    dragging = false
                                    root.finishDrag()
                                }
                            }
                            onCanceled: {
                                if (dragging) {
                                    dragging = false
                                    root.cancelDrag()
                                }
                            }
                        }

                        ColumnLayout {
                            id: modCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.name
                                    color: root.th.textPrimary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBodySmall
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Pill {
                                    th: root.th
                                    kind: modelData.scope === "local" ? "warn" : "ok"
                                    label: modelData.scope === "local" ? "本地" : ((modelData.steps && modelData.steps.length > 1) ? (modelData.steps.length + "序套装") : "单序")
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                text: {
                                    var st = modelData.steps || []
                                    var names = []
                                    for (var i = 0; i < Math.min(st.length, 4); i++)
                                        names.push(st[i].name || "工序")
                                    var tail = st.length > 4 ? " ..." : ""
                                    return (modelData.category ? ("[" + modelData.category + "] ") : "") + names.join(" → ") + tail
                                }
                                color: root.th.textTertiary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsMicro
                                wrapMode: Text.WordWrap
                                maximumLineCount: 2
                                elide: Text.ElideRight
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Item { Layout.fillWidth: true }
                                AppButton {
                                    visible: modelData.scope === "local"
                                    th: root.th
                                    implicitWidth: 46
                                    implicitHeight: 24
                                    text: "改"
                                    onClicked: root.openLocalModuleDialog(modelData, null)
                                }
                                AppButton {
                                    visible: modelData.scope === "local"
                                    th: root.th
                                    implicitWidth: 46
                                    implicitHeight: 24
                                    text: "删"
                                    onClicked: {
                                        if (!root.miApi) return
                                        var res = JSON.parse(root.miApi.deleteLocalModule(modelData.id))
                                        if (res.ok) root.toastRequested("已删除本地模块：" + modelData.name)
                                    }
                                }
                                AppButton {
                                    th: root.th
                                    implicitWidth: 58
                                    implicitHeight: 24
                                    primary: true
                                    text: "+ 插入"
                                    onClicked: {
                                        var at = root.selectedStepIndex >= 0 ? (root.selectedStepIndex + 1) : root.steps.length
                                        root.insertModuleAt(modelData, at)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        /* ================= 右侧：主件流程编排画布 ================= */
        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.fillHeight: true

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                /* 顶部工具栏 */
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 48
                    color: root.th.surfaceSubtle
                    radius: root.th.radiusCard
                    MouseArea {
                        anchors.fill: parent
                        z: -1
                        onPressed: root.clearSelectionAndFocus()
                    }
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                        height: parent.radius
                        color: root.th.surfaceSubtle
                    }
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                        height: 1
                        color: root.th.border
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: root.th.gapM
                        anchors.rightMargin: root.th.gapM
                        spacing: root.th.gapS

                        AppButton {
                            th: root.th
                            implicitWidth: 108
                            implicitHeight: 30
                            text: root.drawerOpen ? "收起模块库" : "展开模块库"
                            onClicked: root.drawerOpen = !root.drawerOpen
                        }
                        Text {
                            text: "主件流程（共 " + (root.steps ? root.steps.length : 0) + " 道工序 · 修改实时生效无需回车）"
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsBodySmall
                            font.bold: true
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            th: root.th
                            implicitWidth: 112
                            implicitHeight: 30
                            text: "+ 插入空工序"
                            onClicked: root.addBlankStep(root.selectedStepIndex)
                        }
                        AppButton {
                            th: root.th
                            implicitWidth: 120
                            implicitHeight: 30
                            enabled: root.selectedStepIndex >= 0 && root.selectedStepIndex < root.steps.length
                            text: "选中存为本地模块"
                            onClicked: root.openLocalModuleDialog(null, root.steps[root.selectedStepIndex])
                        }
                    }
                }

                /* 流程主列表容器 */
                Item {
                    id: stepListContainer
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    MouseArea {
                        anchors.fill: parent
                        z: -1
                        onPressed: root.clearSelectionAndFocus()
                    }

                    ListView {
                        id: stepListView
                        anchors.fill: parent
                        anchors.margins: root.th.gapS
                        clip: true
                        spacing: root.th.gapS
                        interactive: root.dragMode === ""
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.steps
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        /* 列表底部空白区域点击取消选中与焦点 */
                        footer: Item {
                            width: stepListView.width
                            height: 48
                            MouseArea {
                                anchors.fill: parent
                                onPressed: root.clearSelectionAndFocus()
                            }
                        }

                        delegate: Item {
                            id: stepWrapper
                            property int stepIdx: index
                            property bool isSelected: root.selectedStepIndex === index
                            property string liveName: modelData.name || ""
                            property string liveDesc: modelData.description || ""
                            property var matchedCats: root.matchedKeywordCategories(liveName, liveDesc)
                            width: stepListView.width - 10
                            height: stepCard.implicitHeight + 6

                            /* 顶部插入指示线 */
                            Rectangle {
                                visible: root.dragMode !== "" && root.dropInsertIndex === stepWrapper.stepIdx
                                anchors { left: parent.left; right: parent.right; top: parent.top }
                                height: 3
                                radius: 2
                                color: root.th.brand
                                z: 10
                            }

                            /* 底部插入指示线（仅最后一行时） */
                            Rectangle {
                                visible: root.dragMode !== "" && stepWrapper.stepIdx === root.steps.length - 1 && root.dropInsertIndex === root.steps.length
                                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                                height: 3
                                radius: 2
                                color: root.th.brand
                                z: 10
                            }

                            Rectangle {
                                id: stepCard
                                anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 4 }
                                implicitHeight: stepCol.implicitHeight + root.th.gapM * 2
                                radius: root.th.radiusControl
                                color: stepWrapper.isSelected ? root.th.brandSoft : root.th.surface
                                border.width: stepWrapper.isSelected ? 1.5 : 1
                                border.color: modelData.is_customer_highlight ? root.th.warnFg : (stepWrapper.isSelected ? root.th.brand : root.th.border)
                                opacity: (root.dragMode === "reorder" && root.dragSourceIndex === stepWrapper.stepIdx) ? 0.45 : 1.0

                                /* 点击卡片空白区：选中当前行并释放旧输入框焦点 */
                                MouseArea {
                                    anchors.fill: parent
                                    onPressed: {
                                        root.selectedStepIndex = stepWrapper.stepIdx
                                        focusSink.forceActiveFocus()
                                    }
                                }

                                ColumnLayout {
                                    id: stepCol
                                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                                    spacing: root.th.gapS

                                    /* ---- 第 1 行：精简控制头（拖拽序号 / 工序名 / 带型号 / 文件层别 / 参数规格 / 排序删） ---- */
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: root.th.gapS

                                        /* 拖拽手柄 + 自动连续序号 */
                                        Rectangle {
                                            Layout.preferredWidth: 54
                                            Layout.preferredHeight: 34
                                            radius: 8
                                            color: handleArea.containsMouse ? root.th.brandSoft : root.th.surfaceSubtle
                                            border.width: 1
                                            border.color: handleArea.containsMouse ? root.th.brand : root.th.border
                                            RowLayout {
                                                anchors.centerIn: parent
                                                spacing: 4
                                                Text { text: "⋮⋮"; color: root.th.textTertiary; font.pixelSize: 13 }
                                                Text {
                                                    text: String(modelData.seq_no || (stepWrapper.stepIdx + 1))
                                                    color: root.th.brand
                                                    font.family: root.th.fontFamily
                                                    font.pixelSize: root.th.fsBody
                                                    font.bold: true
                                                }
                                            }
                                            MouseArea {
                                                id: handleArea
                                                anchors.fill: parent
                                                hoverEnabled: true
                                                preventStealing: true
                                                cursorShape: dragging ? Qt.ClosedHandCursor : Qt.SizeVerCursor
                                                property point pressPt: Qt.point(0, 0)
                                                property bool dragging: false
                                                onPressed: {
                                                    root.selectedStepIndex = stepWrapper.stepIdx
                                                    focusSink.forceActiveFocus()
                                                    pressPt = Qt.point(mouse.x, mouse.y)
                                                    dragging = false
                                                }
                                                onPositionChanged: {
                                                    if (!pressed) return
                                                    if (!dragging && (Math.abs(mouse.y - pressPt.y) > 5 || Math.abs(mouse.x - pressPt.x) > 5)) {
                                                        dragging = true
                                                        root.dragMode = "reorder"
                                                        root.dragSourceIndex = stepWrapper.stepIdx
                                                        root.dragGhostTitle = "移动 #" + (stepWrapper.stepIdx + 1) + " " + (stepWrapper.liveName || "工序")
                                                    }
                                                    if (dragging) {
                                                        var g = handleArea.mapToItem(root, mouse.x, mouse.y)
                                                        root.updateDragTarget(g.x, g.y)
                                                    }
                                                }
                                                onReleased: {
                                                    if (dragging) {
                                                        dragging = false
                                                        root.finishDrag()
                                                    }
                                                }
                                                onCanceled: {
                                                    if (dragging) {
                                                        dragging = false
                                                        root.cancelDrag()
                                                    }
                                                }
                                            }
                                        }

                                        /* 工序名称（实时生效 + 驱动关键词下拉匹配） */
                                        InputField {
                                            Layout.preferredWidth: 132
                                            implicitHeight: 34
                                            th: root.th
                                            text: modelData.name || ""
                                            placeholderText: "工序名称"
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: {
                                                if (activeFocus) {
                                                    stepWrapper.liveName = text
                                                    root.mutateStepFieldInPlace(stepWrapper.stepIdx, "name", text)
                                                }
                                            }
                                        }

                                        /* 是否带生产型号 */
                                        ToggleField {
                                            th: root.th
                                            checked: !!modelData.model_placeholder
                                            valueText: "带型号"
                                            onToggled: {
                                                root.selectedStepIndex = stepWrapper.stepIdx
                                                root.updateStepFieldStructural(stepWrapper.stepIdx, "model_placeholder", checked)
                                            }
                                        }

                                        /* 文件/层别 */
                                        InputField {
                                            Layout.preferredWidth: 108
                                            implicitHeight: 34
                                            th: root.th
                                            text: modelData.file_suffix || ""
                                            placeholderText: "文件/层别"
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.mutateStepFieldInPlace(stepWrapper.stepIdx, "file_suffix", text)
                                        }

                                        /* 参数/规格 */
                                        InputField {
                                            Layout.fillWidth: true
                                            implicitHeight: 34
                                            th: root.th
                                            text: modelData.extra_param || ""
                                            placeholderText: "关键参数/规格（如 最小孔径、油墨厚度）"
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.mutateStepFieldInPlace(stepWrapper.stepIdx, "extra_param", text)
                                        }

                                        /* 快捷移动与删除 */
                                        AppButton {
                                            th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↑"
                                            enabled: stepWrapper.stepIdx > 0
                                            onClicked: root.moveStep(stepWrapper.stepIdx, stepWrapper.stepIdx - 1)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↓"
                                            enabled: stepWrapper.stepIdx < root.steps.length - 1
                                            onClicked: root.moveStep(stepWrapper.stepIdx, stepWrapper.stepIdx + 2)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 44; implicitHeight: 30; text: "删"
                                            onClicked: root.removeStep(stepWrapper.stepIdx)
                                        }
                                    }

                                    /* ---- 第 2 行：工序说明整行全宽多行自适应 + 大框编辑按钮 ---- */
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: root.th.gapS

                                        Rectangle {
                                            Layout.fillWidth: true
                                            implicitHeight: Math.max(36, Math.min(132, descTextArea.contentHeight + 14))
                                            radius: root.th.radiusControl
                                            color: root.th.surface
                                            border.width: descTextArea.activeFocus ? 2 : 1
                                            border.color: descTextArea.activeFocus ? root.th.brand : root.th.borderStrong

                                            Flickable {
                                                anchors.fill: parent
                                                anchors.margins: 2
                                                clip: true
                                                contentWidth: width
                                                contentHeight: descTextArea.contentHeight + 10
                                                boundsBehavior: Flickable.StopAtBounds
                                                interactive: contentHeight > height
                                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                                                TextArea {
                                                    id: descTextArea
                                                    width: parent.width
                                                    text: modelData.description || ""
                                                    placeholderText: "填写这道工序的具体工艺要求（支持多行直接输入，实时生效；长内容可点右侧「大框」）"
                                                    placeholderTextColor: root.th.textTertiary
                                                    color: root.th.textPrimary
                                                    font.family: root.th.fontFamily
                                                    font.pixelSize: root.th.fsBodySmall
                                                    wrapMode: TextEdit.Wrap
                                                    selectByMouse: true
                                                    leftPadding: 10
                                                    rightPadding: 10
                                                    topPadding: 6
                                                    bottomPadding: 6
                                                    background: null
                                                    onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                                    onTextChanged: {
                                                        if (activeFocus) {
                                                            stepWrapper.liveDesc = text
                                                            root.mutateStepFieldInPlace(stepWrapper.stepIdx, "description", text)
                                                        }
                                                    }
                                                }
                                            }
                                        }

                                        AppButton {
                                            Layout.alignment: Qt.AlignTop
                                            th: root.th
                                            implicitWidth: 60
                                            implicitHeight: 36
                                            text: "大框"
                                            onClicked: root.openBigDescriptionEditor(stepWrapper.stepIdx, -1)
                                        }
                                    }

                                    /* ---- 关键词智能常用下拉行（工序名/说明命中油墨、沉镍金等关键词时自动出现） ---- */
                                    Flow {
                                        visible: stepWrapper.matchedCats.length > 0
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: 8

                                        Repeater {
                                            model: stepWrapper.matchedCats
                                            delegate: RowLayout {
                                                spacing: 6
                                                Pill {
                                                    th: root.th
                                                    kind: "info"
                                                    label: "常用" + modelData.label
                                                }
                                                MiSelect {
                                                    th: root.th
                                                    implicitWidth: 260
                                                    implicitHeight: 30
                                                    popupMinWidth: 320
                                                    placeholderText: "点击快速选" + modelData.label + "填入说明..."
                                                    model: modelData.options
                                                    onSelected: {
                                                        descTextArea.text = text
                                                        stepWrapper.liveDesc = text
                                                        root.mutateStepFieldInPlace(stepWrapper.stepIdx, "description", text)
                                                        root.toastRequested("已填入" + modelData.label)
                                                    }
                                                }
                                            }
                                        }
                                    }

                                    /* ---- 第 3 行：特殊备注 + 导出料号实时预览 + 连体子行按钮 ---- */
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: root.th.gapS

                                        Pill {
                                            visible: !!modelData.is_customer_highlight
                                            th: root.th
                                            kind: "warn"
                                            label: "客户专属要求"
                                        }

                                        InputField {
                                            Layout.fillWidth: true
                                            implicitHeight: 30
                                            th: root.th
                                            text: modelData.remark || ""
                                            placeholderText: "特殊备注 / 防呆提醒..."
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.mutateStepFieldInPlace(stepWrapper.stepIdx, "remark", text)
                                        }

                                        Text {
                                            visible: !!modelData.model_placeholder && root.modelNo !== ""
                                            text: "导出带入：" + root.modelNo + (modelData.file_suffix ? (" " + modelData.file_suffix) : "")
                                            color: root.th.infoFg
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsMicro
                                            elide: Text.ElideRight
                                            Layout.maximumWidth: 240
                                        }

                                        AppButton {
                                            th: root.th
                                            implicitWidth: 88
                                            implicitHeight: 28
                                            text: "+ 连体子行"
                                            onClicked: root.addSubRow(stepWrapper.stepIdx)
                                        }
                                    }

                                    /* ---- 连体子行区（如印油墨的油墨型号行、钻孔的有槽孔行） ---- */
                                    ColumnLayout {
                                        visible: modelData.sub_rows && modelData.sub_rows.length > 0
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: 4

                                        Repeater {
                                            model: modelData.sub_rows || []
                                            delegate: Rectangle {
                                                id: subRowBox
                                                property int subIdx: index
                                                Layout.fillWidth: true
                                                implicitHeight: subRowCol.implicitHeight + 12
                                                radius: 6
                                                color: root.th.surfaceSubtle
                                                border.width: 1
                                                border.color: root.th.border

                                                ColumnLayout {
                                                    id: subRowCol
                                                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 6 }
                                                    spacing: 4

                                                    RowLayout {
                                                        Layout.fillWidth: true
                                                        spacing: 6

                                                        Text {
                                                            text: "↳ 子行"
                                                            color: root.th.textTertiary
                                                            font.family: root.th.fontFamily
                                                            font.pixelSize: root.th.fsMicro
                                                        }
                                                        InputField {
                                                            id: subDescField
                                                            Layout.fillWidth: true
                                                            implicitHeight: 30
                                                            th: root.th
                                                            text: modelData.description || ""
                                                            placeholderText: "连体子行内容（如油墨型号、有槽孔说明）"
                                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                                            onTextChanged: if (activeFocus) root.mutateSubRowFieldInPlace(stepWrapper.stepIdx, subRowBox.subIdx, "description", text)
                                                        }
                                                        /* 子行也自动支持关键词常用下拉（如印油墨子行直接选油墨型号） */
                                                        MiSelect {
                                                            visible: stepWrapper.matchedCats.length > 0
                                                            th: root.th
                                                            Layout.preferredWidth: 148
                                                            implicitHeight: 30
                                                            popupMinWidth: 320
                                                            placeholderText: stepWrapper.matchedCats.length > 0 ? ("▾ 选" + stepWrapper.matchedCats[0].label) : "选常用项"
                                                            model: stepWrapper.matchedCats.length > 0 ? stepWrapper.matchedCats[0].options : []
                                                            onSelected: {
                                                                subDescField.text = text
                                                                root.mutateSubRowFieldInPlace(stepWrapper.stepIdx, subRowBox.subIdx, "description", text)
                                                                root.toastRequested("已填入" + stepWrapper.matchedCats[0].label)
                                                            }
                                                        }
                                                        InputField {
                                                            Layout.preferredWidth: 110
                                                            implicitHeight: 30
                                                            th: root.th
                                                            text: modelData.remark || ""
                                                            placeholderText: "子行备注"
                                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                                            onTextChanged: if (activeFocus) root.mutateSubRowFieldInPlace(stepWrapper.stepIdx, subRowBox.subIdx, "remark", text)
                                                        }
                                                        AppButton {
                                                            th: root.th
                                                            implicitWidth: 48
                                                            implicitHeight: 28
                                                            text: "大框"
                                                            onClicked: root.openBigDescriptionEditor(stepWrapper.stepIdx, subRowBox.subIdx)
                                                        }
                                                        AppButton {
                                                            th: root.th
                                                            implicitWidth: 42
                                                            implicitHeight: 28
                                                            text: "删"
                                                            onClicked: root.removeSubRow(stepWrapper.stepIdx, subRowBox.subIdx)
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

                    /* 空流程拖放引导 */
                    Rectangle {
                        visible: !root.steps || root.steps.length === 0
                        anchors.centerIn: parent
                        width: 340
                        height: 110
                        radius: root.th.radiusControl
                        color: root.dragMode !== "" ? root.th.brandSoft : root.th.surfaceSubtle
                        border.width: root.dragMode !== "" ? 2 : 1
                        border.color: root.dragMode !== "" ? root.th.brand : root.th.border
                        ColumnLayout {
                            anchors.centerIn: parent
                            spacing: 6
                            Text {
                                Layout.alignment: Qt.AlignHCenter
                                text: root.dragMode !== "" ? "松手添加到主件流程" : "当前主件流程为空"
                                color: root.th.textPrimary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsBody
                                font.bold: true
                            }
                            Text {
                                Layout.alignment: Qt.AlignHCenter
                                text: "从左侧工艺模块库拖拽模块到此，或点右上角「+ 插入空工序」"
                                color: root.th.textTertiary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsCaption
                            }
                        }
                    }
                }
            }
        }
    }

    /* ---- 拖拽跟手悬浮预览 ---- */
    Rectangle {
        visible: root.dragMode !== ""
        x: root.dragGhostX
        y: root.dragGhostY
        width: ghostText.implicitWidth + 28
        height: 34
        radius: root.th.radiusControl
        color: root.th.brandStrong
        opacity: 0.92
        z: 999
        Text {
            id: ghostText
            anchors.centerIn: parent
            text: root.dragGhostTitle
            color: root.th.surface
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsBodySmall
            font.bold: true
        }
    }

    /* ---- 工序说明大框专注编辑弹窗 ---- */
    ModalDialog {
        id: longTextDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 680
        height: 440
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: root.bigEditTitle || "编辑工艺说明"
                    color: root.th.textPrimary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsSection
                    font.bold: true
                }
                AppButton { th: root.th; implicitWidth: 64; implicitHeight: 30; text: "关闭"; onClicked: longTextDialog.close() }
            }

            /* 命中关键词时弹窗内也能一键点选常用下拉并追加/填入 */
            Flow {
                visible: root.bigEditMatchedCats.length > 0
                Layout.fillWidth: true
                spacing: 8
                Repeater {
                    model: root.bigEditMatchedCats
                    delegate: MiSelect {
                        th: root.th
                        implicitWidth: 280
                        implicitHeight: 32
                        popupMinWidth: 340
                        placeholderText: "快捷选择" + modelData.label + "（点击填入）"
                        model: modelData.options
                        onSelected: {
                            var cur = bigDescTextArea.text.trim()
                            bigDescTextArea.text = cur ? (cur + "\n" + text) : text
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: root.th.radiusControl
                color: root.th.surface
                border.width: bigDescTextArea.activeFocus ? 2 : 1
                border.color: bigDescTextArea.activeFocus ? root.th.brand : root.th.borderStrong

                Flickable {
                    anchors.fill: parent
                    anchors.margins: 4
                    clip: true
                    contentWidth: width
                    contentHeight: bigDescTextArea.contentHeight + 16
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    TextArea {
                        id: bigDescTextArea
                        width: parent.width
                        height: Math.max(parent.height, contentHeight + 16)
                        placeholderText: "在此输入完整的工艺说明，回车可换行..."
                        placeholderTextColor: root.th.textTertiary
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBody
                        wrapMode: TextEdit.Wrap
                        selectByMouse: true
                        leftPadding: 10
                        rightPadding: 10
                        topPadding: 8
                        bottomPadding: 8
                        background: null
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Text {
                    Layout.fillWidth: true
                    text: "回车直接换行，改完点右侧「确认保存」即可同步回主流程"
                    color: root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                }
                AppButton { th: root.th; text: "取消"; onClicked: longTextDialog.close() }
                AppButton {
                    th: root.th
                    primary: true
                    text: "确认保存"
                    onClicked: {
                        if (root.bigEditSubIdx >= 0) {
                            root.updateSubRowFieldStructural(root.bigEditStepIdx, root.bigEditSubIdx, "description", bigDescTextArea.text)
                        } else {
                            root.updateStepFieldStructural(root.bigEditStepIdx, "description", bigDescTextArea.text)
                        }
                        longTextDialog.close()
                    }
                }
            }
        }
    }

    /* ---- 本地自定义模块新建/编辑弹窗 ---- */
    ModalDialog {
        id: localModuleDialog
        th: root.th
        hostWidth: root.hostWidth
        preferredWidth: 640
        contentItem: ColumnLayout {
            spacing: root.th.gapM
            Text {
                text: root.editingLocalModuleId ? "编辑本地自定义模块" : "新建本地自定义模块"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "本地模块保存在本机私有区域，后续一键导入公司工艺库时完整保留不被覆盖。"
                color: root.th.okFg
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                InputField { id: localModNameField; Layout.fillWidth: true; th: root.th; placeholderText: "模块名称（如：特殊等离子清洗套装）" }
                InputField { id: localModCatField; Layout.preferredWidth: 160; th: root.th; placeholderText: "分类（如：本地自定义）" }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: "包含工序（支持多行组合）"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                AppButton {
                    th: root.th; implicitWidth: 84; implicitHeight: 28; text: "+ 加一道工序"
                    onClicked: {
                        var arr = root.deepClone(root.editingLocalSteps)
                        arr.push({ name: "", anchor_key: "", description: "", model_placeholder: false, file_suffix: "", extra_param: "", remark: "", sub_rows: [] })
                        root.editingLocalSteps = arr
                    }
                }
            }
            Flickable {
                Layout.fillWidth: true
                Layout.preferredHeight: 220
                contentWidth: width
                contentHeight: localStepsCol.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                ColumnLayout {
                    id: localStepsCol
                    width: parent.width - 8
                    spacing: root.th.gapXs
                    Repeater {
                        model: root.editingLocalSteps
                        delegate: RowLayout {
                            property int rIdx: index
                            Layout.fillWidth: true
                            spacing: 6
                            InputField {
                                Layout.preferredWidth: 120; implicitHeight: 32; th: root.th
                                text: modelData.name || ""; placeholderText: "工序名"
                                onTextChanged: if (activeFocus && root.editingLocalSteps[rIdx]) root.editingLocalSteps[rIdx].name = text
                            }
                            InputField {
                                Layout.fillWidth: true; implicitHeight: 32; th: root.th
                                text: modelData.description || ""; placeholderText: "工艺说明"
                                onTextChanged: if (activeFocus && root.editingLocalSteps[rIdx]) root.editingLocalSteps[rIdx].description = text
                            }
                            InputField {
                                Layout.preferredWidth: 110; implicitHeight: 32; th: root.th
                                text: modelData.remark || ""; placeholderText: "备注"
                                onTextChanged: if (activeFocus && root.editingLocalSteps[rIdx]) root.editingLocalSteps[rIdx].remark = text
                            }
                            AppButton {
                                th: root.th; implicitWidth: 40; implicitHeight: 30; text: "删"
                                enabled: root.editingLocalSteps.length > 1
                                onClicked: {
                                    var arr = root.deepClone(root.editingLocalSteps)
                                    arr.splice(rIdx, 1)
                                    root.editingLocalSteps = arr
                                }
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: root.th; text: "取消"; onClicked: localModuleDialog.close() }
                AppButton {
                    th: root.th
                    primary: true
                    text: "保存本地模块"
                    onClicked: {
                        if (!root.miApi) return
                        var mod = {
                            id: root.editingLocalModuleId,
                            name: localModNameField.text.trim(),
                            category: localModCatField.text.trim() || "本地自定义",
                            anchor_key: "",
                            steps: root.editingLocalSteps,
                            sort_order: 999
                        }
                        var res = JSON.parse(root.miApi.saveLocalModule(JSON.stringify(mod)))
                        if (res.ok) {
                            localModuleDialog.close()
                            root.toastRequested("已保存本地模块：" + mod.name)
                        } else {
                            root.toastRequested(res.error || "保存失败")
                        }
                    }
                }
            }
        }
    }
}
