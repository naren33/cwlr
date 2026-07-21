from __future__ import annotations

import datetime
import re
from typing import Any, Dict, Iterable, List, Optional, Union
from urllib.parse import urljoin

import requests
from requests import RequestException

QUALCOMM_BASE_URL = "https://careers.qualcomm.com"
QUALCOMM_SEARCH_API = f"{QUALCOMM_BASE_URL}/api/pcsx/search"


def _parse_date(value: Optional[Union[str, datetime.date, datetime.datetime]]) -> Optional[datetime.datetime]:
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value
    if isinstance(value, datetime.date):
        return datetime.datetime(value.year, value.month, value.day, tzinfo=datetime.timezone.utc)

    try:
        parsed = datetime.datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.timezone.utc)
        return parsed
    except ValueError:
        for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
            try:
                parsed = datetime.datetime.strptime(value, fmt)
                return parsed.replace(tzinfo=datetime.timezone.utc)
            except ValueError:
                continue
    return None


def _snake_case(value: str) -> str:
    return "_".join(
        part.lower()
        for part in value.replace("-", "_").replace(" ", "_").split("_")
        if part
    )


def _normalize_qualcomm_position(position: Dict[str, Any]) -> Dict[str, Any]:
    posted_ts = position.get("postedTs")
    posted_date = (
        datetime.datetime.utcfromtimestamp(posted_ts).replace(tzinfo=datetime.timezone.utc).isoformat()
        + "Z"
        if isinstance(posted_ts, (int, float))
        else None
    )

    return {
        "source": "qualcomm",
        "id": position.get("id") or position.get("displayJobId"),
        "title": position.get("name"),
        "department": position.get("department"),
        "locations": position.get("locations") or [],
        "standardized_locations": position.get("standardizedLocations") or [],
        "posted_ts": posted_ts,
        "posted_date": posted_date,
        "work_location_option": position.get("workLocationOption"),
        "job_url": urljoin(QUALCOMM_BASE_URL, position.get("positionUrl") or ""),
        "ats_job_id": position.get("atsJobId"),
        "raw": position,
    }


def _build_search_params(
    query: Optional[str] = None,
    locale: Optional[str] = None,
    location: Optional[str] = None,
    start: int = 0,
    group_id: str = "qualcomm.com",
    pid: Optional[str] = None,
    sort_by: Optional[str] = None,
    filters: Optional[Dict[str, Union[str, Iterable[str]]]] = None,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "domain": group_id,
        "start": int(start),
    }

    # If query is blank/None, don't send the parameter so the backend treats it as
    # "no query filter" (global jobs within the selected location).
    if query is not None:
        query_str = str(query).strip()
        if query_str:
            params["query"] = query_str


    # If location is blank/None or location=all, don't send the filter (return global jobs).
    if location is not None:
        location_str = str(location).strip()
        if location_str and location_str.lower() != "all":
            params["location"] = location_str


    if pid:
        params["pid"] = pid
    if sort_by:
        params["sort_by"] = sort_by
    if locale:
        params["hl"] = locale

    if filters:
        for filter_name, filter_value in filters.items():
            if filter_value is None:
                continue
            key = f"filter_{_snake_case(filter_name)}"
            if isinstance(filter_value, str):
                params[key] = filter_value
            else:
                for item in filter_value:
                    params.setdefault(key, [])
                    params[key].append(str(item))

    return params


def _fetch_qualcomm_jobs_api(
    query: Optional[str],
    locale: Optional[str],
    location: Optional[str],
    start: int,
    group_id: str,
    pid: Optional[str],
    sort_by: Optional[str],
    filters: Optional[Dict[str, Union[str, Iterable[str]]]],
) -> Dict[str, Any]:
    params = _build_search_params(query, locale, location, start, group_id, pid, sort_by, filters)
    try:
        response = requests.get(QUALCOMM_SEARCH_API, params=params, timeout=15)
        response.raise_for_status()
    except RequestException as exc:
        raise RuntimeError(f"Qualcomm API request failed: {exc}") from exc

    data = response.json()
    if not isinstance(data, dict) or "data" not in data:
        raise RuntimeError("Unexpected Qualcomm API response structure")

    return data["data"]


def _date_in_range(
    posted_ts: Optional[Union[int, float]],
    start_date: Optional[Union[str, datetime.date, datetime.datetime]],
    end_date: Optional[Union[str, datetime.date, datetime.datetime]],
) -> bool:
    # If no timestamp is provided, include the item only when no date filters are set
    if posted_ts is None:
        return start_date is None and end_date is None

    posted = datetime.datetime.utcfromtimestamp(posted_ts).replace(tzinfo=datetime.timezone.utc)
    start = _parse_date(start_date)
    end = _parse_date(end_date)

    if start and posted < start:
        return False
    if end and posted > end:
        return False
    return True


