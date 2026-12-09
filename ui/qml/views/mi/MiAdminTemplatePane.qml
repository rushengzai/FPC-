import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiShared.js" as MiShared

/* 通用 MI 可视化 Excel 模板设计器：
   - 左侧用轻量 Canvas 渲染企业 .xlsx 网格（含 Sheet 切换、A/B/C 列标、1/2/3 行号、合并单元格、底色与原文字）；
   - 点击单元格可直接标注「表头单值格」「BOM 示例行」「工艺流程示例行」，自动读取相邻标签预填列名；
   - 右侧集中编辑字段名、核心业务角色、控件类型（单行/多行/自动序号/常用词典下拉）与预留空行数；
   - 支持一键上传企业 .xlsx、保存模板配置、试导出样例验收排版。 */
Item {
    id: root
    property QtObject th
    property var miApi
    property var libraryData: ({})
    property var libraryCache: ({})

    signal toastRequested(string message)

    // 模板与预览状态
    property var editingSchema: null
    property string activeFileName: ""
    property bool hasWorkbook: false
    property var previewData: null
    property int activeSheetIndex: 0
    property bool templateDirty: false

    // 交互模式：header | bom | flow
    property string pickMode: "header"
    property bool relocatingRow: false // 为 true 时下一次点击用于重设 BOM/流程起始行
    property string selectedKind: ""   // "header" | "bom" | "flow"
    property string selectedKey: ""
    property int hoverRow: -1
    property int hoverCol: -1

    // 画布几何缓存（按当前 Sheet 预计算累计偏移，O(n) 构建 / 快速命中）
    property var _colX: []
    property var _colW: []
    property var _rowY: []
    property var _rowH: []
    property var _cellMap: ({})
    property var _mergeAnchorMap: ({}) // "r,c" -> { r1, c1, r2, c2 }
    property real _gridTotalW: 640
    property real _gridTotalH: 480

    readonly property int headerColW: 42
    readonly property int headerRowH: 26

    readonly property var headerRoleOptions: [
        { key: "custom",        label: "普通表头字段" },
        { key: "model_no",      label: "生产型号（核心）" },
        { key: "customer_code", label: "客户编码（触发客户规则）" },
        { key: "board_type",    label: "产品类型（匹配默认流程）" }
    ]
    readonly property var bomRoleOptions: [
        { key: "custom",        label: "普通 BOM 列" },
        { key: "seq_no",        label: "自动序号列" },
        { key: "material_name", label: "物料名称列（核心）" },
        { key: "material_type", label: "物料分类列" }
    ]
    readonly property var flowRoleOptions: [
        { key: "custom",    label: "普通工序列" },
        { key: "seq_no",    label: "自动序号列" },
        { key: "step_name", label: "工序名称列（核心）" }
    ]
    readonly property var inputTypeOptions: [
        { key: "text",      label: "单行输入" },
        { key: "multiline", label: "多行大框" },
        { key: "dict",      label: "常用词典下拉" },
        { key: "auto_seq",  label: "自动序号" }
    ]
    readonly property var headerInputTypeOptions: [
        { key: "text",      label: "单行输入" },
        { key: "multiline", label: "多行大框" },
        { key: "dict",      label: "常用词典下拉" }
    ]

    function callApi(raw) {
        return MiShared.callBridge(raw, root.toastRequested)
    }

    function deepClone(obj) {
        return MiShared.deepClone(obj)
    }

    function hasUnsavedChanges() {
        return !!templateDirty
    }

    function saveUnsavedChanges() {
        if (!templateDirty || !editingSchema || !root.miApi)
            return true
        var res = callApi(root.miApi.saveExcelTemplateSchema(JSON.stringify(editingSchema)))
        if (!res.ok)
            return false
        if (res.data && res.data.schema)
            editingSchema = deepClone(res.data.schema)
        templateDirty = false
        return true
    }

    function discardUnsavedChanges() {
        templateDirty = false
        loadActiveTemplate()
    }

    function colIndexToLetters(col) {
        var n = Math.max(1, parseInt(col, 10) || 1)
        var s = ""
        while (n > 0) {
            var rem = (n - 1) % 26
            s = String.fromCharCode(65 + rem) + s
            n = Math.floor((n - 1) / 26)
        }
        return s
    }

    function parseCellCoord(coord) {
        var m = /^([A-Za-z]+)([1-9][0-9]*)$/.exec(String(coord || "").trim())
        if (!m) return null
        var letters = m[1].toUpperCase()
        var col = 0
        for (var i = 0; i < letters.length; i++)
            col = col * 26 + (letters.charCodeAt(i) - 64)
        return { r: parseInt(m[2], 10), c: col }
    }

    function currentSheet() {
        var sheets = (previewData && Array.isArray(previewData.sheets)) ? previewData.sheets : []
        if (sheets.length === 0) return null
        var idx = Math.max(0, Math.min(activeSheetIndex, sheets.length - 1))
        return sheets[idx]
    }

    function dictCategoryOptions() {
        var cats = (libraryData && Array.isArray(libraryData.param_dict_categories)) ? libraryData.param_dict_categories : []
        var out = [{ key: "", label: "未绑定词典" }]
        for (var i = 0; i < cats.length; i++)
            out.push({ key: cats[i].key, label: cats[i].label || cats[i].key })
        return out
    }

    function rebuildSheetGeometry() {
        var sh = currentSheet()
        if (!sh) {
            _colX = []; _colW = []; _rowY = []; _rowH = []
            _cellMap = {}; _mergeAnchorMap = {}
            _gridTotalW = 600; _gridTotalH = 400
            gridCanvas.requestPaint()
            return
        }
        var cols = Math.max(1, sh.cols || 10)
        var rows = Math.max(1, sh.rows || 20)
        var cw = Array.isArray(sh.col_widths) ? sh.col_widths : []
        var rh = Array.isArray(sh.row_heights) ? sh.row_heights : []
        var colX = [0], colW = [0]
        var x = headerColW
        for (var c = 1; c <= cols; c++) {
            var w = (c - 1 < cw.length && cw[c - 1] > 0) ? cw[c - 1] : 84
            colX.push(x)
            colW.push(w)
            x += w
        }
        var rowY = [0], rowH = [0]
        var y = headerRowH
        for (var r = 1; r <= rows; r++) {
            var h = (r - 1 < rh.length && rh[r - 1] > 0) ? rh[r - 1] : 28
            rowY.push(y)
            rowH.push(h)
            y += h
        }
        var cmap = {}
        var cells = Array.isArray(sh.cells) ? sh.cells : []
        for (var i = 0; i < cells.length; i++) {
            var cell = cells[i]
            cmap[cell.r + "," + cell.c] = cell
        }
        var mmap = {}
        var merges = Array.isArray(sh.merges) ? sh.merges : []
        for (var j = 0; j < merges.length; j++) {
            var mg = merges[j]
            for (var mr = mg.r1; mr <= mg.r2; mr++) {
                for (var mc = mg.c1; mc <= mg.c2; mc++)
                    mmap[mr + "," + mc] = mg
            }
        }
        _colX = colX
        _colW = colW
        _rowY = rowY
        _rowH = rowH
        _cellMap = cmap
        _mergeAnchorMap = mmap
        _gridTotalW = x + 16
        _gridTotalH = y + 16
        gridCanvas.requestPaint()
    }

    function loadActiveTemplate() {
        if (!root.miApi) return
        var res = callApi(root.miApi.inspectActiveExcelTemplate())
        if (!res.ok || !res.data) return
        var tpl = res.data.template || {}
        editingSchema = tpl.schema ? deepClone(tpl.schema) : null
        activeFileName = tpl.file_name || (editingSchema ? editingSchema.source_file_name : "") || ""
        hasWorkbook = !!tpl.has_workbook
        previewData = res.data.preview || null
        templateDirty = false
        relocatingRow = false
        var sheets = (previewData && Array.isArray(previewData.sheets)) ? previewData.sheets : []
        if (activeSheetIndex >= sheets.length)
            activeSheetIndex = 0
        rebuildSheetGeometry()
    }

    function locateCellFromPoint(px, py) {
        if (px < headerColW || py < headerRowH)
            return null
        var sh = currentSheet()
        if (!sh) return null
        var foundC = -1
        for (var c = 1; c < _colX.length; c++) {
            if (px >= _colX[c] && px < _colX[c] + _colW[c]) {
                foundC = c
                break
            }
        }
        var foundR = -1
        for (var r = 1; r < _rowY.length; r++) {
            if (py >= _rowY[r] && py < _rowY[r] + _rowH[r]) {
                foundR = r
                break
            }
        }
        if (foundR < 1 || foundC < 1)
            return null
        var mg = _mergeAnchorMap[foundR + "," + foundC]
        if (mg)
            return { r: mg.r1, c: mg.c1, r2: mg.r2, c2: mg.c2 }
        return { r: foundR, c: foundC, r2: foundR, c2: foundC }
    }

    function cellTextAt(r, c) {
        var mg = _mergeAnchorMap[r + "," + c]
        var ar = mg ? mg.r1 : r
        var ac = mg ? mg.c1 : c
        var cell = _cellMap[ar + "," + ac]
        return cell ? String(cell.text || "").trim() : ""
    }

    function cleanLabelText(raw) {
        return String(raw || "").replace(/[:：*\s]+$/g, "").replace(/^[\s*]+/g, "").trim()
    }

    function guessHeaderLabel(r, c) {
        var left = cleanLabelText(cellTextAt(r, Math.max(1, c - 1)))
        if (c > 1 && left) return left
        if (c > 2) {
            var left2 = cleanLabelText(cellTextAt(r, c - 2))
            if (left2) return left2
        }
        var up = cleanLabelText(cellTextAt(Math.max(1, r - 1), c))
        if (r > 1 && up) return up
        return "字段 " + colIndexToLetters(c) + r
    }

    function guessColumnLabel(r, c) {
        for (var dr = 1; dr <= 2; dr++) {
            if (r - dr >= 1) {
                var up = cleanLabelText(cellTextAt(r - dr, c))
                if (up) return up
            }
        }
        return "第 " + colIndexToLetters(c) + " 列"
    }

    function hasHeaderRole(schema, role) {
        if (!schema || !Array.isArray(schema.header_fields)) return false
        for (var i = 0; i < schema.header_fields.length; i++)
            if (schema.header_fields[i].role === role) return true
        return false
    }

    function hasTableRole(tableObj, role) {
        if (!tableObj || !Array.isArray(tableObj.columns)) return false
        for (var i = 0; i < tableObj.columns.length; i++)
            if (tableObj.columns[i].role === role) return true
        return false
    }

    function inferHeaderRole(label, schema) {
        if (label.indexOf("型号") !== -1 && !hasHeaderRole(schema, "model_no")) return "model_no"
        if (label.indexOf("客户编") !== -1 && !hasHeaderRole(schema, "customer_code")) return "customer_code"
        if ((label.indexOf("板类") !== -1 || label.indexOf("产品类型") !== -1) && !hasHeaderRole(schema, "board_type")) return "board_type"
        return "custom"
    }

    function inferTableColMeta(kind, label, tableObj) {
        var role = "custom"
        var inputType = "text"
        if (label.indexOf("序号") !== -1 && !hasTableRole(tableObj, "seq_no")) {
            role = "seq_no"
            inputType = "auto_seq"
        } else if (kind === "bom") {
            if ((label.indexOf("物料名") !== -1 || label.indexOf("材料名") !== -1 || label === "物料" || label === "材料") && !hasTableRole(tableObj, "material_name"))
                role = "material_name"
            else if ((label.indexOf("分类") !== -1 || label.indexOf("类型") !== -1) && !hasTableRole(tableObj, "material_type"))
                role = "material_type"
        } else if (kind === "flow") {
            if ((label.indexOf("工序") !== -1 || label.indexOf("工站") !== -1 || label.indexOf("站别") !== -1) && !hasTableRole(tableObj, "step_name"))
                role = "step_name"
            else if (label.indexOf("说明") !== -1 || label.indexOf("内容") !== -1 || label.indexOf("要求") !== -1 || label.indexOf("工艺") !== -1 || label.indexOf("标准") !== -1)
                inputType = "multiline"
        }
        return { role: role, input_type: inputType }
    }

    function mutateSchema(fn) {
        if (!editingSchema) return
        var next = deepClone(editingSchema)
        fn(next)
        editingSchema = next
        templateDirty = true
        gridCanvas.requestPaint()
    }

    function handleGridClick(cellInfo) {
        var sh = currentSheet()
        if (!sh || !editingSchema || !cellInfo) return
        var sheetName = sh.name || ""
        var r = cellInfo.r
        var c = cellInfo.c
        var coord = colIndexToLetters(c) + r

        if (pickMode === "header") {
            var existingIdx = -1
            var hfs = editingSchema.header_fields || []
            for (var i = 0; i < hfs.length; i++) {
                if ((hfs[i].sheet || sheetName) === sheetName && String(hfs[i].cell || "").toUpperCase() === coord) {
                    existingIdx = i
                    break
                }
            }
            if (existingIdx >= 0) {
                selectedKind = "header"
                selectedKey = hfs[existingIdx].key
                gridCanvas.requestPaint()
                return
            }
            var label = guessHeaderLabel(r, c)
            var newKey = MiShared.genUid("hdr")
            mutateSchema(function(next) {
                var role = inferHeaderRole(label, next)
                next.header_fields.push({
                    key: newKey,
                    label: label,
                    sheet: sheetName,
                    cell: coord,
                    role: role,
                    input_type: "text",
                    dict_key: ""
                })
            })
            selectedKind = "header"
            selectedKey = newKey
            root.toastRequested("已标注表头格 " + coord + "（" + label + "）")
            return
        }

        // BOM 或流程表模式
        var tableProp = (pickMode === "bom") ? "bom_table" : "flow_table"
        var tbl = editingSchema[tableProp]
        if (!tbl) return

        // 如果处于“重设起始行”模式或当前表尚无任何列：直接定位到当前 Sheet 和行
        if (relocatingRow || !tbl.columns || tbl.columns.length === 0) {
            var wasReloc = relocatingRow
            relocatingRow = false
            mutateSchema(function(next) {
                var t = next[tableProp]
                t.enabled = true
                t.sheet = sheetName
                t.start_row = r
                if (!wasReloc) {
                    var lbl = guessColumnLabel(r, c)
                    var meta = inferTableColMeta(pickMode, lbl, t)
                    var ck = MiShared.genUid("col")
                    t.columns.push({
                        key: ck, label: lbl, col: c,
                        role: meta.role, input_type: meta.input_type, dict_key: ""
                    })
                    selectedKind = pickMode
                    selectedKey = ck
                }
            })
            root.toastRequested((pickMode === "bom" ? "BOM 表" : "工艺流程表") + "起始行已设为「" + sheetName + "」第 " + r + " 行")
            return
        }

        // 如果点在同一 Sheet 的示例起始行上：选中已有列或新增该列
        if ((tbl.sheet || sheetName) === sheetName && tbl.start_row === r) {
            for (var k = 0; k < tbl.columns.length; k++) {
                if (tbl.columns[k].col === c) {
                    selectedKind = pickMode
                    selectedKey = tbl.columns[k].key
                    gridCanvas.requestPaint()
                    return
                }
            }
            var colLabel = guessColumnLabel(r, c)
            var colKey = MiShared.genUid("col")
            mutateSchema(function(next) {
                var t = next[tableProp]
                t.enabled = true
                var meta = inferTableColMeta(pickMode, colLabel, t)
                t.columns.push({
                    key: colKey,
                    label: colLabel,
                    col: c,
                    role: meta.role,
                    input_type: meta.input_type,
                    dict_key: ""
                })
                t.columns.sort(function(a, b) { return (a.col || 0) - (b.col || 0) })
            })
            selectedKind = pickMode
            selectedKey = colKey
            root.toastRequested("已添加" + (pickMode === "bom" ? "BOM" : "流程") + "列 " + colIndexToLetters(c) + "（" + colLabel + "）")
        } else {
            root.toastRequested("请点击第 " + tbl.start_row + " 行勾选列，或先点「重设起始行」切换行位置")
        }
    }

    function focusCanvasCell(sheetName, row, col) {
        var sheets = (previewData && Array.isArray(previewData.sheets)) ? previewData.sheets : []
        for (var i = 0; i < sheets.length; i++) {
            if (sheets[i].name === sheetName && activeSheetIndex !== i) {
                activeSheetIndex = i
                rebuildSheetGeometry()
                break
            }
        }
        if (row >= 1 && row < _rowY.length && col >= 1 && col < _colX.length) {
            var tx = Math.max(0, _colX[col] - gridFlick.width * 0.35)
            var ty = Math.max(0, _rowY[row] - gridFlick.height * 0.35)
            gridFlick.contentX = Math.min(tx, Math.max(0, gridFlick.contentWidth - gridFlick.width))
            gridFlick.contentY = Math.min(ty, Math.max(0, gridFlick.contentHeight - gridFlick.height))
        }
        gridCanvas.requestPaint()
    }

    function setHeaderFieldProp(idx, prop, val) {
        mutateSchema(function(next) {
            if (!next.header_fields || idx < 0 || idx >= next.header_fields.length) return
            if (prop === "role" && val !== "custom") {
                for (var i = 0; i < next.header_fields.length; i++)
                    if (i !== idx && next.header_fields[i].role === val)
                        next.header_fields[i].role = "custom"
            }
            next.header_fields[idx][prop] = val
        })
    }

    function removeHeaderField(idx) {
        mutateSchema(function(next) {
            if (next.header_fields && idx >= 0 && idx < next.header_fields.length)
                next.header_fields.splice(idx, 1)
        })
    }

    function setTableColProp(kind, idx, prop, val) {
        var tableProp = (kind === "bom") ? "bom_table" : "flow_table"
        mutateSchema(function(next) {
            var cols = next[tableProp] ? next[tableProp].columns : null
            if (!cols || idx < 0 || idx >= cols.length) return
            if (prop === "role" && val !== "custom") {
                for (var i = 0; i < cols.length; i++)
                    if (i !== idx && cols[i].role === val)
                        cols[i].role = "custom"
                if (val === "seq_no")
                    cols[idx].input_type = "auto_seq"
                else if (cols[idx].input_type === "auto_seq")
                    cols[idx].input_type = "text"
            }
            cols[idx][prop] = val
        })
    }

    function removeTableCol(kind, idx) {
        var tableProp = (kind === "bom") ? "bom_table" : "flow_table"
        mutateSchema(function(next) {
            var cols = next[tableProp] ? next[tableProp].columns : null
            if (cols && idx >= 0 && idx < cols.length)
                cols.splice(idx, 1)
        })
    }

    onThChanged: gridCanvas.requestPaint()
    Connections {
        target: root.th
        ignoreUnknownSignals: true
        function onDarkChanged() { gridCanvas.requestPaint() }
    }
    Component.onCompleted: {
        if (root.miApi && root.miApi.isGenericEdition)
            loadActiveTemplate()
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: root.th.gapS

        /* ==================== 顶栏操作区 ==================== */
        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.preferredHeight: topBarCol.implicitHeight + root.th.gapM * 2

            ColumnLayout {
                id: topBarCol
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: root.th.gapM; rightMargin: root.th.gapM }
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.th.gapS

                    Text {
                        text: "导出 Excel 模板："
                        color: root.th.textSecondary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                    }
                    Text {
                        text: root.hasWorkbook && root.activeFileName ? root.activeFileName : "内置空白示例模板（支持上传 .xlsx / .xlsm / .xls 覆盖）"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBody
                        font.bold: true
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }
                    Pill { visible: root.templateDirty; th: root.th; kind: "warn"; label: "待保存" }
                    AppButton {
                        th: root.th
                        implicitWidth: 132
                        implicitHeight: 32
                        text: "上传 Excel 模板"
                        onClicked: {
                            if (!root.miApi) return
                            var res = root.callApi(root.miApi.chooseAndUploadExcelTemplate())
                            if (res.ok && res.data) {
                                var tpl = res.data.template || {}
                                root.editingSchema = tpl.schema ? root.deepClone(tpl.schema) : root.editingSchema
                                root.activeFileName = tpl.file_name || ""
                                root.hasWorkbook = !!tpl.has_workbook
                                root.previewData = res.data.preview || null
                                root.templateDirty = false
                                root.activeSheetIndex = 0
                                root.rebuildSheetGeometry()
                                root.toastRequested("已导入模板：" + root.activeFileName)
                            }
                        }
                    }
                    AppButton {
                        th: root.th
                        implicitWidth: 126
                        implicitHeight: 32
                        text: "一键试导出样例"
                        onClicked: {
                            if (!root.miApi) return
                            if (root.templateDirty && !root.saveUnsavedChanges())
                                return
                            var res = root.callApi(root.miApi.chooseAndExportTemplateSample())
                            if (res.ok && res.data && res.data.file_path)
                                root.toastRequested("样例已导出：" + res.data.file_path)
                        }
                    }
                    AppButton {
                        th: root.th
                        primary: true
                        implicitWidth: 112
                        implicitHeight: 32
                        text: "保存模板配置"
                        onClicked: {
                            if (root.saveUnsavedChanges())
                                root.toastRequested("已保存 Excel 模板与字段配置")
                        }
                    }
                }

                /* 后端导入告警（如有） */
                Text {
                    visible: root.previewData && Array.isArray(root.previewData.warnings) && root.previewData.warnings.length > 0
                    Layout.fillWidth: true
                    text: "提示：" + ((root.previewData && root.previewData.warnings) ? root.previewData.warnings.join("；") : "")
                    color: root.th.warnFg
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                    wrapMode: Text.WordWrap
                }
            }
        }

        /* ==================== 主工作区：左表格画布 + 右字段配置 ==================== */
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: root.th.gapM

            /* ---- 左栏：可视化 Excel 单元格点选区 ---- */
            Card {
                th: root.th
                Layout.fillWidth: true
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS

                    /* 标注模式切换条 */
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Text { text: "点击画布单元格标注："; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        Pill {
                            th: root.th; kind: "info"; interactive: true; active: root.pickMode === "header"
                            label: "表头单值格"
                            onClicked: { root.pickMode = "header"; root.relocatingRow = false }
                        }
                        Pill {
                            th: root.th; kind: "ok"; interactive: true; active: root.pickMode === "bom"
                            label: "BOM 示例行"
                            onClicked: { root.pickMode = "bom"; root.relocatingRow = false }
                        }
                        Pill {
                            th: root.th; kind: "warn"; interactive: true; active: root.pickMode === "flow"
                            label: "工艺流程示例行"
                            onClicked: { root.pickMode = "flow"; root.relocatingRow = false }
                        }
                        Item { Layout.fillWidth: true }
                        AppButton {
                            visible: root.pickMode === "bom" || root.pickMode === "flow"
                            th: root.th; implicitHeight: 26; implicitWidth: 106
                            primary: root.relocatingRow
                            text: root.relocatingRow ? "请点击目标行..." : "重设起始行"
                            onClicked: root.relocatingRow = !root.relocatingRow
                        }
                    }

                    /* 多 Sheet 切换条 */
                    RowLayout {
                        visible: root.previewData && Array.isArray(root.previewData.sheets) && root.previewData.sheets.length > 1
                        Layout.fillWidth: true
                        spacing: 6
                        Text { text: "工作表："; color: root.th.textTertiary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        Repeater {
                            model: (root.previewData && Array.isArray(root.previewData.sheets)) ? root.previewData.sheets : []
                            delegate: AppButton {
                                th: root.th; implicitHeight: 26
                                primary: root.activeSheetIndex === index
                                text: modelData.name || ("Sheet" + (index + 1))
                                onClicked: {
                                    root.activeSheetIndex = index
                                    root.rebuildSheetGeometry()
                                }
                            }
                        }
                        Item { Layout.fillWidth: true }
                    }

                    /* 交互式 Canvas 网格画布 */
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        radius: 8
                        color: root.th.surface
                        border.width: 1
                        border.color: root.th.border
                        clip: true

                        Flickable {
                            id: gridFlick
                            anchors.fill: parent
                            contentWidth: root._gridTotalW
                            contentHeight: root._gridTotalH
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                            Canvas {
                                id: gridCanvas
                                width: root._gridTotalW
                                height: root._gridTotalH

                                onPaint: {
                                    var ctx = getContext("2d")
                                    ctx.clearRect(0, 0, width, height)
                                    var sh = root.currentSheet()
                                    if (!sh || root._colX.length <= 1 || root._rowY.length <= 1) return

                                    var cols = root._colX.length - 1
                                    var rows = root._rowY.length - 1
                                    var dark = !!(root.th && root.th.dark)
                                    var gridLineColor = dark ? "#2F3D37" : "#DCE2DF"
                                    var hdrBg = dark ? "#22302A" : "#F1F5F3"
                                    var hdrFg = dark ? "#9EB3A9" : "#5F6B66"
                                    var cellTextFg = dark ? "#E8F1EC" : "#1F2421"

                                    // 1. 基础网格与表头行列号
                                    ctx.fillStyle = hdrBg
                                    ctx.fillRect(0, 0, width, root.headerRowH)
                                    ctx.fillRect(0, 0, root.headerColW, height)

                                    ctx.strokeStyle = gridLineColor
                                    ctx.lineWidth = 1
                                    for (var c = 1; c <= cols; c++) {
                                        var cx = root._colX[c]
                                        ctx.beginPath(); ctx.moveTo(cx + 0.5, 0); ctx.lineTo(cx + 0.5, root._rowY[rows] + root._rowH[rows]); ctx.stroke()
                                    }
                                    var rightEdge = root._colX[cols] + root._colW[cols]
                                    ctx.beginPath(); ctx.moveTo(rightEdge + 0.5, 0); ctx.lineTo(rightEdge + 0.5, root._rowY[rows] + root._rowH[rows]); ctx.stroke()

                                    for (var r = 1; r <= rows; r++) {
                                        var ry = root._rowY[r]
                                        ctx.beginPath(); ctx.moveTo(0, ry + 0.5); ctx.lineTo(rightEdge, ry + 0.5); ctx.stroke()
                                    }
                                    var bottomEdge = root._rowY[rows] + root._rowH[rows]
                                    ctx.beginPath(); ctx.moveTo(0, bottomEdge + 0.5); ctx.lineTo(rightEdge, bottomEdge + 0.5); ctx.stroke()

                                    // 列标 A, B, C... 与行号 1, 2, 3...
                                    ctx.font = "600 11px \"" + root.th.fontFamily + "\""
                                    ctx.fillStyle = hdrFg
                                    ctx.textAlign = "center"
                                    ctx.textBaseline = "middle"
                                    for (var c2 = 1; c2 <= cols; c2++)
                                        ctx.fillText(root.colIndexToLetters(c2), root._colX[c2] + root._colW[c2] / 2, root.headerRowH / 2)
                                    for (var r2 = 1; r2 <= rows; r2++)
                                        ctx.fillText(String(r2), root.headerColW / 2, root._rowY[r2] + root._rowH[r2] / 2)

                                    function rectFor(r1, c1, r2, c2) {
                                        var rr1 = Math.max(1, Math.min(rows, r1))
                                        var rr2 = Math.max(rr1, Math.min(rows, r2))
                                        var cc1 = Math.max(1, Math.min(cols, c1))
                                        var cc2 = Math.max(cc1, Math.min(cols, c2))
                                        return {
                                            x: root._colX[cc1],
                                            y: root._rowY[rr1],
                                            w: (root._colX[cc2] + root._colW[cc2]) - root._colX[cc1],
                                            h: (root._rowY[rr2] + root._rowH[rr2]) - root._rowY[rr1]
                                        }
                                    }

                                    // 2. 合并单元格底面覆盖内部网格线
                                    var merges = Array.isArray(sh.merges) ? sh.merges : []
                                    for (var mi = 0; mi < merges.length; mi++) {
                                        var mg = merges[mi]
                                        if (mg.r1 > rows || mg.c1 > cols) continue
                                        var mr = rectFor(mg.r1, mg.c1, mg.r2, mg.c2)
                                        ctx.fillStyle = root.th.surface
                                        ctx.fillRect(mr.x + 1, mr.y + 1, Math.max(0, mr.w - 1), Math.max(0, mr.h - 1))
                                        ctx.strokeStyle = gridLineColor
                                        ctx.strokeRect(mr.x + 0.5, mr.y + 0.5, mr.w, mr.h)
                                    }

                                    // 3. 单元格原有背景与文本
                                    var cells = Array.isArray(sh.cells) ? sh.cells : []
                                    for (var ci = 0; ci < cells.length; ci++) {
                                        var cell = cells[ci]
                                        if (cell.r > rows || cell.c > cols) continue
                                        var cmg = root._mergeAnchorMap[cell.r + "," + cell.c]
                                        var cr = cmg ? rectFor(cmg.r1, cmg.c1, cmg.r2, cmg.c2) : rectFor(cell.r, cell.c, cell.r, cell.c)
                                        if (cell.bg) {
                                            ctx.save()
                                            ctx.globalAlpha = dark ? 0.25 : 0.72
                                            ctx.fillStyle = cell.bg
                                            ctx.fillRect(cr.x + 1, cr.y + 1, Math.max(0, cr.w - 1), Math.max(0, cr.h - 1))
                                            ctx.restore()
                                        }
                                        if (cell.text) {
                                            ctx.save()
                                            ctx.beginPath()
                                            ctx.rect(cr.x + 3, cr.y + 1, Math.max(0, cr.w - 6), Math.max(0, cr.h - 2))
                                            ctx.clip()
                                            ctx.fillStyle = cellTextFg
                                            ctx.font = (cell.bold ? "600 " : "") + "11px \"" + root.th.fontFamily + "\""
                                            ctx.textBaseline = "middle"
                                            var singleLine = String(cell.text).replace(/\r?\n/g, " ")
                                            if (cell.align === "center") {
                                                ctx.textAlign = "center"
                                                ctx.fillText(singleLine, cr.x + cr.w / 2, cr.y + cr.h / 2)
                                            } else if (cell.align === "right") {
                                                ctx.textAlign = "right"
                                                ctx.fillText(singleLine, cr.x + cr.w - 4, cr.y + cr.h / 2)
                                            } else {
                                                ctx.textAlign = "left"
                                                ctx.fillText(singleLine, cr.x + 4, cr.y + cr.h / 2)
                                            }
                                            ctx.restore()
                                        }
                                    }

                                    // 4. 绘制已标注的高亮框（表头=蓝，BOM=绿，流程=橙）
                                    if (root.editingSchema) {
                                        var sheetName = sh.name || ""

                                        function drawTagBox(r1, c1, r2, c2, fillHex, strokeHex, tagText, isSel) {
                                            var b = rectFor(r1, c1, r2, c2)
                                            ctx.save()
                                            ctx.fillStyle = fillHex
                                            ctx.globalAlpha = isSel ? 0.34 : 0.20
                                            ctx.fillRect(b.x + 1, b.y + 1, Math.max(0, b.w - 2), Math.max(0, b.h - 2))
                                            ctx.globalAlpha = 1.0
                                            ctx.strokeStyle = strokeHex
                                            ctx.lineWidth = isSel ? 2.5 : 1.5
                                            ctx.strokeRect(b.x + 1, b.y + 1, Math.max(0, b.w - 2), Math.max(0, b.h - 2))
                                            if (tagText) {
                                                ctx.font = "600 10px \"" + root.th.fontFamily + "\""
                                                var tw = Math.min(b.w - 4, ctx.measureText(tagText).width + 8)
                                                ctx.fillStyle = strokeHex
                                                ctx.fillRect(b.x + 2, b.y + 2, Math.max(12, tw), 14)
                                                ctx.fillStyle = "#FFFFFF"
                                                ctx.textAlign = "left"
                                                ctx.textBaseline = "middle"
                                                ctx.beginPath()
                                                ctx.rect(b.x + 4, b.y + 2, Math.max(0, tw - 4), 14)
                                                ctx.clip()
                                                ctx.fillText(tagText, b.x + 5, b.y + 9)
                                            }
                                            ctx.restore()
                                        }

                                        function drawTableOverlay(tbl, kind, fillHex, strokeHex, prefix) {
                                            if (!tbl || !tbl.enabled) return
                                            if ((tbl.sheet || sheetName) !== sheetName) return
                                            var sr = tbl.start_row || 1
                                            var tr = Math.max(1, tbl.template_rows || 1)
                                            if (sr <= rows) {
                                                // 预留空行区域淡色外框
                                                var endR = Math.min(rows, sr + tr - 1)
                                                var band = rectFor(sr, 1, endR, cols)
                                                ctx.save()
                                                ctx.fillStyle = fillHex
                                                ctx.globalAlpha = 0.06
                                                ctx.fillRect(band.x, band.y, band.w, band.h)
                                                ctx.globalAlpha = 0.65
                                                ctx.strokeStyle = strokeHex
                                                ctx.lineWidth = 1
                                                ctx.setLineDash([4, 3])
                                                ctx.strokeRect(band.x + 0.5, band.y + 0.5, band.w - 1, band.h - 1)
                                                ctx.restore()
                                            }
                                            var tcols = Array.isArray(tbl.columns) ? tbl.columns : []
                                            for (var k = 0; k < tcols.length; k++) {
                                                var colObj = tcols[k]
                                                if (sr > rows || colObj.col > cols) continue
                                                var mg2 = root._mergeAnchorMap[sr + "," + colObj.col]
                                                var r1 = mg2 ? mg2.r1 : sr, c1 = mg2 ? mg2.c1 : colObj.col
                                                var r2 = mg2 ? mg2.r2 : sr, c2 = mg2 ? mg2.c2 : colObj.col
                                                var isSel = (root.selectedKind === kind && root.selectedKey === colObj.key)
                                                drawTagBox(r1, c1, r2, c2, fillHex, strokeHex, prefix + colObj.label, isSel)
                                            }
                                        }

                                        drawTableOverlay(root.editingSchema.bom_table, "bom", "#16A35B", "#0E8A4B", "BOM:")
                                        drawTableOverlay(root.editingSchema.flow_table, "flow", "#E08E0B", "#C87900", "工序:")

                                        var hfs = Array.isArray(root.editingSchema.header_fields) ? root.editingSchema.header_fields : []
                                        for (var hi = 0; hi < hfs.length; hi++) {
                                            var hf = hfs[hi]
                                            if ((hf.sheet || sheetName) !== sheetName) continue
                                            var pos = root.parseCellCoord(hf.cell)
                                            if (!pos || pos.r > rows || pos.c > cols) continue
                                            var hmg = root._mergeAnchorMap[pos.r + "," + pos.c]
                                            var hr1 = hmg ? hmg.r1 : pos.r, hc1 = hmg ? hmg.c1 : pos.c
                                            var hr2 = hmg ? hmg.r2 : pos.r, hc2 = hmg ? hmg.c2 : pos.c
                                            var hSel = (root.selectedKind === "header" && root.selectedKey === hf.key)
                                            drawTagBox(hr1, hc1, hr2, hc2, "#2563EB", "#1D4ED8", hf.label, hSel)
                                        }
                                    }

                                    // 5. 鼠标悬停提示框
                                    if (root.hoverRow >= 1 && root.hoverRow <= rows && root.hoverCol >= 1 && root.hoverCol <= cols) {
                                        var hmg3 = root._mergeAnchorMap[root.hoverRow + "," + root.hoverCol]
                                        var hr = hmg3 ? rectFor(hmg3.r1, hmg3.c1, hmg3.r2, hmg3.c2) : rectFor(root.hoverRow, root.hoverCol, root.hoverRow, root.hoverCol)
                                        ctx.save()
                                        ctx.strokeStyle = root.th.brand
                                        ctx.lineWidth = 2
                                        ctx.strokeRect(hr.x + 1, hr.y + 1, Math.max(0, hr.w - 2), Math.max(0, hr.h - 2))
                                        ctx.restore()
                                    }
                                }
                            }

                            MouseArea {
                                anchors.fill: gridCanvas
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onPositionChanged: {
                                    var hit = root.locateCellFromPoint(mouse.x, mouse.y)
                                    var nr = hit ? hit.r : -1
                                    var nc = hit ? hit.c : -1
                                    if (nr !== root.hoverRow || nc !== root.hoverCol) {
                                        root.hoverRow = nr
                                        root.hoverCol = nc
                                        gridCanvas.requestPaint()
                                    }
                                }
                                onExited: {
                                    root.hoverRow = -1
                                    root.hoverCol = -1
                                    gridCanvas.requestPaint()
                                }
                                onClicked: {
                                    var hit = root.locateCellFromPoint(mouse.x, mouse.y)
                                    if (hit)
                                        root.handleGridClick(hit)
                                }
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.hoverRow > 0
                              ? ("当前悬停：" + (root.currentSheet() ? root.currentSheet().name : "") + " · " + root.colIndexToLetters(root.hoverCol) + root.hoverRow +
                                 (root.cellTextAt(root.hoverRow, root.hoverCol) ? ("（「" + root.cellTextAt(root.hoverRow, root.hoverCol) + "」）") : ""))
                              : "提示：点中单元格自动读取左侧/上方文字作为字段名；虚线框表示模板预留空行，超出时导出自动续行并保样式"
                        color: root.th.textTertiary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                        elide: Text.ElideRight
                    }
                }
            }

            /* ---- 右栏：字段清单与属性编辑 ---- */
            Card {
                th: root.th
                Layout.preferredWidth: 376
                Layout.fillHeight: true

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: root.th.gapM
                    spacing: root.th.gapS

                    /* 分组切换头（与左侧标注模式联动） */
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        Pill {
                            th: root.th; kind: "info"; interactive: true; active: root.pickMode === "header"
                            label: "表头 (" + (root.editingSchema && root.editingSchema.header_fields ? root.editingSchema.header_fields.length : 0) + ")"
                            onClicked: { root.pickMode = "header"; root.relocatingRow = false }
                        }
                        Pill {
                            th: root.th; kind: "ok"; interactive: true; active: root.pickMode === "bom"
                            label: "BOM (" + (root.editingSchema && root.editingSchema.bom_table && root.editingSchema.bom_table.columns ? root.editingSchema.bom_table.columns.length : 0) + ")"
                            onClicked: { root.pickMode = "bom"; root.relocatingRow = false }
                        }
                        Pill {
                            th: root.th; kind: "warn"; interactive: true; active: root.pickMode === "flow"
                            label: "流程 (" + (root.editingSchema && root.editingSchema.flow_table && root.editingSchema.flow_table.columns ? root.editingSchema.flow_table.columns.length : 0) + ")"
                            onClicked: { root.pickMode = "flow"; root.relocatingRow = false }
                        }
                    }

                    /* BOM / 流程表的表级设置（启用 / 起始行 / 预留空行数） */
                    Rectangle {
                        visible: root.pickMode !== "header" && !!root.editingSchema
                        Layout.fillWidth: true
                        implicitHeight: tableMetaCol.implicitHeight + 16
                        radius: 8
                        color: root.th.surfaceSubtle
                        border.width: 1
                        border.color: root.th.border

                        property var curTbl: root.editingSchema ? (root.pickMode === "bom" ? root.editingSchema.bom_table : root.editingSchema.flow_table) : null

                        ColumnLayout {
                            id: tableMetaCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8 }
                            spacing: 6
                            RowLayout {
                                Layout.fillWidth: true; spacing: 8
                                ToggleField {
                                    th: root.th
                                    checked: !!(parent.parent.parent.curTbl && parent.parent.parent.curTbl.enabled)
                                    valueText: root.pickMode === "bom" ? "启用 BOM 表" : "启用流程表"
                                    onToggled: {
                                        var tp = root.pickMode === "bom" ? "bom_table" : "flow_table"
                                        root.mutateSchema(function(next) { next[tp].enabled = checked })
                                    }
                                }
                                Item { Layout.fillWidth: true }
                                Text {
                                    text: parent.parent.parent.curTbl
                                          ? ((parent.parent.parent.curTbl.sheet || "Sheet1") + " · 第 " + (parent.parent.parent.curTbl.start_row || 1) + " 行")
                                          : ""
                                    color: root.th.brand
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsCaption
                                    font.bold: true
                                }
                            }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 6
                                Text { text: "模板预留空行数"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                Item { Layout.fillWidth: true }
                                AppButton {
                                    th: root.th; implicitWidth: 28; implicitHeight: 26; text: "-"
                                    enabled: !!(parent.parent.parent.curTbl && parent.parent.parent.curTbl.template_rows > 1)
                                    onClicked: {
                                        var tp = root.pickMode === "bom" ? "bom_table" : "flow_table"
                                        root.mutateSchema(function(next) { next[tp].template_rows = Math.max(1, (next[tp].template_rows || 1) - 1) })
                                    }
                                }
                                Text {
                                    text: String(parent.parent.parent.curTbl ? (parent.parent.parent.curTbl.template_rows || 1) : 1)
                                    color: root.th.textPrimary; font.pixelSize: root.th.fsBody; font.bold: true
                                    Layout.preferredWidth: 28; horizontalAlignment: Text.AlignHCenter
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 28; implicitHeight: 26; text: "+"
                                    onClicked: {
                                        var tp = root.pickMode === "bom" ? "bom_table" : "flow_table"
                                        root.mutateSchema(function(next) { next[tp].template_rows = Math.min(80, (next[tp].template_rows || 1) + 1) })
                                    }
                                }
                            }
                        }
                    }

                    /* 表头字段列表 */
                    ListView {
                        id: headerFieldsList
                        visible: root.pickMode === "header"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 8
                        boundsBehavior: Flickable.StopAtBounds
                        model: (root.editingSchema && Array.isArray(root.editingSchema.header_fields)) ? root.editingSchema.header_fields : []
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            property int fIdx: index
                            property bool active: root.selectedKind === "header" && root.selectedKey === modelData.key
                            width: headerFieldsList.width - 8
                            implicitHeight: hfCol.implicitHeight + 16
                            radius: 8
                            color: active ? root.th.brandSoft : root.th.surfaceSubtle
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border

                            MouseArea {
                                anchors.fill: parent
                                onPressed: {
                                    root.selectedKind = "header"
                                    root.selectedKey = modelData.key
                                    var p = root.parseCellCoord(modelData.cell)
                                    if (p) root.focusCanvasCell(modelData.sheet || "", p.r, p.c)
                                }
                            }

                            ColumnLayout {
                                id: hfCol
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8 }
                                spacing: 6

                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    Pill { th: root.th; kind: "info"; label: (modelData.sheet ? (modelData.sheet + "!") : "") + (modelData.cell || "") }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 28; th: root.th
                                        text: modelData.label || ""
                                        placeholderText: "字段显示名"
                                        onEditingFinished: if (text.trim() && text.trim() !== modelData.label) root.setHeaderFieldProp(fIdx, "label", text.trim())
                                    }
                                    AppButton { th: root.th; implicitWidth: 42; implicitHeight: 28; text: "删"; onClicked: root.removeHeaderField(fIdx) }
                                }
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    MiSelect {
                                        th: root.th; Layout.fillWidth: true; implicitHeight: 28
                                        model: root.headerRoleOptions; textRole: "label"; valueRole: "key"
                                        currentValue: modelData.role || "custom"
                                        onSelected: root.setHeaderFieldProp(fIdx, "role", value)
                                    }
                                    MiSelect {
                                        th: root.th; Layout.preferredWidth: 112; implicitHeight: 28
                                        model: root.headerInputTypeOptions; textRole: "label"; valueRole: "key"
                                        currentValue: modelData.input_type || "text"
                                        onSelected: root.setHeaderFieldProp(fIdx, "input_type", value)
                                    }
                                }
                                MiSelect {
                                    visible: modelData.input_type === "dict"
                                    th: root.th; Layout.fillWidth: true; implicitHeight: 28
                                    model: root.dictCategoryOptions(); textRole: "label"; valueRole: "key"
                                    currentValue: modelData.dict_key || ""
                                    onSelected: root.setHeaderFieldProp(fIdx, "dict_key", value)
                                }
                            }
                        }
                    }

                    /* BOM / 流程列清单 */
                    ListView {
                        id: tableColsList
                        visible: root.pickMode !== "header"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 8
                        boundsBehavior: Flickable.StopAtBounds
                        model: {
                            if (!root.editingSchema) return []
                            var tbl = (root.pickMode === "bom") ? root.editingSchema.bom_table : root.editingSchema.flow_table
                            return (tbl && Array.isArray(tbl.columns)) ? tbl.columns : []
                        }
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            property int cIdx: index
                            property bool active: root.selectedKind === root.pickMode && root.selectedKey === modelData.key
                            width: tableColsList.width - 8
                            implicitHeight: tcCol.implicitHeight + 16
                            radius: 8
                            color: active ? root.th.brandSoft : root.th.surfaceSubtle
                            border.width: active ? 1.5 : 1
                            border.color: active ? root.th.brand : root.th.border

                            MouseArea {
                                anchors.fill: parent
                                onPressed: {
                                    root.selectedKind = root.pickMode
                                    root.selectedKey = modelData.key
                                    var tbl = (root.pickMode === "bom") ? root.editingSchema.bom_table : root.editingSchema.flow_table
                                    if (tbl) root.focusCanvasCell(tbl.sheet || "", tbl.start_row || 1, modelData.col || 1)
                                }
                            }

                            ColumnLayout {
                                id: tcCol
                                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8 }
                                spacing: 6

                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    Pill { th: root.th; kind: root.pickMode === "bom" ? "ok" : "warn"; label: root.colIndexToLetters(modelData.col) + " 列" }
                                    InputField {
                                        Layout.fillWidth: true; implicitHeight: 28; th: root.th
                                        text: modelData.label || ""
                                        placeholderText: "列显示名"
                                        onEditingFinished: if (text.trim() && text.trim() !== modelData.label) root.setTableColProp(root.pickMode, cIdx, "label", text.trim())
                                    }
                                    AppButton { th: root.th; implicitWidth: 42; implicitHeight: 28; text: "删"; onClicked: root.removeTableCol(root.pickMode, cIdx) }
                                }
                                RowLayout {
                                    Layout.fillWidth: true; spacing: 6
                                    MiSelect {
                                        th: root.th; Layout.fillWidth: true; implicitHeight: 28
                                        model: root.pickMode === "bom" ? root.bomRoleOptions : root.flowRoleOptions
                                        textRole: "label"; valueRole: "key"
                                        currentValue: modelData.role || "custom"
                                        onSelected: root.setTableColProp(root.pickMode, cIdx, "role", value)
                                    }
                                    MiSelect {
                                        th: root.th; Layout.preferredWidth: 112; implicitHeight: 28
                                        model: root.inputTypeOptions; textRole: "label"; valueRole: "key"
                                        currentValue: modelData.input_type || "text"
                                        onSelected: root.setTableColProp(root.pickMode, cIdx, "input_type", value)
                                    }
                                }
                                MiSelect {
                                    visible: modelData.input_type === "dict"
                                    th: root.th; Layout.fillWidth: true; implicitHeight: 28
                                    model: root.dictCategoryOptions(); textRole: "label"; valueRole: "key"
                                    currentValue: modelData.dict_key || ""
                                    onSelected: root.setTableColProp(root.pickMode, cIdx, "dict_key", value)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
