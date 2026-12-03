"""Deterministic budget edits and catalog-price checks. All amounts are integer KZT."""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

RESET_BUDGET = (r"без бюджета|без лимита|сними бюджет|отмен[аи] бюджета?|"
                r"бюджет не (?:ограничен|важен)|без ограничений по цене|цена не важна")
CARRY = r"(?:тем же|таким же|прежним|предыдущим) бюджетом"
CHEAPER = r"(?:сделай|можно|хочу|вариант|образ|комплект)\s+(?:по)?дешевле"
NUMBER = r"-?\d+(?:[ \u00a0\u202f]\d{3})*"
UNIT = r"(?:тысяч[аиу]?|тыс\.?|[кk])"
AMOUNT = rf"{NUMBER}\s*(?:{UNIT})?\s*(?:тенге|₸|kzt)?(?![\w.,]\d|\w)"
CATEGORIES = {"обув":"shoes","кед":"shoes","кроссов":"shoes","ботин":"shoes",
              "верхнюю одеж":"outerwear","куртк":"outerwear","пальто":"outerwear",
              "аксессуар":"accessories","верх":"tops","низ":"bottoms","брюк":"bottoms",
              "джинс":"bottoms","рубаш":"shirts","футбол":"tops","худи":"sweatshirts","свитшот":"sweatshirts"}
CATEGORY = "(?:" + "|".join(CATEGORIES) + r")\w*"
BOUND = r"(?:до|максимум|не больше|не более|не дороже)"
EDIT = re.compile(
    rf"(?P<reset>{RESET_BUDGET})|"
    rf"(?P<category>на\s+(?P<name>{CATEGORY})\s*[:—]?\s*(?:{BOUND}\s*)?(?P<cap>{AMOUNT}))|"
    rf"(?P<range>\bот\s+(?P<low>{AMOUNT})\s+до\s+(?P<high>{AMOUNT}))|"
    rf"(?P<adjust>(?P<direction>увеличь|повысь|уменьши|снизь|сократи|добавь)"
    rf"(?:\s+бюджет)?\s+(?P<mode>на|до)\s+(?P<delta>{AMOUNT}))|"
    rf"(?P<set>\b(?:бюджет(?:ом)?(?:\s+{BOUND})?|{BOUND})\s*[:—]?\s*(?P<maximum>{AMOUNT}))")


class BudgetQuestion(ValueError):
    pass


_DIRECTIONS = {
    "увеличь": ("увеличь","увеличить","прибавь","добавь","накинуть","накинь","подними","повысь"),
    "уменьши": ("уменьши","уменьшить","убавь","снизь","сократи","урежь","скинь"),
}


def normalize_command(text):
    """Correct only the operation word in an evidenced money clause."""
    text = re.sub(r"\b(?:бюжет|буджет|бюждет)\b(?=\s+(?:на|до|[-\d]))","бюджет",text)
    text = re.sub(rf"\b(плюс|минус)\s+({AMOUNT})\s+к бюджету\b",
                  lambda m: ("увеличь" if m[1]=="плюс" else "уменьши") + " бюджет на " + m[2],text)
    if re.search(r"\bне\s+[а-яё]+\s+(?:(?:бюджет|лимит)\s+)?(?:на|до)\s+[-\d]",text):
        raise BudgetQuestion("Лимит пока не меняю. Какой бюджет оставить?")
    text = re.sub(r"\b(?:установи|поставь|задай)\s+(?:бюджет|лимит)\s+на(?=\s+[-\d])","бюджет до",text)
    def correct(match):
        word = match[0]
        if word in ("бюджет","лимит","сумму","него","образ","рубашку","обувь"):
            return word
        scores = sorted(((max(SequenceMatcher(None,word,v).ratio() for v in verbs), action)
                         for action, verbs in _DIRECTIONS.items()),reverse=True)
        score, action = scores[0]
        if score >= .74 and score - scores[1][0] >= .12:
            return action
        return word

    text = re.sub(r"\b[а-яё]{4,}(?=\s+(?:(?:бюджет|лимит)\s+)?(?:на|до)\s+[-\d])",correct,text)
    text = re.sub(r"\b(увеличь|уменьши)\s+лимит\b",r"\1 бюджет",text)
    if re.search(r"\bне\s+(?:увеличь|уменьши|отмени|сними|сбрось)\b",text):
        raise BudgetQuestion("Лимит пока не меняю. Какой бюджет оставить?")
    if re.search(r"\bбюджет\s+на\s+[-\d]",text) and not re.search(r"(?:увеличь|уменьши)\s+бюджет\s+на",text):
        raise BudgetQuestion("Установить новый бюджет или изменить текущий на указанную сумму?")
    return text


@dataclass(frozen=True)
class BudgetEdit:
    target: str
    value: int | None = None
    minimum: int | None = None
    relative: bool = False
    direction: int = 0


def money_value(text, shared_unit=False):
    digits = re.match(NUMBER, text)[0]
    value = int(re.sub(r"\s", "", digits))
    if shared_unit or re.match(rf"\s*{UNIT}(?!\w)", text[len(digits):]):
        value *= 1000
    if not 0 <= value <= 2147483647:
        raise BudgetQuestion("Укажите неотрицательную сумму в тенге в допустимом диапазоне.")
    return value


