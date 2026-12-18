"""Anmeldung: lokale Konten, Active Directory (LDAP-Bind) und optional Windows-SSO per Header."""
import secrets
import string
import time
from collections import defaultdict

from werkzeug.security import check_password_hash, generate_password_hash


class AuthError(Exception):
    pass


def hash_password(password: str) -> str:
    # PBKDF2 statt scrypt: läuft auch mit dem Python von macOS (LibreSSL ohne scrypt)
    return generate_password_hash(password, method="pbkdf2:sha256:600000")


def verify_password(pw_hash: str, password: str) -> bool:
    return bool(pw_hash) and check_password_hash(pw_hash, password)


def random_password(length=12) -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.isdigit() for c in pw) and any(c.isupper() for c in pw) and any(c.islower() for c in pw):
            return pw


def password_problem(password: str):
    if len(password) < 10:
        return "Das Passwort muss mindestens 10 Zeichen lang sein."
    classes = sum([any(c.islower() for c in password), any(c.isupper() for c in password),
                   any(c.isdigit() for c in password), any(not c.isalnum() for c in password)])
    if classes < 3:
        return "Das Passwort braucht mindestens drei der vier Zeichenarten: Klein-, Großbuchstaben, Ziffern, Sonderzeichen."
    return None


def normalize_username(name: str) -> str:
    """'DOMAIN\\max.muster' oder 'max.muster@firma.local' -> 'max.muster'."""
    name = (name or "").strip()
    if "\\" in name:
        name = name.split("\\", 1)[1]
    if "@" in name:
        name = name.split("@", 1)[0]
    return name


# --------------------------------------------------------------------------- Sperre nach Fehlversuchen

class LoginThrottle:
    def __init__(self, max_failures=5, lock_seconds=300):
        self.max_failures = max_failures
        self.lock_seconds = lock_seconds
        self.failures = defaultdict(list)

    def _key(self, username, ip):
        return f"{(username or '').lower()}|{ip}"

    def locked(self, username, ip):
        key = self._key(username, ip)
        cutoff = time.time() - self.lock_seconds
        self.failures[key] = [t for t in self.failures[key] if t > cutoff]
        return len(self.failures[key]) >= self.max_failures

    def fail(self, username, ip):
        self.failures[self._key(username, ip)].append(time.time())

    def reset(self, username, ip):
        self.failures.pop(self._key(username, ip), None)


# --------------------------------------------------------------------------- Active Directory

def ldap_authenticate(cfg, username: str, password: str):
    """Prüft Benutzername/Passwort per LDAP-Bind gegen das AD.

    cfg ist der Abschnitt [ldap] aus config.ini. Rückgabe: dict mit username, display_name,
    email, groups – oder None bei falschen Zugangsdaten. Wirft AuthError bei Konfigurations-
    oder Verbindungsproblemen.
    """
    if not password:
        return None  # niemals anonymen/unauthentifizierten Bind zulassen
    try:
        from ldap3 import Connection, Server, Tls, SIMPLE
        from ldap3.utils.conv import escape_filter_chars
    except ImportError as exc:
        raise AuthError("Das Python-Paket 'ldap3' ist nicht installiert (pip install ldap3).") from exc

    import ssl

    sam = normalize_username(username)
    server_url = cfg.get("server", "").strip()
    if not server_url:
        raise AuthError("In config.ini ist kein LDAP-Server eingetragen.")

    tls = None
    ca_file = cfg.get("ca_file", "").strip()
    if ca_file or cfg.getboolean("use_ssl", fallback=True) or cfg.getboolean("start_tls", fallback=False):
        tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=ca_file or None)

    server = Server(server_url, use_ssl=server_url.lower().startswith("ldaps") or cfg.getboolean("use_ssl", fallback=True),
                    tls=tls, connect_timeout=5)
    upn_suffix = cfg.get("upn_suffix", "").strip()
    bind_user = f"{sam}@{upn_suffix}" if upn_suffix else username
    conn = Connection(server, user=bind_user, password=password, authentication=SIMPLE,
                      receive_timeout=10, raise_exceptions=False)
    try:
        if not conn.open():
            raise AuthError("Verbindung zum Anmeldeserver (AD) fehlgeschlagen.")
        if cfg.getboolean("start_tls", fallback=False):
            conn.start_tls()
        if not conn.bind():
            return None
        info = {"username": sam, "display_name": sam, "email": None, "groups": []}
        base_dn = cfg.get("base_dn", "").strip()
        if base_dn:
            conn.search(base_dn, f"(&(objectClass=user)(sAMAccountName={escape_filter_chars(sam)}))",
                        attributes=["displayName", "mail", "memberOf", "sAMAccountName"])
            if conn.entries:
                e = conn.entries[0]
                info["username"] = str(e.sAMAccountName) if e.sAMAccountName else sam
                info["display_name"] = str(e.displayName) if e.displayName else sam
                info["email"] = str(e.mail) if e.mail else None
                info["groups"] = [str(x).lower() for x in (e.memberOf.values if e.memberOf else [])]
        return info
    except AuthError:
        raise
    except Exception as exc:  # Netzwerk, TLS, ...
        raise AuthError(f"Fehler bei der AD-Anmeldung: {exc}") from exc
    finally:
        try:
            conn.unbind()
        except Exception:
            pass


def role_from_groups(cfg, groups, current_role=None):
    groups = [g.lower() for g in groups]
    admin_group = cfg.get("admin_group", "").strip().lower()
    tl_group = cfg.get("teamleiter_group", "").strip().lower()
    if admin_group and admin_group in groups:
        return "admin"
    if tl_group and tl_group in groups:
        return "teamleiter"
    if admin_group or tl_group:
        return "mitarbeiter"
    return current_role or "mitarbeiter"


def in_required_group(cfg, groups):
    required = cfg.get("required_group", "").strip().lower()
    return not required or required in [g.lower() for g in groups]


__all__ = [
    "AuthError", "hash_password", "verify_password", "random_password", "password_problem",
    "normalize_username", "LoginThrottle", "ldap_authenticate", "role_from_groups", "in_required_group",
    "generate_password_hash",
]
