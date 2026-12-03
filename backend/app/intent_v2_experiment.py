"""One fixed validation grid; independent test access is confined to evaluate()."""
from collections import Counter
import io
from time import perf_counter

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.naive_bayes import ComplementNB, MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC
from threadpoolctl import threadpool_limits

from .intent_classifier import IntentClassifier, context_only, score_result, versions
from .intent_data import CLASSES, digest, normalize
from .intent_v2_data import CRITICAL, ROOT, SEED, VERSION, challenge, frozen, light, load_json, save

GRID = [
    ("nb","word",.25,False,1,(3,5)), ("cnb","both",.25,False,.75,(3,5)),
    ("lr","word",4,False,1,(3,5)), ("lr","char",4,False,1,(3,5)),
    ("lr","both",4,False,1,(3,5)), ("lr","both",10,True,.75,(2,5)),
    ("lr","both",2,True,1.5,(3,6)), ("svm","char",1,False,1,(3,5)),
    ("svm","both",1,True,1,(2,5)), ("svm","both",2,False,.75,(3,6)),
]

DEMOS = [
    ("CREATE_OUTFIT","Одень меня полностью на встречу в 32500 тенге"),
    ("CREATE_OUTFIT","Требуется законченный комплект для чтения лекции"),
    ("UPDATE_BUDGET","Накинь 3500 к разрешённым тратам"),
    ("UPDATE_BUDGET","Теперь верхняя черта 24000, раньше было 28000"),
    ("REMOVE_BUDGET","Сотри потолок: за образ заплачу любую сумму"),
    ("REPLACE_ITEM","Вместо одних сапог подставь ботильоны, низ не менять"),
    ("MAKE_CHEAPER","Весь этот набор обойдётся дороговато, нужен более доступный аналог"),
    ("ALTERNATIVE","Какой ещё наряд можно собрать взамен первого целиком"),
    ("FIND_PRODUCT","Хочу купить светлую фланелевую сорочку, какие есть"),
    ("PRODUCT_INFO","У той фланелевой сорочки сколько размеров указано"),
    ("EXPLAIN","За счёт чего именно эти дерби победили в твоём подборе"),
    ("COMPLETE_OUTFIT","У меня есть береты и юбка, докупи к ним жакет"),
    ("UPDATE_PREFERENCES","Не предлагай лакированное, это постоянное пожелание"),
    ("PHOTO_ANALYSIS","Вот кадр из коридора, опиши одежду которую различишь"),
    ("STYLE_ADVICE","Какие текстуры принято сочетать с вельветовыми брюками"),
    ("REPLACE_ITEM","замини тока свитшот астальное нетрогай"),
    ("OUT_OF_SCOPE","Подскажи бюджет на ремонт шкафа для одежды"),
    (None,"А если тот?"),
]


def estimator(spec,folds):
    method,features,param,stem,weight,char_range = spec
    word = TfidfVectorizer(preprocessor=light if stem else normalize,ngram_range=(1,2),sublinear_tf=True)
    char = TfidfVectorizer(preprocessor=normalize,analyzer="char_wb",ngram_range=char_range,sublinear_tf=True)
    vector = {"word":word,"char":char,"both":FeatureUnion([("word",word),("char",char)],
              transformer_weights={"char":weight,"word":1})}[features]
    cls = {"nb":MultinomialNB(alpha=param),"cnb":ComplementNB(alpha=param),
           "lr":LogisticRegression(C=param,max_iter=400,random_state=SEED),
           "svm":LinearSVC(C=param,random_state=SEED)}
    pipe = Pipeline([("tfidf",vector),("classifier",cls[method])])
    return CalibratedClassifierCV(pipe,cv=folds,method="sigmoid",ensemble=False) if method=="svm" else pipe


def selective(correct,mask):
    n = int(mask.sum())
    errors = int((mask & ~correct).sum())
    return dict(accepted=n,coverage=float(mask.mean()),accuracy=1-errors/n if n else None,
                false_accept_rate=errors/len(mask),errors=errors)


def policy(scores,truth,texts):
    labels = np.asarray(CLASSES)[scores.argmax(axis=1)]
    critical = np.isin(labels,list(CRITICAL))
    correct = labels==truth
    ordered = np.sort(scores,axis=1)
    conf = ordered[:,-1]
    gap = conf-ordered[:,-2]
    context_ok = np.array([not context_only(t) for t in texts])
    curve = []
    best = None
    for t in (.20,.30,.40,.50,.60,.70,.80,.90):
        for margin in (.03,.09,.16):
            for extra in (0,.10):
                mask = (conf>=t+extra*critical) & (gap>=margin) & context_ok
                sel = selective(correct,mask)
                risky = selective(correct,mask & critical)
                acc = sel["accuracy"] or 0
                safe = acc>=.90 and (risky["accuracy"] or 0)>=.93 and risky["accepted"]>=12
                rank = (safe,sel["coverage"] if safe else acc,acc if safe else sel["coverage"],-extra)
                curve.append(dict(threshold=t,margin=margin,extra=extra,**sel,critical=risky))
                if best is None or rank>best:
                    best,winner = rank,curve[-1]
    return winner,curve


