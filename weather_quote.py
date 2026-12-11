"""
Pick and draw a literary quote that matches the current weather.

The quotes live in weather_quotes/*.json (German, public domain, see
weather_quotes/README.md). Each quote has a weather `category`, a
`temperature` band, a `mood`, and optionally a `time_of_day` and `season`.

Used by literary_clock.py when LITCLOCK_MODE is "weather" or "mixed".
"""
import json
import logging
import os
import random
import textwrap
import time
from datetime import datetime

from PIL import ImageDraw, ImageFont

DEFAULT_QUOTES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "weather_quotes", "weather_quotes_starter.json")
STATE_FILE = "weather-quote-state.json"

TEMP_BANDS = ["freezing", "cold", "cool", "mild", "warm", "hot"]

# Categories to fall back to when no quote of the exact category is available
RELATED = {
    "heat": ["sun"],
    "frost": ["snow"],
    "snow": ["frost"],
    "wind": ["storm", "clouds"],
    "storm": ["wind", "rain"],
    "fog": ["clouds"],
    "clouds": ["fog", "rain"],
    "rain": ["clouds", "storm"],
    "sun": ["clouds"],
}


def f_to_c(fahrenheit):
    return (float(fahrenheit) - 32) * 5 / 9


def temperature_band(temp_c):
    """Map a temperature in °C to the band names used in the quote files."""
    if temp_c < 0:
        return "freezing"
    if temp_c < 7:
        return "cold"
    if temp_c < 14:
        return "cool"
    if temp_c < 20:
        return "mild"
    if temp_c < 27:
        return "warm"
    return "hot"


def category_from_owm(code, temp_c=None, wind_ms=None):
    """
    Map an OpenWeatherMap condition code to a quote category.
    https://openweathermap.org/weather-conditions
    Clear or cloudy days become "heat", "frost" or "wind" when the
    temperature or wind speed is extreme.
    """
    code = int(code)
    if 200 <= code < 300:
        category = "storm"
    elif 300 <= code < 600:
        category = "rain"
    elif 600 <= code < 700:
        category = "snow"
    elif code in (771, 781):
        category = "wind"
    elif 700 <= code < 800:
        category = "fog"
    elif code in (800, 801):
        category = "sun"
    else:
        category = "clouds"

    if category in ("sun", "clouds", "fog") and temp_c is not None:
        if temp_c >= 28:
            category = "heat"
        elif temp_c <= -2:
            category = "frost"
    if category in ("sun", "clouds") and wind_ms is not None and wind_ms >= 10:
        category = "wind"
    return category


def time_of_day(now):
    h = now.hour
    if 5 <= h < 11:
        return "morning"
    if 11 <= h < 15:
        return "noon"
    if 17 <= h < 22:
        return "evening"
    if h >= 22 or h < 5:
        return "night"
    return None


