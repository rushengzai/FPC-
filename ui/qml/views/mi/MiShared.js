.pragma library

function deepClone(obj) {
    return JSON.parse(JSON.stringify(obj))
}

function genUid(prefix) {
    return (prefix || "u") + "_" + Date.now() + "_" + Math.floor(Math.random() * 100000)
}

function dictOptions(libraryData, key, fallback) {
    var dicts = (libraryData && libraryData.param_dicts) ? libraryData.param_dicts : null
    if (dicts && Array.isArray(dicts[key]) && dicts[key].length > 0)
        return dicts[key].slice()
    return Array.isArray(fallback) ? fallback.slice() : []
}

function boardTypeOptions(libraryData, fallback, allLabel) {
    var out = []
    if (allLabel)
        out.push(allLabel)
    var fws = (libraryData && Array.isArray(libraryData.board_frameworks)) ? libraryData.board_frameworks : []
    for (var i = 0; i < fws.length; i++) {
        var bt = fws[i] ? String(fws[i].board_type || "").trim() : ""
        if (bt && out.indexOf(bt) === -1)
            out.push(bt)
    }
    var dictList = dictOptions(libraryData, "board_types", fallback || [])
    for (var j = 0; j < dictList.length; j++) {
        var item = String(dictList[j] || "").trim()
        if (item && out.indexOf(item) === -1)
            out.push(item)
    }
    return out
}

function matchedKeywordCategories(libraryCache, stepName, stepDesc) {
    var cats = (libraryCache && Array.isArray(libraryCache.keywordParamCategories))
               ? libraryCache.keywordParamCategories : []
    if (cats.length === 0)
        return []
    var hay = (String(stepName || "") + " " + String(stepDesc || "")).toLowerCase()
    if (!hay.trim())
        return []
    var out = []
    for (var i = 0; i < cats.length; i++) {
        var cat = cats[i]
        var kws = Array.isArray(cat.keywords) ? cat.keywords : []
        for (var j = 0; j < kws.length; j++) {
            var kw = String(kws[j] || "").trim().toLowerCase()
            if (kw && hay.indexOf(kw) !== -1) {
                out.push(cat)
                break
            }
        }
    }
    return out
}

function allModelNumbers(header) {
    var out = []
    if (!header) return out
    var mainNo = String(header.model_no || "").trim()
    if (mainNo) out.push(mainNo)
    var shared = Array.isArray(header.shared_models) ? header.shared_models : []
    for (var i = 0; i < shared.length; i++) {
        var m = String((shared[i] && shared[i].model_no) || "").trim()
        if (m && out.indexOf(m) === -1)
            out.push(m)
    }
    return out
}

function formatInlineModels(header) {
    return allModelNumbers(header).join(" / ")
}

function formatInlineCustomers(header) {
    var out = []
    if (!header) return ""
    var mainCust = String(header.customer_name || "").trim()
    if (mainCust) out.push(mainCust)
    var shared = Array.isArray(header.shared_models) ? header.shared_models : []
    for (var i = 0; i < shared.length; i++) {
        var c = String((shared[i] && shared[i].customer_name) || "").trim()
        if (c && out.indexOf(c) === -1)
            out.push(c)
    }
    return out.join(" / ")
}

/* 统一解析 MiBridge 返回 JSON：
   - 取消文件对话框（cancelled: true）静默返回；
   - 后端业务报错已通过 miBridge.errorOccurred 单通道弹全局 Toast，此处不重复弹；
   - 仅当 JSON 解析异常时兜底调用 toastFn。 */
function callBridge(rawJson, toastFn) {
    try {
        var res = JSON.parse(rawJson)
        if (!res || typeof res !== "object")
            return { ok: false, error: "返回数据格式异常", data: null }
        return res
    } catch (e) {
        if (typeof toastFn === "function")
            toastFn("返回数据解析失败：" + e)
        return { ok: false, error: String(e), data: null }
    }
}
