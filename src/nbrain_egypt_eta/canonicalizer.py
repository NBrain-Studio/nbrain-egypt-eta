from __future__ import annotations

import copy
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

TWO_PLACES = Decimal("0.01")


class RawNumber(str):
    """Preserves exact numeric token text from source JSON during ETA serialization."""


def parse_json_preserving_numbers(raw_json: str) -> Any:
    """Parse JSON while preserving exact source numeric lexical representation."""
    return json.loads(
        raw_json,
        parse_float=RawNumber,
        parse_int=RawNumber,
    )


def _format_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, RawNumber):
        return str(value)
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def serialize_eta_document(
    node: Any,
    exclude_root_keys: tuple[str, ...] = ("signatures",),
    _is_root: bool = True,
) -> str:
    """
    Official Egyptian Tax Authority (sdk.invoicing.eta.gov.eg) recursive serializer.

    Rules:
    - Property names are converted to culture-invariant ASCII uppercase inside quotes.
    - Scalar values are emitted verbatim inside double quotes.
    - Array property P emits: "P""P"<elem1>"P"<elem2>... (or "P" if empty).
    - Null values are skipped per ETA canonicalization rules.
    """
    if isinstance(node, str) and _is_root:
        node = parse_json_preserving_numbers(node)

    excluded = {k.lower() for k in exclude_root_keys} if _is_root else set()

    if isinstance(node, dict):
        chunks: list[str] = []
        for key, val in node.items():
            if _is_root and key.lower() in excluded:
                continue
            if val is None:
                continue
            upper_key = f'"{key.upper()}"'
            if isinstance(val, dict):
                chunks.append(upper_key + serialize_eta_document(val, (), _is_root=False))
            elif isinstance(val, list):
                chunks.append(upper_key)
                for item in val:
                    if item is None:
                        continue
                    if isinstance(item, (dict, list)):
                        chunks.append(upper_key + serialize_eta_document(item, (), _is_root=False))
                    else:
                        chunks.append(f'{upper_key}"{_format_scalar(item)}"')
            else:
                chunks.append(f'{upper_key}"{_format_scalar(val)}"')
        return "".join(chunks)

    if isinstance(node, list):
        return "".join(
            serialize_eta_document(item, (), _is_root=False)
            if isinstance(item, (dict, list))
            else f'"{_format_scalar(item)}"'
            for item in node
            if item is not None
        )

    return f'"{_format_scalar(node)}"'


def compute_eta_sha256_uuid(
    document: str | dict[str, Any],
    mode: str = "ereceipt",
) -> dict[str, Any]:
    """
    Compute the official ETA canonical string and 64-hex UTF-8 SHA-256 UUID / CAdES hash.

    - mode='einvoice': strips top-level 'signatures' before serialization.
    - mode='ereceipt': clears 'header.uuid' (and strips 'signatures' if present) before serialization.
    """
    parsed = (
        parse_json_preserving_numbers(document)
        if isinstance(document, str)
        else copy.deepcopy(document)
    )
    if not isinstance(parsed, dict):
        raise ValueError("ETA document root must be a JSON object.")

    normalized_mode = mode.strip().lower()
    if normalized_mode not in {"einvoice", "ereceipt"}:
        raise ValueError("mode must be 'einvoice' or 'ereceipt'.")

    if normalized_mode == "ereceipt":
        header = parsed.get("header")
        if isinstance(header, dict) and "uuid" in header:
            header = dict(header)
            header["uuid"] = ""
            parsed = dict(parsed)
            parsed["header"] = header

    canonical = serialize_eta_document(parsed, exclude_root_keys=("signatures",), _is_root=True)
    payload_bytes = canonical.encode("utf-8")
    digest_hex = hashlib.sha256(payload_bytes).hexdigest()

    return {
        "mode": normalized_mode,
        "canonical_string": canonical,
        "utf8_byte_length": len(payload_bytes),
        "sha256_hex": digest_hex,
    }


