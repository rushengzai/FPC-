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
    width: Math.min(560, hostWidth - th.gap2Xl * 2)
    height: 360
    anchors.centerIn: parent
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onOpened: {
        if (!api)
            return
        settingsPath.text = api.settingsDefaultPath
        notifySelect.currentIndex = api.settingsNotifyIndex
        autostartCheck.checked = api.settingsAutoStart
    }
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
            text: "设置"
            color: root.th.textPrimary
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsSection
            font.bold: true
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: root.th.gapXs
            Text { text: "默认扫描路径"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
            RowLayout {
                Layout.fillWidth: true
                spacing: root.th.gapS
                InputField {
                    id: settingsPath
                    Layout.fillWidth: true
                    th: root.th
                    placeholderText: "输入或选择默认扫描路径"
                }
                AppButton { th: root.th; text: "浏览"; onClicked: if (root.api) root.api.browseDefaultScanDir() }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapM
            Text { text: "通知方式"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsBodySmall }
            ComboBox {
                id: notifySelect
                Layout.preferredWidth: 180
                model: ["托盘气泡提醒", "弹窗提醒", "不提醒"]
                font.family: root.th.fontFamily
                font.pixelSize: root.th.fsBodySmall
            }
            Item { Layout.fillWidth: true }
        }
        CheckBox {
            id: autostartCheck
            text: "开机自动启动（托盘常驻）"
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsBodySmall
            contentItem: Text {
                leftPadding: autostartCheck.indicator.width + root.th.gapS
                text: autostartCheck.text
                color: root.th.textPrimary
                font: autostartCheck.font
                verticalAlignment: Text.AlignVCenter
            }
        }
        Text {
            Layout.fillWidth: true
            text: "出货方式和订单板宽在文件复核页按本轮扫描条件设置。"
            color: root.th.textTertiary
            font.family: root.th.fontFamily
            font.pixelSize: root.th.fsCaption
            wrapMode: Text.WordWrap
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS
            Item { Layout.fillWidth: true }
            AppButton { th: root.th; text: "取消"; onClicked: root.close() }
            AppButton {
                th: root.th
                primary: true
                text: "保存"
                onClicked: {
                    if (root.api && root.api.saveSettings(settingsPath.text, notifySelect.currentIndex, autostartCheck.checked))
                        root.close()
                }
            }
        }
    }
    Connections {
        target: root.api
        function onSettingsDefaultPathChanged() {
            if (!settingsPath.activeFocus && root.api)
                settingsPath.text = root.api.settingsDefaultPath
        }
    }
}
