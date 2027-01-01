import QtQuick
Window {
    id: subtitleWindow
    width: 1280
    height: 720
    visible: false
    color: "transparent"
    title: "DualCaption"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
           Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    property string note: ""
    property string storyText: ""
    property string storyRows: ""
    property string lastLower: ""
    onStoryTextChanged: {
        const lines = storyText.split("\n")
        if (lines.length===2) lastLower=lines[1]
        else if (storyText!==lastLower) lastLower=""
    }
    property real storyTop: 0.82
    property real storyBottom: 0.85
    property real storyCenter: 0.5
    property real storyUpperEnd: 0
    property real storyLowerStart: 0
    property bool storyUpperOnly: false
    property real storyMatte: 0
    property bool storyOriginalAbove: false
    // Zero selects the film preset. It only reduces the added English.
    property real storyScale: 0
    property bool storyChinese: false
    readonly property real captionScale: storyScale > 0 ? storyScale : (storyChinese ? 1 : .61)
    property url hudSource: ""
    property var hudState: ({active:false})
    Loader {
        id: hud
        objectName: "hud"
        anchors.fill: parent
        source: subtitleWindow.hudSource
        visible: subtitleWindow.hudState.active === true
        Binding {
            target: hud.item
            property: "hudState"
            value: subtitleWindow.hudState
            when: hud.status === Loader.Ready
        }
    }

    // The game owns one language. Move only our added row, including
    // when the native language is English and the added one is Chinese.
    Item {
        id: plate
        objectName: "storyPlate"
        visible: subtitleWindow.storyText.length > 0
        readonly property bool aboveNative: subtitleWindow.storyOriginalAbove !== subtitleWindow.storyChinese
        // Keep the same centre when the native speaker count changes.
        readonly property bool fixedEnglish: !aboveNative && !subtitleWindow.storyChinese
        x: parent.width*(fixedEnglish ? .5 : subtitleWindow.storyCenter)-width/2
        readonly property real unit: Math.min(parent.width/1920, parent.height/1080)
        readonly property real px: 1/Math.max(1,subtitleWindow.screen ? subtitleWindow.screen.devicePixelRatio : 1)
        // Keep the added line below the last native slot while previous
        // speakers scroll up. Never mask a new reply in that slot.
        readonly property real nativeEnd: subtitleWindow.storyBottom
        // One baseline covers the ordinary bottom slot, including coloured
        // labels and the descenders that measured .915 in the opening.
        readonly property real standardEnd: .9145
        readonly property real safeEnd: standardEnd + .6*gap/Math.max(1, subtitleWindow.height)
        // The top of a glyph box changes with scenery and speaker count.
        // Only its lower edge can require clearance below the native rows.
        readonly property bool lowBand: fixedEnglish && nativeEnd > safeEnd && nativeEnd <= .923
        // Compact native rows have a distinct bottom slot and too little
        // clearance for interleaving. Quantise edge noise to one baseline.
        readonly property bool compact: fixedEnglish && ((nativeEnd>=.927 && nativeEnd<=.9365)
            || (nativeEnd>=.885 && nativeEnd<=.894 && subtitleWindow.storyTop>=.826))
        readonly property real anchorY: !fixedEnglish ? nativeEnd : compact ? .9352 :
            (nativeEnd <= safeEnd ? standardEnd : (lowBand ? .923 : nativeEnd))
        readonly property bool tight: !aboveNative && anchorY > .915
            && (1-anchorY)*subtitleWindow.height < 2.5*em+12*unit
        readonly property real gap: (subtitleWindow.storyChinese ? 5 : 3) * unit
        readonly property real above: subtitleWindow.storyTop * subtitleWindow.height - gap
        readonly property real below: Math.ceil((anchorY * subtitleWindow.height + gap)/px)*px
        readonly property real available: Math.max(1,aboveNative ?
            above - subtitleWindow.height*.22 : subtitleWindow.height-below-(compact ? 4 : tight ? 6 : 7)*unit)
        readonly property real maxSpan: tight ? Math.min(subtitleWindow.width*.89,1710*unit)
                                              : Math.min(subtitleWindow.width*.775,1490*unit)
        readonly property real wrapWidth: maxSpan * (tight ? Math.max(1,2.5*em/available)
                                                          : available < 2.6*em ? 1.32 : 1)
        readonly property int em: Math.round(Math.max(15*px,36*unit*subtitleWindow.captionScale))
        readonly property real fit: Math.min(1,available/Math.max(1,content.height),
                                             (maxSpan+6*unit)/Math.max(1,content.width))
        // Anchor the last original line just above the first Chinese line.
        // If an unusually deep matte cuts through the lettering, clear it.
        readonly property real matteY: subtitleWindow.storyMatte * subtitleWindow.height
        readonly property real upperEdge: !subtitleWindow.storyChinese && matteY > above-height-gap && matteY < above+gap
            ? matteY-gap : above
        y: aboveNative ? Math.floor((upperEdge-height)/px)*px : below
        width: content.width*fit
        height: content.height*fit


        // Bracket two verified native speakers. Never split a wrapped sentence.
        readonly property var turns: subtitleWindow.storyText.split("\n")
        readonly property bool crowded: fixedEnglish && subtitleWindow.storyRows.length>0
        readonly property var rows: crowded ? subtitleWindow.storyRows.split("\n") : ["","",""]
        readonly property real upperEnd: subtitleWindow.storyUpperEnd
        readonly property real lowerStart: subtitleWindow.storyLowerStart
        readonly property bool upperOnly: subtitleWindow.storyUpperOnly && turns.length===1
        readonly property bool canPair: fixedEnglish && (turns.length===2 || upperOnly)
            && upperEnd>subtitleWindow.storyTop && (upperOnly || lowerStart<nativeEnd) && lowerStart>upperEnd
            && subtitleWindow.storyTop>=.819 && subtitleWindow.storyTop<=.839
            && upperEnd>=.84 && upperEnd<=.867 && lowerStart>=.869 && lowerStart<=.895
            && lowerStart-upperEnd>=.018 && !tight && turns[0].length>0
            && (upperOnly || turns[1].length>0)
        component Measure: TextMetrics {
            font.family: "Segoe UI"
            font.italic: true
            font.weight: Font.DemiBold
            font.hintingPreference: Font.PreferNoHinting
            font.pixelSize: plate.em*3
        }
        Measure {
            id: firstMeasure
            text: plate.crowded ? plate.rows[0] : plate.canPair ? plate.turns[0] : ""
        }
        readonly property rect ink: firstMeasure.tightBoundingRect
        readonly property real firstBaseline: Math.round(subtitleWindow.height*(crowded ? .755 : .811)/px)*px
        // A lone bottom line keeps its actual second baseline through handoffs.
        readonly property bool reserveLower: fixedEnglish && !crowded && !interleaved && turns.length===1
            && subtitleWindow.storyText.length>0 && (subtitleWindow.storyText.startsWith("【")
            || (subtitleWindow.storyText.startsWith("(") && subtitleWindow.storyText.endsWith(")")
                && subtitleWindow.storyText.length>=40)
            || (compact && nativeEnd>=.927 && subtitleWindow.storyText===subtitleWindow.lastLower))
        readonly property real margin: Math.max(2.25*unit,1.25*px)
        // Match the actual ink rather than the logical advance of the italic text.
        readonly property real inkTop: firstBaseline + ink.y/3
        readonly property real inkBottom: firstBaseline + (ink.y+ink.height)/3
        readonly property real excludeTop: inkTop - 1.75*unit
        readonly property real excludeBottom: inkBottom + 2.15*unit
        readonly property bool interleaved: canPair && ink.height>0 &&
            excludeTop >= .735*subtitleWindow.height &&
            excludeBottom+margin <= subtitleWindow.storyTop*subtitleWindow.height &&
            excludeBottom <= .827*subtitleWindow.height &&
            excludeBottom-excludeTop < .06*subtitleWindow.height &&
            Math.max(ink.width,firstMeasure.advanceWidth)/3+10*unit < maxSpan
        // Only for three measured rows. Use the gap above the middle
        // speaker if the italic ink, outline and exclusion mask all fit.
        Measure { id: midMeasure; text: plate.rows[1] }
        readonly property rect midInk: midMeasure.tightBoundingRect
        readonly property real midBaseline: Math.round(subtitleWindow.height*.8157/px)*px
        readonly property real middleTop: midBaseline+midInk.y/3-1.25*unit
        readonly property real middleBottom: midBaseline+(midInk.y+midInk.height)/3+1.5*unit
        readonly property bool showHigh: crowded && ink.height>0 && excludeTop>=.733*subtitleWindow.height
            && excludeBottom+margin<=subtitleWindow.storyTop*subtitleWindow.height
            && Math.max(ink.width,firstMeasure.advanceWidth)/3+10*unit<maxSpan
        // Test the actual outward-rounded mask. Native bounds are also
        // rounded out by the reader; an extra logical pixel is not needed.
        readonly property bool showMiddle: crowded && midInk.height>0
            // Keep reading order if the first translation overflowed to the bottom.
            && (showHigh || !rows[0])
            && Math.floor(10000*middleTop/subtitleWindow.height)-14>Math.round(10000*upperEnd)
            && Math.floor(10000*middleBottom/subtitleWindow.height)+15<Math.round(10000*lowerStart)
            && Math.max(midInk.width,midMeasure.advanceWidth)/3+10*unit<maxSpan
        readonly property string bottomPhrase: crowded ?
            [showHigh ? "" : rows[0],showMiddle ? "" : rows[1],rows[2]].filter(s=>s.length).join("\n") :
            interleaved ? (upperOnly ? "" : turns[1]) : (reserveLower ? "\n" : "")+subtitleWindow.storyText
        Measure {
            id: originalMeasure
            text: plate.reserveLower ? subtitleWindow.storyText :
                  !subtitleWindow.storyChinese && content.face.lineCount===1 ? content.face.text : ""
        }
        // Centre the visible italic glyphs of each line independently.
        function correction(measure,ratio) {
            if (!measure.text.length) return 0
            const b=measure.tightBoundingRect
            const shift=((measure.advanceWidth-b.width)/2-b.x)/3
            // Full-width CJK brackets often come from a different font.
            const bound=(fixedEnglish ? (measure.text[0]==="【" ? .08 : .13) : .25)*em
            return Math.max(-bound,Math.min(bound,shift))*ratio
        }
        // Calibrated against visible native ink, including full-width punctuation.
        // Keep the same optical axis when neighbours or italics change.
        readonly property real opticalShift: fixedEnglish ? -Math.round(2.25*unit/px)*px : 0
        readonly property real inkOffset: correction(originalMeasure,fit)
        readonly property real firstOffset: correction(firstMeasure,1)
        component Face: Text {
            anchors.centerIn: parent
            anchors.alignWhenCentered: false
            width: parent.first ? implicitWidth + 2*plate.unit : Math.min(implicitWidth+2*plate.unit,plate.wrapWidth)
            text: parent.phrase
            textFormat: Text.PlainText
            font.family: subtitleWindow.storyChinese ? "Microsoft YaHei UI" : "Segoe UI"
            font.pixelSize: plate.em
            font.weight: subtitleWindow.storyChinese ? Font.Medium : Font.DemiBold
            font.italic: !subtitleWindow.storyChinese
            font.hintingPreference: Font.PreferNoHinting
            style: Text.Outline
            styleColor: "black"
            wrapMode: parent.first ? Text.NoWrap : Text.Wrap
            lineHeight: 0.92
            horizontalAlignment: Text.AlignHCenter
        }
        component Layer: Item {
            id: lettering
            property bool first: false
            property bool middle: false
            property alias face: cue
            readonly property string phrase: middle ? (plate.showMiddle ? plate.rows[1] : "")
                : first ? (plate.showHigh ? plate.rows[0] : plate.interleaved ? plate.turns[0] : "") : plate.bottomPhrase
            visible: phrase.length>0
            scale: first ? 1 : plate.fit
            transformOrigin: Item.TopLeft
            width: Math.ceil(cue.width+6*plate.unit)
            height: Math.ceil(cue.implicitHeight+3*plate.unit)
            x: plate.opticalShift+(first ? (plate.width-width)/2+
                (middle ? plate.correction(midMeasure,1) : plate.firstOffset) : plate.inkOffset)
            readonly property real textBaseline: cue.baselineOffset+cue.y
            y: first ? (middle ? plate.midBaseline : plate.firstBaseline)-plate.y-textBaseline :
                plate.fixedEnglish ? (plate.em*.87-textBaseline)*scale : 0
            Face {
                anchors.verticalCenterOffset: (lettering.first ? .55 : 1.45)*plate.unit
                color: "black"
                opacity: .9
            }
            Repeater {
                model: lettering.visible && plate.unit > .88*plate.px ? 4 : 0
                delegate: Face {
                    required property int index
                    anchors.horizontalCenterOffset: (index%2 ? 1 : -1) * .6*plate.unit
                    anchors.verticalCenterOffset: (index<2 ? 1 : -1) * .6*plate.unit
                    color: "black"
                    opacity: .84
                }
            }
            Face {
                id: cue
                objectName: lettering.middle ? "middleCaption" : lettering.first ? "upperCaption" : "storyCaption"
                color: subtitleWindow.storyChinese ? "white" : "#e2e1dc"
            }
        }
        Layer { id: content }
        Layer { id: topContent; first: true; objectName: "upperLayer" }
        Layer { id: midContent; first: true; middle: true; objectName: "middleLayer" }
    }

    Rectangle {
        visible: subtitleWindow.note.length > 0
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.066
        width: status.width + 46
        height: status.height + 16
        color: "#df101923"
        radius: 7
        Rectangle { anchors.verticalCenter: parent.verticalCenter; x: 14; width: 7; height: 7; radius: 4; color: "#60e8be" }
        Text {
            id: status
            x: 30
            anchors.verticalCenter: parent.verticalCenter
            text: subtitleWindow.note
            color: "white"
            font.pixelSize: Math.max(14,Math.min(26,subtitleWindow.height/70))
            font.family: "Microsoft YaHei UI"
        }
    }
}
