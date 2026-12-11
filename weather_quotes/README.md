# Wetter-Zitate für die Literatur-Wetteruhr

Alle Texte sind gemeinfrei (Autor:innen vor 1956 gestorben), jede Zeile trägt Autor, Werk und Quelle.

## Dateien

| Datei | Inhalt |
|---|---|
| `weather_quotes_starter.json` | **92 handverlesene Gedichtausschnitte** (Eichendorff, Mörike, Storm, Rilke, Heine, Trakl, Goethe, Droste u. a.), von Hand nach Kategorie, Temperatur, Stimmung, Tages- und Jahreszeit sortiert. Direkt nutzbar. |
| `raw_novels_eltec.json` | ca. 2.900 automatisch gefundene Sätze (80–220 Zeichen) aus 100 deutschen Romanen 1840–1920 (Fontane, Raabe, Stifter, Keller, Rilke, Schnitzler, Meyrink …). Roh, zum Aussortieren. |
| `raw_poems_textgrid.json` | ca. 3.000 automatisch gefundene Gedichtausschnitte (2–4 Verse). Roh. |
| `tools/extract_weather_quotes.py` | Das Extraktions-Skript (nur Python-Standardbibliothek). |
| `tools/build_starter_set.py` | Erzeugt die Starter-Sammlung wortgetreu aus dem Korpus neu. |


## JSON-Felder

```json
{
  "text": "Im Nebel ruhet noch die Welt,\nNoch träumen Wald und Wiesen: …",
  "category": "fog",            // rain, snow, fog, sun, clouds, storm (Gewitter), wind, frost, heat
  "temperature": "cool",        // freezing <0°, cold 0–7°, cool 7–14°, mild 14–20°, warm 20–27°, hot >27°, any
  "mood": "peaceful",           // melancholic, peaceful, joyful, dramatic, mysterious (neutral nur in Rohdaten)
  "time_of_day": "morning",     // morning, noon, evening, night oder null
  "season": "autumn",           // spring, summer, autumn, winter oder null
  "author": "Eduard Mörike", "work": "Septembermorgen", "source": "…", "license": "…"
}
```

Rohdaten haben zusätzlich `confidence` (0–1), `secondary` (weitere Wetterkategorien) und `signal_words` (welche Wörter getroffen haben). Zum Aussortieren hilft: nach `confidence` absteigend sortieren und Sätze verwerfen, in denen das Wetter nur bildlich ist („ein Gewitter, das aus ihr blitzte“).

`sun` steht für klares Wetter allgemein; mit `time_of_day: "night"` passt es zu sternklaren Nächten.

## Skript benutzen

```bash
# 100 Romane aus ELTeC-deu direkt von GitHub laden (ca. 85 MB, einmalig, wird gecacht)
python3 tools/extract_weather_quotes.py --fetch-eltec -o roh_romane.json --csv roh_romane.csv

# eigene Bücher: .txt/.html in einen Ordner legen, Dateiname "Autor - Titel.txt"
python3 tools/extract_weather_quotes.py --txt buecher/ -o roh_eigene.json

# Bücher von gutenberg.org per E-Book-Nummer (Nummer aus der URL gutenberg.org/ebooks/NNNN)
python3 tools/extract_weather_quotes.py --gutenberg-id NNNN --gutenberg-id MMMM -o roh_gutenberg.json

# Gedichte (git clone https://github.com/linhd-postdata/textgrid-poetry)
python3 tools/extract_weather_quotes.py --poetry textgrid-poetry/json --poets "Eichendorff,Mörike,Storm" -o roh_gedichte.json
```

Wichtige Optionen: `--min-len 80 --max-len 220` (Länge fürs Display), `--min-confidence 0.45` (höher = weniger, dafür sicherer Wetter), `--max-per-work 40` (damit kein Roman dominiert). Bei ELTeC und Gutenberg-Dateien prüft das Skript anhand der Lebensdaten, ob ein Werk gemeinfrei ist, und überspringt sonst.

Die Klassifizierung ist regelbasiert (Signalwörter mit Gewichten, Ausschlusswendungen wie „Sturm und Drang“, „Donnerwetter“, „blitzschnell“). Wer die Rohdaten noch per LLM nachsortieren will, kann die CSV-Spalten `text`, `category`, `temperature`, `mood` direkt als Eingabe nehmen und nur korrigieren lassen.

## Quellen und Lizenzen

- **Romane:** ELTeC-deu, European Literary Text Collection, COST Action CA16204 (https://github.com/COST-ELTeC/ELTeC-deu). Texte gemeinfrei, TEI-Auszeichnung CC BY 4.0.
- **Gedichte:** TextGrid Digitale Bibliothek, aufbereitet als JSON in https://github.com/linhd-postdata/textgrid-poetry. Texte gemeinfrei.
- Rechtschreibung bleibt wie in der Quelle (z. B. „daß“, „Thal“, „Thränen“).
