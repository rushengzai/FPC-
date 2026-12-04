import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"

ModalDialog {
    id: root
    property var api

    preferredWidth: 720
    closePolicy: Popup.CloseOnEscape
    property var features: [
        {
            icon: "01",
            title: "工程资料全项自检",
            text: "批量扫描 DXF、Gerber 与钻孔文件，自动核查实心、整板、重线、镜像、打散、阵列缺图、连接位及 250 / 260 mm 板宽。"
        },
        {
            icon: "02",
            title: "按需矢量预览",
            text: "扫描阶段不再阻塞出图，点开即后台加载矢量画布，支持无级缩放、拖拽平移、深浅底色与全屏查看。"
        },
        {
            icon: "03",
            title: "自动拼版与导出",
            text: "支持单件 DXF 按默认拼满、指定高度或指定数量排布，可设间距、余量与镜像，预览确认后覆盖导出。"
        },
        {
            icon: "04",
            title: "复核交互与主题升级",
            text: "重构文件复核工作区，支持状态筛选、堆叠复核视图与键盘切行，并提供浅色与深色双主题切换。"
        }
    ]
    contentItem: ColumnLayout {
        spacing: root.th.gapL
        ColumnLayout {
            Layout.fillWidth: true
            spacing: root.th.gapXs
            Text {
                Layout.fillWidth: true
                text: "欢迎使用 鑫盈通达 FPC 工程自检工具"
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
                            Text {
                                Layout.fillWidth: true
                                text: modelData.title
                                color: root.th.textPrimary
                                font.family: root.th.fontFamily
                                font.pixelSize: root.th.fsBody
                                font.bold: true
                                wrapMode: Text.WordWrap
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
