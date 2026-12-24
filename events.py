"""
Event recognition for The Filing Wire. Rules only, zero AI calls.

The exchange category only hints at what a filing is about. The colour now
comes from what the filing itself says:

  1. EVENT   - a fixed catalogue of events (EVENTS below). Each event has
               phrases that must appear in the filing's own text.
  2. EVIDENCE- a row turns green or red only when a specific phrase backs it.
               Reversal phrases ("no penalty", "set aside", "in favour of
               the company", "dismissed", ...) cancel an adverse match.
               The rule id and the exact phrase are stored on the row.
  3. CONFLICT- if the text points one way and the category the other, or
               the filing carries both good and bad signals, the row is grey
               with the reason "conflicting signals".

Text searched, in order:
  * BSE: the subject line and the headline; NSE: the attachment text.
    Category boilerplate the exchange adds to these fields is removed first,
    so a category name can never be the evidence.
  * Notable/Critical rows only: the first pages of the PDF, used only when
    the text above names no event.

"Better unsure than wrong": anything not covered here stays grey.
"""

import re

# ------------------------------------------------------------------ helpers
_WS = re.compile(r"\s+")
_CID = re.compile(r"\(cid:\d+\)")


def norm(s):
    if not s:
        return ""
    s = _CID.sub("", s)
    s = (s.replace("’", "'").replace("‘", "'").replace("“", '"')
          .replace("”", '"').replace("–", "-").replace("—", "-")
          .replace("\xa0", " "))
    return _WS.sub(" ", s).strip().lower()


# BSE puts the category itself into the subject line:
#   "Announcement under Regulation 30 (LODR)-Award_of_Order_Receipt_of_Order"
_BSE_CAT_SUBJ = re.compile(
    r"^(announcement under regulation 30 \(lodr\)\s*-|"
    r"shareholder meeting / postal ballot-|corporate action-|"
    r"corporate insolvency resolution process \(cirp\)-|"
    r"disclosures? (of reasons for encumbrance|under reg)|"
    r"board meeting (intimation|outcome) for\b)", re.I)


# Form text the exchanges' disclosure templates print in every filing of a type.
# It names events in the abstract ("appointment, resignation, removal, death"),
# so it is removed before matching.
_TEMPLATE = re.compile(
    r"(reason for change viz\.?,?|((securities and exchange board of india|sebi) ?\(? ?(listing obligations?( and| &) disclosure requirements?|lodr|prohibition of insider trading)\)? ?(regulations?)?,? ?(20\d\d)?)|receipt of direction or .{0,25}order|including any ad-?interim or interim orders?|appointment, re-?appointment, resignation, removal, death or otherwise|"
    r"date of receipt of direction or order,? including any ad-?interim or interim orders?,? or any other communication( from the authority)?|"
    r"nature and details of the action\(s\) taken,? initiated or order\(s\) passed|"
    r"action\(s\) (taken|initiated),? or orders? passed by any regulatory[^.;]{0,80}|"
    r"details of (the )?violation\(s\) ?/ ?contravention\(s\) committed or alleged to be committed|"
    r"impact on (the )?financial,? operations? (and|or) other activities[^.;]{0,80}|"
    r"substantial acquisition of shares (and|&) takeovers?|"
    r"default by a listed entity[^.]{0,200}|"
    r"neither the company nor any of its promoters or directors is a wilful defaulter or a fraudulent borrower|"
    r"(entity|authority) awarding the order\(s\)|significant terms and conditions of order\(s\)|"
    r"whether order\(s\) ?/ ?contract\(s\) have been awarded|awarded by domestic ?/ ?international entity|"
    r"nature of order\(s\) ?/ ?contract\(s\))")


def clean(t):
    return _TEMPLATE.sub(" ", t)


def filing_text(row):
    """The filing's own words, with the exchange's category boilerplate removed."""
    sub = (row.get("sub") or "").strip()
    if row.get("src") == "NSE":
        t = row.get("hl") or ""
        if sub:
            t = re.sub(r"(has )?informed the exchange (about|regarding)\s*" + re.escape(sub),
                       " ", t, flags=re.I)
            t = t.replace(sub, " ")
        return norm(t)
    subj = row.get("subj") or ""
    if _BSE_CAT_SUBJ.match(subj.strip()) and not re.search(r"board meeting", subj, re.I):
        subj = ""
    hl = row.get("hl") or ""
    if sub:
        if subj.strip().lower().startswith(sub.lower()[:40]):
            subj = ""
        if hl.strip().lower().startswith(sub.lower()[:40]):
            hl = hl.strip()[len(sub):]
    return norm(subj + " || " + hl)


# ------------------------------------------------------------- the catalogue
# dir: +1 favourable, -1 adverse, 0 recognised but not good or bad on its face.
# where: "text" = subject/headline only; "any" = also the PDF.
# block: phrases that cancel this match when they sit near it (reversals).
# dominant: a 0-direction event that wins over any directional match
#           (e.g. an ESG rating "upgrade" is not a credit-rating upgrade).
# Each event can be overridden to a direction by the user (JUDGEMENT below).

AUTH = (r"(gst|cgst|sgst|igst|goods and services tax|customs|excise|service tax|income.?tax|"
        r"tax (department|authorit\w*)|commissioner|assessment unit|assessing officer|dgsto|lgsto|"
        r"deputy commissioner|registrar of companies|\broc\b|trai|telecom regulatory authority|fssai|food safety|"
        r"pollution control board|regional director|ministry of corporate affairs|state tax|"
        r"commercial taxes|adjudicat\w+|dggi|directorate general)")

REVERSAL = (r"(no penalty|(dropp\w*|withdr\w*|cancell?\w*) (the )?(total |entire |whole )?(tax )?demand|penalty (was |has been |is )?(deleted|dropped|waived|set aside|quashed)|"
            r"set aside|quash\w*|in favou?r of the (company|bank|appellant)|favou?rable|"
            r"nullif\w*|annul\w*|(demand|penalty|order)s? (stands? |has been |was |is )?(dropped|deleted|withdrawn|cancelled|revoked)|"
            r"\ballow(ed|ing) the appeals?|appeals? (is |are |has been |have been |was )?\ballowed|"
            r"refund|reduced from|no (such )?demand)")

