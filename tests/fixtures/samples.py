"""Synthetic document text shaped like TCS filings. Figures are made up for tests."""

STATEMENT_Q2 = """TATA CONSULTANCY SERVICES LIMITED
Statement of Consolidated Audited Financial Results for the quarter and six month period ended September 30, 2026
(₹ crore)
Particulars Three month period ended Six month period ended Year ended
September 30, 2026 June 30, 2026 September 30, 2025 September 30, 2026 September 30, 2025 March 31, 2026
1 Revenue from operations 66,000 65,000 62,000 1,31,000 1,23,500 2,52,000
2 Other income 1,100 900 1,000 2,000 1,900 3,800
Total income 67,100 65,900 63,000 1,33,000 1,25,400 2,55,800
Expenses
(a) Employee benefit expenses 37,000 36,500 35,000 73,500 69,800 1,42,000
(b) Cost of equipment and software licences 700 650 800 1,350 1,500 3,000
(c) Finance costs 200 190 180 390 360 750
(d) Depreciation and amortisation expense 1,400 1,380 1,300 2,780 2,600 5,300
(e) Other expenses 11,000 10,800 10,500 21,800 20,900 42,500
Total expenses 50,300 49,520 47,780 99,820 95,160 1,93,550
Profit before tax 16,800 16,380 15,220 33,180 30,240 62,250
Tax expense
Total tax expense 4,300 4,180 3,900 8,480 7,740 15,900
Profit for the period 12,500 12,200 11,320 24,700 22,500 46,350
Earnings per equity share:-
Basic and diluted (₹) 34.55 33.72 31.29 68.27 62.19 128.10
"""

STANDALONE_PAGE = """Statement of Standalone Audited Financial Results
(₹ crore)
Revenue from operations 55,000 54,000 52,000
Profit for the period 11,000 10,800 10,100
"""

FACTSHEET_Q2 = """TCS Q2 FY27 Fact Sheet
Revenue ₹66,000 Cr; Revenue $7,640 Mn
Constant currency revenue growth 2.8% YoY
Operating Margin 24.1%
Net Margin 18.9%
Workforce 598,056
LTM voluntary attrition (IT services) 13.3%
Order book TCV $9.6 Bn
"""

TRANSCRIPT_Q2 = """Tata Consultancy Services Q2 FY27 Earnings Conference Call
October 9, 2026

Moderator: Ladies and gentlemen, welcome to the TCS Q2 FY27 earnings call.

K Krithivasan: Thank you. In Q2 FY27 our revenue grew 0.5% sequentially in constant currency. Demand for
AI-led transformation and cloud modernisation remains strong, and our deal pipeline is healthy. We expect
growth to improve in the second half as discretionary spending recovers in BFSI.

Samir Seksaria: Operating margin expanded to 24.1% despite wage hikes. We remain committed to our
aspirational band of 26-28% over the medium term. Currency volatility and pricing pressure in some
legacy deals are headwinds we are watching.

Moderator: We will now begin the question-and-answer session.

Analyst: How do you see the outlook for North America?

K Krithivasan: Clients remain cautious on discretionary spend given macro uncertainty and tariffs, but we
see deal wins of $9.6 billion TCV which gives us confidence for the coming quarters.
"""

TRANSCRIPT_Q1 = """Tata Consultancy Services Q1 FY27 Earnings Conference Call
July 10, 2026

K Krithivasan: Q1 FY27 was impacted by delays in decision making and macro uncertainty. AI adoption
continues to be a strong theme, and we launched new AI offerings. We are cautious about the near term.

Samir Seksaria: Operating margin was 23.8%. Wage hikes will weigh on margins next quarter.
"""

SCREENER_HTML = """
<html><body>
<section id="quarters">
<table><tr><th></th><th>Mar 2026</th><th>Jun 2026</th><th>Sep 2026</th></tr>
<tr><td>Raw PDF</td>
<td><a href="/company/source/quarter/3365/3/2026/">pdf</a></td>
<td><a href="/company/source/quarter/3365/6/2026/">pdf</a></td>
<td><a href="/company/source/quarter/3365/9/2026/">pdf</a></td></tr></table>
</section>
<div class="documents concalls flex-column"><h3>Concalls</h3><ul class="list-links">
<li><div class="ink-600">Oct 2026</div>
  <a class="concall-link" href="https://www.bseindia.com/x/q2.pdf">Transcript</a>
  <button>AI Summary</button>
  <a class="concall-link" href="https://www.tcs.com/q2-factsheet.pdf">PPT</a>
  <a class="concall-link" href="https://www.tcs.com/q2.mp3">REC</a></li>
<li><div class="ink-600">Jul 2026</div>
  <a class="concall-link" href="https://www.bseindia.com/x/q1.pdf">Transcript</a></li>
<li><div class="ink-600">Jul 2026</div>
  <a class="concall-link" href="https://www.tcs.com/old-2025.pdf">Transcript</a></li>
</ul></div>
</body></html>
"""

STATEMENT_Q1 = """TATA CONSULTANCY SERVICES LIMITED
Statement of Consolidated Audited Financial Results for the quarter ended June 30, 2026
(₹ crore)
Particulars Three month period ended Year ended
June 30, 2026 March 31, 2026 June 30, 2025 March 31, 2026
1 Revenue from operations 65,000 64,400 61,500 2,52,000
2 Other income 900 950 980 3,800
Total income 65,900 65,350 62,480 2,55,800
(a) Employee benefit expenses 36,500 36,000 34,700 1,42,000
(c) Finance costs 190 200 170 750
(d) Depreciation and amortisation expense 1,380 1,350 1,290 5,300
Total expenses 49,520 48,900 47,100 1,93,550
Profit before tax 16,380 16,450 15,380 62,250
Total tax expense 4,180 4,200 3,950 15,900
Profit for the period 12,200 12,250 11,430 46,350
Basic and diluted (₹) 33.72 33.86 31.59 128.10
"""

FACTSHEET_Q1 = """TCS Q1 FY27 Fact Sheet
Revenue $7,620 Mn
Constant currency revenue growth 2.1% YoY
Operating Margin 23.8%
Net Margin 18.8%
Workforce 600,120
LTM voluntary attrition (IT services) 13.6%
Order book TCV $8.9 Bn
"""
