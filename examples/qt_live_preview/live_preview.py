from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import logging
import os
import sys
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtCore import QFileSystemWatcher, QObject, QPoint, QRect, QSize, QThread, QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStatusBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from iconfonter.codegen import generate_cmake_fragment, generate_cpp_header, generate_html_preview, generate_qt_resource
from iconfonter.config import FontConfig, IconData, IconOverride
from iconfonter.font_compiler import compile_ttf, save_ttf
from iconfonter.icon_config import load_icon_config
from iconfonter.pipeline import _apply_icon_config_defaults, _collect_svg_files, _resolve_glyph_name, load_or_create_codepoint_map, sanitize_glyph_name, validate_icon_overrides
from iconfonter.svg_normalize import analyze_svg_features, extract_paths, normalize_svg, should_use_compat_backend
from iconfonter.ufo_builder import build_ufo


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class BuildSnapshot:
    family_name: str
    font_path: Path
    header_path: Path
    mapping: dict[str, int]
    cache_hits: int
    total_icons: int
    duration_ms: int
    parallel_workers: int


@dataclass(frozen=True, slots=True)
class CachedIconBuild:
    source_name: str
    mtime_ns: int
    size: int
    compat_signature: tuple[str, str, int]
    paths: tuple[str, ...]
    viewbox: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class BuildResult:
    snapshot: BuildSnapshot
    cache: dict[str, CachedIconBuild]


@dataclass(frozen=True, slots=True)
class PendingIconBuild:
    svg_file: Path
    source_name: str
    glyph_name: str
    codepoint: int
    mtime_ns: int
    size: int


@dataclass(frozen=True, slots=True)
class ProcessedIconBuild:
    paths: tuple[str, ...]
    viewbox: tuple[float, float, float, float]
    used_compat: bool


@dataclass(frozen=True, slots=True)
class PreviewPalette:
    background: QColor
    accent: QColor


class BuildWorker(QObject):
    finished = Signal(object, object)

    def __init__(self, config: FontConfig, icon_cache: dict[str, CachedIconBuild]) -> None:
        super().__init__()
        self._config = config
        self._icon_cache = icon_cache

    @Slot()
    def build(self) -> None:
        try:
            result = build_snapshot(self._config, self._icon_cache)
        except Exception:
            self.finished.emit(None, traceback.format_exc())
            return

        self.finished.emit(result, None)