def contextual_message(text, question):
    if (question and re.search(r"сумм|бюджет|лимит",question.casefold())
            and re.fullmatch(NUMBER,text.strip())):
        return "Бюджет " + text.strip()
    return text


def parse(text):
    """Consume only money clauses; category caps must not become requested garments."""
    text = normalize_command(text)
    edits = {}
    spans = []
    for match in EDIT.finditer(text):
        prefix, suffix = text[:match.start()], text[match.end():]
        if (re.search(r"(?:размер\w*|рост\w*|возраст\w*|длин[ауы]|часов?)\s*$", prefix)
                or re.match(r"\s*(?:см|лет|года?|час\w*|дней|кг)\b", suffix)):
            continue
        if re.match(r"\s*\d|[.,]\d",suffix):
            raise BudgetQuestion("Укажите сумму в целых тенге.")
        if re.match(r"\s*(?:млн|миллион|рубл|доллар|евро)",suffix):
            raise BudgetQuestion("Укажите сумму в тенге, цифрами или в тысячах.")
        if (match["set"] and match[0].startswith("до") and prefix.strip()
                and not re.search(r"образ|комплект|подбери|собери|бюджет|стоит|цен|лимит|обув|рубаш|брюк|джинс",prefix)
                and not re.search(r"тыс|тенге|₸|[кk]",match["maximum"])):
            continue
        if match["reset"]:
            edit = BudgetEdit("reset")
        elif match["category"]:
            category = next(value for stem,value in CATEGORIES.items() if match["name"].startswith(stem))
            edit = BudgetEdit(category, money_value(match["cap"]))
        elif match["range"]:
            shared = (not re.search(UNIT, match["low"]) and bool(re.search(UNIT, match["high"]))
                      and money_value(match["low"]) < 1000)
            edit = BudgetEdit("total", money_value(match["high"]), money_value(match["low"],shared))
        elif match["adjust"]:
            value = money_value(match["delta"])
            relative = match["mode"] == "на"
            direction = -1 if match["direction"] in ("уменьши","снизь","сократи") else 1
            edit = BudgetEdit("total", value * direction if relative else value, relative=relative, direction=direction)
        else:
            edit = BudgetEdit("total", money_value(match["maximum"]))
        if edit.target in edits or ("reset" in edits or edit.target == "reset" and edits):
            raise BudgetQuestion("Какие денежные ограничения оставить? Укажите одно значение для каждого лимита.")
        edits[edit.target] = edit
        spans.append(match.span())
    if not edits:
        amount = re.fullmatch(rf"(?:у меня\s+)?({AMOUNT})",text)
        if amount and re.search(r"тыс|тенге|₸|[кk]",amount[1]):
            edits["total"] = BudgetEdit("total",money_value(amount[1]))
        elif re.search(r"(?:бюджет\s*[:—]?\s*(?:до|на)?\s*[-\d]|(?:увеличь|уменьши|снизь)\s+(?:бюджет\s+)?(?:до|на)\b)",text):
            raise BudgetQuestion("Уточните сумму бюджета в целых тенге.")
    clean = text
    for start,end in reversed(spans):
        clean = clean[:start] + " " + clean[end:]
    if edits and re.search(r"\bили\s+(?:до\s+)?\d|(?:бюджет|до)\s+-?\d",clean):
        raise BudgetQuestion("Какую одну сумму считать верхней границей бюджета?")
    return edits, clean.strip()


def apply(context, edits):
    for edit in edits.values():
        if edit.target == "reset":
            context.budget = context.budget_min = None
            context.category_limits = {}
        elif edit.target == "total":
            if edit.relative:
                if context.budget is None:
                    raise BudgetQuestion("От какой суммы изменить бюджет? Укажите новый общий лимит.")
                value = context.budget + edit.value
                minimum = context.budget_min
            else:
                value = edit.value
                if context.budget is not None and (value-context.budget)*edit.direction < 0:
                    raise BudgetQuestion("Направление изменения противоречит сумме. Какой новый лимит установить?")
                minimum = context.budget_min if edit.direction else edit.minimum
            if not 0 <= value <= 2147483647:
                raise BudgetQuestion("После изменения лимит выходит за допустимые границы. Укажите новую сумму от 0 до 2147483647 ₸.")
            if minimum is not None and minimum > value:
                raise BudgetQuestion(f"Нижняя граница ({minimum:,} ₸) выше верхней ({value:,} ₸). Какие границы установить?".replace(",", " "))
            context.budget, context.budget_min = value, minimum
        else:
            context.category_limits[edit.target] = edit.value


def category_cap(product, context):
    caps = context.category_limits
    keys = [product.category]
    if product.category in ("shirts","sweatshirts"):
        keys.append("tops")
    return min((caps[k] for k in keys if k in caps), default=None)


def within_total(total, context):
    return ((context.budget is None or total <= context.budget)
            and (context.budget_min is None or total >= context.budget_min))
