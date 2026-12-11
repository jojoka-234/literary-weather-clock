#!/usr/bin/env python3
"""
Wetter-Zitate aus gemeinfreier deutscher Literatur extrahieren.

Liest Romane (ELTeC-TEI-XML, Projekt-Gutenberg-.txt, einfache .txt/.html)
und Gedichte (TextGrid-Poetry-JSON), zerlegt sie in Sätze bzw. Verszeilen,
behält Passagen mit passender Länge und Wetter-Signalwörtern und schreibt
sie als JSON mit Kategorie, Temperatur, Stimmung, Tageszeit, Jahreszeit
und Quellenangabe.

Nur Standardbibliothek, Python >= 3.8.

Beispiele
---------
  # 1) 100 deutsche Romane (1840-1920) aus ELTeC-deu direkt laden
  python3 extract_weather_quotes.py --fetch-eltec -o roh_romane.json

  # ...oder aus einem lokalen Klon (git clone https://github.com/COST-ELTeC/ELTeC-deu)
  python3 extract_weather_quotes.py --eltec ELTeC-deu -o roh_romane.json

  # 2) Eigene Textdateien (z. B. von gutenberg.org oder zeno.org kopiert)
  python3 extract_weather_quotes.py --txt buecher/ -o roh_eigene.json
  #    Autor/Titel werden aus "Autor - Titel.txt" bzw. dem Gutenberg-Kopf gelesen.

  # 3) Bücher von gutenberg.org per E-Book-Nummer laden
  python3 extract_weather_quotes.py --gutenberg-id 5323 --gutenberg-id 2229 -o roh_gutenberg.json

  # 4) Gedichte aus dem TextGrid-Poetry-Korpus
  #    (git clone https://github.com/linhd-postdata/textgrid-poetry)
  python3 extract_weather_quotes.py --poetry textgrid-poetry/json \
      --poets "Eichendorff,Mörike,Storm,Rilke,Heine,Trakl" -o roh_gedichte.json

Alles lässt sich kombinieren. --csv schreibt zusätzlich eine Tabelle zum
Durchsehen in Excel/LibreOffice.
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import html
import json
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path

CURRENT_YEAR = _dt.date.today().year
# In DE/AT/CH endet der Urheberschutz 70 Jahre nach dem Todesjahr (zum 1.1.).
PD_DEATH_YEAR_MAX = CURRENT_YEAR - 71

ELTEC_RAW = "https://raw.githubusercontent.com/COST-ELTeC/ELTeC-deu/master/"
TEI_NS = "{http://www.tei-c.org/ns/1.0}"
UA = "weather-quote-extractor/1.0 (python urllib)"

# ---------------------------------------------------------------------------
# Lexikon
# ---------------------------------------------------------------------------
# Jede Regel: (Regex auf das kleingeschriebene Wort, Gewicht, nur_Substantiv)
# nur_Substantiv=True heißt: das Wort muss im Original großgeschrieben sein
# (trennt "der Regen" von "sich regen", "der Sturm" von "stürmte").
WEATHER_RULES: dict[str, list[tuple[str, float, bool]]] = {
    "rain": [
        (r"regen(?!t(?:en|in|schaft)?$|erat|erier|sburg|stein|schirm|mantel)", 1.5, True),
        (r"regenschirm|regenmantel", 0.6, False),
        (r"^(ge|ver|be)?regn(et|ete|eten|erisch|ung)?", 1.5, False),
        (r"niesel|nieselt|wolkenbr[uü]ch|platzregen|regenschauer|regenguss|regenguß|regentropf", 2.0, False),
        (r"^tropfen$|^pfützen?$|triefend|durchnäss|durchnäß", 0.6, False),
    ],
    "snow": [
        (r"schnee(?!weiß|wittchen|ball)|schneit|geschneit|verschneit|schneeflock|schneegestöber|schneesturm", 2.0, False),
        (r"flocken|gestöber", 0.8, False),
    ],
    "fog": [
        (r"^nebel|nebel(?!haft)|neblig|nebelig|nebeln", 2.0, False),
        (r"^dunst|dunstig|diesig|^brodem", 1.0, False),
    ],
    "sun": [
        (r"sonnenschein|sonnenstrahl|sonnenlicht|sonnenglanz|sonnig|besonnt|wolkenlos", 2.0, False),
        (r"^sonne$|^sonnen$|mittagssonne|abendsonne|morgensonne|wintersonne|frühlingssonne|herbstsonne", 1.2, False),
        (r"blau(e|en|er)?$", 0.0, False),  # Platzhalter, siehe Kombi-Regel unten
    ],
    "clouds": [
        (r"^wolke|wolken(?!kratzer|kuckucks)|gewölk|bewölkt|wolkig", 1.5, False),
        (r"bleigrau|grauer himmel|verhangen", 1.0, False),
    ],
    "storm": [  # Gewitter
        (r"gewitter|unwetter|wetterleucht|donnerschlag|donnerrollen|donnergroll", 2.0, False),
        (r"^donner(n|te|nd|ten)?$|^donners$|^donnern", 1.2, False),
        (r"^blitz(e|es|en|strahl|schlag)?$|blitzstrahl", 1.0, False),
        (r"hagel|graupel", 2.0, False),
    ],
    "wind": [
        (r"^sturm|sturmwind|sturmes|stürme$|orkan|windsbraut|windstoß|windstoss|sturmwetter", 1.6, True),
        (r"stürmisch", 1.0, False),
        (r"(?<!sch)(?<!über)(?<!ver)wind(?!ung|el|hund|mühle|e$|en$|ige)|winde$|^winden$|^brise|^böe|^bö$|^lüfte|^lüftchen|^sausen", 1.2, False),
    ],
    "frost": [
        (r"^frost|fröste|^fror|friert|gefror|gefrier|^frieren", 1.8, False),
        (r"^eis$|^eise[s]?$|^eisig|eiszapf|eisblum|eiskalt|eisdecke|eisscholl|eiskristall|vereist", 1.8, False),
        (r"raureif|rauhreif|bereift|reifbedeckt", 1.3, False),
        (r"^reifs?$", 0.7, True),  # "Reif" = Raureif oder "reif" = reif; nur mit weiterem Signal
        (r"klirrend", 0.8, False),
    ],
    "heat": [
        (r"(?<!er)hitze|schwül|sommerglut|mittagsglut|sonnenglut|sengend|glutheiß|glühheiß|bruthitze", 2.0, False),
        (r"^dürre$|^dürrezeit", 1.5, True),
        (r"^heiß(e|en|er|es)?$|^heiss", 0.8, False),
        (r"^glut$", 0.6, False),
    ],
}

# Wendungen, die Wetterwörter enthalten, aber kein Wetter meinen.
NEGATIVE_PHRASES = [
    r"sturm und drang", r"donnerwetter", r"blitzschnell", r"wie der blitz",
    r"wie ein blitz", r"wie vom blitz", r"hitze des gefecht", r"in der hitze",
    r"aus heiterem himmel", r"ein sturm (?:der|des|von) ", r"sturm im wasserglas",
    r"sturm läuten", r"im sturm erober", r"sturmschritt", r"sturmlauf",
    r"das eis (?:war|ist) gebrochen", r"auf eis (?:gelegt|legen)",
    r"schnee von gestern", r"regen sich", r"regen ihn", r"regt? sich",
    r"donnerstag", r"sturm gelaufen", r"sturmmarsch", r"zum sturm", r"sturm laufen", r"hagel von", r"mit sturm", r"eine wolke (?:von|über)", r"wind davon bekommen", r"in den wind (?:geschlagen|reden|sprechen)",
    r"wolke von (?:staub|rauch)", r"nebel der", r"im nebel der",
]
NEGATIVE_RE = re.compile("|".join(NEGATIVE_PHRASES))

TEMPERATURE_RULES: dict[str, list[str]] = {
    "freezing": [r"eiskalt|bitterkalt|klirrend|grimmig\w* kälte|frost|^fror|gefror|eisig|erstarrt"],
    "cold":     [r"^kalt|^kälte|frösteln|fröstel|^frier|^fror|winterlich|^kühl\w*e nacht"],
    "cool":     [r"^kühl|^frisch(e|er|en)? (luft|wind|morgen)|herbstlich|^kühle"],
    "mild":     [r"^lau(e|en|er|es)?$|^mild|lind(e|en|er)?$|^lieblich"],
    "warm":     [r"^warm|^wärme|sonnig|sommerlich"],
    "hot":      [r"^heiß|hitze|schwül|glut|sengend|brütend|dürre"],
}
CATEGORY_DEFAULT_TEMP = {
    "snow": "cold", "frost": "freezing", "heat": "hot",
    "sun": None, "rain": None, "fog": None, "clouds": None, "storm": None, "wind": None,
}

MOOD_RULES: dict[str, list[str]] = {
    "melancholic": [r"trüb|traurig|trauer|wehmut|weh$|einsam|öde|düster|grau|schwermut|schwer$|"
                    r"tränen|weinen|weint|klag|verlassen|welk|vergänglich|seufz|kummer|elend|"
                    r"finster|trostlos|sehnsucht|abschied|leid$|tod|sterb|grab"],
    "peaceful":    [r"^still|ruhig|^ruhe|sanft|^leise|friedlich|^friede|sacht|schweig|schlummer|"
                    r"träum|behaglich|wohlig|^mild|^lind|^lau|weich"],
    "joyful":      [r"heiter|fröhlich|freude|freudig|lach|jubel|glänz|glanz|^hell|golden|funkel|"
                    r"leuchte|strahl|lust|herrlich|wonne|selig|glück|munter|blühe|blüt"],
    "dramatic":    [r"^tob|tobte|heul|peitsch|krach|brüll|wild|^ras(te|en|end)|wüt|gewaltig|"
                    r"schrecklich|furchtbar|entsetz|prassel|gepeitscht|tosen|toste|zerriss|zerschlag|angst"],
    "mysterious":  [r"gespenst|geheimnis|dämmer|schatten|unheimlich|rätsel|verschleier|schleier|"
                    r"spuk|geister|zauber|wunderbar|seltsam|fremd"],
}

TIME_RULES = {
    "morning": [r"^morgens$|morgenrot|morgenröte|morgenluft|morgensonne|morgennebel|frühmorgen|"
                r"sonnenaufgang|^frühe$|tagesanbruch|^morgendämmer"],
    "noon":    [r"^mittag|mittagssonne|mittagsglut|mittagshitze"],
    "evening": [r"^abend|abendrot|abendsonne|abenddämmer|sonnenuntergang|dämmerung"],
    "night":   [r"^nacht|nächt|mitternacht|^mond|sterne|mondschein|nachts$"],
}
# "Morgen" großgeschrieben mitten im Satz = der Morgen (nicht "morgen")
MORNING_NOUN_RE = re.compile(r"(?<=\s)(?:am|vom|jeden|diesen|einen|des|dem|der)\s+Morgen\b")

SEASON_RULES = {
    "spring": [r"frühling|frühjahr|^lenz|^mai$|^april|^märz|maien|blüte"],
    "summer": [r"^sommer|^juni$|^juli$|^august$|ernte|^heu"],
    "autumn": [r"^herbst|^oktober|^november|^september|^laub|welk"],
    "winter": [r"^winter|^dezember|^januar|^februar|weihnacht|advent"],
}

CATEGORY_PRIORITY = ["storm", "snow", "rain", "fog", "frost", "heat", "wind", "sun", "clouds"]


def _compile(rules):
    return {k: [re.compile(p) for p in v] for k, v in rules.items()}


WEATHER_RE = {k: [(re.compile(p), w, noun) for p, w, noun in v] for k, v in WEATHER_RULES.items()}
TEMP_RE = _compile(TEMPERATURE_RULES)
MOOD_RE = _compile(MOOD_RULES)
TIME_RE = _compile(TIME_RULES)
SEASON_RE = _compile(SEASON_RULES)

CONTEXT_RE = re.compile(r"\b(himmel\w*|luft|wetter|draußen|landschaft|horizont|fenster\w*|"
                        r"wehte|fiel(?:en)?|lag(?:en)? über|felder|wiese\w*|wald\w*|berg\w*|see|straße\w*|"
                        r"dächer\w*|garten|tag(?:e|es)?|morgen|abend|nacht)\b")
WORD_RE = re.compile(r"[A-Za-zÄÖÜäöüßéèàâêîôûç]+")


def words_of(text: str) -> list[tuple[str, str]]:
    """(original, kleingeschrieben) für jedes Wort."""
    return [(w, w.lower()) for w in WORD_RE.findall(text)]


def score_rules(words, compiled) -> Counter:
    c = Counter()
    for _orig, low in words:
        for key, pats in compiled.items():
            for p in pats:
                if p.search(low):
                    c[key] += 1
                    break
    return c


def classify(text: str, is_verse: bool = False) -> dict | None:
    low_text = text.lower()
    words = words_of(text)
    scores: Counter = Counter()
    hits: dict[str, list[str]] = defaultdict(list)

    neg = NEGATIVE_RE.search(low_text)
    for i, (orig, low) in enumerate(words):
        for cat, rules in WEATHER_RE.items():
            for rx, weight, noun_only in rules:
                if weight <= 0 or not rx.search(low):
                    continue
                if noun_only and not orig[0].isupper():
                    continue
                # Wort am Satzanfang ist immer groß – Substantiv-Test dort unsicher
                if noun_only and i == 0 and cat == "rain" and low in ("regen",):
                    weight *= 0.7
                scores[cat] += weight
                hits[cat].append(orig)
                break

    # Kombi-Regel: blauer Himmel = sonnig
    if re.search(r"blaue[nmr]? himmel|himmel (war|ist|wölbte sich) (tief|wolkenlos|klar|blau)", low_text):
        scores["sun"] += 1.5
        hits["sun"].append("blauer Himmel")

    if not scores:
        return None

    if neg:
        for cat in list(scores):
            scores[cat] -= 1.5
    best_score = max(scores.values())
    if best_score < 1.2:
        return None

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], CATEGORY_PRIORITY.index(kv[0])))
    category = ranked[0][0]
    secondary = [c for c, s in ranked[1:] if s >= 1.0]

    # Temperatur
    t = score_rules(words, TEMP_RE)
    temperature = None
    if t:
        order = ["freezing", "cold", "cool", "mild", "warm", "hot"]
        temperature = sorted(t.items(), key=lambda kv: (-kv[1], order.index(kv[0])))[0][0]
    if temperature is None:
        temperature = CATEGORY_DEFAULT_TEMP.get(category)
    if temperature is None and "snow" in secondary:
        temperature = "cold"

    # Stimmung
    m = score_rules(words, MOOD_RE)
    if category == "storm" or category == "wind" and scores["wind"] >= 3:
        m["dramatic"] += 0.5
    mood = "neutral"
    if m:
        mood_order = ["melancholic", "dramatic", "mysterious", "peaceful", "joyful"]
        mood = sorted(m.items(), key=lambda kv: (-kv[1], mood_order.index(kv[0])))[0][0]

    # Tageszeit / Jahreszeit
    tod_c = score_rules(words, TIME_RE)
    if MORNING_NOUN_RE.search(text):
        tod_c["morning"] += 1
    time_of_day = tod_c.most_common(1)[0][0] if tod_c else None
    season_c = score_rules(words, SEASON_RE)
    if category in ("snow", "frost") and not season_c:
        season_c["winter"] += 0.5
    season = season_c.most_common(1)[0][0] if season_c else None

    # Vertrauen: wie eindeutig ist das Wetter-Signal?
    conf = min(1.0, best_score / 3.0)
    if re.search(r"\bwie (ein|eine|der|die|das)\b", low_text) and best_score < 2.5:
        conf *= 0.7  # mögliches Gleichnis ("wie ein Gewitter")
    if neg:
        conf *= 0.6
    # Kontext, der für echte Wetterbeschreibung spricht (Himmel, Luft, draußen ...)
    ctx = len(CONTEXT_RE.findall(low_text))
    conf = min(1.0, conf + 0.1 * min(ctx, 3))

    return {
        "category": category,
        "secondary": secondary,
        "temperature": temperature or "any",
        "mood": mood,
        "time_of_day": time_of_day,
        "season": season,
        "confidence": round(conf, 2),
        "signal_words": sorted(set(sum((hits[c] for c in [category] + secondary), []))),
    }


# ---------------------------------------------------------------------------
# Satzzerlegung
# ---------------------------------------------------------------------------
ABBREV = {
    "z", "b", "bzw", "d", "h", "dr", "hr", "fr", "frl", "st", "st", "nr", "s", "u", "w",
    "vgl", "ca", "etc", "usw", "ff", "bd", "kap", "prof", "geh", "rath", "rat", "v",
    "gen", "lt", "kgl", "mr", "mrs", "mme", "mlle", "m", "a", "o", "i", "e", "j", "k",
    "co", "p", "l", "n", "r", "t", "c", "g", "f", "jun", "sen", "ev", "kath", "inkl",
    "evtl", "ggf", "sog", "allg", "abs", "art", "str", "ebd", "dgl", "desgl", "gest",
    "geb", "hl", "sr", "se", "ew", "exc", "exz", "herrn", "dir",
}
BOUNDARY_RE = re.compile(r"[.!?…]+[»«\"“”‘’'\)\]]*\s+")
NEXT_START_RE = re.compile(r"[»«\"“”„‚‘\(\[–—\-]*\s*[A-ZÄÖÜ]")


def split_sentences(text: str) -> list[str]:
    sents, start = [], 0
    for m in BOUNDARY_RE.finditer(text):
        end = m.end()
        if not NEXT_START_RE.match(text, end):
            continue
        head = text[start:m.start()]
        last = re.search(r"([A-Za-zÄÖÜäöüß0-9]+)$", head)
        if last:
            tok = last.group(1)
            if text[m.start()] == "." and (tok.lower() in ABBREV or tok.isdigit()):
                continue
        sents.append(text[start:end].strip())
        start = end
    tail = text[start:].strip()
    if tail:
        sents.append(tail)
    return sents


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    s = s.replace("­", "").replace("¬", "")
    s = re.sub(r"(\w)-\s*\n\s*([a-zäöüß])", r"\1\2", s)  # Silbentrennung
    s = re.sub(r"\s+", " ", s)
    s = s.replace(" ,", ",").replace(" .", ".")
    return s.strip()


QUOTE_PAIRS = [("»", "«"), ("„", "“"), ("(", ")")]


def quality_ok(s: str, min_len: int, max_len: int) -> bool:
    if not (min_len <= len(s) <= max_len):
        return False
    core = s.lstrip("»«„\"“‚‘–—- (")
    if not core or not core[0].isupper():
        return False
    if not re.search(r"[.!?…][»«\"“”‘’'\)]*$", s):
        return False
    if len(re.findall(r"\d", s)) > 2 or "[" in s or "]" in s or "http" in s:
        return False
    if len(s.split()) < 10:
        return False
    for a, b in QUOTE_PAIRS:
        if s.count(a) != s.count(b):
            # halb abgeschnittene wörtliche Rede: Zeichen außen entfernen erlaubt
            if not (s.count(a) + s.count(b) == 1 and (s.startswith(a) or s.endswith(b))):
                return False
    return True


def clean_quote(s: str) -> str:
    """Einzelne öffnende/schließende Anführungszeichen ohne Gegenstück entfernen."""
    for a, b in QUOTE_PAIRS[:2]:
        if s.count(a) + s.count(b) == 1:
            s = s.replace(a, "").replace(b, "")
    return s.strip(" –—-")


# ---------------------------------------------------------------------------
# Quellen einlesen
# ---------------------------------------------------------------------------
class Work:
    def __init__(self, author, title, year=None, author_death=None, source="", license_="public domain"):
        self.author = author
        self.title = title
        self.year = year
        self.author_death = author_death
        self.source = source
        self.license = license_
        self.paragraphs: list[str] = []
        self.verses: list[list[str]] = []  # Strophen (nur Gedichte)

    def is_public_domain(self) -> bool | None:
        if self.author_death is None:
            return None
        return self.author_death <= PD_DEATH_YEAR_MAX


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def display_name(name: str) -> str:
    """'Fontane, Theodor (1819-1898)' -> 'Theodor Fontane'"""
    name = re.sub(r"\s*\(.*?\)\s*", "", name or "").strip()
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
        return f"{first} {last}".strip()
    return name


def parse_tei(data: bytes, source: str, meta: dict | None = None) -> Work:
    root = ET.fromstring(data)
    title_el = root.find(f".//{TEI_NS}titleStmt/{TEI_NS}title")
    author_el = root.find(f".//{TEI_NS}titleStmt/{TEI_NS}author")
    title = (title_el.text or "").split(":")[0].strip() if title_el is not None else "?"
    author_raw = "".join(author_el.itertext()) if author_el is not None else ""
    death = None
    m = re.search(r"\((\d{4})\s*-\s*(\d{4})\)", author_raw)
    if m:
        death = int(m.group(2))
    year = None
    first = root.find(f".//{TEI_NS}bibl[@type='firstEdition']/{TEI_NS}date")
    if first is not None and first.text and re.match(r"\d{4}", first.text):
        year = int(first.text[:4])
    if meta:
        title = meta.get("title") or title
        if meta.get("author-death", "NA").isdigit():
            death = int(meta["author-death"])
        if not year and meta.get("first-edition", "NA").isdigit():
            year = int(meta["first-edition"])
    w = Work(display_name(author_raw), title, year, death, source,
             "public domain (text); TEI markup CC BY 4.0, ELTeC / COST Action CA16204")
    body = root.find(f".//{TEI_NS}text")
    if body is None:
        return w
    for p in body.iter(f"{TEI_NS}p"):
        t = normalize("".join(p.itertext()))
        if t:
            w.paragraphs.append(t)
    return w


def load_eltec_dir(path: Path) -> list[Work]:
    meta = {}
    tsv = path / "ELTeC-deu_metadata.tsv"
    if tsv.exists():
        with open(tsv, encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                meta[row["filename"]] = row
    files = sorted((path / "level1").glob("*.xml")) if (path / "level1").exists() else sorted(path.glob("*.xml"))
    works = []
    for fp in files:
        works.append(parse_tei(fp.read_bytes(),
                               f"ELTeC-deu {fp.stem}, https://github.com/COST-ELTeC/ELTeC-deu",
                               meta.get(fp.stem)))
    return works


def load_eltec_remote(cache: Path, limit: int | None) -> list[Work]:
    cache.mkdir(parents=True, exist_ok=True)
    tsv_path = cache / "ELTeC-deu_metadata.tsv"
    if not tsv_path.exists():
        tsv_path.write_bytes(fetch(ELTEC_RAW + "ELTeC-deu_metadata.tsv"))
    (cache / "level1").mkdir(exist_ok=True)
    with open(tsv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    rows = [r for r in rows if r.get("filename", "").startswith("DEU")]
    if limit:
        rows = rows[:limit]
    for i, r in enumerate(rows, 1):
        dst = cache / "level1" / f"{r['filename']}.xml"
        if not dst.exists():
            print(f"  lade {r['filename']} ({i}/{len(rows)}) {r.get('title', '')[:40]}", file=sys.stderr)
            dst.write_bytes(fetch(f"{ELTEC_RAW}level1/{r['filename']}.xml"))
    works = load_eltec_dir(cache)
    keep = {r["filename"] for r in rows}
    return [w for w in works if w.source.split()[1].rstrip(",") in keep]


GUTENBERG_START = re.compile(r"\*\*\*\s*START OF (THE|THIS) PROJECT GUTENBERG.*?\*\*\*", re.I)
GUTENBERG_END = re.compile(r"\*\*\*\s*END OF (THE|THIS) PROJECT GUTENBERG", re.I)


def text_to_paragraphs(raw: str) -> list[str]:
    raw = raw.replace("\r\n", "\n")
    paras = re.split(r"\n\s*\n", raw)
    return [normalize(p) for p in paras if p.strip()]


def parse_txt(raw: str, source: str, fallback_name: str) -> Work:
    author = title = None
    m = re.search(r"^Title:\s*(.+)$", raw, re.M)
    if m:
        title = m.group(1).strip()
    m = re.search(r"^Author:\s*(.+)$", raw, re.M)
    if m:
        author = m.group(1).strip()
    s = GUTENBERG_START.search(raw)
    if s:
        raw = raw[s.end():]
    e = GUTENBERG_END.search(raw)
    if e:
        raw = raw[:e.start()]
    if not (author and title):
        if " - " in fallback_name:
            a, t = fallback_name.split(" - ", 1)
            author, title = author or a.strip(), title or t.strip()
        else:
            title = title or fallback_name
            author = author or "Unbekannt"
    w = Work(author, title, source=source)
    w.paragraphs = text_to_paragraphs(raw)
    return w


class _ParaHTML(HTMLParser):
    BLOCK = {"p", "div", "br", "h1", "h2", "h3", "h4", "li", "blockquote"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        if tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head") and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self.parts.append("\n\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(raw: str) -> str:
    p = _ParaHTML()
    p.feed(raw)
    return html.unescape("".join(p.parts))


def decode(b: bytes) -> str:
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace")


def load_txt_paths(paths: list[str]) -> list[Work]:
    works = []
    files = []
    for p in paths:
        pp = Path(p)
        if pp.is_dir():
            files += sorted(x for x in pp.rglob("*") if x.suffix.lower() in (".txt", ".html", ".htm", ".xml"))
        else:
            files.append(pp)
    for fp in files:
        raw = decode(fp.read_bytes())
        if fp.suffix.lower() == ".xml" and "tei-c.org" in raw[:3000]:
            works.append(parse_tei(raw.encode("utf-8"), str(fp)))
            continue
        if fp.suffix.lower() in (".html", ".htm"):
            raw = html_to_text(raw)
        works.append(parse_txt(raw, str(fp), fp.stem))
    return works


def load_gutenberg(ids: list[int], cache: Path) -> list[Work]:
    cache.mkdir(parents=True, exist_ok=True)
    works = []
    for i in ids:
        dst = cache / f"pg{i}.txt"
        url = f"https://www.gutenberg.org/cache/epub/{i}/pg{i}.txt"
        if not dst.exists():
            print(f"  lade Gutenberg #{i}", file=sys.stderr)
            dst.write_bytes(fetch(url))
        works.append(parse_txt(decode(dst.read_bytes()), f"Project Gutenberg #{i}, https://www.gutenberg.org/ebooks/{i}", f"pg{i}"))
    return works


def load_poetry(path: Path, poets: list[str] | None) -> list[Work]:
    files = sorted(path.glob("*.json")) if path.is_dir() else [path]
    works = []
    for fp in files:
        if poets and not any(p.lower() in fp.stem.lower() for p in poets):
            continue
        data = json.loads(fp.read_text(encoding="utf-8"))
        for poem in data:
            if poets and not any(p.lower() in poem.get("author", "").lower() for p in poets):
                continue
            w = Work(display_name(poem.get("author", "")), poem.get("title", "").strip(),
                     source="TextGrid Digitale Bibliothek via https://github.com/linhd-postdata/textgrid-poetry",
                     license_="public domain (text); TextGrid corpus CC BY 3.0")
            w.verses = [[normalize(v) for v in st if v.strip()] for st in poem.get("text", [])]
            works.append(w)
    return works


# ---------------------------------------------------------------------------
# Extraktion
# ---------------------------------------------------------------------------
def candidates_prose(work: Work, min_len, max_len):
    for para in work.paragraphs:
        for s in split_sentences(para):
            if quality_ok(s, min_len, max_len):
                yield clean_quote(s)


def candidates_verse(work: Work, min_len, max_len):
    """Fenster aus 2-4 aufeinanderfolgenden Versen einer Strophe."""
    for stanza in work.verses:
        n = len(stanza)
        for size in (4, 3, 2):
            for i in range(0, max(0, n - size + 1)):
                lines = stanza[i:i + size]
                # nur vollständige Sätze: Anfang an Strophen-/Satzgrenze, Ende mit Satzzeichen
                starts_clean = i == 0 or re.search(r"[.!?;:]\W*$", stanza[i - 1])
                ends_clean = re.search(r"[.!?][»«\"“”‘’')]*$|[;:]$", lines[-1])
                if not (starts_clean and ends_clean):
                    continue
                text = "\n".join(lines)
                if min_len <= len(text) <= max_len:
                    yield text


def quote_id(author, text):
    return hashlib.sha1(f"{author}|{text}".encode("utf-8")).hexdigest()[:10]


def extract(works: list[Work], args) -> list[dict]:
    out, seen = [], set()
    per_work = Counter()
    for w in works:
        pd = w.is_public_domain()
        if pd is False and not args.allow_non_pd:
            print(f"  übersprungen (nicht gemeinfrei, † {w.author_death}): {w.author} – {w.title}", file=sys.stderr)
            continue
        is_verse = bool(w.verses)
        gen = candidates_verse(w, args.min_len_verse, args.max_len) if is_verse else candidates_prose(w, args.min_len, args.max_len)
        best_for_poem = {}
        for text in gen:
            c = classify(text.replace("\n", " "), is_verse=is_verse)
            if not c or c["confidence"] < args.min_confidence:
                continue
            key = re.sub(r"\W+", "", text.lower())[:120]
            if key in seen:
                continue
            item = {
                "id": quote_id(w.author, text),
                "text": text,
                **c,
                "length": len(text),
                "author": w.author,
                "work": w.title,
                "year": w.year,
                "type": "poem" if is_verse else "prose",
                "source": w.source,
                "license": w.license,
            }
            if is_verse:
                # pro Gedicht nur den besten Ausschnitt behalten (überlappende Fenster)
                prev = best_for_poem.get("x")
                if prev is None or (item["confidence"], -item["length"]) > (prev["confidence"], -prev["length"]):
                    best_for_poem["x"] = item
                continue
            seen.add(key)
            out.append(item)
            per_work[w.title] += 1
        if is_verse and "x" in best_for_poem:
            it = best_for_poem["x"]
            seen.add(re.sub(r"\W+", "", it["text"].lower())[:120])
            out.append(it)

    # Pro Werk begrenzen, damit einzelne Romane nicht dominieren
    if args.max_per_work:
        grouped = defaultdict(list)
        for q in out:
            grouped[(q["author"], q["work"])].append(q)
        out = []
        for _, qs in grouped.items():
            qs.sort(key=lambda q: (-q["confidence"], q["length"]))
            out += qs[:args.max_per_work]
    out.sort(key=lambda q: (q["category"], -q["confidence"], q["author"]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_argument_group("Quellen")
    src.add_argument("--eltec", help="lokaler Klon von ELTeC-deu (Ordner mit level1/)")
    src.add_argument("--fetch-eltec", action="store_true", help="ELTeC-deu (100 Romane) von GitHub laden")
    src.add_argument("--eltec-limit", type=int, help="nur die ersten N ELTeC-Romane laden")
    src.add_argument("--txt", nargs="+", default=[], help=".txt/.html/.xml-Dateien oder Ordner")
    src.add_argument("--gutenberg-id", type=int, action="append", default=[], help="E-Book-Nr. auf gutenberg.org")
    src.add_argument("--poetry", help="TextGrid-Poetry json/-Ordner oder einzelne Autor-JSON")
    src.add_argument("--poets", help="Kommagetrennte Namensteile, z. B. 'Eichendorff,Mörike'")
    src.add_argument("--cache", default=".quote_cache", help="Download-Cache (Standard: .quote_cache)")

    flt = ap.add_argument_group("Filter")
    flt.add_argument("--min-len", type=int, default=80)
    flt.add_argument("--max-len", type=int, default=220)
    flt.add_argument("--min-len-verse", type=int, default=50)
    flt.add_argument("--min-confidence", type=float, default=0.45)
    flt.add_argument("--max-per-work", type=int, default=40, help="0 = unbegrenzt")
    flt.add_argument("--allow-non-pd", action="store_true",
                     help="auch Autor:innen aufnehmen, die vor weniger als 70 Jahren starben")

    ap.add_argument("-o", "--output", default="weather_quotes_raw.json")
    ap.add_argument("--csv", help="zusätzlich CSV zum Durchsehen schreiben")
    args = ap.parse_args(argv)

    cache = Path(args.cache)
    works: list[Work] = []
    if args.eltec:
        works += load_eltec_dir(Path(args.eltec))
    if args.fetch_eltec:
        works += load_eltec_remote(cache / "eltec", args.eltec_limit)
    if args.txt:
        works += load_txt_paths(args.txt)
    if args.gutenberg_id:
        works += load_gutenberg(args.gutenberg_id, cache / "gutenberg")
    if args.poetry:
        poets = [p.strip() for p in args.poets.split(",")] if args.poets else None
        works += load_poetry(Path(args.poetry), poets)
    if not works:
        ap.error("Keine Quelle angegeben (--fetch-eltec, --eltec, --txt, --gutenberg-id oder --poetry).")

    print(f"{len(works)} Werke geladen, extrahiere …", file=sys.stderr)
    quotes = extract(works, args)

    result = {
        "meta": {
            "generated": _dt.datetime.now().isoformat(timespec="seconds"),
            "count": len(quotes),
            "categories": ["rain", "snow", "fog", "sun", "clouds", "storm", "wind", "frost", "heat"],
            "temperature_scale_celsius": {
                "freezing": "< 0", "cold": "0 bis 7", "cool": "7 bis 14", "mild": "14 bis 20",
                "warm": "20 bis 27", "hot": "> 27", "any": "passt immer",
            },
            "moods": ["melancholic", "peaceful", "joyful", "dramatic", "mysterious", "neutral"],
            "note": "Automatisch klassifiziert (Regeln). Vor der Nutzung durchsehen; "
                    "'confidence' und 'signal_words' helfen beim Aussortieren.",
        },
        "quotes": quotes,
    }
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.csv:
        cols = ["id", "category", "secondary", "temperature", "mood", "time_of_day", "season",
                "confidence", "length", "text", "author", "work", "year", "type", "signal_words"]
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as f:
            wr = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", delimiter=";")
            wr.writeheader()
            for q in quotes:
                row = dict(q)
                row["secondary"] = ",".join(q["secondary"])
                row["signal_words"] = ",".join(q["signal_words"])
                wr.writerow(row)

    cats = Counter(q["category"] for q in quotes)
    print(f"{len(quotes)} Zitate -> {args.output}", file=sys.stderr)
    for c, n in cats.most_common():
        print(f"  {c:8s} {n}", file=sys.stderr)


if __name__ == "__main__":
    main()
