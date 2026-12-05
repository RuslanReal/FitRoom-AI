"""Grounded dialogue operations and inheritance rules for contract-2 chat snapshots."""
import re
from uuid import uuid4
from typing import Literal

from pydantic import Field, model_validator

from .catalog import load_catalog
from .schemas import (Action, Context, Dialogue, HarnessState, InputModel, Kind, Message,
                      Relation, SlotRequirement, Tag, TaskConstraints, TaskReply, TaskState)
from .composer import Technique, fit_in
from . import budget_manager, task_manager
from .budget_manager import RESET_BUDGET

PRODUCTS = {p.id: p for p in load_catalog()}
TOP = {"tops", "shirts", "sweatshirts"}
SEASONS = {"лет": "лето", "зим": "зима", "осен": "осень", "весен": "весна"}
STYLES = {"делов": "деловой", "спортив": "спортивный", "повседнев": "повседневный"}
COLORS = {c for p in PRODUCTS.values() for c in p.colors} | {"красный", "фиолетовый", "розовый", "жёлтый"}
TYPES = {"джинс": "Джинсы", "худи": "Худи", "пальто": "Пальто", "футбол": "Футболка",
         "рубаш": "Рубашка", "поло": "Поло", "брюк": "Брюки", "кед": "Кеды",
         "свитшот": "Свитшот", "кроссов": "Кроссовки", "ботин": "Ботинки", "сумк": "Сумка",
         "лофер":"Лоферы", "сандал":"Сандалии", "куртк":"Куртка", "курток":"Куртка", "кепк":"Кепка"}
CATEGORY_WORDS = {"обув": "shoes", "штан": "bottoms",
                  "верхнюю одеж": "outerwear", "верхней одеж": "outerwear",
                  "верхняя одеж": "outerwear", "аксессуар": "accessories"}


class Change(InputModel):
    field: Literal["occasion", "style", "season", "gender", "colors", "budget", "excluded", "categories"]
    operation: Literal["set", "clear"]
    value: Tag | None = None
    evidence: Tag


class Proposal(InputModel):
    action: Action | Literal["explain"]
    relation: Relation | None = None
    scope: Literal["new", "current", "general"] = "current"
    clarification: Message | None = None
    target_ids: list[Tag] = Field(default_factory=list, max_length=8)
    technique: Technique = "palette"
    kind: Kind
    explanation: str = Field(max_length=2000)
    outfits: list[list[Tag]] = Field(max_length=4)
    context_updates: list[Change] = Field(default_factory=list, max_length=8)

    @model_validator(mode="before")
    @classmethod
    def disregard_model_prices(cls, value):
        if isinstance(value, dict):
            return {key: v for key, v in value.items() if key not in ("prices", "total", "remaining")}
        return value


def validate_context(c):
    if not set(c.disliked_ids + c.preferred_ids) <= PRODUCTS.keys() or not set(c.disliked_colors) <= COLORS:
        raise ValueError("unknown preference")
    if not set(c.pinned_ids) <= PRODUCTS.keys():
        raise ValueError("unknown pinned item")
    for slot, rule in c.slot_requirements.items():
        if (not rule.candidates or not set(rule.candidates) <= PRODUCTS.keys()
                or any(slot_key(PRODUCTS[i]) != slot for i in rule.candidates)
                or rule.color and rule.color not in COLORS):
            raise ValueError("invalid slot requirement")
    if any(len(set(ids)) != len(ids) or not set(ids) <= PRODUCTS.keys() for ids in c.recent):
        raise ValueError("invalid outfit memory")
    if (not set(c.last + c.excluded) <= PRODUCTS.keys() or len(set(c.last)) != len(c.last)
            or not set(c.colors) <= COLORS or c.style and c.style not in STYLES.values()):
        raise ValueError("unknown context value")
    categories = [PRODUCTS[i].category for i in c.last]
    if len(set(categories)) != len(categories) or sum(cat in TOP for cat in categories) > 1:
        raise ValueError("duplicate outfit category")
    if any(not getattr(c, field) for field in c.strict) or len(set(c.excluded)) != len(c.excluded):
        raise ValueError("inconsistent restrictions")


