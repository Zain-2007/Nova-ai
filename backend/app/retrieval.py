"""BM25 and multilingual-E5 retrieval over versioned knowledge snapshots."""

import json
import math
import os
import re
import unicodedata
from collections import Counter
from pathlib import Path
from threading import Lock

from rapidfuzz import process, fuzz

ROOT = Path(__file__).resolve().parents[2]
STOP = set("""a an all and are as at be been by can could did do does for from had has have how
i in is it its me my of on or please should so tell than that the their this to up us
was were what when where which who will with would you your
use tell share give provide list need want interested check planning around know find requirement
hai hain ho ka ke ki kia kya mein mjhe mujhe ko se aur par tak agar bata dein kitna kitni
batao bataiye do karni karna chahiye maloom phir acha zara iska iski uska uski is us dono
کے کی کا ہے ہیں میں کو سے اور کیا مجھے براہ کرم بتائیں پر کب کتنا کتنی""".split())

ALIASES = {
    "fees": "fee", "fees structure": "tuition fee", "cost": "fee", "charges": "fee",
    "tuition": "tuition fee", "fess": "fee", "feesing": "fee", "fیس": "fee",
    "فیس": "fee", "داخلہ": "admission", "حاضری": "attendance", "hazri": "attendance",
    "haazri": "attendance", "وظیفہ": "scholarship", "wazifa": "scholarship",
    "کتب خانہ": "library", "لائبریری": "library", "جرمانہ": "fine", "jurmana": "fine",
    "واپسی": "refund", "wapsi": "refund", "آخری تاریخ": "deadline", "akhri tareekh": "deadline",
    "کمپیوٹر سائنس": "computer science", "مصنوعی ذہانت": "artificial intelligence",
    "bs cs": "bs computer science", "bscs": "bs computer science",
    "bs ai": "bs artificial intelligence", "bsai": "bs artificial intelligence",
    "bus stop": "transport", "financial aid": "financial assistance",
    "dorm": "hostel", "dormitory": "hostel", "shuttle": "bus",
    "reimburse": "refund", "reimbursement": "refund", "cutoff": "deadline",
    "overdue": "overdue fine",
    "enrollment charges": "admission charge", "exam eligibility": "attendance requirement",
    "fees wapsi": "refund", "parhai ka doraniya": "degree duration",
}
ALIAS_RE = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True))) + r")(?!\w)")
TOKEN_RE = re.compile(r"[^\W_]+(?:[-'][^\W_]+)*", re.UNICODE)
MARKS = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed]")


def normalize(text):
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    return MARKS.sub("", text).translate(str.maketrans({"ي": "ی", "ك": "ک", "ـ": ""}))


def expand(text):
    return ALIAS_RE.sub(lambda m: ALIASES[m[0]], normalize(text))


def tokens(text):
    return [word for word in TOKEN_RE.findall(normalize(text)) if word not in STOP]


def evidence(record):
    text = record["content"]
    if record.get("conditions") and record["conditions"] not in text:
        text += " " + record["conditions"]
    return text


class BM25:
    def __init__(self, documents):
        self.documents = [Counter(document) for document in documents]
        self.lengths = [sum(document.values()) for document in self.documents]
        self.average = sum(self.lengths) / max(1, len(self.lengths))
        self.postings = {}
        for index, document in enumerate(self.documents):
            for word, frequency in document.items():
                self.postings.setdefault(word, []).append((index, frequency))
        self.idf = {
            word: math.log(1 + (len(documents) - len(entries) + .5) / (len(entries) + .5))
            for word, entries in self.postings.items()
        }

    def scores(self, query):
        result = Counter()
        for word in set(query):
            for index, frequency in self.postings.get(word, ()):
                norm = 1.2 * (.25 + .75 * self.lengths[index] / max(self.average, 1))
                result[index] += self.idf[word] * 2.2 * frequency / (norm + frequency)
        return result


class E5:
    def __init__(self, folder):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(4, os.cpu_count() or 1)
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(folder / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=192)
        padding_symbol = "<pad>"
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id(padding_symbol), pad_token=padding_symbol)
        self.inputs = {item.name for item in self.session.get_inputs()}
        self.lock = Lock()

    def encode(self, texts, kind):
        np = self.np
        output = []
        for start in range(0, len(texts), 24):
            with self.lock:
                batch = self.tokenizer.encode_batch([f"{kind}: {text}" for text in texts[start:start + 24]])
            mask = np.array([part.attention_mask for part in batch], dtype=np.int64)
            feed = {
                "input_ids": np.array([part.ids for part in batch], dtype=np.int64),
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(mask),
            }
            hidden = self.session.run(None, {key: value for key, value in feed.items() if key in self.inputs})[0]
            vectors = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1)[:, None]
            norms = np.linalg.norm(vectors, axis=1, keepdims=True)
            output.append((vectors / np.maximum(norms, 1e-12)).astype(np.float32))
        return np.concatenate(output)