EVENTS = [
    # ---------------------------------------------------- dominant neutrals
    dict(id="ESG", event="ESG rating", dir=0, dominant=True, where="any",
         rx=r"\besg rating|esg rating|environment(al)?,? social (and|&) governance"),
    dict(id="DEBT-SUSP", event="Debt security suspended on maturity", dir=0, dominant=True, where="text",
         rx=r"(debentures?|ncds?|ccds?|bonds?|commercial papers?).{0,200}suspended.{0,80}on account of (maturity|conversion|redemption)"),
    dict(id="ORDER-UPDATE", event="Update on an order already disclosed", dir=0, dominant=True, where="any",
         rx=r"\bupdate (of|on) (the )?(award|orders?|contracts?|work orders?|loa|letter of award)\b|(update|status) on (the )?order execution|order execution (update|status)|"
            r"amendment\s?(of|in|to)\s?(the |an |existing )?\s?(work\s?order|purchase\s?order|order|contract)|"
            r"(further to|with reference to|in continuation (of|to)) (our|the) (earlier|previous) (intimation|disclosure|letter|communication).{0,300}"
            r"\b(loa|letter of (acceptance|award|intent))\b.{0,300}(contract agreement|entered into|signed|executed)|"
            r"commence\w* (of )?(the )?(delivery|supply|supplies|execution|dispatch\w*) (of|against|under) (the )?(order|contract|purchase order|work order)|"
            r"revised (intimation|disclosure)|\(revised\)|extension of (the )?(letter of (award|acceptance|intent)|\bloa\b|contract|work order|order)|revision (in|of|to) (the |our )?(earlier |previous )?(intimation|disclosure|letter)|inadvertent(ly)? (error|typographical)|"
            r"in continuation (of|to) our (earlier |previous )?(intimation|disclosure|letter)[^|]{0,600}(has |have )?(executed|signed|entered into)[^|]{0,60}(agreement|\bppa\b|contract)"),
    dict(id="BID-L1", event="Lowest/highest bidder, not yet awarded", dir=0, dominant=True, where="any",
         rx=r"(declared|emerge\w*|stood|been) (as )?(the )?(l-?1|lowest bidder|h-?1|highest bidder)",
         block=r"(letters? of (award|acceptance|intent)|\blo[ai]\b|work orders? (has been |was )?(received|issued)|purchase orders? (has been |was )?received|contract win|has (now )?received)",
         window=600),
    dict(id="EMPANEL", event="Empanelled as a vendor, no order yet", dir=0, dominant=True, where="any",
         rx=r"\bempanel\w*"),
    dict(id="FRAMEWORK", event="Framework agreement / potential business, no firm order", dir=0, dominant=True, where="text",
         rx=r"(framework agreement|potential (export )?suppl\w*|indicative (programme|program|value|ceiling)|memorandum of understanding|\bmou\b)"),
    dict(id="ARBITRATION", event="Arbitration or court outcome, not an order", dir=0, dominant=True, where="any",
         rx=r"\barbitra(l|tion|tor|tors)\b"),
    dict(id="ORDER-RELATED", event="Order won by a holding, promoter or merging company, not the company or a subsidiary", dir=0, where="text",
         rx=r"(holding|amalgamating|promoter) ?/? ?(amalgamating )?compan(y|ies)"),
    dict(id="SAMPLE-ORDER", event="Sample order only", dir=0, where="any",
         rx=r"sample orders?"),
    dict(id="ORDER-PLACED", event="Company is placing an order with a supplier (it is the buyer)", dir=0, dominant=True, where="any",
         rx=r"(placement of (the |a )?(purchase |work )?orders?,? on|has placed (the )?(following |an? )?(purchase |work )?orders?|approv\w* (for )?(the )?placement of|"
            r"coal linkages?|successful resolution applicant|(letter of intent|loi) for acquiring|for acquiring|"
            r"supply of [^.]{0,80} to the company|"
            r"(letter of intent|loi|agreement|order|contract)s? (with|on|to) [^.]{0,80}\bfor (the )?(acquisition|purchase|procurement|buying) of|"
            r"(to|will) (acquire|purchase|procure|buy) [^.]{0,40}(aircraft|machines|equipment|vessels?|ships?|rakes|wagons|locomotives))"),
    dict(id="ORDER-CANCEL", event="Order or letter of award cancelled", dir=0, dominant=True, where="any",
         rx=r"((cancell?ation|withdrawal|termination|revocation|annulment|foreclosure|short.?closure) of (the |a )?(letter of (award|acceptance|intent)|loa|loi|order|contract|work order|purchase order)|"
            r"(letter of (award|acceptance|intent)|\bloa\b|order|contract) .{0,120}(has been|was|stands) (cancell?ed|terminated|withdrawn))"),
    dict(id="ORDER-ASSOC", event="Order won by an associate company, not the company or a subsidiary", dir=0, where="any",
         rx=r"\b(our |its |the company'?s? |an )?associate (company|companies|entity|concern)\b"),
    # headline only (owner's decision, 5 Dec 2026): the order phrase may be
    # found in the PDF, so these must keep the filing grey on their own
    dict(id="ORDER-GIVEN", event="Award given by the company, or between its own subsidiaries", dir=0, dominant=True, where="text",
         rx=r"(letters? of (award|acceptance|intent)|\bloa\b|\bloi\b) (has been |was )?(issued |given |granted )?to (m/?s\.? )?(?!(the )?(company|us|our|its|consortium|joint venture|jv)\b|\W)|"
            r"both (the )?subsidiaries|intra.?group"),
    # the PDF says the company (or its subsidiary) handed out the award:
    # "has awarded work orders to Avudari", "has issued LOA to ReNew"
    dict(id="ORDER-GIVEN-PDF", event="Award given by the company to someone else", dir=0, where="any",
         # the company itself (or its subsidiary) is the one giving it; the
         # company's name is taken out of the text, so "XYZ has issued ... to
         # <company>" cannot be told apart and is not matched
         rx=r"\b(the company|we|our (wholly.owned |step.down )?subsidiar(y|ies)|its (wholly.owned |step.down )?subsidiar(y|ies))\W{0,3}\s*"
            r"(has|have|had) (awarded|issued|placed|granted)\b[^.|]{0,100}"
            r"\b(orders?|contracts?|loa|loi|letters? of (award|acceptance|intent)|work)\b[^.|]{0,80}\b(to|on) (m/?s\.? )?"
            r"(?!(the |our |its )?(company|us|consortium|joint venture|jv)\b)[a-z]"),
    dict(id="LAND", event="Land allotment or lease, not an order", dir=0, dominant=True, where="text",
         rx=r"allot\w* of (the )?land|land (allot\w*|lease|parcel)|acres? of land|(lease|leasing) of (the )?land|annual lease"),
    # owner's decision, 22 Dec 2026: a status update on a dispute is routine
    # (City Union Bank, "updation of status of tax dispute")
    dict(id="STATUS-UPDATE", event="Status update on a pending matter", dir=0, dominant=True, where="text",
         rx=r"updat\w* (of|on|in) (the )?status|status update|"
            r"status (of|on) (the )?(pending )?([\w-]+ ){0,2}(disputes?|litigations?|cases?|matters?|appeals?|proceedings?|petitions?)|"
            r"update (on|of|regarding) (the )?(pending|ongoing) ([\w-]+ ){0,2}(disputes?|litigations?|cases?|matters?|appeals?|proceedings?|petitions?)"),
    # owner's decision, 22 Dec 2026 (7 Dec review): fines by a stock exchange or
    # its clearing corporation are small and routine - grey. Tax, GST and ROC
    # penalties stay red.
    dict(id="EXCH-FINE", event="Fine by a stock exchange or clearing corporation", dir=0, dominant=True, where="any",
         rx=r"(fines?|penalt\w*|financial disincentives?)[^.|]{0,80}\b(levied|imposed|charged)\b[^.|]{0,20}\bby (the )?"
            r"(nse|bse|mse|msei|nse clearing|indian clearing|clearing corporation|national stock exchange|bse limited|stock exchanges?|exchanges?|depositor\w*|nsdl|cdsl)\b|"
            r"\b(nse|bse|mse|msei|nse clearing( limited| ltd)?|nscc?l|indian clearing corporation( limited| ltd)?|icc?l|clearing corporation|national stock exchange of india( limited| ltd)?|bse limited|stock exchanges?|nsdl|cdsl)"
            r" (has |have )?(levied|imposed|charged)\b[^.|]{0,80}(fines?|penalt\w*|disincentive)|"
            r"\b(nse|bse|mse|msei|nse clearing( limited| ltd)?|indian clearing corporation( limited| ltd)?|clearing corporation|"
            r"national stock exchange of india( limited| ltd)?|bse limited|stock exchanges?|nsdl|cdsl)\b\W{0,4}(\(\W?\w+\W?\)\s)?"
            r"[^.|]{0,40}\b(levy|levied|imposition|imposed)\b[^.|]{0,20}\b(fines?|penalt\w*|disincentive)"),
    dict(id="BANK-STRIKE", event="Industry-wide bank strike notice", dir=0, dominant=True, where="any",
         rx=r"united forum of bank unions|\bufbu\b|aibea|aiboc|all india (bank )?strike|bank strike"),

    # ---------------------------------------------------------- favourable
    dict(id="RULING-FAV", event="Ruling in the company's favour", dir=+1, where="any",
         rx=r"(favou?rable (\w+ )?(final )?order|order in (our|its|the company's) favou?r|in favou?r of the (company|bank|appellant)|"
            r"\ballow(ed|ing) the appeals? (filed|preferred) by the (company|bank|appellant)|"
            r"appeals? (filed|preferred) by the (company|bank).{0,40}(is |are |has been |have been |was )?\ballowed|"
            r"(set aside|quash\w*|delet\w*|nullif\w*|annul\w*) .{0,60}(demand|penalty|order|assessment)|"
            r"(demand|penalty) (of rs\.? ?[\d,\.]+ ?(crores?|lakhs?)?.{0,30})?(stands? |has been |was |is )?(set aside|quashed|deleted|dropped|annulled|nullified)|"
            r"dismiss\w* the appeals? (filed|preferred) by the (department|revenue|tax)|"
            r"(dropp\w*|withdr\w*|cancell?\w*) (the )?(total |entire |whole )?(tax )?demand|"
            r"refund sanction\w*|reduced from rs)",
         block=r"\b(earlier|previous|prior|past|similar)\b.{0,25}(favou?rable|order)"),
    dict(id="RULING-MIXED", event="Ruling partly in the company's favour", dir=0, dominant=True, where="any",
         rx=r"part(ly|ially) (allowed|set aside)|partial relief"),
    dict(id="INSOLV-DISMISSED", event="Insolvency petition dismissed or withdrawn", dir=+1, where="any",
         rx=r"((insolvency|cirp|section [79]\b|ibc|c\.?p\.? ?\(ib\)).{0,160}(dismiss\w*|withdraw\w*|rejected|closed)|"
            r"(dismiss\w*|withdraw\w*|rejected).{0,120}(insolvency|section [79]\b|c\.?p\.? ?\(ib\)))"),
    dict(id="RATING-UP", event="Credit rating upgraded", dir=+1, where="any",
         # an actual upgrade of the rating only: "upgraded", "upgrade of",
         # "revised upwards". A better outlook with the same rating is grey
         # (OUTLOOK-UP), and so is a table heading "rating action/upgrade".
         rx=r"\bratings?\b[^.|]{0,80}\b(upgrad\w*|revised upwards?)(?! (of |in |on |the |its )*outlook)|"
            r"\b(upgrad\w*|revised upwards?)(?! (of |in |on |the |its )*outlook)\b[^.|]{0,80}\bratings?\b|"
            r"\bupgrad\w*\s+(\w+\s+){0,5}to\s+\W?(crisil|icra|care|ind|brickwork|acuite|infomerics|ivr|cril)\b",
         # a form whose column lists the options "new/ upgrade/ downgrade/ reaffirm"
         block=r"\b(in case|if|in the event|should|whenever)\b.{0,40}\b(ratings?|upgrad\w*)\b|(actions?|reaffirm\w*|re-?affirm\w*|assign\w*|other)\s?/\s?upgrad\w*|upgrad\w*\s?/\s?(downgrad\w*|reaffirm\w*|withdraw\w*|others?|assign\w*)\b|(new|positive|negative|stable|assigned|downgrad\w*|withdraw\w*)\s?/\s?(upgrad\w*|downgrad\w*)|upgrad\w*\s?/[^|]{0,30}\bdowngrad\w*|upgrade\s?/\s?(ratings?|re-?affirm\w*|withdraw\w*|other)\b|(new|upgrade)\s?,[^.|]{0,40}\bdowngrad\w*|"
               # rating letters list what "could lead to an upgrade" (26 Nov 2026: IIFL Finance)
               r"\b(could|may|might|would)\b.{0,30}\bupgrad\w*|factors|sensitivit\w*|"
               # an upgraded standalone assessment with the rating itself affirmed
               r"baseline credit assessment|\bbca\b|standalone credit (profile|assessment)", window=40),
    dict(id="OUTLOOK-UP", event="Rating outlook improved, rating unchanged", dir=0, where="any",
         rx=r"outlook (has been )?(revised|changed|improved) (from \W?\w+\W? )?to \W?(positive|stable)|(revis\w+|chang\w+|improv\w+) (the )?outlook .{0,25}from \W?negative\W? to \W?(stable|positive)|\w+/positive.{0,40}outlook revised from \W?stable"),
    dict(id="ORDER-WIN", event="Order or contract win", dir=+1, where="any",
         rx=r"(\border win\b|contract win|(\breceiv(e|ed|es|ing)\b|\bsecur(e|ed|es|ing)\b|\bbag(s|ged)?\b|won|win|award\w*|receipt of|bagging) .{0,80}"
            r"\b(orders?|contracts?|letters? of (award|intent|acceptance)|loa|loi|work orders?|purchase orders?|mandate)\b|"
            # who received it must be clear: "letter of award FROM X" (a bare
            # "letter of award for supply of ..." may be the company buying)
            r"letters? of (award|intent|acceptance) (received )?from\b|"
            r"has been awarded (a |an |the |two |three |\d+ )?(new |fresh |major |large )?(work |purchase |turnkey |epc )?(contracts?|orders?|work|projects?|letters? of|loa|loi|tenders?|epc|mandate)|has been selected as the successful|renewal of .{0,60}contract.{0,80}increased scope)",
         block=r"(\b(find|found|is|are|be|in) (it |them |the same )?in (good |proper )?order\b|(it|them|this|same|above) in (good |proper )?order\b|exemption order|sebi\W.{0,40}\border|consumer (disputes|forum|commission|court)|redressal|enforcement directorate|seizure|(provisional )?attachment order|order of attachment|labour (court|commissioner)|(earlier|previous) (announcements?|intimations?|disclosures?|letters?)[^.]{0,120}\b(wherein|in which) (we|the company) (had )?(informed|intimated)|(revised|additional|further) scope|(under|in) (the )?existing contract|sample orders?|\bin order to\b|world record|\bexpo\b|awards? (for|of) excellence|\bawards? 20\d\d|awarded (at|in) the [^.]{0,60}awards?\b|award(s)? (ceremony|function)|"
               r"annual general meeting|\bagm\b|\broc\b|penalty|order.in.original|order.in.appeal|\boio\b|assessment (order|year)|appeal|appellate|tribunal|nclt|\bcourt\b|motion|"
               r"sebi (has )?(passed|issued|order)|order (passed|issued) by (the )?(sebi|securities and exchange board)|"
               r"demand|show.?cause|compounding|settlement|adjudicat\w*|commissioner|customs|excise|income.?tax|"
               r"gst (department|dept|authorit\w*|officer|order)|goods and services tax act|registrar of companies|rera|"
               r"pollution control|regulatory|statutory authority|trai|telecom regulatory|financial disincentive|"
               r"clarification|corrigendum|correction|competition commission|approval of the scheme|scheme of|"
               r"regional director|section 441|\brd order|environment(al)? compensation|"
               r"\bawarding (of )?(the )?contracts? .{0,100}\bto\b|(placed|placing) (an |the )?(purchase |work )?orders? (on|with)|status of (the )?(order )?execution|"
               r"amendment\s?(of|in|to)|\bamended\b|placement of (the |a )?(purchase |work )?orders? on|has placed (the )?(following |an? )?(purchase |work )?orders?|"
               r"cancell?ation of (the |a )?(letter|order|contract|loa|loi|work order|purchase order)|(letter of award|loa|order|contract) .{0,120}(has been|was|stands) (cancell?ed|terminated|withdrawn)|"
               r"non.?binding (letter of intent|loi|term sheet|memorandum)|proposed acquisition|(earlier|previous) (intimation|disclosure).{0,160}(loa|letter of (acceptance|award|intent))|"
               # owner's decision, 5 Dec 2026, from the 16 Oct - 1 Dec review:
               # a name-change order, an RBI order, a loan sanction order, land,
               # the company or its subsidiary handing out the award, an award
               # already announced, papers "in order", trial orders, acquisitions
               r"name change|change (of|in) (the )?name|\brbi\b|reserve bank|sanction (order|letter)|"
               r"allot\w* of (the )?land|land (allot\w*|lease|parcel)|acres? of land|(lease|leasing) of (the )?land|annual lease|"
               r"letters? of (award|acceptance|intent) (has been |was )?(issued |given |granted )?to (m/?s\.? )?(?!(the )?(company|us|our|its|consortium|joint venture|jv)\b|\W)|"
               r"\b(award\w*|issued|placed|given)( of (the |an? )?(orders?|contracts?|loa|letters? of award))? by [^.|]{0,80}, (a|an|its|our)\s+([\w-]+\s+)?(wholly.owned\s+)?(step.down\s+)?subsidiary|both (the )?subsidiaries|intra.?group|"
               r"update in (the )?intimation|in continuation (of|to) (the |our )?(earlier |previous )?(announcements?|intimations?|disclosures?)((?!\b(we|this is|pleased|wish|hereby|now)\b)[^.|]){0,120}\b(about|regarding|for|of) (the )?receipt of|"
               r"\b(information|disclosures?|documents?|records?|papers?) (are |is )?in (good |proper )?order|trial (purchase )?orders?|"
               r"agreement to acquire|acquisition of [^.]{0,40}\bstake|\bstake in\b|share purchase agreement|"
               # 23 Dec 2026 (dry run): contracts rescinded, merger orders
               r"rescind\w*|rescission|merger|amalgamation|demerger)"),
    dict(id="COMMISSION", event="Plant commissioned / production started", dir=+1, where="any",
         rx=r"(successfully commissioned|has (been )?(fully |successfully )?commissioned|commissioning of (a |the )?[\d\.]+ ?(mw|mwp|kw|tpa|tpm|mtpa)|"
            r"commence\w* (of )?(its |the )?commercial (production|operations?)|commercial operation date|"
            r"(capacity expansion|expansion (project|programme|program)|phase).{0,60}(completed|commissioned)|"
            r"capacity (has been )?(enhanced|added) to|"
            r"operations .{0,120}restored to (their )?regular)",
         block=r"(target entity|name of the target|acquir\w* (\w+ ){0,3}shares|captive (power|consumer|user)|for (its |our )?(reputed )?clients|executed for|on behalf of|proposed|expected to be|will be commissioned|scheduled|"
               r"postpon\w*|reschedul\w*|delay\w*|deferr?\w*|sponsor support|investment in|pilot plant|(retail|multi.?brand|new) (store|showroom)s?|"
               r"on (an )?epc basis|being executed by|epc (contract|contractor)|commissioning certificate|"
               r"\b(for|at) ([a-z&.]+ ){1,4}(private )?(limited|ltd)\b|group company of\b|by (a |its |our |the )?group compan\w*|not yet|yet to|subscri\w* to (the )?equity|equity investment)", window=300),
    dict(id="DRUG-OK", event="Drug regulator: clean inspection / approval", dir=+1, where="any",
         rx=r"((zero|nil|no) (form )?(483 )?observations?|without any (form )?483|"
            r"establishment inspection report|voluntary action indicated|no action indicated|"
            # the bare letters only next to an FDA / inspection word ("submitted vai mail")
            r"(us ?fda|fda|food and drug|inspection|audit)[^.|]{0,120}\b(eir|vai|nai)\b|\b(eir|vai|nai)\b[^.|]{0,120}(us ?fda|fda|food and drug|inspection)|receiv\w* (an? |the )?eir\b|"
            r"(not related to|non-?)\s?gmp|no gmp observation|"
            r"(usfda|us fda|fda).{0,60}(final|tentative) approval|(final|tentative) approval.{0,60}(usfda|us fda|fda))",
         # a tax or labour proceeding closed "with nil observations" is not a
         # drug-regulator inspection
         block=r"show.?cause|\bscn\b|proceedings?|assessment|\bgst\b|income.?tax|epfo|provident fund"),
    dict(id="BUYBACK-NEW", event="New buyback approved by the board", dir=+1, where="text",
         # the board's own announcement only; the public announcement, the
         # newspaper copy, the certified board resolution, daily reports and
         # the rest of the process that follows are grey
         rx=r"(board[^|]{0,120}\bapprov\w*[^|]{0,80}buy.?back|\bapprov\w*[^|]{0,40}buy.?back|outcome[^|]{0,80}buy.?back|buy.?back[^|]{0,60}\bapprov\w*)",
         block=r"(public announcement|newspaper|advertisement|board resolution|resolution passed|certified|post.?buy|commencement|intention|"
               r"special resolution|postal ballot|shareholders?|letter of offer|record date|daily|completion|closure|\bclosed|extinguish\w*|"
               r"updates? (regarding|on|in respect)|further to|reference to|continuation|corrigendum|tender form|escrow|"
               r"intimation of (the )?(board )?meeting|to consider|will consider|consider and evaluate|proposal to|"
               r"rejected|not approv\w*|did not approve|withdraw\w*|deferred|dropped)", window=400),
    dict(id="ID-RESIGN-GOV", event="Independent director resigned citing governance concerns", dir=-1, where="any",
         rx=r"(governance (concerns?|issues?|lapses?|failures?|deficienc\w*)|"
            r"(disagree\w*|differences? of opinion|difference in opinion) (with|between|over|on|about|regarding)|remains? (a |an )?disagreement|"
            r"lack of (transparency|information|co-?operation|access|independence|oversight)|"
            r"(not|never) (been )?(provided|furnished|given|shared)[^.;]{0,60}(information|documents|records|details)|"
            r"(serious |grave |certain )?concerns? (over|about|regarding|on|with|in relation to|relating to|in respect of|raised|identified)[^.;]{0,80}"
            r"(management|board|functioning|conduct|governance|transactions?|accounts|financial statements|related part\w*|evaluation|chair\w*|audit|disclos\w*)|"
            r"(unable|not able|cannot) to (effectively )?discharge[^.;]{0,40}(duties|responsibilit\w*|role)|in protest|"
            r"irregularit\w*|non-?cooperation|(was|were|been) (kept|left) in the dark)",
         need=r"(?<!non-)(?<!non )(?<!non)independent director[\s\S]{0,4000}(resign\w*|cessation|step(ped)? down)|(resign\w*|cessation|step(ped)? down)[\s\S]{0,4000}(?<!non-)(?<!non )(?<!non)independent director",
         need_window=6000,
         # standard form lines ("whether the resignation is on account of any
         # disagreement") and plain denials never count; "no OTHER material
         # reasons" does not cancel reasons that are stated
         block=r"((\bno|\bnot|without|\bnor|never|none)\b[^.;]{0,40}(disagreement|differences?|concerns?|issues?)|confirmation whether|whether the resignation|"
               r"not on account|is not due|personal (reasons|commitments)|pre-?occupation|other (professional )?commitments|"
               r"to whom(so)?ever (it|this) may concern|all concerned|concerned authorit\w*|governance (framework|report|practices))", window=120),
    dict(id="SUSP-LIFTED", event="Suspension, closure or ban lifted", dir=+1, where="text",
         rx=r"(withdraw\w*|revoc\w*|revok\w*|lift\w*|uplift\w*|vacat\w*|setting aside|set aside|quash\w*|stay\w*|recall\w*) (of |on )?(the )?"
            r"([\w-]+ ){0,2}(suspension|closure (order|direction|notice)|ban|debarment|attachment|freez\w*|prohibitory order|stop.?work order)\b|"
            r"(suspension|closure (order|direction|notice)|ban|debarment|attachment|freez\w*|prohibitory order|stop.?work order) "
            r"([^.|]{0,60} )?(has been |have been |was |were |is |stands? )(withdrawn|revoked|lifted|vacated|set aside|quashed|stayed|recalled)",
         block=r"\b(application|petition|appeal|request|representation)s?\b[^.|]{0,40}\b(for|seeking)\b|\bsought\b|\bseeking\b|"
               r"\b(apply|applied|applying|approv\w* for making)\b|(rejected|dismissed|declined|refused)"),
    dict(id="PLEDGE-REL", event="Pledge released", dir=+1, where="any",
         rx=r"(release|revocation) of (the )?(pledge|encumbrance|pledged)|pledge (released|revoked)"),

    # ------------------------------------------------------------- adverse
    dict(id="DRUG-483", event="Drug regulator: observations / warning", dir=-1, where="any",
         rx=r"(warning letter|import alert|official action indicated|\boai\b|"
            r"form (fda )?[- ]?483 (with|containing) (\w+|\d+)|"
            r"\b(one|two|three|four|five|six|seven|eight|nine|ten|\d+) (\(\d+\) )?(form 483 )?observations?)",
         block=r"(\b(zero|nil|no)\b (form )?(fda )?(483 )?observations?|not related to gmp|non-?gmp|no gmp)"),
    dict(id="TAX-DEMAND", event="Tax / regulatory demand or penalty", dir=-1, where="any",
         rx=r"(show.?cause (cum demand )?notice|\bscn\b|demand (notice|order)|notice of demand|order.in.original|\boio\b|"
            r"assessment order|drc.?0[17]a?|\bdemand of (inr|rs\.?|₹)|confirm\w* the demand|demand.{0,40}(confirmed|upheld)|"
            r"(dismiss\w*|disallow\w*|reject\w*) the appeal (filed|preferred) by the (company|bank)|"
            r"levy\w* (a )?(penalty|financial disincentive)|penalty (of|amounting|aggregating)|"
            r"(imposed|levied) (a )?(penalty|fine)|(penalty|fine) (has been |was )?(imposed|levied)|"
            r"fine of rs|tax demand)",
         need=AUTH, block=REVERSAL),
    dict(id="COMPOUNDING", event="Compounding / settlement with regulator", dir=-1, where="any",
         rx=r"(compounding (order|fee)|settlement order|consent order|settlement (application|proceedings).{0,60}(order|passed))"),
    dict(id="SEBI-ACTION", event="SEBI / exchange penal action", dir=-1, where="any",
         rx=r"(sebi.{0,80}(order|directions?|penalty|adjudicat\w+).{0,80}(against|non.?complian\w*|violat\w*|alleged)|"
            r"(against|on) the (company|noticee).{0,40}sebi|"
            r"\b(nse|bse|exchanges?|mse)\b.{0,60}\b(levied|imposed|fined|fines?)\b|\bfines? .{0,40}(levied|imposed) by (the )?(nse|bse|exchange)|"
            r"securities appellate tribunal.{0,120}dismiss\w*|\bsat\b.{0,80}dismiss\w*)",
         block=REVERSAL),
    dict(id="SEARCH", event="Search / raid by authorities", dir=-1, where="any",
         rx=r"(\b(search|seizure|raid|survey) (and seizure )?(operations?|proceedings?|action)?.{0,80}"
            r"(enforcement directorate|\bed\b|income.?tax|gst|sebi|cbi|dggi|directorate)|"
            r"(enforcement directorate|\bed\b|sebi|gst|income.?tax|dggi|cbi).{0,80}(conducted|initiated|carried out) (a )?\b(search|raid|survey))",
         block=r"rated entity|latest rating|(concluded|completed).{0,300}(no (material )?(impact|liability)|input tax credit|eligible to avail)|"
               r"(no (material )?(impact|liability)|input tax credit|eligible to avail).{0,300}(concluded|completed)|"
               r"conclusion of [^.|]{0,40}\b(search|survey|raid|inspection)|(search|survey|raid|inspection)\w* [^.|]{0,200}(has been |have been |was |were |stands? |has |have |got )?(concluded|completed|ended|over)\b|"
               r"(concluded|completed) (the |its |their )?[^.|]{0,30}\b(search|survey|raid|inspection)", pdf_block=True, window=400),
    dict(id="DEFAULT", event="Default on interest / principal", dir=-1, where="any",
         # an actual event only: "has defaulted on", "delay in payment of
         # interest due on <date>". The quarterly default-disclosure form and
         # the standard clauses in loan paperwork never count.
         rx=r"((has|have|had) (defaulted|committed (a )?default) (in|on)|"
            r"delay(ed)? in (the )?(payment|servicing|repayment) of (the )?(interest|principal|instal\w*|coupon|redemption)[^.;]{0,120}\bdue on\b|"
            r"(interest|principal|instal\w*|coupon|redemption amount)[^.;]{0,80}\bdue on\b[^.;]{0,80}(has|have) not been (paid|serviced)|"
            r"(unable|could not|failed) to (pay|service|repay|make (the )?payment of)[^.;]{0,60}(interest|principal|instal\w*|coupon|dues))",
         block=r"(\bnil\b|no default|not (in )?default|neither the company nor|is not a wilful|quarter(ly)?\b|as on (the )?(last day|date|quarter)|"
               r"\bc-?1\b|\bc-?2\b|total amount of outstanding|event of default|events of default|in case of (any )?default|if the (company|borrower)|"
               r"shall (be )?(deemed|constitute)|cured|regularis\w*|regulariz\w*|since (been )?paid|paid on)", window=240),
    dict(id="FIRE", event="Fire / accident at a facility", dir=-1, where="any",
         rx=r"(major fire|fire (broke out|incident|accident|occurred)|explosion|blast at|fatal\w*|rupture|"
            r"accident (at|in) (the )?(plant|factory|unit|facility|site))",
         block=r"(operations? (was |were |are |is )?(resumed|normal|not (affected|disrupted|impacted))|no (material )?(financial )?(loss|impact)|"
               r"insurance claim .{0,40}(settled|received)|restored)", pdf_block=True),
    # a headline about a follow-up to an incident, not the incident (5 Dec 2026
    # review: Neogen, Amber, Gini Silk, Angel Fibers). Headline only: a first
    # report's PDF often says "brought under control" or "will update".
    dict(id="FIRE-UPDATE", event="Follow-up to an earlier incident", dir=0, dominant=True, where="text",
         rx=r"(update\w*|resum\w*|revoc\w*|revok\w*|insurance claim|clarification|minor)[^|]{0,120}(fire|explosion|blast|accident)|"
            r"(fire|explosion|blast|accident)\w*[^|]{0,120}(update\w*|resum\w*|revoc\w*|revok\w*|insurance claim|clarification)"),
    dict(id="SHUTDOWN", event="Plant shutdown / closure order", dir=-1, where="text",
         rx=r"(closure (order|direction)|order(ed)? .{0,40}closure|(plant|unit|factory|operations?) .{0,40}(shut ?down|suspended|halted)|lock.?out declared)",
         block=r"(resum\w+|restored|normal|set aside|quash\w*|stay\w*|revoked)"),
    dict(id="AUD-RESIGN", event="Statutory auditor resigned", dir=-1, where="text",
         rx=r"(resign\w* .{0,80}statutory auditors?|statutory auditors? .{0,80}resign\w*|resignation of (the )?auditors?\b)", window=320,
         block=r"(secretarial|internal|cost) auditor|conclusion of .{0,20}annual general meeting|legal and regulatory requirements|removal|death|"
               r"casual vacancy|appointment ?/ ?resignation|appoint\w* .{0,40}(as|of) (the )?statutory auditor"),
    dict(id="RATING-DOWN", event="Credit rating downgraded / watch negative", dir=-1, where="any",
         # an actual downgrade only: rating letters also carry "factors that
         # could lead to a downgrade" in every press release
         rx=r"((has been|have been|was|were|is|are|stands?) downgraded|downgraded (to|from)|downgrade of (the )?(long|short|rating)|"
            r"(placed|put|kept|retained) (on|under) (credit |rating )?watch with negative|rating watch (with )?negative|"
            r"outlook (has been |was )?(revised|changed) (from \W?\w+\W? )?to \W?negative)",
         block=r"(continues? (to be|to remain|on|under)|remains? (on|under)|retained|\bkept\b|assigned|reaffirm\w*|(could|may|would|might|will|can) (lead|trigger|result|warrant|prompt|also)|sensitivit\w*|factors|in case of|if the|"
               r"downgrade (trigger|factor)|definition|rating scale|step.?up|step.?down|coupon|interest rate|rate of interest|"
               r"for this issue|of the issue|additional interest|penal interest|basis points|\bbps\b|terms of (the )?(issue|debentures?|ncds?))", window=120),
    dict(id="INSOLV-ADMIT", event="Insolvency petition admitted / CIRP started", dir=0, where="any",
         rx=r"(admit\w* .{0,120}(insolvency|section [79]\b|cirp)|(initiat\w*|commence\w*) (of )?(the )?(corporate insolvency resolution process|cirp)\b.{0,60}(against|of) the company|"
            r"order of moratorium|moratorium (has been )?(declared|imposed))",
         block=r"(dismiss\w*|withdraw\w*|reject\w*|scheme of|amalgamation|merger|demerger|second motion|first motion|"
               r"committee of creditors|\bcoc\b|meeting|financial results|quarter|resolution plan)"),
    dict(id="FRAUD", event="Fraud / investigation", dir=-1, where="any",
         rx=r"(cyber fraud|fraud(ulent)? (incident|transactions?|payments?)|fraud .{0,40}(detected|identified|committed)|"
            r"serious fraud investigation office|\bsfio\b.{0,60}(investigat\w*|inquir\w*|enquir\w*|notices?|summons|search\w*)|(investigat\w*|inquir\w*|enquir\w*|notices?|summons)\b.{0,60}\bsfio\b|forensic audit .{0,40}(initiated|ordered|appointed))",
         block=r"(fraudulent borrower|wilful defaulter or a fraudulent|writ petition)"),
    dict(id="PLEDGE-NEW", event="Pledge created / invoked", dir=-1, where="any",
         rx=r"creation of (the )?(pledge|encumbrance)|pledge (created|invoked)|invocation of (the )?(pledge|encumbrance)",
         block=r"no (further|new) (pledge|encumbrance)|increase in .{0,40}(amount|facilit\w*)"),

    # ------------------------------------------- recognised, not coloured
    dict(id="REG-ORDER", event="Order from a tax or regulatory authority", dir=0, where="any",
         rx=r"(order.in.(original|appeal)|\boio\b|appeal order|assessment order|penalty order|demand order|"
            r"\bnfac\b|faceless (assessment|appeal)|national e-?assessment|"
            r"compounding order|refund (sanction )?order|"
            r"(orders?|directions?) (dated [\w ,]{0,20})?(passed |issued |received )?(by|from) (the )?(hon'?ble )?([\w&,.()-]+ ){0,5}"
            r"(gst|cgst|sgst|tax|customs|excise|commissioner|tribunal|nclt|nclat|court|sebi|securities and exchange board|"
            r"registrar of companies|regional director|pollution control|rera|trai|fssai|enforcement directorate|income.?tax))"),
    dict(id="NCLT-SCHEME", event="NCLT step on a merger/scheme", dir=0, where="any",
         rx=r"((scheme|amalgamation|merger|demerger|arrangement).{0,160}(nclt|national company law tribunal|tribunal)|"
            r"(nclt|national company law tribunal|tribunal).{0,160}(scheme|amalgamation|merger|demerger|arrangement)|"
            r"(first|second) motion|nclt.?convened|court convened)"),
    dict(id="CIRP-ROUTINE", event="Routine step in an ongoing insolvency", dir=0, where="any",
         rx=r"(committee of creditors|\bcoc\b|resolution professional|under (corporate insolvency|cirp)|\(in cirp\))"),
    dict(id="DEFAULT-FORM", event="Loan default disclosure", dir=0, where="text",
         rx=r"(defaults? (on|in) (the )?(payment|repayment)|default in (re)?payment|\bdefault(ed)?\b)"),
    dict(id="RATING-SAME", event="Credit rating reaffirmed / assigned / withdrawn", dir=0, where="any",
         rx=r"(re-?affirm\w*|\baffirmed|ratings? (has been |have been )?assigned|assigned .{0,30}rating|rating.{0,40}withdrawn)"),
    dict(id="AUD-APPOINT", event="Auditor appointed", dir=0, where="text",
         rx=r"(appoint\w*|re-?appoint\w*) .{0,60}(statutory|secretarial|internal|cost) auditors?|(secretarial|internal|cost) auditor"),
    dict(id="EXCH-QUERY", event="Exchange query / clarification", dir=0, dominant=True, where="text",
         rx=r"(sought clarification|clarification (sought|on|regarding) (the )?(price|volume|news|media)|price movement|spurt in volume|movement in (price|volume)|"
            r"news (item|verification)|rumou?r|response .{0,30}awaited)"),
    dict(id="COURT-STEP", event="Court / tribunal procedure, no outcome", dir=0, dominant=True, where="any",
         rx=r"(notice of hearing|(has|have) filed (a |an )?writ petition|writ petition (has been |was )?filed|"
            r"appeal (filed|preferred) by (the )?(gst|tax|income|department|revenue)|next (date of )?hearing)"),
    dict(id="CAPEX", event="Capex / expansion approved", dir=0, where="text",
         rx=r"(capital (budget\w*|expenditure) (outlay )?.{0,40}approv\w*|approv\w* .{0,60}(capex|capital expenditure|capital budget))"),
    dict(id="STRIKE", event="Strike / labour notice", dir=0, where="text",
         rx=r"\bstrike\b|lock.?out"),

    # -------------------------------- judgement calls: the user decides
    dict(id="JC-DIVIDEND", event="Dividend", dir=0, jc="dividend", where="text",
         rx=r"\bdividend"),
    dict(id="JC-BUYBACK", event="Buyback", dir=0, jc="buyback", where="text",
         rx=r"buy.?back"),
    dict(id="JC-BONUS", event="Bonus / split", dir=0, jc="bonus/split", where="text",
         rx=r"\bbonus\b|sub.?division|stock split|split of"),
    dict(id="JC-FUNDRAISE", event="Fund raising", dir=0, jc="fund raising", where="text",
         rx=r"\bqip\b|qualified institutions? placement|preferential (issue|allotment|basis)|rights issue|"
            r"raising of funds|fund ?rais\w+|\bfccbs?\b|warrants"),
    dict(id="JC-ACQUISITION", event="Acquisition", dir=0, jc="acquisition", where="text",
         rx=r"acqui(re|red|sition|ring)\b|stake in"),
    dict(id="JC-CXO-RESIGN", event="CEO/CFO/MD resignation", dir=0, jc="CEO/CFO/MD resignation", where="text",
         rx=r"(resign\w*|cessation|step(ped|s)? down).{0,80}\b(ceo|cfo|chief executive|chief financial|managing director|\bmd\b)|"
            r"\b(ceo|cfo|chief executive|chief financial|managing director)\b.{0,80}(resign\w*|cessation)"),
    dict(id="JC-ID-RESIGN", event="Independent director resignation", dir=0, jc="independent director resignation", where="text",
         rx=r"(resign\w*|cessation).{0,80}independent director|independent director.{0,80}(resign\w*|cessation)"),
]

