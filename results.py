"""
Quarterly results, coloured from numbers instead of words. Rules only.

BSE publishes listed companies' results as structured figures (free, no
key): revenue, net profit and exceptional items for any quarter, standalone
and consolidated. Where BSE has none (NBFCs, AMCs, brokers, insurers, some
banks) or has not posted them yet, the company's own XBRL filing on NSE is
used. A results filing is compared with the SAME quarter a year earlier,
consolidated if both quarters have it (a company that reported consolidated
figures a year ago is waited for), else standalone. For consolidated results the profit used is the profit
attributable to owners of the parent, read from the company's own XBRL on
NSE; when that is not available (BSE-only company, or the figure left
blank) the total profit is used and the row says so.

Every major line is read, not one number (owner's decision, 22 Dec 2026):
revenue, other income, profit before one-off (exceptional) items and tax,
the one-off items themselves, net profit and the owners' share of it. The
auditor's opinion (NSE's XBRL, or the limited review report in the PDF) and
what management says about the outlook (the results PDF, or a press
release / investor presentation / call transcript the company files with
them) are read too. They can stop a green, never make one.

  GREEN  net profit up 10% or more (or a loss turned into a profit), AND
         profit before one-offs and tax up 10% or more too, AND revenue not
         down; no qualified audit, no going-concern doubt, no warning about
         the outlook
  RED    net profit down more than 10%, turned into a loss, or a bigger
         loss, AND profit before one-offs and tax down too; or the auditor
         doubts the company can carry on (going concern) unless the figures
         are clearly better
  GREY   everything else: the lines point different ways; small changes;
         a smaller loss (still a loss); a move made mostly of one-off items
         or of other income; good figures with a qualified audit or an
         outlook warning; no year-ago figures; life insurers (accounting
         profit is not the measure); no figures anywhere

Results are recognised in a results filing, in a board-meeting outcome
that approves them (BSE), and in NSE's results filings for companies listed
only on NSE. One company's quarter is coloured once: a board outcome is left
grey when the company also filed its results separately.

The expanded row shows the numbers, e.g. "Revenue +11%, profit before
one-offs +18%, owners' profit +23% YoY (consolidated)".
"""

import re
import time
from datetime import datetime

API = "https://api.bseindia.com/BseIndiaAPI/api/"
DELAY = 0.6

EVENT = "Quarterly results"
REV = ["Net Sales/Revenue From Operations", "Net Sales", "Revenue From Operations",
       "Interest Earned/Net Income from sales/services"]
PAT_CON = ["Net Profit after Mino Inter & Share of P & L", "Net Profit"]
PAT_STD = ["Net Profit"]
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def is_result(row):
    return row.get("src") == "BSE" and row.get("cat") == "Result" and row.get("sub") == "Financial Results"


# results inside other filings (owner's decision, 22 Dec 2026)
_RES_WORDS = re.compile(r"financial results?|\bresults? (for|of) the (quarter|half|period|year|nine months)|"
                        r"(quarterly|half.yearly|annual) results", re.I)
_RES_DONE = re.compile(r"approv\w*|adopt\w*|taken on record|submitted|submission of|outcome|enclos\w*|attach\w*", re.I)
_RES_NOT = re.compile(r"to consider|will consider|is scheduled|scheduled (on|to)|intimation of (the )?(board )?meeting|"
                      r"newspaper|clipping|publication|advertis\w*|press release|presentation|conference call|"
                      r"earnings call|con\.? ?call|transcript|trading window|postpon\w*|adjourn\w*|reschedul\w*|"
                      r"investor meet|analyst|clarification|reasons? for (the )?delay", re.I)
BSE_OUTCOME_SUBS = {"Outcome of Board Meeting", "Outcome without intimation"}
NSE_RESULT_SUBS = {"Outcome of Board Meeting", "Integrated Filing- Financial", "Financial Result Updates",
                   "General Updates", "Updates"}


