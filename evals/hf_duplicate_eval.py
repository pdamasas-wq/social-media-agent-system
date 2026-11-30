# Reproduce: pip install fastembed && HF_HUB_DISABLE_XET=1 python evals/hf_duplicate_eval.py
"""Near-duplicate detection benchmark: lexical Jaccard vs multilingual embeddings.
Labelled pairs are hand-written evaluation data (not CELSIUM metrics). 1 = same post idea, 0 = different idea (same domain)."""
import re, time, json, statistics
PAIRS = [
 # same idea, same language, reworded
 ("A Jonas Mini on the pool terrace of a Michelin Key hotel in Styria, black Yakisugi outside.", "On a Styrian hotel's pool deck: our Jonas Mini, clad in charred Yakisugi timber.", 1),
 ("Our team carried every part of the Jonas Classic Lounge up the steps to a West Yorkshire terrace.", "Flat-pack delivery made it possible: the Jonas Classic Lounge was assembled on an elevated terrace in West Yorkshire.", 1),
 ("Thermal saunas are insulated in the walls, floor and roof for year-round use.", "Fully insulated from floor to roof, a Thermal sauna works in every season.", 1),
 ("Specify Celsium saunas with CAD and 3D files through Trade Access.", "Architects: Trade Access gives you CAD/3D files to specify our saunas.", 1),
 ("Tauras won the BIG SEE Product Design Award 2026.", "Recognition for Tauras: winner of the 2026 BIG SEE Product Design Award.", 1),
 ("In Marbella the villa wall was charred to match the Shou Sugi Ban sauna.", "A matching charred-wood feature wall ties the Marbella sauna to the villa.", 1),
 # same idea, different language
 ("A garden sauna in Shou Sugi Ban near Munich, with a wood-fired hot tub.", "Eine Gartensauna in Shou Sugi Ban bei München, mit holzbefeuertem Hot Tub.", 1),
 ("Built in our workshop in Šiauliai since 1994.", "Seit 1994 in unserer Werkstatt in Šiauliai gefertigt.", 1),
 ("A compact Ula Mini sauna on a rooftop balcony in the Netherlands.", "Een compacte Ula Mini sauna op een dakterras in Nederland.", 1),
 ("Black Yakisugi exterior, black alder interior.", "Extérieur en Yakisugi noir, intérieur en aulne noir.", 1),
 ("From six weeks, order to installation, with our own installation team.", "Desde seis semanas del pedido a la instalación, con nuestro propio equipo.", 1),
 ("Four bespoke indoor saunas for a design hotel in Willingen.", "Vier maßgefertigte Innensaunas für ein Designhotel in Willingen.", 1),
 # different ideas, same domain (hard negatives)
 ("A Jonas Mini on the pool terrace of a Michelin Key hotel in Styria.", "A Jonas Grand in Wuppertal with a Thermo Aspen interior.", 0),
 ("Thermal saunas are insulated in the walls, floor and roof.", "Craft saunas use interlocking 44 mm solid timber logs.", 0),
 ("Specify Celsium saunas with CAD and 3D files through Trade Access.", "How to get planning permission for a garden sauna in England.", 0),
 ("Tauras won the BIG SEE Product Design Award 2026.", "The Jonas sauna was featured in Dezeen Showroom.", 0),
 ("Our team carried every part up the steps to the terrace.", "Delivering a sauna to a remote alpine site by crane.", 0),
 ("A garden sauna in Shou Sugi Ban near Munich.", "Eine Eisbadewanne für die kalte Phase nach der Sauna.", 0),
 ("Built in our workshop in Šiauliai since 1994.", "Red light therapy panels for recovery at home.", 0),
 ("Black Yakisugi exterior, black alder interior.", "Extérieur en pin thermo-traité, intérieur en tremble clair.", 0),
 ("A compact Ula Mini sauna on a rooftop balcony.", "Een grote zwemspa voor de achtertuin.", 0),
 ("Four bespoke indoor saunas for a design hotel.", "What our five-year structural warranty covers.", 0),
 ("The sauna ritual: heat, cold, rest.", "Buying versus building a sauna: an honest cost comparison.", 0),
 ("Arc, the first sauna of the Signature Collection, with arched aluminium windows.", "Order your garden sauna in winter, enjoy it by spring.", 0),
]
tok = lambda s: set(re.findall(r"\w+", s.lower()))
def jacc(a, b): A, B = tok(a), tok(b); return len(A & B) / len(A | B)
def auc(scores, labels):
    pos = [s for s, l in zip(scores, labels) if l]; neg = [s for s, l in zip(scores, labels) if not l]
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))
def best_acc(scores, labels):
    return max(sum((s >= t) == bool(l) for s, l in zip(scores, labels)) / len(labels) for t in sorted(set(scores)))
labels = [l for *_, l in PAIRS]
cross = list(range(6, 12))
res = {}
js = [jacc(a, b) for a, b, _ in PAIRS]
res["lexical_jaccard"] = {"auc": round(auc(js, labels), 3), "best_threshold_accuracy": round(best_acc(js, labels), 3),
    "mean_score_cross_language_duplicates": round(statistics.fmean(js[i] for i in cross), 3)}
from fastembed import TextEmbedding
t0 = time.time(); m = TextEmbedding("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"); load = time.time() - t0
import numpy as np
t0 = time.time(); vecs = list(m.embed([x for a, b, _ in PAIRS for x in (a, b)])); emb_t = time.time() - t0
cos = lambda u, v: float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v)))
es = [cos(vecs[2 * i], vecs[2 * i + 1]) for i in range(len(PAIRS))]
res["multilingual_minilm_embeddings"] = {"auc": round(auc(es, labels), 3), "best_threshold_accuracy": round(best_acc(es, labels), 3),
    "mean_score_cross_language_duplicates": round(statistics.fmean(es[i] for i in cross), 3),
    "model_load_s": round(load, 1), "embed_48_texts_s": round(emb_t, 2)}
res["n_pairs"] = len(PAIRS); res["n_cross_language_pairs"] = len(cross)
print(json.dumps(res, indent=1))
pos = sorted(round(e, 3) for e, l in zip(es, labels) if l); neg = sorted(round(e, 3) for e, l in zip(es, labels) if not l)
print("embedding positives min..", pos[:3], "negatives max..", neg[-3:])
