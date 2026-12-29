import pandas as pd
import pytest

from automorphic_pit import audit_identity_clash


@pytest.mark.parametrize("mic,code", [
    ("XNYS", "MIC_MISMATCH"), ("xnas", "MIC_MATCH"), ("ZZZZ", "MIC_UNKNOWN"),
    (None, "MIC_UNKNOWN"), ("", "MIC_UNKNOWN"),
])
def test_listing_mic(mic, code):
    key = dict(ticker="TESTX", cik="0000001001")
    prices = pd.DataFrame([dict(**key, date="2020-01-02", close=10, mic=mic)])
    mapping = pd.DataFrame([dict(**key, effective_start="2020-01-01",
                                 effective_end="2020-12-31", mic="XNAS")])
    findings, meta = audit_identity_clash(prices, entity_map_df=mapping)
    assert [f.code for f in findings] == ["IDENTITY_CHECK_PASSED", code]
    assert meta["venue_mic"] == [code]
    assert findings[-1].severity.name == {
        "MIC_MISMATCH": "FAIL", "MIC_UNKNOWN": "ABSTAIN", "MIC_MATCH": "PASS"
    }[code]
