import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import QtQuick.Window 2.15
import QtGraphicalEffects 1.15
import "components"

/* 主界面。视觉规则全部取自 Theme.qml；
   数据与命令来自 context property: bridge / fileModel / checkModel。
   改版时只动这个文件与 components，不要碰 ui/qml_bridge。 */
ApplicationWindow {
    id: win
    width: 1342
    height: 900
    minimumWidth: 1120
    minimumHeight: 720
    visible: true
    title: "鑫盈通达 FPC 工程自检工具"
    color: th.bg

    Theme { id: th }
    property QtObject theme: th

    /* PySide2 的 context property 在绑定首次求值时尚未完成包装，
     * 因此在这里延迟挂载：Component.onCompleted 赋值后，所有 api.* 绑定重新求值。
     * 视图层只依赖 api / fileData / checkData 三个入口。 */
    property var api: null
    property var fileData: null
    property var checkData: null

    Component.onCompleted: {
        api = bridge
        fileData = fileModel
        checkData = checkModel
    }

    // ------------------------------------------------------------ 顶栏
    Rectangle {
        id: topbar
        anchors { left: parent.left; right: parent.right; top: parent.top }
        height: 56
        color: th.brandStrong

        Rectangle {
            id: logoBox
            x: th.gapXl; anchors.verticalCenter: parent.verticalCenter
            width: 34; height: 34; radius: 8; color: "#FFFFFF"
            Text {
                anchors.centerIn: parent; text: "XY"
                color: th.brand; font.family: th.fontFamily
                font.pixelSize: 12; font.bold: true
            }
        }
        Text {
            x: logoBox.x + logoBox.width + 14
            anchors.verticalCenter: parent.verticalCenter
            text: "FPC 工程自检"
            color: "#FFFFFF"; font.family: th.fontFamily
            font.pixelSize: 16; font.bold: true
        }
        Rectangle {
            x: logoBox.x + logoBox.width + 132
            anchors.verticalCenter: parent.verticalCenter
            width: 1; height: 18; color: "#4A7488"
        }
        Text {
            x: logoBox.x + logoBox.width + 148
            anchors.verticalCenter: parent.verticalCenter
            text: "鑫盈通达"
            color: "#A9C4D2"; font.family: th.fontFamily; font.pixelSize: 13
        }
        Row {
            anchors { right: parent.right; rightMargin: th.gapXl; verticalCenter: parent.verticalCenter }
            spacing: th.gapS
            Rectangle {
                width: 7; height: 7; radius: 4; color: "#7FD8BC"
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: api.scanning ? "扫描中" : "手动扫描"
                color: "#E8F1F6"; font.family: th.fontFamily; font.pixelSize: 13
            }
        }
    }

    // ------------------------------------------------------------ 页面标题
    Text {
        id: pageTitle
        anchors { left: parent.left; leftMargin: th.gapXl; top: topbar.bottom; topMargin: 22 }
        text: "文件复核"
        color: th.textPrimary; font.family: th.fontFamily
        font.pixelSize: th.fsPageTitle; font.bold: true
    }
    Text {
        anchors { right: parent.right; rightMargin: th.gapXl; baseline: pageTitle.baseline }
        text: "逐料号复核"
        color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption
    }

    // ------------------------------------------------------------ 控制区
    Card {
        id: controlCard
        th: win.theme
        anchors { left: parent.left; right: parent.right; top: pageTitle.bottom; topMargin: th.gapL }
        anchors.leftMargin: th.gapXl; anchors.rightMargin: th.gapXl
        height: 86

        Row {
            anchors { left: parent.left; leftMargin: th.gapL; verticalCenter: parent.verticalCenter }
            spacing: th.gapL

            Column {
                spacing: 6
                Text { text: "扫描目录"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                Row {
                    spacing: th.gapS
                    Rectangle {
                        width: 470; height: 34; radius: th.radiusControl
                        color: "#FFFFFF"; border.width: 1; border.color: th.borderStrong
                        Text {
                            x: 11; anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - 22; elide: Text.ElideLeft
                            text: api.scanDir || "（未选择扫描目录）"
                            color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBody
                        }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: api.browseScanDir() }
                    }
                    AppButton { th: win.theme; text: "浏览…"; onClicked: api.browseScanDir() }
                }
            }

            Column {
                spacing: 6
                Text { text: "出货方式"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                Select {
                    th: win.theme
                    model: ["连片出货", "单 PCS 出货"]
                    currentIndex: api.shippingMode === "single" ? 1 : 0
                    onActivated: api.shippingMode = currentIndex === 1 ? "single" : "panel"
                }
            }
            Column {
                spacing: 6
                Text { text: "订单板宽"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                Select {
                    th: win.theme
                    model: ["250 mm", "260 mm"]
                    currentIndex: api.boardWidth > 255 ? 1 : 0
                    onActivated: api.boardWidth = currentIndex === 1 ? 260 : 250
                }
            }
            Column {
                spacing: 6
                Text { text: "时间范围"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsCaption; font.bold: true }
                Select {
                    th: win.theme
                    model: ["全部文件", "近 7 天", "近 30 天"]
                    currentIndex: api.timeRange === 7 ? 1 : (api.timeRange === 30 ? 2 : 0)
                    onActivated: api.timeRange = currentIndex === 1 ? 7 : (currentIndex === 2 ? 30 : 0)
                }
            }
        }
    }

    AppButton {
        th: win.theme; primary: true; enabled: !api.scanning
        text: api.scanButtonText
        anchors { right: parent.right; rightMargin: th.gapXl; verticalCenter: controlCard.verticalCenter }
        implicitWidth: 104
        onClicked: api.startScan()
    }

    // ------------------------------------------------------------ 分栏
    Item {
        id: split
        anchors {
            left: parent.left; right: parent.right; top: controlCard.bottom
            leftMargin: th.gapXl; rightMargin: th.gapXl; topMargin: th.gapL
            bottom: footer.top; bottomMargin: th.gapM
        }

        // ---- 左：文件清单
        Card {
            id: leftCard
            th: win.theme
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
            width: (parent.width - th.gapL) * 0.545

            Text {
                x: th.gapL; y: 15; text: "文件清单"
                color: th.textPrimary; font.family: th.fontFamily
                font.pixelSize: th.fsSection; font.bold: true
            }
            Text {
                anchors { right: parent.right; rightMargin: th.gapL; top: parent.top; topMargin: 19 }
                text: api.scannedAt ? "本轮扫描 " + api.scannedAt : "尚未扫描"
                color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption
            }
            Text {
                x: th.gapL; y: 44
                text: "当前料号"
                color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall
            }
            Text {
                x: th.gapL + 66; y: 44
                text: api.currentBreadcrumb || "—"
                color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true
            }

            Row {
                x: th.gapL; y: 68; spacing: 7
                Pill { th: win.theme; kind: "ok"; label: api.countOk + " 合格" }
                Pill { th: win.theme; kind: "bad"; label: api.countBad + " 不合格" }
                Pill { th: win.theme; kind: "warn"; label: api.countWarn + " 待复核"; visible: api.countWarn > 0 }
                Pill { th: win.theme; kind: "na"; label: api.countNa + " 不适用"; visible: api.countNa > 0 }
            }

            Rectangle {
                id: condBar
                x: th.gapL; y: 100; width: parent.width - th.gapL * 2; height: 30
                radius: th.radiusControl; color: th.surfaceAlt
                border.width: 1; border.color: th.border
                Text {
                    x: 10; anchors.verticalCenter: parent.verticalCenter
                    text: "本轮条件 · " + (api.shippingMode === "single" ? "单 PCS 出货" : "连片出货")
                          + " · 订单板宽 " + api.boardWidth + " mm · "
                          + (api.timeRange === 0 ? "全部时间" : "近 " + api.timeRange + " 天")
                    color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsMicro + 1
                }
            }

            // 表头
            Rectangle {
                id: thead
                y: 144; width: parent.width; height: 36; color: th.surfaceAlt
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                Text { x: th.gapL; anchors.verticalCenter: parent.verticalCenter; text: "料号"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                Text { x: th.gapL + 92; anchors.verticalCenter: parent.verticalCenter; text: "版本"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                Text { x: th.gapL + 144; anchors.verticalCenter: parent.verticalCenter; text: "文件名"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                Text { x: th.gapL + 352; anchors.verticalCenter: parent.verticalCenter; text: "状态"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                Text { x: th.gapL + 430; anchors.verticalCenter: parent.verticalCenter; text: "问题摘要"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
            }

            ListView {
                id: fileList
                anchors { left: parent.left; right: parent.right; top: thead.bottom; bottom: parent.bottom }
                clip: true
                model: fileData
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                delegate: Rectangle {
                    width: fileList.width
                    height: 62
                    color: index === api.currentIndex ? th.brandSoft : "transparent"
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                    Rectangle {
                        visible: index === api.currentIndex
                        width: 3; height: parent.height; color: th.brand
                    }
                    Text { x: th.gapL; y: 11; text: partNo; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                    Text { x: th.gapL + 92; y: 11; text: version; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                    Text {
                        x: th.gapL + 144; y: 11; width: 196
                        text: fileName; elide: Text.ElideMiddle
                        color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall
                    }
                    Pill {
                        x: th.gapL + 352; y: 10
                        th: win.theme; kind: statusKind; label: statusText
                    }
                    Text {
                        x: th.gapL + 430; y: 9
                        width: parent.width - th.gapL - 440
                        text: summary
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        color: index === api.currentIndex ? th.textPrimary : th.textSecondary
                        font.family: th.fontFamily; font.pixelSize: th.fsBodySmall
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: api.selectRow(index)
                    }
                }

                Text {
                    anchors.centerIn: parent
                    visible: fileList.count === 0
                    text: api.scanning ? "正在扫描…" : "尚未扫描"
                    color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsBody
                }
            }
        }

        // ---- 右：详情
        Card {
            id: rightCard
            th: win.theme
            anchors {
                left: leftCard.right; leftMargin: th.gapL
                right: parent.right; top: parent.top; bottom: parent.bottom
            }

            Text {
                x: th.gapL; y: 19; text: "当前文件"
                color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsCaption
            }
            Row {
                anchors { right: parent.right; rightMargin: th.gapL; top: parent.top; topMargin: 12 }
                spacing: th.gapS
                AppButton { th: win.theme; text: "在文件夹中定位"; enabled: api.hasSelection; onClicked: api.openInFolder() }
                AppButton { th: win.theme; text: "全屏查看"; enabled: api.hasSelection }
            }
            Text {
                id: detailTitle
                x: th.gapL; y: 42
                width: parent.width - th.gapL * 2
                text: api.currentTitle
                elide: Text.ElideMiddle
                color: th.textPrimary; font.family: th.fontFamily
                font.pixelSize: th.fsCardTitle; font.bold: true
            }

            // 预览区
            Rectangle {
                id: previewBox
                x: th.gapL; y: 76
                width: parent.width - th.gapL * 2
                height: 236
                radius: 10
                color: "#102A3A"
                clip: true

                Image {
                    id: previewImage
                    anchors.fill: parent
                    anchors.margins: 8
                    source: api.previewSource
                    fillMode: Image.PreserveAspectFit
                    visible: api.previewSource !== ""
                    asynchronous: true
                }
                Text {
                    anchors.centerIn: parent
                    visible: api.previewSource === ""
                    text: api.hasSelection ? "该文件没有预览图" : "点击异常文件，这里显示浏览图"
                    color: "#7FA6B8"; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall
                }
                Text {
                    anchors { left: parent.left; bottom: parent.bottom; margins: 10 }
                    visible: api.hasSelection
                    text: api.currentStatusText
                    color: th.fg(api.currentStatusKind)
                    font.family: th.fontFamily; font.pixelSize: th.fsMicro + 1; font.bold: true
                }
            }

            // 检查项
            Rectangle {
                id: checkHead
                y: 326; width: parent.width; height: 34; color: th.surfaceAlt
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                Text { x: th.gapL; anchors.verticalCenter: parent.verticalCenter; text: "检查项"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                Text { x: th.gapL + 108; anchors.verticalCenter: parent.verticalCenter; text: "结论"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
                Text { x: th.gapL + 190; anchors.verticalCenter: parent.verticalCenter; text: "判定依据 / 未执行原因"; color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall; font.bold: true }
            }

            ListView {
                id: checkList
                anchors { left: parent.left; right: parent.right; top: checkHead.bottom; bottom: parent.bottom }
                clip: true
                model: checkData
                boundsBehavior: Flickable.StopAtBounds
                delegate: Rectangle {
                    width: checkList.width; height: 46
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: th.border }
                    Text { x: th.gapL; y: 13; text: name; color: th.textPrimary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall }
                    Pill { x: th.gapL + 108; y: 12; th: win.theme; kind: verdictKind; label: verdict }
                    Text {
                        x: th.gapL + 190; y: 13
                        width: parent.width - th.gapL - 200
                        text: evidence; elide: Text.ElideRight
                        color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: checkList.count === 0
                    text: api.hasSelection ? "无检查明细" : ""
                    color: th.textTertiary; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall
                }
            }
        }
    }

    // ------------------------------------------------------------ 底栏
    Item {
        id: footer
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 60

        Text {
            anchors { left: parent.left; leftMargin: th.gapXl; verticalCenter: parent.verticalCenter }
            text: api.summary
            color: th.textSecondary; font.family: th.fontFamily; font.pixelSize: th.fsBody
        }
        AppButton {
            th: win.theme
            text: "下一个异常文件 →"
            anchors { right: parent.right; rightMargin: th.gapXl; verticalCenter: parent.verticalCenter }
            enabled: api.totalFiles > 0
            onClicked: api.nextAbnormal()
        }
    }

    // ------------------------------------------------------------ 提示条
    Rectangle {
        id: toast
        property string message: ""
        anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 76 }
        width: toastText.implicitWidth + 32
        height: 36
        radius: 8
        color: "#1B2F3A"
        opacity: message ? 0.94 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }

        Text {
            id: toastText
            anchors.centerIn: parent
            text: toast.message
            color: "#FFFFFF"; font.family: th.fontFamily; font.pixelSize: th.fsBodySmall
        }
        Timer {
            id: toastTimer
            interval: 2600
            onTriggered: toast.message = ""
        }
        function show(text) {
            toast.message = text
            toastTimer.restart()
        }
    }

    Connections {
        target: api
        function onErrorOccurred(message) { toast.show(message) }
        function onNoticeOccurred(message) { toast.show(message) }
    }
}
