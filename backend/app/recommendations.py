"""Catalog search, constraint validation and verified response rendering."""
import re
from itertools import combinations
from math import prod
from . import budget_manager, task_manager
from . import catalog_language

from .catalog import compact_catalog
from .composer import general_prose, styling, wearing_tip, NEUTRALS, photo_pairing, seasonal_clash
from .schemas import Item, Outfit, StylistReply
from .context_manager import (COLORS, PRODUCTS, TOP, Context, Proposal, colors_in, interpret,
                              mentioned, norm, validate_context, resolve_turn, slot_key, fit_in, PREFERENCE)


def score(p, c):
    # Summer-friendly footwear can bridge a missing seasonal tag in a soft search.
    summer_shoe = c.season == "лето" and p.category == "shoes" and p.material in ("канвас", "текстильная сетка")
    personal = (3 * (p.id in c.preferred_ids) - 4 * (p.id in c.disliked_ids)
                - 4 * bool(set(p.colors).intersection(c.disliked_colors))
                + 3 * bool(c.preferred_fit and fit_in(p.name+" "+p.description) == c.preferred_fit))
    visual = c.visual
    photo = 0
    if visual:
        photo = (2 * (visual.style in p.styles) + 2 * (visual.occasion in p.purpose)
                 + bool(set(visual.colors).intersection(p.colors))
                 + bool(visual.colors and NEUTRALS.intersection(p.colors)))
    return (personal + photo + 4 * (c.season in p.seasons) + 4 * (c.style in p.styles) + 2 * (c.preferred_style in p.styles)
            + 2 * bool(set(c.preferred_colors) & set(p.colors))
            + 3 * summer_shoe
            + 3 * bool(set(c.colors) & set(p.colors)) + 3 * (c.occasion in p.purpose)
            + (c.occasion == "свидание" and "деловой" in p.styles))


def eligible(p, c):
    cap = budget_manager.category_cap(p,c)
    if cap is not None and p.price > cap:
        return False
    key = slot_key(p)
    rule = c.slot_requirements.get(key)
    if rule and (p.id not in rule.candidates or rule.color and rule.color not in p.colors):
        return False
    if any(slot_key(PRODUCTS[i]) == key and i != p.id for i in c.pinned_ids):
        return False
    return (p.id not in c.excluded and (c.budget is None or p.price <= c.budget)
            and (not c.gender or p.gender in (c.gender, "унисекс"))
            and ("season" not in c.strict or c.season in p.seasons)
            and ("style" not in c.strict or c.style in p.styles)
            and ("colors" not in c.strict or bool(set(c.colors) & set(p.colors))))


def price_search(text,c):
    """Render a bounded product list only from catalog rows, including after cloud interpretation."""
    low,high,query = budget_manager.price_interval(text)
    query = re.sub(r"^(?:покажи|найди|ищу|есть ли|нужн[аыо]?|хочу|какие есть)\b\s*","",query).strip(" .,")
    words = query.split(maxsplit=1)
    color = catalog_language.word_color(words[0]) if len(words)==2 else None
    category = catalog_language.CATEGORIES.get(words[1] if color else query)
    if category:
        ids = [p.id for p in PRODUCTS.values() if p.category==category and (not color or color in p.colors)]
    else:
        ids = catalog_language.candidates(query) if query else PRODUCTS
    if ids is None:
        return StylistReply(context=c,kind="clarification",reply="Какой товар или категорию искать в указанном диапазоне цен?")
    items = sorted((PRODUCTS[i] for i in ids if eligible(PRODUCTS[i],c) and PRODUCTS[i].price>=low
                    and (high is None or PRODUCTS[i].price<=high)),key=lambda p:(p.price,p.id))
    if not items:
        return StylistReply(context=c,kind="no_match",reply="В каталоге нет совпадений в указанном диапазоне цен.")
    return StylistReply(context=c,reply="\n".join(f"• {p.name} — {money(p.price)}" for p in items[:8])
                        +f"\nСовпадений: {len(items)}. Наличие на складе неизвестно.")


def groups(t, c):
    t = PREFERENCE.sub("",t)
    if accessory_request(t) and c.last:
        requested = set(mentioned(t))
        return [{i} for i in c.last] + [{p.id for p in PRODUCTS.values() if p.category == "accessories"
                                         and p.id not in c.last and p.id in requested}]
    replacing = shoe_request(t) and c.last
    if replacing:
        return [{i} if PRODUCTS[i].category != "shoes" else
                {p.id for p in PRODUCTS.values() if p.category == "shoes" and p.id != i and
                 (not re.search("дешев|бюджетн|сэконом", t) or p.price < PRODUCTS[i].price)} for i in c.last]
    ids = mentioned(t)
    if ids and not re.search("образ|комплект|исключ|не люблю|без |не нравится|теперь можно", t):
        return [set(ids)]
    slots = [{p.id for p in PRODUCTS.values() if p.category in categories}
             for categories in (TOP, {"bottoms"}, {"shoes"})]
    if ids and re.search("образ|комплект", t) and not re.search("исключ|не люб|не нрав|без |не хочу", t):
        requested = set(ids)
        slots = [s & requested or s for s in slots]
        for category in ("outerwear", "accessories"):
            extra = {i for i in ids if PRODUCTS[i].category == category}
            if extra:
                slots.append(extra)
    return slots