# The user's decisions on judgement calls: +1, -1 or 0 per event.
# 0 (grey) is the recommendation until the user decides otherwise.
JUDGEMENT = {
    "dividend": 0, "buyback": 0, "bonus/split": 0, "fund raising": 0,
    "acquisition": 0, "CEO/CFO/MD resignation": 0,
    "independent director resignation": 0, "credit rating reaffirmed": 0,
}
# Decided by the user in Oct 2026: all of the above stay grey. Two narrower
# events are coloured instead, each once it passes its own blind test:
#   BUYBACK-NEW   a new buyback approved by the board (daily/progress reports grey)
#   ID-RESIGN-GOV an independent director resigning over governance concerns

def whole_words(p):
    """Make every keyword in a pattern match whole words only, so "secur"
    never matches "securities" and "gst" never matches "amongst": a word
    boundary goes in front of each alternative that starts a word, and at
    the end of each alternative that ends one (a plural "s"/"es" is still
    allowed there). A group glued to a word, like "part(ly|ially)" or
    "(re)?affirm", is left alone on that side."""
    n = len(p)

    def word(c):
        return bool(c) and ((c.isalnum() and c.islower()) or c.isdigit())

    # 1. group structure: for each "(" whether a word runs into it, and for
    #    each ")" whether a word follows it (after any quantifier)
    pre, post, match, stack = {}, {}, {}, []
    i = 0
    while i < n:
        c = p[i]
        if c == "\\":
            i += 2; continue
        if c == "[":
            j = i + 1
            while j < n and p[j] != "]":
                j += 2 if p[j] == "\\" else 1
            i = j + 1; continue
        if c == "(":
            prev = p[i - 1] if i else ""
            esc = i >= 2 and p[i - 2] == "\\"
            pre[i] = word(prev) or (esc and prev in "wd")
            stack.append(i)
        elif c == ")" and stack:
            o = stack.pop(); match[o] = i
            j = i + 1
            while j < n and p[j] in "?*+":
                j += 1
            if j < n and p[j] == "{":
                j = p.index("}", j) + 1
            post[o] = word(p[j] if j < n else "") or p[j:j + 2] in ("\\w", "\\d")
        i += 1

    # 2. rewrite
    out, i, stack = [], 0, [None]          # stack of open "(" indices; None = top level
    def glued_start():
        g = stack[-1]
        return g is not None and pre.get(g)
    def glued_end():
        g = stack[-1]
        return g is not None and post.get(g)
    def close_alt(k):
        prev = p[k - 1] if k else ""
        prev2 = p[k - 2] if k >= 2 else ""
        prev3 = p[k - 3] if k >= 3 else ""
        ends = (word(prev) and prev2 != "\\") or (prev == "?" and word(prev2) and prev3 != "\\")
        if ends and not glued_end():
            out.append("(?:e?s)?\\b")
    while i < n:
        c = p[i]
        if c == "\\":
            out.append(p[i:i + 2]); i += 2; continue
        if c == "[":
            j = i + 1
            while j < n and p[j] != "]":
                j += 2 if p[j] == "\\" else 1
            out.append(p[i:j + 1]); i = j + 1; continue
        if c == "(" and p[i + 1:i + 2] == "?" and p[i + 2:i + 3] != ":":
            j = match.get(i, i) + 1            # lookaround: copy as written
            out.append(p[i:j]); i = j; continue
        if c == "|":
            close_alt(i)
            out.append("|"); i += 1
            if word(p[i:i + 1]) and not glued_start():
                out.append("\\b")
            continue
        if c == ")":
            close_alt(i)
            out.append(")"); i += 1
            stack.pop()
            continue
        if c == "(":
            stack.append(i)
            out.append("("); i += 1
            if p[i:i + 2] == "?:":
                out.append("?:"); i += 2
            if word(p[i:i + 1]) and not glued_start():
                out.append("\\b")
            continue
        out.append(c); i += 1
    close_alt(n)
    s2 = "".join(out)
    if word(p[:1]):
        s2 = "\\b" + s2
    return s2


