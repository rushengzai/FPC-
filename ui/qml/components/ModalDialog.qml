import QtQuick 2.15
import QtQuick.Controls 2.15

/* 统一模态弹窗壳（遵循 design.md：20px 圆角、白色/深色表面、1px 描边与半透明遮罩），
   供 SettingsDialog、IntroDialog 与导出确认弹窗复用。 */
Popup {
    id: root
    property QtObject th
    property real hostWidth: 1360
    property real preferredWidth: 560

    modal: true
    focus: true
    padding: th ? th.gapXl : 24
    width: Math.min(preferredWidth, Math.max(320, hostWidth - (th ? th.gap2Xl * 2 : 64)))
    anchors.centerIn: parent
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    Overlay.modal: Rectangle {
        color: root.th ? Qt.rgba(root.th.overlay.r, root.th.overlay.g, root.th.overlay.b, root.th.dark ? 0.56 : 0.36) : "#5C000000"
    }

    background: Rectangle {
        color: root.th.surface
        border.width: 1
        border.color: root.th.borderStrong
        radius: root.th.radiusCard
    }
}
