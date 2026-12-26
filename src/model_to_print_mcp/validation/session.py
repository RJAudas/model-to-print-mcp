"""Session policy and a private journal of required motion checks."""

import asyncio
import json
import math
import re
import threading
from contextlib import asynccontextmanager, contextmanager
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from .. import watch as preview_window
from ..evidence import History, current
from ..fit import measure as measure_fit
from ..fit import plan as plan_probes
from ..fit_review import fit_review_page
from ..settings import setting, state_directory
from ..slice_queue import cancelled, check_cancelled


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def valid_report(parts, ids):
    require(isinstance(parts, dict) and set(parts) == set(ids), "Incomplete mesh response.")
    for i, r in parts.items():
        require(
            r["id"] == i
            and isinstance(r["passed"], bool)
            and r["fingerprint"]
            and len(r["bounds_mm"]) == 2
            and len(r["dimensions_mm"]) == 3
            and r["triangles"] >= 0,
            "Invalid mesh report.",
        )


def fingerprints(parts):
    return {k: v["fingerprint"] for k, v in parts.items()}


REVIEW_TARGET = ("pid", "file", "scene", "target_id")


class Session:
    def __init__(self, lab):
        self.lab = lab
        self.gate = asyncio.Lock()
        self.scene = None
        self.viewer = None
        self.watched_target = None
        self.jobs = {}
        self.evidence = History()
        # A recheck can replace a job, but cannot drop a requested review.
        self.review_parts = set()
        self.state = state_directory()
        self.state.mkdir(parents=True, exist_ok=True)
        self.leased = False

    @asynccontextmanager
    async def serial(self):
        async with self.gate:
            yield

    async def request(self, action, **args):
        try:
            if action != "inspect":
                require(self.scene, "Inspect the scene first.")
                args["target"] = self.scene["target_id"]
            return await self.lab.call(action, **args)
        except ValueError:
            raise
        except BaseException as exc:
            self.scene = None
            self.jobs.clear()
            if isinstance(exc, asyncio.CancelledError):
                raise
            status = (
                "Write outcome unknown. Do not retry. " if action in ("create", "stage") else ""
            )
            raise RuntimeError(status + "Check Lab and inspect again. " + str(exc)) from exc

    async def confirm(self):
        # Journal and batch publication are local writes outside Blender's guard.
        if self.leased:
            await self.request("validate")

    async def inspect(self, *, watch=False, **selectors):
        result = await self.request("inspect", **selectors)
        required = {
            "pid",
            "target_id",
            "file",
            "scene",
            "scene_key",
            "scale",
            "objects",
            "count",
            "blender",
        }
        require(
            required <= result.keys()
            and result["count"] == len(result["objects"])
            and re.fullmatch("[a-f0-9]{32}", result["scene_key"]),
            "Invalid inspection response.",
        )
        if not self.scene or any(self.scene[k] != result[k] for k in REVIEW_TARGET):
            self.jobs.clear()
        self.leased = result.pop("_leased", False)
        self.scene = result
        if self.viewer and not self.viewer.alive():
            self.viewer = None
        if self.viewer and self.watched_target != result["target_id"]:
            # A new independent design can replace an unsaved startup scene.
            # Reuse its empty viewer, never mix already published designs.
            if (
                selectors.get("new_design_from") == self.watched_target
                and not (self.viewer.folder / "milestones.json").exists()
            ):
                self.watched_target = result["target_id"]
            else:
                self.viewer = None
        if watch and self.viewer is None:
            self.viewer = await asyncio.to_thread(preview_window.start, self.state)
            self.watched_target = result["target_id"]
        if self.viewer:
            return dict(result, watch=self.viewer.instructions())
        return result

    def target(self, target_id):
        require(
            self.scene and self.scene["target_id"] == target_id, "Inspect the correct scene first."
        )

    def job(self, key):
        require(
            self.scene and key in self.jobs,
            "No current job. Inspect the intended project, repeat checks and review again.",
        )
        return self.jobs[key]

    def new_review(self, job):
        # The job ID survives a new motion pass. Its review must not.
        identity = {k: self.scene[k] for k in REVIEW_TARGET}
        job["review"] = dict(
            identity,
            revision=uuid4().hex,
            review_required=any(
                (identity["target_id"], i) in self.review_parts for i in job["exports"]
            ),
        )
        return dict(job["review"], export_ids=list(job["exports"]))

    async def check(self, target_id, ids, *, review_required=False):
        self.target(target_id)
        if review_required:
            self.review_parts.update((target_id, i) for i in ids)
        for k, j in list(self.jobs.items()):
            if set(j["parts"]).intersection(ids):
                self.jobs.pop(k)
        report = await self.request("check", ids=ids)
        parts = report["parts"]
        valid_report(parts, ids)
        require(
            isinstance(report["passed"], bool)
            and report["passed"] == all(p["passed"] for p in parts.values()),
            "Inconsistent mesh report.",
        )
        if not report["passed"]:
            return dict(report, job_id=None)
        key = uuid4().hex
        self.jobs[key] = {"parts": parts, "exports": ids, "motion": None}
        return dict(report, job_id=key, review=self.new_review(self.jobs[key]))

    async def create(self, target_id, **params):
        self.target(target_id)
        if self.viewer and self.viewer.alive() and self.watched_target == target_id:
            params["watch_folder"] = str(self.viewer.folder)
        recovery = self.state / "recovery"
        recovery.mkdir(exist_ok=True)
        result = await self.request("create", recovery=str(recovery), **params)
        valid_report(result["parts"], [result["rail_id"], result["carriage_id"]])
        return result

    def journal(self):
        return self.state / (self.scene["scene_key"] + ".json")

    def entries(self):
        path = self.journal()
        return json.loads(path.read_text(encoding="utf8")) if path.exists() else []

    def marker(self, part):
        return {
            "name": part["name"],
            "pid": self.scene["pid"],
            "id": part["id"],
            "slide": part["slide"],
            "role": part["role"],
        }

    def matches(self, part, marker):
        if marker["slide"]:
            return (marker["slide"], marker["role"]) == (part["slide"], part["role"])
        return marker["name"] == part["name"] or (
            marker["pid"] == self.scene["pid"] and marker["id"] == part["id"]
        )

    def required(self, job):
        return [
            entry
            for entry in self.entries()
            if any(
                self.matches(part, marker)
                for marker in entry["exports"]
                for part in job["parts"].values()
            )
        ]

    def remember(self, job, parts, request, *, exit_path=None, confirmed=False):
        """Persist requirements, never passing reports. Re-inspection cannot erase them."""
        moving = request["moving"]
        fixed = request["fixed"]
        motion = {k: request[k] for k in ("travel_mm", "step_mm", "axis")}
        # Original one-way journals have no reverse extent. Keep their exact format.
        if request.get("reverse_mm"):
            motion["reverse_mm"] = request["reverse_mm"]
        overlapping = self.required(job)
        for prev in overlapping:
            original = prev["motion"]
            if "exit" in original:
                require(
                    exit_path == original["exit"],
                    f"Repeat fit_review with exit_side={original['exit']['side']} and "
                    f"exit_step_mm={original['exit']['step_mm']}.",
                )
                confirmed = True
            require(
                motion == {k: v for k, v in original.items() if k != "exit"}
                and self.matches(parts[moving], prev["moving"])
                and all(any(self.matches(parts[k], m) for k in fixed) for m in prev["fixed"]),
                "Repeat the original motion with the same mover and every recorded obstacle "
                f"(axis {original['axis']}, travel {original['travel_mm']} mm, "
                f"step {original['step_mm']} mm, reverse {original.get('reverse_mm', 0)} mm). "
                "The prior pass is invalid. Complete the required sweep before asking for "
                "approval. A new mesh check does not reset this requirement.",
            )
        # Only add a new exit path once its geometry-dependent work budget is known.
        if confirmed:
            motion["exit"] = exit_path
        entry = {
            "exports": [self.marker(p) for p in job["parts"].values()],
            "motion": motion,
            "moving": self.marker(parts[moving]),
            "fixed": [self.marker(parts[k]) for k in fixed],
            "run": uuid4().hex,
        }
        path = self.journal()
        old = self.entries()
        # Retain required tests for all objects even if a retry exports a subset.
        for item in overlapping:
            for obj in item["exports"]:
                if obj not in entry["exports"]:
                    entry["exports"].append(obj)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps([e for e in old if e not in overlapping] + [entry]), encoding="utf8"
        )
        tmp.replace(path)
        return entry["run"]

    async def sample(self, job_id, *, fit_review=None, **request):
        job = self.job(job_id)
        job["motion"] = None
        if fit_review is not None and (evidence := current.get()):
            # A failed diagnostic cannot offer the revision it just invalidated.
            evidence.source.pop("revision", None)
        moving = request["moving"]
        fixed = request["fixed"]
        participants = [moving, *fixed]
        require(
            len(set(participants)) == len(participants)
            and moving in job["parts"]
            and set(job["exports"]) <= set(participants),
            "Check the moving part and include all exports.",
        )
        job["motion_requested"] = True

        reverse = request.get("reverse_mm", 0)
        require(0 <= reverse <= 10000, "Invalid reverse distance.")
        # Match Blender's decimal grid without counting a rounded endpoint twice.
        step = Decimal(str(request["step_mm"]))
        backward = math.ceil(Decimal(str(reverse)) / step)
        forward = math.ceil(Decimal(str(request["travel_mm"])) / step)
        count = backward + forward + 1
        require(count * len(fixed) <= 512, "At most 512 part comparisons per request.")
        # Save obligations before geometry evaluation, which itself can disconnect.
        await self.confirm()
        known = {p["id"]: p for p in self.scene["objects"]}
        known.update(job["parts"])
        require(all(k in known for k in participants), "Inspect again to identify every obstacle.")
        exit_path = None
        if fit_review is not None:
            exit_path = {
                "side": fit_review.exit_side,
                "step_mm": fit_review.exit_step_mm or request["step_mm"],
            }
        run = self.remember(job, known, request, exit_path=exit_path)
        checked = await self.request("check", ids=participants)
        parts = checked["parts"]
        valid_report(parts, participants)
        for p in job["parts"].values():
            if p["slide"]:
                require(
                    parts[moving]["slide"] == p["slide"]
                    and parts[moving]["role"] == "carriage"
                    and any(
                        parts[f]["slide"] == p["slide"] and parts[f]["role"] == "rail"
                        for f in fixed
                    ),
                    "Include the original carriage and rail.",
                )
        # Refuse an object switch between the inspection and evaluation.
        require(
            all(self.matches(parts[k], self.marker(known[k])) for k in participants),
            "Part identity changed. Inspect again.",
        )
        require(
            checked["passed"] is True and all(p["passed"] for p in parts.values()),
            "Invalid solid in motion request.",
        )
        require(
            all(parts[k]["fingerprint"] == v["fingerprint"] for k, v in job["parts"].items()),
            "Parts changed. Run check_mesh again.",
        )
        if fit_review is not None:
            request["probes"] = plan_probes(fit_review, request, parts, count)
            run = self.remember(job, parts, request, exit_path=exit_path, confirmed=True)
        result = await self.request("motion", expected=fingerprints(parts), **request)
        samples = result["samples"]
        valid_report(result["parts"], participants)
        require(
            fingerprints(result["parts"]) == fingerprints(parts) and len(samples) == count,
            "Incomplete motion result.",
        )
        clear = True
        for i, sample in enumerate(samples, start=-backward):
            volumes = sample["overlap_mm3"]
            distance = float(i * step)
            if i == -backward:
                distance = -reverse
            elif i == forward:
                distance = request["travel_mm"]
            require(
                set(volumes) == set(fixed)
                and type(sample["mm"]) in (float, int)
                and sample["mm"] == distance,
                "Missing motion sample or obstacle.",
            )
            for v in volumes.values():
                if type(v) not in (float, int) or not 0 <= v <= 1e-4:
                    clear = False
        if result["passed"] is True:
            require(
                clear and not result["inconclusive_mm"] and result["first_blocked_mm"] is None,
                "Invalid motion summary.",
            )
        if fit_review is not None:
            report = measure_fit(
                fit_review,
                request["probes"],
                result.pop("probe_samples", None),
                samples[backward],
                fixed,
            )
            report["passed"] = result["passed"] = result["passed"] is True and report["passed"]
            result["fit_review"] = report
        if result["passed"] is True:
            job["motion"] = {"run": run, "fingerprints": fingerprints(parts)}
            result = dict(result, review=self.new_review(job))
        if fit_review is not None:
            fit_review_page(self, job_id, result, moving, fixed, fit_review.section_mm)
        return dict(result, job_id=job_id)

    @contextmanager
    def live_check(self, job_id):
        """Retire stale reviews without retrying a write or switching targets."""
        try:
            yield
        except ValueError as exc:
            self.jobs.pop(job_id, None)
            raise ValueError(
                f"{exc} Inspect the intended project, repeat checks and review the design again."
            ) from exc

    async def recheck(self, job_id, checks, when):
        with self.live_check(job_id):
            current = await self.request("check", ids=list(checks))
            valid_report(current["parts"], checks)
            require(
                current["passed"] is True
                and all(p["passed"] for p in current["parts"].values())
                and fingerprints(current["parts"]) == checks,
                f"Parts changed {when}.",
            )

    async def export(
        self,
        job_id,
        folder,
        profile_axes=None,
        load_axes=None,
        build_axes=None,
        wall_bends=None,
        *,
        approved_revision=None,
        color_plates=None,
    ):
        import tempfile

        from .. import handoff
        from ..plates import validate_layout
        from ..process import PRINT_DEFAULTS
        from ..studio import make_project
        from .bed import AXES
        from .orientation import orient
        from .stl import output_path

        job = self.job(job_id)
        parts = job["parts"]
        options = {}
        if color_plates is not None:
            options["color_plates"] = validate_layout(color_plates, job["exports"])
        profile_axes = profile_axes or {}
        load_axes = load_axes or {}
        build_axes = build_axes or {}
        wall_bends = wall_bends or {}
        require(wall_bends.keys() <= parts.keys(), "Specify bends only on exported part IDs.")
        for axes, allowed in (
            (profile_axes, AXES),
            (load_axes, AXES),
            (build_axes, set(AXES) | {"-X", "-Y", "-Z"}),
        ):
            require(
                axes.keys() <= parts.keys() and all(v in allowed for v in axes.values()),
                "Specify a valid world axis only for parts in the current export.",
            )
        checks = fingerprints(parts)
        requirements = self.required(job)
        if job.get("motion_requested") or requirements or any(p["slide"] for p in parts.values()):
            tested = job["motion"]
            require(
                tested and len(requirements) == 1 and tested["run"] == requirements[0]["run"],
                "A complete passing motion check is required.",
            )
            checks = tested["fingerprints"]
        review = job["review"]
        if review["review_required"] or approved_revision is not None:
            require(
                approved_revision == review["revision"],
                "Missing or stale approval. Present the latest design for review and obtain "
                "approval for this revision before exporting.",
            )
        root = Path(setting("OUTPUT") or "")
        require(
            root.is_absolute() and not str(root).startswith("\\\\"),
            "Configure an absolute local output folder.",
        )
        root.mkdir(parents=True, exist_ok=True)
        root = root.resolve()
        output_path(root, folder)
        ids = job["exports"]
        verified = []
        with tempfile.TemporaryDirectory(prefix=".staging-", dir=root) as tmp:
            batch = Path(tmp) / "batch"
            batch.mkdir()
            with self.live_check(job_id):
                data = await self.request("stage", ids=ids, expected=checks, directory=str(batch))
            require([rec["id"] for rec in data["files"]] == ids, "Incomplete file set.")
            require(
                {p.name for p in batch.iterdir()} == {f"part-{i}.stl" for i in ids},
                "Unexpected staged content.",
            )
            for rec in data["files"]:
                key = rec["id"]
                filename = f"part-{key}.stl"
                metrics = orient(
                    batch / filename,
                    parts[key],
                    profile_axes.get(key),
                    load=load_axes.get(key),
                    build=build_axes.get(key),
                )
                verified.append(dict(rec, **metrics, path=f"{folder}/{filename}"))
            if evidence := current.get():
                evidence.oriented(sorted(batch.glob("*.stl")))
            # Studio runs in a worker. Keep all Lab calls on the owning event loop
            # under the existing session lock, including on a seam retry.
            loop = asyncio.get_running_loop()
            stls = {}

            def before_slice():
                check_cancelled()
                if not stls:
                    stls.update({p.name: handoff.digest(p) for p in batch.glob("*.stl")})
                check = self.recheck(job_id, checks, "before slicing")
                asyncio.run_coroutine_threadsafe(check, loop).result()

            def prepare():
                project = make_project(
                    batch, folder, verified, parts, wall_bends, before_slice=before_slice, **options
                )
                staged = None
                if project["status"] == "sliced":
                    staged = handoff.stage(
                        batch, folder, job_id, review, approved_revision, verified, project, stls
                    )
                return project, staged

            # A cancelled call must leave staging in place until Studio exits.
            stop = threading.Event()
            token = cancelled.set(stop)
            worker = asyncio.create_task(asyncio.to_thread(prepare))
            try:
                project, staged = await asyncio.shield(worker)
            except OSError:
                raise ValueError(
                    "Could not stage the export handoff. Check local output."
                ) from None
            except asyncio.CancelledError:
                stop.set()
                await asyncio.gather(worker, return_exceptions=True)
                raise
            finally:
                cancelled.reset(token)
            if project["status"] == "sliced":
                # Blender remains interactive while Studio works. Include every
                # tested obstacle, even those outside the exported batch.
                await self.recheck(job_id, checks, "while slicing")
            try:
                if staged is not None:
                    require(staged == handoff.inventory(batch), "Handoff changed before release.")
                await self.confirm()
                batch.rename(output_path(root, folder))
            except OSError:
                raise ValueError(
                    "Could not release the export handoff. Check local output."
                ) from None
        return {
            "job_id": job_id,
            "review": dict(review, export_ids=list(ids)),
            "approved_revision": approved_revision,
            "files": verified,
            "slicer_defaults": PRINT_DEFAULTS.copy(),
            "studio_project": project,
        }