_BY_ID = {e["id"]: e for e in EVENTS}
for e in EVENTS:
    e["_rx"] = re.compile(whole_words(e["rx"]))
    e["_block"] = re.compile(whole_words(e["block"])) if e.get("block") else None
    e["_need"] = re.compile(whole_words(e["need"])) if e.get("need") else None

# Kinds of PDF that report something else, so an event named inside them is
# never the filing's news (owner's decision, 5 Dec 2026): in the 16 Oct -
# 1 Dec review about 30 of 59 wrong colours came from these. Order wins, tax
# demands, fires and raids were read out of results statements, credit-rating
# letters, board-meeting outcomes and deviation statements. Each entry: the
# name, the phrase that identifies it near the top of the PDF, and the
# coloured rules it may still give (a rating letter can still show an upgrade).
DOC_TYPES = [
    ("results statement",
     r"statement of (the )?(standalone |consolidated )?(and (standalone |consolidated ))?(un-?audited |audited |reviewed )?"
     r"(standalone |consolidated )?(and (standalone |consolidated ))?financial results|limited review report|"
     r"(un-?audited|audited) (standalone |consolidated )?(and (standalone |consolidated ))?financial results (of|for) the "
     r"(quarter|half|year|period|nine months)", ()),
    ("credit rating letter",
     r"rating rationale|(intimation|disclosure|information) (of|regarding|about|on|in respect of|under)[^.]{0,60}\bcredit ratings?\b|"
     r"\b(crisil|icra|care ratings|careedge|care edge|india ratings|acuite|acuité|infomerics|brickwork)\b[^.]{0,160}"
     r"\b(has |have )?(assigned|reaffirmed|re-affirmed|upgraded|downgraded|revised|rated)\b",
     ("RATING-DOWN", "RATING-UP")),
    ("deviation statement",
     r"statement of deviation|monitoring agency report|deviation (or|/|and|&) variation|\bno deviation", ()),
    ("board meeting outcome",
     r"outcome of (the )?(meeting of (the )?)?(board|directors)|(board of directors|the board)[^.]{0,40}\bat (its|their) meeting held on",
     ()),
    ("name change", r"change (of|in) (the )?name\b|\bname change\b", ()),
    ("incorporation",
     r"incorporation of (a |an |the )?(new )?(wholly.owned |step.down )?(subsidiary|spv|special purpose vehicle|joint venture)",
     ()),
]
_DOC = [(n, re.compile(rx), set(allow)) for n, rx, allow in DOC_TYPES]
DOC_HEAD = 2000       # characters from the top of the PDF that say what it is


