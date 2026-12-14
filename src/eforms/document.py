"""A whole notice as one JSON document, for a store that can be queried.

``parse`` reads the fields the pipeline asked for so far, about 40 of the
320 kinds of element an eForms award notice carries. Every field asked for
later meant reading all the archives again. ``document`` keeps the rest:
the XML tree by local names, in the notice's own structure, for eForms and
for the two generations of TED_EXPORT alike.

The shape:

- an element with text only is its text; with attributes that matter too,
  ``{"#": text, "@currencyID": "EUR"}``;
- an element that repeats is a list, one that does not is its value
  (PostgreSQL's lax jsonpath reads both the same way);
- an empty element, a legacy form's tick box, is ``true``;
- eForms' extension wrappers are one key, ``eforms``; a text's paragraphs
  are one string;
- of texts published in several languages, the notice's own, or else
  English, or else the first. TED_EXPORT keeps the original form, not its
  translations, and the names in Latin script (TRANSLITERATIONS).

Left out, because the store is open to readers and none of it describes the
contract: contact persons, job titles, phones and faxes; of an e-mail
address, in a text too, all but its domain; the street of an organisation that is a natural
person; of a beneficial owner's address all but the country. The XML itself
stays in the archives.
"""
from __future__ import annotations

import re
from typing import Any

from lxml import etree

from .languages import to_iso639_1

#: Elements never kept, by local name.
_DROPPED = frozenset({
    # eForms (efac:Company/cac:Contact, efac:TouchPoint)
    "JobTitle", "Telephone", "Telefax",
    # TED_EXPORT
    "ATTENTION", "CONTACT_POINT", "PHONE", "FAX", "MOBILE",
    "TECHNICAL_SECTION", "LINKS_SECTION", "ML_TITLES", "ML_AA_NAMES", "XSD_VERSION",
    # signatures and the sender's own plumbing
    "UBLVersionID", "ProfileID", "Signature",
})
_EMAILS = frozenset({"ElectronicMail", "E_MAIL"})
_STREETS = frozenset({"StreetName", "AdditionalStreetName", "AddressLine"})
_PARAGRAPHS = frozenset({"P", "FT", "BR"})
#: Attributes that say nothing of their own: who maintains a code list, and
#: the kind of id an id is ("organization", "Lot").
_DROPPED_ATTRIBUTES = frozenset({
    "schemeURI", "schemeAgencyName", "schemeAgencyID", "schemeVersionID", "schemeDataURI",
    "listURI", "listAgencyName", "listAgencyID", "listVersionID", "schemaLocation",
})
_ID_KINDS = frozenset({
    "organization", "touchpoint", "ubo", "lot", "lotsgroup", "part", "result", "tender",
    "contract", "tendering-party", "tenderingparty", "notice-id", "ojs-notice-id",
    "ojs-id", "notice-id-ref",
})
#: The part of an e-mail address before its @, wherever it stands.
_MAILBOX = re.compile(r"[\w.+%-]+(?=@[\w-]+(?:\.[\w-]+)+)")
#: Wrappers that hold one thing each.
_EXTENSION = ("UBLExtensions", "UBLExtension", "ExtensionContent", "EformsExtension")


def local_name(element: etree._Element) -> str:
    """The element's name without its namespace."""
    return etree.QName(element).localname


def email_domain(address: str | None) -> str | None:
    """``info@porr.cz`` -> ``porr.cz``; None for anything that is no address."""
    _, at, domain = (address or "").strip().rpartition("@")
    domain = domain.strip(" .>;,").lower()
    return domain if at and "." in domain and " " not in domain else None


def _children(element: etree._Element) -> list[etree._Element]:
    return [child for child in element if isinstance(child.tag, str)]


def _text(element: etree._Element) -> str:
    """An element's text, a paragraph a line."""
    parts = [part.strip() for part in element.itertext()]
    return _MAILBOX.sub("", "\n".join(part for part in parts if part))


def _attributes(element: etree._Element) -> dict[str, str]:
    kept = {}
    for name, value in element.attrib.items():
        name = etree.QName(name).localname
        if name in _DROPPED_ATTRIBUTES or not value:
            continue
        if name == "schemeName" and value.lower() in _ID_KINDS:
            continue
        kept[f"@{name}"] = value
    return kept


def _is_natural_person(element: etree._Element) -> bool:
    return any(local_name(child) == "NaturalPersonIndicator"
               and (child.text or "").strip().lower() in ("true", "1")
               for child in _children(element))


