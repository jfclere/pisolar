import re
import time
import os
from datetime import datetime

import serial
import sys

CEREG_RE = re.compile(r"\+CEREG:\s*(?:\d+,)?(\d+)")

class AT:
    def __init__(self, port='/dev/ttyS0', Baud_rate=115200):
        self.port = port
        self.rate = Baud_rate
        self.ser = None

    def AT_port(self):
        print("Send AT verification port connection")
        try:
            self.ser = serial.Serial(self.port, self.rate, timeout=1, write_timeout=1)
            print("Send AT")
            resp = self.send_cmd("AT", wait=1.0, flush_input=True)
            if "OK" not in resp.splitlines():
                print("No reply from SIM7028")
                return False
            print('Serial port connection successful')
            return True
        except serial.SerialException as e:
            print(f"Serial error: {e}", file=sys.stderr, flush=True)
            self.ser = None
            return False

    def send_cmd(self, cmd, wait=0.5, flush_input=False):
        if self.ser is None or not self.ser.is_open:
            raise RuntimeError("Serial port is not open; call AT_port() first")
        if flush_input:
            self.ser.reset_input_buffer()

        self.ser.write((cmd + "\r\n").encode("utf-8"))
        self.ser.flush()

        lines = []
        deadline = time.monotonic() + wait

        while time.monotonic() < deadline:
            raw = self.ser.readline()
            if not raw:
                continue

            line = raw.decode("utf-8", errors="ignore").strip()
            if not line or line == cmd:
                continue

            lines.append(line)

            if line == "OK" or line == "ERROR" or line.startswith(("+CME ERROR", "+CMS ERROR")):
                break

        return "\n".join(lines)

    def wait_for_network(self, timeout=60, interval=2):
        """
        Ensures the SIM7028 radio is on, registered on the NB-IoT network
        (AT+CEREG?), and packet-attached (AT+CGATT?) before HTTP init.
        """

        # 1. Ensure full functionality (radio on)
        resp = self.send_cmd("AT+CFUN?", wait=0.5)
        if "+CFUN: 1" not in resp:
            print("Enabling modem radio (AT+CFUN=1)...", flush=True)
            self.send_cmd("AT+CFUN=1", wait=2.0)

        # 2. Poll signal, registration (CEREG), and attach (CGATT)
        deadline = time.time() + timeout
        while time.time() < deadline:
            csq = self.send_cmd("AT+CSQ", wait=0.5)
            cereg = self.send_cmd("AT+CEREG?", wait=0.5)
            cgatt = self.send_cmd("AT+CGATT?", wait=0.5)

            print(f"CSQ: {csq.replace(chr(13), ' ').replace(chr(10), ' ')} | "
                  f"CEREG: {cereg.replace(chr(13), ' ').replace(chr(10), ' ')} | "
                  f"CGATT: {cgatt.replace(chr(13), ' ').replace(chr(10), ' ')}",
                  flush=True)

            # Registered = home (,1) or roaming (,5)
            registered = (",1" in cereg) or (",5" in cereg)
            attached = ("+CGATT: 1" in cgatt)

            if registered and attached:
                print("Network registered and attached.", flush=True)
                return True

            time.sleep(interval)

        print("Timed out waiting for NB-IoT network registration/attach.", file=sys.stderr, flush=True)
        return False

    def connect_nbiot(self, attach_timeout=90.0):
        band_resp = self.send_cmd("AT+QCBAND?", wait=2.0)
        has_bands = any(
            line.strip() == "+QCBAND: 0,8,20,28"
            for line in band_resp.splitlines()
        )
        if not has_bands:
            resp = self.send_cmd("AT+QCBAND=0,8,20,28", wait=3.0)
            if "OK" not in resp:
                raise RuntimeError(f"QCBAND failed: {resp}")

        cops_resp = self.send_cmd("AT+COPS?", wait=2.0)
        has_auto = any(
            line.startswith("+COPS: 0")
            for line in cops_resp.splitlines()
        )
        if not has_auto:
            resp = self.send_cmd("AT+COPS=0", wait=3.0)
            if "OK" not in resp:
                raise RuntimeError(f"COPS=0 failed: {resp}")

        deadline = time.monotonic() + attach_timeout
        while time.monotonic() < deadline:
            status = self.send_cmd("AT+CEREG?", wait=1.0)
            matches = CEREG_RE.findall(status)
            stat = int(matches[-1]) if matches else None

            if stat in (1, 5):
                return status

            if stat == 3:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(30.0, remaining))
                continue

            time.sleep(3.0)

        raise TimeoutError(f"Not registered after {attach_timeout}s")

    def _cmd_reply(self, data):
        """Write raw data and return the 2nd reply line (the one after the
        echo), or "" if the modem answered with fewer lines or the serial
        port failed. readlines() returns after the 1s serial timeout."""
        try:
            self.ser.write(data.encode())
            lines = self.ser.readlines()
        except serial.SerialException as e:
            print("Serial error on {!r}: {}".format(data.strip(), e), file=sys.stderr, flush=True)
            return ""
        if len(lines) < 2:
            print("Short reply to {!r}: {}".format(data.strip(), lines))
            return ""
        return lines[1].decode('utf-8', errors='ignore').strip()

    def HTTPINIT(self):
        if self.ser is None:
            print("HTTP Initialization failed: serial port not open")
            return False

        resp = self.send_cmd("AT+HTTPINIT", wait=5.0)
        lines = resp.splitlines()
        print(resp)

        if "OK" in lines:
            print("HTTP Initialization Done")
            return True

        # Clear any leftover HTTP session from an earlier run and retry once
        self.send_cmd("AT+HTTPTERM", wait=3.0)
        resp = self.send_cmd("AT+HTTPINIT", wait=5.0)
        print(resp)

        if "OK" in resp.splitlines():
            print("HTTP Initialization Done")
            return True

        print("HTTP Initialization failed")
        return False

    def HTTPPARA(self, url):
        """Set the URL; returns True on failure."""
        print("Connecting to URL")
        command = 'AT+HTTPPARA=URL,{}\r\n'.format(url)
        res_PARA = self._cmd_reply(command)
        print(res_PARA)
        if res_PARA == "OK":
            print("Connected to:" + url)
            return False
        print("Connection failed")
        return True

    def HTTPDATA(self, data):
        """Upload the request body; returns True on failure."""
        l = str(len(data))
        command = 'AT+HTTPDATA={},1000\r\n'.format(l)
        res_httpdata = self._cmd_reply(command)
        print(res_httpdata)
        if res_httpdata != 'DOWNLOAD':
            print("HTTPDATA: no DOWNLOAD prompt")
            return True
        res_inputdata = self._cmd_reply(data)
        print(res_inputdata)
        return False

        # while res_httpdata == "ERROR":
        #     ser.write(b'AT+HTTPDATA=2,1000\n\r')
        # ser.write(string.encode())
        # time.sleep(2)
        # print(data.encode())
        # ser.write(data.encode())

    # Add a header
    def ADDHEADER(self, header, value):
        # This one is not accepted by the SIM7928 logic.
        #command = 'AT+HTTPPARA="USERDATA","' + header + ': \\"' + value + '\\""\r\n' 
        # add in httpd.conf RequestHeader edit If-None-Match ^(?!(?:W/)?")(.+)$ "\"$1\"" 
        command = 'AT+HTTPPARA="USERDATA","' + header + ': ' + value + '"\r\n' 
        print(command)
        res = self._cmd_reply(command)
        print(res)
        return res != 'OK'

    def HTTPACTION(self, action, timeout=120):
        print('send request')
        command = 'AT+HTTPACTION={}\r\n'.format(action)
        # read headers
        res_aciton = self._cmd_reply(command)
        # if res_aciton == 'OK':
        #     print('Waiting for response!')
        #     while True:
        #         print('.', end='')
        #         line = ser.readline().decode('utf-8').strip()
        #         if line.startswith("+HTTPACTION: "):
        #             res_callback = line.split(": ")[1]  # Extract the part after ": "
        #             action, status_code, response_length = res_callback.split(",")[:3]
        #
        #             if int(action) == 1:
        #                 request_type = "POST"
        #             else:
        #                 request_type = "GET"
        #             print('')
        #             print("Request Type:", request_type)
        #             print("Status Code:", status_code)
        #             print("Response Length:", response_length)
        #             break
        if res_aciton == 'OK':
            print('Waiting for response!')
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                print('.', end='', flush=True)
                line = self.ser.readline().decode('utf-8', errors='ignore').strip()

                if line == "ERROR" or line.startswith("+CME ERROR"):
                    print('\nHTTPACTION error: ' + line)
                    return None

                if not line.startswith("+HTTPACTION: "):
                    continue

                res_callback = line.split(": ")[1]  # Extract the part after ": "
                fields = res_callback.split(",")
                if len(fields) < 3:
                    # e.g. "+HTTPACTION: 0,601" -> modem-side failure code
                    print('\nHTTPACTION failed: ' + line)
                    return None
                action, status_code, response_length = fields[:3]

                request_type = "POST" if int(action) == 1 else "GET"

                print('\n Method: ', request_type)
                print('Status:', status_code)
                print('Content-Length:', response_length)
                status_code = int(status_code)
                if status_code == 304:
                    print('OK Not Modified!')
                    return ""
                if status_code >= 200 and status_code < 300:
                    print('OK!')
                    return self.HTTPREAD(response_length)
                else:
                    print('Not OK: ', status_code)
                return None
            print('\nHTTPACTION timeout after {}s'.format(timeout))
        return None


    def HTTPREAD(self, data_length):
        print('Reading Response')
        command = 'AT+HTTPREAD=0,{}\r\n'.format(data_length)
        try:
            self.ser.write(command.encode())
            res_action = self.ser.readlines()
            print(res_action)
            resp = decode_httpread(res_action)
        except (serial.SerialException, ValueError) as e:
            # ValueError covers UnicodeDecodeError and a bad +HTTPREAD size
            print("HTTPREAD failed: {}".format(e), file=sys.stderr, flush=True)
            return None
        print(resp)
        print("End Response")
        return resp

    # HEADER:
    # [b'AT+HTTPHEAD\r\n', b'+HTTPHEAD: 252\r\n', b'HTTP/1.1 200 OK\r\n', b'Date: Sat, 05 Dec 2026 16:48:44 GMT\r\n', b'Server: Apache/2.4.71 (Fedora Linux) OpenSSL/3.5.9\r\n', b'Upgrade: h2\r\n', b'Connection: Upgrade\r\n', b'Last-Modified: Thu, 03 Dec 2026 10:11:46 GMT\r\n', b'ETag: "21-661b7fcad12a3"\r\n', b'Accept-Ranges: bytes\r\n', b'Content-Length: 33\r\n', b'OK\r\n']
    def HTTPHEAD(self):
        print('Reading Headers')
        command = 'AT+HTTPHEAD\r\n'
        try:
            self.ser.write(command.encode())
            res_action = self.ser.readlines()
        except serial.SerialException as e:
            print("HTTPHEAD failed: {}".format(e), file=sys.stderr, flush=True)
            return []
        print(res_action)
        return res_action

    def HTTPPUT(self, url, data, login, password):
        if not self.HTTPINIT():
            return True
        if self.HTTPPARA(url):
            self.HTTPTERM()
            return True
        # set basic auth
        import base64
        auth = base64.b64encode((login + ':' + password).encode()).decode()
        command = 'AT+HTTPPARA=USERDATA,"Authorization: Basic {}"\r\n'.format(auth)
        res = self._cmd_reply(command)
        print(res)
        if res != 'OK':
            print("Setting Authorization header failed")
            self.HTTPTERM()
            return True
        if self.HTTPDATA(data):
            self.HTTPTERM()
            return True
        resp = self.HTTPACTION(4)
        self.HTTPTERM()
        if resp is None:
            return True
        return False

    def HTTPTERM(self):
        print("Closing HTTP connection")
        command = 'AT+HTTPTERM\r\n'
        res_term = self._cmd_reply(command)
        if res_term == 'OK':
            print("bye")

    def HTTPDATE(self):
        print("Reading date")
        command = 'AT+CCLK?\r\n'
        res = self._cmd_reply(command)
        if "+CCLK:" not in res:
            return None
        idx1 = res.find("\"")
        idx2 = res.find("+", idx1)
        sdate = res[idx1+1:idx2] 
        try:
            datetime_object = datetime.strptime(sdate, '%Y/%m/%d,%H:%M:%S') 
            print(datetime_object)
        except:
            return None
        return datetime_object

