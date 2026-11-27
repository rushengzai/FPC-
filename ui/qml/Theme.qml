import QtQuick 2.15

/* 设计令牌集中定义，界面组件只引用这里的名字，不写死颜色/字号。
   设计师改这一份即可全局换肤。 */
QtObject {
    // 品牌与表面
    property color bg: "#F2FBF6"
    property color surface: "#FEFEFE"
    property color surfaceSubtle: "#F9FBFA"
    property color overlay: "#CC151515"
    property color glassBg: "#B82B2A24"
    property color glassBorder: "#80FFFFFF"
    property color glassHighlight: "#66FFFFFF"
    property color glassText: "#FFFFFF"
    property color brand: "#16A35B"
    property color brandStrong: "#2B2A24"
    property color brandSoft: "#E5F6EB"
    property color brandLine: "#8ACFA4"

    // 边框与文本
    property color border: "#E2E4E7"
    property color borderStrong: "#C9CDD1"
    property color textPrimary: "#151515"
    property color textSecondary: "#66666A"
    property color textTertiary: "#98999D"

    // 语义
    property color infoFg: "#124D91"
    property color infoBg: "#DFEFFD"
    property color okFg: "#096B37"
    property color okBg: "#E7F7ED"
    property color badFg: "#D8323B"
    property color badBg: "#FDE2DF"
    property color warnFg: "#775B00"
    property color warnBg: "#FFF7D9"
    property color naFg: "#6B6D71"
    property color naBg: "#F0F1F2"

    // 字号阶梯
    property int fsPageTitle: 24
    property int fsSection: 18
    property int fsCardTitle: 16
    property int fsBody: 14
    property int fsBodySmall: 13
    property int fsCaption: 12
    property int fsMicro: 11
    property int fsLogo: 11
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
