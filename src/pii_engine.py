from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from .business_reply_context import business_answer_ranges, requested_business_field
from .config import ENTITY_KEYS, NAME_ENTITY_KEYS, get_settings
from .localized_name_questions import is_localized_name_non_answer, localized_name_request_type
from .name_gazetteer import corroborates_name_pair, is_known_given_name
from .name_suffixes import PERSON_SUFFIX_PATTERN, is_registered_suffixed_term
from .pii_vault import PIIVault


LOGGER = logging.getLogger(__name__)

EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_NUMBER_END = r"(?![\w–—-]|[.,][0-9])"
MEXICO_PHONE_SEPARATOR = r"[ \t]*[-.]?[ \t]*"
MEXICO_LOCAL_PHONE = (
    rf"(?:[2-9][0-9]{{9}}|(?:\([2-9][0-9]\)|[2-9][0-9]){MEXICO_PHONE_SEPARATOR}"
    rf"[0-9]{{4}}{MEXICO_PHONE_SEPARATOR}[0-9]{{4}}|"
    rf"(?:\([2-9][0-9]{{2}}\)|[2-9][0-9]{{2}}){MEXICO_PHONE_SEPARATOR}"
    rf"[0-9]{{3}}{MEXICO_PHONE_SEPARATOR}[0-9]{{4}})"
)
MEXICO_COUNTRY_AND_NUMBER = rf"52{MEXICO_PHONE_SEPARATOR}{MEXICO_LOCAL_PHONE}"
MEXICO_INTERNATIONAL_PHONE = rf"(?<![\w+])\+{MEXICO_COUNTRY_AND_NUMBER}{PHONE_NUMBER_END}"
MEXICO_COUNTRY_PHONE_RE = re.compile(rf"\+?{MEXICO_COUNTRY_AND_NUMBER}")
MEXICO_CONTEXT_PHONE = rf"(?:52{MEXICO_PHONE_SEPARATOR})?{MEXICO_LOCAL_PHONE}{PHONE_NUMBER_END}"
MEXICO_PHONE_REPLY_RE = re.compile(rf"\s*(?P<number>{MEXICO_CONTEXT_PHONE})[.!?]?\s*")
PHONE_NUMBER_QUESTION_RE = re.compile(
    r"\b(?:your|what)[ \t]+(?:phone|mobile|cell)[ \t]+number\b[^.!?\n]{0,80}\?",
    re.IGNORECASE,
)
MEXICO_LABELLED_PHONE_RE = re.compile(
    r"\b(?:phone(?:[ \t]+number)?|mobile(?:[ \t]+number)?|whatsapp|tel[eé]fono|call me at|text me at)"
    r"(?:[ \t]+(?:is|es)\b)?(?:[ \t]*[:=][ \t]*|[ \t]+)"
    rf"(?P<number>{MEXICO_CONTEXT_PHONE})",
    re.IGNORECASE,
)
PROPERTY_NUMBER_LABEL_RE = re.compile(
    r"\b(?:(?:property|listing)[ \t]+(?:id|reference)|mls(?:[ \t]+(?:id|number))?)"
    r"[ \t]*(?:[:=#][ \t]*)?$",
    re.IGNORECASE,
)
PHONE_LOCAL = r"(?:\(?\d{3}\)?[\s./\-+]*)\d{3}[\s./\-+]*\d{4}(?!\w)"
PHONE_RE = re.compile(rf"(?:{MEXICO_INTERNATIONAL_PHONE}|(?<!\w)(?:\+?\d{{1,3}}[\s./\-+]*)?{PHONE_LOCAL})")
DOLLAR_PRICE_PREFIX = r"(?<![\w$])(?:US\$|CA\$|MX\$|C\$|\$)[ \t]*"
BUDGET_PRICE_PREFIX = r"\bbudget(?:[ \t]+is\b)?(?:[ \t]*[:=][ \t]*|[ \t]+)"
COMMA_GROUPED_PRICE = r"[0-9]{1,3}(?:,[0-9]{3})+"
PRICE_SUFFIX = r"(?:\.[0-9]{1,2})?(?:[ \t]*[km])?"
# A spaced price can end before a local number, a + country code, or a NANP 1.
# Allowing any bare country code here could give the price's last group to the phone.
PHONE_AFTER_SPACED_PRICE = rf"(?:{MEXICO_INTERNATIONAL_PHONE}|(?:(?:\+\d{{1,3}}|1)[ \t./\-]*)?{PHONE_LOCAL})"
PRICE_AMOUNT_RE = re.compile(
    rf"(?:{DOLLAR_PRICE_PREFIX}|{BUDGET_PRICE_PREFIX})[0-9]{{1,3}}(?:[ \t]+[0-9]{{3}}){{1,2}}?"
    rf"{PRICE_SUFFIX}(?=[ \t]+{PHONE_AFTER_SPACED_PRICE})"
    rf"|(?:{DOLLAR_PRICE_PREFIX}(?:{COMMA_GROUPED_PRICE}|[0-9]+)|{BUDGET_PRICE_PREFIX}{COMMA_GROUPED_PRICE})"
    rf"{PRICE_SUFFIX}"
    r"(?=$|\s|[;:!?)]|[,.](?![0-9])|[-–—][ \t]*(?:[A-Z]{1,2})?\$)",
    re.IGNORECASE,
)
PROMPTED_UNUSUAL_PHONE_RE = re.compile(
    r"(?<!\d)(?P<area>[2-9]\d{2})[\s./\-]+(?P<middle>\d{4})[\s./\-]+(?P<tail>\d{3})(?!\d)"
)
PROMPTED_EN_DASH_PHONE_RE = re.compile(
    r"\s*(?P<number>[2-9][0-9]{2}(?:-[2-9][0-9]{2}–|–[2-9][0-9]{2}[-–])[0-9]{4})\s*"
)
BRAZIL_MOBILE_PATTERN = r"\+55[ \t]+[1-9][0-9][ \t]+9[0-9]{4}-[0-9]{4}"
WHATSAPP_BRAZIL_MOBILE_RE = re.compile(
    r"\bwhatsapp(?:[ \t]+(?:é|is)\b)?(?:[ \t]*[:=][ \t]*|[ \t]+)"
    rf"(?P<number>{BRAZIL_MOBILE_PATTERN}){PHONE_NUMBER_END}",
    re.IGNORECASE,
)
COMMON_CONSUMER_EMAIL_DOMAINS = {
    "aol.com",
    "gmail.com",
    "googlemail.com",
    "hotmail.com",
    "icloud.com",
    "live.com",
    "mac.com",
    "me.com",
    "msn.com",
    "outlook.com",
    "proton.me",
    "protonmail.com",
    "yahoo.ca",
    "yahoo.co.uk",
    "yahoo.com",
    "ymail.com",
}
SPACED_EMAIL_PREFIX_EXCLUSIONS = {
    "at",
    "email",
    "is",
    "mail",
    "me",
    "my",
    "the",
}
NAME_JOINER_CHARS = "'’‘`-"
NAME_WORD_PATTERN = rf"[^\W\d_]+(?:[{re.escape(NAME_JOINER_CHARS)}](?![sS]\b)[^\W\d_]+)*"
PROMPTED_EMAIL_DOMAIN_GAP_RE = re.compile(
    rf"\s*(?:{NAME_WORD_PATTERN}\.[ \t]+|"
    r"(?i:(?:my[ \t]+)?e-?mail(?:[ \t]+address)?(?:[ \t]+is[ \t]+|[ \t]*:[ \t]*)))?"
    r"(?P<email>(?P<local>[A-Za-z0-9][A-Za-z0-9._%+-]{0,63})@[ \t]+"
    r"(?P<domain>(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}))"
    r"[.!?]?\s*"
)
FORMER_OWNER_CONTEXT = r"\b(?:original|previous|prior|former|last|old)\s+(?:home\s*)?owners?"
PERSON_CLAUSE_END = r"(?=\s*(?:[.!?;](?!\w)|$))"
THIRD_PARTY_SHARED_SURNAME_RE = re.compile(
    rf"(?:\b(?:the|an?)\s+appraiser\s+for|\b(?:my|our)\s+(?:appraisal\s+)?clients\s+(?:are|were)"
    rf"|{FORMER_OWNER_CONTEXT}\s+(?:was|were))\s+"
    rf"(?P<first>{NAME_WORD_PATTERN})\s+(?:and|&)\s+"
    rf"(?P<second>{NAME_WORD_PATTERN})\s+(?P<surname>{NAME_WORD_PATTERN}){PERSON_CLAUSE_END}",
    re.IGNORECASE,
)
FORMER_OWNER_SURNAME_RE = re.compile(
    rf"{FORMER_OWNER_CONTEXT}\s+(?:was|were)\s+(?P<surname>{NAME_WORD_PATTERN}){PERSON_CLAUSE_END}",
    re.IGNORECASE,
)
BOUNDED_NAME_PAIR = rf"(?P<first>{NAME_WORD_PATTERN})[ \t]+(?P<last>{NAME_WORD_PATTERN})\b"
THIRD_PARTY_PERSON_CLAUSE_END = rf"(?:{PERSON_CLAUSE_END}|(?=[ \t]+(?:is|was|has|wants|needs|asked|would)\b))"
NAMED_BUYER_OR_CLIENT_RE = re.compile(
    rf"\b(?:(?:my|our)\s+buyer(?:[ \t]+(?:is|named))?|(?:my|our|the)\s+client[ \t]+(?:is|named)"
    rf"|the\s+buyer[ \t]+(?:is|named))[ \t]+"
    rf"{BOUNDED_NAME_PAIR}{THIRD_PARTY_PERSON_CLAUSE_END}",
    re.IGNORECASE,
)
LABELLED_BUYER_RE = re.compile(
    rf"(?:[.!?]+[ \t]*|\n[ \t]*)buyer[ \t]*:?[ \t]+{BOUNDED_NAME_PAIR}{PERSON_CLAUSE_END}",
    re.IGNORECASE,
)
REALTOR_RELATIONSHIP_RE = re.compile(
    rf"\b(?:my|our)\s+(?:realtor|real estate agent)(?:['’]s\s+name)?\s+(?:is|was|named)\s+"
    rf"{BOUNDED_NAME_PAIR}{THIRD_PARTY_PERSON_CLAUSE_END}",
    re.IGNORECASE,
)
REALTOR_NAME_REPLY_RE = re.compile(
    rf"^\s*{BOUNDED_NAME_PAIR}[ \t]+is[ \t]+(?:her|his|their)[ \t]+name\b",
    re.IGNORECASE,
)
THIRD_PARTY_FIRST_NAME_QUESTION_RE = re.compile(
    r"\b(?:what(?:['’]s|\s+is)|(?:can|could|would)\s+you\s+(?:share|provide))\s+"
    r"(?:their|his|her|(?:your|the)\s+(?:buyer|client|realtor)['’]s)\s+first\s+name\b[^.!?]{0,80}\?\s*$",
    re.IGNORECASE,
)
THIRD_PARTY_GIVEN_NAMES_RE = re.compile(
    rf"^\s*(?P<first>{NAME_WORD_PATTERN})\s+(?:and|&)\s+(?P<second>{NAME_WORD_PATTERN})\s*[.!?]?\s*$",
    re.IGNORECASE,
)
THIRD_PARTY_SINGLE_GIVEN_NAME_RE = re.compile(rf"^\s*(?P<first>{NAME_WORD_PATTERN})\s*[.!?]?\s*$")
THIRD_PARTY_REGISTRATION_RE = re.compile(
    r"\b(?:register|book)\s+(?:them|your\s+(?:buyer|client)|the\s+(?:buyer|client))\b",
    re.IGNORECASE,
)
THIRD_PARTY_CONTACT_REPLY_RE = re.compile(
    rf"\b(?:reach|contact)\s+them\s+(?:is|by)\s+(?:email|phone)[.!?]\s+"
    rf"{BOUNDED_NAME_PAIR}(?=[ \t]*,[ \t]*(?:{EMAIL_RE.pattern}|{PHONE_RE.pattern}|<(?:em|ph)_\d+>))",
    re.IGNORECASE,
)
MIXED_BUYER_VISITOR_INTRO_RE = re.compile(
    r"^\s*(?:i\s+am|i['’]m|my\s+name\s+is)\s+(?!(?:the|a|your)\s+buyer\b)",
    re.IGNORECASE,
)
PHONE_REPLY_SIGNATURE_RE = re.compile(
    rf"(?:[.!?][ \t]+|\n[ \t]*){BOUNDED_NAME_PAIR}[ \t,;:]+{PHONE_RE.pattern}"
)
EMAIL_THEN_NAME_CLAUSE_RE = re.compile(
    rf"^\s*(?P<email>{EMAIL_RE.pattern})[ \t]+{BOUNDED_NAME_PAIR}"
    r"[ \t]*[,;][ \t]*(?:i (?:am|was)|we (?:are|were)|i['’]m|we['’]re)"
    r"[ \t]+(?:building|interested|looking|moving|planning|considering)\b",
    re.IGNORECASE,
)
BROKERAGE_SIGNOFF_NAME_RE = re.compile(
    rf"(?:[-–—]{{1,2}}[ \t]+|\n[ \t]*){BOUNDED_NAME_PAIR}[ \t]*,[ \t]*"
    r"[^,.!?\n]{0,75}\b(?:realtors?|realty|real estate|brokerage)\b"
    r"[^,.!?\n]{0,40}[.!]?\s*$",
    re.IGNORECASE,
)
BROKERAGE_PHONE_SIGNOFF_RE = re.compile(
    rf"(?:[.!?]+[ \t]*|\n[ \t]*){BOUNDED_NAME_PAIR}[ \t,;:]+(?:{PHONE_RE.pattern}|<ph_\d+>)"
    r"[ \t,;:]+[^,.!?\n]{0,75}\b(?:realty|real estate|brokerage|realtors?)\b"
    r"[^,.!?\n]{0,40}[.!]?\s*$",
    re.IGNORECASE,
)
SIGNATURE_PHONE = rf"(?:{PHONE_RE.pattern}|<ph_\d+>)"
SIGNATURE_EMAIL = rf"(?i:{EMAIL_RE.pattern}|<em_\d+>)"
FIRST_NAME_REPLY_WITH_LABELLED_EMAIL_RE = re.compile(
    rf"\s*(?P<first>{NAME_WORD_PATTERN}|<fn_\d+>)[ \t]+(?P<last>{NAME_WORD_PATTERN})"
    rf"(?:[ \t]*[,;][ \t]*|[ \t]+)(?i:(?:and[ \t]+)?my[ \t]+e-?mail(?:[ \t]+address)?[ \t]+is)"
    rf"[ \t]+(?P<email>{SIGNATURE_EMAIL})[.!]?\s*",
)
CONTACT_PROVISION_OFFER_RE = re.compile(
    r"\b(?:would you like|do you want|want me to)\b[^.!?\n]{0,140}"
    r"\b(?:by|via) (?:text|e-?mail|phone)\b[^.!?\n]{0,60}\?"
    r"|\b(?:what(?:['’]s| is) your|(?:can|could|would) you (?:please )?(?:share|provide) (?:your )?)"
    r" *(?:phone number|e-?mail(?: address)?)\s*\?",
    re.IGNORECASE,
)
CONTACT_PROVISION_COURTESY_RE = re.compile(r"^\s*(?:please|thanks|thank you)\b[\s,.:;!?]+", re.IGNORECASE)
CONTACT_PROVISION_SEPARATOR = r"[\s,;:–—-]+"
CONTACT_PROVISION_VALUE = rf"(?:{SIGNATURE_PHONE}|{SIGNATURE_EMAIL})"
CONTACT_CORRECTION_FIRST_NAME_RE = re.compile(
    rf"\s*(?:sorry|correction)\b(?:[ \t]*[,:.!][ \t]*|[ \t]+)"
    rf"(?:(?:please[ \t]+)?use[ \t]+|my[ \t]+(?:phone number|number|e-?mail(?: address)?)[ \t]+is[ \t]+)?"
    rf"(?P<contact>{CONTACT_PROVISION_VALUE})(?:[ \t]+[-–—][ \t]*|[ \t]*[-–—,:;][ \t]+)"
    rf"(?P<name>{NAME_WORD_PATTERN})[.!?]?\s*",
    re.IGNORECASE,
)
CONTACT_PROVISION_VALUES = (
    rf"(?P<contact>{CONTACT_PROVISION_VALUE})"
    rf"(?:{CONTACT_PROVISION_SEPARATOR}(?P<alternate>{CONTACT_PROVISION_VALUE}))?"
)
CONTACT_PROVISION_PATTERNS = (
    re.compile(rf"\s*{BOUNDED_NAME_PAIR}{CONTACT_PROVISION_SEPARATOR}{CONTACT_PROVISION_VALUES}[.!]?\s*"),
    re.compile(rf"\s*{CONTACT_PROVISION_VALUES}{CONTACT_PROVISION_SEPARATOR}{BOUNDED_NAME_PAIR}[.!]?\s*"),
    re.compile(
        rf"\s*(?P<contact>{CONTACT_PROVISION_VALUE}){CONTACT_PROVISION_SEPARATOR}"
        rf"{BOUNDED_NAME_PAIR}{CONTACT_PROVISION_SEPARATOR}(?P<alternate>{CONTACT_PROVISION_VALUE})[.!]?\s*"
    ),
    re.compile(
        rf"\s*{BOUNDED_NAME_PAIR}[ \t,]+(?i:and my (?:phone )?number is)[ \t]+"
        rf"(?P<contact>{SIGNATURE_PHONE})[.!]?\s*"
    ),
)
PHONE_THEN_SIGNATURE_RE = re.compile(
    rf"^\s*(?P<contact>{SIGNATURE_PHONE})[ \t]*(?:\.{{3}}|…)[ \t]*"
    rf"{BOUNDED_NAME_PAIR}[.!?]?\s*$",
)
PHONE_PREFERENCE_SIGNATURE_RE = re.compile(
    rf"^\s*(?P<contact>{SIGNATURE_PHONE})[ \t]+or[ \t]+text"
    rf"(?:[ \t]+(?:message|instead))?[ \t]*\([ \t]*{BOUNDED_NAME_PAIR}\)?[.!?]?\s*$",
    re.IGNORECASE,
)
LABELLED_PHONE_SIGNATURE_RE = re.compile(
    rf"^\s*phone[ \t]*[-–—:][ \t]*{BOUNDED_NAME_PAIR}[ \t]*[-–—,:][ \t]*"
    rf"(?P<contact>{SIGNATURE_PHONE})[.!?]?\s*$",
    re.IGNORECASE,
)
# A recognizable mailing line establishes a signature boundary without producing
# an address redaction span.
MAILING_LINE_SIGNATURE_RE = re.compile(
    rf"(?:[.!?][ \t]+|\n[ \t]*){BOUNDED_NAME_PAIR}[ \t]*,[ \t]*\d{{1,6}}[ \t]+"
    rf"(?:{NAME_WORD_PATTERN}[ \t]+){{1,5}}"
    r"(?:street|st|avenue|ave|road|rd|drive|dr|way|lane|ln|court|ct|boulevard|blvd|circle|cir)"
    rf"\.?[ \t]*,[ \t]*(?:{NAME_WORD_PATTERN}[ \t]+){{0,3}}{NAME_WORD_PATTERN}"
    rf"[ \t]*,[ \t]*[a-z]{{2}}(?:[ \t]+\d{{5}}(?:-\d{{4}})?)?\.[ \t]+"
    rf"(?P<contact>{SIGNATURE_PHONE})(?=[ \t.,;!?]|$)",
    re.IGNORECASE,
)
CLOSING_EMAIL_SIGNATURE_RE = re.compile(
    rf"\b(?i:best|regards|kind regards|sincerely),[ \t\n]+{BOUNDED_NAME_PAIR}[ \t]+"
    rf"(?:(?P<affiliation>{NAME_WORD_PATTERN}(?:[ \t]+{NAME_WORD_PATTERN}){{0,3}})[ \t]+)?"
    rf"(?P<contact>{SIGNATURE_EMAIL})(?=[ \t\n.,;!?]|$)",
)
AFFILIATED_VISITOR_SIGNATURE_RE = re.compile(
    rf"^\s*{BOUNDED_NAME_PAIR}[ \t]+with[ \t]+"
    rf"(?P<affiliation>{NAME_WORD_PATTERN}(?:[ \t]+{NAME_WORD_PATTERN}){{1,3}})\.[ \t]+"
    r"(?:do|can|could|would)[ \t]+you\b[^?!\n]{0,100}"
    r"\b(?:model|floor plan|layout|home|lot)\b[^?!\n]{0,65}\?",
    re.IGNORECASE,
)
_SIGNATURE_NON_PERSON_ENDINGS = frozenset({
    "creek", "estates", "grove", "heights", "hills", "lake", "park", "pointe", "ridge", "trails", "village",
    "realty", "realtors", "brokerage",
})
_BOUNDED_CONTACT_SIGNATURE_PATTERNS = (
    MAILING_LINE_SIGNATURE_RE, CLOSING_EMAIL_SIGNATURE_RE, AFFILIATED_VISITOR_SIGNATURE_RE,
)
_PROMPTED_PHONE_SIGNATURE_PATTERNS = (
    PHONE_THEN_SIGNATURE_RE, PHONE_PREFERENCE_SIGNATURE_RE, LABELLED_PHONE_SIGNATURE_RE,
)
CONTRACTED_NAME_PREFIX_RE = re.compile(r"^\s*(?:my\s+)?name['’]s\s+", re.IGNORECASE)
WEAK_NAME_INTRO_PATTERN = r"(?:i\s+am|i'm|this\s+is)"
WEAK_NAME_INTRO_BEFORE_VALUE_RE = re.compile(rf"\b{WEAK_NAME_INTRO_PATTERN}\s+$", re.IGNORECASE)
NAME_INTRO_RE = re.compile(
    rf"\b(?P<cue>(?:my\s+)?name['’]s|my\s+n(?:ame|amie|ae|me)s?(?:\s+is)?|{WEAK_NAME_INTRO_PATTERN})\s+"
    rf"(?P<candidate>{NAME_WORD_PATTERN}(?:\s+{NAME_WORD_PATTERN}){{0,4}})",
    re.IGNORECASE,
)
NAME_ADDITIVE_TOO_RE = re.compile(r"(?<=\S)[ \t]+too(?=\s*(?:[,.!?;:]|$)|[ \t]+(?i:and|but)\b)")
OPENING_GREETING_CONTEXT_RE = re.compile(
    r"<opening_greeting_context\b[^>]*>.*?</opening_greeting_context>",
    re.IGNORECASE | re.DOTALL,
)
CASUAL_IM_NAME_INTRO_RE = re.compile(
    rf"(?P<prefix>\b(?:(?:hi|hello|hey)\b[\s,!.]*){{1,4}})"
    rf"(?P<cue>i\s*m|im)\s+(?P<name>{NAME_WORD_PATTERN})\b"
    r"(?P<tail>\s+(?:how\s+are\s+you|nice\s+to\s+meet\s+you|thanks?|thank\s+you)\b)?",
    re.IGNORECASE | re.UNICODE,
)
CASUAL_HERE_NAME_INTRO_RE = re.compile(
    rf"^\s*(?i:hi|hello|hey),\s*(?P<name>{NAME_WORD_PATTERN})\s+(?i:here)\s*[.!]?\s*$"
)
OPENING_GREETING_PATTERN = r"(?:hi|hello|hey)(?:[,.!][ \t]*|[ \t]+)"
OPENING_NAME_PATTERN = rf"(?P<name>{NAME_WORD_PATTERN}(?:[ \t]+{NAME_WORD_PATTERN})?)"
OPENING_NAME_BOUNDARY = r"(?=[ \t]*(?:[.!?,](?:\s|$)|[\r\n]|$))"
OPENING_IM_NAME_RE = re.compile(
    rf"\A\s*(?:{OPENING_GREETING_PATTERN})?(?:i['’]m|i am)[ \t]+{OPENING_NAME_PATTERN}{OPENING_NAME_BOUNDARY}",
    re.IGNORECASE,
)
OPENING_ITS_HERE_NAME_RE = re.compile(
    rf"\A\s*{OPENING_GREETING_PATTERN}(?:it['’]s[ \t]+)?{OPENING_NAME_PATTERN}[ \t]+here{OPENING_NAME_BOUNDARY}",
    re.IGNORECASE,
)
NAME_REPLY_RE = re.compile(r"^\s*[A-Z][A-Za-z'\-]*(?:\s+[A-Z][A-Za-z'\-]*){0,4}[.!?]?\s*$")
PROMPTED_APOLOGY_NAME_RE = re.compile(
    rf"^\s*sorry\s*[.,!]\s+(?P<name>{NAME_WORD_PATTERN}(?:\s+{NAME_WORD_PATTERN})?)\s*[.!?]?\s*$",
    re.IGNORECASE | re.UNICODE,
)
CHANNEL_NAME_PREFIX_RE = re.compile(r"^\s*(?P<channel>phone|email)\s*[-–—:]\s*", re.I)
ACKNOWLEDGEMENT_PREFIX_RE = re.compile(
    r"^\s*(?:yes|yeah|yep|yup|sure|ok|okay)\b(?:\s*[,.;:!?]+\s*|\s*[-–—]\s*|\s+)",
    re.IGNORECASE | re.UNICODE,
)
CONTACT_DIRECTIVE_PREFIX_RE = re.compile(
    r"^\s*(?:please\s+)?(?:have|get|ask|tell|make)\s+"
    r"(?:her|him|them|someone|somebody|anyone|anybody|"
    r"(?:those|these)\s+(?:guys|people|folks)|"
    r"(?:(?:the|your|our|a|an)\s+)?(?:sales\s+)?"
    r"(?:team|salesperson|salespeople|representative|rep|consultant|agent|person|manager)|"
    r"one\s+of\s+(?:the|your|our)\s+(?:salespeople|representatives|reps|consultants|agents|team))\b",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_NAME_EXPLANATION_TAIL_RE = re.compile(
    r"^\s*(?:[,.;:!?-]\s*)?(?:(?:just\s+)?like\b|same\s+as\b|as\s+in\b|as\s+(?:the|a|an)\b)",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_FIRST_NAME_CONTACT_PREF_TAIL_RE = re.compile(
    r"^\s*[.!?]\s+"
    r"(?:(?:you|u)\s+can\s+)?"
    r"(?:(?:please\s+)?(?:text|txt|phone|message|msg|call|email|e-mail)\s+me\b|"
    r"(?:reach|contact)\s+me\b|"
    r"(?:send|shoot)\s+me\s+(?:a\s+)?(?:text|txt|message|msg|email|e-mail)\b)",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_LAST_NAME_PROSE_TAIL_RE = re.compile(
    r"^\s*(?:[,.;:!?-]\s*)?(?:could|can|please|just|i|and)\b",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_LAST_NAME_SENTENCE_TAIL_RE = re.compile(
    r"^\s*[.!?]\s+(?:we|i|my|our|also)\b",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_LAST_NAME_COURTESY_TAIL_RE = re.compile(
    r"^\s*[.!?]\s+(?:with\s+thanks|thanks|thank\s+you)\b",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_LAST_NAME_FOLLOWUP_RE = re.compile(
    r"^\s+(?:(?:thanks|thank\s+you)\s*[.!]?\s*$"
    r"|will\s+they\s+answer\b[^,.!?]{1,100},\s*(?:what|when|how)\b)",
    re.IGNORECASE,
)
PROMPTED_FIRST_NAME_REALTOR_TAIL_RE = re.compile(
    r"^\s*[-–—]\s*realtor\s+with\s+(?=[^\W\d_])",
    re.IGNORECASE,
)
PROMPTED_NAME_POSSESSIVE_SUFFIX_RE = re.compile(r"^\s*['’‘`]s\b", re.IGNORECASE | re.UNICODE)
NAME_CORRECTION_NEGATIVE_CONTACT_TAIL_RE = re.compile(
    r"^\s+(?:and\s+)?(?:no|nope|nah|none|not\s+(?:now|yet|right\s+now))"
    r"(?:\s+(?:email|e-mail|thanks?|thank\s+you))?\s*[.!?]*\s*$",
    re.IGNORECASE | re.UNICODE,
)
CONFIRMED_NAME_PHONE_FOLLOWUP_RE = re.compile(
    r"[!,] you['’]re all set(?: on our (?:end|side))?\. "
    r"would you (?:also )?(?:like to )?add a phone number\b[^?.!]{0,180}\?",
    re.IGNORECASE,
)
PROMPTED_LAST_AFTER_BOUND_FIRST_RE = re.compile(
    rf"\s*(?:(?:thanks|thank[ \t]+you)[,.!][ \t]+)?"
    rf"(?P<anchor><fn_[0-9]+>|{NAME_WORD_PATTERN})[ \t]+"
    rf"(?P<name>{NAME_WORD_PATTERN})[.!]?\s*",
    re.IGNORECASE,
)
PROMPTED_FIRST_BEFORE_BOUND_LAST_RE = re.compile(
    rf"\s*(?P<name>{NAME_WORD_PATTERN})[ \t]+and[ \t]+(?:my[ \t]+)?last[ \t]+name[ \t]+is[ \t]+"
    rf"(?P<anchor><ln_[0-9]+>|{NAME_WORD_PATTERN})[.!]?\s*",
    re.IGNORECASE,
)
BOUND_LAST_CORRECTION_RE = re.compile(
    rf"\s*sorry[,]?[ \t]+it(?:['’]?s|[ \t]+is)[ \t]+"
    rf"(?P<anchor><ln_[0-9]+>|{NAME_WORD_PATTERN})[ \t]+"
    rf"(?P<name>{NAME_WORD_PATTERN})[.!]?\s*",
    re.IGNORECASE,
)
PROMPTED_LAST_NAME_GRATITUDE_RE = re.compile(
    rf"^\s*(?P<prefix>thank\s+you|thanks|thx|ty|thankyou|thank)\b"
    rf"(?:(?:\s*[,.;:!?-]\s*)|\s+)(?P<name>{NAME_WORD_PATTERN})\b",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_LAST_NAME_AFTER_THANKS_RE = re.compile(
    rf"^\s*(?:thank\s+you|thanks)[.!]\s+it(?:['’]s|\s+is)\s+"
    rf"(?P<name>{NAME_WORD_PATTERN})\s*[.!?]?\s*$",
    re.IGNORECASE,
)
PROMPTED_FIRST_NAME_APPRECIATION_TAIL_RE = re.compile(
    r"^(?:\s*[,.;!]\s+(?:thanks|thank\s+you)\s+for\b"
    r"|(?:[ \t]*[,.;!]?[ \t]+)(?:thanks|thank[ \t]+you|please|works for me)[.!]?\s*$)",
    re.IGNORECASE,
)
PROMPTED_FIRST_NAME_COURTESY_REPLY_RE = re.compile(
    rf"\s*(?:(?:thanks|thank[ \t]+you)[ \t]*[,.;!][ \t]+(?P<thanked>{NAME_WORD_PATTERN})"
    rf"|please[ \t]+put[ \t]+(?P<selected>{NAME_WORD_PATTERN})[ \t]+down)[.!]?\s*",
    re.IGNORECASE,
)
PROMPTED_SURNAME_SCHEDULING_REPLY_RE = re.compile(
    r"\s*(?:(?:thanks|thank[ \t]+you)[,.!][ \t]+)?"
    r"(?:tomorrow|later)(?:[ \t]*[,;]?[ \t]+please)?[.!?]?\s*", re.IGNORECASE,
)
PROMPTED_NAME_WITH_SUFFIX_RE = re.compile(
    rf"\s*(?P<first>{NAME_WORD_PATTERN})[ \t]+(?:(?P<middle>{NAME_WORD_PATTERN})[ \t]+)?"
    rf"(?P<surname>(?P<last>{NAME_WORD_PATTERN})(?:[ \t]*,[ \t]*|[ \t]+)(?i:{PERSON_SUFFIX_PATTERN}))"
    r"[.!]?\s*",
)
PROMPTED_FULL_NAME_INVENTORY_REQUEST_TAIL_RE = re.compile(
    r"^\s+(?:request|inquiry|looking)\s+for\s+(?:all|any)\s+"
    r"(?:[a-z-]+\s+){0,5}(?:lots\s+available|available\s+lots)\s*[.!?]?\s*$",
    re.IGNORECASE,
)
PROMPTED_LAST_NAME_COURTESY_CONTINUATION_RE = re.compile(
    r"^\s*(?:thank\s+you|thanks|thx|ty|thankyou|thank)\b"
    r"(?:(?:\s*[,.;:!?-]\s*)|\s+)"
    r"(?:(?:so\s+)?very\s+much|so\s+much)\b",
    re.IGNORECASE | re.UNICODE,
)
COORDINATED_NAME_RE = re.compile(
    r"\b([A-Z][A-Za-z'\-]*)\s+(?:and|&)\s+([A-Za-z][A-Za-z'\-]*)\s+([A-Z][A-Za-z'\-]*)\b"
)
COORDINATED_FULL_NAMES_RE = re.compile(
    r"\b(?P<first1>[A-Z][A-Za-z'\-]*)\s+(?P<last1>[A-Z][A-Za-z'\-]*)\s+"
    r"(?:and|&)\s+"
    r"(?P<first2>[A-Z][A-Za-z'\-]*)\s+(?P<last2>[A-Z][A-Za-z'\-]*)\b"
)
RELATED_PERSON_FULL_NAME_RE = re.compile(
    rf"(?i:\bmy\s+(?:wife|husband|spouse|partner)\s*,?\s*)"
    rf"(?P<first>(?=[A-Z]){NAME_WORD_PATTERN})\s+"
    rf"(?P<last>(?=[A-Z]){NAME_WORD_PATTERN})\b",
    re.UNICODE,
)
THIS_IS_NAME_WITH_CONTEXT_RE = re.compile(
    r"\bthis\s+is\s+(?P<first>[A-Za-z][A-Za-z'\-]*)\s+"
    r"(?P<last>[A-Za-z][A-Za-z'\-]*)\s+(?:with|from|at)\b",
    re.IGNORECASE,
)
TOKEN_RE = re.compile(r"<([^<>]+)>")
VAULT_TOKEN_RE = re.compile(r"^<(?P<entity>[a-z0-9]+)_\d+>$")
NAME_LABELLED_REPLY_RE = re.compile(
    r"^\s*(?P<name>[A-Za-z][A-Za-z'\-]*)\s+"
    r"(?P<label>last\s+name|surname|family\s+name|first\s+name)\b",
    re.IGNORECASE,
)
NAME_LABELLED_REPLY_ALT_RE = re.compile(
    r"^\s*(?P<label>last\s*name|lastname|surname|family\s+name|first\s*name)\s*(?::|\-|\bis\b)\s*"
    r"(?P<name>[A-Za-z][A-Za-z'\-]*)\b",
    re.IGNORECASE,
)
LAST_NAME_LABELLED_REPLY_SPACE_RE = re.compile(
    r"^\s*(?P<label>last\s*name|lastname|surname|family\s+name)\s+(?P<name>[A-Za-z][A-Za-z'\-]*)\b",
    re.IGNORECASE,
)
INLINE_LAST_NAME_IS_RE = re.compile(
    rf"\b(?:last\s*name|lastname|surname|family\s+name)\s+is\s+(?P<name>{NAME_WORD_PATTERN})\b",
    re.IGNORECASE | re.UNICODE,
)
CONFIRMED_EMAIL_SURNAME_REPLY_RE = re.compile(
    r"^\s*(?:correct\s+email|(?:the\s+)?email\s+(?:is\s+)?(?:correct|right))"
    r"(?:\s*[,.;!]\s*|\s+)(?:my\s+)?"
    r"(?P<label>last\s*name|lastname|surname|family\s+name)\s+"
    rf"(?P<name>{NAME_WORD_PATTERN})\s*[.!?,]*\s*$",
    re.IGNORECASE | re.UNICODE,
)
REVERSED_NAME_LABEL_RE = re.compile(
    rf"\b(?P<name>{NAME_WORD_PATTERN}(?:\s+[^\W\d_]\.?)?(?:\s+{NAME_WORD_PATTERN})?)\s+"
    r"is\s+(?:my\s+|the\s+)?(?P<label>first\s*name|last\s*name|lastname|surname|family\s+name|full\s+name|name)\b",
    re.IGNORECASE | re.UNICODE,
)
KEYED_NAME_VALUE_RE = re.compile(
    r"\b(?P<label>(?:your\s+)?name(?:\s*\(\s*first\s*(?:and|&)\s*last\s*\))?|names|first\s*name|last\s*name|lastname)"
    r"\s*(?::|\-|\bis\b)\s*"
    # Do not consume 'and last' (or another field label) as part of this value.
    rf"(?P<value>{NAME_WORD_PATTERN}(?:\s+"
    r"(?!(?:and\s+)?(?:my\s+)?(?:first\s*name|last\s*name|lastname|surname|family\s+name)\b)"
    rf"{NAME_WORD_PATTERN}){{0,2}})",
    re.IGNORECASE,
)
REALTOR_PAIR_INTRO_RE = re.compile(
    rf"^\s*(?P<f1>{NAME_WORD_PATTERN})\s+(?P<l1>{NAME_WORD_PATTERN})\s*,\s*"
    rf"(?P<f2>{NAME_WORD_PATTERN})\s+(?P<l2>{NAME_WORD_PATTERN})\s*,\s*"
    r"(?P<cue>realtor(?:s)?|agent(?:s)?|broker(?:s)?)\b",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_NAME_CALLBACK_TAIL_RE = re.compile(
    r"^(?:\s+|\s*[,.;:!?]\s*)please\s+(?:have|ask)\s+"
    r"(?:someone|the\s+team|a\s+team\s+member)\s+(?:to\s+)?"
    r"(?:reach\s+out\s+to\s+me|call\s+me|contact\s+me)\s*[.!?]*\s*$",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_NAME_PROFESSIONAL_TAIL_RE = re.compile(
    r"^\s*,\s*(?:realtor|agent|broker)\b"
    r"(?:\s*,?\s*(?:[A-Z]\.?\s*)?\d[\d.\- ]*)?\s*[.!?]?\s*$",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_NAME_ALIAS_RE = re.compile(
    rf"^\s*(?P<first>{NAME_WORD_PATTERN})\s*"
    rf"(?:\((?P<paren>{NAME_WORD_PATTERN})\)|[-–—]\s*(?:(?:short\s+for\s+|nickname\s+)(?P<dash_phrase>{NAME_WORD_PATTERN})|(?P<dash>{NAME_WORD_PATTERN})))",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_FULL_NAME_PREFERRED_RE = re.compile(
    rf"\s*(?P<first>{NAME_WORD_PATTERN})(?:[ \t]+(?P<middle>{NAME_WORD_PATTERN}))?"
    rf"[ \t]+(?P<last>{NAME_WORD_PATTERN})[ \t]*(?:[-–—]{{1,2}}|[,.])[ \t]*"
    rf"i[ \t]+go[ \t]+by[ \t]+(?P<preferred>{NAME_WORD_PATTERN})[.!]?\s*",
    re.IGNORECASE,
)
EXPLICIT_MIDDLE_NAME_RE = re.compile(
    rf"(?:^|[.!?;\n])[ \t]*(?:my[ \t]+middle[ \t]+name[ \t]+is[ \t]+(?P<after>{NAME_WORD_PATTERN})"
    rf"|(?P<before>{NAME_WORD_PATTERN})[ \t]+is[ \t]+my[ \t]+middle[ \t]+name)(?=[ \t]*(?:[.!?;\n]|$))",
    re.IGNORECASE,
)
PREFERRED_NAME_AFTER_MIDDLE_RE = re.compile(
    rf"[ \t]*[.!?;\n]\s*(?:please[ \t]+)?call[ \t]+me[ \t]+(?P<preferred>{NAME_WORD_PATTERN})[.!]?\s*\Z",
    re.IGNORECASE,
)
PROMPTED_FIRST_NAME_TWO_PERSON_RE = re.compile(
    rf"^\s*(?P<f1>{NAME_WORD_PATTERN})\s+(?P<l1>{NAME_WORD_PATTERN})"
    rf"(?:[ \t]+(?P<suffix1>{PERSON_SUFFIX_PATTERN})\b\.?)?"
    r"\s*(?P<sep>&|\+|and)\s+"
    rf"(?P<f2>{NAME_WORD_PATTERN})\s+(?P<l2>{NAME_WORD_PATTERN})\b"
    rf"(?:[ \t]+(?P<suffix2>{PERSON_SUFFIX_PATTERN})\b)?",
    re.IGNORECASE | re.UNICODE,
)
PROMPTED_INITIAL_FULL_NAME_RE = re.compile(
    rf"^\s*(?P<first>{NAME_WORD_PATTERN})\s+(?P<middle>[^\W\d_])\.?\s+(?P<last>{NAME_WORD_PATTERN})\b",
    re.UNICODE,
)
SIGNATURE_TAIL_NAME_RE = re.compile(
    rf"[?.!]\s+(?P<first>{NAME_WORD_PATTERN})\s+(?P<last>{NAME_WORD_PATTERN})"
    r"(?P<tail>(?:\s+[A-Za-z0-9][A-Za-z0-9'\-]*){1,6})\s*$",
    re.IGNORECASE | re.UNICODE,
)
SIGNATURE_DELIMITED_NAME_RE = re.compile(
    rf"(?P<delimiter>[.!?]|[-–—]|\()"
    rf"\s*(?P<first>{NAME_WORD_PATTERN})"
    rf"(?:\s+(?P<middle>[^\W\d_])\.?)?"
    rf"\s+(?P<last>{NAME_WORD_PATTERN})"
    rf"(?P<closing>\))?\s*$",
    re.UNICODE,
)
CLOSING_SIGNATURE_NAME_RE = re.compile(
    rf"\b(?P<closing>thank\s+you|thanks|regards|sincerely|best)\s*,\s*"
    rf"(?P<first>{NAME_WORD_PATTERN})"
    rf"(?:\s+(?P<middle>[^\W\d_])\.?)?"
    rf"\s+(?P<last>{NAME_WORD_PATTERN})\s*$",
    re.IGNORECASE | re.UNICODE,
)
SIGNATURE_BROKERAGE_CUES = {
    "realtor",
    "realtors",
    "realty",
    "broker",
    "brokers",
    "brokerage",
    "c21",
    "century",
    "keller",
    "williams",
    "kw",
    "judge",
    "fite",
}
SIGNATURE_CONTEXT_CUES = (
    "good morning",
    "good afternoon",
    "good evening",
    "thank you",
    "thanks",
    "please",
    "confirm",
    "confirmed",
    "received",
    "receipt",
    "request",
    "question",
    "submitted",
    "follow up",
    "follow-up",
    "i ",
    " i'",
    "my ",
    " me ",
)
ASSISTANT_NAME_GREETINGS = {"hello", "hi", "hey"}
DEFAULT_ASSISTANT_NAME_WORDS = {"mia", "ava", "aurora", "blossom"}
HARDCODED_NON_NAME_PHRASES = {
    "blossom ai",
    "move in ready",
}
NAME_NOISE_WORDS = {
    "and",
    "or",
    "but",
    "my",
    "email",
    "mail",
    "phone",
    "number",
    "contact",
    "is",
    "at",
    "with",
    "from",
    "via",
}
NAME_CONTEXT_CUES = (
    "name's",
    "name’s",
    "my name is",
    "my namie is",
    "my names",
    "my nae is",
    "my nme is",
    "name is",
    "first name",
    "last name",
    "i am",
    "i'm",
    "this is",
    "call me",
)
ASSISTANT_NAME_REQUEST_CUES = (
    "what is your name",
    "what's your name",
    "your first name",
    "first name",
    "your last name",
    "last name",
    "full name",
    "may i have your name",
    "can i have your name",
    "share your name",
    "grab your name",
    "get your name",
    "have your name",
    "name please",
    "who am i speaking with",
    "what should i call you",
)
ASSISTANT_FIRST_NAME_REQUEST_CUES = (
    "first name",
    "your first name",
    "what is your first name",
    "what's your first name",
    "first and last name",
    "first & last name",
)
FIRST_NAME_SELECTION_ASK_RE = re.compile(
    r"\bwhich (?:first )?name (?:should (?:i|we|(?:the|our) team)|would you like (?:me|us) to)"
    r" use(?: for you)?\s*[:?,]"
    r"|\bi (?:just |still )?need (?:a|your) first name\b",
    re.IGNORECASE,
)
FIRST_NAME_SELECTION_REPLY_RE = re.compile(
    rf"\s*(?:(?P<selection>(?:please[ \t]+)?use)[ \t]+)?(?P<name>{NAME_WORD_PATTERN})[.!]?\s*",
    re.IGNORECASE,
)
ASSISTANT_LAST_NAME_REQUEST_CUES = (
    "last name",
    "your last name",
    "what is your last name",
    "what's your last name",
    "surname",
    "family name",
)
ASSISTANT_FULL_NAME_REQUEST_CUES = (
    "full name",
    "your full name",
    "what is your full name",
    "what's your full name",
    "first and last name",
    "first & last name",
)
ASSISTANT_CONTACT_REQUEST_CUES = (
    "your contact info",
    "your contact information",
    "grab your contact info",
    "can i grab your contact info",
    "can i get your contact info",
    "share your contact info",
    "what can i use to reach you",
    "what should i use to reach you",
    "best way to reach you",
    "email or phone",
    "email or phone number",
    "name and phone",
    "name and best contact",
    "name and best contact info",
    "what's your name and best contact info",
    "what is your name and best contact info",
)
ASSISTANT_FIRST_ALREADY_CAPTURED_CUES = (
    "have your first name",
    "got your first name",
    "i have your first name",
    "your first name on file",
)
ASSISTANT_PLAN_CONTEXT_CUES = (
    "floor plan",
    "floor plans",
    "plan interests",
    "what floor plan",
    "which floor plan",
    "specific plan",
    "specific plans",
    "compare plans",
    "compare specific plans",
    "explore other plans",
    "available plans",
)
ASSISTANT_LOCATION_CONTEXT_CUES = (
    "which community",
    "what community",
    "which area",
    "what area",
    "which city",
    "what city",
    "location",
    "communities",
    "community",
    "relocating",
    "nearby",
    "where are you looking",
    "show you what we're building nearby",
)
COMMUNITY_MANAGER_CONTACT_OFFER_RE = re.compile(
    r"\b(?:collect|gather|get|take|share|provide) (?:your )?contact (?:info(?:rmation)?|details) "
    r"(?:so(?: that)?|for|with) (?:the|our|your) community (?:sales )?manager\b",
)
ASSISTANT_PLACE_REPLY_CONTEXT_CUES = (
    "available homes",
    "move-in-ready",
    "move in ready",
    "patio homes",
    "specific price point",
    "service area",
    "community",
    "communities",
    "location",
    "area",
)
FLOOR_PLAN_CODE_TOKENS = {
    "fe",
    "se",
    "ce",
    "i",
    "ii",
    "iii",
    "iv",
    "v",
    "vi",
    "vii",
    "viii",
    "ix",
    "x",
    "xi",
    "xii",
    "io",
}
COORDINATED_NAME_CONTEXT_CUES = (
    "client",
    "clients",
    "buyer",
    "buyers",
    "customer",
    "customers",
    "spouse",
    "spouses",
    "partner",
    "partners",
)
NON_USER_CONTACT_LOOKUP_PREFIXES = (
    "email address for ",
    "e-mail address for ",
    "email for ",
    "phone number for ",
    "whose number ",
    "whose phone ",
    "who's number ",
    "who's phone ",
    "what number ",
    "what phone ",
    "contact info for ",
    "contact information for ",
    "contact for ",
)
NAME_PREFIX_EXCLUSIONS = {
    "in",
    "on",
    "at",
    "from",
    "to",
    "for",
    "with",
    "by",
    "of",
    "the",
    "a",
    "an",
    "near",
    "around",
    "close",
    "outside",
    "under",
}
NON_NAME_SINGLE_WORDS = {
    "cancel",
    "stop",
    "start",
    "help",
    "unsubscribe",
    "yes",
    "no",
    "we",
    "you",
    "i",
    "me",
    "my",
    "our",
    "ours",
    "us",
    "your",
    "yours",
    "their",
    "them",
    "they",
    "it",
    "its",
    "this",
    "that",
    "these",
    "those",
    "hello",
    "hi",
    "hey",
    "thanks",
    "thank",
    "also",
    "need",
    "needs",
    "and",
    "ok",
    "okay",
    "sure",
    "please",
    "pending",
    "either",
    "good",
    "list",
    "realtor",
    "agent",
    "office",
    "sale",
    "sales",
    "incentive",
    "incentives",
    "incentves",
    "warranty",
    "prices",
    "pricing",
    "tour",
    "homes",
    "home",
    "email",
    "e-mail",
    "phone",
    "text",
    "call",
    "near",
    "around",
    "close",
    "outside",
    "under",
    "for",
    "already",
    "local",
    "ready",
    "talking",
    "working",
    "service",
    "property",
    "taxes",
    "homeowners",
    "insurance",
    "insureance",
    "condo",
    "condos",
    "townhome",
    "townhomes",
    "house",
    "houses",
    "here",
    "is",
    "can",
    "why",
    "if",
    "just",
    "great",
    "like",
    "fine",
    "monday",
    "va",
    "veteran",
    "vet",
    "military",
    "senior",
    "sorry",
    "teacher",
    "typo",
    "doctor",
    "nurse",
    "would",
}
LEADING_NAME_CONTACT_BRIDGE_WORDS = {
    "at",
    "call",
    "cel",
    "cell",
    "contact",
    "e",
    "email",
    "mail",
    "mobile",
    "no",
    "number",
    "ph",
    "phone",
    "tel",
    "telephone",
    "text",
}
NON_NAME_MULTIWORD_COMPONENTS = {
    "agent",
    "realtor",
    "office",
    "basement",
    "bath",
    "baths",
    "homes",
    "home",
    "hills",
    "heights",
    "creek",
    "city",
    "village",
    "community",
    "communities",
    "street",
    "terrace",
    "st",
    "road",
    "rd",
    "avenue",
    "ave",
    "drive",
    "dr",
    "way",
    "park",
    "lot",
    "plan",
    "sale",
    "sales",
    "pricing",
    "tours",
    "tour",
    "availability",
    "hoa",
    "property",
    "tax",
    "taxes",
    "finished",
    "finish",
    "garage",
    "garages",
    "homeowner",
    "homeowners",
    "insurance",
    "insureance",
    "kitchen",
    "loft",
    "main",
    "master",
    "primary",
    "elevation",
    "suite",
    "unfinished",
    "bedroom",
    "bedrooms",
    "bathroom",
    "bathrooms",
    "county",
}
NON_NAME_PHRASE_HINTS = {
    "local",
    "provide",
    "provides",
    "providing",
    "service",
    "services",
    "work",
    "works",
    "working",
    "offer",
    "offering",
    "complimentary",
    "cleaning",
    "community",
    "communities",
    "bid",
    "talking",
    "already",
    "local",
    "property",
    "taxes",
    "homeowners",
    "insurance",
    "insureance",
}
WEAK_NAME_INTRO_NON_NAME_STARTS = {
    "a",
    "an",
    "the",
    "just",
    "already",
    "currently",
    "still",
    "talking",
    "working",
    "looking",
    "wasting",
    "searching",
    "interested",
    "local",
    "here",
    "calling",
    "texting",
    "emailing",
    "wondering",
    "checking",
    "trying",
    "doing",
    "limiting",
    "available",
    "asking",
    "following",
    "for",
    "with",
    "about",
    "told",
    "not",
    "sure",
}
GEO_DIRECTION_WORDS = {
    "north",
    "northern",
    "south",
    "southern",
    "east",
    "eastern",
    "west",
    "western",
    "northeast",
    "northwest",
    "southeast",
    "southwest",
}
LOCATION_CUE_PHRASES = (
    "location",
    "pricing",
    "price",
    "incentives",
    "floor plan",
    "floor plans",
    "plans",
    "move in ready",
    "move-in ready",
    "touring",
    "tour",
    "available homes",
    "near",
    "around",
    "close to",
    "just outside",
    "outside",
    "north of",
    "south of",
    "east of",
    "west of",
    "northeast of",
    "northwest of",
    "southeast of",
    "southwest of",
)
PROMPTED_NAME_REPLY_NON_NAME_STARTERS = {
    "correction",
    "when",
    "why",
    "what",
    "where",
    "who",
    "how",
    "can",
    "could",
    "would",
    "will",
    "should",
    "do",
    "does",
    "did",
    "is",
    "are",
}
CONTACT_CHANNEL_LABEL_WORDS = {
    "cell",
    "mobile",
    "phone",
    "text",
    "call",
    "number",
    "tel",
    "telephone",
}
PORTUGUESE_CHANNEL_CHOICE_RE = re.compile(
    r"\s*(?:vamos[ \t]+ent[ãa]o[ \t]+)?por[ \t]+(?:whatsapp|e-?mail|emqil)\b",
    re.IGNORECASE,
)
CONTACT_CHANNEL_QUESTION_RE = re.compile(
    r"\b(?:(?:por|pelo|by|via)[ \t]+(?:e-?mail|whatsapp|texto|telefone|text|phone)"
    r"|(?:preferred|best)[ \t]+(?:contact method|way to reach))\b[^?\n]*\?",
    re.IGNORECASE,
)
CONTACT_PARENTHETICAL_QUALIFIER_WORDS = CONTACT_CHANNEL_LABEL_WORDS | {
    "calling",
    "email",
    "e-mail",
    "messaging",
    "sms",
    "texting",
}
PROMPTED_NAME_REFERENTIAL_REPLIES = {
    "same name",
}
_US_STATE_ABBRS = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
    "DC",
}
_CA_PROV_ABBRS = {
    "BC", "AB", "SK", "MN", "MB", "ON", "QC", "NL", "NB", "NS", "PE",
    "PEI", "YK", "NU", "NT", "NWT"
}
GEO_REGION_ABBREVIATIONS = {abbr.lower() for abbr in _US_STATE_ABBRS | _CA_PROV_ABBRS}
GEO_REGION_PHRASES = {
    "alabama",
    "alaska",
    "alberta",
    "arizona",
    "arkansas",
    "british columbia",
    "california",
    "colorado",
    "connecticut",
    "delaware",
    "district of columbia",
    "florida",
    "georgia",
    "hawaii",
    "idaho",
    "illinois",
    "indiana",
    "iowa",
    "kansas",
    "kentucky",
    "louisiana",
    "maine",
    "manitoba",
    "maryland",
    "massachusetts",
    "michigan",
    "minnesota",
    "mississippi",
    "missouri",
    "montana",
    "nebraska",
    "nevada",
    "new brunswick",
    "new hampshire",
    "new jersey",
    "jersey",
    "new mexico",
    "new york",
    "newfoundland",
    "newfoundland and labrador",
    "north carolina",
    "the carolinas",
    "north dakota",
    "northwest territories",
    "nova scotia",
    "nunavut",
    "ohio",
    "oklahoma",
    "ontario",
    "oregon",
    "pennsylvania",
    "penn state",
    "prince edward island",
    "quebec",
    "rhode island",
    "saskatchewan",
    "south carolina",
    "south dakota",
    "the dakotas",
    "tennessee",
    "texas",
    "utah",
    "vermont",
    "virginia",
    "washington",
    "west virginia",
    "wisconsin",
    "wyoming",
    "yukon",
}
BUSINESS_NAME_KEYWORDS = {
    "company",
    "companies",
    "corporation",
    "corporations",
    "corporate",
    "corp",
    "co",
    "inc",
    "incorporated",
    "llc",
    "limited",
    "ltd",
    "plc",
    "group",
    "team",
    "crew",
    "services",
    "service",
    "janitorial",
    "sanitation",
    "bins",
    "cleaning",
    "framing",
    "siding",
    "roofing",
    "contracting",
    "contractors",
    "mechanical",
    "plumbing",
    "heating",
    "cooling",
    "appliances",
    "landscaping",
    "construction",
    "builders",
    "homes",
    "profile",
    "profiles",
}
ALIAS_TO_ENTITY = {
    "first": "fn",
    "first_name": "fn",
    "firstname": "fn",
    "fn": "fn",
    "middle_name_1": "mn1",
    "middle1": "mn1",
    "mn1": "mn1",
    "middle_name_2": "mn2",
    "middle2": "mn2",
    "mn2": "mn2",
    "last": "ln",
    "last_name": "ln",
    "lastname": "ln",
    "ln": "ln",
    "email": "em",
    "e-mail": "em",
    "em": "em",
    "phone": "ph",
    "phone_number": "ph",
    "mobile": "ph",
    "ph": "ph",
}
NAME_ALIASES = {"name", "full_name", "person", "customer_name"}


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    entity_key: str
    value: str
    prefer_latest: bool = False


@dataclass(frozen=True)
class RedactionResult:
    redacted_text: str
    replacements: dict[str, str]
    active_profile: int


@dataclass(frozen=True)
class RehydrationResult:
    clean_text: str
    repaired_text: str
    repaired_placeholders: bool


class PIIEngine:
    """Detect PII with built-in rules and assign deterministic placeholder tokens."""

    def __init__(self) -> None:
        settings = get_settings()
        self._configured_non_name_terms = self._load_non_name_terms(
            csv_terms=settings.non_name_terms,
            json_path=settings.non_name_terms_json_path,
        )

    def redact(
        self,
        text: str,
        vault: PIIVault,
        previous_assistant_message: str | None = None,
        non_name_allowlist: list[str] | tuple[str, ...] | None = None,
        pending_name_fields: list[str] | tuple[str, ...] | None = None,
    ) -> RedactionResult:
        spans = self._collect_spans(
            text,
            vault=vault,
            previous_assistant_message=previous_assistant_message,
            non_name_allowlist=non_name_allowlist,
            pending_name_fields=pending_name_fields,
        )
        if not spans:
            return RedactionResult(
                redacted_text=text,
                replacements={},
                active_profile=vault.current_profile,
            )

        ordered_spans = self._non_overlapping_spans(spans, len(text))
        chunks: list[str] = []
        replacements: dict[str, str] = {}
        cursor = 0

        for span in ordered_spans:
            chunks.append(text[cursor : span.start])
            replacement, found_values = self._placeholder_for_span(span, vault)
            chunks.append(replacement)
            replacements.update(found_values)
            cursor = span.end

        chunks.append(text[cursor:])

        return RedactionResult(
            redacted_text="".join(chunks),
            replacements=replacements,
            active_profile=vault.current_profile,
        )

    def rehydrate(self, text: str, vault: PIIVault) -> RehydrationResult:
        repaired_text = self.repair_placeholders(text, vault)
        clean_text = repaired_text

        for token, value in sorted(vault.items().items(), key=lambda pair: len(pair[0]), reverse=True):
            clean_text = clean_text.replace(token, value)

        return RehydrationResult(
            clean_text=clean_text,
            repaired_text=repaired_text,
            repaired_placeholders=(repaired_text != text),
        )

    def repair_placeholders(self, text: str, vault: PIIVault) -> str:
        def _replace(match: re.Match[str]) -> str:
            raw_content = match.group(1).strip().lower()
            original_token = f"<{match.group(1)}>"

            if vault.has_token(original_token):
                return original_token

            compact_match = re.fullmatch(r"(fn|mn1|mn2|ln|em|ph|pn_?)(\d+)", raw_content)
            if compact_match:
                entity = compact_match.group(1).rstrip("_")
                candidate = f"<{entity}_{compact_match.group(2)}>"
                if vault.has_token(candidate):
                    return candidate

            indexed_match = re.fullmatch(r"([a-z_\-]+)_?(\d+)", raw_content)
            if indexed_match:
                entity = ALIAS_TO_ENTITY.get(indexed_match.group(1))
                if entity:
                    candidate = f"<{entity}_{indexed_match.group(2)}>"
                    if vault.has_token(candidate):
                        return candidate

            if raw_content in NAME_ALIASES:
                fn_token = vault.latest_token_for_entity("fn")
                ln_token = vault.latest_token_for_entity("ln")
                if fn_token and ln_token:
                    return f"{fn_token} {ln_token}"
                if fn_token:
                    return fn_token
                return original_token

            entity = ALIAS_TO_ENTITY.get(raw_content)
            if entity:
                latest = vault.latest_token_for_entity(entity)
                if latest:
                    return latest

            return original_token

        return TOKEN_RE.sub(_replace, text)

    def _collect_spans(
        self,
        text: str,
        vault: PIIVault | None = None,
        previous_assistant_message: str | None = None,
        non_name_allowlist: list[str] | tuple[str, ...] | None = None,
        pending_name_fields: list[str] | tuple[str, ...] | None = None,
    ) -> list[Span]:
        spans: list[Span] = []
        runtime_non_name_terms = set(self._configured_non_name_terms)
        runtime_non_name_terms.update(self._normalize_non_name_terms(non_name_allowlist))
        business_field = requested_business_field(previous_assistant_message)
        third_party_question = bool(THIRD_PARTY_FIRST_NAME_QUESTION_RE.search(previous_assistant_message or ""))
        assistant_name_request_type = (
            None if business_field or third_party_question else self._assistant_name_request_type(previous_assistant_message)
        )
        direct_first_name_request = assistant_name_request_type == "first"
        localized_request = None
        if assistant_name_request_type is None and not third_party_question:
            if not business_field:
                localized_request = localized_name_request_type(previous_assistant_message)
            assistant_name_request_type = self._pending_name_request_type(
                text,
                pending_name_fields=pending_name_fields,
                non_name_terms=runtime_non_name_terms,
            ) or localized_request
        assistant_requests_name = not third_party_question and bool(
            assistant_name_request_type
            or (business_field is None and self._assistant_has_explicit_name_request(previous_assistant_message))
        )
        suppress_name_detection = self._should_suppress_name_detection(
            text=text,
            previous_assistant_message=previous_assistant_message,
            assistant_name_request_type=assistant_name_request_type,
            non_name_terms=runtime_non_name_terms,
        )

        if localized_request and (
            is_localized_name_non_answer(text)
            or self._normalize_text_phrase(text) in runtime_non_name_terms
        ):
            suppress_name_detection = True

        spans.extend(self._detect_explicit_middle_name_spans(text, runtime_non_name_terms))
        if assistant_name_request_type == "first" and not suppress_name_detection:
            selection = FIRST_NAME_SELECTION_REPLY_RE.fullmatch(text)
            if selection:
                value = selection["name"]
                normalized = self._normalize_text_phrase(value)
                if (
                    not self._is_blocked_name_token(value.casefold())
                    and value.casefold() not in PROMPTED_NAME_REPLY_NON_NAME_STARTERS
                    and normalized not in runtime_non_name_terms
                    and (
                        not selection["selection"] or is_known_given_name(value)
                        or (vault is not None and any(
                            token.startswith(("<fn_", "<ln_")) and stored.casefold() == value.casefold()
                            for token, stored in vault.items().items()
                        ))
                    )
                ):
                    # A direct first-name answer outranks an older surname binding for the same text.
                    spans.append(Span(*selection.span("name"), "fn", value))

        if vault is not None:
            spans.extend(
                self._detect_repeat_value_spans(
                    text,
                    vault,
                    non_name_terms=runtime_non_name_terms,
                    suppress_name_entities=suppress_name_detection,
                )
            )
        spans.extend(self._detect_email_phone_spans_regex(text, previous_assistant_message))
        spaced_email_spans = self._detect_prompted_spaced_email_spans(text, previous_assistant_message)
        spans.extend(spaced_email_spans)
        spans.extend(self._detect_prompted_unusual_phone_spans(text, previous_assistant_message))
        inferred_start = len(spans)
        if direct_first_name_request and not suppress_name_detection:
            spans.extend(self._detect_contact_correction_first_name(text, vault, spans, runtime_non_name_terms))
            spans.extend(self._detect_first_name_reply_with_labelled_email(text, vault, spans, runtime_non_name_terms))
        spans.extend(self._detect_opening_name_spans(text, runtime_non_name_terms))
        third_party_spans = self._detect_third_party_name_spans(
            text, previous_assistant_message, runtime_non_name_terms, third_party_question=third_party_question,
        )

        if not suppress_name_detection:
            spans.extend(self._detect_channel_labelled_name_spans(text, runtime_non_name_terms))
            spans.extend(self._detect_contact_provision_name_spans(
                text, previous_assistant_message, runtime_non_name_terms, vault,
            ))
            spans.extend(self._detect_leading_name_with_contact_spans(text, non_name_terms=runtime_non_name_terms))
            spans.extend(
                self._detect_contact_then_name_spans(
                    text,
                    non_name_terms=runtime_non_name_terms,
                    request_type=assistant_name_request_type,
                )
            )
            spans.extend(self._detect_contact_with_parenthetical_name_spans(text, non_name_terms=runtime_non_name_terms))
            spans.extend(self._detect_signature_tail_name_spans(text, non_name_terms=runtime_non_name_terms))
            spans.extend(
                self._detect_corroborated_signature_spans(
                    text, previous_assistant_message, runtime_non_name_terms,
                    vault=vault, mixed_roles=bool(third_party_spans),
                )
            )
            spans.extend(self._detect_closing_signature_name_spans(text, non_name_terms=runtime_non_name_terms))
            spans.extend(self._detect_terminal_signature_name_spans(text, non_name_terms=runtime_non_name_terms))
            spans.extend(self._detect_realtor_pair_intro_spans(text, non_name_terms=runtime_non_name_terms))
            spans.extend(self._detect_affirmative_name_contact_spans(text, non_name_terms=runtime_non_name_terms))
            if vault is not None:
                spans.extend(self._detect_bound_name_reply_spans(
                    text, vault, assistant_name_request_type, previous_assistant_message, runtime_non_name_terms,
                ))
                spans.extend(
                    self._detect_name_correction_spans(
                        text, vault, previous_assistant_message, non_name_terms=runtime_non_name_terms,
                    )
                )
            spans.extend(
                self._detect_prompted_name_reply_spans(
                    text,
                    vault=vault,
                    request_type=assistant_name_request_type,
                    non_name_terms=runtime_non_name_terms,
                    spaced_email_spans=spaced_email_spans,
                )
            )
            spans.extend(self._detect_keyed_name_value_spans(text, non_name_terms=runtime_non_name_terms))
            spans.extend(self._detect_name_labelled_reply_spans(text, non_name_terms=runtime_non_name_terms))

            spans.extend(
                self._detect_name_spans_heuristic(
                    text,
                    assistant_requests_name=assistant_requests_name,
                    non_name_terms=runtime_non_name_terms,
                )
            )

        business_ranges = business_answer_ranges(text, business_field)
        if business_ranges:
            # Existing scoped replacements and all contact-channel detection stay
            # active. Only newly inferred name spans inside business values drop.
            spans = spans[:inferred_start] + [
                span
                for span in spans[inferred_start:]
                if (span.entity_key != 'name' and span.entity_key not in NAME_ENTITY_KEYS)
                or not any(start <= span.start and span.end <= end for start, end in business_ranges)
            ]
        if third_party_spans:
            spans = [
                span for span in spans
                if (span.entity_key != "name" and span.entity_key not in NAME_ENTITY_KEYS)
                or not any(
                    span.start < person.end and person.start < span.end for person in third_party_spans
                )
            ]
            spans.extend(third_party_spans)
        return self._filter_internal_context_spans(text, spans)

    @staticmethod
    def _filter_internal_context_spans(text: str, spans: list[Span]) -> list[Span]:
        if not spans:
            return spans
        suppressed_ranges = [(match.start(), match.end()) for match in OPENING_GREETING_CONTEXT_RE.finditer(text or "")]
        if not suppressed_ranges:
            return spans
        filtered: list[Span] = []
        for span in spans:
            if any(span.start >= start and span.end <= end for start, end in suppressed_ranges):
                continue
            filtered.append(span)
        return filtered

    def _detect_repeat_value_spans(
        self,
        text: str,
        vault: PIIVault,
        non_name_terms: set[str],
        suppress_name_entities: bool = False,
    ) -> list[Span]:
        spans: list[Span] = []
        if not text:
            return spans

        for token, stored_value in sorted(vault.items().items(), key=lambda pair: len(pair[1]), reverse=True):
            token_match = VAULT_TOKEN_RE.match(token)
            if not token_match:
                continue

            entity_key = token_match.group("entity")
            # Third-party evidence applies within the explicit relationship clause.
            if entity_key not in ENTITY_KEYS or entity_key == "pn":
                continue

            value = stored_value.strip()
            if not value:
                continue

            if entity_key in {"fn", "mn1", "mn2", "ln"}:
                if suppress_name_entities:
                    continue
                variants = self._name_repeat_variants(value)
                for variant in variants:
                    letters_only = re.sub(r"[^A-Za-z]", "", variant)
                    normalized = variant.lower()
                    if len(letters_only) < 3:
                        continue
                    if normalized in NON_NAME_SINGLE_WORDS:
                        continue
                    if normalized in GEO_REGION_PHRASES or normalized in GEO_REGION_ABBREVIATIONS:
                        continue
                    if normalized in non_name_terms:
                        continue
                    pattern = re.compile(rf"(?<![A-Za-z]){re.escape(variant)}(?![A-Za-z])", re.IGNORECASE)
                    for match in pattern.finditer(text):
                        spans.append(
                            Span(
                                start=match.start(),
                                end=match.end(),
                                entity_key=entity_key,
                                value=text[match.start() : match.end()],
                            )
                        )
                continue
            elif entity_key == "em":
                pattern = re.compile(re.escape(value), re.IGNORECASE)
            elif entity_key == "ph":
                digits = re.sub(r"\D", "", value)
                if re.fullmatch(BRAZIL_MOBILE_PATTERN, value) or MEXICO_COUNTRY_PHONE_RE.fullmatch(value):
                    # Preserve the country code and avoid matching an unrelated local suffix.
                    pattern = re.compile(rf"(?<![\w+]){re.escape(value)}{PHONE_NUMBER_END}")
                elif len(digits) >= 10:
                    local = digits[-10:]
                    pattern = re.compile(
                        rf"(?<!\d)(?:\+?1[\s.\-+]*)?"
                        rf"(?:\(?{local[:3]}\)?[\s.\-+]*){local[3:6]}[\s.\-+]*{local[6:]}(?!\d)"
                    )
                else:
                    pattern = re.compile(re.escape(value))
            else:
                pattern = re.compile(re.escape(value), re.IGNORECASE)

            for match in pattern.finditer(text):
                spans.append(
                    Span(
                        start=match.start(),
                        end=match.end(),
                        entity_key=entity_key,
                        value=text[match.start() : match.end()],
                    )
                )

        return spans

    @staticmethod
    def _name_repeat_variants(value: str) -> set[str]:
        variants: set[str] = set()
        base = value.strip()
        if not base:
            return variants
        variants.add(base)

        collapsed = re.sub(r"\s+", "", base)
        if collapsed and collapsed != base:
            variants.add(collapsed)

        # Convert CamelCase single-token names to spaced variant (AgentDan -> Agent Dan).
        camel_spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", collapsed if collapsed else base).strip()
        if camel_spaced and camel_spaced != base:
            variants.add(camel_spaced)

        # Also keep a normalized single-space variant for values with extra whitespace.
        single_spaced = re.sub(r"\s+", " ", base).strip()
        if single_spaced and single_spaced != base:
            variants.add(single_spaced)

        return variants

    def _detect_prompted_surname_assertion_prefix(
        self,
        text: str,
        request_type: str,
        non_name_terms: set[str],
    ) -> list[Span] | None:
        """Handle a leading name followed immediately by a labelled surname.

        None leaves ordinary prompted parsing active; an empty list recognizes
        the shape but rejects its prefix as a personal name.
        """
        working_text, base_offset, _has_prefix = self._strip_leading_acknowledgement_prefix(text)
        if request_type in {"first", "full"}:
            introduction = CONTRACTED_NAME_PREFIX_RE.match(working_text)
            if introduction:
                working_text = working_text[introduction.end():]
                base_offset += introduction.end()
        first_match = re.match(rf"^\s*({NAME_WORD_PATTERN})\b", working_text, flags=re.UNICODE)
        if not first_match:
            return None
        surname_match = INLINE_LAST_NAME_IS_RE.search(working_text, first_match.end(1))
        if not surname_match:
            return None
        connector = working_text[first_match.end(1):surname_match.start()]
        if not re.fullmatch(r"(?:\s+|\s*(?:[,;]\s*(?:and\s+)?|and\s+))(?:my\s+)?", connector, re.IGNORECASE):
            return None
        labelled_spans = self._detect_name_labelled_reply_spans(working_text, non_name_terms)
        surname = next((
            span for span in labelled_spans
            if span.entity_key == "ln" and span.start == surname_match.start("name")
        ), None)
        if surname is None:
            return None
        value = first_match.group(1)
        if (
            self._is_blocked_name_token(value.lower())
            or value.lower() in PROMPTED_NAME_REPLY_NON_NAME_STARTERS
            or self._normalize_text_phrase(value) in non_name_terms
        ):
            return []
        # A repeated explicitly supplied surname is not evidence of a first name.
        entity = "ln" if value.casefold() == surname.value.casefold() else "fn"
        return [Span(first_match.start(1) + base_offset, first_match.end(1) + base_offset, entity, value)]

    def _detect_two_person_name_reply(self, text: str, non_name_terms: set[str]) -> list[Span] | None:
        match = PROMPTED_FIRST_NAME_TWO_PERSON_RE.match(text)
        if not match or not re.fullmatch(r"""[.,!?;:)\]}\"']*""", text[match.end():].strip()):
            return None

        candidates = []
        for first_group, last_group, suffix_group in (("f1", "l1", "suffix1"), ("f2", "l2", "suffix2")):
            first, last = match[first_group], match[last_group]
            surname_end = match.end(suffix_group) if match[suffix_group] else match.end(last_group)
            if suffix_group == "suffix1" and match[suffix_group] and text[surname_end:surname_end + 1] == ".":
                surname_end += 1
            surname = text[match.start(last_group):surname_end]
            parts = [self._normalize_text_phrase(part) for part in (first, last)]
            full = self._normalize_text_phrase(f"{first} {surname}")
            registered = is_registered_suffixed_term(full, non_name_terms)
            candidates.append((first_group, last_group, surname_end, surname, parts, full, registered))

        has_registered_term = any(registered for _, _, _, _, _, _, registered in candidates)
        spans = []
        for first_group, last_group, surname_end, surname, parts, full, registered in candidates:
            if registered:
                continue
            if (
                any(self._is_blocked_name_token(part) or part in non_name_terms for part in parts)
                or " ".join(parts) in non_name_terms
                or full in non_name_terms
                or self._looks_like_location_non_name_phrase(parts, non_name_terms)
                or (has_registered_term and not corroborates_name_pair(match[first_group], match[last_group]))
            ):
                return [] if has_registered_term else None
            spans.extend((
                Span(*match.span(first_group), "fn", match[first_group]),
                Span(match.start(last_group), surname_end, "ln", surname),
            ))
        return spans

    def _detect_explicit_middle_name_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        spans = []
        for match in EXPLICIT_MIDDLE_NAME_RE.finditer(text):
            group = match.lastgroup
            middle = match[group]
            if self._is_blocked_name_token(middle.casefold()) or self._normalize_text_phrase(middle) in non_name_terms:
                continue
            spans.append(Span(*match.span(group), "mn1", middle))

            preferred = PREFERRED_NAME_AFTER_MIDDLE_RE.match(text, match.end())
            if not preferred:
                continue
            value = preferred["preferred"]
            if self._is_blocked_name_token(value.casefold()) or self._normalize_text_phrase(value) in non_name_terms:
                continue
            if value.casefold() == middle.casefold():
                spans.append(Span(*preferred.span("preferred"), "mn1", value))
            elif is_known_given_name(value):
                spans.append(Span(*preferred.span("preferred"), "fn", value))
        return spans

    def _detect_prompted_full_name_with_preference(self, text: str, non_name_terms: set[str]) -> list[Span]:
        match = PROMPTED_FULL_NAME_PREFERRED_RE.fullmatch(text)
        if not match:
            return []

        groups = [("first", "fn"), ("last", "ln")]
        if match["middle"]:
            groups.insert(1, ("middle", "mn1"))
        parts = [match[group] for group, _ in groups]
        normalized = [self._normalize_text_phrase(part) for part in parts]
        if (
            any(self._is_blocked_name_token(part) or part in non_name_terms for part in normalized)
            or " ".join(normalized) in non_name_terms
            or self._looks_like_geo_non_name_phrase(normalized, non_name_terms)
            or self._looks_like_location_non_name_phrase(normalized, non_name_terms)
            or not corroborates_name_pair(match["first"], match["last"])
        ):
            return []

        spans = [Span(*match.span(group), entity, match[group]) for group, entity in groups]
        preferred = match["preferred"]
        if not self._is_blocked_name_token(preferred.casefold()) and self._normalize_text_phrase(preferred) not in non_name_terms:
            entity = "mn1" if preferred.casefold() == (match["middle"] or "").casefold() else "fn"
            spans.append(Span(*match.span("preferred"), entity, preferred))
        return spans

    def _detect_prompted_name_reply_spans(
        self,
        text: str,
        vault: PIIVault | None,
        request_type: str | None,
        non_name_terms: set[str],
        spaced_email_spans: list[Span] | tuple[Span, ...] = (),
    ) -> list[Span]:
        if request_type not in {"first", "last", "full"}:
            return []
        additive_tail = NAME_ADDITIVE_TOO_RE.search(text)
        if additive_tail and re.fullmatch(r"[\s.!?]*", text[additive_tail.end():]):
            text = text[:additive_tail.start()]
            if is_registered_suffixed_term(self._normalize_text_phrase(text), non_name_terms):
                return []
        if request_type == "last":
            directional_answer = re.fullmatch(
                rf"\s*(?P<name>{NAME_WORD_PATTERN})\s*[.!?]*\s*", text, flags=re.UNICODE,
            )
            if directional_answer and directional_answer.group("name").lower() in GEO_DIRECTION_WORDS:
                # An explicit surname answer disambiguates West/North/etc.
                # Pending-field inference rejects direction words, so it cannot
                # activate this exception without a real last-name request.
                # This narrow answer also takes precedence over an exact-word
                # non-name allowlist entry, but not multiword place replies.
                return [Span(directional_answer.start("name"), directional_answer.end("name"),
                             "ln", directional_answer.group("name"))]
        apology = PROMPTED_APOLOGY_NAME_RE.fullmatch(text)
        if apology:
            # Only a complete short answer can lose an apology prefix. Reuse
            # prompted parsing so refusal, allowlist and entity rules still apply.
            value = apology.group("name")
            return [
                Span(span.start + apology.start("name"), span.end + apology.start("name"),
                     span.entity_key, span.value, prefer_latest=span.prefer_latest)
                for span in self._detect_prompted_name_reply_spans(value, vault, request_type, non_name_terms)
            ]
        if request_type == "last" and CONTRACTED_NAME_PREFIX_RE.match(text):
            # This is an explicit introduction, not a bare surname answer.
            # Let NAME_INTRO_RE capture its value rather than assigning ln to 'name'.
            return []

        assertion_prefix = self._detect_prompted_surname_assertion_prefix(text, request_type, non_name_terms)
        if assertion_prefix is not None:
            # Explicit surname evidence takes precedence over last-name fallback
            # and courtesy parsing, which otherwise assign ln to the first word.
            return assertion_prefix

        working_text = text
        base_offset = 0
        had_acknowledgement_prefix = False
        if request_type in {"first", "full"}:
            stripped_text, stripped_offset, has_prefix = self._strip_leading_acknowledgement_prefix(text)
            if has_prefix:
                working_text = stripped_text
                base_offset = stripped_offset
                had_acknowledgement_prefix = True
            introduction = CONTRACTED_NAME_PREFIX_RE.match(working_text)
            if introduction:
                working_text = working_text[introduction.end():]
                base_offset += introduction.end()

        def _span(
            start: int,
            end: int,
            entity_key: str,
            value: str,
            prefer_latest: bool = False,
        ) -> Span:
            return Span(
                start + base_offset,
                end + base_offset,
                entity_key,
                value,
                prefer_latest=prefer_latest,
            )

        if request_type == "first":
            courtesy_reply = PROMPTED_FIRST_NAME_COURTESY_REPLY_RE.fullmatch(working_text)
            if courtesy_reply:
                group = "thanked" if courtesy_reply["thanked"] else "selected"
                name = courtesy_reply[group]
                normalized = self._normalize_text_phrase(name)
                if (
                    is_known_given_name(name)
                    and not self._is_blocked_name_token(normalized)
                    and normalized not in PROMPTED_NAME_REPLY_NON_NAME_STARTERS
                    and normalized not in non_name_terms
                ):
                    return [_span(*courtesy_reply.span(group), "fn", name)]

        if request_type in {"first", "full"}:
            suffixed = PROMPTED_NAME_WITH_SUFFIX_RE.fullmatch(working_text)
            if suffixed:
                parts = [suffixed[group] for group in ("first", "middle", "last") if suffixed[group]]
                normalized = [self._normalize_text_phrase(part) for part in parts]
                if (
                    all(part[0].isupper() for part in parts)
                    and not any(self._is_blocked_name_token(part) or part in non_name_terms for part in normalized)
                    and not self._looks_like_location_non_name_phrase(normalized, non_name_terms)
                    and corroborates_name_pair(suffixed["first"], suffixed["last"])
                ):
                    return [
                        _span(*suffixed.span(group), entity, suffixed[group])
                        for group, entity in (("first", "fn"), ("middle", "mn1"), ("surname", "ln"))
                        if suffixed[group]
                    ]

        if request_type == "last":
            after_thanks = PROMPTED_LAST_NAME_AFTER_THANKS_RE.fullmatch(working_text)
            if after_thanks and after_thanks["name"][0].isupper():
                base_offset = after_thanks.start("name")
                working_text = working_text[base_offset:]
            if PROMPTED_LAST_NAME_COURTESY_CONTINUATION_RE.match(working_text):
                return []
            gratitude_match = PROMPTED_LAST_NAME_GRATITUDE_RE.match(working_text)
            if gratitude_match:
                value = gratitude_match.group("name")
                normalized = value.lower()
                known_firsts = {
                    self._normalize_text_phrase(raw_value)
                    for token, raw_value in (vault.items() if vault else {}).items()
                    if token.startswith('<fn_')
                }
                if self._normalize_text_phrase(value) in known_firsts:
                    # A courtesy prefix may precede the already captured first name.
                    # Do not return that first name as ln and lose the actual surname.
                    working_text = working_text[gratitude_match.start("name"):]
                    base_offset += gratitude_match.start("name")
                    gratitude_match = None
                if (
                    gratitude_match is not None
                    and not self._is_blocked_name_token(normalized)
                    and self._normalize_text_phrase(value) not in non_name_terms
                ):
                    return [_span(gratitude_match.start("name"), gratitude_match.end("name"), "ln", value)]

        if request_type in {"first", "full"}:
            name_with_preference = self._detect_prompted_full_name_with_preference(working_text, non_name_terms)
            if name_with_preference:
                return [_span(span.start, span.end, span.entity_key, span.value) for span in name_with_preference]
            shared_surname = re.fullmatch(
                rf"\s*(?P<f1>(?=[A-Z]){NAME_WORD_PATTERN})(?P<sep>[ \t]+(?i:and|or)[ \t]+|[ \t]*[&+/][ \t]*)"
                rf"(?P<f2>(?=[A-Z]){NAME_WORD_PATTERN})(?:[ \t]+(?P<last>(?=[A-Z]){NAME_WORD_PATTERN}))?\s*[,.!?]*\s*",
                working_text,
            )
            if shared_surname:
                groups = [("f1", "fn"), ("f2", "fn")]
                if shared_surname["last"]:
                    groups.append(("last", "ln"))
                values = [shared_surname[group] for group, _ in groups]
                normalized_values = [self._normalize_text_phrase(value) for value in values]
                legacy_pair = shared_surname["last"] and shared_surname["sep"].strip() in {"and", "&"}
                known_given_names = sum(is_known_given_name(value) for value in values[:2])
                if (
                    (legacy_pair or known_given_names == 2 or (len(values) == 3 and known_given_names == 1))
                    and not any(self._is_blocked_name_token(value) for value in normalized_values)
                    and (legacy_pair or not any(value in FLOOR_PLAN_CODE_TOKENS for value in normalized_values))
                    and " ".join(normalized_values[-2:]) not in {"floor plans", "not provided"}
                    and not any(value in non_name_terms for value in normalized_values)
                    and self._normalize_text_phrase(working_text) not in non_name_terms
                    and not self._looks_like_location_non_name_phrase(normalized_values, non_name_terms)
                ):
                    # Token order preserves the second person's explicit surname;
                    # it does not assert a surname for the first person.
                    return [
                        _span(shared_surname.start(group), shared_surname.end(group), entity, shared_surname.group(group))
                        for group, entity in groups
                    ]
            alias_match = PROMPTED_NAME_ALIAS_RE.match(working_text)
            # An unspaced hyphenated name is one value, not a dash alias.
            # Spaced aliases and explicit 'short for' replies retain their path.
            if alias_match and not re.fullmatch(rf"\s*{NAME_WORD_PATTERN}\s*[.!?]?\s*", working_text):
                first = alias_match.group("first")
                alias = alias_match.group("paren") or alias_match.group("dash_phrase") or alias_match.group("dash")
                if first and alias:
                    first_normalized = first.lower()
                    alias_normalized = alias.lower()
                    if not any(self._is_blocked_name_token(token) for token in (first_normalized, alias_normalized)):
                        if (
                            self._normalize_text_phrase(first) not in non_name_terms
                            and self._normalize_text_phrase(alias) not in non_name_terms
                        ):
                            trailing = working_text[alias_match.end() :].strip()
                            if not trailing or re.fullmatch(r"[.,!?;:)\]}\"']*", trailing):
                                return [
                                    _span(alias_match.start("first"), alias_match.end("first"), "fn", first),
                                    _span(
                                        alias_match.start("paren") if alias_match.group("paren") else (
                                            alias_match.start("dash_phrase") if alias_match.group("dash_phrase") else alias_match.start("dash")
                                        ),
                                        alias_match.end("paren") if alias_match.group("paren") else (
                                            alias_match.end("dash_phrase") if alias_match.group("dash_phrase") else alias_match.end("dash")
                                        ),
                                        "fn",
                                        alias,
                                    ),
                                ]

            if request_type == "first":
                paired_names = self._detect_two_person_name_reply(working_text, non_name_terms)
                if paired_names is not None:
                    return [
                        _span(span.start, span.end, span.entity_key, span.value) for span in paired_names
                    ]

            initial_full_match = PROMPTED_INITIAL_FULL_NAME_RE.match(working_text)
            if initial_full_match:
                first = initial_full_match.group("first")
                middle = initial_full_match.group("middle")
                last = initial_full_match.group("last")
                if not any(self._is_blocked_name_token(token.lower()) for token in (first, last)):
                    full_value = f"{first} {middle} {last}"
                    full_normalized = self._normalize_text_phrase(full_value)
                    tail_after_initial = working_text[initial_full_match.end("last") :]
                    tail_after_initial_stripped = tail_after_initial.strip()
                    tail_after_initial_contact = re.sub(r"^[\s,;:\-]+", "", tail_after_initial)
                    has_contact_tail = bool(
                        tail_after_initial_contact
                        and (EMAIL_RE.match(tail_after_initial_contact) or PHONE_RE.match(tail_after_initial_contact))
                    )
                    if full_normalized not in non_name_terms and (
                        not tail_after_initial_stripped
                        or re.fullmatch(r"[.,!?;:)\]}\"']*", tail_after_initial_stripped)
                        or has_contact_tail
                    ):
                        return [
                            _span(
                                initial_full_match.start("first"),
                                initial_full_match.end("last"),
                                "name",
                                full_value,
                            )
                        ]

        match = re.match(rf"^\s*({NAME_WORD_PATTERN})\b", working_text, flags=re.UNICODE)
        if not match:
            return []

        value = match.group(1)
        normalized = value.lower()
        words = re.findall(NAME_WORD_PATTERN, working_text, flags=re.UNICODE)
        if self._is_blocked_name_token(normalized):
            return []
        if normalized in PROMPTED_NAME_REPLY_NON_NAME_STARTERS:
            return []
        first_word_in_non_name_terms = self._normalize_text_phrase(value) in non_name_terms
        if first_word_in_non_name_terms and request_type != "full":
            return []

        if request_type == "last" and PROMPTED_LAST_NAME_COURTESY_TAIL_RE.match(working_text[match.end(1):]):
            # A sentence boundary ends this surname answer. Handle the narrow
            # courtesy continuation before 'with/thanks' hits multiword guards;
            # lowercase surnames remain valid after an explicit last-name ask.
            return [_span(match.start(1), match.end(1), "ln", value)]

        if (
            request_type == "last"
            and value[0].isupper()
            and PROMPTED_LAST_NAME_FOLLOWUP_RE.match(working_text[match.end(1):])
        ):
            return [_span(match.start(1), match.end(1), "ln", value)]

        # Support "name + contact" replies under prompted name collection flows:
        # - first-name prompt: "Lynn 925.963.1940"
        # - full-name prompt: "Angela wbarno2010@gmail.com"
        tail_candidate = re.sub(r"^[\s,;:\-]+", "", working_text[match.end(1) :]).strip()
        if normalized in CONTACT_CHANNEL_LABEL_WORDS and tail_candidate and PHONE_RE.search(tail_candidate):
            return []
        if tail_candidate:
            trimmed_tail = tail_candidate.rstrip(".,!?;)")
            has_contact_tail = bool(EMAIL_RE.fullmatch(trimmed_tail) or PHONE_RE.fullmatch(trimmed_tail))
            if has_contact_tail:
                if request_type in {"first", "full"}:
                    return [_span(match.start(1), match.end(1), "fn", value)]
                if request_type == "last":
                    return [_span(match.start(1), match.end(1), "ln", value)]

        # First-name asks often receive "Name, email phone" in one line.
        # Keep this deterministic: redact only the leading token when contact appears later.
        if request_type == "first":
            tail_text_for_first = working_text[match.end(1) :]
            if tail_text_for_first and (EMAIL_RE.search(tail_text_for_first) or PHONE_RE.search(tail_text_for_first)):
                return [_span(match.start(1), match.end(1), "fn", value)]

            if value[0].isupper() and any(
                span.start > base_offset + match.end(1)
                and re.fullmatch(r"\.[ \t]+", working_text[match.end(1):span.start - base_offset])
                and re.fullmatch(r"[.!?]?\s*", working_text[span.end - base_offset:])
                for span in spaced_email_spans
            ):
                return [_span(match.start(1), match.end(1), "fn", value)]

            if (
                PROMPTED_FIRST_NAME_APPRECIATION_TAIL_RE.match(tail_text_for_first)
                and is_known_given_name(value)
            ):
                return [_span(match.start(1), match.end(1), "fn", value)]

            if had_acknowledgement_prefix and re.match(r"\s*[,.;:!?-–—]\s+", tail_text_for_first):
                return [_span(match.start(1), match.end(1), "fn", value)]

            if PROMPTED_NAME_EXPLANATION_TAIL_RE.match(tail_text_for_first):
                return [_span(match.start(1), match.end(1), "fn", value)]

            if value[0].isupper() and PROMPTED_FIRST_NAME_CONTACT_PREF_TAIL_RE.match(tail_text_for_first):
                return [_span(match.start(1), match.end(1), "fn", value)]

            if value[0].isupper() and PROMPTED_FIRST_NAME_REALTOR_TAIL_RE.match(tail_text_for_first):
                return [_span(match.start(1), match.end(1), "fn", value)]

        if request_type == "full":
            prompted_full_explanation_match = re.match(
                rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b",
                working_text,
                flags=re.UNICODE,
            )
            if prompted_full_explanation_match:
                first = prompted_full_explanation_match.group(1)
                second = prompted_full_explanation_match.group(2)
                first_normalized = first.lower()
                second_normalized = second.lower()
                full_value = f"{first} {second}"
                full_normalized = self._normalize_text_phrase(full_value)
                tail_after_full = working_text[prompted_full_explanation_match.end(2) :]
                if (
                    PROMPTED_NAME_EXPLANATION_TAIL_RE.match(tail_after_full)
                    and (first[0].isupper() or second[0].isupper())
                    and not any(self._is_blocked_name_token(token) for token in (first_normalized, second_normalized))
                    and full_normalized not in non_name_terms
                    and not self._looks_like_location_non_name_phrase(
                        [first_normalized, second_normalized],
                        non_name_terms,
                    )
                ):
                    return [
                        _span(
                            prompted_full_explanation_match.start(1),
                            prompted_full_explanation_match.end(2),
                            "name",
                            full_value,
                        )
                    ]

            initial_full_match = re.match(rf"^\s*({NAME_WORD_PATTERN})\s+([^\W\d_])\b", working_text, flags=re.UNICODE)
            if initial_full_match:
                tail_after_initial = working_text[initial_full_match.end(2) :]
                if not tail_after_initial.strip() or tail_after_initial.lstrip()[:1] in {",", ".", "!", "?", ";", ":"}:
                    full_value = f"{initial_full_match.group(1)} {initial_full_match.group(2)}"
                    return [_span(initial_full_match.start(1), initial_full_match.end(2), "name", full_value)]

            csv_match = re.match(
                rf"^\s*({NAME_WORD_PATTERN})\s*,\s*({NAME_WORD_PATTERN})\s*,\s*(.+?)\s*$",
                working_text,
                flags=re.UNICODE,
            )
            if csv_match:
                first = csv_match.group(1)
                last = csv_match.group(2)
                contact = csv_match.group(3).rstrip(".,!?;)")
                if EMAIL_RE.fullmatch(contact) or PHONE_RE.fullmatch(contact):
                    full_value = f"{first} {last}"
                    return [_span(csv_match.start(1), csv_match.end(2), "name", full_value)]

            dash_match = re.match(
                rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\s*-\s*(.+?)\s*$",
                working_text,
                flags=re.UNICODE,
            )
            if dash_match:
                first = dash_match.group(1)
                last = dash_match.group(2)
                contact = dash_match.group(3).rstrip(".,!?;)")
                if EMAIL_RE.fullmatch(contact) or PHONE_RE.fullmatch(contact):
                    full_value = f"{first} {last}"
                    return [_span(dash_match.start(1), dash_match.end(2), "name", full_value)]

            three_part_match = re.match(
                rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b",
                working_text,
                flags=re.UNICODE,
            )
            if three_part_match:
                first = three_part_match.group(1)
                middle = three_part_match.group(2)
                last = three_part_match.group(3)
                token_norms = [first.lower(), middle.lower(), last.lower()]
                if not any(
                    token in NON_NAME_SINGLE_WORDS
                    or token in NAME_PREFIX_EXCLUSIONS
                    or token in NON_NAME_MULTIWORD_COMPONENTS
                    or token in NON_NAME_PHRASE_HINTS
                    or token in GEO_DIRECTION_WORDS
                    or token in GEO_REGION_ABBREVIATIONS
                    or self._contains_phrase([token], GEO_REGION_PHRASES)
                    for token in token_norms
                ):
                    full_value = f"{first} {middle} {last}"
                    full_normalized = self._normalize_text_phrase(full_value)
                    tail_after_three = text[three_part_match.end(3) :]
                    tail_after_three_stripped = re.sub(r"^[\s,;:\-]+", "", tail_after_three)
                    has_contact_tail = bool(
                        tail_after_three_stripped
                        and (EMAIL_RE.match(tail_after_three_stripped) or PHONE_RE.match(tail_after_three_stripped))
                    )
                    if (
                        full_normalized not in non_name_terms
                        and (
                            not tail_after_three_stripped
                            or tail_after_three_stripped[0] in {",", ".", "!", "?", ";", ":"}
                            or has_contact_tail
                        )
                        ):
                        return [_span(three_part_match.start(1), three_part_match.end(3), "name", full_value)]

        if request_type == "last" and vault is not None:
            # If first name is already captured and user replies "First Last <contact>",
            # assign the second token as ln so ln is not lost to overlapping fn spans.
            fn_token = vault.latest_token_for_entity("fn")
            known_first = vault.get(fn_token) if fn_token else ""
            two_part_match = re.match(
                rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b",
                working_text,
                flags=re.UNICODE,
            )
            if known_first and two_part_match:
                first = two_part_match.group(1)
                second = two_part_match.group(2)
                first_normalized = self._normalize_text_phrase(first)
                known_first_normalized = self._normalize_text_phrase(known_first)
                second_normalized = second.lower()
                first_matches_known = first_normalized and first_normalized == known_first_normalized
                first_similar_known = (
                    bool(first_normalized)
                    and bool(known_first_normalized)
                    and self._is_similar_name_token(first_normalized, known_first_normalized)
                )
                if (
                    (first_matches_known or first_similar_known)
                    and second_normalized not in NON_NAME_SINGLE_WORDS
                    and second_normalized not in NAME_PREFIX_EXCLUSIONS
                    and second_normalized not in NON_NAME_MULTIWORD_COMPONENTS
                    and second_normalized not in NON_NAME_PHRASE_HINTS
                    and second_normalized not in GEO_DIRECTION_WORDS
                    and second_normalized not in GEO_REGION_ABBREVIATIONS
                    and not self._contains_phrase([second_normalized], GEO_REGION_PHRASES)
                    and self._normalize_text_phrase(second) not in non_name_terms
                ):
                    tail_after_second = working_text[two_part_match.end(2) :]
                    tail_after_second_normalized = tail_after_second.strip().lower()
                    has_contact_after_second = bool(
                        EMAIL_RE.search(tail_after_second) or PHONE_RE.search(tail_after_second)
                    )
                    if has_contact_after_second:
                        return [_span(two_part_match.start(2), two_part_match.end(2), "ln", second)]
                    if tail_after_second_normalized.startswith(("my full name", "full name", "my name")):
                        full_value = f"{first} {second}"
                        return [
                            _span(
                                two_part_match.start(1),
                                two_part_match.end(2),
                                "name",
                                full_value,
                                prefer_latest=True,
                            )
                        ]

            if known_first:
                known_first_pattern = re.compile(
                    rf"\b({re.escape(known_first)})\b\s+({NAME_WORD_PATTERN})\b",
                    flags=re.IGNORECASE | re.UNICODE,
                )
                follow_match = known_first_pattern.search(working_text)
                if follow_match:
                    candidate_last = follow_match.group(2)
                    candidate_normalized = candidate_last.lower()
                    if (
                        candidate_normalized not in NON_NAME_SINGLE_WORDS
                        and candidate_normalized not in NAME_PREFIX_EXCLUSIONS
                        and candidate_normalized not in NON_NAME_MULTIWORD_COMPONENTS
                        and candidate_normalized not in NON_NAME_PHRASE_HINTS
                        and candidate_normalized not in GEO_DIRECTION_WORDS
                        and candidate_normalized not in GEO_REGION_ABBREVIATIONS
                        and not self._contains_phrase([candidate_normalized], GEO_REGION_PHRASES)
                        and self._normalize_text_phrase(candidate_last) not in non_name_terms
                    ):
                        return [_span(follow_match.start(2), follow_match.end(2), "ln", candidate_last)]

        if len(words) >= 2:
            second = words[1]
            second_normalized = second.lower()
            if second_normalized in NON_NAME_MULTIWORD_COMPONENTS or second_normalized in NON_NAME_PHRASE_HINTS:
                return []
            if second_normalized in GEO_REGION_ABBREVIATIONS:
                return []
            if self._contains_phrase([second_normalized], GEO_REGION_PHRASES):
                return []
            if self._contains_phrase([normalized, second_normalized], GEO_REGION_PHRASES):
                return []

            # If the user supplied a clean two-token name after a name prompt,
            # treat it as a full name to avoid redacting only the first token.
            full_match = re.match(
                rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b",
                working_text,
                flags=re.UNICODE,
            )
            if full_match:
                full_value = f"{full_match.group(1)} {full_match.group(2)}"
                full_normalized = self._normalize_text_phrase(full_value)
                tail_after_full = working_text[full_match.end(2) :]
                if request_type == "first" and PROMPTED_FULL_NAME_INVENTORY_REQUEST_TAIL_RE.fullmatch(tail_after_full):
                    parts = [value.lower(), second_normalized]
                    if (
                        all(len(part) >= 3 and not self._is_blocked_name_token(part) for part in parts)
                        and full_normalized not in non_name_terms
                        and not self._looks_like_location_non_name_phrase(parts, non_name_terms)
                        and not self._looks_like_company_non_name_phrase(parts)
                    ):
                        return [
                            _span(full_match.start(1), full_match.end(1), "fn", full_match[1]),
                            _span(full_match.start(2), full_match.end(2), "ln", full_match[2]),
                        ]
                tail_after_full_stripped = re.sub(r"^[\s,;:\-]+", "", tail_after_full)
                has_contact_tail = bool(
                    tail_after_full_stripped
                    and (EMAIL_RE.match(tail_after_full_stripped) or PHONE_RE.match(tail_after_full_stripped))
                )
                has_contact_anywhere = bool(EMAIL_RE.search(tail_after_full) or PHONE_RE.search(tail_after_full))
                has_professional_title_tail = request_type in {"first", "full"} and bool(
                    PROMPTED_NAME_PROFESSIONAL_TAIL_RE.match(tail_after_full)
                )
                has_callback_tail = request_type in {"first", "full"} and bool(
                    PROMPTED_NAME_CALLBACK_TAIL_RE.fullmatch(tail_after_full)
                )
                if has_callback_tail and (
                    full_normalized in HARDCODED_NON_NAME_PHRASES
                    or full_normalized in LOCATION_CUE_PHRASES
                    or any(start == 0 and end == len(full_value)
                           for start, end in business_answer_ranges(full_value, "role"))
                ):
                    # Reuse known phrase/title boundaries; a request to call does
                    # not turn a business value into a personal name.
                    has_callback_tail = False
                allow_lower_second = request_type == "full" and (
                    has_contact_anywhere
                    or (len(words) == 2 and not tail_after_full_stripped and not first_word_in_non_name_terms)
                ) or request_type == "last" and len(words) == 2 and not tail_after_full_stripped
                looks_like_location_phrase = self._looks_like_location_non_name_phrase(
                    [full_match.group(1).lower(), full_match.group(2).lower()],
                    non_name_terms,
                )
                if (
                    (value[0].isupper() or request_type == "full")
                    and (second[0].isupper() or has_contact_tail or allow_lower_second)
                    and second_normalized not in NON_NAME_SINGLE_WORDS
                    and second_normalized not in NON_NAME_MULTIWORD_COMPONENTS
                    and second_normalized not in NAME_PREFIX_EXCLUSIONS
                    and full_normalized not in non_name_terms
                    and not looks_like_location_phrase
                    and (
                        not tail_after_full_stripped
                        or tail_after_full_stripped[0] in {",", ".", "!", "?", ";", ":"}
                        or has_contact_tail
                        or has_contact_anywhere
                        or has_professional_title_tail
                        or has_callback_tail
                    )
                ):
                    return [
                        _span(
                            full_match.start(1),
                            full_match.end(2),
                            "name",
                            full_value,
                        )
                    ]

                if request_type == "first" and len(words) == 2 and not tail_after_full_stripped:
                    has_contact_in_vault = bool(
                        vault
                        and (vault.latest_token_for_entity("em") or vault.latest_token_for_entity("ph"))
                    )
                    if (
                        has_contact_in_vault
                        and second_normalized not in NON_NAME_SINGLE_WORDS
                        and second_normalized not in NON_NAME_MULTIWORD_COMPONENTS
                        and second_normalized not in NAME_PREFIX_EXCLUSIONS
                        and full_normalized not in non_name_terms
                    ):
                        return [_span(full_match.start(1), full_match.end(2), "name", full_value)]

            # First-name prompts should not redact arbitrary sentence starters.
            # If we did not accept a clean name pattern above, treat multi-word
            # replies as non-name content.
            if request_type == "first":
                return []

        if request_type == "full":
            return []

        tail_text = working_text[match.end(1) :]
        tail_is_possessive_suffix = bool(PROMPTED_NAME_POSSESSIVE_SUFFIX_RE.match(tail_text))
        if re.match(r"\s+\d", tail_text):
            return []

        if request_type == "last":
            stripped_tail = tail_text.strip()
            if stripped_tail:
                lstripped_tail = tail_text.lstrip()
                if re.fullmatch(r"[.!?]+", stripped_tail):
                    pass
                elif lstripped_tail.startswith(","):
                    pass
                elif EMAIL_RE.match(stripped_tail) or PHONE_RE.match(stripped_tail):
                    pass
                elif value[0].isupper() and PROMPTED_LAST_NAME_PROSE_TAIL_RE.match(tail_text):
                    pass
                elif value[0].isupper() and PROMPTED_LAST_NAME_SENTENCE_TAIL_RE.match(tail_text):
                    pass
                elif tail_is_possessive_suffix:
                    pass
                else:
                    return []

        next_char = tail_text[:1]
        if next_char and next_char not in {",", ".", "!", "?", ";", ":", " ", "\t"} and not tail_is_possessive_suffix:
            return []

        if not value[0].isalpha():
            return []

        entity_key = "fn" if request_type == "first" else "ln"
        return [_span(match.start(1), match.end(1), entity_key, value)]

    def _detect_affirmative_name_contact_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        stripped_text, base_offset, has_prefix = self._strip_leading_acknowledgement_prefix(text)
        if not has_prefix:
            return []
        if CONTACT_DIRECTIVE_PREFIX_RE.match(stripped_text):
            # 'Sure have her text me ... <phone>' supplies permission/contact,
            # not a first/last name. Keep other detectors active for actual PII.
            return []

        match = re.match(rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b", stripped_text, flags=re.UNICODE)
        if not match:
            return []

        first = match.group(1)
        second = match.group(2)
        first_normalized = first.lower()
        second_normalized = second.lower()
        if first_normalized in PROMPTED_NAME_REPLY_NON_NAME_STARTERS:
            return []
        if first_normalized in NON_NAME_SINGLE_WORDS or second_normalized in NON_NAME_SINGLE_WORDS:
            return []
        if second_normalized in {"name", "email", "phone", "number", "contact"}:
            return []
        if first_normalized in NAME_PREFIX_EXCLUSIONS or second_normalized in NAME_PREFIX_EXCLUSIONS:
            return []
        if second_normalized in GEO_DIRECTION_WORDS or second_normalized in GEO_REGION_ABBREVIATIONS:
            return []
        if self._contains_phrase([second_normalized], GEO_REGION_PHRASES):
            return []
        full_normalized = self._normalize_text_phrase(f"{first} {second}")
        if full_normalized in non_name_terms:
            return []

        tail_after_second = stripped_text[match.end(2) :]
        if not (EMAIL_RE.search(tail_after_second) or PHONE_RE.search(tail_after_second)):
            return []

        return [
            Span(match.start(1) + base_offset, match.end(1) + base_offset, "fn", first),
            Span(match.start(2) + base_offset, match.end(2) + base_offset, "ln", second),
        ]

    def _detect_channel_labelled_name_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        prefix = CHANNEL_NAME_PREFIX_RE.match(text)
        if not prefix:
            return []
        tail = text[prefix.end():]
        pair = re.match(rf"^(?P<name>{NAME_WORD_PATTERN}\s+{NAME_WORD_PATTERN})(?P<separator>\s*[-–—,:]\s*)", tail)
        if not pair:
            return []
        contact_text = tail[pair.end():].strip().rstrip(".!?")
        contact_pattern = PHONE_RE if prefix.group("channel").lower() == "phone" else EMAIL_RE
        if not contact_pattern.fullmatch(contact_text):
            return []
        name = pair.group("name")
        normalized = self._normalize_text_phrase(name)
        if (
            normalized in HARDCODED_NON_NAME_PHRASES or normalized in LOCATION_CUE_PHRASES
            or CONTACT_DIRECTIVE_PREFIX_RE.match(name)
            or any(start == 0 and end == len(name) for start, end in business_answer_ranges(name, "role"))
        ):
            return []
        return [
            Span(span.start + prefix.end(), span.end + prefix.end(), span.entity_key, span.value)
            for span in self._detect_leading_name_with_contact_spans(tail, non_name_terms)
        ]

    def _detect_leading_name_with_contact_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        match = re.match(rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b", text, flags=re.UNICODE)
        if not match:
            return []
        first = match.group(1)
        second = match.group(2)
        first_normalized = first.lower()
        second_normalized = second.lower()
        if first_normalized in PROMPTED_NAME_REPLY_NON_NAME_STARTERS:
            return []
        if first_normalized in NON_NAME_SINGLE_WORDS or second_normalized in NON_NAME_SINGLE_WORDS:
            return []
        if first_normalized in NAME_PREFIX_EXCLUSIONS or second_normalized in NAME_PREFIX_EXCLUSIONS:
            return []
        if first_normalized in NON_NAME_MULTIWORD_COMPONENTS or second_normalized in NON_NAME_MULTIWORD_COMPONENTS:
            return []
        if first_normalized in GEO_DIRECTION_WORDS or second_normalized in GEO_DIRECTION_WORDS:
            return []
        if first_normalized in GEO_REGION_ABBREVIATIONS or second_normalized in GEO_REGION_ABBREVIATIONS:
            return []
        if self._contains_phrase([first_normalized], GEO_REGION_PHRASES):
            return []
        if self._contains_phrase([second_normalized], GEO_REGION_PHRASES):
            return []
        full_normalized = self._normalize_text_phrase(f"{first} {second}")
        if full_normalized in non_name_terms:
            return []

        tail_after_second = text[match.end(2) :]
        if not self._leading_name_contact_tail_is_adjacent(tail_after_second):
            return []
        return [
            Span(match.start(1), match.end(1), "fn", first),
            Span(match.start(2), match.end(2), "ln", second),
        ]

    @staticmethod
    def _leading_name_contact_tail_is_adjacent(tail: str) -> bool:
        email_match = EMAIL_RE.search(tail)
        phone_match = PHONE_RE.search(tail)
        contact_match = None
        if email_match and phone_match:
            contact_match = email_match if email_match.start() <= phone_match.start() else phone_match
        else:
            contact_match = email_match or phone_match
        if not contact_match:
            return False

        bridge = tail[: contact_match.start()]
        if not bridge.strip():
            return True
        words = re.findall(NAME_WORD_PATTERN, bridge, flags=re.UNICODE)
        if not words:
            return True
        return all(word.lower() in LEADING_NAME_CONTACT_BRIDGE_WORDS for word in words)

    def _detect_first_name_reply_with_labelled_email(
        self, text: str, vault: PIIVault | None, contact_spans: list[Span], non_name_terms: set[str],
    ) -> list[Span]:
        match = FIRST_NAME_REPLY_WITH_LABELLED_EMAIL_RE.fullmatch(text)
        if not match:
            return []

        email = match["email"]
        if email.startswith("<"):
            if vault is None or not vault.has_token(email):
                return []
        elif not any(span.entity_key == "em" and (span.start, span.end) == match.span("email") for span in contact_spans):
            return []

        first, last = match["first"], match["last"]
        tokenized_first = first.startswith("<")
        if tokenized_first:
            first = (vault.get(first) if vault is not None else None) or ""
        full_name = f"{first} {last}"
        parts = [self._normalize_text_phrase(part) for part in (first, last)]
        if (
            not first or not first[0].isupper() or not last[0].isupper()
            or any(self._is_blocked_name_token(part) or part in non_name_terms for part in parts)
            or parts[-1] in _SIGNATURE_NON_PERSON_ENDINGS
            or not corroborates_name_pair(first, last)
            or not self._is_plausible_name_span(
                full_name, text, match.start("first"), match.end("last"),
                assistant_requests_name=False, non_name_terms=non_name_terms,
            )
        ):
            return []

        surname = Span(*match.span("last"), "ln", last)
        if tokenized_first:
            return [surname]
        return [Span(*match.span("first"), "fn", first), surname]

    def _detect_contact_correction_first_name(
        self, text: str, vault: PIIVault | None, spans: list[Span], non_name_terms: set[str],
    ) -> list[Span]:
        correction = CONTACT_CORRECTION_FIRST_NAME_RE.fullmatch(text)
        if not correction or not is_known_given_name(correction["name"]):
            return []

        contact = correction["contact"]
        contact_span = correction.span("contact")
        if contact.startswith("<"):
            if vault is None or not vault.has_token(contact):
                return []
        elif not any(span.entity_key in {"ph", "em"} and (span.start, span.end) == contact_span for span in spans):
            return []

        name = correction["name"]
        if not self._detect_prompted_name_reply_spans(name, vault, "first", non_name_terms):
            return []
        return [Span(*correction.span("name"), "fn", name)]

    def _detect_contact_then_name_spans(
        self,
        text: str,
        non_name_terms: set[str],
        request_type: str | None = None,
    ) -> list[Span]:
        contact_match = EMAIL_RE.search(text) or PHONE_RE.search(text)
        if not contact_match:
            return []

        raw_tail = text[contact_match.end() :]
        ellipsis_bridge = re.match(r"^\s*(?:\.{2,}|…)\s*", raw_tail)
        if ellipsis_bridge:
            if request_type != "last":
                return []
            bridge_end = ellipsis_bridge.end()
        else:
            separator_bridge = re.match(r"^[\s,;:\-@]+", raw_tail)
            bridge_end = separator_bridge.end() if separator_bridge else 0
        tail = raw_tail[bridge_end:]
        if not tail:
            return []

        # A single volunteered name after a contact channel needs an actual name
        # request. Reuse prompted parsing and its non-name/allowlist guards; do
        # not guess that any leftover word is a name or consume arbitrary prose.
        if (
            request_type in {"first", "full", "last"}
            and not text[:contact_match.start()].strip()
            and tail.lstrip()[:1].isupper()
            and re.fullmatch(
                rf"\s*{NAME_WORD_PATTERN}\s*[.!?]?\s*", tail, flags=re.UNICODE,
            )
        ):
            offset = contact_match.end() + bridge_end
            return [
                Span(span.start + offset, span.end + offset, span.entity_key, span.value,
                     prefer_latest=span.prefer_latest)
                for span in self._detect_prompted_name_reply_spans(
                    tail, vault=None, request_type=request_type, non_name_terms=non_name_terms,
                )
            ]

        match = re.match(rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b", tail, flags=re.UNICODE)
        if not match:
            return []

        first = match.group(1)
        second = match.group(2)
        if ellipsis_bridge and (not first[:1].isupper() or not second[:1].isupper()):
            return []
        first_normalized = first.lower()
        second_normalized = second.lower()
        if first_normalized in PROMPTED_NAME_REPLY_NON_NAME_STARTERS:
            return []
        if first_normalized in NON_NAME_SINGLE_WORDS or second_normalized in NON_NAME_SINGLE_WORDS:
            return []
        if first_normalized in NAME_PREFIX_EXCLUSIONS or second_normalized in NAME_PREFIX_EXCLUSIONS:
            return []
        if first_normalized in NON_NAME_MULTIWORD_COMPONENTS or second_normalized in NON_NAME_MULTIWORD_COMPONENTS:
            return []
        if first_normalized in GEO_DIRECTION_WORDS or second_normalized in GEO_DIRECTION_WORDS:
            return []
        if first_normalized in GEO_REGION_ABBREVIATIONS or second_normalized in GEO_REGION_ABBREVIATIONS:
            return []
        if self._contains_phrase([first_normalized], GEO_REGION_PHRASES):
            return []
        if self._contains_phrase([second_normalized], GEO_REGION_PHRASES):
            return []

        full_normalized = self._normalize_text_phrase(f"{first} {second}")
        if full_normalized in non_name_terms:
            return []

        trailing_after_name = tail[match.end(2) :].strip()
        if trailing_after_name and not re.fullmatch(r"[.,!?;:)\]}\"']*", trailing_after_name):
            return []

        base_offset = contact_match.end() + bridge_end
        start_first = base_offset + match.start(1)
        end_first = base_offset + match.end(1)
        start_second = base_offset + match.start(2)
        end_second = base_offset + match.end(2)
        return [
            Span(start_first, end_first, "fn", first),
            Span(start_second, end_second, "ln", second),
        ]

    def _detect_contact_with_parenthetical_name_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        if not (EMAIL_RE.search(text) or PHONE_RE.search(text)):
            return []
        match = re.search(rf"\((?P<name>{NAME_WORD_PATTERN})\)", text, flags=re.UNICODE)
        if not match:
            return []
        value = match.group("name")
        normalized = value.lower()
        if normalized in CONTACT_PARENTHETICAL_QUALIFIER_WORDS:
            return []
        if normalized in NON_NAME_SINGLE_WORDS:
            return []
        if normalized in NAME_PREFIX_EXCLUSIONS:
            return []
        if normalized in NON_NAME_MULTIWORD_COMPONENTS or normalized in NON_NAME_PHRASE_HINTS:
            return []
        if normalized in GEO_DIRECTION_WORDS or normalized in GEO_REGION_ABBREVIATIONS:
            return []
        if self._contains_phrase([normalized], GEO_REGION_PHRASES):
            return []
        if self._normalize_text_phrase(value) in non_name_terms:
            return []
        return [Span(match.start("name"), match.end("name"), "fn", value)]

    def _detect_third_party_name_spans(
        self, text: str, previous_assistant_message: str | None, non_name_terms: set[str],
        *, third_party_question: bool,
    ) -> list[Span]:
        previous = previous_assistant_message or ""
        patterns = [THIRD_PARTY_SHARED_SURNAME_RE, FORMER_OWNER_SURNAME_RE, NAMED_BUYER_OR_CLIENT_RE, REALTOR_RELATIONSHIP_RE]
        if third_party_question:
            patterns.extend((THIRD_PARTY_GIVEN_NAMES_RE, THIRD_PARTY_SINGLE_GIVEN_NAME_RE))
        if third_party_question or MIXED_BUYER_VISITOR_INTRO_RE.match(text):
            patterns.append(LABELLED_BUYER_RE)
        if THIRD_PARTY_REGISTRATION_RE.search(previous):
            patterns.append(THIRD_PARTY_CONTACT_REPLY_RE)
        if re.search(r"\byour\s+(?:realtor|real estate agent)\b", previous, re.IGNORECASE):
            patterns.append(REALTOR_NAME_REPLY_RE)

        spans: list[Span] = []
        for pattern in patterns:
            allow_lowercase_given = pattern in {NAMED_BUYER_OR_CLIENT_RE, LABELLED_BUYER_RE}
            for match in pattern.finditer(text):
                groups = tuple(match.groupdict())
                values = [match[group] for group in groups]
                normalized = [self._normalize_text_phrase(value) for value in values]
                if (
                    any(
                        len(value) < 2 or value.isupper()
                        or (
                            not value[0].isupper()
                            and not (allow_lowercase_given and group == "first" and is_known_given_name(value))
                        )
                        or self._is_blocked_name_token(part) or part in non_name_terms
                        for group, value, part in zip(groups, values, normalized)
                    )
                    or " ".join(normalized) in non_name_terms
                    or self._looks_like_location_non_name_phrase(normalized, non_name_terms)
                    or self._looks_like_company_non_name_phrase(normalized)
                    or normalized[-1] in {"realty", "realtors", "brokerage"}
                ):
                    continue
                if pattern in {THIRD_PARTY_SHARED_SURNAME_RE, THIRD_PARTY_GIVEN_NAMES_RE} and not all(
                    is_known_given_name(value) for value in values[:2]
                ):
                    continue
                spans.extend(Span(*match.span(group), "pn", match[group]) for group in groups)
        return spans

    def _detect_contact_provision_name_spans(
        self, text: str, previous: str | None, non_name_terms: set[str], vault: PIIVault | None,
    ) -> list[Span]:
        if not CONTACT_PROVISION_OFFER_RE.search(previous or ""):
            return []
        working_text, offset, _ = self._strip_leading_acknowledgement_prefix(text)
        courtesy = CONTACT_PROVISION_COURTESY_RE.match(working_text)
        if courtesy:
            offset += courtesy.end()
            working_text = working_text[courtesy.end():]

        for pattern in CONTACT_PROVISION_PATTERNS:
            match = pattern.fullmatch(working_text)
            if not match:
                continue
            contacts = [match["contact"]]
            alternate = match.groupdict().get("alternate")
            if alternate:
                contacts.append(alternate)
            if any(contact.startswith("<") and (vault is None or not vault.has_token(contact)) for contact in contacts):
                # A polite name-first answer to the offer can still supply a name
                # when a single trailing phone placeholder has lost its binding.
                if not (
                    courtesy and len(contacts) == 1 and contacts[0].startswith("<ph_")
                    and match.start("contact") > match.end("last")
                ):
                    return []
            first, last = match["first"], match["last"]
            parts = [self._normalize_text_phrase(part) for part in (first, last)]
            lowercase_reply = bool(courtesy and first.islower() and last.islower() and is_known_given_name(first))
            if (
                not (first[0].isupper() and last[0].isupper() or lowercase_reply)
                or any(self._is_blocked_name_token(part) or part in non_name_terms for part in parts)
                or parts[-1] in _SIGNATURE_NON_PERSON_ENDINGS
                or " ".join(parts) in non_name_terms
                or not corroborates_name_pair(first, last)
                or not self._is_plausible_name_span(
                    working_text[match.start("first"):match.end("last")],
                    working_text, match.start("first"), match.end("last"),
                    assistant_requests_name=lowercase_reply, non_name_terms=non_name_terms,
                )
            ):
                return []
            return [
                Span(offset + match.start(group), offset + match.end(group), entity, match[group])
                for group, entity in (("first", "fn"), ("last", "ln"))
            ]
        return []

    def _detect_corroborated_signature_spans(
        self, text: str, previous_assistant_message: str | None, non_name_terms: set[str],
        *, vault: PIIVault | None, mixed_roles: bool,
    ) -> list[Span]:
        patterns = [BROKERAGE_SIGNOFF_NAME_RE, EMAIL_THEN_NAME_CLAUSE_RE, *_BOUNDED_CONTACT_SIGNATURE_PATTERNS]
        if mixed_roles:
            patterns.append(BROKERAGE_PHONE_SIGNOFF_RE)
        if self._assistant_requests_phone_contact(previous_assistant_message):
            patterns.extend((PHONE_REPLY_SIGNATURE_RE, *_PROMPTED_PHONE_SIGNATURE_PATTERNS))
        email_requested = self._assistant_requests_email_contact(previous_assistant_message)
        spans: list[Span] = []
        for pattern in patterns:
            for match in pattern.finditer(text):
                first, last = match["first"], match["last"]
                start, end = match.start("first"), match.end("last")
                value = text[start:end]
                contact = match.groupdict().get("contact")
                if contact and contact.startswith("<") and (vault is None or not vault.has_token(contact)):
                    continue
                if pattern in _BOUNDED_CONTACT_SIGNATURE_PATTERNS or pattern in _PROMPTED_PHONE_SIGNATURE_PATTERNS:
                    if last.casefold() in _SIGNATURE_NON_PERSON_ENDINGS:
                        continue
                    affiliation = match.groupdict().get("affiliation") or ""
                    if affiliation and not all(word[0].isupper() for word in affiliation.split()):
                        continue
                if (
                    self._normalize_text_phrase(value) in non_name_terms
                    or not first[0].isupper()
                    or not last[0].isupper()
                    or any(self._is_blocked_name_token(word.casefold()) for word in (first, last))
                    or not self._is_plausible_name_span(
                        value, text, start, end, assistant_requests_name=False, non_name_terms=non_name_terms,
                    )
                ):
                    continue

                # A contact-shaped message still needs evidence of identity.
                # An email matching the pair is sufficient. Otherwise, consult
                # the gazetteer only in the bounded signature or contact reply.
                email_matches_name = False
                if pattern is EMAIL_THEN_NAME_CLAUSE_RE:
                    local_part = match["email"].partition("@")[0].casefold()
                    email_matches_name = re.sub(r"[._-]", "", local_part) == (first + last).casefold()
                    if not email_matches_name and not email_requested:
                        continue
                if not email_matches_name and not corroborates_name_pair(first, last):
                    continue
                if pattern is AFFILIATED_VISITOR_SIGNATURE_RE and not is_known_given_name(first):
                    continue
                spans.extend((
                    Span(start, match.end("first"), "fn", first),
                    Span(match.start("last"), end, "ln", last),
                ))
        return spans

    def _detect_signature_tail_name_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        match = SIGNATURE_TAIL_NAME_RE.search(text)
        if not match:
            return []

        first = match.group("first")
        last = match.group("last")
        first_normalized = first.lower()
        last_normalized = last.lower()
        if first_normalized in NON_NAME_SINGLE_WORDS or last_normalized in NON_NAME_SINGLE_WORDS:
            return []
        if first_normalized in NAME_PREFIX_EXCLUSIONS or last_normalized in NAME_PREFIX_EXCLUSIONS:
            return []
        if first_normalized in NON_NAME_MULTIWORD_COMPONENTS or last_normalized in NON_NAME_MULTIWORD_COMPONENTS:
            return []
        if first_normalized in GEO_DIRECTION_WORDS or last_normalized in GEO_DIRECTION_WORDS:
            return []
        if first_normalized in GEO_REGION_ABBREVIATIONS or last_normalized in GEO_REGION_ABBREVIATIONS:
            return []
        if self._contains_phrase([first_normalized], GEO_REGION_PHRASES):
            return []
        if self._contains_phrase([last_normalized], GEO_REGION_PHRASES):
            return []

        full_normalized = self._normalize_text_phrase(f"{first} {last}")
        if full_normalized in non_name_terms:
            return []

        tail_tokens = [token.lower() for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", match.group("tail"))]
        has_brokerage_tail = any(
            token in SIGNATURE_BROKERAGE_CUES or re.fullmatch(r"c\d{1,3}", token) for token in tail_tokens
        )
        if not has_brokerage_tail:
            return []

        return [Span(match.start("first"), match.end("last"), "name", f"{first} {last}")]

    def _detect_closing_signature_name_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        match = CLOSING_SIGNATURE_NAME_RE.search(text)
        if not match:
            return []

        prefix_text = text[: match.start()].strip()
        if len(re.findall(NAME_WORD_PATTERN, prefix_text, flags=re.UNICODE)) < 4:
            return []

        first = match.group("first")
        middle = match.group("middle")
        last = match.group("last")
        if not first[:1].isupper() or not last[:1].isupper():
            return []

        if any(self._is_blocked_name_token(token) for token in (first.lower(), last.lower())):
            return []

        full_value = f"{first} {middle} {last}" if middle else f"{first} {last}"
        full_normalized = self._normalize_text_phrase(full_value)
        if full_normalized in non_name_terms:
            return []

        lower_words = full_normalized.split()
        if self._looks_like_location_non_name_phrase(lower_words, non_name_terms):
            return []
        if self._looks_like_geo_non_name_phrase(lower_words, non_name_terms):
            return []
        if self._looks_like_company_non_name_phrase(lower_words):
            return []

        return [Span(match.start("first"), match.end("last"), "name", full_value)]

    def _detect_terminal_signature_name_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        match = SIGNATURE_DELIMITED_NAME_RE.search(text)
        if not match:
            return []

        delimiter = match.group("delimiter")
        if delimiter == "(" and not match.group("closing"):
            return []

        prefix_text = text[: match.start()].strip()
        if len(re.findall(NAME_WORD_PATTERN, prefix_text, flags=re.UNICODE)) < 4:
            return []

        prefix_normalized = re.sub(r"\s+", " ", prefix_text.lower())
        if not any(cue in prefix_normalized for cue in SIGNATURE_CONTEXT_CUES):
            return []

        first = match.group("first")
        middle = match.group("middle")
        last = match.group("last")
        if not first[:1].isupper() or not last[:1].isupper():
            return []

        token_norms = [first.lower(), last.lower()]
        if any(self._is_blocked_name_token(token) for token in token_norms):
            return []

        full_value = f"{first} {middle} {last}" if middle else f"{first} {last}"
        full_normalized = self._normalize_text_phrase(full_value)
        if full_normalized in non_name_terms:
            return []

        lower_words = full_normalized.split()
        if self._looks_like_location_non_name_phrase(lower_words, non_name_terms):
            return []
        if self._looks_like_geo_non_name_phrase(lower_words, non_name_terms):
            return []
        if self._looks_like_company_non_name_phrase(lower_words):
            return []

        return [Span(match.start("first"), match.end("last"), "name", full_value)]

    def _detect_realtor_pair_intro_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        match = REALTOR_PAIR_INTRO_RE.match(text)
        if not match:
            return []

        f1 = match.group("f1")
        l1 = match.group("l1")
        f2 = match.group("f2")
        l2 = match.group("l2")
        tokens = [f1, l1, f2, l2]
        lower_tokens = [token.lower() for token in tokens]
        if any(token in NON_NAME_SINGLE_WORDS for token in lower_tokens):
            return []
        if any(token in NAME_PREFIX_EXCLUSIONS for token in lower_tokens):
            return []
        if any(token in NON_NAME_MULTIWORD_COMPONENTS for token in lower_tokens):
            return []
        if any(token in GEO_DIRECTION_WORDS for token in lower_tokens):
            return []
        if any(token in GEO_REGION_ABBREVIATIONS for token in lower_tokens):
            return []
        if any(self._contains_phrase([token], GEO_REGION_PHRASES) for token in lower_tokens):
            return []

        if any(self._normalize_text_phrase(token) in non_name_terms for token in tokens):
            return []

        return [
            Span(match.start("f1"), match.end("f1"), "fn", f1),
            Span(match.start("l1"), match.end("l1"), "ln", l1),
            Span(match.start("f2"), match.end("f2"), "mn1", f2),
            Span(match.start("l2"), match.end("l2"), "mn2", l2),
        ]

    def _detect_bound_name_reply_spans(
        self,
        text: str,
        vault: PIIVault,
        request_type: str | None,
        previous_assistant_message: str | None,
        non_name_terms: set[str],
    ) -> list[Span]:
        if request_type == "first":
            match = PROMPTED_FIRST_BEFORE_BOUND_LAST_RE.fullmatch(text)
            anchor_entity, name_entity = "ln", "fn"
        elif request_type == "last":
            match = PROMPTED_LAST_AFTER_BOUND_FIRST_RE.fullmatch(text)
            anchor_entity, name_entity = "fn", "ln"
        else:
            match = None
        if not match and request_type != "first":
            correction = BOUND_LAST_CORRECTION_RE.fullmatch(text)
            if correction and (request_type == "last" or self._assistant_requests_phone_contact(previous_assistant_message)):
                match = correction
                anchor_entity = name_entity = "ln"
        if not match:
            return []

        anchor, name = match["anchor"], match["name"]
        normalized_name = self._normalize_text_phrase(name)
        if (
            not name[0].isupper()
            or self._is_blocked_name_token(name.casefold())
            or name.casefold() in PROMPTED_NAME_REPLY_NON_NAME_STARTERS
            or normalized_name in non_name_terms
        ):
            return []

        anchor_is_token = anchor.startswith("<")
        if anchor_is_token:
            bound_name = vault.get(anchor)
        else:
            bound_name = next((
                value for token, value in vault.items().items()
                if token.startswith(f"<{anchor_entity}_") and value.casefold() == anchor.casefold()
            ), None)
        if not bound_name or name.casefold() == bound_name.casefold():
            return []
        parts = (name, bound_name) if name_entity == "fn" else (bound_name, name)
        full_name = self._normalize_text_phrase(" ".join(parts))
        if full_name in non_name_terms or is_registered_suffixed_term(full_name, non_name_terms):
            return []

        # A surname extension registers separately so earlier references keep their binding.
        spans = [Span(*match.span("name"), name_entity, name)]
        if not anchor_is_token:
            spans.append(Span(*match.span("anchor"), anchor_entity, anchor))
        return spans

    def _detect_name_correction_spans(
        self,
        text: str,
        vault: PIIVault,
        previous_assistant_message: str | None,
        non_name_terms: set[str],
    ) -> list[Span]:
        fn_token = vault.latest_token_for_entity("fn")
        ln_token = vault.latest_token_for_entity("ln")
        known_first = vault.get(fn_token) if fn_token else ""
        known_last = vault.get(ln_token) if ln_token else ""
        if not known_first or not known_last:
            return []

        one_word_match = re.match(rf"^\s*({NAME_WORD_PATTERN})\s*$", text, flags=re.UNICODE)
        if one_word_match:
            candidate = one_word_match.group(1)
            candidate_normalized = candidate.lower()
            normalized_value = self._normalize_text_phrase(candidate)
            if (
                candidate_normalized not in NON_NAME_SINGLE_WORDS
                and candidate_normalized not in NAME_PREFIX_EXCLUSIONS
                and candidate_normalized not in NON_NAME_MULTIWORD_COMPONENTS
                and candidate_normalized not in NON_NAME_PHRASE_HINTS
                and candidate_normalized not in GEO_DIRECTION_WORDS
                and candidate_normalized not in GEO_REGION_ABBREVIATIONS
                and not self._contains_phrase([candidate_normalized], GEO_REGION_PHRASES)
                and normalized_value not in non_name_terms
            ):
                if self._is_similar_name_token(normalized_value, self._normalize_text_phrase(known_last)):
                    return [Span(one_word_match.start(1), one_word_match.end(1), "ln", candidate, prefer_latest=True)]
                if (
                    len(candidate) > 1
                    and candidate[0].isupper()
                    and normalized_value != self._normalize_text_phrase(known_first)
                    and previous_assistant_message
                ):
                    prompt = " ".join(previous_assistant_message.casefold().split())
                    known_names = (
                        f"{fn_token} {ln_token}",
                        " ".join(f"{known_first} {known_last}".casefold().split()),
                    )
                    for known_name in known_names:
                        greeting = f"thanks, {known_name}"
                        if prompt.startswith(greeting) and CONFIRMED_NAME_PHONE_FOLLOWUP_RE.fullmatch(
                            prompt, len(greeting),
                        ):
                            # Keep the previously confirmed surname binding intact.
                            return [Span(one_word_match.start(1), one_word_match.end(1), "ln", candidate)]

        negative_tail_match = re.match(rf"^\s*({NAME_WORD_PATTERN})\b(?P<tail>.+)$", text, flags=re.UNICODE)
        if negative_tail_match and NAME_CORRECTION_NEGATIVE_CONTACT_TAIL_RE.match(negative_tail_match.group("tail")):
            candidate = negative_tail_match.group(1)
            candidate_normalized = candidate.lower()
            if (
                candidate_normalized not in NON_NAME_SINGLE_WORDS
                and candidate_normalized not in NAME_PREFIX_EXCLUSIONS
                and candidate_normalized not in NON_NAME_MULTIWORD_COMPONENTS
                and candidate_normalized not in NON_NAME_PHRASE_HINTS
                and candidate_normalized not in GEO_DIRECTION_WORDS
                and candidate_normalized not in GEO_REGION_ABBREVIATIONS
                and not self._contains_phrase([candidate_normalized], GEO_REGION_PHRASES)
                and self._normalize_text_phrase(candidate) not in non_name_terms
                and self._is_similar_name_token(
                    self._normalize_text_phrase(candidate),
                    self._normalize_text_phrase(known_last),
                )
            ):
                return [
                    Span(
                        negative_tail_match.start(1),
                        negative_tail_match.end(1),
                        "ln",
                        candidate,
                        prefer_latest=True,
                    )
                ]

        match = re.match(rf"^\s*({NAME_WORD_PATTERN})\s+({NAME_WORD_PATTERN})\b", text, flags=re.UNICODE)
        if not match:
            return []

        first = match.group(1)
        second = match.group(2)
        first_normalized = self._normalize_text_phrase(first)
        known_first_normalized = self._normalize_text_phrase(known_first)
        second_normalized = second.lower()
        if not first_normalized or first_normalized != known_first_normalized:
            return []
        if second_normalized in NON_NAME_SINGLE_WORDS or second_normalized in NAME_PREFIX_EXCLUSIONS:
            return []
        if second_normalized in NON_NAME_MULTIWORD_COMPONENTS or second_normalized in NON_NAME_PHRASE_HINTS:
            return []
        if second_normalized in GEO_DIRECTION_WORDS or second_normalized in GEO_REGION_ABBREVIATIONS:
            return []
        if self._contains_phrase([second_normalized], GEO_REGION_PHRASES):
            return []
        if self._normalize_text_phrase(second) in non_name_terms:
            return []

        known_last_normalized = self._normalize_text_phrase(known_last)
        if not self._is_similar_name_token(self._normalize_text_phrase(second), known_last_normalized):
            return []

        tail_after_second = text[match.end(2) :]
        tail_after_second_stripped = tail_after_second.strip()
        if tail_after_second_stripped and not (
            tail_after_second_stripped[0] in {",", ".", "!", "?", ";", ":"}
            or EMAIL_RE.match(tail_after_second_stripped)
            or PHONE_RE.match(tail_after_second_stripped)
        ):
            return []

        return [Span(match.start(2), match.end(2), "ln", second, prefer_latest=True)]

    def _detect_name_labelled_reply_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        reversed_match = REVERSED_NAME_LABEL_RE.search(text)
        if reversed_match:
            label = re.sub(r"\s+", " ", reversed_match.group("label").strip().lower())
            value_text = reversed_match.group("name")
            token_matches = list(re.finditer(NAME_WORD_PATTERN, value_text, flags=re.UNICODE))
            if token_matches:
                first_token = token_matches[0].group(0)
                first_normalized = first_token.lower().rstrip(".")
                full_normalized = self._normalize_text_phrase(value_text)
                is_explicit_last_label = "last" in label or "surname" in label or "family" in label
                allowed_initial = is_explicit_last_label and len(first_token.rstrip(".")) == 1
                if (
                    (allowed_initial or not self._is_blocked_name_token(first_normalized))
                    and full_normalized not in non_name_terms
                ):
                    if "first" in label:
                        return [
                            Span(
                                reversed_match.start("name") + token_matches[0].start(),
                                reversed_match.start("name") + token_matches[0].end(),
                                "fn",
                                first_token,
                            )
                        ]
                    if "last" in label or "surname" in label or "family" in label:
                        return [
                            Span(
                                reversed_match.start("name") + token_matches[0].start(),
                                reversed_match.start("name") + token_matches[0].end(),
                                "ln",
                                first_token,
                            )
                        ]
                    if len(token_matches) == 1:
                        return [
                            Span(
                                reversed_match.start("name") + token_matches[0].start(),
                                reversed_match.start("name") + token_matches[0].end(),
                                "fn",
                                first_token,
                            )
                        ]
                    return [Span(reversed_match.start("name"), reversed_match.end("name"), "name", value_text)]

        for pattern in (NAME_LABELLED_REPLY_RE, NAME_LABELLED_REPLY_ALT_RE, LAST_NAME_LABELLED_REPLY_SPACE_RE,
                        CONFIRMED_EMAIL_SURNAME_REPLY_RE):
            match = pattern.match(text)
            if not match:
                continue
            if pattern is NAME_LABELLED_REPLY_RE and re.match(r"\s+is\b", text[match.end():], re.IGNORECASE):
                # 'Avery last name is Doyon' asserts Doyon, not Avery, as ln.
                # Leave the explicit assertion to inline parsing below; preserve
                # the older reversed shorthand 'Doyon last name'.
                continue

            value = match.group("name")
            normalized = value.lower()
            if pattern is CONFIRMED_EMAIL_SURNAME_REPLY_RE and (
                self._is_blocked_name_token(normalized)
                or normalized in {"unknown", "none", "null", "unavailable", "optional"}
            ):
                continue
            if normalized in NON_NAME_SINGLE_WORDS:
                continue
            if normalized in NAME_PREFIX_EXCLUSIONS:
                continue
            if normalized in NON_NAME_MULTIWORD_COMPONENTS:
                continue
            if normalized in NON_NAME_PHRASE_HINTS:
                continue
            if normalized in GEO_REGION_ABBREVIATIONS:
                continue
            if self._contains_phrase([normalized], GEO_REGION_PHRASES):
                continue
            if self._normalize_text_phrase(value) in non_name_terms:
                continue

            label = re.sub(r"\s+", " ", match.group("label").strip().lower())
            entity_key = "fn" if "first" in label else "ln"
            return [Span(match.start("name"), match.end("name"), entity_key, value)]

        inline_last_match = INLINE_LAST_NAME_IS_RE.search(text)
        if inline_last_match:
            value = inline_last_match.group("name")
            normalized = value.lower()
            if normalized in NON_NAME_SINGLE_WORDS:
                return []
            if normalized in NAME_PREFIX_EXCLUSIONS:
                return []
            if normalized in NON_NAME_MULTIWORD_COMPONENTS:
                return []
            if normalized in NON_NAME_PHRASE_HINTS:
                return []
            if normalized in GEO_REGION_ABBREVIATIONS:
                return []
            if self._contains_phrase([normalized], GEO_REGION_PHRASES):
                return []
            if self._normalize_text_phrase(value) in non_name_terms:
                return []
            return [Span(inline_last_match.start("name"), inline_last_match.end("name"), "ln", value)]

        return []

    def _detect_keyed_name_value_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        spans: list[Span] = []
        for match in KEYED_NAME_VALUE_RE.finditer(text):
            label = re.sub(r"\s+", " ", match.group("label").strip().lower())
            value_text = match.group("value")
            if "first" not in label and "last" not in label:
                trimmed_value, _trimmed_chars = self._extract_name_intro_candidate(value_text)
                if trimmed_value:
                    value_text = trimmed_value
            token_matches = list(re.finditer(r"[A-Za-z][A-Za-z'\-]*", value_text))
            if not token_matches:
                continue

            has_first = "first" in label
            has_last = "last" in label

            if has_first and not has_last:
                token = token_matches[0].group(0)
                normalized = token.lower()
                if normalized in NON_NAME_SINGLE_WORDS or normalized in non_name_terms:
                    continue
                if not token[:1].isupper():
                    continue
                spans.append(
                    Span(
                        match.start("value") + token_matches[0].start(),
                        match.start("value") + token_matches[0].end(),
                        "fn",
                        token,
                    )
                )
                continue

            if has_last and not has_first:
                token = token_matches[0].group(0)
                normalized = token.lower()
                if normalized in NON_NAME_SINGLE_WORDS or normalized in non_name_terms:
                    continue
                if len(token) > 1 and not token[:1].isupper():
                    continue
                spans.append(
                    Span(
                        match.start("value") + token_matches[0].start(),
                        match.start("value") + token_matches[0].end(),
                        "ln",
                        token,
                    )
                )
                continue

            # Generic "name/names" keys: capture first+last when present, including
            # one-letter last initials (common CRM entry pattern).
            first = token_matches[0].group(0)
            first_normalized = first.lower()
            if first_normalized in NON_NAME_SINGLE_WORDS or first_normalized in non_name_terms:
                continue

            if len(token_matches) >= 3:
                full_value = value_text[: token_matches[2].end()].strip()
                full_normalized = self._normalize_text_phrase(full_value)
                token_norms = [token_matches[idx].group(0).lower().rstrip(".") for idx in range(3)]
                if any(self._is_blocked_name_token(token) for idx, token in enumerate(token_norms) if idx != 1):
                    continue
                if full_normalized in non_name_terms:
                    continue
                spans.append(
                    Span(
                        match.start("value") + token_matches[0].start(),
                        match.start("value") + token_matches[2].end(),
                        "name",
                        full_value,
                    )
                )
                continue

            if len(token_matches) >= 2:
                second = token_matches[1].group(0)
                second_normalized = second.lower()
                if second_normalized in NON_NAME_SINGLE_WORDS:
                    continue
                if second_normalized in non_name_terms and len(second) > 1:
                    continue
                spans.append(
                    Span(
                        match.start("value") + token_matches[0].start(),
                        match.start("value") + token_matches[0].end(),
                        "fn",
                        first,
                    )
                )
                spans.append(
                    Span(
                        match.start("value") + token_matches[1].start(),
                        match.start("value") + token_matches[1].end(),
                        "ln",
                        second,
                    )
                )
            else:
                spans.append(
                    Span(
                        match.start("value") + token_matches[0].start(),
                        match.start("value") + token_matches[0].end(),
                        "fn",
                        first,
                    )
                )
        return spans

    def _detect_email_phone_spans_regex(self, text: str, previous_assistant_message: str | None) -> list[Span]:
        spans: list[Span] = []

        for match in EMAIL_RE.finditer(text):
            spans.append(Span(match.start(), match.end(), "em", match.group(0)))

        # Scan each side independently so a price's trailing digits cannot become a country code.
        phone_number_requested = PHONE_NUMBER_QUESTION_RE.search(previous_assistant_message or "")
        start = 0
        for price in (*PRICE_AMOUNT_RE.finditer(text), None):
            end = price.start() if price else len(text)
            for match in PHONE_RE.finditer(text, start, end):
                number = match[0]
                compact_twelve = len(number) == 12 and number.isdecimal()
                if compact_twelve and number.startswith("52"):
                    # A bare 12-digit candidate needs the label or reply path below.
                    continue
                if (compact_twelve or number.startswith("+52")) and PROPERTY_NUMBER_LABEL_RE.search(
                    text, max(0, match.start() - 64), match.start(),
                ):
                    continue
                spans.append(Span(*match.span(), "ph", number))
            spans.extend(
                Span(*match.span("number"), "ph", match["number"])
                for match in MEXICO_LABELLED_PHONE_RE.finditer(text, start, end)
            )
            if phone_number_requested:
                reply = MEXICO_PHONE_REPLY_RE.fullmatch(text, start, end)
                if reply:
                    spans.append(Span(*reply.span("number"), "ph", reply["number"]))
            if price:
                start = price.end()

        for match in WHATSAPP_BRAZIL_MOBILE_RE.finditer(text):
            spans.append(Span(match.start("number"), match.end("number"), "ph", match["number"]))

        return spans

    def _detect_prompted_spaced_email_spans(
        self,
        text: str,
        previous_assistant_message: str | None,
    ) -> list[Span]:
        if not self._assistant_requests_email_contact(previous_assistant_message):
            return []

        domain_gap = PROMPTED_EMAIL_DOMAIN_GAP_RE.fullmatch(text)
        if domain_gap:
            start, end = domain_gap.span("email")
            value = f"{domain_gap['local']}@{domain_gap['domain']}"
            return [Span(start, end, "em", value)]

        spans: list[Span] = []
        for match in EMAIL_RE.finditer(text):
            prefix = text[: match.start()]
            fragment_match = re.search(r"(?P<fragment>[A-Za-z0-9._%+-]{1,48})\s+$", prefix)
            if not fragment_match:
                continue

            fragment = fragment_match.group("fragment")
            local_part = match.group(0).split("@", 1)[0]
            domain = match.group(0).split("@", 1)[1].lower()
            fragment_normalized = fragment.strip("._%+-").lower()
            has_digit_fragment = any(char.isdigit() for char in fragment)
            has_common_short_local = (
                len(local_part) <= 3
                and domain in COMMON_CONSUMER_EMAIL_DOMAINS
                and len(fragment_normalized) >= 4
                and any(char.isalpha() for char in fragment_normalized)
                and fragment_normalized not in SPACED_EMAIL_PREFIX_EXCLUSIONS
            )
            if not has_digit_fragment and not has_common_short_local:
                continue

            if has_digit_fragment and len(local_part) >= 6:
                continue

            value = f"{fragment}{match.group(0)}"
            spans.append(Span(fragment_match.start("fragment"), match.end(), "em", value))

        return spans

    def _detect_prompted_unusual_phone_spans(
        self,
        text: str,
        previous_assistant_message: str | None,
    ) -> list[Span]:
        if not self._assistant_requests_phone_contact(previous_assistant_message):
            return []

        en_dash_match = PROMPTED_EN_DASH_PHONE_RE.fullmatch(text)
        if en_dash_match:
            start, end = en_dash_match.span("number")
            return [Span(start, end, "ph", en_dash_match["number"])]

        spans: list[Span] = []
        for match in PROMPTED_UNUSUAL_PHONE_RE.finditer(text):
            digits = re.sub(r"\D", "", match.group(0))
            if len(digits) != 10:
                continue
            normalized = f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
            spans.append(Span(match.start(), match.end(), "ph", normalized))
        return spans

    def _detect_opening_name_spans(self, text: str, non_name_terms: set[str]) -> list[Span]:
        match = OPENING_IM_NAME_RE.match(text) or OPENING_ITS_HERE_NAME_RE.match(text)
        if not match:
            return []

        value = match["name"]
        parts = value.split()
        normalized = [self._normalize_text_phrase(part) for part in parts]
        if (
            not all(part[0].isupper() for part in parts)
            or any(self._is_blocked_name_token(part) or part in WEAK_NAME_INTRO_NON_NAME_STARTS
                   or part in non_name_terms for part in normalized)
            or self._normalize_text_phrase(value) in non_name_terms
            or self._looks_like_geo_non_name_phrase(normalized, non_name_terms)
            or self._looks_like_location_non_name_phrase(normalized, non_name_terms)
        ):
            return []
        if len(parts) == 1 and is_known_given_name(value):
            return [Span(*match.span("name"), "fn", value)]
        if len(parts) == 2 and corroborates_name_pair(*parts):
            return [Span(*match.span("name"), "name", value)]
        return []

    def _detect_name_spans_heuristic(
        self,
        text: str,
        assistant_requests_name: bool,
        non_name_terms: set[str],
    ) -> list[Span]:
        spans: list[Span] = []

        for match in RELATED_PERSON_FULL_NAME_RE.finditer(text):
            first = match.group("first")
            last = match.group("last")
            normalized_parts = [
                self._normalize_text_phrase(first),
                self._normalize_text_phrase(last),
            ]
            if any(self._is_blocked_name_token(part) for part in normalized_parts):
                continue
            if any(part in non_name_terms for part in normalized_parts):
                continue
            if self._looks_like_location_non_name_phrase(normalized_parts, non_name_terms):
                continue
            spans.extend(
                (
                    Span(match.start("first"), match.end("first"), "fn", first),
                    Span(match.start("last"), match.end("last"), "ln", last),
                )
            )

        for match in THIS_IS_NAME_WITH_CONTEXT_RE.finditer(text):
            full_value = f"{match.group('first')} {match.group('last')}"
            if self._is_plausible_name_span(
                full_value,
                text,
                match.start("first"),
                match.end("last"),
                assistant_requests_name=assistant_requests_name,
                non_name_terms=non_name_terms,
            ):
                spans.append(Span(match.start("first"), match.end("last"), "name", full_value))

        for match in NAME_INTRO_RE.finditer(text):
            value, keep_chars = self._trim_trailing_name_noise(match.group("candidate"))
            cue = (match.group("cue") or "").lower()
            if cue.startswith("my n") or cue.startswith(("name's", "name’s")):
                intro_value, intro_chars = self._extract_name_intro_candidate(match.group("candidate"))
                if intro_value:
                    value, keep_chars = intro_value, intro_chars
            if self._is_plausible_name_span(
                value,
                text,
                match.start("candidate"),
                match.start("candidate") + keep_chars,
                assistant_requests_name=assistant_requests_name,
                non_name_terms=non_name_terms,
            ):
                spans.append(
                    Span(
                        match.start("candidate"),
                        match.start("candidate") + keep_chars,
                        "name",
                        value,
                    )
                )

        for match in CASUAL_IM_NAME_INTRO_RE.finditer(text):
            value = match.group("name")
            normalized = value.lower()
            if normalized in NON_NAME_SINGLE_WORDS or normalized in non_name_terms:
                continue
            if self._is_blocked_name_token(normalized):
                continue
            spans.append(Span(match.start("name"), match.end("name"), "fn", value))

        here_intro = CASUAL_HERE_NAME_INTRO_RE.fullmatch(text)
        if here_intro:
            value = here_intro["name"]
            if (
                value[0].isupper()
                and not self._is_blocked_name_token(value.lower())
                and self._normalize_text_phrase(value) not in non_name_terms
            ):
                spans.append(Span(here_intro.start("name"), here_intro.end("name"), "fn", value))

        for match in COORDINATED_FULL_NAMES_RE.finditer(text):
            context_before = text[max(0, match.start() - 70) : match.start()].lower()
            if not any(cue in context_before for cue in COORDINATED_NAME_CONTEXT_CUES):
                continue

            first_pair = f"{match.group('first1')} {match.group('last1')}"
            second_pair = f"{match.group('first2')} {match.group('last2')}"

            if self._is_plausible_name_span(
                first_pair,
                text,
                match.start("first1"),
                match.end("last1"),
                assistant_requests_name=assistant_requests_name,
                non_name_terms=non_name_terms,
            ):
                spans.append(Span(match.start("first1"), match.end("last1"), "name", first_pair))

            if self._is_plausible_name_span(
                second_pair,
                text,
                match.start("first2"),
                match.end("last2"),
                assistant_requests_name=assistant_requests_name,
                non_name_terms=non_name_terms,
            ):
                spans.append(Span(match.start("first2"), match.end("last2"), "name", second_pair))

        for match in COORDINATED_NAME_RE.finditer(text):
            context_before = text[max(0, match.start() - 50) : match.start()].lower()
            if not any(cue in context_before for cue in COORDINATED_NAME_CONTEXT_CUES):
                continue
            value, keep_chars = self._trim_trailing_name_noise(match.group(0))
            if self._is_plausible_name_span(
                value,
                text,
                match.start(),
                match.start() + keep_chars,
                assistant_requests_name=assistant_requests_name,
                non_name_terms=non_name_terms,
            ):
                spans.append(Span(match.start(), match.start() + keep_chars, "name", value))

        if not spans and NAME_REPLY_RE.match(text):
            clean = text.strip().rstrip(".!?")
            start = text.find(clean)
            end = start + len(clean)
            if self._is_plausible_name_span(
                clean,
                text,
                start,
                end,
                assistant_requests_name=assistant_requests_name,
                non_name_terms=non_name_terms,
            ):
                spans.append(Span(start, end, "name", clean))

        return spans

    @staticmethod
    def _is_plausible_name_span(
        value: str,
        source_text: str,
        start: int,
        end: int,
        assistant_requests_name: bool,
        non_name_terms: set[str],
    ) -> bool:
        words = re.findall(r"[A-Za-z][A-Za-z'\-]*", value)
        if not words:
            return False
        if len(words) > 5:
            return False

        lower_words = [w.lower() for w in words]
        source_words = re.findall(r"[A-Za-z][A-Za-z'\-]*", source_text)
        context_before = source_text[max(0, start - 40) : start].lower()
        context_after = source_text[end : min(len(source_text), end + 40)].lower()
        weak_intro = WEAK_NAME_INTRO_BEFORE_VALUE_RE.search(context_before)
        has_name_cue = bool(weak_intro) or any(cue in context_before for cue in NAME_CONTEXT_CUES) or any(
            cue in context_after for cue in NAME_CONTEXT_CUES
        )
        short_word_indexes = [idx for idx, word in enumerate(words) if len(word) <= 1]
        if short_word_indexes:
            middle_initial_only = (
                has_name_cue
                and len(words) >= 3
                and all(0 < idx < len(words) - 1 for idx in short_word_indexes)
            )
            if not middle_initial_only:
                return False

        if lower_words[0] in NAME_PREFIX_EXCLUSIONS:
            return False
        if len(words) >= 2 and lower_words[0] in {"thank", "thanks", "thx", "ty", "thankyou"}:
            return False
        if len(words) >= 2 and lower_words[0] in {"yes", "no"}:
            return False
        if len(words) >= 2 and lower_words[0] in GEO_DIRECTION_WORDS:
            return False

        if PIIEngine._looks_like_location_non_name_phrase(lower_words, non_name_terms):
            return False
        if PIIEngine._looks_like_geo_non_name_phrase(lower_words, non_name_terms):
            return False
        if PIIEngine._looks_like_company_non_name_phrase(lower_words):
            return False

        if len(words) > 1 and any(w in NON_NAME_MULTIWORD_COMPONENTS for w in lower_words):
            return False

        if len(words) >= 2 and value.isupper() and lower_words[0] in PROMPTED_NAME_REPLY_NON_NAME_STARTERS:
            if not (has_name_cue or assistant_requests_name):
                return False

        if len(words) >= 2 and lower_words[0] in NON_NAME_SINGLE_WORDS and not (has_name_cue or assistant_requests_name):
            return False
        if (
            len(words) == 2
            and lower_words[1] in {"east", "west", "north", "south"}
            and len(lower_words[0]) >= 5
            and not (has_name_cue or assistant_requests_name)
        ):
            return False

        if weak_intro:
            first = lower_words[0]
            if first in WEAK_NAME_INTRO_NON_NAME_STARTS or first in NON_NAME_SINGLE_WORDS:
                return False
            if not assistant_requests_name and not all(word[0].isupper() for word in words[:3]):
                if len(words) > 2 or not is_known_given_name(words[0]):
                    return False
            if len(words) >= 2 and value.isupper():
                return False
            if len(words) >= 3 and any(word in NON_NAME_PHRASE_HINTS for word in lower_words[:3]):
                return False

        if len(words) >= 3:
            non_name_hint_hits = sum(1 for word in lower_words if word in NON_NAME_PHRASE_HINTS)
            if non_name_hint_hits >= 3:
                return False
            if non_name_hint_hits >= 2 and not (has_name_cue or assistant_requests_name):
                return False

        normalized_span = PIIEngine._normalize_text_phrase(value)
        if normalized_span in HARDCODED_NON_NAME_PHRASES:
            return False
        if normalized_span and normalized_span in non_name_terms and not (has_name_cue or assistant_requests_name):
            return False

        prev_word_match = re.search(r"([a-z][a-z'\-]*)\s*$", context_before)
        if prev_word_match and prev_word_match.group(1) in NAME_PREFIX_EXCLUSIONS:
            return False

        if len(words) == 1:
            single = lower_words[0]
            if single in NON_NAME_SINGLE_WORDS:
                return False

            if single in non_name_terms and not (has_name_cue or assistant_requests_name):
                return False

            # Single-token names are high-risk false positives. Accept them when:
            # - explicit name cues exist in nearby user text, or
            # - previous assistant prompt asked for a name.
            # Otherwise, only accept if the whole user text is exactly one word and
            # the assistant explicitly asked for name.
            if has_name_cue:
                return True
            if assistant_requests_name and len(source_words) == 1:
                return True
            return False

        # For multi-word spans, require at least one token with uppercase initial unless
        # explicit name cues are present.
        if not any(w[0].isupper() for w in words):
            if not (has_name_cue or assistant_requests_name):
                return False

        return True

    @staticmethod
    def _contains_phrase(words: list[str], phrases: set[str], max_words: int = 4) -> bool:
        if not words:
            return False
        upper = min(max_words, len(words))
        for width in range(upper, 0, -1):
            for idx in range(0, len(words) - width + 1):
                if " ".join(words[idx : idx + width]) in phrases:
                    return True
        return False

    @staticmethod
    def _looks_like_geo_non_name_phrase(lower_words: list[str], non_name_terms: set[str]) -> bool:
        if not lower_words:
            return False
        normalized_phrase = " ".join(lower_words)
        if normalized_phrase in GEO_REGION_PHRASES and len(lower_words) >= 2:
            return True
        if len(lower_words) == 2 and lower_words[1] in GEO_REGION_ABBREVIATIONS:
            return True

        has_allowlisted_geo_term = PIIEngine._contains_phrase(lower_words, non_name_terms)

        has_region = PIIEngine._contains_phrase(lower_words, GEO_REGION_PHRASES) or any(
            word in GEO_REGION_ABBREVIATIONS for word in lower_words
        )
        has_direction = any(word in GEO_DIRECTION_WORDS for word in lower_words)
        has_county = "county" in lower_words
        if has_allowlisted_geo_term and (has_region or has_direction):
            return True
        if has_county and has_region:
            return True
        if has_direction and has_region:
            return True
        return False

    @staticmethod
    def _count_matching_phrases(words: list[str], phrases: set[str], max_words: int = 4) -> int:
        if not words:
            return 0
        seen: set[str] = set()
        upper = min(max_words, len(words))
        for width in range(upper, 0, -1):
            for idx in range(0, len(words) - width + 1):
                candidate = " ".join(words[idx : idx + width])
                if candidate in phrases:
                    seen.add(candidate)
        return len(seen)

    @staticmethod
    def _looks_like_location_non_name_phrase(lower_words: list[str], non_name_terms: set[str]) -> bool:
        if not lower_words or not non_name_terms:
            return False
        normalized_text = " ".join(lower_words)
        has_allowlisted_geo_term = PIIEngine._contains_phrase(lower_words, non_name_terms)
        if not has_allowlisted_geo_term:
            return False

        if any(normalized_text.startswith(f"{cue} ") for cue in LOCATION_CUE_PHRASES):
            return True
        if any(normalized_text.endswith(f" {cue}") for cue in LOCATION_CUE_PHRASES):
            return True
        if any(f" {cue} " in normalized_text for cue in LOCATION_CUE_PHRASES):
            return True
        if PIIEngine._count_matching_phrases(lower_words, non_name_terms) >= 2:
            return True
        return False

    @staticmethod
    def _is_blocked_name_token(normalized: str) -> bool:
        return (
            normalized in NON_NAME_SINGLE_WORDS
            or normalized in NAME_PREFIX_EXCLUSIONS
            or normalized in NON_NAME_MULTIWORD_COMPONENTS
            or normalized in NON_NAME_PHRASE_HINTS
            or normalized in GEO_DIRECTION_WORDS
            or normalized in GEO_REGION_ABBREVIATIONS
            or PIIEngine._contains_phrase([normalized], GEO_REGION_PHRASES)
        )

    @staticmethod
    def _looks_like_company_non_name_phrase(lower_words: list[str]) -> bool:
        if len(lower_words) < 2:
            return False
        if lower_words[0] == "utility" or lower_words[-1] == "concierge":
            return True
        keyword_hits = sum(1 for word in lower_words if word in BUSINESS_NAME_KEYWORDS)
        if keyword_hits >= 1:
            return True
        return False

    @staticmethod
    def _normalize_text_phrase(value: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9'\-\s]", " ", value).strip().lower())

    @staticmethod
    def _strip_leading_acknowledgement_prefix(text: str) -> tuple[str, int, bool]:
        match = ACKNOWLEDGEMENT_PREFIX_RE.match(text)
        if not match:
            return text, 0, False

        stripped = text[match.end() :]
        if not stripped.strip():
            return text, 0, False

        return stripped, match.end(), True

    def _should_suppress_name_detection(
        self,
        text: str,
        previous_assistant_message: str | None,
        assistant_name_request_type: str | None,
        non_name_terms: set[str],
    ) -> bool:
        if self._looks_like_assistant_greeting(text, non_name_terms):
            return True
        channel_choice = PORTUGUESE_CHANNEL_CHOICE_RE.match(text)
        if channel_choice and CONTACT_CHANNEL_QUESTION_RE.search(
            previous_assistant_message or "",
        ):
            trailing = text[channel_choice.end():].strip(" \t\r\n:,.!")
            if not trailing or PHONE_RE.fullmatch(trailing) or EMAIL_RE.fullmatch(trailing):
                return True

        normalized_text = self._normalize_text_phrase(text)
        if self._has_contact_parenthetical_qualifier(text):
            return True
        if (
            assistant_name_request_type == "last"
            and (PROMPTED_LAST_NAME_COURTESY_CONTINUATION_RE.match(text)
                 or PROMPTED_SURNAME_SCHEDULING_REPLY_RE.fullmatch(text))
        ):
            return True
        if (
            assistant_name_request_type is not None
            and normalized_text in PROMPTED_NAME_REFERENTIAL_REPLIES
        ):
            return True

        if is_registered_suffixed_term(normalized_text, non_name_terms):
            return True
        if assistant_name_request_type in {"first", "full"} and normalized_text in non_name_terms:
            return True

        if assistant_name_request_type is not None:
            return False

        if not normalized_text:
            return False
        if normalized_text in HARDCODED_NON_NAME_PHRASES:
            return True

        if self._looks_like_non_user_contact_lookup(text):
            return True

        # Keep explicit name self-identification redaction active.
        if NAME_INTRO_RE.search(text) or any(cue in normalized_text for cue in NAME_CONTEXT_CUES):
            return False
        if KEYED_NAME_VALUE_RE.search(text) or NAME_LABELLED_REPLY_RE.match(text) or NAME_LABELLED_REPLY_ALT_RE.match(text):
            return False

        if EMAIL_RE.search(text) or PHONE_RE.search(text):
            return False

        region, _, ending = normalized_text.rpartition(" ")
        if ending == "beyond":
            region = region.removesuffix(" and")
            if " " in region and region in GEO_REGION_PHRASES:
                return True

        words = re.findall(NAME_WORD_PATTERN, text, flags=re.UNICODE)
        if not words or len(words) > 5:
            return False

        if self._looks_like_repeated_place_reply(normalized_text, words, previous_assistant_message):
            return True

        is_plan_context, is_location_context = self._assistant_non_name_context(previous_assistant_message)
        if not (is_plan_context or is_location_context):
            return False

        if normalized_text in non_name_terms:
            return True

        if self._matches_fuzzy_non_name_term(normalized_text, non_name_terms):
            return True

        lower_words = [word.lower() for word in words]
        if is_plan_context:
            if any(word in FLOOR_PLAN_CODE_TOKENS for word in lower_words):
                return True

        if is_location_context:
            # In location prompts, short 2-4 word replies are usually place names.
            if 2 <= len(words) <= 4:
                return is_plan_context or not self._is_name_in_community_manager_contact_reply(
                    words, lower_words, previous_assistant_message,
                )
            if len(words) == 1 and (lower_words[0] in GEO_REGION_ABBREVIATIONS or lower_words[0] in GEO_REGION_PHRASES):
                return True

        return False

    @staticmethod
    def _is_name_in_community_manager_contact_reply(
        words: list[str], lower_words: list[str], previous_assistant_message: str | None,
    ) -> bool:
        if (
            len(words) != 3
            or not all(word[0].isupper() for word in words)
            or any(word in FLOOR_PLAN_CODE_TOKENS for word in lower_words)
        ):
            return False
        prompt = re.sub(r"\s+", " ", (previous_assistant_message or "").strip().lower())
        remaining_prompt, staff_mentions = COMMUNITY_MANAGER_CONTACT_OFFER_RE.subn(" ", prompt)
        if not staff_mentions or any(cue in remaining_prompt for cue in ASSISTANT_LOCATION_CONTEXT_CUES):
            return False
        # Keep the ordinary name parser and its non-name checks responsible for the final spans.
        return corroborates_name_pair(words[0], words[2]) or is_known_given_name(words[1])

    @staticmethod
    def _looks_like_repeated_place_reply(
        normalized_text: str,
        words: list[str],
        previous_assistant_message: str | None,
    ) -> bool:
        if not previous_assistant_message or not (2 <= len(words) <= 4):
            return False
        normalized_previous = re.sub(r"\s+", " ", previous_assistant_message.strip().lower())
        if normalized_text not in normalized_previous:
            return False
        return any(cue in normalized_previous for cue in ASSISTANT_PLACE_REPLY_CONTEXT_CUES)

    @staticmethod
    def _looks_like_assistant_greeting(text: str, non_name_terms: set[str]) -> bool:
        words = re.findall(NAME_WORD_PATTERN, text, flags=re.UNICODE)
        if len(words) != 2:
            return False
        greeting = words[0].lower()
        target = words[1].lower()
        if greeting not in ASSISTANT_NAME_GREETINGS:
            return False
        if target in DEFAULT_ASSISTANT_NAME_WORDS:
            return True
        # Allow runtime injection of assistant names through non-name terms.
        if target in non_name_terms:
            return True
        return False

    @staticmethod
    def _assistant_non_name_context(previous_assistant_message: str | None) -> tuple[bool, bool]:
        if not previous_assistant_message:
            return False, False
        normalized = re.sub(r"\s+", " ", previous_assistant_message.strip().lower())
        is_plan_context = any(cue in normalized for cue in ASSISTANT_PLAN_CONTEXT_CUES)
        is_location_context = any(cue in normalized for cue in ASSISTANT_LOCATION_CONTEXT_CUES)
        return is_plan_context, is_location_context

    def _matches_fuzzy_non_name_term(self, normalized_text: str, non_name_terms: set[str]) -> bool:
        words = normalized_text.split()
        if not words or len(words) > 4:
            return False
        if len(words) == 1 and len(words[0]) < 5:
            return False

        threshold = 0.90 if len(words) >= 2 else 0.95
        target_len = len(normalized_text)
        first_char = words[0][0]
        target_word_count = len(words)
        max_len_delta = 3 if target_word_count >= 2 else 2

        for candidate in non_name_terms:
            if not candidate:
                continue
            candidate_words = candidate.split()
            if abs(len(candidate_words) - target_word_count) > 1:
                continue
            if candidate[0] != first_char:
                continue
            if abs(len(candidate) - target_len) > max_len_delta:
                continue
            if SequenceMatcher(None, normalized_text, candidate).ratio() >= threshold:
                return True
        return False

    @staticmethod
    def _is_similar_name_token(candidate: str, reference: str) -> bool:
        if not candidate or not reference:
            return False
        if candidate == reference:
            return True
        if abs(len(candidate) - len(reference)) > 2:
            return False
        return SequenceMatcher(None, candidate, reference).ratio() >= 0.75

    @staticmethod
    def _looks_like_non_user_contact_lookup(text: str) -> bool:
        normalized = re.sub(r"\s+", " ", text.strip().lower())
        if not normalized:
            return False
        return any(normalized.startswith(prefix) for prefix in NON_USER_CONTACT_LOOKUP_PREFIXES)

    @staticmethod
    def _has_contact_parenthetical_qualifier(text: str) -> bool:
        if not (EMAIL_RE.search(text) or PHONE_RE.search(text)):
            return False
        match = re.search(rf"\((?P<value>{NAME_WORD_PATTERN})\)", text, flags=re.UNICODE)
        return bool(match and match.group("value").lower() in CONTACT_PARENTHETICAL_QUALIFIER_WORDS)

    def _normalize_non_name_terms(self, terms: list[str] | tuple[str, ...] | None) -> set[str]:
        normalized: set[str] = set()
        for term in terms or ():
            clean = self._normalize_text_phrase(str(term))
            if clean:
                normalized.add(clean)
        return normalized

    def _load_non_name_terms(self, csv_terms: tuple[str, ...], json_path: str) -> set[str]:
        combined = self._normalize_non_name_terms(csv_terms)
        if not json_path:
            return combined

        path = Path(json_path)
        if not path.exists():
            LOGGER.warning("Configured non-name terms JSON path not found: %s", path)
            return combined

        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            LOGGER.warning("Failed loading non-name terms JSON %s: %s", path, exc)
            return combined

        def _walk(value: object) -> None:
            if isinstance(value, dict):
                for key, child in value.items():
                    if isinstance(key, str):
                        normalized_key = self._normalize_text_phrase(key)
                        if normalized_key:
                            combined.add(normalized_key)
                    _walk(child)
                return
            if isinstance(value, list):
                for item in value:
                    _walk(item)
                return
            if isinstance(value, str):
                normalized_value = self._normalize_text_phrase(value)
                if normalized_value:
                    combined.add(normalized_value)

        _walk(payload)
        return combined

    @staticmethod
    def _assistant_name_request_type(previous_assistant_message: str | None) -> str | None:
        if not previous_assistant_message:
            return None
        normalized = re.sub(r"\s+", " ", previous_assistant_message.strip().lower())
        has_first = any(cue in normalized for cue in ASSISTANT_FIRST_NAME_REQUEST_CUES)
        has_last = any(cue in normalized for cue in ASSISTANT_LAST_NAME_REQUEST_CUES)
        has_full = any(cue in normalized for cue in ASSISTANT_FULL_NAME_REQUEST_CUES)
        has_first_already = any(cue in normalized for cue in ASSISTANT_FIRST_ALREADY_CAPTURED_CUES)

        if has_last and has_first_already:
            return "last"

        if not has_full and FIRST_NAME_SELECTION_ASK_RE.search(normalized) and not re.search(
            r"\bfirst name\s*(?:,|and|&)\s*(?:your )?last name\b"
            r"|\b(?:what(?:['’]s| is)|(?:share|provide)) your (?:last name|surname|family name)\b", normalized,
        ):
            return "first"
        if has_full or (has_first and has_last):
            return "full"
        if has_last:
            return "last"
        if has_first:
            return "first"
        if any(cue in normalized for cue in ASSISTANT_CONTACT_REQUEST_CUES):
            # Contact-only asks ("email or phone?") should not trigger name parsing.
            if "name" in normalized:
                return "full"
            return None
        if any(cue in normalized for cue in ASSISTANT_NAME_REQUEST_CUES):
            return "first"
        return None

    def _pending_name_request_type(
        self,
        text: str,
        *,
        pending_name_fields: list[str] | tuple[str, ...] | None,
        non_name_terms: set[str],
    ) -> str | None:
        pending = {
            str(field or "").strip().lower()
            for field in (pending_name_fields or ())
        }
        if not pending.intersection({"first_name", "last_name"}):
            return None
        match = re.fullmatch(
            rf"\s*({NAME_WORD_PATTERN})\s*[.!?]?\s*",
            str(text or ""),
            flags=re.UNICODE,
        )
        if not match:
            return None
        value = match.group(1)
        normalized = value.lower()
        if not value[:1].isupper():
            return None
        if self._is_blocked_name_token(normalized):
            return None
        if normalized in PROMPTED_NAME_REPLY_NON_NAME_STARTERS:
            return None
        if any(normalized in phrase.split() for phrase in PROMPTED_NAME_REFERENTIAL_REPLIES):
            return None
        if self._normalize_text_phrase(value) in non_name_terms:
            return None
        if "first_name" in pending:
            return "first"
        return "last"

    @staticmethod
    def _assistant_has_explicit_name_request(previous_assistant_message: str | None) -> bool:
        if not previous_assistant_message:
            return False
        normalized = re.sub(r"\s+", " ", previous_assistant_message.strip().lower())
        return (
            any(cue in normalized for cue in ASSISTANT_NAME_REQUEST_CUES)
            or any(cue in normalized for cue in ASSISTANT_FIRST_NAME_REQUEST_CUES)
            or any(cue in normalized for cue in ASSISTANT_LAST_NAME_REQUEST_CUES)
            or any(cue in normalized for cue in ASSISTANT_FULL_NAME_REQUEST_CUES)
        )

    @staticmethod
    def _assistant_requests_email_contact(previous_assistant_message: str | None) -> bool:
        if not previous_assistant_message:
            return False
        normalized = re.sub(r"\s+", " ", previous_assistant_message.strip().lower())
        return (
            "email" in normalized
            and (
                "reach you" in normalized
                or "contact" in normalized
                or "best email" in normalized
                or "your email" in normalized
                or "email address" in normalized
                or "email or phone" in normalized
            )
        )

    @staticmethod
    def _assistant_requests_phone_contact(previous_assistant_message: str | None) -> bool:
        if not previous_assistant_message:
            return False
        normalized = re.sub(r"\s+", " ", previous_assistant_message.strip().lower())
        return (
            "phone" in normalized
            and (
                "phone number" in normalized
                or "phone" in normalized
                or "number" in normalized
                or "backup" in normalized
                or "reach you" in normalized
                or "contact" in normalized
                or "email or phone" in normalized
            )
        )

    @staticmethod
    def _trim_trailing_name_noise(value: str) -> tuple[str, int]:
        value = NAME_ADDITIVE_TOO_RE.split(value, maxsplit=1)[0]
        token_matches = list(re.finditer(r"[A-Za-z][A-Za-z'\-]*", value))
        if not token_matches:
            return "", 0

        keep_index = len(token_matches) - 1
        while keep_index >= 0 and token_matches[keep_index].group(0).lower() in NAME_NOISE_WORDS:
            keep_index -= 1
        if keep_index < 0:
            return "", 0

        keep_end = token_matches[keep_index].end()
        return value[:keep_end].strip(), keep_end

    @staticmethod
    def _extract_name_intro_candidate(value: str) -> tuple[str, int]:
        value = NAME_ADDITIVE_TOO_RE.split(value, maxsplit=1)[0]
        token_matches = list(re.finditer(r"[A-Za-z][A-Za-z'\-]*", value))
        if not token_matches:
            return "", 0

        prose_break_words = {
            "i",
            "im",
            "i'm",
            "we",
            "my",
            "me",
            "you",
            "he",
            "she",
            "they",
            "work",
            "works",
            "working",
            "at",
            "for",
            "in",
            "on",
            "and",
            "or",
            "but",
            "who",
            "what",
            "where",
            "when",
            "why",
            "how",
            "can",
            "could",
            "would",
            "do",
            "does",
            "did",
            "is",
            "are",
            "was",
            "were",
            "have",
            "has",
            "had",
            "need",
            "just",
        }

        keep_index = -1
        for idx, token_match in enumerate(token_matches):
            token = token_match.group(0).lower()
            if idx >= 2 and token == "from" and idx + 1 < len(token_matches):
                # A supplied first/last pair may be followed by its company.
                # Keep From in one/two-part names and as a terminal surname.
                break
            if idx > 0 and (token in prose_break_words or token in NON_NAME_SINGLE_WORDS):
                break
            keep_index = idx
            if keep_index >= 2:
                break

        if keep_index < 0:
            return "", 0

        keep_end = token_matches[keep_index].end()
        candidate = value[:keep_end].strip()
        if not candidate:
            return "", 0
        return candidate, keep_end

    def _placeholder_for_span(self, span: Span, vault: PIIVault) -> tuple[str, dict[str, str]]:
        if span.entity_key == "name":
            coordinated_match = re.fullmatch(
                r"\s*([A-Za-z][A-Za-z'\-]*)\s+(?:and|&)\s+([A-Za-z][A-Za-z'\-]*)\s+([A-Za-z][A-Za-z'\-]*)\s*",
                span.value,
            )
            if coordinated_match:
                first_name = coordinated_match.group(1)
                second_name = coordinated_match.group(2)
                shared_last_name = coordinated_match.group(3)
                fn_token = vault.register("fn", first_name)
                mn1_token = vault.register("mn1", second_name)
                ln_token = vault.register("ln", shared_last_name)
                replacements = {
                    fn_token: first_name,
                    mn1_token: second_name,
                    ln_token: shared_last_name,
                }
                return f"{fn_token} and {mn1_token} {ln_token}", replacements

            name_parts = self._split_name_parts(span.value)
            if not name_parts:
                return span.value, {}

            ordered_tokens: list[str] = []
            replacements: dict[str, str] = {}

            for entity in NAME_ENTITY_KEYS:
                value = name_parts.get(entity)
                if value:
                    token = vault.register(entity, value, prefer_latest=span.prefer_latest)
                    ordered_tokens.append(token)
                    replacements[token] = value

            return " ".join(ordered_tokens), replacements

        token = vault.register(span.entity_key, span.value, prefer_latest=span.prefer_latest)
        return token, {token: span.value}

    @staticmethod
    def _split_name_parts(value: str) -> dict[str, str]:
        value = value.strip()
        value = re.sub(r"^(mr|mrs|ms|dr|prof)\.?\s+", "", value, flags=re.IGNORECASE)
        words = [w for w in re.findall(NAME_WORD_PATTERN, value, flags=re.UNICODE) if w.lower() != "and"]

        if not words:
            return {}
        if len(words) == 1:
            return {"fn": words[0]}
        if len(words) == 2:
            return {"fn": words[0], "ln": words[1]}
        if len(words) == 3:
            return {"fn": words[0], "mn1": words[1], "ln": words[2]}

        # Four or more words: capture up to two middle names and merge the rest into last name.
        return {
            "fn": words[0],
            "mn1": words[1],
            "mn2": words[2],
            "ln": " ".join(words[3:]),
        }

    @staticmethod
    def _non_overlapping_spans(spans: list[Span], text_length: int) -> list[Span]:
        occupied = [False] * text_length
        selected: list[Span] = []

        for span in sorted(
            spans,
            key=lambda s: (s.start, 0 if s.entity_key in ENTITY_KEYS else 1, -(s.end - s.start)),
        ):
            if any(occupied[i] for i in range(span.start, span.end)):
                continue
            selected.append(span)
            for i in range(span.start, span.end):
                occupied[i] = True

        return sorted(selected, key=lambda s: s.start)
