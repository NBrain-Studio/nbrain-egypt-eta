from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .canonicalizer import (
    calculate_egypt_vat_and_wht,
    compute_eta_sha256_uuid,
    validate_egypt_rin,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="nbrain-egypt-eta",
        description="Egyptian Tax Authority (ETA) E-Invoice & E-Receipt CLI by NBrain (nbra.in)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_hash = sub.add_parser("uuid", help="Canonicalize an ETA JSON file/string and compute 64-hex SHA-256 UUID")
    p_hash.add_argument("input", help="Path to JSON file or inline JSON string")
    p_hash.add_argument("--mode", choices=["ereceipt", "einvoice"], default="ereceipt")

    p_rin = sub.add_parser("rin", help="Validate 9-digit Egyptian Tax Registration Number (RIN)")
    p_rin.add_argument("rin", help="9-digit RIN (e.g. 123-456-789)")

    p_tax = sub.add_parser("tax", help="Calculate exact Decimal Egyptian 14%% VAT and T4 WHT")
    p_tax.add_argument("net", help="Net amount in EGP")
    p_tax.add_argument("--vat", default="14", help="VAT rate percent (default: 14)")
    p_tax.add_argument("--wht", default="0", help="Withholding tax rate percent (0, 1, 3, 5)")
    p_tax.add_argument("--table-tax", default="0", help="Table tax rate percent")

    args = parser.parse_args(argv)
    if args.cmd == "uuid":
        p = Path(args.input)
        raw = p.read_text(encoding="utf-8") if p.exists() else args.input
        out = compute_eta_sha256_uuid(raw, mode=args.mode)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "rin":
        out = validate_egypt_rin(args.rin)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0 if out["valid"] else 1
    if args.cmd == "tax":
        out = calculate_egypt_vat_and_wht(args.net, args.vat, args.wht, args.table_tax)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
