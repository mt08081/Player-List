from __future__ import annotations

import argparse
import csv
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

BASE_DIR = Path(__file__).resolve().parent
CSV_FILE = BASE_DIR / "Player List - All Players.csv"
OUTPUT_FILE = BASE_DIR / "players.json"
LICHESS_FIDE_API = "https://lichess.org/api/fide/player/{fide_id}"

HEADERS = {
    "Accept": "application/json",
    "User-Agent": "ChessedictsPlayerBase/1.0 (+https://github.com/mt08081/Player-List)",
}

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


def _map_title(raw_title: Any) -> str | None:
    if not raw_title:
        return None
    cleaned = re.sub(r"\s+", " ", str(raw_title)).strip()
    if not cleaned or cleaned.lower() == "none":
        return None
    mapped = TITLE_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    if len(cleaned) <= 5 and cleaned.isupper():
        return cleaned
    return cleaned.upper() if len(cleaned) <= 4 else cleaned


def _to_rating_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, int):
        return val if val > 0 else None
    if isinstance(val, str) and val.strip().isdigit():
        num = int(val.strip())
        return num if num > 0 else None
    return None


def _parse_fide_id(raw_id: Any) -> int | None:
    if raw_id is None:
        return None
    text = str(raw_id).strip()
    if not text:
        return None
    if text.endswith(".0"):
        text = text[:-2]
    return int(text) if text.isdigit() else None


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
                print(f"[warn] Row {idx} skipped (missing/invalid FideID {raw_id!r}): {row.get('Name')}", flush=True)
                continue
            if fide_id in seen:
                print(f"[warn] Duplicate FideID {fide_id} skipped at row {idx}", flush=True)
                continue
            seen.add(fide_id)
            entries.append((fide_id, normalize_name(str(row.get("Name", "")))))
    return entries


def load_existing_cache(path: Path) -> dict[int, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw.get("players", []) if isinstance(raw, dict) else raw
        cache: dict[int, dict[str, Any]] = {}
        for item in items:
            fid = _parse_fide_id(item.get("fide_id"))
            if fid is None or fid in cache:
                continue
            cache[fid] = {
                "name": normalize_name(item.get("name", "")),
                "fide_id": fid,
                "title": item.get("title"),
                "fed": item.get("fed"),
                "std": _to_rating_int(item.get("std")),
                "rapid": _to_rating_int(item.get("rapid")),
                "blitz": _to_rating_int(item.get("blitz")),
                "inactive": list(item.get("inactive") or []),
            }
        return cache
    except Exception as exc:
        print(f"[warn] Could not read cache {path}: {exc}", flush=True)
        return {}


def fetch_lichess_fide(
    session: requests.Session,
    fide_id: int,
    fallback_name: str,
    cached: dict[str, Any] | None,
) -> tuple[dict[str, Any], str]:
    """Fetch player record from Lichess's official public FIDE API."""
    url = LICHESS_FIDE_API.format(fide_id=fide_id)
    last_err = ""

    for attempt in range(3):
        try:
            res = session.get(url, headers=HEADERS, timeout=(10, 15))
            if res.status_code == 200:
                data = res.json()
                std = _to_rating_int(data.get("standard"))
                rapid = _to_rating_int(data.get("rapid"))
                blitz = _to_rating_int(data.get("blitz"))
                fed = (data.get("federation") or "").strip().upper() or None
                title = _map_title(data.get("title"))
                name = normalize_name(data.get("name")) if data.get("name") else fallback_name

                inactive_set: set[str] = set()
                if data.get("inactive") and std is not None:
                    inactive_set.add("std")
                if cached and cached.get("inactive"):
                    for tc in ("rapid", "blitz"):
                        rating_val = rapid if tc == "rapid" else blitz
                        if rating_val is not None and cached.get(tc) == rating_val and tc in cached["inactive"]:
                            inactive_set.add(tc)

                return {
                    "name": name,
                    "fide_id": fide_id,
                    "title": title,
                    "fed": fed,
                    "std": std,
                    "rapid": rapid,
                    "blitz": blitz,
                    "inactive": sorted(inactive_set),
                }, "ok"

            if res.status_code == 404:
                if cached:
                    return cached, "not_found"
                return {
                    "name": fallback_name,
                    "fide_id": fide_id,
                    "title": None,
                    "fed": None,
                    "std": None,
                    "rapid": None,
                    "blitz": None,
                    "inactive": [],
                }, "not_found"

            last_err = f"HTTP {res.status_code}"
            if res.status_code == 429:
                retry_after = res.headers.get("Retry-After", "")
                wait = float(retry_after) if retry_after.isdigit() else (2.0 * (attempt + 1))
                time.sleep(min(wait, 15.0))
                continue
            if res.status_code < 500:
                break
        except Exception as exc:
            last_err = str(exc)

        if attempt < 2:
            time.sleep([2.0, 5.0, 10.0][attempt])

    print(f"[warn] {fide_id} ({fallback_name}): {last_err}", flush=True)
    if cached:
        return cached, "error"
    return {
        "name": fallback_name,
        "fide_id": fide_id,
        "title": None,
        "fed": None,
        "std": None,
        "rapid": None,
        "blitz": None,
        "inactive": [],
    }, "error"


def sort_key(player: dict[str, Any]) -> tuple[int, int, int, int, str]:
    std = player["std"] or 0
    rapid = player["rapid"] or 0
    blitz = player["blitz"] or 0
    best = max(std, rapid, blitz)
    return (-best, -rapid, -std, -blitz, player["name"].lower())


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Chessedicts FIDE player ratings.")
    parser.add_argument(
        "--new-only",
        action="store_true",
        help="Only fetch FIDE IDs not already present in players.json.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.12,
        help="Polite delay in seconds between Lichess API requests (default: 0.12).",
    )
    args = parser.parse_args()

    cache = load_existing_cache(OUTPUT_FILE)
    csv_entries = load_csv_players(CSV_FILE)
    total = len(csv_entries)
    mode_label = "new-only" if args.new_only else "full"
    print(f"Syncing {total} unique players from {CSV_FILE.name} (mode={mode_label})...", flush=True)

    session = requests.Session()
    results: list[dict[str, Any]] = []
    attempted = 0
    live_ok = 0
    not_found = 0
    errors = 0
    reused = 0

    for fid, fallback_name in csv_entries:
        cached = cache.get(fid)
        if args.new_only and cached is not None:
            results.append(cached)
            reused += 1
            continue

        if attempted > 0 and args.delay > 0:
            time.sleep(args.delay)

        attempted += 1
        player, status = fetch_lichess_fide(session, fid, fallback_name, cached)
        if status == "ok":
            live_ok += 1
        elif status == "not_found":
            not_found += 1
        else:
            errors += 1
        results.append(player)

        if attempted % 50 == 0:
            print(f"Fetched {attempted} players (ok={live_ok}, 404={not_found}, err={errors})...", flush=True)

    if attempted > 0 and live_ok == 0 and not_found == 0:
        raise SystemExit(
            "[error] Lichess FIDE API unreachable (all requests failed); "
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
        f"(reused={reused}, fetched_ok={live_ok}, not_found={not_found}, err={errors}).",
        flush=True,
    )


if __name__ == "__main__":
    main()
