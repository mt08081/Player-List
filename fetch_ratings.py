from __future__ import annotations

import csv
import io
import json
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent
CSV_FILE = BASE_DIR / "Player List - All Players.csv"
OUTPUT_FILE = BASE_DIR / "players.json"
BULK_URL = "https://ratings.fide.com/download/players_list.zip"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

BULK_COLUMNS = [
    "ID Number",
    "Name",
    "Fed",
    "Sex",
    "Tit",
    "WTit",
    "OTit",
    "FOA",
    "SRtng",
    "SGm",
    "SK",
    "RRtng",
    "RGm",
    "Rk",
    "BRtng",
    "BGm",
    "BK",
    "B-day",
    "Flag",
]

TITLE_MAP = {
    "grandmaster": "GM",
    "international master": "IM",
    "fide master": "FM",
    "candidate master": "CM",
    "woman grandmaster": "WGM",
    "woman international master": "WIM",
    "woman fide master": "WFM",
    "woman candidate master": "WCM",
    "arena grandmaster": "AGM",
    "arena international master": "AIM",
    "arena fide master": "AFM",
    "arena candidate master": "ACM",
    "g": "GM",
    "m": "IM",
    "f": "FM",
    "c": "CM",
    "wg": "WGM",
    "wm": "WIM",
    "wf": "WFM",
    "wc": "WCM",
}

FED_MAP = {
    "pakistan": "PAK",
    "india": "IND",
    "united states of america": "USA",
    "united states": "USA",
    "usa": "USA",
    "united arab emirates": "UAE",
    "uae": "UAE",
    "england": "ENG",
    "united kingdom": "ENG",
    "scotland": "SCO",
    "wales": "WLS",
    "canada": "CAN",
    "saudi arabia": "KSA",
    "qatar": "QAT",
    "oman": "OMA",
    "bahrain": "BRN",
    "kuwait": "KUW",
    "germany": "GER",
    "france": "FRA",
    "spain": "ESP",
    "italy": "ITA",
    "netherlands": "NED",
    "australia": "AUS",
    "china": "CHN",
    "russia": "RUS",
    "turkey": "TUR",
    "turkiye": "TUR",
    "bangladesh": "BAN",
    "sri lanka": "SRI",
    "iran": "IRI",
    "afghanistan": "AFG",
    "malaysia": "MAS",
    "singapore": "SGP",
    "indonesia": "INA",
    "egypt": "EGY",
    "south africa": "RSA",
    "fide": "FID",
}

LOWER_PARTICLES = {"ul", "bin", "ur", "al", "el", "de", "la", "van", "von", "bin-"}


def normalize_name(raw_name: str) -> str:
    """Normalize CSV/FIDE player names into clean 'First Last' display format."""
    text = re.sub(r"\s+", " ", str(raw_name or "")).strip()
    text = re.sub(r"^,+|,+$", "", text).strip()

    if "," in text:
        parts = [p.strip() for p in text.split(",") if p.strip()]
        if len(parts) >= 2:
            last = parts[0]
            first = " ".join(parts[1:])
            text = f"{first} {last}".strip()
        elif parts:
            text = parts[0]

    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "Unknown Player"

    letters = [ch for ch in text if ch.isalpha()]
    if letters and all(ch.isupper() for ch in letters):
        words = text.split(" ")
        text = " ".join(
            w.lower() if (i > 0 and w.lower() in LOWER_PARTICLES) else w.capitalize()
            for i, w in enumerate(words)
        )
    else:
        words = text.split(" ")
        fixed = []
        for idx, word in enumerate(words):
            w_letters = [ch for ch in word if ch.isalpha()]
            if w_letters and all(ch.islower() for ch in w_letters):
                low = word.lower()
                if idx > 0 and low in LOWER_PARTICLES:
                    fixed.append(low)
                else:
                    fixed.append(word.capitalize())
            else:
                fixed.append(word)
        text = " ".join(fixed)

    return text


