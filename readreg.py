#!/usr/bin/python3
# Tell ATtiny to power off for a while.
import sys
import smbus
import time
from ctypes import c_short
from ctypes import c_byte
from ctypes import c_ubyte

class readreg:

  def __init__(self, bus_num=1):
    self.DEVICE = 0x04 # Default device I2C address
    self.bus = smbus.SMBus(bus_num) # Rev 2 Pi, Pi 2 & Pi 3 uses bus 1
                         # Rev 1 Pi uses bus 0
  def read(self, wait):
    # we can 0, 2, 4, 6, 8 or 16
    if wait == 0 or wait == 2 or wait == 4 or wait == 6 :
      # read val, batlow, batcharged and value at start.
      self.bus.write_byte(self.DEVICE, wait)
      reply0 = int(self.bus.read_byte(self.DEVICE))
      reply1 = int(self.bus.read_byte(self.DEVICE))
      val = reply0 + (reply1 * 256)
      return(val)
    elif wait == 8 :
      # read stopfor (long)
      self.bus.write_byte(self.DEVICE, wait)
      reply0 = self.bus.read_byte(self.DEVICE)
      reply1 = self.bus.read_byte(self.DEVICE) 
      reply2= self.bus.read_byte(self.DEVICE) 
      reply3 = self.bus.read_byte(self.DEVICE) 
      val = ((reply3 * 256 + reply2)*256 + reply1) * 256 + reply0
      return(val)
    elif wait == 16:
      # read testmode
      self.bus.write_byte(self.DEVICE, wait)
      val = self.bus.read_byte(self.DEVICE)
      return(hex(val))

if __name__ == "__main__":
    wait = int(sys.argv[1])
    bus = int(sys.argv[2]) if len(sys.argv) > 2 else 1 
    at = readreg(bus)
    val = at.read(wait)
    print(val)
