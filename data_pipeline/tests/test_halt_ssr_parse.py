"""Offline parse tests for the halt RSS + SSR CSV formats (fixtures copied
from live nasdaqtrader.com responses, 2026-07-12)."""
from datetime import date, datetime

import halt_ssr_archiver as ha

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:ndaq="http://www.nasdaqtrader.com/">
  <channel>
    <title>NASDAQTrader.com</title>
    <item>
      <title>EDBL</title>
      <ndaq:HaltDate>07/10/2026</ndaq:HaltDate>
      <ndaq:HaltTime>19:50:00.000</ndaq:HaltTime>
      <ndaq:IssueSymbol>EDBL</ndaq:IssueSymbol>
      <ndaq:IssueName>Edible Garden AG Inc Cmn</ndaq:IssueName>
      <ndaq:Market>NASDAQ</ndaq:Market>
      <ndaq:ReasonCode>T1</ndaq:ReasonCode>
      <ndaq:PauseThresholdPrice />
      <ndaq:ResumptionDate />
      <ndaq:ResumptionQuoteTime />
      <ndaq:ResumptionTradeTime />
    </item>
    <item>
      <title>XYZ</title>
      <ndaq:HaltDate>07/10/2026</ndaq:HaltDate>
      <ndaq:HaltTime>09:45:12.000</ndaq:HaltTime>
      <ndaq:IssueSymbol>XYZ</ndaq:IssueSymbol>
      <ndaq:IssueName>Xyz Corp</ndaq:IssueName>
      <ndaq:Market>NASDAQ</ndaq:Market>
      <ndaq:ReasonCode>LUDP</ndaq:ReasonCode>
      <ndaq:PauseThresholdPrice>4.15</ndaq:PauseThresholdPrice>
      <ndaq:ResumptionDate>07/10/2026</ndaq:ResumptionDate>
      <ndaq:ResumptionQuoteTime>09:45:12</ndaq:ResumptionQuoteTime>
      <ndaq:ResumptionTradeTime>09:50:12</ndaq:ResumptionTradeTime>
    </item>
  </channel>
</rss>
"""

SSR_CSV = b"""Symbol,Security Name,Market Category,Trigger Time
MNTSW,Momentus Inc. Wts,R,7/9/2026 9:30:00 AM
XOSWW,"Xos, Inc. Warrants",R,7/9/2026 9:30:00 AM
TRNR,Interactive Strength Inc. Cm,R,7/9/2026 1:05:33 PM
20260710163012
"""


def test_parse_halts_rss():
    fetched = datetime(2026, 7, 12, 6, 0)
    df = ha.parse_halts_rss(RSS.encode(), fetched)
    assert df.height == 2
    edbl = df.filter(df["symbol"] == "EDBL").row(0, named=True)
    assert edbl["halt_ts"] == datetime(2026, 7, 10, 19, 50)
    assert edbl["reason_code"] == "T1"
    assert edbl["resumption_date"] is None
    xyz = df.filter(df["symbol"] == "XYZ").row(0, named=True)
    assert xyz["pause_threshold_price"] == 4.15
    assert xyz["resumption_date"] == date(2026, 7, 10)
    assert xyz["resumption_trade_time"] == "09:50:12"


def test_parse_ssr_csv():
    df = ha.parse_ssr_csv(SSR_CSV, file_date=date(2026, 7, 10))
    assert df.height == 3                      # timestamp trailer line dropped
    assert df.columns == ["symbol", "security_name", "market_category",
                          "trigger_ts", "file_date"]
    trnr = df.filter(df["symbol"] == "TRNR").row(0, named=True)
    assert trnr["trigger_ts"] == datetime(2026, 7, 9, 13, 5, 33)  # PM parsed
    xos = df.filter(df["symbol"] == "XOSWW").row(0, named=True)
    assert xos["security_name"] == "Xos, Inc. Warrants"           # quoted comma ok
    assert str(trnr["file_date"]) == "2026-07-10"


def test_ssr_missing_detection():
    # weekend/holiday responses are HTML, not the CSV -- fetch_ssr_file guards
    # on the header; parse should raise loudly if fed garbage columns
    import pytest
    with pytest.raises(Exception):
        ha.parse_ssr_csv(b"<html><body>nope</body></html>", date(2026, 7, 11))
