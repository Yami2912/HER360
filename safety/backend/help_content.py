"""
HER360 Safety F4 (Image-Abuse Shield) and the helpline directory: guided steps, rules only.

Every step cites its source and is marked needs_expert_review, as in Healthcare. The app never asks for, uploads
or stores an intimate image. Wording here is a draft for review by a lawyer / cyber-cell officer before release.
Checked on 10-11 Dec 2026; re-check before release, laws and numbers change.
"""
from __future__ import annotations

from typing import Dict, List, Optional

SOURCES = {
    "ncrp": "https://cybercrime.gov.in",
    "stopncii": "https://stopncii.org",
    "it_rules_2026": "https://business-standard.com/technology/tech-news/it-ministry-shortens-takedown-timelines-intermediaries-ai-content-rules-126021001625_1.html",
}

HELPLINES: List[Dict[str, str]] = [
    {"number": "112", "name": "Emergency Response Support System (police, fire, ambulance)"},
    {"number": "181", "name": "Women Helpline"},
    {"number": "1930", "name": "National Cyber Crime Helpline"},
    {"number": "1098", "name": "Childline (under 18)"},
]

_COMMON_FIRST = [
    {"key": "you_are_not_at_fault", "text": "This is not your fault. You do not have to deal with it alone.", "source": None},
    {"key": "do_not_pay", "text": "Do not pay or send more images. Paying rarely ends the threats.", "source": None},
    {"key": "keep_evidence", "text": "Keep evidence: screenshots of messages, the account name or number, links, dates. "
                                     "Do not delete the chat yet.", "source": None},
    {"key": "stop_contact", "text": "After saving evidence, stop replying and block the account.", "source": None},
]

_ADULT = [
    {"key": "report_ncrp", "text": "Report on the National Cyber Crime Reporting Portal or call 1930.", "source": "ncrp"},
    {"key": "report_platform", "text": "Report the post on the platform where it appeared. Since 20 Feb 2026, platforms "
                                       "in India must remove non-consensual intimate images within 2 hours of a complaint.",
     "source": "it_rules_2026"},
    {"key": "stopncii", "text": "If you are 18 or older, StopNCII.org can make a fingerprint (hash) of your image on your "
                                "own phone so partner platforms can block it. The image never leaves your phone.",
     "source": "stopncii"},
    {"key": "police_fir", "text": "You can also file a complaint at any police station; a Zero FIR can be filed regardless "
                                  "of where it happened.", "source": None},
]

_MINOR = [
    {"key": "tell_trusted_adult", "text": "Tell a parent, teacher or another adult you trust today.", "source": None},
    {"key": "report_ncrp_child", "text": "Report on the National Cyber Crime Reporting Portal (it has a section for "
                                         "crimes involving children) or call 1930. Childline is 1098.", "source": "ncrp"},
    {"key": "report_platform", "text": "Report the post on the platform where it appeared.", "source": None},
    {"key": "pocso_note", "text": "Images of anyone under 18 are treated very seriously under Indian law (POCSO Act). "
                                  "The police and platforms must act.", "source": None},
]


def image_abuse_steps(age: Optional[int]) -> Dict[str, object]:
    minor = age is not None and age < 18
    steps = _COMMON_FIRST + (_MINOR if minor else _ADULT)
    return {
        "audience": "minor" if minor else ("adult" if age is not None else "age_unknown_adult_steps_shown"),
        "steps": [dict(s, source_url=SOURCES.get(s["source"]) if s["source"] else None) for s in steps],
        "helplines": HELPLINES,
        "needs_expert_review": True,
        "never_upload_images": True,
    }


# ---------------------------------------------------------------------------------------------------------------
# F5 Report and legal help: what to do after harassment, by situation. Rules and fixed text only.
# Indian criminal law changed on 1 July 2024: the Bharatiya Nyaya Sanhita (BNS) replaced the IPC and the
# Bharatiya Nagarik Suraksha Sanhita (BNSS) replaced the CrPC. Section numbers below are drafts for expert review.
# Workplace cases hand over to Career's Feature B (POSH rights assistant), which holds the POSH provisions.
# ---------------------------------------------------------------------------------------------------------------
SOURCES.update({
    "bns": "https://www.mha.gov.in/en/commoncontent/new-criminal-laws",
    "shebox": "https://shebox.wcd.gov.in",
    "posh_act": "https://www.indiacode.nic.in/handle/123456789/2104",
    "pwdva": "https://www.indiacode.nic.in/handle/123456789/2021",
})

