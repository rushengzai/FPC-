import QtQuick 2.15
import "MathUtils.js" as MathUtils

/* 深浅主题微点阵开关：
   - checked === false（浅色/白天）：滑块在右，暖金顶光晕 + 高密微点阵太阳
   - checked === true （深色/夜间）：滑块在左，电光紫蓝底光晕 + 高密微点阵弯月与星点
   切换时 37 颗微像素点阵丝滑错峰重组，并向外发射 toggled(nextChecked) 信号。 */
Item {
    id: root
    property var th
    property bool checked: false
    signal toggled(bool checked)

    width: 70
    height: 36
    focus: true
    activeFocusOnTab: true

    property real morph: checked ? 1.0 : 0.0
    property real hoverMix: switchMouse.containsMouse ? 1.0 : 0.0
    property real starPhase: 0.0

    Behavior on morph {
        NumberAnimation {
            duration: 680
            easing.type: Easing.InOutCubic
        }
    }
    Behavior on hoverMix {
        NumberAnimation {
            duration: 180
            easing.type: Easing.OutCubic
        }
    }

    NumberAnimation {
        id: starTwinkle
        target: root
        property: "starPhase"
        from: 0
        to: Math.PI * 2
        duration: 2800
        loops: Animation.Infinite
        running: root.visible && (root.checked || root.morph > 0.15)
    }

    onMorphChanged: switchCanvas.requestPaint()
    onHoverMixChanged: switchCanvas.requestPaint()
    onStarPhaseChanged: switchCanvas.requestPaint()
    onActiveFocusChanged: switchCanvas.requestPaint()
    onVisibleChanged: if (visible) switchCanvas.requestPaint()

    function triggerToggle() {
        var next = !root.checked
        root.toggled(next)
    }

    // 外留光晕绘制空间，避免暖金顶光晕与电光紫蓝底光晕被边界裁切
    Canvas {
        id: switchCanvas
        anchors.centerIn: parent
        width: 98
        height: 64
        renderStrategy: Canvas.Cooperative

        // 37 颗太阳微像素（相对滑块中心，网格步距 1.8px）：
        // 5x5 切角实心圆核（21 颗）+ 8 方向精细射线点（16 颗）
        readonly property var sunGrid: [
            // 核：21 颗
            [-1, -2, 0.95], [0, -2, 1.0], [1, -2, 0.95],
            [-2, -1, 0.95], [-1, -1, 1.0], [0, -1, 1.0], [1, -1, 1.0], [2, -1, 0.95],
            [-2,  0, 1.0],  [-1,  0, 1.0], [0,  0, 1.0], [1,  0, 1.0], [2,  0, 1.0],
            [-2,  1, 0.95], [-1,  1, 1.0], [0,  1, 1.0], [1,  1, 1.0], [2,  1, 0.95],
            [-1,  2, 0.95], [0,  2, 1.0], [1,  2, 0.95],
            // 上下左右四主射线（每向 3 颗渐淡）
            [0, -3.5, 0.92], [0, -4.7, 0.78], [0, -5.8, 0.56],
            [0,  3.5, 0.92], [0,  4.7, 0.78], [0,  5.8, 0.56],
            [-3.5, 0, 0.92], [-4.7, 0, 0.78], [-5.8, 0, 0.56],
            [ 3.5, 0, 0.92], [ 4.7, 0, 0.78], [ 5.8, 0, 0.56],
            // 四斜角微光芒
            [-3.1, -3.1, 0.78], [3.1, -3.1, 0.78],
            [-3.1,  3.1, 0.78], [3.1,  3.1, 0.78]
        ]

        // 37 颗弯月 + 星点微像素（相对滑块中心，网格步距 1.8px）：
        // 31 颗饱满细腻圆弧月牙 + 右上 5 颗微十字星 + 1 颗微星尘（末尾 6 颗为星点）
        readonly property var moonGrid: [
            // 月牙上部弧
            [ 0, -4, 0.85], [-1, -4, 0.92],
            [-2, -3, 0.96], [-1, -3, 0.90], [ 0, -3, 0.65],
            [-3, -2, 0.98], [-2, -2, 1.00], [-1, -2, 0.76],
            // 月牙中腰弧（左侧厚实、内凹圆润）
            [-4, -1, 0.96], [-3, -1, 1.00], [-2, -1, 0.94],
            [-4,  0, 1.00], [-3,  0, 1.00], [-2,  0, 0.95],
            [-4,  1, 0.98], [-3,  1, 1.00], [-2,  1, 1.00], [-1, 1, 0.72],
            // 月牙下部饱满收尾
            [-3,  2, 0.98], [-2,  2, 1.00], [-1,  2, 1.00], [ 0, 2, 0.94], [ 1, 2, 0.72],
            [-2,  3, 0.96], [-1,  3, 1.00], [ 0,  3, 1.00], [ 1, 3, 0.96], [ 2, 3, 0.84],
            [-1,  4, 0.88], [ 0,  4, 0.94], [ 1,  4, 0.86],
            // 右上微十字星（5 颗）+ 右中微小星点（1 颗）
            [ 3.4, -3.6, 0.96],
            [ 3.4, -4.6, 0.68], [3.4, -2.6, 0.68],
            [ 2.4, -3.6, 0.68], [4.4, -3.6, 0.68],
            [ 4.2, -1.2, 0.62]
        ]

        function parseHex(c) {
            var s = String(c)
            if (s.charAt(0) === "#") s = s.slice(1)
            if (s.length === 8) s = s.slice(2)
            return [
                parseInt(s.slice(0, 2), 16),
                parseInt(s.slice(2, 4), 16),
                parseInt(s.slice(4, 6), 16)
            ]
        }

        function rgbaStr(c, a) {
            var rgb = parseHex(c)
            return "rgba(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + "," + MathUtils.clamp01(a).toFixed(3) + ")"
        }

        function mixRgb(c1, c2, t) {
            var a = Array.isArray(c1) ? c1 : parseHex(c1)
            var b = Array.isArray(c2) ? c2 : parseHex(c2)
            return [
                Math.round(MathUtils.lerp(a[0], b[0], t)),
                Math.round(MathUtils.lerp(a[1], b[1], t)),
                Math.round(MathUtils.lerp(a[2], b[2], t))
            ]
        }

        function mixColor(c1, c2, t, alpha) {
            var rgb = mixRgb(c1, c2, t)
            return "rgba(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + "," + MathUtils.clamp01(alpha).toFixed(3) + ")"
        }

        function roundRectPath(ctx, x, y, w, h, r) {
            var rr = Math.min(r, w / 2, h / 2)
            ctx.beginPath()
            ctx.moveTo(x + rr, y)
            ctx.lineTo(x + w - rr, y)
            ctx.quadraticCurveTo(x + w, y, x + w, y + rr)
            ctx.lineTo(x + w, y + h - rr)
            ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h)
            ctx.lineTo(x + rr, y + h)
            ctx.quadraticCurveTo(x, y + h, x, y + h - rr)
            ctx.lineTo(x, y + rr)
            ctx.quadraticCurveTo(x, y, x + rr, y)
            ctx.closePath()
        }

        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            if (!root.th)
                return

            var t = root.morph
            var h = root.hoverMix
            var trackW = 66
            var trackH = 32
            var trackX = (width - trackW) / 2
            var trackY = (height - trackH) / 2
            var trackR = 12

            var thumbW = 28
            var thumbH = 28
            var pad = 2
            var thumbRightX = trackX + trackW - thumbW - pad
            var thumbLeftX = trackX + pad
            var thumbX = MathUtils.lerp(thumbRightX, thumbLeftX, t)
            var thumbY = trackY + pad
            var thumbR = 9
            var thumbCx = thumbX + thumbW / 2
            var thumbCy = thumbY + thumbH / 2

            // 1. 轨道外柔投影
            ctx.save()
            roundRectPath(ctx, trackX, trackY + 1.5, trackW, trackH, trackR)
            ctx.fillStyle = t > 0.5 ? root.th.switchShadowNight : root.th.switchShadowDay
            ctx.fill()
            ctx.restore()

            // 2. 轨道本体（暖雾白 ↔ 深炭夜黑）与柔和内凹感
            ctx.save()
            roundRectPath(ctx, trackX, trackY, trackW, trackH, trackR)
            ctx.fillStyle = mixColor(root.th.switchTrackDay, root.th.switchTrackNight, t, 1.0)
            ctx.fill()
            ctx.clip()
            var innerGrad = ctx.createLinearGradient(trackX, trackY, trackX, trackY + trackH)
            innerGrad.addColorStop(0.0, t > 0.5 ? root.th.switchInnerDarkNight : root.th.switchInnerDarkDay)
            innerGrad.addColorStop(0.28, "transparent")
            innerGrad.addColorStop(1.0, t > 0.5 ? root.th.switchInnerLightNight : root.th.switchInnerLightDay)
            ctx.fillStyle = innerGrad
            ctx.fillRect(trackX, trackY, trackW, trackH)
            ctx.restore()

            // 轨道细边与键盘焦点环
            roundRectPath(ctx, trackX + 0.5, trackY + 0.5, trackW - 1, trackH - 1, trackR)
            ctx.strokeStyle = root.activeFocus
                ? root.th.brand
                : mixColor(root.th.switchBorderDay, root.th.switchBorderNight, t, 0.95)
            ctx.lineWidth = root.activeFocus ? 1.8 : 1.0
            ctx.stroke()

            // 3. 滑块外溢出主题光晕（参考图核心质感：白天暖金上光晕 ↔ 夜间电光紫蓝底光晕）
            var dayGlow = (1.0 - t) * (0.76 + 0.24 * h)
            if (dayGlow > 0.01) {
                var dg = ctx.createRadialGradient(thumbCx + 2, thumbY + 3, 2, thumbCx + 2, thumbY + 3, 26)
                dg.addColorStop(0.0, rgbaStr(root.th.switchGlowDay, 0.52 * dayGlow))
                dg.addColorStop(0.45, rgbaStr(root.th.switchGlowDay, 0.22 * dayGlow))
                dg.addColorStop(1.0, rgbaStr(root.th.switchGlowDay, 0.0))
                ctx.fillStyle = dg
                ctx.beginPath()
                ctx.arc(thumbCx + 2, thumbY + 3, 26, 0, Math.PI * 2)
                ctx.fill()
            }

            var nightGlow = t * (0.82 + 0.18 * h)
            if (nightGlow > 0.01) {
                var ng = ctx.createRadialGradient(thumbCx, thumbY + thumbH - 1, 2, thumbCx, thumbY + thumbH - 1, 26)
                ng.addColorStop(0.0, rgbaStr(root.th.switchGlowNight, 0.68 * nightGlow))
                ng.addColorStop(0.48, rgbaStr(root.th.switchGlowNight, 0.28 * nightGlow))
                ng.addColorStop(1.0, rgbaStr(root.th.switchGlowNight, 0.0))
                ctx.fillStyle = ng
                ctx.beginPath()
                ctx.arc(thumbCx, thumbY + thumbH - 1, 26, 0, Math.PI * 2)
                ctx.fill()
            }

            // 4. 滑块主体（圆角方玻璃按键）
            ctx.save()
            roundRectPath(ctx, thumbX, thumbY, thumbW, thumbH, thumbR)
            var thumbGrad = ctx.createLinearGradient(thumbX, thumbY, thumbX, thumbY + thumbH)
            if (t < 0.5) {
                thumbGrad.addColorStop(0.0, mixColor(root.th.switchThumbTopDay, root.th.switchThumbNight, t, 1.0))
                thumbGrad.addColorStop(0.32, mixColor(root.th.switchThumbDay, root.th.switchThumbNight, t, 1.0))
                thumbGrad.addColorStop(1.0, mixColor(root.th.switchThumbBotDay, root.th.switchThumbBotNight, t, 1.0))
            } else {
                thumbGrad.addColorStop(0.0, mixColor(root.th.switchThumbDay, root.th.switchThumbTopNight, t, 1.0))
                thumbGrad.addColorStop(0.68, mixColor(root.th.switchThumbDay, root.th.switchThumbNight, t, 1.0))
                thumbGrad.addColorStop(1.0, mixColor(root.th.switchThumbFadeDay, root.th.switchThumbEdgeNight, t, 1.0))
            }
            ctx.fillStyle = thumbGrad
            ctx.fill()

            // 滑块内缘主题染色柔光
            ctx.clip()
            if (dayGlow > 0.02) {
                var innerTopGlow = ctx.createLinearGradient(thumbX, thumbY, thumbX, thumbY + 12)
                innerTopGlow.addColorStop(0.0, rgbaStr(root.th.switchGlowDay, 0.42 * dayGlow))
                innerTopGlow.addColorStop(1.0, rgbaStr(root.th.switchGlowDay, 0.0))
                ctx.fillStyle = innerTopGlow
                ctx.fillRect(thumbX, thumbY, thumbW, 12)
            }
            if (nightGlow > 0.02) {
                var innerBotGlow = ctx.createLinearGradient(thumbX, thumbY + thumbH, thumbX, thumbY + thumbH - 13)
                innerBotGlow.addColorStop(0.0, rgbaStr(root.th.switchGlowNight, 0.52 * nightGlow))
                innerBotGlow.addColorStop(1.0, rgbaStr(root.th.switchGlowNight, 0.0))
                ctx.fillStyle = innerBotGlow
                ctx.fillRect(thumbX, thumbY + thumbH - 13, thumbW, 13)
            }
            ctx.restore()

            // 滑块描边 + 发光高光弧（白天顶金边 ↔ 黑夜底电光紫蓝边）
            roundRectPath(ctx, thumbX + 0.5, thumbY + 0.5, thumbW - 1, thumbH - 1, thumbR)
            var borderGrad = ctx.createLinearGradient(thumbX, thumbY, thumbX, thumbY + thumbH)
            if (t < 0.5) {
                borderGrad.addColorStop(0.0, mixColor(root.th.switchGlowDay, root.th.switchBorderNight, t, 0.92))
                borderGrad.addColorStop(0.5, mixColor(root.th.switchThumbHighlightDay, root.th.switchBorderNight, t, 0.72))
                borderGrad.addColorStop(1.0, mixColor(root.th.switchBorderDay, root.th.switchGlowNight, t, 0.85))
            } else {
                borderGrad.addColorStop(0.0, mixColor(root.th.switchGlowDay, root.th.switchBorderTopNight, t, 0.78))
                borderGrad.addColorStop(0.55, mixColor(root.th.switchBorderDay, root.th.switchBorderMidNight, t, 0.85))
                borderGrad.addColorStop(1.0, mixColor(root.th.switchBorderDay, root.th.switchThumbHighlightNight, t, 0.98))
            }
            ctx.strokeStyle = borderGrad
            ctx.lineWidth = 1.25
            ctx.stroke()

            // 5. 高密度 37 颗微像素点阵（太阳 ↔ 弯月 + 星星：爆散 → 旋舞 → 磁吸重组）
            var step = 1.65
            var count = Math.min(sunGrid.length, moonGrid.length)
            for (var i = 0; i < count; i++) {
                var sp = sunGrid[i]
                var mp = moonGrid[i]
                // 按外围到中心波浪错峰出发，形成“先扬散、后汇聚”的呼吸节奏
                var distFromCenter = Math.sqrt(sp[0] * sp[0] + sp[1] * sp[1])
                var delay = MathUtils.clamp01((distFromCenter / 6.5) * 0.12 + (i % 5) * 0.014)
                var localT = MathUtils.clamp01((t - delay) / (1.0 - 0.18))
                var easedT = MathUtils.smoothstep(0.0, 1.0, localT)
                // 爆散包络：在过渡中段（localT = 0.5）向外充分炸散，起止点精确归零落格
                var burst = Math.sin(localT * Math.PI)
                var burstPow = Math.pow(burst, 0.85)
                // 每颗粒子拥有独立且确定的径向爆散角度与距离，围绕中心轻旋散开
                var seedAngle = Math.atan2(sp[1] + mp[1] + 0.01 * (i - 18), sp[0] + mp[0] + 0.01 * ((i * 7) % 13 - 6))
                var swirlAngle = seedAngle + ((i % 2 === 0 ? 1 : -1) * 1.15) * burst + localT * 0.85
                var burstRadius = (2.6 + ((i * 11) % 7) * 0.42) * burstPow

                var gx = MathUtils.lerp(sp[0], mp[0], easedT) + Math.cos(swirlAngle) * burstRadius
                var gy = MathUtils.lerp(sp[1], mp[1], easedT) + Math.sin(swirlAngle) * burstRadius
                var baseAlpha = MathUtils.lerp(sp[2], mp[2], easedT)

                // 夜间右上星尘轻柔闪烁
                if (i >= 31 && t > 0.45) {
                    var twinkle = 0.72 + 0.28 * Math.sin(root.starPhase + i * 1.1)
                    baseAlpha *= MathUtils.lerp(1.0, twinkle, t)
                }

                // 爆散飞舞中粒子微缩并泛出暖金↔紫蓝星尘辉光，落格后恢复清晰微方点
                var dotSize = MathUtils.lerp(1.38, 1.32, easedT) * (1.0 - 0.18 * burst)
                var px = thumbCx + gx * step - dotSize / 2
                var py = thumbCy + gy * step - dotSize / 2

                // 爆散过程与夜间的粒子外辉光
                var glowStrength = Math.max(t * 0.28, burst * 0.58)
                if (glowStrength > 0.04) {
                    var halo = 0.55 + burst * 0.85
                    ctx.fillStyle = mixColor(root.th.switchGlowDay, root.th.switchGlowNight, easedT, glowStrength * baseAlpha)
                    ctx.fillRect(px - halo, py - halo, dotSize + halo * 2, dotSize + halo * 2)
                }

                // 粒子本体：中段混入一点高亮星尘色，使散开轨迹肉眼清晰可见
                var baseRgb = mixRgb(root.th.switchParticleDay, root.th.switchParticleNight, easedT)
                var bodyColor = burst > 0.12
                    ? mixColor(
                        baseRgb,
                        mixRgb(root.th.switchGlowDay, root.th.switchThumbHighlightNight, easedT),
                        burst * 0.65,
                        Math.min(1.0, baseAlpha + burst * 0.25)
                    )
                    : mixColor(baseRgb, baseRgb, 0.0, baseAlpha)
                ctx.fillStyle = bodyColor
                ctx.fillRect(px, py, dotSize, dotSize)
            }
        }
    }

    MouseArea {
        id: switchMouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.triggerToggle()
    }

    Keys.onReturnPressed: root.triggerToggle()
    Keys.onSpacePressed: root.triggerToggle()
}
