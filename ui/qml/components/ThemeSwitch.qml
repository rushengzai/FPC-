import QtQuick 2.15
import QtQuick.Controls 2.15

Item {
    id: root
    property var th
    property alias checked: toggle.checked
    signal toggled(bool checked)
    width: 64
    height: 32
    focus: true
    activeFocusOnTab: true

    Switch {
        id: toggle
        anchors.fill: parent
        checked: false
        focusPolicy: Qt.NoFocus
        onToggled: root.toggled(checked)

        indicator: Rectangle {
            x: toggle.leftPadding
            y: (toggle.height - height) / 2
            width: 64
            height: 30
            radius: 15
            color: toggle.checked ? root.th.switchTrackNight : root.th.switchTrackDay
            border.width: root.activeFocus ? 2 : 1
            border.color: toggle.checked ? root.th.switchBorderNight : root.th.switchBorderDay

            Rectangle {
                id: thumb
                width: 28
                height: 28
                y: 1
                x: toggle.checked ? 2 : parent.width - width - 2
                radius: 8
                color: toggle.checked ? root.th.switchThumbNight : root.th.switchThumbDay
                border.width: 1
                border.color: toggle.checked ? root.th.switchBorderNight : root.th.switchBorderDay
                Behavior on x { NumberAnimation { duration: 420; easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: 420 } }

                Repeater {
                    model: 16
                    delegate: Rectangle {
                        property var moonPoints: [[7, 7], [10, 7], [7, 10], [10, 10], [13, 13], [7, 16], [10, 19], [13, 19], [17, 4], [20, 7], [23, 11], [22, 18], [6, 22], [12, 23], [18, 23], [23, 22]]
                        property var sunPoints: [[12, 12], [15, 12], [12, 15], [15, 15], [5, 14], [22, 14], [14, 5], [14, 22], [7, 7], [21, 7], [7, 21], [21, 21], [4, 14], [24, 14], [14, 4], [14, 24]]
                        width: 3
                        height: 3
                        radius: 1
                        x: (toggle.checked ? sunPoints[index][0] : moonPoints[index][0])
                        y: (toggle.checked ? sunPoints[index][1] : moonPoints[index][1])
                        color: toggle.checked ? root.th.switchParticleDay : root.th.switchParticleNight
                        opacity: toggle.checked ? 1 : (index === 12 || index === 13 ? 0.5 : 1)
                        Behavior on x { NumberAnimation { duration: 520; easing.type: Easing.InOutCubic } }
                        Behavior on y { NumberAnimation { duration: 520; easing.type: Easing.InOutCubic } }
                        Behavior on color { ColorAnimation { duration: 520 } }
                        Behavior on opacity { NumberAnimation { duration: 520 } }
                    }
                }
            }
        }

        background: Item {}
        contentItem: Item {}
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: toggle.toggle()
    }

    Keys.onReturnPressed: toggle.toggle()
    Keys.onSpacePressed: toggle.toggle()
}