_EVIDENCE = {"key": "keep_evidence", "text": "Write down what happened, where and when, while you remember. Keep "
                                             "messages, call logs and screenshots, and note any witnesses.", "source": None}
_SAFE_FIRST = {"key": "safe_first", "text": "If you are in danger now, get to a safe place and call 112.", "source": None}

REPORT_GUIDES: Dict[str, Dict[str, object]] = {
    "street_harassment": {
        "title": "Harassment in a public place (comments, touching, following, flashing)",
        "steps": [_SAFE_FIRST, _EVIDENCE,
                  {"key": "fir_any_station", "text": "You can report at any police station. A 'Zero FIR' can be filed even "
                                                     "if it happened in another area; many states also take e-FIRs online.",
                   "source": "bns"},
                  {"key": "law", "text": "Sexual harassment, stalking, voyeurism and acts that insult or outrage a woman's "
                                         "modesty are offences under the Bharatiya Nyaya Sanhita, 2023.", "source": "bns"},
                  {"key": "helpline", "text": "Women Helpline 181 can guide you and connect you to local support.",
                   "source": None}],
    },
    "stalking": {
        "title": "Someone keeps following you or contacting you after you said no",
        "steps": [_SAFE_FIRST, _EVIDENCE,
                  {"key": "tell_someone", "text": "Tell a trusted person, and share your live location on walks "
                                                  "(Walk Me Home).", "source": None},
                  {"key": "fir_any_station", "text": "Stalking, in person or online, is an offence under the Bharatiya "
                                                     "Nyaya Sanhita. You can file an FIR (or Zero FIR) at any police station.",
                   "source": "bns"},
                  {"key": "online_part", "text": "For online stalking, also report on cybercrime.gov.in or call 1930.",
                   "source": "ncrp"}],
    },
    "workplace": {
        "title": "Sexual harassment at work, college internship or workplace visit",
        "steps": [_EVIDENCE,
                  {"key": "internal_committee", "text": "Complain in writing to your organisation's Internal Committee (IC), "
                                                        "normally within 3 months of the incident (it can be extended by 3 "
                                                        "more months for good reason).", "source": "posh_act"},
                  {"key": "local_committee", "text": "If the organisation has fewer than 10 workers, or the complaint is "
                                                     "against the employer, go to the district's Local Committee.",
                   "source": "posh_act"},
                  {"key": "shebox", "text": "You can also register a complaint on the government's SHe-Box portal.",
                   "source": "shebox"},
                  {"key": "criminal_too", "text": "A POSH complaint does not stop you from also filing a police complaint.",
                   "source": None}],
        "handoff": {"module": "career", "feature": "workplace_rights_rag",
                    "note": "Ask the Career module's workplace-rights assistant about your specific POSH questions."},
    },
    "cyber": {
        "title": "Online harassment, fake profiles, threats or blackmail",
        "steps": [_EVIDENCE,
                  {"key": "report_ncrp", "text": "Report on the National Cyber Crime Reporting Portal (cybercrime.gov.in) "
                                                 "or call 1930.", "source": "ncrp"},
                  {"key": "report_platform", "text": "Report the account on the platform and block it after saving evidence.",
                   "source": None},
                  {"key": "images", "text": "If intimate images are involved, open the Image-Abuse Shield steps.",
                   "source": None}],
        "handoff": {"module": "safety", "feature": "image_abuse_help", "note": "GET /safety/help/image-abuse"},
    },
    "domestic": {
        "title": "Violence or abuse at home (by a partner or family member)",
        "steps": [_SAFE_FIRST,
                  {"key": "helpline", "text": "Women Helpline 181 can connect you to a One Stop Centre for shelter, "
                                              "medical, legal and counselling help.", "source": None},
                  {"key": "pwdva", "text": "Under the Protection of Women from Domestic Violence Act, 2005 you can ask a "
                                           "Protection Officer or a magistrate for a protection order, residence and "
                                           "money for expenses.", "source": "pwdva"},
                  _EVIDENCE],
    },
}


