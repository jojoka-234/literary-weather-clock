import os
import sys
import textwrap
import time

from datetime import datetime
from glob import glob
from random import randrange
from PIL import Image, ImageDraw, ImageFont, ImageOps


libdir = "./lib/e-Paper/RaspberryPi_JetsonNano/python/lib"
if os.path.exists(libdir):
    sys.path.append(libdir)

from weather_providers import openweathermap
import dial
import weather_quote

SLOT_LABELS = {
	("now", "today"): "Jetzt",
	("morning", "today"): "Heute früh",
	("morning", "tomorrow"): "Morgen früh",
	("noon", "today"): "Heute Mittag",
	("noon", "tomorrow"): "Morgen Mittag",
	("evening", "today"): "Heute Abend",
	("evening", "tomorrow"): "Morgen Abend",
}
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

def format_weather_description(weather_description):
    if len(weather_description) < 20:
        return {1: weather_description, 2: ''}

    splits = textwrap.fill(weather_description, 20, break_long_words=False,
                           max_lines=2, placeholder='...').split('\n')
    weather_dict = {1: splits[0]}
    weather_dict[2] = splits[1] if len(splits) > 1 else ''
    return weather_dict

def current_mode():
	"""The dial position, or None without a dial (then LITCLOCK_MODE applies)."""
	return dial.read_position()


def main(position=None):
	"""
	Render the screen. `position` is a dial mode: "clock", "now", "morning",
	"noon", "evening" or "tomorrow". Without a dial (None) LITCLOCK_MODE decides:
	"time" (default), "weather" or "mixed".
	"""
	openweathermap_apikey = os.getenv("OPENWEATHERMAP_APIKEY")
	location_lat = os.getenv("WEATHER_LATITUDE")
	location_long = os.getenv("WEATHER_LONGITUDE")
	celsius = os.getenv("WEATHER_FORMAT", "FAHRENHEIT").upper() == "CELSIUS"
	units = "metric" if celsius else "imperial"
	degrees = "°C" if celsius else "°F"

	weather_provider = openweathermap.OpenWeatherMap(
		openweathermap_apikey,
		location_lat,
		location_long,
		units
	)

	now = datetime.now()
	label = None
	if position in ("morning", "noon", "evening", "tomorrow"):
		weather = weather_provider.get_forecast_slot(position)
		quote_time = weather["slotTime"]
		if position == "tomorrow":
			label = "Morgen, %s %s" % (WEEKDAYS[quote_time.weekday()], quote_time.strftime('%d.%m.'))
		else:
			label = SLOT_LABELS[(position, weather["slotDay"])]
	else:
		weather = weather_provider.get_weather()
		quote_time = now
		if position == "now":
			label = SLOT_LABELS[("now", "today")]
			weather["temperatureDay"] = weather.get("temperatureNow", weather["temperatureDay"])

	output_dict = {
		'LOW_ONE': "{}{}".format(str(round(weather['temperatureMin'])), degrees),
		'HIGH_ONE': "{}{}".format(str(round(weather['temperatureMax'])), degrees),
		'ICON_ONE': weather["icon"],
	}

	image = Image.new(mode='1', size=(800, 480), color=255)
	iconPath = 'icons/%s.xbm' % output_dict['ICON_ONE']
	iconImage = ImageOps.invert(Image.open(iconPath).resize((64, 64)).convert('L'))
	image.paste(iconImage, (20, 5))

	hour_minute = now.strftime('%H%M')
	quotes_path = 'images/metadata/quote_%s_*_credits.png' % hour_minute
	quotes = glob(quotes_path)

	# Without a dial, LITCLOCK_MODE decides: "time" (default) shows the quote for
	# the current minute, "weather" always shows a quote matching the weather,
	# "mixed" shows a weather quote when there is no quote for the current minute.
	mode = os.getenv("LITCLOCK_MODE", "time").lower()
	if position is not None:
		show_weather = position != "clock" or (mode == "mixed" and len(quotes) == 0)
	else:
		show_weather = mode == "weather" or (mode == "mixed" and len(quotes) == 0)

	weather_text = None
	if show_weather:
		try:
			weather_text = weather_quote.get_quote_for_weather(weather, quote_time, units, key=position or "now")
		except Exception as error:
			print("weather quote failed: %s" % error)

	if weather_text:
		weather_quote.draw_quote(image, weather_text)
	elif len(quotes) == 0:
		now_time = now.strftime('%H:%M')
		draw_time = ImageDraw.Draw(image)
		time_font = ImageFont.truetype('Literata72pt-Regular.ttf', 144)
		draw_time.text((220, 150), now_time, font=time_font, fill=0)
	else:
		quote = quotes[randrange(0, len(quotes))]
		quoteImage = Image.open(quote).convert('1')
		image.paste(quoteImage, (0, 80))

	drawImage = ImageDraw.Draw(image)
	if label:
		# Forecast: name the time span, and keep the clock time small on the right
		dayFont = ImageFont.truetype('Literata72pt-Regular.ttf', 44)
		drawImage.text((250, 12), label, font=dayFont, fill=0)
		smallFont = ImageFont.truetype('Literata72pt-Regular.ttf', 24)
		clock = now.strftime('%H:%M')
		drawImage.text((780 - drawImage.textlength(clock, font=smallFont), 26), clock, font=smallFont, fill=0)
	else:
		today = now.strftime('%a, %B, %d')
		dayFont = ImageFont.truetype('Literata72pt-Regular.ttf', 48)
		drawImage.text((250, 10), today, font=dayFont, fill=0)
	tempFont = ImageFont.truetype('Literata72pt-Regular.ttf', 24)
	temp = '%s / %s' % (output_dict['HIGH_ONE'], output_dict['LOW_ONE'])
	drawImage.text((100, 20), temp, font=tempFont, fill=0)
	drawImage.line([(0, 78), (800, 78)], fill=0, width=4)
	drawImage.line([(225, 0), (225, 78)], fill=0, width=4)
	return image


def display(image):
	from waveshare_epd import epd7in5_V2 as epd7in5
	epd = epd7in5.EPD()
	try:
		epd.init()
		if datetime.now().minute == 0 and datetime.now().hour == 2:
			epd.Clear()
		epd.display(epd.getbuffer(image))
		epd.sleep()
	except IOError as e:
		print(e)
	except KeyboardInterrupt:
		epd.sleep()
		raise


def watch():
	"""
	Keep running: refresh once a minute, and right away when the dial is turned.
	Use this instead of the cron job when a dial is connected.
	"""
	position = current_mode()
	while True:
		try:
			display(main(position))
		except Exception as error:
			print("refresh failed: %s" % error)
		seconds_left = 60 - datetime.now().second
		if position:
			position = dial.wait_for_change(position, seconds_left)
		else:
			time.sleep(seconds_left)
			position = current_mode()


if __name__ == '__main__':
	if "--watch" in sys.argv:
		watch()
	else:
		display(main(current_mode()))