def doc_type(p):
    """(kind, rules allowed) when the PDF is one of DOC_TYPES, else (None, None)."""
    head = p[:DOC_HEAD]
    for name, rx, allow in _DOC:
        if rx.search(head):
            return name, allow
    return None, None


# A fingerprint of every pattern: PDF findings saved under older rules are
# read again (run.py) so a rule fix also reaches PDFs read before it.
import hashlib as _hashlib
RULES_VERSION = _hashlib.sha1(repr([(e["id"], e["rx"], e.get("block"), e.get("need"), e.get("window"))
                                    for e in EVENTS] + [DOC_TYPES, DOC_HEAD]).encode()).hexdigest()[:10]

WINDOW = 160          # characters either side of a match checked for reversals
NEED_WINDOW = 400     # context that must contain the authority for TAX-DEMAND


# adverse tax phrases that report an OUTCOME (the company lost), as opposed to
# phrases that merely name the order being appealed
_TAX_LOST = re.compile(r"(confirm|upheld|dismiss|disallow|reject|levy|levied|imposed|penalty of|fine of|demand of)")


_REGULATOR_DOC = re.compile(
    r"(regional director|section 441|compounding|pollution control board|environment(al)? compensation|order.in.original|show.?cause|penalty (of|order|imposed|levied|amounting)|assessment order|demand notice|"
    r"income.?tax act|cgst act|gst act|customs act|central excise|sebi .{0,30}order|order passed by|appellate)")