def build_snapshot(config: FontConfig, previous_cache: dict[str, CachedIconBuild] | None = None) -> BuildResult:
    started_at = time.perf_counter()
    previous_cache = previous_cache or {}
    svg_files = _collect_svg_files(config.svg_dir)
    if not svg_files:
        raise FileNotFoundError(f"No SVG files found in {config.svg_dir}")

    source_names = {svg_file: _svg_source_name(config.svg_dir, svg_file) for svg_file in svg_files}
    icon_config = load_icon_config(config.config_file)
    resolved_config = _apply_icon_config_defaults(config, icon_config)
    resolved_config.output_dir.mkdir(parents=True, exist_ok=True)

    validate_icon_overrides(source_names.values(), icon_config.icons)
    assignments = load_or_create_codepoint_map(list(source_names.values()), resolved_config, icon_config.icons)

    compat_signature = _compat_signature(resolved_config)
    cache_hits = 0
    next_cache: dict[str, CachedIconBuild] = {}
    icons: list[IconData] = []
    used_glyph_names: set[str] = set()
    pending_builds: list[PendingIconBuild] = []

    for svg_file in svg_files:
        source_name = source_names[svg_file]
        override = icon_config.icons.get(source_name, IconOverride())
        try:
            glyph_name = sanitize_glyph_name(_resolve_glyph_name(source_name, override, icon_config))
            stat = svg_file.stat()
            cached = previous_cache.get(source_name)
            if cached is not None and cached.mtime_ns == stat.st_mtime_ns and cached.size == stat.st_size and cached.compat_signature == compat_signature:
                if glyph_name in used_glyph_names:
                    raise ValueError(f"Duplicate glyph name after sanitization: {glyph_name}")
                cache_hits += 1
                used_glyph_names.add(glyph_name)
                next_cache[source_name] = cached
                icons.append(
                    IconData(
                        source_name=source_name,
                        glyph_name=glyph_name,
                        codepoint=assignments[source_name],
                        paths=list(cached.paths),
                        viewbox=cached.viewbox,
                    )
                )
            else:
                pending_builds.append(
                    PendingIconBuild(
                        svg_file=svg_file,
                        source_name=source_name,
                        glyph_name=glyph_name,
                        codepoint=assignments[source_name],
                        mtime_ns=stat.st_mtime_ns,
                        size=stat.st_size,
                    )
                )
        except Exception as exc:
            logger.warning("Skip %s: %s", source_name, exc)
            continue

    parallel_workers = _preview_parallel_workers(len(pending_builds))
    processed = _process_pending_builds(pending_builds, resolved_config, parallel_workers)
    for pending in pending_builds:
        if pending.glyph_name in used_glyph_names:
            logger.warning("Skip %s: Duplicate glyph name after sanitization: %s", pending.source_name, pending.glyph_name)
            continue

        result = processed[pending.source_name]
        if isinstance(result, Exception):
            logger.warning("Skip %s: %s", pending.source_name, result)
            continue

        used_glyph_names.add(pending.glyph_name)
        logger.info(
            "Use %s path for %s",
            "compat" if result.used_compat else "pure",
            pending.source_name,
        )
        next_cache[pending.source_name] = CachedIconBuild(
            source_name=pending.source_name,
            mtime_ns=pending.mtime_ns,
            size=pending.size,
            compat_signature=compat_signature,
            paths=result.paths,
            viewbox=result.viewbox,
        )
        icons.append(
            IconData(
                source_name=pending.source_name,
                glyph_name=pending.glyph_name,
                codepoint=pending.codepoint,
                paths=list(result.paths),
                viewbox=result.viewbox,
            )
        )

    if not icons:
        raise RuntimeError("No valid SVG icons were produced")

    ufo_font = build_ufo(icons, resolved_config)
    ttfont = compile_ttf(ufo_font)

    ttf_path = resolved_config.output_dir / f"{resolved_config.family_name}.ttf"
    save_ttf(ttfont, ttf_path)

    header_path = resolved_config.output_dir / f"{resolved_config.family_name.lower()}.h"
    cmake_path = resolved_config.output_dir / f"{resolved_config.family_name.lower()}.cmake"
    qrc_path = resolved_config.output_dir / f"{resolved_config.family_name.lower()}.qrc"
    mapping_path = config.effective_mapping_file
    if resolved_config.generate_header:
        header = generate_cpp_header(icons, resolved_config)
        header_path.write_text(header, encoding="utf-8")

    if resolved_config.generate_qrc:
        qrc = generate_qt_resource(resolved_config, ttf_path)
        qrc_path.write_text(qrc, encoding="utf-8")

    if resolved_config.generate_cmake:
        cmake_fragment = generate_cmake_fragment(icons, resolved_config, ttf_path, header_path, mapping_path, qrc_path)
        cmake_path.write_text(cmake_fragment, encoding="utf-8")

    if resolved_config.generate_preview:
        html = generate_html_preview(icons, resolved_config, ttf_path)
        html_path = resolved_config.output_dir / "preview.html"
        html_path.write_text(html, encoding="utf-8")

    raw_mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    snapshot = BuildSnapshot(
        family_name=resolved_config.family_name,
        font_path=ttf_path,
        header_path=header_path,
        mapping={name: int(codepoint, 16) for name, codepoint in raw_mapping.items()},
        cache_hits=cache_hits,
        total_icons=len(icons),
        duration_ms=int((time.perf_counter() - started_at) * 1000),
        parallel_workers=parallel_workers,
    )
    return BuildResult(snapshot=snapshot, cache=next_cache)


def _compat_signature(config: FontConfig) -> tuple[str, str, int]:
    return (
        config.compatibility_mode.lower(),
        config.compat_backend or "",
        config.compat_timeout_sec,
    )


def _preview_parallel_workers(pending_count: int) -> int:
    if pending_count <= 1:
        return pending_count
    cpu_count = os.cpu_count() or 1
    return max(1, min(4, cpu_count, pending_count))


