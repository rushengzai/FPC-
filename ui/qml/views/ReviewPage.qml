import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"

/* 文件复核主页面：扫描条件配置、状态胶囊代理筛选、可展开文件清单与顶部 3 层堆叠卡。 */
ColumnLayout {
    id: root
    property QtObject th
    property var api
    property var fileData
    property var filteredFileData
    property bool darkMode: false
    property bool activePage: true
    property real reviewPreviewReserve: 0
    property bool showScanProgress: false
    property real scanVisualProgress: 0
    property bool scanVisualIndeterminate: false
    property bool scanVisualCancelled: false
    property string scanVisualStage: ""

    signal toggleDarkMode(bool nextDark, var originItem)
    signal previewRowRequested()
    signal previewCloseRequested()
    signal finaleFinished()

    property bool conditionDirty: false
    property var expandedRows: ({})
    // 订单板宽选项从后端桥接层下发，避免在视图层硬编码阈值
    readonly property var widthOptions: (api && api.boardWidthOptions && api.boardWidthOptions.length >= 2)
        ? api.boardWidthOptions
        : [250, 260]
    readonly property string statusFilter: filteredFileData ? filteredFileData.statusFilter : ""
    readonly property int currentProxyIndex: (api && filteredFileData && api.currentIndex >= 0)
        ? filteredFileData.proxyRow(api.currentIndex)
        : -1

    spacing: 0

    function resetProgress() {
        scanFlowerProgress.resetAll()
    }

    function isPointInFileList(fromItem, x, y) {
        var point = fileList.mapFromItem(fromItem, x, y)
        return fileList.indexAt(point.x, point.y) >= 0
    }

    function toggleStatusFilter(kind) {
        if (!filteredFileData)
            return
        filteredFileData.statusFilter = (filteredFileData.statusFilter === kind) ? "" : kind
        fileList.positionViewAtBeginning()
        Qt.callLater(function() { reviewCardStack.syncFromList() })
    }

    function selectProxyRow(proxyIndex) {
        if (!api || !filteredFileData || proxyIndex < 0 || proxyIndex >= fileList.count)
            return
        var srcRow = filteredFileData.sourceRow(proxyIndex)
        if (srcRow >= 0)
            api.selectRow(srcRow)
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
        if (next[key])
            delete next[key]
        else
            next[key] = true
        expandedRows = next
        if (next[key])
            fileList.positionViewAtIndex(rowIndex, ListView.Contain)
        Qt.callLater(function() { reviewCardStack.syncFromList() })
    }

    Connections {
        target: root.fileData
        function onModelReset() {
            root.expandedRows = ({})
            if (root.filteredFileData)
                root.filteredFileData.statusFilter = ""
            reviewCardStack.resetState()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.preferredHeight: 76
        Layout.leftMargin: root.th.gapL
        Layout.rightMargin: root.th.gapL + root.reviewPreviewReserve
        spacing: root.th.gapL

        Column {
            Layout.fillWidth: true
            spacing: root.th.gapXs
            Text {
                text: "文件复核"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsPageTitle
                font.bold: true
            }
            Text {
                text: "逐料号查看扫描结果和判定依据"
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
            }
        }
        ThemeSwitch {
            id: reviewThemeSwitch
            th: root.th
            checked: root.darkMode
            onToggled: root.toggleDarkMode(checked, reviewThemeSwitch)
        }
        AppButton {
            th: root.th
            primary: true
            text: root.api.scanButtonText
            enabled: !root.api.scanning
            onClicked: {
                root.conditionDirty = false
                root.api.startScan()
            }
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 1
        color: root.th.border
    }

    Card {
        id: filterCard
        th: root.th
        Layout.fillWidth: true
        Layout.preferredHeight: 92
        Layout.leftMargin: root.th.gapL
        Layout.rightMargin: root.th.gapL + root.reviewPreviewReserve
        Layout.topMargin: root.th.gapM
        Layout.bottomMargin: root.th.gapM

        RowLayout {
            anchors.fill: parent
            anchors.margins: root.th.gapL
            spacing: root.th.gapM

            ColumnLayout {
                Layout.fillWidth: true
                spacing: root.th.gapXs
                Text { text: "扫描目录"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: root.th.gapS
                    InputField {
                        id: scanPathField
                        Layout.fillWidth: true
                        th: root.th
                        placeholderText: "输入或选择扫描目录"
                        text: root.api.scanDir
                        onTextChanged: if (activeFocus && text !== root.api.scanDir) root.api.scanDir = text
                        Connections {
                            target: root.api
                            function onScanDirChanged() {
                                if (!scanPathField.activeFocus)
                                    scanPathField.text = root.api.scanDir
                            }
                        }
                    }
                    AppButton {
                        th: root.th
                        text: "浏览"
                        onClicked: root.api.browseScanDir()
                    }
                }
            }
            ColumnLayout {
                Layout.preferredWidth: 142
                spacing: root.th.gapXs
                Text { text: "出货方式"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                ToggleField {
                    Layout.fillWidth: true
                    th: root.th
                    checked: root.api.shippingMode === "panel"
                    valueText: checked ? "连片出货" : "单 PCS 出货"
                    onToggled: {
                        root.api.shippingMode = checked ? "panel" : "single"
                        if (root.api.totalFiles > 0)
                            root.conditionDirty = true
                    }
                }
            }
            ColumnLayout {
                Layout.preferredWidth: 116
                spacing: root.th.gapXs
                Text { text: "订单板宽"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                ToggleField {
                    Layout.fillWidth: true
                    th: root.th
                    checked: Math.abs(root.api.boardWidth - root.widthOptions[0]) < 0.001
                    valueText: (checked ? root.widthOptions[0] : root.widthOptions[1]) + " mm"
                    onToggled: {
                        root.api.boardWidth = checked ? root.widthOptions[0] : root.widthOptions[1]
                        if (root.api.totalFiles > 0)
                            root.conditionDirty = true
                    }
                }
            }
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 32
        Layout.leftMargin: root.th.gapL
        Layout.rightMargin: root.th.gapL + root.reviewPreviewReserve
        Layout.bottomMargin: root.th.gapM
        radius: root.th.radiusControl
        color: root.conditionDirty ? root.th.warnBg : root.th.surfaceSubtle
        border.width: 1
        border.color: root.conditionDirty ? root.th.warnFg : root.th.border
        Text {
            anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: root.th.gapM; rightMargin: root.th.gapM }
            text: (root.conditionDirty ? "条件已更改，请重新扫描 · " : "本轮条件 · ")
                  + (root.api.shippingMode === "single" ? "单 PCS 出货" : "连片出货")
                  + " · 订单板宽 " + root.api.boardWidth + " mm"
            color: root.conditionDirty ? root.th.warnFg : root.th.textSecondary
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsCaption
            font.bold: root.conditionDirty
            elide: Text.ElideRight
        }
    }

    RowLayout {
        id: resultsRow
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.leftMargin: root.th.gapL
        Layout.rightMargin: root.th.gapL + root.reviewPreviewReserve
        Layout.bottomMargin: root.th.gapM
        spacing: root.th.gapL

        Card {
            id: fileCard
            th: root.th
            readonly property int colPartW: 104
            readonly property int colVerW: 42
            readonly property int colStatusMinW: 84
            readonly property int colCheckW: 116
            readonly property int colActionW: 40
            // 与 ReviewCardStack.scrollBarReserve 保持一致，避免垂直滚动条遮挡右侧按钮
            readonly property int scrollBarReserve: 14
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 620

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 74
                    Layout.leftMargin: root.th.gapL
                    Layout.rightMargin: root.th.gapL
                    Column {
                        Layout.fillWidth: true
                        spacing: root.th.gapXs
                        Text { text: "文件清单"; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsSection; font.bold: true }
                        Text { text: root.api.currentBreadcrumb || "尚未选择文件"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption }
                    }
                    Text {
                        text: root.api.scannedAt ? "本轮扫描 " + root.api.scannedAt : (root.api.scanning ? "正在扫描" : "尚未扫描")
                        color: root.api.scanning ? root.th.brand : root.th.textTertiary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                        horizontalAlignment: Text.AlignRight
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: root.th.border
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 44
                    Layout.leftMargin: root.th.gapL
                    Layout.rightMargin: root.th.gapL
                    spacing: root.th.gapS
                    Pill {
                        th: root.th; kind: "ok"; label: root.api.countOk + " 合格"
                        interactive: root.api.totalFiles > 0 && !root.api.scanning
                        active: root.statusFilter === "ok"
                        onClicked: root.toggleStatusFilter("ok")
                    }
                    Pill {
                        th: root.th; kind: "bad"; label: root.api.countBad + " 不合格"
                        interactive: root.api.totalFiles > 0 && !root.api.scanning
                        active: root.statusFilter === "bad"
                        onClicked: root.toggleStatusFilter("bad")
                    }
                    Pill {
                        th: root.th; kind: "warn"; label: root.api.countWarn + " 待复核"
                        visible: root.api.countWarn > 0
                        interactive: root.api.totalFiles > 0 && !root.api.scanning
                        active: root.statusFilter === "warn"
                        onClicked: root.toggleStatusFilter("warn")
                    }
                    Pill {
                        th: root.th; kind: "na"; label: root.api.countNa + " 不适用"
                        visible: root.api.countNa > 0
                        interactive: root.api.totalFiles > 0 && !root.api.scanning
                        active: root.statusFilter === "na"
                        onClicked: root.toggleStatusFilter("na")
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        visible: root.statusFilter !== ""
                        text: "显示全部"
                        color: clearFilterMouse.containsMouse ? root.th.brand : root.th.textSecondary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsCaption
                        font.underline: clearFilterMouse.containsMouse
                        MouseArea {
                            id: clearFilterMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.toggleStatusFilter("")
                        }
                    }
                }

                // 所有场景（含空列表首次扫描与已有结果重扫）统一在文件清单栏展开花枝进度条
                Item {
                    id: compactProgressWrap
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.showScanProgress ? 100 : 0
                    visible: root.showScanProgress
                    clip: true

                    Rectangle {
                        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: parent.bottom; leftMargin: root.th.gapL; rightMargin: root.th.gapL; bottomMargin: root.th.gapS }
                        radius: root.th.radiusControl
                        color: root.th.surfaceSubtle
                        border.width: 1
                        border.color: root.th.border

                        FlowerProgress {
                            id: scanFlowerProgress
                            anchors { fill: parent; leftMargin: root.th.gapM; rightMargin: root.th.gapM }
                            th: root.th
                            compact: true
                            active: root.showScanProgress && !!root.api && root.api.scanning
                            progress: root.showScanProgress ? root.scanVisualProgress : 0
                            indeterminate: root.showScanProgress ? root.scanVisualIndeterminate : false
                            cancelled: root.showScanProgress ? root.scanVisualCancelled : false
                            detailText: root.showScanProgress ? root.scanVisualStage : ""
                            busyText: "正在检查…"
                            indeterminateText: "正在扫描目录…"
                            stallText: "等待响应…"
                            doneText: "扫描完成"
                            cancelledText: "已取消扫描"
                            onFinaleFinished: root.finaleFinished()
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 34
                    color: root.th.surfaceSubtle
                    RowLayout {
                        anchors {
                            left: parent.left; right: parent.right
                            verticalCenter: parent.verticalCenter
                            leftMargin: root.th.gapL
                            rightMargin: root.th.gapL + fileCard.scrollBarReserve
                        }
                        spacing: root.th.gapM
                        Text { Layout.preferredWidth: fileCard.colPartW; text: "料号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: fileCard.colVerW; text: "版本"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.fillWidth: true; text: "文件名"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: fileCard.colStatusMinW; text: "状态"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true; horizontalAlignment: Text.AlignHCenter }
                        Text { Layout.preferredWidth: fileCard.colCheckW; visible: fileCard.width >= 760; text: "检查项"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true; horizontalAlignment: Text.AlignRight }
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
                        model: root.filteredFileData
                        currentIndex: root.currentProxyIndex
                        boundsBehavior: Flickable.StopAtBounds
                        activeFocusOnTab: true
                        Keys.onPressed: {
                            if (fileList.count <= 0)
                                return
                            var origin = fileList.originY
                            var maxScroll = Math.max(0, fileList.contentHeight - fileList.height)
                            var pageStep = Math.max(64, fileList.height - (reviewCardStack.stackActive ? reviewCardStack.currentDeckHeight : 0) - 32)
                            var cur = root.currentProxyIndex
                            if (event.key === Qt.Key_Up) {
                                var prevIdx = cur > 0 ? (cur - 1) : 0
                                root.selectProxyRow(prevIdx)
                                reviewCardStack.ensureRowVisible(prevIdx)
                                event.accepted = true
                            } else if (event.key === Qt.Key_Down) {
                                var nextIdx = cur < 0 ? 0 : Math.min(fileList.count - 1, cur + 1)
                                root.selectProxyRow(nextIdx)
                                reviewCardStack.ensureRowVisible(nextIdx)
                                event.accepted = true
                            } else if (event.key === Qt.Key_PageUp) {
                                fileList.contentY = Math.max(origin, fileList.contentY - pageStep)
                                event.accepted = true
                            } else if (event.key === Qt.Key_PageDown) {
                                fileList.contentY = Math.min(origin + maxScroll, fileList.contentY + pageStep)
                                event.accepted = true
                            } else if (event.key === Qt.Key_Home) {
                                fileList.positionViewAtBeginning()
                                root.selectProxyRow(0)
                                reviewCardStack.syncFromList()
                                event.accepted = true
                            } else if (event.key === Qt.Key_End) {
                                fileList.positionViewAtEnd()
                                root.selectProxyRow(fileList.count - 1)
                                reviewCardStack.syncFromList()
                                event.accepted = true
                            }
                        }
                        ScrollBar.vertical: ScrollBar {
                            policy: ScrollBar.AsNeeded
                            background: Rectangle { color: root.th.surfaceSubtle; radius: width / 2 }
                            contentItem: Rectangle { color: root.th.borderStrong; radius: width / 2 }
                        }

                        delegate: Rectangle {
                            id: fileRow
                            width: fileList.width
                            readonly property bool isCurrentRow: index === root.currentProxyIndex
                            property bool expanded: root.isRowExpanded(path)
                            property int baseHeight: 64
                            property int detailGap: expanded && checkTotal > 0 ? root.th.gapS : 0
                            property int detailHeight: expanded ? detailsViewport.implicitHeight + detailGap : 0
                            height: baseHeight + detailHeight
                            color: isCurrentRow ? root.th.brandSoft : (rowMouse.containsMouse ? root.th.surfaceHover : "transparent")
                            focus: isCurrentRow
                            clip: true
                            Behavior on height {
                                NumberAnimation { duration: 190; easing.type: Easing.InOutCubic }
                            }

                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: root.th.border }
                            Rectangle { visible: fileRow.isCurrentRow; width: 3; height: parent.height; color: statusKind === "bad" ? root.th.badFg : root.th.brand }
                            RowLayout {
                                id: fileRowHeader
                                z: 3
                                anchors { left: parent.left; right: parent.right; top: parent.top }
                                height: fileRow.baseHeight
                                anchors.leftMargin: root.th.gapL
                                anchors.rightMargin: root.th.gapL + fileCard.scrollBarReserve
                                spacing: root.th.gapM
                                Text { Layout.preferredWidth: fileCard.colPartW; text: partNo; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; elide: Text.ElideRight }
                                Text { Layout.preferredWidth: fileCard.colVerW; text: version; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
                                Text { Layout.fillWidth: true; text: fileName; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; elide: Text.ElideMiddle }
                                Pill { Layout.minimumWidth: fileCard.colStatusMinW; th: root.th; kind: statusKind; label: statusText }
                                Text {
                                    Layout.preferredWidth: fileCard.colCheckW
                                    visible: fileCard.width >= 760
                                    text: "共 " + checkTotal + " 项 / 异常 " + issueTotal + " 项"
                                    color: fileRow.isCurrentRow ? root.th.textPrimary : root.th.textSecondary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsCaption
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
                                        radius: root.th.radiusControl
                                        color: toggleMouse.containsMouse || fileRow.expanded ? root.th.brandSoft : root.th.surfaceSubtle
                                        border.width: toggleMouse.containsMouse || fileRow.expanded ? 1 : 0
                                        border.color: root.th.brand
                                    }
                                    Text {
                                        anchors.centerIn: parent
                                        text: "›"
                                        color: toggleMouse.containsMouse || fileRow.expanded ? root.th.brandStrong : root.th.textPrimary
                                        font.family: root.th.fontFamily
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
                                            root.toggleRowExpanded(path, index)
                                        }
                                    }
                                    Keys.onReturnPressed: root.toggleRowExpanded(path, index)
                                    Keys.onSpacePressed: root.toggleRowExpanded(path, index)
                                }
                            }
                            Item {
                                id: detailsViewport
                                anchors { left: parent.left; right: parent.right; top: fileRowHeader.bottom }
                                anchors.leftMargin: root.th.gapL
                                anchors.rightMargin: root.th.gapL
                                height: expanded ? implicitHeight : 0
                                implicitHeight: detailsColumn.implicitHeight + root.th.gapS + root.th.gapM
                                clip: true
                                opacity: expanded ? 1 : 0
                                Behavior on height { NumberAnimation { duration: 190; easing.type: Easing.InOutCubic } }
                                Behavior on opacity { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
                                Column {
                                    id: detailsColumn
                                    y: root.th.gapS
                                    width: parent.width
                                    spacing: root.th.gapS
                                    Repeater {
                                        model: details
                                        delegate: RowLayout {
                                            width: detailsColumn.width
                                            spacing: root.th.gapS
                                            Pill { Layout.preferredWidth: 74; th: root.th; kind: modelData.verdictKind; label: modelData.verdict }
                                            Column {
                                                Layout.fillWidth: true
                                                spacing: 2
                                                Text { width: parent.width; text: modelData.name; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true; wrapMode: Text.WordWrap }
                                                Text { width: parent.width; text: modelData.evidence || "—"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; wrapMode: Text.WordWrap }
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
                                    root.selectProxyRow(index)
                                    if (statusKind === "bad" || statusKind === "warn")
                                        root.previewRowRequested()
                                    else
                                        root.previewCloseRequested()
                                }
                            }
                            // 210ms 略晚于行展开的 190ms 高度动画，确保展开明细完全落位后再滚入视口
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
                                root.selectProxyRow(index)
                                if (statusKind === "bad" || statusKind === "warn")
                                    root.previewRowRequested()
                                else
                                    root.previewCloseRequested()
                            }
                            Keys.onSpacePressed: {
                                root.selectProxyRow(index)
                                if (statusKind === "bad" || statusKind === "warn")
                                    root.previewRowRequested()
                                else
                                    root.previewCloseRequested()
                            }
                        }

                        Text {
                            anchors.centerIn: parent
                            visible: fileList.count === 0 && !root.showScanProgress
                            text: root.statusFilter !== "" ? "当前筛选下没有匹配文件" : "尚未扫描"
                            color: root.th.textTertiary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsBody
                        }
                    }

                    ReviewCardStack {
                        id: reviewCardStack
                        anchors { left: parent.left; right: parent.right; top: parent.top }
                        z: 5
                        th: root.th
                        listView: fileList
                        fileData: root.filteredFileData
                        currentIndex: root.currentProxyIndex
                        statusFilter: root.statusFilter
                        scrollBarReserve: fileCard.scrollBarReserve
                        colPartW: fileCard.colPartW
                        colVerW: fileCard.colVerW
                        colStatusMinW: fileCard.colStatusMinW
                        colCheckW: fileCard.colCheckW
                        enabled: root.activePage && !root.showScanProgress && (!root.api || !root.api.scanning)
                        onCardActivated: {
                            root.selectProxyRow(rowIndex)
                            fileList.forceActiveFocus()
                        }
                        onScrollTopRequested: fileList.forceActiveFocus()
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 48
                    Layout.leftMargin: root.th.gapL
                    Layout.rightMargin: root.th.gapL
                    Text {
                        Layout.fillWidth: true
                        text: root.api ? root.api.summary : ""
                        color: root.th.textSecondary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsBodySmall
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }
}
