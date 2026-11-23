import QtQuick 2.15

/* 设计令牌集中定义，界面组件只引用这里的名字，不写死颜色/字号。
   设计师改这一份即可全局换肤。 */
QtObject {
    // 品牌
    property color brand: "#2D6A86"
    property color brandStrong: "#24566D"
    property color brandSoft: "#E4EEF4"
    property color brandLine: "#9FBECD"

    // 表面
    property color bg: "#F4F7FA"
    property color surface: "#FFFFFF"
    property color surfaceAlt: "#F8FAFC"
    property color border: "#DCE6ED"
    property color borderStrong: "#C7D6E0"

    // 文本
    property color textPrimary: "#1B2F3A"
    property color textSecondary: "#54697A"
    property color textTertiary: "#8FA3B2"

    // 语义
    property color okFg: "#0E7A5F"
    property color okBg: "#E1F1EA"
    property color badFg: "#B4362B"
    property color badBg: "#FBEAE7"
    property color warnFg: "#96650A"
    property color warnBg: "#FBF0DA"
    property color naFg: "#647585"
    property color naBg: "#ECF1F5"

    // 字号阶梯
    property int fsPageTitle: 25
    property int fsSection: 17
    property int fsCardTitle: 16
    property int fsBody: 14
    property int fsBodySmall: 13
    property int fsCaption: 12
    property int fsMicro: 11

    // 间距（4 的倍数）
    property int gapXs: 4
    property int gapS: 8
    property int gapM: 12
    property int gapL: 16
    property int gapXl: 24

    // 圆角
    property int radiusCard: 12
    property int radiusControl: 8
    property int radiusPill: 999

    // 字体
    property string fontFamily: "Microsoft YaHei UI"

    // 语义色助手
    function fg(kind) {
        if (kind === "ok") return okFg
        if (kind === "bad") return badFg
        if (kind === "warn") return warnFg
        return naFg
    }
    function bgFor(kind) {
        if (kind === "ok") return okBg
        if (kind === "bad") return badBg
        if (kind === "warn") return warnBg
        return naBg
    }
}
