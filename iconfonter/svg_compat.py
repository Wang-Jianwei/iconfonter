from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from picosvg.svg import SVG

from iconfonter.config import FontConfig

logger = logging.getLogger(__name__)


class CompatBackendError(RuntimeError):
    pass


class CompatBackendUnavailableError(CompatBackendError):
    pass


class CompatBackendTimeoutError(CompatBackendError):
    pass


class CompatBackendOutputError(CompatBackendError):
    pass


@dataclass(frozen=True, slots=True)
class CompatResult:
    normalized_svg: str
    backend_name: str
    intermediate_path: Path | None
    warnings: list[str]


def normalize_with_compat_backend(svg_path: Path, config: FontConfig) -> str:
    backend_name = (config.compat_backend or "").strip().lower()
    if backend_name != "inkscape":
        raise CompatBackendUnavailableError(f"Unsupported compat backend: {config.compat_backend}")

    work_dir = _prepare_work_dir(config)
    output_path = work_dir / f"{svg_path.stem}.plain.svg"
    cleanup_dir = not config.keep_intermediate

    try:
        result = run_inkscape_backend(svg_path, output_path, config)
        if result.intermediate_path is not None:
            logger.info("Compat backend produced %s", result.intermediate_path)
        try:
            pico = SVG.parse(str(output_path)).topicosvg()
        except Exception as exc:
            raise CompatBackendOutputError(
                f"Compat backend output could not be converted to picosvg for {svg_path.name}: {exc}"
            ) from exc
        return pico.tostring()
    finally:
        if cleanup_dir:
            shutil.rmtree(work_dir, ignore_errors=True)
        else:
            logger.info("Preserved compat intermediate files in %s", work_dir)


def run_inkscape_backend(svg_path: Path, output_path: Path, config: FontConfig) -> CompatResult:
    command = _resolve_inkscape_command()
    if command is None:
        raise CompatBackendUnavailableError("Inkscape executable was not found in PATH")

    argv = [
        command,
        str(svg_path.resolve()),
        "--export-type=svg",
        "--export-plain-svg",
        f"--export-filename={output_path.resolve()}",
    ]

    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=config.compat_timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CompatBackendTimeoutError(
            f"Compat backend timed out after {config.compat_timeout_sec}s for {svg_path.name}"
        ) from exc

    if completed.returncode != 0:
        stderr = (completed.stderr or completed.stdout or "").strip()
        raise CompatBackendError(
            f"Compat backend failed for {svg_path.name}: {stderr or f'exit code {completed.returncode}'}"
        )

    svg_text = _read_svg_text(output_path)
    _validate_svg_text(svg_text, output_path)

    return CompatResult(
        normalized_svg=svg_text,
        backend_name="inkscape",
        intermediate_path=output_path,
        warnings=[],
    )


def _prepare_work_dir(config: FontConfig) -> Path:
    if config.temp_dir is not None:
        run_id = uuid.uuid4().hex
        work_dir = config.temp_dir / "iconfonter-compat" / run_id
        work_dir.mkdir(parents=True, exist_ok=True)
        return work_dir

    temp_root = tempfile.mkdtemp(prefix="iconfonter-compat-")
    return Path(temp_root)


def _read_svg_text(path: Path) -> str:
    if not path.exists() or path.stat().st_size == 0:
        raise CompatBackendOutputError(f"Compat backend did not produce a valid SVG file: {path}")
    return path.read_text(encoding="utf-8")


def _validate_svg_text(svg_text: str, output_path: Path) -> None:
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as exc:
        raise CompatBackendOutputError(f"Compat backend produced malformed SVG: {output_path}") from exc

    if _local_name(root.tag) != "svg":
        raise CompatBackendOutputError(f"Compat backend output is not an SVG root: {output_path}")


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _resolve_inkscape_command() -> str | None:
    command = shutil.which("inkscape")
    if command is not None:
        return command

    if os.name != "nt":
        return None

    candidates = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inkscape" / "bin" / "inkscape.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inkscape" / "inkscape.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inkscape" / "bin" / "inkscape.exe",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inkscape" / "inkscape.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None