def norm(text):
    return text.casefold().replace("ё", "е").strip().rstrip("?!").rstrip()


PREFERENCE = re.compile(r"\b(?:я\s+(?:вообще\s+)?(?:не\s+)?люблю|вообще\s+не\s+люблю|"
                        r"мой любимый (?:цвет|стиль)|предпочитаю|мне\s+нрав(?:ится|ятся))\b"
                        r"(?:(?!\b(?:но|без|только|обязательно|исключи|подбери|собери|сегодня)\b)[^,;.!?])*")
MORE = r"\b(?:покажи|предложи|давай)\s+(?:еще|что-нибудь поинтереснее|что-нибудь интереснее|поинтереснее)\b"


def apply_preferences(memory, text):
    for clause in PREFERENCE.finditer(text):
        part = clause[0]
        negative = "не люблю" in part
        for liked, disliked, values in (("preferred_ids","disliked_ids",mentioned(part)),
                                       ("preferred_colors","disliked_colors",colors_in(part))):
            add, remove = (disliked,liked) if negative else (liked,disliked)
            # Keep the most recent explicit likes/dislikes within the snapshot bounds.
            limit = 8 if add.endswith("colors") else 50
            setattr(memory,add,list(dict.fromkeys([v for v in getattr(memory,add) if v not in values] + values))[-limit:])
            setattr(memory,remove,sorted(set(getattr(memory,remove)).difference(values)))
        if not negative:
            for stem,style in STYLES.items():
                if stem in part:
                    memory.preferred_style = style
            memory.preferred_fit = fit_in(part) or memory.preferred_fit


CREATE = r"\b(?:собер[иу]|собрать|подбери|подобрать)\b"
CONFLICT = "Какие ограничения установить, а какие снять? Уточните одно значение для каждого."


def slot_key(product):
    return "tops" if product.category in TOP else product.category


def word_color(word):
    for color in COLORS - {"не указан"}:
        stem = re.sub(r"(?:ый|ой|ий)$", "", norm(color))
        if re.fullmatch(re.escape(stem) + r"(?:ый|ой|ий|ая|яя|ое|ее|ые|ие|юю|ую|ых|их|ыми|ими|ым|им|ом|ем|ого|его|ей|ому|ему)?", word):
            return color


def colors_in(text):
    return sorted({color for word in re.findall(r"[\w-]+", norm(text)) if (color := word_color(word))})


def restyle(text):
    return re.search(r"(?:сдела|хоч|нуж|образ|комплект|стил).*?\b(строже|строг(?:им|ий)|элегантн\w*|формальн\w*|спортивнее|повседневнее)\b", text)


def bind_items(c, text):
    """Bind an adjective to its noun before interpreting remaining palette words."""
    words = re.findall(r"[\w-]+|[,;.!]", text)
    bound = set()
    for n, word in enumerate(words):
        ids = mentioned(word)
        slots = {slot_key(PRODUCTS[i]) for i in ids}
        if len(slots) != 1:
            continue
        index = n-1 if n and word_color(words[n-1]) else n+1
        color = word_color(words[index]) if index < len(words) else None
        if re.search(r"(?:без|исключ\w*|не хочу|не люблю|не нравятся?)\s+(?:[\w-]+\s+)?$", " ".join(words[:n]) + " "):
            if color:
                bound.add(index)
            continue
        if color or (re.search(r"образ|комплект", text) and not re.search(r"замен|остав|сохран|закреп|исключ|без ", text)):
            key = slots.pop()
            prior = c.slot_requirements.get(key)
            c.slot_requirements[key] = SlotRequirement(candidates=ids, color=color or (prior and prior.color))
            if color:
                bound.add(index)
    return sorted({color for n, word in enumerate(words) if n not in bound and (color := word_color(word))})


