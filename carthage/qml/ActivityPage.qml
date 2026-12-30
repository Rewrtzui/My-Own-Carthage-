// Activity (Verlauf) page: chronological feed of recent play sessions, personal ratings,
// and replayability updates read from ~/.config/carthage/activity.jsonl.
import QtQuick
import Carthage
import QtQuick.Controls as QQC2

FocusScope {
    id: page
    objectName: "activityPage"

    property Item appRoot
    property string filterKind: "all"  // "all" | "play" | "rating"
    signal openGame(string gameId)
    signal closeRequested()

    readonly property alias scroller: flick
    readonly property var pal: Backend.theme.p
    readonly property int naturalWidth: 760

    readonly property var items: Backend.activityRev >= 0 ? Backend.recentActivity(filterKind, 200) : []
    readonly property var rows: {
        const list = items || []
        const now = new Date()
        const todayMs = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
        let lastDay = ""
        const out = []
        for (let i = 0; i < list.length; i++) {
            const ev = list[i]
            const d = new Date((Number(ev.t) || 0) * 1000)
            const dayMs = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
            const diffDays = Math.round((todayMs - dayMs) / 86400000)
            const dayLabel = diffDays === 0 ? "Today"
                           : diffDays === 1 ? "Yesterday"
                           : Qt.formatDate(d, "d MMM yyyy")
            const showHeader = dayLabel !== lastDay
            lastDay = dayLabel
            out.push({
                ev: ev,
                type: ev.type || "",
                gameId: ev.game_id || "",
                title: ev.title || ev.game_id || "",
                inLibrary: !!ev.inLibrary,
                dateHeader: showHeader ? dayLabel : "",
                timeText: Qt.formatTime(d, "HH:mm"),
                summary: formatSummary(ev),
                dotColor: repColor(ev.to),
                ratingReset: ev.type === "rating" && (ev.to === null || ev.to === undefined),
            })
        }
        return out
    }

    function fmtStar(v) {
        return (v === null || v === undefined) ? "" : Number(v).toFixed(1) + " ★"
    }

    function fmtRep(v) {
        return v === "low" ? "Low" : v === "normal" ? "Normal" : v === "high" ? "High" : ""
    }

    function repColor(v) {
        return v === "low" ? "#e09f3e"
             : v === "normal" ? "#6eb5ff"
             : v === "high" ? "#5ad17a"
             : pal.panelTextDim
    }

    function formatSummary(ev) {
        if (ev.type === "play") {
            const mins = Math.max(1, Math.round((Number(ev.seconds) || 0) / 60))
            if (mins >= 60) {
                const h = Math.floor(mins / 60)
                const m = mins % 60
                return m > 0 ? "Played " + h + " h " + m + " min" : "Played " + h + " h"
            }
            return "Played " + mins + " min"
        }
        if (ev.type === "rating") {
            const fromS = fmtStar(ev.from)
            const toS = fmtStar(ev.to)
            if (!toS) return fromS ? "Reset rating (was " + fromS + ")" : "Reset rating"
            if (!fromS) return "Rated " + toS
            return "Rating " + fromS + " → " + toS
        }
        if (ev.type === "replayability") {
            const fromR = fmtRep(ev.from)
            const toR = fmtRep(ev.to)
            if (!toR) return fromR ? "Reset replayability (was " + fromR + ")" : "Reset replayability"
            if (!fromR) return "Replayability: " + toR
            return "Replayability: " + fromR + " → " + toR
        }
        return ""
    }

    Keys.onEscapePressed: closeRequested()

    PanelBackground {
        anchors.fill: parent
        radius: Ui.radiusMedium + 4
        shadowOffset: 6
        shadowBlur: 24
        shadowOpacity: 0.3
    }

    // Filter bar (All / Played / Ratings) and entry count.
    Item {
        id: topBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: Ui.gapXL
        anchors.rightMargin: Ui.gapXL
        anchors.topMargin: Ui.gapL
        height: Ui.controlHeight

        CSegmented {
            id: filterBar
            objectName: "activityFilter"
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(280, parent.width)
            options: [
                { value: "all", text: "All" },
                { value: "play", text: "Played" },
                { value: "rating", text: "Ratings" },
            ]
            value: page.filterKind
            onPicked: (v) => {
                page.filterKind = v
                flick.contentY = 0
            }
        }

        Text {
            visible: parent.width > 360
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: page.items.length === 0 ? ""
                : page.items.length === 1 ? "1 entry" : page.items.length + " entries"
            color: page.pal.panelTextDim
            font.family: Ui.fontText
            font.pixelSize: Ui.textCaption
            font.features: { "tnum": 1 }
        }
    }

    Rectangle {
        id: topDivider
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: topBar.bottom
        anchors.leftMargin: Ui.gapXL
        anchors.rightMargin: Ui.gapXL
        anchors.topMargin: Ui.gapM
        height: 1
        color: page.pal.panelBorder
    }

    Flickable {
        id: flick
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: topDivider.bottom
        anchors.bottom: parent.bottom
        anchors.margins: 2
        contentHeight: Math.max(height, body.height + 2 * Ui.gapL)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        QQC2.ScrollBar.vertical: CScrollBar { ink: page.pal.panelText }
        WheelAccel { flickable: flick; step: 90 }
        AutoScroll { flickable: flick }

        CPlaceholder {
            visible: page.rows.length === 0
            anchors.centerIn: parent
            width: Math.min(parent.width - 2 * Ui.gapXL, 420)
            iconName: "chronometer"
            text: page.filterKind === "play" ? "No play sessions logged yet"
                : page.filterKind === "rating" ? "No ratings logged yet"
                : "No activity yet"
            explanation: page.filterKind === "play"
                ? "Finished game sessions of 30 seconds or more will show up here."
                : page.filterKind === "rating"
                ? "Star ratings and replayability changes you make on a game's page will appear here."
                : "Play a game or rate one from your library to start your activity log."
        }

        Column {
            id: body
            visible: page.rows.length > 0
            x: Ui.gapXL
            y: Ui.gapL
            width: flick.width - 2 * Ui.gapXL
            spacing: 4

            Repeater {
                model: page.rows
                delegate: Column {
                    id: rowWrap
                    required property var modelData
                    required property int index
                    width: body.width
                    spacing: 4

                    Item {
                        visible: rowWrap.modelData.dateHeader !== ""
                        width: parent.width
                        height: rowWrap.index === 0 ? 24 : 36
                        Text {
                            anchors.left: parent.left
                            anchors.bottom: parent.bottom
                            anchors.bottomMargin: 4
                            text: rowWrap.modelData.dateHeader
                            color: page.pal.panelTextDim
                            font.family: Ui.fontLabels
                            font.weight: Font.Black
                            font.pixelSize: Ui.textCaption
                            font.letterSpacing: 1.5
                            font.capitalization: Font.AllUppercase
                        }
                    }

                    Rectangle {
                        id: card
                        width: parent.width
                        height: 52
                        radius: Ui.radiusSmall
                        color: rowArea.containsMouse && rowWrap.modelData.inLibrary
                             ? page.pal.panelHover
                             : Qt.alpha(page.pal.panelHover, 0.45)

                        Item {
                            id: badge
                            anchors.left: parent.left
                            anchors.leftMargin: Ui.gapM
                            anchors.verticalCenter: parent.verticalCenter
                            width: 20
                            height: 20

                            CIcon {
                                visible: rowWrap.modelData.type === "play"
                                anchors.centerIn: parent
                                width: 16
                                height: 16
                                source: "chronometer-symbolic"
                                color: Backend.theme.accent.accent
                            }
                            CIcon {
                                visible: rowWrap.modelData.type === "rating"
                                anchors.centerIn: parent
                                width: 16
                                height: 16
                                source: "starred-symbolic"
                                color: rowWrap.modelData.ratingReset ? page.pal.panelTextDim : "#f5c451"
                            }
                            Rectangle {
                                visible: rowWrap.modelData.type === "replayability"
                                anchors.centerIn: parent
                                width: 10
                                height: 10
                                radius: 5
                                color: rowWrap.modelData.dotColor
                            }
                        }

                        Column {
                            anchors.left: badge.right
                            anchors.leftMargin: Ui.gapM
                            anchors.right: timeText.left
                            anchors.rightMargin: Ui.gapM
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 1

                            Text {
                                width: parent.width
                                text: rowWrap.modelData.title
                                color: page.pal.panelText
                                font.family: Ui.fontText
                                font.weight: Font.Bold
                                font.pixelSize: Ui.textBody
                                elide: Text.ElideRight
                            }
                            Text {
                                width: parent.width
                                text: rowWrap.modelData.summary
                                color: page.pal.panelTextDim
                                font.family: Ui.fontText
                                font.pixelSize: Ui.textCaption
                                elide: Text.ElideRight
                            }
                        }

                        Text {
                            id: timeText
                            anchors.right: chevron.visible ? chevron.left : parent.right
                            anchors.rightMargin: chevron.visible ? Ui.gapS : Ui.gapM
                            anchors.verticalCenter: parent.verticalCenter
                            text: rowWrap.modelData.timeText
                            color: page.pal.panelTextDim
                            font.family: Ui.fontText
                            font.pixelSize: Ui.textCaption
                            font.features: { "tnum": 1 }
                        }

                        CIcon {
                            id: chevron
                            visible: rowWrap.modelData.inLibrary
                            anchors.right: parent.right
                            anchors.rightMargin: Ui.gapS
                            anchors.verticalCenter: parent.verticalCenter
                            width: 14
                            height: 14
                            opacity: rowArea.containsMouse ? 0.9 : 0.35
                            source: "go-next-symbolic"
                            color: page.pal.panelTextDim
                        }

                        MouseArea {
                            id: rowArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: rowWrap.modelData.inLibrary ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: if (rowWrap.modelData.inLibrary) page.openGame(rowWrap.modelData.gameId)
                        }
                    }
                }
            }
        }
    }
}