def report_steps(kind: str, age: Optional[int] = None) -> Dict[str, object]:
    """Guided steps for one situation. Under-18s are pointed to Childline and a trusted adult first."""
    if kind not in REPORT_GUIDES:
        raise KeyError(kind)
    g = REPORT_GUIDES[kind]
    steps = list(g["steps"])
    if age is not None and age < 18:
        steps = [{"key": "tell_trusted_adult", "text": "Tell a parent, teacher or another adult you trust. Childline "
                                                       "(1098) helps anyone under 18.", "source": None}] + steps
    return {
        "situation": kind, "title": g["title"],
        "steps": [dict(s, source_url=SOURCES.get(s["source"]) if s["source"] else None) for s in steps],
        "handoff": g.get("handoff"),
        "helplines": HELPLINES,
        "needs_expert_review": True,
    }
# ---------------------------------------------------------------------------------------------------------------
# F4 Image-Abuse Shield — Pillar 1 (Smart Triage & Portal Guide) & Pillar 2 (Takedown Notice + NCRP Checklist)
# Zero image upload or storage. Deterministic rule-based templates marked needs_expert_review.
# ---------------------------------------------------------------------------------------------------------------
from typing import Any

SOURCES.update({
    "stopncii_case": "https://stopncii.org/create-your-case/",
    "google_ncii": "https://support.google.com/websearch/answer/16305143?hl=en",
    "instagram_help": "https://help.instagram.com/1769410010008691",
    "facebook_help": "https://www.facebook.com/help/contact/274459462613911",
    "youtube_help": "https://support.google.com/youtube/answer/2801895",
    "x_help": "https://help.x.com/en/forms/safety-and-sensitive-content/private-information",
    "whatsapp_help": "https://faq.whatsapp.com/1142481766359885",
    "telegram_abuse": "https://telegram.org/faq#q-there-39s-illegal-content-on-telegram-how-do-i-take-it-down",
})

PLATFORM_REPORTING: Dict[str, Dict[str, str]] = {
    "instagram": {
        "name": "Instagram",
        "report_url": SOURCES["instagram_help"],
        "how_to_report": "Tap the 3 dots on the post/profile -> Report -> Nudity or sexual activity -> Sharing private images.",
        "grievance_note": "If not removed quickly, escalate to Meta India Grievance Officer citing India IT Rules 2021 (amended Feb 2026) Rule 3(2)(b) 2-hour mandate.",
    },
    "facebook": {
        "name": "Facebook",
        "report_url": SOURCES["facebook_help"],
        "how_to_report": "Tap the 3 dots on the post -> Report post -> Nudity -> Sharing private images.",
        "grievance_note": "Escalate to Meta India Grievance Officer if not removed within 2 hours.",
    },
    "whatsapp": {
        "name": "WhatsApp",
        "report_url": SOURCES["whatsapp_help"],
        "how_to_report": "Take screenshots first (keep phone number visible), then open chat -> Contact info -> Report and Block.",
        "grievance_note": "WhatsApp chats are end-to-end encrypted; reporting sends the last 5 messages to WhatsApp moderation.",
    },
    "x": {
        "name": "X (Twitter)",
        "report_url": SOURCES["x_help"],
        "how_to_report": "Tap 3 dots on the post -> Report post -> Abuse & Harassment / Non-consensual nudity, and submit the Private Information form.",
        "grievance_note": "Save exact post URL and username before the account is deleted.",
    },
    "youtube": {
        "name": "YouTube",
        "report_url": SOURCES["youtube_help"],
        "how_to_report": "Click Report on the video -> Sexual content / Privacy complaint, and submit a YouTube privacy/NCII removal request.",
        "grievance_note": "Copy the exact video URL and channel ID before reporting.",
    },
    "telegram": {
        "name": "Telegram",
        "report_url": SOURCES["telegram_abuse"],
        "how_to_report": "Use in-app Report on the message/channel and email abuse@telegram.org with the public link or message details.",
        "grievance_note": "Save the username, channel link, and screenshots before blocking.",
    },
    "google_search": {
        "name": "Google Search",
        "report_url": SOURCES["google_ncii"],
        "how_to_report": "Click the 3 dots next to the search result/image -> Remove result -> It shows a sexual image of me (supports both real and fake/AI-generated intimate images).",
        "grievance_note": "Removing from Google Search hides it from search results; also report directly to the hosting website.",
    },
    "other": {
        "name": "Website / Other Platform",
        "report_url": SOURCES["ncrp"],
        "how_to_report": "Use the platform's Report/Abuse link and email its Grievance Officer; also submit the URL to Google Search removal and cybercrime.gov.in.",
        "grievance_note": "Keep full URLs and dated screenshots of every page where the image appears.",
    },
}