class NODEINFO:
  def __init__(self):
    self.machine_id="a470a4070ed946d2ad6b98a9cf130f7b"
    try:
      text_file = open("/etc/machine-id");
      self.machine_id = text_file.readline().rstrip()
      text_file.close()
    except Exception as e:
      print('Exception: ' + str(e))

    self.server="jfclere.myddns.me"
    self.login="jfclere"
    self.password="changeit"
    home_directory = os.path.expanduser( '~' )
    try:
      text_file = open(home_directory + "/.netrc")
      for i in range(3): 
        txt = text_file.readline()
        x = txt.split(" ")
        if x[0] == "machine":
          self.machine=x[1].rstrip()
        if x[0] == "login":
          self.login=x[1].rstrip()
        if x[0] == "password":
           text_file.close()
    except Exception as e:
      print('Exception: ' + str(e))
      return


def get_etag(lines):
    resp = ""
    indata = False
    for line in lines:
        text = line.decode('utf-8', errors='ignore')
        stripped = text.strip()
        if stripped.startswith('+HTTPHEAD:'):
            size = int(stripped.split(':')[1].strip())
            if size == 0:
                break
            indata = True
            continue
        if stripped.startswith('AT+HTTPHEAD') or stripped == 'OK' or stripped == '':
            if not indata:
                continue
        if indata:
            if stripped.startswith('ETag:'):
                return stripped.split(":", 1)[1].strip().strip('"')
    return None

