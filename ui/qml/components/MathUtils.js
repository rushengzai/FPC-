.pragma library

/* 界面动效与插值公共数学函数，供 ReviewCardStack / ThemeSwitch 等组件复用。 */
function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v))
}

function clamp01(v) {
    return clamp(v, 0.0, 1.0)
}

function lerp(a, b, t) {
    return a + (b - a) * t
}

function smoothstep(edge0, edge1, x) {
    var t = clamp01((x - edge0) / Math.max(0.0001, edge1 - edge0))
    return t * t * (3.0 - 2.0 * t)
}

function easeOutCubic(t) {
    var u = 1.0 - clamp01(t)
    return 1.0 - u * u * u
}