def mentioned(text):
    """Concrete product names/IDs take precedence over clothing types."""
    exact = [p.id for p in PRODUCTS.values() if re.search(rf"(?<!\w){re.escape(p.id)}(?!\w)", text)
             or (len(p.name.split()) > 1 and norm(p.name) in text)]
    if exact:
        return exact
    types = [word for stem, word in TYPES.items() if re.search(r"\b" + stem, text)]
    top = re.search(r"\bверх\b|верхн(?:юю|яя|ей) част", text)
    return [p.id for p in PRODUCTS.values() if (top and p.category in TOP)
            or any(norm(word) in norm(p.name).split() for word in types)
            or any(stem in text and category == p.category for stem, category in CATEGORY_WORDS.items())
            or norm(p.name.split()[0]) in text]


def interpret(previous, message):
    c = previous.model_copy(deep=True)
    t = norm(message)
    if "сброс" in t and ("все" in t or "ограничения" in t):
        c = Context()
    edits, t = budget_manager.parse(t)
    budget_manager.apply(c, edits, PRODUCTS)
    apply_preferences(c,t)
    t = PREFERENCE.sub("",t)
    for prefix, value in (("мужск", "мужской"), ("женск", "женский"), ("унисекс", "унисекс")):
        if prefix in t:
            c.gender = value
    for field, choices in (("season", SEASONS), ("style", STYLES)):
        for stem, value in choices.items():
            if stem in t:
                setattr(c, field, value)
                strict = bool(re.search(r"только|строго|обязательно", t)) if field == "season" else not re.search("предпоч|желательно|нравится", t)
                set_strict(c, field, strict)
    if "свидан" in t:
        c.occasion = "свидание"
    if "офис" in t:
        c.occasion = "офис"
    elif re.search(r"\b(?:на|для)\s+прогул",t):
        c.occasion = "прогулка"
    elif re.search(r"\b(?:на|для)\s+активн\w*\s+отдых",t):
        c.occasion = "активный отдых"
    if re.search("отмени исключения|сбрось исключения", t):
        c.excluded = []
    for clause in re.split(r"[.;!]", t):
        ids = mentioned(clause)
        if re.search(r"снова можно|теперь можно|разреши|можно вернуть|не исключай|отмени (?:запрет|исключение)", clause):
            c.excluded = [i for i in c.excluded if i not in ids]
        else:
            exclusion = re.search(r"\bбез\b(?! бюджета)|исключ\w*|не люблю|не нравятся?|не нравится|не хочу", clause)
            if exclusion:
                negative = re.split(r",|\b(?:но|с|со|добавь|оставь)\b", clause[exclusion.end():])[0]
                for part in re.split(r"\s+и\s+", negative):
                    shades = set(colors_in(part))
                    c.excluded = sorted(set(c.excluded).union(
                        i for i in (mentioned(part) or (PRODUCTS if shades else ()))
                        if not shades or shades.intersection(PRODUCTS[i].colors)))
                # A forbidden colour must not also become a positive palette signal.
                if colors_in(negative):
                    t = t.replace(exclusion[0]+negative, " ",1)
    colors = bind_items(c, t)
    change_style = restyle(t)
    if change_style and "style" not in c.strict:
        c.style = {"спортивнее":"спортивный", "повседневнее":"повседневный"}.get(change_style[1], "деловой")
    if colors:
        c.colors = colors
        set_strict(c, "colors", bool(re.search(r"полностью|целиком|только|строго|весь", t)))
    for pin in re.finditer(r"(?:остав[ьи]|сохрани|закрепи|не меняй)\s+([^,;.]+)", t):
        keep = set(mentioned(pin[1])).intersection(c.last)
        c.pinned_ids = sorted(set(c.pinned_ids) | keep)
    for field, term in (("season", "сезон"), ("style", "стиль"), ("gender", "пол"), ("colors", "цвет"), ("occasion", "повод")):
        if re.search(rf"(?:отмени|сбрось|любой)\s+{term}", t):
            setattr(c, field, [] if field == "colors" else None)
            set_strict(c, field, False)
            if field == "colors":
                c.preferred_colors = []
                for rule in c.slot_requirements.values():
                    rule.color = None
            if field == "style":
                c.preferred_style = None
    return Context.model_validate(c.model_dump())


