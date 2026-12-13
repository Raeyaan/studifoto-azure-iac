#!/usr/bin/env python3
"""
Parallel Change Phase 2 (Migrate): Idempotent, resumable batch migration
of legacy photo binaries from PostgreSQL (photos.image_data) into private
Azure Blob Storage using Managed Identity (zero storage account keys).

Safe to abort at any time and re-run:
- Uploads blob first with overwrite=True
- Updates photos.image_key inside a per-batch transaction
- Only queries rows WHERE image_key IS NULL
"""

import argparse
import os
import sys
import time
from typing import Optional

import psycopg
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContentSettings


def normalize_pg_dsn(raw_url: str) -> str:
    """Convert SQLAlchemy-style URLs (postgresql+psycopg://) to libpq DSN."""
    if raw_url.startswith("postgresql+psycopg://"):
        return raw_url.replace("postgresql+psycopg://", "postgresql://", 1)
    if raw_url.startswith("postgresql+psycopg2://"):
        return raw_url.replace("postgresql+psycopg2://", "postgresql://", 1)
    return raw_url


def extension_for_mime(mime_type: Optional[str]) -> str:
    if not mime_type or "/" not in mime_type:
        return "bin"
    return mime_type.split("/", 1)[1].strip().lower() or "bin"


def migrate_photos(
    database_url: str,
    storage_account_url: str,
    container_name: str,
    batch_size: int = 25,
    max_batches: int = 0,
    sleep_between_batches: float = 0.0,
    dry_run: bool = False,
) -> dict:
    dsn = normalize_pg_dsn(database_url)
    container = None
    if not dry_run:
        credential = DefaultAzureCredential()
        blob_service = BlobServiceClient(
            account_url=storage_account_url.rstrip("/"),
            credential=credential,
        )
        container = blob_service.get_container_client(container_name)

    total_migrated = 0
    total_bytes = 0
    batches_done = 0
    started_at = time.monotonic()

    with psycopg.connect(dsn) as conn:
        while True:
            if max_batches > 0 and batches_done >= max_batches:
                print(
                    f"[migrate] Reached --max-batches={max_batches}; stopping cleanly (safe to resume).",
                    flush=True,
                )
                break

            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, mime_type, image_data
                    FROM photos
                    WHERE image_key IS NULL
                    ORDER BY id
                    LIMIT %s
                    """,
                    (batch_size,),
                )
                rows = cur.fetchall()

            if not rows:
                print("[migrate] No unmigrated rows remaining (image_key IS NULL count = 0).", flush=True)
                break

            batches_done += 1
            batch_bytes = 0
            batch_ids = []

            for photo_id, mime_type, image_data in rows:
                if image_data is None:
                    raise RuntimeError(
                        f"Photo id={photo_id} has both image_key IS NULL and image_data IS NULL"
                    )
                raw_bytes = bytes(image_data)
                ext = extension_for_mime(mime_type)
                blob_key = f"{photo_id}.{ext}"

                if not dry_run:
                    container.upload_blob(
                        name=blob_key,
                        data=raw_bytes,
                        overwrite=True,
                        content_settings=ContentSettings(
                            content_type=mime_type or "application/octet-stream"
                        ),
                    )
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE photos SET image_key = %s WHERE id = %s AND image_key IS NULL",
                            (blob_key, photo_id),
                        )

                batch_bytes += len(raw_bytes)
                batch_ids.append(photo_id)

            if not dry_run:
                conn.commit()

            total_migrated += len(batch_ids)
            total_bytes += batch_bytes

            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM photos WHERE image_key IS NULL")
                remaining = cur.fetchone()[0]

            mode_label = "DRY-RUN" if dry_run else "COMMITTED"
            print(
                f"[migrate] Batch {batches_done} ({mode_label}): "
                f"migrated={len(batch_ids)} (ids {batch_ids[0]}..{batch_ids[-1]}), "
                f"bytes={batch_bytes:,}, remaining={remaining}",
                flush=True,
            )

            if dry_run:
                break

            if sleep_between_batches > 0 and remaining > 0:
                time.sleep(sleep_between_batches)

    elapsed = round(time.monotonic() - started_at, 2)
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*), count(*) FILTER (WHERE image_key IS NULL) FROM photos"
            )
            total_rows, unmigrated_rows = cur.fetchone()

    summary = {
        "batches_done": batches_done,
        "migrated_this_run": total_migrated,
        "bytes_uploaded": total_bytes,
        "elapsed_seconds": elapsed,
        "total_photos": total_rows,
        "remaining_unmigrated": unmigrated_rows,
    }
    print(f"[migrate] Summary: {summary}", flush=True)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent batch migration of StudiFoto photos from PostgreSQL to Azure Blob Storage."
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=25,
        help="Number of photos to migrate per transaction batch (default: 25)",
    )
    parser.add_argument(
        "--max-batches",
        type=int,
        default=0,
        help="Maximum batches to run before stopping cleanly (0 = all remaining)",
    )
    parser.add_argument(
        "--sleep-between-batches",
        type=float,
        default=0.0,
        help="Optional pause in seconds between batches (default: 0)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect the first batch without uploading or updating PostgreSQL",
    )
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL", "")
    storage_account_url = os.environ.get("STORAGE_ACCOUNT_URL", "")
    container_name = os.environ.get("STORAGE_CONTAINER_NAME", "photos")

    if not database_url:
        print("ERROR: DATABASE_URL environment variable is required.", file=sys.stderr)
        return 1
    if not args.dry_run and not storage_account_url:
        print("ERROR: STORAGE_ACCOUNT_URL environment variable is required.", file=sys.stderr)
        return 1

    migrate_photos(
        database_url=database_url,
        storage_account_url=storage_account_url,
        container_name=container_name,
        batch_size=args.batch_size,
        max_batches=args.max_batches,
        sleep_between_batches=args.sleep_between_batches,
        dry_run=args.dry_run,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
