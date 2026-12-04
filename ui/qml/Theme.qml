import QtQuick 2.15

/* 设计令牌集中定义，界面组件只引用这里的名字，不写死颜色/字号。
   设计师改这一份即可全局换肤。 */
QtObject {
    property bool dark: false

    // 品牌与表面
    property color bg: dark ? "#111816" : "#F2FBF6"
    property color surface: dark ? "#1A2420" : "#FEFEFE"
    property color surfaceSubtle: dark ? "#202D28" : "#F9FBFA"
    property color surfaceHover: dark ? "#26372F" : "#EEF8F1"
    property color overlay: dark ? "#D9000000" : "#CC151515"
    property color glassBg: dark ? "#CC1F2D2A" : "#B82B2A24"
    property color glassBorder: "#80FFFFFF"
    property color glassHighlight: "#66FFFFFF"
    property color glassText: "#FFFFFF"
    property color previewCanvasDark: "#202824"
    property color previewCanvasLight: "#F4F7F5"
    property color previewTextDark: "#DDEBE3"
    property color brand: dark ? "#62D79A" : "#16A35B"
    property color brandStrong: dark ? "#E8F5EE" : "#2B2A24"
    property color brandSoft: dark ? "#173A2A" : "#E5F6EB"
    property color brandLine: dark ? "#4D9D75" : "#8ACFA4"

    // 边框与文本
    property color border: dark ? "#34423D" : "#E2E4E7"
    property color borderStrong: dark ? "#52635B" : "#C9CDD1"
    property color textPrimary: dark ? "#F1F7F4" : "#151515"
    property color textSecondary: dark ? "#C1D1CA" : "#66666A"
    property color textTertiary: dark ? "#8EA69C" : "#98999D"

    // 语义
    property color infoFg: dark ? "#8BB9FF" : "#124D91"
    property color infoBg: dark ? "#1B3450" : "#DFEFFD"
    property color okFg: dark ? "#80E8AA" : "#096B37"
    property color okBg: dark ? "#173D2B" : "#E7F7ED"
    property color badFg: dark ? "#FF9A9F" : "#D8323B"
    property color badBg: dark ? "#51282C" : "#FDE2DF"
    property color warnFg: dark ? "#F5D37B" : "#775B00"
    property color warnBg: dark ? "#4A3D1D" : "#FFF7D9"
    property color naFg: dark ? "#B3BDB9" : "#6B6D71"
    property color naBg: dark ? "#303A37" : "#F0F1F2"
    property color switchTrackNight: "#14161D"
    property color switchTrackDay: "#ECECE8"
    property color switchThumbNight: "#23283B"
    property color switchThumbDay: "#FBFBF9"
    property color switchBorderNight: "#333A52"
    property color switchBorderDay: "#D5D4CE"
    property color switchGlowNight: "#7C8CFF"
    property color switchGlowDay: "#F59E0B"
    property color switchThumbHighlightNight: "#C7D2FE"
    property color switchThumbHighlightDay: "#FDE68A"
    property color switchParticleNight: "#F4F7FF"
    property color switchParticleDay: "#4B4E53"
    property color switchShadowNight: "#6B000000"
    property color switchShadowDay: "#24282D2A"
    property color switchInnerDarkNight: "#7A000000"
    property color switchInnerDarkDay: "#14000000"
    property color switchInnerLightNight: "#0DFFFFFF"
    property color switchInnerLightDay: "#8CFFFFFF"
    property color switchThumbTopDay: "#FFFDF5"
    property color switchThumbBotDay: "#EEEEEB"
    property color switchThumbFadeDay: "#F2F2EE"
    property color switchThumbTopNight: "#1B2030"
    property color switchThumbBotNight: "#1A1F30"
    property color switchThumbEdgeNight: "#46517D"
    property color switchBorderTopNight: "#3A425E"
    property color switchBorderMidNight: "#596696"
    property color rippleEdgeNight: "#818CF8"
    property color rippleEdgeDay: "#F59E0B"

    // 字号阶梯
    property int fsPageTitle: 24
    property int fsSection: 18
    property int fsBody: 14
    property int fsBodySmall: 13
    property int fsCaption: 12
    property int fsMicro: 11
    property int fsIcon: 17
    property int fsIndicator: 10
    property int fsKpi: 30

    // 间距（4 的倍数）
    property int gapXs: 4
    property int gapS: 8
    property int gapM: 12
    property int gapL: 16
    property int gapXl: 24
    property int gap2Xl: 32

    // 圆角
    property int radiusCard: 20
    property int radiusControl: 10
    property int radiusMenu: 6
    property int radiusPill: 999

    // 字体
    property string fontFamily: "Microsoft YaHei UI"

    // 语义色助手
    function fg(kind) {
        if (kind === "info") return infoFg
        if (kind === "ok") return okFg
        if (kind === "bad") return badFg
        if (kind === "warn") return warnFg
        return naFg
    }
    function bgFor(kind) {
        if (kind === "info") return infoBg
        if (kind === "ok") return okBg
        if (kind === "bad") return badBg
        if (kind === "warn") return warnBg
        return naBg
    }
}
