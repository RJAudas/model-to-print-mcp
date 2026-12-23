"""Session policy and a private journal of required motion checks."""
import asyncio
import json
import os
from pathlib import Path
from contextlib import asynccontextmanager
from uuid import uuid4

from filelock import FileLock, Timeout


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def valid_report(parts, ids):
    require(isinstance(parts, dict) and set(parts)==set(ids), "Incomplete mesh response.")
    for i,r in parts.items():
        require(r["id"]==i and isinstance(r["passed"],bool) and r["fingerprint"]
                and len(r["bounds_mm"])==2 and len(r["dimensions_mm"])==3
                and r["triangles"]>=0, "Invalid mesh report.")


def fingerprints(parts):
    return {k:v["fingerprint"] for k,v in parts.items()}


class Session:
    def __init__(self,lab):
        self.lab=lab
        self.gate=asyncio.Lock()
        self.scene=None
        self.jobs={}
        self.state=Path(os.environ.get("BLENDER_PRINT_STATE",
            Path.home()/".blender-print-mcp")).resolve()
        self.state.mkdir(parents=True,exist_ok=True)
        self.lock=FileLock(str(self.state/("bridge-"+os.getenv("BLENDER_MCP_PORT","9876")+".lock")))

    @asynccontextmanager
    async def serial(self):
        async with self.gate:
            try:
                with self.lock.acquire(timeout=0):
                    yield
            except Timeout as exc:
                raise ValueError("Another operation is using this Blender instance.") from exc

    async def request(self,action,**args):
        try:
            if action!="inspect":
                require(self.scene,"Inspect the scene first.")
                args["target"]=self.scene["target_id"]
            return await self.lab.call(action,**args)
        except ValueError:
            raise
        except BaseException as exc:
            self.scene=None
            self.jobs.clear()
            if isinstance(exc,asyncio.CancelledError):
                raise
            status="Write outcome unknown. Do not retry. " if action in ("create","stage") else ""
            raise RuntimeError(status+"Check Lab and inspect again. "+str(exc)) from exc

    async def inspect(self):
        result=await self.request("inspect")
        required={"pid","target_id","file","scene","scene_key","scale","objects","count","blender"}
        require(required<=result.keys() and result["count"]==len(result["objects"]),
                "Invalid inspection response.")
        if not self.scene or self.scene["target_id"]!=result["target_id"]:
            self.jobs.clear()
        self.scene=result
        return result

    def target(self,target_id):
        require(self.scene and self.scene["target_id"]==target_id, "Inspect the correct scene first.")

    def job(self,key):
        require(self.scene and key in self.jobs,"No current job. Inspect and check the parts again.")
        return self.jobs[key]

    async def check(self,target_id,ids):
        self.target(target_id)
        for k,j in list(self.jobs.items()):
            if set(j["parts"]).intersection(ids):
                self.jobs.pop(k)
        report=await self.request("check",ids=ids)
        parts=report["parts"]
        valid_report(parts,ids)
        require(isinstance(report["passed"],bool) and report["passed"]==all(
            p["passed"] for p in parts.values()), "Inconsistent mesh report.")
        if not report["passed"]:
            return dict(report,job_id=None)
        key=uuid4().hex
        self.jobs[key]={"parts":parts,"exports":ids,"motion":None}
        return dict(report,job_id=key)
