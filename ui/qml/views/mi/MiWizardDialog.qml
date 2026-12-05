import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import Qt.labs.settings 1.0
import "../../components"

/* 新建 MI 向导弹窗：填表头核心字段 + 按物料类型勾选/配置多份辅料 -> 自动 4 层合成草稿 */
ModalDialog {
    id: root
    property var miApi
    property real hostHeight: 860
    property var libraryData: ({})

    signal draftGenerated(var draftDoc)
    signal toastRequested(string message)

    preferredWidth: 820
    height: Math.min(720, Math.max(480, hostHeight - 80))

    property var materialCounts: ({})
    property int countsVersion: 0
    property var sharedModels: []

    Settings {
        id: wizardSettings
        category: "mi_wizard"
        property string lastAuthor: ""
        property string lastReviewer: ""
    }

    function dictList(key, fallback) {
        var dicts = (libraryData && libraryData.param_dicts) ? libraryData.param_dicts : null
        var arr = (dicts && Array.isArray(dicts[key]) && dicts[key].length > 0) ? dicts[key].slice() : fallback.slice()
        if (key === "board_types") {
            var fws = (libraryData && Array.isArray(libraryData.board_frameworks)) ? libraryData.board_frameworks : []
            for (var i = 0; i < fws.length; i++) {
                if (arr.indexOf(fws[i].board_type) === -1)
                    arr.push(fws[i].board_type)
            }
        }
        return arr
    }

    function materialTypes() {
        return (libraryData && Array.isArray(libraryData.material_types)) ? libraryData.material_types : []
    }

    function getCount(typeKey) {
        var v = materialCounts[typeKey]
        return (v !== undefined && v !== null) ? v : 0
    }

    function openFresh() {
        modelNoField.text = ""
        customerCodeField.text = ""
        customerNameField.text = ""
        authorField.text = wizardSettings.lastAuthor || ""
        reviewerField.text = wizardSettings.lastReviewer || ""
        var btList = dictList("board_types", ["双面板", "单面板", "通用基础"])
        var doubleIdx = btList.indexOf("双面板")
        boardTypeCombo.currentIndex = doubleIdx >= 0 ? doubleIdx : 0
        levelCombo.currentIndex = 0
        stageCombo.currentIndex = 0
        batchCombo.currentIndex = 0

        var initCounts = {}
        var types = materialTypes()
        for (var i = 0; i < types.length; i++) {
            var t = types[i]
            initCounts[t.key] = (t.default_count !== undefined && t.default_count !== null) ? t.default_count : 0
        }
        materialCounts = initCounts
        countsVersion += 1
        sharedModels = []
        open()
        modelNoField.forceActiveFocus()
    }

    function addSharedModelRow() {
        var arr = JSON.parse(JSON.stringify(sharedModels || []))
        arr.push({ model_no: "", customer_name: "" })
        sharedModels = arr
    }

    function removeSharedModelRow(idx) {
        var arr = JSON.parse(JSON.stringify(sharedModels || []))
        if (idx >= 0 && idx < arr.length) {
            arr.splice(idx, 1)
            sharedModels = arr
        }
    }

    function submitGenerate() {
        if (!miApi)
            return
        var modelNo = modelNoField.text.trim()
        if (!modelNo) {
            toastRequested("请先填写生产型号（厂内料号）")
            modelNoField.forceActiveFocus()
            return
        }
        var cleanedShared = []
        var rawShared = Array.isArray(sharedModels) ? sharedModels : []
        for (var s = 0; s < rawShared.length; s++) {
            var sm = String(rawShared[s].model_no || "").trim()
            var sc = String(rawShared[s].customer_name || "").trim()
            if (!sm && !sc)
                continue
            if (!sm && sc) {
                toastRequested("第 " + (s + 1) + " 行共用型号漏填了生产型号")
                return
            }
            cleanedShared.push({ model_no: sm, customer_name: sc })
        }
        var now = new Date()
        var dateStr = now.getFullYear() + "." + (now.getMonth() + 1) + "." + now.getDate()
        var payload = {
            header: {
                model_no: modelNo,
                board_type: boardTypeCombo.resolvedText() || "通用基础",
                customer_code: customerCodeField.text.trim(),
                customer_name: customerNameField.text.trim(),
                shared_models: cleanedShared,
                customer_level: levelCombo.resolvedText() || "A类客户",
                stage: stageCombo.resolvedText() || "样  品",
                batch_type: batchCombo.resolvedText() || "首批",
                author: authorField.text.trim(),
                author_date: dateStr,
                reviewer: reviewerField.text.trim()
            },
            material_counts: materialCounts
        }
        var res = JSON.parse(miApi.generateDraft(JSON.stringify(payload)))
        if (res.ok && res.data) {
            wizardSettings.lastAuthor = authorField.text.trim()
            wizardSettings.lastReviewer = reviewerField.text.trim()
            close()
            draftGenerated(res.data)
        } else {
            toastRequested(res.error || "生成 MI 草稿失败")
        }
    }

    contentItem: ColumnLayout {
        spacing: root.th.gapM

        RowLayout {
            Layout.fillWidth: true
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    text: "新建 MI 流程卡"
                    color: root.th.textPrimary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsSection
                    font.bold: true
                }
                Text {
                    text: "填好型号、选产品类型与本次用到的材料，系统自动生成流程卡（同类辅料有几张就点几次 + 号）"
                    color: root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                }
            }
            AppButton {
                th: root.th
                implicitWidth: 68
                implicitHeight: 30
                text: "关闭"
                onClicked: root.close()
            }
        }

        Flickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: wizardBody.implicitHeight + root.th.gapS
            clip: true
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            ColumnLayout {
                id: wizardBody
                width: parent.width - 10
                spacing: root.th.gapL

                /* ---- 区块 1：基本信息 ---- */
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: basicGrid.implicitHeight + root.th.gapL * 2
                    radius: root.th.radiusControl
                    color: root.th.surfaceSubtle
                    border.width: 1
                    border.color: root.th.border

                    GridLayout {
                        id: basicGrid
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                        columns: 3
                        columnSpacing: root.th.gapM
                        rowSpacing: root.th.gapM

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "生产型号 *"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                            InputField {
                                id: modelNoField
                                Layout.fillWidth: true
                                th: root.th
                                placeholderText: "如 1S0001A0"
                                onAccepted: root.submitGenerate()
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "产品板类（决定主流程框架）"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                            MiSelect {
                                id: boardTypeCombo
                                th: root.th
                                Layout.fillWidth: true
                                implicitHeight: 36
                                model: root.dictList("board_types", ["双面板", "单面板", "通用基础"])
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "客户编码（自动叠加专属规则）"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                            InputField {
                                id: customerCodeField
                                Layout.fillWidth: true
                                th: root.th
                                placeholderText: "如 206 / 028 / 213（可留空）"
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "客户名称"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                            InputField { id: customerNameField; Layout.fillWidth: true; th: root.th; placeholderText: "如 B3702 天线" }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "客户级别"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                            MiSelect {
                                id: levelCombo
                                th: root.th
                                Layout.fillWidth: true
                                implicitHeight: 36
                                model: root.dictList("customer_levels", ["A类客户", "B类客户", "C类客户"])
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: root.th.gapS
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Text { text: "生产阶段"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                MiSelect {
                                    id: stageCombo
                                    th: root.th
                                    Layout.fillWidth: true
                                    implicitHeight: 36
                                    model: root.dictList("stages", ["样  品", "量  产"])
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Text { text: "批次"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                                MiSelect {
                                    id: batchCombo
                                    th: root.th
                                    Layout.fillWidth: true
                                    implicitHeight: 36
                                    model: root.dictList("batch_types", ["首批", "返单"])
                                }
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "编制人"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                            InputField { id: authorField; Layout.fillWidth: true; th: root.th; text: ""; placeholderText: "填写编制人（自动记住上次填写）" }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: "审核人"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                            InputField { id: reviewerField; Layout.fillWidth: true; th: root.th; text: ""; placeholderText: "填写审核人（自动记住上次填写）" }
                        }
                    }
                }

                /* ---- 共用型号折叠条（多型号工艺相同时点击添加，合写在同一张流程卡） ---- */
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: sharedWizardCol.implicitHeight + root.th.gapM * 2
                    radius: root.th.radiusControl
                    color: root.th.surfaceSubtle
                    border.width: 1
                    border.color: root.th.border

                    ColumnLayout {
                        id: sharedWizardCol
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapM }
                        spacing: root.th.gapS

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: root.th.gapS
                            Text {
                                Layout.fillWidth: true
                                text: root.sharedModels.length > 0
                                      ? ("共用型号（已添加 " + root.sharedModels.length + " 个，将与主型号合写在同一张流程卡里）")
                                      : "多个型号工艺完全一样？可点击右侧把其他型号和客户名称一起加进同一份 MI"
                                color: root.sharedModels.length > 0 ? root.th.textPrimary : root.th.textSecondary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsCaption
                                font.bold: root.sharedModels.length > 0
                                elide: Text.ElideRight
                            }
                            AppButton {
                                th: root.th
                                implicitWidth: 126
                                implicitHeight: 30
                                text: "+ 添加共用型号"
                                onClicked: root.addSharedModelRow()
                            }
                        }

                        Repeater {
                            model: root.sharedModels
                            delegate: RowLayout {
                                property int rowIdx: index
                                Layout.fillWidth: true
                                spacing: root.th.gapS
                                InputField {
                                    Layout.fillWidth: true
                                    implicitHeight: 34
                                    th: root.th
                                    text: modelData.model_no || ""
                                    placeholderText: "共用生产型号（如 2S43463A0）"
                                    onTextChanged: if (root.sharedModels && root.sharedModels[rowIdx]) root.sharedModels[rowIdx].model_no = text
                                }
                                InputField {
                                    Layout.fillWidth: true
                                    implicitHeight: 34
                                    th: root.th
                                    text: modelData.customer_name || ""
                                    placeholderText: "对应客户名称（与主客户相同时可留空）"
                                    onTextChanged: if (root.sharedModels && root.sharedModels[rowIdx]) root.sharedModels[rowIdx].customer_name = text
                                }
                                AppButton {
                                    th: root.th
                                    implicitWidth: 50
                                    implicitHeight: 34
                                    text: "删"
                                    onClicked: root.removeSharedModelRow(rowIdx)
                                }
                            }
                        }
                    }
                }

                /* ---- 区块 2：物料预选与同类型多辅料步进器 ---- */
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: root.th.gapS

                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: "本次产品涉及的物料与份数"
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsBody
                            font.bold: true
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "（可复数辅料点 + 可添加多份，如电磁膜×2 自动生成电磁膜1/电磁膜2及两张独立辅料卡）"
                            color: root.th.textTertiary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsCaption
                            elide: Text.ElideRight
                        }
                    }

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 3
                        columnSpacing: root.th.gapS
                        rowSpacing: root.th.gapS

                        Repeater {
                            model: root.materialTypes()
                            delegate: Rectangle {
                                id: matCard
                                property int localCount: 0
                                property bool active: localCount > 0
                                property int resetToken: root.countsVersion

                                function syncFromRoot() {
                                    localCount = root.getCount(modelData.key)
                                }

                                function stepTo(nextVal) {
                                    var clamped = Math.max(0, Math.min(modelData.allow_multiple ? 10 : 1, nextVal))
                                    if (clamped === localCount)
                                        return
                                    localCount = clamped
                                    if (!root.materialCounts)
                                        root.materialCounts = ({})
                                    root.materialCounts[modelData.key] = clamped
                                }

                                onResetTokenChanged: syncFromRoot()
                                Component.onCompleted: syncFromRoot()

                                Layout.fillWidth: true
                                implicitHeight: 62
                                radius: root.th.radiusControl
                                color: active ? root.th.brandSoft : root.th.surface
                                border.width: active ? 1.5 : 1
                                border.color: active ? root.th.brand : root.th.border

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: root.th.gapM
                                    anchors.rightMargin: root.th.gapS
                                    spacing: root.th.gapS

                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 2
                                        Text {
                                            Layout.fillWidth: true
                                            text: modelData.name
                                            color: root.th.textPrimary
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsBodySmall
                                            font.bold: matCard.active
                                            elide: Text.ElideRight
                                        }
                                        RowLayout {
                                            spacing: 4
                                            Text {
                                                text: modelData.has_lot_card ? "自动出辅料卡" : "仅写入BOM"
                                                color: modelData.has_lot_card ? root.th.infoFg : root.th.textTertiary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsMicro
                                            }
                                            Text {
                                                visible: !!modelData.allow_multiple
                                                text: "· 可多份"
                                                color: root.th.okFg
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsMicro
                                            }
                                        }
                                    }

                                    /* 单选型：零延迟即时切换开关 */
                                    Rectangle {
                                        visible: !modelData.allow_multiple
                                        implicitWidth: 56
                                        implicitHeight: 30
                                        radius: root.th.radiusControl
                                        color: matCard.active
                                               ? (singleBtnArea.pressed ? root.th.brand : root.th.brandStrong)
                                               : (singleBtnArea.pressed ? root.th.brandSoft : (singleBtnArea.containsMouse ? root.th.surfaceHover : root.th.surface))
                                        border.width: matCard.active ? 0 : 1
                                        border.color: singleBtnArea.containsMouse ? root.th.brand : root.th.borderStrong
                                        Text {
                                            anchors.centerIn: parent
                                            text: matCard.active ? "已选" : "选择"
                                            color: matCard.active ? root.th.surface : root.th.textPrimary
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsCaption
                                            font.bold: matCard.active
                                        }
                                        MouseArea {
                                            id: singleBtnArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            preventStealing: true
                                            cursorShape: Qt.PointingHandCursor
                                            onPressed: matCard.stepTo(matCard.active ? 0 : 1)
                                        }
                                    }

                                    /* 复数型：按下即响应的 - 0 + 步进器（不吞连点、不重绘其他卡片） */
                                    RowLayout {
                                        visible: !!modelData.allow_multiple
                                        spacing: 4

                                        Rectangle {
                                            property bool canDec: matCard.localCount > 0
                                            implicitWidth: 28
                                            implicitHeight: 28
                                            radius: 8
                                            color: !canDec ? root.th.surfaceSubtle
                                                 : (decArea.pressed ? root.th.brandSoft : (decArea.containsMouse ? root.th.surfaceHover : root.th.surface))
                                            border.width: 1
                                            border.color: !canDec ? root.th.border
                                                        : (decArea.containsMouse ? root.th.brand : root.th.borderStrong)
                                            Text {
                                                anchors.centerIn: parent
                                                text: "-"
                                                color: parent.canDec ? root.th.textPrimary : root.th.textTertiary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsBody
                                                font.bold: true
                                            }
                                            MouseArea {
                                                id: decArea
                                                anchors.fill: parent
                                                enabled: parent.canDec
                                                hoverEnabled: true
                                                preventStealing: true
                                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                                onPressed: matCard.stepTo(matCard.localCount - 1)
                                            }
                                        }

                                        Text {
                                            Layout.preferredWidth: 22
                                            horizontalAlignment: Text.AlignHCenter
                                            text: String(matCard.localCount)
                                            color: matCard.active ? root.th.brand : root.th.textSecondary
                                            font.family: root.th.fontFamily
                                            font.pixelSize: root.th.fsBody
                                            font.bold: true
                                        }

                                        Rectangle {
                                            property bool canInc: matCard.localCount < 10
                                            implicitWidth: 28
                                            implicitHeight: 28
                                            radius: 8
                                            color: !canInc ? root.th.surfaceSubtle
                                                 : (incArea.pressed ? root.th.brandSoft : (incArea.containsMouse ? root.th.surfaceHover : root.th.surface))
                                            border.width: 1
                                            border.color: !canInc ? root.th.border
                                                        : (incArea.containsMouse ? root.th.brand : root.th.borderStrong)
                                            Text {
                                                anchors.centerIn: parent
                                                text: "+"
                                                color: parent.canInc ? root.th.textPrimary : root.th.textTertiary
                                                font.family: root.th.fontFamily
                                                font.pixelSize: root.th.fsBody
                                                font.bold: true
                                            }
                                            MouseArea {
                                                id: incArea
                                                anchors.fill: parent
                                                enabled: parent.canInc
                                                hoverEnabled: true
                                                preventStealing: true
                                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                                onPressed: matCard.stepTo(matCard.localCount + 1)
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

        /* ---- 底部动作 ---- */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS
            Text {
                Layout.fillWidth: true
                text: "提示：若库中无对应板类框架，系统将自动加载「通用基础框架」作为起点"
                color: root.th.textTertiary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsCaption
            }
            AppButton { th: root.th; text: "取消"; onClicked: root.close() }
            AppButton {
                th: root.th
                primary: true
                text: "生成 MI 草稿"
                onClicked: root.submitGenerate()
            }
        }
    }
}