def options(t, c):
    _, t = budget_manager.parse(t)
    slots = groups(t, c)
    ranked = sorted((p for p in PRODUCTS.values() if eligible(p, c)), key=lambda p: (-score(p,c), p.price, p.id))
    return [[p for p in ranked if p.id in slot] for slot in slots]


def shortlist(t, c):
    pools = options(t, c)
    ids = dict.fromkeys(p.id for pool in pools for p in pool[:4] + sorted(pool, key=lambda p:p.price)[:1])
    # Before intent classification include grounding for references to the current look
    # and inexpensive additions (even when mistyped or not affordable as an addition).
    if c.last:
        ids.update(dict.fromkeys(c.last))
        accessories = sorted(category_pool("accessories", c.model_copy(update={"budget": None})), key=lambda p:p.price)
        ids.update(dict.fromkeys(p.id for p in accessories[:3]))
    return compact_catalog(PRODUCTS[i] for i in ids)


def verified(ids, pools, c):
    if len(ids) != len(pools) or len(set(ids)) != len(ids):
        return False
    if not set(c.pinned_ids) <= set(ids) or not c.slot_requirements.keys() <= {
            slot_key(PRODUCTS[i]) for i in ids if i in PRODUCTS}:
        return False
    if not all(sum(p.id in ids for p in pool) == 1 for pool in pools):
        return False
    return all(i in PRODUCTS and any(p.id == i for pool in pools for p in pool) for i in ids) and (
        budget_manager.within_total(sum(PRODUCTS[i].price for i in ids),c))


def pair_quality(a,b):
    colors = set(a.colors+b.colors) - {"не указан"}
    both_known = all(set(p.colors) - {"не указан"} for p in (a,b))
    tonal = any(colors <= family for family in ({"синий","голубой","тёмно-синий"},
                {"бордовый","красный"},{"оливковый","зелёный","хаки"}))
    palette = both_known and (len(colors)==1 or tonal or bool(NEUTRALS.intersection(colors)))
    style = bool(set(a.styles).intersection(b.styles) - {"не указан"})
    shoe = "shoes" in (a.category,b.category)
    purpose = bool(set(a.purpose).intersection(b.purpose) - {"не указан"})
    texture = a.material != b.material and "не указан" not in (a.material,b.material)
    fits = {fit_in(a.name),fit_in(b.name)}
    balance = "свободный" in fits and bool(fits.intersection({"прямой","зауженный"}))
    same_season = bool(set(a.seasons).intersection(b.seasons) - {"не указан"})
    return int(palette) + style*(2+shoe) + purpose + texture + balance + same_season - 8*seasonal_clash(a,b)


