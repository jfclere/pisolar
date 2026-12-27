#!/usr/bin/python3

import os
import sys
import time
import AT_http_s
from AT_nodeinfo import nodeinfo
from bme280 import bme280
from writereg import writereg
from readreg import readreg
from sendfileserver import sendfileserver

def readandsend(modem, info):
    sensor = bme280()
    try:
        temperature, pressure, humidity = sensor.readBME280All()
    except Exception as e:
        print("BME280 read error: " + str(e))
        return True

    mess = "Tmp : " + str(round(temperature, 2)) + "\n"
    mess = mess + "Prs : " + str(round(pressure, 2)) + "\n"
    mess = mess + "Hum : " + str(round(humidity, 2)) + "\n"
    print(mess)

    url = 'https://' + info.server + '/webdav/' + info.REMOTE_DIR + '/temp.txt'
    if modem.HTTPPUT(url, mess, info.login, info.password):
        print("PUT failed")
        return True
    print("PUT done")
    return False

def writetostop(waittime):
    try:
        mywritereg = writereg(3)
        mywritereg.write(8, waittime)
    except OSError as e:
        print(f"I2C write I/O error {e}")
        return False
    return True

def dumpattiny(reg):
    if not os.path.exists("/dev/i2c-3"):
        print("/dev/i2c-3 not found")
        return False
    try:
        myreadreg = readreg(reg)
        print(myreadreg.read(0))
        print(myreadreg.read(2))
        print(myreadreg.read(4))
        print(myreadreg.read(6))
        print(myreadreg.read(8))
        print(myreadreg.read(16))
    except OSError as e:
        print(f"I2C read I/O error {e}")
        return False
    return True

def writeattiny(info, reg):
    if not os.path.exists("/dev/i2c-3"):
        print("/dev/i2c-3 not found")
        return False
    try:
        myreadreg = readreg(reg)
        val = myreadreg.read(2)
        if val != info.BAT_LOW:
            mywritereg = writereg(3)
            mywritereg.write(2, info.BAT_LOW)
        
        val = myreadreg.read(4)
        if val != info.BATCHARGED:
            mywritereg = writereg(3)
            mywritereg.write(4, info.BATCHARGED)
    except OSError as e:
        print(f"I2C I/O error {e}")
        return False
    return True

def reportlog():
    try:
        os.system("journalctl -u attemp > report.txt")
        sendfile = sendfileserver()
        sendfile.send("report.txt", "/report.txt")
    except Exception as e:
        print(f"reportlog failed {e}")
        return False
    return True

if __name__ == '__main__':
    if not dumpattiny(3):
        print('Big trouble with I2C')
    modem = AT_http_s.AT()
    info = nodeinfo(modem)
    print('server: ' + info.server)
    print('machine_id: ' + info.machine_id)
    if modem.AT_port():
        if not modem.wait_for_network(timeout=60):
            print("Network not ready")
            try:
                modem.connect_nbiot()
            except Exception as e:
                print(f"connect_nbiot failed {e}")

        print("Network ready")
        if info.read():
            print("nodeinfo.read() Failed, using defaults")
        else:
            # check and update ATTiny if needed.
            if not writeattiny(info, 3):
                print('Trouble with I2C')

        if readandsend(modem, info):
            print("readandsend() Failed")
    else:
        print("Serial port check failed")

    if not dumpattiny(3):
        print('Big trouble with I2C')

    for attempt in range(1, 4):
        if writetostop(info.WAIT_TIME):
            print("writetostop Done")
            break
        time.sleep(60)
    else:
        print("writetostop failed after 4 attempts")
        sys.stdout.flush()
        reportlog()
        if info.TIME_ACTIVE == 0:
            os.system("sudo reboot")
        else:
            sys.exit(1)

    if not dumpattiny(3):
        print('Big trouble with I2C')

    sys.stdout.flush()
    reportlog()
    if info.TIME_ACTIVE == 0:
        # Allow debugging
        os.system("sudo init 0")
    sys.exit(0)
