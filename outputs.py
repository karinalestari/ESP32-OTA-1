from machine import Pin, ADC, time_pulse_us, reset
from time import sleep, sleep_ms, sleep_us, ticks_ms, ticks_diff
from umqtt.simple import MQTTClient
import network
import ujson
import urequests

# --- KONFIGURASI OTA GITHUB ---
VERSION = "3.0"
GITHUB_RAW_URL = "https://raw.githubusercontent.com/karinalestari/ESP32-OTA-1/main/outputs.py"
NAMA_FILE_LOKAL = "main.py"  # Sesuaikan jika file di ESP32 disimpan dengan nama lain

# --- KONFIGURASI JARINGAN & MQTT ---
SSID = "karina"
PASSWORD = "gratisan"

MQTT_BROKER = "broker.emqx.io"
MQTT_PORT = 1883

NIM = "2420304015"
TOPIC_TELEMETRY = "trjt/uas/" + NIM + "/telemetry"
TOPIC_POMPA = "trjt/uas/" + NIM + "/pompa"
CLIENT_ID = "ESP32-UAS-" + NIM

# --- INISIALISASI PIN ---
trig = Pin(5, Pin.OUT)
echo = Pin(18, Pin.IN)

soil = ADC(Pin(34))
soil.atten(ADC.ATTN_11DB)

led = Pin(2, Pin.OUT)
buzzer = Pin(19, Pin.OUT)

led.value(0)
buzzer.value(0)

# --- KALIBRASI & VARIABEL GLOBAL ---
NILAI_KERING = 3000
NILAI_BASAH = 1500

wifi = network.WLAN(network.STA_IF)
client = None
ota_checked = False

pump_auto = False
pump_manual = False
error_ultrasonic_count = 0

manual_start = 0
MANUAL_DURATION = 10000  # 10 detik

last_telemetry = ticks_ms()
last_led = ticks_ms()
led_state = False


def cek_ota_github():
    print("Memeriksa update OTA dari GitHub...")
    try:
        res = urequests.get(GITHUB_RAW_URL)
        if res.status_code == 200:
            kode_baru = res.text
            res.close()

            try:
                with open(NAMA_FILE_LOKAL, "r") as f:
                    kode_lama = f.read()
            except OSError:
                kode_lama = ""

            # Pastikan kode dari GitHub valid dan berbeda dari kode sekarang
            if kode_baru != kode_lama and "VERSION =" in kode_baru:
                print("Update ditemukan! Mengunduh versi terbaru...")
                with open(NAMA_FILE_LOKAL, "w") as f:
                    f.write(kode_baru)
                print("Update berhasil! Restart ESP32 dalam 2 detik...")
                sleep(2)
                reset()
            else:
                print("Kode sudah versi terbaru (v" + VERSION + ")")
        else:
            print("Gagal cek GitHub, HTTP Status:", res.status_code)
            res.close()
    except Exception as e:
        print("Error OTA:", e)


def koneksi_wifi():
    wifi.active(True)
    if not wifi.isconnected():
        print("Menghubungkan WiFi...")
        wifi.connect(SSID, PASSWORD)
        timeout = 50  # 10 detik (50 x 200ms)
        while not wifi.isconnected() and timeout > 0:
            led.value(not led.value())
            sleep_ms(200)
            timeout -= 1
    if wifi.isconnected():
        led.value(0)
        print("WiFi terhubung! IP:", wifi.ifconfig()[0])
        return True
    print("Gagal terhubung ke WiFi.")
    return False


def baca_soil():
    # Ambil rata-rata 5 pembacaan agar nilai ADC lebih stabil
    total = 0
    for _ in range(5):
        total += soil.read()
        sleep_ms(5)
    nilai = total // 5

    persen = ((NILAI_KERING - nilai) / (NILAI_KERING - NILAI_BASAH)) * 100
    persen = max(0, min(100, persen))
    return nilai, round(persen, 1)


def baca_jarak():
    trig.value(0)
    sleep_us(2)
    trig.value(1)
    sleep_us(10)
    trig.value(0)
    try:
        durasi = time_pulse_us(echo, 1, 30000)
        if durasi < 0:
            return None
        jarak = durasi * 0.0343 / 2
        return round(jarak, 2)
    except OSError:
        return None


def hitung_tinggi(jarak):
    if jarak is None:
        return None
    tinggi = 50 - jarak
    tinggi = max(0, min(50, tinggi))
    return round(tinggi, 2)


def tentukan_threshold(tinggi):
    if tinggi < 10:
        return 65, 75, "SEMAI"
    elif tinggi < 20:
        return 55, 65, "MUDA"
    elif tinggi < 30:
        return 45, 55, "REMAJA"
    else:
        return 40, 50, "DEWASA"


