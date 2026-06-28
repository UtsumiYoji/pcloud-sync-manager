#!/usr/bin/env python3
import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


STOP = threading.Event()
RUNNING_JOBS = set()
RUNNING_LOCK = threading.Lock()


def expand_path(value):
    return os.path.abspath(os.path.expandvars(os.path.expanduser(value)))


def parse_interval(value):
    if isinstance(value, (int, float)):
        if value <= 0:
            raise ValueError("interval must be greater than zero")
        return float(value)

    text = str(value).strip().lower()
    if not text:
        raise ValueError("interval is empty")

    units = {
        "s": 1,
        "sec": 1,
        "second": 1,
        "seconds": 1,
        "m": 60,
        "min": 60,
        "minute": 60,
        "minutes": 60,
        "h": 3600,
        "hour": 3600,
        "hours": 3600,
        "d": 86400,
        "day": 86400,
        "days": 86400,
    }

    for unit, multiplier in sorted(units.items(), key=lambda item: len(item[0]), reverse=True):
        if text.endswith(unit):
            number = float(text[: -len(unit)].strip())
            if number <= 0:
                raise ValueError("interval must be greater than zero")
            return number * multiplier

    number = float(text)
    if number <= 0:
        raise ValueError("interval must be greater than zero")
    return number


def setup_logging(config):
    log_level = config.get("log_level", "INFO").upper()
    handlers = [logging.StreamHandler(sys.stdout)]

    log_file = config.get("log_file")
    if log_file:
        path = Path(expand_path(log_file))
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(path))

    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )


def load_config(path):
    with open(path, "r", encoding="utf-8") as handle:
        config = json.load(handle)

    if not isinstance(config.get("jobs"), list) or not config["jobs"]:
        raise ValueError("config must contain a non-empty jobs array")

    defaults = config.get("defaults", {})
    normalized_jobs = []

    for raw_job in config["jobs"]:
        job = {**defaults, **raw_job}
        name = job.get("name")
        source = job.get("source")
        destination = job.get("destination")
        interval = job.get("interval")

        if not name:
            raise ValueError("each job needs a name")
        if not source:
            raise ValueError(f"job {name} needs source")
        if not destination:
            raise ValueError(f"job {name} needs destination")
        if not interval:
            raise ValueError(f"job {name} needs interval")

        job["source"] = expand_path(source)
        job["destination"] = expand_path(destination)
        job["interval_seconds"] = parse_interval(interval)
        job["mode"] = job.get("mode", "copy")
        job["enabled"] = job.get("enabled", True)
        job["dry_run"] = bool(job.get("dry_run", False))
        job["run_on_start"] = bool(job.get("run_on_start", True))
        job["require_mount"] = bool(job.get("require_mount", True))

        if job["mode"] not in ("copy", "sync"):
            raise ValueError(f"job {name} mode must be copy or sync")

        if "mount_check" in job:
            job["mount_check"] = expand_path(job["mount_check"])

        normalized_jobs.append(job)

    config["jobs"] = normalized_jobs
    return config


def is_mounted(path):
    result = subprocess.run(
        ["findmnt", "-T", path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def build_rclone_command(job):
    rclone_bin = job.get("rclone_bin", "rclone")
    command = [rclone_bin, job["mode"], job["source"], job["destination"]]

    if job.get("create_empty_source_dirs", True):
        command.append("--create-empty-src-dirs")

    if job.get("dry_run"):
        command.append("--dry-run")

    if job.get("checksum"):
        command.append("--checksum")

    for pattern in job.get("exclude", []):
        command.extend(["--exclude", pattern])

    for pattern in job.get("include", []):
        command.extend(["--include", pattern])

    for flag in job.get("extra_args", []):
        command.append(str(flag))

    return command


def run_job(job):
    name = job["name"]

    with RUNNING_LOCK:
        if name in RUNNING_JOBS:
            logging.info("[%s] previous run is still active; skipping", name)
            return
        RUNNING_JOBS.add(name)

    try:
        source = job["source"]
        destination = job["destination"]

        if not os.path.isdir(source):
            logging.error("[%s] source does not exist or is not a directory: %s", name, source)
            return

        if job.get("require_mount", True):
            mount_check = job.get("mount_check")
            if not mount_check:
                logging.error("[%s] require_mount=true but mount_check is not set", name)
                return
            if not is_mounted(mount_check):
                logging.error("[%s] mount is not active: %s", name, mount_check)
                return

        Path(destination).mkdir(parents=True, exist_ok=True)
        command = build_rclone_command(job)

        logging.info("[%s] starting %s -> %s (%s)", name, source, destination, job["mode"])
        result = subprocess.run(command, text=True, capture_output=True, check=False)

        if result.stdout.strip():
            logging.info("[%s] stdout:\n%s", name, result.stdout.strip())
        if result.stderr.strip():
            logging.warning("[%s] stderr:\n%s", name, result.stderr.strip())

        if result.returncode != 0:
            logging.error("[%s] failed with exit code %s", name, result.returncode)
            return

        logging.info("[%s] completed", name)
    finally:
        with RUNNING_LOCK:
            RUNNING_JOBS.discard(name)


def request_stop(signum, _frame):
    logging.info("received signal %s; stopping", signum)
    STOP.set()


def main():
    parser = argparse.ArgumentParser(description="Run JSON-defined rclone sync jobs.")
    parser.add_argument(
        "--config",
        default="~/.config/pcloud-sync-manager/config.json",
        help="Path to config.json",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run enabled jobs once and exit. Useful for testing.",
    )
    args = parser.parse_args()

    config_path = expand_path(args.config)
    config = load_config(config_path)
    setup_logging(config)

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    jobs = [job for job in config["jobs"] if job.get("enabled", True)]
    max_workers = int(config.get("max_workers", min(len(jobs), 4) or 1))

    logging.info("loaded %s enabled job(s) from %s", len(jobs), config_path)

    if args.once:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(run_job, job) for job in jobs]
            for future in futures:
                future.result()
        return 0

    next_runs = {}
    now = time.monotonic()
    for job in jobs:
        next_runs[job["name"]] = now if job.get("run_on_start", True) else now + job["interval_seconds"]

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        while not STOP.is_set():
            now = time.monotonic()
            for job in jobs:
                name = job["name"]
                if now >= next_runs[name]:
                    executor.submit(run_job, job)
                    next_runs[name] = now + job["interval_seconds"]

            sleep_for = min(max(min(next_runs.values()) - time.monotonic(), 1), 30)
            STOP.wait(sleep_for)

    logging.info("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