def _map_title(raw_title: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", raw_title or "").strip()
    if not cleaned or cleaned.lower() == "none":
        return None
    mapped = TITLE_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    if len(cleaned) <= 5 and cleaned.isupper():
        return cleaned
    return cleaned.upper() if len(cleaned) <= 4 else cleaned


def _map_federation(country_text: str, flag_code: str | None) -> str | None:
    cleaned = re.sub(r"\s+", " ", country_text or "").strip()
    if cleaned:
        mapped = FED_MAP.get(cleaned.lower())
        if mapped:
            return mapped
    if flag_code:
        code = flag_code.strip().upper()
        if code:
            return code
    if cleaned:
        alpha = re.sub(r"[^A-Za-z]", "", cleaned).upper()
        if alpha:
            return alpha[:3]
    return None


def _parse_positive_rating(raw_val: str) -> int | None:
    cleaned = raw_val.strip()
    if cleaned.isdigit():
        num = int(cleaned)
        return num if num > 0 else None
    return None


def _compute_slices(header_line: str) -> dict[str, tuple[int, int | None]]:
    positions: list[tuple[str, int]] = []
    cursor = 0
    for col in BULK_COLUMNS:
        idx = header_line.find(col, cursor)
        if idx == -1:
            raise ValueError(f"Column {col!r} not found in FIDE bulk header: {header_line!r}")
        positions.append((col, idx))
        cursor = idx + len(col)

    slices: dict[str, tuple[int, int | None]] = {}
    for i, (col, start) in enumerate(positions):
        end = positions[i + 1][1] if i + 1 < len(positions) else None
        slices[col] = (start, end)
    return slices


def fetch_bulk_profiles(
    session: requests.Session, target_ids: set[int]
) -> dict[int, dict[str, Any]]:
    """Download FIDE's official players_list.zip and extract matched player records."""
    print(f"Downloading official FIDE list from {BULK_URL} ...")
    res = session.get(BULK_URL, headers=HEADERS, timeout=120)
    res.raise_for_status()

    wanted_strs = {str(fid) for fid in target_ids}
    matched: dict[int, dict[str, Any]] = {}

    with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
        members = zf.namelist()
        if not members:
            raise ValueError("Empty FIDE bulk zip archive")
        with zf.open(members[0]) as fh:
            header_line = fh.readline().decode("utf-8", errors="replace").rstrip("\r\n")
            slices = _compute_slices(header_line)
            id_slice = slices["ID Number"]

            for raw_line in fh:
                id_token = raw_line[id_slice[0] : id_slice[1]].decode("ascii", errors="ignore").strip()
                if id_token not in wanted_strs:
                    continue

                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
                fid = int(id_token)

                def col(name: str) -> str:
                    s, e = slices[name]
                    return line[s:e] if e is not None else line[s:]

                raw_name = col("Name").strip()
                fed = col("Fed").strip().upper() or None
                tit_raw = col("Tit").strip() or col("WTit").strip()
                title = _map_title(tit_raw) if tit_raw else None

                std = _parse_positive_rating(col("SRtng"))
                rapid = _parse_positive_rating(col("RRtng"))
                blitz = _parse_positive_rating(col("BRtng"))

                flag = col("Flag").strip().lower()
                inactive: list[str] = []
                if "i" in flag and std is not None:
                    inactive.append("std")

                matched[fid] = {
                    "name": normalize_name(raw_name) if raw_name else None,
                    "fide_id": fid,
                    "title": title,
                    "fed": fed,
                    "std": std,
                    "rapid": rapid,
                    "blitz": blitz,
                    "inactive": inactive,
                }

    print(f"Matched {len(matched)}/{len(target_ids)} players in official FIDE bulk list.")
    return matched


def extract_fide_profile(html_content: str) -> dict[str, Any]:
    """Parse canonical name, title, federation, ratings, and inactive flags from FIDE HTML."""
    soup = BeautifulSoup(html_content, "html.parser")

    name = None
    h1 = soup.find("h1", class_="player-title")
    if h1:
        raw_title_name = h1.get_text(" ", strip=True)
        if raw_title_name:
            name = normalize_name(raw_title_name)

    ratings: dict[str, int | None] = {"std": None, "rapid": None, "blitz": None}
    inactive: list[str] = []

    time_controls = [
        ("std", "profile-standart"),
        ("rapid", "profile-rapid"),
        ("blitz", "profile-blitz"),
    ]

    for tc_key, class_name in time_controls:
        container = soup.find("div", class_=lambda c: c and class_name in c)
        val: int | None = None
        container_text = ""

        if container:
            container_text = container.get_text(" ", strip=True)
            p_tag = container.find("p")
            if p_tag:
                val_str = p_tag.get_text(strip=True)
                if val_str.isdigit():
                    val = int(val_str)

        if val is None:
            m = re.search(
                rf"{class_name}[^>]*>.*?<p[^>]*>(.*?)</p>",
                html_content,
                re.DOTALL | re.IGNORECASE,
            )
            if m:
                candidate = m.group(1).strip()
                if candidate.isdigit():
                    val = int(candidate)

        ratings[tc_key] = val
        if val is not None and "inactive" in container_text.lower():
            inactive.append(tc_key)

    title = None
    title_block = soup.find("div", class_="profile-info-title")
    if title_block:
        p_tag = title_block.find("p")
        if p_tag:
            title = _map_title(p_tag.get_text(" ", strip=True))

    fed = None
    country_block = soup.find("div", class_="profile-info-country")
    if country_block:
        flag_code = None
        img = country_block.find("img")
        if img and img.get("src"):
            m_flag = re.search(r"/([a-zA-Z]{2,3})\.svg", img["src"])
            if m_flag:
                flag_code = m_flag.group(1)
        country_name = country_block.get_text(" ", strip=True)
        fed = _map_federation(country_name, flag_code)

    return {
        "name": name,
        "title": title,
        "fed": fed,
        "std": ratings["std"],
        "rapid": ratings["rapid"],
        "blitz": ratings["blitz"],
        "inactive": inactive,
    }


def _to_rating_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def load_existing_cache(path: Path) -> dict[int, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("players", []) if isinstance(raw, dict) else raw
        cache: dict[int, dict[str, Any]] = {}
        for item in items:
            fid = item.get("fide_id")
            if fid is None:
                continue
            fid_int = int(fid)
            if fid_int not in cache:
                cache[fid_int] = {
                    "name": normalize_name(item.get("name", "")),
                    "fide_id": fid_int,
                    "title": item.get("title"),
                    "fed": item.get("fed"),
                    "std": _to_rating_int(item.get("std")),
                    "rapid": _to_rating_int(item.get("rapid")),
                    "blitz": _to_rating_int(item.get("blitz")),
                    "inactive": list(item.get("inactive") or []),
                }
        return cache
    except Exception as exc:
        print(f"[warn] Could not read cache {path}: {exc}")
        return {}


def _parse_fide_id(raw_id: Any) -> int | None:
    if raw_id is None:
        return None
    text = str(raw_id).strip()
    if not text:
        return None
    if text.endswith(".0"):
        text = text[:-2]
    if text.isdigit():
        return int(text)
    return None


def load_csv_players(path: Path) -> list[tuple[int, str]]:
    seen: set[int] = set()
    entries: list[tuple[int, str]] = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for idx, raw_row in enumerate(reader, start=2):
            row = {str(k).strip(): v for k, v in raw_row.items() if k is not None}
            raw_id = row.get("FideID")
            fide_id = _parse_fide_id(raw_id)
            if fide_id is None:
                print(f"[warn] Row {idx} skipped (missing/invalid FideID {raw_id!r}): {row.get('Name')}")
                continue
            if fide_id in seen:
                print(f"[warn] Duplicate FideID {fide_id} skipped at row {idx}")
                continue
            seen.add(fide_id)
            entries.append((fide_id, normalize_name(str(row.get("Name", "")))))
    return entries


def fetch_player(
    session: requests.Session,
    fide_id: int,
    fallback_name: str,
    cached: dict[str, Any] | None,
) -> tuple[dict[str, Any], bool]:
    url = f"https://ratings.fide.com/profile/{fide_id}"
    last_err: str | None = None

    for attempt in range(3):
        try:
            res = session.get(url, headers=HEADERS, timeout=12)
            if res.status_code == 200:
                if "player-title" in res.text or "profile-standart" in res.text:
                    profile = extract_fide_profile(res.text)
                    return {
                        "name": profile["name"] or fallback_name,
                        "fide_id": fide_id,
                        "title": profile["title"],
                        "fed": profile["fed"],
                        "std": profile["std"],
                        "rapid": profile["rapid"],
                        "blitz": profile["blitz"],
                        "inactive": profile["inactive"],
                    }, True
                last_err = f"Invalid/empty FIDE HTML (len={len(res.text)})"
            else:
                last_err = f"HTTP {res.status_code}"
                if res.status_code not in (429, 500, 502, 503, 504):
                    break
        except Exception as exc:
            last_err = str(exc)

        if attempt < 2:
            time.sleep(0.8 * (2 ** attempt))

    if cached:
        print(f"[fallback-cache] {fide_id} ({fallback_name}): {last_err}")
        return {
            "name": cached.get("name") or fallback_name,
            "fide_id": fide_id,
            "title": cached.get("title"),
            "fed": cached.get("fed"),
            "std": cached.get("std"),
            "rapid": cached.get("rapid"),
            "blitz": cached.get("blitz"),
            "inactive": cached.get("inactive") or [],
        }, False

    print(f"[warn] {fide_id} ({fallback_name}): {last_err}")
    return {
        "name": fallback_name,
        "fide_id": fide_id,
        "title": None,
        "fed": None,
        "std": None,
        "rapid": None,
        "blitz": None,
        "inactive": [],
    }, False


def sort_key(player: dict[str, Any]) -> tuple[int, int, int, int, str]:
    std = player["std"] or 0
    rapid = player["rapid"] or 0
    blitz = player["blitz"] or 0
    best = max(std, rapid, blitz)
    return (-best, -rapid, -std, -blitz, player["name"].lower())


def main() -> None:
    cache = load_existing_cache(OUTPUT_FILE)
    csv_entries = load_csv_players(CSV_FILE)
    total = len(csv_entries)
    target_ids = {fid for fid, _ in csv_entries}
    print(f"Syncing {total} unique players from {CSV_FILE.name}...")

    session = requests.Session()
    bulk_map: dict[int, dict[str, Any]] = {}
    try:
        bulk_map = fetch_bulk_profiles(session, target_ids)
    except Exception as exc:
        print(f"[warn] Bulk download failed ({exc}); falling back to profile/cache sync.")

    results: list[dict[str, Any]] = []
    missing_entries: list[tuple[int, str]] = []

    for fid, fallback_name in csv_entries:
        if fid in bulk_map:
            row = bulk_map[fid]
            cached = cache.get(fid)
            # Preserve per-time-control inactive flags from cache if ratings match, else keep bulk inactive
            inactive = list(row["inactive"])
            if cached and cached.get("inactive"):
                merged_inactive = set(inactive)
                for tc in ("rapid", "blitz"):
                    if row[tc] is not None and cached.get(tc) == row[tc] and tc in cached["inactive"]:
                        merged_inactive.add(tc)
                inactive = sorted(merged_inactive)
            results.append({
                "name": row["name"] or fallback_name,
                "fide_id": fid,
                "title": row["title"],
                "fed": row["fed"],
                "std": row["std"],
                "rapid": row["rapid"],
                "blitz": row["blitz"],
                "inactive": inactive,
            })
        else:
            missing_entries.append((fid, fallback_name))

    live_fallback_ok = 0
    if missing_entries:
        if len(missing_entries) <= 20:
            print(f"Fetching {len(missing_entries)} remaining player(s) individually...")
            for idx, (fid, fallback_name) in enumerate(missing_entries):
                if idx > 0:
                    time.sleep(1.0)
                player, ok = fetch_player(session, fid, fallback_name, cache.get(fid))
                if ok:
                    live_fallback_ok += 1
                results.append(player)
        else:
            print(f"[warn] {len(missing_entries)} missing from bulk list (>20); using cache/fallback.")
            for fid, fallback_name in missing_entries:
                cached = cache.get(fid)
                results.append(cached if cached else {
                    "name": fallback_name,
                    "fide_id": fid,
                    "title": None,
                    "fed": None,
                    "std": None,
                    "rapid": None,
                    "blitz": None,
                    "inactive": [],
                })

    if not bulk_map and live_fallback_ok == 0:
        raise SystemExit(
            "[error] Bulk FIDE download failed and no live profile fallback succeeded; "
            "aborting without overwriting players.json."
        )

    results.sort(key=sort_key)

    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(results),
        "players": results,
    }
    OUTPUT_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"Done! Wrote {len(results)} players to {OUTPUT_FILE.name} "
        f"(bulk={len(bulk_map)}, profile_live={live_fallback_ok}/{len(missing_entries)})."
    )


if __name__ == "__main__":
    main()
