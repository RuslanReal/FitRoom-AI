"""Closed grammars at the Harness boundary; no dialogue state owned by the router."""
import logging
import re
from collections import Counter

from . import budget_manager, catalog_language
from .catalog_language import CATEGORIES, exact as product_id
from .context_manager import PRODUCTS, Proposal, effective_context, norm, task_reply, word_color
from .inference_service import InferenceService, Requirements
from .intent_classifier import IntentClassifier
from .local_shadow import compare
from .recommendations import eligible, money, price_search, respond
from .schemas import StylistReply, TaskReply
from .semantic_network import ATTRIBUTES

CREATE = (rf"(?:собери|подбери) (?:летний|осенний|зимний|весенний) (?:образ|комплект)"
          rf"(?: (?:для офиса|на прогулку|для активного отдыха))? {budget_manager.BOUND} {budget_manager.AMOUNT}")


def display(c,text,kind="consultation"):
    return StylistReply(reply=text,context=c,kind=kind)


class LocalProcessing:
    def __init__(self,settings):
        self.mode = settings.local_ai_mode
        self.intent = IntentClassifier("ru-intent-2")
        self.knowledge = InferenceService()
        self.mlp = None
        self.mlp_version = "unavailable"
        if settings.compatibility_shadow:
            try:
                from .compatibility_model import CompatibilityModel, VERSION
                self.mlp = CompatibilityModel()
                if self.mlp.status=="ok":
                    self.mlp_version = VERSION
            except ImportError:
                pass
        self.counts = Counter()

    def observe(self,answer,stats):
        try:
            compare(self.knowledge,self.mlp,answer,stats)
        except (ValueError,KeyError,ArithmeticError):
            stats["shadow_unavailable"] += 1

    def record(self,stats):
        self.counts.update(stats)
        logging.getLogger("uvicorn.error.local_processing").info("stylist_routing mode=%s intent=%s mlp=%s counters=%s",
            self.mode,self.intent.version if self.intent.model is not None else "unavailable",
            self.mlp_version,dict(stats))

    def search(self,query,c):
        sku = product_id(query)
        conditions = []
        if sku and query not in CATEGORIES:
            ids = [sku]
        elif not query:
            ids = PRODUCTS
        elif re.fullmatch(r"«[^«»]{1,100}»",query):
            ids = []
        else:
            terms = query.split(" ",1)
            color = word_color(terms[0])
            if color:
                conditions.append(("HAS_COLOR","color:"+color))
                query = terms[1] if len(terms)>1 else ""
            if query in CATEGORIES:
                conditions.append(("HAS_CATEGORY","class:"+CATEGORIES[query]))
            elif query:
                for key,prefix in (("seasons","сезон "),("material","материал "),("outfit_role","роль ")):
                    if query.startswith(prefix):
                        rel,kind = ATTRIBUTES[key]
                        label = query[len(prefix):]
                        matches = [n for n in self.knowledge.graph.nodes(kind=kind) if norm(n.name)==label]
                        if not matches:
                            return None
                        conditions.append((rel,matches[0].id))
                        break
                else:
                    return None
            if not conditions:
                return None
            try:
                ids = [n.id for n in self.knowledge.graph.products(conditions)]
            except ValueError:  # A recognized colour with no node in the catalog.
                ids = []
        items = sorted((PRODUCTS[i] for i in ids if eligible(PRODUCTS[i],c)),key=lambda p:(p.price,p.id))
        if not items:
            return display(c,"В каталоге нет совпадений по запросу и действующим ограничениям.","no_match")
        return display(c,"\n".join(f"• {p.name} — {money(p.price)}" for p in items[:8])
                       +f"\nСовпадений: {len(items)}. Наличие на складе неизвестно.")

    def facts(self,t,c,history):
        """Return an answer and compatible V2 labels only after consuming the whole query."""
        if t in ("привет","здравствуйте","добрый день","добрый вечер","приветствую"):
            return display(c,"Здравствуйте! Какую вещь или комплект найти?"),{"GREETING"}
        if budget_manager.item_price_query(t):
            return price_search(t,c),{"PRODUCT_INFO","FIND_PRODUCT","MAKE_CHEAPER"}
        key,title = catalog_language.fact_request(t)
        if key:
            ids = catalog_language.resolve(title,c,history,self.knowledge.graph)
            if ids and len(ids)==1:
                sku = ids[0]
                slots = self.knowledge.frames.effective(sku)
                value = slots[key].value if key in slots and slots[key].layer=="catalog" else None
                if key=="price":
                    value = money(value)
                elif key=="sizes":
                    value = "Размеры по каталогу: "+(", ".join(value) if value else "не указаны")
                return display(c,f"{PRODUCTS[sku].name} — {value or 'не указано'}. Наличие на складе неизвестно."),{"PRODUCT_INFO","FIND_PRODUCT"}
            if ids is not None:
                return display(c,"Уточните название или SKU вещи из каталога.","clarification"),{"PRODUCT_INFO","FIND_PRODUCT"}
            if re.fullmatch(r"«[^«»]{1,100}»",title):
                return display(c,"Товар с таким названием не найден в каталоге.","no_match"),{"PRODUCT_INFO","FIND_PRODUCT"}
        match = re.fullmatch(r"найди альтернативу дешевле (.+)",t)
        if match and (sku:=product_id(match[1])):
            old = PRODUCTS[sku]
            choices = [p for p in PRODUCTS.values() if p.category==old.category and p.price<old.price and eligible(p,c)]
            if not choices:
                answer = display(c,"Более дешёвой позиции этой категории при текущих ограничениях нет.","no_match")
            else:
                best = min(choices,key=lambda p:(p.price,p.id))
                answer = display(c,f"{best.name} — {money(best.price)}, дешевле на {money(old.price-best.price)}.")
            return answer,{"MAKE_CHEAPER","FIND_PRODUCT","ALTERNATIVE","REPLACE_ITEM"}
        if t.startswith(("найди ","покажи ")):
            answer = self.search(t.split(" ",1)[1],c)
            if answer:
                labels = {"FIND_PRODUCT","PRODUCT_INFO"}
                if re.fullmatch(r"(?:найди|покажи) роль .+",t):
                    labels.add("COMPLETE_OUTFIT")  # role lookup is read-only, never extend the outfit
                return answer,labels
        pair = catalog_language.comparison(t,self.knowledge.graph)
        if pair:
            if all(len(ids)==1 for ids in pair) and pair[0]!=pair[1]:
                a,b = sorted((PRODUCTS[ids[0]] for ids in pair),key=lambda p:p.price)
                return display(c,f"{a.name}: {money(a.price)}; {b.name}: {money(b.price)}. Разница: {money(b.price-a.price)}."),{"PRODUCT_INFO","FIND_PRODUCT","MAKE_CHEAPER"}
            return display(c,"Какие две модели сравнить? Укажите названия или цвета.","clarification"),{"PRODUCT_INFO","FIND_PRODUCT","MAKE_CHEAPER"}
        if re.fullmatch(r"кака[яие]+ .+ дешевле",t):
            return display(c,"Между какими двумя моделями выбрать более дешёвую?","clarification"),{"PRODUCT_INFO","MAKE_CHEAPER","FIND_PRODUCT"}
        match = re.fullmatch(r"вписывается ли (.+) в бюджет",t)
        if match and (sku:=product_id(match[1])):
            if c.budget is None:
                return display(c,"Какой верхний предел бюджета проверить?","clarification"),{"PRODUCT_INFO","UPDATE_BUDGET"}
            evaluation = self.knowledge.product(sku,Requirements(budget=c.budget))
            ok = evaluation.memory.facts[sku,"budget_ok"].value
            return display(c,f"{'Да' if ok else 'Нет'}: цена {money(PRODUCTS[sku].price)}, общий лимит {money(c.budget)}."),{"PRODUCT_INFO","UPDATE_BUDGET"}
        if t in ("стоимость комплекта","сколько стоит комплект","остаток бюджета","сколько осталось от бюджета"):
            remaining = t in ("остаток бюджета","сколько осталось от бюджета")
            if not c.last or remaining and c.budget is None:
                answer = display(c,"Для расчёта нужен выбранный комплект"+(" и бюджет." if remaining else "."),"clarification")
            else:
                total = sum(PRODUCTS[i].price for i in c.last)
                answer = display(c,f"Стоимость комплекта: {money(total)}."+(
                    f" Остаток бюджета: {money(c.budget-total)}." if remaining else ""))
            return answer,{"PRODUCT_INFO","UPDATE_BUDGET","EXPLAIN"}
        return None,set()

    def decide(self,message,c,state,early,stats,history=()):
        t = norm(message).rstrip(".").rstrip()
        prediction = self.intent.predict(message)
        stats["intent_"+(prediction["reason"] or "accepted")] += 1
        answer,labels = self.facts(t,c,history)
        action = None
        relation = "continue"
        targets = []
        if answer is None:
            if not c.visual and re.search(r"\b(?:с фото|на фото|по фото|оцени фото|проанализируй фото)\b",t):
                answer = display(c,"Нет описания снимка. Прикрепите фото одежды или опишите вещи словами.","clarification")
                labels = {"PHOTO_ANALYSIS","FIND_PRODUCT"}
            elif re.fullmatch(CREATE,t):
                action,relation,labels = "create","new",{"CREATE_OUTFIT"}
            elif re.fullmatch(r"добавь аксессуар",t):
                action,labels = "extend",{"COMPLETE_OUTFIT"}
            elif (match:=re.fullmatch(r"(?:замени|поменяй) (?:только )?(.+?)( на более дешевую| на более дешевый| дешевле)?",t)):
                target = product_id(match[1])
                category = CATEGORIES.get(match[1])
                if not target and category:
                    items = [sku for sku in c.last if PRODUCTS[sku].category==category]
                    target = items[0] if len(items)==1 else None
                if target or category:
                    targets = [target] if target else []
                    action,labels = "replace",{"REPLACE_ITEM","MAKE_CHEAPER"}
                    if target not in c.last or target in c.pinned_ids:
                        answer = display(c,"Какую незакреплённую вещь из текущего комплекта заменить?","clarification")
            elif budget_manager.EDIT.fullmatch(t):
                action,labels = "update",{"UPDATE_BUDGET","REMOVE_BUDGET"}
            elif re.fullmatch(r"(?:исключи|закрепи) .+",t) and product_id(t.split(" ",1)[1]):
                action,labels = "update",{"UPDATE_PREFERENCES","REPLACE_ITEM"}
                sku = product_id(t.split(" ",1)[1])
                if t.startswith("исключи ") and sku in c.pinned_ids or t.startswith("закрепи ") and sku in c.excluded:
                    answer = display(c,"Вещь нельзя одновременно исключить и закрепить. Какое условие сохранить?","clarification")
                elif t.startswith("закрепи ") and sku not in c.last:
                    answer = display(c,"Какую вещь из текущего комплекта закрепить?","clarification")
            elif re.fullmatch(r"(?:только )?(?:летний|осенний|весенний|зимний) сезон",t):
                action,labels = "update",{"UPDATE_PREFERENCES"}
        if answer is None and not action:
            return None,"outside_grammar"
        if not prediction["fallback"] and prediction["predicted"] not in labels:
            answer = display(c,"Уточните, пожалуйста: какую информацию получить или что изменить?","clarification")
            reason = "intent_conflict"
        else:
            reason = action or "exact_lookup"
        if answer is None:
            if early and early!=relation:
                return None,"scope_conflict"
            plan = Proposal(action=action,kind="recommendation",explanation="",outfits=[],target_ids=targets)
            layout = {}
            task = state.task if state and relation=="continue" else None
            answer = respond(message,c,plan,relation=relation if state else None,layout=layout,
                             required_slots=task.required_slots if task else (),task=task)
            if action=="extend" and any(not set(c.last)<={i.id for i in o.items} for o in answer.outfits):
                answer = display(c,"Добавить аксессуар без замены основы не удалось. Изменить ограничения?","clarification")
            elif state and answer.kind!="clarification":
                return task_reply(answer,state,relation,message,action,layout),reason
        if state:
            answer.context = effective_context(state)
            answer = TaskReply(**answer.model_dump(),state=state)
        elif answer.kind=="clarification":
            answer.context = c
        return answer,reason
