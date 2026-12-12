import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import Qt.labs.settings 1.0
import "components"
import "views"

/* 主窗口壳：通过 bridge、fileModel、filteredFileModel 与 checkModel 协调文件复核、自动拼版、预览抽屉与全局弹窗。 */
ApplicationWindow {
    id: win
    readonly property int availScreenW: Screen.desktopAvailableWidth > 0 ? Screen.desktopAvailableWidth : 1360
    readonly property int availScreenH: Screen.desktopAvailableHeight > 0 ? Screen.desktopAvailableHeight : 860

    width: 1360
    height: 860
    minimumWidth: Math.min(1120, Math.max(880, availScreenW - 32))
    minimumHeight: Math.min(720, Math.max(560, availScreenH - 64))
    visible: true
    title: (miApi && miApi.isGenericEdition) ? "FPC 工程自检工具 · 通用 MI 版" : "鑫盈通达 FPC 工程自检工具"
    color: th.bg

    // 启动时按当前屏幕逻辑可用区（已折算系统 DPI 缩放）钳位初始尺寸并居中，
    // 仅执行一次，避免拖动到副屏或手动调整窗口大小时被绑定强行覆盖。
    Component.onCompleted: {
        if (Screen.desktopAvailableWidth <= 0 || Screen.desktopAvailableHeight <= 0)
            return
        var targetW = Math.max(minimumWidth, Math.min(1360, availScreenW - 48))
        var targetH = Math.max(minimumHeight, Math.min(860, availScreenH - 64))
        win.width = targetW
        win.height = targetH
        win.x = Math.max(0, Math.round((availScreenW - targetW) / 2))
        win.y = Math.max(0, Math.round((availScreenH - targetH - 32) / 2))
    }

    Settings {
        id: userSettings
        category: "appearance"
        property bool darkMode: false
        property bool previewDarkBackground: true
    }
    Theme { id: th; dark: userSettings.darkMode }
    property QtObject theme: th
    // 直接绑定上下文属性，避免启动首帧出现 null 绑定 TypeError
    readonly property var api: bridge
    readonly property var miApi: miBridge
    readonly property var fileData: fileModel
    readonly property var filteredFileData: filteredFileModel
    readonly property var checkData: checkModel
    property bool backgroundMode: false
    property int activePage: 0
    property bool scanProgressHolding: false

    // 统一驱动文件复核页整体右避让（避免非模态抽屉截断顶部筛选卡与表头）
    property real reviewPreviewReserve: previewDrawer.requested ? previewDrawer.width + th.gapL : 0
    Behavior on reviewPreviewReserve {
        NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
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

    function openVectorFullscreen(sceneKey, revision) {
        if (!sceneKey)
            return
        previewFullScreen.sceneKey = sceneKey
        previewFullScreen.sceneRevision = revision
        previewFullScreen.open()
    }

    // 扫描结束后的进度条收起节奏：
    // - 正常完成：等待花枝绽放 onFinaleFinished 后再短驻 300ms 收起；
    // - 取消扫描：定格提示 1000ms 后收起；
    // - scanHoldFallbackTimer（2600ms）：防止动画未触发 finaleFinished 时进度条永久滞留。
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
                            color: (win.miApi && win.miApi.isGenericEdition) ? th.brandSoft : th.surface
                            border.width: 1
                            border.color: (win.miApi && win.miApi.isGenericEdition) ? th.brandLine : th.border
                            Image {
                                anchors.fill: parent
                                anchors.margins: 2
                                visible: !(win.miApi && win.miApi.isGenericEdition)
                                source: "../../assets/logo_xytd_small.png"
                                fillMode: Image.PreserveAspectFit
                                smooth: true
                            }
                            Text {
                                anchors.centerIn: parent
                                visible: !!(win.miApi && win.miApi.isGenericEdition)
                                text: "FPC"
                                color: th.brandStrong
                                font.family: th.fontFamily
                                font.pixelSize: th.fsBodySmall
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
                                text: (win.miApi && win.miApi.isGenericEdition) ? "通用 MI 工艺版" : "鑫盈通达"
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
                        NavButton {
                            th: win.theme
                            text: "MI 流程卡"
                            iconKind: "mi"
                            active: win.activePage === 2
                            onClicked: win.activePage = 2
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

                    ReviewPage {
                        id: reviewPage
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        th: win.theme
                        api: win.api
                        fileData: win.fileData
                        filteredFileData: win.filteredFileData
                        darkMode: userSettings.darkMode
                        activePage: win.activePage === 0
                        reviewPreviewReserve: win.reviewPreviewReserve
                        showScanProgress: win.showScanProgress
                        scanVisualProgress: win.scanVisualProgress
                        scanVisualIndeterminate: win.scanVisualIndeterminate
                        scanVisualCancelled: win.scanVisualCancelled
                        scanVisualStage: win.scanVisualStage
                        onToggleDarkMode: win.setDarkMode(nextDark, originItem)
                        onPreviewRowRequested: previewDrawer.syncToCurrent()
                        onPreviewCloseRequested: previewDrawer.close()
                        onFinaleFinished: {
                            if (win.showScanProgress) {
                                scanHoldFallbackTimer.stop()
                                scanHoldTimer.restart()
                            }
                        }
                    }

                    NestingPage {
                        th: win.theme
                        api: win.api
                        darkMode: userSettings.darkMode
                        darkBackground: userSettings.previewDarkBackground
                        onToggleDarkMode: win.setDarkMode(nextDark, originItem)
                        onToggleBackground: userSettings.previewDarkBackground = !userSettings.previewDarkBackground
                        onOpenVectorFullscreen: win.openVectorFullscreen(sceneKey, revision)
                        onRequestExportConfirm: nestingConfirm.open()
                    }

                    MiPage {
                        th: win.theme
                        miApi: win.miApi
                        hostWidth: win.width
                        hostHeight: win.height
                        darkMode: userSettings.darkMode
                        onToggleDarkMode: win.setDarkMode(nextDark, originItem)
                        onToastRequested: toast.show(message)
                    }
                }
            }
        }
    }

    // 放在 mainViewport 之后的同级 z:0 透明监听器：因位于其后绘制顺序而在主工作区之上，
    // 但位于非模态 PreviewDrawer 之下；通过 propagateComposedEvents + mouse.accepted=false
    // 放行点击，同时在点中文件列表以外的空白区域时自动收起预览抽屉。
    MouseArea {
        id: previewOutsideDismiss
        anchors.fill: parent
        z: 0
        visible: previewDrawer.requested
        enabled: visible
        propagateComposedEvents: true
        onClicked: {
            if (!reviewPage.isPointInFileList(previewOutsideDismiss, mouse.x, mouse.y))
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

    ModalDialog {
        id: nestingConfirm
        th: win.theme
        hostWidth: win.width
        preferredWidth: 440
        contentItem: ColumnLayout {
            spacing: th.gapM
            Text {
                Layout.fillWidth: true
                text: "确认覆盖导出"
                color: th.textPrimary
                font.family: th.fontFamily
                font.pixelSize: th.fsSection
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "将覆盖原文件：\n" + (api ? api.nestingSource : "") + "\n\n" + (api ? api.nestingResultText : "")
                color: th.textSecondary
                font.family: th.fontFamily
                font.pixelSize: th.fsBody
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: th.gapS
                spacing: th.gapS
                Item { Layout.fillWidth: true }
                AppButton { th: win.theme; text: "取消"; onClicked: nestingConfirm.close() }
                AppButton {
                    th: win.theme
                    primary: true
                    text: "确认覆盖"
                    onClicked: {
                        nestingConfirm.close()
                        if (api)
                            api.exportNesting()
                    }
                }
            }
        }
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
        genericEdition: !!(win.miApi && win.miApi.isGenericEdition)
        hostWidth: win.width
    }

    Timer {
        id: introOpenTimer
        interval: 0
        repeat: false
        running: !!api && api.introAvailable && !win.backgroundMode
        onTriggered: if (api.introAvailable && !win.backgroundMode) introDialog.open()
    }

    ThemeRippleOverlay {
        id: themeRipple
        th: win.theme
        sourceViewport: mainViewport
        hostContentItem: win.contentItem
        applyDarkMode: function(nextDark) { userSettings.darkMode = nextDark }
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
                reviewPage.resetProgress()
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

    Connections {
        target: miApi
        function onErrorOccurred(message) { toast.show(message) }
    }
}