def decode_httpread(lines):
    resp = ""
    indata = False
    for line in lines:
        text = line.decode('utf-8')
        stripped = text.strip()
        if stripped.startswith('+HTTPREAD:'):
            size = int(stripped.split(':')[1].strip())
            if size == 0:
                break
            indata = True
            continue
        if stripped.startswith('AT+HTTPREAD') or stripped == 'OK' or stripped == '':
            if not indata:
                continue
        if indata:
            resp = resp + text
    return resp

def decode_nodeinfo(resp):
    fields = resp.strip().split('\n')
    info = {}
    if len(fields) > 0:
        info['REMOTE_DIR'] = fields[0].strip()
    if len(fields) > 1:
        info['WAIT_TIME'] = int(fields[1].strip())
    if len(fields) > 2:
        info['BAT_LOW'] = int(fields[2].strip())
    if len(fields) > 3:
        info['GIT_VER'] = fields[3].strip()
    if len(fields) > 4:
        info['BATCHARGED'] = int(fields[4].strip())
    if len(fields) > 5:
        info['TIME_ACTIVE'] = int(fields[5].strip())
    return info


if __name__ == '__main__':
    # ser = serial.Serial('COM6', 115200, timeout=1)
    modem = AT()
    modem.AT_port()
    if not modem.HTTPINIT():
        print("HTTPINIT failed")
        sys.exit(1)
    mydate = modem.HTTPDATE()
    if not mydate:
        print("HTTPDATE failed")
        sys.exit(0)

    # Read the configuration
    info = NODEINFO()
    print('server: ' + info.server)
    print('machine_id: ' + info.machine_id)

    # Do a GET to the configuration file
    modem.HTTPPARA('https://'+ info.server + '/machines/' + info.machine_id)
    resp = modem.HTTPACTION(0)
    modem.HTTPTERM()
    if not resp:
        print("GET failed")
        sys.exit(1)
    else:
        print(resp)
    sys.exit(0)
    print('Continue？yes/no')
    user_input = input()
    if user_input.lower() == 'y' or user_input.lower() == 'yes':
        print("Enter your data to send")
        data = input()
        modem.HTTPDATA(data)
        modem.HTTPACTION(1)
        while True:
            print("Request end")
            print("Continue？yes/no")
            user_input = input()
            if user_input.lower() == 'y' or user_input.lower() == 'yes':
                print("Enter data to send")
                data = input()
                modem.HTTPDATA(data)
                modem.HTTPACTION(1)
            else:
                modem.HTTPACTION(0)
                modem.HTTPTERM()
                break
    elif user_input.lower() == 'no':
        modem.HTTPACTION(0)
        modem.HTTPTERM()
    else:
        print("Done！")

