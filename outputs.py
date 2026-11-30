from machine import Pin
import time

VERSION = "2.0"

led = Pin(18, Pin.OUT)
buzzer = Pin(19, Pin.OUT)

def run_step():
    led.on()
    buzzer.on()
    time.sleep(1)

    led.off()
    buzzer.off()
    time.sleep(1)