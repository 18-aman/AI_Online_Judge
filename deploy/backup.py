"""Back up the judge database and prove the backup restores.

    python deploy/backup.py backup --container NAME [--user U] [--db D] [--out FILE]
    python deploy/backup.py verify FILE [--compare NAME] [--user U] [--db D]

backup runs pg_dump inside the running PostgreSQL container (read-only for the source) and
writes a custom-format archive. verify restores an archive into a disposable postgres:15
container with no published ports, prints row counts for the tables that hold grading
history, and, with --compare, checks them against the live database. The disposable
container is always removed. No credentials are read or written: both commands connect
through the container's local socket.
"""
import argparse
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Tables whose loss would change or erase historical results.
TABLES = ["problems", "test_cases", "problem_revisions", "submissions", "rejudges", "contests",
          "contest_problems", "contest_results", "rating_changes", "contest_audit", "users"]


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, **kwargs)


def counts(container, user, db):
    found = {}
    for table in TABLES:
        sql = f"SELECT to_regclass('public.{table}') IS NOT NULL"
        exists = docker("exec", container, "psql", "-U", user, "-d", db, "-tAc", sql,
                        capture_output=True, text=True).stdout.strip() == "t"
        if exists:
            found[table] = int(docker("exec", container, "psql", "-U", user, "-d", db, "-tAc",
                                      f"SELECT count(*) FROM {table}", capture_output=True, text=True).stdout)
    version = docker("exec", container, "psql", "-U", user, "-d", db, "-tAc",
                     "SELECT version_num FROM alembic_version", capture_output=True, text=True).stdout.strip()
    return found, version


def backup(args):
    out = Path(args.out or f"judge-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.dump")
    if out.exists():
        sys.exit(f"{out} already exists; choose another --out.")
    with out.open("xb") as stream:
        docker("exec", args.container, "pg_dump", "-U", args.user, "-d", args.db, "-Fc", stdout=stream)
    print(f"Wrote {out} ({out.stat().st_size:,} bytes). Store it outside this folder and verify it.")


def verify(args):
    archive = Path(args.file)
    if not archive.is_file():
        sys.exit(f"{archive} not found.")
    name = f"judge-restore-check-{int(time.time())}"
    docker("run", "-d", "--rm", "--name", name, "--network", "none",
           "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "postgres:15", stdout=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if subprocess.run(["docker", "exec", name, "pg_isready", "-U", "postgres", "-q"]).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)
        with archive.open("rb") as stream:
            docker("exec", "-i", name, "pg_restore", "-U", "postgres", "-d", "postgres", "--no-owner", stdin=stream)
        restored, version = counts(name, "postgres", "postgres")
        print(f"Restored schema revision {version}")
        for table, n in restored.items():
            print(f"  {table:18} {n:>8}")
        if args.compare:
            live, live_version = counts(args.compare, args.user, args.db)
            differ = {t: (live.get(t), restored.get(t)) for t in set(live) | set(restored) if live.get(t) != restored.get(t)}
            if live_version != version:
                differ["alembic_version"] = (live_version, version)
            if differ:
                for table, (a, b) in sorted(differ.items()):
                    print(f"MISMATCH {table}: live {a}, restored {b}")
                sys.exit("Restore differs from the live database (expected if data changed since the backup).")
            print("Restore matches the live database.")
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("backup")
    make.add_argument("--container", required=True, help="running PostgreSQL container name")
    make.add_argument("--out")
    check = commands.add_parser("verify")
    check.add_argument("file")
    check.add_argument("--compare", metavar="CONTAINER", help="live container to compare row counts with")
    for command in (make, check):
        command.add_argument("--user", default="judge")
        command.add_argument("--db", default="judge")
    args = parser.parse_args()
    backup(args) if args.command == "backup" else verify(args)


if __name__ == "__main__":
    main()
