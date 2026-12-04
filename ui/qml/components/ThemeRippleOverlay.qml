import QtQuick 2.15

/* 深浅主题切换海潮波纹遮罩层：切换前抓拍旧视图快照，通过 GLSL 径向波纹过渡到新主题。 */
Item {
    id: root
    property QtObject th
    property Item sourceViewport: null
    property Item hostContentItem: null
    property var applyDarkMode: null

    anchors.fill: parent
    z: 950
    visible: false
    enabled: false

    property real originX: width - 140
    property real originY: 40
    property real maxRadius: 1
    property real progress: 0
    property real toDark: 1.0
    property bool pendingDark: false
    property bool awaitingGrab: false
    property int transitionToken: 0
    property var grabHolder: null
    readonly property int shaderStatus: tideShader.status

    Image {
        id: themeOldSnapshot
        anchors.fill: parent
        visible: false
        asynchronous: false
        cache: false
    }

    // ShaderEffect 仅保留纯 GLSL uniform，严禁挂载非 uniform 状态对象
    ShaderEffect {
        id: tideShader
        anchors.fill: parent
        property variant source: themeOldSnapshot
        property vector2d viewSize: Qt.vector2d(Math.max(1, width), Math.max(1, height))
        property vector2d origin: Qt.vector2d(root.originX, root.originY)
        property real maxRadius: root.maxRadius
        property real progress: root.progress
        property real toDark: root.toDark
        property color waveColor: root.toDark > 0.5 ? root.th.rippleEdgeNight : root.th.rippleEdgeDay

        fragmentShader: "
            varying highp vec2 qt_TexCoord0;
            uniform sampler2D source;
            uniform highp vec2 viewSize;
            uniform highp vec2 origin;
            uniform highp float maxRadius;
            uniform highp float progress;
            uniform highp float toDark;
            uniform lowp vec4 waveColor;
            uniform lowp float qt_Opacity;
            void main() {
                highp vec2 pos = qt_TexCoord0 * viewSize;
                highp vec2 delta = pos - origin;
                highp float dist = length(delta);
                highp float ang = atan(delta.y, delta.x);
                highp float p = clamp(progress, 0.0, 1.0);
                highp float waveEnv = sin(p * 3.14159265);
                highp float wave = (
                    sin(ang * 5.0 + p * 5.2) * 12.0 +
                    sin(ang * 9.0 - p * 4.0) * 6.0 +
                    sin(ang * 3.0 + p * 2.8) * 8.0
                ) * waveEnv;
                highp float feather = 14.0;
                highp float sweepStart = -feather;
                highp float sweepEnd = maxRadius + feather;
                highp float radius = mix(
                    mix(sweepEnd, sweepStart, p),
                    mix(sweepStart, sweepEnd, p),
                    toDark
                ) + wave;
                highp float inside = 1.0 - smoothstep(radius - feather, radius + feather, dist);
                highp float keepOld = mix(inside, 1.0 - inside, toDark);
                lowp vec4 oldCol = texture2D(source, qt_TexCoord0);
                highp float dWide = (dist - radius) / 18.0;
                highp float dSharp = (dist - radius) / 4.5;
                highp float wideFoam = exp(-(dWide * dWide)) * waveEnv * 0.24;
                highp float sharpCrest = exp(-(dSharp * dSharp)) * waveEnv * 0.36;
                highp float crest = clamp(wideFoam + sharpCrest, 0.0, 0.60);
                lowp vec4 glow = vec4(waveColor.rgb * crest, crest);
                gl_FragColor = (oldCol * keepOld + glow) * qt_Opacity;
            }
        "
    }

    function _commitDark(value) {
        if (typeof applyDarkMode === "function")
            applyDarkMode(value)
    }

    function finishTransition() {
        tideAnim.stop()
        tideFallbackTimer.stop()
        awaitingGrab = false
        visible = false
        progress = 0
        themeOldSnapshot.source = ""
        grabHolder = null
    }

    function startTransition(nextDark, originItem) {
        finishTransition()
        transitionToken += 1
        var token = transitionToken
        pendingDark = nextDark
        toDark = nextDark ? 1.0 : 0.0

        if (!sourceViewport || (tideShader.status === ShaderEffect.Error && tideShader.log !== "")) {
            _commitDark(nextDark)
            return
        }

        var ox = width - 140
        var oy = 40
        if (originItem && originItem.mapToItem && hostContentItem) {
            var mapped = originItem.mapToItem(hostContentItem, originItem.width / 2, originItem.height / 2)
            if (isFinite(mapped.x) && isFinite(mapped.y)) {
                ox = mapped.x
                oy = mapped.y
            }
        }
        originX = ox
        originY = oy
        var dx = Math.max(ox, width - ox)
        var dy = Math.max(oy, height - oy)
        maxRadius = Math.sqrt(dx * dx + dy * dy) + 32
        progress = 0
        awaitingGrab = true
        tideFallbackTimer.restart()

        var ok = sourceViewport.grabToImage(function(res) {
            if (!root.awaitingGrab || token !== root.transitionToken)
                return
            root.awaitingGrab = false
            tideFallbackTimer.stop()
            if (!res || !res.url || (tideShader.status === ShaderEffect.Error && tideShader.log !== "")) {
                root._commitDark(root.pendingDark)
                return
            }
            root.grabHolder = res
            themeOldSnapshot.source = res.url
            root.progress = 0
            root.visible = true
            root._commitDark(root.pendingDark)
            tideAnim.easing.type = root.pendingDark ? Easing.OutCubic : Easing.InOutCubic
            tideAnim.restart()
        })
        if (!ok) {
            awaitingGrab = false
            tideFallbackTimer.stop()
            _commitDark(nextDark)
        }
    }

    // grabToImage 在离屏/受限显卡驱动下偶发不回调，240ms 超时兜底直接切换主题
    Timer {
        id: tideFallbackTimer
        interval: 240
        repeat: false
        onTriggered: {
            if (root.awaitingGrab) {
                root.finishTransition()
                root._commitDark(root.pendingDark)
            }
        }
    }

    NumberAnimation {
        id: tideAnim
        target: root
        property: "progress"
        from: 0
        to: 1
        duration: 780
        easing.type: Easing.OutCubic
        onStopped: if (root.visible) root.finishTransition()
    }
}