def set_strict(c, field, enabled):
    c.strict = [s for s in c.strict if s != field] + ([field] if enabled else [])


def route_relation(message, plan=None):
    """High-confidence boundaries before retrieval; semantic decision in the same SDK call."""
    t = norm(message)
    if outfit_question(t):
        return "side_question"
    if task_manager.carry_budget(t) and re.search(r"нов\w* (?:образ|комплект|задач)", t):
        return "new"
    if re.fullmatch(r"(?:нет[, ]+)?(?:не то|не так|мне это не нравится|переделай|измени)", t):
        return "ambiguous"
    if re.search(r"как.*сочета|как носить", t) and not re.search(CREATE, t):
        return "side_question"
    if re.match(r"(?:объясни|расскажи|как (?:рассчитать|распределить|планировать))\b",t) and "бюджет" in t:
        return "side_question"
    if restyle(t) and not re.search(CREATE, t):
        return "continue"
    if re.search(MORE,t) or PREFERENCE.search(t) and not re.search(CREATE,t):
        return "continue"
    if re.search(r"тот же|том же|этот же|к нему|к ней|(?:другой|другого) вариант|замени|поменяй|"
                 r"к (?:этим|этому|моему|моей)|по (?:этой |моей |этому )?фото|как раньше|прежн\w* бюджет", t):
        return "continue"
    if re.search(CREATE, t) and not re.search(r"\b(?:его|этот|этого|другую|другие|прежний|снова)\b|к (?:фото|моему|моей)", t):
        if re.search(r"образ|комплект", t) or mentioned(t):
            return "new"
    if budget_manager.parse(t)[0] or re.search(budget_manager.CHEAPER,t):
        return "continue"
    if plan is None:
        return None
    if plan.relation:
        return plan.relation
    if plan.action == "clarify":
        return "ambiguous"
    if plan.scope == "general" or plan.action in ("advice", "chat", "compare"):
        return "side_question"
    return "new" if plan.scope == "new" else "continue"


def outfit_question(text):
    """A request to reason about a selection, rather than to select or change it."""
    if re.search(CREATE + r"|\b(?:замени|поменяй|увеличь|уменьши|добавь|исключи|сделай|предложи|сравни)\b|"
                 r"\b(?:цен[ауые]|стоимость|дороже|дешевле)\b",text):
        return False
    reasoning = re.search(r"\b(?:почему|зачем|объясни|обоснуй|насколько|подойд\w* ли|умест\w* ли|сочета\w* ли)\b",text)
    selection = re.search(r"\b(?:они|выбр\w*|образ\w*|комплект\w*|вещ\w*|обув\w*|"
                          r"эт\w*\s+(?:вариант|модел|сочетан|пара)\w*|мо[еий]\w* одеж\w*)\b",text)
    if reasoning and not selection:
        selection = mentioned(text) and re.search(r"\b(?:эт\w*|подход\w*|подойд\w*)\b",text)
    return bool(reasoning and selection)


