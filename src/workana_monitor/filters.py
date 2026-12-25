from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .config import FilterConfig
from .models import FilterResult, Job

_GENERIC_REMOTE_LOCATION_RULES = frozenset(
    {
        "remote",
        "remoto",
        "home office",
        "teletrabajo",
        "work from home",
        "wfh",
    }
)

_NEGATION_RE = re.compile(
    r"(?<![a-zà-ÿ0-9])(?:no|not|non|sem|sin|never|nunca|neither|nor|nem|ni|isn't|aren't|don't|doesn't|zero|nada\s+de)(?![a-zà-ÿ0-9])",
    re.IGNORECASE,
)

_TRAILING_CONSIDERATION_RE = re.compile(
    r"\s+(?:"
    r"tamb[eé]m\s+(?:s[ãa]o|ser[ãa]o|est[ãa]o)\s+(?:considerad[oa]s?|aceit[oa]s?)|"
    r"(?:s[ãa]o|ser[ãa]o)\s+(?:tamb[eé]m\s+)?considerad[oa]s?|"
    r"tambi[eé]n\s+(?:son|ser[áa]n)\s+(?:considerad[oa]s?|aceptad[oa]s?)|"
    r"(?:son|ser[áa]n)\s+(?:tambi[eé]n\s+)?considerad[oa]s?|"
    r"(?:are|will\s+be)\s+(?:also\s+)?considered|"
    r"(?:are|is)\s+(?:welcome|encouraged|eligible|required|preferred|accepted)|"
    r"para\s+(?:esta|esa|a|la)\s+(?:vaga|posici[óo]n|oportunidad|oportunidade)|"
    r"for\s+this\s+(?:role|position|job|opportunity)|"
    r"s[ãa]o\s+bem[- ]vind[oa]s?|"
    r"son\s+bienvenid[oa]s?"
    r")\b.*$",
    re.IGNORECASE,
)

_SENTENCE_BOUNDARY_RE = re.compile(r"[.!?;|\n]")

_EN_CANDIDATES_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"also\s+considered|will\s+be\s+considered|are\s+considered|"
    r"residents?|citizen|citizenship|local|located|based|residing|"
    r"us|u\.s\.|usa|united\s+states|uk|u\.k\.|united\s+kingdom|eu|europe|"
    r"european\s+union|canada|brazil|brasil|mexico|m[eé]xico|colombia|chile|"
    r"spain|espa[ñn]a|portugal|india|australia|germany|france|emea|apac|"
    r"north\s+america|area|region|metro|state|city|time\s*zone|timezone|"
    r"latam|latin\s+america|argentina|south\s+america|americas"
    r")\b",
    re.IGNORECASE,
)

_HYBRID_LIMIT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # e.g. "3 days a week in office", "2 dias por semana presencial"
    re.compile(
        r"\b\d+\s*(?:days?|d[íi]as?|x|vezes?|veces?)\s*"
        r"(?:a|per|por|en|na|no)\s*(?:week|semana)\s*"
        r"(?:in[- ]office|on[- ]site|presencial(?:mente)?|no\s+escrit[óo]rio|en\s+(?:la\s+)?oficina)\b",
        re.IGNORECASE,
    ),
    # e.g. "Modelo: Híbrido", "Role is hybrid", "semi-presencial"
    re.compile(
        r"\b(?:modalidad|modalidade|modelo|esquema|formato|regime|atua[çc][ãa]o|"
        r"trabajo|trabalho|posici[óo]n|vaga|role|position|environment|work)\s*"
        r"(?::|-|is|es|é)?\s*(?:h[íi]brid[oa]|hybrid|semi[- ]presencial)\b",
        re.IGNORECASE,
    ),
    # e.g. "Hybrid role", "Híbrido modelo"
    re.compile(
        r"\b(?:hybrid|h[íi]brid[oa])\s+(?:role|position|model|schedule|work|environment|setup|vaga|modalidad|modalidade|modelo)\b",
        re.IGNORECASE,
    ),
    # e.g. "disponibilidad para ir 2 días presencial / al escritorio"
    re.compile(
        r"\b(?:disponibilidad(?:e)?|disposici[óo]n|must|required\s+to|need\s+to|debe(?:r[áa])?|precisa|deve)\s+"
        r"(?:para\s+)?(?:ir|comparecer|asistir|acudir|atuar|trabalhar|trabajar|estar|work|attend|be)\s+"
        r"(?:al\s+menos\s+|ao\s+menos\s+)?\d+\s*(?:days?|d[íi]as?|vezes?|veces?)\s+"
        r"(?:(?:a|per|por|en|na|no)\s*(?:week|semana)\s+)?"
        r"(?:in[- ]office|on-?site|presencial(?:mente)?|ao\s+escrit[óo]rio|a\s+(?:la\s+)?oficina|no\s+escrit[óo]rio|en\s+(?:la\s+)?oficina)\b",
        re.IGNORECASE,
    ),
)