class Retriever:
    def __init__(self, records, use_dense=True):
        self.records = records
        texts = [" ".join(str(row.get(key, "")) for key in ("title", "keywords", "subcategory", "content")) for row in records]
        self.search = BM25([tokens(text) for text in texts])
        self.title_tokens = [set(tokens(row["title"])) for row in records]
        self.entities = []
        self.facets = []
        for row in records:
            entity, _, field = row["title"].partition(" — ")
            keywords = [part.strip() for part in row.get("keywords", "").split(";")]
            field_at = next((index for index, part in enumerate(keywords) if part == field), 0)
            entity_aliases = [entity, *keywords[:field_at]] if field else [entity]
            self.entities.append([tuple(tokens(expand(alias))) for alias in entity_aliases if tokens(expand(alias))])
            fields = [field, *keywords[field_at:-1]] if field else []
            self.facets.append([tuple(tokens(expand(alias))) for alias in fields if tokens(expand(alias))])
        self.vocab = tuple(sorted(self.search.postings))
        self.encoder = None
        self.vectors = None
        self.dense_issue = "disabled" if not use_dense else "weights missing"
        folder = Path(os.environ.get("NOVA_E5_DIR", ROOT / "models" / "e5"))
        if use_dense and records and all((folder / name).is_file() for name in ("model.onnx", "tokenizer.json")):
            try:
                self.encoder = E5(folder)
                self.vectors = self.encoder.encode(texts, "passage")
                self.dense_issue = None
            except (ValueError, RuntimeError, OSError, ImportError) as exc:
                self.encoder = None
                self.dense_issue = type(exc).__name__
            except Exception as exc:
                # ONNX runtime exposes provider-specific exceptions.
                self.encoder = None
                self.dense_issue = type(exc).__name__
        self.thresholds = {}
        path = ROOT / "data" / "retrieval_calibration.json"
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.thresholds = raw.get(self.mode, {})

    @property
    def mode(self):
        return "hybrid" if self.encoder is not None else "lexical"

    def correct(self, query):
        corrected = []
        for word in tokens(expand(query)):
            if word in self.search.postings or len(word) < 5 or not word.isascii() or not word.isalpha():
                corrected.append(word)
                continue
            near = process.extractOne(word, self.vocab, scorer=fuzz.ratio, score_cutoff=84)
            corrected.append(near[0] if near else word)
        return corrected

    def rank(self, query, limit=6):
        clean = expand(query)
        query_words = self.correct(query)
        if not query_words or not self.records:
            return []
        lexical = self.search.scores(query_words)
        lex_top = [index for index, _ in lexical.most_common(32)]
        similarity = None
        sem_top = []
        if self.encoder is not None:
            sem_text = [normalize(query)]
            if clean != sem_text[0]:
                sem_text.append(clean)
            embeddings = self.encoder.encode(sem_text, "query")
            similarity = (self.vectors @ embeddings.T).max(axis=1)
            sem_top = list(map(int, similarity.argsort()[-32:][::-1]))
        rrf = Counter()
        for ranking in (lex_top, sem_top):
            for position, index in enumerate(ranking):
                rrf[index] += 1 / (40 + position + 1)
        result = []
        termset = set(query_words)
        original = set(tokens(clean))
        clean_tokens = " ".join(tokens(clean))
        strengths = [
            max((len(alias) for alias in aliases if set(alias) <= termset), default=0)
            for aliases in self.entities
        ]
        strong_entity = max(strengths)
        for index, fusion in rrf.items():
            title = " ".join(tokens(self.records[index]["title"]))
            title_overlap = len(termset & self.title_tokens[index]) / len(termset)
            field_overlap = max((len(termset & set(field)) / len(field) for field in self.facets[index]), default=0.)
            field_words = set().union(*(set(field) for field in self.facets[index]))
            field_signal = min(1., sum(self.search.idf.get(word, 0.) for word in original & field_words) / 13)
            entity = strengths[index]
            entity_boost = min(entity, 4) * .008 if entity == strong_entity else 0.
            phrase = .016 if len(title.split()) > 2 and title in clean_tokens else 0
            semantic = float(similarity[index]) if similarity is not None else 0.0
            score = fusion + .012 * title_overlap + .012 * field_overlap + .021 * field_signal + entity_boost + phrase
            confidence_signal = min(1., .55 * title_overlap + .25 * field_signal + .20 * min(entity, 3) / 3)
            result.append((score, semantic, float(lexical[index]), confidence_signal, self.records[index]))
        return sorted(result, key=lambda entry: entry[0], reverse=True)[:limit]

    def entity(self, query):
        termset = set(self.correct(query))
        matches = [
            (len(alias), index)
            for index, aliases in enumerate(self.entities)
            for alias in aliases
            if len(alias) >= 2 and set(alias) <= termset
        ]
        if not matches:
            return ""
        _, index = max(matches)
        return self.records[index]["title"].partition(" — ")[0]

    def answerable(self, hit):
        _, semantic, lexical, title_overlap, _ = hit
        if self.thresholds:
            return self.feature(hit) >= float(self.thresholds["threshold"])
        # Conservative prototype default until a validation-set threshold is available.
        return (lexical >= 5.0 and title_overlap >= .28) or semantic >= .86

    def feature(self, hit):
        _, semantic, lexical, title_overlap, _ = hit
        return max(0., semantic - .66) * 24 + math.log1p(lexical) + 1.75 * title_overlap