def fetch_qualcomm_jobs(
    query: Optional[str] = None,
    locale: Optional[str] = "en-US",
    location: Optional[str] = None,
    client_lat: Optional[float] = None,
    client_lon: Optional[float] = None,
    start: int = 0,
    pid: Optional[str] = None,

    group_id: str = "qualcomm.com",
    sort_by: Optional[str] = None,
    filters: Optional[Dict[str, Union[str, Iterable[str]]]] = None,
    start_date: Optional[Union[str, datetime.date, datetime.datetime]] = None,
    end_date: Optional[Union[str, datetime.date, datetime.datetime]] = None,
    max_results: Optional[int] = None,
    allow_html_fallback: bool = False,
) -> Dict[str, Any]:
    """Fetch Qualcomm job listings using the Qualcomm careers JSON search API.

    This function prefers the internal Qualcomm API at /api/pcsx/search and
    normalizes the results into a shared schema.
    """
    results: List[Dict[str, Any]] = []
    total_results = 0
    current_start = start

    while True:
        try:
            raw_data = _fetch_qualcomm_jobs_api(query, locale, location, current_start, group_id, pid, sort_by, filters)
        except Exception:
            if allow_html_fallback:
                raw_data = _fetch_qualcomm_jobs_html_fallback()
            else:
                raise
        positions = raw_data.get("positions") or []
        total_results = raw_data.get("count", total_results or len(positions))

        normalized = [
            _normalize_qualcomm_position(position)
            for position in positions
            if _date_in_range(position.get("postedTs"), start_date, end_date)
        ]
        results.extend(normalized)

        # Apply max_results only after filtering + sorting.
        # Keep collecting pages until either:
        # - we collected enough to satisfy max_results after sorting, or
        # - there are no more pages.
        if max_results is not None and len(results) >= max_results and not (start_date or end_date):
            results = results[:max_results]
            break


        page_size = len(positions)
        if page_size == 0:
            break

        current_start += page_size
        if current_start >= total_results:
            break

    # Optional geo-aware ordering.
    # If client coordinates are provided, we reorder results by proximity to the user
    # (nearest mapped India city first) and then by newest posted_ts.
    if client_lat is not None and client_lon is not None:
        geo_city_coords = {
            # India major cities (extendable)
            "Hyderabad": (17.3850, 78.4867),
            "Bangalore": (12.9716, 77.5946),
            "Bengaluru": (12.9716, 77.5946),
            "Chennai": (13.0827, 80.2707),
            "Mumbai": (19.0760, 72.8777),
            "Delhi": (28.6139, 77.2090),
            "New Delhi": (28.6139, 77.2090),
            "Pune": (18.5204, 73.8567),
            "Kolkata": (22.5726, 88.3639),
            "Ahmedabad": (23.0225, 72.5714),
            "Jaipur": (26.9124, 75.7873),
            "Lucknow": (26.8467, 80.9462),
            "Nagpur": (21.1458, 79.0882),
            "Coimbatore": (11.0168, 76.9558),
            "Kochi": (9.9312, 76.2673),
            "Gurgaon": (28.4595, 77.0266),
            "Noida": (28.5355, 77.3910),
            "Chandigarh": (30.7333, 76.7794),
        }

        def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
            import math

            R = 6371.0
            phi1 = math.radians(lat1)
            phi2 = math.radians(lat2)
            dphi = math.radians(lat2 - lat1)
            dlambda = math.radians(lon2 - lon1)
            a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
            c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
            return R * c

        def _extract_first_india_city_label(job: Dict[str, Any]) -> Optional[str]:
            # Try standardized_locations first (strings like "Hyderabad, TS, IN")
            raw_locs = job.get("standardized_locations") or job.get("locations") or []
            for loc in raw_locs or []:
                if not loc:
                    continue
                if isinstance(loc, str):
                    # city is usually before first comma
                    city = loc.split(",")[0].strip()
                    if city:
                        return city
                elif isinstance(loc, dict):
                    v = loc.get("name") or loc.get("label") or loc.get("location") or loc.get("value")
                    if v:
                        city = str(v).split(",")[0].strip()
                        if city:
                            return city
            return None

        def _posted_sort_ts(job: Dict[str, Any]) -> float:
            posted_ts = job.get("posted_ts")
            if isinstance(posted_ts, (int, float)):
                return float(posted_ts)
            pd = job.get("posted_date")
            parsed = _parse_date(pd)
            return parsed.timestamp() if parsed else 0.0

        def _proximity_distance_km(job: Dict[str, Any]) -> float:
            city = _extract_first_india_city_label(job)
            if not city:
                return float("inf")
            # Normalize city aliases
            if city in geo_city_coords:
                lat2, lon2 = geo_city_coords[city]
            else:
                # try aliases by containment
                matched = None
                for k in geo_city_coords.keys():
                    if city.lower() == k.lower() or city.lower().startswith(k.lower()):
                        matched = k
                        break
                if matched is None:
                    return float("inf")
                lat2, lon2 = geo_city_coords[matched]
            return _haversine_km(float(client_lat), float(client_lon), lat2, lon2)

        results.sort(key=lambda j: (_proximity_distance_km(j), -_posted_sort_ts(j)))

    # Sort newest -> oldest by posted_ts/posted_date.
    # Qualcomm UI may show a different (non-date) ordering; we keep the server deterministic
    # but make it configurable so the client can match the UI when needed.
    sort_mode = None
    if isinstance(filters, dict):
        sort_mode = filters.get("sort_mode")


    def _sort_key(job: Dict[str, Any]) -> float:
        posted_ts = job.get("posted_ts")
        if isinstance(posted_ts, (int, float)):
            return float(posted_ts)
        pd = job.get("posted_date")
        parsed = _parse_date(pd)
        return parsed.timestamp() if parsed else 0.0

    if sort_mode in (None, "date_desc"):
        results.sort(key=_sort_key, reverse=True)
    elif sort_mode == "none":
        # Keep API order.
        pass
    else:
        # Unknown mode: fallback to deterministic date ordering.
        results.sort(key=_sort_key, reverse=True)

    # If a date filter is applied, total_results should reflect the filtered set size.
    filtered_total_results = len(results) if (start_date or end_date) else total_results


    # Unique locations across returned jobs.
    # Support multiple possible schema shapes (strings or dicts)
    # because Qualcomm normalization can vary.
    unique_locations = set()
    for job in results:
        raw_locs = job.get("standardized_locations") or job.get("locations") or []

        for loc in raw_locs or []:
            if not loc:
                continue
            if isinstance(loc, str):
                unique_locations.add(loc)
            elif isinstance(loc, dict):
                # Try common keys.
                v = loc.get("name") or loc.get("label") or loc.get("location") or loc.get("value")
                if v:
                    unique_locations.add(str(v))
            else:
                unique_locations.add(str(loc))


    return {
        "source": "qualcomm",
        "results": results,
        "total_results": filtered_total_results,
        "total_locations": len(unique_locations),
    }




