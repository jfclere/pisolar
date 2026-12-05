#!/usr/bin/python3

import os
import sys
import time
import AT_http_s
from AT_nodeinfo import nodeinfo
from bme280 import bme280
from writereg import writereg

def readandsend(info):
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
    if AT_http_s.HTTPPUT(url, mess, info.login, info.password):
        print("PUT failed")
        return True
    print("PUT done")
    return False

def writetostop(waittime):
    try:
        mywritereg = writereg(3)
        mywritereg.write(8, waittime)
    except OSError as e:
        print(f"I2C I/O error {e}")
        return False
    return True

if __name__ == '__main__':
    info = nodeinfo()
    print('server: ' + info.server)
    print('machine_id: ' + info.machine_id)
    if AT_http_s.AT().AT_port():
        if info.read():
            print("nodeinfo.read() Failed, using defaults")

        if readandsend(info):
            print("readandsend() Failed")

    for attempt in range(1, 4):
        if writetostop(info.WAIT_TIME):
            break
        time.sleep(0.5)
    else:
        print("writetostop failed after 4 attempts")
        sys.exit(1)

    os.system("sudo init 0")
    sys.exit(0)
