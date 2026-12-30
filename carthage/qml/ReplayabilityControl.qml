// Compact Replayability control: at rest shows only the decided value (Low / Normal / High)
// or a muted placeholder when unset. Click to open a 3-stop slider (or click-and-drag directly),
// then release to commit once and collapse back to just the decided value.
import QtQuick
import Carthage
import QtQuick.Controls as QQC2

Rectangle {
    id: control

    property string value: ""  // "" | "low" | "normal" | "high"
    property bool editing: false

    signal picked(string newValue)
    signal cleared()

    readonly property var keys: ["low", "normal", "high"]
    readonly property var labels: ["Low", "Normal", "High"]
    readonly property var colors: ["#e09f3e", "#6eb5ff", "#5ad17a"]
    readonly property int valueIndex: keys.indexOf(value)
    property int _draftStep: 1

    function reset() {
        editing = false
    }

    onValueChanged: {
        if (!editing && valueIndex >= 0) _draftStep = valueIndex
    }

    readonly property real padX: 12
    readonly property real sliderW: 168
    readonly property real collapsedW: Math.max(72, decidedRow.implicitWidth + (valueIndex >= 0 ? 38 : 22))

    height: 30
    width: editing ? sliderW : collapsedW
    clip: true
    radius: Ui.radiusSmall
    color: editing ? Qt.rgba(1, 1, 1, 0.20)
         : pointer.containsMouse ? Ui.scrimControlHover : Ui.scrimControl
    border.width: editing ? 1 : 0
    border.color: Qt.rgba(1, 1, 1, 0.32)

    Behavior on width {
        NumberAnimation { duration: Ui.motionFast * Backend.motion; easing.type: Easing.OutCubic }
    }

    // Collapsed view: shows ONLY the decided value (or "Replayability" if not yet set).
    Row {
        id: decidedRow
        anchors.verticalCenter: parent.verticalCenter
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.horizontalCenterOffset: control.valueIndex >= 0 ? -9 : 0
        visible: !control.editing
        spacing: 6

        Rectangle {
            visible: control.valueIndex >= 0
            anchors.verticalCenter: parent.verticalCenter
            width: 7
            height: 7
            radius: 3.5
            color: control.valueIndex >= 0 ? control.colors[control.valueIndex] : "transparent"
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: control.valueIndex >= 0 ? control.labels[control.valueIndex] : "Replayability"
            color: control.valueIndex >= 0 ? Ui.onScrim : Ui.onScrimFaint
            font.family: Ui.fontText
            font.weight: control.valueIndex >= 0 ? Font.Bold : Font.DemiBold
            font.pixelSize: Ui.textBody
        }
    }

    // Expanded 3-stop slider: Low — Normal — High.
    Item {
        id: sliderPane
        x: control.padX
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: control.sliderW - 2 * control.padX
        visible: control.editing

        readonly property real trackLeft: 6
        readonly property real trackRight: width - 6
        readonly property real trackSpan: Math.max(1, trackRight - trackLeft)

        function stepAtX(localX) {
            const frac = Math.max(0, Math.min(1, (localX - control.padX - trackLeft) / trackSpan))
            return Math.round(frac * 2)
        }

        // Track rail
        Rectangle {
            x: sliderPane.trackLeft
            y: 7
            width: sliderPane.trackSpan
            height: 3
            radius: 1.5
            color: Qt.rgba(1, 1, 1, 0.25)

            // Active fill
            Rectangle {
                width: parent.width * (control._draftStep / 2)
                height: parent.height
                radius: parent.radius
                color: control.colors[control._draftStep]
            }
        }

        // 3 stop ticks
        Repeater {
            model: 3
            delegate: Rectangle {
                required property int index
                width: 5
                height: 5
                radius: 2.5
                x: sliderPane.trackLeft + sliderPane.trackSpan * (index / 2) - width / 2
                y: 6
                color: index <= control._draftStep ? control.colors[control._draftStep] : Qt.rgba(1, 1, 1, 0.45)
            }
        }

        // Draggable knob
        Rectangle {
            width: 11
            height: 11
            radius: 5.5
            x: sliderPane.trackLeft + sliderPane.trackSpan * (control._draftStep / 2) - width / 2
            y: 3
            color: "#ffffff"
            border.width: 2
            border.color: control.colors[control._draftStep]
        }

        // Labels under the 3 stops
        Item {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 2
            height: 13
            Repeater {
                model: 3
                delegate: Text {
                    required property int index
                    text: control.labels[index]
                    color: control._draftStep === index ? Ui.onScrim : Ui.onScrimFaint
                    font.family: Ui.fontText
                    font.weight: control._draftStep === index ? Font.Bold : Font.Normal
                    font.pixelSize: 10
                    x: index === 0 ? 0
                     : index === 2 ? parent.width - implicitWidth
                     : (parent.width - implicitWidth) / 2
                }
            }
        }
    }

    // Single MouseArea keeps pointer grab seamless for both click-then-drag and press-and-drag.
    MouseArea {
        id: pointer
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        preventStealing: true

        property real pressX: 0
        property bool wasEditing: false
        property bool dragged: false

        onPressed: (m) => {
            pressX = m.x
            wasEditing = control.editing
            dragged = false
            if (wasEditing) {
                control._draftStep = sliderPane.stepAtX(m.x)
            }
        }
        onPositionChanged: (m) => {
            if (!pressed) return
            if (!control.editing && Math.abs(m.x - pressX) > 6) {
                control._draftStep = control.valueIndex >= 0 ? control.valueIndex : 1
                control.editing = true
                dragged = true
            }
            if (control.editing) {
                control._draftStep = sliderPane.stepAtX(m.x)
            }
        }
        onReleased: {
            if (wasEditing || dragged) {
                const chosen = control.keys[control._draftStep]
                control.editing = false
                control.picked(chosen)
            } else {
                control._draftStep = control.valueIndex >= 0 ? control.valueIndex : 1
                control.editing = true
            }
        }
        onCanceled: control.editing = false
    }

    // Sibling reset button above pointer MouseArea (visible only when decided & collapsed).
    Rectangle {
        id: repResetBtn
        objectName: "replayabilityResetBtn"
        visible: !control.editing && control.valueIndex >= 0
        z: 2
        anchors.right: parent.right
        anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        width: 18
        height: 18
        radius: 5
        color: repResetMouse.containsMouse ? Ui.scrimControlHover : "transparent"
        Text {
            anchors.centerIn: parent
            text: "×"
            color: repResetMouse.containsMouse ? Ui.onScrim : Ui.onScrimFaint
            font.family: Ui.fontText
            font.weight: Font.Bold
            font.pixelSize: Ui.textBody
        }
        MouseArea {
            id: repResetMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: control.cleared()
        }
        QQC2.ToolTip.visible: repResetMouse.containsMouse
        QQC2.ToolTip.text: "Reset replayability"
        QQC2.ToolTip.delay: 300
    }

    QQC2.ToolTip.visible: pointer.containsMouse && !repResetMouse.containsMouse && !control.editing
    QQC2.ToolTip.text: control.valueIndex >= 0
        ? "Replayability: " + control.labels[control.valueIndex] + " · Click or drag to change"
        : "Set replayability (Low · Normal · High)"
    QQC2.ToolTip.delay: 300
}
