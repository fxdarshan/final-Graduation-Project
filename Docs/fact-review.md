# Facts for Darshan to check

Decisions are needed before these facts can be used live. Prepared on 20 Dec 2026.

## 1. Groww fee facts (task D5)

There are 34 facts, grouped by page. Open each page once and compare. A program already confirmed that every figure sits beside its label on the live page, but it can't judge whether a sentence is *worded* fairly. That is what to look for.

When all are right, set `approved: true` in [data/fees.yaml](../data/fees.yaml), or tell Claude. Until then the app runs only in rehearsal mode.

### [Groww help: How much is the brokerage?](<https://groww.in/help/stocks,-f&o,-ipo-&-mtf/searchable/how-much-is-the-brokerage>)

| # | Fact |
|---|---|
| 1 | Groww's brokerage for stocks is ₹20 or 0.1% of the trade value per order, whichever is lower. If that comes to less than ₹5, the minimum is ₹5 or 2.5% of the trade value, whichever is lower. |

### [Groww: pricing for futures and options](<https://groww.in/pricing/futures-and-options>)

| # | Fact |
|---|---|
| 2 | Groww's brokerage for futures and options is ₹20 per executed order. |
| 3 | Groww lists a DP charge of ₹0 for futures and options. |
| 4 | For futures and options, Groww's delayed payment charge is 0.043% per day plus GST. It is simple interest, compounded monthly. |
| 5 | For futures and options, Groww's cash shortfall charge is 0.038% per day plus GST. |
| 6 | Groww's trading API costs ₹499 per month plus GST. |
| 7 | Groww charges ₹20 per executed transaction when a derivative is settled by physical delivery. |
| 8 | For equity futures, Groww lists an exchange transaction charge of 0.00173% on NSE and 0% on BSE, on both buying and selling. |
| 9 | For equity options, Groww lists an exchange transaction charge of 0.03503% of the premium on NSE and 0.0325% on BSE, on both buying and selling. |

### [Groww: pricing for stocks](<https://groww.in/pricing>)

| # | Fact |
|---|---|
| 10 | Groww's brokerage for MTF orders is 0.1% of the order value per order. |
| 11 | Groww charges ₹0 to open a trading and demat account. |
| 12 | Groww charges ₹0 for account maintenance (AMC). |
| 13 | If the system closes your open intraday position, Groww charges an auto square-off charge of ₹50 per position, plus GST. |
| 14 | For stocks, Groww's delayed payment charge is 0.05% per day, including GST. It is simple interest, compounded monthly. |
| 15 | If a stock you sold can't be delivered because it is not in your demat account, the auction penalty is the actual penalty charged by the exchange. |
| 16 | Groww's MTF interest charge is 14.95% per annum on the funded amount. |
| 17 | Groww charges ₹20 per ISIN for each pledge or unpledge order. |
| 18 | Groww's DDPI charge is ₹100 plus GST. |
| 19 | GST is 18% of Groww's fees and some other charges, not of your trade value or profit. It applies to brokerage, DP charges, exchange transaction charges, SEBI turnover charges, delayed payment charges and auto square-off charges, among others. |
| 20 | For stocks, the exchange transaction charge is 0.00307% on NSE, on both buying and selling. On BSE it is 0.00375% for most stock groups, and higher for some. |
| 21 | For stocks, Groww lists an NSE Investor Protection Fund Trust charge of 0.0001%, on both buying and selling. |

### [Groww: pricing for mutual funds](<https://groww.in/pricing/mutual-funds>)

| # | Fact |
|---|---|
| 22 | Groww charges ₹0 for investing in or redeeming from mutual funds. A fund's own costs, such as its expense ratio or exit load, are separate. |

### [Groww help: How much does Groww charge for stocks?](<https://groww.in/help/stocks,-f&o,-ipo-&-mtf/sx-demat-account/how-much-does-groww-charge-for-stocks-1>)

| # | Fact |
|---|---|
| 23 | When you sell shares from your demat account, a DP charge of ₹20 plus GST applies per sell order: ₹3.5 to the depository and ₹16.5 to Groww. For women the depository's part is ₹3.25, and for sales below ₹100 Groww waives its ₹16.5. |

