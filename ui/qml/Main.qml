import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import "components"

/* 第一版交互样板。只使用 bridge、fileModel 和 checkModel 三个后端入口。 */
ApplicationWindow {
    id: win
    width: 1360
    height: 860
    minimumWidth: 1120
    minimumHeight: 720
    visible: true
    title: "鑫盈通达 FPC 工程自检工具"
    color: th.bg

    Theme { id: th }
    property QtObject theme: th
    property var api: null
    property var fileData: null
    property var checkData: null
    property int activePage: 0

    Component.onCompleted: {
        api = bridge
        fileData = fileModel
        checkData = checkModel
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            id: sidebar
            Layout.preferredWidth: 192
            Layout.fillHeight: true
            color: th.bg

            ColumnLayout {
                anchors { left: parent.left; right: parent.right; top: parent.top; bottom: parent.bottom }
                anchors.margins: th.gapL
                spacing: th.gapXl

                RowLayout {
                    Layout.fillWidth: true
                    spacing: th.gapS
                    Rectangle {
                        Layout.preferredWidth: 32
                        Layout.preferredHeight: 32
                        radius: th.radiusControl
                        color: th.brand
                        Text {
                            anchors.centerIn: parent
                            text: "XY"
                            color: th.surface
                            font.family: th.fontFamily
                            font.pixelSize: th.fsLogo
                            font.bold: true
                        }
                    }
                    Column {
                        Layout.fillWidth: true
                        spacing: 1
                        Text {
                            text: "FPC 工程自检"
                            color: th.textPrimary
                            font.family: th.fontFamily
                            font.pixelSize: th.fsBody
                            font.bold: true
                        }
                        Text {
                            text: "鑫盈通达"
                            color: th.textTertiary
                            font.family: th.fontFamily
                            font.pixelSize: th.fsCaption
                        }
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: th.gapS
                    NavButton {
                        th: win.theme
                        text: "文件复核"
                        iconText: "▦"
                        active: win.activePage === 0
                        onClicked: win.activePage = 0
                    }
                    NavButton {
                        th: win.theme
                        text: "查验概览"
                        iconText: "◒"
                        active: win.activePage === 1
                        onClicked: win.activePage = 1
                    }
                }

                Item { Layout.fillHeight: true }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: th.border
                }
                Text {
                    Layout.fillWidth: true
                    text: api.scanning ? "扫描中" : "手动扫描"
                    color: th.textTertiary
                    font.family: th.fontFamily
                    font.pixelSize: th.fsCaption
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: th.surface

            StackLayout {
                anchors.fill: parent
                currentIndex: win.activePage

                // 文件复核
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 0

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 76
                        Layout.leftMargin: th.gap2Xl
                        Layout.rightMargin: th.gap2Xl
                        spacing: th.gapL

                        Column {
                            Layout.fillWidth: true
                            spacing: th.gapXs
                            Text {
                                text: "文件复核"
                                color: th.textPrimary
                                font.family: th.fontFamily
                                font.pixelSize: th.fsPageTitle
                                font.bold: true
                            }
                            Text {
                                text: "逐料号查看扫描结果和判定依据"
                                color: th.textSecondary
                                font.family: th.fontFamily
                                font.pixelSize: th.fsBodySmall
                            }
                        }
                        AppButton {
                            th: win.theme
                            text: "打开目录"
                            enabled: api.scanDir !== ""
                            onClicked: api.openScanDir()
                        }
                        AppButton {
                            th: win.theme
                            primary: true
                            text: api.scanButtonText
                            enabled: !api.scanning
                            onClicked: api.startScan()
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 1
                        color: th.border
                    }

                    Card {
                        id: filterCard
                        th: win.theme
                        Layout.fillWidth: true
                        Layout.preferredHeight: 92
                        Layout.leftMargin: th.gap2Xl
                        Layout.rightMargin: th.gap2Xl
                        Layout.topMargin: th.gapL
                        Layout.bottomMargin: th.gapL

                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: th.gapL
                            spacing: th.gapM

                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: th.gapXs
                                Text { text: "扫描目录"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: th.gapS
                                    InputField {
                                        id: scanPathField
                                        Layout.fillWidth: true
                                        th: win.theme
                                        placeholderText: "输入或选择扫描目录"
                                        text: api.scanDir
                                        onTextChanged: if (activeFocus && text !== api.scanDir) api.scanDir = text
                                        Connections {
                                            target: api
                                            function onScanDirChanged() {
                                                if (!scanPathField.activeFocus) scanPathField.text = api.scanDir
                                            }
                                        }
                                    }
                                    AppButton {
                                        th: win.theme
                                        text: "浏览"
                                        onClicked: api.browseScanDir()
                                    }
                                }
                            }
                            ColumnLayout {
                                Layout.preferredWidth: 122
                                spacing: th.gapXs
                                Text { text: "出货方式"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                Select {
                                    Layout.fillWidth: true
                                    th: win.theme
                                    fieldWidth: 122
                                    model: ["连片出货", "单 PCS 出货"]
                                    currentIndex: api.shippingMode === "single" ? 1 : 0
                                    onActivated: api.shippingMode = currentIndex === 1 ? "single" : "panel"
                                }
                            }
                            ColumnLayout {
                                Layout.preferredWidth: 98
                                spacing: th.gapXs
                                Text { text: "订单板宽"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                Select {
                                    Layout.fillWidth: true
                                    th: win.theme
                                    fieldWidth: 98
                                    model: ["250 mm", "260 mm"]
                                    currentIndex: api.boardWidth > 255 ? 1 : 0
                                    onActivated: api.boardWidth = currentIndex === 1 ? 260 : 250
                                }
                            }
                            ColumnLayout {
                                Layout.preferredWidth: 106
                                spacing: th.gapXs
                                Text { text: "时间范围"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                Select {
                                    Layout.fillWidth: true
                                    th: win.theme
                                    fieldWidth: 106
                                    model: ["全部文件", "近 7 天", "近 30 天"]
                                    currentIndex: api.timeRange === 7 ? 1 : (api.timeRange === 30 ? 2 : 0)
                                    onActivated: api.timeRange = currentIndex === 1 ? 7 : (currentIndex === 2 ? 30 : 0)
                                }
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.leftMargin: th.gap2Xl
                        Layout.rightMargin: th.gap2Xl
                        Layout.bottomMargin: th.gapL
                        spacing: th.gapL

                        Card {
                            id: fileCard
                            th: win.theme
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 620

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 0

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 74
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    Column {
                                        Layout.fillWidth: true
                                        spacing: th.gapXs
                                        Text { text: "文件清单"; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsSection; font.bold: true }
                                        Text { text: api.currentBreadcrumb || "尚未选择文件"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption }
                                    }
                                    Column {
                                        spacing: th.gapXs
                                        Text { text: api.scannedAt ? "本轮扫描 " + api.scannedAt : "尚未扫描"; color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; horizontalAlignment: Text.AlignRight }
                                        LoadingIndicator { th: win.theme; running: api.scanning; label: "扫描中…" }
                                    }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 1
                                    color: th.border
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 42
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    spacing: th.gapS
                                    Pill { th: win.theme; kind: "ok"; label: api.countOk + " 合格" }
                                    Pill { th: win.theme; kind: "bad"; label: api.countBad + " 不合格" }
                                    Pill { th: win.theme; kind: "warn"; label: api.countWarn + " 待复核"; visible: api.countWarn > 0 }
                                    Pill { th: win.theme; kind: "na"; label: api.countNa + " 不适用"; visible: api.countNa > 0 }
                                    Item { Layout.fillWidth: true }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 34
                                    color: th.surfaceSubtle
                                    Text {
                                        anchors { left: parent.left; leftMargin: th.gapL; verticalCenter: parent.verticalCenter }
                                        text: "料号 · 版本 · 文件名 · 状态 · 问题摘要"
                                        color: th.textSecondary
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsCaption
                                        font.bold: true
                                    }
                                }

                                ListView {
                                    id: fileList
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    clip: true
                                    model: fileData
                                    currentIndex: api.currentIndex
                                    boundsBehavior: Flickable.StopAtBounds
                                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                                    delegate: Rectangle {
                                        width: fileList.width
                                        height: 64
                                        color: index === api.currentIndex ? th.brandSoft : (rowMouse.containsMouse ? th.surfaceSubtle : "transparent")
                                        focus: index === api.currentIndex
                                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                                        Rectangle { visible: index === api.currentIndex; width: 3; height: parent.height; color: statusKind === "bad" ? th.badFg : th.brand }
                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.leftMargin: th.gapL
                                            anchors.rightMargin: th.gapL
                                            spacing: th.gapM
                                            Text { Layout.preferredWidth: 106; text: partNo; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideRight }
                                            Text { Layout.preferredWidth: 42; text: version; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                                            Text { Layout.preferredWidth: 170; text: fileName; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideMiddle }
                                            Pill { Layout.preferredWidth: 74; th: win.theme; kind: statusKind; label: statusText }
                                            Text { Layout.fillWidth: true; text: summary || "—"; color: index === api.currentIndex ? th.textPrimary : th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; elide: Text.ElideRight; maximumLineCount: 2; wrapMode: Text.WordWrap }
                                        }
                                        MouseArea {
                                            id: rowMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: api.selectRow(index)
                                        }
                                        Keys.onReturnPressed: api.selectRow(index)
                                        Keys.onSpacePressed: api.selectRow(index)
                                    }

                                    Text {
                                        anchors.centerIn: parent
                                        visible: fileList.count === 0
                                        text: api.scanning ? "正在扫描…" : "尚未扫描"
                                        color: th.textTertiary
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsBody
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 48
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    Text { Layout.fillWidth: true; text: api.summary; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideRight }
                                    AppButton { th: win.theme; text: "下一个异常"; enabled: api.totalFiles > 0; onClicked: api.nextAbnormal() }
                                }
                            }
                        }

                        Card {
                            id: detailCard
                            th: win.theme
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.preferredWidth: 480

                            ColumnLayout {
                                anchors.fill: parent
                                spacing: 0

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 74
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    Column {
                                        Layout.fillWidth: true
                                        spacing: 3
                                        Text { text: "当前文件"; color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption }
                                        Text { text: api.currentTitle; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsCardTitle; font.bold: true; elide: Text.ElideMiddle; width: parent.width }
                                    }
                                    AppButton { th: win.theme; text: "定位"; enabled: api.hasSelection; onClicked: api.openInFolder() }
                                    AppButton { th: win.theme; text: "全屏"; enabled: api.hasSelection; onClicked: previewPopup.open() }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 252
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    radius: th.radiusControl
                                    color: th.brandStrong
                                    clip: true
                                    Image {
                                        anchors.fill: parent
                                        anchors.margins: th.gapS
                                        source: api.previewSource
                                        fillMode: Image.PreserveAspectFit
                                        visible: api.previewSource !== ""
                                        asynchronous: true
                                    }
                                    Text {
                                        anchors.centerIn: parent
                                        visible: api.previewSource === ""
                                        text: api.hasSelection ? "该文件没有预览图" : "选择文件查看预览"
                                        color: th.surfaceSubtle
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsBodySmall
                                    }
                                    Pill {
                                        anchors { left: parent.left; bottom: parent.bottom; margins: th.gapS }
                                        th: win.theme
                                        kind: api.currentStatusKind
                                        label: api.currentStatusText
                                        visible: api.hasSelection
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 52
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    Text { Layout.fillWidth: true; text: "检查项明细"; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsSection; font.bold: true }
                                    Text { text: api.hasSelection ? "判定依据" : ""; color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption }
                                }

                                ListView {
                                    id: checkList
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    clip: true
                                    model: checkData
                                    boundsBehavior: Flickable.StopAtBounds
                                    delegate: Rectangle {
                                        width: checkList.width
                                        height: 54
                                        color: "transparent"
                                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                                        Column {
                                            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                                            spacing: 3
                                            RowLayout {
                                                width: parent.width
                                                Text { Layout.fillWidth: true; text: name; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                                                Pill { th: win.theme; kind: verdictKind; label: verdict }
                                            }
                                            Text { width: parent.width; text: evidence; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; elide: Text.ElideRight }
                                        }
                                    }
                                    Text {
                                        anchors.centerIn: parent
                                        visible: checkList.count === 0
                                        text: api.hasSelection ? "无检查明细" : "选择文件查看检查项"
                                        color: th.textTertiary
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsBodySmall
                                    }
                                }
                            }
                        }
                    }
                }

                // 查验概览
                Flickable {
                    contentWidth: width
                    contentHeight: overviewColumn.implicitHeight + th.gap2Xl * 2
                    clip: true
                    ColumnLayout {
                        id: overviewColumn
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: th.gap2Xl }
                        spacing: th.gapXl

                        Column {
                            spacing: 4
                            Text { text: "查验概览"; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsPageTitle; font.bold: true }
                            Text { text: "先看整体状态，再进入文件复核"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: th.gapL
                            Repeater {
                                model: [
                                    { label: "合格", value: api.countOk, kind: "ok" },
                                    { label: "不合格", value: api.countBad, kind: "bad" },
                                    { label: "待复核", value: api.countWarn, kind: "warn" },
                                    { label: "不适用", value: api.countNa, kind: "na" }
                                ]
                                delegate: Card {
                                    th: win.theme
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 120
                                    Column {
                                        anchors { left: parent.left; top: parent.top; margins: th.gapL }
                                        spacing: 5
                                        Pill { th: win.theme; kind: modelData.kind; label: modelData.label }
                                        Text { text: modelData.value; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsKpi; font.bold: true }
                                    }
                                }
                            }
                        }

                        Card {
                            th: win.theme
                            Layout.fillWidth: true
                            Layout.preferredHeight: 188
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: th.gapXl
                                spacing: th.gapM
                                Text { text: "复核工作流"; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsSection; font.bold: true }
                                Text { Layout.fillWidth: true; text: "选择扫描目录后，工具会读取 JG、Gerber 和钻孔资料。异常文件会在列表中优先显示，详情面板提供预览图和判定依据。"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBody; wrapMode: Text.WordWrap }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: th.gapL
                                    Text { Layout.fillWidth: true; text: api.summary; color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; elide: Text.ElideRight }
                                    AppButton { th: win.theme; primary: true; text: "进入文件复核"; onClicked: win.activePage = 0 }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Popup {
        id: previewPopup
        modal: true
        focus: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(win.width - th.gap2Xl * 2, 1000)
        height: Math.min(win.height - th.gap2Xl * 2, 700)
        padding: th.gapL
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle {
            radius: th.radiusCard
            color: th.surface
            border.width: 1
            border.color: th.borderStrong
        }
        ColumnLayout {
            anchors.fill: parent
            spacing: th.gapM
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: api.currentTitle; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsSection; font.bold: true; elide: Text.ElideMiddle }
                AppButton { th: win.theme; text: "关闭"; onClicked: previewPopup.close() }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: th.radiusControl
                color: th.brandStrong
                Image {
                    anchors.fill: parent
                    anchors.margins: th.gapM
                    source: api.previewSource
                    fillMode: Image.PreserveAspectFit
                    visible: api.previewSource !== ""
                }
                Text {
                    anchors.centerIn: parent
                    visible: api.previewSource === ""
                    text: "该文件没有预览图"
                    color: th.surfaceSubtle
                    font.family: th.fontFamily
                    font.pixelSize: th.fsBody
                }
            }
        }
    }

    Rectangle {
        id: toast
        property string message: ""
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: th.gap2Xl }
        width: Math.min(parent.width - th.gap2Xl * 2, toastText.implicitWidth + th.gap2Xl * 2)
        height: 40
        radius: th.radiusControl
        color: th.brandStrong
        opacity: message ? 0.96 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Text {
            id: toastText
            anchors.centerIn: parent
            text: toast.message
            color: th.surface
            font.family: th.fontFamily
            font.pixelSize: th.fsBodySmall
        }
        Timer {
            id: toastTimer
            interval: 2600
            onTriggered: toast.message = ""
        }
        function show(message) {
            toast.message = message
            toastTimer.restart()
        }
    }

    Connections {
        target: api
        function onErrorOccurred(message) { toast.show(message) }
        function onNoticeOccurred(message) { toast.show(message) }
    }
}
