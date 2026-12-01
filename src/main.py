import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

import httpx

try:
    from apify import Actor
except ImportError:  # pragma: no cover
    Actor = None


async def fetch_remote_jobs(
    search_query: str = "",
    category: str = "software-dev",
    max_items: int = 100,
    logger: logging.Logger | None = None,
) -> list[dict[str, Any]]:
    log = logger or logging.getLogger("RemoteJobsActor")
    q = search_query.strip().lower()
    jobs: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    headers = {"User-Agent": "Mozilla/5.0 (compatible; RemoteTechJobsActor/1.0)", "Accept": "application/json"}

    async with httpx.AsyncClient(headers=headers, timeout=15.0) as client:
        # 1. Remotive Official Open API
        try:
            params: dict[str, Any] = {"limit": min(100, max_items)}
            if category.strip():
                params["category"] = category.strip()
            if q:
                params["search"] = q
            resp = await client.get("https://remotive.com/api/remote-jobs", params=params)
            if resp.status_code == 200:
                for it in resp.json().get("jobs", []):
                    url = str(it.get("url") or "")
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)
                    jobs.append(
                        {
                            "source": "Remotive",
                            "title": it.get("title") or "",
                            "company": it.get("company_name") or "",
                            "category": it.get("category") or "",
                            "location": it.get("candidate_required_location") or "Worldwide",
                            "salary": it.get("salary") or "Not disclosed",
                            "job_type": it.get("job_type") or "full_time",
                            "tags": it.get("tags") or [],
                            "published_at": it.get("publication_date") or "",
                            "apply_url": url,
                        }
                    )
                    if len(jobs) >= max_items:
                        break
        except Exception as exc:
            log.warning("Remotive fetch warning: %s", exc)

        # 2. Arbeitnow Official Public Job Board API (remote jobs)
        if len(jobs) < max_items:
            try:
                resp2 = await client.get("https://www.arbeitnow.com/api/job-board-api")
                if resp2.status_code == 200:
                    for it in resp2.json().get("data", []):
                        if not it.get("remote"):
                            continue
                        url = str(it.get("url") or "")
                        if not url or url in seen_urls:
                            continue
                        title = str(it.get("title") or "")
                        tags = it.get("tags") or []
                        blob = f"{title} {' '.join(str(t) for t in tags)}".lower()
                        if q and q not in blob:
                            continue
                        seen_urls.add(url)
                        ts = it.get("created_at")
                        pub_iso = (
                            datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
                            if isinstance(ts, (int, float))
                            else ""
                        )
                        jobs.append(
                            {
                                "source": "Arbeitnow",
                                "title": title,
                                "company": it.get("company_name") or "",
                                "category": ", ".join(str(t) for t in tags[:3]) or "Tech",
                                "location": it.get("location") or "Remote",
                                "salary": "Not disclosed",
                                "job_type": ", ".join(it.get("job_types") or []) or "full_time",
                                "tags": tags,
                                "published_at": pub_iso,
                                "apply_url": url,
                            }
                        )
                        if len(jobs) >= max_items:
                            break
            except Exception as exc:
                log.warning("Arbeitnow fetch warning: %s", exc)

    return jobs[:max_items]


async def main() -> None:
    if Actor is None:
        logging.basicConfig(level=logging.INFO)
        data = await fetch_remote_jobs(search_query="python", category="software-dev", max_items=15)
        print(f"Dry-run fetched {len(data)} remote tech jobs.")
        if data:
            print("Sample:", data[0])
        return

    async with Actor:
        inp = await Actor.get_input() or {}
        Actor.log.info("Starting Global Remote Tech Jobs Scraper with input: %s", inp)
        jobs = await fetch_remote_jobs(
            search_query=str(inp.get("searchQuery", "")),
            category=str(inp.get("category", "software-dev")),
            max_items=int(inp.get("maxItems", 100)),
            logger=Actor.log,
        )
        if jobs:
            await Actor.push_data(jobs)
        Actor.log.info("Done! Pushed %d remote tech jobs.", len(jobs))