_ONSITE_LIMIT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # e.g. "Modalidade presencial", "Esquema: on-site", "100% presencial"
    re.compile(
        r"\b(?:modalidad|modalidade|modelo|esquema|formato|regime|atua[çc][ãa]o|"
        r"trabajo|trabalho|posici[óo]n|vaga|role|position|environment|work|100%)\s*"
        r"(?::|-|is|es|é)?\s*(?:presencial|on-?site)\b",
        re.IGNORECASE,
    ),
    # e.g. "On-site required", "Presencial obrigatório"
    re.compile(
        r"\b(?:on-?site|in[- ]office|presencial)\s+(?:required|mandatory|obligatori[oa]|obrigat[óo]ri[oa]|position|role|vaga)\b",
        re.IGNORECASE,
    ),
    # e.g. "disponibilidade para ir ao escritório", "must work in-office" (without day count)
    re.compile(
        r"\b(?:disponibilidad(?:e)?|disposici[óo]n|must|required\s+to|need\s+to|debe(?:r[áa])?|precisa|deve)\s+"
        r"(?:para\s+)?(?:ir|comparecer|asistir|acudir|atuar|trabalhar|trabajar|estar|work|attend|be)\s+"
        r"(?:in[- ]office|on-?site|presencial(?:mente)?|ao\s+escrit[óo]rio|a\s+(?:la\s+)?oficina|no\s+escrit[óo]rio|en\s+(?:la\s+)?oficina)\b",
        re.IGNORECASE,
    ),
    # Relocation / commute requirements
    re.compile(
        r"\b(?:relocation\s+(?:is\s+)?required|must\s+relocate|must\s+commute|commute\s+to|"
        r"disponibilidad(?:e)?\s+para\s+(?:mudan[çc]a|reubicarse|mudarse|residir)|vaga\s+presencial)\b",
        re.IGNORECASE,
    ),
)

_MODALITY_LIMIT_PATTERNS: tuple[re.Pattern[str], ...] = (
    _HYBRID_LIMIT_PATTERNS + _ONSITE_LIMIT_PATTERNS
)

_HYBRID_MODALITY_RE = re.compile(
    r"\b(?:hybrid|h[íi]brid[oa]|semi[- ]presencial)\b",
    re.IGNORECASE,
)
_ONSITE_MODALITY_RE = re.compile(
    r"\b(?:on-?site|in[- ]office|presencial|no_remote)\b",
    re.IGNORECASE,
)


def _is_hybrid_modality(job: Job) -> bool:
    return bool(_HYBRID_MODALITY_RE.search(job.employment_type or ""))


def _is_onsite_modality(job: Job) -> bool:
    return bool(_ONSITE_MODALITY_RE.search(job.employment_type or ""))


def _job_matches_locations(job: Job, rules: tuple[str, ...]) -> bool:
    cleaned_rules = tuple(r.strip() for r in rules if r.strip())
    if not cleaned_rules:
        return False
    candidates = [loc for loc in job.location_restrictions if loc and loc.strip()]
    if job.country and job.country.strip():
        candidates.append(job.country.strip())
    return any(
        _matches_location_rule(rule, loc)
        for loc in candidates
        for rule in cleaned_rules
    )