### [Groww help: What are the different charges mentioned in the report?](<https://groww.in/help/stocks,-f&o,-ipo-&-mtf/discoverable/what-are-the-different-charges-mentioned-in-the-report>)

| # | Fact |
|---|---|
| 24 | Groww lists a DP charge of ₹0 for intraday trades. |

### [Groww help: Are DP charges per stock or per order?](<https://groww.in/help/stocks,-f&o,-ipo-&-mtf/searchable/are-dp-charges-per-stock-or-per-order>)

| # | Fact |
|---|---|
| 25 | DP charges apply per sell order, not per stock. Selling many units of one stock in one order is charged once, and selling the same stock in separate orders is charged once for each order. |

### [NSE: SEBI turnover fees, STT and other levies](<https://www.nseindia.in/static/invest/first-time-investor-sebi-turnover-fees-stt-other-levies>)

| # | Fact |
|---|---|
| 26 | For delivery trades, Securities Transaction Tax (STT) is 0.1% of the trade value, paid on both buying and selling. |
| 27 | For intraday trades, Securities Transaction Tax (STT) is 0.025% of the trade value, paid only on selling. |
| 28 | For futures, Securities Transaction Tax (STT) is 0.05% of the traded price, paid only on selling. This rate has applied since 1 April 2026. |
| 29 | For options, Securities Transaction Tax (STT) is 0.15% of the premium, paid only on selling. If an option is exercised, the buyer pays 0.15% of its intrinsic value. |
| 30 | For delivery trades, stamp duty is 0.015% of the trade value, paid only on buying. |
| 31 | For intraday trades, stamp duty is 0.003% of the trade value, paid only on buying. |
| 32 | For equity futures, stamp duty is 0.002% of the trade value, paid only on buying. |
| 33 | For equity options, stamp duty is 0.003% of the premium, paid only on buying. |
| 34 | The SEBI turnover charge is 0.0001% of the trade value (₹10 per crore), on both buying and selling. |

### Pages that disagree

