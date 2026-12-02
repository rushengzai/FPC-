import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components"

Dialog {
    id: root
    property QtObject th
    property var api
    property real hostWidth: 1360

    modal: true
    focus: true
    width: Math.min(720, hostWidth - th.gap2Xl * 2)
    height: 520
    anchors.centerIn: parent
    closePolicy: Popup.CloseOnEscape
    property var features: [
        { icon: "01", title: "批量扫描与结果复核", text: "扫描目录中的 DXF、Gerber、钻孔文件，并集中复核异常结果。" },
        { icon: "02", title: "DXF 工程检查", text: "实心、整板、重线、镜像、文字打散、阵列缺图。" },
        { icon: "03", title: "GKO 与连接位检查", text: "按单 PCS 或连片模式检查连接位，GKO 必须整板导出。" },
        { icon: "04", title: "订单板宽检查", text: "默认 250 mm，特殊订单可选择 260 mm，按定位孔中心距计算。" }
    ]
    background: Rectangle {
        color: root.th.surface
        border.width: 1
        border.color: root.th.borderStrong
        radius: root.th.radiusCard
    }
    contentItem: ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th.gapXl
        spacing: root.th.gapM
        Text {
            text: "欢迎使用 鑫盈通达 FPC 工程自检工具"
            color: root.th.textPrimary
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsPageTitle
            font.bold: true
        }
        Text {
            text: "本版本功能介绍 · v" + (root.api ? root.api.appVersion : "")
            color: root.th.textSecondary
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsBodySmall
        }
        GridLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            columns: 2
            columnSpacing: root.th.gapM
            rowSpacing: root.th.gapM
            Repeater {
                model: root.features
                delegate: Card {
                    th: root.th
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 120
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: root.th.gapL
                        spacing: root.th.gapM
                        Rectangle {
                            Layout.preferredWidth: 36
                            Layout.preferredHeight: 36
                            radius: 18
                            color: root.th.brandSoft
                            Text { anchors.centerIn: parent; text: modelData.icon; color: root.th.brand; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignVCenter
                            spacing: root.th.gapXs
                            Text { Layout.fillWidth: true; text: modelData.title; color: root.th.textPrimary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall; font.bold: true; wrapMode: Text.WordWrap }
                            Text { Layout.fillWidth: true; text: modelData.text; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; wrapMode: Text.WordWrap }
                        }
                    }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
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