IT_RULES_2026_TIMELINES = [
    {
        "window": "Within 2 hours",
        "rule": "IT Rules 2021 (amended Feb 2026), Rule 3(2)(b) [draft — verify exact clause]",
        "applies_to": "Non-consensual intimate images, nudity, sexual acts, or morphed/AI deepfake impersonation reported by the individual.",
        "source_url": SOURCES["it_rules_2026"],
    },
    {
        "window": "Within 3 hours",
        "rule": "IT Rules 2021 (amended Feb 2026), Rule 3(1)(d) [draft — verify exact clause]",
        "applies_to": "Takedown orders issued by a court or authorised government agency.",
        "source_url": SOURCES["it_rules_2026"],
    },
]

NCRP_EVIDENCE_CHECKLIST: List[Dict[str, str]] = [
    {"item": "Profile & account IDs", "detail": "Exact username, profile URL, display name, and phone number (with country code) of the abuser."},
    {"item": "Threat / blackmail messages", "detail": "Full uncropped screenshots of chats showing date, time, and sender name/number. Do not delete the chat yet."},
    {"item": "Offending content URLs", "detail": "Copy exact web links to every post, reel, channel, or website where the image/video appeared."},
    {"item": "Payment / extortion details (if any)", "detail": "UPI ID, bank account number, QR code, or payment demand message (do NOT pay money)."},
    {"item": "Platform complaint ticket", "detail": "Screenshot or reference ID of the report you submitted to the platform and the timestamp (for the 2-hour takedown clock)."},
]


def _stopncii_guidance(age: Optional[int], has_original_copy: bool, situation: str) -> Dict[str, Any]:
    """StopNCII.org is strictly for 18+ users who possess the intimate image/video."""
    if age is not None and age < 18:
        return {
            "eligible": False,
            "reason": "StopNCII.org is only for people aged 18 or older. For under-18 cases, report immediately via cybercrime.gov.in (Women & Children section), 1930, Childline 1098, and a trusted adult.",
            "url": None,
            "steps": [],
        }

    if not has_original_copy:
        return {
            "eligible": False,
            "reason": "StopNCII.org needs you to select the intimate image/video on your own device to create a local hash. If you do not have a copy, focus on direct platform reporting, Google Search removal, and cybercrime.gov.in (1930).",
            "url": SOURCES["stopncii"],
            "steps": [],
        }

    notes = [
        "Confirm all criteria: you are 18+ now, were 18+ when taken, you are the person shown, and the content is nude/semi-nude/sexual (StopNCII accepts synthetic/AI-generated intimate images, but NOT the original non-intimate photo used to make a deepfake).",
        "Open StopNCII.org -> Create Your Case on your own phone/laptop (supports up to 20 files, max 500 MB).",
        "Select the file(s): the hash (digital fingerprint) is generated locally on your device — the image NEVER leaves your phone.",
        "Create a password (10+ characters) and immediately save BOTH your Case Number and Password safely — they cannot be reset or recovered if lost.",
        "Submit the hash so participating platforms can detect and block uploads; use your Case Number + Password anytime to check status or withdraw.",
    ]
    if situation == "morphed_deepfake":
        notes.insert(0, "Note for morphed/deepfake images: select ONLY the generated/morphed intimate image itself on StopNCII, not your normal everyday source photo.")

    return {
        "eligible": True,
        "reason": "You appear eligible to create an on-device hash case on StopNCII.org (verify all 5 criteria on the portal).",
        "url": SOURCES["stopncii_case"],
        "steps": notes,
    }


