"""Data passed across the live parts boundary. All dimensions are in world mm."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Axis = Literal["X", "-X", "Y", "-Y", "Z", "-Z"]
Millimeters = Annotated[float, Field(gt=0, le=10000, allow_inf_nan=False)]
Coordinate = Annotated[float, Field(ge=-100000, le=100000, allow_inf_nan=False)]
Point = tuple[Coordinate, Coordinate, Coordinate]
PartName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")]
ObjectID = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,20}$")]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Spec):
    """Closed XY outline (no repeated endpoint) extruded along local Z, then rotated."""

    outline_mm: list[tuple[Coordinate, Coordinate]] = Field(min_length=3, max_length=128)
    depth_mm: Millimeters
    origin_mm: Point = (0, 0, 0)
    rotation_deg: Point = (0, 0, 0)


class Blank(Spec):
    name: PartName
    solid: Profile
    add: list[Profile] = Field(default_factory=list, max_length=16)
    subtract: list[Profile] = Field(default_factory=list, max_length=16)


class Cut(Spec):
    source: str
    name: PartName
    volume: Profile
    trim_insert: list[Profile] = Field(default_factory=list, max_length=16)


class Joint(Spec):
    """Origin on the male face. Axis points into socket. Side points toward snap lip."""

    kind: Literal["peg", "seat", "slide", "snap"]
    male: str
    female: str
    origin_mm: Point
    axis: Axis
    side: Axis
    width_mm: Millimeters
    breadth_mm: Millimeters | None = None
    depth_mm: Millimeters
    gap_mm: Millimeters
    keeper: str | None = None
    hook_mm: Millimeters | None = None
    release_mm: Millimeters | None = None

    @model_validator(mode="after")
    def validate_geometry(self) -> Self:
        if self.side[-1] == self.axis[-1] or self.male == self.female:
            raise ValueError("Use perpendicular axes and two distinct parts.")
        if self.kind == "slide":
            if not self.keeper or self.keeper in (self.male, self.female):
                raise ValueError("A captured slide needs a distinct keeper installed later.")
        elif self.keeper is not None:
            raise ValueError("Only captured slides have a keeper.")
        if self.kind == "snap":
            if not self.hook_mm or self.hook_mm <= self.gap_mm:
                raise ValueError("A snap hook must extend beyond the clearance.")
            if self.gap_mm >= self.depth_mm / 5:
                raise ValueError("Leave a lip behind the catch.")
        elif self.hook_mm is not None or self.release_mm is not None:
            raise ValueError("Only snap joints have a hook and release port.")
        return self


class Passage(Spec):
    """Sample a spherical clearance envelope along a supplied centerline."""

    centers_mm: list[Point] = Field(min_length=2, max_length=64)
    diameter_mm: Millimeters
    step_mm: Millimeters = 1


class Installation(Spec):
    part: ObjectID
    axis: Axis
    step_mm: Millimeters = 1
    access: Passage | None = None
