import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import FPCInspect 1.0
import "../components"

Flickable {
    id: root
    property QtObject th
    property var api
    property bool darkMode: false
    property bool darkBackground: true
    signal toggleDarkMode(bool nextDark, var originItem)
    signal toggleBackground()
    signal openFullscreen(string source)
    signal openVectorFullscreen(string sceneKey, int revision)
    signal requestExportConfirm()

    contentWidth: width
    contentHeight: nestingColumn.implicitHeight + th.gap2Xl * 2
    clip: true

    // 拼版约束模式：auto（自动排布）| height（指定高度）| quantity（指定数量）
    property string sizingMode: "auto"

    function inputsValid() {
        var x = parseFloat(nestingX.text)
        var y = parseFloat(nestingY.text)
        var margin = parseFloat(nestingMargin.text)
        if (!isFinite(x) || !isFinite(y) || !isFinite(margin) || x < 0 || y < 0 || margin < 0)
            return false
        if (sizingMode === "height") {
            var height = parseFloat(nestingHeightValue.text)
            return isFinite(height) && height > 0
        }
        if (sizingMode === "quantity") {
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
            ThemeSwitch {
                id: nestingThemeSwitch
                th: root.th
                checked: root.darkMode
                onToggled: root.toggleDarkMode(checked, nestingThemeSwitch)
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
                    root.sizingMode === "height",
                    parseFloat(nestingHeightValue.text),
                    root.sizingMode === "quantity",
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
                    spacing: root.th.gapM

                    // 三态互斥分段选择器：自动排布 / 指定高度 / 指定数量
                    Rectangle {
                        Layout.preferredHeight: 36
                        Layout.preferredWidth: sizingSegmentRow.implicitWidth + 8
                        radius: root.th.radiusControl
                        color: root.th.surfaceSubtle
                        border.width: 1
                        border.color: root.th.border

                        RowLayout {
                            id: sizingSegmentRow
                            anchors.centerIn: parent
                            spacing: root.th.gapXs

                            Repeater {
                                model: [
                                    { key: "auto", label: "默认拼满" },
                                    { key: "height", label: "指定高度" },
                                    { key: "quantity", label: "指定数量" }
                                ]
                                delegate: Rectangle {
                                    readonly property bool selected: root.sizingMode === modelData.key
                                    implicitWidth: segLabel.implicitWidth + 20
                                    implicitHeight: 28
                                    radius: root.th.radiusControl - 2
                                    color: selected ? root.th.brandSoft : (segMouse.containsMouse ? root.th.surfaceHover : "transparent")
                                    border.width: selected ? 1 : 0
                                    border.color: root.th.brandLine

                                    Text {
                                        id: segLabel
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: selected ? root.th.brandStrong : root.th.textSecondary
                                        font.family: root.th.fontFamily
                                        font.pixelSize: root.th.fsBodySmall
                                        font.bold: selected
                                    }

                                    MouseArea {
                                        id: segMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.sizingMode = modelData.key
                                    }
                                }
                            }
                        }
                    }

                    RowLayout {
                        visible: root.sizingMode === "height"
                        spacing: root.th.gapS
                        InputField { id: nestingHeightValue; Layout.preferredWidth: 112; th: root.th; text: "100"; enabled: root.sizingMode === "height" }
                        Text { text: "mm"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    }
                    RowLayout {
                        visible: root.sizingMode === "quantity"
                        spacing: root.th.gapS
                        InputField { id: nestingQuantityValue; Layout.preferredWidth: 112; th: root.th; text: "10"; enabled: root.sizingMode === "quantity" }
                        Text { text: "个"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    }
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
            Layout.preferredHeight: Math.max(400, root.height - 400)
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
                    color: root.darkBackground ? root.th.previewCanvasDark : root.th.previewCanvasLight
                    border.width: 1
                    border.color: root.th.border
                    radius: root.th.radiusControl
                    clip: true

                    DxfCanvas {
                        id: nestingCanvas
                        anchors.fill: parent
                        anchors.margins: 1
                        bridge: root.api
                        sceneKey: "nesting"
                        revision: root.api ? root.api.nestingSceneRevision : 0
                        darkBackground: root.darkBackground
                        visible: hasScene
                    }

                    Text {
                        anchors.centerIn: parent
                        text: (root.api && root.api.nestingReady) ? "预览未就绪" : "尚无拼版结果"
                        color: root.darkBackground ? root.th.previewTextDark : root.th.textSecondary
                        visible: !nestingCanvas.hasScene
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                    }

                    MouseArea {
                        id: nestingCanvasInteraction
                        anchors.fill: parent
                        enabled: nestingCanvas.hasScene
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton
                        property bool panning: false
                        property real lastX: 0
                        property real lastY: 0
                        cursorShape: panning ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        onPressed: {
                            panning = true
                            lastX = mouse.x
                            lastY = mouse.y
                        }
                        onPositionChanged: {
                            if (!panning)
                                return
                            nestingCanvas.panBy(mouse.x - lastX, mouse.y - lastY)
                            lastX = mouse.x
                            lastY = mouse.y
                        }
                        onReleased: panning = false
                        onCanceled: panning = false
                        onDoubleClicked: nestingCanvas.resetView()
                        onWheel: {
                            wheel.accepted = true
                            var factor = wheel.angleDelta.y > 0 ? 1.2 : (1.0 / 1.2)
                            nestingCanvas.zoomBy(factor, wheel.x, wheel.y)
                        }
                    }

                    Rectangle {
                        id: nestingToolbar
                        visible: nestingCanvas.hasScene
                        z: 2
                        anchors { top: parent.top; right: parent.right; margins: root.th.gapS }
                        height: 32
                        width: toolbarRow.implicitWidth + root.th.gapM
                        radius: root.th.radiusControl
                        color: root.th.glassBg
                        border.width: 1
                        border.color: root.th.glassBorder

                        RowLayout {
                            id: toolbarRow
                            anchors.centerIn: parent
                            spacing: root.th.gapXs

                            Text {
                                text: Math.round(nestingCanvas.zoom * 100) + "%"
                                color: root.th.glassText
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsCaption
                                font.bold: true
                                Layout.leftMargin: root.th.gapXs
                                Layout.rightMargin: root.th.gapXs
                            }

                            Repeater {
                                model: [
                                    { label: "−", action: "out" },
                                    { label: "+", action: "in" },
                                    { label: "复位", action: "reset" },
                                    { label: root.darkBackground ? "浅底" : "深底", action: "bg" },
                                    { label: "全屏", action: "full" }
                                ]
                                delegate: Rectangle {
                                    implicitWidth: Math.max(24, actionText.implicitWidth + root.th.gapS)
                                    implicitHeight: 24
                                    radius: root.th.radiusMenu
                                    color: actionArea.containsMouse ? root.th.glassHighlight : "transparent"
                                    Text {
                                        id: actionText
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: root.th.glassText
                                        font.family: root.th.fontFamily
                                        font.pixelSize: root.th.fsCaption
                                    }
                                    MouseArea {
                                        id: actionArea
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            if (modelData.action === "out")
                                                nestingCanvas.zoomAtCenter(1.0 / 1.25)
                                            else if (modelData.action === "in")
                                                nestingCanvas.zoomAtCenter(1.25)
                                            else if (modelData.action === "reset")
                                                nestingCanvas.resetView()
                                            else if (modelData.action === "bg")
                                                root.toggleBackground()
                                            else if (modelData.action === "full" && root.api)
                                                root.openVectorFullscreen("nesting", root.api.nestingSceneRevision)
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