def f4_triage(
    age: Optional[int],
    situation: str,
    platform: str = "other",
    has_original_copy: bool = True,
) -> Dict[str, Any]:
    """Pillar 1: Situation-aware triage, StopNCII eligibility, IT Rules 2026 timelines, and direct platform links."""
    base = image_abuse_steps(age)
    minor = age is not None and age < 18
    plat_key = platform.lower() if platform.lower() in PLATFORM_REPORTING else "other"
    plat_info = PLATFORM_REPORTING[plat_key]

    situation_steps: List[Dict[str, Optional[str]]] = []
    if situation == "blackmail_threat":
        situation_steps.append({
            "key": "no_payment_rule",
            "text": "Do NOT pay money or send additional photos/videos. Save the extortion messages, UPI/phone numbers, and timestamps first.",
            "source_url": None,
        })
        if not minor and has_original_copy:
            situation_steps.append({
                "key": "proactive_hash",
                "text": "Because you have the file, you can proactively hash it on StopNCII.org now to help block it before it is posted on partner platforms.",
                "source_url": SOURCES["stopncii_case"],
            })
    elif situation == "leaked_online":
        situation_steps.append({
            "key": "urgent_platform_takedown",
            "text": f"Report immediately on {plat_info['name']} using their official reporting flow and note the exact time of complaint for India's 2-hour takedown rule.",
            "source_url": plat_info["report_url"],
        })
        situation_steps.append({
            "key": "deindex_google",
            "text": "If the link appears in Google Search, also submit Google's explicit image removal form.",
            "source_url": SOURCES["google_ncii"],
        })
    elif situation == "morphed_deepfake":
        situation_steps.append({
            "key": "deepfake_takedown",
            "text": f"Morphed and AI-generated intimate images are covered under India's Feb 2026 2-hour removal mandate and Google Search removal. Report immediately on {plat_info['name']}.",
            "source_url": plat_info["report_url"],
        })
        situation_steps.append({
            "key": "keep_fake_evidence",
            "text": "Save the fake post URL, account handle, and timestamp (do not forward the morphed image to others).",
            "source_url": None,
        })

    return {
        "audience": base["audience"],
        "situation": situation,
        "platform": plat_info,
        "immediate_priority_steps": situation_steps,
        "guided_steps": base["steps"],
        "stopncii_guide": _stopncii_guidance(age, has_original_copy, situation),
        "india_takedown_timelines": IT_RULES_2026_TIMELINES,
        "evidence_checklist": NCRP_EVIDENCE_CHECKLIST,
        "helplines": HELPLINES,
        "next_action_endpoint": "POST /safety/f4/takedown-notice",
        "needs_expert_review": True,
        "never_upload_images": True,
    }


