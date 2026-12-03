"""Explicit CPU training/evaluation commands. Importing the backend does not run them."""
import io
import json
from collections import Counter
from time import perf_counter

import joblib
import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline
from threadpoolctl import threadpool_limits

from .intent_classifier import META, MODEL, IntentClassifier, score_result, versions
from .intent_data import CLASSES, CORPUS, ROOT, SEED, VERSION, digest, load, normalize, partition

DEMO = ("Собери летний образ до 30000 тенге.","Замени только обувь.","Покажи другой вариант.",
        "Сделай дешевле.","Теперь бюджет 45000.","Бюджет больше не ограничен.","Не предлагай мне худи.",
        "Почему ты выбрал эти брюки?","Что добавить к моей одежде?","С чем носить белую рубашку?",
        "замини абувь","Какая сегодня погода?","А теперь другой.")


def save(name,data):
    (ROOT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")


def pipeline(features,algorithm,param):
    word = TfidfVectorizer(preprocessor=normalize,ngram_range=(1,2),sublinear_tf=True)
    char = TfidfVectorizer(preprocessor=normalize,analyzer="char_wb",ngram_range=(3,5),sublinear_tf=True)
    tf = {"word":word,"char":char,"both":FeatureUnion([("word",word),("char",char)])}[features]
    classifier = {"dummy":DummyClassifier(strategy="most_frequent"),
                  "nb":MultinomialNB(alpha=param),"lr":LogisticRegression(C=param,max_iter=400,random_state=SEED)}
    return Pipeline([("tfidf",tf),("classifier",classifier[algorithm])])


def columns(rows):
    return [r["text"] for r in rows],[r["intent"] for r in rows]


def selection(answers,truth):
    accepted = [(a["predicted"],y) for a,y in zip(answers,truth) if not a["fallback"]]
    return dict(accepted=len(accepted),coverage=len(accepted)/len(truth),
                accuracy=sum(k==y for k,y in accepted)/len(accepted) if accepted else None)


def train():
    rows = load()
    split,near = partition(rows)
    x,y = columns([r for r in rows if split[r["id"]]=="train"])
    vx,vy = columns([r for r in rows if split[r["id"]]=="validation"])
    grid = [("word","dummy",1)] + [(f,a,p) for f in ("word","char","both")
           for a,p in (("nb",.2),("lr",4))] + [("both","nb",1),("both","lr",12)]
    experiments = []
    best = None
    start = perf_counter()
    with threadpool_limits(limits=1):
        for features,algorithm,param in grid:
            model = pipeline(features,algorithm,param)
            t = perf_counter()
            model.fit(x,y)
            fit_seconds = perf_counter()-t
            t = perf_counter()
            predictions = model.predict(vx)
            latency = (perf_counter()-t)*1000/len(vx)
            report = classification_report(vy,predictions,labels=CLASSES,output_dict=True,zero_division=0)
            buf = io.BytesIO()
            joblib.dump(model,buf,compress=3)
            metrics = dict(features=features,algorithm=algorithm,param=param,macro_f1=report["macro avg"]["f1-score"],
                           min_f1=min(report[k]["f1-score"] for k in CLASSES),bytes=buf.tell(),
                           fit_seconds=fit_seconds,batch_ms_each=latency)
            experiments.append(metrics)
            rank = (metrics["macro_f1"],metrics["min_f1"],-buf.tell(),-latency)
            if best is None or rank>best:
                best,bundle,winner,chosen = rank,buf.getvalue(),model,metrics
    scores = winner.predict_proba(vx)
    choices = []
    for threshold in (.15,.25,.35,.45,.55,.65,.75):
        for margin in (.04,.08,.12,.18):
            answers = [score_result(t,winner.classes_,s,threshold,margin) for t,s in zip(vx,scores)]
            quality = selection(answers,vy)
            if quality["accepted"]:
                acc,cov = quality["accuracy"],quality["coverage"]
                choices.append(((acc>=.90,cov if acc>=.90 else acc,acc if acc>=.90 else cov),
                                threshold,margin,quality))
    _,threshold,margin,quality = max(choices,key=lambda c:c[0])
    tmp = MODEL.with_suffix(".tmp")
    tmp.write_bytes(bundle)
    tmp.replace(MODEL)
    save("split.json",split)
    meta = dict(version=VERSION,dataset_version="synthetic-ru-v1",versions=versions(),classes=list(CLASSES),
                dataset_sha256=digest(CORPUS.read_bytes()),sha256=digest(bundle),bytes=len(bundle),
                seed=SEED,split=dict(Counter(split.values())),near_cross_family_pairs=near,
                winner=chosen,validation=experiments,validation_selection=quality,threshold=threshold,
                margin=margin,training_seconds=perf_counter()-start)
    save(META.name,meta)
    return chosen


def evaluate_rows(rows,classifier):
    text,truth = columns(rows)
    answers = [classifier.predict(t) for t in text]
    pred = [a["predicted"] for a in answers]
    report = classification_report(truth,pred,labels=CLASSES,output_dict=True,zero_division=0)
    slices = {}
    for name,indices in (
        ("typo",[i for i,r in enumerate(rows) if r["tag"]=="typo"]),
        ("negation",[i for i,t in enumerate(text) if set(normalize(t).split()) & {"не","без","никакой","нет"}]),
        ("out_of_scope",[i for i,y in enumerate(truth) if y=="OUT_OF_SCOPE"])):
        if indices:
            slices[name] = {"n":len(indices),"accuracy":sum(pred[i]==truth[i] for i in indices)/len(indices)}
    errors = [dict(text=t,actual=y,predicted=a["predicted"],confidence=a["confidence"],fallback=a["fallback"])
              for t,y,a in zip(text,truth,answers) if y!=a["predicted"]]
    return dict(n=len(rows),accuracy=accuracy_score(truth,pred),report=report,selection=selection(answers,truth),
                matrix=confusion_matrix(truth,pred,labels=CLASSES).tolist(),errors=errors,slices=slices)


def evaluate():
    c = IntentClassifier()
    if c.model is None:
        raise ValueError(c.reason)
    meta = json.loads(META.read_bytes())
    if meta["dataset_sha256"]!=digest(CORPUS.read_bytes()):
        raise ValueError("Dataset changed since training")
    rows = load()
    split,_ = partition(rows)
    if split!=json.loads((ROOT/"split.json").read_bytes()):
        raise ValueError("Split mismatch")
    challenge = [json.loads(line) for line in (ROOT/"challenge.jsonl").read_text("utf8").splitlines()]
    main_texts = {normalize(r["text"]) for r in rows}
    if any(normalize(r["text"]) in main_texts for r in challenge):
        raise ValueError("Challenge overlap")
    test = evaluate_rows([r for r in rows if split[r["id"]]=="test"],c)
    hard = evaluate_rows([r for r in challenge if r["intent"]],c)
    ambiguous = [dict(text=r["text"],**c.predict(r["text"])) for r in challenge if not r["intent"]]
    metrics = dict(classes=CLASSES,test=test,challenge=hard,ambiguous=ambiguous,
                   distribution=dict(Counter(r["intent"] for r in rows)),
                   challenge_sha256=digest((ROOT/"challenge.jsonl").read_bytes()),
                   demo=[dict(text=t,**c.predict(t)) for t in DEMO])
    save("metrics.json",metrics)
    meta["evaluation"] = {k:dict(accuracy=v["accuracy"],macro_f1=v["report"]["macro avg"]["f1-score"],
                                 selection=v["selection"]) for k,v in (("test",test),("challenge",hard))}
    save(META.name,meta)
    from .intent_plots import plots
    plots(metrics,meta)
    return meta["evaluation"]
