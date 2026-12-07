import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiAlignUtil.js" as AlignUtil
import "MiShared.js" as MiShared

/* 主件流程编排工作台（ListModel 原子驱动版）：
   - 底层使用 Qt 原生 ListModel（remove / insert / move / setProperty），删/插/移工序 0 重建、0 跳顶，
     配合 120ms 平滑补位过渡动画，视觉焦点始终锁定原位置；
   - 拖拽防列表抢断（preventStealing + 锁滚动 + 上下边缘自动滚动）；
   - 输入框双绑防光标跳动：打字实时生效免回车，滚出视口再滚回绝不丢字；
   - 工序说明整行全宽多行自适应 + 一键大框专注编辑；
   - 点击空白自动清除焦点与选中高亮，聚焦输入框自动联动当前行高亮；
   - 按管理端配置的触发关键词自动弹出常用下拉选词器（如油墨、沉镍金等）。 */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property real hostHeight: 860
    property var libraryData: ({})
    property var libraryCache: ({})
    property var templateSchema: null
    property string modelNo: ""
    property var steps: []
    readonly property bool isGenericEdition: !!(miApi && miApi.isGenericEdition)

    signal stepsChangedRequested(var nextSteps)
    signal stepsMutatedInPlace()
    signal toastRequested(string message)

    property bool drawerOpen: true
    property string moduleScopeFilter: "all" // all | official | local
    property string moduleSearch: ""
    property int selectedStepIndex: -1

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

    // 工序说明大框/全屏编辑弹窗状态
    property int bigEditStepIdx: -1
    property int bigEditSubIdx: -1 // -1 表示主行，>=0 表示连体子行

    // 空白点击焦点吸收器
    Item { id: focusSink }

    /* Qt 原生 ListModel（双轨更新契约 C6）：
       - 所有行内打字、增删移操作均原地修改 root.steps 并同步 stepModel 原子方法（remove/insert/move/setProperty），
         仅发射 stepsMutatedInPlace 标脏，不替换外部 root.steps 引用；
       - 仅切换单据或外部整体替换 root.steps 时触发 rebuildStepModel 整表加载。 */
    ListModel {
        id: stepModel
    }

    function clearSelectionAndFocus() {
        root.selectedStepIndex = -1
        focusSink.forceActiveFocus()
    }

    function deepClone(obj) {
        return MiShared.deepClone(obj)
    }

    function genUid(prefix) {
        return MiShared.genUid(prefix || "u")
    }

    function stepToModelRow(st, seqNo) {
        return {
            stepUid: String(st.uid || ""),
            seqNo: seqNo,
            name: String(st.name || ""),
            description: String(st.description || ""),
            descSegmentsJson: JSON.stringify(Array.isArray(st.desc_segments) ? st.desc_segments : []),
            modelPlaceholder: !!st.model_placeholder,
            fileSuffix: String(st.file_suffix || ""),
            extraParam: String(st.extra_param || ""),
            remark: String(st.remark || ""),
            isCustomerHighlight: !!st.is_customer_highlight,
            customFieldsJson: JSON.stringify((st.custom_fields && typeof st.custom_fields === "object") ? st.custom_fields : {}),
            subRowsJson: JSON.stringify(Array.isArray(st.sub_rows) ? st.sub_rows : [])
        }
    }

    function genericFlowCustomCols() {
        if (!templateSchema || !templateSchema.flow_table || !Array.isArray(templateSchema.flow_table.columns))
            return []
        var cols = templateSchema.flow_table.columns
        var out = []
        for (var i = 0; i < cols.length; i++) {
            if (cols[i].role === "custom" && cols[i].input_type !== "auto_seq")
                out.push(cols[i])
        }
        return out
    }

    function parseCustomFields(rawJson) {
        try {
            var obj = JSON.parse(rawJson || "{}")
            return (obj && typeof obj === "object" && !Array.isArray(obj)) ? obj : {}
        } catch (e) {
            return {}
        }
    }

    function setStepCustomFieldAtomic(idx, colKey, value) {
        if (!Array.isArray(root.steps) || idx < 0 || idx >= root.steps.length)
            return
        if (!root.steps[idx].custom_fields || typeof root.steps[idx].custom_fields !== "object")
            root.steps[idx].custom_fields = {}
        var strVal = String(value || "")
        if (root.steps[idx].custom_fields[colKey] === strVal)
            return
        root.steps[idx].custom_fields[colKey] = strVal
        if (idx < stepModel.count)
            stepModel.setProperty(idx, "customFieldsJson", JSON.stringify(root.steps[idx].custom_fields))
        stepsMutatedInPlace()
    }

    function dictListFor(dictKey) {
        return dictKey ? MiShared.dictOptions(libraryData, dictKey, []) : []
    }

    /* 仅在切换单据或外部整体替换 root.steps 时整表加载到 stepModel */
    function rebuildStepModel() {
        stepModel.clear()
        var list = Array.isArray(root.steps) ? root.steps : []
        for (var i = 0; i < list.length; i++) {
            list[i].seq_no = i + 1
            stepModel.append(stepToModelRow(list[i], i + 1))
        }
        if (root.selectedStepIndex >= list.length)
            root.selectedStepIndex = -1
    }

    onStepsChanged: rebuildStepModel()
    Component.onCompleted: rebuildStepModel()

    function syncSeqFrom(startIdx) {
        var list = Array.isArray(root.steps) ? root.steps : []
        var begin = Math.max(0, startIdx || 0)
        for (var i = begin; i < list.length; i++) {
            list[i].seq_no = i + 1
            if (i < stepModel.count && stepModel.get(i).seqNo !== i + 1)
                stepModel.setProperty(i, "seqNo", i + 1)
        }
    }

    function parseSubRows(rawJson) {
        try {
            var arr = JSON.parse(rawJson || "[]")
            return Array.isArray(arr) ? arr : []
        } catch (e) {
            return []
        }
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
        return MiShared.matchedKeywordCategories(libraryCache, stepName, stepDesc)
    }

    /* 原子修改单行字段：同步更新 root.steps 与 stepModel（不重建列表，不跳顶，滚出再滚回不丢字） */
    function setStepFieldAtomic(idx, docField, modelField, value) {
        if (!Array.isArray(root.steps) || idx < 0 || idx >= root.steps.length)
            return
        if (root.steps[idx][docField] === value && idx < stepModel.count && stepModel.get(idx)[modelField] === value)
            return
        root.steps[idx][docField] = value
        if (idx < stepModel.count)
            stepModel.setProperty(idx, modelField, value)
        stepsMutatedInPlace()
    }

    function setStepDescWithSegments(idx, text, segments) {
        if (!Array.isArray(root.steps) || idx < 0 || idx >= root.steps.length)
            return
        var segs = Array.isArray(segments) ? segments : []
        root.steps[idx].description = text
        root.steps[idx].desc_segments = segs
        if (idx < stepModel.count) {
            stepModel.setProperty(idx, "description", text)
            stepModel.setProperty(idx, "descSegmentsJson", JSON.stringify(segs))
        }
        stepsMutatedInPlace()
    }

    function onInlineDescEdited(idx, newText) {
        if (!Array.isArray(root.steps) || idx < 0 || idx >= root.steps.length)
            return
        var oldText = String(root.steps[idx].description || "")
        if (oldText === newText)
            return
        var existingSegs = root.steps[idx].desc_segments
        var nextSegs = (Array.isArray(existingSegs) && existingSegs.length > 0)
            ? AlignUtil.syncSegmentsOnTextEdit(oldText, newText, existingSegs)
            : []
        setStepDescWithSegments(idx, newText, nextSegs)
    }

    function applyInlineAlignRange(idx, selStart, selEnd, targetAlign) {
        if (!Array.isArray(root.steps) || idx < 0 || idx >= root.steps.length)
            return
        var fullText = String(root.steps[idx].description || "")
        if (!fullText.trim()) {
            toastRequested("请先输入工艺说明文字再设置对齐")
            return
        }
        var nextSegs = AlignUtil.applySelectionAlign(fullText, root.steps[idx].desc_segments, selStart, selEnd, targetAlign)
        setStepDescWithSegments(idx, fullText, nextSegs)
    }

    function setSubRowDescWithSegments(stepIdx, subIdx, text, segments) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        var subs = root.steps[stepIdx].sub_rows
        if (!Array.isArray(subs) || subIdx < 0 || subIdx >= subs.length)
            return
        subs[subIdx].description = text
        subs[subIdx].desc_segments = Array.isArray(segments) ? segments : []
        if (stepIdx < stepModel.count)
            stepModel.setProperty(stepIdx, "subRowsJson", JSON.stringify(subs))
        stepsMutatedInPlace()
    }

    function onSubRowDescEdited(stepIdx, subIdx, newText, syncModelJson) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        var subs = root.steps[stepIdx].sub_rows
        if (!Array.isArray(subs) || subIdx < 0 || subIdx >= subs.length)
            return
        var oldText = String(subs[subIdx].description || "")
        var changed = oldText !== newText
        if (changed) {
            var existingSegs = subs[subIdx].desc_segments
            subs[subIdx].desc_segments = (Array.isArray(existingSegs) && existingSegs.length > 0)
                ? AlignUtil.syncSegmentsOnTextEdit(oldText, newText, existingSegs)
                : []
            subs[subIdx].description = newText
        }
        if (syncModelJson && stepIdx < stepModel.count)
            stepModel.setProperty(stepIdx, "subRowsJson", JSON.stringify(subs))
        if (changed)
            stepsMutatedInPlace()
    }

    /* 原子修改连体子行字段：仅刷新该行的 subRowsJson，不打扰列表其余行 */
    function setSubRowFieldAtomic(stepIdx, subIdx, field, value, syncModelJson) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        var subs = root.steps[stepIdx].sub_rows
        if (!Array.isArray(subs) || subIdx < 0 || subIdx >= subs.length)
            return
        if (subs[subIdx][field] === value && !syncModelJson)
            return
        subs[subIdx][field] = value
        if (syncModelJson && stepIdx < stepModel.count)
            stepModel.setProperty(stepIdx, "subRowsJson", JSON.stringify(subs))
        stepsMutatedInPlace()
    }

    function buildStepsFromModule(mod) {
        var out = []
        var tplSteps = (mod && Array.isArray(mod.steps)) ? mod.steps : []
        for (var i = 0; i < tplSteps.length; i++) {
            var st = deepClone(tplSteps[i])
            st.uid = genUid("step")
            st.source_module_id = mod.id || ""
            st.source_binding_origin = ""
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
        if (!Array.isArray(root.steps)) {
            stepsChangedRequested(toInsert)
            return
        }
        var pos = (insertIdx >= 0 && insertIdx <= root.steps.length) ? insertIdx : root.steps.length
        for (var i = 0; i < toInsert.length; i++) {
            root.steps.splice(pos + i, 0, toInsert[i])
            stepModel.insert(pos + i, stepToModelRow(toInsert[i], pos + i + 1))
        }
        syncSeqFrom(pos)
        root.selectedStepIndex = pos
        stepsMutatedInPlace()
        toastRequested("已插入模块「" + mod.name + "」（" + toInsert.length + " 道工序）")
    }

    function moveStep(fromIdx, toIdx) {
        if (!Array.isArray(root.steps) || fromIdx < 0 || fromIdx >= root.steps.length)
            return
        var target = Math.max(0, Math.min(root.steps.length, toIdx))
        if (target === fromIdx || target === fromIdx + 1)
            return
        var item = root.steps.splice(fromIdx, 1)[0]
        var finalIdx = target > fromIdx ? target - 1 : target
        root.steps.splice(finalIdx, 0, item)
        stepModel.move(fromIdx, finalIdx, 1)
        syncSeqFrom(Math.min(fromIdx, finalIdx))
        root.selectedStepIndex = finalIdx
        stepsMutatedInPlace()
    }

    function removeStep(idx) {
        if (!Array.isArray(root.steps) || idx < 0 || idx >= root.steps.length)
            return
        focusSink.forceActiveFocus()
        root.steps.splice(idx, 1)
        stepModel.remove(idx, 1)
        syncSeqFrom(idx)
        if (root.selectedStepIndex === idx)
            root.selectedStepIndex = -1
        else if (root.selectedStepIndex > idx)
            root.selectedStepIndex -= 1
        stepsMutatedInPlace()
    }

    function addBlankStep(afterIdx) {
        var st = {
            uid: genUid("step"),
            seq_no: 1,
            anchor_key: "",
            name: "新工序",
            description: "",
            desc_segments: [],
            model_placeholder: false,
            file_suffix: "",
            extra_param: "",
            remark: "",
            is_customer_highlight: false,
            source_module_id: "",
            source_binding_origin: "",
            custom_fields: {},
            sub_rows: []
        }
        if (!Array.isArray(root.steps)) {
            stepsChangedRequested([st])
            return
        }
        var pos = (afterIdx >= 0 && afterIdx < root.steps.length) ? (afterIdx + 1) : root.steps.length
        st.seq_no = pos + 1
        root.steps.splice(pos, 0, st)
        stepModel.insert(pos, stepToModelRow(st, pos + 1))
        syncSeqFrom(pos)
        root.selectedStepIndex = pos
        stepsMutatedInPlace()
    }

    function addSubRow(stepIdx) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        if (!Array.isArray(root.steps[stepIdx].sub_rows))
            root.steps[stepIdx].sub_rows = []
        root.steps[stepIdx].sub_rows.push({
            uid: genUid("sub"),
            description: "",
            desc_segments: [],
            model_placeholder: false,
            file_suffix: "",
            extra_param: "",
            remark: ""
        })
        if (stepIdx < stepModel.count)
            stepModel.setProperty(stepIdx, "subRowsJson", JSON.stringify(root.steps[stepIdx].sub_rows))
        stepsMutatedInPlace()
    }

    function removeSubRow(stepIdx, subIdx) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        var subs = root.steps[stepIdx].sub_rows
        if (!Array.isArray(subs) || subIdx < 0 || subIdx >= subs.length)
            return
        focusSink.forceActiveFocus()
        subs.splice(subIdx, 1)
        if (stepIdx < stepModel.count)
            stepModel.setProperty(stepIdx, "subRowsJson", JSON.stringify(subs))
        stepsMutatedInPlace()
    }

    function openBigDescriptionEditor(stepIdx, subIdx, startFullScreen) {
        if (!Array.isArray(root.steps) || stepIdx < 0 || stepIdx >= root.steps.length)
            return
        var st = root.steps[stepIdx]
        root.bigEditStepIdx = stepIdx
        root.bigEditSubIdx = subIdx
        var title = ""
        var initText = ""
        var initSegs = []
        var isModelPh = false
        if (subIdx >= 0) {
            var subs = st.sub_rows || []
            if (subIdx >= subs.length) return
            title = "编辑 #" + (stepIdx + 1) + "「" + (st.name || "工序") + "」连体子行说明"
            initText = subs[subIdx].description || ""
            initSegs = subs[subIdx].desc_segments || []
            isModelPh = !!subs[subIdx].model_placeholder
        } else {
            title = "编辑 #" + (stepIdx + 1) + "「" + (st.name || "工序") + "」工艺说明"
            initText = st.description || ""
            initSegs = st.desc_segments || []
            isModelPh = !!st.model_placeholder
        }
        var cats = root.matchedKeywordCategories(st.name, st.description)
        descEditorDialog.openEditor(title, initText, initSegs, cats, !!startFullScreen, isModelPh)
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
            root.dropInsertIndex = (pt.y < 28 && stepModel.count > 0) ? 0 : stepModel.count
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
            localModuleDialog.openModule(existingMod, null)
        } else if (seedStep) {
            localModuleDialog.openModule({
                id: "",
                name: seedStep.name || "自定义工序",
                category: "本地自定义",
                anchor_key: "",
                steps: [deepClone(seedStep)]
            }, null)
        } else {
            localModuleDialog.openModule(null, null)
        }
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
                                        var res = MiShared.callBridge(root.miApi.deleteLocalModule(modelData.id), root.toastRequested)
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
                                        var at = root.selectedStepIndex >= 0 ? (root.selectedStepIndex + 1) : stepModel.count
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
                            text: "主件流程（共 " + stepModel.count + " 道工序 · 修改实时生效无需回车）"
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
                            enabled: root.selectedStepIndex >= 0 && root.selectedStepIndex < stepModel.count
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
                        model: stepModel
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        /* 删除/移动后的 120ms 平滑补位过渡，眼睛绝不丢失焦点 */
                        removeDisplaced: Transition {
                            NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
                        }
                        addDisplaced: Transition {
                            NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
                        }
                        moveDisplaced: Transition {
                            NumberAnimation { properties: "y"; duration: 120; easing.type: Easing.OutCubic }
                        }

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
                            property var matchedCats: root.matchedKeywordCategories(model.name, model.description)
                            property var customFieldsObj: root.parseCustomFields(model.customFieldsJson)
                            property var subRowsList: root.parseSubRows(model.subRowsJson)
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
                                visible: root.dragMode !== "" && stepWrapper.stepIdx === stepModel.count - 1 && root.dropInsertIndex === stepModel.count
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
                                border.color: model.isCustomerHighlight ? root.th.warnFg : (stepWrapper.isSelected ? root.th.brand : root.th.border)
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
                                                    text: String(model.seqNo)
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
                                                        root.dragGhostTitle = "移动 #" + (stepWrapper.stepIdx + 1) + " " + (model.name || "工序")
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

                                        /* 工序名称（双绑防光标跳动 + 驱动关键词下拉匹配） */
                                        InputField {
                                            id: nameField
                                            property string syncedVal: model.name
                                            Layout.preferredWidth: root.isGenericEdition ? 220 : 132
                                            Layout.fillWidth: root.isGenericEdition
                                            implicitHeight: 34
                                            th: root.th
                                            placeholderText: "工序名称"
                                            Component.onCompleted: text = syncedVal
                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.setStepFieldAtomic(stepWrapper.stepIdx, "name", "name", text)
                                        }

                                        /* 是否带生产型号 */
                                        ToggleField {
                                            visible: !root.isGenericEdition
                                            th: root.th
                                            checked: model.modelPlaceholder
                                            valueText: "带型号"
                                            onToggled: {
                                                root.selectedStepIndex = stepWrapper.stepIdx
                                                root.setStepFieldAtomic(stepWrapper.stepIdx, "model_placeholder", "modelPlaceholder", checked)
                                            }
                                        }

                                        /* 文件/层别（未开启带型号时留在控制头，开启后移入下方按表格顺序排列的 4 格条） */
                                        InputField {
                                            id: suffixField
                                            visible: !root.isGenericEdition && !model.modelPlaceholder
                                            property string syncedVal: model.fileSuffix
                                            Layout.preferredWidth: 108
                                            implicitHeight: 34
                                            th: root.th
                                            placeholderText: "文件/层别"
                                            Component.onCompleted: text = syncedVal
                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.setStepFieldAtomic(stepWrapper.stepIdx, "file_suffix", "fileSuffix", text)
                                        }

                                        /* 参数/规格（未开启带型号时留在控制头，开启后移入下方 4 格条） */
                                        InputField {
                                            id: extraField
                                            visible: !root.isGenericEdition && !model.modelPlaceholder
                                            property string syncedVal: model.extraParam
                                            Layout.fillWidth: true
                                            implicitHeight: 34
                                            th: root.th
                                            placeholderText: "关键参数/规格（如 最小孔径、油墨厚度）"
                                            Component.onCompleted: text = syncedVal
                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.setStepFieldAtomic(stepWrapper.stepIdx, "extra_param", "extraParam", text)
                                        }

                                        Text {
                                            visible: !root.isGenericEdition && model.modelPlaceholder
                                            Layout.fillWidth: true
                                            text: "表格顺序：步骤/动作 → 生产型号 → 文件/层别 → 参数/规格"
                                            color: root.th.textTertiary
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsMicro
                                            elide: Text.ElideRight
                                        }

                                        Pill {
                                            visible: root.isGenericEdition && model.isCustomerHighlight
                                            th: root.th
                                            kind: "warn"
                                            label: "客户专属要求"
                                        }

                                        /* 快捷移动与删除 */
                                        AppButton {
                                            th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↑"
                                            enabled: stepWrapper.stepIdx > 0
                                            onClicked: root.moveStep(stepWrapper.stepIdx, stepWrapper.stepIdx - 1)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↓"
                                            enabled: stepWrapper.stepIdx < stepModel.count - 1
                                            onClicked: root.moveStep(stepWrapper.stepIdx, stepWrapper.stepIdx + 2)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 44; implicitHeight: 30; text: "删"
                                            onClicked: root.removeStep(stepWrapper.stepIdx)
                                        }
                                    }

                                    /* ---- 通用版动态工艺列（按当前 Excel 导出模板的流程列自动生成） ---- */
                                    ColumnLayout {
                                        visible: root.isGenericEdition
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: 6

                                        Repeater {
                                            model: root.isGenericEdition ? root.genericFlowCustomCols() : []
                                            delegate: ColumnLayout {
                                                id: procDynCol
                                                property var colDef: modelData
                                                property string syncedCustomVal: {
                                                    var obj = stepWrapper.customFieldsObj
                                                    return (obj && obj[colDef.key] !== undefined && obj[colDef.key] !== null) ? String(obj[colDef.key]) : ""
                                                }
                                                Layout.fillWidth: true
                                                spacing: 3
                                                Text {
                                                    text: colDef.label || colDef.key
                                                    color: root.th.textSecondary
                                                    font.family: root.th.fontFamily
                                                    font.pixelSize: root.th.fsCaption
                                                }
                                                InputField {
                                                    id: procDynInput
                                                    property string syncedVal: procDynCol.syncedCustomVal
                                                    visible: colDef.input_type !== "multiline" && colDef.input_type !== "dict"
                                                    Layout.fillWidth: true; implicitHeight: 32; th: root.th
                                                    placeholderText: "填写" + (colDef.label || "")
                                                    Component.onCompleted: text = syncedVal
                                                    onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                                    onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                                    onTextChanged: if (activeFocus) root.setStepCustomFieldAtomic(stepWrapper.stepIdx, colDef.key, text)
                                                }
                                                MiSelect {
                                                    visible: colDef.input_type === "dict"
                                                    th: root.th; Layout.fillWidth: true; implicitHeight: 32; editable: true
                                                    model: root.dictListFor(colDef.dict_key)
                                                    editText: procDynCol.syncedCustomVal
                                                    onCommitted: root.setStepCustomFieldAtomic(stepWrapper.stepIdx, colDef.key, value)
                                                }
                                                Rectangle {
                                                    visible: colDef.input_type === "multiline"
                                                    Layout.fillWidth: true
                                                    implicitHeight: Math.max(58, Math.min(160, procDynArea.contentHeight + 16))
                                                    radius: root.th.radiusControl
                                                    color: root.th.surfaceSubtle
                                                    border.width: 1
                                                    border.color: procDynArea.activeFocus ? root.th.brand : root.th.border
                                                    Flickable {
                                                        anchors.fill: parent; anchors.margins: 6; clip: true
                                                        contentWidth: width; contentHeight: procDynArea.implicitHeight
                                                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                                                        TextArea {
                                                            id: procDynArea
                                                            property string syncedVal: procDynCol.syncedCustomVal
                                                            width: parent.width
                                                            wrapMode: TextArea.Wrap
                                                            selectByMouse: true
                                                            color: root.th.textPrimary
                                                            font.family: root.th.fontFamily
                                                            font.pixelSize: root.th.fsBodySmall
                                                            background: null
                                                            placeholderText: "填写" + (colDef.label || "") + "（支持多行）"
                                                            placeholderTextColor: root.th.textTertiary
                                                            Component.onCompleted: text = syncedVal
                                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                                            onTextChanged: if (activeFocus) root.setStepCustomFieldAtomic(stepWrapper.stepIdx, colDef.key, text)
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }

                                    /* ---- 第 2 行（带型号模式）：按 Excel 真实列序排布 4 格（步骤 → 型号 → 文件/层别 → 参数） ---- */
                                    RowLayout {
                                        visible: !root.isGenericEdition && model.modelPlaceholder
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: 6

                                        InputField {
                                            id: modelLeadDescField
                                            property string syncedVal: model.description
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 150
                                            implicitHeight: 36
                                            th: root.th
                                            placeholderText: "型号前步骤/说明（如 正面丝印、使用曝光菲林）"
                                            Component.onCompleted: text = syncedVal
                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.onInlineDescEdited(stepWrapper.stepIdx, text)
                                        }
                                        Rectangle {
                                            Layout.preferredWidth: Math.min(136, Math.max(84, modelBadgeText.implicitWidth + 18))
                                            implicitHeight: 36
                                            radius: root.th.radiusControl
                                            color: root.th.infoBg
                                            border.width: 1
                                            border.color: root.th.infoFg
                                            Text {
                                                id: modelBadgeText
                                                anchors { fill: parent; leftMargin: 8; rightMargin: 8 }
                                                text: root.modelNo !== "" ? root.modelNo : "生产型号"
                                                color: root.th.infoFg
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsBodySmall
                                                font.bold: true
                                                horizontalAlignment: Text.AlignHCenter
                                                verticalAlignment: Text.AlignVCenter
                                                elide: Text.ElideRight
                                            }
                                        }
                                        InputField {
                                            id: modelSuffixField
                                            property string syncedVal: model.fileSuffix
                                            Layout.preferredWidth: 92
                                            implicitHeight: 36
                                            th: root.th
                                            placeholderText: "文件/层别"
                                            Component.onCompleted: text = syncedVal
                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.setStepFieldAtomic(stepWrapper.stepIdx, "file_suffix", "fileSuffix", text)
                                        }
                                        InputField {
                                            id: modelExtraField
                                            property string syncedVal: model.extraParam
                                            Layout.preferredWidth: 156
                                            implicitHeight: 36
                                            th: root.th
                                            placeholderText: "参数/规格（选填）"
                                            Component.onCompleted: text = syncedVal
                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.setStepFieldAtomic(stepWrapper.stepIdx, "extra_param", "extraParam", text)
                                        }
                                        AppButton {
                                            th: root.th
                                            implicitWidth: 54
                                            implicitHeight: 36
                                            text: "全屏"
                                            onClicked: root.openBigDescriptionEditor(stepWrapper.stepIdx, -1, false)
                                        }
                                    }

                                    /* ---- 第 2 行（普通模式）：多行说明 + 选区左/中/右对齐 + 全屏编辑 + 并排预览条 ---- */
                                    MiStepDescField {
                                        id: stepDescField
                                        visible: !root.isGenericEdition && !model.modelPlaceholder
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        th: root.th
                                        textValue: model.description
                                        segmentsValue: model.descSegmentsJson
                                        modelPlaceholder: false
                                        quickBtnBg: root.th.surfaceSubtle
                                        onFocused: root.selectedStepIndex = stepWrapper.stepIdx
                                        onTextEdited: root.onInlineDescEdited(stepWrapper.stepIdx, newText)
                                        onAlignRequested: root.applyInlineAlignRange(stepWrapper.stepIdx, selStart, selEnd, targetAlign)
                                        onFullScreenRequested: root.openBigDescriptionEditor(stepWrapper.stepIdx, -1, false)
                                    }

                                    /* ---- 关键词智能常用下拉行（工序名/说明命中油墨、沉镍金等关键词时自动出现） ---- */
                                    Flow {
                                        visible: !root.isGenericEdition && stepWrapper.matchedCats.length > 0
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
                                                        stepDescField.setDisplayText(text)
                                                        root.setStepDescWithSegments(stepWrapper.stepIdx, text, [])
                                                        root.toastRequested("已填入" + modelData.label)
                                                    }
                                                }
                                            }
                                        }
                                    }

                                    /* ---- 第 3 行：特殊备注 + 导出料号实时预览 + 连体子行按钮 ---- */
                                    RowLayout {
                                        visible: !root.isGenericEdition
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: root.th.gapS

                                        Pill {
                                            visible: model.isCustomerHighlight
                                            th: root.th
                                            kind: "warn"
                                            label: "客户专属要求"
                                        }

                                        InputField {
                                            id: remarkField
                                            property string syncedVal: model.remark
                                            Layout.fillWidth: true
                                            implicitHeight: 30
                                            th: root.th
                                            placeholderText: "特殊备注 / 防呆提醒..."
                                            Component.onCompleted: text = syncedVal
                                            onSyncedValChanged: if (!activeFocus && text !== syncedVal) text = syncedVal
                                            onActiveFocusChanged: if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                            onTextChanged: if (activeFocus) root.setStepFieldAtomic(stepWrapper.stepIdx, "remark", "remark", text)
                                        }

                                        Text {
                                            visible: model.modelPlaceholder && root.modelNo !== ""
                                            text: "导出带入：" + root.modelNo + (model.fileSuffix ? (" " + model.fileSuffix) : "")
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
                                        visible: !root.isGenericEdition && stepWrapper.subRowsList.length > 0
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 62
                                        spacing: 4

                                        Repeater {
                                            model: stepWrapper.subRowsList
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
                                                            placeholderText: modelData.model_placeholder ? "子行型号前步骤（如 反面白色字符）" : "连体子行内容（如油墨型号、有槽孔说明）"
                                                            onActiveFocusChanged: {
                                                                if (activeFocus) {
                                                                    root.selectedStepIndex = stepWrapper.stepIdx
                                                                } else {
                                                                    root.onSubRowDescEdited(stepWrapper.stepIdx, subRowBox.subIdx, text, true)
                                                                }
                                                            }
                                                            onTextChanged: if (activeFocus) root.onSubRowDescEdited(stepWrapper.stepIdx, subRowBox.subIdx, text, false)
                                                        }
                                                        ToggleField {
                                                            th: root.th
                                                            checked: !!modelData.model_placeholder
                                                            valueText: "带型号"
                                                            onToggled: {
                                                                root.selectedStepIndex = stepWrapper.stepIdx
                                                                root.setSubRowFieldAtomic(stepWrapper.stepIdx, subRowBox.subIdx, "model_placeholder", checked, true)
                                                            }
                                                        }
                                                        InputField {
                                                            visible: !!modelData.model_placeholder
                                                            Layout.preferredWidth: 78
                                                            implicitHeight: 30
                                                            th: root.th
                                                            text: modelData.file_suffix || ""
                                                            placeholderText: "层别"
                                                            onActiveFocusChanged: {
                                                                if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                                                else root.setSubRowFieldAtomic(stepWrapper.stepIdx, subRowBox.subIdx, "file_suffix", text, true)
                                                            }
                                                            onTextChanged: if (activeFocus) root.setSubRowFieldAtomic(stepWrapper.stepIdx, subRowBox.subIdx, "file_suffix", text, false)
                                                        }
                                                        InputField {
                                                            visible: !!modelData.model_placeholder
                                                            Layout.preferredWidth: 100
                                                            implicitHeight: 30
                                                            th: root.th
                                                            text: modelData.extra_param || ""
                                                            placeholderText: "参数"
                                                            onActiveFocusChanged: {
                                                                if (activeFocus) root.selectedStepIndex = stepWrapper.stepIdx
                                                                else root.setSubRowFieldAtomic(stepWrapper.stepIdx, subRowBox.subIdx, "extra_param", text, true)
                                                            }
                                                            onTextChanged: if (activeFocus) root.setSubRowFieldAtomic(stepWrapper.stepIdx, subRowBox.subIdx, "extra_param", text, false)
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
                                                                root.setSubRowDescWithSegments(stepWrapper.stepIdx, subRowBox.subIdx, text, [])
                                                                root.toastRequested("已填入" + stepWrapper.matchedCats[0].label)
                                                            }
                                                        }
                                                        InputField {
                                                            Layout.preferredWidth: 110
                                                            implicitHeight: 30
                                                            th: root.th
                                                            text: modelData.remark || ""
                                                            placeholderText: "子行备注"
                                                            onActiveFocusChanged: {
                                                                if (activeFocus) {
                                                                    root.selectedStepIndex = stepWrapper.stepIdx
                                                                } else {
                                                                    root.setSubRowFieldAtomic(stepWrapper.stepIdx, subRowBox.subIdx, "remark", text, true)
                                                                }
                                                            }
                                                            onTextChanged: if (activeFocus) root.setSubRowFieldAtomic(stepWrapper.stepIdx, subRowBox.subIdx, "remark", text, false)
                                                        }
                                                        AppButton {
                                                            th: root.th
                                                            implicitWidth: 52
                                                            implicitHeight: 28
                                                            text: "全屏"
                                                            onClicked: root.openBigDescriptionEditor(stepWrapper.stepIdx, subRowBox.subIdx, false)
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
                        visible: stepModel.count === 0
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

    /* ---- 工序说明共用大框 / 全屏编辑器弹窗（支持选中左/右对齐与实时导出预览） ---- */
    MiDescEditorDialog {
        id: descEditorDialog
        th: root.th
        hostWidth: root.hostWidth
        hostHeight: root.hostHeight
        onSaved: {
            if (root.bigEditSubIdx >= 0) {
                root.setSubRowDescWithSegments(root.bigEditStepIdx, root.bigEditSubIdx, description, descSegments)
            } else if (root.bigEditStepIdx >= 0) {
                root.setStepDescWithSegments(root.bigEditStepIdx, description, descSegments)
            }
        }
    }

    /* ---- 共用模块编辑器弹窗（本地自定义模块模式） ---- */
    MiModuleEditorDialog {
        id: localModuleDialog
        th: root.th
        miApi: root.miApi
        hostWidth: root.hostWidth
        hostHeight: root.hostHeight
        libraryData: root.libraryData
        libraryCache: root.libraryCache
        templateSchema: root.templateSchema
        scopeMode: "local"
        onToastRequested: root.toastRequested(message)
    }
}
