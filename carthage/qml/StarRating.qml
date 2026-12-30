// Interactive 0.0–5.0 half-star rating bar (value < 0 = Unrated; 0.0 is a real rating).
// Clicking an already-active rating never clears it, preserving Letterboxd-style activity history.
import QtQuick
import Carthage
import QtQuick.Controls as QQC2

Row {
    id: control

    property real value: -1          // -1 = Unrated, or 0.0..5.0 in 0.5 steps
    property real starSize: 20
    property color filledColor: "#f5c451"
    property color emptyColor: Qt.rgba(1, 1, 1, 0.28)

    signal rated(real newValue)
    signal cleared()

    property real _dragValue: -1
    readonly property real shown: _dragValue >= 0 ? _dragValue : value

    spacing: 4

    // Explicit "0" chip so 0.0 / 5 is reachable in one click without overloading reset/unrated.
    Rectangle {
        id: zeroBtn
        objectName: "ratingZeroBtn"
        anchors.verticalCenter: parent.verticalCenter
        width: 24
        height: 24
        radius: 6
        color: control.shown === 0 ? Qt.rgba(0.95, 0.77, 0.32, 0.28)
             : zeroMouse.containsMouse ? Ui.scrimControlHover : Ui.scrimControl
        border.width: control.value === 0 ? 1 : 0
        border.color: control.filledColor
        Text {
            anchors.centerIn: parent
            text: "0"
            color: control.shown === 0 ? control.filledColor : Ui.onScrimDim
            font.family: Ui.fontText
            font.weight: Font.Bold
            font.pixelSize: Ui.textCaption
        }
        MouseArea {
            id: zeroMouse
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: control.rated(0.0)
        }
        QQC2.ToolTip.visible: zeroMouse.containsMouse
        QQC2.ToolTip.text: "Rate 0 / 5"
        QQC2.ToolTip.delay: 300
    }

    // Five half-clickable vector stars (left half = i + 0.5, right half = i + 1.0).
    Item {
        id: starsTrack
        objectName: "starsTrack"
        anchors.verticalCenter: parent.verticalCenter
        readonly property real gap: 3
        width: 5 * control.starSize + 4 * gap
        height: control.starSize + 6

        function valueAtX(mx) {
            const stride = control.starSize + gap
            const idx = Math.max(0, Math.min(4, Math.floor(mx / stride)))
            const localX = mx - idx * stride
            return idx + (localX < control.starSize * 0.5 ? 0.5 : 1.0)
        }

        Row {
            anchors.centerIn: parent
            spacing: starsTrack.gap
            Repeater {
                model: 5
                delegate: Item {
                    required property int index
                    width: control.starSize
                    height: control.starSize
                    readonly property real fill: Math.max(0, Math.min(1, control.shown - index))

                    CIcon {
                        anchors.fill: parent
                        source: "starred-symbolic"
                        isMask: true
                        color: control.emptyColor
                    }
                    Item {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: parent.width * parent.fill
                        clip: true
                        CIcon {
                            width: control.starSize
                            height: control.starSize
                            source: "starred-symbolic"
                            isMask: true
                            color: control.filledColor
                        }
                    }
                }
            }
        }

        MouseArea {
            id: starsMouse
            objectName: "starsMouse"
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            hoverEnabled: false
            cursorShape: Qt.PointingHandCursor
            preventStealing: true
            onPressed: (m) => control._dragValue = starsTrack.valueAtX(m.x)
            onPositionChanged: (m) => { if (pressed) control._dragValue = starsTrack.valueAtX(m.x) }
            onReleased: (m) => {
                const next = starsTrack.valueAtX(m.x)
                control._dragValue = -1
                control.rated(next)
            }
            onCanceled: control._dragValue = -1
        }
    }

    Text {
        anchors.verticalCenter: parent.verticalCenter
        leftPadding: 6
        text: control.shown >= 0 ? control.shown.toFixed(1) + " / 5" : "Unrated"
        color: control.shown >= 0 ? Ui.onScrim : Ui.onScrimFaint
        font.family: Ui.fontText
        font.weight: Font.DemiBold
        font.pixelSize: Ui.textBody
    }

    Rectangle {
        id: resetBtn
        objectName: "ratingResetBtn"
        visible: control.value >= 0
        anchors.verticalCenter: parent.verticalCenter
        width: 20
        height: 20
        radius: 6
        color: resetMouse.containsMouse ? Ui.scrimControlHover : "transparent"
        Text {
            anchors.centerIn: parent
            text: "×"
            color: resetMouse.containsMouse ? Ui.onScrim : Ui.onScrimFaint
            font.family: Ui.fontText
            font.weight: Font.Bold
            font.pixelSize: Ui.textBody
        }
        MouseArea {
            id: resetMouse
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: control.cleared()
        }
        QQC2.ToolTip.visible: resetMouse.containsMouse
        QQC2.ToolTip.text: "Reset rating"
        QQC2.ToolTip.delay: 300
    }
}
