from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from common import PROJECT_ROOT

SETTINGS_FILE = PROJECT_ROOT / "backend" / "Eltorto" / "Eltorto.API" / "appsettings.json"
CONTAINER = "eltorto_postgres"
DATABASE = "eltorto_pg"
DATABASE_USER = "postgres"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Remove unapproved reviews that match spam rules.")
    parser.add_argument("--apply", action="store_true", help="delete matched reviews (default is dry-run)")
    parser.add_argument("--settings", default=str(SETTINGS_FILE))
    return parser.parse_args()


def load_rules(settings_path: Path) -> list[re.Pattern]:
    data = json.loads(settings_path.read_text(encoding="utf-8"))
    spam = data.get("Spam") or {}
    rules: list[re.Pattern] = []
    for word in spam.get("Words") or []:
        if not word or not word.strip():
            continue
        rules.append(
            re.compile(
                rf"(?<!\w){re.escape(word.strip())}(?!\w)",
                re.IGNORECASE | re.UNICODE,
            )
        )
    for stem in spam.get("Stems") or []:
        if not stem or not stem.strip():
            continue
        rules.append(
            re.compile(
                rf"(?<!\w){re.escape(stem.strip())}",
                re.IGNORECASE | re.UNICODE,
            )
        )
    for pattern in spam.get("Patterns") or []:
        if pattern:
            rules.append(re.compile(pattern, re.IGNORECASE | re.UNICODE))
    return rules


def fetch_reviews() -> list[dict]:
    query = (
        'SELECT json_agg(t) FROM (SELECT "Id", "Author", "Text", "Email" '
        'FROM public."Testimonials" WHERE "IsApproved" = false) t;'
    )
    result = subprocess.run(
        ["docker", "exec", CONTAINER, "psql", "-U", DATABASE_USER, "-d", DATABASE, "-t", "-A", "-c", query],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "psql failed")
    raw = result.stdout.strip()
    if not raw:
        return []
    return json.loads(raw)


def delete_reviews(ids: list[int]) -> None:
    id_list = ", ".join(str(item) for item in ids)
    result = subprocess.run(
        ["docker", "exec", CONTAINER, "psql", "-U", DATABASE_USER, "-d", DATABASE, "-c",
         f'DELETE FROM public."Testimonials" WHERE "Id" IN ({id_list});'],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "delete failed")


def main() -> int:
    args = parse_args()
    settings_path = Path(args.settings)
    if not settings_path.is_file():
        print(f"settings file not found: {settings_path}", file=sys.stderr)
        return 1

    try:
        rules = load_rules(settings_path)
        reviews = fetch_reviews()
    except (RuntimeError, json.JSONDecodeError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    matched: list[tuple[int, str, str]] = []
    for review in reviews:
        author = review.get("Author") or ""
        text = review.get("Text") or ""
        email = review.get("Email") or ""
        content = f"{author}\n{text}\n{email}"
        for rule in rules:
            if rule.search(content):
                matched.append((review["Id"], author, rule.pattern))
                break

    print(f"unapproved reviews: {len(reviews)}, matched: {len(matched)}")
    for review_id, author, rule in matched:
        print(f"  id={review_id} author={author!r} rule={rule!r}")

    if not matched:
        return 0

    if not args.apply:
        print("dry-run, nothing deleted; rerun with --apply to delete")
        return 0

    try:
        delete_reviews([item[0] for item in matched])
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"deleted: {len(matched)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