def kind(row):
    """'filing' (BSE results filing), 'outcome' (a BSE board-meeting outcome
    that approves results), 'nse' (an NSE results filing) or None."""
    if is_result(row):
        return "filing"
    sub = row.get("sub") or ""
    if not ((row.get("src") == "BSE" and sub in BSE_OUTCOME_SUBS)
            or (row.get("src") == "NSE" and sub in NSE_RESULT_SUBS)):
        return None
    t = (row.get("subj") or "") + " " + (row.get("hl") or "")
    if not _RES_WORDS.search(t) or _RES_NOT.search(t):
        return None
    if sub != "Integrated Filing- Financial" and not _RES_DONE.search(t):
        return None
    return "outcome" if row.get("src") == "BSE" else "nse"


def _num(s):
    s = (s or "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


# "quarter ended 31 March 2015", "31.03.2015" or "March 31, 2015"
_ENDED = re.compile(r"(quarter|period|year|months?)\s*(and[\w ]{0,30})?ended\s*(on\s*)?(\d{1,2})?(st|nd|rd|th)?[\s.,/-]*"
                    r"(jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*|0?[369]|12)[\s.,/-]*"
                    r"(?:\d{1,2}(?:st|nd|rd|th)?[\s.,/-]+)?(20\d\d)(?!\d)")


def quarter_end(row):
    """The quarter a results filing is about: named in its own text when it
    says so, else the last quarter that ended before the filing month."""
    d = datetime.strptime(row["ts"][:10], "%Y-%m-%d")
    t = ((row.get("subj") or "") + " " + (row.get("hl") or "")).lower()
    ends = []
    for m in _ENDED.finditer(t):
        mon = m.group(6)
        mo = int(mon) if mon.isdigit() else MONTHS[mon[:3]]
        if mo in (3, 6, 9, 12):
            ends.append((int(m.group(7)), mo))
    # several quarters named (a list, or a comparison): the latest one over
    past = [e for e in ends if e < (d.year, d.month)]
    if ends:
        return max(past) if past else ends[0]
    y, mo = d.year, d.month - 1
    while mo not in (3, 6, 9, 12):
        mo -= 1
        if mo == 0:
            y, mo = y - 1, 12
    return y, mo


# A letter about results that are late, not the results themselves
_LETTER = re.compile(r"^\W*(clarification|disclosure|intimation|submission|explanation|reply|response|reasons?)\b"
                     r"[^.]{0,60}\b(reasons?|non.?disclosure|delay\w*|non.?submission)\b", re.I)
_WITH_RESULTS = re.compile(r"\b(along ?with|together with|enclos\w*|attach\w*|approved)\b", re.I)
OLD_DAYS = 366


def not_news(row):
    """Why a results filing gets no colour whatever the figures say, or None
    (owner's decision, 22 Dec 2026)."""
    hl = row.get("hl") or ""
    if _LETTER.search(hl) and not _WITH_RESULTS.search(hl):
        return "a letter about late results, not the results themselves"
    y, mo = quarter_end(row)
    if (datetime.strptime(row["ts"][:10], "%Y-%m-%d") - datetime(y, mo, 28)).days > OLD_DAYS:
        return "results for a quarter more than a year old"
    return None


def qcode(y, mo):
    """BSE's quarter code: June 2026 is 130.00, one step per quarter."""
    months = (y - 2026) * 12 + (mo - 6)
    return "%.2f" % (130 + months / 3)


def _pick(d, keys):
    for k in keys:
        v = _num(d.get(k))
        if v is not None:
            return v
    return None


def _exceptional(d):
    """Exceptional items (before tax) for the quarter, or None if unknown."""
    v = _num(d.get("Exceptional Item"))
    if v is not None:
        return v
    pbt = _num(d.get("Profit (+)/ Loss (-) from Ordinary Activities before Tax"))
    pre = _num(d.get("Profit after Interest but before Exceptional Items"))
    if pbt is None or pre is None or (pbt == 0 and pre != 0):    # a blank PBT is not a loss
        return None
    return round(pbt - pre, 4)


def _figures(d, cons):
    if not d or not (d.get("Date End") or "").strip():
        return None
    rev = _pick(d, REV)
    pat = _pick(d, PAT_CON if cons else PAT_STD)
    if cons and pat == 0 and _num(d.get("Net Profit")):
        pat = _num(d.get("Net Profit"))
    if rev is None or pat is None:
        return None
    f = {"end": d.get("Date End"), "rev": rev, "pat": pat, "exc": _exceptional(d)}
    pbe = _num(d.get("Profit after Interest but before Exceptional Items"))
    oi = _num(d.get("Other Income"))
    if pbe is not None and not (pbe == 0 and pat):     # a blank line is not a zero profit
        f["pbe"] = pbe
    if oi is not None:
        f["oi"] = oi
    return f


# ---- owners' share of profit, from the company's own XBRL on NSE ---------
NSE_LIST = "https://www.nseindia.com/api/integrated-filing-results"
_MON = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def _qe(end):
    """'30-Jun-26' -> '30-JUN-2026' (NSE's quarter-end format)."""
    dd, mon, yy = end.split("-")
    return "%s-%s-20%s" % (dd, mon.upper(), yy)


def _owners_from_xbrl(text):
    m = re.search(r'<in-capmkt:ProfitOrLossAttributableToOwnersOfParent\b[^>]*contextRef="OneD"[^>]*>([^<]*)<', text)
    v = _num(m.group(1)) if m else None
    i = re.search(r"<in-capmkt:ISIN\b[^>]*>([^<]*)<", text)
    return (v / 1e6 if v else None), (i.group(1).strip() if i else None)


def audit_opinion(text):
    """'qualified' when the company's XBRL carries a statement on the impact
    of audit qualifications, 'unmodified' when it declares an unmodified
    opinion, else None."""
    m = re.search(r"<in-capmkt:DeclarationOfUnmodifiedOpinionOrStatementOnImpactOfAuditQualification\b[^>]*>([^<]*)<", text)
    if not m:
        return None
    v = m.group(1).lower()
    return "qualified" if "qualification" in v or "impact" in v else "unmodified" if "unmodified" in v else None


def owners(bse_sess, nse_sess, sc, cur_end, ly_end, sym=None, isin=None):
    """(current, year_ago, auditor's opinion this quarter): profit attributable
    to owners of the parent, in Rs million, or (None, None) when NSE does not
    have both."""
    if not sym:          # not known from the company directory: ask BSE
        time.sleep(DELAY)
        meta = bse_sess.get(API + "ComHeadernew/w", params={"quotetype": "EQ", "scripcode": sc, "seriesid": ""},
                            timeout=(10, 30)).json()
        sym, isin = (meta.get("SecurityId") or "").strip(), (meta.get("ISIN") or "").strip()
    if not sym:
        return None, None
    time.sleep(DELAY)
    lst = nse_sess.get(NSE_LIST, params={"symbol": sym, "type": "Integrated Filing- Financials"},
                       timeout=(10, 30)).json().get("data", [])
    out, audit = [], None
    for end in (cur_end, ly_end):
        cands = [x for x in lst if (x.get("qe_Date") or "").upper() == _qe(end) and x.get("consolidated") == "Consolidated"]
        cands.sort(key=lambda x: (x.get("type_Sub") or "Original") != "Original")
        if not cands or not cands[0].get("xbrl"):
            return None, None
        time.sleep(DELAY)
        text = nse_sess.get(cands[0]["xbrl"], timeout=(10, 30)).text
        v, xi = _owners_from_xbrl(text)
        if v is None or (isin and xi and xi != isin):
            return None, None
        if not out:
            audit = audit_opinion(text)
        out.append(v)
    return out[0], out[1], audit


def _std(sess, sc, q):
    time.sleep(DELAY)
    j = sess.get(API + "Corp_detailedResult_Transpose_ng/w", params={"Scrip_cd": sc, "Qtr": q},
                 timeout=(10, 30)).json()
    return {x["fld_desc"]: x["Value"] for x in j.get("table1", [])}


def _con(sess, sc, q):
    time.sleep(DELAY)
    r = sess.get(API + "Corp_BSEDnBResults_SEBI_Consolidated_Res_ng/w",
                 params={"type1": "c", "strtype": q, "strscripcd": sc, "strscripname": "x",
                         "strresultType": "", "action": "show"}, timeout=(10, 30))
    try:
        j = r.json()
    except ValueError:
        return {}
    return {x["Description"]: x["Amount"] for x in j} if isinstance(j, list) else {}


def fetch(sess, sc, q):
    """(basis, current, year_ago) from BSE, or (None, None, None)."""
    qly = "%.2f" % (float(q) - 4)
    c = _figures(_con(sess, sc, q), True)
    if c:
        cl = _figures(_con(sess, sc, qly), True)
        if cl:
            return "consolidated", c, cl
    s = _figures(_std(sess, sc, q), False)
    if not s:
        return None, None, None
    return "standalone", s, _figures(_std(sess, sc, qly), False)


# ---- figures from the company's own XBRL on NSE --------------------------
# BSE has no structured figures for NBFCs, AMCs, brokers, insurers and some
# banks, and for other companies its figures can arrive a day late, the
# standalone ones first. NSE's integrated filing carries the company's own
# XBRL, both bases, from the moment it files. Each format names its lines
# differently: (format, revenue, profit for the period, owners' share,
# exceptional items before tax). The first format whose profit line is
# present is used.
XBRL_FORMATS = (
    ("company", ("RevenueFromOperations",), ("ProfitLossForPeriod",),
     ("ProfitOrLossAttributableToOwnersOfParent",), ("ExceptionalItemsBeforeTax",)),
    ("bank", ("InterestEarned",), ("ProfitLossForThePeriod", "ProfitLossFromOrdinaryActivitiesAfterTax"),
     ("ProfitLossAfterTaxesMinorityInterestAndShareOfProfitLossOfAssociates",), ("ExceptionalItems",)),
    ("general insurer", ("NetPremiumWritten", "PremiumEarned"), ("ProfitLossAfterTax",), (), ()),
    ("life insurer", ("NetPremiumIncome",), ("ProfitLossAfterTaxAndExtraordinaryItems",), (), ()),
)
_LAST_DAY = {3: 31, 6: 30, 9: 30, 12: 31}


def quarter_of(q):
    """BSE quarter code -> (year, month): 130.00 is June 2026."""
    months = int(round((float(q) - 130) * 3))
    t = 2026 * 12 + 5 + months
    return t // 12, t % 12 + 1


def _ctx(text, y, mo):
    """The XBRL context covering exactly this quarter, with no breakdown."""
    smo = mo - 2
    start, end = "%d-%02d-01" % (y, smo), "%d-%02d-%02d" % (y, mo, _LAST_DAY[mo])
    for cid, body in re.findall(r'<xbrli:context id="([^"]+)">(.*?)</xbrli:context>', text, re.S):
        if ("<xbrli:startDate>%s<" % start) in body and ("<xbrli:endDate>%s<" % end) in body \
                and "explicitMember" not in body and "typedMember" not in body:
            return cid
    return None


def _tag(text, ctx, names):
    for n in names:
        m = re.search(r'<in-capmkt:%s\b[^>]*contextRef="%s"[^>]*>([^<]*)<' % (n, re.escape(ctx)), text)
        v = _num(m.group(1)) if m else None
        if v is not None:
            return v / 1e6                           # rupees -> Rs million, as BSE
    return None


def xbrl_figures(text, y, mo, cons):
    """{end, rev, pat, exc, fmt[, owners]} for the quarter, or None."""
    ctx = _ctx(text, y, mo)
    if not ctx:
        return None
    for fmt, rev, pat, own, exc in XBRL_FORMATS:
        p = _tag(text, ctx, pat)
        if p is None:
            continue
        r = _tag(text, ctx, rev)
        if r is None:
            return None
        f = {"end": "%02d-%s-%02d" % (_LAST_DAY[mo], _MON[mo - 1].title(), y % 100),
             "rev": r, "pat": p, "exc": _tag(text, ctx, exc) if exc else None, "fmt": fmt}
        o = _tag(text, ctx, own) if (cons and own) else None
        if o:
            f["owners"] = o
        pbe = _tag(text, ctx, ("ProfitBeforeExceptionalItemsAndTax",
                               "ProfitLossFromOrdinaryActivitiesBeforeExceptionalItemsAndTax"))
        if pbe is not None:
            f["pbe"] = pbe
        oi = _tag(text, ctx, ("OtherIncome",))
        if oi is not None:
            f["oi"] = oi
        a = audit_opinion(text)
        if a:
            f["audit"] = a
        return f
    return None


class NseXbrl:
    """The company's integrated-filing XBRL on NSE, fetched only when needed."""

    def __init__(self, bse_sess, nse_sess, sc, sym=None, isin=None):
        self.bse, self.nse, self.sc, self._lst, self.isin = bse_sess, nse_sess, sc, None, isin
        self.sym = sym

    def _list(self):
        if self._lst is None and self.sym:          # listed only on NSE: no BSE lookup
            self._lst = []
            time.sleep(DELAY)
            self._lst = self.nse.get(NSE_LIST, params={"symbol": self.sym, "type": "Integrated Filing- Financials"},
                                     timeout=(10, 30)).json().get("data", [])
        if self._lst is None:
            self._lst = []
            time.sleep(DELAY)
            meta = self.bse.get(API + "ComHeadernew/w", params={"quotetype": "EQ", "scripcode": self.sc,
                                                                "seriesid": ""}, timeout=(10, 30)).json()
            sym, self.isin = (meta.get("SecurityId") or "").strip(), (meta.get("ISIN") or "").strip()
            if sym:
                time.sleep(DELAY)
                self._lst = self.nse.get(NSE_LIST, params={"symbol": sym, "type": "Integrated Filing- Financials"},
                                         timeout=(10, 30)).json().get("data", [])
        return self._lst

    def on_nse(self):
        """False once the company is known to have no NSE filings at all."""
        return self._lst is None or bool(self._lst)

    def quarter(self, basis, y, mo):
        qe = "%02d-%s-%d" % (_LAST_DAY[mo], _MON[mo - 1], y)
        cands = [x for x in self._list() if (x.get("qe_Date") or "").upper() == qe
                 and x.get("consolidated") == basis and x.get("xbrl")]
        # a revision corrects the original (seen: an original filed with the
        # half-year's dates): newest file first, then the older ones
        cands.sort(key=lambda x: [int(n) for n in re.findall(r"_(\d{6,8})_", x["xbrl"])] or [0], reverse=True)
        for c in cands[:3]:
            time.sleep(DELAY)
            text = self.nse.get(c["xbrl"], timeout=(10, 30)).text
            i = re.search(r"<in-capmkt:ISIN\b[^>]*>([^<]*)<", text)
            # same issuer (the first 7 characters): a split or a debt ISIN in an
            # older file is still the same company
            if self.isin and i and i.group(1).strip()[:7] != self.isin[:7]:
                continue                             # another company's file
            f = xbrl_figures(text, y, mo, basis == "Consolidated")
            if f:
                return f
        return None

    def pair(self, basis, q):
        y, mo = quarter_of(q)
        c = self.quarter(basis, y, mo)
        return (c, self.quarter(basis, y - 1, mo)) if c else (None, None)


def lookup(sess, nse_sess, sc, q, wait, x=None, sym=None, isin=None):
    """(basis, current, year_ago, source, still_waiting).
    Consolidated from BSE, else consolidated from NSE's XBRL; a company that
    reported consolidated figures a year ago is waited for (while `wait`)
    rather than judged on standalone figures; then standalone from BSE,
    else from NSE's XBRL. `x` may be passed in to see afterwards whether the
    company is on NSE at all (x.on_nse())."""
    qly = "%.2f" % (float(q) - 4)
    c = _figures(_con(sess, sc, q), True)
    cl = _figures(_con(sess, sc, qly), True)
    if c and cl:
        if nse_sess is not None:
            try:            # owners' share of profit, from NSE; total profit if not there
                o = owners(sess, nse_sess, sc, c["end"], cl["end"], sym, isin)
                c["owners"], cl["owners"] = o[0], o[1]
                if len(o) > 2 and o[2]:
                    c["audit"] = o[2]
            except Exception:
                pass
        return "consolidated", c, cl, "bse", False
    if x is None:              # (x=False: the company is known not to be on NSE)
        x = NseXbrl(sess, nse_sess, sc) if nse_sess is not None else None
    xl = None
    if x:
        xc, xl = x.pair("Consolidated", q)
        if xc and xl:
            return "consolidated", xc, xl, "nse", False
    if (cl or xl) and wait:
        return None, None, None, None, True
    s = _figures(_std(sess, sc, q), False)
    sl = _figures(_std(sess, sc, qly), False) if s else None
    if s and sl:
        return "standalone", s, sl, "bse", False
    if x:
        xs, xsl = x.pair("Standalone", q)
        if xs and xsl:
            return "standalone", xs, xsl, "nse", False
    if s:
        return "standalone", s, None, "bse", False
    return None, None, None, None, False


def lookup_nse(nse_sess, sym, isin, q, wait):
    """lookup() for a company listed only on NSE: its own XBRL, consolidated
    if both quarters have it (waited for while `wait` if last year had it),
    else standalone."""
    x = NseXbrl(None, nse_sess, None, sym=sym, isin=isin)
    xc, xl = x.pair("Consolidated", q)
    if xc and xl:
        return "consolidated", xc, xl, "nse", False
    if xl and wait:
        return None, None, None, None, True
    xs, xsl = x.pair("Standalone", q)
    if xs and xsl:
        return "standalone", xs, xsl, "nse", False
    if xs:
        return "standalone", xs, None, "nse", False
    return None, None, None, None, False


def _pct(a, b):
    return None if b in (None, 0) or a is None else (a - b) / abs(b) * 100


def _fmt(x):
    return "n/a" if x is None else "%+.0f%%" % x


def _label(basis, cur):
    if basis != "consolidated":
        return "Net profit", "standalone"
    if cur.get("owners") is not None:
        return "Owners' profit", "consolidated"
    return "Total profit", "consolidated; owners' share not available"


def _p(f):
    return f["owners"] if f.get("owners") is not None else f["pat"]


def _move(c, l):
    """+1 up 10% or more (or a loss turned into a profit), -1 down more than
    10%, turned into a loss or a bigger loss, 0 in between; None if unknown."""
    if c is None or l is None:
        return None
    if l > 0 and c <= 0:
        return -1
    if l <= 0 < c:
        return 1
    if l < 0 and c < 0:
        return -1 if c < l * 1.01 else 0
    p = _pct(c, l)
    if p is None:
        return 0
    return 1 if p >= 10 else -1 if p < -10 else 0


def _chg(c, l):
    """A profit line's change in words."""
    if c is None or l is None:
        return "n/a"
    if (c > 0) != (l > 0) and (c != 0 or l != 0):
        return "turned to a profit" if c > 0 else "turned to a loss"
    if c < 0 and l < 0:
        return "bigger loss" if c < l else "smaller loss"
    return _fmt(_pct(c, l))


def summary(basis, cur, ly):
    name, how = _label(basis, cur)
    parts = ["revenue %s" % _fmt(_pct(cur["rev"], ly["rev"]))]
    if cur.get("pbe") is not None and ly.get("pbe") is not None:
        parts.append("profit before one-offs %s" % _chg(cur["pbe"], ly["pbe"]))
    parts.append("%s %s" % (name.lower() if name != "Owners' profit" else "owners' profit", _chg(_p(cur), _p(ly))))
    s = ", ".join(parts) + " YoY (%s)" % how
    return s[0].upper() + s[1:]


def _year_ago(cur, ly):
    """The comparison quarter must end exactly one year before the current one."""
    try:
        c = datetime.strptime(cur["end"], "%d-%b-%y")
        l = datetime.strptime(ly["end"], "%d-%b-%y")
    except (ValueError, TypeError, KeyError):
        return False
    return (c.year - l.year, c.month, c.day) == (1, l.month, l.day)


def _grey(text, reason):
    return {"dir": "neutral", "text": text, "reason": reason}


def _figures_verdict(basis, cur, ly):
    """The colour the figures alone give: {'dir', 'text', 'reason'}."""
    if not cur:
        return _grey(None, "no structured figures for this filing (yet), or a company type not wired in")
    if cur.get("fmt") == "life insurer":
        return _grey(None, "life insurer: accounting profit does not show how the business is doing "
                           "(value of new business does), so it is not coloured")
    if not ly or not _year_ago(cur, ly):
        return _grey(None, "no figures for the same quarter last year")
    if cur.get("owners") is None or ly.get("owners") is None:     # like for like
        cur, ly = dict(cur, owners=None), dict(ly, owners=None)
    s = summary(basis, cur, ly)
    pc, pl = _p(cur), _p(ly)
    rp = _pct(cur["rev"], ly["rev"])
    net = _move(pc, pl)
    core = _move(cur.get("pbe"), ly.get("pbe"))       # None when not given
    if net == 1 and core in (1, None) and (rp is None or rp >= 0 or pl <= 0):
        d = "positive"
    elif net == -1 and core in (-1, None):
        d = "negative"
    elif net == 0 and pl < 0 and pc < 0:
        return _grey(s, "%s - still a loss" % s)
    elif net in (1, -1) and core == -net:
        return _grey(s, "%s - the profit lines point different ways" % s)
    elif net in (1, -1) and core == 0:
        return _grey(s, "%s - profit before one-offs and tax barely moved" % s)
    elif net == 1 and rp is not None and rp < 0:
        return _grey(s, "%s - profit up but revenue down" % s)
    else:
        return _grey(s, "%s - small or mixed change" % s)
    # a move made mostly of one-off items or of other income is not the
    # business doing better or worse
    dp = pc - pl
    ec, el = cur.get("exc"), ly.get("exc")
    if ec is not None and el is not None:
        de = ec - el
        if dp and de and (de > 0) == (dp > 0) and abs(de) > 0.5 * abs(dp):
            return _grey(s, "%s - driven by exceptional item (%+.1f vs %+.1f Rs m before tax)" % (s, ec, el))
    oc, ol = cur.get("oi"), ly.get("oi")
    if oc is not None and ol is not None and cur.get("pbe") is not None and ly.get("pbe") is not None:
        do, db = oc - ol, cur["pbe"] - ly["pbe"]
        if db and do and (do > 0) == (db > 0) and abs(do) > 0.5 * abs(db):
            return _grey(s, "%s - driven by other income (%s vs %s Rs m)" % (s, _money(oc), _money(ol)))
    return {"dir": d, "text": s}


def judge(basis, cur, ly, flags=None):
    """{'dir': positive/negative/neutral, 'text': numbers, 'reason': why grey}.
    The figures decide first; then what the filing's words add (`flags`):
    {"audit": "qualified"}, {"going_concern": phrase}, {"outlook": phrase}.
    Any of them stops a green; a going-concern doubt with figures that are
    not clearly better is red."""
    flags = dict(flags or {})
    if cur and cur.get("audit") == "qualified":
        flags.setdefault("audit", "qualified")
    j = _figures_verdict(basis, cur, ly)
    s = j.get("text")
    if j["dir"] == "positive":
        if flags.get("audit") and flags["audit"] != "unmodified":
            return _grey(s, "%s - but the auditor qualified the results" % s)
        if flags.get("going_concern"):
            return _grey(s, '%s - but the auditor doubts the company can carry on ("%s")' % (s, flags["going_concern"]))
        if flags.get("outlook"):
            return _grey(s, '%s - but management warns about the outlook ("%s")' % (s, flags["outlook"]))
    elif flags.get("going_concern") and s:
        return {"dir": "negative",
                "text": '%s; the auditor doubts the company can carry on ("%s")' % (s, flags["going_concern"])}
    return j


def review(basis, cur, ly):
    """The numbers behind a decision, for the daily review file:
    (profit used, profit change, revenue change, exceptional items)."""
    if not cur or not ly:
        return None
    if cur.get("owners") is None or ly.get("owners") is None:
        cur, ly = dict(cur, owners=None), dict(ly, owners=None)
    name, how = _label(basis, cur)
    pc, pl = _p(cur), _p(ly)
    pchg = _chg(pc, pl) + " (%s vs %s Rs m)" % (_money(pc), _money(pl))
    if cur.get("pbe") is not None and ly.get("pbe") is not None:
        pchg += "; before one-offs %s" % _chg(cur["pbe"], ly["pbe"])
    ec, el = cur.get("exc"), ly.get("exc")
    exc = "not given" if ec is None or el is None else "%s vs %s Rs m" % (_money(ec), _money(el))
    return "%s (%s)" % (name, how), pchg, _fmt(_pct(cur["rev"], ly["rev"])), exc


def _money(x):
    return "{:,.1f}".format(x)
