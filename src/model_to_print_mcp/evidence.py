"""Small session-local snapshots. No client paths, scene edits, or replay for a preview."""

import base64
import json
import struct
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from uuid import uuid4

from mcp.types import CallToolResult, ImageContent, TextContent

current = ContextVar("evidence", default=None)


@dataclass
class Evidence:
    source: dict
    key: str = field(default_factory=lambda: uuid4().hex)
    views: dict = field(default_factory=dict)
    stage: str = ""

    def model(self, data):
        # Motion replaces the preliminary mesh snapshot with the tested position.
        self.views["model"] = data

    def oriented(self, paths):
        """Capture oriented copies before staging is removed, separate per part."""
        parts = {}
        budget = 6000
        try:
            for path in paths:
                with path.open("rb") as f:
                    n = struct.unpack_from("<I", f.read(84), 80)[0]
                    if n > budget or n < 1:
                        return
                    budget -= n
                    points = []
                    for tri in struct.iter_unpack("<12fH", f.read(n * 50)):
                        points.extend([tri[3:6], tri[6:9], tri[9:12]])
                    parts[path.stem] = [
                        points,
                        [list(range(i, i + 3)) for i in range(0, len(points), 3)],
                    ]
            if parts:
                self.views["pose"] = {"parts": parts, "pose": True}
        except (OSError, ValueError, struct.error):
            return  # Missing evidence must never alter validation.

    def layer(self, plate, name, layer, runs, corner, problem):
        key = "walls_" + self.stage
        if key in self.views and not problem:
            return
        if problem:
            self.views.pop(key, None)
        if sum(len(points) for _, points in runs) > 24000:
            return
        self.views[key] = {
            "plate": plate,
            "name": name,
            "layer": layer.index,
            "height": layer.top,
            "runs": runs,
            "corner": corner,
            "problem": problem,
            "stage": self.stage,
        }


@contextmanager
def collect(service, action, job_id=None):
    target = service.scene or {}
    data = Evidence({"check": action, "target_id": target.get("target_id")})
    if job_id:
        data.source.update(job_id=job_id)
        if job_id in service.jobs:
            data.source.update(revision=service.jobs[job_id]["review"]["revision"])
    token = current.set(data)
    try:
        yield data
    finally:
        current.reset(token)


def respond(result, data=None, show=False, error=False):
    content = [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]
    if data and data.views:
        meta = dict(data.source, id=data.key, views=list(data.views))
        result = dict(result, evidence=meta)
        if show:
            try:
                from .preview import render

                for kind, view in data.views.items():
                    png = render(kind, view)
                    content.append(
                        ImageContent(
                            type="image",
                            mimeType="image/png",
                            data=base64.b64encode(png).decode("ascii"),
                        )
                    )
            except Exception:  # noqa: BLE001 - optional diagnostics cannot override an export
                # Never turn a prior success into a failed write or mask the refusal.
                meta["preview_incomplete"] = True
        content[0].text = json.dumps(result, ensure_ascii=False)
    return CallToolResult(content=content, structuredContent=result, isError=error)


class History:
    def __init__(self):
        self.items = OrderedDict()

    def find(self, key):
        if key not in self.items:
            raise ValueError("Evidence unavailable or expired in this session. No check was rerun.")
        return respond({"historical": True}, self.items[key], True)

    async def check(self, service, action, operation, preview, job_id=None):
        with collect(service, action, job_id) as data:
            try:
                result = await operation
            except ValueError as exc:
                if not data.views:
                    raise
                data.source["outcome"] = "refused"
                self.save(data)
                return respond({"error": str(exc)}, data, True, True)
            failed = result.get("passed") is False
            data.source["outcome"] = "failed" if failed else "completed"
            if result.get("job_id"):
                data.source["job_id"] = result["job_id"]
            if review := result.get("review"):
                data.source["revision"] = review["revision"]
            if not data.views and (preview or failed):
                result = dict(result, preview_unavailable=True)
            if data.views:
                self.save(data)
            return respond(
                result,
                data,
                preview or failed or any(v.get("problem") for v in data.views.values()),
            )

    def save(self, data):
        self.items[data.key] = data
        if len(self.items) > 8:
            self.items.popitem(last=False)