def best_combination(pools, c, avoid=(), preferred_style=None, seeds=()):
    if not pools or any(not pool for pool in pools):
        return []
    points = {p.id:score(p,c) + 2*(preferred_style in p.styles) for pool in pools for p in pool}
    original = pools
    sizes = [len(pool) for pool in pools]
    while prod(sizes) > 2048:
        largest = sizes.index(max(sizes))
        sizes[largest] -= 1
    pools = []
    for pool, size in zip(original,sizes):
        ranked = sorted(pool,key=lambda p:(-points[p.id],p.price,p.id))
        shortlist = ranked[:size]
        cheapest = min(pool,key=lambda p:p.price)
        if cheapest not in shortlist:
            shortlist[-1] = cheapest
        pools.append(shortlist)
    pairs = {}
    scene = {p.id: (int(c.style in p.styles) + int(c.occasion in p.purpose)
                    + int(c.season in p.seasons)) for pool in original for p in pool}
    def rank(ids,total):
        quality = 0
        compatible = 0
        for a,b in combinations(sorted(ids),2):
            if (a,b) not in pairs:
                left,right = PRODUCTS[a],PRODUCTS[b]
                coherent = bool(set(left.styles).intersection(right.styles)-{"не указан"}) and not seasonal_clash(left,right)
                pairs[a,b] = pair_quality(left,right), coherent
            pair_score,coherent = pairs[a,b]
            quality += pair_score
            compatible += coherent
        key = set(ids)
        overlap = max((len(key.intersection(old)) for old in avoid),default=0)
        repeats = sum(len(key.intersection(old)) for old in (c.dialogue_recent or avoid))
        office_clashes = sum("спортивный" in PRODUCTS[i].styles for i in ids) if c.occasion=="офис" else 0
        return (sum(scene[i] for i in ids), -office_clashes, sum(points[i] for i in ids),
                compatible, quality - 3*overlap, -repeats, -total)

    minimum = [0] * (len(pools) + 1)
    for i in reversed(range(len(pools))):
        minimum[i] = minimum[i + 1] + min(p.price for p in pools[i])
    best_ids, best_rank = [], None

    def search(ids, total, feasibility_only=False):
        nonlocal best_ids, best_rank
        slot = len(ids)
        if c.budget is not None and total + minimum[slot] > c.budget:
            return
        if slot == len(pools):
            if not budget_manager.within_total(total,c):
                return
            key = frozenset(ids)
            if key in avoid:
                return
            value = () if feasibility_only else rank(ids,total)
            if best_rank is None or value > best_rank:
                best_ids, best_rank = ids.copy(), value
            return
        for p in pools[slot]:
            if p.id not in ids:
                search(ids + [p.id], total + p.price, feasibility_only)
                if feasibility_only and best_ids:
                    return

    for ids in seeds:
        value = rank(ids,sum(PRODUCTS[i].price for i in ids))
        if best_rank is None or value > best_rank:
            best_ids,best_rank = ids,value
    search([], 0)
    if not best_ids and sizes != [len(pool) for pool in original]:
        pools = original
        search([],0,True)  # Each pruned pool retained its cheapest item: suffix minima still hold.
    return best_ids


def shoe_request(t):
    return bool(re.search("замен|поменя|другую|подешев|дешевле", t) and
                ("обув" in t or any(PRODUCTS[i].category == "shoes" for i in mentioned(t))))


def accessory_request(t):
    return bool(re.search("добав|дополни", t) and any(PRODUCTS[i].category == "accessories" for i in mentioned(t)))


def clarification(c, question, pending=None):
    c.question = question
    if pending:
        c.pending = pending
    return StylistReply(kind="clarification", context=c, reply=question)


def style_advice(t, c):
    # Unrestricted provider prose is not a safe rendering channel for shopping advice.
    for keywords, advice in (
        ("фактур|материал", "Сочетайте гладкую ткань с одной выраженной фактурой: так детали не спорят между собой."),
        ("цвет|оттен|палитр", "Выберите один основной цвет и повторите его в небольшой детали. Остальные оттенки оставьте нейтральными."),
        ("сло[йя]|многослой", "Начните с тонкого нижнего слоя. Более плотный верх должен оставлять свободу движения."),
        ("посадк|пропорц|силуэт", "Уравновесьте объём: к свободному верху попробуйте более прямой низ и проверьте длину перед зеркалом."),
    ):
        if re.search(keywords, t):
            return StylistReply(kind="consultation", context=c, reply=advice)
    return clarification(c, "О чём хотите узнать: о сочетании цветов, посадке, фактурах или слоях одежды?")


def category_pool(category, c):
    allowed = TOP if category in TOP else {category}
    return [p for p in PRODUCTS.values() if p.category in allowed and eligible(p, c)]


def money(value):
    return f"{value:,} ₸".replace(",", " ")