def _is_left_out(parent: str, name: str, home: bool) -> bool:
    """``home``: in the address of an organisation that is a person."""
    return (name in _DROPPED or (parent, name) == ("Contact", "Name")
            or (home and name in _STREETS))


def _one_or_list(name: str, values: list[Any]) -> dict[str, Any]:
    if not values:
        return {}
    return {name: values if len(values) > 1 else values[0]}


def _email_domains(group: list[etree._Element]) -> dict[str, Any]:
    return _one_or_list("EmailDomain", list(dict.fromkeys(
        filter(None, (email_domain(e.text) for e in group)))))


def _country_of_residence(group: list[etree._Element]) -> dict[str, Any]:
    country = next((c.text.strip() for e in group for c in e.iter("{*}IdentificationCode")
                    if c.text), None)
    return {"ResidenceAddress": {"Country": country}} if country else {}


class _Converter:
    """One notice's tree, with the language its texts are read in."""

    def __init__(self, language: str | None) -> None:
        self._language = language

    def _one_language(self, elements: list[etree._Element]) -> list[etree._Element]:
        """Siblings that say the same in several languages, as one."""
        languages = [to_iso639_1(e.get("languageID")) for e in elements]
        if len(elements) < 2 or None in languages or len(set(languages)) < len(languages):
            return elements
        for wanted in (self._language, "en"):
            if wanted in languages:
                return [elements[languages.index(wanted)]]
        return elements[:1]

    def value(self, element: etree._Element, *, home: bool = False) -> Any:
        """The element as JSON; ``home``: inside a person's own address."""
        attributes = _attributes(element)
        children = _children(element)
        if not children or all(local_name(c) in _PARAGRAPHS for c in children):
            text = _text(element)
            attributes.pop("@languageID", None)
            if not attributes:
                return text or True
            return {"#": text, **attributes} if text else attributes
        out: dict[str, Any] = dict(attributes)
        out.update(self.members(element, home=home or _is_natural_person(element)))
        # Text beside the children: R2.0.7 writes a name in front of them.
        text = (element.text or "").strip()
        if text:
            out["#"] = text
        return out

    def members(self, element: etree._Element, *, home: bool = False) -> dict[str, Any]:
        """The children by name, those that repeat as a list."""
        groups: dict[str, list[etree._Element]] = {}
        for child in _children(element):
            groups.setdefault(local_name(child), []).append(child)
        out: dict[str, Any] = {}
        for name, group in groups.items():
            if not _is_left_out(local_name(element), name, home):
                out.update(self._member(name, group, home))
        return out

    def _member(self, name: str, group: list[etree._Element], home: bool) -> dict[str, Any]:
        """One name's elements, under the key they are kept at."""
        if name in _EMAILS:
            return _email_domains(group)
        if name == _EXTENSION[0]:
            return self._extension(group)
        if name == "ResidenceAddress":
            return _country_of_residence(group)
        values = [self.value(e, home=home) for e in self._one_language(group)]
        return _one_or_list(name, [v for v in values if v != {}])

    def _extension(self, wrappers: list[etree._Element]) -> dict[str, Any]:
        """What eForms adds, without the four elements around it."""
        level = wrappers
        for name in _EXTENSION[1:]:
            level = [c for e in level for c in _children(e) if local_name(c) == name]
        out: dict[str, Any] = {}
        for extension in level:
            out.update(self.members(extension))
        return {"eforms": out} if out else {}


def _original_form(root: etree._Element) -> None:
    """Keep a TED_EXPORT's original form; drop its translations."""
    for section in root.iter("{*}FORM_SECTION"):
        forms = [c for c in _children(section) if c.get("CATEGORY")]
        original = [c for c in forms if c.get("CATEGORY") == "ORIGINAL"] or forms[:1]
        for form in forms:
            if form not in original:
                section.remove(form)


def _language(root: etree._Element) -> str | None:
    for name in ("NoticeLanguageCode", "LG_ORIG"):
        found = next(root.iter(f"{{*}}{name}"), None)
        if found is not None and found.text:
            return to_iso639_1(found.text.strip())
    return None


def document(xml_bytes: bytes) -> dict[str, Any]:
    """The notice as JSON (module doc)."""
    root = etree.fromstring(xml_bytes)
    if local_name(root) == "TED_EXPORT":
        _original_form(root)
    return _Converter(_language(root)).members(root)
