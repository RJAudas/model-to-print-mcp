"""Local print configuration, including profiles created before the rename."""

import os
from pathlib import Path


def setting(key: str) -> str | None:
    current = os.getenv("MODEL_TO_PRINT_" + key)
    previous = os.getenv("BLENDER_PRINT_" + key)
    if current is not None and previous is not None and current != previous:
        raise ValueError(f"Conflicting MODEL_TO_PRINT_{key} and BLENDER_PRINT_{key} settings.")
    return current if current is not None else previous


def state_directory() -> Path:
    """Do not start a fresh motion journal simply because the package name changed."""
    configured = setting("STATE")
    if configured:
        return Path(configured).resolve()
    previous = Path.home() / ".blender-print-mcp"
    current = Path.home() / ".model-to-print-mcp"
    if previous.exists() and current.exists():
        raise ValueError(
            "Two state folders exist. Set MODEL_TO_PRINT_STATE to the active journal directory."
        )
    return previous if previous.exists() else current
