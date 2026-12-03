"""Offline production-rule demonstration."""
import argparse
from collections import Counter
from dataclasses import asdict
import json

from .inference_rules import RULES, VERSION
from .inference_service import InferenceService, Requirements


def main():
    parser = argparse.ArgumentParser(description="Прямой вывод по каталогу FitRoom")
    commands = parser.add_subparsers(dest="command",required=True)
    commands.add_parser("stats")
    commands.add_parser("rules")
    for name in ("facts","infer","explain","evaluate-product","evaluate-outfit"):
        cmd = commands.add_parser(name)
        cmd.add_argument("sku",nargs="+")
        cmd.add_argument("--outfit",action="store_true",help="оценивать как комплект, даже для одного SKU")
        cmd.add_argument("--json",action="store_true")
        cmd.add_argument("--predicate",help="заключение для explain")
        for key in ("budget","minimum"):
            cmd.add_argument("--"+key,type=int)
        for key in ("season","style","occasion","category","gender","soft-season","soft-style","soft-occasion"):
            cmd.add_argument("--"+key)
        for key in ("excluded","preferred","required-roles"):
            cmd.add_argument("--"+key,nargs="+")
    a = parser.parse_args()
    try:
        if a.command == "stats":
            result = dict(version=VERSION,rules=len(RULES),strength=Counter(r.strength for r in RULES))
        elif a.command == "rules":
            result = [asdict(r) for r in RULES]
        else:
            req = Requirements(**{k:v for k,v in vars(a).items() if k in Requirements.model_fields and v is not None})
            service = InferenceService()
            if a.command == "evaluate-product" and (len(a.sku)!=1 or a.outfit):
                parser.error("evaluate-product requires one SKU")
            ev = (service.outfit(a.sku,req) if a.outfit or len(a.sku)>1 or a.command=="evaluate-outfit"
                  else service.product(a.sku[0],req))
            if a.command == "facts":
                result = [dict(id=f.id,**asdict(f)) for f in ev.memory.facts.values() if not f.rule]
            elif a.command == "explain":
                result = ev.explain(a.predicate)
                if not a.json:
                    for step in result:
                        print(f"{step['subject']}.{step['predicate']} = {step['value']} ← {step['rule'] or step['source']}")
                    return
            else:
                result = ev.result()
                if not a.json:
                    print(f"{ev.subject}: {result['status']}")
                    for key in ("violated","unknown"):
                        if result[key]:
                            print(f"{key}: {', '.join(result[key])}")
                    total = ev.memory.facts.get((ev.subject,"total"))
                    if total:
                        print(f"total: {total.value} KZT")
                    return
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,KeyError,OSError,RuntimeError) as exc:
        parser.exit(1,f"Ошибка: {exc}\n")


if __name__ == "__main__":
    main()