def kontrol_pompa(kelembapan, tinggi):
    global pump_auto
    if tinggi is None:
        return
    batas_on, batas_off, _ = tentukan_threshold(tinggi)
    if kelembapan < batas_on:
        pump_auto = True
    elif kelembapan >= batas_off:
        pump_auto = False


def pesan_mqtt(topic, msg):
    global pump_manual, manual_start
    perintah = msg.decode().strip().upper()
    print("Perintah MQTT diterima:", perintah)
    if perintah == "ON":
        pump_manual = True
        manual_start = ticks_ms()
        print("Mode Manual: Buzzer ON selama 10 detik")
    elif perintah == "OFF":
        pump_manual = False
        print("Mode Manual: Buzzer OFF")


def koneksi_mqtt():
    global client
    print("Menghubungkan ke MQTT Broker...")
    client = MQTTClient(
        CLIENT_ID,
        MQTT_BROKER,
        port=MQTT_PORT,
        keepalive=60
    )
    client.set_callback(pesan_mqtt)
    client.connect()
    client.subscribe(TOPIC_POMPA)
    print("MQTT berhasil terhubung!")


def led_kirim():
    for _ in range(4):
        led.value(1)
        sleep_ms(100)
        led.value(0)
        sleep_ms(100)


# --- MULAI SISTEM ---
print("SISTEM PENYIRAMAN TANAMAN - VERSI", VERSION)
print("Buzzer digunakan sebagai simulasi pompa")

while True:
    try:
        # 1. Pastikan WiFi terhubung & Cek OTA sekali saat baru nyala
        if not wifi.isconnected():
            client = None
            if not koneksi_wifi():
                sleep(3)
                continue

        if not ota_checked:
            cek_ota_github()
            ota_checked = True

        # 2. Pastikan MQTT terhubung
        if client is None:
            koneksi_mqtt()

        # 3. Cek pesan masuk dari MQTT
        client.check_msg()

        sekarang = ticks_ms()

        # 4. Baca Sensor
        nilai_soil, kelembapan = baca_soil()
        jarak = baca_jarak()
        tinggi = hitung_tinggi(jarak)

        # 5. Logika Kontrol Otomatis
        if tinggi is not None:
            error_ultrasonic_count = 0
            batas_on, batas_off, fase = tentukan_threshold(tinggi)
            kontrol_pompa(kelembapan, tinggi)
        else:
            error_ultrasonic_count += 1
            batas_on = None
            batas_off = None
            fase = "ERROR"
            if error_ultrasonic_count >= 5:
                pump_auto = False

        # 6. Logika Timer Mode Manual
        if pump_manual:
            if ticks_diff(sekarang, manual_start) >= MANUAL_DURATION:
                pump_manual = False
                print("Waktu manual selesai, kembali ke otomatis")

        # 7. Tentukan Status Akhir Pompa & Buzzer
        if pump_manual:
            pump_status = True
            mode = "MANUAL"
        else:
            pump_status = pump_auto
            mode = "OTOMATIS"

        buzzer.value(1 if pump_status else 0)

        # 8. Indikator LED
        if pump_manual:
            led.value(1)
        else:
            if ticks_diff(sekarang, last_led) >= 1000:
                led_state = not led_state
                led.value(1 if led_state else 0)
                last_led = sekarang

        # 9. Kirim Data Telemetry Setiap 3 Detik
        if ticks_diff(sekarang, last_telemetry) >= 3000:
            data = {
                "version": VERSION,
                "device_id": "ESP32-TANAMAN-01",
                "nim": NIM,
                "soil_raw": nilai_soil,
                "kelembapan": kelembapan,
                "jarak_cm": jarak,
                "tinggi_tanaman": tinggi,
                "threshold_on": batas_on,
                "threshold_off": batas_off,
                "fase_tanaman": fase,
                "pompa": 1 if pump_status else 0,
                "mode": mode,
                "led": led.value(),
                "buzzer": buzzer.value()
            }

            pesan = ujson.dumps(data)
            client.publish(TOPIC_TELEMETRY, pesan)

            print("====================")
            print("VERSI:", VERSION, "| KELEMBAPAN:", kelembapan, "% | RAW:", nilai_soil)
            print("TINGGI:", tinggi, "cm | FASE:", fase)
            print("POMPA:", pump_status, "| MODE:", mode)
            print("MQTT:", pesan)

            if not pump_manual:
                led_kirim()
                last_led = ticks_ms()
                led_state = False

            last_telemetry = ticks_ms()

        sleep_ms(100)

    except Exception as e:
        print("ERROR:", e)
        try:
            if client:
                client.disconnect()
        except:
            pass
        client = None
        buzzer.value(0)
        sleep(3)
