#!/usr/bin/env python3
"""
Baut die handverlesene Starter-Sammlung (weather_quotes_starter.json).

Jeder Eintrag wird wortgetreu aus dem TextGrid-Poetry-Korpus gezogen
(git clone https://github.com/linhd-postdata/textgrid-poetry), damit der
Gedichttext exakt der Quelle entspricht. Kategorie, Temperatur und Stimmung
sind von Hand vergeben.

  python3 build_starter_set.py textgrid-poetry/json -o weather_quotes_starter.json
"""
import argparse
import hashlib
import json
import sys
import unicodedata
from pathlib import Path

# (Autor-Datei, Titel beginnt mit, erste Zeile beginnt mit, Anzahl Zeilen,
#  category, temperature, mood, time_of_day, season)
PICKS = [
    # --- Regen -------------------------------------------------------------
    ("Morgenstern", "Frühlingsregen", "Regne, regne", 4, "rain", "mild", "peaceful", "night", "spring"),
    ("Liliencron", "Die Birke", "Und wieder bin ich auf dem Weg", 4, "rain", "mild", "melancholic", None, None),
    ("Keller", "Regensommer", "Nasser Staub auf allen Wegen", 4, "rain", "mild", "melancholic", None, "summer"),
    ("Hoffmann von Fallersleben", "Regen, Regen", "Regen, Regen,", 4, "rain", "warm", "joyful", None, "summer"),
    ("Heine", "29. [Das ist ein schlechtes Wetter]", "Das ist ein schlechtes Wetter", 4, "rain", "cold", "melancholic", "night", None),
    ("Mörike", "Der Jäger", "Drei Tage Regen fort und fort", 4, "rain", "any", "melancholic", None, None),
    ("Dehmel", "Im Regen", "Trübsel'ger rauscht es", 4, "rain", "cool", "melancholic", None, "autumn"),
    ("Chamisso", "Der Szekler Landtag", "Es wollte nicht der böse West", 3, "rain", "cool", "melancholic", None, None),
    ("Lenau", "Der ewige Jude", "Nun kam ein Regen", 4, "rain", "cool", "melancholic", None, None),
    ("Geibel", "Auf dem Anstand", "Grau ist der Morgen", 4, "rain", "cold", "melancholic", "morning", "autumn"),
    # --- Schnee ------------------------------------------------------------
    ("Eichendorff", "Winternacht", "Verschneit liegt rings", 4, "snow", "cold", "melancholic", None, "winter"),
    ("Trakl", "Ein Winterabend", "Wenn der Schnee ans Fenster fällt", 4, "snow", "cold", "peaceful", "evening", "winter"),
    ("Heym", "Der Winter", "Der blaue Schnee liegt", 4, "snow", "cold", "mysterious", None, "winter"),
    ("Heine", "Zwei Ritter", "Sitzen heute am Kamine", 4, "snow", "cold", "peaceful", "night", "winter"),
    ("Keller", "Nikolai", "Leise zittert noch die Heide", 2, "snow", "cold", "peaceful", None, "winter"),
    ("Fontane", "Der erste Schnee", "Herbstsonnenschein", 4, "snow", "cool", "melancholic", None, "autumn"),
    ("Rückert", "[Ein Winter war's und keiner]", "Ein Winter war's und keiner", 4, "snow", "cold", "joyful", None, "winter"),
    ("Lenau", "Die nächtliche Fahrt", "Zu öd und traurig selbst", 4, "snow", "cold", "melancholic", "night", "winter"),
    ("Geibel", "Abschied von Lindau", "Schon stiebt es von den Wipfeln", 4, "snow", "cool", "melancholic", None, "autumn"),
    ("Droste-Hülshoff", "3. Der Loup Garou", "Hab' ich es nicht gedacht", 2, "snow", "cold", "joyful", None, "winter"),
    ("Hoffmann von Fallersleben", "5. [Jetzo, mein Püppelein]", "Draußen da ist es kalt", 4, "snow", "cold", "peaceful", "night", "winter"),
    ("Trakl", "Im Winter", "Der Acker leuchtet weiß und kalt", 4, "snow", "cold", "melancholic", None, "winter"),
    # --- Nebel -------------------------------------------------------------
    ("Mörike", "Septembermorgen", "Im Nebel ruhet noch die Welt", 6, "fog", "cool", "peaceful", "morning", "autumn"),
    ("Storm", "Oktoberlied", "Der Nebel steigt", 4, "fog", "cool", "joyful", None, "autumn"),
    ("Storm", "Die Stadt", "Am grauen Strand", 5, "fog", "cool", "melancholic", None, None),
    ("Storm", "Meeresstrand", "Graues Geflügel huschet", 4, "fog", "cool", "mysterious", "evening", None),
    ("Claudius", "Abendlied", "Der Mond ist aufgegangen", 6, "fog", "any", "peaceful", "night", None),
    ("Morgenstern", "Nebel am Wattenmeer", "Nebel, stiller Nebel", 3, "fog", "cool", "melancholic", None, None),
    ("Heine", "9. In der Frühe", "Auf dem Faubourg Saint-Marceau", 4, "fog", "cold", "melancholic", "morning", "autumn"),
    ("Heine", "12. [Der Abend kommt gezogen]", "Der Abend kommt gezogen", 4, "fog", "cool", "mysterious", "evening", None),
    ("Hoffmann von Fallersleben", "Einladung zur Kirmeß", "Der Nebel liegt auf Berg und Thal", 4, "fog", "cool", "melancholic", None, "autumn"),
    ("Lenau", "Nebel", "Du, trüber Nebel", 4, "fog", "cool", "melancholic", None, "autumn"),
    ("Dehmel", "Frieden der Nacht", "Tief im Gefild die blauen Nebel", 4, "fog", "mild", "peaceful", "night", None),
    # --- Sonne / klar ------------------------------------------------------
    ("Goethe", "Mailied", "Wie herrlich leuchtet", 4, "sun", "warm", "joyful", None, "spring"),
    ("Mörike", "Er ist's", "Frühling läßt sein blaues Band", 4, "sun", "mild", "joyful", None, "spring"),
    ("Eichendorff", "Frische Fahrt", "Laue Luft kommt blau geflossen", 2, "sun", "mild", "joyful", None, "spring"),
    ("Hebbel", "Herbstbild", "Dieß ist ein Herbsttag", 4, "sun", "mild", "peaceful", None, "autumn"),
    ("Rilke", "Herbsttag", "Befiehl den letzten Früchten", 4, "sun", "warm", "peaceful", None, "autumn"),
    ("Uhland", "Im Herbste", "Seid gegrüßt mit Frühlingswonne", 2, "sun", "mild", "joyful", None, "autumn"),
    ("Hoffmann von Fallersleben", "Maifest", "Sei gegrüßt, du heit'rer blauer Himmel", 4, "sun", "warm", "joyful", None, "spring"),
    ("Hoffmann von Fallersleben", "Wanderlust", "Sonnenschein, frische Luft", 2, "sun", "warm", "joyful", None, None),
    ("Keller", "Am Vorderrhein", "Es taucht ein Aar ins Wolkenlose", 2, "sun", "warm", "joyful", None, "summer"),
    ("Liliencron", "Una ex hisre morieris", "Es flammt der Horizont", 3, "sun", "hot", "peaceful", None, "summer"),
    ("Geibel", "Märchen", "Die Welt ist draußen voll Sonnenschein", 2, "sun", "warm", "joyful", None, "summer"),
    ("Geibel", "Auf dem Anstand", "Lau war die Luft", 2, "sun", "warm", "peaceful", None, "summer"),
    ("Ringelnatz", "Maler und Tierfreund", "Ein blauer Himmel, aus dem die Sonne", 2, "sun", "warm", "peaceful", None, "summer"),
    ("Meyer, Conrad", "Lenzfahrt", "Am Himmel wächst der Sonne Glut", 4, "sun", "mild", "joyful", None, "spring"),
    ("Eichendorff", "Mondnacht", "Die Luft ging durch die Felder", 4, "sun", "mild", "peaceful", "night", "summer"),
    # --- Wolken ------------------------------------------------------------
    ("Eichendorff", "6. [Wolken, wälderwärts gegangen]", "Wolken, wälderwärts gegangen", 4, "clouds", "any", "melancholic", None, None),
    ("Uhland", "Nachts", "Zum Himmel blick ich dann empor", 4, "clouds", "any", "mysterious", "night", None),
    ("Uhland", "Abendwolken", "Wolken seh ich abendwärts", 4, "clouds", "warm", "peaceful", "evening", "summer"),
    ("Keller", "17. [Ein lustiger Mediziner]", "Am Morgen ward ich ruhig", 4, "clouds", "any", "joyful", "morning", None),
    ("Geibel", "Lied", "Die Sonne brannte heiß am Tage", 4, "clouds", "mild", "peaceful", "evening", "summer"),
    ("Trakl", "Der Herbst des Einsamen", "Die Wolke wandert übern Weiherspiegel", 2, "clouds", "mild", "peaceful", None, "autumn"),
    # --- Gewitter ----------------------------------------------------------
    ("Lenau", "Die Heideschenke", "Die Heide war so still", 4, "storm", "warm", "mysterious", "evening", "summer"),
    ("Hebbel", "Liebeszauber", "Schwül wird diese Nacht", 4, "storm", "hot", "dramatic", "night", "summer"),
    ("Mörike", "Besuch in Urach", "Da, plötzlich, hör ich's", 4, "storm", "warm", "dramatic", None, "summer"),
    ("Liliencron", "Der Blitz und die Schwalbe", "Mürrisch zeigt ein grau Gewitter", 4, "storm", "warm", "dramatic", None, "summer"),
    ("Keller", "1. [Das ist doch eine üppige Zeit]", "Ich sehne mich nach Gewitternacht", 2, "storm", "warm", "dramatic", "night", "summer"),
    ("Storm", "Ein Epilog", "Und durch den ganzen Himmel rollen", 4, "storm", "mild", "joyful", None, "spring"),
    ("Morgenstern", "Der vergeßene Donner", "Ein Gewitter, im Vergehn", 2, "storm", "any", "joyful", None, None),
    ("Uhland", "Harald", "Wann Blitze zucken, Donner rollt", 4, "storm", "any", "dramatic", None, None),
    ("Trakl", "1. [Mond, als träte ein Totes]", "Zackige Blitze erhellen", 4, "storm", "mild", "mysterious", None, "spring"),
    ("Heym", "Der Baum", "Ein Wetter zieht sich gen Abend", 4, "storm", "hot", "dramatic", "evening", "summer"),
    ("Hoffmann von Fallersleben", "Natur und Kunst", "O große herrliche Natur", 4, "storm", "any", "dramatic", None, None),
    # --- Wind / Sturm ------------------------------------------------------
    ("Rilke", "Herbsttag", "Herr: es ist Zeit", 3, "wind", "cool", "melancholic", None, "autumn"),
    ("Lenau", "Herbstgefühl", "Mürrisch braust der Eichenwald", 4, "wind", "cold", "melancholic", None, "autumn"),
    ("Eichendorff", "Winternacht", "Der Wind nur geht bei stiller Nacht", 4, "wind", "cold", "peaceful", "night", "winter"),
    ("Mörike", "Der alte Turmhahn", "In Sturm und Wind und Regennacht", 2, "wind", "cold", "peaceful", "night", None),
    ("Liliencron", "Im Marschgarten", "Nach Osten beugt sich Baum", 4, "wind", "cool", "dramatic", None, None),
    ("Eichendorff", "Der Kranke", "»Nacht ist's ja draußen", 4, "wind", "any", "mysterious", "night", None),
    ("Droste-Hülshoff", "Donnerstag", "Winde rauschen, Flocken tanzen", 4, "wind", "cold", "joyful", None, "winter"),
    ("Heym", "Der Winter", "Der Sturm heult immer laut", 3, "wind", "cold", "dramatic", "night", "winter"),
    ("Lenau", "Nächtliche Wanderung", "Die Nacht ist finster, schwül und bang", 4, "wind", "warm", "melancholic", "night", None),
    ("Goethe", "Glückliche Fahrt", "Es säuseln die Winde", 3, "wind", "any", "joyful", None, None),
    ("Droste-Hülshoff", "Am Turme", "Ich steh auf hohem Balkone", 4, "wind", "any", "dramatic", None, None),
    # --- Frost -------------------------------------------------------------
    ("Keller", "Winternacht", "Nicht ein Flügelschlag", 4, "frost", "freezing", "peaceful", "night", "winter"),
    ("Geibel", "2. Winter", "Nun weht auf der Heide", 4, "frost", "freezing", "melancholic", None, "winter"),
    ("Geibel", "1. [Über die Fluren dahin im Schnee", "Statt der Rosen im Garten", 2, "frost", "freezing", "peaceful", None, "winter"),
    ("Morgenstern", "Nächtliche Bahnfahrt im Winter", "Und du denkst, wie durch die weißen", 4, "frost", "freezing", "melancholic", "night", "winter"),
    ("Meyer, Conrad", "Die Schlittschuhe", "An uns vorüber schoß ein Fackellauf", 4, "frost", "freezing", "mysterious", "night", "winter"),
    ("Hoffmann von Fallersleben", "O weh uns armen Gänsen", "Erst gestern ist uns eine Wake", 4, "frost", "freezing", "joyful", None, "winter"),
    ("Hoffmann von Fallersleben", "Sommer und Winter", "So komm' ich mit Reif", 2, "frost", "freezing", "joyful", None, "winter"),
    ("Eichendorff", "Herbstweh", "Es schüttelt die welken Blätter", 4, "frost", "cold", "melancholic", None, "autumn"),
    ("Liliencron", "Heidebilder", "Bis auf den schwarzen Schlammgrund", 4, "frost", "freezing", "melancholic", None, "winter"),
    # --- Hitze -------------------------------------------------------------
    ("Liliencron", "Sonntag Nachmittag", "Heiß ist's draußen", 2, "heat", "hot", "peaceful", None, "summer"),
    ("Dehmel", "Erwachen", "Schwüle Stille füllet", 3, "heat", "hot", "peaceful", "noon", "summer"),
    ("Heine", "87. [Der Tod, das ist die kühle Nacht]", "Der Tod, das ist die kühle Nacht", 2, "heat", "hot", "melancholic", None, "summer"),
    ("Geibel", "Romanze", "Überm Schloß und seinen Gärten", 4, "heat", "hot", "mysterious", "noon", "summer"),
    ("Liliencron", "Vier Augen sind im Wege", "Die Sommernacht liegt schwer und schwül", 2, "heat", "hot", "mysterious", "night", "summer"),
    ("Fontane", "Berliner Landwehr bei Langensalza", "Berliner Landwehr, Gewehr in Hand", 4, "heat", "hot", "dramatic", "noon", "summer"),
    ("Heym", "10. [Wie dichte Wolken liegen Dunst", "Wie dichte Wolken liegen Dunst", 4, "heat", "hot", "dramatic", "noon", "summer"),
]

