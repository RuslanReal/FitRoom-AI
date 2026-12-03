"""Keep catalog evidence and model-selected styling techniques separate from monetary facts."""
import re
from typing import Literal

Technique = Literal["palette", "texture", "occasion", "layering", "silhouette"]
NEUTRALS = {"белый","чёрный","серый","графитовый","молочный","кремовый","бежевый","песочный"}


def fit_in(text):
    for stem, label in (("oversize|оверсайз|свободн","свободный"),("зауж","зауженный"),("прям","прямой")):
        if re.search(stem,text,re.I):
            return label


def observed_name(observation):
    noun, color = observation.garment, observation.color
    if color.endswith(("ый","ой","ий")):
        soft = color.endswith("ний")
        if noun in ("худи","поло","пальто"):
            color = color[:-2] + ("ее" if color.endswith("ий") else "ое")
        elif noun in ("футболка","рубашка","куртка","сумка"):
            color = color[:-2] + ("яя" if soft else "ая")
        elif noun in ("брюки","джинсы","шорты","кеды","ботинки","кроссовки"):
            color = color[:-2] + ("ие" if color.endswith("ий") else "ые")
    return f"{color} {noun}"


def photo_pairing(visual, item, known_colors):
    labels = {"tops":"верх","shirts":"рубашка","sweatshirts":"худи или свитшот",
              "bottoms":"низ","outerwear":"верхняя одежда","shoes":"обувь","accessories":"аксессуар"}
    names = {"футболка","поло","рубашка","худи","свитшот","брюки","джинсы","шорты","куртка",
             "пальто","кеды","ботинки","кроссовки","рюкзак","сумка"}
    colors = (known_colors | {"тёмный","светлый"}) - {"не указан"}
    observed = {o.category:o for o in visual.observations if o.category in visual.garments
                and o.garment in names and o.color in colors}
    garments = ", ".join(observed_name(observed[c]) if c in observed else labels[c] for c in visual.garments)
    shades = list(dict.fromkeys([s for s in visual.colors if s in colors]+[o.color for o in observed.values()]))
    detail = f"; оттенки: {', '.join(shades)}" if shades else ""
    lead = f"На фото — {garments}{detail if not observed else ''}."
    shared = next((s for s in shades if s in item.colors),None)
    neutral = next((s for s in item.colors if s in NEUTRALS),None)
    if shared:
        link = next((o.garment for o in observed.values() if o.color==shared),None)
        lead += (f" {link.capitalize()} и модель «{item.name}» объединяет {shared} цвет."
                 if link else f" У модели «{item.name}» тот же {shared} оттенок: дополнение не вводит новый цвет.")
        accent = next((s for s in shades if s not in NEUTRALS and s != shared),None)
        if shared in NEUTRALS and accent:
            lead += f" Поэтому {accent} остаётся акцентом."
    elif neutral and shades:
        accent = next((s for s in shades if s not in NEUTRALS and s not in ("тёмный","светлый")),None)
        lead += f" Нейтральный цвет модели «{item.name}» ({neutral}) не спорит с вашей палитрой."
        if accent:
            lead += f" Главным акцентом можно оставить {accent}."
    else:
        lead += f" «{item.name}» — отдельное дополнение к тому, что уже на вас."
    if visual.style in item.styles:
        lead += f" Совпадает и стиль: {visual.style}."
    return lead


def seasonal_clash(a,b):
    return ("shoes" in (a.category,b.category) and len(a.seasons)==len(b.seasons)==1
            and {a.seasons[0],b.seasons[0]} == {"лето","зима"})


