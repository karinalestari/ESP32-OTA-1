from machine import Pin
import time

VERSION = "3.0"

led = Pin(18, Pin.OUT)
buzzer = Pin(19, Pin.OUT)

def run_step():
    led.on()
    buzzer.on()
    time.sleep(2)

    led.off()
    buzzer.off()
    time.sleep(2)
