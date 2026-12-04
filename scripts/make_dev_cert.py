"""Make a local HTTPS certificate for the AI Arcade (brief 4.4, Nuxt HTTPS option).

    python scripts/make_dev_cert.py            # writes runtime/certs/
    python scripts/make_dev_cert.py --force    # replace existing files

What it makes:
  runtime/certs/arcade-dev-root.pem   a local root CA certificate (trust this one, see SECURITY.md)
  runtime/certs/localhost.pem         the server certificate (+ the root, as a chain)
  runtime/certs/localhost-key.pem     the server's private key (never commit; runtime/ is git-ignored)

Why it is safe to trust the root on your own computer:
  * Name constraints (critical): the root can only ever vouch for localhost, *.localhost,
    127.0.0.1 and ::1. A certificate it signed for any real site would be rejected.
  * The root's private key exists only in memory while this script runs and is never written
    to disk, so nobody, including you, can sign anything else with it later.
  * Re-running makes a brand-new root; remove the old one from Windows when you do.
"""
from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runtime" / "certs"
NAMES = ["localhost", "arcade.localhost"]
IPS = ["127.0.0.1", "::1"]
LEAF_DAYS = 397  # browsers refuse server certificates valid for longer than ~398 days


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "AI Arcade (local development)"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make(force: bool = False) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    targets = [OUT / "arcade-dev-root.pem", OUT / "localhost.pem", OUT / "localhost-key.pem"]
    if any(p.exists() for p in targets) and not force:
        sys.exit(f"Certificates already exist in {OUT}. Use --force to replace them.")

    now = dt.datetime.now(dt.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = _name(f"AI Arcade local root {now:%Y-%m-%d %H:%M}")
    constraints = x509.NameConstraints(
        permitted_subtrees=[x509.DNSName("localhost"), x509.DNSName(".localhost"),
                            x509.IPAddress(ipaddress.ip_network("127.0.0.1/32")),
                            x509.IPAddress(ipaddress.ip_network("::1/128"))],
        excluded_subtrees=None,
    )
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name).issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=LEAF_DAYS + 1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                     crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(constraints, critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    leaf_key = ec.generate_private_key(ec.SECP256R1())
    san = [x509.DNSName(n) for n in NAMES] + [x509.IPAddress(ipaddress.ip_address(i)) for i in IPS]
    leaf = (
        x509.CertificateBuilder()
        .subject_name(_name("localhost")).issuer_name(ca_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=LEAF_DAYS))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                     crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    del ca_key  # never written anywhere

    pem = serialization.Encoding.PEM
    targets[0].write_bytes(ca.public_bytes(pem))
    targets[1].write_bytes(leaf.public_bytes(pem) + ca.public_bytes(pem))
    targets[2].write_bytes(leaf_key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    print(f"Wrote {', '.join(p.name for p in targets)} to {OUT}")
    print(f"Root fingerprint (SHA-256): {ca.fingerprint(hashes.SHA256()).hex(':').upper()}")
    print(f"Server certificate valid until {leaf.not_valid_after_utc:%Y-%m-%d} for {', '.join(NAMES + IPS)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="replace existing certificates")
    make(parser.parse_args().force)
