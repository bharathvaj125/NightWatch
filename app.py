"""Start NightProof.

    python app.py            http://localhost:8000  (this computer)
    python app.py --https    https://<this computer's Wi-Fi address>:8443, for phones on the same Wi-Fi.
                             Phones need HTTPS for the camera, torch and motion sensors. The certificate is
                             self-made, so the phone shows a warning once: tap Advanced, then Proceed.
"""
import datetime
import ipaddress
import os
import socket
import sys

import uvicorn

from nightproof import config
from nightproof.server import create_app

app = create_app()


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; this only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def self_signed(ip):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    d = config.DATA / "certs"
    d.mkdir(parents=True, exist_ok=True)
    cert, key = d / f"cert-{ip}.pem", d / f"key-{ip}.pem"
    if cert.exists() and key.exists():
        return str(cert), str(key)
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{config.BRAND} dev")])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
         .not_valid_after(now + datetime.timedelta(days=90))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address(ip)),
                                                     x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
         .sign(k, hashes.SHA256()))
    cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
    return str(cert), str(key)


if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    if "--https" in sys.argv:
        ip = lan_ip()
        port = int(os.environ.get("PORT", "8443"))
        cert, key = self_signed(ip)
        print(f"{config.BRAND} on HTTPS. On a phone on the same Wi-Fi open:\n"
              f"  https://{ip}:{port}/drive/    https://{ip}:{port}/report/\n"
              f"  Command on this computer: https://localhost:{port}/command/\n"
              "The phone warns about the certificate once: tap Advanced, then Proceed.")
        uvicorn.run(app, host=host, port=port, ssl_certfile=cert, ssl_keyfile=key)
    else:
        port = int(os.environ.get("PORT", "8000"))
        print(f"{config.BRAND} running: http://localhost:{port}  (driver app /drive/, reports /report/)")
        uvicorn.run(app, host=host, port=port)