# Reading the sentence, not only the words (owner's decision, 22 Dec 2026).
# A good or bad event named in a sentence that denies it ("no fire", "has not
# received any order"), supposes it ("if the rating is downgraded", "may be
# commissioned") or recalls it from the past ("earlier", "last year") is not
# news of that event. Only the words just before the match, in the same
# sentence, are read.
CONTEXT_BEFORE = 45
# the sentence, cut at the start of the clause the match is in
_CLAUSE_END = re.compile(r"[.;:|?!]\s|\||,\s|\s(and|but|however|whereas|while|though|although)\s")
# form wording and courtesy phrases that suppose nothing
_NOT_CONTEXT = re.compile(r"\bif (any|nil|yes|no|applicable|so)\b|\bmay (please |kindly )?(be )?(note|noted|take|treat)\w*|"
                          r"\bwould like\b|\bnot only\b|\bno\.|\bnon[- ]")
_DENIED = re.compile(r"\b(no|not|nil|never|neither|nor|without|den(y|ies|ied)|none)\b(?!\.|\s*\d)")
_SUPPOSED = re.compile(r"\b(if|in case|in the event|unless|whether|should|could|would(?! like)|might|"
                       r"(?<!\d )may(?!\s*,?\s*\d)|will|shall|proposed|proposes?|expect\w* to|likely to|"
                       r"intends? to|plans? to|seeks? to|aims? to|in order to|subject to)\b")
_RECALLED = re.compile(r"\b(earlier|previously|in the past|last year|previous year|prior year|"
                       r"in (fy|financial year) ?\d{2,4}|back in)\b")
# rules whose own words carry the negation or the condition
CONTEXT_EXEMPT = {"DRUG-OK", "DEFAULT"}


def _context(text, a):
    """Why the sentence around a match at `a` does not report the event, or None."""
    before = text[max(0, a - CONTEXT_BEFORE): a]
    cut = [m.end() for m in _CLAUSE_END.finditer(before)]
    if cut:
        before = before[cut[-1]:]
    before = _NOT_CONTEXT.sub(" ", before)
    for name, rx in (("denied", _DENIED), ("supposed", _SUPPOSED), ("recalled", _RECALLED)):
        m = rx.search(before)
        if m:
            return name, m.group(0)
    return None


def _hits(text, where, blocked=None):
    out = []
    if not text:
        return out
    regulator_doc = where == "pdf" and bool(_REGULATOR_DOC.search(text))
    for e in EVENTS:
        if where == "pdf" and e["where"] != "any":
            continue
        if regulator_doc and e["id"] == "ORDER-WIN":
            continue
        for m in e["_rx"].finditer(text):
            a, b = m.start(), m.end()
            w = e.get("window", WINDOW)
            ctx = text[max(0, a - w): b + w]
            if e["_block"] and e["_block"].search(ctx):
                if blocked is not None:
                    blocked.add(e["id"])
                continue
            nw = e.get("need_window", NEED_WINDOW)
            if e["_need"] and not e["_need"].search(text[max(0, a - nw): b + nw]):
                continue
            if _dir(e) != 0 and e["id"] not in CONTEXT_EXEMPT and _context(text, a):
                if blocked is not None:
                    blocked.add(e["id"])
                continue
            out.append({"rule": e["id"], "event": e["event"], "dir": _dir(e),
                        "phrase": text[a:b][:120], "dominant": e.get("dominant", False),
                        "src": where,
                        "lost": e["id"] == "TAX-DEMAND" and bool(_TAX_LOST.search(text[a:b]))})
            break
    return out


def _dir(e):
    if e.get("jc"):
        return JUDGEMENT.get(e["jc"], 0)
    if e["id"] == "RATING-SAME":
        return JUDGEMENT.get("credit rating reaffirmed", 0)
    return e["dir"]


_OLD = {"positive": 1, "negative": -1}


def _prep(text, row):
    t = clean(text)
    co = norm(row.get("co"))
    return t.replace(co, " ") if co else t


# The exchanges' categories for a communication from a regulator, court or
# authority (Reg 30(13)) and for litigation: an "order" filed under these is
# never a commercial order (seen: EPFO, consumer court, ED seizure).
REGULATOR_CATEGORY = re.compile(r"action\(s\) (taken|initiated)|orders? passed|pendency of litigation|"
                                r"delay/default in (the )?payment of fines", re.I)

ORDER_VETO = {"REG-ORDER", "TAX-DEMAND", "COMPOUNDING", "SEBI-ACTION", "BID-L1", "EMPANEL",
              "ORDER-UPDATE", "COURT-STEP", "NCLT-SCHEME",
              "ORDER-PLACED", "ORDER-CANCEL", "ORDER-ASSOC", "ARBITRATION",
              "SAMPLE-ORDER", "ORDER-RELATED", "ORDER-GIVEN", "ORDER-GIVEN-PDF", "LAND",
              "EXCH-FINE"}

# The exchange's own category rules some events out (owner's decision,
# 22 Dec 2026, from the 7 Dec review): an "order" in a scheme or acquisition
# filing is not a business order (Sagar Cements); a plant "commissioned" in an
# acquisition, guarantee or scheme filing is background (Sanstar, Coal India);
# an auditor appointment that recalls an earlier resignation is not a new
# resignation (Popular Vehicles).
CATEGORY_VETO = {
    "ORDER-WIN": re.compile(r"^(scheme of arrangement|acquisition|amalgamation / merger / demerger)$", re.I),
    "COMMISSION": re.compile(r"^(acquisition|scheme of arrangement|giving guarantees.*|amalgamation / merger / demerger)$", re.I),
    "AUD-RESIGN": re.compile(r"^appointment of statutory auditor", re.I),
}


def _category_vetoed(row):
    sub = (row.get("sub") or "").strip()
    return {k for k, rx in CATEGORY_VETO.items() if rx.search(sub)}


def text_hits(row, blocked=None):
    return _hits(_prep(filing_text(row), row), "text", blocked)


def text_events(row):
    """Rule ids named in the filing's own text (used to tell filings apart)."""
    return {h["rule"] for h in text_hits(row)}


def scan_pdf(row, pdf_text):
    """
    What the first pages of a PDF say, in a form small enough to cache:
    the events found (rule id + phrase) and the events whose reversal
    phrases appear ("fire contained, operations normal").
    """
    p = _prep(norm(pdf_text or "")[:6000], row)
    if len(p) < 50:
        return {"hits": [], "blocks": [], "v": RULES_VERSION}
    hits = [{"rule": h["rule"], "phrase": h["phrase"], "lost": h["lost"]}
            for h in _hits(p, "pdf")]
    # a PDF that is some other kind of document gives no colour (it still
    # gives its neutral findings, which can only keep a filing grey)
    doc, allow = doc_type(p)
    if doc:
        hits = [h for h in hits if _dir(_BY_ID[h["rule"]]) == 0 or h["rule"] in allow]
    blocks = [e["id"] for e in EVENTS if e.get("pdf_block") and e["_block"].search(p)]
    out = {"hits": hits, "blocks": blocks, "v": RULES_VERSION}
    if doc:
        out["doc"] = doc
    fl = result_flags(_prep(norm(pdf_text or ""), row))
    if fl:
        out["flags"] = fl
    return out


