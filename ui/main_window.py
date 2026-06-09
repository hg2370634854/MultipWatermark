from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image
from PyQt6.QtCore import QSize, Qt, QThreadPool, QTimer
from PyQt6.QtGui import QAction, QColor, QIcon, QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.fonts import FONT_FAMILIES
from core.image_utils import ImageItem, decorate_thumbnail, thumbnail_bytes
from core.resources import app_icon
from core.watermark import render_watermarked
from ui.preview import PreviewWidget
from ui.qt_utils import pil_to_pixmap
from workers.tasks import ExportWorker, ScanWorker, ThumbnailWorker


class MultiWatermarkWindow(QMainWindow):
    """批量加水印主窗口，负责组织三栏界面、表单状态和后台任务。"""

    def __init__(self) -> None:
        """初始化窗口状态、线程池和界面。"""
        super().__init__()
        self.setWindowTitle("批量加水印")
        icon = app_icon()
        if not icon.isNull():
            self.setWindowIcon(icon)
        self.resize(1320, 820)
        self.folders: List[Path] = []
        self.images: List[ImageItem] = []
        self.ignored_file_count = 0
        self.discovered_image_count = 0
        self.selected_item: Optional[ImageItem] = None
        self.preview_source: Optional[Image.Image] = None
        self.preview_rendered: Optional[Image.Image] = None
        self.output_dir = ""
        self.thumbnail_jobs: List[Tuple[int, Path]] = []
        self.thumbnail_generation = 0
        self.pending_images: List[ImageItem] = []
        self.selected_thumbnail_row = -1
        self.thumbnail_pool = QThreadPool.globalInstance()
        # 扫描、缩略图和导出都走线程池，避免阻塞主界面。
        self.thumbnail_pool.setMaxThreadCount(4)

        self._build_ui()
        self._connect_signals()
        self.update_dynamic_form()
        self.update_preview()

    def _build_ui(self) -> None:
        """创建左侧图片列表、中间预览区和右侧参数表单。"""
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.left_panel = self._build_left()
        self.center_panel = self._build_center()
        self.right_panel = self._build_right()
        layout.addWidget(self.left_panel)
        layout.addWidget(self.center_panel)
        layout.addWidget(self.right_panel)
        self.setCentralWidget(central)
        self.apply_column_widths()

        export_action = QAction("开始生成", self)
        export_action.triggered.connect(self.export_all)
        self.addAction(export_action)

    def _build_left(self) -> QWidget:
        """创建左侧区域：添加/清空按钮、图片缩略图列表和统计信息。"""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 8, 10)
        self.add_folder_button = QPushButton("添加文件夹")
        self.clear_folders_button = QPushButton("清空")
        top_row = QHBoxLayout()
        top_row.addWidget(self.add_folder_button, 1)
        top_row.addWidget(self.clear_folders_button)
        self.image_list = QListWidget()
        self.image_list.setViewMode(QListView.ViewMode.IconMode)
        self.image_list.setFlow(QListView.Flow.TopToBottom)
        self.image_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.image_list.setMovement(QListView.Movement.Static)
        self.image_list.setWrapping(False)
        self.image_list.setWordWrap(True)
        self.image_list.setUniformItemSizes(True)
        self.image_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.image_list.setIconSize(QSize(160, 110))
        self.image_list.setGridSize(QSize(172, 142))
        self.image_list.setSpacing(12)
        self.image_list.setStyleSheet("""
            QListWidget { outline: 0; show-decoration-selected: 0; }
            QListWidget::item { background: transparent; padding: 6px; border: none; }
            QListWidget::item:selected,
            QListWidget::item:selected:active,
            QListWidget::item:selected:!active { background: transparent; border: none; color: inherit; }
        """)
        self.stats_label = QLabel("已选择 0 个图片，其中 0 个文件夹，0 个文件被忽略")
        self.stats_label.setObjectName("leftStatsLabel")
        self.stats_label.setWordWrap(True)
        self.stats_label.setFixedHeight(72)
        layout.addLayout(top_row)
        layout.addWidget(self.image_list, 1)
        layout.addWidget(self.stats_label)
        return panel

    def _build_center(self) -> QWidget:
        """创建中间预览区域。"""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 10, 10, 10)
        self.preview = PreviewWidget()
        layout.addWidget(self.preview)
        return panel

    def _build_right(self) -> QWidget:
        """创建右侧可滚动参数表单区域。"""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        self.form_layout = QVBoxLayout(container)
        self.form_layout.setContentsMargins(8, 10, 8, 8)
        self.form_layout.setSpacing(12)
        scroll.setWidget(container)

        mode_group = self.make_group("水印类型")
        mode_layout = QHBoxLayout(mode_group)
        mode_layout.setContentsMargins(12, 12, 12, 12)
        mode_layout.setSpacing(12)
        self.text_mode = QRadioButton("文字水印")
        self.image_mode = QRadioButton("图片水印")
        self.text_mode.setChecked(True)
        self.mode_buttons = QButtonGroup(self)
        self.mode_buttons.addButton(self.text_mode)
        self.mode_buttons.addButton(self.image_mode)
        mode_layout.addWidget(self.text_mode)
        mode_layout.addWidget(self.image_mode)
        self.form_layout.addWidget(mode_group)

        self.dynamic_area = QWidget()
        # 文字水印/图片水印切换后，下面的表单组会动态重建。
        self.dynamic_layout = QVBoxLayout(self.dynamic_area)
        self.form_layout.addWidget(self.dynamic_area)
        self.form_layout.addStretch(1)
        return scroll

    def apply_column_widths(self) -> None:
        """按固定比例设置左右栏宽度，多余空间留给中间预览区。"""
        total = max(900, self.width())
        self.left_panel.setFixedWidth(max(180, int(total * 0.15)))
        self.right_panel.setFixedWidth(max(300, int(total * 0.25)))
        self.update_left_image_metrics()

    def update_left_image_metrics(self) -> None:
        """根据左侧列表当前宽度更新缩略图尺寸，保持横向填满。"""
        if not hasattr(self, "image_list"):
            return
        width = max(120, self.image_list.viewport().width() - 18)
        height = max(88, int(width * 0.68))
        self.image_list.setIconSize(QSize(width, height))
        self.image_list.setGridSize(QSize(width + 2, height + 30))

    def _connect_signals(self) -> None:
        """连接固定控件的信号。动态表单控件会在创建时单独连接。"""
        self.add_folder_button.clicked.connect(self.add_folders)
        self.clear_folders_button.clicked.connect(self.clear_folders)
        self.image_list.currentRowChanged.connect(self.select_image)
        self.text_mode.toggled.connect(self.update_dynamic_form)
        self.preview.watermarkMoved.connect(self.apply_dragged_position)

    def make_group(self, title: str) -> QGroupBox:
        """创建统一样式的右侧表单组。"""
        group = QGroupBox(title)
        group.setStyleSheet("""
            QGroupBox { margin-top: 30px; }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 8px;
                top: 12px;
                padding: 0 4px;
            }
        """)
        return group

    def update_dynamic_form(self) -> None:
        """根据水印类型重建右侧动态表单。"""
        while self.dynamic_layout.count():
            item = self.dynamic_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # 文字和图片水印的“添加”表单不同，布局和额外设置复用。
        if self.text_mode.isChecked():
            self._add_text_group()
        else:
            self._add_image_group()
        self._add_layout_group()
        self._add_extra_group()
        self.update_preview()

    def _add_text_group(self) -> None:
        """添加文字水印参数表单组。"""
        group = self.make_group("文字添加")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.text_input = QLineEdit("watermark")
        layout.addWidget(self.text_input)
        self.font_combo = QComboBox()
        self.font_combo.addItems(FONT_FAMILIES)
        self.font_combo.setCurrentText("苹方")
        self.font_size = QComboBox()
        self.font_size.addItems([str(v) for v in [18, 24, 32, 40, 48, 64, 80, 96, 120]])
        self.font_size.setCurrentText("48")
        self.color_button = QPushButton("颜色 #FFFFFF")
        self.font_color = "#FFFFFF"
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.font_combo, 1)
        row.addWidget(self.font_size)
        layout.addLayout(row)
        layout.addWidget(self.color_button)
        self.add_glow_controls(layout)
        self.dynamic_layout.addWidget(group)
        self.text_input.textChanged.connect(self.update_preview)
        self.font_combo.currentTextChanged.connect(self.update_preview)
        self.font_size.currentTextChanged.connect(self.update_preview)
        self.color_button.clicked.connect(self.pick_color)

    def _add_image_group(self) -> None:
        """添加图片水印参数表单组。"""
        group = self.make_group("图片添加")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.watermark_image_path = ""
        self.pick_watermark_button = QPushButton("选择水印图片")
        self.watermark_image_label = QLabel("未选择")
        self.watermark_image_label.setWordWrap(True)
        self.watermark_image_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.pick_watermark_button)
        layout.addWidget(self.watermark_image_label)
        self.image_scale = self._labeled_slider(layout, "缩放比例", 5, 200, 35)
        self.add_glow_controls(layout)
        self.dynamic_layout.addWidget(group)
        self.pick_watermark_button.clicked.connect(self.pick_watermark_image)

    def add_glow_controls(self, layout: QVBoxLayout) -> None:
        """给文字/图片水印添加共用的外发光配置项。"""
        glow_row = QHBoxLayout()
        self.glow_enabled = QCheckBox("外发光")
        self.glow_color = "#FFFFFF"
        self.glow_color_button = QPushButton("发光颜色 #FFFFFF")
        glow_row.addWidget(self.glow_enabled)
        glow_row.addWidget(self.glow_color_button, 1)
        layout.addLayout(glow_row)
        self.glow_enabled.toggled.connect(self.update_preview)
        self.glow_color_button.clicked.connect(self.pick_glow_color)

    def _add_layout_group(self) -> None:
        """添加位置、方向、透明度等布局参数表单组。"""
        group = self.make_group("布局设置")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.angle = self._labeled_slider(layout, "方向", -180, 180, 0)
        self.opacity = self._labeled_slider(layout, "透明度", 0, 100, 0)

        pos_row = QHBoxLayout()
        pos_row.addWidget(QLabel("位置"))
        self.tile_pos = QRadioButton("平铺")
        self.custom_pos = QRadioButton("自定义")
        self.tile_pos.setChecked(True)
        pos_row.addWidget(self.tile_pos)
        pos_row.addWidget(self.custom_pos)
        layout.addLayout(pos_row)
        self.position_buttons = QButtonGroup(self)
        self.position_buttons.addButton(self.tile_pos)
        self.position_buttons.addButton(self.custom_pos)

        self.position_dynamic = QWidget()
        self.position_dynamic_layout = QVBoxLayout(self.position_dynamic)
        layout.addWidget(self.position_dynamic)
        self.dynamic_layout.addWidget(group)

        self.tile_pos.toggled.connect(self.update_position_dynamic)
        self.update_position_dynamic()

    def update_position_dynamic(self) -> None:
        """根据“平铺/自定义”位置选项切换下方动态字段。"""
        while self.position_dynamic_layout.count():
            item = self.position_dynamic_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())
        if self.tile_pos.isChecked():
            self.sparsity = self._labeled_slider(self.position_dynamic_layout, "稀疏度", 1, 99, 55)
        else:
            # 自定义位置分为水平和垂直两行，每行都有锚点、数值和单位。
            self.h_left = QRadioButton("居左")
            self.h_right = QRadioButton("居右")
            self.h_left.setChecked(True)
            self.h_anchor_group = QButtonGroup(self.position_dynamic)
            self.h_anchor_group.addButton(self.h_left)
            self.h_anchor_group.addButton(self.h_right)
            self.h_value = QDoubleSpinBox()
            self.h_value.setRange(0, 99999)
            self.h_value.setValue(45)
            self.h_value.setFixedWidth(120)
            self.h_unit = QComboBox()
            self.h_unit.addItems(["px", "%"])
            self.h_unit.setCurrentText("%")
            self.h_unit.setFixedWidth(64)
            self._relative_row("水平相对位置", self.h_left, self.h_right, self.h_value, self.h_unit)

            self.v_top = QRadioButton("居上")
            self.v_bottom = QRadioButton("居下")
            self.v_top.setChecked(True)
            self.v_anchor_group = QButtonGroup(self.position_dynamic)
            self.v_anchor_group.addButton(self.v_top)
            self.v_anchor_group.addButton(self.v_bottom)
            self.v_value = QDoubleSpinBox()
            self.v_value.setRange(0, 99999)
            self.v_value.setValue(45)
            self.v_value.setFixedWidth(120)
            self.v_unit = QComboBox()
            self.v_unit.addItems(["px", "%"])
            self.v_unit.setCurrentText("%")
            self.v_unit.setFixedWidth(64)
            self._relative_row("垂直相对位置", self.v_top, self.v_bottom, self.v_value, self.v_unit)
            self.bind_custom_position_updates()
        self._connect_dynamic_updates(self.position_dynamic)
        self.update_preview()

    def bind_custom_position_updates(self) -> None:
        """绑定自定义位置字段，保证输入框编辑和单选切换都能实时刷新预览。"""
        for button in (self.h_left, self.h_right, self.v_top, self.v_bottom):
            button.toggled.connect(self.schedule_preview_update)
            button.clicked.connect(self.schedule_preview_update)
        for spin in (self.h_value, self.v_value):
            spin.valueChanged.connect(self.schedule_preview_update)
            spin.editingFinished.connect(self.schedule_preview_update)
            if spin.lineEdit():
                spin.lineEdit().textEdited.connect(lambda _text, s=spin: self.update_spin_preview(s))
        for combo in (self.h_unit, self.v_unit):
            combo.currentIndexChanged.connect(self.schedule_preview_update)
            combo.currentTextChanged.connect(self.schedule_preview_update)

    def _add_extra_group(self) -> None:
        """添加压缩、输出路径、导出按钮和进度条表单组。"""
        group = self.make_group("额外设置")
        layout = QVBoxLayout(group)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        self.compress = QCheckBox("是否压缩")
        self.compress_size = QDoubleSpinBox()
        self.compress_size.setRange(0.1, 100)
        self.compress_size.setValue(2.0)
        self.compress_size.setSuffix(" MB")
        self.compress_size.setVisible(False)
        self.output_button = QPushButton("选择输出路径")
        self.output_label = QLabel("未选择")
        self.output_label.setWordWrap(True)
        self.output_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.export_button = QPushButton("开始生成水印照片")
        self.export_button.setObjectName("primaryExportButton")
        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_progress.setVisible(False)
        self.export_status = QLabel("")
        self.export_status.setWordWrap(True)
        self.export_status.setVisible(False)
        layout.addWidget(self.compress)
        layout.addWidget(self.compress_size)
        layout.addWidget(self.output_button)
        layout.addWidget(self.output_label)
        layout.addWidget(self.export_button)
        layout.addWidget(self.export_progress)
        layout.addWidget(self.export_status)
        self.dynamic_layout.addWidget(group)
        self.compress.toggled.connect(self.compress_size.setVisible)
        self.output_button.clicked.connect(self.pick_output_dir)
        self.export_button.clicked.connect(self.export_all)

    def _slider(self, low: int, high: int, value: int) -> QSlider:
        """创建基础水平滑动条。"""
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setValue(value)
        return slider

    def _labeled_slider(self, parent_layout: QVBoxLayout, title: str, low: int, high: int, value: int) -> QSlider:
        """创建带标题、数值输入框和滑动条的参数项。"""
        label = QLabel(title)
        slider = self._slider(low, high, value)
        spin = QSpinBox()
        spin.setRange(low, high)
        spin.setValue(value)
        spin.setFixedWidth(84)
        # 滑动条和输入框互相同步，方便精确输入。
        slider.valueChanged.connect(spin.setValue)
        spin.valueChanged.connect(slider.setValue)
        slider.valueChanged.connect(self.update_preview)
        spin.valueChanged.connect(self.update_preview)
        top = QHBoxLayout()
        top.addWidget(label)
        top.addStretch(1)
        top.addWidget(spin)
        parent_layout.addLayout(top)
        parent_layout.addWidget(slider)
        return slider

    def _relative_row(self, title, first, second, value, unit) -> None:
        """创建自定义位置中的一组相对位置输入行。"""
        self.position_dynamic_layout.addWidget(QLabel(title))
        radio_row = QHBoxLayout()
        radio_row.addWidget(first)
        radio_row.addWidget(second)
        radio_row.addStretch(1)
        radio_wrapper = QWidget()
        radio_wrapper.setLayout(radio_row)
        value_row = QHBoxLayout()
        value_row.addWidget(value, 1)
        value_row.addWidget(unit)
        value_wrapper = QWidget()
        value_wrapper.setLayout(value_row)
        self.position_dynamic_layout.addWidget(radio_wrapper)
        self.position_dynamic_layout.addWidget(value_wrapper)

    def _connect_dynamic_updates(self, parent: QWidget) -> None:
        """递归绑定动态表单里的控件变化，让预览实时更新。"""
        for widget in parent.findChildren((QRadioButton, QSpinBox, QDoubleSpinBox, QComboBox, QSlider)):
            if isinstance(widget, QRadioButton):
                widget.toggled.connect(self.update_preview)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox, QSlider)):
                widget.valueChanged.connect(self.update_preview)
                if isinstance(widget, (QSpinBox, QDoubleSpinBox)) and widget.lineEdit():
                    widget.lineEdit().textChanged.connect(lambda _text, spin=widget: self.update_spin_preview(spin))
            elif isinstance(widget, QComboBox):
                widget.currentTextChanged.connect(self.update_preview)

    def update_spin_preview(self, spin: QSpinBox) -> None:
        """输入框文本变化时先解析文本，再刷新预览。"""
        spin.interpretText()
        self.schedule_preview_update()

    def schedule_preview_update(self) -> None:
        """把预览刷新推迟到当前事件循环末尾，避免控件状态还没同步完成。"""
        QTimer.singleShot(0, self.update_preview)

    def _clear_layout(self, layout) -> None:
        """递归清理动态布局里的控件。"""
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def add_folders(self) -> None:
        """弹出文件夹选择框，并把新文件夹追加到当前列表。"""
        folder = QFileDialog.getExistingDirectory(
            self,
            "选择图片文件夹",
            "",
            QFileDialog.Option.DontUseNativeDialog,
        )
        if not folder:
            return
        path = Path(folder)
        if path not in self.folders:
            self.folders.append(path)
        self.refresh_images()

    def clear_folders(self) -> None:
        """清空已选择文件夹、图片列表和预览状态。"""
        # 增加 generation 可以让正在运行的旧扫描/缩略图结果自动失效。
        self.thumbnail_generation += 1
        self.folders.clear()
        self.images.clear()
        self.pending_images.clear()
        self.thumbnail_jobs.clear()
        self.image_list.clear()
        self.ignored_file_count = 0
        self.discovered_image_count = 0
        self.selected_item = None
        self.preview_source = None
        self.preview_rendered = None
        self.selected_thumbnail_row = -1
        self.update_left_stats()
        self.update_preview()

    def refresh_images(self) -> None:
        """重新扫描所有已选择文件夹。"""
        self.thumbnail_generation += 1
        generation = self.thumbnail_generation
        self.images.clear()
        self.image_list.clear()
        self.thumbnail_jobs.clear()
        self.pending_images.clear()
        self.ignored_file_count = 0
        self.discovered_image_count = 0
        self.preview_source = None
        self.preview_rendered = None
        self.selected_thumbnail_row = -1
        self.update_preview()
        self.stats_label.setText(f"正在扫描 {len(self.folders)} 个文件夹...")
        self.update_left_image_metrics()
        # 扫描放到后台线程，结果通过信号回到主线程。
        worker = ScanWorker(generation, self.folders)
        worker.signals.ready.connect(self.apply_scan_results)
        self.thumbnail_pool.start(worker)

    def apply_scan_results(self, generation: int, images: object, ignored: int) -> None:
        """接收扫描结果，并开始分批填充左侧图片列表。"""
        if generation != self.thumbnail_generation:
            return
        self.ignored_file_count = ignored
        self.discovered_image_count = len(images)
        self.pending_images = [ImageItem(Path(root), Path(path)) for root, path in images]
        self.update_left_stats()
        self.populate_image_batch(generation)

    def populate_image_batch(self, generation: int) -> None:
        """分批创建左侧列表项，避免一次性插入大量图片导致界面卡顿。"""
        if generation != self.thumbnail_generation:
            return
        for _ in range(80):
            if not self.pending_images:
                if self.images and self.image_list.currentRow() < 0:
                    self.image_list.setCurrentRow(0)
                self.submit_thumbnail_batch(generation)
                return
            item = self.pending_images.pop(0)
            self.images.append(item)
            # 先显示占位缩略图，真实缩略图稍后由后台任务替换。
            list_item = QListWidgetItem(QIcon(self.placeholder_thumbnail()), "", self.image_list)
            list_item.setToolTip(str(item.path))
            self.thumbnail_jobs.append((self.image_list.count() - 1, item.path))
            if len(self.images) == 1:
                self.image_list.setCurrentRow(0)
        self.update_left_stats()
        self.submit_thumbnail_batch(generation)
        # 让出事件循环，保证用户可以滚动和点击。
        QTimer.singleShot(1, lambda: self.populate_image_batch(generation))

    def update_left_stats(self) -> None:
        """刷新左侧底部的图片、文件夹和忽略文件统计。"""
        image_count = max(len(self.images), self.discovered_image_count)
        self.stats_label.setText(
            f"已选择 {image_count} 个图片，其中 {len(self.folders)} 个文件夹，"
            f"{self.ignored_file_count} 个文件被忽略"
        )

    def submit_thumbnail_batch(self, generation: int) -> None:
        """分批提交缩略图生成任务。"""
        if generation != self.thumbnail_generation:
            return
        icon_size = self.image_list.iconSize()
        for _ in range(18):
            if not self.thumbnail_jobs:
                return
            row, path = self.thumbnail_jobs.pop(0)
            worker = ThumbnailWorker(generation, row, path, icon_size.width(), icon_size.height())
            worker.signals.ready.connect(self.apply_thumbnail)
            self.thumbnail_pool.start(worker)
        QTimer.singleShot(1, lambda: self.submit_thumbnail_batch(generation))

    def apply_thumbnail(self, generation: int, row: int, width: int, height: int, data: bytes) -> None:
        """把后台生成的缩略图应用到对应列表项。"""
        if generation != self.thumbnail_generation:
            return
        item = self.image_list.item(row)
        if item is None:
            return
        item.setData(Qt.ItemDataRole.UserRole, (width, height, data))
        self.apply_item_thumbnail_icon(row)

    def pixmap_from_thumbnail_data(self, width: int, height: int, data: bytes, selected: bool) -> QPixmap:
        """把后台返回的缩略图字节转换成列表可显示的图标。"""
        image = Image.frombytes("RGBA", (width, height), data)
        if selected:
            image = decorate_thumbnail(image, selected=True)
        qimage = QImage(image.tobytes("raw", "RGBA"), width, height, width * 4, QImage.Format.Format_RGBA8888)
        return QPixmap.fromImage(qimage.copy())

    def apply_item_thumbnail_icon(self, row: int) -> None:
        """根据选中状态刷新某一行的缩略图图标。"""
        item = self.image_list.item(row)
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        selected = row == self.selected_thumbnail_row
        if data:
            width, height, raw = data
            item.setIcon(QIcon(self.pixmap_from_thumbnail_data(width, height, raw, selected)))
        else:
            item.setIcon(QIcon(self.placeholder_thumbnail(selected=selected)))

    def placeholder_thumbnail(self, selected: bool = False) -> QPixmap:
        """生成左侧列表加载缩略图前使用的占位图。"""
        size = self.image_list.iconSize()
        image = Image.new("RGBA", (max(1, size.width()), max(1, size.height())), (238, 242, 246, 255))
        return pil_to_pixmap(decorate_thumbnail(image, selected=selected))

    def select_image(self, row: int) -> None:
        """选择左侧图片后加载原图并刷新中间预览。"""
        if row < 0 or row >= len(self.images):
            return
        previous = self.selected_thumbnail_row
        self.selected_thumbnail_row = row
        if previous != row:
            self.apply_item_thumbnail_icon(previous)
        self.apply_item_thumbnail_icon(row)
        self.selected_item = self.images[row]
        try:
            self.preview_source = Image.open(self.selected_item.path).convert("RGBA")
        except Exception as exc:
            QMessageBox.critical(self, "图片读取失败", str(exc))
            return
        self.update_preview()

    def pick_color(self) -> None:
        """选择文字水印颜色。"""
        color = QColorDialog.getColor(QColor(self.font_color), self, "选择字体颜色")
        if color.isValid():
            self.font_color = color.name().upper()
            self.color_button.setText(f"颜色 {self.font_color}")
            self.update_preview()

    def pick_glow_color(self) -> None:
        """选择外发光颜色。"""
        color = QColorDialog.getColor(QColor(self.glow_color), self, "选择发光颜色")
        if color.isValid():
            self.glow_color = color.name().upper()
            self.glow_color_button.setText(f"发光颜色 {self.glow_color}")
            self.update_preview()

    def pick_watermark_image(self) -> None:
        """选择图片水印文件。"""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择水印图片",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if path:
            self.watermark_image_path = path
            self.watermark_image_label.setText(path)
            self.update_preview()

    def pick_output_dir(self) -> None:
        """选择批量导出的目标目录。"""
        path = QFileDialog.getExistingDirectory(
            self,
            "选择输出路径",
            "",
            QFileDialog.Option.DontUseNativeDialog,
        )
        if path:
            self.output_dir = path
            self.output_label.setText(path)

    def settings(self) -> Dict:
        """把右侧表单当前值整理成水印渲染需要的配置字典。"""
        text_widgets = hasattr(self, "text_input") and self.text_mode.isChecked()
        image_widgets = hasattr(self, "watermark_image_path") and self.image_mode.isChecked()
        custom = hasattr(self, "custom_pos") and self.custom_pos.isChecked()
        position_mode = "custom" if custom else "tile"
        if position_mode == "tile":
            try:
                sparsity = self.sparsity.value()
            except RuntimeError:
                # 动态表单切换时旧控件可能刚被销毁，使用默认值保证预览不中断。
                sparsity = 55
        else:
            sparsity = 55
        return {
            "mode": "text" if self.text_mode.isChecked() else "image",
            "text": self.text_input.text() if text_widgets else "watermark",
            "font_family": self.font_combo.currentText() if text_widgets else "苹方",
            "font_size": int(self.font_size.currentText()) if text_widgets else 48,
            "font_color": getattr(self, "font_color", "#FFFFFF"),
            "watermark_image": self.watermark_image_path if image_widgets else "",
            "image_scale": self.image_scale.value() if image_widgets else 35,
            "angle": self.angle.value() if hasattr(self, "angle") else 0,
            "opacity": self.opacity.value() if hasattr(self, "opacity") else 0,
            "glow_enabled": self.glow_enabled.isChecked() if hasattr(self, "glow_enabled") else False,
            "glow_color": getattr(self, "glow_color", "#FFFFFF"),
            "position_mode": position_mode,
            "sparsity": sparsity,
            "horizontal_anchor": "left" if custom and self.h_left.isChecked() else "right",
            "vertical_anchor": "top" if custom and self.v_top.isChecked() else "bottom",
            "horizontal_value": self.h_value.value() if custom else 40,
            "vertical_value": self.v_value.value() if custom else 40,
            "horizontal_unit": self.h_unit.currentText() if custom else "px",
            "vertical_unit": self.v_unit.currentText() if custom else "px",
        }

    def update_preview(self) -> None:
        """根据当前图片和表单配置重新渲染中间预览。"""
        if self.preview_source is None:
            self.preview.set_preview(None, False)
            return
        try:
            self.preview_rendered = render_watermarked(self.preview_source, self.settings())
        except Exception:
            # 预览阶段不弹出频繁错误，避免用户输入过程被打断。
            return
        self.preview.set_preview(self.preview_rendered, self.settings()["position_mode"] == "custom")

    def resizeEvent(self, event) -> None:
        """窗口大小变化时重新计算左右固定栏宽度和预览缩放。"""
        super().resizeEvent(event)
        if hasattr(self, "left_panel"):
            self.apply_column_widths()
        self.update_preview()

    def apply_dragged_position(self, x: float, y: float) -> None:
        """接收预览区拖动坐标，并回写到自定义位置表单。"""
        if not hasattr(self, "custom_pos") or not self.custom_pos.isChecked():
            return
        # 拖动行为以图片左上角为基准，因此同步切换成“居左/居上 + px”。
        self.h_left.setChecked(True)
        self.v_top.setChecked(True)
        self.h_unit.setCurrentText("px")
        self.v_unit.setCurrentText("px")
        self.h_value.setValue(round(x, 1))
        self.v_value.setValue(round(y, 1))

    def export_all(self) -> None:
        """校验导出条件，并启动后台批量导出任务。"""
        if not self.folders:
            QMessageBox.warning(self, "缺少文件夹", "请先添加需要处理的文件夹。")
            return
        if not self.output_dir:
            QMessageBox.warning(self, "缺少输出路径", "请选择导出的路径。")
            return
        settings = self.settings()
        max_mb = self.compress_size.value() if self.compress.isChecked() else None
        # 导出期间禁用按钮并显示进度，避免重复启动多个导出任务。
        self.export_button.setEnabled(False)
        self.export_button.setText("正在生成...")
        self.export_progress.setVisible(True)
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_status.setVisible(True)
        self.export_status.setText("准备导出...")

        worker = ExportWorker(self.folders, Path(self.output_dir), settings, max_mb)
        worker.signals.progress.connect(self.update_export_progress)
        worker.signals.finished.connect(self.finish_export)
        worker.signals.failed.connect(self.fail_export)
        self.thumbnail_pool.start(worker)

    def update_export_progress(self, current: int, total: int, name: str) -> None:
        """根据后台任务进度更新进度条和状态文案。"""
        if total <= 0:
            self.export_progress.setValue(0)
            self.export_status.setText(name)
            return
        percent = int(current * 100 / total)
        self.export_progress.setValue(percent)
        self.export_status.setText(f"正在处理 {current}/{total}：{name}")

    def finish_export(self, output_dir: str) -> None:
        """导出成功后恢复按钮并提示输出目录。"""
        self.export_button.setEnabled(True)
        self.export_button.setText("开始生成水印照片")
        self.export_progress.setValue(100)
        self.export_status.setText("导出完成")
        QMessageBox.information(self, "导出完成", f"已导出到：\n{output_dir}")

    def fail_export(self, message: str) -> None:
        """导出失败后恢复按钮并显示错误信息。"""
        self.export_button.setEnabled(True)
        self.export_button.setText("开始生成水印照片")
        self.export_status.setVisible(True)
        self.export_status.setText("导出失败")
        QMessageBox.critical(self, "导出失败", message)
