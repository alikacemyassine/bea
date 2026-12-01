"""
Launch BEA FastAPI + Mobile Camera Demo over HTTPS on your local Wi-Fi LAN IP.

Why HTTPS? Mobile browsers (iOS Safari / Android Chrome) require HTTPS for live
camera (`getUserMedia`) on non-localhost LAN IP addresses.
"""
import argparse
from datetime import datetime, timedelta, timezone
import ipaddress
from pathlib import Path
import socket
import sys
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
import uvicorn

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _get_primary_lan_ip() -> str | None:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return None


def _get_lan_ipv4_addresses() -> list[str]:
    ips = set()
    primary = _get_primary_lan_ip()
    if primary:
        ips.add(primary)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addr = info[4][0]
            if not addr.startswith("127."):
                ips.add(addr)
    except Exception:
        pass
    ordered = ([primary] if primary else []) + sorted(i for i in ips if i != primary)
    return ordered


def _ensure_self_signed_cert(cert_path: Path, key_path: Path, san_ips: list[str]) -> None:
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "BEA Mobile KYC Local Dev"),
    ])
    san_entries: list[x509.GeneralName] = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    for ip in san_ips:
        try:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            pass

    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .sign(key, hashes.SHA256())
    )

    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def main():
    parser = argparse.ArgumentParser(description="Start BEA Mobile Camera HTTPS Server on LAN")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--http", action="store_true", help="Serve plain HTTP instead of self-signed HTTPS")
    args = parser.parse_args()

    primary = _get_primary_lan_ip()
    lan_ips = _get_lan_ipv4_addresses()
    scheme = "http" if args.http else "https"
    print("\n=== BEA ALGÉRIE BIOMETRIC MOBILE BANKING SERVER ===")
    print(f"Open App on this PC:  {scheme}://127.0.0.1:{args.port}/")
    for ip in lan_ips:
        tag = "  <-- USE THIS ON iPHONE (Primary Wi-Fi)" if ip == primary else ""
        print(f"Open App on PHONE:    {scheme}://{ip}:{args.port}/{tag}")
    print(f"Test Lab (/mobile):   {scheme}://{primary or '127.0.0.1'}:{args.port}/mobile")
    if not args.http:
        print("Note: Tap 'Advanced -> Proceed' once on your phone to accept the local dev certificate.\n")

    if args.http:
        uvicorn.run("backend.main:app", host="0.0.0.0", port=args.port, reload=False)
    else:
        cert_file = PROJECT_ROOT / "runtime" / "mobile_cert.pem"
        key_file = PROJECT_ROOT / "runtime" / "mobile_key.pem"
        _ensure_self_signed_cert(cert_file, key_file, lan_ips)
        uvicorn.run(
            "backend.main:app",
            host="0.0.0.0",
            port=args.port,
            ssl_certfile=str(cert_file),
            ssl_keyfile=str(key_file),
            reload=False,
        )


if __name__ == "__main__":
    main()
