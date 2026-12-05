import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"
import "MiShared.js" as MiShared

/* 页签四：变更履历（同步写入变更履历表及 MI 表右侧）与设计与开发异常反馈单 */
Flickable {
    id: root
    property QtObject th
    property string modelNo: ""
    property var revisions: []
    property var feedback: ({})

    signal revisionsChangedRequested(var nextRevisions)
    signal feedbackChangedRequested(var nextFeedback)

    contentWidth: width
    contentHeight: bodyCol.implicitHeight + root.th.gapL
    clip: true
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    function deepClone(obj) {
        return MiShared.deepClone(obj)
    }

    function updateRev(idx, field, val) {
        var next = deepClone(revisions || [])
        if (idx < 0 || idx >= next.length) return
        next[idx][field] = val
        revisionsChangedRequested(next)
    }

    function addRev() {
        var next = deepClone(revisions || [])
        var ver = "A" + next.length
        next.push({ version: ver, content: "", designer: "", remark: "" })
        revisionsChangedRequested(next)
    }

    function removeRev(idx) {
        var next = deepClone(revisions || [])
        if (idx < 0 || idx >= next.length) return
        next.splice(idx, 1)
        revisionsChangedRequested(next)
    }

    function updateFeedbackField(field, val) {
        var next = deepClone(feedback || {})
        next[field] = val
        feedbackChangedRequested(next)
    }

    function updateFeedbackItem(idx, field, val) {
        var next = deepClone(feedback || {})
        if (!Array.isArray(next.items) || idx < 0 || idx >= next.items.length) return
        next.items[idx][field] = val
        feedbackChangedRequested(next)
    }

    ColumnLayout {
        id: bodyCol
        width: parent.width - 10
        spacing: root.th.gapL

        /* ---- 区块一：变更履历表 ---- */
        Card {
            th: root.th
            Layout.fillWidth: true
            implicitHeight: revCol.implicitHeight + root.th.gapL * 2

            ColumnLayout {
                id: revCol
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                spacing: root.th.gapM

                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            text: "变更履历表（厂内料号：" + (root.modelNo || "-") + "）"
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsSection
                            font.bold: true
                        }
                        Text {
                            text: "此表记录将同步写入 Excel「变更履历表」与「MI」主表右侧变更履历区；修改最后一行版本号会自动同步单据版本"
                            color: root.th.textTertiary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsCaption
                        }
                    }
                    AppButton {
                        th: root.th
                        primary: true
                        implicitWidth: 112
                        implicitHeight: 32
                        text: "+ 新增履历行"
                        onClicked: root.addRev()
                    }
                }

                Repeater {
                    model: root.revisions || []
                    delegate: RowLayout {
                        property int rIdx: index
                        Layout.fillWidth: true
                        spacing: root.th.gapS
                        InputField {
                            Layout.preferredWidth: 88; implicitHeight: 34; th: root.th
                            text: modelData.version || ""; placeholderText: "版本"
                            onEditingFinished: if (text !== (modelData.version || "")) root.updateRev(rIdx, "version", text)
                        }
                        InputField {
                            Layout.fillWidth: true; implicitHeight: 34; th: root.th
                            text: modelData.content || ""; placeholderText: "变更内容"
                            onEditingFinished: if (text !== (modelData.content || "")) root.updateRev(rIdx, "content", text)
                        }
                        InputField {
                            Layout.preferredWidth: 120; implicitHeight: 34; th: root.th
                            text: modelData.designer || ""; placeholderText: "设计"
                            onEditingFinished: if (text !== (modelData.designer || "")) root.updateRev(rIdx, "designer", text)
                        }
                        InputField {
                            Layout.preferredWidth: 150; implicitHeight: 34; th: root.th
                            text: modelData.remark || ""; placeholderText: "备注"
                            onEditingFinished: if (text !== (modelData.remark || "")) root.updateRev(rIdx, "remark", text)
                        }
                        AppButton {
                            th: root.th; implicitWidth: 50; implicitHeight: 32; text: "删除"
                            onClicked: root.removeRev(rIdx)
                        }
                    }
                }
            }
        }

        /* ---- 区块二：异常反馈单 ---- */
        Card {
            th: root.th
            Layout.fillWidth: true
            implicitHeight: fbCol.implicitHeight + root.th.gapL * 2

            ColumnLayout {
                id: fbCol
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gapL }
                spacing: root.th.gapM

                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            text: "设计与开发异常确认及改进记录表（异常反馈单）"
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsSection
                            font.bold: true
                        }
                        Text {
                            text: "默认可留空导出供车间手写；如需预填异常描述与改善对策可在此填写"
                            color: root.th.textTertiary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsCaption
                        }
                    }
                    RowLayout {
                        spacing: 6
                        Text { text: "日期"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField {
                            Layout.preferredWidth: 140; implicitHeight: 34; th: root.th
                            text: (root.feedback && root.feedback.date) ? root.feedback.date : ""
                            placeholderText: "如 2026.12.04"
                            onEditingFinished: root.updateFeedbackField("date", text)
                        }
                    }
                }

                Repeater {
                    model: (root.feedback && Array.isArray(root.feedback.items)) ? root.feedback.items : []
                    delegate: RowLayout {
                        property int fIdx: index
                        Layout.fillWidth: true
                        spacing: root.th.gapS
                        Rectangle {
                            Layout.preferredWidth: 110
                            Layout.preferredHeight: 34
                            radius: 6
                            color: root.th.surfaceSubtle
                            border.width: 1
                            border.color: root.th.border
                            Text {
                                anchors.centerIn: parent
                                text: modelData.process || ""
                                color: root.th.textPrimary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsBodySmall
                            }
                        }
                        InputField {
                            Layout.fillWidth: true; implicitHeight: 34; th: root.th
                            text: modelData.description || ""; placeholderText: "异常描述（可留空）"
                            onEditingFinished: if (text !== (modelData.description || "")) root.updateFeedbackItem(fIdx, "description", text)
                        }
                        InputField {
                            Layout.preferredWidth: 130; implicitHeight: 34; th: root.th
                            text: modelData.signature || ""; placeholderText: "签名"
                            onEditingFinished: if (text !== (modelData.signature || "")) root.updateFeedbackItem(fIdx, "signature", text)
                        }
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: root.th.gapM
                    rowSpacing: root.th.gapS

                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        Text { text: "2. 样品组分析对策"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField {
                            Layout.fillWidth: true; th: root.th
                            text: root.feedback ? (root.feedback.sample_countermeasure || "") : ""
                            onEditingFinished: root.updateFeedbackField("sample_countermeasure", text)
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        Text { text: "3. 工艺组分析对策"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField {
                            Layout.fillWidth: true; th: root.th
                            text: root.feedback ? (root.feedback.process_countermeasure || "") : ""
                            onEditingFinished: root.updateFeedbackField("process_countermeasure", text)
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        Text { text: "4. 设计工程师回复改善对策"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField {
                            Layout.fillWidth: true; th: root.th
                            text: root.feedback ? (root.feedback.design_countermeasure || "") : ""
                            onEditingFinished: root.updateFeedbackField("design_countermeasure", text)
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        Text { text: "5. 结论"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField {
                            Layout.fillWidth: true; th: root.th
                            text: root.feedback ? (root.feedback.conclusion || "") : ""
                            onEditingFinished: root.updateFeedbackField("conclusion", text)
                        }
                    }
                }
            }
        }
    }
}