def styling(items, technique, context, focus=None, occasion=None):
    anchor = focus or next((p for p in items if p.id in context.preferred_ids or
                             set(p.colors).intersection(context.preferred_colors)),items[0])
    others = [p for p in items if p != anchor]
    partner = next((p for p in others if seasonal_clash(anchor,p)),
                   next((p for p in others if p.category in ("shoes","bottoms")),next(iter(others),None)))
    event = occasion or context.occasion
    parts = []
    if event == "офис":
        casual = next((p for p in items if "офис" not in p.purpose and "деловой" not in p.styles),None)
        parts.append(f"Для строгого офиса есть оговорка: у модели «{casual.name}» нет деловой стилистики в каталоге."
                     if casual else "Для офиса комплект уместен: у всех позиций деловое назначение или стиль.")
    elif event == "свидание":
        parts.append("Для свидания здесь важен баланс между нарядностью и непринуждённостью.")
    elif event in ("прогулка","активный отдых"):
        suited = next((p for p in items if event in p.purpose),None)
        if suited:
            parts.append(f"В основе выбора — назначение модели «{suited.name}»: {event}.")
    if partner:
        common = next((s for s in anchor.styles if s in partner.styles and s != "не указан"),None)
        shade = next((s for s in anchor.colors if s in partner.colors and s != "не указан"),None)
        if seasonal_clash(anchor,partner):
            shoe, garment = (anchor,partner) if anchor.category=="shoes" else (partner,anchor)
            if shoe.seasons==["зима"]:
                parts.append(f"Рядом с летней моделью «{garment.name}» зимняя обувь «{shoe.name}» может выглядеть тяжеловесно. В тёплую погоду в ней может быть жарко; для более лёгкого сочетания я бы примерил кеды или сандалии.")
            else:
                parts.append(f"«{shoe.name}» — летняя обувь. С зимней вещью «{garment.name}» возникает практический вопрос: в прохладную погоду ногам может быть холодно.")
        elif shade:
            parts.append(f"Оттенок «{shade}» повторяется в двух вещах — «{anchor.name}» и «{partner.name}». Это объединяет палитру без нового акцента.")
        elif common and anchor.seasons == partner.seasons == ["лето"]:
            parts.append(f"«{anchor.name}» и «{partner.name}» рассчитаны на один сезон — лето. Здесь обувь и одежду не приходится подбирать для разной погоды."
                         if "shoes" in (anchor.category,partner.category) else
                         f"«{anchor.name}» и «{partner.name}» можно носить вместе в тёплую погоду: не придётся добавлять более тёплую вещь только ради сочетания.")
        elif common and technique == "texture" and anchor.material != partner.material and "не указан" not in (anchor.material,partner.material):
            parts.append(f"У моделей «{anchor.name}» и «{partner.name}» разные материалы ({anchor.material} и {partner.material}), но одно направление — {common} стиль.")
        elif common:
            parts.append(f"«{anchor.name}» и «{partner.name}» выдержаны в одном стиле — {common}.")
        elif NEUTRALS.intersection(anchor.colors+partner.colors):
            neutral = next(s for s in anchor.colors+partner.colors if s in NEUTRALS)
            parts.append(f"В паре «{anchor.name}» и «{partner.name}» {neutral} цвет служит спокойной основой палитры.")
    preferred = next((s for s in anchor.colors if s in context.preferred_colors),None)
    if preferred:
        parts.append(f"У модели «{anchor.name}» есть ваш любимый оттенок — {preferred}.")
    elif anchor.id in context.preferred_ids:
        parts.append(f"Ещё одна причина выбрать модель «{anchor.name}» — ваше предпочтение вещей такого типа.")
    elif context.preferred_style in anchor.styles:
        parts.append(f"Ваше предпочтение тоже учтено: у модели «{anchor.name}» указан {context.preferred_style} стиль.")
    elif context.preferred_fit or technique == "silhouette":
        cut = next((p for p in items if fit_in(p.name) and
                    (not context.preferred_fit or fit_in(p.name)==context.preferred_fit)),None)
        if cut:
            fit = fit_in(cut.name)
            reason = " — как вы предпочитаете" if context.preferred_fit else ""
            parts.append(f"У модели «{cut.name}» {fit} силуэт{reason}.")
    if not any(anchor.name in sentence for sentence in parts):
        season = context.season if context.season in anchor.seasons else None
        parts.append(f"У модели «{anchor.name}» указана сезонная метка «{season}»." if season else f"Опорная вещь здесь — «{anchor.name}».")
    return " ".join(parts)


def general_prose(text, products):
    """Allow general styling advice, never use open-ended prose to describe a SKU or a deal."""
    t = text.casefold().replace("ё", "е")
    if not text.strip() or len(text) > 1000 or re.search(
            r"\d|₸|kzt|тенге|деньг|цен[ауыое]|стоим|стоит|денеж|бюджет|дорог|дороже|дешев|"
            r"эконом|выгод|переплат|потрат|обойд[её]тся|расход|трат[аи]|доступн|куп|стоки|наличи|склад|скидк|остат|товар|каталог|"
            r"артикул|магазин|рубл|тысяч|покуп|приобрет|https?://", t):
        return ""
    if any(re.search(rf"(?<!\w){re.escape(p.id)}(?!\w)", t) or p.name.casefold() in t for p in products):
        return ""
    return text.strip()


def wearing_tip(text, products):
    """Only optional instructions on how to wear things, not claims about what was selected."""
    tip = general_prose(text, products)
    if not re.fullmatch(r"(?:Попробуйте|Можно|Советую) (?:подвернуть|подкатать|заправить|"
                        r"подчеркнуть|обозначить|приподнять|расстегнуть|оставить) [а-яё ,–—-]{3,135}[.!]?",
                        tip, re.I):
        return ""
    words = tip.casefold()
    if re.search(r"замен|добав|выбр|возьм|вместо|так как|потому|ведь|чтобы улож", words):
        return ""
    return tip
