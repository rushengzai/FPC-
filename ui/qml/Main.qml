import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import Qt.labs.settings 1.0
import "components"
import "views"

/* 主窗口视图：通过 bridge、fileModel 和 checkModel 三个桥接对象驱动文件复核与自动拼版。 */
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
    property bool scanProgressHolding: false
    property var expandedRows: ({})
    property string statusFilter: ""

    // 统一驱动文件复核页整体右避让（避免抽屉截断顶部筛选卡）
    property real reviewPreviewReserve: previewDrawer.requested ? previewDrawer.width + th.gapL : 0
    Behavior on reviewPreviewReserve {
        NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
    }

    function toggleStatusFilter(kind) {
        statusFilter = (statusFilter === kind) ? "" : kind
        fileList.positionViewAtBeginning()
        Qt.callLater(function() { reviewCardStack.syncFromList() })
    }

    function nextVisibleRow(fromIndex, delta) {
        if (!fileData || fileList.count <= 0)
            return -1
        var idx = fromIndex
        for (var step = 0; step < fileList.count; step++) {
            idx += delta
            if (idx < 0 || idx >= fileList.count)
                return fromIndex
            if (statusFilter === "")
                return idx
            var d = fileData.row_data(idx)
            if (d && d.statusKind === statusFilter)
                return idx
        }
        return fromIndex
    }

    function reviewSummaryText() {
        if (!api)
            return ""
        if (api.scanning)
            return "正在扫描文件…"
        if (api.totalFiles <= 0)
            return api.summary
        var text = "共扫描 " + api.totalFiles + " 个文件，合格 " + api.countOk + " 个，不合格 " + api.countBad + " 个"
        if (api.countWarn > 0)
            text += "，待复核 " + api.countWarn + " 个"
        if (api.countNa > 0)
            text += "，不适用 " + api.countNa + " 个"
        return text
    }

    readonly property real scanVisualProgress: (api && api.scanProgress !== undefined) ? api.scanProgress : 0
    readonly property bool scanVisualIndeterminate: (api && api.scanIndeterminate !== undefined) ? api.scanIndeterminate : (!!api && api.scanning)
    readonly property bool scanVisualCancelled: (api && api.scanCancelled !== undefined) ? api.scanCancelled : false
    readonly property string scanVisualStage: (api && api.scanStageText !== undefined) ? api.scanStageText : ""
    readonly property bool showScanProgress: (!!api && api.scanning) || scanProgressHolding

    function setDarkMode(value, originItem) {
        if (userSettings.darkMode === value)
            return
        themeRipple.startTransition(value, originItem)
    }

    function openSettings() {
        settingsDialog.open()
    }

    function openPreviewFullscreen(source) {
        if (!source)
            return
        previewFullScreen.sceneKey = ""
        previewFullScreen.sceneRevision = 0
        previewDrawer.drawerSource = source
        previewFullScreen.open()
    }

    function openVectorFullscreen(sceneKey, revision) {
        if (!sceneKey)
            return
        previewFullScreen.sceneKey = sceneKey
        previewFullScreen.sceneRevision = revision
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
        Qt.callLater(function() { reviewCardStack.syncFromList() })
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
            win.statusFilter = ""
            reviewCardStack.resetState()
        }
    }

    Timer {
        id: scanHoldTimer
        interval: 300
        onTriggered: win.scanProgressHolding = false
    }

    Timer {
        id: scanHoldFallbackTimer
        interval: 2600
        onTriggered: win.scanProgressHolding = false
    }

    Rectangle {
        id: mainViewport
        anchors.fill: parent
        color: th.bg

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
                        Layout.rightMargin: th.gapL + win.reviewPreviewReserve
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
                            id: reviewThemeSwitch
                            th: win.theme
                            checked: userSettings.darkMode
                            onToggled: win.setDarkMode(checked, reviewThemeSwitch)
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
                        Layout.rightMargin: th.gapL + win.reviewPreviewReserve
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
                                        if (api.totalFiles > 0)
                                            win.conditionDirty = true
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
                                        if (api.totalFiles > 0)
                                            win.conditionDirty = true
                                    }
                                }
                            }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 32
                        Layout.leftMargin: th.gapL
                        Layout.rightMargin: th.gapL + win.reviewPreviewReserve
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
                        Layout.leftMargin: th.gapL
                        Layout.rightMargin: th.gapL + win.reviewPreviewReserve
                        Layout.bottomMargin: th.gapM
                        spacing: th.gapL

                        Card {
                            id: fileCard
                            th: win.theme
                            readonly property int colPartW: 104
                            readonly property int colVerW: 42
                            readonly property int colStatusMinW: 84
                            readonly property int colCheckW: 116
                            readonly property int colActionW: 40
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
                                    Text {
                                        text: api.scannedAt ? "本轮扫描 " + api.scannedAt : (api.scanning ? "正在扫描" : "尚未扫描")
                                        color: api.scanning ? th.brand : th.textTertiary
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsCaption
                                        horizontalAlignment: Text.AlignRight
                                    }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 1
                                    color: th.border
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 44
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    spacing: th.gapS
                                    Pill {
                                        th: win.theme; kind: "ok"; label: api.countOk + " 合格"
                                        interactive: api.totalFiles > 0 && !api.scanning
                                        active: win.statusFilter === "ok"
                                        onClicked: win.toggleStatusFilter("ok")
                                    }
                                    Pill {
                                        th: win.theme; kind: "bad"; label: api.countBad + " 不合格"
                                        interactive: api.totalFiles > 0 && !api.scanning
                                        active: win.statusFilter === "bad"
                                        onClicked: win.toggleStatusFilter("bad")
                                    }
                                    Pill {
                                        th: win.theme; kind: "warn"; label: api.countWarn + " 待复核"
                                        visible: api.countWarn > 0
                                        interactive: api.totalFiles > 0 && !api.scanning
                                        active: win.statusFilter === "warn"
                                        onClicked: win.toggleStatusFilter("warn")
                                    }
                                    Pill {
                                        th: win.theme; kind: "na"; label: api.countNa + " 不适用"
                                        visible: api.countNa > 0
                                        interactive: api.totalFiles > 0 && !api.scanning
                                        active: win.statusFilter === "na"
                                        onClicked: win.toggleStatusFilter("na")
                                    }
                                    Item { Layout.fillWidth: true }
                                    Text {
                                        visible: win.statusFilter !== ""
                                        text: "显示全部"
                                        color: clearFilterMouse.containsMouse ? th.brand : th.textSecondary
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsCaption
                                        font.underline: clearFilterMouse.containsMouse
                                        MouseArea {
                                            id: clearFilterMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: win.toggleStatusFilter("")
                                        }
                                    }
                                }

                                // 所有场景（含空列表首次扫描与已有结果重扫）统一在文件清单栏展开花枝进度条
                                Item {
                                    id: compactProgressWrap
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: win.showScanProgress ? 100 : 0
                                    visible: win.showScanProgress
                                    clip: true

                                    Rectangle {
                                        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: parent.bottom; leftMargin: th.gapL; rightMargin: th.gapL; bottomMargin: th.gapS }
                                        radius: th.radiusControl
                                        color: th.surfaceSubtle
                                        border.width: 1
                                        border.color: th.border

                                        FlowerProgress {
                                            id: scanFlowerProgress
                                            anchors { fill: parent; leftMargin: th.gapM; rightMargin: th.gapM }
                                            th: win.theme
                                            compact: true
                                            active: win.showScanProgress && !!api && api.scanning
                                            progress: win.showScanProgress ? win.scanVisualProgress : 0
                                            indeterminate: win.showScanProgress ? win.scanVisualIndeterminate : false
                                            cancelled: win.showScanProgress ? win.scanVisualCancelled : false
                                            detailText: win.showScanProgress ? win.scanVisualStage : ""
                                            busyText: "正在检查…"
                                            indeterminateText: "正在扫描目录…"
                                            stallText: "等待响应…"
                                            doneText: "扫描完成"
                                            cancelledText: "已取消扫描"
                                            onFinaleFinished: {
                                                if (win.showScanProgress) {
                                                    scanHoldFallbackTimer.stop()
                                                    scanHoldTimer.restart()
                                                }
                                            }
                                        }
                                    }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 34
                                    color: th.surfaceSubtle
                                    RowLayout {
                                        anchors {
                                            left: parent.left; right: parent.right
                                            verticalCenter: parent.verticalCenter
                                            leftMargin: th.gapL
                                            rightMargin: th.gapL + 14
                                        }
                                        spacing: th.gapM
                                        Text { Layout.preferredWidth: fileCard.colPartW; text: "料号"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                        Text { Layout.preferredWidth: fileCard.colVerW; text: "版本"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                        Text { Layout.fillWidth: true; text: "文件名"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                                        Text { Layout.preferredWidth: fileCard.colStatusMinW; text: "状态"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true; horizontalAlignment: Text.AlignHCenter }
                                        Text { Layout.preferredWidth: fileCard.colCheckW; visible: fileCard.width >= 760; text: "检查项"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true; horizontalAlignment: Text.AlignRight }
                                        Item { Layout.preferredWidth: fileCard.colActionW }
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
                                    activeFocusOnTab: true
                                    Keys.onPressed: {
                                        if (fileList.count <= 0)
                                            return
                                        var origin = fileList.originY
                                        var maxScroll = Math.max(0, fileList.contentHeight - fileList.height)
                                        var pageStep = Math.max(64, fileList.height - (reviewCardStack.stackActive ? reviewCardStack.currentDeckHeight : 0) - 32)
                                        if (event.key === Qt.Key_Up) {
                                            var prevIdx = api.currentIndex > 0 ? win.nextVisibleRow(api.currentIndex, -1) : 0
                                            if (prevIdx >= 0) {
                                                api.selectRow(prevIdx)
                                                reviewCardStack.ensureRowVisible(prevIdx)
                                            }
                                            event.accepted = true
                                        } else if (event.key === Qt.Key_Down) {
                                            var nextIdx = api.currentIndex < 0 ? win.nextVisibleRow(-1, 1) : win.nextVisibleRow(api.currentIndex, 1)
                                            if (nextIdx >= 0) {
                                                api.selectRow(nextIdx)
                                                reviewCardStack.ensureRowVisible(nextIdx)
                                            }
                                            event.accepted = true
                                        } else if (event.key === Qt.Key_PageUp) {
                                            fileList.contentY = Math.max(origin, fileList.contentY - pageStep)
                                            event.accepted = true
                                        } else if (event.key === Qt.Key_PageDown) {
                                            fileList.contentY = Math.min(origin + maxScroll, fileList.contentY + pageStep)
                                            event.accepted = true
                                        } else if (event.key === Qt.Key_Home) {
                                            fileList.positionViewAtBeginning()
                                            api.selectRow(0)
                                            reviewCardStack.syncFromList()
                                            event.accepted = true
                                        } else if (event.key === Qt.Key_End) {
                                            fileList.positionViewAtEnd()
                                            api.selectRow(fileList.count - 1)
                                            reviewCardStack.syncFromList()
                                            event.accepted = true
                                        }
                                    }
                                    ScrollBar.vertical: ScrollBar {
                                        policy: ScrollBar.AsNeeded
                                        background: Rectangle { color: th.surfaceSubtle; radius: width / 2 }
                                        contentItem: Rectangle { color: th.borderStrong; radius: width / 2 }
                                    }

                                    delegate: Rectangle {
                                        id: fileRow
                                        width: fileList.width
                                        readonly property bool rowMatched: win.statusFilter === "" || statusKind === win.statusFilter
                                        property bool expanded: win.isRowExpanded(path)
                                        property int baseHeight: 64
                                        property int detailGap: expanded && checkTotal > 0 ? th.gapS : 0
                                        property int detailHeight: expanded ? detailsViewport.implicitHeight + detailGap : 0
                                        visible: rowMatched
                                        height: rowMatched ? (baseHeight + detailHeight) : 0
                                        color: index === api.currentIndex ? th.brandSoft : (rowMouse.containsMouse ? th.surfaceHover : "transparent")
                                        focus: index === api.currentIndex
                                        clip: true
                                        Behavior on height {
                                            enabled: fileRow.rowMatched
                                            NumberAnimation { duration: 190; easing.type: Easing.InOutCubic }
                                        }

                                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                                        Rectangle { visible: index === api.currentIndex; width: 3; height: parent.height; color: statusKind === "bad" ? th.badFg : th.brand }
                                        RowLayout {
                                            id: fileRowHeader
                                            z: 3
                                            anchors { left: parent.left; right: parent.right; top: parent.top }
                                            height: fileRow.baseHeight
                                            anchors.leftMargin: th.gapL
                                            anchors.rightMargin: th.gapL + 14
                                            spacing: th.gapM
                                            Text { Layout.preferredWidth: fileCard.colPartW; text: partNo; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideRight }
                                            Text { Layout.preferredWidth: fileCard.colVerW; text: version; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                                            Text { Layout.fillWidth: true; text: fileName; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideMiddle }
                                            Pill { Layout.minimumWidth: fileCard.colStatusMinW; th: win.theme; kind: statusKind; label: statusText }
                                            Text {
                                                Layout.preferredWidth: fileCard.colCheckW
                                                visible: fileCard.width >= 760
                                                text: "共 " + checkTotal + " 项 / 异常 " + issueTotal + " 项"
                                                color: index === api.currentIndex ? th.textPrimary : th.textSecondary
                                                font.family: th.fontFamily
                                                font.pixelSize: th.fsCaption
                                                horizontalAlignment: Text.AlignRight
                                                elide: Text.ElideRight
                                            }
                                            Item {
                                                id: toggleButton
                                                z: 10
                                                Layout.preferredWidth: fileCard.colActionW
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
                                                fileList.forceActiveFocus()
                                                api.selectRow(index)
                                                if (statusKind === "bad" || statusKind === "warn") {
                                                    previewDrawer.syncToCurrent()
                                                } else {
                                                    previewDrawer.close()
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
                                        Keys.onReturnPressed: {
                                            api.selectRow(index)
                                            if (statusKind === "bad" || statusKind === "warn") previewDrawer.syncToCurrent()
                                            else previewDrawer.close()
                                        }
                                        Keys.onSpacePressed: {
                                            api.selectRow(index)
                                            if (statusKind === "bad" || statusKind === "warn") previewDrawer.syncToCurrent()
                                            else previewDrawer.close()
                                        }
                                    }

                                    Text {
                                        anchors.centerIn: parent
                                        visible: fileList.count === 0 && !win.showScanProgress
                                        text: "尚未扫描"
                                        color: th.textTertiary
                                        font.family: th.fontFamily
                                        font.pixelSize: th.fsBody
                                    }
                                }

                                    ReviewCardStack {
                                        id: reviewCardStack
                                        anchors { left: parent.left; right: parent.right; top: parent.top }
                                        z: 5
                                        th: win.theme
                                        listView: fileList
                                        fileData: win.fileData
                                        currentIndex: api ? api.currentIndex : -1
                                        statusFilter: win.statusFilter
                                        colPartW: fileCard.colPartW
                                        colVerW: fileCard.colVerW
                                        colStatusMinW: fileCard.colStatusMinW
                                        colCheckW: fileCard.colCheckW
                                        enabled: win.activePage === 0 && !win.showScanProgress && (!api || !api.scanning)
                                        onCardActivated: {
                                            if (api)
                                                api.selectRow(rowIndex)
                                            fileList.forceActiveFocus()
                                        }
                                        onScrollTopRequested: {
                                            fileList.forceActiveFocus()
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 48
                                    Layout.leftMargin: th.gapL
                                    Layout.rightMargin: th.gapL
                                    Text { Layout.fillWidth: true; text: win.reviewSummaryText(); color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; elide: Text.ElideRight }
                                }
                            }
                        }

                    }
                }

                // 自动拼版
                NestingPage {
                    th: win.theme
                    api: win.api
                    darkMode: userSettings.darkMode
                    darkBackground: userSettings.previewDarkBackground
                    onToggleDarkMode: win.setDarkMode(nextDark, originItem)
                    onToggleBackground: userSettings.previewDarkBackground = !userSettings.previewDarkBackground
                    onOpenFullscreen: win.openPreviewFullscreen(source)
                    onOpenVectorFullscreen: win.openVectorFullscreen(sceneKey, revision)
                    onRequestExportConfirm: nestingConfirm.open()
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

    PreviewDrawer {
        id: previewDrawer
        th: win.theme
        api: win.api
        checkData: win.checkData
        hostWidth: win.width
        hostHeight: win.height
        darkBackground: userSettings.previewDarkBackground
        onToggleBackground: userSettings.previewDarkBackground = !userSettings.previewDarkBackground
        onRequestFullscreen: {
            previewFullScreen.sceneKey = ""
            previewFullScreen.sceneRevision = 0
            previewFullScreen.open()
        }
        onRequestVectorFullscreen: win.openVectorFullscreen(sceneKey, revision)
    }

    PreviewFullscreenPopup {
        id: previewFullScreen
        th: win.theme
        api: win.api
        source: previewDrawer.drawerSource
        darkBackground: userSettings.previewDarkBackground
        hostWidth: win.width
        hostHeight: win.height
        onToggleBackground: userSettings.previewDarkBackground = !userSettings.previewDarkBackground
    }

    Connections {
        target: api
        function onCurrentChanged() {
            // 扫描完成后不自动弹出预览图；仅在用户已手动打开抽屉时跟随切换或关闭
            if (previewDrawer.requested)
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
            text: "将覆盖原文件：\n" + (api ? api.nestingSource : "") + "\n\n" + (api ? api.nestingResultText : "")
            color: th.textPrimary
            font.family: th.fontFamily
            font.pixelSize: th.fsBody
            wrapMode: Text.WordWrap
            padding: th.gapL
        }
        onAccepted: if (api) api.exportNesting()
    }

    SettingsDialog {
        id: settingsDialog
        th: win.theme
        api: win.api
        hostWidth: win.width
    }

    IntroDialog {
        id: introDialog
        th: win.theme
        api: win.api
        hostWidth: win.width
    }

    Timer {
        id: introOpenTimer
        interval: 0
        repeat: false
        running: !!api && api.introAvailable && !win.backgroundMode
        onTriggered: if (api.introAvailable && !win.backgroundMode) introDialog.open()
    }

    Item {
        id: themeRipple
        anchors.fill: parent
        z: 950
        visible: false
        enabled: false

        property real originX: width - 140
        property real originY: 40
        property real maxRadius: 1
        property real progress: 0
        property real toDark: 1.0
        property bool pendingDark: false
        property bool awaitingGrab: false
        property int transitionToken: 0
        property var grabHolder: null
        readonly property int shaderStatus: tideShader.status

        Image {
            id: themeOldSnapshot
            anchors.fill: parent
            visible: false
            asynchronous: false
            cache: false
        }

        // ShaderEffect 仅保留纯 GLSL uniform，严禁挂载非 uniform 状态对象
        ShaderEffect {
            id: tideShader
            anchors.fill: parent
            property variant source: themeOldSnapshot
            property vector2d viewSize: Qt.vector2d(Math.max(1, width), Math.max(1, height))
            property vector2d origin: Qt.vector2d(themeRipple.originX, themeRipple.originY)
            property real maxRadius: themeRipple.maxRadius
            property real progress: themeRipple.progress
            property real toDark: themeRipple.toDark
            property color waveColor: themeRipple.toDark > 0.5 ? th.rippleEdgeNight : th.rippleEdgeDay

            fragmentShader: "
                varying highp vec2 qt_TexCoord0;
                uniform sampler2D source;
                uniform highp vec2 viewSize;
                uniform highp vec2 origin;
                uniform highp float maxRadius;
                uniform highp float progress;
                uniform highp float toDark;
                uniform lowp vec4 waveColor;
                uniform lowp float qt_Opacity;
                void main() {
                    highp vec2 pos = qt_TexCoord0 * viewSize;
                    highp vec2 delta = pos - origin;
                    highp float dist = length(delta);
                    highp float ang = atan(delta.y, delta.x);
                    highp float p = clamp(progress, 0.0, 1.0);
                    highp float waveEnv = sin(p * 3.14159265);
                    highp float wave = (
                        sin(ang * 5.0 + p * 5.2) * 12.0 +
                        sin(ang * 9.0 - p * 4.0) * 6.0 +
                        sin(ang * 3.0 + p * 2.8) * 8.0
                    ) * waveEnv;
                    highp float feather = 14.0;
                    highp float sweepStart = -feather;
                    highp float sweepEnd = maxRadius + feather;
                    highp float radius = mix(
                        mix(sweepEnd, sweepStart, p),
                        mix(sweepStart, sweepEnd, p),
                        toDark
                    ) + wave;
                    highp float inside = 1.0 - smoothstep(radius - feather, radius + feather, dist);
                    highp float keepOld = mix(inside, 1.0 - inside, toDark);
                    lowp vec4 oldCol = texture2D(source, qt_TexCoord0);
                    highp float dWide = (dist - radius) / 18.0;
                    highp float dSharp = (dist - radius) / 4.5;
                    highp float wideFoam = exp(-(dWide * dWide)) * waveEnv * 0.24;
                    highp float sharpCrest = exp(-(dSharp * dSharp)) * waveEnv * 0.36;
                    highp float crest = clamp(wideFoam + sharpCrest, 0.0, 0.60);
                    lowp vec4 glow = vec4(waveColor.rgb * crest, crest);
                    gl_FragColor = (oldCol * keepOld + glow) * qt_Opacity;
                }
            "
        }

        function finishTransition() {
            tideAnim.stop()
            tideFallbackTimer.stop()
            awaitingGrab = false
            visible = false
            progress = 0
            themeOldSnapshot.source = ""
            grabHolder = null
        }

        function startTransition(nextDark, originItem) {
            finishTransition()
            transitionToken += 1
            var token = transitionToken
            pendingDark = nextDark
            toDark = nextDark ? 1.0 : 0.0

            if (tideShader.status === ShaderEffect.Error && tideShader.log !== "") {
                userSettings.darkMode = nextDark
                return
            }

            var ox = win.width - 140
            var oy = 40
            if (originItem && originItem.mapToItem) {
                var mapped = originItem.mapToItem(win.contentItem, originItem.width / 2, originItem.height / 2)
                if (isFinite(mapped.x) && isFinite(mapped.y)) {
                    ox = mapped.x
                    oy = mapped.y
                }
            }
            originX = ox
            originY = oy
            var dx = Math.max(ox, win.width - ox)
            var dy = Math.max(oy, win.height - oy)
            maxRadius = Math.sqrt(dx * dx + dy * dy) + 32
            progress = 0
            awaitingGrab = true
            tideFallbackTimer.restart()

            var ok = mainViewport.grabToImage(function(res) {
                if (!themeRipple.awaitingGrab || token !== themeRipple.transitionToken)
                    return
                themeRipple.awaitingGrab = false
                tideFallbackTimer.stop()
                if (!res || !res.url || (tideShader.status === ShaderEffect.Error && tideShader.log !== "")) {
                    userSettings.darkMode = themeRipple.pendingDark
                    return
                }
                themeRipple.grabHolder = res
                themeOldSnapshot.source = res.url
                themeRipple.progress = 0
                themeRipple.visible = true
                userSettings.darkMode = themeRipple.pendingDark
                tideAnim.easing.type = themeRipple.pendingDark ? Easing.OutCubic : Easing.InOutCubic
                tideAnim.restart()
            })
            if (!ok) {
                awaitingGrab = false
                tideFallbackTimer.stop()
                userSettings.darkMode = nextDark
            }
        }

        Timer {
            id: tideFallbackTimer
            interval: 240
            repeat: false
            onTriggered: {
                if (themeRipple.awaitingGrab) {
                    themeRipple.finishTransition()
                    userSettings.darkMode = themeRipple.pendingDark
                }
            }
        }

        NumberAnimation {
            id: tideAnim
            target: themeRipple
            property: "progress"
            from: 0
            to: 1
            duration: 780
            easing.type: Easing.OutCubic
            onStopped: if (themeRipple.visible) themeRipple.finishTransition()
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
        function onScanningChanged() {
            if (!api)
                return
            if (api.scanning) {
                scanHoldTimer.stop()
                scanHoldFallbackTimer.stop()
                previewDrawer.requested = false
                previewDrawer.close()
                win.scanProgressHolding = false
                scanFlowerProgress.resetAll()
            } else if (win.scanVisualCancelled) {
                win.scanProgressHolding = true
                scanHoldFallbackTimer.stop()
                scanHoldTimer.interval = 1000
                scanHoldTimer.restart()
            } else if (win.scanVisualProgress >= 0.995 && !win.scanVisualIndeterminate) {
                win.scanProgressHolding = true
                scanHoldTimer.interval = 300
                scanHoldFallbackTimer.restart()
            } else {
                win.scanProgressHolding = false
            }
        }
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