def _process_pending_builds(
    pending_builds: list[PendingIconBuild],
    config: FontConfig,
    parallel_workers: int,
) -> dict[str, ProcessedIconBuild | Exception]:
    if not pending_builds:
        return {}

    results: dict[str, ProcessedIconBuild | Exception] = {}
    if parallel_workers <= 1:
        for pending in pending_builds:
            try:
                results[pending.source_name] = _process_svg_for_preview(pending.svg_file, config)
            except Exception as exc:
                results[pending.source_name] = exc
        return results

    with ThreadPoolExecutor(max_workers=parallel_workers, thread_name_prefix="iconfonter-preview") as executor:
        futures = {executor.submit(_process_svg_for_preview, pending.svg_file, config): pending.source_name for pending in pending_builds}
        for future in as_completed(futures):
            source_name = futures[future]
            try:
                results[source_name] = future.result()
            except Exception as exc:
                results[source_name] = exc
    return results


def _process_svg_for_preview(svg_file: Path, config: FontConfig) -> ProcessedIconBuild:
    features = analyze_svg_features(svg_file)
    normalized = normalize_svg(svg_file, config, features=features)
    paths, viewbox = extract_paths(normalized)
    return ProcessedIconBuild(
        paths=tuple(paths),
        viewbox=viewbox,
        used_compat=should_use_compat_backend(features, config),
    )


class FlowLayout(QLayout):
    def __init__(self, parent: QWidget | None = None, margin: int = 0, h_spacing: int = 14, v_spacing: int = 14) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(margins.left() + margins.right(), margins.top() + margins.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective_rect = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective_rect.x()
        y = effective_rect.y()
        line_height = 0

        for item in self._items:
            item_size = item.sizeHint()
            next_x = x + item_size.width()
            if x > effective_rect.x() and next_x > effective_rect.right() + 1:
                x = effective_rect.x()
                y += line_height + self._v_spacing
                next_x = x + item_size.width()
                line_height = 0

            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))

            x = next_x + self._h_spacing
            line_height = max(line_height, item_size.height())

        return y + line_height - rect.y() + margins.bottom()