def effective_context(state, fresh=False):
    p = state.preferences
    validate_context(Context(**p.model_dump(), colors=p.preferred_colors, style=p.preferred_style))
    d = state.dialogue
    c = Context(**p.model_dump(), dialogue_recent=d.recent_outfits)
    for ids in d.recent_outfits:
        validate_context(Context(last=ids))
    c.preferred_colors = d.preferred_colors or p.preferred_colors
    c.preferred_style = d.preferred_style or p.preferred_style
    for field in ("preferred_ids","disliked_ids","disliked_colors","preferred_fit"):
        setattr(c,field,getattr(d,field) or getattr(p,field))
    for like, dislike in (("preferred_ids","disliked_ids"),("preferred_colors","disliked_colors")):
        setattr(c,like,[v for v in getattr(c,like) if v not in getattr(d,dislike)])
        setattr(c,dislike,[v for v in getattr(c,dislike) if v not in getattr(d,like)])
    if not set(c.preferred_colors) <= COLORS or c.preferred_style and c.preferred_style not in STYLES.values():
        raise ValueError("invalid preference")
    task = state.task
    if not fresh:
        c.question = d.question
    if task and not fresh:
        if len(set(task.locked_ids)) != len(task.locked_ids) or not set(task.locked_ids) <= set(task.last_verified_ids):
            raise ValueError("invalid locked selection")
        for ids in task.recent:
            validate_context(Context(last=ids))
        c = c.model_copy(update={**task.constraints.model_dump(), "slot_requirements":task.constraints.slot_requirements, "last":task.last_verified_ids,
            "recent":task.recent, "visual":task.visual, "pending":task.pending, "question":d.question})
        if not set(c.preferred_colors) <= COLORS or c.preferred_style and c.preferred_style not in STYLES.values():
            raise ValueError("invalid task preference")
    validate_context(c)
    return c


def migrate_context(c):
    d = Dialogue(question=c.question)
    task = None
    if c != Context():
        task = TaskState(task_id=str(uuid4()), type=c.pending or "create",
            constraints=TaskConstraints(**c.model_dump(include=set(TaskConstraints.model_fields))),
            required_slots=c.categories or [PRODUCTS[i].category for i in c.last],
            last_verified_ids=c.last, recent=c.recent, visual=c.visual, pending=c.pending,
            status="awaiting_answer" if c.question else "active" if c.pending or not c.last else "completed")
    return HarnessState(dialogue=d, task=task)


def task_reply(answer, state, relation, message, action, layout, photo_ref=None):
    state = state.model_copy(deep=True)
    c = answer.context
    if (relation=="continue" and state.task and not state.task.pending
            and re.fullmatch(RESET_BUDGET,norm(message)) and c.last==state.task.last_verified_ids):
        state.task.constraints.budget = c.budget
        state.task.constraints.budget_min = c.budget_min
        state.task.constraints.category_limits = c.category_limits.copy()
        return TaskReply(**answer.model_dump(),state=state)
    if relation in ("ambiguous", "side_question"):
        answer.context = effective_context(state)
        if relation == "ambiguous":
            state.dialogue.question = answer.reply
    else:
        task = state.task if relation == "continue" else None
        # P is opt-in and stays in this dialogue snapshot until authenticated profiles exist.
        t = norm(message)
        save_preference = re.match(r"(?:пожалуйста[, ]+)?(?:запомни|сохрани мои предпочтения)\b", t)
        dialogue_preference = re.search(r"в (?:этом|нашем) (?:чате|диалоге)", t)
        temporary = re.search(r"сегодня|в этот раз|для этого образа|только сейчас", t)
        if (save_preference or dialogue_preference or PREFERENCE.search(t)) and not temporary:
            memory = state.preferences if save_preference and not dialogue_preference else state.dialogue
            apply_preferences(memory,t)
            if memory is state.preferences:
                apply_preferences(state.dialogue,t)
            colors = colors_in(t) if not PREFERENCE.search(t) else []
            if not re.search(r"\bне\b|\bбез\b|исключ", t):
                if colors:
                    memory.preferred_colors = colors
                for stem, style in STYLES.items():
                    if stem in t:
                        memory.preferred_style = style
        state.dialogue.question = c.question
        if PREFERENCE.search(t) and not layout and answer.kind == "consultation":
            if task:
                for field in ("preferred_colors","disliked_colors","preferred_ids","disliked_ids","preferred_fit","preferred_style"):
                    setattr(task.constraints,field,getattr(c,field))
            answer.context = effective_context(state)
            return TaskReply(**answer.model_dump(), state=state)
        if task is None and (save_preference or dialogue_preference or PREFERENCE.search(t)) and not layout:
            answer.context = effective_context(state)
            return TaskReply(**answer.model_dump(), state=state)
        state.task = task_manager.commit_task(task,c,answer.kind,message,action,layout,photo_ref)
        if answer.outfits:
            recent = state.dialogue.recent_outfits.copy()
            for outfit in answer.outfits:
                ids = [item.id for item in outfit.items]
                recent = [old for old in recent if set(old) != set(ids)] + [ids]
            state.dialogue.recent_outfits = recent[-8:]
    return TaskReply(**answer.model_dump(), state=state)