def _fetch_qualcomm_jobs_html_fallback(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    # Best-effort HTML fallback: fetch the careers landing page and extract
    # job links and brief metadata. This is fragile because the site relies
    # on JavaScript; use only when the API is unavailable.
    page_url = QUALCOMM_BASE_URL + "/careers/"
    try:
        resp = requests.get(page_url, timeout=15)
        resp.raise_for_status()
    except RequestException as exc:
        raise RuntimeError(f"Failed to fetch Qualcomm careers page: {exc}") from exc

    # Lazy import BeautifulSoup to avoid import-time dependency failures.
    try:
        from bs4 import BeautifulSoup  # type: ignore
    except Exception:
        raise RuntimeError("BeautifulSoup is required for HTML fallback but is not installed")

    soup = BeautifulSoup(resp.text, "html.parser")
    anchors = soup.find_all("a", href=True)
    jobs = {}
    for a in anchors:
        href = a["href"]
        if "/careers/job/" in href:
            # Normalize URL and extract ID
            position_url = href if href.startswith("/") else "/" + href
            position_url = position_url.split("?")[0]
            job_id = position_url.rstrip("/").split("/")[-1]
            title = a.get_text(strip=True)
            # try to find a nearby location element
            loc = None
            parent = a.parent
            if parent:
                loc_elem = parent.find(class_=re.compile(r"location|city|place")) if hasattr(parent, 'find') else None
                if loc_elem:
                    loc = loc_elem.get_text(strip=True)

            jobs[job_id] = {
                "id": job_id,
                "name": title or None,
                "locations": [loc] if loc else [],
                "positionUrl": position_url,
            }

    positions = list(jobs.values())
    return {
        "positions": positions,
        "count": len(positions),
        "filterDef": None,
        "resultsMetaData": {},
    }


if __name__ == "__main__":
    sample = fetch_qualcomm_jobs(query="engineer", location="India", max_results=10)
    print(sample["total_results"], "jobs fetched")
    for item in sample["results"][:3]:
        print(item["title"], item["job_url"], item["posted_date"])
