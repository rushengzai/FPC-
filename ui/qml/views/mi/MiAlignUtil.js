.pragma library

function normalizePart(raw) {
    return String(raw || "").replace(/^\s*\n+|\n+\s*$/g, "").trim()
}

function parseSegments(raw) {
    if (Array.isArray(raw))
        return raw
    if (typeof raw === "string") {
        try {
            var arr = JSON.parse(raw || "[]")
            return Array.isArray(arr) ? arr : []
        } catch (e) {
            return []
        }
    }
    return []
}

function buildCharAligns(fullText, segments) {
    var txt = String(fullText || "")
    var segs = parseSegments(segments)
    var aligns = []
    for (var i = 0; i < txt.length; i++)
        aligns.push("center")
    if (segs.length === 0 || txt.length === 0)
        return aligns

    var cursor = 0
    var matchedAll = true
    for (var k = 0; k < segs.length; k++) {
        var seg = segs[k]
        if (!seg || typeof seg.text !== "string" || !seg.text.trim())
            continue
        var a = (seg.align === "left" || seg.align === "right") ? seg.align : "center"
        var pos = txt.indexOf(seg.text, cursor)
        if (pos === -1) {
            matchedAll = false
            break
        }
        for (var c = pos; c < pos + seg.text.length && c < txt.length; c++)
            aligns[c] = a
        cursor = pos + seg.text.length
    }
    if (!matchedAll) {
        // 回退：仅当所有有效片段按换行拼接后的总长度与当前文本完全一致时才按段顺序分配
        var expectedLen = 0
        var validCount = 0
        for (var v = 0; v < segs.length; v++) {
            if (segs[v] && typeof segs[v].text === "string" && segs[v].text.trim()) {
                expectedLen += segs[v].text.length
                validCount++
            }
        }
        if (validCount > 0 && expectedLen + (validCount - 1) === txt.length) {
            var idx = 0
            for (var m = 0; m < segs.length && idx < txt.length; m++) {
                var s = segs[m]
                if (!s || typeof s.text !== "string" || !s.text.trim()) continue
                var al = (s.align === "left" || s.align === "right") ? s.align : "center"
                for (var n = 0; n < s.text.length && idx < txt.length; n++, idx++)
                    aligns[idx] = al
                if (idx < txt.length && txt.charAt(idx) === "\n") {
                    aligns[idx] = al
                    idx++
                }
            }
        }
    }
    return aligns
}

function segmentsFromAligns(fullText, aligns) {
    var txt = String(fullText || "")
    if (txt.length === 0)
        return []
    var segs = []
    var hasNonCenter = false
    var curAlign = aligns[0] || "center"
    var start = 0
    for (var i = 1; i <= txt.length; i++) {
        var a = i < txt.length ? (aligns[i] || "center") : ""
        if (i === txt.length || a !== curAlign) {
            var part = normalizePart(txt.slice(start, i))
            if (part.length > 0) {
                if (segs.length > 0 && segs[segs.length - 1].align === curAlign) {
                    segs[segs.length - 1].text += "\n" + part
                } else {
                    segs.push({ text: part, align: curAlign })
                }
                if (curAlign !== "center")
                    hasNonCenter = true
            }
            curAlign = a
            start = i
        }
    }
    return hasNonCenter ? segs : []
}

function applySelectionAlign(fullText, existingSegments, selStart, selEnd, targetAlign) {
    var txt = String(fullText || "")
    if (txt.length === 0)
        return []
    var aligns = buildCharAligns(txt, existingSegments)
    var s = Math.max(0, Math.min(txt.length, selStart || 0))
    var e = Math.max(0, Math.min(txt.length, selEnd || 0))
    if (e > s) {
        for (var i = s; i < e; i++)
            aligns[i] = targetAlign
    } else {
        for (var j = 0; j < txt.length; j++)
            aligns[j] = targetAlign
    }
    return segmentsFromAligns(txt, aligns)
}

function syncCharAlignsDiff(oldText, newText, oldAligns) {
    var o = String(oldText || "")
    var n = String(newText || "")
    var aligns = Array.isArray(oldAligns) ? oldAligns : []
    var p = 0
    var minLen = Math.min(o.length, n.length)
    while (p < minLen && o.charCodeAt(p) === n.charCodeAt(p))
        p++
    var oldEnd = o.length
    var newEnd = n.length
    while (oldEnd > p && newEnd > p && o.charCodeAt(oldEnd - 1) === n.charCodeAt(newEnd - 1)) {
        oldEnd--
        newEnd--
    }
    var insLen = newEnd - p
    var inheritAlign = "center"
    if (p > 0 && p - 1 < aligns.length)
        inheritAlign = aligns[p - 1] || "center"
    else if (oldEnd < aligns.length)
        inheritAlign = aligns[oldEnd] || "center"

    var nextAligns = aligns.slice(0, p)
    for (var i = 0; i < insLen; i++)
        nextAligns.push(inheritAlign)
    for (var j = oldEnd; j < aligns.length; j++)
        nextAligns.push(aligns[j])
    return nextAligns
}

function syncSegmentsOnTextEdit(oldText, newText, existingSegments) {
    var segs = parseSegments(existingSegments)
    if (segs.length === 0)
        return []
    var o = String(oldText || "")
    var n = String(newText || "")
    if (n.length === 0)
        return []
    var oldAligns = buildCharAligns(o, segs)
    var nextAligns = syncCharAlignsDiff(o, n, oldAligns)
    return segmentsFromAligns(n, nextAligns)
}

function previewGroups(rawText, segments, modelPlaceholder) {
    var segs = parseSegments(segments)
    var gLeft = []
    var gCenter = []
    var gRight = []
    if (segs.length === 0) {
        var plain = normalizePart(rawText)
        if (plain) gCenter.push(plain)
    } else {
        for (var k = 0; k < segs.length; k++) {
            if (!segs[k] || !segs[k].text) continue
            if (segs[k].align === "left") gLeft.push(segs[k].text)
            else if (segs[k].align === "right") gRight.push(segs[k].text)
            else gCenter.push(segs[k].text)
        }
    }
    var leftText = gLeft.join("\n")
    var centerText = gCenter.join("\n")
    var rightText = gRight.join("\n")
    // 与后端 exporter._description_cells 对齐：带型号工序说明栏仅占 C:D 两列，若同时有三组则中+右合入右列并取右对齐
    if (modelPlaceholder && leftText !== "" && centerText !== "" && rightText !== "") {
        rightText = centerText + "\n" + rightText
        centerText = ""
    }
    return {
        left: leftText,
        center: centerText,
        right: rightText,
        hasCustom: segs.length > 0,
        twoColumn: !!modelPlaceholder
    }
}