def f4_takedown_notice(
    platform: str,
    situation: str,
    offending_url_or_handle: str,
    age: Optional[int] = None,
    incident_date: Optional[str] = None,
    complainant_label: str = "Affected Individual",
) -> Dict[str, Any]:
    """Pillar 2: Ready-to-send 2-hour takedown notice draft + NCRP filing checklist (no image upload)."""
    minor = age is not None and age < 18
    plat_key = platform.lower() if platform.lower() in PLATFORM_REPORTING else "other"
    plat_info = PLATFORM_REPORTING[plat_key]
    when = incident_date or "[Insert Date & Time IST]"

    nature_map = {
        "leaked_intimate": "non-consensual intimate image/video",
        "leaked_online": "non-consensual intimate image/video",
        "morphed_deepfake": "morphed / AI-generated non-consensual intimate impersonation content",
        "blackmail_threat": "non-consensual intimate content / online extortion material",
    }
    nature = nature_map.get(situation, "non-consensual intimate content")

    if minor:
        legal_refs = [
            "Protection of Children from Sexual Offences (POCSO) Act, 2012 (involves a minor under 18)",
            "Information Technology Act, 2000 — Section 67B (child sexual exploitation material) & Section 66E",
            "IT (Intermediary Guidelines and Digital Media Ethics Code) Rules, 2021 (as amended Feb 2026) — urgent mandatory removal",
        ]
    else:
        legal_refs = [
            "IT (Intermediary Guidelines and Digital Media Ethics Code) Rules, 2021 (as amended Feb 2026), Rule 3(2)(b) — mandatory removal within 2 hours of complaint",
            "Information Technology Act, 2000 — Sections 66E (privacy violation), 67 / 67A (obscene / sexually explicit transmission), and 66D (impersonation, if morphed/fake)",
            "Bharatiya Nyaya Sanhita (BNS), 2023 — applicable provisions on voyeurism, modesty, criminal intimidation/extortion [draft — verify sections with legal counsel]",
        ]

    subject = (
        f"URGENT: Request for Immediate Removal (Within 2 Hours) of {nature.title()} "
        f"under India IT Rules 2021 (Amended Feb 2026) — {plat_info['name']}"
    )

    body = (
        f"To,\n"
        f"The Grievance Officer / Trust & Safety Team,\n"
        f"{plat_info['name']}\n\n"
        f"Subject: {subject}\n\n"
        f"Dear Sir/Madam,\n\n"
        f"I am writing to formally request the immediate removal and disabling of access to {nature} "
        f"depicting me without my consent on your platform.\n\n"
        f"Incident Details:\n"
        f"- Platform: {plat_info['name']}\n"
        f"- Offending URL / Account Handle: {offending_url_or_handle}\n"
        f"- Date & Time Observed: {when}\n"
        f"- Involves Person Under 18: {'Yes (Urgent POCSO priority)' if minor else 'No / Adult'}\n\n"
        f"Applicable Indian Legal Framework (for your immediate compliance):\n"
        + "\n".join(f"- {ref}" for ref in legal_refs)
        + "\n\n"
        f"Under Rule 3(2)(b) of the Information Technology (Intermediary Guidelines and Digital Media Ethics Code) Rules, "
        f"2021 (as amended in February 2026), intermediaries in India are required to remove or disable access to non-consensual "
        f"intimate imagery and morphed/synthetically generated intimate impersonation within 2 hours of receiving a complaint. "
        f"Failure to act within statutory timelines may affect intermediary safe-harbour protection under Section 79 of the IT Act, 2000.\n\n"
        f"Requested Actions:\n"
        f"1. Immediately remove the offending content and block re-uploads.\n"
        f"2. Preserve relevant account/access logs as required by Indian law for Cyber Crime investigation (cybercrime.gov.in / 1930).\n"
        f"3. Send written confirmation and a complaint ticket/reference number.\n\n"
        f"Regards,\n"
        f"{complainant_label}\n"
        f"[Add your email / contact number if comfortable]\n"
    )

    return {
        "audience": "minor" if minor else ("adult" if age is not None else "age_unknown_adult_template_shown"),
        "platform": plat_info,
        "notice_subject": subject,
        "notice_body": body,
        "cited_provisions_draft": legal_refs,
        "ncrp_filing_checklist": NCRP_EVIDENCE_CHECKLIST,
        "official_portals": {
            "platform_report": plat_info["report_url"],
            "ncrp_portal": SOURCES["ncrp"],
            "google_search_removal": SOURCES["google_ncii"],
            "stopncii": None if minor else SOURCES["stopncii_case"],
        },
        "helplines": HELPLINES,
        "disclaimer": "Draft awareness template only — not formal legal advice. Verify exact section numbers with a lawyer or cyber-cell officer.",
        "needs_expert_review": True,
        "never_upload_images": True,
    }