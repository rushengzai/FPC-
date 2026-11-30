import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import Qt.labs.settings 1.0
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

    Settings {
        id: userSettings
        category: "appearance"
        property bool darkMode: false
        property bool previewDarkBackground: true
    }
    Theme { id: th; dark: userSettings.darkMode }
    property QtObject theme: th
    property var api: null
    property var fileData: null
    property var checkData: null
    property bool backgroundMode: false
    property int activePage: 0
    property bool conditionDirty: false
    property var expandedRows: ({})
    property var stackRows: []
    property int stackFirstIndex: 0
    property int stackHiddenCount: 0
    ListModel { id: stackModel }

    function setDarkMode(value) {
        if (userSettings.darkMode === value)
            return
        themeTransition.opacity = 0.26
        userSettings.darkMode = value
        themeTransitionFade.restart()
    }

    function openSettings() {
        settingsDialog.open()
    }

    function openPreviewFullscreen(source) {
        if (!source)
            return
        previewDrawer.drawerSource = source
        previewFullScreen.open()
    }

    function isRowExpanded(rowPath) {
        return !!expandedRows[String(rowPath)]
    }

    function toggleRowExpanded(rowPath, rowIndex) {
        var key = String(rowPath)
        var next = {}
        var currentKey
        for (currentKey in expandedRows)
            next[currentKey] = expandedRows[currentKey]
        if (next[key]) {
            delete next[key]
        } else {
            next[key] = true
        }
        expandedRows = next
        if (next[key])
            fileList.positionViewAtIndex(rowIndex, ListView.Contain)
    }

    function updateStackRows() {
        // 只维护当前可视行之前的短窗口，避免长列表滚动时复制整个模型。
        if (!fileData || !fileList || fileList.count === 0) {
            stackRows = []
            stackModel.clear()
            stackFirstIndex = 0
            stackHiddenCount = 0
            return
        }
        var first = fileList.indexAt(2, 2)
        if (first < 0)
            first = 0
        var start = Math.max(0, first - 4)
        var rows = []
        for (var row = start; row < first; row++)
            rows.push(fileData.row_data(row))
        var oldFirst = stackFirstIndex
        var oldRows = stackRows
        if (oldRows.length === 0 || Math.abs(first - oldFirst) > 1 || rows.length === 0) {
            stackModel.clear()
            for (var initial = 0; initial < rows.length; initial++)
                stackModel.append(rows[initial])
        } else if (first > oldFirst) {
            var drop = Math.min(first - oldFirst, stackModel.count)
            for (var down = 0; down < drop; down++)
                stackModel.remove(0)
            for (var appendIndex = stackModel.count; appendIndex < rows.length; appendIndex++)
                stackModel.append(rows[appendIndex])
        } else if (first < oldFirst) {
            var add = Math.min(oldFirst - first, rows.length)
            for (var up = add - 1; up >= 0; up--)
                stackModel.insert(0, rows[up])
            while (stackModel.count > rows.length)
                stackModel.remove(stackModel.count - 1)
        }
        stackRows = rows
        stackFirstIndex = first
        stackHiddenCount = start
    }

    function nestingInputsValid() {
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

    Component.onCompleted: {
        api = bridge
        fileData = fileModel
        checkData = checkModel
    }

    Connections {
        target: fileData
        function onModelReset() {
            win.expandedRows = ({})
            stackMeasureTimer.restart()
        }
    }

    Timer {
        id: stackMeasureTimer
        interval: 40
        onTriggered: win.updateStackRows()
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
                        Layout.preferredWidth: 44
                        Layout.preferredHeight: 32
                        radius: th.radiusControl
                        color: th.surface
                        border.width: 1
                        border.color: th.border
                        Image {
                            anchors.fill: parent
                            anchors.margins: 2
                            source: "../../assets/logo_xytd_small.png"
                            fillMode: Image.PreserveAspectFit
                            smooth: true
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
                        iconKind: "review"
                        active: win.activePage === 0
                        onClicked: win.activePage = 0
                    }
                    NavButton {
                        th: win.theme
                        text: "自动拼版"
                        iconKind: "nesting"
                        active: win.activePage === 1
                        onClicked: win.activePage = 1
                    }
                }

                Item { Layout.fillHeight: true }

                AppButton {
                    th: win.theme
                    Layout.fillWidth: true
                    text: "设置"
                    onClicked: settingsDialog.open()
                }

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
                        Layout.leftMargin: th.gapL
                        Layout.rightMargin: th.gapL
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
                        ThemeSwitch {
                            th: win.theme
                            checked: userSettings.darkMode
                            onToggled: win.setDarkMode(checked)
                        }
                        AppButton {
                            th: win.theme
                            primary: true
                            text: api.scanButtonText
                            enabled: !api.scanning
                            onClicked: {
                                win.conditionDirty = false
                                api.startScan()
                            }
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
                        Layout.leftMargin: th.gapL
                        Layout.rightMargin: th.gapL
                        Layout.topMargin: th.gapM
                        Layout.bottomMargin: th.gapM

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
                                Layout.preferredWidth: 142
                                spacing: th.gapXs
                                Text { text: "出货方式"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                ToggleField {
                                    Layout.fillWidth: true
                                    th: win.theme
                                    checked: api.shippingMode === "panel"
                                    valueText: checked ? "连片出货" : "单 PCS 出货"
                                    onToggled: {
                                        api.shippingMode = checked ? "panel" : "single"
                                        if (api.totalFiles > 0) {
                                            win.conditionDirty = true
                                            toast.show("条件已更改，请重新扫描")
                                        }
                                    }
                                }
                            }
                            ColumnLayout {
                                Layout.preferredWidth: 116
                                spacing: th.gapXs
                                Text { text: "订单板宽"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                ToggleField {
                                    Layout.fillWidth: true
                                    th: win.theme
                                    checked: api.boardWidth <= 255
                                    valueText: checked ? "250 mm" : "260 mm"
                                    onToggled: {
                                        api.boardWidth = checked ? 250 : 260
                                        if (api.totalFiles > 0) {
                                            win.conditionDirty = true
                                            toast.show("条件已更改，请重新扫描")
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 32
                        Layout.leftMargin: th.gapL
                        Layout.rightMargin: th.gapL
                        Layout.bottomMargin: th.gapM
                        radius: th.radiusControl
                        color: win.conditionDirty ? th.warnBg : th.surfaceSubtle
                        border.width: 1
                        border.color: win.conditionDirty ? th.warnFg : th.border
                        Text {
                            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: th.gapM; rightMargin: th.gapM }
                            text: (win.conditionDirty ? "条件已更改，请重新扫描 · " : "本轮条件 · ")
                                  + (api.shippingMode === "single" ? "单 PCS 出货" : "连片出货")
                                  + " · 订单板宽 " + api.boardWidth + " mm"
                            color: win.conditionDirty ? th.warnFg : th.textSecondary
                            font.family: th.fontFamily
                            font.pixelSize: th.fsCaption
                            font.bold: win.conditionDirty
                            elide: Text.ElideRight
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        id: resultsRow
                        property real previewReserve: previewDrawer.requested ? previewDrawer.width + th.gapL : 0
                        Layout.leftMargin: th.gapL
                        Layout.rightMargin: th.gapL + previewReserve
                        Layout.bottomMargin: th.gapM
                        spacing: th.gapL
                        Behavior on previewReserve {
                            NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
                        }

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
                                        text: "料号 · 版本 · 文件名 · 状态 · 检查项"
                                        color: th.textSecondary
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsCaption
                                        font.bold: true
                                    }
                                }

                                Item {
                                    id: fileViewport
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    clip: true

                                    ListView {
                                    id: fileList
                                    anchors.fill: parent
                                    clip: true
                                    model: fileData
                                    currentIndex: api.currentIndex
                                    boundsBehavior: Flickable.StopAtBounds
                                    onContentYChanged: stackMeasureTimer.restart()
                                    onHeightChanged: stackMeasureTimer.restart()
                                    onCountChanged: stackMeasureTimer.restart()
                                    ScrollBar.vertical: ScrollBar {
                                        policy: ScrollBar.AsNeeded
                                        background: Rectangle { color: th.surfaceSubtle; radius: width / 2 }
                                        contentItem: Rectangle { color: th.borderStrong; radius: width / 2 }
                                    }

                                    delegate: Rectangle {
                                        id: fileRow
                                        width: fileList.width
                                        property bool expanded: win.isRowExpanded(path)
                                        property int baseHeight: 64
                                        property int detailGap: expanded && checkTotal > 0 ? th.gapS : 0
                                        property int detailHeight: expanded ? detailsViewport.implicitHeight + detailGap : 0
                                        height: baseHeight + detailHeight
                                        color: index === api.currentIndex ? th.brandSoft : (rowMouse.containsMouse ? th.surfaceHover : "transparent")
                                        focus: index === api.currentIndex
                                        clip: true
                                        Behavior on height { NumberAnimation { duration: 190; easing.type: Easing.InOutCubic } }

                                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                                        Rectangle { visible: index === api.currentIndex; width: 3; height: parent.height; color: statusKind === "bad" ? th.badFg : th.brand }
                                        RowLayout {
                                            id: fileRowHeader
                                            z: 3
                                            anchors { left: parent.left; right: parent.right; top: parent.top }
                                            height: fileRow.baseHeight
                                            anchors.leftMargin: th.gapL
                                            anchors.rightMargin: th.gapL
                                            spacing: th.gapM
                                            Text { Layout.preferredWidth: 106; text: partNo; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideRight }
                                            Text { Layout.preferredWidth: 42; text: version; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                                            Text { Layout.preferredWidth: 170; text: fileName; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideMiddle }
                                            Pill { Layout.preferredWidth: 74; th: win.theme; kind: statusKind; label: statusText }
                                            Text {
                                                Layout.fillWidth: true
                                                text: "共 " + checkTotal + " 项 / 异常 " + issueTotal + " 项"
                                                color: index === api.currentIndex ? th.textPrimary : th.textSecondary
                                                font.family: th.fontFamily
                                                font.pixelSize: th.fsCaption
                                                elide: Text.ElideRight
                                            }
                                            Item {
                                                id: toggleButton
                                                z: 10
                                                Layout.preferredWidth: checkTotal > 0 ? 40 : 0
                                                Layout.minimumWidth: 0
                                                Layout.preferredHeight: checkTotal > 0 ? 40 : 0
                                                visible: checkTotal > 0
                                                focus: visible
                                                activeFocusOnTab: visible
                                                Accessible.name: expanded ? "收起检查明细" : "展开检查明细"
                                                Rectangle {
                                                    anchors.fill: parent
                                                    radius: th.radiusControl
                                                    color: toggleMouse.containsMouse || fileRow.expanded ? th.brandSoft : th.surfaceSubtle
                                                    border.width: toggleMouse.containsMouse || fileRow.expanded ? 1 : 0
                                                    border.color: th.brand
                                                }
                                                Text {
                                                    anchors.centerIn: parent
                                                    text: "›"
                                                    color: toggleMouse.containsMouse || fileRow.expanded ? th.brandStrong : th.textPrimary
                                                    font.family: th.fontFamily
                                                    font.pixelSize: 28
                                                    font.bold: true
                                                    rotation: fileRow.expanded ? 90 : 0
                                                    Behavior on rotation { NumberAnimation { duration: 190; easing.type: Easing.InOutCubic } }
                                                }
                                                MouseArea {
                                                    id: toggleMouse
                                                    anchors.fill: parent
                                                    hoverEnabled: true
                                                    preventStealing: true
                                                    propagateComposedEvents: false
                                                    cursorShape: Qt.PointingHandCursor
                                                    onClicked: {
                                                        mouse.accepted = true
                                                        win.toggleRowExpanded(path, index)
                                                    }
                                                }
                                                Keys.onReturnPressed: win.toggleRowExpanded(path, index)
                                                Keys.onSpacePressed: win.toggleRowExpanded(path, index)
                                            }
                                        }
                                        Item {
                                            id: detailsViewport
                                            anchors { left: parent.left; right: parent.right; top: fileRowHeader.bottom }
                                            anchors.leftMargin: th.gapL
                                            anchors.rightMargin: th.gapL
                                            height: expanded ? implicitHeight : 0
                                            implicitHeight: detailsColumn.implicitHeight + th.gapS + th.gapM
                                            clip: true
                                            opacity: expanded ? 1 : 0
                                            Behavior on height { NumberAnimation { duration: 190; easing.type: Easing.InOutCubic } }
                                            Behavior on opacity { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
                                            Column {
                                                id: detailsColumn
                                                y: th.gapS
                                                width: parent.width
                                                spacing: th.gapS
                                                Repeater {
                                                    model: details
                                                    delegate: RowLayout {
                                                        width: detailsColumn.width
                                                        spacing: th.gapS
                                                        Pill { Layout.preferredWidth: 74; th: win.theme; kind: modelData.verdictKind; label: modelData.verdict }
                                                        Column {
                                                            Layout.fillWidth: true
                                                            spacing: 2
                                                            Text { width: parent.width; text: modelData.name; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true; wrapMode: Text.WordWrap }
                                                            Text { width: parent.width; text: modelData.evidence || "—"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; wrapMode: Text.WordWrap }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                        MouseArea {
                                            id: rowMouse
                                            z: 1
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                var sameRow = api.currentIndex === index
                                                api.selectRow(index)
                                                if (statusKind !== "bad") {
                                                    previewDrawer.close()
                                                } else if (sameRow) {
                                                    previewDrawer.syncToCurrent()
                                                }
                                            }
                                        }
                                        Timer {
                                            id: revealTimer
                                            interval: 210
                                            onTriggered: fileList.positionViewAtIndex(index, ListView.Contain)
                                        }
                                        onExpandedChanged: {
                                            if (expanded) {
                                                fileList.positionViewAtIndex(index, ListView.Contain)
                                                revealTimer.restart()
                                            } else {
                                                revealTimer.stop()
                                            }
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

                                    Rectangle {
                                        id: stackOverlay
                                        anchors { left: parent.left; right: parent.right; top: parent.top }
                                        height: stackRows.length > 0 ? 58 : 0
                                        visible: stackRows.length > 0
                                        z: 5
                                        color: th.surface
                                        border.width: 1
                                        border.color: th.borderStrong
                                        clip: true
                                        Behavior on height { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                                        Item {
                                            anchors.fill: parent
                                            anchors.margins: th.gapS
                                            Repeater {
                                                model: stackModel
                                                delegate: Rectangle {
                                                    property int targetIndex: win.stackFirstIndex - stackRows.length + index
                                                    width: Math.max(156, stackOverlay.width - th.gapS * 2 - (stackRows.length - 1) * 14)
                                                    height: parent.height
                                                    x: index * 14
                                                    z: index
                                                    radius: th.radiusControl
                                                    color: modelData.statusKind === "bad" ? th.badBg : th.surfaceSubtle
                                                    border.width: targetIndex === api.currentIndex ? 2 : 1
                                                    border.color: targetIndex === api.currentIndex ? th.brand : (modelData.statusKind === "bad" ? th.badFg : th.border)
                                                    Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
                                                    Behavior on opacity { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
                                                    Text {
                                                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: th.gapS; rightMargin: th.gapS }
                                                        text: modelData.fileName + " · " + modelData.statusText
                                                        color: th.textPrimary
                                                        font.family: th.fontFamily
                                                        font.pixelSize: th.fsCaption
                                                        elide: Text.ElideMiddle
                                                    }
                                                    MouseArea {
                                                        anchors.fill: parent
                                                        cursorShape: Qt.PointingHandCursor
                                                        onClicked: {
                                                            fileList.positionViewAtIndex(targetIndex, ListView.Beginning)
                                                            api.selectRow(targetIndex)
                                                        }
                                                    }
                                                }
                                            }
                                            Text {
                                                visible: stackHiddenCount > 0
                                                text: "+" + stackHiddenCount
                                                color: th.textTertiary
                                                font.family: th.fontFamily
                                                font.pixelSize: th.fsCaption
                                                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                                            }
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 48
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    Text { Layout.fillWidth: true; text: api.summary; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideRight }
                                }
                            }
                        }

                    }
                }

                // 自动拼版
                Flickable {
                    contentWidth: width
                    contentHeight: nestingColumn.implicitHeight + th.gap2Xl * 2
                    clip: true
                    ColumnLayout {
                        id: nestingColumn
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: th.gap2Xl }
                        spacing: th.gapL

                        RowLayout {
                            Layout.fillWidth: true
                            Text { Layout.fillWidth: true; text: "自动拼版"; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsPageTitle; font.bold: true }
                            AppButton { th: win.theme; text: "执行拼版"; primary: true; enabled: !api.scanning && api.nestingSource !== "" && win.nestingInputsValid(); onClicked: api.runNesting(parseFloat(nestingX.text), parseFloat(nestingY.text), parseFloat(nestingMargin.text), nestingMirror.checked, nestingHeight.checked, parseFloat(nestingHeightValue.text), nestingQuantity.checked, parseInt(nestingQuantityValue.text)) }
                        }
                        Card {
                            th: win.theme
                            Layout.fillWidth: true
                            Layout.preferredHeight: 300
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: th.gapL
                                spacing: th.gapM
                                Text { text: "拼版参数"; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsSection; font.bold: true }
                                RowLayout {
                                    Layout.fillWidth: true
                                    Text { text: "图形文件"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                                    InputField { id: nestingSource; Layout.fillWidth: true; th: win.theme; text: api.nestingSource; readOnly: true }
                                    AppButton { th: win.theme; text: "选择 DXF"; onClicked: api.chooseNestingFile() }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: th.gapM
                                    ColumnLayout {
                                        Layout.preferredWidth: 120
                                        Text { text: "X 间距 mm"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption }
                                        InputField { id: nestingX; Layout.fillWidth: true; th: win.theme; text: "2" }
                                    }
                                    ColumnLayout {
                                        Layout.preferredWidth: 120
                                        Text { text: "Y 间距 mm"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption }
                                        InputField { id: nestingY; Layout.fillWidth: true; th: win.theme; text: "2" }
                                    }
                                    ColumnLayout {
                                        Layout.preferredWidth: 120
                                        Text { text: "四边余量 mm"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption }
                                        InputField { id: nestingMargin; Layout.fillWidth: true; th: win.theme; text: "10" }
                                    }
                                    ToggleField { id: nestingMirror; Layout.preferredWidth: 120; th: win.theme; valueText: checked ? "已镜像" : "未镜像" }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    ToggleField { id: nestingHeight; Layout.preferredWidth: 150; th: win.theme; valueText: checked ? "指定高度" : "默认高度"; enabled: !nestingQuantity.checked; onToggled: if (checked) nestingQuantity.checked = false }
                                    InputField { id: nestingHeightValue; Layout.preferredWidth: 120; th: win.theme; text: "100"; visible: nestingHeight.checked; enabled: nestingHeight.checked }
                                    ToggleField { id: nestingQuantity; Layout.preferredWidth: 150; th: win.theme; valueText: checked ? "指定数量" : "默认数量"; enabled: !nestingHeight.checked; onToggled: if (checked) nestingHeight.checked = false }
                                    InputField { id: nestingQuantityValue; Layout.preferredWidth: 120; th: win.theme; text: "10"; visible: nestingQuantity.checked; enabled: nestingQuantity.checked }
                                    Item { Layout.fillWidth: true }
                                }
                                Text { text: api.nestingSource ? "单件尺寸 %1 × %2 mm".arg(Number(api.nestingUnitWidth).toFixed(2)).arg(Number(api.nestingUnitHeight).toFixed(2)) : "请选择未拼版的单件 DXF"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                                Text {
                                    Layout.fillWidth: true
                                    text: !win.nestingInputsValid() ? "请填写有效参数：间距和余量不能为负，数量必须为正整数，高度必须大于 0。" : ""
                                    color: th.badFg
                                    font.family: th.fontFamily
                                    font.pixelSize: th.fsCaption
                                    wrapMode: Text.WordWrap
                                    visible: text !== ""
                                }
                            }
                        }
                        Card {
                            th: win.theme
                            Layout.fillWidth: true
                            Layout.preferredHeight: 360
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: th.gapL
                                spacing: th.gapM
                                RowLayout {
                                    Layout.fillWidth: true
                                    Text { Layout.fillWidth: true; text: api.nestingResultText || "执行后显示框尺寸和数量"; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsSection; font.bold: true; wrapMode: Text.WordWrap }
                                    AppButton { th: win.theme; text: "导出覆盖原文件"; enabled: api.nestingReady; onClicked: nestingConfirm.open() }
                                }
                                Rectangle {
                                    id: nestingPreviewCanvas
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    color: th.brandStrong
                                    radius: th.radiusControl
                                    clip: true
                                    Image {
                                        id: nestingPreviewImage
                                        anchors.fill: parent
                                        anchors.margins: th.gapS
                                        property bool fallbackActive: false
                                        source: fallbackActive ? api.nestingPreviewPng : api.nestingPreview
                                        sourceSize.width: Math.max(1, Math.ceil(width * 6))
                                        fillMode: Image.PreserveAspectFit
                                        smooth: false
                                        mipmap: false
                                        visible: api.nestingPreview !== ""
                                        asynchronous: true
                                        onStatusChanged: {
                                            if (status === Image.Error && !fallbackActive && api.nestingPreviewPng !== "")
                                                fallbackActive = true
                                        }
                                    }
                                    Text {
                                        anchors.centerIn: parent
                                        text: api.nestingReady ? "预览生成失败" : "尚无拼版结果"
                                        color: th.surfaceSubtle
                                        visible: api.nestingPreview === "" ||
                                                 (nestingPreviewImage.fallbackActive && nestingPreviewImage.status === Image.Error)
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsBodySmall
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        enabled: nestingPreviewImage.status === Image.Ready
                                        onClicked: win.openPreviewFullscreen(nestingPreviewImage.source)
                                    }
                                    Connections {
                                        target: api
                                        function onNestingChanged() { nestingPreviewImage.fallbackActive = false }
                                    }
                                }
                            }
                        }
                    }
                }

            }
        }
    }

    MouseArea {
        id: previewOutsideDismiss
        anchors.fill: parent
        z: 0
        visible: previewDrawer.requested
        enabled: visible
        propagateComposedEvents: true
        onClicked: {
            var point = fileList.mapFromItem(previewOutsideDismiss, mouse.x, mouse.y)
            if (fileList.indexAt(point.x, point.y) < 0)
                previewDrawer.close()
            mouse.accepted = false
        }
    }

    Drawer {
        id: previewDrawer
        edge: Qt.RightEdge
        width: Math.min(520, Math.max(420, win.width * 0.38))
        height: win.height
        modal: false
        dim: false
        closePolicy: Popup.CloseOnEscape
        enter: Transition {
            NumberAnimation { property: "position"; from: 0; to: 1; duration: 220; easing.type: Easing.OutCubic }
        }
        exit: Transition {
            NumberAnimation { property: "position"; from: 1; to: 0; duration: 180; easing.type: Easing.InCubic }
        }
        property string drawerSource: ""
        property string incomingSource: ""
        property bool requested: false
        property bool switching: false
        property bool incomingReady: false
        property int transitionToken: 0
        property bool darkBackground: userSettings.previewDarkBackground

        function togglePreviewBackground() {
            userSettings.previewDarkBackground = !userSettings.previewDarkBackground
        }

        function syncToCurrent() {
            if (api.currentStatusKind !== "bad") {
                requested = false
                close()
                return
            }
            if (!requested) {
                drawerSource = api.previewSource
                requested = true
                open()
                return
            }
            switchPreview(api.previewSource)
        }

        function switchPreview(source) {
            if (!switching && source === drawerSource)
                return
            switching = false
            previewEnter.stop()
            transitionToken += 1
            incomingSource = source
            incomingReady = source === ""
            switching = true
            incomingCard.x = drawerPreview.width
            incomingCard.rotation = 1.2
            incomingCard.scale = 0.985
            incomingCard.opacity = 0.98
            if (incomingReady)
                startPreviewTransition(transitionToken)
        }

        function startPreviewTransition(token) {
            if (token !== transitionToken || !switching)
                return
            incomingCard.x = drawerPreview.width
            incomingCard.rotation = 1.2
            incomingCard.scale = 0.985
            incomingCard.opacity = 0.98
            previewEnter.start()
        }

        function finishPreviewTransition(token) {
            if (token !== transitionToken || !switching)
                return
            drawerSource = incomingSource
            incomingSource = ""
            incomingReady = false
            incomingCard.x = drawerPreview.width
            incomingCard.rotation = 0
            incomingCard.scale = 1
            incomingCard.opacity = 1
            switching = false
        }

        onOpened: requested = true
        onClosed: {
            requested = false
            switching = false
            previewEnter.stop()
            incomingSource = ""
            incomingReady = false
            incomingCard.rotation = 0
            incomingCard.scale = 1
            incomingCard.opacity = 1
        }
        background: Rectangle {
            color: th.surface
            border.width: 1
            border.color: th.borderStrong
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: th.gapL
            spacing: th.gapM

            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: "预览图"
                    color: th.textPrimary
                    font.family: th.fontFamily
                    font.pixelSize: th.fsSection
                    font.bold: true
                }
                AppButton {
                    th: win.theme
                    text: previewDrawer.darkBackground ? "浅色背景" : "深色背景"
                    onClicked: previewDrawer.togglePreviewBackground()
                }
                AppButton { th: win.theme; text: "关闭"; onClicked: previewDrawer.close() }
            }
            Text {
                Layout.fillWidth: true
                text: api.currentTitle
                color: th.textSecondary
                font.family: th.fontFamily
                font.pixelSize: th.fsBodySmall
                elide: Text.ElideMiddle
            }
            Rectangle {
                id: drawerPreview
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 360
                radius: th.radiusControl
                color: previewDrawer.darkBackground ? th.previewCanvasDark : th.previewCanvasLight
                border.width: 1
                border.color: th.borderStrong
                clip: true

                Image {
                    id: drawerImage
                    anchors.fill: parent
                    anchors.margins: th.gapS
                    source: previewDrawer.drawerSource
                    fillMode: Image.PreserveAspectFit
                    sourceSize.width: Math.max(1, Math.ceil(width * 6))
                    smooth: false
                    mipmap: false
                    visible: previewDrawer.drawerSource !== ""
                    asynchronous: true
                }
                Text {
                    anchors.centerIn: parent
                    visible: previewDrawer.drawerSource === ""
                    text: "该文件没有预览图"
                    color: previewDrawer.darkBackground ? th.previewTextDark : th.textSecondary
                    font.family: th.fontFamily
                    font.pixelSize: th.fsBodySmall
                }
                Item {
                    id: incomingCard
                    width: drawerPreview.width
                    height: drawerPreview.height
                    x: drawerPreview.width
                    z: 2
                    visible: previewDrawer.switching
                    transformOrigin: Item.Center

                    Rectangle {
                        anchors.fill: parent
                        radius: th.radiusControl
                        color: previewDrawer.darkBackground ? th.previewCanvasDark : th.previewCanvasLight
                    }
                    Image {
                        id: incomingDrawerImage
                        anchors.fill: parent
                        anchors.margins: th.gapS
                        source: previewDrawer.incomingSource
                        fillMode: Image.PreserveAspectFit
                        sourceSize.width: Math.max(1, Math.ceil(width * 6))
                        smooth: false
                        mipmap: false
                        visible: previewDrawer.incomingSource !== ""
                        asynchronous: true
                        onStatusChanged: {
                            if (status === Image.Ready || status === Image.Error) {
                                previewDrawer.incomingReady = true
                                previewDrawer.startPreviewTransition(previewDrawer.transitionToken)
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: previewDrawer.incomingSource === ""
                        text: "该文件没有预览图"
                        color: previewDrawer.darkBackground ? th.previewTextDark : th.textSecondary
                        font.family: th.fontFamily
                        font.pixelSize: th.fsBodySmall
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: previewDrawer.drawerSource !== ""
                    cursorShape: Qt.PointingHandCursor
                    onClicked: previewFullScreen.open()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: api.currentStatusText; color: th.fg(api.currentStatusKind); font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                Text { text: "点击图像进入全屏"; color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption }
            }
        }
        ParallelAnimation {
            id: previewEnter
            NumberAnimation { target: incomingCard; property: "x"; to: 0; duration: 260; easing.type: Easing.OutCubic }
            NumberAnimation { target: incomingCard; property: "rotation"; to: 0; duration: 220; easing.type: Easing.OutCubic }
            NumberAnimation { target: incomingCard; property: "scale"; to: 1; duration: 220; easing.type: Easing.OutCubic }
            NumberAnimation { target: incomingCard; property: "opacity"; to: 1; duration: 180; easing.type: Easing.OutCubic }
            onStopped: previewDrawer.finishPreviewTransition(previewDrawer.transitionToken)
        }
    }

    Popup {
        id: previewFullScreen
        modal: true
        focus: true
        x: 0
        y: 0
        width: win.width
        height: win.height
        padding: 0
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        opacity: 1
        scale: 1
        enter: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 180; easing.type: Easing.OutCubic }
                NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 220; easing.type: Easing.OutCubic }
            }
        }
        exit: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 140; easing.type: Easing.InCubic }
                NumberAnimation { property: "scale"; from: 1; to: 0.98; duration: 160; easing.type: Easing.InCubic }
            }
        }
        onOpened: {
            fullImageViewport.zoom = 1.0
            fullImageViewport.contentX = 0
            fullImageViewport.contentY = 0
        }
        background: Rectangle {
            color: previewDrawer.darkBackground ? th.previewCanvasDark : th.previewCanvasLight
            MouseArea {
                anchors.fill: parent
                onClicked: previewFullScreen.close()
            }
        }

        Flickable {
            id: fullImageViewport
            anchors { left: parent.left; right: parent.right; top: parent.top; bottom: fullCloseButton.top; margins: th.gapXl }
            clip: true
            interactive: false
            property real baseImageWidth: {
                var sourceW = fullPreviewImage.implicitWidth
                var sourceH = fullPreviewImage.implicitHeight
                if (sourceW <= 0 || sourceH <= 0)
                    return width
                return sourceW / sourceH > width / height ? width : height * sourceW / sourceH
            }
            property real baseImageHeight: {
                var sourceW = fullPreviewImage.implicitWidth
                var sourceH = fullPreviewImage.implicitHeight
                if (sourceW <= 0 || sourceH <= 0)
                    return height
                return sourceW / sourceH > width / height ? width * sourceH / sourceW : height
            }
            contentWidth: Math.max(width, baseImageWidth * zoom)
            contentHeight: Math.max(height, baseImageHeight * zoom)
            boundsBehavior: Flickable.StopAtBounds
            property real zoom: 1.0
            property bool zoomAnchorActive: false
            property real zoomAnchorX: 0.5
            property real zoomAnchorY: 0.5
            property real zoomAnchorViewportX: 0
            property real zoomAnchorViewportY: 0

            onZoomChanged: updateZoomAnchor()

            function imageRect(zoomValue) {
                var imageW = baseImageWidth * zoomValue
                var imageH = baseImageHeight * zoomValue
                return {
                    x: (Math.max(width, imageW) - imageW) / 2,
                    y: (Math.max(height, imageH) - imageH) / 2,
                    width: imageW,
                    height: imageH
                }
            }

            function updateZoomAnchor() {
                if (!zoomAnchorActive)
                    return
                var rect = imageRect(zoom)
                var maxX = Math.max(0, width * zoom - width)
                var maxY = Math.max(0, height * zoom - height)
                contentX = Math.max(0, Math.min(maxX,
                    rect.x + zoomAnchorX * rect.width - zoomAnchorViewportX))
                contentY = Math.max(0, Math.min(maxY,
                    rect.y + zoomAnchorY * rect.height - zoomAnchorViewportY))
            }

            function animateZoom(newZoom) {
                zoomAnimation.from = zoom
                zoomAnimation.to = newZoom
                zoomAnimation.restart()
            }

            Image {
                id: fullPreviewImage
                width: fullImageViewport.baseImageWidth * fullImageViewport.zoom
                height: fullImageViewport.baseImageHeight * fullImageViewport.zoom
                x: (fullImageViewport.contentWidth - width) / 2
                y: (fullImageViewport.contentHeight - height) / 2
                source: previewDrawer.drawerSource
                // SVG 默认按 576pt 左右的固有尺寸栅格化，放大后会变糊。
                // 预先按视口的 4 倍栅格化，覆盖当前最大 4 倍缩放。
                sourceSize.width: Math.max(1, Math.ceil(Math.max(fullImageViewport.width,
                                                                  fullImageViewport.height) * 4))
                fillMode: Image.Stretch
                asynchronous: true
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton
                property bool panning: false
                property bool moved: false
                property real pressX: 0
                property real pressY: 0
                property real startContentX: 0
                property real startContentY: 0
                cursorShape: panning ? Qt.ClosedHandCursor : (fullImageViewport.zoom > 1 ? Qt.OpenHandCursor : Qt.ArrowCursor)
                onPressed: {
                    if (fullImageViewport.zoom <= 1) {
                        mouse.accepted = false
                        return
                    }
                    panning = true
                    moved = false
                    pressX = mouse.x
                    pressY = mouse.y
                    startContentX = fullImageViewport.contentX
                    startContentY = fullImageViewport.contentY
                }
                onPositionChanged: {
                    if (!panning)
                        return
                    var dx = mouse.x - pressX
                    var dy = mouse.y - pressY
                    if (Math.abs(dx) > 2 || Math.abs(dy) > 2)
                        moved = true
                    var maxX = Math.max(0, fullImageViewport.contentWidth - fullImageViewport.width)
                    var maxY = Math.max(0, fullImageViewport.contentHeight - fullImageViewport.height)
                    fullImageViewport.contentX = Math.max(0, Math.min(maxX, startContentX - dx))
                    fullImageViewport.contentY = Math.max(0, Math.min(maxY, startContentY - dy))
                }
                onReleased: {
                    panning = false
                    if (!moved)
                        mouse.accepted = false
                }
                onWheel: {
                    wheel.accepted = true
                    var oldZoom = fullImageViewport.zoom
                    var direction = wheel.angleDelta.y > 0 ? 1.15 : (1 / 1.15)
                    var newZoom = Math.max(1.0, Math.min(4.0, oldZoom * direction))
                    if (newZoom === oldZoom) return
                    var oldRect = fullImageViewport.imageRect(oldZoom)
                    var pointerX = fullImageViewport.contentX + wheel.x
                    var pointerY = fullImageViewport.contentY + wheel.y
                    fullImageViewport.zoomAnchorX = Math.max(0, Math.min(1, (pointerX - oldRect.x) / Math.max(1, oldRect.width)))
                    fullImageViewport.zoomAnchorY = Math.max(0, Math.min(1, (pointerY - oldRect.y) / Math.max(1, oldRect.height)))
                    fullImageViewport.zoomAnchorViewportX = wheel.x
                    fullImageViewport.zoomAnchorViewportY = wheel.y
                    fullImageViewport.zoomAnchorActive = true
                    fullImageViewport.updateZoomAnchor()
                    fullImageViewport.animateZoom(newZoom)
                }
            }

            NumberAnimation {
                id: zoomAnimation
                target: fullImageViewport
                property: "zoom"
                duration: 140
                easing.type: Easing.OutCubic
            }
        }

        Rectangle {
            id: fullCloseButton
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: th.gapXl }
            width: 124
            height: 40
            radius: th.radiusControl
            color: th.glassBg
            border.width: 1
            border.color: th.glassBorder
            focus: true
            Text {
                anchors.centerIn: parent
                text: "关闭预览"
                color: th.glassText
                font.family: th.fontFamily
                font.pixelSize: th.fsBodySmall
                font.bold: true
            }
            Rectangle {
                anchors { left: parent.left; right: parent.right; top: parent.top }
                height: 1
                color: th.glassHighlight
                opacity: 0.8
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: previewFullScreen.close()
            }
            Keys.onReturnPressed: previewFullScreen.close()
            Keys.onSpacePressed: previewFullScreen.close()
        }
    }

    Connections {
        target: api
        function onCurrentChanged() {
            previewDrawer.syncToCurrent()
        }
    }

    Dialog {
        id: nestingConfirm
        modal: true
        title: "确认覆盖导出"
        standardButtons: Dialog.Ok | Dialog.Cancel
        anchors.centerIn: parent
        contentItem: Text {
            width: 360
            text: "将覆盖原文件：\n" + api.nestingSource + "\n\n" + api.nestingResultText
            color: th.textPrimary
            font.family: th.fontFamily
            font.pixelSize: th.fsBody
            wrapMode: Text.WordWrap
            padding: th.gapL
        }
        onAccepted: api.exportNesting()
    }

    Dialog {
        id: settingsDialog
        modal: true
        focus: true
        width: Math.min(560, win.width - th.gap2Xl * 2)
        height: 360
        anchors.centerIn: parent
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: {
            settingsPath.text = api.settingsDefaultPath
            notifySelect.currentIndex = api.settingsNotifyIndex
            autostartCheck.checked = api.settingsAutoStart
        }
        background: Rectangle {
            color: th.surface
            border.width: 1
            border.color: th.borderStrong
            radius: th.radiusCard
        }
        contentItem: ColumnLayout {
            anchors.fill: parent
            anchors.margins: th.gapXl
            spacing: th.gapM

            Text {
                text: "设置"
                color: th.textPrimary
                font.family: th.fontFamily
                font.pixelSize: th.fsSection
                font.bold: true
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: th.gapXs
                Text { text: "默认扫描路径"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: th.gapS
                    InputField {
                        id: settingsPath
                        Layout.fillWidth: true
                        th: win.theme
                        placeholderText: "输入或选择默认扫描路径"
                    }
                    AppButton { th: win.theme; text: "浏览"; onClicked: api.browseDefaultScanDir() }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: th.gapM
                Text { text: "通知方式"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                ComboBox {
                    id: notifySelect
                    Layout.preferredWidth: 180
                    model: ["托盘气泡提醒", "弹窗提醒", "不提醒"]
                    font.family: th.fontFamily
                    font.pixelSize: th.fsBodySmall
                }
                Item { Layout.fillWidth: true }
            }
            CheckBox {
                id: autostartCheck
                text: "开机自动启动（托盘常驻）"
                font.family: th.fontFamily
                font.pixelSize: th.fsBodySmall
                contentItem: Text {
                    leftPadding: autostartCheck.indicator.width + th.gapS
                    text: autostartCheck.text
                    color: th.textPrimary
                    font: autostartCheck.font
                    verticalAlignment: Text.AlignVCenter
                }
            }
            Text {
                Layout.fillWidth: true
                text: "出货方式和订单板宽在文件复核页按本轮扫描条件设置。"
                color: th.textTertiary
                font.family: th.fontFamily
                font.pixelSize: th.fsCaption
                wrapMode: Text.WordWrap
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                spacing: th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: win.theme; text: "取消"; onClicked: settingsDialog.close() }
                AppButton {
                    th: win.theme
                    primary: true
                    text: "保存"
                    onClicked: {
                        if (api.saveSettings(settingsPath.text, notifySelect.currentIndex, autostartCheck.checked))
                            settingsDialog.close()
                    }
                }
            }
        }
        Connections {
            target: api
            function onSettingsDefaultPathChanged() {
                if (!settingsPath.activeFocus)
                    settingsPath.text = api.settingsDefaultPath
            }
        }
    }

    Dialog {
        id: introDialog
        modal: true
        focus: true
        width: Math.min(720, win.width - th.gap2Xl * 2)
        height: 520
        anchors.centerIn: parent
        closePolicy: Popup.NoAutoClose
        property var features: [
            { icon: "01", title: "批量扫描与结果复核", text: "扫描目录中的 DXF、Gerber、钻孔文件，并集中复核异常结果。" },
            { icon: "02", title: "DXF 工程检查", text: "实心、整板、重线、镜像、文字打散、阵列缺图。" },
            { icon: "03", title: "GKO 与连接位检查", text: "按单 PCS 或连片模式检查连接位，GKO 必须整板导出。" },
            { icon: "04", title: "订单板宽检查", text: "默认 250 mm，特殊订单可选择 260 mm，按定位孔中心距计算。" }
        ]
        background: Rectangle {
            color: th.surface
            border.width: 1
            border.color: th.borderStrong
            radius: th.radiusCard
        }
        contentItem: ColumnLayout {
            anchors.fill: parent
            anchors.margins: th.gapXl
            spacing: th.gapM
            Text {
                text: "欢迎使用 鑫盈通达 FPC 工程自检工具"
                color: th.textPrimary
                font.family: th.fontFamily
                font.pixelSize: th.fsPageTitle
                font.bold: true
            }
            Text {
                text: "本版本功能介绍 · v" + (api ? api.appVersion : "")
                color: th.textSecondary
                font.family: th.fontFamily
                font.pixelSize: th.fsBodySmall
            }
            GridLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                columns: 2
                columnSpacing: th.gapM
                rowSpacing: th.gapM
                Repeater {
                    model: introDialog.features
                    delegate: Card {
                        th: win.theme
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 120
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: th.gapL
                            spacing: th.gapM
                            Rectangle {
                                Layout.preferredWidth: 36
                                Layout.preferredHeight: 36
                                radius: 18
                                color: th.brandSoft
                                Text { anchors.centerIn: parent; text: modelData.icon; color: th.brand; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignVCenter
                                spacing: th.gapXs
                                Text { Layout.fillWidth: true; text: modelData.title; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true; wrapMode: Text.WordWrap }
                                Text { Layout.fillWidth: true; text: modelData.text; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; wrapMode: Text.WordWrap }
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                AppButton {
                    th: win.theme
                    primary: true
                    text: "开始使用"
                    onClicked: {
                        if (api.markIntroSeen())
                            introDialog.close()
                    }
                }
            }
        }
    }

    Timer {
        id: introOpenTimer
        interval: 0
        repeat: false
        running: !!api && api.introAvailable && !win.backgroundMode
        onTriggered: if (api.introAvailable && !win.backgroundMode) introDialog.open()
    }

    Rectangle {
        id: themeTransition
        anchors.fill: parent
        z: 900
        color: th.bg
        opacity: 0
        visible: opacity > 0
        NumberAnimation {
            id: themeTransitionFade
            target: themeTransition
            property: "opacity"
            to: 0
            duration: 360
            easing.type: Easing.OutCubic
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
        function onNestingChanged() {
            // 拼版结果只更新下方预览，右侧抽屉由文件复核页独立控制。
            // 全屏预览从下方拼版预览点击进入，避免执行拼版时自动弹出抽屉。
            if (previewDrawer.requested)
                previewDrawer.close()
        }
        function onErrorOccurred(message) { toast.show(message) }
        function onNoticeOccurred(message) { toast.show(message) }
    }
}
