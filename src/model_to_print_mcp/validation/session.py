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
from .features import analyze
from .supports import attach, targets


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


WRITE_ACTIONS = ("create", "stage", "make_parts", "model_supports", "rig_model", "pose_model")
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
        self.assembly_parts = set()
        self.temporary = {}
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
                "Write outcome unknown. Do not retry. "
                if action in WRITE_ACTIONS
                else ""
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
        if plan := job.get("assembly"):
            job["review"]["assembly"] = plan["plan"]
        if job.get("supports"):
            job["review"]["supports"] = job["supports"]
        return dict(job["review"], export_ids=list(job["exports"]))

    async def prepare_supports(self, job, axes, layer):
        specs = {}
        for key, part in job["parts"].items():
            points = job["requested"].get(key, [])
            possible = part.get("overhang_axes", [])
            if not points and (not possible or (key in axes and axes[key] not in possible)):
                continue
            data = await self.request("feature_mesh", part=key)
            require(
                data["part"]["fingerprint"] == part["fingerprint"],
                "Part changed. Repeat the mesh check.",
            )
            spec = await asyncio.to_thread(
                targets, part, data["geometry"], axes.get(key), points, layer, job["bridge_mm"]
            )
            if spec["regions"] or points:
                specs[key] = spec
        job["supports"] = {}
        target = self.scene["target_id"]
        previous = {
            k: v for key in job["parts"] for k, v in self.temporary.get((target, key), {}).items()
        }
        if not specs and not previous:
            return
        result = await self.request(
            "model_supports", expected=fingerprints(job["parts"]), plans=specs, previous=previous
        )
        if "unresolved" in result:
            return result["unresolved"]
        plans = result["plans"]
        require(plans.keys() == specs.keys(), "Incomplete support review.")
        for key, plan in plans.items():
            require(
                plan["build_axis"] == specs[key]["build_axis"]
                and plan["layer_mm"] == layer
                and (not specs[key]["requested"] or plan["posts"]),
                "Missing support or changed print pose.",
            )
            if plan["posts"]:
                self.review_parts.add((self.scene["target_id"], key))
        job["supports"] = plans
        for key in job["parts"]:
            self.temporary[target, key] = {
                p["id"]: p["fingerprint"] for p in plans.get(key, {}).get("posts", [])
            }

    async def check(
        self,
        target_id,
        ids,
        *,
        review_required=False,
        build_axes=None,
        support_points_mm=None,
        layer_mm=0.2,
        bridge_mm=10,
        mesh_only=False,
    ):
        self.target(target_id)
        axes, points = build_axes or {}, support_points_mm or {}
        require(
            (axes.keys() | points.keys()) <= set(ids), "Choose support targets on checked parts."
        )
        require(
            not mesh_only or not (axes or points), "Choose a print check for support placement."
        )
        if review_required:
            self.review_parts.update((target_id, i) for i in ids)
        for k, j in list(self.jobs.items()):
            if set(j["parts"]).intersection(ids) or set(
                (j.get("assembly") or {}).get("fingerprints", {})
            ).intersection(ids):
                self.jobs.pop(k)
        report = await self.request("check", ids=ids, assess=not mesh_only)
        parts = report["parts"]
        valid_report(parts, ids)
        require(
            isinstance(report["passed"], bool)
            and report["passed"] == all(p["passed"] for p in parts.values()),
            "Inconsistent mesh report.",
        )
        if not report["passed"]:
            return dict(report, job_id=None)
        assembly_required = any(
            p.get("assembly") or (target_id, i) in self.assembly_parts for i, p in parts.items()
        )
        if assembly_required:
            self.review_parts.update((target_id, i) for i in ids)
        if mesh_only:
            return dict(report, job_id=None)
        job = {
            "parts": parts,
            "exports": ids,
            "motion": None,
            "assembly_required": assembly_required,
            "axes": axes,
            "requested": points,
            "bridge_mm": bridge_mm,
        }
        if not assembly_required and (problem := await self.prepare_supports(job, axes, layer_mm)):
            return dict(report, passed=False, job_id=None, unresolved=problem)
        key = uuid4().hex
        self.jobs[key] = job
        return dict(
            report,
            job_id=key,
            review=self.new_review(self.jobs[key]),
            assembly_required=assembly_required,
        )

    async def features(self, target_id, ids, layer_mm, axes=None, expected=None):
        self.target(target_id)
        require(len(set(ids)) == len(ids), "Use distinct parts.")
        result = {}
        for key in ids:
            data = await self.request("feature_mesh", part=key)
            part = data["part"]
            valid_report({key: part}, [key])
            require(
                expected is None or expected[key] == part["fingerprint"],
                "Part changed during analysis. Recheck the design.",
            )
            report = await asyncio.to_thread(
                analyze, part, data["geometry"], layer_mm, (axes or {}).get(key)
            )
            result[key] = dict(part, **report)
        return result

    async def character(self, action, target_id, **kwargs):
        self.target(target_id)
        if action in ("rig_model", "pose_model"):
            recovery = self.state / "recovery"
            recovery.mkdir(exist_ok=True)
            kwargs["recovery"] = str(recovery)
        result = await self.request(action, **kwargs)
        if action == "inspect_pose":
            pictures = result.pop("_pictures")
            evidence = current.get()
            result["views"] = []
            for i, picture in enumerate(pictures):
                evidence.views[f"character_{i}"] = picture
                result["views"].append(
                    {k: v for k, v in picture.items() if k not in ("rgb", "guides")}
                )
        else:
            if not (
                result.get("controls") and result.get("pose_revision") and result.get("model_ids")
            ):
                self.jobs.clear()
                raise ValueError("Incomplete pose result. Inspect before making another edit.")
            # A bone may influence more than the mesh selected on inspection.
            changed = set(result["model_ids"])
            for key, job in list(self.jobs.items()):
                participants = set(job["parts"])
                for check in ("motion", "assembly"):
                    participants.update((job.get(check) or {}).get("fingerprints", {}))
                if changed & participants:
                    self.jobs.pop(key)
        return result

    async def make_parts(self, target_id, sources, blanks, cuts, joints, collection, authorized):
        self.target(target_id)
        require(not sources or authorized, "Ask before restructuring an existing design.")
        require(sources or blanks, "Specify live sources or new solids.")
        require(len(sources) + len(blanks) + len(cuts) <= 32, "At most 32 output parts.")
        if sources:
            require(
                not self.required(
                    {"parts": {p["id"]: p for p in self.scene["objects"] if p["id"] in sources}}
                ),
                "Keep parts with required motion tests in their original job.",
            )
        recovery = self.state / "recovery"
        recovery.mkdir(exist_ok=True)
        result = await self.request(
            "make_parts",
            recovery=str(recovery),
            collection=collection,
            sources=sources,
            blanks=blanks,
            cuts=cuts,
            joints=joints,
        )
        ids = list(result["piece_ids"].values())
        valid_report(result["parts"], ids)
        require(
            len(ids) == len(sources) + len(blanks) + len(cuts)
            and all(p["passed"] and p["assembly"] for p in result["parts"].values()),
            "Incomplete parts result. Inspect before another change.",
        )
        for key, old in list(self.jobs.items()):
            if set(old["parts"]).intersection(sources):
                self.jobs.pop(key)
        return result

    async def assembly(self, job_id, base, steps, fixed, build_axes, passage, layer_mm):
        job = self.job(job_id)
        job["assembly_required"] = True
        job["assembly"] = None
        build_axes = {**job["axes"], **build_axes}
        ids = job["exports"]
        target = self.scene["target_id"]
        self.assembly_parts.update((target, i) for i in ids)
        self.review_parts.update((target, i) for i in ids)
        order = [base, *(s["part"] for s in steps)]
        require(
            len(order) == len(ids) and set(order) == set(ids),
            "Install every exported piece exactly once, including the base.",
        )
        participants = [*ids, *fixed]
        require(
            len(set(participants)) == len(participants) and build_axes.keys() <= set(ids),
            "Fixed obstacles must be distinct from the assembly. Check print axis IDs.",
        )
        checked = await self.request("check", ids=participants)
        parts = checked["parts"]
        valid_report(parts, participants)
        expected = fingerprints(parts)
        require(
            checked["passed"]
            and all(expected[k] == v["fingerprint"] for k, v in job["parts"].items()),
            "Changed or invalid assembly. Check meshes again.",
        )
        report = await self.request(
            "check_installation",
            expected=expected,
            exports=ids,
            base=base,
            steps=steps,
            fixed=fixed,
            passage=passage,
        )
        valid_report(report["parts"], participants)
        require(
            fingerprints(report["parts"]) == expected
            and [s["part"] for s in report["steps"]] == order[1:],
            "Incomplete or stale installation evidence.",
        )
        if not report["passed"]:
            return dict(report, job_id=job_id)
        require(
            not report["seated_conflicts"]
            and all(r["passed"] is True for r in report["steps"] + report["joints"])
            and (passage is None or report["passage"]["passed"] is True),
            "Inconsistent assembly report.",
        )
        features = await self.features(target, ids, layer_mm, build_axes, expected)
        for k, part in features.items():
            report["parts"][k]["print_pose"] = dict(
                build_axis=part["build_axis"], **part["poses"][part["build_axis"]]
            )
        plan = {
            "base": base,
            "steps": steps,
            "fixed": fixed,
            "passage": passage,
            "layer_mm": layer_mm,
            "build_axes": {k: p["build_axis"] for k, p in features.items()},
        }
        if problem := await self.prepare_supports(job, plan["build_axes"], layer_mm):
            return dict(report, passed=False, job_id=job_id, unresolved=problem)
        job["assembly"] = {"plan": plan, "fingerprints": expected}
        return dict(report, job_id=job_id, review=self.new_review(job))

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

    async def recheck(self, job_id, checks, when, *, material_fingerprint=None):
        with self.live_check(job_id):
            current = await self.request("check", ids=list(checks))
            valid_report(current["parts"], checks)
            require(
                current["passed"] is True
                and all(p["passed"] for p in current["parts"].values())
                and fingerprints(current["parts"]) == checks,
                f"Parts changed {when}.",
            )
            if material_fingerprint is not None:
                (key,) = self.job(job_id)["exports"]
                require(
                    current["parts"][key].get("material_fingerprint") == material_fingerprint,
                    f"Face materials changed {when}.",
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
        face_colors=None,
    ):
        import tempfile

        from .. import handoff
        from ..face_colors import PaintedPart, validate_colors
        from ..plates import validate_layout
        from ..process import BLENDER_DEFAULTS
        from ..studio import make_project
        from .bed import AXES
        from .orientation import orient
        from .stl import output_path

        job = self.job(job_id)
        parts = job["parts"]
        options = {"blender": True}
        stage_options = {}
        if face_colors is not None:
            require(color_plates is None, "Choose either face colors or color plates.")
            colors = validate_colors(face_colors, parts)
            (key,) = parts
            stage_options["material_fingerprint"] = parts[key]["material_fingerprint"]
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
        if job.get("assembly_required"):
            plan = job.get("assembly")
            require(plan, "Run a complete passing check_assembly before export.")
            poses = plan["plan"]["build_axes"]
            require(
                all(poses[k] == v for k, v in build_axes.items()),
                "Print pose changed. Repeat assembly review and approval.",
            )
            build_axes = poses
            checks.update(plan["fingerprints"])
        else:
            require(
                all(build_axes.get(k, v) == v for k, v in job["axes"].items()),
                "Print pose changed. Repeat check_mesh with the new build_axes.",
            )
            build_axes = {**job["axes"], **build_axes}
        plans = job.get("supports", {})
        posts = {}
        for k, plan in plans.items():
            axis = plan["build_axis"]
            require(
                build_axes.get(k, axis) == axis,
                "Print pose changed. Repeat support assessment and approval.",
            )
            build_axes[k] = axis
            for post in plan["posts"]:
                require(
                    post["id"] not in checks and post["id"] not in posts,
                    "Temporary supports must be distinct from permanent parts.",
                )
                posts[post["id"]] = post
        checks.update(fingerprints(posts))
        for k, axis in build_axes.items():
            require(
                k in plans or axis not in parts[k].get("overhang_axes", []),
                "New overhangs. Repeat check_mesh with the intended build_axes.",
            )
        requirements = self.required(job)
        if job.get("motion_requested") or requirements or any(p["slide"] for p in parts.values()):
            tested = job["motion"]
            require(
                tested and len(requirements) == 1 and tested["run"] == requirements[0]["run"],
                "A complete passing motion check is required.",
            )
            require(
                all(k not in checks or checks[k] == v for k, v in tested["fingerprints"].items()),
                "Motion and assembly used different geometry. Recheck both.",
            )
            checks.update(tested["fingerprints"])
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
            staged_ids = [*ids, *posts]
            with self.live_check(job_id):
                data = await self.request(
                    "stage",
                    ids=staged_ids,
                    expected=checks,
                    directory=str(batch),
                    **stage_options,
                    **({"temporary": list(posts)} if posts else {}),
                )
            require([rec["id"] for rec in data["files"]] == staged_ids, "Incomplete file set.")
            require(
                {p.name for p in batch.iterdir()} == {f"part-{i}.stl" for i in staged_ids},
                "Unexpected staged content.",
            )
            for rec in data["files"][: len(ids)]:
                key = rec["id"]
                filename = f"part-{key}.stl"
                metrics = orient(
                    batch / filename,
                    parts[key],
                    profile_axes.get(key),
                    load=load_axes.get(key),
                    build=build_axes.get(key),
                )
                axis = metrics["orientation"]["build_axis"]
                require(
                    key in plans or axis not in parts[key].get("overhang_axes", []),
                    "Recheck supports with the selected build_axes before export.",
                )
                if key in plans:
                    attach(
                        batch / filename,
                        parts[key],
                        plans[key],
                        metrics,
                        rec.get("face_slots"),
                        colors[0].material_slot if face_colors else None,
                    )
                if face_colors is not None:
                    options["paint"] = PaintedPart.from_stl(
                        batch / filename, colors, rec.pop("face_slots", None)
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
                check = self.recheck(job_id, checks, "before slicing", **stage_options)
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
                await self.recheck(job_id, checks, "while slicing", **stage_options)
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
            "slicer_defaults": BLENDER_DEFAULTS.copy(),
            "studio_project": project,
        }
