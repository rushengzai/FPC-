import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* 主件流程编排页签：左侧工艺模块库（支持拖拽到主画布指定位置或点插入） + 右侧可拖拽排序的主流程表（含连体子行与本地模块沉淀） */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property var libraryData: ({})
    property string modelNo: ""
    property var steps: []

    signal stepsChangedRequested(var nextSteps)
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

    // 本地模块新建/编辑弹窗暂存
    property string editingLocalModuleId: ""
    property var editingLocalSteps: []

    function deepClone(obj) {
        return JSON.parse(JSON.stringify(obj))
    }

    function genUid(prefix) {
        return (prefix || "u") + "_" + Date.now() + "_" + Math.floor(Math.random() * 100000)
    }

    function renderModelText(text) {
        var s = String(text || "")
        if (!root.modelNo)
            return s
        return s.split("{{MODEL}}").join(root.modelNo)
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
                var hay = ((m.name || "") + " " + (m.category || "") + " " + (m.anchor_key || "")).toLowerCase()
                if (hay.indexOf(kw) === -1)
                    continue
            }
            out.push(m)
        }
        return out
    }

    function dictList(key) {
        var dicts = (libraryData && libraryData.param_dicts) ? libraryData.param_dicts : null
        return (dicts && Array.isArray(dicts[key])) ? dicts[key] : []
    }

    function commitSteps(nextSteps) {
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

    function updateStepField(idx, field, value) {
        var next = deepClone(root.steps || [])
        if (idx < 0 || idx >= next.length)
            return
        next[idx][field] = value
        commitSteps(next)
    }

    function removeStep(idx) {
        var next = deepClone(root.steps || [])
        if (idx < 0 || idx >= next.length)
            return
        next.splice(idx, 1)
        if (root.selectedStepIndex >= next.length)
            root.selectedStepIndex = next.length - 1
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

    function updateSubRowField(stepIdx, subIdx, field, value) {
        var next = deepClone(root.steps || [])
        if (stepIdx < 0 || stepIdx >= next.length)
            return
        var subs = next[stepIdx].sub_rows || []
        if (subIdx < 0 || subIdx >= subs.length)
            return
        subs[subIdx][field] = value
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

    function updateDragTarget(globalX, globalY) {
        root.dragGhostX = globalX + 14
        root.dragGhostY = globalY - 16
        var pt = stepListContainer.mapFromItem(root, globalX, globalY)
        if (pt.x < 0 || pt.x > stepListContainer.width || pt.y < 0 || pt.y > stepListContainer.height) {
            root.dropInsertIndex = -1
            return
        }
        var contentY = pt.y + stepListView.contentY
        var idx = stepListView.indexAt(pt.x, contentY)
        if (idx === -1) {
            root.dropInsertIndex = (pt.y < 24 && root.steps.length > 0) ? 0 : root.steps.length
        } else {
            var item = stepListView.itemAtIndex(idx)
            if (item && contentY > item.y + item.height * 0.5)
                root.dropInsertIndex = idx + 1
            else
                root.dropInsertIndex = idx
        }
    }

    function finishDrag() {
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

    RowLayout {
        anchors.fill: parent
        spacing: root.th.gapM

        /* ================= 左侧：工艺模块库抽屉 ================= */
        Card {
            id: moduleDrawer
            th: root.th
            visible: root.drawerOpen
            Layout.preferredWidth: 310
            Layout.fillHeight: true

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
                    text: "按住模块拖入右侧流程，或点击「插入」"
                    color: root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsMicro
                }

                ListView {
                    id: moduleListView
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: root.th.gapS
                    model: root.filteredModules()
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        id: modCard
                        width: moduleListView.width - 6
                        implicitHeight: modCol.implicitHeight + root.th.gapM * 2
                        radius: root.th.radiusControl
                        color: modArea.containsMouse ? root.th.surfaceHover : root.th.surfaceSubtle
                        border.width: 1
                        border.color: modArea.containsMouse ? root.th.brand : root.th.border

                        MouseArea {
                            id: modArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.OpenHandCursor
                            property point pressPt: Qt.point(0, 0)
                            property bool dragging: false
                            onPressed: {
                                pressPt = Qt.point(mouse.x, mouse.y)
                                dragging = false
                            }
                            onPositionChanged: {
                                if (!pressed)
                                    return
                                if (!dragging && (Math.abs(mouse.x - pressPt.x) > 8 || Math.abs(mouse.y - pressPt.y) > 8)) {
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
                                    root.dragMode = ""
                                    root.dropInsertIndex = -1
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

        /* ================= 右侧：主件流程拖拽画布 ================= */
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
                            text: "主件流程（共 " + (root.steps ? root.steps.length : 0) + " 道工序，编号实时连续重排）"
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

                    ListView {
                        id: stepListView
                        anchors.fill: parent
                        anchors.margins: root.th.gapS
                        clip: true
                        spacing: root.th.gapS
                        model: root.steps
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Item {
                            id: stepWrapper
                            property int stepIdx: index
                            property bool isSelected: root.selectedStepIndex === index
                            width: stepListView.width - 10
                            height: stepCard.implicitHeight + 6

                            /* 顶部插入指示线 */
                            Rectangle {
                                visible: root.dragMode !== "" && root.dropInsertIndex === stepIdx
                                anchors { left: parent.left; right: parent.right; top: parent.top }
                                height: 3
                                radius: 2
                                color: root.th.brand
                                z: 10
                            }

                            /* 底部插入指示线（仅最后一行时） */
                            Rectangle {
                                visible: root.dragMode !== "" && stepIdx === root.steps.length - 1 && root.dropInsertIndex === root.steps.length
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
                                opacity: (root.dragMode === "reorder" && root.dragSourceIndex === stepIdx) ? 0.45 : 1.0

                                MouseArea {
                                    anchors.fill: parent
                                    onPressed: {
                                        root.selectedStepIndex = stepIdx
                                        mouse.accepted = false
                                    }
                                }

                                ColumnLayout {
                                    id: stepCol
                                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                                    spacing: root.th.gapS

                                    /* 主行输入区 */
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: root.th.gapS

                                        /* 拖拽手柄 + 自动连续序号 */
                                        Rectangle {
                                            Layout.preferredWidth: 52
                                            Layout.preferredHeight: 34
                                            radius: 8
                                            color: handleArea.containsMouse ? root.th.brandSoft : root.th.surfaceSubtle
                                            border.width: 1
                                            border.color: root.th.border
                                            RowLayout {
                                                anchors.centerIn: parent
                                                spacing: 4
                                                Text {
                                                    text: "⋮⋮"
                                                    color: root.th.textTertiary
                                                    font.pixelSize: 13
                                                }
                                                Text {
                                                    text: String(modelData.seq_no || (stepIdx + 1))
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
                                                cursorShape: Qt.SizeVerCursor
                                                property point pressPt: Qt.point(0, 0)
                                                property bool dragging: false
                                                onPressed: {
                                                    root.selectedStepIndex = stepIdx
                                                    pressPt = Qt.point(mouse.x, mouse.y)
                                                    dragging = false
                                                }
                                                onPositionChanged: {
                                                    if (!pressed) return
                                                    if (!dragging && (Math.abs(mouse.y - pressPt.y) > 6 || Math.abs(mouse.x - pressPt.x) > 6)) {
                                                        dragging = true
                                                        root.dragMode = "reorder"
                                                        root.dragSourceIndex = stepIdx
                                                        root.dragGhostTitle = "移动 #" + (stepIdx + 1) + " " + (modelData.name || "工序")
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
                                                        root.dragMode = ""
                                                        root.dropInsertIndex = -1
                                                    }
                                                }
                                            }
                                        }

                                        /* 工序名称 */
                                        InputField {
                                            Layout.preferredWidth: 120
                                            implicitHeight: 34
                                            th: root.th
                                            text: modelData.name || ""
                                            placeholderText: "工序名"
                                            onEditingFinished: if (text !== (modelData.name || "")) root.updateStepField(stepIdx, "name", text)
                                        }

                                        /* 工艺说明 */
                                        InputField {
                                            Layout.fillWidth: true
                                            implicitHeight: 34
                                            th: root.th
                                            text: modelData.description || ""
                                            placeholderText: "工艺说明（支持 {{MODEL}} 自动代换型号）"
                                            onEditingFinished: if (text !== (modelData.description || "")) root.updateStepField(stepIdx, "description", text)
                                        }

                                        /* 是否关联生产型号 + 文件后缀 */
                                        ToggleField {
                                            th: root.th
                                            checked: !!modelData.model_placeholder
                                            valueText: "带型号"
                                            onToggled: root.updateStepField(stepIdx, "model_placeholder", checked)
                                        }

                                        InputField {
                                            Layout.preferredWidth: 96
                                            implicitHeight: 34
                                            th: root.th
                                            text: modelData.file_suffix || ""
                                            placeholderText: "文件/层别"
                                            onEditingFinished: if (text !== (modelData.file_suffix || "")) root.updateStepField(stepIdx, "file_suffix", text)
                                        }

                                        InputField {
                                            Layout.preferredWidth: 112
                                            implicitHeight: 34
                                            th: root.th
                                            text: modelData.extra_param || ""
                                            placeholderText: "参数/规格"
                                            onEditingFinished: if (text !== (modelData.extra_param || "")) root.updateStepField(stepIdx, "extra_param", text)
                                        }

                                        /* 快捷移动与删除 */
                                        AppButton {
                                            th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↑"
                                            enabled: stepIdx > 0
                                            onClicked: root.moveStep(stepIdx, stepIdx - 1)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↓"
                                            enabled: stepIdx < root.steps.length - 1
                                            onClicked: root.moveStep(stepIdx, stepIdx + 2)
                                        }
                                        AppButton {
                                            th: root.th; implicitWidth: 44; implicitHeight: 30; text: "删"
                                            onClicked: root.removeStep(stepIdx)
                                        }
                                    }

                                    /* 第二行：备注 + 型号实时预览 + 连体子行按钮 */
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 60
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
                                            onEditingFinished: if (text !== (modelData.remark || "")) root.updateStepField(stepIdx, "remark", text)
                                        }

                                        Text {
                                            visible: !!modelData.model_placeholder && root.modelNo !== ""
                                            text: "导出带入：" + root.modelNo + (modelData.file_suffix ? (" " + modelData.file_suffix) : "")
                                            color: root.th.infoFg
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsMicro
                                        }

                                        AppButton {
                                            th: root.th
                                            implicitWidth: 88
                                            implicitHeight: 26
                                            text: "+ 连体子行"
                                            onClicked: root.addSubRow(stepIdx)
                                        }
                                    }

                                    /* 连体子行区（如印油墨的油墨型号行、钻孔的有槽孔行） */
                                    ColumnLayout {
                                        visible: modelData.sub_rows && modelData.sub_rows.length > 0
                                        Layout.fillWidth: true
                                        Layout.leftMargin: 60
                                        spacing: 4

                                        Repeater {
                                            model: modelData.sub_rows || []
                                            delegate: Rectangle {
                                                property int subIdx: index
                                                Layout.fillWidth: true
                                                implicitHeight: 38
                                                radius: 6
                                                color: root.th.surfaceSubtle
                                                border.width: 1
                                                border.color: root.th.border

                                                RowLayout {
                                                    anchors.fill: parent
                                                    anchors.leftMargin: 8
                                                    anchors.rightMargin: 6
                                                    spacing: 6

                                                    Text {
                                                        text: "↳ 子行"
                                                        color: root.th.textTertiary
                                                        font.family: root.th.fontFamily
                                                        font.pixelSize: root.th.fsMicro
                                                    }
                                                    InputField {
                                                        Layout.fillWidth: true
                                                        implicitHeight: 28
                                                        th: root.th
                                                        text: modelData.description || ""
                                                        placeholderText: "连体子行内容（如油墨型号、有槽孔说明）"
                                                        onEditingFinished: if (text !== (modelData.description || "")) root.updateSubRowField(stepIdx, subIdx, "description", text)
                                                    }
                                                    InputField {
                                                        Layout.preferredWidth: 100
                                                        implicitHeight: 28
                                                        th: root.th
                                                        text: modelData.remark || ""
                                                        placeholderText: "子行备注"
                                                        onEditingFinished: if (text !== (modelData.remark || "")) root.updateSubRowField(stepIdx, subIdx, "remark", text)
                                                    }
                                                    AppButton {
                                                        th: root.th
                                                        implicitWidth: 42
                                                        implicitHeight: 26
                                                        text: "删"
                                                        onClicked: root.removeSubRow(stepIdx, subIdx)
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
                text: "本地模块保存在用户隔离域中，后续一键导入官方数据包时将完整保留不被覆盖。"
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
                                onEditingFinished: {
                                    var arr = root.deepClone(root.editingLocalSteps)
                                    arr[rIdx].name = text
                                    root.editingLocalSteps = arr
                                }
                            }
                            InputField {
                                Layout.fillWidth: true; implicitHeight: 32; th: root.th
                                text: modelData.description || ""; placeholderText: "工艺说明"
                                onEditingFinished: {
                                    var arr = root.deepClone(root.editingLocalSteps)
                                    arr[rIdx].description = text
                                    root.editingLocalSteps = arr
                                }
                            }
                            InputField {
                                Layout.preferredWidth: 110; implicitHeight: 32; th: root.th
                                text: modelData.remark || ""; placeholderText: "备注"
                                onEditingFinished: {
                                    var arr = root.deepClone(root.editingLocalSteps)
                                    arr[rIdx].remark = text
                                    root.editingLocalSteps = arr
                                }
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
