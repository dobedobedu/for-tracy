import re
from datetime import datetime
from dataclasses import dataclass

import pandas as pd

from engine.status import get_milestone, Milestone


@dataclass
class ParsedRow:
    date: str
    date_original: str
    record_number: str
    record_type: str
    description: str
    address: str
    city_state_zip: str
    status: str
    milestone: Milestone
    short_notes: str
    is_unrecognized_status: bool
    community: str


def parse_date(date_str: str) -> str:
    date_str = date_str.strip()
    for fmt in ("%m/%d/%Y", "%-m/%-d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    parts = date_str.split("/")
    if len(parts) == 3:
        month, day, year = parts
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    return date_str


STREET_TYPES = {
    "st", "street", "rd", "road", "ave", "avenue", "ln", "lane", "loop", "cir", "circle",
    "way", "dr", "drive", "blvd", "boulevard", "ct", "court", "pl", "place", "trail",
    "trl", "path", "pkwy", "parkway", "hwy", "highway", "ter", "terrace", "row", "run",
}


def extract_community(address: str) -> str:
    """Extract the street name portion from a street address (heuristic only).

    Takes the street name portion (everything between house number and street type).
    Examples:
        "8504 ANTHIRIUM Loop" -> "ANTHIRIUM"
        "240 BLUE MIST Way" -> "BLUE MIST"
        "1262 PALM VIEW Rd" -> "PALM VIEW"
    """
    # Accela annotates private-provider records before the address, sometimes
    # without a space before the house number. Preserve the original address
    # on ParsedRow; remove only this known annotation for street matching.
    address = re.sub(r'^(?:\*+\s*PP\s*\*+|PP(?=\s+\d)|\*+)\s*', '', address.strip(), flags=re.IGNORECASE)
    # Take only the part before first comma if present
    street_part = address.split(",")[0].strip()
    words = street_part.split()
    if len(words) < 2:
        return street_part

    # Remove leading house number
    if words[0].replace("-", "").isdigit():
        words = words[1:]

    # Find the last street type and take everything before it
    for i in range(len(words) - 1, -1, -1):
        if words[i].lower().rstrip(".") in STREET_TYPES:
            words = words[:i]
            break

    return " ".join(words)


def normalize_street_community_map(mapping: dict[str, list[str]]) -> dict[str, list[str]]:
    """Normalize the reference keys without changing the stored source data.

    COMACK is the confirmed Bungalow Walk reference typo. Add the corrected
    key only for that association; preserve shared-street memberships.
    """
    normalized: dict[str, list[str]] = {}
    for street, communities in mapping.items():
        key = extract_community(street).strip().upper()
        if not key:
            continue
        for community in communities:
            if community not in normalized.setdefault(key, []):
                normalized[key].append(community)
            if key == 'COMACK' and community.strip().upper() == 'BUNGALOW WALK':
                if community not in normalized.setdefault('CORMACK', []):
                    normalized['CORMACK'].append(community)
    return normalized


# How county descriptions refer to communities that share a street.
COMMUNITY_HINTS = {
    "WILD BLUE": re.compile(r"\bWB\b", re.IGNORECASE),
    "SHELLSTONE": re.compile(r"\bSS6\d-\d+", re.IGNORECASE),
}


def narrow_shared_street(communities: list[str], description: str) -> list[str]:
    """Pick the one community the permit description names, else keep them all."""
    if len(communities) < 2 or not description:
        return communities
    named = [
        c for c in communities
        if c.upper() in description.upper()
        or (c.upper() in COMMUNITY_HINTS and COMMUNITY_HINTS[c.upper()].search(description))
    ]
    return named if len(named) == 1 else communities


def resolve_community(
    address: str,
    street_community_map: dict[str, list[str]] | None = None,
    description: str = "",
) -> str:
    """Resolve the community for an address using the street→community mapping.

    The map keys are UPPERCASE street-name-portions (e.g. "ANTHIRIUM", "BLUE MIST").
    A street may map to multiple communities (joined with " | ").

    Falls back to the heuristic ``extract_community()`` for streets not in the map.
    """
    raw = extract_community(address)
    if street_community_map:
        key = raw.strip().upper()
        communities = street_community_map.get(key)
        if communities:
            return " | ".join(narrow_shared_street(communities, description))
    return raw.upper()


def parse_address(project_name: str) -> tuple[str, str]:
    project_name = project_name.strip()
    if project_name.endswith(" :"):
        project_name = project_name[:-2].strip()
    parts = project_name.split(",", 1)
    address = parts[0].strip()
    address = re.sub(r'\s+', ' ', address)
    city_state_zip = parts[1].strip() if len(parts) > 1 else ""
    city_state_zip = re.sub(r'\s+', ' ', city_state_zip)
    return address, city_state_zip


def parse_row(
    row: pd.Series,
    street_community_map: dict[str, list[str]] | None = None,
) -> ParsedRow:
    date_original = str(row.get("Date", "")).strip()
    date_iso = parse_date(date_original)
    record_number = str(row.get("Record Number", "")).strip()
    record_type = str(row.get("Record Type", "")).strip()
    description = str(row.get("Description", "")).strip()
    project_name = str(row.get("Project Name", "")).strip()
    status = str(row.get("Status", "")).strip()
    short_notes = str(row.get("Short Notes", "")).strip()
    if short_notes.lower() == "nan":
        short_notes = ""
    if description.lower() == "nan":
        description = ""

    address, city_state_zip = parse_address(project_name)
    community = resolve_community(address, street_community_map, description)
    milestone = get_milestone(status)
    is_unrecognized = milestone == Milestone.UNRECOGNIZED and status != ""

    return ParsedRow(
        date=date_iso,
        date_original=date_original,
        record_number=record_number,
        record_type=record_type,
        description=description,
        address=address,
        city_state_zip=city_state_zip,
        status=status,
        milestone=milestone,
        short_notes=short_notes,
        is_unrecognized_status=is_unrecognized,
        community=community,
    )


@dataclass
class ScopeFilter:
    record_type: str = "Residential New Construction Permit"
    zip_codes: list[str] | None = None
    communities: list[str] | None = None

    def __post_init__(self):
        if self.zip_codes is None:
            self.zip_codes = ["34240"]
        if self.communities is None:
            self.communities = []


def apply_scope_filter(df: pd.DataFrame, scope: ScopeFilter) -> tuple[pd.DataFrame, int]:
    original_count = len(df)

    if scope.record_type:
        df = df[df["Record Type"].str.strip() == scope.record_type]

    if scope.zip_codes:
        zip_pattern = "|".join(scope.zip_codes)
        df = df[df["Project Name"].str.contains(zip_pattern, na=False, regex=True)]

    if scope.communities:
        community_pattern = "|".join(c.upper() for c in scope.communities)
        df = df[df["Project Name"].str.upper().str.contains(community_pattern, na=False, regex=True)]

    dropped = original_count - len(df)
    return df.reset_index(drop=True), dropped


def parse_csv(
    df: pd.DataFrame,
    scope: ScopeFilter | None = None,
    street_community_map: dict[str, list[str]] | None = None,
) -> tuple[list[ParsedRow], int]:
    if scope:
        df, dropped = apply_scope_filter(df, scope)
    else:
        dropped = 0

    rows = []
    for _, row in df.iterrows():
        parsed = parse_row(row, street_community_map)
        if parsed.record_number:
            rows.append(parsed)

    return rows, dropped