# What a results filing's own words add to its figures (owner's decision,
# 22 Dec 2026): the auditor's opinion and management's outlook. Read from the
# results PDF and from the press release / investor presentation / call
# transcript the company files with its results. They can only stop a green
# (results.judge); a going-concern doubt can make a red.
RESULT_FLAGS = [
    ("going_concern",
     r"material uncertainty[^.]{0,160}\bgoing concern|significant doubt[^.]{0,120}\bgoing concern|"
     r"(ability|able) to continue as a going concern[^.]{0,80}(depend\w*|doubt\w*|uncertain\w*)",
     r"\b(no|not|nor|without)\b[^.]{0,40}(material uncertainty|significant doubt)|not aware of any material uncertaint"),
    ("audit",
     r"basis for (qualified|adverse) (opinion|conclusion)|\bqualified (audit )?(opinion|conclusion)|"
     r"\badverse (audit )?(opinion|conclusion)|disclaimer of (opinion|conclusion)|"
     r"statement on impact of audit qualifications?\b[^.]{0,40}modified opinion",
     r"\b(no|not|nor|without)\b[^.]{0,30}(qualified|adverse|disclaimer)|unmodified|not (been )?modified"),
    ("outlook",
     r"(lower\w*|cut\w*|reduc\w*|revis\w* down\w*|downward revision (of|in|to)|withdr\w*|suspend\w*) (our |the |its )?"
     r"(fy\s?\d{2,4} |full.?year |annual |revenue |growth |margin |earnings |volume |ebitda )?(guidance|outlook)|"
     r"(guidance|outlook) (has been |is being |was |is )?(lowered|cut|reduced|revised down\w*|withdrawn|suspended)|"
     r"(outlook|near.?term|demand|business environment|operating environment) (remains?|is|continues to be|to remain|is expected to remain) "
     r"(weak|subdued|muted|challenging|soft|sluggish|negative|bleak)|"
     r"expect\w* [^.]{0,40}\b(to (decline|fall|drop|soften|contract|remain (weak|subdued|muted|under pressure))|"
     r"(lower|weaker|declining) (demand|volumes?|revenues?|margins?|growth|earnings))|"
     r"headwinds (are expected to |will |to )?(persist|continue|intensify)|profit warning",
     r"\b(despite|notwithstanding|in spite of|overcame|overcoming|offset)\b|\b(no|not)\b[^.]{0,20}(expect|lower|cut|reduc|weak)"),
]
_FLAGS = [(k, re.compile(rx), re.compile(neg)) for k, rx, neg in RESULT_FLAGS]
# a change to these phrases also means PDFs are read again
RULES_VERSION = _hashlib.sha1((RULES_VERSION + repr(RESULT_FLAGS)).encode()).hexdigest()[:10]


def result_flags(text):
    """{flag: phrase} for the auditor's opinion and the outlook, from a PDF's text."""
    out = {}
    for k, rx, neg in _FLAGS:
        for m in rx.finditer(text):
            ctx = text[max(0, m.start() - 80): m.end() + 40]
            if neg.search(ctx):
                continue
            out[k] = text[m.start():m.end()][:120]
            break
    return out


_COMMENTARY_LABELS = {"Press release", "Investor presentation", "Earnings call transcript",
                      "Press Release / Media Release (Revised)", "Press release (revised)"}
_RESULT_WORDS = re.compile(r"\bresults?\b|\bq[1-4]\b|quarter|half.?year|earnings|performance", re.I)


def results_commentary(row):
    """A press release / presentation / call transcript about results."""
    return row.get("lab") in _COMMENTARY_LABELS and bool(
        _RESULT_WORDS.search((row.get("hl") or "") + " " + (row.get("subj") or "")))


def _expand(h):
    e = _BY_ID[h["rule"]]
    return {"rule": e["id"], "event": e["event"], "dir": _dir(e), "phrase": h["phrase"],
            "dominant": e.get("dominant", False), "src": "pdf", "lost": h.get("lost", False)}


# Rules whose headline match is confirmed against the PDF before colouring:
# the PDF may show the "order" is the company's own purchase, a cancellation,
# an associate's win, an arbitration, a bid status or a follow-up.
PDF_CHECK = {"ORDER-WIN", "SEARCH"}      # a search notice may already report its conclusion


# A PDF read under the previous rules that found nothing gives the same answer
# under the current ones: the 5 Dec 2026 change only removes colours, except
# for filings whose own text names an order or a raid (a new "L-1 bid" or
# "framework" finding can keep them grey) or an independent director's
# resignation (the governance rule works again). Those are read again; the
# other ~13,000 are not. Keyed by the current version, so the next rule
# change switches this off by itself.
_EMPTY_STILL_VALID = {"f4b7fc9a5f": {"d38f0ac797"}}
# 22 Dec 2026: the new rules can only take colours away from a PDF that gave
# no findings (sentence reading, tighter rules), except where the PDF is read
# for a results filing's auditor opinion and outlook (results_pdf)
_EMPTY_STILL_VALID_SINCE_P4 = {"f4b7fc9a5f", "d38f0ac797"}


def pdf_current(info, row):
    """True when PDF findings cached as `info` can be used under the current rules."""
    if not info:
        return False
    v = info.get("v")
    if v == RULES_VERSION:
        return True
    if (v in _EMPTY_STILL_VALID.get(RULES_VERSION, ()) or v in _EMPTY_STILL_VALID_SINCE_P4) \
            and not info.get("hits") and not info.get("blocks"):
        if results_pdf(row):
            return False
        return not (text_events(row) & (PDF_CHECK | {"JC-ID-RESIGN"}))
    return False


def results_pdf(row):
    """A results filing, or a press release / presentation / call transcript
    about results: its PDF is read for the auditor's opinion and the outlook."""
    import results              # (results.py does not import this module)
    return bool(results.kind(row)) or results_commentary(row)


def needs_pdf(row):
    """True when the filing's own text names no decisive event, or names one
    that is only coloured after the PDF has been checked."""
    hits = text_hits(row)
    if {h["rule"] for h in hits} & PDF_CHECK:
        return True
    return not [h for h in hits if (h["dir"] != 0 or h["dominant"])
                and not (h["rule"] == "TAX-DEMAND" and not h["lost"])]


# Filings the exchanges rate routine whose PDF can still change the picture:
# an independent director's resignation letter may cite governance concerns;
# a default disclosure may report an actual missed payment.
LOW_SEV_PDF = {"JC-ID-RESIGN", "DEFAULT-FORM"} | PDF_CHECK


_DEFAULT_CAT = re.compile(r"default", re.I)


def low_sev_pdf(row):
    return bool({h["rule"] for h in text_hits(row)} & LOW_SEV_PDF
                or _DEFAULT_CAT.search(row.get("sub") or ""))


def is_pledge_pdf(row):
    w = row.get("why") or {}
    return (w.get("by") == "pdf" and not w.get("rule")) or w.get("rule") == "PLEDGE-PDF"


def decide(row, pdf_text=None, pdf_info=None):
    """
    Returns {"dir": "positive"|"negative"|"neutral", "rule", "event",
             "text" (the phrase), "reason", "by": "text"|"pdf"}.
    `row` is a book row (src, sub, subj, hl, dc or dir, sev ...).
    PDF findings (`pdf_info` from scan_pdf, or raw `pdf_text`) are used only
    for Notable/Critical rows.
    """
    # the existing pledge reading from the PDF table stays exactly as it was
    if is_pledge_pdf(row) and row.get("dir") in ("positive", "negative"):
        w = row.get("why") or {}
        return {"dir": row["dir"], "rule": "PLEDGE-PDF", "event": row.get("lab"),
                "text": w.get("text"), "reason": None, "by": "pdf"}

    if row.get("sev", 0) < 2 and not low_sev_pdf(row):
        pdf_info = None
    elif pdf_info is None and pdf_text:
        pdf_info = scan_pdf(row, pdf_text)
    blocks = set((pdf_info or {}).get("blocks") or [])

    blocked = _category_vetoed(row)
    raw = [h for h in text_hits(row, blocked) if h["rule"] not in blocked]
    # not yet checked against its PDF: wait (the next run reads it)
    # (a Routine filing too: an order win in a "General" filing waits as well)
    if (pdf_info is None and row.get("att")
            and {h["rule"] for h in raw} & PDF_CHECK & LIVE):
        h = [h for h in raw if h["rule"] in PDF_CHECK][0]
        return {"dir": "neutral", "rule": h["rule"], "event": h["event"], "text": h["phrase"],
                "reason": "%s: waiting for the PDF to be checked" % h["event"], "by": "text",
                "rules": sorted({x["rule"] for x in raw})}
    # a headline "order" the PDF shows to be a regulator's order, a bid status,
    # an empanelment or a follow-up to an order already disclosed is not a win
    pdf_rules = {h["rule"] for h in (pdf_info or {}).get("hits") or []}
    order_veto = bool((pdf_rules | {h["rule"] for h in raw}) & ORDER_VETO) \
        or bool(REGULATOR_CATEGORY.search(row.get("sub") or ""))
    if order_veto:
        raw = [h for h in raw if h["rule"] != "ORDER-WIN"]
    # a headline event whose outcome the PDF qualifies is dropped
    hits = [h for h in raw if not (_BY_ID[h["rule"]].get("pdf_block") and h["rule"] in blocks)]
    if pdf_info and (pdf_rules & ORDER_VETO):
        hits = [h for h in hits if h["rule"] != "ORDER-WIN"]
    # an event the headline reverses ("set aside", "no impact") is not
    # brought back by the PDF's longer retelling of the same story
    vetoed = ({h["rule"] for h in raw} - {h["rule"] for h in hits}) | blocked
    if order_veto:
        vetoed.add("ORDER-WIN")
    by = "text"
    # read the PDF when the headline names no decisive event. A headline that
    # only names a tax notice ("update on show cause notice") is not decisive:
    # the outcome may be in the PDF.
    decisive = [h for h in hits if (h["dir"] != 0 or h["dominant"])
                and not (h["rule"] == "TAX-DEMAND" and not h["lost"])]
    if not decisive and pdf_info:
        # a PDF that qualifies an outcome anywhere ("the search has
        # concluded") also cancels its own match of that event
        ph = [_expand(h) for h in pdf_info.get("hits") or [] if h["rule"] not in vetoed
              and not (_BY_ID[h["rule"]].get("pdf_block") and h["rule"] in blocks)]
        if ph:
            hits, by = hits + ph, "pdf"
    out = _resolve(hits, row, by)
    out["rules"] = sorted({h["rule"] for h in hits})
    return out