| Charge | Used | Other figure | Why |
|---|---|---|---|
| NSE transaction charge, stocks | **0.00307%** | 0.00297% in Groww's help centre | [NSE's circular of 27 Feb 2026](https://nsearchives.nseindia.com/content/circulars/FA73061.pdf) raised it from ₹297 to ₹306.99 a crore from 1 March 2026. The help centre still shows the old rate |
| DP charge | **₹20 + GST** | ₹18.25 + GST in Groww's brokerage calculator | The pricing page and help centre agree on ₹20. The calculator is watched, never cited |

### Not covered on purpose

No official page in the corpus states these, so the product says "not covered": withdrawals, IPOs, US stocks, capital gains tax, NRI accounts, commodities and the cost of a contract note.

## 2. BoloSIP's blocked refresh (task D4)

The daily refresh has been blocked since 9 Dec 2026, because 23 "stable" facts changed at once. **All 23 are fund manager names.** No exit load, benchmark or risk level changed.

| Change | In how many of the 23 funds | Official evidence |
|---|---|---|
| Dhruv Muchhal removed | 22 | **Found.** [HDFC's addendum dated 19 Aug 2026](https://files.hdfcfund.com/s3fs-public/2026-08/SAI%20with%20updated%20Addendum%20dated%20August%2025,%202026.pdf), page 6: the overseas investments role ended on 31 Aug 2026 |
| Gopal Agrawal added | 19 | **Found.** The same addendum gives Agrawal that role from 1 Sep 2026 |
| Bhagyesh Kagalkar added | 14 | **Not found.** HDFC lists Kagalkar as a "Senior Equity Analyst and Fund Manager", but no notice naming these funds was found |

**Decision (1 Jan 2027): Darshan accepted all 23.** The pages were read again that day. The 23 changes were word for word the ones reviewed here, and no other stable fact had changed.

**Suggestion was: accept all 23.** Groww's scheme page is the source we cite for a fund's managers, the changes follow one pattern, and two of the three are confirmed by HDFC. The alternative is to accept only the confirmed two, but then our answer would differ from the page it links to.

## 3. KYC facts (task D5, extended)

There are 15 KYC facts from two official pages, read on 1 Jan 2027. As for the fees, a program confirmed that each fact's key phrases are on its page; please check that each sentence says what the page says.

When all are right, set `approved: true` in [data/kyc.yaml](../data/kyc.yaml), or tell Claude. Until then the app runs only in rehearsal mode.

### [AMFI: Know Your Customer (KYC)](<https://www.amfiindia.com/investor/knowYourCustomer>)

| # | Fact |
|---|---|
| K1 | KYC (Know Your Customer) establishes an investor's identity and address through documents such as a photo ID like a PAN card, a proof of address and an in-person verification. AMFI notes that KYC is mandatory under the Prevention of Money Laundering Act, 2002. |
| K2 | AMFI says KYC is mandatory for every mutual fund investment, whatever the amount, whether it is a lump sum, a SIP, an STP or a switch. |
| K3 | To complete KYC, the filled KYC form with proof of identity, proof of address and the account opening form can be submitted at any Point of Service or Investor Service Centre of any mutual fund. An in-person verification must also be completed and certified on the KYC form. |
| K4 | AMFI says the documents accepted as proof of identity and proof of address are listed on the KYC form itself. Copies must be attested, or self-attested copies can be submitted with the originals shown for verification. |
| K5 | Under uniform KYC, an investor completes KYC only once, and the details are shared with other intermediaries such as mutual funds, stock brokers and depository participants. Any change to the KYC details must still be updated with an intermediary where the investor holds an account. |
| K6 | Each mutual fund also asks individuals for additional KYC details: gross annual income, occupation, politically exposed person status and any tax residency outside India. Income is asked for as a slab, and no proof of income is needed. |
| K7 | Individuals update their KYC details by submitting a KYC Change Request form at any Point of Service or Investor Service Centre of any mutual fund. |
| K8 | After KYC, the Central KYC Registry gives the investor a 14-digit identification number, which is quoted when opening an account with any financial intermediary. |
| K9 | When a minor turns 18, they must complete KYC in their own name and submit a Minor Attaining Majority form to each mutual fund before they can transact further. |

### [SEBI: FAQs on KYC norms for the securities market (May 2024)](<https://www.sebi.gov.in/sebi_data/faqfiles/may-2024/1715694256793.pdf>)

| # | Fact |
|---|---|
| K10 | A KYC Registration Agency (KRA) is a SEBI-registered intermediary that keeps the KYC records of clients for the securities market. The intermediary does the first KYC and uploads it to the KRA. |
| K11 | SEBI says a KYC record is validated when the KRA has verified its PAN, name, address, mobile number and email with official databases, and the PAN-Aadhaar link has also been verified. A validated record can be used with another intermediary without doing KYC again. |
| K12 | SEBI says clients whose KYC details cannot be verified by the KRA are not allowed to transact further until the details are verified. Each KRA shows the KYC statuses and what they mean on its website, where clients can check their own status. |
| K13 | SEBI says clients who existed on 31 March 2024 and whose KYC details cannot be verified may still exit existing investments, such as by redemption, subject to checks by the intermediary. |
| K14 | SEBI says a client whose PAN-Aadhaar link is not verified may still transact with their existing intermediary if the PAN is valid, but their KYC record cannot be used with other intermediaries. After linking PAN and Aadhaar, the client should inform the intermediary or update it on the KRA portal. |
| K15 | SEBI says KYC complaints raised on its SCORES system are to be resolved within 21 days of receipt. |

### Left out on purpose

- **KYC registration agency pages**, such as NDML's list of KYC statuses. Brief v2 allows AMC, AMFI, SEBI and Groww pages only, and SEBI's FAQ covers the "on hold" case.
- **HDFC Mutual Fund's KYC FAQs.** HDFC's site refuses automated reading, so the daily check could never confirm them.
- **How long KYC takes, KYC fees, and the steps inside Groww's app.** No allowed page states them, so these questions get "not covered", naming the two pages searched.
