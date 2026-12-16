"""One trusted household network only. Never enable forwarding from the internet."""
import ipaddress
import os
import secrets
import socket

import uvicorn

if __name__ == "__main__":
    addresses = {
        info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        if ipaddress.ip_address(info[4][0]).is_private
        and not ipaddress.ip_address(info[4][0]).is_loopback
        and not ipaddress.ip_address(info[4][0]).is_link_local
    }
    if not addresses:
        raise SystemExit("Khong tim thay mang noi bo. Kiem tra Wi-Fi.")
    for host in sorted(addresses):
        print(f"Mo tren thiet bi cung mang: http://{host}:8012")
    os.environ["ONG_LAN_PASSWORD"] = secrets.token_hex(6)
    os.environ["ONG_YOUTUBE_WATCH"] = "1"
    print("Tai khoan: ong")
    print("Mat khau tam thoi:", os.environ["ONG_LAN_PASSWORD"])
    print("Chi dung Wi-Fi gia dinh tin cay. Dung bang Ctrl+C.")
    uvicorn.run("main:app", host="0.0.0.0", port=8012, access_log=False)