class IconCard(QFrame):
    def __init__(self, svg_path: Path, display_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._svg_path = svg_path
        self._svg_preview = QLabel()
        self._font_preview = QLabel("--")
        self._name_label = QLabel(display_name)
        self._meta_label = QLabel("Waiting for first build")
        self._font_point_size = 28
        self._current_family_name: str | None = None
        self._current_codepoint: int | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setObjectName("iconCard")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumWidth(280)
        self.setMaximumWidth(320)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        svg_caption = QLabel("SVG")
        font_caption = QLabel("Font")
        svg_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._svg_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._svg_preview.setFixedSize(96, 96)
        self._font_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._font_preview.setFixedSize(96, 96)

        previews = QGridLayout()
        previews.setHorizontalSpacing(18)
        previews.setVerticalSpacing(8)
        previews.addWidget(svg_caption, 0, 0)
        previews.addWidget(font_caption, 0, 1)
        previews.addWidget(self._svg_preview, 1, 0)
        previews.addWidget(self._font_preview, 1, 1)

        self._name_label.setStyleSheet("font-size: 16px; font-weight: 700; color: #132838;")
        self._meta_label.setStyleSheet("color: #55656f;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        layout.addWidget(self._name_label)
        layout.addLayout(previews)
        layout.addWidget(self._meta_label)

        self._render_svg_preview()

    def _render_svg_preview(self) -> None:
        renderer = QSvgRenderer(str(self._svg_path))
        svg_pixmap = QPixmap(96, 96)
        svg_pixmap.fill(Qt.GlobalColor.transparent)

        svg_painter = QPainter(svg_pixmap)
        renderer.render(svg_painter)
        svg_painter.end()

        palette = _derive_preview_palette(svg_pixmap)
        pixmap = QPixmap(96, 96)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        preview_rect = pixmap.rect().adjusted(4, 4, -4, -4)
        painter.setPen(palette.accent)
        painter.setBrush(palette.background)
        painter.drawRoundedRect(preview_rect, 18, 18)
        painter.drawPixmap(0, 0, svg_pixmap)
        painter.end()

        self._svg_preview.setPixmap(pixmap)

    def update_font_preview(self, family_name: str | None, codepoint: int | None) -> None:
        self._current_family_name = family_name
        self._current_codepoint = codepoint
        self._apply_font_preview()

    def refresh_source_preview(self) -> None:
        self._render_svg_preview()

    def set_font_point_size(self, point_size: int) -> None:
        self._font_point_size = point_size
        self._apply_font_preview()

    def _apply_font_preview(self) -> None:
        family_name = self._current_family_name
        codepoint = self._current_codepoint
        if family_name is None or codepoint is None:
            self._font_preview.setText("--")
            self._font_preview.setFont(QFont())
            self._meta_label.setText("Skipped or not mapped")
            return

        font = QFont(family_name, self._font_point_size)
        self._font_preview.setFont(font)
        self._font_preview.setText(chr(codepoint))
        self._meta_label.setText(f"U+{codepoint:04X}")


class LivePreviewWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._example_root = Path(__file__).resolve().parent
        self._svg_dir = self._example_root / "watched_icons"
        self._output_dir = self._example_root / "generated"
        self._config_file = self._example_root / "icons.yaml"
        self._config = FontConfig(
            svg_dir=self._svg_dir,
            output_dir=self._output_dir,
            family_name="DemoIcons",
            config_file=self._config_file,
            generate_preview=False,
        )
        self._watcher = QFileSystemWatcher(self)
        self._debounce = QTimer(self)
        self._debounce.setInterval(250)
        self._debounce.setSingleShot(True)
        self._debounce.timeout.connect(self._trigger_rebuild)
        self._build_in_flight = False
        self._pending_rebuild = False
        self._build_thread: QThread | None = None
        self._build_worker: BuildWorker | None = None
        self._font_id = -1
        self._successful_builds = 0
        self._cards: dict[str, IconCard] = {}
        self._source_state: tuple[tuple[str, int, int], ...] = ()
        self._font_preview_size = 28
        self._exit_after_build = False
        self._icon_cache: dict[str, CachedIconBuild] = {}

        self._cards_layout = FlowLayout(h_spacing=14, v_spacing=14)
        self._log = QTextEdit()
        self._status = QStatusBar()
        self._font_path_label = QLabel()
        self._header_path_label = QLabel()
        self._build_progress_label = QLabel()
        self._build_progress = QProgressBar()
        self._font_size_value_label = QLabel()
        self._font_size_slider = QSlider(Qt.Orientation.Horizontal)

        self._setup_window()
        self._setup_watchers()
        self._reload_cards()
        self._source_state = _collect_input_state(self._svg_dir, self._config_file)
        self._schedule_rebuild("Initial build")

    def _setup_window(self) -> None:
        self.setWindowTitle("IconFonter Qt Live Preview")
        self.resize(1280, 860)
        self.setStatusBar(self._status)

        root = QWidget()
        self.setCentralWidget(root)

        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(18)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(18, 18, 18, 18)
        sidebar_layout.setSpacing(12)

        title = QLabel("Live SVG -> Font Preview")
        title.setStyleSheet("font-size: 24px; font-weight: 800; color: #102530;")
        subtitle = QLabel(
            "Watch a folder of SVGs, rebuild the icon font automatically, and compare the source artwork with the generated font glyph."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("color: #475B66;")

        open_icons = QPushButton("Open Watched Folder")
        open_icons.clicked.connect(lambda: self._open_path(self._svg_dir))
        open_output = QPushButton("Open Generated Output")
        open_output.clicked.connect(lambda: self._open_path(self._output_dir))
        rebuild_action = QPushButton("Rebuild Now")
        rebuild_action.clicked.connect(lambda: self._schedule_rebuild("Manual rebuild"))

        progress_title = QLabel("Build Progress")
        progress_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #102530;")
        self._build_progress_label.setStyleSheet("color: #475B66;")
        self._build_progress.setTextVisible(False)
        self._build_progress.setFixedHeight(10)

        zoom_title = QLabel("Font Size")
        zoom_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #102530;")
        self._font_size_slider.setRange(10, 72)
        self._font_size_slider.setSingleStep(2)
        self._font_size_slider.setPageStep(4)
        self._font_size_slider.setValue(self._font_preview_size)
        self._font_size_slider.valueChanged.connect(self._set_font_preview_size)
        self._font_size_value_label.setStyleSheet("color: #475B66;")

        info_title = QLabel("Current Output")
        info_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #102530;")
        self._font_path_label.setWordWrap(True)
        self._header_path_label.setWordWrap(True)
        self._font_path_label.setText(f"Font: {self._output_dir / 'DemoIcons.ttf'}")
        self._header_path_label.setText(f"Header: {self._output_dir / 'demoicons.h'}")

        self._log.setReadOnly(True)
        self._log.setPlaceholderText("Build log will appear here")
        self._log.setMinimumHeight(220)

        sidebar_layout.addWidget(title)
        sidebar_layout.addWidget(subtitle)
        sidebar_layout.addWidget(open_icons)
        sidebar_layout.addWidget(open_output)
        sidebar_layout.addWidget(rebuild_action)
        sidebar_layout.addSpacing(8)
        sidebar_layout.addWidget(progress_title)
        sidebar_layout.addWidget(self._build_progress_label)
        sidebar_layout.addWidget(self._build_progress)
        sidebar_layout.addSpacing(8)
        sidebar_layout.addWidget(zoom_title)
        sidebar_layout.addWidget(self._font_size_value_label)
        sidebar_layout.addWidget(self._font_size_slider)
        sidebar_layout.addSpacing(8)
        sidebar_layout.addWidget(info_title)
        sidebar_layout.addWidget(self._font_path_label)
        sidebar_layout.addWidget(self._header_path_label)
        sidebar_layout.addSpacing(8)
        sidebar_layout.addWidget(QLabel("Build Log"))
        sidebar_layout.addWidget(self._log, stretch=1)

        content = QFrame()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(12)

        content_title = QLabel("Source SVG vs Generated Font Icon")
        content_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #102530;")

        grid_host = QWidget()
        grid_host.setLayout(self._cards_layout)
        self._cards_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(grid_host)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content_layout.addWidget(content_title)
        content_layout.addWidget(scroll, stretch=1)

        main_layout.addWidget(sidebar, stretch=0)
        main_layout.addWidget(content, stretch=1)

        self.setStyleSheet(
            """
            QMainWindow {
                background: #E8EEF0;
            }
            #sidebar {
                background: #FCFBF7;
                border-radius: 24px;
            }
            #iconCard {
                background: #FCFBF7;
                border-radius: 20px;
                border: 1px solid #D8E0E5;
            }
            QPushButton {
                background: #17384C;
                color: white;
                border: none;
                border-radius: 12px;
                padding: 10px 14px;
                font-weight: 600;
            }
            QPushButton:hover {
                background: #1C465E;
            }
            QTextEdit {
                background: #102530;
                color: #D9E4EA;
                border-radius: 14px;
                border: none;
                padding: 10px;
            }
            QProgressBar {
                background: #DCE5EA;
                border: none;
                border-radius: 5px;
            }
            QProgressBar::chunk {
                background: #17384C;
                border-radius: 5px;
            }
            """
        )
        self._set_font_preview_size(self._font_preview_size)
        self._set_build_progress_idle()

    def _setup_watchers(self) -> None:
        self._watcher.directoryChanged.connect(lambda _path: self._on_directory_changed())
        self._watcher.fileChanged.connect(lambda _path: self._on_file_changed())
        self._refresh_watched_paths()

    def _refresh_watched_paths(self) -> None:
        existing = set(self._watcher.files()) | set(self._watcher.directories())
        desired_files = {str(path) for path in _iter_svg_files(self._svg_dir)}
        if self._config_file.exists():
            desired_files.add(str(self._config_file))
        desired_dirs = {str(self._svg_dir), str(self._example_root)}
        desired_dirs.update(str(path) for path in self._svg_dir.rglob("*") if path.is_dir())

        for path in sorted(existing - desired_files - desired_dirs):
            self._watcher.removePath(path)
        for path in sorted(desired_files | desired_dirs):
            if path not in existing:
                self._watcher.addPath(path)

    def _reload_cards(self) -> None:
        while self._cards_layout.count():
            item = self._cards_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        self._cards.clear()
        for svg_path in _iter_svg_files(self._svg_dir):
            source_name = _svg_source_name(self._svg_dir, svg_path)
            card = IconCard(svg_path, source_name)
            card.set_font_point_size(self._font_preview_size)
            self._cards_layout.addWidget(card)
            self._cards[source_name] = card

    def _open_path(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _append_log(self, message: str) -> None:
        self._log.append(message)
        self._status.showMessage(message, 4000)

    def _on_directory_changed(self) -> None:
        self._handle_source_tree_change("Directory changed")

    def _on_file_changed(self) -> None:
        self._handle_source_tree_change("Source file changed")

    def _handle_source_tree_change(self, reason: str) -> None:
        self._refresh_watched_paths()
        source_state = _collect_input_state(self._svg_dir, self._config_file)
        if source_state == self._source_state:
            return

        source_names = [_svg_source_name(self._svg_dir, path) for path in _iter_svg_files(self._svg_dir)]
        if source_names == list(self._cards.keys()):
            for card in self._cards.values():
                card.refresh_source_preview()
        else:
            self._reload_cards()

        self._source_state = source_state
        self._schedule_rebuild(reason)

    def _schedule_rebuild(self, reason: str) -> None:
        self._append_log(f"Queued rebuild: {reason}")
        self._debounce.start()

    def _trigger_rebuild(self) -> None:
        if self._build_in_flight:
            self._pending_rebuild = True
            self._set_build_progress_busy("Build already running, queued next pass")
            return

        self._build_in_flight = True
        self._pending_rebuild = False
        self._append_log("Building icon font in background...")
        self._set_build_progress_busy("Building icon font...")
        self._start_background_build()

    def _start_background_build(self) -> None:
        thread = QThread(self)
        worker = BuildWorker(self._config, dict(self._icon_cache))
        worker.moveToThread(thread)

        self._build_thread = thread
        self._build_worker = worker

        thread.started.connect(worker.build)
        worker.finished.connect(self._handle_build_result)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(self._cleanup_build_thread)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    @Slot(object, object)
    def _handle_build_result(self, result: BuildResult | None, error_text: str | None) -> None:
        self._build_in_flight = False

        if error_text is not None:
            self._append_log("Build failed")
            self._log.append(error_text)
            self._set_build_progress_failed("Build failed")
            if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
                QMessageBox.warning(self, "Build Failed", error_text)
        else:
            assert result is not None
            snapshot = result.snapshot
            self._icon_cache = result.cache
            self._reload_font(snapshot)
            self._apply_snapshot(snapshot)
            self._successful_builds += 1
            self._append_log(
                f"Build complete: {snapshot.font_path.name} in {snapshot.duration_ms} ms ({snapshot.cache_hits}/{snapshot.total_icons} cached, {snapshot.parallel_workers} workers)"
            )
            self._set_build_progress_complete(
                f"Build complete in {snapshot.duration_ms} ms ({snapshot.cache_hits}/{snapshot.total_icons} cached, {snapshot.parallel_workers} workers)"
            )
            if os.environ.get("ICONFONTER_DEMO_EXIT_ON_FIRST_BUILD") == "1" and self._successful_builds >= 1:
                self._exit_after_build = True

        if self._pending_rebuild:
            self._pending_rebuild = False
            self._schedule_rebuild("Pending rebuild")

    @Slot()
    def _cleanup_build_thread(self) -> None:
        self._build_worker = None
        self._build_thread = None
        if self._exit_after_build:
            self._exit_after_build = False
            app = QApplication.instance()
            if app is not None:
                QTimer.singleShot(0, app.quit)

    def _reload_font(self, snapshot: BuildSnapshot) -> None:
        if self._font_id != -1:
            QFontDatabase.removeApplicationFont(self._font_id)
            self._font_id = -1

        self._font_id = QFontDatabase.addApplicationFont(str(snapshot.font_path))
        if self._font_id == -1:
            raise RuntimeError(f"Failed to load generated font: {snapshot.font_path}")

    def _apply_snapshot(self, snapshot: BuildSnapshot) -> None:
        families = QFontDatabase.applicationFontFamilies(self._font_id)
        family_name = families[0] if families else snapshot.family_name

        self._font_path_label.setText(f"Font: {snapshot.font_path}")
        self._header_path_label.setText(f"Header: {snapshot.header_path}")
        for source_name, card in self._cards.items():
            card.update_font_preview(family_name, snapshot.mapping.get(source_name))

    def _set_font_preview_size(self, point_size: int) -> None:
        self._font_preview_size = point_size
        self._font_size_value_label.setText(f"Preview font size: {point_size} pt")
        for card in self._cards.values():
            card.set_font_point_size(point_size)

    def _set_build_progress_idle(self) -> None:
        self._build_progress.setRange(0, 100)
        self._build_progress.setValue(0)
        self._build_progress_label.setText("Idle")

    def _set_build_progress_busy(self, text: str) -> None:
        self._build_progress.setRange(0, 0)
        self._build_progress_label.setText(text)

    def _set_build_progress_complete(self, text: str) -> None:
        self._build_progress.setRange(0, 100)
        self._build_progress.setValue(100)
        self._build_progress_label.setText(text)

    def _set_build_progress_failed(self, text: str) -> None:
        self._build_progress.setRange(0, 100)
        self._build_progress.setValue(0)
        self._build_progress_label.setText(text)


def _derive_preview_palette(svg_pixmap: QPixmap) -> PreviewPalette:
    image = svg_pixmap.toImage()
    red_sum = 0.0
    green_sum = 0.0
    blue_sum = 0.0
    alpha_sum = 0.0

    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            alpha = color.alphaF()
            if alpha <= 0.0:
                continue
            red_sum += color.redF() * alpha
            green_sum += color.greenF() * alpha
            blue_sum += color.blueF() * alpha
            alpha_sum += alpha

    if alpha_sum <= 0.0:
        return PreviewPalette(background=QColor("#7A7A7A"), accent=QColor("#D6D6D6"))

    dominant = QColor.fromRgbF(red_sum / alpha_sum, green_sum / alpha_sum, blue_sum / alpha_sum)
    luminance = _relative_luminance(dominant)
    if luminance >= 0.66:
        background = QColor("#111111")
        accent = QColor("#555555")
    elif luminance <= 0.36:
        background = QColor("#F2F2F2")
        accent = QColor("#CFCFCF")
    else:
        background = QColor("#6E6E6E")
        accent = QColor("#DADADA")

    return PreviewPalette(background=background, accent=accent)


def _relative_luminance(color: QColor) -> float:
    return 0.2126 * color.redF() + 0.7152 * color.greenF() + 0.0722 * color.blueF()


def _iter_svg_files(svg_dir: Path) -> list[Path]:
    return sorted((path for path in svg_dir.rglob("*.svg") if path.is_file()), key=lambda path: _svg_source_name(svg_dir, path))


def _collect_input_state(svg_dir: Path, config_file: Path) -> tuple[tuple[str, int, int], ...]:
    entries: list[tuple[str, int, int]] = []
    for path in _iter_svg_files(svg_dir):
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        entries.append((_svg_source_name(svg_dir, path), stat.st_mtime_ns, stat.st_size))

    if config_file.exists():
        try:
            stat = config_file.stat()
        except FileNotFoundError:
            pass
        else:
            entries.append(("__config__", stat.st_mtime_ns, stat.st_size))

    return tuple(entries)


def _svg_source_name(svg_dir: Path, svg_path: Path) -> str:
    return svg_path.relative_to(svg_dir).with_suffix("").as_posix()


def main() -> int:
    app = QApplication(sys.argv)
    auto_close_ms = os.environ.get("ICONFONTER_DEMO_AUTOCLOSE_MS")
    if auto_close_ms:
        QTimer.singleShot(int(auto_close_ms), app.quit)
    window = LivePreviewWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())