# ------------------------------------------------------------------ weight
# The exchanges' categories set the weight (Critical / Notable / Routine).
# These groups carry no news of their own and are weighted down (owner's
# decision, 21 Oct 2026; counts are 1 Sept - 16 Oct):
#   an exchange's price / volume query, or the reply   Critical -> Notable
#     (704 rows, 29% of Critical; a query about a news story stays Critical)
#   a creditors' committee meeting notice              Critical -> Notable (37)
#   a statement of deviation / monitoring agency report Notable -> Routine (57)
#     (unless it reports an actual deviation)
#   a daily buyback progress report                    Notable -> Routine (108)
_QUERY_LABELS = {"Exchange sought clarification", "Exchange queried price movement",
                 "Exchange queried volume spurt"}
_NEWS = re.compile(r"\b(news|media|article|report(ed|s)? (in|on|by)|rumou?r)", re.I)
_ACTUAL_DEVIATION = re.compile(r"(there (is|has been|was) (a )?(deviation|variation)|deviation of rs|"
                               r"deviations? (were |was |has been )?(observed|reported|noticed))", re.I)
_NO_DEVIATION = re.compile(r"\b(no|nil|not any|not)\b.{0,15}(deviation|variation)", re.I)


def weight(row, sev):
    """The weight shown for a filing whose exchange category gave `sev`."""
    lab = row.get("lab") or ""
    if lab in _QUERY_LABELS and sev == 3:
        # the company's own name is not news ("Coral Newsprints")
        t = _prep(norm((row.get("hl") or "") + " " + (row.get("subj") or "")), row)
        return 3 if _NEWS.search(t) else 2
    # owner's decision, 22 Dec 2026: an industry-wide bank strike notice is
    # Notable, not Critical (one union strike is filed by every bank)
    if sev == 3 and (_BANK_STRIKE.search(norm(filing_text(row)))
                     or (lab.startswith("Strike") and re.search(r"\bbank\b", row.get("co") or "", re.I)
                         and re.search(r"\bstrike", filing_text(row), re.I))):
        return 2
    if lab == "Creditors committee meeting called" and sev == 3:
        return 2
    if lab in ("Deviation in fund use", "Monitoring agency report") and sev == 2:
        t = filing_text(row)
        return 2 if (_ACTUAL_DEVIATION.search(t) and not _NO_DEVIATION.search(t)) else 1
    if lab == "Buyback in progress" and sev == 2:
        return 1
    # owner's decision, 5 Dec 2026 (16 Oct - 1 Dec: 42 and 55 filings):
    # NSE's routine takeover-code shareholding reports (Reg 10(5), 10(6), 29,
    # 31) and its "change in auditors" (mostly rotations; a resignation has
    # its own NSE category) are Notable, not Critical. An open offer stays
    # Critical, and so does an auditor change that says "resign".
    if lab == "Takeover disclosure" and sev == 3:
        return 3 if _OPEN_OFFER.search(row.get("hl") or "") else 2
    if lab == "Auditor change" and sev == 3:
        return 3 if _RESIGN.search((row.get("hl") or "") + " " + (row.get("subj") or "")) else 2
    return sev


_BANK_STRIKE = re.compile(r"united forum of bank unions|\bufbu\b|\baibea\b|\baiboc\b|all india (bank )?strike|bank strike|"
                          r"strike (notice )?(called|given|proposed|declared) by [^.|]{0,60}(bank|employees'?|officers'?) (unions?|associations?|federations?|confederation)")
_OPEN_OFFER = re.compile(r"open offer|public announcement|detailed public statement|letter of offer", re.I)
_RESIGN = re.compile(r"\bresign", re.I)


# Rules allowed to colour a row. Every other rule still names the event and
# still counts towards "conflicting signals", but leaves the row grey until it
# passes its own blind test (at least 95% right on fresh filings).
# Stage 1 (6 Oct 2026): only rules that were right every time in blind tests.
LIVE = {"AUD-RESIGN", "RATING-UP", "TAX-DEMAND", "FIRE",
        "PLEDGE-NEW", "PLEDGE-REL", "PLEDGE-PDF",
        # 39 of 41 right (95.1%) on fresh, blind-labelled July + August filings
        "COMMISSION",
        # rare: no wrong colour on any filing available; every firing is logged
        # (rare_rules_log.json) and the rule is switched off if one is wrong
        "BUYBACK-NEW", "ID-RESIGN-GOV",
        # Order win: 106/110 on fresh August filings; after the whole-word audit
        # every one of the 250 Sept 1 - Oct 6 greens was read by hand
        "ORDER-WIN",
        # quarterly results from BSE's figures (results.py): all 128 cases with
        # NSE data agreed; 50 of 50 hand-checked against the filing
        "RESULTS",
        # rare (21 Oct 2026, owner's decision): right on every filing since
        # 1 Sept once fixed, too few for a full blind test; every firing is
        # logged and the rule is switched off if one is wrong. The drug-regulator
        # and ruling rules colour from the filing's own text only (TEXT_ONLY).
        "RATING-DOWN", "SEARCH", "FRAUD", "DEFAULT", "DRUG-OK", "RULING-FAV",
        # rare (22 Dec 2026, owner's decision: Shalby): a suspension, closure
        # order or ban withdrawn, from the filing's own text; logged
        "SUSP-LIFTED"}
RARE = {"BUYBACK-NEW", "ID-RESIGN-GOV",
        "RATING-DOWN", "SEARCH", "FRAUD", "DEFAULT", "DRUG-OK", "RULING-FAV", "SUSP-LIFTED"}

# Labels the exchanges' categories gave that the filing's own text contradicts.
# The row keeps its category in "sub"/"cat"; only the tag shown changes.
RELABEL = {
    "TAX-DEMAND": "Tax / regulatory order", "REG-ORDER": "Tax / regulatory order",
    "COMPOUNDING": "Compounding / settlement",
    "SEBI-ACTION": "SEBI / exchange action", "RULING-FAV": "Ruling on a dispute",
    "RULING-MIXED": "Ruling on a dispute", "COURT-STEP": "Court / tribunal step",
    "NCLT-SCHEME": "NCLT step on a scheme",
}
_WRONG_LABEL = {
    "Order win": {"TAX-DEMAND", "REG-ORDER", "COMPOUNDING", "SEBI-ACTION", "RULING-FAV", "RULING-MIXED", "COURT-STEP"},
    "Order awarded": {"TAX-DEMAND", "REG-ORDER", "COMPOUNDING", "SEBI-ACTION", "RULING-FAV", "RULING-MIXED", "COURT-STEP"},
    "Insolvency / tribunal matter": {"NCLT-SCHEME", "COURT-STEP"},
    "Insolvency proceedings": {"NCLT-SCHEME"},
}


def better_label(row, rules):
    """The tag to show instead of a category label the text contradicts, or None."""
    bad = _WRONG_LABEL.get(row.get("lab"))
    if not bad:
        return None
    for r in rules:
        if r in bad:
            return RELABEL[r]
    return None


# Rules that colour a filing only when its own headline / text says so: their
# matches in PDFs were too often something else (a credit rating "reduced from
# Rs", "NAI" in a rating letter). PDF matches still count as a signal, so a
# ruling in the company's favour still cancels the demand it names.
TEXT_ONLY = {"DRUG-OK", "RULING-FAV"}


def _gate(out):
    """Stage switch: a rule not yet proven leaves the row grey, saying so."""
    if out["dir"] != "neutral" and out["rule"] not in LIVE:
        return dict(out, dir="neutral",
                    reason="%s: not coloured yet - this rule is still being tested" % out["event"])
    if out["dir"] != "neutral" and out["rule"] in TEXT_ONLY and out.get("by") == "pdf":
        return dict(out, dir="neutral",
                    reason="%s: only the PDF says so - coloured only when the filing's own text does"
                    % out["event"])
    return out


def _resolve(hits, row, by):
    return _gate(_resolve_all(hits, row, by))


def _resolve_all(hits, row, by):
    grey = {"dir": "neutral", "rule": None, "event": None, "text": None, "by": by}
    dom = [h for h in hits if h["dominant"]]
    if dom:
        h = dom[0]
        return dict(grey, rule=h["rule"], event=h["event"], text=h["phrase"],
                    reason="%s is not good or bad on its face" % h["event"])
    pos = [h for h in hits if h["dir"] > 0]
    neg = [h for h in hits if h["dir"] < 0]
    if [h for h in pos if h["rule"] == "RULING-FAV"] and neg and \
            all(h["rule"] == "TAX-DEMAND" and not h["lost"] for h in neg):
        neg = []      # an appeal won: the demand is only named as what was appealed
    if pos and neg:
        return dict(grey, rule="CONFLICT", event=None, text=None,
                    reason="conflicting signals: %s vs %s" % (pos[0]["event"], neg[0]["event"]))
    if not pos and not neg:
        if hits:
            h = hits[0]
            jc = h["rule"].startswith("JC-") or h["rule"] == "RATING-SAME"
            return dict(grey, rule=h["rule"], event=h["event"], text=h["phrase"],
                        reason=("%s: not coloured - how to colour this kind of filing is still to be decided" if jc
                                else "%s is not good or bad on its face") % h["event"])
        return dict(grey, reason="no specific phrase in the filing says this is good or bad news")
    h = (pos or neg)[0]
    d = "positive" if pos else "negative"
    old = _OLD.get(row.get("dc", row.get("dir")), 0)
    if old and old != (1 if pos else -1):
        return dict(grey, rule="CONFLICT", event=h["event"], text=h["phrase"],
                    reason="conflicting signals: the text says %s but the category says %s"
                    % (h["event"].lower(), "good news" if old > 0 else "bad news"))
    return {"dir": d, "rule": h["rule"], "event": h["event"], "text": h["phrase"],
            "reason": None, "by": h["src"] if h["src"] == "pdf" else "text"}


def pair_conflict(a, b):
    """BSE and NSE versions of one filing point opposite ways -> both grey."""
    da, db = _OLD.get(a.get("dir"), 0), _OLD.get(b.get("dir"), 0)
    return bool(da and db and da != db)


PAIR_CONFLICT = {"dir": "neutral", "rule": "CONFLICT", "event": None, "text": None,
                 "reason": "conflicting signals: the BSE and NSE versions point different ways",
                 "by": "text"}
