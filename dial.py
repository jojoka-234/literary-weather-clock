"""
Read the rotary dial (a 1-pole, 6-position rotary switch) on the Raspberry Pi GPIO.

Wiring: the switch's common pin goes to GND, each position to one GPIO pin.
The pins use the Pi's internal pull-up resistors, so the selected position
reads LOW and all others read HIGH. The default pins sit at the end of the
header next to a GND pin and are not used by the Waveshare e-Paper HAT:

    position  mode       BCM pin  physical pin
    1         clock      5        29
    2         now        6        31
    3         morning    13       33
    4         noon       19       35
    5         evening    26       37
    6         tomorrow   21       40
    common    GND        -        39

Override the pins with DIAL_PINS (comma separated BCM numbers, one per
position, e.g. DIAL_PINS=5,6,13,19,26,21). Set DIAL_PINS= (empty) to run
without a dial. DIAL_MODES says what each position shows, in the same order
(default: clock,now,morning,noon,evening,tomorrow); reorder or drop modes
there to change the dial without rewiring. LITCLOCK_DIAL=<mode> forces a
mode, handy for testing without hardware.
"""
import logging
import os
import time

MODES = ["clock", "now", "morning", "noon", "evening", "tomorrow"]
DEFAULT_PINS = [5, 6, 13, 19, 26, 21]

_gpio = None
_pins = None
_modes = None


def _setup():
    """Set up the GPIO pins once. Returns False when there is no dial."""
    global _gpio, _pins, _modes
    if _pins is not None:
        return bool(_pins)
    env = os.getenv("DIAL_PINS")
    if env is not None and env.strip() == "":
        _pins = []
        return False
    pins = [int(p) for p in env.split(",")] if env else DEFAULT_PINS
    modes_env = os.getenv("DIAL_MODES")
    modes = [m.strip() for m in modes_env.split(",")] if modes_env else MODES
    unknown = [m for m in modes if m not in MODES]
    if unknown:
        raise ValueError("unknown DIAL_MODES %s, allowed: %s" % (unknown, ", ".join(MODES)))
    if len(modes) != len(pins):
        raise ValueError("DIAL_MODES has %d entries but DIAL_PINS %d" % (len(modes), len(pins)))
    try:
        import RPi.GPIO as GPIO
    except (ImportError, RuntimeError) as error:
        logging.info("no GPIO available, dial disabled: %s", error)
        _pins = []
        return False
    GPIO.setwarnings(False)
    GPIO.setmode(GPIO.BCM)
    for pin in pins:
        GPIO.setup(pin, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    _gpio, _pins, _modes = GPIO, pins, modes
    return True


def read_position():
    """
    Return the dial mode ("clock", "now", "morning", "noon", "evening", "tomorrow"),
    or None when there is no dial or the switch is between two positions.
    """
    forced = os.getenv("LITCLOCK_DIAL")
    if forced:
        return forced if forced in MODES else None
    if not _setup():
        return None
    active = [mode for mode, pin in zip(_modes, _pins) if _gpio.input(pin) == _gpio.LOW]
    return active[0] if len(active) == 1 else None


def wait_for_change(current, timeout, poll=0.1, settle=0.3):
    """
    Wait up to `timeout` seconds for the dial to move away from `current`.
    A new position must stay put for `settle` seconds (debouncing, and so that
    turning past positions does not trigger a refresh for each of them).
    Returns the new mode, or `current` when the timeout ran out.
    """
    deadline = time.time() + timeout
    candidate, since = None, 0.0
    while time.time() < deadline:
        pos = read_position()
        if pos is not None and pos != current:
            if pos != candidate:
                candidate, since = pos, time.time()
            elif time.time() - since >= settle:
                return pos
        else:
            candidate = None
        time.sleep(poll)
    return current
