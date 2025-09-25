# src/photo_watermark/gui.py
import sys
import os
from typing import List, Tuple
from PySide6.QtWidgets import (
    QApplication, QWidget, QMainWindow, QFileDialog, QListWidget, QListWidgetItem,
    QLabel, QVBoxLayout, QHBoxLayout, QPushButton, QLineEdit, QSpinBox,
    QComboBox, QSlider, QColorDialog, QMessageBox, QFrame, QRadioButton, QButtonGroup, QInputDialog
)
from PySide6.QtGui import QPixmap, QIcon, QColor, QAction
from PySide6.QtCore import Qt, QSize, QPoint
from PIL.ImageQt import ImageQt
from PIL import Image
from . import core

THUMB_SIZE = 96

class ThumbnailItem(QListWidgetItem):
    def __init__(self, path: str, icon: QIcon = None, size=THUMB_SIZE):
        super().__init__(os.path.basename(path))
        self.path = path
        self.setSizeHint(QSize(size+20, size+24))
        if icon: self.setIcon(icon)
        self.setToolTip(path)

class PreviewLabel(QLabel):
    """
    QLabel 的子类：用于显示预览并支持鼠标拖拽改变水印位置。
    它保存当前 displayed image size -> 用于把鼠标坐标映射到相对 coords（0..1）。
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.dragging = False
        self.watermark_center_rel = (0.9, 0.9)  # default relative center
        self.on_move_callback = None  # callback to notify parent of pos change
        self.displayed_pixmap_size = None  # QSize of the displayed pixmap (after scaling)
        self.display_offset = (0,0)  # top-left offset within label where pixmap is drawn

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            # start dragging
            self.dragging = True
            self._update_pos_from_event(event)

    def mouseMoveEvent(self, event):
        if self.dragging:
            self._update_pos_from_event(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self._update_pos_from_event(event)

    def _update_pos_from_event(self, event):
        # Convert mouse pos in label to relative coords (0..1) on image
        if self.pixmap() is None:
            return
        lbl_w = self.width(); lbl_h = self.height()
        pm = self.pixmap()
        pm_w = pm.width(); pm_h = pm.height()
        # compute offsets (pixmap centered or scaled to fit)
        # Qt by default draws pixmap at top-left of label; but we preserve aspect ratio when creating pixmap
        # Here assume pixmap already sized to preview area and positioned at center with possible offsets
        # We'll compute offset so that mapping is correct.
        # For simplicity, we'll assume pixmap scaled to fit preserving aspect and centered within label.
        # Compute scale and offsets:
        scale = min(lbl_w / pm_w, lbl_h / pm_h) if pm_w and pm_h else 1.0
        draw_w = pm_w * scale; draw_h = pm_h * scale
        offset_x = int((lbl_w - draw_w)/2)
        offset_y = int((lbl_h - draw_h)/2)
        self.displayed_pixmap_size = (draw_w, draw_h)
        self.display_offset = (offset_x, offset_y)
        mx = event.position().x(); my = event.position().y()
        # map to image coordinates
        ix = (mx - offset_x) / draw_w
        iy = (my - offset_y) / draw_h
        # clamp 0..1
        rx = max(0.0, min(1.0, ix))
        ry = max(0.0, min(1.0, iy))
        self.watermark_center_rel = (rx, ry)
        if callable(self.on_move_callback):
            self.on_move_callback(self.watermark_center_rel)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Photo Watermark - GUI (with drag & templates)")
        self.resize(1200, 760)
        self.images: List[str] = []
        self.current_image: str = None
        self.preview_image = None  # PIL full-size image for current selection

        # watermark settings (state)
        self.wm_text = ""
        self.wm_font_size = 36
        self.wm_color = "#FFFFFF"
        self.wm_opacity = 1.0
        self.wm_position = "bottom-right"  # or 'manual'
        self.wm_rel_pos = (0.9, 0.9)  # relative center (rx, ry)
        self.wm_stroke_width = 2

        main = QWidget(); self.setCentralWidget(main)
        hbox = QHBoxLayout(main)

        # Left: import + thumbnails
        left_v = QVBoxLayout()
        top_row = QHBoxLayout()
        btn_import = QPushButton("导入图片/文件夹"); btn_import.clicked.connect(self.import_files)
        top_row.addWidget(btn_import)
        self.count_label = QLabel("已导入: 0"); top_row.addWidget(self.count_label)
        top_row.addStretch()
        left_v.addLayout(top_row)

        self.list_widget = QListWidget(); self.list_widget.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self.list_widget.itemClicked.connect(self.on_thumb_clicked)
        left_v.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        btn_delete = QPushButton("删除选中"); btn_delete.clicked.connect(self.delete_selected)
        btn_clear = QPushButton("清空列表"); btn_clear.clicked.connect(self.clear_list)
        btn_row.addWidget(btn_delete); btn_row.addWidget(btn_clear)
        left_v.addLayout(btn_row)
        hbox.addLayout(left_v, 1)

        # Middle: preview + export
        mid_v = QVBoxLayout()
        self.preview_label = PreviewLabel()
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setMinimumSize(560, 420)
        self.preview_label.setFrameStyle(QFrame.Box | QFrame.Plain)
        self.preview_label.on_move_callback = self.on_preview_dragged
        mid_v.addWidget(self.preview_label)
        btn_export = QPushButton("导出（导出到新文件夹）"); btn_export.clicked.connect(self.on_export)
        mid_v.addWidget(btn_export)
        hbox.addLayout(mid_v, 3)

        # Right: controls (watermark + naming + templates)
        right_v = QVBoxLayout()
        # watermark text & properties
        right_v.addWidget(QLabel("文本水印:"))
        self.text_input = QLineEdit(""); self.text_input.textChanged.connect(self.on_text_changed)
        right_v.addWidget(self.text_input)

        right_v.addWidget(QLabel("字体大小:"))
        self.font_size = QSpinBox(); self.font_size.setRange(8, 300); self.font_size.setValue(self.wm_font_size)
        self.font_size.valueChanged.connect(self.on_font_changed); right_v.addWidget(self.font_size)

        right_v.addWidget(QLabel("颜色:"))
        self.color_btn = QPushButton("选择颜色"); self.color_btn.clicked.connect(self.choose_color)
        self.color_btn.setStyleSheet(f"background:{self.wm_color}")
        right_v.addWidget(self.color_btn)

        right_v.addWidget(QLabel("位置预设:"))
        self.position_combo = QComboBox()
        self.position_combo.addItems(['top-left','top-right','center','bottom-left','bottom-right','manual (drag)'])
        self.position_combo.setCurrentText('bottom-right')
        self.position_combo.currentIndexChanged.connect(self.on_position_changed)
        right_v.addWidget(self.position_combo)

        right_v.addWidget(QLabel("透明度:"))
        self.opacity_slider = QSlider(Qt.Horizontal); self.opacity_slider.setRange(0,100); self.opacity_slider.setValue(100)
        self.opacity_slider.valueChanged.connect(self.on_opacity_changed); right_v.addWidget(self.opacity_slider)

        right_v.addWidget(QLabel("描边宽度:"))
        self.stroke_spin = QSpinBox(); self.stroke_spin.setRange(0,10); self.stroke_spin.setValue(self.wm_stroke_width)
        self.stroke_spin.valueChanged.connect(self.on_stroke_changed); right_v.addWidget(self.stroke_spin)

        right_v.addWidget(QLabel("------ 命名规则（导出） ------"))
        # naming rule radio
        self.naming_group = QButtonGroup(self)
        rb_keep = QRadioButton("保留原文件名"); rb_prefix = QRadioButton("添加前缀"); rb_suffix = QRadioButton("添加后缀")
        rb_prefix_suffix = QRadioButton("前缀+后缀")
        rb_keep.setChecked(True)
        self.naming_group.addButton(rb_keep, 0); self.naming_group.addButton(rb_prefix, 1)
        self.naming_group.addButton(rb_suffix, 2); self.naming_group.addButton(rb_prefix_suffix, 3)
        right_v.addWidget(rb_keep); right_v.addWidget(rb_prefix); right_v.addWidget(rb_suffix); right_v.addWidget(rb_prefix_suffix)
        # prefix/suffix inputs
        self.prefix_input = QLineEdit(""); self.prefix_input.setPlaceholderText("前缀 (例: wm_)")
        self.suffix_input = QLineEdit("_watermarked"); self.suffix_input.setPlaceholderText("后缀 (例: _watermarked)")
        right_v.addWidget(self.prefix_input); right_v.addWidget(self.suffix_input)

        right_v.addWidget(QLabel("------ 模板管理 ------"))
        self.template_combo = QComboBox()
        right_v.addWidget(self.template_combo)
        tbtn_row = QHBoxLayout()
        self.save_template_btn = QPushButton("保存为模板"); self.save_template_btn.clicked.connect(self.on_save_template)
        self.load_template_btn = QPushButton("加载模板"); self.load_template_btn.clicked.connect(self.on_load_template)
        self.delete_template_btn = QPushButton("删除模板"); self.delete_template_btn.clicked.connect(self.on_delete_template)
        tbtn_row.addWidget(self.save_template_btn); tbtn_row.addWidget(self.load_template_btn); tbtn_row.addWidget(self.delete_template_btn)
        right_v.addLayout(tbtn_row)

        right_v.addStretch()
        hbox.addLayout(right_v, 1)

        # menu
        file_menu = self.menuBar().addMenu("文件")
        imp_act = QAction("导入图片/文件夹", self); imp_act.triggered.connect(self.import_files)
        file_menu.addAction(imp_act)

        # drag and drop
        self.setAcceptDrops(True)

        # load templates & last
        self._load_templates_into_ui()
        self._load_last_settings()

    # ---------- import / list ----------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls(): event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls(); paths = [u.toLocalFile() for u in urls]; self.add_paths(paths)

    def import_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "选择图片文件", os.getcwd(), "Images (*.png *.jpg *.jpeg *.bmp *.tiff *.gif)")
        if files: self.add_paths(files); return
        folder = QFileDialog.getExistingDirectory(self, "选择图片文件夹", os.getcwd())
        if folder: self.add_paths([folder])

    def add_paths(self, paths: List[str]):
        new = []
        for p in paths:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                for f in os.listdir(p):
                    fp = os.path.join(p, f)
                    if os.path.isfile(fp) and os.path.splitext(fp)[1].lower() in core.IMG_EXTS:
                        new.append(fp)
            elif os.path.isfile(p) and os.path.splitext(p)[1].lower() in core.IMG_EXTS:
                new.append(p)
        added = 0
        for p in new:
            if p not in self.images:
                try:
                    thumb = core.generate_thumbnail(p, size=THUMB_SIZE, preserve_alpha=True)
                    qim = ImageQt(thumb.convert('RGBA')); pix = QPixmap.fromImage(qim); icon = QIcon(pix)
                except Exception:
                    icon = QIcon()
                item = ThumbnailItem(p, icon=icon, size=THUMB_SIZE)
                self.images.append(p); self.list_widget.addItem(item); added += 1
        if added > 0:
            self.update_count_label()
            if not self.current_image:
                row = self.list_widget.count() - added
                if row >= 0:
                    self.list_widget.setCurrentRow(row); self.on_thumb_clicked(self.list_widget.item(row))

    def on_thumb_clicked(self, item):
        if isinstance(item, ThumbnailItem):
            self.current_image = item.path
            # try fill date if empty
            if not self.text_input.text():
                date = core.get_date_from_exif(self.current_image)
                if date: self.text_input.setText(date)
            # reset preview wm_rel_pos when new image selected? keep current
            self.render_preview()

    def delete_selected(self):
        items = self.list_widget.selectedItems()
        if not items: QMessageBox.information(self, "提示", "未选中任何项"); return
        for it in items:
            if isinstance(it, ThumbnailItem):
                path = it.path
                if path in self.images: self.images.remove(path)
                row = self.list_widget.row(it); self.list_widget.takeItem(row)
                if path == self.current_image: self.current_image = None; self.preview_label.clear()
        self.update_count_label()

    def clear_list(self):
        if not self.images: return
        ok = QMessageBox.question(self, "确认", "清空导入列表？", QMessageBox.Yes | QMessageBox.No)
        if ok != QMessageBox.Yes: return
        self.images.clear(); self.list_widget.clear(); self.current_image = None; self.preview_label.clear(); self.update_count_label()

    def update_count_label(self): self.count_label.setText(f"已导入: {len(self.images)}")

    # ---------- watermark controls ----------
    def on_text_changed(self, txt): self.wm_text = txt; self.render_preview()
    def on_font_changed(self, val): self.wm_font_size = int(val); self.render_preview()
    def choose_color(self):
        c = QColorDialog.getColor(QColor(self.wm_color));
        if c.isValid(): self.wm_color = c.name(); self.color_btn.setStyleSheet(f"background:{self.wm_color}"); self.render_preview()
    def on_position_changed(self, idx):
        txt = self.position_combo.currentText()
        if txt.startswith('manual'):
            self.wm_position = 'manual'
        else:
            self.wm_position = txt
        self.render_preview()
    def on_opacity_changed(self, v): self.wm_opacity = v/100.0; self.render_preview()
    def on_stroke_changed(self, v): self.wm_stroke_width = int(v); self.render_preview()

    # callback when PreviewLabel drag reports new rel center
    def on_preview_dragged(self, rel: Tuple[float,float]):
        # set position to manual and update preview
        self.wm_rel_pos = (float(rel[0]), float(rel[1]))
        # switch combobox to manual if not already
        if self.position_combo.currentText() != 'manual (drag)':
            self.position_combo.setCurrentText('manual (drag)')
        self.render_preview()

    # ---------- preview/render ----------
    def render_preview(self):
        if not self.current_image: return
        try:
            base = Image.open(self.current_image).convert('RGBA')
            # choose position param for core: either named or relative tuple
            pos_param = self.wm_position
            if self.wm_position == 'manual':
                pos_param = (self.wm_rel_pos[0], self.wm_rel_pos[1])
            rendered = core.render_text_on_image_pil(
                base,
                self.wm_text or core.get_date_from_exif(self.current_image) or "",
                font_path=None,
                font_size=self.wm_font_size,
                color=self.wm_color,
                opacity=self.wm_opacity,
                position=pos_param,
                stroke_width=self.wm_stroke_width
            )
            # display scaled preview
            preview = rendered.copy()
            preview.thumbnail((800, 600), core.RESAMPLE)
            qim = ImageQt(preview.convert('RGBA')); pix = QPixmap.fromImage(qim)
            # set pixmap to preview_label (it will be centered by QLabel)
            self.preview_label.setPixmap(pix)
            # store full rendered image for possible export preview (not used directly for export)
            self.preview_image = rendered
            # ensure PreviewLabel knows current watermark relative center (for drag start)
            # compute relative center from pos if using named positions:
            if self.wm_position == 'manual':
                self.preview_label.watermark_center_rel = self.wm_rel_pos
            else:
                # approximate center based on chosen named position
                # compute overlay text bbox using PIL
                dummy = Image.new('RGBA', (1,1), (0,0,0,0))
                from PIL import ImageDraw, ImageFont
                draw = ImageDraw.Draw(dummy)
                try:
                    font = core._choose_font(None, self.wm_font_size)
                    bbox = draw.textbbox((0,0), self.wm_text or "", font=font)
                    tw = bbox[2]-bbox[0]; th = bbox[3]-bbox[1]
                except Exception:
                    tw, th = draw.textsize(self.wm_text or "", font=ImageFont.load_default())
                # compute pixel top-left using core._compute_position then convert to center rel
                top_left = core._compute_position(self.wm_position, rendered.size, (tw, th))
                cx = (top_left[0] + tw/2) / rendered.size[0]
                cy = (top_left[1] + th/2) / rendered.size[1]
                self.preview_label.watermark_center_rel = (cx, cy)
        except Exception as e:
            QMessageBox.warning(self, "渲染错误", str(e))

    def update_preview(self): self.render_preview()

    # ---------- export ----------
    def on_export(self):
        if not self.images:
            QMessageBox.information(self, "提示", "请先导入图片"); return
        out_dir = QFileDialog.getExistingDirectory(self, "选择输出文件夹（不会导出到原图所在文件夹）", os.getcwd())
        if not out_dir: return
        for p in self.images:
            if os.path.abspath(os.path.dirname(p)) == os.path.abspath(out_dir):
                QMessageBox.warning(self, "错误", "禁止导出到原文件夹，请选择其它目录以防覆盖"); return
        # build naming rule from radio + prefix/suffix
        mode = self.naming_group.checkedId()  # 0 keep,1 prefix,2 suffix,3 both
        if mode == 0:
            naming_rule = {'keep_name': True, 'prefix': '', 'suffix': ''}
        elif mode == 1:
            naming_rule = {'keep_name': False, 'prefix': self.prefix_input.text() or '', 'suffix': ''}
        elif mode == 2:
            naming_rule = {'keep_name': False, 'prefix': '', 'suffix': self.suffix_input.text() or ''}
        else:
            naming_rule = {'keep_name': False, 'prefix': self.prefix_input.text() or '', 'suffix': self.suffix_input.text() or ''}
        # options passed to core
        pos_param = self.wm_position
        if self.wm_position == 'manual':
            pos_param = (self.wm_rel_pos[0], self.wm_rel_pos[1])
        options = {
            'font_path': None,
            'font_size': self.wm_font_size,
            'color': self.wm_color,
            'opacity': self.wm_opacity,
            'position': pos_param,
            'stroke_width': self.wm_stroke_width,
            'quality': 95,
        }
        saved = core.process_batch(self.images, out_dir, naming_rule, mode='text', text=self.wm_text, options=options)
        QMessageBox.information(self, "完成", f"已导出 {len(saved)} 张图片到:\n{out_dir}")

    # ---------- templates ----------
    def _load_templates_into_ui(self):
        """
        加载 templates.json 并把模板名放入下拉框。
        如果 templates.json 中含 last_used，会把该项设为当前选择（但不自动加载内容，实际加载由 _load_last_settings 处理）。
        """
        # Clear and reload template list
        self.template_combo.clear()
        try:
            # core._load_templates_file 返回 dict 包含 "templates" 与 "last_used"
            data = core._load_templates_file()
        except Exception:
            data = {"templates": {}, "last_used": None}
        names = list(data.get("templates", {}).keys())
        # first item blank (no template)
        self.template_combo.addItem("")
        for n in names:
            self.template_combo.addItem(n)
        # set current to last_used if present
        last_used = data.get("last_used")
        if last_used and last_used in names:
            self.template_combo.setCurrentText(last_used)

    def on_save_template(self):
        name, ok = QFileDialog.getSaveFileName(self, "输入模板名并保存（会存入内部管理，不是文件）", os.path.expanduser("~"), "Text (*.txt)")
        # we use QFileDialog to get a name; user can type name (we'll extract basename)
        if not name:
            # fallback to asking minimal input
            text, ok2 = QInputDialog.getText(self, "模板名", "请输入模板名:")
            if not ok2 or not text: return
            tmpl_name = text.strip()
        else:
            tmpl_name = os.path.splitext(os.path.basename(name))[0]
        # build settings dict
        settings = {
            'text': self.wm_text,
            'font_size': self.wm_font_size,
            'color': self.wm_color,
            'opacity': self.wm_opacity,
            'position': self.wm_position,
            'rel_pos': self.wm_rel_pos,
            'stroke_width': self.wm_stroke_width,
            'naming_rule': {
                'prefix': self.prefix_input.text(),
                'suffix': self.suffix_input.text(),
                'mode': self.naming_group.checkedId()
            }
        }
        core.save_template(tmpl_name, settings)
        QMessageBox.information(self, "保存模板", f"模板 {tmpl_name} 已保存")
        self._load_templates_into_ui()
        self.template_combo.setCurrentText(tmpl_name)

    def on_load_template(self):
        sel = self.template_combo.currentText()
        if not sel:
            QMessageBox.information(self, "提示", "请选择模板后再加载"); return
        data = core.load_template(sel)
        if not data:
            QMessageBox.warning(self, "错误", "未找到模板数据"); return
        # apply settings
        self.wm_text = data.get('text',''); self.text_input.setText(self.wm_text)
        self.wm_font_size = data.get('font_size',36); self.font_size.setValue(self.wm_font_size)
        self.wm_color = data.get('color','#FFFFFF'); self.color_btn.setStyleSheet(f"background:{self.wm_color}")
        self.wm_opacity = float(data.get('opacity',1.0)); self.opacity_slider.setValue(int(self.wm_opacity*100))
        self.wm_position = data.get('position','bottom-right')
        if self.wm_position == 'manual':
            self.wm_rel_pos = tuple(data.get('rel_pos', (0.9,0.9)))
            self.position_combo.setCurrentText('manual (drag)')
        else:
            self.position_combo.setCurrentText(self.wm_position)
        self.wm_stroke_width = int(data.get('stroke_width',2)); self.stroke_spin.setValue(self.wm_stroke_width)
        nr = data.get('naming_rule', {})
        mode = nr.get('mode', 0)
        # set radio
        btn = self.naming_group.button(mode)
        if btn: btn.setChecked(True)
        self.prefix_input.setText(nr.get('prefix','') or '')
        self.suffix_input.setText(nr.get('suffix','') or '')
        self.render_preview()

    def on_delete_template(self):
        sel = self.template_combo.currentText()
        if not sel:
            QMessageBox.information(self, "提示", "请选择模板后再删除"); return
        ok = QMessageBox.question(self, "确认", f"删除模板 {sel} 吗？", QMessageBox.Yes | QMessageBox.No)
        if ok != QMessageBox.Yes: return
        core.delete_template(sel)
        QMessageBox.information(self, "删除", f"模板 {sel} 已删除")
        self._load_templates_into_ui()

    # ---------- last settings (load/save) ----------
    def _load_last_settings(self):
        """
        启动时优先加载 last.json（上次退出时保存的设置）。
        若 last.json 不存在或为空，则尝试加载 templates.json 中的 last_used 模板。
        最终把设置写入 UI 控件并触发 render_preview().
        """
        # 先读取 last.json
        last = core.load_last_settings()
        applied = False
        if last:
            try:
                self.wm_text = last.get('text', '');
                self.text_input.setText(self.wm_text)
                self.wm_font_size = last.get('font_size', 36);
                self.font_size.setValue(self.wm_font_size)
                self.wm_color = last.get('color', '#FFFFFF');
                self.color_btn.setStyleSheet(f"background:{self.wm_color}")
                self.wm_opacity = float(last.get('opacity', 1.0));
                self.opacity_slider.setValue(int(self.wm_opacity * 100))
                self.wm_position = last.get('position', 'bottom-right')
                if self.wm_position == 'manual':
                    self.wm_rel_pos = tuple(last.get('rel_pos', (0.9, 0.9)))
                    self.position_combo.setCurrentText('manual (drag)')
                else:
                    # ensure combobox text exists
                    if self.position_combo.findText(self.wm_position) != -1:
                        self.position_combo.setCurrentText(self.wm_position)
                    else:
                        self.position_combo.setCurrentIndex(0)
                self.wm_stroke_width = int(last.get('stroke_width', 2));
                self.stroke_spin.setValue(self.wm_stroke_width)
                nr = last.get('naming_rule', {})
                mode = nr.get('mode', 0);
                btn = self.naming_group.button(mode)
                if btn: btn.setChecked(True)
                self.prefix_input.setText(nr.get('prefix', '') or '');
                self.suffix_input.setText(nr.get('suffix', '') or '')
                applied = True
            except Exception:
                applied = False

        # 如果没有 last.json，尝试用 templates.json 中的 last_used
        if not applied:
            try:
                tdata = core._load_templates_file()
                last_used = tdata.get("last_used")
                if last_used:
                    tmpl = tdata.get("templates", {}).get(last_used)
                    if tmpl:
                        # apply template fields (similar to on_load_template)
                        self.wm_text = tmpl.get('text', '');
                        self.text_input.setText(self.wm_text)
                        self.wm_font_size = tmpl.get('font_size', 36);
                        self.font_size.setValue(self.wm_font_size)
                        self.wm_color = tmpl.get('color', '#FFFFFF');
                        self.color_btn.setStyleSheet(f"background:{self.wm_color}")
                        self.wm_opacity = float(tmpl.get('opacity', 1.0));
                        self.opacity_slider.setValue(int(self.wm_opacity * 100))
                        self.wm_position = tmpl.get('position', 'bottom-right')
                        if self.wm_position == 'manual':
                            self.wm_rel_pos = tuple(tmpl.get('rel_pos', (0.9, 0.9)))
                            self.position_combo.setCurrentText('manual (drag)')
                        else:
                            if self.position_combo.findText(self.wm_position) != -1:
                                self.position_combo.setCurrentText(self.wm_position)
                        self.wm_stroke_width = int(tmpl.get('stroke_width', 2));
                        self.stroke_spin.setValue(self.wm_stroke_width)
                        nr = tmpl.get('naming_rule', {})
                        mode = nr.get('mode', 0);
                        btn = self.naming_group.button(mode)
                        if btn: btn.setChecked(True)
                        self.prefix_input.setText(nr.get('prefix', '') or '');
                        self.suffix_input.setText(nr.get('suffix', '') or '')
                        applied = True
            except Exception:
                applied = False

        # 最后触发一次渲染（如果已应用设置）
        if applied:
            # ensure UI reflects state then render
            self.render_preview()

    def closeEvent(self, event):
        # save last settings
        try:
            settings = {
                'text': self.wm_text,
                'font_size': self.wm_font_size,
                'color': self.wm_color,
                'opacity': self.wm_opacity,
                'position': self.wm_position,
                'rel_pos': self.wm_rel_pos,
                'stroke_width': self.wm_stroke_width,
                'naming_rule': {
                    'mode': self.naming_group.checkedId(),
                    'prefix': self.prefix_input.text(),
                    'suffix': self.suffix_input.text()
                }
            }
            core.save_last_settings(settings)
        except Exception:
            pass
        super().closeEvent(event)

def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())

if __name__ == '__main__':
    main()