def request_context(request, boundary_override=None):
    c = effective_context(request.state) if request.state else request.context
    validate_context(c)
    messages = []
    if "context" not in request.model_fields_set and not request.state:
        messages = [turn.text for turn in request.history if turn.role == "user"]
    ambiguous = None
    for index,message in enumerate([*messages, request.message]):
        previous = c
        t = norm(message)
        if index == len(messages) and outfit_question(t):
            return previous, c, None
        try:
            base = previous
            if request.context_version == 2 and index == len(messages):
                boundary = boundary_override or route_relation(message)
                if boundary in ("new",None):
                    base = effective_context(request.state or HarnessState(), fresh=True)
                    task_manager.fresh_budget(base,previous,t)
                    if boundary is None:
                        base.last = previous.last
            c = interpret(base, message)
            if budget_manager.parse(t)[0]:
                ambiguous = None
        except budget_manager.BudgetQuestion as error:
            ambiguous = str(error)
    return previous, c, ambiguous


def resolve_turn(previous, message, plan, relation=None):
    """Choose an action, then apply evidenced changes atomically to its scope."""
    t = norm(message)
    action = plan.action
    if relation == "side_question":
        return action if action in ("advice","chat","compare","find") else "advice", previous.model_copy(deep=True), None
    preference_only = PREFERENCE.search(t) and not re.search(CREATE,t)
    explicit_create = bool(re.search(CREATE, t) and re.search("образ|комплект", t))
    # "Другую обувь" binds the alternative to the named slot, even when the
    # provider proposes a completely new outfit. "Другой образ" does not.
    whole_look = re.search(r"\b(?:друг\w+|нов\w+)\s+(?:образ|комплект)", t)
    named_replace = mentioned(t) and not whole_look and (
        re.search(r"\b(?:замен|поменя)\w*", t) or
        re.search(r"(?:^|\b(?:предложи|подбери|давай)\s+(?:мне\s+)?)друг\w+", t))
    if preference_only:
        action = "update"
    elif re.search(MORE,t):
        action = "alternative"
    elif previous.last and not explicit_create and (restyle(t) or action == "restyle" and not named_replace):
        action = "restyle"
    elif named_replace:
        action = "replace"
    elif explicit_create:
        action = "create"
    elif re.search(CREATE, t) and re.search(r"\bего\b|сейчас", t):
        action = "resume"
    elif re.fullmatch(RESET_BUDGET, t) or (re.search(RESET_BUDGET, t) and action == "clarify"):
        action = "update"
    elif re.search("как.*сочета|цвета.*сочета|как носить", t):
        action = "advice"
    elif action in ("advice", "clarify", "create", "update"):
        # Reconcile unmistakable operations, including old clients' short follow-ups.
        if "обув" in t and re.search("друг|замен|поменя", t):
            action = "replace"
        elif re.search("аксессуар|аусесуар", t) and not re.search("без |исключ", t):
            action = "accessories"
        elif re.search("дополни|добавь", t):
            action = "extend"
        elif re.search("другой вариант|что-нибудь другое", t):
            action = "alternative"
        elif not re.search(CREATE, t) and re.search("не нравится|исключи|теперь можно", t) and mentioned(t):
            action = "update"
    if action == "resume":
        action = previous.pending or ("create" if re.search(CREATE, t) and (
            previous.season or previous.budget is not None or previous.last) else "resume" if previous.last else None)
        if action is None:
            return "clarify", previous.model_copy(deep=True), "К какому варианту вы хотите вернуться?"
    fresh = relation is None and action == "create" and (plan.scope == "new" or explicit_create)
    base = previous.model_copy(deep=True)
    if fresh:
        base.occasion = base.season = base.style = None
        base.colors, base.strict, base.categories = [], [], []
        base.slot_requirements, base.pinned_ids = {}, []
        if base.last and base.last not in base.recent:
            base.recent = (base.recent + [base.last])[-8:]
        base.last = []
    passive = action in ("advice", "find", "compare", "chat")
    c = interpret(base, message)
    if passive:
        # Mentioning a colour or a season in a question is not expressing a preference.
        c = base.model_copy(update={"budget": c.budget})
    conflicts = CONFLICT
    seen = {}
    for update in plan.context_updates:
        field, op, value = update.field, update.operation, update.value
        if field == "budget" and relation is not None:
            continue  # A model hint cannot set, cancel, or veto a deterministic financial edit.
        evidence = norm(update.evidence)
        if PREFERENCE.search(t) and evidence not in PREFERENCE.sub("",t):
            continue
        if not evidence or evidence not in t:
            continue
        token = (field, value) if field in ("excluded", "categories") else field
        if token in seen and seen[token] != (op, value):
            return action, previous.model_copy(deep=True), conflicts
        seen[token] = op, value
        if op == "clear" and field != "budget" and not re.search(
                r"сними|сброс|отмен|убери|разреш|можно|любой|не важ|не учитыва", evidence):
            return action, previous.model_copy(deep=True), conflicts
        if field == "budget":
            if op == "clear" and not re.search(RESET_BUDGET, t):
                return action, previous.model_copy(deep=True), conflicts
            if op == "set" and (value is None or not value.isdecimal() or c.budget != int(value)):
                return action, previous.model_copy(deep=True), conflicts
        elif field == "excluded":
            grounded = mentioned(evidence)
            if value in PRODUCTS:
                grounded = [i for i in grounded if i == value]
            if grounded and op == "set":
                shades = set(colors_in(evidence))
                c.excluded = sorted(set(c.excluded).union(
                    i for i in grounded if not shades or shades.intersection(PRODUCTS[i].colors)))
            elif grounded and op == "clear":
                c.excluded = [i for i in c.excluded if i not in grounded]
        elif field == "categories" and value in {p.category for p in PRODUCTS.values()}:
            _, garments = budget_manager.parse(t)
            if evidence in garments and any(PRODUCTS[i].category == value for i in mentioned(evidence)):
                if op == "set":
                    c.categories = sorted(set(c.categories + [value]))
                else:
                    c.categories = [category for category in c.categories if category != value]
        elif op == "clear" and field in ("occasion", "season", "style", "colors", "gender"):
            names = {"occasion":"повод", "season":"сезон", "style":"стил", "colors":"цвет", "gender":"пол"}
            if names[field] not in evidence:
                return action, previous.model_copy(deep=True), conflicts
            setattr(c, field, [] if field == "colors" else None)
            set_strict(c, field, False)
            if field == "colors":
                c.preferred_colors = []
            elif field == "style":
                c.preferred_style = None
        elif field == "occasion" and op == "set" and value and norm(value) in evidence:
            c.occasion = value
        elif field in ("style", "season", "gender", "colors") and op == "set" and value:
            permitted = {"style":STYLES.values(), "season":SEASONS.values(), "gender":("унисекс","мужской","женский"), "colors":COLORS}
            if field == "colors":
                continue  # Local binding already assigned each evidenced colour to its scope.
            if value in permitted[field] and norm(value) in evidence:
                setattr(c, field, [value] if field == "colors" else value)
    c.pending = c.question = None
    c.intent = {"update":"preferences", "resume":"create","restyle":"create"}.get(action, action)
    validate_context(c)
    question = plan.clarification
    if question and c.budget is not None and re.search("бюджет|сумм", norm(question)) and action != "clarify":
        question = None
    return action, c, question
