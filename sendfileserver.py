#!/usr/bin/python

import time
import math
import sys
import os
import requests
import socket

from nodeinfo import nodeinfo

#
# This report send a file to the server
#

class sendfileserver:
  def send(self, infile="/tmp/dongle1.txt", out="/temp.txt"):
    info = nodeinfo()
    print('server: ' + info.server)
    print('machine_id: ' + info.machine_id)
    if info.read():
      print("Failed no info!")
      exit()
    else:
      print(info.REMOTE_DIR)
      print(info.WAIT_TIME)
      print(info.BAT_LOW)
      print(info.GIT_VER)
      print(info.BATCHARGED)
      print(info.TIME_ACTIVE)

    headers = {'Content-type': 'text/plain'}
    path = infile
    url = "https://" + info.server + "/webdav/" + info.REMOTE_DIR + out
    print("sending: ", path, " to: ", url)
    requests.put(url, data=open(path, 'r'), headers=headers, auth=(info.login, info.password))

    print("Done")

if __name__ == "__main__":
  sendfileserver = sendfileserver()
  if len(sys.argv) > 2:
    sendfileserver.send(sys.argv[1], sys.argv[2])
  else:
    sendfileserver.send()
