"""Read an operator's existing, stationary Studio files without opening a live job."""

import os
import stat
from pathlib import Path, PureWindowsPath
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from .validation.motion_settings import compare_motion
from .validation.walls import verify_walls


def regular(path, *, directory):
    info = path.lstat()
    expected = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
    if (
        not expected
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (not directory and info.st_nlink != 1)
    ):
        raise ValueError("Use only local folders and ordinary files without links or junctions.")


def input_root():
    root = Path(os.getenv("MODEL_TO_PRINT_INPUT", ""))
    error = "Set MODEL_TO_PRINT_INPUT to an existing absolute, private local input directory."
    if (
        not root.is_absolute()
        or not root.name
        or ".." in root.parts
        or str(root).startswith(("\\\\", "//"))
    ):
        raise ValueError(error)
    if os.name == "nt":
        import win32file

        if win32file.GetDriveType(root.anchor) == win32file.DRIVE_REMOTE:
            raise ValueError(error)
    try:
        for directory in [*reversed(root.parents), root]:
            regular(directory, directory=True)
    except (OSError, ValueError):
        raise ValueError(error) from None
    return root


def relative(root, value, *, directory):
    if value == "." and directory:
        return root
    path = root
    parts = value.replace("\\", "/").split("/")
    for index, part in enumerate(parts):
        if (
            not part
            or part.endswith((".", " "))
            or ":" in part
            or "\0" in part
            or PureWindowsPath(part).is_reserved()
        ):
            raise ValueError("Use relative input names without traversal, drives or devices.")
        path = path / part
        regular(path, directory=directory or index < len(parts) - 1)
    return path


def check_slice(project, slice_folder, wall_bends=None, motion_settings=None):
    root = input_root()
    try:
        source = relative(root, project, directory=False)
        folder = relative(root, slice_folder, directory=True)
        if source.suffix.lower() != ".3mf":
            raise ValueError("Provide the editable 3MF project.")
        # The verifier discovers the archive and derives the remaining paths.
        # Check those entries too, before opening anything in the slice folder.
        for entry in folder.iterdir():
            name = entry.name.lower()
            if name == "result.json" or name.endswith((".3mf", ".gcode")):
                regular(entry, directory=False)
        with ZipFile(source) as archive:
            if any(name.lower().endswith((".gcode", ".bgcode")) for name in archive.namelist()):
                raise ValueError("Provide the editable project separately from the sliced 3MF.")
        reports = verify_walls(source, folder, wall_bends, require_archive=True)
        extra = {}
        if motion_settings is not None:
            extra["motion_settings"] = compare_motion(source, folder, reports, motion_settings)
    except (
        OSError,
        LookupError,
        BadZipFile,
        ParseError,
        TypeError,
        ArithmeticError,
        RuntimeError,
        CompressionError,
        EOFError,
    ):
        raise ValueError("Cannot read the editable project or slice. Check input files.") from None
    return {
        "wall_bends": reports,
        "coverage": (
            "Only the detected and requested bends on the reported layers were checked. "
            "Other regions and parts with no bends detected remain unverified."
        ),
        **extra,
    }
