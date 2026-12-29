"""Просит домашний роутер открыть порт (UPnP), чтобы другие могли подключаться к этой ноде."""
import re
import socket
import threading
import urllib.request
from urllib.parse import urljoin, urlsplit

SERVICES = ("urn:schemas-upnp-org:service:WANIPConnection:1", "urn:schemas-upnp-org:service:WANIPConnection:2",
            "urn:schemas-upnp-org:service:WANPPPConnection:1")
SSDP = ("239.255.255.250", 1900)


def _find_routers(target=SSDP, timeout=3):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    locations = []
    try:
        request = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
                   "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n")
        sock.sendto(request.encode(), target)
        while len(locations) < 4:
            data, sender = sock.recvfrom(4096)
            found = re.search(r"(?im)^location:\s*(\S+)", data.decode("latin-1"))
            # принимаем описание только от самого отправителя, а не с постороннего адреса
            if found and urlsplit(found.group(1)).hostname == sender[0]:
                locations.append(found.group(1))
    except OSError:
        pass
    finally:
        sock.close()
    return locations


def _open(url, data=None, headers=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(urllib.request.Request(url, data=data, headers=headers or {}), timeout=5) as response:
        return response.read(200_000).decode("utf-8", "replace")


def open_port(port, target=SSDP):
    """True, если роутер согласился открыть порт на час."""
    for location in _find_routers(target):
        try:
            description = _open(location)
            for part in re.findall(r"<service>(.*?)</service>", description, re.S):
                kind = re.search(r"<serviceType>\s*(.*?)\s*</serviceType>", part, re.S)
                path = re.search(r"<controlURL>\s*(.*?)\s*</controlURL>", part, re.S)
                if not kind or not path or kind.group(1) not in SERVICES:
                    continue
                control = urljoin(location, path.group(1))
                if urlsplit(control).hostname != urlsplit(location).hostname:
                    continue
                probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                probe.connect((urlsplit(control).hostname, 9))
                local = probe.getsockname()[0]
                probe.close()
                body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                        f'<u:AddPortMapping xmlns:u="{kind.group(1)}"><NewRemoteHost></NewRemoteHost>'
                        f'<NewExternalPort>{port}</NewExternalPort><NewProtocol>TCP</NewProtocol>'
                        f'<NewInternalPort>{port}</NewInternalPort><NewInternalClient>{local}</NewInternalClient>'
                        '<NewEnabled>1</NewEnabled><NewPortMappingDescription>DRAVCOIN</NewPortMappingDescription>'
                        '<NewLeaseDuration>3600</NewLeaseDuration></u:AddPortMapping></s:Body></s:Envelope>')
                _open(control, body.encode(), {"Content-Type": 'text/xml; charset="utf-8"',
                                               "SOAPAction": f'"{kind.group(1)}#AddPortMapping"'})
                return True
        except (OSError, ValueError):
            continue
    return False


class PortOpener(threading.Thread):
    def __init__(self, port):
        super().__init__(daemon=True)
        self.port, self.result = port, None      # None — ещё пробуем
        self.stopped = threading.Event()

    def run(self):
        while not self.stopped.is_set():
            try:
                self.result = open_port(self.port)
            except Exception:
                self.result = False
            self.stopped.wait(1800)
