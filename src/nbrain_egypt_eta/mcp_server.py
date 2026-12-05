from __future__ import annotations

import json
import sys
from typing import Any

from .canonicalizer import (
    calculate_egypt_vat_and_wht,
    compute_eta_sha256_uuid,
    validate_egypt_rin,
    verify_ereceipt_chain,
)

TOOLS = [
    {
        "name": "compute_eta_document_uuid",
        "description": "Canonicalize an Egyptian Tax Authority (ETA) B2B E-Invoice or B2C E-Receipt JSON per sdk.invoicing.eta.gov.eg and return the 64-hex UTF-8 SHA-256 UUID / CAdES signing digest.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_json": {"type": "string", "description": "Raw ETA E-Invoice or E-Receipt JSON string"},
                "mode": {"type": "string", "enum": ["ereceipt", "einvoice"], "default": "ereceipt"},
            },
            "required": ["document_json"],
        },
    },
    {
        "name": "validate_egypt_tax_rin",
        "description": "Validate a 9-digit Egyptian corporate Tax Registration Number (RIN / رقم التسجيل الضريبي المصري).",
        "inputSchema": {
            "type": "object",
            "properties": {"rin": {"type": "string"}},
            "required": ["rin"],
        },
    },
    {
        "name": "calculate_egypt_vat_wht",
        "description": "Calculate exact Decimal Egyptian EGP 14% VAT (T1), Table Tax (T2), and T4 Withholding Tax (1%, 3%, 5%).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "net_amount": {"type": "string"},
                "vat_rate": {"type": "string", "default": "14"},
                "wht_rate": {"type": "string", "default": "0"},
                "table_tax_rate": {"type": "string", "default": "0"},
            },
            "required": ["net_amount"],
        },
    },
    {
        "name": "verify_eta_ereceipt_chain",
        "description": "Verify cryptographic UUID and sequential previousUUID links across an array of Egyptian POS B2C E-Receipts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "receipts_json": {"type": "string", "description": "JSON array of ETA E-Receipt objects"}
            },
            "required": ["receipts_json"],
        },
    },
]


def handle_rpc(req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "nbrain-egypt-eta-mcp", "version": "1.0.0"},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        try:
            if name == "compute_eta_document_uuid":
                res = compute_eta_sha256_uuid(args["document_json"], args.get("mode", "ereceipt"))
            elif name == "validate_egypt_tax_rin":
                res = validate_egypt_rin(args["rin"])
            elif name == "calculate_egypt_vat_wht":
                res = calculate_egypt_vat_and_wht(
                    args["net_amount"],
                    args.get("vat_rate", "14"),
                    args.get("wht_rate", "0"),
                    args.get("table_tax_rate", "0"),
                )
            elif name == "verify_eta_ereceipt_chain":
                receipts = json.loads(args["receipts_json"])
                res = verify_ereceipt_chain(receipts)
            else:
                raise ValueError(f"Unknown tool: {name}")
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": str(exc)}],
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        resp = handle_rpc(json.loads(line))
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
