import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiAlignUtil.js" as AlignUtil
import "MiShared.js" as MiShared

/* 管理端（标准工序模块）与客户端（本地自定义模块）共用的宽屏工序模块编辑器弹窗 */
ModalDialog {
    id: root
    property var miApi
    property real hostHeight: 860
    property var libraryData: ({})
    property var libraryCache: ({})
    property var templateSchema: null
    property string scopeMode: "official" // "official" | "local"
    readonly property bool isGenericEdition: !!(miApi && miApi.isGenericEdition)

    signal toastRequested(string message)

    preferredWidth: Math.min(980, Math.max(760, hostWidth - 60))

    property string editingModId: ""
    property string editingModAnchorKey: ""
    property var editingModSteps: []
    property int descEditStepIdx: -1
    property int descEditSubIdx: -1

    function blankStep() {
        return {
            name: "", anchor_key: "", description: "", desc_segments: [],
            model_placeholder: false, file_suffix: "", extra_param: "", remark: "",
            custom_fields: {}, sub_rows: []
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

    function stepCustomVal(stepObj, colKey) {
        if (!stepObj || !stepObj.custom_fields) return ""
        var v = stepObj.custom_fields[colKey]
        return (v !== undefined && v !== null) ? String(v) : ""
    }

    function setStepCustomVal(sIdx, colKey, val) {
        if (!Array.isArray(editingModSteps) || sIdx < 0 || sIdx >= editingModSteps.length) return
        if (!editingModSteps[sIdx].custom_fields || typeof editingModSteps[sIdx].custom_fields !== "object")
            editingModSteps[sIdx].custom_fields = {}
        editingModSteps[sIdx].custom_fields[colKey] = String(val || "")
    }

    function dictListFor(dictKey) {
        return dictKey ? MiShared.dictOptions(libraryData, dictKey, []) : []
    }

    function blankSubRow() {
        return {
            description: "", desc_segments: [],
            model_placeholder: false, file_suffix: "", extra_param: "", remark: ""
        }
    }

    function addSubRow(sIdx) {
        if (!Array.isArray(editingModSteps) || sIdx < 0 || sIdx >= editingModSteps.length) return
        var arr = MiShared.deepClone(editingModSteps)
        if (!Array.isArray(arr[sIdx].sub_rows)) arr[sIdx].sub_rows = []
        arr[sIdx].sub_rows.push(blankSubRow())
        editingModSteps = arr
    }

    function removeSubRow(sIdx, subIdx) {
        if (!Array.isArray(editingModSteps) || sIdx < 0 || sIdx >= editingModSteps.length) return
        var arr = MiShared.deepClone(editingModSteps)
        if (!Array.isArray(arr[sIdx].sub_rows) || subIdx < 0 || subIdx >= arr[sIdx].sub_rows.length) return
        arr[sIdx].sub_rows.splice(subIdx, 1)
        editingModSteps = arr
    }

    function openModule(mod, initialSteps) {
        if (mod) {
            editingModId = mod.id || ""
            editingModAnchorKey = mod.anchor_key || ""
            modNameField.text = mod.name || ""
            modCatField.text = mod.category || (scopeMode === "local" ? "本地自定义" : "常用工序")
            editingModSteps = MiShared.deepClone(mod.steps || [])
        } else {
            editingModId = ""
            editingModAnchorKey = ""
            modNameField.text = ""
            modCatField.text = scopeMode === "local" ? "本地自定义" : "常用工序"
            editingModSteps = (Array.isArray(initialSteps) && initialSteps.length > 0)
                ? MiShared.deepClone(initialSteps)
                : [blankStep()]
        }
        if (editingModSteps.length === 0)
            editingModSteps = [blankStep()]
        open()
        modNameField.forceActiveFocus()
    }

    function moveStep(sIdx, delta) {
        var nextIdx = sIdx + delta
        if (nextIdx < 0 || nextIdx >= editingModSteps.length) return
        var arr = MiShared.deepClone(editingModSteps)
        var item = arr.splice(sIdx, 1)[0]
        arr.splice(nextIdx, 0, item)
        editingModSteps = arr
    }

    function applyStepAlignRange(sIdx, selStart, selEnd, targetAlign) {
        if (!Array.isArray(editingModSteps) || sIdx < 0 || sIdx >= editingModSteps.length)
            return
        var fullText = String(editingModSteps[sIdx].description || "")
        if (!fullText.trim()) {
            toastRequested("请先输入工艺说明文字再设置对齐")
            return
        }
        var next = MiShared.deepClone(editingModSteps)
        next[sIdx].desc_segments = AlignUtil.applySelectionAlign(fullText, next[sIdx].desc_segments, selStart, selEnd, targetAlign)
        editingModSteps = next
    }

    function openStepDescEditor(sIdx, subIdx, startFullScreen) {
        if (!Array.isArray(editingModSteps) || sIdx < 0 || sIdx >= editingModSteps.length)
            return
        var st = editingModSteps[sIdx]
        descEditStepIdx = sIdx
        descEditSubIdx = (typeof subIdx === "number") ? subIdx : -1
        var title = ""
        var initText = ""
        var initSegs = []
        var isModelPh = false
        if (descEditSubIdx >= 0) {
            var subs = Array.isArray(st.sub_rows) ? st.sub_rows : []
            if (descEditSubIdx >= subs.length) return
            title = "编辑第 " + (sIdx + 1) + " 道工序「" + (st.name || "未命名") + "」连体子行说明"
            initText = subs[descEditSubIdx].description || ""
            initSegs = subs[descEditSubIdx].desc_segments || []
            isModelPh = !!subs[descEditSubIdx].model_placeholder
        } else {
            title = "编辑第 " + (sIdx + 1) + " 道工序「" + (st.name || "未命名") + "」工艺说明"
            initText = st.description || ""
            initSegs = st.desc_segments || []
            isModelPh = !!st.model_placeholder
        }
        var cats = MiShared.matchedKeywordCategories(libraryCache, st.name, st.description)
        modDescDialog.openEditor(title, initText, initSegs, cats, !!startFullScreen, isModelPh)
    }

    contentItem: ColumnLayout {
        spacing: root.th.gapM

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: root.scopeMode === "local"
                      ? (root.editingModId ? "编辑本地自定义模块" : "新建本地自定义模块")
                      : (root.editingModId ? "编辑标准工序模块" : "新建标准工序模块")
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsSection
                font.bold: true
            }
            AppButton { th: root.th; implicitWidth: 64; implicitHeight: 30; text: "关闭"; onClicked: root.close() }
        }

        Text {
            visible: root.scopeMode === "local"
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
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Text { text: "模块名称 *"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                InputField {
                    id: modNameField
                    Layout.fillWidth: true; th: root.th
                    placeholderText: root.scopeMode === "local" ? "如：特殊等离子清洗套装" : "如：贴PI补强套装 或 等离子清洗"
                }
            }
            ColumnLayout {
                Layout.preferredWidth: 200; spacing: 4
                Text { text: "所属分组"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                InputField {
                    id: modCatField
                    Layout.fillWidth: true; th: root.th
                    placeholderText: root.scopeMode === "local" ? "如：本地自定义" : "如：补强与辅料"
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: root.isGenericEdition
                      ? "包含的工序列表（字段按当前 Excel 导出模板的工艺流程列动态生成，改模板自动同步）"
                      : "包含的工序列表（支持多行直接输入、选中文字设左/右对齐，或点「全屏」大屏专注编写）"
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
            }
            AppButton {
                th: root.th; implicitWidth: 112; implicitHeight: 30; text: "+ 加一道工序"
                onClicked: {
                    var arr = MiShared.deepClone(root.editingModSteps)
                    arr.push(root.blankStep())
                    root.editingModSteps = arr
                }
            }
        }

        Flickable {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(440, Math.max(260, root.hostHeight - 340))
            contentWidth: width
            contentHeight: modStepsCol.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            ColumnLayout {
                id: modStepsCol
                width: parent.width - 10
                spacing: 10

                Repeater {
                    model: root.editingModSteps
                    delegate: Rectangle {
                        id: stepCard
                        property int sIdx: index
                        Layout.fillWidth: true
                        implicitHeight: stepCol.implicitHeight + 20
                        radius: root.th.radiusControl
                        color: root.th.surfaceSubtle
                        border.width: 1
                        border.color: root.th.border

                        ColumnLayout {
                            id: stepCol
                            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
                            spacing: 8

                            RowLayout {
                                Layout.fillWidth: true; spacing: 6
                                Rectangle {
                                    implicitWidth: 28; implicitHeight: 34; radius: 6
                                    color: root.th.surface; border.width: 1; border.color: root.th.border
                                    Text { anchors.centerIn: parent; text: String(stepCard.sIdx + 1); color: root.th.brand; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true }
                                }
                                InputField {
                                    Layout.preferredWidth: root.isGenericEdition ? 220 : 140
                                    Layout.fillWidth: root.isGenericEdition
                                    implicitHeight: 34; th: root.th
                                    text: modelData.name || ""; placeholderText: "工序名称（如 开料 / 钻孔 / 曝光）"
                                    onTextChanged: if (activeFocus && root.editingModSteps[stepCard.sIdx]) root.editingModSteps[stepCard.sIdx].name = text
                                }
                                ToggleField {
                                    visible: !root.isGenericEdition
                                    th: root.th
                                    checked: !!modelData.model_placeholder; valueText: "带型号"
                                    onToggled: {
                                        var a = MiShared.deepClone(root.editingModSteps)
                                        a[stepCard.sIdx].model_placeholder = checked
                                        root.editingModSteps = a
                                    }
                                }
                                InputField {
                                    visible: !root.isGenericEdition && !modelData.model_placeholder
                                    Layout.preferredWidth: 112; implicitHeight: 34; th: root.th
                                    text: modelData.file_suffix || ""; placeholderText: "文件/层别"
                                    onTextChanged: if (activeFocus && root.editingModSteps[stepCard.sIdx]) root.editingModSteps[stepCard.sIdx].file_suffix = text
                                }
                                InputField {
                                    visible: !root.isGenericEdition && !modelData.model_placeholder
                                    Layout.fillWidth: true; implicitHeight: 34; th: root.th
                                    text: modelData.extra_param || ""; placeholderText: "关键参数/规格（如 最小孔径）"
                                    onTextChanged: if (activeFocus && root.editingModSteps[stepCard.sIdx]) root.editingModSteps[stepCard.sIdx].extra_param = text
                                }
                                Text {
                                    visible: !root.isGenericEdition && !!modelData.model_placeholder
                                    Layout.fillWidth: true
                                    text: "表格顺序：步骤/动作 → 生产型号 → 文件/层别 → 参数/规格"
                                    color: root.th.textTertiary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsMicro
                                    elide: Text.ElideRight
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↑"
                                    enabled: stepCard.sIdx > 0
                                    onClicked: root.moveStep(stepCard.sIdx, -1)
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 30; implicitHeight: 30; text: "↓"
                                    enabled: stepCard.sIdx < root.editingModSteps.length - 1
                                    onClicked: root.moveStep(stepCard.sIdx, 1)
                                }
                                AppButton {
                                    th: root.th; implicitWidth: 44; implicitHeight: 30; text: "删"; enabled: root.editingModSteps.length > 1
                                    onClicked: {
                                        var a = MiShared.deepClone(root.editingModSteps)
                                        a.splice(stepCard.sIdx, 1)
                                        root.editingModSteps = a
                                    }
                                }
                            }

                            /* 通用版动态流程列（按当前 Excel 模板自动生成） */
                            ColumnLayout {
                                visible: root.isGenericEdition
                                Layout.fillWidth: true
                                spacing: 6

                                Repeater {
                                    model: root.isGenericEdition ? root.genericFlowCustomCols() : []
                                    delegate: ColumnLayout {
                                        property var colDef: modelData
                                        Layout.fillWidth: true
                                        spacing: 3
                                        Text {
                                            text: colDef.label || colDef.key
                                            color: root.th.textSecondary
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsCaption
                                        }
                                        InputField {
                                            visible: colDef.input_type !== "multiline" && colDef.input_type !== "dict"
                                            Layout.fillWidth: true; implicitHeight: 32; th: root.th
                                            text: root.stepCustomVal(root.editingModSteps[stepCard.sIdx], colDef.key)
                                            placeholderText: "填写" + (colDef.label || "")
                                            onTextChanged: if (activeFocus) root.setStepCustomVal(stepCard.sIdx, colDef.key, text)
                                        }
                                        MiSelect {
                                            visible: colDef.input_type === "dict"
                                            th: root.th; Layout.fillWidth: true; implicitHeight: 32; editable: true
                                            model: root.dictListFor(colDef.dict_key)
                                            editText: root.stepCustomVal(root.editingModSteps[stepCard.sIdx], colDef.key)
                                            onCommitted: root.setStepCustomVal(stepCard.sIdx, colDef.key, value)
                                        }
                                        Rectangle {
                                            visible: colDef.input_type === "multiline"
                                            Layout.fillWidth: true
                                            implicitHeight: Math.max(58, Math.min(140, modDynArea.contentHeight + 16))
                                            radius: root.th.radiusControl
                                            color: root.th.surface
                                            border.width: 1
                                            border.color: modDynArea.activeFocus ? root.th.brand : root.th.border
                                            Flickable {
                                                anchors.fill: parent; anchors.margins: 6; clip: true
                                                contentWidth: width; contentHeight: modDynArea.implicitHeight
                                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                                                TextArea {
                                                    id: modDynArea
                                                    width: parent.width
                                                    wrapMode: TextArea.Wrap
                                                    selectByMouse: true
                                                    color: root.th.textPrimary
                                                    font.family: root.th.fontFamily
                                                    font.pixelSize: root.th.fsBodySmall
                                                    background: null
                                                    placeholderText: "填写" + (colDef.label || "") + "（支持多行）"
                                                    placeholderTextColor: root.th.textTertiary
                                                    Component.onCompleted: text = root.stepCustomVal(root.editingModSteps[stepCard.sIdx], colDef.key)
                                                    onTextChanged: if (activeFocus) root.setStepCustomVal(stepCard.sIdx, colDef.key, text)
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            /* 开启「带型号」时按 Excel 表格顺序排布 4 格：步骤/说明 → 型号 → 文件/层别 → 参数/规格 */
                            RowLayout {
                                visible: !root.isGenericEdition && !!modelData.model_placeholder
                                Layout.fillWidth: true
                                spacing: 6

                                InputField {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 180
                                    implicitHeight: 36
                                    th: root.th
                                    text: modelData.description || ""
                                    placeholderText: "型号前步骤/说明（如 正面丝印、使用曝光菲林）"
                                    onTextChanged: {
                                        if (activeFocus && root.editingModSteps[stepCard.sIdx]) {
                                            var curStep = root.editingModSteps[stepCard.sIdx]
                                            var oldTxt = String(curStep.description || "")
                                            if (Array.isArray(curStep.desc_segments) && curStep.desc_segments.length > 0)
                                                curStep.desc_segments = AlignUtil.syncSegmentsOnTextEdit(oldTxt, text, curStep.desc_segments)
                                            curStep.description = text
                                        }
                                    }
                                }
                                Rectangle {
                                    Layout.preferredWidth: 92
                                    implicitHeight: 36
                                    radius: root.th.radiusControl
                                    color: root.th.infoBg
                                    border.width: 1
                                    border.color: root.th.infoFg
                                    Text {
                                        anchors.centerIn: parent
                                        text: "生产型号"
                                        color: root.th.infoFg
                                        font.family: root.th.fontFamily
                                        font.pixelSize: root.th.fsBodySmall
                                        font.bold: true
                                    }
                                }
                                InputField {
                                    Layout.preferredWidth: 108
                                    implicitHeight: 36
                                    th: root.th
                                    text: modelData.file_suffix || ""
                                    placeholderText: "文件/层别"
                                    onTextChanged: if (activeFocus && root.editingModSteps[stepCard.sIdx]) root.editingModSteps[stepCard.sIdx].file_suffix = text
                                }
                                InputField {
                                    Layout.preferredWidth: 190
                                    implicitHeight: 36
                                    th: root.th
                                    text: modelData.extra_param || ""
                                    placeholderText: "参数/规格（选填）"
                                    onTextChanged: if (activeFocus && root.editingModSteps[stepCard.sIdx]) root.editingModSteps[stepCard.sIdx].extra_param = text
                                }
                                AppButton {
                                    th: root.th
                                    implicitWidth: 54
                                    implicitHeight: 36
                                    text: "全屏"
                                    onClicked: root.openStepDescEditor(stepCard.sIdx, -1, false)
                                }
                            }

                            MiStepDescField {
                                visible: !root.isGenericEdition && !modelData.model_placeholder
                                Layout.fillWidth: true
                                th: root.th
                                textValue: modelData.description || ""
                                segmentsValue: modelData.desc_segments || []
                                modelPlaceholder: false
                                minBoxHeight: 44
                                maxBoxHeight: 140
                                quickBtnBg: root.th.surface
                                placeholderText: "填写默认工艺说明（支持回车多行，拖选文字点右侧 左/右 对齐，未选中默认居中；点「全屏」大框编辑）"
                                onTextEdited: {
                                    if (root.editingModSteps[stepCard.sIdx]) {
                                        var curStep = root.editingModSteps[stepCard.sIdx]
                                        var oldTxt = String(curStep.description || "")
                                        if (Array.isArray(curStep.desc_segments) && curStep.desc_segments.length > 0)
                                            curStep.desc_segments = AlignUtil.syncSegmentsOnTextEdit(oldTxt, newText, curStep.desc_segments)
                                        curStep.description = newText
                                    }
                                }
                                onAlignRequested: root.applyStepAlignRange(stepCard.sIdx, selStart, selEnd, targetAlign)
                                onFullScreenRequested: root.openStepDescEditor(stepCard.sIdx, -1, false)
                            }

                            RowLayout {
                                visible: !root.isGenericEdition
                                Layout.fillWidth: true
                                spacing: 6
                                InputField {
                                    Layout.fillWidth: true; implicitHeight: 30; th: root.th
                                    text: modelData.remark || ""; placeholderText: "默认备注（选填，导出显示在最右侧「备注」列，如：合格标签可手写）"
                                    onTextChanged: if (activeFocus && root.editingModSteps[stepCard.sIdx]) root.editingModSteps[stepCard.sIdx].remark = text
                                }
                                AppButton {
                                    th: root.th
                                    implicitWidth: 92
                                    implicitHeight: 30
                                    text: "+ 连体子行"
                                    onClicked: root.addSubRow(stepCard.sIdx)
                                }
                            }

                            /* 同序号连体子行列表（如印油墨第二行写油墨型号、印字符第二行写反面字符） */
                            ColumnLayout {
                                visible: !root.isGenericEdition && Array.isArray(modelData.sub_rows) && modelData.sub_rows.length > 0
                                Layout.fillWidth: true
                                spacing: 6

                                Repeater {
                                    model: Array.isArray(modelData.sub_rows) ? modelData.sub_rows : []
                                    delegate: Rectangle {
                                        id: modSubBox
                                        property int subIdx: index
                                        Layout.fillWidth: true
                                        implicitHeight: modSubRow.implicitHeight + 12
                                        radius: 6
                                        color: root.th.surface
                                        border.width: 1
                                        border.color: root.th.border

                                        RowLayout {
                                            id: modSubRow
                                            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 8; rightMargin: 8 }
                                            spacing: 6

                                            Text {
                                                text: "↳ 子行"
                                                color: root.th.textTertiary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsMicro
                                            }
                                            InputField {
                                                Layout.fillWidth: true
                                                Layout.minimumWidth: 160
                                                implicitHeight: 30
                                                th: root.th
                                                text: modelData.description || ""
                                                placeholderText: modelData.model_placeholder ? "子行型号前步骤（如 反面白色字符）" : "连体子行内容（如油墨型号、有槽孔说明）"
                                                onTextChanged: {
                                                    if (activeFocus && root.editingModSteps[stepCard.sIdx] && root.editingModSteps[stepCard.sIdx].sub_rows) {
                                                        var subObj = root.editingModSteps[stepCard.sIdx].sub_rows[modSubBox.subIdx]
                                                        if (subObj) {
                                                            var oldSub = String(subObj.description || "")
                                                            if (Array.isArray(subObj.desc_segments) && subObj.desc_segments.length > 0)
                                                                subObj.desc_segments = AlignUtil.syncSegmentsOnTextEdit(oldSub, text, subObj.desc_segments)
                                                            subObj.description = text
                                                        }
                                                    }
                                                }
                                            }
                                            ToggleField {
                                                th: root.th
                                                checked: !!modelData.model_placeholder
                                                valueText: "带型号"
                                                onToggled: {
                                                    var a = MiShared.deepClone(root.editingModSteps)
                                                    if (a[stepCard.sIdx] && Array.isArray(a[stepCard.sIdx].sub_rows) && a[stepCard.sIdx].sub_rows[modSubBox.subIdx])
                                                        a[stepCard.sIdx].sub_rows[modSubBox.subIdx].model_placeholder = checked
                                                    root.editingModSteps = a
                                                }
                                            }
                                            InputField {
                                                visible: !!modelData.model_placeholder
                                                Layout.preferredWidth: 84
                                                implicitHeight: 30
                                                th: root.th
                                                text: modelData.file_suffix || ""
                                                placeholderText: "层别"
                                                onTextChanged: {
                                                    if (activeFocus && root.editingModSteps[stepCard.sIdx] && root.editingModSteps[stepCard.sIdx].sub_rows && root.editingModSteps[stepCard.sIdx].sub_rows[modSubBox.subIdx])
                                                        root.editingModSteps[stepCard.sIdx].sub_rows[modSubBox.subIdx].file_suffix = text
                                                }
                                            }
                                            InputField {
                                                visible: !!modelData.model_placeholder
                                                Layout.preferredWidth: 112
                                                implicitHeight: 30
                                                th: root.th
                                                text: modelData.extra_param || ""
                                                placeholderText: "参数"
                                                onTextChanged: {
                                                    if (activeFocus && root.editingModSteps[stepCard.sIdx] && root.editingModSteps[stepCard.sIdx].sub_rows && root.editingModSteps[stepCard.sIdx].sub_rows[modSubBox.subIdx])
                                                        root.editingModSteps[stepCard.sIdx].sub_rows[modSubBox.subIdx].extra_param = text
                                                }
                                            }
                                            InputField {
                                                Layout.preferredWidth: 100
                                                implicitHeight: 30
                                                th: root.th
                                                text: modelData.remark || ""
                                                placeholderText: "子行备注"
                                                onTextChanged: {
                                                    if (activeFocus && root.editingModSteps[stepCard.sIdx] && root.editingModSteps[stepCard.sIdx].sub_rows && root.editingModSteps[stepCard.sIdx].sub_rows[modSubBox.subIdx])
                                                        root.editingModSteps[stepCard.sIdx].sub_rows[modSubBox.subIdx].remark = text
                                                }
                                            }
                                            AppButton {
                                                th: root.th
                                                implicitWidth: 48
                                                implicitHeight: 28
                                                text: "全屏"
                                                onClicked: root.openStepDescEditor(stepCard.sIdx, modSubBox.subIdx, false)
                                            }
                                            AppButton {
                                                th: root.th
                                                implicitWidth: 38
                                                implicitHeight: 28
                                                text: "删"
                                                onClicked: root.removeSubRow(stepCard.sIdx, modSubBox.subIdx)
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

        RowLayout {
            Layout.fillWidth: true; spacing: root.th.gapS
            Item { Layout.fillWidth: true }
            AppButton { th: root.th; text: "取消"; onClicked: root.close() }
            AppButton {
                th: root.th; primary: true
                text: root.scopeMode === "local" ? "保存本地模块" : "保存模块"
                onClicked: {
                    if (!root.miApi) return
                    var mName = modNameField.text.trim()
                    if (!mName) { root.toastRequested("请先填写模块名称"); return }
                    var stepsCopy = MiShared.deepClone(root.editingModSteps)
                    var rawRes = ""
                    if (root.scopeMode === "local") {
                        rawRes = root.miApi.saveLocalModule(JSON.stringify({
                            id: root.editingModId,
                            name: mName,
                            category: modCatField.text.trim() || "本地自定义",
                            anchor_key: "",
                            steps: stepsCopy,
                            sort_order: 999
                        }))
                    } else {
                        var anchor = root.editingModAnchorKey
                        if (!anchor && stepsCopy.length > 0 && stepsCopy[0].name)
                            anchor = "custom_" + Date.now()
                        rawRes = root.miApi.saveOfficialModule(JSON.stringify({
                            id: root.editingModId,
                            name: mName,
                            category: modCatField.text.trim() || "常用工序",
                            anchor_key: anchor,
                            steps: stepsCopy,
                            sort_order: 100
                        }))
                    }
                    var res = MiShared.callBridge(rawRes, root.toastRequested)
                    if (res.ok) {
                        root.close()
                        root.toastRequested((root.scopeMode === "local" ? "已保存本地模块：" : "已保存标准工序模块：") + mName)
                    }
                }
            }
        }
    }

    MiDescEditorDialog {
        id: modDescDialog
        th: root.th
        hostWidth: root.hostWidth
        hostHeight: root.hostHeight
        onSaved: {
            if (root.descEditStepIdx >= 0 && root.descEditStepIdx < root.editingModSteps.length) {
                var arr = MiShared.deepClone(root.editingModSteps)
                if (root.descEditSubIdx >= 0 && Array.isArray(arr[root.descEditStepIdx].sub_rows) && root.descEditSubIdx < arr[root.descEditStepIdx].sub_rows.length) {
                    arr[root.descEditStepIdx].sub_rows[root.descEditSubIdx].description = description
                    arr[root.descEditStepIdx].sub_rows[root.descEditSubIdx].desc_segments = descSegments
                } else {
                    arr[root.descEditStepIdx].description = description
                    arr[root.descEditStepIdx].desc_segments = descSegments
                }
                root.editingModSteps = arr
            }
        }
    }
}