def validate_egypt_rin(rin: str) -> dict[str, Any]:
    """Validate an Egyptian 9-digit Tax Registration Number (رقم التسجيل الضريبي المصري)."""
    cleaned = re.sub(r"[\s\-]", "", str(rin or ""))
    errors: list[str] = []
    if not cleaned.isdigit():
        errors.append("RIN must contain digits only (optional hyphens XXX-XXX-XXX allowed).")
    if len(cleaned) != 9:
        errors.append("Egyptian Tax Registration Number (RIN) must be exactly 9 digits.")
    if cleaned and cleaned[0] == "0":
        errors.append("Corporate Egyptian RIN cannot start with leading zero.")
    if len(set(cleaned)) == 1 and len(cleaned) == 9:
        errors.append("RIN cannot consist of 9 identical repeated digits.")

    formatted = f"{cleaned[:3]}-{cleaned[3:6]}-{cleaned[6:]}" if len(cleaned) == 9 and cleaned.isdigit() else cleaned
    return {
        "valid": len(errors) == 0,
        "rin_digits": cleaned,
        "rin_formatted": formatted,
        "errors": errors,
    }


def _to_decimal(val: str | int | Decimal, field_name: str) -> Decimal:
    if isinstance(val, float):
        raise TypeError(f"{field_name} must be passed as str, int, or Decimal (not binary float).")
    try:
        return Decimal(str(val))
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal value for {field_name}: {val!r}") from exc


def calculate_egypt_vat_and_wht(
    net_amount: str | int | Decimal,
    vat_rate: str | int | Decimal = "14",
    wht_rate: str | int | Decimal = "0",
    table_tax_rate: str | int | Decimal = "0",
) -> dict[str, str]:
    """
    Zero-drift Decimal calculator for Egyptian E-Invoices (EGP):
    - Table tax (T2) applies on net_amount.
    - Standard VAT (T1, default 14%) applies on (net_amount + table_tax).
    - Withholding tax (T4 — الخصم والتحصيل تحت حساب الضريبة: 1%, 3%, 5%) applies strictly on net_amount.
    - Total invoice payable = net_amount + table_tax + vat_amount - wht_amount.
    """
    net = _to_decimal(net_amount, "net_amount")
    v_rate = _to_decimal(vat_rate, "vat_rate")
    w_rate = _to_decimal(wht_rate, "wht_rate")
    t_rate = _to_decimal(table_tax_rate, "table_tax_rate")

    if net < Decimal("0"):
        raise ValueError("net_amount must be non-negative.")

    hundred = Decimal("100")
    net_q = net.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    table_tax = ((net_q * t_rate) / hundred).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    vat_base = net_q + table_tax
    vat_amount = ((vat_base * v_rate) / hundred).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    wht_amount = ((net_q * w_rate) / hundred).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    gross_before_wht = (vat_base + vat_amount).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    net_payable = (gross_before_wht - wht_amount).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    return {
        "currency": "EGP",
        "net_amount": format(net_q, "f"),
        "table_tax_amount": format(table_tax, "f"),
        "vat_rate_percent": format(v_rate, "f"),
        "vat_amount": format(vat_amount, "f"),
        "wht_rate_percent": format(w_rate, "f"),
        "wht_amount": format(wht_amount, "f"),
        "gross_invoice_total": format(gross_before_wht, "f"),
        "net_payable_total": format(net_payable, "f"),
    }


def verify_ereceipt_chain(receipts: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify sequential POS e-Receipt UUIDs and previousUUID links."""
    issues: list[str] = []
    computed_uuids: list[str] = []

    for idx, receipt in enumerate(receipts):
        header = receipt.get("header") or {}
        declared_uuid = str(header.get("uuid") or "").strip().lower()
        prev_uuid = str(header.get("previousUUID") or "").strip().lower()
        calc = compute_eta_sha256_uuid(receipt, mode="ereceipt")["sha256_hex"]
        computed_uuids.append(calc)

        if declared_uuid and declared_uuid != calc:
            issues.append(f"Receipt[{idx}] declared uuid {declared_uuid} != computed {calc}.")
        if idx == 0:
            if prev_uuid != "":
                issues.append(f"Receipt[0] first POS receipt should have empty previousUUID, got {prev_uuid!r}.")
        else:
            expected_prev = computed_uuids[idx - 1]
            if prev_uuid != expected_prev:
                issues.append(f"Receipt[{idx}] previousUUID {prev_uuid!r} != Receipt[{idx - 1}] UUID {expected_prev!r}.")

    return {
        "valid": len(issues) == 0,
        "receipt_count": len(receipts),
        "computed_uuids": computed_uuids,
        "issues": issues,
    }