def season(now):
    """Meteorological season, northern hemisphere."""
    return {12: "winter", 1: "winter", 2: "winter",
            3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(now.month, "autumn")


def load_quotes(path=None, max_length=None, min_confidence=None):
    path = path or os.getenv("WEATHER_QUOTES_FILE", DEFAULT_QUOTES_FILE)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    quotes = data["quotes"] if isinstance(data, dict) else data
    if max_length:
        quotes = [q for q in quotes if len(q["text"]) <= max_length]
    if min_confidence is not None:
        quotes = [q for q in quotes if q.get("confidence", 1.0) >= min_confidence]
    return quotes


def score_quote(q, temp_band, tod, current_season):
    score = 0
    t = q.get("temperature", "any")
    if t == "any":
        score += 2
    elif temp_band in TEMP_BANDS and t in TEMP_BANDS:
        diff = abs(TEMP_BANDS.index(t) - TEMP_BANDS.index(temp_band))
        score += {0: 3, 1: 1}.get(diff, -3)
    for key, current in (("time_of_day", tod), ("season", current_season)):
        value = q.get(key)
        if value is None or current is None:
            continue
        score += 2 if value == current else -2
    return score


def pick_quote(quotes, category, temp_c, now=None, exclude_ids=(), rng=random):
    """Return the best matching quote, picked at random among the top matches."""
    now = now or datetime.now()
    band = temperature_band(temp_c)
    tod, current_season = time_of_day(now), season(now)

    for cat in [category] + RELATED.get(category, []):
        pool = [q for q in quotes if q["category"] == cat]
        if not pool:
            continue
        fresh = [q for q in pool if q.get("id") not in exclude_ids] or pool
        scored = [(score_quote(q, band, tod, current_season), q) for q in fresh]
        best = max(s for s, _ in scored)
        top = [q for s, q in scored if s >= best - 1]
        return rng.choice(top)
    return rng.choice(quotes) if quotes else None


def get_quote_for_weather(weather, now=None, units="imperial", key="now"):
    """
    `weather` is the dict returned by a weather provider. Keeps the chosen
    quote for WEATHER_QUOTE_MINUTES (default 15) so the display does not
    change every minute, unless the weather category or the dial slot (`key`)
    changes. `now` is the time the quote is for (the middle of a forecast slot).
    """
    now = now or datetime.now()
    temp = weather.get("temperatureDay", weather.get("temperatureMax"))
    temp_c = f_to_c(temp) if units == "imperial" else float(temp)
    wind = weather.get("windSpeed")
    wind_ms = None
    if wind is not None:
        wind_ms = float(wind) * 0.44704 if units == "imperial" else float(wind)
    category = category_from_owm(weather.get("code", 800), temp_c, wind_ms)

    hold = float(os.getenv("WEATHER_QUOTE_MINUTES", 15)) * 60
    state = {}
    if os.path.isfile(STATE_FILE):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = {}
    if (state.get("category") == category and state.get("key", "now") == key
            and time.time() < state.get("until", 0) and state.get("quote")):
        return state["quote"]

    quotes = load_quotes()
    recent = state.get("recent", [])
    quote = pick_quote(quotes, category, temp_c, now, exclude_ids=set(recent))
    logging.info("weather quote: category=%s temp=%.1f°C -> %s", category, temp_c, quote and quote.get("id"))
    state = {"category": category, "key": key, "until": time.time() + hold, "quote": quote,
             "recent": ([quote["id"]] + recent)[:30] if quote else recent}
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)
    except OSError as error:
        logging.warning("could not write %s: %s", STATE_FILE, error)
    return quote


def _wrap(draw, text, font, width):
    """Wrap text to pixel width, keeping the quote's own line breaks (verses)."""
    lines = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        line = ""
        for word in words:
            candidate = (line + " " + word).strip()
            if draw.textlength(candidate, font=font) <= width or not line:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def draw_quote(image, quote, box=(0, 80, 800, 480), font_path="Literata72pt-Regular.ttf",
               credit_font_path="image-gen/Literata72pt-SemiBoldItalic.ttf", margin=30):
    """Draw the quote and its credits into `box` (left, top, right, bottom) of `image`."""
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = box
    width = right - left - 2 * margin
    credit_font = ImageFont.truetype(credit_font_path, 22)
    credit = "— {}, {}".format(quote["author"], quote["work"])
    credit = textwrap.shorten(credit, width=70, placeholder="…")
    credit_h = 40
    avail_h = bottom - top - 2 * margin - credit_h

    for size in range(44, 17, -2):
        font = ImageFont.truetype(font_path, size)
        lines = _wrap(draw, quote["text"], font, width)
        line_h = int(size * 1.35)
        if len(lines) * line_h <= avail_h:
            break

    text_h = len(lines) * line_h
    y = top + margin + (avail_h - text_h) // 2
    for line in lines:
        draw.text((left + margin, y), line, font=font, fill=0)
        y += line_h
    cw = draw.textlength(credit, font=credit_font)
    draw.text((right - margin - cw, bottom - margin - credit_h + 8), credit, font=credit_font, fill=0)
    return image
