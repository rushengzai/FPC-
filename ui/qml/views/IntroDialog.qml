import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"

ModalDialog {
    id: root
    property var api
    property bool genericEdition: false

    preferredWidth: 720
    closePolicy: Popup.CloseOnEscape
    property var features: [
        {
            icon: "01",
            badge: "新增",
            title: root.genericEdition ? "通用 MI 模板与流程卡模块" : "全新 MI 流程卡模块",
            text: root.genericEdition
                ? "支持导入企业自有 .xlsx / .xlsm / .xls 模板，通过可视化点选单元格配置动态表单并按原模板样式导出 Excel。"
                : "替代手工 Excel 模板，支持向导新建、多型号共用与 BOM 选型自动合成工序及辅料 LOT 卡，一键导出 A4 印刷级四表 Excel。"
        },
        {
            icon: "02",
            badge: "新增",
            title: "工艺排版与离线交接",
            text: "主件流程支持拖拽排序、全屏说明与选中文字左/中/右对齐；支持官方工艺库与单份 MI 文件离线交接，跨库缺料自动保留提醒。"
        },
        {
            icon: "03",
            badge: "",
            title: "工程资料全项自检与矢量预览",
            text: "批量扫描 DXF、Gerber 与钻孔资料，自动核查实心、整板、重线、镜像、打散、缺图、连接位及 250 / 260 mm 板宽，支持按需加载矢量画布与全屏查看。"
        },
        {
            icon: "04",
            badge: "",
            title: "自动拼版与复核体验",
            text: "支持单件 DXF 按默认拼满、指定高度或指定数量排布并覆盖导出；复核区提供状态筛选、堆叠视图、键盘切行及深浅双主题切换。"
        }
    ]
    contentItem: ColumnLayout {
        spacing: root.th.gapL
        ColumnLayout {
            Layout.fillWidth: true
            spacing: root.th.gapXs
            Text {
                Layout.fillWidth: true
                text: root.genericEdition ? "欢迎使用 FPC 工程自检工具（通用版）" : "欢迎使用 鑫盈通达 FPC 工程自检工具"
                color: root.th.textPrimary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsPageTitle
                font.bold: true
            }
            Text {
                Layout.fillWidth: true
                text: "版本功能与更新 · v" + (root.api ? root.api.appVersion : "")
                color: root.th.textSecondary
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
            }
        }
        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: root.th.gapM
            rowSpacing: root.th.gapM
            Repeater {
                model: root.features
                delegate: Card {
                    th: root.th
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 128
                    implicitHeight: cardRow.implicitHeight + root.th.gapL * 2
                    RowLayout {
                        id: cardRow
                        anchors.fill: parent
                        anchors.margins: root.th.gapL
                        spacing: root.th.gapM
                        Rectangle {
                            Layout.preferredWidth: 36
                            Layout.preferredHeight: 36
                            Layout.alignment: Qt.AlignTop
                            radius: 18
                            color: root.th.brandSoft
                            Text {
                                anchors.centerIn: parent
                                text: modelData.icon
                                color: root.th.brand
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsCaption
                                font.bold: true
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignTop
                            spacing: root.th.gapXs
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: root.th.gapS
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.title
                                    color: root.th.textPrimary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBody
                                    font.bold: true
                                    wrapMode: Text.WordWrap
                                }
                                Pill {
                                    visible: !!modelData.badge
                                    Layout.alignment: Qt.AlignTop
                                    th: root.th
                                    kind: "ok"
                                    label: modelData.badge || ""
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.text
                                color: root.th.textSecondary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsCaption
                                lineHeight: 1.4
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: root.th.gapXs
            Item { Layout.fillWidth: true }
            AppButton {
                th: root.th
                primary: true
                text: "开始使用"
                onClicked: {
                    if (root.api)
                        root.api.markIntroSeen()
                    root.close()
                }
            }
        }
    }
}
