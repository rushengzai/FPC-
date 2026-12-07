import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiShared.js" as MiShared

/* MI 四页签编辑工作台容器：统一协调顶栏状态与四个对称子页签（MiBomTab / MiProcessTab / MiAuxTab / MiHistoryFeedbackTab）。
   双轨更新契约（C6）：高频输入经 docMutatedInPlace 仅标记脏状态，避免整页重绘失焦；结构性变更经 docModified 更新整份单据。 */
Item {
    id: root
    property QtObject th
    property var miApi
    property real hostWidth: 1360
    property real hostHeight: 860
    property bool darkMode: false
    property var libraryData: ({})
    property var libraryCache: ({})
    property var templateSchema: null
    property var doc: null
    property bool dirty: false
    readonly property bool isGenericEdition: !!(miApi && miApi.isGenericEdition)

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

    Item { id: editorFocusSink }

    function allModelNumbers() {
        return MiShared.allModelNumbers(doc ? doc.header : null)
    }

    function inlineModels() {
        return MiShared.formatInlineModels(doc ? doc.header : null)
    }

    function inlineCustomers() {
        return MiShared.formatInlineCustomers(doc ? doc.header : null)
    }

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
                        label: (root.doc && root.doc.header && root.doc.header.board_type) ? root.doc.header.board_type : (root.isGenericEdition ? "默认流程" : "通用基础")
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
                model: root.isGenericEdition
                       ? [
                           { idx: 0, label: "1. 表头与 BOM (" + ((root.doc && root.doc.bom_items) ? root.doc.bom_items.length : 0) + ")" },
                           { idx: 1, label: "2. 工艺流程 (" + (root.stepCountVersion >= 0 && root.doc && root.doc.process_steps ? root.doc.process_steps.length : 0) + " 序)" }
                         ]
                       : [
                           { idx: 0, label: "1. 表头与 BOM (" + ((root.doc && root.doc.bom_items) ? root.doc.bom_items.length : 0) + ")" },
                           { idx: 1, label: "2. 主件流程 (" + (root.stepCountVersion >= 0 && root.doc && root.doc.process_steps ? root.doc.process_steps.length : 0) + " 序)" },
                           { idx: 2, label: "3. 辅料 LOT 卡 (" + ((root.doc && root.doc.aux_cards) ? root.doc.aux_cards.length : 0) + " 张)" },
                           { idx: 3, label: "4. 变更履历与异常反馈单" }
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

        /* ================= 4 页签内容 ================= */
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.isGenericEdition ? Math.min(1, root.activeTab) : root.activeTab

            MiBomTab {
                Layout.fillWidth: true
                Layout.fillHeight: true
                th: root.th
                miApi: root.miApi
                hostWidth: root.hostWidth
                libraryData: root.libraryData
                libraryCache: root.libraryCache
                templateSchema: root.templateSchema
                doc: root.doc
                onDocModified: root.docModified(updatedDoc)
                onDocMutatedInPlace: root.docMutatedInPlace()
                onToastRequested: root.toastRequested(message)
            }

            MiProcessTab {
                Layout.fillWidth: true
                Layout.fillHeight: true
                th: root.th
                miApi: root.miApi
                hostWidth: root.hostWidth
                hostHeight: root.hostHeight
                libraryData: root.libraryData
                libraryCache: root.libraryCache
                templateSchema: root.templateSchema
                modelNo: root.inlineModels()
                steps: (root.doc && Array.isArray(root.doc.process_steps)) ? root.doc.process_steps : []
                onStepsChangedRequested: {
                    if (!root.doc) return
                    var next = MiShared.deepClone(root.doc)
                    next.process_steps = nextSteps
                    root.docModified(next)
                }
                onStepsMutatedInPlace: {
                    root.stepCountVersion += 1
                    root.docMutatedInPlace()
                }
                onToastRequested: root.toastRequested(message)
            }

            MiAuxTab {
                Layout.fillWidth: true
                Layout.fillHeight: true
                th: root.th
                libraryData: root.libraryData
                modelNo: root.inlineModels()
                header: root.doc ? root.doc.header : ({})
                bomItems: (root.doc && Array.isArray(root.doc.bom_items)) ? root.doc.bom_items : []
                auxCards: (root.doc && Array.isArray(root.doc.aux_cards)) ? root.doc.aux_cards : []
                onAuxCardsChangedRequested: {
                    if (!root.doc) return
                    var next = MiShared.deepClone(root.doc)
                    next.aux_cards = nextCards
                    root.docModified(next)
                }
            }

            MiHistoryFeedbackTab {
                Layout.fillWidth: true
                Layout.fillHeight: true
                th: root.th
                modelNo: root.inlineModels()
                revisions: (root.doc && Array.isArray(root.doc.revisions)) ? root.doc.revisions : []
                feedback: (root.doc && root.doc.feedback) ? root.doc.feedback : ({})
                onRevisionsChangedRequested: {
                    if (!root.doc) return
                    var next = MiShared.deepClone(root.doc)
                    next.revisions = nextRevisions
                    if (nextRevisions.length > 0 && nextRevisions[nextRevisions.length - 1].version)
                        next.version = nextRevisions[nextRevisions.length - 1].version
                    root.docModified(next)
                }
                onFeedbackChangedRequested: {
                    if (!root.doc) return
                    var next = MiShared.deepClone(root.doc)
                    next.feedback = nextFeedback
                    root.docModified(next)
                }
            }
        }
    }
}