# Lebensdaten für die Quellenangabe (alle vor 1956 gestorben, also gemeinfrei)
LIFE = {
    "Morgenstern": "1871–1914", "Liliencron": "1844–1909", "Keller": "1819–1890",
    "Hoffmann von Fallersleben": "1798–1874", "Heine": "1797–1856", "Mörike": "1804–1875",
    "Dehmel": "1863–1920", "Chamisso": "1781–1838", "Lenau": "1802–1850", "Geibel": "1815–1884",
    "Eichendorff": "1788–1857", "Trakl": "1887–1914", "Heym": "1887–1912", "Fontane": "1819–1898",
    "Rückert": "1788–1866", "Droste-Hülshoff": "1797–1848", "Storm": "1817–1888",
    "Claudius": "1740–1815", "Goethe": "1749–1832", "Hebbel": "1813–1863", "Rilke": "1875–1926",
    "Uhland": "1787–1862", "Ringelnatz": "1883–1934", "Meyer, Conrad": "1825–1898",
}


def display_name(name):
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
        return f"{first} {last}"
    return name


def norm(s):
    return unicodedata.normalize("NFC", s).strip()


def find(corpus_dir, author_key, title_prefix, first_line, n):
    for fp in sorted(Path(corpus_dir).glob("*.json")):
        if author_key.lower() not in fp.stem.lower():
            continue
        for poem in json.loads(fp.read_text(encoding="utf-8")):
            if not norm(poem["title"]).startswith(norm(title_prefix)):
                continue
            for stanza in poem["text"]:
                for i, line in enumerate(stanza):
                    if norm(line).startswith(norm(first_line)):
                        lines = [norm(v) for v in stanza[i:i + n]]
                        if len(lines) < n:
                            raise ValueError(f"Strophe zu kurz: {author_key} / {title_prefix}")
                        return poem, lines
    raise LookupError(f"nicht gefunden: {author_key} / {title_prefix} / {first_line}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus", help="textgrid-poetry/json")
    ap.add_argument("-o", "--output", default="weather_quotes_starter.json")
    args = ap.parse_args()

    quotes, errors = [], 0
    for author_key, title, first, n, cat, temp, mood, tod, season in PICKS:
        try:
            poem, lines = find(args.corpus, author_key, title, first, n)
        except (LookupError, ValueError) as e:
            print("FEHLER:", e, file=sys.stderr)
            errors += 1
            continue
        text = "\n".join(lines)
        author = display_name(poem["author"])
        quotes.append({
            "id": hashlib.sha1(f"{author}|{text}".encode()).hexdigest()[:10],
            "text": text,
            "category": cat,
            "temperature": temp,
            "mood": mood,
            "time_of_day": tod,
            "season": season,
            "length": len(text),
            "lines": len(lines),
            "author": author,
            "author_life": LIFE.get(author_key),
            "work": poem["title"].strip(),
            "type": "poem",
            "source": "TextGrid Digitale Bibliothek (via github.com/linhd-postdata/textgrid-poetry)",
            "license": "gemeinfrei (public domain)",
        })
        if len(text) > 220:
            print(f"Hinweis: {len(text)} Zeichen – {author}, {poem['title']}", file=sys.stderr)

    out = {
        "meta": {
            "description": "Handverlesene deutsche Wetter-Zitate aus gemeinfreier Lyrik für eine E-Ink-Wetteruhr.",
            "count": len(quotes),
            "categories": ["rain", "snow", "fog", "sun", "clouds", "storm", "wind", "frost", "heat"],
            "temperature_scale_celsius": {
                "freezing": "< 0", "cold": "0 bis 7", "cool": "7 bis 14", "mild": "14 bis 20",
                "warm": "20 bis 27", "hot": "> 27", "any": "passt immer",
            },
            "moods": ["melancholic", "peaceful", "joyful", "dramatic", "mysterious"],
            "notes": "Verszeilen sind durch \\n getrennt. Rechtschreibung wie in der Quelle (z. B. 'daß', 'Thal').",
        },
        "quotes": quotes,
    }
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(quotes)} Zitate -> {args.output}, {errors} Fehler", file=sys.stderr)


if __name__ == "__main__":
    main()
