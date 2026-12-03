from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Turn(InputModel):
    role: Literal["user", "assistant"]
    text: Message


Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48)]
Ids = Annotated[list[Tag], Field(max_length=50)]
Kind = Literal["consultation", "recommendation", "clarification", "no_match"]
Intent = Literal["create", "alternative", "replace", "extend", "accessories", "find", "compare",
                 "advice", "preferences", "budget", "clarify", "chat"]


Action = Literal["create", "restyle", "alternative", "replace", "extend", "accessories", "find", "compare",
                 "advice", "update", "clarify", "chat", "resume"]
Category = Literal["tops", "shirts", "sweatshirts", "bottoms", "outerwear", "shoes", "accessories"]


class SoftPreferences(InputModel):
    preferred_style: Tag | None = None
    preferred_colors: list[Tag] = Field(default_factory=list, max_length=8)
    disliked_colors: list[Tag] = Field(default_factory=list,max_length=8)
    preferred_ids: Ids = Field(default_factory=list)
    disliked_ids: Ids = Field(default_factory=list)
    preferred_fit: Literal["свободный","прямой","зауженный"] | None = None


class Preferences(SoftPreferences):
    gender: Literal["мужской", "женский", "унисекс"] | None = None
    excluded: Ids = Field(default_factory=list)


class SlotRequirement(InputModel):
    candidates: Ids
    color: Tag | None = None


class Selection(InputModel):
    slot_requirements: dict[Category, SlotRequirement] = Field(default_factory=dict)
    pinned_ids: Ids = Field(default_factory=list)
    budget: int | None = Field(None, ge=0, le=2147483647)
    budget_min: int | None = Field(None, ge=0, le=2147483647)
    category_limits: dict[Category, Annotated[int, Field(ge=0, le=2147483647)]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def ordered_range(self):
        if self.budget_min is not None and (self.budget is None or self.budget_min > self.budget):
            raise ValueError("invalid budget range")
        return self
    style: Tag | None = None
    season: Literal["лето", "зима", "осень", "весна"] | None = None
    occasion: Tag | None = None
    colors: list[Tag] = Field(default_factory=list, max_length=8)
    strict: list[Literal["season", "style", "colors"]] = Field(default_factory=list, max_length=3)
    categories: list[Category] = Field(default_factory=list, max_length=7)


class RecommendationState(InputModel):
    dialogue_recent: list[Annotated[list[Tag], Field(min_length=1,max_length=8)]] = Field(default_factory=list,max_length=8)
    last: Ids = Field(default_factory=list, max_length=8)
    recent: list[Annotated[list[Tag], Field(min_length=1, max_length=8)]] = Field(default_factory=list, max_length=8)
    intent: Intent | None = None
    pending: Action | None = None
    question: Message | None = None


class VisibleItem(InputModel):
    category: Category
    garment: Tag
    color: Tag


class VisualDescription(InputModel):
    garments: list[Category] = Field(max_length=7)
    colors: list[Tag] = Field(max_length=5)
    style: Tag | None = None
    silhouette: Tag | None = None
    occasion: Tag | None = None
    observations: list[VisibleItem] = Field(default_factory=list,max_length=7)


class Context(Preferences, Selection, RecommendationState):
    """Keep the contract-2 JSON flat, including fields present in pre-12.7.3 chats."""
    visual: VisualDescription | None = None


Relation = Literal["new", "continue", "side_question", "ambiguous"]
LocalId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", max_length=36)]


class Dialogue(SoftPreferences):
    recent_outfits: list[Annotated[list[Tag], Field(min_length=1,max_length=8)]] = Field(default_factory=list,max_length=8)
    question: Message | None = None


class TaskConstraints(Preferences, Selection):
    """Effective constraints of this task, including soft preferences for this look only."""


class TaskState(InputModel):
    task_id: LocalId
    type: Action
    goal: Message | None = None  # Legacy snapshots do not record the original goal.
    required_slots: list[Category] = Field(default_factory=list, max_length=7)
    target_slot: Category | None = None
    locked_ids: Ids = Field(default_factory=list)
    constraints: TaskConstraints = Field(default_factory=TaskConstraints)
    last_verified_ids: list[Tag] = Field(default_factory=list, max_length=8)
    recent: list[Annotated[list[Tag], Field(min_length=1, max_length=8)]] = Field(default_factory=list, max_length=8)
    photo_ref: LocalId | None = None
    photo_mode: Literal["assessment","complement","similar","unclear"] | None = None
    visual: VisualDescription | None = None
    status: Literal["active", "blocked", "awaiting_answer", "completed"] = "active"
    pending: Action | None = None
    reason_code: Literal["no_match", "clarification"] | None = None
    pending_operation: Message | None = None


class HarnessState(InputModel):
    version: Literal[2] = 2
    preferences: Preferences = Field(default_factory=Preferences)
    dialogue: Dialogue = Field(default_factory=Dialogue)
    task: TaskState | None = None


class StylistRequest(InputModel):
    message: Message
    context: Context = Field(default_factory=Context)
    history: list[Turn] = Field(default_factory=list, max_length=8)
    context_version: Literal[2] | None = None
    state: HarnessState | None = None
    photo_ref: LocalId | None = None

    @model_validator(mode="after")
    def negotiated(self):
        if (self.state or self.photo_ref) and self.context_version != 2:
            raise ValueError("context version required")
        if self.state and "context" in self.model_fields_set:
            raise ValueError("conflicting snapshots")
        return self

    @field_validator("history")
    @classmethod
    def completed_pairs(cls, turns):
        if len(turns) % 2 or any(
            turn.role != ("assistant" if index % 2 else "user") for index, turn in enumerate(turns)
        ):
            raise ValueError("History must contain completed user/assistant pairs")
        return turns


class PhotoRequest(StylistRequest):
    message: Message = "Оцени образ на фотографии."


class Item(InputModel):
    id: str
    name: str
    price: int


class Outfit(InputModel):
    items: list[Item]
    total: int
    remaining: int | None


class StylistReply(BaseModel):
    reply: str
    introduction: str = ""
    kind: Kind = "consultation"
    outfits: list[Outfit] = Field(default_factory=list)
    context: Context = Field(default_factory=Context)


class TaskReply(StylistReply):
    state: HarnessState
