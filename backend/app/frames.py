"""Offline single-inheritance frames over FitRoom's validated catalog."""
import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from .catalog import Product, SOURCE, Text, load_catalog

TAXONOMY = Path(__file__).with_name("frame_taxonomy.json")
DEFAULT_OVERLAY = Path.home() / ".fitroom-ai" / "frames.sqlite3"

EXPERT = {
    "styling_note": TypeAdapter(Annotated[Text, Field(max_length=500)] | None),
    "accent_candidate": TypeAdapter(bool),
}
CLASS_SLOTS = {**EXPERT, "outfit_role": TypeAdapter(Literal["верх","низ","верхний слой","обувь","дополнение"])}
SLOTS = {**CLASS_SLOTS, **{key: TypeAdapter(field.rebuild_annotation()) for key, field in Product.model_fields.items()}}


class FrameError(ValueError):
    pass


def checked(adapters, slot, value):
    if slot not in adapters:
        raise FrameError(f"Недопустимый слот: {slot}")
    try:
        return adapters[slot].validate_python(value, strict=True)
    except ValueError as exc:
        raise FrameError(f"Недопустимое значение слота {slot}: {value!r}") from exc


class Prototype(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^class:[a-z][a-z0-9_]*$")
    name: Text
    parent: str | None = None
    catalog_noun: Text | None = None
    slots: dict[str, object] = Field(default_factory=dict)


class Taxonomy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: Literal[1]
    prototypes: list[Prototype] = Field(min_length=1)


@dataclass(frozen=True)
class Frame:
    id: str
    name: str
    kind: Literal["prototype","instance"]
    parent: str | None

    @property
    def relation(self):
        if self.parent is not None:
            return "instance-of" if self.kind == "instance" else "is-a"
        return None


@dataclass(frozen=True)
class SlotValue:
    value: object
    source: str
    layer: Literal["catalog","taxonomy","overlay"]


class FrameSystem:
    def __init__(self, overlay=DEFAULT_OVERLAY, *, taxonomy=TAXONOMY, catalog=SOURCE):
        self.overlay = Path(overlay).resolve()
        if self.overlay in (Path(catalog).resolve(), Path(taxonomy).resolve()):
            raise FrameError("Overlay должен быть отдельным файлом")
        spec = Taxonomy.model_validate_json(Path(taxonomy).read_bytes())
        self.taxonomy_version = spec.version
        self._frames = {}
        self._base = {}
        subclasses = {}
        for proto in spec.prototypes:
            slots = {k: checked(CLASS_SLOTS,k,v) for k,v in proto.slots.items()}
            self._add(Frame(proto.id,proto.name,"prototype",proto.parent),slots)
            if proto.catalog_noun:
                key = (proto.parent,proto.catalog_noun.casefold())
                if key in subclasses:
                    raise FrameError(f"Неоднозначная подкатегория: {key}")
                subclasses[key] = proto.id
        for frame_id in self._frames:
            self.parents(frame_id)  # Validate even branches without products.
        if sum(frame.parent is None for frame in self._frames.values()) != 1:
            raise FrameError("Требуется один корневой прототип")
        for p in load_catalog(Path(catalog)):
            category = f"class:{p.category}"
            self.frame(category)
            parent = subclasses.get((category,p.name.split()[0].casefold()),category)
            self._add(Frame(p.id,p.name,"instance",parent),p.model_dump(exclude_unset=True))
        self.reload()

    def _add(self, frame, slots):
        if frame.id in self._frames:
            raise FrameError(f"Повтор идентификатора: {frame.id}")
        self._frames[frame.id] = frame
        self._base[frame.id] = slots

    def frame(self, frame_id):
        try:
            return self._frames[frame_id]
        except KeyError as exc:
            raise FrameError(f"Неизвестный фрейм: {frame_id}") from exc

    def parents(self, frame_id):
        node = self.frame(frame_id)
        result = []
        seen = {frame_id}
        while node.parent is not None:
            node = self.frame(node.parent)
            if node.id in seen:
                raise FrameError(f"Циклическое наследование: {node.id}")
            seen.add(node.id)
            result.append(node)
        return result

    def relations(self):
        return [(f.id,f.relation,f.parent) for f in self._frames.values() if f.parent is not None]

    def own(self, frame_id):
        frame = self.frame(frame_id)
        layer = "catalog" if frame.kind == "instance" else "taxonomy"
        slots = {k: SlotValue(deepcopy(v),frame_id,layer) for k,v in self._base[frame_id].items()}
        slots.update({k: SlotValue(v,frame_id,"overlay") for k,v in self._edits.get(frame_id,{}).items()})
        return slots

    def effective(self, frame_id):
        result = {}
        for ancestor in reversed(self.parents(frame_id)):
            result.update(self.own(ancestor.id))
        result.update(self.own(frame_id))
        return result

    def slot(self, frame_id, name):
        if name not in SLOTS:
            raise FrameError(f"Неизвестный слот: {name}")
        return self.effective(frame_id).get(name)

    def search(self, text="", *, where=None, own_only=False):
        conditions = {k: checked(SLOTS,k,v) for k,v in (where or {}).items()}
        text = text.casefold()
        result = []
        for f in self._frames.values():
            if text not in f.id.casefold() and text not in f.name.casefold():
                continue
            if conditions:
                slots = self.own(f.id) if own_only else self.effective(f.id)
                if not all(k in slots and slots[k].value == v for k,v in conditions.items()):
                    continue
            result.append(f)
        return result

    def _read(self, db):
        version = db.execute("SELECT version, taxonomy FROM metadata").fetchall()
        if version != [(1,self.taxonomy_version)]:
            raise FrameError(f"Несовместимая версия overlay: {version!r}")
        edits = {}
        for fid, key, raw in db.execute("SELECT frame, slot, value FROM overrides"):
            self.frame(fid)
            local = edits.setdefault(fid,{})
            if key in local:
                raise FrameError(f"Повтор слота в overlay: {fid}.{key}")
            local[key] = checked(EXPERT,key,json.loads(raw))
        return edits

    def reload(self):
        if not self.overlay.exists():
            self._edits = {}
            return
        try:
            with closing(sqlite3.connect(self.overlay.as_uri()+"?mode=ro",uri=True)) as db:
                db.execute("BEGIN")
                edits = self._read(db)
            self._edits = edits
        except (sqlite3.Error, ValueError, TypeError) as exc:
            raise FrameError(f"Невозможно прочитать overlay {self.overlay}: {exc}") from exc

    def set_slot(self, frame_id, slot, value):
        self._write(frame_id,slot,checked(EXPERT,slot,value),reset=False)

    def reset_slot(self, frame_id, slot):
        if slot not in EXPERT:
            raise FrameError(f"Недопустимый слот: {slot}")
        self._write(frame_id,slot,None,reset=True)

    def _write(self, frame_id, slot, value, *, reset):
        self.frame(frame_id)
        self.overlay.parent.mkdir(parents=True,exist_ok=True)
        creating = not self.overlay.exists()
        try:
            with closing(sqlite3.connect(self.overlay)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if creating and not db.execute("SELECT name FROM sqlite_master").fetchone():
                    db.execute("CREATE TABLE metadata(version INTEGER NOT NULL, taxonomy INTEGER NOT NULL)")
                    db.execute("INSERT INTO metadata VALUES (1,?)",(self.taxonomy_version,))
                    db.execute("CREATE TABLE overrides(frame TEXT NOT NULL, slot TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(frame,slot))")
                self._read(db)  # Never repair or replace invalid data as a side effect of editing.
                if reset:
                    db.execute("DELETE FROM overrides WHERE frame=? AND slot=?",(frame_id,slot))
                else:
                    db.execute("INSERT OR REPLACE INTO overrides VALUES (?,?,?)",
                               (frame_id,slot,json.dumps(value,ensure_ascii=False)))
                edits = self._read(db)
            self._edits = edits
        except (sqlite3.Error, ValueError, TypeError) as exc:
            raise FrameError(f"Не удалось изменить overlay {self.overlay}: {exc}") from exc
