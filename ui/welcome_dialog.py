"""按应用版本首次显示的功能介绍弹窗。"""

from __future__ import annotations

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)


FEATURES = [
    ("01", "批量扫描与结果复核", "扫描目录中的 DXF、Gerber、钻孔文件，并集中复核异常结果。"),
    ("02", "DXF 工程检查", "实心、整板、重线、镜像、文字打散、阵列缺图。"),
    ("03", "GKO 与连接位检查", "按单 PCS 或连片模式检查连接位，GKO 必须整板导出。"),
    ("04", "订单板宽检查", "默认 250 mm，特殊订单可选择 260 mm，按定位孔中心距计算。"),
]


class WelcomeDialog(QDialog):
    def __init__(self, parent, version: str):
        super().__init__(parent)
        self.setWindowTitle("功能介绍")
        self.setModal(True)
        self.setMinimumSize(720, 500)
        self._build_ui(version)

    def _build_ui(self, version: str) -> None:
        self.setStyleSheet(
            "QDialog { background: #f4f7fa; }"
            "QLabel#intro_title { color: #20313d; font-size: 24px; font-weight: 700; }"
            "QLabel#intro_subtitle { color: #536473; font-size: 14px; }"
            "QFrame#feature_card { background: #ffffff; border: 1px solid #d7e1e8; border-radius: 10px; }"
            "QLabel#feature_icon { color: #2d6a86; background: #e0edf3; border-radius: 18px; "
            "font: 700 13px Consolas; padding: 8px; }"
            "QLabel#feature_title { color: #20313d; font-size: 15px; font-weight: 700; }"
            "QLabel#feature_text { color: #536473; font-size: 13px; line-height: 1.4; }"
            "QPushButton#intro_primary { background: #2d6a86; color: #ffffff; border: 0; "
            "border-radius: 6px; padding: 9px 24px; font-weight: 600; }"
            "QPushButton#intro_primary:hover { background: #255a72; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(32, 28, 32, 24)
        root.setSpacing(10)

        title = QLabel("欢迎使用 鑫盈通达 FPC 工程自检工具")
        title.setObjectName("intro_title")
        root.addWidget(title)
        subtitle = QLabel(f"本版本功能介绍 · v{version.lstrip('v')}")
        subtitle.setObjectName("intro_subtitle")
        root.addWidget(subtitle)

        grid = QGridLayout()
        grid.setContentsMargins(0, 18, 0, 12)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        for index, (icon, heading, description) in enumerate(FEATURES):
            card = QFrame()
            card.setObjectName("feature_card")
            card_layout = QHBoxLayout(card)
            card_layout.setContentsMargins(16, 16, 16, 16)
            card_layout.setSpacing(12)
            icon_label = QLabel(icon)
            icon_label.setObjectName("feature_icon")
            icon_label.setAlignment(Qt.AlignCenter)
            icon_label.setFixedSize(36, 36)
            card_layout.addWidget(icon_label, 0, Qt.AlignTop)
            text_layout = QVBoxLayout()
            text_layout.setContentsMargins(0, 0, 0, 0)
            text_layout.setSpacing(5)
            feature_title = QLabel(heading)
            feature_title.setObjectName("feature_title")
            text_layout.addWidget(feature_title)
            feature_text = QLabel(description)
            feature_text.setObjectName("feature_text")
            feature_text.setWordWrap(True)
            text_layout.addWidget(feature_text)
            text_layout.addStretch(1)
            card_layout.addLayout(text_layout, 1)
            grid.addWidget(card, index // 2, index % 2)
        root.addLayout(grid, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.start_button = QPushButton("开始使用")
        self.start_button.setObjectName("intro_primary")
        self.start_button.clicked.connect(self.accept)
        footer.addWidget(self.start_button)
        root.addLayout(footer)