def failure_reason(slots, c, avoid):
    unrestricted = c.model_copy(update={"budget": None})
    pools = [[PRODUCTS[i] for i in slot if eligible(PRODUCTS[i], unrestricted)] for slot in slots]
    for slot, pool in zip(slots, pools):
        if not slot:
            return "Запрошенной позиции нет в каталоге. Рассмотреть другой тип вещи?"
        if not pool:
            key = slot_key(PRODUCTS[next(iter(slot))])
            label = {"tops":"верх", "bottoms":"низ", "shoes":"обувь", "accessories":"аксессуар", "outerwear":"верхняя одежда"}[key]
            rule = c.slot_requirements.get(key)
            uncapped = unrestricted.model_copy(update={"category_limits":{}})
            candidates = [PRODUCTS[i] for i in slot if eligible(PRODUCTS[i],uncapped)]
            if candidates and c.category_limits:
                cheapest = min(candidates,key=lambda p:p.price)
                cap = budget_manager.category_cap(cheapest,c)
                if cap is not None and cheapest.price > cap:
                    return (f"Позиция «{label}»: «{cheapest.name}» стоит {money(cheapest.price)}, "
                            f"лимит — {money(cap)}. Не хватает {money(cheapest.price-cap)}.")
            if rule and rule.color and not any(rule.color in PRODUCTS[i].colors for i in slot.intersection(rule.candidates)):
                sample = PRODUCTS[rule.candidates[0]].name
                return f"Позиция «{label}» (например, «{sample}»): среди запрошенных вещей нет цвета «{rule.color}». Рассмотреть другой цвет?"
            if "colors" in c.strict and not any(set(c.colors).intersection(PRODUCTS[i].colors) for i in slot):
                return f"Позиция «{label}»: нет вещи обязательного цвета «{', '.join(c.colors)}». Изменить палитру?"
            if slot <= set(c.excluded):
                return "Все варианты нужного типа исключены вами. Разрешить один из них?"
            if "season" in c.strict and not any(c.season in PRODUCTS[i].seasons for i in slot - set(c.excluded)):
                return f"Для одной из позиций нет подходящей вещи с обязательной меткой «{c.season}». Рассмотреть соседние сезоны?"
            return "Для одной из позиций не осталось вещей с указанными ограничениями по полу, цвету или стилю. Какие требования можно смягчить?"
    minimum = sum(min(p.price for p in pool) for pool in pools)
    if c.budget is not None and minimum > c.budget:
        return f"Самый доступный вариант стоит {money(minimum)}. Не хватает {money(minimum - c.budget)}. Изменить бюджет или состав?"
    if c.budget_min is not None:
        return f"Не найден новый допустимый полный состав в диапазоне {money(c.budget_min)} — {money(c.budget)}."
    if avoid:
        return "В рамках этих условий все подходящие сочетания уже были показаны. Изменить состав или ограничения?"
    return "Нет сочетания из разных подходящих позиций. Какие вещи можно заменить?"


def explain_selection(message, context, technique="texture"):
    items = [PRODUCTS[i] for i in context.last]
    if not items:
        if context.visual:
            return StylistReply(context=context,kind="clarification",reply="Описание снимка сохранено, но дополнение ещё не выбрано. Подобрать аксессуар или обувь?")
        return StylistReply(context=context,kind="clarification",reply="Какой комплект вы имеете в виду? В этом чате ещё нет выбранных вещей.")
    text = norm(message)
    references = set(mentioned(text))
    focus = next((p for p in items if p.id in references),None)
    if references and not focus:
        return StylistReply(context=context,reply="Такой позиции нет в последнем комплекте. Какую из выбранных вещей обсудим?")
    event = next((event for stem,event in (("офис","офис"),("свидан","свидание"),("прогул","прогулка"))
                  if stem in text),None)
    if context.visual and (not event and len(items)==1 or re.search("фото|моей одежд|моему образ",text)):
        reply = photo_pairing(context.visual,focus or items[0],COLORS)
    else:
        if re.search("фасон|посадк|силуэт",text):
            technique = "silhouette"
        reply = styling(items,technique,context,focus,event)
    return StylistReply(context=context,reply=reply)


def office_upgrade(slots, c, selected=()):
    """Quote the least expensive fully office-tagged look for these same disjoint slots."""
    formal = lambda p: "офис" in p.purpose or "деловой" in p.styles
    if (c.budget is None or not slots or not (c.occasion=="офис" or c.style=="деловой")
            or selected and all(formal(PRODUCTS[i]) for i in selected)):
        return ""
    comparison = c.model_copy(update={"budget":None})
    pools = [[PRODUCTS[i] for i in slot if formal(PRODUCTS[i]) and eligible(PRODUCTS[i],comparison)] for slot in slots]
    if not all(pools):
        return ""
    items = [min(pool,key=lambda p:(p.price,p.id)) for pool in pools]
    ids = [p.id for p in items]
    total = sum(p.price for p in items)
    if total <= c.budget or not verified(ids,pools,comparison):
        return ""
    names = ", ".join(f"«{p.name}»" for p in items)
    return (f"Необязательная альтернатива за пределами бюджета: {names}. Все позиции подходят для офиса. "
            f"Итого {money(total)}, доплата {money(total-c.budget)}. Текущий лимит не изменён.")


