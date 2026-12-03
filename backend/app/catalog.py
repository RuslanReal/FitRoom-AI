"""Validated offline catalog and text projection for the stylist."""
import csv
import io
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator

SOURCE = Path(__file__).resolve().parents[2] / "shared/catalog/products.json"
Text = Annotated[str, StringConstraints(min_length=1, pattern=r"^\S(.*\S)?$")]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
Tags = Annotated[list[Text], Field(min_length=1)]


class Product(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: Identifier
    name: Text
    description: Text
    category: Literal["tops", "shirts", "sweatshirts", "bottoms", "outerwear", "shoes", "accessories"]
    price: int = Field(ge=0, le=2147483647)
    currency: Literal["KZT"]
    gender: Literal["мужской", "женский", "унисекс", "не указан"]
    colors: Tags
    sizes: list[Text]
    sizeMode: Literal["select", "none", "unknown"]
    initialSize: Text | None = None
    material: Text
    styles: Tags
    seasons: Tags
    purpose: Tags
    image: Identifier

    @model_validator(mode="after")
    def validate_options(self):
        if bool(self.sizes) != (self.sizeMode == "select") or self.initialSize and self.initialSize not in self.sizes:
            raise ValueError("invalid size selection")
        for options in (self.sizes, self.colors, self.styles, self.seasons, self.purpose):
            if len(set(options)) != len(options):
                raise ValueError("duplicate option")
        return self


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schemaVersion: int
    products: list[Product] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_catalog(self):
        if self.schemaVersion != 1 or len({p.id for p in self.products}) != len(self.products):
            raise ValueError("invalid schema version or duplicate product ID")
        return self


def load_catalog(path=SOURCE):
    try:
        return Catalog.model_validate_json(path.read_bytes()).products
    except (OSError, ValidationError) as exc:
        raise RuntimeError(f"Не удалось загрузить каталог: {path}") from exc


def compact_catalog(products):
    """Accept any candidate subset; exclude descriptions, filenames and UI settings."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter="|", lineterminator="\n")
    writer.writerow("ID название категория KZT пол цвет размеры материал стиль сезон назначение".split())
    for p in products:
        sizes = ",".join(p.sizes) or ("без размера" if p.sizeMode == "none" else "не указаны")
        writer.writerow([p.id, p.name, p.category, p.price, p.gender, ",".join(p.colors), sizes,
                         p.material, ",".join(p.styles), ",".join(p.seasons), ",".join(p.purpose)])
    return out.getvalue().rstrip("\n")
