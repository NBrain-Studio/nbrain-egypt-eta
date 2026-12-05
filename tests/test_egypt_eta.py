import json
import unittest

from nbrain_egypt_eta import (
    calculate_egypt_vat_and_wht,
    compute_eta_sha256_uuid,
    serialize_eta_document,
    validate_egypt_rin,
    verify_ereceipt_chain,
)
from nbrain_egypt_eta.mcp_server import handle_rpc


class TestEgyptEtaEngine(unittest.TestCase):
    def test_official_eta_array_and_decimal_preservation(self):
        raw = '{"issuer":{"name":"NBrain","rin":"123456789"},"discount":0.0,"taxableItems":[{"taxType":"T1","amount":14.00},{"taxType":"T4","amount":3.00}],"signatures":[{"value":"SIG"}]}'
        canonical = serialize_eta_document(raw)
        self.assertEqual(
            canonical,
            '"ISSUER""NAME""NBrain""RIN""123456789""DISCOUNT""0.0"'
            '"TAXABLEITEMS""TAXABLEITEMS""TAXTYPE""T1""AMOUNT""14.00"'
            '"TAXABLEITEMS""TAXTYPE""T4""AMOUNT""3.00"',
        )
        self.assertNotIn("SIGNATURES", canonical)

    def test_ereceipt_uuid_ignores_existing_header_uuid(self):
        r1 = '{"header":{"receiptNumber":"101","uuid":""},"totalAmount":114.00}'
        r2 = '{"header":{"receiptNumber":"101","uuid":"stale_uuid_value"},"totalAmount":114.00}'
        u1 = compute_eta_sha256_uuid(r1, mode="ereceipt")
        u2 = compute_eta_sha256_uuid(r2, mode="ereceipt")
        self.assertEqual(u1["sha256_hex"], u2["sha256_hex"])
        self.assertEqual(len(u1["sha256_hex"]), 64)

    def test_ereceipt_chain_validation(self):
        rec0 = {"header": {"receiptNumber": "R1", "uuid": "", "previousUUID": ""}, "totalAmount": "100.00"}
        u0 = compute_eta_sha256_uuid(rec0, mode="ereceipt")["sha256_hex"]
        rec0["header"]["uuid"] = u0

        rec1 = {"header": {"receiptNumber": "R2", "uuid": "", "previousUUID": u0}, "totalAmount": "228.00"}
        u1 = compute_eta_sha256_uuid(rec1, mode="ereceipt")["sha256_hex"]
        rec1["header"]["uuid"] = u1

        res = verify_ereceipt_chain([rec0, rec1])
        self.assertTrue(res["valid"])

        rec1_bad = {"header": {"receiptNumber": "R2", "uuid": u1, "previousUUID": "wrong"}, "totalAmount": "228.00"}
        res_bad = verify_ereceipt_chain([rec0, rec1_bad])
        self.assertFalse(res_bad["valid"])

    def test_egypt_rin_validation(self):
        self.assertTrue(validate_egypt_rin("204-891-537")["valid"])
        self.assertFalse(validate_egypt_rin("012345678")["valid"])
        self.assertFalse(validate_egypt_rin("111111111")["valid"])
        self.assertFalse(validate_egypt_rin("12345")["valid"])

    def test_decimal_vat_and_wht_precision(self):
        res = calculate_egypt_vat_and_wht("1000.00", vat_rate="14", wht_rate="3")
        self.assertEqual(res["vat_amount"], "140.00")
        self.assertEqual(res["wht_amount"], "30.00")
        self.assertEqual(res["gross_invoice_total"], "1140.00")
        self.assertEqual(res["net_payable_total"], "1110.00")
        with self.assertRaises(TypeError):
            calculate_egypt_vat_and_wht(1000.0)  # float forbidden

    def test_mcp_rpc_tools(self):
        init = handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "nbrain-egypt-eta-mcp")
        call = handle_rpc({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "validate_egypt_tax_rin", "arguments": {"rin": "318492057"}},
        })
        payload = json.loads(call["result"]["content"][0]["text"])
        self.assertTrue(payload["valid"])


if __name__ == "__main__":
    unittest.main()
