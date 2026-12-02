import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"

Flickable {
    id: root
    property QtObject th
    property var api
    signal openFullscreen(string source)
    signal requestExportConfirm()

    contentWidth: width
    contentHeight: nestingColumn.implicitHeight + th.gap2Xl * 2
    clip: true

    function inputsValid() {
        var x = parseFloat(nestingX.text)
        var y = parseFloat(nestingY.text)
        var margin = parseFloat(nestingMargin.text)
        if (!isFinite(x) || !isFinite(y) || !isFinite(margin) || x < 0 || y < 0 || margin < 0)
            return false
        if (nestingHeight.checked) {
            var height = parseFloat(nestingHeightValue.text)
            return isFinite(height) && height > 0
        }
        if (nestingQuantity.checked) {
            var quantity = parseInt(nestingQuantityValue.text)
            return isFinite(quantity) && quantity > 0 && String(quantity) === nestingQuantityValue.text.trim()
        }
        return true
    }

    ColumnLayout {
        id: nestingColumn
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.th.gap2Xl }
        spacing: root.th.gapL

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: "自动拼版"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsPageTitle
                font.bold: true
            }
            AppButton {
                th: root.th
                text: "执行拼版"
                primary: true
                enabled: !!root.api && !root.api.scanning && root.api.nestingSource !== "" && root.inputsValid()
                onClicked: root.api.runNesting(
                    parseFloat(nestingX.text),
                    parseFloat(nestingY.text),
                    parseFloat(nestingMargin.text),
                    nestingMirror.checked,
                    nestingHeight.checked,
                    parseFloat(nestingHeightValue.text),
                    nestingQuantity.checked,
                    parseInt(nestingQuantityValue.text)
                )
            }
        }

        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.preferredHeight: 300
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.th.gapL
                spacing: root.th.gapM
                Text { text: "拼版参数"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "图形文件"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                    InputField { id: nestingSource; Layout.fillWidth: true; th: root.th; text: root.api ? root.api.nestingSource : ""; readOnly: true }
                    AppButton { th: root.th; text: "选择 DXF"; onClicked: if (root.api) root.api.chooseNestingFile() }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.th.gapM
                    ColumnLayout {
                        Layout.preferredWidth: 120
                        Text { text: "X 间距 mm"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField { id: nestingX; Layout.fillWidth: true; th: root.th; text: "2" }
                    }
                    ColumnLayout {
                        Layout.preferredWidth: 120
                        Text { text: "Y 间距 mm"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField { id: nestingY; Layout.fillWidth: true; th: root.th; text: "2" }
                    }
                    ColumnLayout {
                        Layout.preferredWidth: 120
                        Text { text: "四边余量 mm"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                        InputField { id: nestingMargin; Layout.fillWidth: true; th: root.th; text: "10" }
                    }
                    ToggleField { id: nestingMirror; Layout.preferredWidth: 120; th: root.th; valueText: checked ? "已镜像" : "未镜像" }
                }
                RowLayout {
                    Layout.fillWidth: true
                    ToggleField { id: nestingHeight; Layout.preferredWidth: 150; th: root.th; valueText: checked ? "指定高度" : "默认高度"; enabled: !nestingQuantity.checked; onToggled: if (checked) nestingQuantity.checked = false }
                    InputField { id: nestingHeightValue; Layout.preferredWidth: 120; th: root.th; text: "100"; visible: nestingHeight.checked; enabled: nestingHeight.checked }
                    ToggleField { id: nestingQuantity; Layout.preferredWidth: 150; th: root.th; valueText: checked ? "指定数量" : "默认数量"; enabled: !nestingHeight.checked; onToggled: if (checked) nestingHeight.checked = false }
                    InputField { id: nestingQuantityValue; Layout.preferredWidth: 120; th: root.th; text: "10"; visible: nestingQuantity.checked; enabled: nestingQuantity.checked }
                    Item { Layout.fillWidth: true }
                }
                Text {
                    text: root.api && root.api.nestingSource
                        ? "单件尺寸 %1 × %2 mm".arg(Number(root.api.nestingUnitWidth).toFixed(2)).arg(Number(root.api.nestingUnitHeight).toFixed(2))
                        : "请选择未拼版的单件 DXF"
                    color: root.th.textSecondary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsBodySmall
                }
                Text {
                    Layout.fillWidth: true
                    text: !root.inputsValid() ? "请填写有效参数：间距和余量不能为负，数量必须为正整数，高度必须大于 0。" : ""
                    color: root.th.badFg
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                    wrapMode: Text.WordWrap
                    visible: text !== ""
                }
            }
        }

        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.preferredHeight: 360
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: root.th.gapL
                spacing: root.th.gapM
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: (root.api && root.api.nestingResultText) ? root.api.nestingResultText : "执行后显示框尺寸和数量"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsSection
                        font.bold: true
                        wrapMode: Text.WordWrap
                    }
                    AppButton {
                        th: root.th
                        text: "导出覆盖原文件"
                        enabled: !!root.api && root.api.nestingReady
                        onClicked: root.requestExportConfirm()
                    }
                }
                Rectangle {
                    id: nestingPreviewCanvas
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: root.th.brandStrong
                    radius: root.th.radiusControl
                    clip: true
                    Image {
                        id: nestingPreviewImage
                        anchors.fill: parent
                        anchors.margins: root.th.gapS
                        property bool fallbackActive: false
                        source: root.api ? (fallbackActive ? root.api.nestingPreviewPng : root.api.nestingPreview) : ""
                        sourceSize.width: Math.max(1, Math.ceil(width * 6))
                        fillMode: Image.PreserveAspectFit
                        smooth: false
                        mipmap: false
                        visible: !!root.api && root.api.nestingPreview !== ""
                        asynchronous: true
                        onStatusChanged: {
                            if (status === Image.Error && !fallbackActive && root.api && root.api.nestingPreviewPng !== "")
                                fallbackActive = true
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        text: (root.api && root.api.nestingReady) ? "预览生成失败" : "尚无拼版结果"
                        color: root.th.surfaceSubtle
                        visible: !root.api || root.api.nestingPreview === "" ||
                                 (nestingPreviewImage.fallbackActive && nestingPreviewImage.status === Image.Error)
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                    }
                    MouseArea {
                        anchors.fill: parent
                        enabled: nestingPreviewImage.status === Image.Ready
                        onClicked: root.openFullscreen(nestingPreviewImage.source)
                    }
                    Connections {
                        target: root.api
                        function onNestingChanged() { nestingPreviewImage.fallbackActive = false }
                    }
                }
            }
        }
    }
}
