"""FitRoom production base v1. Inputs are predicate names, not executable expressions."""
from dataclasses import dataclass

VERSION = 1


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    description: str
    inputs: tuple[str, ...]
    operation: str
    output: str
    source: str
    strength: str = "mandatory"
    priority: int = 50


def rule(id, name, inputs, op, output, source, description, soft=False):
    return Rule(id, name, description, tuple(inputs.split()), op, output, source,
                "advisory" if soft else "mandatory", 20 if soft else 50)


RULES = (
    rule("P01","Цена товара","price budget","cap","budget_ok","eligible","Цена не превышает лимит запроса."),
    rule("P02","Сезон","seasons season","match","season_ok","eligible","Обязательный сезон указан среди сезонов товара."),
    rule("P03","Стиль","styles style","match","style_ok","eligible","Обязательный стиль указан у товара."),
    rule("P04","Назначение","purposes occasion","match","occasion_ok","Product.purpose","Проверяется только явно указанное обязательное назначение."),
    rule("P05","Категория","categories category","match","category_ok","groups","Категория товара совпадает с требуемой."),
    rule("P06","Аудитория","genders gender","audience","gender_ok","eligible","Подходит указанная аудитория или унисекс."),
    rule("P07","Исключения","sku excluded","not_in","exclusion_ok","eligible","Артикул отсутствует в явном списке исключений запроса."),
    rule("P08","Любимый товар","sku preferred","in","preferred_signal","score","Совпадение с предпочтением не отменяет запрета.",True),
    rule("P09","Желаемый сезон","seasons soft_season","match","season_signal","score","Сезон учитывается как предпочтение.",True),
    rule("P10","Желаемый стиль","styles soft_style","match","style_signal","score","Стиль учитывается как предпочтение.",True),
    rule("P11","Желаемое назначение","purposes soft_occasion","match","occasion_signal","score","Назначение учитывается как предпочтение.",True),
    rule("P12","Экспертная пометка","accent","copy","accent_signal","frame overlay","Пометка о возможном акценте не определяет допустимость.",True),
    rule("P13","Допустимость кандидата","@product_checks","all","product_ok","eligible","Все активные обязательные проверки товара доказаны."),
    rule("O01","Сумма","*price","sum","total","verified","Сумма цен всех позиций, включая повторные в ошибочном составе."),
    rule("O02","Общий бюджет","total budget","cap","total_ok","budget_manager.within_total","Сумма не превышает верхнюю границу."),
    rule("O03","Нижняя граница","total minimum","floor","minimum_ok","budget_manager.within_total","Сумма не ниже заданного минимума."),
    rule("O04","Без повторов","members","unique","unique_ok","verified","Количество различных SKU равно числу позиций."),
    rule("O05","Покрытие ролей","required_roles *roles","covers","complete_ok","groups","Для каждой запрошенной роли есть предмет."),
    rule("O06","Разные роли","distinct_roles *roles","distinct_roles","roles_ok","verified","В режиме одного товара на слот роли не повторяются."),
    rule("O07","Допустимость участников","*product_ok","all","members_ok","eligible / verified","Доказана допустимость каждой позиции."),
    rule("O08","Допустимость комплекта","@outfit_checks","all","outfit_ok","verified","Доказаны все активные обязательные условия комплекта."),
    rule("O09","Причина несовместимости","roles_ok","not","role_conflict","verified","Повтор роли конфликтует с режимом одного товара на слот."),
)
