"""The agent supplies landmarks from calibrated views. No client scripts or file paths."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e6, le=1e6)]
Point = tuple[Number, Number, Number]
ObjectID = Annotated[str, Field(pattern=r"^[0-9]{1,20}$")]
Control = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,47}$")]
View = Literal["front", "back", "right", "left", "top", "bottom", "three_quarter"]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Section(Spec):
    """Measure separate cross sections at a world coordinate, e.g. across the toes."""

    axis: Literal["X", "Y", "Z"]
    at_mm: Number


class Chain(Spec):
    """Consecutive world XYZ joints. Bones are name, name.2, name.3 etc."""

    name: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_.-]{0,39}$")]
    joints_mm: Annotated[list[Point], Field(min_length=2, max_length=33)]
    parent: Control | None = None


class Region(Spec):
    """An axis-aligned box in scene coordinates."""

    low_mm: Point
    high_mm: Point

    @model_validator(mode="after")
    def ordered(self):
        if any(lo >= hi for lo, hi in zip(self.low_mm, self.high_mm)):
            raise ValueError("Specify positive box extents.")
        return self


class Binding(Spec):
    """Pin a rigid object or the vertices in a rest box to one control."""

    model_id: ObjectID
    bone: Control
    region: Region | None = None


class Contact(Spec):
    """Test the portion of the surface controlled by bone against a prop."""

    bone: Control
    prop_id: ObjectID


class Turn(Spec):
    bone: Control
    axis: Point
    degrees: Annotated[float, Field(strict=True, ge=-360, le=360)]
    until_contact: Control | None = Field(
        default=None, description="Stop at first contact for this bone or descendant with its prop."
    )

    @model_validator(mode="after")
    def nonzero(self):
        if not any(self.axis):
            raise ValueError("Give a world rotation axis.")
        return self


class Reach(Spec):
    bone: Control
    tip_mm: Point
    bend_toward_mm: Point | None = Field(
        default=None,
        description="With chain_length=2, a world point on the preferred elbow or knee side.",
    )
    chain_length: Annotated[int, Field(strict=True, ge=1, le=32)] = 1


class Shift(Spec):
    bone: Control
    shift_mm: Point


Chains = Annotated[list[Chain], Field(max_length=96)]
Contacts = Annotated[list[Contact], Field(max_length=60)]
Clearances = Annotated[list[Region], Field(max_length=16)]
Moves = Annotated[list[Turn | Reach | Shift], Field(min_length=1, max_length=96)]