def train():
    rows,split = frozen()
    train_rows = [r for r in rows if split[r["id"]]=="train"]
    val = [r for r in rows if split[r["id"]]=="validation"]
    x,y = [r["text"] for r in train_rows],[r["intent"] for r in train_rows]
    vx,vy = [r["text"] for r in val],np.asarray([r["intent"] for r in val])
    groups = np.asarray([r["group_id"] for r in train_rows])
    folds = list(StratifiedGroupKFold(3,shuffle=True,random_state=SEED).split(x,y,groups))
    if any(set(groups[i]) & set(groups[j]) for i,j in folds):
        raise ValueError("Calibration family leakage")
    best = None
    grid = []
    start = perf_counter()
    with threadpool_limits(limits=1):
        for spec in GRID:
            model = estimator(spec,folds)
            t = perf_counter()
            model.fit(x,y)
            elapsed = perf_counter()-t
            t = perf_counter()
            scores = model.predict_proba(vx)
            latency = (perf_counter()-t)*1000/len(val)
            pred = model.classes_[scores.argmax(axis=1)]
            report = classification_report(vy,pred,labels=CLASSES,output_dict=True,zero_division=0)
            buf = io.BytesIO()
            joblib.dump(model,buf,compress=3)
            f1 = report["macro avg"]["f1-score"]
            critical = sum(report[k]["f1-score"] for k in CRITICAL)/len(CRITICAL)
            brier = float(np.mean(np.sum((scores-(vy[:,None]==model.classes_))**2,axis=1)))
            grid.append(dict(spec=spec,macro_f1=f1,critical_f1=critical,bytes=buf.tell(),fit_s=elapsed,
                             batch_ms=latency,brier=brier))
            rank = (f1,critical,-buf.tell(),-latency)
            if best is None or rank>best:
                best,bundle,selected,val_scores = rank,buf.getvalue(),grid[-1],scores
    choice,curve = policy(val_scores,vy,vx)
    meta = dict(version=VERSION,versions=versions(),classes=CLASSES,seed=SEED,
                manifest_sha256=digest((ROOT/"manifest.json").read_bytes()),sha256=digest(bundle),
                bytes=len(bundle),threshold=choice["threshold"],margin=choice["margin"],
                class_thresholds={c:choice["threshold"]+choice["extra"] for c in sorted(CRITICAL)},
                selected=selected,grid=grid,validation_policy=choice,curve=curve,training_seconds=perf_counter()-start)
    tmp = ROOT/"model.tmp"
    tmp.write_bytes(bundle)
    tmp.replace(ROOT/"model.joblib")
    save("model.json",meta)
    return selected


def assess(classifier,rows):
    truth = np.array([r["intent"] for r in rows])
    texts = [r["text"] for r in rows]
    scores = classifier.model.predict_proba(texts)
    answers = []
    score_only = []
    for t,s in zip(texts,scores):
        threshold = classifier.thresholds.get(classifier.model.classes_[s.argmax()],classifier.threshold)
        a = score_result(t,classifier.model.classes_,s,threshold,classifier.margin)
        answers.append(a)
        order = np.sort(s)
        score_only.append(order[-1]>=threshold and order[-1]-order[-2]>=classifier.margin)
    pred = np.array([a["predicted"] for a in answers])
    correct = pred==truth
    accepted = np.array([not a["fallback"] for a in answers])
    slices = {}
    for name,mask in (("typo",np.array([r["tag"]=="typo" for r in rows])),
                      ("negation",np.array([bool({"не","без","нет","нельзя"} & set(normalize(t).split())) for t in texts])),
                      ("out_of_scope",truth=="OUT_OF_SCOPE"),("critical_prediction",np.isin(pred,list(CRITICAL)))):
        if mask.any():
            slices[name] = dict(n=int(mask.sum()),accuracy=float(correct[mask].mean()),policy=selective(correct[mask],accepted[mask]))
    return dict(n=len(rows),accuracy=float(correct.mean()),
                report=classification_report(truth,pred,labels=CLASSES,output_dict=True,zero_division=0),
                matrix=confusion_matrix(truth,pred,labels=CLASSES).tolist(),score_only=selective(correct,np.array(score_only)),
                policy=selective(correct,accepted),slices=slices,
                errors=[dict(id=r["id"],text=r["text"],truth=r["intent"],**a) for r,a in zip(rows,answers)
                        if a["predicted"]!=r["intent"]])


def evaluate():
    rows,split = frozen()
    meta = load_json("model.json")
    if meta["manifest_sha256"]!=digest((ROOT/"manifest.json").read_bytes()):
        raise ValueError("Dataset changed after training")
    benchmark = [r for r in rows if split[r["id"]]=="test"]
    hard = challenge()
    out = {}
    for key,version in (("v1","ru-intent-1"),("v2",VERSION)):
        c = IntentClassifier(version)
        if not c.model:
            raise ValueError(c.reason)
        ambiguous = [dict(text=r["text"],**c.predict(r["text"])) for r in hard if not r["intent"]]
        demos = [dict(text=text,truth=truth,**c.predict(text)) for truth,text in DEMOS]
        out[key] = dict(test=assess(c,benchmark),challenge=assess(c,[r for r in hard if r["intent"]]),
                        ambiguous=ambiguous,demos=demos)
        start = perf_counter()
        for d in demos*10:
            c.predict(d["text"])
        out[key]["mean_ms"] = 1000*(perf_counter()-start)/(10*len(demos))
    save("metrics.json",out)
    return {k:v["test"]["report"]["macro avg"] for k,v in out.items()}