_GEO_LIMIT_PATTERNS: tuple[tuple[str, re.Pattern[str], bool], ...] = (
    # (kind, pattern, requires_en_context)
    # PT: "Candidatos de Vera Cruz, Lauro de Freitas, Itaparica ou Simões Filho também são considerados"
    (
        "location",
        re.compile(
            r"\bcandidatos?\s+(?:de|do|da|dos|das|residentes?\s+(?:em|no|na)|"
            r"localizados?\s+(?:em|no|na)|moradores?\s+(?:de|do|da)|"
            r"baseados?\s+(?:em|no|na)|situados?\s+(?:em|no|na)|na\s+regi[ãa]o\s+(?:de|do|da))\s+"
            r"(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    # PT: "apenas/somente/exclusivo para (candidatos/moradores/residentes) de/em <loc>"
    (
        "residency",
        re.compile(
            r"\b(?:apenas|somente|exclusiv[oa]|restrit[oa])\s+(?:para|a)\s+"
            r"(?:(?:candidatos?|profissionais|moradores?|residentes?|pessoas|quem)\s+)?"
            r"(?:que\s+(?:resid[ea]m?|mor[ea]m?)\s+)?"
            r"(?:de|do|da|dos|das|em|no|na|nos|nas)\s+(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    # PT: "residir/morar em <loc>" / "residente(s) em <loc>"
    (
        "residency",
        re.compile(
            r"\b(?:residir|morar|viver|estar\s+(?:radicad[oa]|localizad[oa]|basead[oa])|"
            r"residente(?:s)?|morador(?:es|as)?)\s+"
            r"(?:em|no|na|nos|nas|de|do|da|na\s+regi[ãa]o\s+d[eoa]|na\s+cidade\s+d[eoa])\s+"
            r"(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    # ES: "candidatos de/en/residentes en/radicados en <loc>"
    (
        "location",
        re.compile(
            r"\bcandidatos?\s+(?:del?|en|residentes?\s+en|radicados?\s+en|"
            r"ubicados?\s+en|localizados?\s+en|basados?\s+en)\s+"
            r"(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    # ES: "solo/únicamente/exclusivo para (residentes/candidatos) de/en <loc>"
    (
        "residency",
        re.compile(
            r"\b(?:solo|s[óo]lo|[úu]nicamente|exclusiv[oa]|restringid[oa]|limitad[oa])\s+(?:para|a)\s+"
            r"(?:(?:candidatos?|profesionales|residentes?|personas|radicados?)\s+)?"
            r"(?:que\s+(?:residan|vivan)\s+)?"
            r"(?:del?|en)\s+(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    # ES: "residir/radicar/residente en <loc>"
    (
        "residency",
        re.compile(
            r"\b(?:residir|radicar|vivir|estar\s+(?:radicad[oa]|ubicad[oa]|residiendo|basad[oa])|"
            r"residente(?:s)?)\s+(?:en|dentro\s+de|del?)\s+(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    # EN: "candidates based/located/residing/living in <loc>" or "candidates from <loc> also considered"
    (
        "location",
        re.compile(
            r"\b(?:candidates?|applicants?)\s+(?:must\s+be\s+|should\s+be\s+|need\s+to\s+be\s+)?"
            r"(?:based\s+in|located\s+in|residing\s+in|living\s+in|residents?\s+of)\s+"
            r"(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    (
        "location",
        re.compile(
            r"\b(?:candidates?|applicants?)\s+(?:from|in)\s+(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        True,
    ),
    # EN: "must reside/live/be located/based in <loc>"
    (
        "residency",
        re.compile(
            r"\b(?:must|required\s+to|need\s+to|should|expected\s+to)\s+(?:be\s+)?"
            r"(?:reside|live|located|based|physically\s+located|based\s+out\s+of|working\s+from)\s+"
            r"(?:in|within)\s+(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
    # EN: "only/exclusively open to / restricted to / limited to <loc>"
    (
        "residency",
        re.compile(
            r"\b(?:(?:only|exclusively)\s+(?:open\s+to|accepting|hiring|for|available\s+to|considering|recruiting)|"
            r"(?:open|available|restricted|limited)\s+(?:only\s+)?to)\s+"
            r"(?:(?:candidates?|applicants?|residents?|people|those|engineers?|developers?)\s+)?"
            r"(?:(?:in|from|based\s+in|located\s+in|residing\s+in|living\s+in|of)\s+)?"
            r"(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        True,
    ),
    # EN: "US only", "UK residents only", "Brazil only", etc.
    (
        "location",
        re.compile(
            r"\b(?P<loc>us|u\.s\.|usa|united\s+states|uk|u\.k\.|united\s+kingdom|eu|europe|"
            r"european\s+union|canada|brazil|brasil|mexico|m[eé]xico|colombia|chile|spain|"
            r"espa[ñn]a|portugal|india|australia|germany|france|emea|apac|north\s+america|eea)\s+"
            r"(?:only|residents?\s+only|citizens?\s+only|based\s+only|candidates?\s+only)\b",
            re.IGNORECASE,
        ),
        False,
    ),
    # "Remote (US only)", "Remote - Brazil", "100% remoto - Espanha"
    (
        "location",
        re.compile(
            r"\b(?:remote|remoto|100%\s*remoto|100%\s*remote|home\s*office)\s*"
            r"(?:\(|-|–|—|:|/|,)\s*"
            r"(?P<loc>(?:us|u\.s\.|usa|united\s+states|uk|u\.k\.|united\s+kingdom|eu|europe|"
            r"european\s+union|canada|brazil|brasil|mexico|m[eé]xico|colombia|chile|spain|"
            r"espa[ñn]a|portugal|india|australia|germany|france|emea|apac|north\s+america|eea|"
            r"latam|latin\s+america|argentina|south\s+america|americas|worldwide|anywhere|global|"
            r"cualquier\s+lugar|todo\s+el\s+mundo)[^.!?\n;|)]*)",
            re.IGNORECASE,
        ),
        False,
    ),
    # PT/ES/EN: "somente Brasil", "solo México"
    (
        "location",
        re.compile(
            r"\b(?:somente|apenas|solo|s[óo]lo)\s+"
            r"(?P<loc>brasil|brazil|m[eé]xico|mexico|colombia|chile|espa[ñn]a|spain|portugal|"
            r"s[ãa]o\s+paulo|rio\s+de\s+janeiro|belo\s+horizonte|curitiba|porto\s+alegre|"
            r"salvador|recife|fortaleza|bras[íi]lia|florian[óo]polis|cdmx|bogot[áa]|santiago|madrid|barcelona)\b",
            re.IGNORECASE,
        ),
        False,
    ),
    # Work authorization (EN / ES)
    (
        "work_auth",
        re.compile(
            r"\b(?:(?:legally\s+)?(?:authorized|eligible|right)\s+to\s+work\s+in|"
            r"work\s+authorization\s+(?:in|for)|"
            r"(?:autorizaci[óo]n|permiso)\s+(?:de|para)\s+trabaj(?:o|ar)\s+en)\s+"
            r"(?:the\s+)?(?P<loc>[^.!?\n;|)]+)",
            re.IGNORECASE,
        ),
        False,
    ),
)

_US_WORK_AUTH_RE = re.compile(
    r"\b(?:w-?2\s+only|only\s+w-?2|no\s+(?:c2c|corp[- ]to[- ]corp)|"
    r"us\s+citizen(?:ship)?(?:\s+required|\s+only)?|"
    r"u\.s\.\s+citizen(?:ship)?(?:\s+required|\s+only)?|"
    r"united\s+states\s+citizen(?:ship)?(?:\s+required|\s+only)?|"
    r"green\s+card\s+(?:holder|required|only)|"
    r"security\s+clearance\s+required)\b",
    re.IGNORECASE,
)

_OTHER_CITIZENSHIP_RE = re.compile(
    r"\b(?P<loc>uk|canadian|eu|australian)\s+citizen(?:ship)?(?:\s+required|\s+only)?\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class RemoteRestriction:
    kind: str  # "modality" | "location" | "residency" | "work_auth"
    excerpt: str
    location: str = ""


def _effective_allowed_locations(allowed_locations: tuple[str, ...]) -> tuple[str, ...]:
    cleaned = tuple(loc.strip() for loc in allowed_locations if loc.strip())
    if not cleaned:
        return ()
    non_generic = tuple(
        loc for loc in cleaned if loc.lower() not in _GENERIC_REMOTE_LOCATION_RULES
    )
    return non_generic if non_generic else cleaned


_TRAILING_NEGATION_RE = re.compile(
    r"\b(?:(?:is|are)\s+)?(?:not|no)\s+(?:required|needed|necessary|mandatory)\b|"
    r"\bno\s+es\s+(?:requerid[oa]|necesari[oa]|obligatori[oa])\b|"
    r"\bn[ãa]o\s+é\s+(?:obrigat[óo]ri[oa]|necess[áa]ri[oa]|exigid[oa])\b",
    re.IGNORECASE,
)


def _is_negated(text: str, match_start: int, match_end: int) -> bool:
    before = text[max(0, match_start - 35) : match_start]
    # Limit prefix check to the current sentence/clause
    boundary_parts = _SENTENCE_BOUNDARY_RE.split(before)
    local_prefix = boundary_parts[-1] if boundary_parts else before
    if _NEGATION_RE.search(local_prefix):
        return True

    matched_text = text[match_start:match_end]
    if _TRAILING_NEGATION_RE.search(matched_text):
        return True

    after = text[match_end : min(len(text), match_end + 30)]
    after_parts = _SENTENCE_BOUNDARY_RE.split(after)
    local_suffix = after_parts[0] if after_parts else after
    if _TRAILING_NEGATION_RE.search(local_suffix):
        return True
    return False


def _clean_location_excerpt(raw: str) -> str:
    cleaned = " ".join(raw.split()).strip(" .,:;-–—()")
    cleaned = _TRAILING_CONSIDERATION_RE.sub("", cleaned).strip(" .,:;-–—()")
    if len(cleaned) > 90:
        cutoff = cleaned[:89].rsplit(" ", 1)[0]
        cleaned = (cutoff if len(cutoff) >= 40 else cleaned[:89]).rstrip(" .,:;-–—") + "…"
    return cleaned


def _matches_any_location_rule(rules: tuple[str, ...], text: str) -> bool:
    return any(_matches_location_rule(rule, text) for rule in rules)


def detect_remote_restrictions(
    job: Job,
    *,
    allowed_locations: tuple[str, ...] = (),
    exclude_locations: tuple[str, ...] = (),
    check_modality: bool = True,
    allow_hybrid: bool = False,
    allow_onsite: bool = False,
) -> tuple[RemoteRestriction, ...]:
    """Detect hidden modality, location, residency, or work-auth limits in job text."""
    text = " \n ".join(part for part in (job.title, job.description) if part and part.strip())
    if not text:
        return ()

    effective_allowed = _effective_allowed_locations(allowed_locations)
    cleaned_excludes = tuple(loc.strip() for loc in exclude_locations if loc.strip())
    findings: list[RemoteRestriction] = []
    seen_excerpts: set[str] = set()

    def _add(kind: str, excerpt: str, location: str = "") -> None:
        key = f"{kind}:{excerpt.lower()}"
        if key not in seen_excerpts:
            seen_excerpts.add(key)
            findings.append(RemoteRestriction(kind=kind, excerpt=excerpt, location=location))

    if check_modality and not allow_onsite:
        modality_patterns = (
            _ONSITE_LIMIT_PATTERNS if allow_hybrid else _MODALITY_LIMIT_PATTERNS
        )
        for pattern in modality_patterns:
            for match in pattern.finditer(text):
                if _is_negated(text, match.start(), match.end()):
                    continue
                excerpt = _clean_location_excerpt(match.group(0))
                if excerpt:
                    _add("modality", excerpt)
                    break
            if any(f.kind == "modality" for f in findings):
                break

    def _is_geo_disallowed(loc_text: str) -> bool:
        if not loc_text:
            return False
        if effective_allowed:
            return not _matches_any_location_rule(effective_allowed, loc_text)
        if cleaned_excludes:
            return _matches_any_location_rule(cleaned_excludes, loc_text)
        return False

    if effective_allowed or cleaned_excludes:
        for kind, pattern, requires_en_context in _GEO_LIMIT_PATTERNS:
            for match in pattern.finditer(text):
                if _is_negated(text, match.start(), match.end()):
                    continue
                full_sentence = match.group(0)
                if requires_en_context and not _EN_CANDIDATES_CONTEXT_RE.search(full_sentence):
                    continue
                raw_loc = match.group("loc")
                loc_excerpt = _clean_location_excerpt(raw_loc)
                if not loc_excerpt or len(loc_excerpt) < 2:
                    continue
                # Skip non-geographic boilerplate like "all backgrounds" or "diverse teams"
                if re.fullmatch(
                    r"(?:(?:all|any|diverse|different|other)\s+(?:backgrounds?|experience|levels?|genders?|cultures?|teams?|profiles?|disciplines?)|"
                    r"(?:our|this|the)\s+(?:team|company|role|position|job|vaga|equipo|empresa))\b.*",
                    loc_excerpt,
                    re.IGNORECASE,
                ):
                    continue
                if _is_geo_disallowed(raw_loc):
                    _add(kind, loc_excerpt, location=loc_excerpt)

        # US-specific work authorization / tax terms (e.g., W2 only, US Citizen, Green Card)
        for match in _US_WORK_AUTH_RE.finditer(text):
            if _is_negated(text, match.start(), match.end()):
                continue
            if _is_geo_disallowed("United States US USA"):
                _add("work_auth", _clean_location_excerpt(match.group(0)), location="United States")
                break

        for match in _OTHER_CITIZENSHIP_RE.finditer(text):
            if _is_negated(text, match.start(), match.end()):
                continue
            country = match.group("loc")
            if _is_geo_disallowed(country):
                _add("work_auth", _clean_location_excerpt(match.group(0)), location=country)
                break

    return tuple(findings)


def _build_boundary_pattern(keyword: str) -> re.Pattern[str]:
    escaped = re.escape(keyword)
    left = r"(?<![a-z0-9])" if keyword[0].isalnum() else ""
    right = r"(?![a-z0-9])" if keyword[-1].isalnum() else r"(?![a-z0-9#+])"
    return re.compile(f"{left}{escaped}{right}", re.IGNORECASE)


def _matches_keyword(keyword: str, haystack: str, *, allow_substring: bool) -> bool:
    kw = keyword.strip()
    if not kw:
        return False
    if allow_substring and len(kw) >= 4 and kw[0].isalnum() and kw[-1].isalnum():
        return kw.lower() in haystack.lower()
    return _build_boundary_pattern(kw).search(haystack) is not None


_LOCATION_ALIAS_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"south america", "sudamerica", "suramerica", "america del sur", "america do sul"}),
    frozenset({"latin america", "latam", "latinoamerica", "america latina"}),
    frozenset({"americas", "las americas", "all americas"}),
    frozenset({"worldwide", "anywhere", "global", "todo el mundo", "cualquier lugar"}),
    frozenset({"united states", "usa", "estados unidos"}),
    frozenset({"brazil", "brasil"}),
    frozenset({"mexico"}),
    frozenset({"dominican republic", "republica dominicana"}),
    frozenset({"spain", "espana"}),
    frozenset({"europe", "europa"}),
)


def _fold_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _expand_location_aliases(pattern: str) -> tuple[str, ...]:
    folded = _fold_accents(pattern.strip()).lower()
    variants = [pattern.strip()]
    seen = {folded}
    for group in _LOCATION_ALIAS_GROUPS:
        if folded in group:
            for alias in sorted(group):
                if alias not in seen:
                    seen.add(alias)
                    variants.append(alias)
    return tuple(variants)


def _matches_location_rule(pattern: str, location: str) -> bool:
    pat = pattern.strip()
    loc = location.strip()
    if not pat or not loc:
        return False
    folded_loc = _fold_accents(loc)
    for variant in _expand_location_aliases(pat):
        if _matches_keyword(variant, loc, allow_substring=False):
            return True
        folded_var = _fold_accents(variant)
        if _matches_keyword(folded_var, folded_loc, allow_substring=False):
            return True
    return False


_NUMBER_TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _parse_number_token(token: str) -> float | None:
    if "." in token and "," in token:
        if token.rfind(".") > token.rfind(","):
            normalized = token.replace(",", "")
        else:
            normalized = token.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", token):
        normalized = token.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+", token):
        normalized = token.replace(",", "")
    else:
        normalized = token.replace(",", ".")
    try:
        return float(normalized)
    except ValueError:
        return None


def parse_budget_usd_range(budget: str) -> tuple[float | None, float | None]:
    text = (budget or "").strip()
    if not text or not re.search(r"(?:usd|us\$|\$)", text, re.IGNORECASE):
        return (None, None)
    numbers = [
        value
        for tok in _NUMBER_TOKEN_RE.findall(text)
        if (value := _parse_number_token(tok)) is not None
    ]
    if not numbers:
        return (None, None)
    lower = text.lower()
    if len(numbers) == 1:
        val = numbers[0]
        if any(marker in lower for marker in ("menos de", "less than", "hasta", "up to")):
            return (0.0, val)
        if any(marker in lower for marker in ("más de", "mas de", "more than", "over", "+")):
            return (val, None)
        return (val, val)
    return (numbers[0], numbers[-1])


_YEARS_UNIT_RE = r"(?:years?|yrs?|a[ñn]os?|anos?)"
_YEARS_EXP_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"experienc(?:e|ia)|experi[êe]ncia|"
    r"working|trabajando|trabalhando|atuando|desarrollando|desenvolvendo|building|"
    r"como|as\s+(?:a|an|the)?\b|en\s+rol|in\s+(?:a\s+)?(?:similar|senior|production|software|backend|dba)"
    r")\b",
    re.IGNORECASE,
)
_COMPANY_AGE_RE = re.compile(
    r"\b(?:"
    r"in\s+business|in\s+the\s+market|en\s+el\s+mercado|no\s+mercado|"
    r"serving\s+clients|of\s+history|de\s+trayectoria|de\s+historia|de\s+mercado|"
    r"old\s+company|company\s+with|founded|fundada"
    r")\b",
    re.IGNORECASE,
)
_YEARS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    # "más de 10 años de experiencia", "more than 10 years", "over 10 yrs", "mais de 10 anos"
    (
        "gt",
        re.compile(
            rf"(?:m[áa]s\s+de|more\s+than|over|mais\s+de|acima\s+de|superior\s+a)\s+"
            rf"(?P<n>\d{{1,2}})\s*{_YEARS_UNIT_RE}\b",
            re.IGNORECASE,
        ),
    ),
    # "al menos 10 años", "mínimo 10 años", "at least 10 years", "minimum of 10 years", "pelo menos 10 anos"
    (
        "gte",
        re.compile(
            rf"(?:al\s+menos|m[íi]nimo(?:\s+de)?|at\s+least|min\.?(?:\s+of)?|minimum(?:\s+of)?|pelo\s+menos)\s+"
            rf"(?P<n>\d{{1,2}})\s*\+?\s*{_YEARS_UNIT_RE}\b",
            re.IGNORECASE,
        ),
    ),
    # "8-10 años", "8 to 10 years", "8 a 10 anos" -> take lower bound
    (
        "gte",
        re.compile(
            rf"\b(?P<n>\d{{1,2}})\s*(?:-|–|—|to|a|hasta|at[ée])\s*\d{{1,2}}\s*\+?\s*{_YEARS_UNIT_RE}\b",
            re.IGNORECASE,
        ),
    ),
    # "10+ years", "+10 años", "10 o más años", "10 or more years", "10 ou mais anos"
    (
        "gte",
        re.compile(
            rf"(?:\+\s*(?P<n1>\d{{1,2}})\s*{_YEARS_UNIT_RE}\b|"
            rf"\b(?P<n2>\d{{1,2}})\s*\+\s*{_YEARS_UNIT_RE}\b|"
            rf"\b(?P<n3>\d{{1,2}})\s*(?:o\s+m[áa]s|or\s+more|ou\s+mais)\s*{_YEARS_UNIT_RE}\b)",
            re.IGNORECASE,
        ),
    ),
)

_ON_CALL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:guardia(?:s)?\s*(?:24\s*[x/]\s*7|rotativ[oa]s?|pasiv[oa]s?|nocturn[oa]s?|de\s+soporte)?|"
        r"disponibilidad(?:e)?\s+(?:de\s+guardia|24\s*[x/]\s*7)|"
        r"turnos?\s+de\s+guardia|"
        r"on[- ]call(?:\s+(?:rotation|support|duties|schedule|24\s*[x/]\s*7|shifts?))?|"
        r"24\s*[x/]\s*7\s+(?:on[- ]call|support\s+rotation|guardia|plant[ãa]o)|"
        r"plant[ãa]o(?:\s+(?:24\s*[x/]\s*7|de\s+suporte|rotativo))?|"
        r"regime\s+de\s+plant[ãa]o|sobreaviso)\b",
        re.IGNORECASE,
    ),
)


def extract_required_years(text: str) -> tuple[int, str] | None:
    """Extract the highest minimum required years of experience mentioned in ES/EN/PT text."""
    if not text or not text.strip():
        return None
    best: tuple[int, str] | None = None
    for mode, pattern in _YEARS_PATTERNS:
        for match in pattern.finditer(text):
            raw_num = (
                match.group("n")
                if "n" in match.groupdict()
                else (match.group("n1") or match.group("n2") or match.group("n3"))
            )
            if not raw_num:
                continue
            years = int(raw_num)
            if years <= 0 or years > 30:
                continue
            window = text[max(0, match.start() - 35) : min(len(text), match.end() + 55)]
            if _COMPANY_AGE_RE.search(window):
                continue
            if not _YEARS_EXP_CONTEXT_RE.search(window):
                continue
            if _is_negated(text, match.start(), match.end()):
                continue
            effective_min = years + 1 if mode == "gt" else years
            excerpt = _clean_location_excerpt(match.group(0))
            if best is None or effective_min > best[0]:
                best = (effective_min, excerpt)
    return best


def detect_on_call_requirement(text: str) -> str | None:
    """Detect mandatory on-call / guardia 24x7 requirements in ES/EN/PT text."""
    if not text or not text.strip():
        return None
    for pattern in _ON_CALL_PATTERNS:
        for match in pattern.finditer(text):
            if _is_negated(text, match.start(), match.end()):
                continue
            excerpt = _clean_location_excerpt(match.group(0))
            if excerpt:
                return excerpt
    return None


def evaluate_job(job: Job, filters: FilterConfig) -> FilterResult:
    if (
        filters.require_verified_payment
        and job.source == "workana"
        and not job.has_verified_payment
    ):
        return FilterResult(accepted=False, reject_reason="unverified_payment")

    if (
        filters.min_client_rating is not None
        and job.source == "workana"
        and job.client_rating is not None
        and job.client_rating < filters.min_client_rating
    ):
        return FilterResult(
            accepted=False,
            reject_reason=f"client_rating_below_min:{job.client_rating:.2f}<{filters.min_client_rating:.2f}",
        )

    if (
        filters.min_budget_usd is not None
        and job.source == "workana"
        and not job.is_hourly
    ):
        _, max_usd = parse_budget_usd_range(job.budget)
        if max_usd is not None and max_usd < filters.min_budget_usd:
            return FilterResult(
                accepted=False,
                reject_reason=f"budget_below_min:{int(max_usd)}<{filters.min_budget_usd}",
            )

    onsite_allowed = bool(
        filters.onsite_allowed_locations
        and _job_matches_locations(job, filters.onsite_allowed_locations)
    )
    if filters.require_remote and not job.is_remote:
        if _is_hybrid_modality(job) and filters.allow_hybrid:
            pass
        elif onsite_allowed and (_is_onsite_modality(job) or _is_hybrid_modality(job) or not job.employment_type):
            pass
        elif _is_onsite_modality(job) and filters.onsite_allowed_locations and not onsite_allowed:
            loc_preview = ", ".join(job.location_restrictions[:3]) or job.country or "sin ubicación"
            return FilterResult(
                accepted=False,
                reject_reason=f"onsite_location_not_allowed:{loc_preview}",
            )
        else:
            return FilterResult(accepted=False, reject_reason="not_remote")

    if (
        filters.max_bids is not None
        and job.bids_count is not None
        and job.bids_count > filters.max_bids
    ):
        return FilterResult(
            accepted=False,
            reject_reason=f"max_bids:{job.bids_count}>{filters.max_bids}",
        )

    if job.location_restrictions:
        restrictions = tuple(r.strip() for r in job.location_restrictions if r.strip())
        if restrictions:
            if filters.allowed_locations:
                effective_allowed = _effective_allowed_locations(filters.allowed_locations)
                is_allowed = onsite_allowed or any(
                    _matches_location_rule(allowed, loc)
                    for loc in restrictions
                    for allowed in effective_allowed
                )
                if not is_allowed:
                    preview = ", ".join(restrictions[:3])
                    return FilterResult(
                        accepted=False,
                        reject_reason=f"location_restricted:{preview}",
                    )
            elif filters.exclude_locations:
                all_excluded = all(
                    any(
                        _matches_location_rule(excl, loc)
                        for excl in filters.exclude_locations
                    )
                    for loc in restrictions
                )
                if all_excluded:
                    preview = ", ".join(restrictions[:3])
                    return FilterResult(
                        accepted=False,
                        reject_reason=f"exclude_location:{preview}",
                    )

    if filters.check_remote_limits and (
        filters.require_remote or filters.allowed_locations or filters.exclude_locations
    ):
        remote_limits = detect_remote_restrictions(
            job,
            allowed_locations=filters.allowed_locations,
            exclude_locations=filters.exclude_locations,
            check_modality=filters.require_remote,
            allow_hybrid=filters.allow_hybrid,
            allow_onsite=onsite_allowed,
        )
        if remote_limits:
            first_limit = remote_limits[0]
            return FilterResult(
                accepted=False,
                reject_reason=f"remote_limit:{first_limit.kind}:{first_limit.excerpt}",
            )

    haystack = " | ".join(
        part
        for part in (job.title, job.description, " ".join(job.skills))
        if part
    )

    for kw in filters.exclude_title_keywords:
        if _matches_keyword(kw, job.title, allow_substring=False):
            return FilterResult(
                accepted=False,
                reject_reason=f"exclude_title_keyword:{kw}",
            )

    for kw in filters.exclude_keywords:
        if _matches_keyword(kw, haystack, allow_substring=True):
            return FilterResult(
                accepted=False,
                reject_reason=f"exclude_keyword:{kw}",
            )

    if filters.max_years_experience is not None:
        years_info = extract_required_years(f"{job.title}\n{job.description}")
        if years_info is not None:
            req_years, excerpt = years_info
            if req_years > filters.max_years_experience:
                return FilterResult(
                    accepted=False,
                    reject_reason=f"years_above_max:{req_years}>{filters.max_years_experience}:{excerpt}",
                )

    if filters.exclude_on_call:
        on_call_excerpt = detect_on_call_requirement(f"{job.title}\n{job.description}")
        if on_call_excerpt is not None:
            return FilterResult(
                accepted=False,
                reject_reason=f"on_call_required:{on_call_excerpt}",
            )

    matched_core: list[str] = []
    seen_core_lower: set[str] = set()
    for kw in filters.core_keywords:
        if kw.lower() in seen_core_lower:
            continue
        if _matches_keyword(kw, haystack, allow_substring=False):
            seen_core_lower.add(kw.lower())
            matched_core.append(kw)

    matched_includes: list[str] = list(matched_core)
    seen_lower: set[str] = set(seen_core_lower)
    for kw in filters.include_keywords:
        if kw.lower() in seen_lower:
            continue
        if _matches_keyword(kw, haystack, allow_substring=False):
            seen_lower.add(kw.lower())
            matched_includes.append(kw)

    if filters.require_include_match:
        if filters.core_keywords:
            if not matched_core:
                return FilterResult(accepted=False, reject_reason="no_core_keyword_match")
        elif not matched_includes:
            return FilterResult(accepted=False, reject_reason="no_include_keyword_match")

    return FilterResult(
        accepted=True,
        matched_include_keywords=tuple(matched_includes),
    )
