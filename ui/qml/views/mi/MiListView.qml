import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../../components"

/* MI 流程卡历史存档列表与主入口页 */
Item {
    id: root
    property QtObject th
    property var miApi
    property bool darkMode: false
    property var libraryData: ({})
    property var documentsList: []
    property string searchKeyword: ""
    property string filterBoardType: ""

    signal toggleDarkMode(bool nextDark, var originItem)
    signal requestNewMi()
    signal requestImportDoc()
    signal requestImportPack()
    signal requestAdminMode()
    signal requestRefresh(string keyword, string boardType)
    signal requestOpenDoc(string docId)
    signal requestExportDoc(string docId)
    signal requestDuplicateDoc(string docId, string modelNo)
    signal requestDeleteDoc(string docId, string modelNo)

    function boardTypeOptions() {
        var list = ["全部产品类型"]
        var fws = (libraryData && Array.isArray(libraryData.board_frameworks)) ? libraryData.board_frameworks : []
        for (var k = 0; k < fws.length; k++) {
            if (list.indexOf(fws[k].board_type) === -1)
                list.push(fws[k].board_type)
        }
        var dicts = (libraryData && libraryData.param_dicts) ? libraryData.param_dicts : null
        var bt = dicts && dicts.board_types ? dicts.board_types : []
        for (var i = 0; i < bt.length; i++) {
            if (list.indexOf(bt[i]) === -1)
                list.push(bt[i])
        }
        return list
    }

    function friendlyLibLabel() {
        var v = (libraryData && libraryData.library_version) ? String(libraryData.library_version) : ""
        if (!v || v === "seed-1.0") return "默认标准工艺库"
        return "工艺库 " + v
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.th.gapXl
        spacing: root.th.gapL

        /* ---- 顶部标题栏 ---- */
        RowLayout {
            Layout.fillWidth: true
            spacing: root.th.gapS

            ColumnLayout {
                Layout.fillWidth: true
                spacing: root.th.gapXs
                RowLayout {
                    spacing: root.th.gapS
                    Text {
                        text: "MI 流程卡"
                        color: root.th.textPrimary
                        font.family: root.th.fontFamily
                        font.pixelSize: root.th.fsPageTitle
                        font.bold: true
                    }
                    Pill {
                        th: root.th
                        kind: "info"
                        label: root.friendlyLibLabel()
                    }
                    Pill {
                        th: root.th
                        visible: !!root.miApi && root.miApi.isAdmin
                        kind: "warn"
                        label: "管理端已登录"
                    }
                }
                Text {
                    text: "选产品类型、勾本次用到的材料、填客户编码即可自动生成流程卡，再按需微调并导出 Excel"
                    color: root.th.textTertiary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                }
            }

            ThemeSwitch {
                id: miThemeSwitch
                th: root.th
                checked: root.darkMode
                onToggled: root.toggleDarkMode(checked, miThemeSwitch)
            }

            AppButton {
                th: root.th
                text: "导入 MI 文件"
                onClicked: root.requestImportDoc()
            }

            AppButton {
                th: root.th
                text: "导入工艺库"
                onClicked: root.requestImportPack()
            }

            AppButton {
                th: root.th
                text: (root.miApi && root.miApi.isAdmin) ? "管理端设置" : "管理员入口"
                onClicked: root.requestAdminMode()
            }

            AppButton {
                th: root.th
                primary: true
                text: "+ 新建 MI"
                onClicked: root.requestNewMi()
            }
        }

        /* ---- 检索与筛选栏 ---- */
        Card {
            th: root.th
            Layout.fillWidth: true
            implicitHeight: 64
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: root.th.gapL
                anchors.rightMargin: root.th.gapL
                spacing: root.th.gapM

                InputField {
                    id: keywordInput
                    Layout.fillWidth: true
                    th: root.th
                    text: root.searchKeyword
                    placeholderText: "按生产型号、客户编码或客户名称搜索..."
                    onTextChanged: root.requestRefresh(text, boardFilterCombo.currentIndex <= 0 ? "" : boardFilterCombo.resolvedText())
                }

                MiSelect {
                    id: boardFilterCombo
                    th: root.th
                    Layout.preferredWidth: 168
                    implicitHeight: 36
                    model: root.boardTypeOptions()
                    currentIndex: 0
                    onSelected: root.requestRefresh(keywordInput.text, index <= 0 ? "" : text)
                }

                Text {
                    text: "共 " + root.documentsList.length + " 份存档"
                    color: root.th.textSecondary
                    font.family: root.th.fontFamily
                    font.pixelSize: root.th.fsCaption
                }
            }
        }

        /* ---- 历史 MI 表格列表 ---- */
        Card {
            th: root.th
            Layout.fillWidth: true
            Layout.fillHeight: true

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                /* 表头 */
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 42
                    color: root.th.surfaceSubtle
                    radius: root.th.radiusCard
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                        height: parent.radius
                        color: root.th.surfaceSubtle
                    }
                    Rectangle {
                        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                        height: 1
                        color: root.th.border
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: root.th.gapL
                        anchors.rightMargin: root.th.gapL
                        spacing: root.th.gapM
                        Text { Layout.preferredWidth: 170; text: "生产型号"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: 110; text: "产品板类"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: 100; text: "客户编码"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.fillWidth: true; text: "客户名称"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: 64; text: "版本"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: 156; text: "BOM / 工序 / 辅料卡"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: 140; text: "最后修改"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true }
                        Text { Layout.preferredWidth: 256; text: "操作"; color: root.th.textSecondary; font.family: root.th.fontFamily; font.pixelSize: root.th.fsCaption; font.bold: true; horizontalAlignment: Text.AlignRight }
                    }
                }

                /* 列表主体 */
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ListView {
                        id: docListView
                        anchors.fill: parent
                        clip: true
                        model: root.documentsList
                        visible: root.documentsList.length > 0
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            width: docListView.width
                            height: 54
                            color: rowHover.containsMouse ? root.th.surfaceHover : "transparent"

                            Rectangle {
                                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                                height: 1
                                color: root.th.border
                            }

                            MouseArea {
                                id: rowHover
                                anchors.fill: parent
                                hoverEnabled: true
                                onDoubleClicked: root.requestOpenDoc(modelData.id)
                            }

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: root.th.gapL
                                anchors.rightMargin: root.th.gapL
                                spacing: root.th.gapM

                                Text {
                                    Layout.preferredWidth: 170
                                    text: modelData.model_no || "-"
                                    color: root.th.textPrimary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBody
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Item {
                                    Layout.preferredWidth: 110
                                    implicitHeight: 24
                                    Pill {
                                        anchors.verticalCenter: parent.verticalCenter
                                        th: root.th
                                        kind: "ok"
                                        label: modelData.board_type || "通用基础"
                                    }
                                }
                                Text {
                                    Layout.preferredWidth: 100
                                    text: modelData.customer_code || "-"
                                    color: root.th.textPrimary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBodySmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.customer_name || "-"
                                    color: root.th.textSecondary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBodySmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.preferredWidth: 64
                                    text: modelData.version || "A0"
                                    color: root.th.textPrimary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsBodySmall
                                }
                                Text {
                                    Layout.preferredWidth: 156
                                    text: (modelData.bom_count || 0) + " 料 / " + (modelData.step_count || 0) + " 序 / " + (modelData.aux_count || 0) + " 卡"
                                    color: root.th.textSecondary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsCaption
                                }
                                Text {
                                    Layout.preferredWidth: 140
                                    text: modelData.updated_at || "-"
                                    color: root.th.textTertiary
                                    font.family: root.th.fontFamily
                                    font.pixelSize: root.th.fsCaption
                                    elide: Text.ElideRight
                                }
                                RowLayout {
                                    Layout.preferredWidth: 256
                                    spacing: root.th.gapXs
                                    Item { Layout.fillWidth: true }
                                    AppButton {
                                        th: root.th
                                        implicitWidth: 56
                                        implicitHeight: 30
                                        text: "编辑"
                                        onClicked: root.requestOpenDoc(modelData.id)
                                    }
                                    AppButton {
                                        th: root.th
                                        implicitWidth: 56
                                        implicitHeight: 30
                                        text: "导出"
                                        onClicked: root.requestExportDoc(modelData.id)
                                    }
                                    AppButton {
                                        th: root.th
                                        implicitWidth: 56
                                        implicitHeight: 30
                                        text: "复制"
                                        onClicked: root.requestDuplicateDoc(modelData.id, modelData.model_no)
                                    }
                                    AppButton {
                                        th: root.th
                                        implicitWidth: 56
                                        implicitHeight: 30
                                        text: "删除"
                                        onClicked: root.requestDeleteDoc(modelData.id, modelData.model_no)
                                    }
                                }
                            }
                        }
                    }

                    /* 空态 */
                    ColumnLayout {
                        anchors.centerIn: parent
                        visible: root.documentsList.length === 0
                        spacing: root.th.gapM
                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: (root.searchKeyword || root.filterBoardType) ? "没有匹配的 MI 存档" : "尚未保存任何 MI 流程卡"
                            color: root.th.textPrimary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsSection
                            font.bold: true
                        }
                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: "点击右上角「+ 新建 MI」，填写型号、板类、客户编码并勾选物料份数即可自动生成流程卡"
                            color: root.th.textTertiary
                            font.family: root.th.fontFamily
                            font.pixelSize: root.th.fsBodySmall
                        }
                        RowLayout {
                            Layout.alignment: Qt.AlignHCenter
                            spacing: root.th.gapS
                            AppButton {
                                th: root.th
                                text: "导入 MI 文件"
                                onClicked: root.requestImportDoc()
                            }
                            AppButton {
                                th: root.th
                                primary: true
                                text: "+ 新建第一份 MI"
                                onClicked: root.requestNewMi()
                            }
                        }
                    }
                }
            }
        }
    }
}