def respond(message, previous, proposal, mode="ordinary", relation=None, layout=None, required_slots=(), task=None):
    t = norm(message)
    edits, clothing = budget_manager.parse(t)
    if task_manager.carry_budget(t) and previous.budget is None and not previous.category_limits:
        return clarification(previous.model_copy(deep=True),"Какой бюджет перенести? Укажите сумму.")
    operation = None
    if relation == "continue" and not re.search(r"собер|подбери|замени|добавь аксессуар", clothing):
        operation = task_manager.financial_action(task, edits, t)
    if operation:
        proposal = proposal.model_copy(update={"action":"update","clarification":None,"context_updates":[]})
    intent, c, question = resolve_turn(previous, message, proposal, relation)
    pending_message = task.pending_operation if task and task.pending and (operation or proposal.action == "resume") else None
    cheaper = operation == "cheaper" or bool(pending_message and re.search(budget_manager.CHEAPER,norm(pending_message)))
    if operation:
        intent = "create" if cheaper else operation
        if set(edits)=={"reset"} and previous.last and not previous.pending:
            intent = "resume"
        if cheaper and not c.last:
            return clarification(c,"С каким ранее подобранным комплектом сравнить стоимость?")
    t = clothing
    t = PREFERENCE.sub("",t)
    if pending_message:
        _, t = budget_manager.parse(norm(pending_message))
    full_budget = c.budget
    if cheaper:
        reference = sum(PRODUCTS[i].price for i in c.last)
        c.budget = min(reference - 1, full_budget) if full_budget is not None else reference - 1
    whole_style = intent == "restyle"
    if whole_style:
        intent = "create"
        required_slots = required_slots or [slot_key(PRODUCTS[i]) for i in c.last]
    if mode == "complement" and previous.visual and intent not in ("replace","alternative","update"):
        occupied = {"tops" if cat in TOP else cat for cat in previous.visual.garments}
        purchase_clause = re.split(r"\s+к\s+|\s+на фото",t,maxsplit=1)[0]
        requested = {slot_key(PRODUCTS[i]) for i in mentioned(purchase_clause)} - occupied
        c.categories = sorted(set(c.categories) | requested)
        intent = "create"
    if question:
        safe = general_prose(question, PRODUCTS.values()) if question == proposal.clarification else question
        return clarification(c, safe or "Что именно нужно изменить?", intent if intent != "clarify" else previous.pending)
    if mode == "unclear":
        return clarification(c, "На снимке не удаётся уверенно различить одежду. Что именно хотите обсудить?")
    if mode == "assessment":
        advice = general_prose(proposal.explanation, PRODUCTS.values())
        return StylistReply(reply=advice or "Какую деталь образа обсудим: силуэт или сочетание оттенков?", context=c)
    photo_purchase = (mode in ("complement", "similar") and intent not in ("replace","update")
                      and not (intent == "alternative" and c.last))
    if photo_purchase:
        intent = "create"
    ids = mentioned(t)
    price_question = re.search(r"сколько сто|\bпочем\b|стоимост|цен[ауые]|наличи|есть ли", t)
    comparison = re.search(r"сравн|выгоднее|чем отлич|(?:что|како\w* вариант) (?:дешевле|дороже)", t)
    if intent in ("find", "compare") and not ids:
        ids = [i for i in proposal.target_ids if i in PRODUCTS]
    if not photo_purchase and (comparison or intent in ("find", "compare") or (price_question and intent != "update" and not (
            intent == "create" and re.search("образ|комплект", t) and re.search("собер|подбер", t)))):
        if not ids:
            if intent == "find" and proposal.kind == "no_match":
                return StylistReply(kind="no_match", context=c,
                                    reply="Не удалось подтвердить запрошенную позицию в каталоге. Уточните название или тип вещи.")
            if price_question and c.last and re.search("комплект|образ|вместе", t):
                total = sum(PRODUCTS[i].price for i in c.last)
                note = " (выше бюджета)" if c.budget is not None and total > c.budget else ""
                return StylistReply(context=c, reply=f"Стоимость предыдущего комплекта: {total:,} ₸{note}. "
                                    "Наличие на складе неизвестно.".replace(",", " "))
            return clarification(c, "Какие товары из каталога сравнить или проверить? Укажите названия.")
        requested_colors = set(colors_in(t))
        matches = [PRODUCTS[i] for i in ids if not requested_colors or requested_colors.intersection(PRODUCTS[i].colors)]
        if matches:
            if intent == "find":
                matches = [p for p in matches if eligible(p, c)]
                if not matches:
                    return StylistReply(kind="no_match", reply="Есть совпадение по описанию, но оно не подходит под текущие ограничения.", context=c)
            matches.sort(key=lambda p: (p.price, p.id))
            lines = [f"{p.name} — {p.price:,} ₸".replace(",", " ") +
                     (" (выше бюджета)" if c.budget is not None and p.price > c.budget else "") for p in matches]
            if (comparison or intent == "compare") and len(matches) >= 2:
                cheaper, other = matches[0], matches[-1]
                lines.append(f"Разница в цене — {money(other.price - cheaper.price)}. "
                             f"Материал: {cheaper.name} — {cheaper.material}; {other.name} — {other.material}.")
            return StylistReply(reply="\n".join(lines) + "\nНаличие на складе неизвестно.", context=c)
        alternate = sorted((PRODUCTS[i] for i in ids if eligible(PRODUCTS[i], c)), key=lambda p: (-score(p,c), p.price))
        reason = "Точного совпадения по цвету нет."
        if alternate:
            p = alternate[0]
            reason += f" Если подойдёт другой цвет, есть модель «{p.name}»: {', '.join(p.colors)}, {money(p.price)}. Наличие на складе неизвестно."
        return StylistReply(kind="no_match", reply=reason, context=c)
    if c.budget is None and re.search(r"уложиться|в рамках бюджета|прежн\w* бюджет|тот же бюджет|"
                                     r"мо[йе]\w* бюджет|не выходя за бюджет", t):
        return clarification(c, "Напомните максимальную сумму в тенге.", intent)
    if not photo_purchase and not c.last and re.search(r"другой вариант|прежний комплект|как раньше|предыдущий образ", t) and c.budget is None:
        return clarification(c, "Напомните состав предыдущего варианта и какие ограничения сохранить.")
    if intent == "update":
        notes = []
        if PREFERENCE.search(norm(message)):
            notes.append("Учту это как предпочтение при подборе.")
        for category, cap in c.category_limits.items():
            if previous.category_limits.get(category) != cap:
                label = {"shoes":"обувь","bottoms":"низ","tops":"верх","outerwear":"верхнюю одежду",
                         "shirts":"рубашки","sweatshirts":"худи и свитшоты","accessories":"аксессуары"}[category]
                notes.append(f"Лимит на {label}: {money(cap)}.")
        if c.budget_min is not None and c.budget_min != previous.budget_min:
            notes.append(f"Нижняя граница бюджета: {money(c.budget_min)}.")
        pins = [PRODUCTS[i].name for i in c.pinned_ids if i not in previous.pinned_ids]
        if pins:
            notes.append("Сохраняю в этом образе: " + ", ".join(pins) + ".")
        for removed, label in ((True, "Исключаю"), (False, "Снова можно")):
            changed = set(c.excluded) - set(previous.excluded) if removed else set(previous.excluded) - set(c.excluded)
            if changed:
                notes.append(label + ": " + ", ".join(PRODUCTS[i].name for i in sorted(changed)) + ".")
        for field, label in (("gender","Пол"),("style","Стиль"),("colors","Цвета"),("season","Сезон"),("occasion","Повод")):
            value = getattr(c, field)
            if value != getattr(previous, field):
                notes.append(f"{label}: " + ((", ".join(value) if isinstance(value,list) else value) or "ограничение снято") + ".")
        if c.budget != previous.budget or "reset" in edits or "total" in edits:
            notes.append(f"Бюджет: {money(c.budget)}." if c.budget is not None else "Ограничение по бюджету снято.")
            total = sum(PRODUCTS[i].price for i in c.last)
            if c.budget is not None and total > c.budget:
                notes.append(f"Предыдущий комплект стоит {money(total)}. Превышение: {money(total-c.budget)}.")
        c.pending = previous.pending or ("create" if not c.last and not operation else None)
        return StylistReply(context=c, reply=" ".join(notes) or "Ограничения не изменились. Что хотите поменять?")
    if intent in ("advice", "clarify", "chat"):
        if intent == "clarify" and re.search(r"мне (?:это|такое) не нравится", t):
            return clarification(c, "Что именно не подошло: цвет, посадка или одна из вещей? Остальной образ можно сохранить.")
        if re.search(r"подбери|собери|замени|добавь|до \d|дешев|дороже|переплат|улож|бюджет", t):
            return clarification(c, "Какую вещь или комплект будем подбирать?")
        prose = general_prose(proposal.explanation, PRODUCTS.values())
        if prose:
            return StylistReply(kind="clarification" if intent == "clarify" else "consultation", reply=prose, context=c)
        return style_advice(t, c)
    prior = list(c.last)
    memory = list(c.recent)
    if prior and not any(set(prior) == set(old) for old in memory):
        memory.append(prior)
    avoid = {frozenset(old) for old in memory} if intent == "alternative" else set()
    slots = groups(t, c)
    if required_slots and (whole_style or relation == "continue" and intent == "create" and (operation or not ids)):
        slots = [{p.id for p in PRODUCTS.values() if p.category in
                  (TOP if category == "tops" or whole_style and category in TOP else {category})} for category in required_slots]
    if intent == "resume":
        slots = [{i} for i in prior]
    if intent == "create":
        for key in c.slot_requirements.keys() | {slot_key(PRODUCTS[i]) for i in c.pinned_ids}:
            if not any(any(slot_key(PRODUCTS[i]) == key for i in slot) for slot in slots):
                slots.append({p.id for p in PRODUCTS.values() if slot_key(p) == key})
        for category in c.categories:
            required = {p.id for p in PRODUCTS.values() if p.category == category}
            overlaps = [n for n,slot in enumerate(slots) if slot & required]
            if overlaps:
                slots[overlaps[0]] &= required
            else:
                slots.append(required)
    intro = ""
    if photo_purchase:
        categories = list(dict.fromkeys(proposal.purchases))
        if mode == "complement" and previous.visual:
            occupied = {"tops" if cat in TOP else cat for cat in previous.visual.garments}
            required = set(c.categories) | set(c.slot_requirements)
            if required:
                categories = sorted(required)
            elif task_manager.delegated(t) or not categories:
                categories = ["accessories","shoes","outerwear"]
            categories = [cat for cat in categories if ("tops" if cat in TOP else cat) not in occupied]
            if not categories or required-set(categories):
                return clarification(c, "Такая категория уже есть на фото. Какое дополнение искать: обувь, аксессуар или верхнюю одежду?", "create")
            slots = [{p.id for p in PRODUCTS.values() if p.category == cat or cat=="tops" and p.category in TOP}
                     for cat in categories]
            if not required:
                # Model suggestions are alternatives, not mandatory purchases.
                slots = [set.union(*slots)]
        else:
            if not categories or sum(cat in TOP for cat in categories) > 1:
                return clarification(c, "Какую вещь подобрать к вашей одежде?", "create")
            slots = [{p.id for p in PRODUCTS.values() if p.category == cat} for cat in categories]
        intro = ("Это похожий вариант из каталога, не точное совпадение." if mode == "similar" else
                 "В расчёте только дополнения из каталога, без стоимости вашей одежды.")
    replaced = None
    if intent in ("extend", "replace", "alternative") and not prior:
        return clarification(c, "Какой комплект нужно изменить? Напомните его состав.")
    if intent in ("extend", "accessories"):
        accessories = {p.id for p in PRODUCTS.values() if p.category == "accessories"}
        asked = accessories.intersection(ids)
        slots = [{i} for i in prior] + [asked or accessories]
        if any(i in accessories for i in prior):
            return clarification(c, "В образе уже есть аксессуар. Заменить его или выбрать другой комплект?")
    elif intent == "replace":
        operation = re.split(r"[,;]?\s*(?:оставь|сохрани|закрепи|не меняй)\b", t)[0]
        target = set(mentioned(operation) or proposal.target_ids)
        old = [i for i in prior if i in target]
        if not old:
            categories = {PRODUCTS[i].category for i in target if i in PRODUCTS}
            old = [i for i in prior if PRODUCTS[i].category in categories]
        if len(old) != 1:
            return clarification(c, "Какую именно вещь заменить, оставив остальные?")
        replaced = old[0]
        category = PRODUCTS[replaced].category
        allowed = TOP if category in TOP else {category}
        choices = {p.id for p in PRODUCTS.values() if p.category in allowed and p.id != replaced
                   and (not re.search("дешев|сэконом", t) or p.price < PRODUCTS[replaced].price)}
        specific = choices.intersection(target)
        slots = [specific or choices if i == old[0] else {i} for i in prior]
        intro = f"Меняю только позицию «{PRODUCTS[old[0]].name}»; остальные вещи сохраняю."
    elif intent == "alternative":
        slots = [{p.id for p in PRODUCTS.values() if p.category in
                  (TOP if PRODUCTS[i].category in TOP else {PRODUCTS[i].category})} for i in prior]
    pools = [[p for p in PRODUCTS.values() if p.id in slot and eligible(p, c)] for slot in slots]
    if layout is not None:
        def slot_category(slot):
            categories = {PRODUCTS[i].category for i in slot}
            return next(iter(categories)) if len(categories) == 1 else "tops" if categories and categories <= TOP else None
        layout.update(action=intent, slots=[category for slot in slots if (category := slot_category(slot))],
                      target=PRODUCTS[replaced].category if replaced else None,
                      locked=[i for i in prior if i != replaced] if replaced else [])
        layout["operation"] = pending_message or message

    def acceptable(candidate):
        if replaced is not None and set(prior) - set(candidate) != {replaced}:
            return False
        return verified(candidate, pools, c) and frozenset(candidate) not in avoid

    valid = []
    for ids in proposal.outfits:
        if acceptable(ids) and not any(set(ids) == set(previous) for previous in valid):
            valid.append(ids)
    rerank = (whole_style or intent == "alternative" or photo_purchase or c.style or c.occasion in ("офис","прогулка","активный отдых")
              or c.preferred_ids or c.disliked_ids or c.preferred_colors or c.disliked_colors or c.preferred_style or c.preferred_fit)
    if not rerank:
        rerank = any(seasonal_clash(PRODUCTS[a],PRODUCTS[b]) for ids in valid for a,b in combinations(ids,2))
    if not valid or rerank:
        best = best_combination(pools, c, avoid, "деловой" if "элегант" in t else None,valid)
        if best and acceptable(best):
            valid = [best]
    if not valid:
        reason = failure_reason(slots, c, avoid)
        if prior and intent in ("extend", "accessories") and c.budget is not None:
            left = c.budget - sum(PRODUCTS[i].price for i in prior)
            extra = sorted((PRODUCTS[i] for i in slots[-1] if eligible(PRODUCTS[i], c.model_copy(update={"budget":None}))),
                           key=lambda p: (p.price, p.id))
            if extra and extra[0].price > left:
                balance = f"остаток — {money(left)}" if left >= 0 else f"превышение — {money(-left)}"
                intro = (f"Без замены вещей {balance}. Самый доступный подходящий аксессуар — "
                         f"«{extra[0].name}» за {money(extra[0].price)}. ")
                revised_slots = [{p.id for p in PRODUCTS.values() if p.category in
                                  (TOP if PRODUCTS[i].category in TOP else {PRODUCTS[i].category})} for i in prior] + [slots[-1]]
                revised = [[p for p in PRODUCTS.values() if p.id in slot and eligible(p, c)] for slot in revised_slots]
                best = best_combination(revised, c)
                if best and verified(best, revised, c):
                    valid = [best]
                    intro += "Если готовы заменить часть основы, вот отдельный вариант в пределах бюджета."
                else:
                    reason = "Даже если заменить вещи основы: " + failure_reason(revised_slots, c, ()).lower()
        if not valid:
            if intent == "replace":
                intro = "При сохранении остальных вещей замена не получилась. Можно пересмотреть и другие позиции?"
            c.pending = intent
            if cheaper:
                c.budget = full_budget
                reason = f"Комплект дешевле предыдущего ({money(reference)}) при текущих условиях не найден."
            elif intent=="create" and not photo_purchase:
                reason = " ".join(filter(None,[reason,office_upgrade(slots,c)]))
            return StylistReply(kind="no_match", reply=(intro + " " + reason).strip(), context=c)
    if cheaper:
        c.budget = full_budget
        intro = f"Предыдущий комплект стоил {money(reference)}."
    outfits, blocks = [], []
    for ids in valid:
        items = [Item(id=i, name=PRODUCTS[i].name, price=PRODUCTS[i].price) for i in ids]
        total = sum(p.price for p in items)
        remaining = None if c.budget is None else c.budget - total
        outfits.append(Outfit(items=items,total=total,remaining=remaining))
        lines = [f"- {p.name} — {p.price:,} ₸" for p in items] + [f"**Итого: {total:,} ₸**"]
        if remaining is not None:
            lines.append(f"Остаток бюджета: {remaining:,} ₸")
        blocks.append("\n".join(lines).replace(",", " "))
    c.last = valid[0]
    if photo_purchase and layout is not None:
        layout["slots"] = [slot_key(PRODUCTS[i]) for i in c.last]
    selected = [PRODUCTS[i] for i in c.last]
    if cheaper:
        intro += f" Экономия — {money(reference-outfits[0].total)}."
    elif previous.budget is not None and c.budget is not None and c.budget > previous.budget:
        if outfits[0].total > previous.budget:
            intro += f" Этот состав превышал прежний лимит на {money(outfits[0].total-previous.budget)}; теперь он укладывается в бюджет."
        else:
            intro += " Для этого состава достаточно и прежнего лимита."
    if replaced:
        replacement = next(p for p in selected if p.id not in prior)
        intro += f" Вместо неё — «{replacement.name}»"
        difference = PRODUCTS[replaced].price-replacement.price
        intro += f", дешевле на {money(difference)}." if difference > 0 else "."
    for ids in valid:
        memory = [old for old in memory if set(ids) != set(old)] + [ids]
    c.recent = memory[-8:]
    unchanged = any(set(ids) == set(valid[0]) for ids in proposal.outfits)
    technique = proposal.technique if unchanged else ("occasion" if c.occasion else "texture")
    explanation = (photo_pairing(c.visual,selected[0],COLORS) if mode == "complement" and c.visual
                   else styling(selected,technique,c,focus=replacement if replaced else None))
    if whole_style and c.style:
        matches = [p.name for p in selected if c.style in p.styles]
        if matches:
            explanation = f"Теперь в комплекте есть вещи в стиле «{c.style}»: " + ", ".join(f"«{name}»" for name in matches) + ". " + explanation
    parts = [intro, explanation]
    if "reset" in edits and c.budget is None:
        parts.insert(0,"Общее ограничение по бюджету снято.")
    if intent=="create" and not photo_purchase and not cheaper:
        parts.append(office_upgrade(slots,c,c.last))
    if unchanged:
        parts.append(wearing_tip(proposal.explanation, PRODUCTS.values()))
    intro = " ".join(part for part in parts if part)
    return StylistReply(kind="recommendation", introduction=intro, reply="\n\n".join([intro, *blocks]), outfits=outfits, context=c)
