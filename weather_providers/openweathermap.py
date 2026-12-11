import datetime
import logging
from weather_providers.base_provider import BaseWeatherProvider


class OpenWeatherMap(BaseWeatherProvider):
    def __init__(self, openweathermap_apikey, location_lat, location_long, units):
        self.openweathermap_apikey = openweathermap_apikey
        self.location_lat = location_lat
        self.location_long = location_long
        self.units = units

    # Map OpenWeatherMap icons to local icons
    # Reference: https://openweathermap.org/weather-conditions
    def get_icon_from_openweathermap_weathercode(self, weathercode, is_daytime):

        icon_dict = {
                        200: "lightning",  # thunderstorm with light rain
                        201: "lightning",  # thunderstorm with rain
                        202: "rain_lightning",  # thunderstorm with heavy rain
                        210: "lightning",  # light thunderstorm
                        211: "lightning",  # thunderstorm
                        212: "rain_lightning",  # heavy thunderstorm
                        221: "lightning",  # ragged thunderstorm
                        230: "lightning",  # thunderstorm with light drizzle
                        231: "lightning",  # thunderstorm with drizzle
                        232: "rain_lightning",  # thunderstorm with heavy drizzle
                        300: "rain0_sun" if is_daytime else "rain1_moon",  # light intensity drizzle
                        301: "rain0_sun" if is_daytime else "rain1_moon",  # drizzle
                        302: "rain1_sun" if is_daytime else "rain1_moon",  # heavy intensity drizzle
                        310: "rain0_sun" if is_daytime else "rain1_moon",  # light intensity drizzle rain
                        311: "rain1_sun" if is_daytime else "rain1_moon",  # drizzle rain
                        312: "rain1",  # heavy intensity drizzle rain
                        313: "rain1_sun" if is_daytime else "rain1_moon",  # shower rain and drizzle
                        314: "rain1" if is_daytime else "rain1_moon",  # heavy shower rain and drizzle
                        321: "rain0",  # shower drizzle
                        500: "rain0",  # light rain
                        501: "rain1",  # moderate rain
                        502: "rain2",  # heavy intensity rain
                        503: "rain2",  # very heavy rain
                        504: "rain2",  # extreme rain
                        511: "rain_snow",  # freezing rain
                        520: "rain0_sun" if is_daytime else "rain1_moon",  # light intensity shower rain
                        521: "rain1_sun" if is_daytime else "rain1_moon",  # shower rain
                        522: "rain2",  # heavy intensity shower rain
                        531: "rain1",  # ragged shower rain
                        600: "snow_sun" if is_daytime else "snow_moon",  # light snow
                        601: "snow",  # Snow
                        602: "snow",  # Heavy snow
                        611: "snow",  # Sleet
                        612: "rain_snow",  # Light shower sleet
                        613: "rain_snow",  # Shower sleet
                        615: "rain_snow",  # Light rain and snow
                        616: "rain_snow",  # Rain and snow
                        620: "snow_sun" if is_daytime else "snow_moon",  # Light shower snow
                        621: "snow",  # Shower snow
                        622: "snow",  # Heavy shower snow
                        701: "rain0",  # mist
                        711: "rain0",  # Smoke
                        721: "rain0",  # Haze
                        731: "rain0",  # sand/ dust whirls
                        741: "rain0",  # fog
                        751: "rain0",  # sand
                        761: "rain0",  # dust
                        762: "rain0",  # volcanic ash
                        771: "wind",    # squalls
                        781: "wind",    # tornado
                        800: "sun" if is_daytime else "moon",  # clear sky
                        801: "cloud_sun" if is_daytime else "cloud_moon",  # few clouds: 11-25%
                        802: "cloud",  # scattered clouds: 25-50%
                        803: "clouds",  # broken clouds: 51-84%
                        804: "clouds",  # overcast clouds: 85-100%
                    }

        icon = icon_dict[weathercode]
        logging.debug(
            "get_icon_by_weathercode({}, {}) - {}"
            .format(weathercode, is_daytime, icon))

        return icon

    # OpenWeatherMap retired the One Call 2.5 endpoint in June 2024. The free
    # 5 day / 3 hour forecast endpoint gives today's weather as well as the
    # forecast slots (morning, noon, evening, next day) used by the dial.
    # https://openweathermap.org/forecast5
    def get_forecast(self):
        url = ("https://api.openweathermap.org/data/2.5/forecast?lat={}&lon={}&units={}&appid={}"
               .format(self.location_lat, self.location_long, self.units, self.openweathermap_apikey))
        response_data = self.get_response_data(url)
        logging.debug(response_data)
        return response_data

    def _summary(self, entries, is_daytime):
        """Summarise 3-hour forecast entries into the provider weather dict."""
        worst = max(entries, key=lambda e: weather_severity(e["weather"][0]["id"]))
        weather = {}
        weather["temperatureMin"] = min(e["main"]["temp_min"] for e in entries)
        weather["temperatureMax"] = max(e["main"]["temp_max"] for e in entries)
        weather["temperatureDay"] = sum(e["main"]["temp"] for e in entries) / len(entries)
        weather["code"] = worst["weather"][0]["id"]
        weather["icon"] = self.get_icon_from_openweathermap_weathercode(weather["code"], is_daytime)
        weather["description"] = worst["weather"][0]["description"].title()
        weather["windSpeed"] = max(e.get("wind", {}).get("speed", 0) for e in entries)
        return weather

    def get_weather(self):
        """
        Today's weather: min/max of the rest of today, conditions of the next 3 hours.
        { "temperatureMin": "2.0", "temperatureMax": "15.1", "icon": "mostly_cloudy", "description": "Cloudy with light breezes" }
        """
        data = self.get_forecast()
        offset = data.get("city", {}).get("timezone", 0)
        entries = data["list"]
        today = local_time(entries[0]["dt"], offset).date()
        rest_of_today = [e for e in entries if local_time(e["dt"], offset).date() == today] or entries[:1]
        weather = self._summary(rest_of_today, self.is_daytime(self.location_lat, self.location_long))
        now = entries[0]
        weather["code"] = now["weather"][0]["id"]
        weather["icon"] = self.get_icon_from_openweathermap_weathercode(
            weather["code"], self.is_daytime(self.location_lat, self.location_long))
        weather["description"] = now["weather"][0]["description"].title()
        weather["temperatureNow"] = now["main"]["temp"]
        logging.debug(weather)
        return weather

    def get_forecast_slot(self, slot, now=None):
        """
        Forecast for one slot of the dial: "morning", "noon", "evening" or "tomorrow".
        Morning, noon and evening are the next such time span (today if it is still
        ahead, otherwise tomorrow). Returns the weather dict plus "slotDay"
        ("today" or "tomorrow") and "slotTime" (a datetime in the middle of the slot).
        """
        data = self.get_forecast()
        offset = data.get("city", {}).get("timezone", 0)
        entries = data["list"]
        now = now or local_time(int(datetime.datetime.now(datetime.timezone.utc).timestamp()), offset)
        today = now.date()
        tomorrow = today + datetime.timedelta(days=1)

        if slot == "tomorrow":
            day, hours = tomorrow, SLOT_HOURS["tomorrow"]
        else:
            start, end = SLOT_HOURS[slot]
            day = today if now.hour < end else tomorrow
            hours = (start, end)

        chosen = [e for e in entries
                  if local_time(e["dt"], offset).date() == day and hours[0] <= local_time(e["dt"], offset).hour < hours[1]]
        if not chosen:
            # the forecast starts at the next 3-hour step; take the nearest entry
            chosen = entries[:1]
        weather = self._summary(chosen, slot not in ("evening",))
        weather["slotDay"] = "today" if day == today else "tomorrow"
        weather["slotTime"] = datetime.datetime.combine(day, datetime.time(SLOT_MIDDLE[slot]))
        logging.debug("get_forecast_slot(%s) - %s", slot, weather)
        return weather


# Local hours [start, end) that belong to each dial slot. The forecast comes in
# 3-hour steps, so each span holds one or two entries.
SLOT_HOURS = {"morning": (5, 11), "noon": (11, 16), "evening": (17, 23), "tomorrow": (5, 23)}
SLOT_MIDDLE = {"morning": 8, "noon": 13, "evening": 19, "tomorrow": 13}


def local_time(timestamp, offset_seconds):
    """UTC unix time -> naive local datetime using the city's UTC offset."""
    return datetime.datetime.fromtimestamp(timestamp + offset_seconds, datetime.timezone.utc).replace(tzinfo=None)


def weather_severity(code):
    """Rank OpenWeatherMap codes so a slot shows its most notable weather."""
    code = int(code)
    if 200 <= code < 300:
        return 6
    if 600 <= code < 700:
        return 5
    if 500 <= code < 600:
        return 4
    if 300 <= code < 400:
        return 3
    if 700 <= code < 800:
        return 2
    if code > 800:
        return 1
    return 0
