"""Validación de identificadores fiscales de Latinoamérica, China e India (specs/13-latam-verification.spec.md, 3.1).

Solo formato y dígito verificador: no consulta padrones oficiales.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

SCOPE_NOTE = (
    "Checks format and check digit only. It does not query the tax authority, so it cannot tell whether the "
    "taxpayer exists or is active."
)

_AR_PERSON = {"20", "23", "24", "27"}
_AR_COMPANY = {"30", "33", "34"}
_RFC_TABLE = "0123456789ABCDEFGHIJKLMN&OPQRSTUVWXYZ Ñ"
_RFC_GENERIC = {"XAXX010101000", "XEXX010101000"}
_NIT_WEIGHTS = (3, 7, 13, 17, 19, 23, 29, 37, 41, 43, 47, 53, 59, 67, 71)


@dataclass(frozen=True)
class TaxIdOutcome:
    country: str
    tax_id: str
    id_type: str
    entity: str | None
    format_ok: bool
    check_digit_ok: bool | None  # None: el tipo de identificador no tiene dígito verificador (PAN)
    reason: str | None

    @property
    def valid(self) -> bool:
        return self.format_ok and self.check_digit_ok is not False


def normalize(raw: str) -> str:
    return re.sub(r"[\s.\-/]", "", raw).upper()


def _out(country, tax_id, id_type, entity=None, fmt=False, dv=False, reason=None) -> TaxIdOutcome:
    return TaxIdOutcome(country, tax_id, id_type, entity, fmt, dv, reason)


def _repeated(s: str) -> bool:
    return len(set(s)) == 1


def _mod11_br(values: list[int], weights: list[int]) -> int:
    r = sum(v * w for v, w in zip(values, weights)) % 11
    return 0 if r < 2 else 11 - r


def check_ar(tax_id: str) -> TaxIdOutcome:
    t = "CUIT_CUIL"
    if not tax_id.isdigit():
        return _out("AR", tax_id, t, reason="bad_characters")
    if len(tax_id) != 11:
        return _out("AR", tax_id, t, reason="bad_length")
    prefix = tax_id[:2]
    if prefix not in _AR_PERSON | _AR_COMPANY:
        return _out("AR", tax_id, t, reason="bad_prefix")
    entity = "person" if prefix in _AR_PERSON else "company"
    weights = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
    r = 11 - sum(int(d) * w for d, w in zip(tax_id[:10], weights)) % 11
    expected = 0 if r == 11 else r
    ok = r != 10 and expected == int(tax_id[10])
    return _out("AR", tax_id, t, entity, True, ok, None if ok else "check_digit_mismatch")


def _check_cpf(tax_id: str) -> TaxIdOutcome:
    t = "CPF"
    if _repeated(tax_id):
        return _out("BR", tax_id, t, "person", reason="repeated_digits")
    d = [int(c) for c in tax_id]
    d1 = _mod11_br(d[:9], list(range(10, 1, -1)))
    d2 = _mod11_br(d[:9] + [d1], list(range(11, 1, -1)))
    ok = d[9] == d1 and d[10] == d2
    return _out("BR", tax_id, t, "person", True, ok, None if ok else "check_digit_mismatch")


def _check_cnpj(tax_id: str) -> TaxIdOutcome:
    t = "CNPJ"
    if not re.fullmatch(r"[A-Z0-9]{12}\d{2}", tax_id):
        return _out("BR", tax_id, t, "company", reason="bad_characters")
    if _repeated(tax_id):
        return _out("BR", tax_id, t, "company", reason="repeated_digits")
    values = [ord(c) - 48 for c in tax_id]
    w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = _mod11_br(values[:12], w1)
    d2 = _mod11_br(values[:12] + [d1], [6] + w1)
    ok = values[12] == d1 and values[13] == d2
    return _out("BR", tax_id, t, "company", True, ok, None if ok else "check_digit_mismatch")


def check_br(tax_id: str) -> TaxIdOutcome:
    if len(tax_id) == 11:
        if not tax_id.isdigit():
            return _out("BR", tax_id, "CPF", "person", reason="bad_characters")
        return _check_cpf(tax_id)
    if len(tax_id) == 14:
        return _check_cnpj(tax_id)
    if not re.fullmatch(r"[A-Z0-9]+", tax_id):
        return _out("BR", tax_id, "UNKNOWN", reason="bad_characters")
    return _out("BR", tax_id, "UNKNOWN", reason="bad_length")


def _rfc_date_ok(yymmdd: str) -> bool:
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    for century in (1900, 2000):
        try:
            date(century + yy, mm, dd)
            return True
        except ValueError:
            continue
    return False


def check_mx(tax_id: str) -> TaxIdOutcome:
    t = "RFC"
    if len(tax_id) not in (12, 13):
        return _out("MX", tax_id, t, reason="bad_length")
    entity = "company" if len(tax_id) == 12 else "person"
    letters = len(tax_id) - 9
    if not re.fullmatch(rf"[A-ZÑ&]{{{letters}}}\d{{6}}[A-Z0-9]{{3}}", tax_id):
        return _out("MX", tax_id, t, entity, reason="bad_characters")
    if not _rfc_date_ok(tax_id[letters:letters + 6]):
        return _out("MX", tax_id, t, entity, reason="bad_date")
    if tax_id in _RFC_GENERIC:
        return _out("MX", tax_id, t, None, True, True)
    padded = tax_id.rjust(13)
    total = sum(_RFC_TABLE.index(c) * (13 - i) for i, c in enumerate(padded[:12]))
    r = total % 11
    expected = "0" if r == 0 else ("A" if 11 - r == 10 else str(11 - r))
    ok = padded[12] == expected
    return _out("MX", tax_id, t, entity, True, ok, None if ok else "check_digit_mismatch")


def check_co(tax_id: str) -> TaxIdOutcome:
    t = "NIT"
    if not tax_id.isdigit():
        return _out("CO", tax_id, t, reason="bad_characters")
    if not 6 <= len(tax_id) <= 15:
        return _out("CO", tax_id, t, reason="bad_length")
    base = tax_id[:-1]
    total = sum(int(d) * w for d, w in zip(reversed(base), _NIT_WEIGHTS))
    r = total % 11
    expected = r if r in (0, 1) else 11 - r
    ok = expected == int(tax_id[-1])
    return _out("CO", tax_id, t, None, True, ok, None if ok else "check_digit_mismatch")


_USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_USCC_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
_GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GST_STATES = {f"{n:02d}" for n in range(1, 39)} | {"97", "99"}
_PAN = re.compile(r"[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]")


def check_cn(tax_id: str) -> TaxIdOutcome:
    """Código Unificado de Crédito Social (统一社会信用代码), GB 32100-2015."""
    t = "USCC"
    if len(tax_id) != 18:
        return _out("CN", tax_id, t, reason="bad_length")
    if any(c not in _USCC_CHARS for c in tax_id) or not tax_id[2:8].isdigit():
        return _out("CN", tax_id, t, reason="bad_characters")
    if tax_id[0] not in "123456789ABCDEFGNY":
        return _out("CN", tax_id, t, reason="bad_prefix")
    total = sum(_USCC_CHARS.index(c) * w for c, w in zip(tax_id[:17], _USCC_WEIGHTS))
    expected = _USCC_CHARS[(31 - total % 31) % 31]
    ok = tax_id[17] == expected
    return _out("CN", tax_id, t, "company", True, ok, None if ok else "check_digit_mismatch")


def _pan_entity(pan: str) -> str:
    return "person" if pan[3] == "P" else "company"


def check_in(tax_id: str) -> TaxIdOutcome:
    """GSTIN (15 caracteres, con dígito verificador) o PAN (10, solo formato)."""
    if len(tax_id) == 10:
        if not _PAN.fullmatch(tax_id):
            return _out("IN", tax_id, "PAN", reason="bad_characters")
        return _out("IN", tax_id, "PAN", _pan_entity(tax_id), True, None)
    t = "GSTIN"
    if len(tax_id) != 15:
        return _out("IN", tax_id, t, reason="bad_length")
    if any(c not in _GST_CHARS for c in tax_id) or not _PAN.fullmatch(tax_id[2:12]):
        return _out("IN", tax_id, t, reason="bad_characters")
    if tax_id[:2] not in _GST_STATES:
        return _out("IN", tax_id, t, reason="bad_prefix")
    total = 0
    for i, c in enumerate(tax_id[:14]):
        product = _GST_CHARS.index(c) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    expected = _GST_CHARS[(36 - total % 36) % 36]
    ok = tax_id[14] == expected
    return _out("IN", tax_id, t, _pan_entity(tax_id[2:12]), True, ok, None if ok else "check_digit_mismatch")


_CHECKS = {"AR": check_ar, "BR": check_br, "MX": check_mx, "CO": check_co, "CN": check_cn, "IN": check_in}


def validate(country: str, raw: str) -> TaxIdOutcome:
    tax_id = normalize(raw)
    if not tax_id:
        return _out(country, tax_id, "UNKNOWN", reason="bad_length")
    return _CHECKS[country](tax_id)
