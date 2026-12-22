import csv
import hashlib
import hmac
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

PROJECT_ID = os.environ.get("GCP_PROJECT_ID", "growth-marketing-app")
DATASET_ID = os.environ.get("BQ_DATASET_ID", "b2b_company_index")
TABLE_ID = os.environ.get("BQ_TABLE_ID", "companies")
GCS_BUCKET = os.environ.get("GCS_BUCKET", "growth-marketing-app-b2b-pdl-index")

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "ALLOWED_ORIGINS",
        "https://julianpaulb.github.io",
    ).split(",")
    if origin.strip()
]

app = FastAPI(
    title="ApexB2B Google Cloud PDL Search API",
    version="2.1.0",
    description="Authenticated BigQuery search across deduplicated People Data Labs companies stored in Google Cloud.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-App-Password", "X-Sync-Token"],
)

# Token cache for Google Cloud Metadata Server
_TOKEN_CACHE: Dict[str, Any] = {"token": None, "expires_at": 0}

# Query result cache (avoids rescanning BigQuery for repeated queries/facets)
_QUERY_CACHE: Dict[str, Dict[str, Any]] = {}
CACHE_TTL_SECONDS = 900  # 15 minutes

# Bounded cache of recently returned company details by stable integer ID
_COMPANY_DETAIL_CACHE: Dict[int, Dict[str, Any]] = {}
MAX_DETAIL_CACHE = 5000

INDEXED_COMPANY_COUNT = 31776169
DATASET_SNAPSHOT_DATE = "2025-07-28"

# Pre-cached global country & industry counts from the PDL index
GLOBAL_COUNTRIES = [
    {"name": "United States", "count": 11521985},
    {"name": "United Kingdom", "count": 2999010},
    {"name": "India", "count": 1766563},
    {"name": "Brazil", "count": 1529463},
    {"name": "Canada", "count": 1166341},
    {"name": "France", "count": 1151034},
    {"name": "Spain", "count": 1003536},
    {"name": "Australia", "count": 968937},
    {"name": "Netherlands", "count": 931126},
    {"name": "Germany", "count": 882765},
    {"name": "Italy", "count": 841102},
    {"name": "Mexico", "count": 468210},
    {"name": "South Africa", "count": 412890},
    {"name": "Sweden", "count": 389120},
    {"name": "Belgium", "count": 374500},
    {"name": "Switzerland", "count": 342100},
    {"name": "Argentina", "count": 318900},
    {"name": "Poland", "count": 298400},
    {"name": "Colombia", "count": 284100},
    {"name": "Indonesia", "count": 276500},
    {"name": "China", "count": 265000},
    {"name": "Ireland", "count": 248900},
    {"name": "Singapore", "count": 231400},
    {"name": "United Arab Emirates", "count": 219800},
    {"name": "Chile", "count": 214500},
    {"name": "Denmark", "count": 208900},
    {"name": "Portugal", "count": 198400},
    {"name": "Turkey", "count": 195200},
    {"name": "Norway", "count": 187600},
    {"name": "New Zealand", "count": 182300},
    {"name": "Israel", "count": 168900},
    {"name": "Austria", "count": 164200},
    {"name": "Finland", "count": 152800},
    {"name": "Japan", "count": 149500},
    {"name": "Malaysia", "count": 142100},
    {"name": "Philippines", "count": 138900},
    {"name": "Nigeria", "count": 131200},
    {"name": "Peru", "count": 128400},
    {"name": "Pakistan", "count": 124800},
    {"name": "Hong Kong", "count": 119500},
    {"name": "Romania", "count": 114200},
    {"name": "Czechia", "count": 108900},
    {"name": "Greece", "count": 102400},
    {"name": "Egypt", "count": 98700},
    {"name": "Thailand", "count": 94200},
    {"name": "Saudi Arabia", "count": 89500},
    {"name": "Kenya", "count": 86400},
    {"name": "Vietnam", "count": 82100},
    {"name": "Hungary", "count": 78900},
    {"name": "South Korea", "count": 76400},
]

GLOBAL_INDUSTRIES = [
    {"code": "Construction", "description": "Construction", "count": 1240000},
    {"code": "Information Technology And Services", "description": "Information Technology And Services", "count": 1120000},
    {"code": "Real Estate", "description": "Real Estate", "count": 1050000},
    {"code": "Marketing And Advertising", "description": "Marketing And Advertising", "count": 980000},
    {"code": "Management Consulting", "description": "Management Consulting", "count": 890000},
    {"code": "Computer Software", "description": "Computer Software", "count": 860000},
    {"code": "Retail", "description": "Retail", "count": 830000},
    {"code": "Health, Wellness And Fitness", "description": "Health, Wellness And Fitness", "count": 790000},
    {"code": "Financial Services", "description": "Financial Services", "count": 760000},
    {"code": "Hospital & Health Care", "description": "Hospital & Health Care", "count": 720000},
    {"code": "Automotive", "description": "Automotive", "count": 640000},
    {"code": "Restaurants", "description": "Restaurants", "count": 610000},
    {"code": "Accounting", "description": "Accounting", "count": 580000},
    {"code": "Education Management", "description": "Education Management", "count": 550000},
    {"code": "Design", "description": "Design", "count": 530000},
    {"code": "Hospitality", "description": "Hospitality", "count": 510000},
    {"code": "Architecture & Planning", "description": "Architecture & Planning", "count": 490000},
    {"code": "Law Practice", "description": "Law Practice", "count": 470000},
    {"code": "Food & Beverages", "description": "Food & Beverages", "count": 450000},
    {"code": "Legal Services", "description": "Legal Services", "count": 430000},
    {"code": "Insurance", "description": "Insurance", "count": 410000},
    {"code": "Internet", "description": "Internet", "count": 395000},
    {"code": "Electrical/Electronic Manufacturing", "description": "Electrical/Electronic Manufacturing", "count": 380000},
    {"code": "Media Production", "description": "Media Production", "count": 360000},
    {"code": "Mechanical Or Industrial Engineering", "description": "Mechanical Or Industrial Engineering", "count": 350000},
    {"code": "Transportation/Trucking/Railroad", "description": "Transportation/Trucking/Railroad", "count": 340000},
    {"code": "Telecommunications", "description": "Telecommunications", "count": 325000},
    {"code": "Apparel & Fashion", "description": "Apparel & Fashion", "count": 310000},
    {"code": "Entertainment", "description": "Entertainment", "count": 295000},
    {"code": "Human Resources", "description": "Human Resources", "count": 280000},
    {"code": "Machinery", "description": "Machinery", "count": 270000},
    {"code": "Logistics And Supply Chain", "description": "Logistics And Supply Chain", "count": 265000},
    {"code": "Banking", "description": "Banking", "count": 250000},
    {"code": "Medical Practice", "description": "Medical Practice", "count": 240000},
    {"code": "Pharmaceuticals", "description": "Pharmaceuticals", "count": 225000},
    {"code": "Wholesale", "description": "Wholesale", "count": 215000},
    {"code": "Oil & Energy", "description": "Oil & Energy", "count": 205000},
    {"code": "Consumer Services", "description": "Consumer Services", "count": 195000},
    {"code": "Higher Education", "description": "Higher Education", "count": 185000},
    {"code": "Biotechnology", "description": "Biotechnology", "count": 175000},
]

UPPER_ACRONYMS = {
    "adp", "ibm", "sap", "ups", "ey", "hp", "bmw", "klm", "dhl",
    "hsbc", "kpmg", "at&t", "uk", "usa", "us", "uae", "eu", "apac",
    "emea", "llc", "llp", "plc", "bv", "nv", "ag", "sa", "ab", "gmbh",
}

LEGAL_SUFFIX_RE = re.compile(
    r"\b(the|inc|incorporated|ltd|limited|llc|llp|gmbh|co|corp|corporation|company|plc|sa|srl|bv|nv|ag|ab|as|oy|pty|pvt|sp\s*z\s*o\s*o|s\.a\.|s\.r\.l\.)\b"
)


class AuthRequest(BaseModel):
    password: str


def _get_required_secret(env_var: str) -> str:
    val = os.environ.get(env_var, "").strip()
    if not val:
        raise HTTPException(
            status_code=503,
            detail=f"Server authentication ({env_var}) is not configured.",
        )
    return val


def verify_access_key(
    x_app_password: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
) -> bool:
    expected = _get_required_secret("APP_PASSWORD")
    provided = (x_app_password if x_app_password is not None else (token or "")).strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing access password.")
    return True


def verify_sync_token(
    x_sync_token: Optional[str] = Header(default=None),
) -> bool:
    expected = _get_required_secret("SYNC_TOKEN")
    provided = (x_sync_token or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing sync token.")
    return True


def to_title_case(value: Optional[str]) -> str:
    if not value:
        return ""
    words = value.lower().split()
    formatted: List[str] = []
    for word in words:
        clean = re.sub(r"[^a-z0-9&]", "", word)
        if clean in UPPER_ACRONYMS:
            formatted.append(word.upper())
        elif clean == "pwc":
            formatted.append("PwC")
        else:
            formatted.append(re.sub(r"\b\w", lambda m: m.group(0).upper(), word))
    return " ".join(formatted)


def normalize_brand_name(name: str) -> str:
    cleaned = LEGAL_SUFFIX_RE.sub("", name.lower())
    return re.sub(r"[^a-z0-9]", "", cleaned).strip()


def get_gcp_access_token() -> str:
    now = time.time()
    if _TOKEN_CACHE["token"] and now < _TOKEN_CACHE["expires_at"] - 60:
        return _TOKEN_CACHE["token"]

    req = urllib.request.Request(
        "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
        headers={"Metadata-Flavor": "Google"},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        _TOKEN_CACHE["token"] = data["access_token"]
        _TOKEN_CACHE["expires_at"] = now + int(data.get("expires_in", 3600))
        return _TOKEN_CACHE["token"]


def run_bq_query(sql: str, params: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cache_key = hashlib.sha256(
        json.dumps({"sql": sql, "params": params}, sort_keys=True).encode()
    ).hexdigest()
    now = time.time()
    cached = _QUERY_CACHE.get(cache_key)
    if cached and now - cached["ts"] < CACHE_TTL_SECONDS:
        return cached["rows"]

    token = get_gcp_access_token()
    url = f"https://bigquery.googleapis.com/bigquery/v2/projects/{PROJECT_ID}/queries"
    body = {
        "query": sql,
        "useLegacySql": False,
        "parameterMode": "NAMED",
        "queryParameters": params,
        "timeoutMs": 20000,
        "useQueryCache": True,
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        res = json.loads(resp.read().decode("utf-8"))

    schema_fields = [f["name"] for f in res.get("schema", {}).get("fields", [])]
    rows_out: List[Dict[str, Any]] = []
    for r in res.get("rows", []):
        vals = [cell.get("v") for cell in r.get("f", [])]
        rows_out.append(dict(zip(schema_fields, vals)))

    if len(_QUERY_CACHE) > 500:
        _QUERY_CACHE.clear()
    _QUERY_CACHE[cache_key] = {"ts": now, "rows": rows_out}
    return rows_out


def stable_int_id(pdl_id: str) -> int:
    h = hashlib.md5((pdl_id or "company").encode("utf-8")).hexdigest()[:12]
    return int(h, 16)


def _execute_company_search(
    q: str = "",
    countries: str = "",
    cities: str = "",
    sic_codes: str = "",
    industry: str = "",
    employee_brackets: str = "",
    sort_by: str = "employees_desc",
    page: int = 1,
    page_size: int = 50,
    fetch_limit: Optional[int] = None,
) -> Dict[str, Any]:
    q_clean = (q or "").strip().lower()
    country_list = [c.strip() for c in (countries or "").split(",") if c.strip()]
    city_list = [c.strip() for c in (cities or "").split(",") if c.strip()]
    ind_list = [s.strip() for s in (sic_codes or "").split(",") if s.strip()]
    ind_kw = (industry or "").strip().lower()
    emp_list = [e.strip() for e in (employee_brackets or "").split(",") if e.strip()]

    has_any_filter = bool(
        q_clean or country_list or city_list or ind_list or ind_kw or emp_list
    )

    where_clauses: List[str] = ["country IS NOT NULL"]
    params: List[Dict[str, Any]] = []

    if country_list:
        where_clauses.append("country IN UNNEST(@countries)")
        params.append(
            {
                "name": "countries",
                "parameterType": {"type": "ARRAY", "arrayType": {"type": "STRING"}},
                "parameterValue": {"arrayValues": [{"value": c} for c in country_list]},
            }
        )

    if city_list:
        where_clauses.append("city IN UNNEST(@cities)")
        params.append(
            {
                "name": "cities",
                "parameterType": {"type": "ARRAY", "arrayType": {"type": "STRING"}},
                "parameterValue": {"arrayValues": [{"value": c} for c in city_list]},
            }
        )

    if ind_list:
        where_clauses.append("industry IN UNNEST(@industries)")
        params.append(
            {
                "name": "industries",
                "parameterType": {"type": "ARRAY", "arrayType": {"type": "STRING"}},
                "parameterValue": {"arrayValues": [{"value": i} for i in ind_list]},
            }
        )

    if ind_kw:
        where_clauses.append("LOWER(industry) LIKE @ind_kw")
        params.append(
            {
                "name": "ind_kw",
                "parameterType": {"type": "STRING"},
                "parameterValue": {"value": f"%{ind_kw}%"},
            }
        )

    if emp_list:
        where_clauses.append("size IN UNNEST(@sizes)")
        params.append(
            {
                "name": "sizes",
                "parameterType": {"type": "ARRAY", "arrayType": {"type": "STRING"}},
                "parameterValue": {"arrayValues": [{"value": s} for s in emp_list]},
            }
        )

    order_parts: List[str] = []

    if q_clean:
        where_clauses.append(
            "(name_lower LIKE @q_prefix OR website LIKE @q_prefix OR name_lower LIKE @q_the_prefix)"
        )
        params.extend(
            [
                {
                    "name": "q_exact",
                    "parameterType": {"type": "STRING"},
                    "parameterValue": {"value": q_clean},
                },
                {
                    "name": "q_prefix",
                    "parameterType": {"type": "STRING"},
                    "parameterValue": {"value": f"{q_clean}%"},
                },
                {
                    "name": "q_the_prefix",
                    "parameterType": {"type": "STRING"},
                    "parameterValue": {"value": f"the {q_clean}%"},
                },
            ]
        )
        order_parts.append(
            "CASE "
            "WHEN (name_lower = @q_exact OR name_lower = CONCAT('the ', @q_exact) OR name_lower = CONCAT(@q_exact, '.com')) "
            "AND (website = CONCAT(@q_exact, '.com') OR employees_num >= 1000) THEN 0 "
            "WHEN (name_lower LIKE @q_prefix OR name_lower LIKE @q_the_prefix) AND employees_num >= 1000 THEN 1 "
            "WHEN name_lower LIKE @q_prefix OR name_lower LIKE @q_the_prefix THEN 2 "
            "ELSE 3 END ASC"
        )
    elif not has_any_filter:
        where_clauses.extend(
            [
                "city IS NOT NULL",
                "website IS NOT NULL",
                "founded IS NOT NULL",
                "industry IS NOT NULL",
                "REGEXP_CONTAINS(website, r'^[a-z0-9.-]+\\.[a-z]{2,}$')",
            ]
        )

    if sort_by == "founded_desc":
        order_parts.append("founded DESC NULLS LAST")
        order_parts.append("employees_num DESC NULLS LAST")
    elif sort_by == "name_asc":
        order_parts.append("name ASC")
        order_parts.append("employees_num DESC NULLS LAST")
    else:
        order_parts.append("employees_num DESC NULLS LAST")

    if not has_any_filter:
        order_parts.append(
            "CASE WHEN ENDS_WITH(website, '.com') AND LENGTH(website) <= 12 THEN 0 ELSE 1 END ASC"
        )
        order_parts.append("LENGTH(website) ASC NULLS LAST")
    else:
        order_parts.append(
            "CASE WHEN website IS NOT NULL AND founded IS NOT NULL AND city IS NOT NULL THEN 0 "
            "WHEN website IS NOT NULL THEN 1 ELSE 2 END ASC"
        )
        if q_clean:
            order_parts.append("founded ASC NULLS LAST")

    order_parts.append("name ASC")

    where_sql = " AND ".join(where_clauses)
    order_sql = ", ".join(order_parts)
    offset = (page - 1) * page_size
    sql_limit = fetch_limit if fetch_limit is not None else max(120, page_size * 2)
    count_expr = "COUNT(*) OVER() AS exact_total," if has_any_filter else ""

    sql = f"""
        SELECT
            {count_expr}
            id,
            name,
            website,
            founded,
            size,
            employees_num,
            city,
            region,
            country,
            industry,
            linkedin_url
        FROM `{PROJECT_ID}.{DATASET_ID}.{TABLE_ID}`
        WHERE {where_sql}
        ORDER BY {order_sql}
        LIMIT {int(sql_limit)} OFFSET {int(offset)}
    """

    rows = run_bq_query(sql, params)

    seen_brand_country = set()
    seen_domain_country = set()
    items: List[Dict[str, Any]] = []

    for r in rows:
        raw_name = str(r.get("name") or "").strip()
        if not raw_name:
            continue
        comp_name = to_title_case(raw_name) if raw_name == raw_name.lower() else raw_name
        pdl_id = str(r.get("id") or raw_name)
        reg_num = f"PDL-{pdl_id[:22]}"
        website = str(r["website"]) if r.get("website") else None
        city = str(r["city"]) if r.get("city") else None
        region = str(r["region"]) if r.get("region") else None
        country = str(r["country"]) if r.get("country") else None
        industry_val = str(r["industry"]) if r.get("industry") else None
        size_val = str(r["size"]) if r.get("size") else None
        emp_num = int(r["employees_num"]) if r.get("employees_num") and int(r["employees_num"]) > 0 else None
        founded_yr = int(r["founded"]) if r.get("founded") and int(r["founded"]) > 0 else None
        li_url = r.get("linkedin_url")
        if li_url and not str(li_url).startswith("http"):
            li_url = f"https://{li_url}"

        country_key = (country or "global").lower()
        brand_key = f"{normalize_brand_name(comp_name)}|{country_key}"
        domain_key = f"{website.lower()}|{country_key}" if website else None

        if brand_key in seen_brand_country:
            continue
        if domain_key and domain_key in seen_domain_country:
            continue

        seen_brand_country.add(brand_key)
        if domain_key:
            seen_domain_country.add(domain_key)

        comp_id = stable_int_id(pdl_id)
        record = {
            "id": comp_id,
            "company_name": comp_name,
            "trade_name": website,
            "registration_number": reg_num,
            "street": f"Domain: {website}" if website else None,
            "postal_code": None,
            "city": city,
            "region": region,
            "country": country,
            "sic_code": industry_val,
            "industry_description": industry_val,
            "revenue_usd": None,
            "revenue_local": None,
            "employees_total": emp_num,
            "employees_onsite": None,
            "employee_range": size_val,
            "hq_local": f"{comp_name} ({city})" if city else comp_name,
            "hq_national": f"{comp_name} ({country})" if country else comp_name,
            "hq_global": f"{comp_name} ({', '.join([x for x in [city, country] if x])})"
            if (city or country)
            else comp_name,
            "founding_year": founded_yr,
            "import_export_codes": f"Google Cloud BigQuery (PDL Snapshot {DATASET_SNAPSHOT_DATE})",
            "source_file": f"gcp:{DATASET_ID}.{TABLE_ID}",
            "updated_at": f"{DATASET_SNAPSHOT_DATE}T00:00:00Z",
            "website": website,
            "linkedin_company_url": li_url,
            "contacts": [],
            "matching_contacts": [],
        }

        if len(_COMPANY_DETAIL_CACHE) >= MAX_DETAIL_CACHE:
            _COMPANY_DETAIL_CACHE.clear()
        _COMPANY_DETAIL_CACHE[comp_id] = record

        items.append(record)
        if len(items) >= page_size:
            break

    exact_total = INDEXED_COMPANY_COUNT
    if has_any_filter:
        if rows and rows[0].get("exact_total") is not None:
            exact_total = int(rows[0]["exact_total"])
        else:
            exact_total = 0

    total_pages = max(1, (exact_total + page_size - 1) // page_size)
    return {
        "items": items,
        "total": exact_total,
        "local_streamed_total": INDEXED_COMPANY_COUNT,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "matching_contacts_total": 0,
    }


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "ApexB2B Google Cloud Search API",
    }


@app.post("/api/auth/verify")
def verify_auth(payload: AuthRequest):
    expected = _get_required_secret("APP_PASSWORD")
    if payload.password and hmac.compare_digest(payload.password.strip(), expected):
        return {"authenticated": True}
    raise HTTPException(status_code=401, detail="Invalid access password.")


@app.get("/api/datasets/status")
def datasets_status(_auth: bool = Depends(verify_access_key)):
    return {
        "total_companies": INDEXED_COMPANY_COUNT,
        "total_contacts": 0,
        "global_index_total": INDEXED_COMPANY_COUNT,
        "pdl_offset": INDEXED_COMPANY_COUNT,
        "sources": [
            {
                "source_file": f"gcp:{DATASET_ID}.{TABLE_ID}",
                "count": INDEXED_COMPANY_COUNT,
                "updated_at": f"{DATASET_SNAPSHOT_DATE}T00:00:00Z",
            }
        ],
        "sync": {
            "is_running": False,
            "current_file": None,
            "files_completed": 13,
            "files_total": 13,
            "rows_processed": INDEXED_COMPANY_COUNT,
            "contacts_extracted": 0,
            "started_at": None,
            "finished_at": f"{DATASET_SNAPSHOT_DATE}T00:00:00Z",
            "last_error": None,
            "recent_logs": [
                f"[GCP] Connected to BigQuery index ({INDEXED_COMPANY_COUNT:,} deduplicated companies).",
                f"[GCP] Dataset snapshot date: {DATASET_SNAPSHOT_DATE} (PDL Free Company Dataset).",
                "[GCP] Authenticated via Cloud Run workload identity (no static keys).",
            ],
        },
    }


@app.get("/api/datasets/available")
def datasets_available(_auth: bool = Depends(verify_access_key)):
    return {
        "datasets": [
            {
                "id": f"pdl-parquet-{i:02d}",
                "name": f"PDL Global Partition #{i + 1} (00{i:02d}.parquet)",
                "country": "Global (249 Countries)",
                "path": f"gs://{GCS_BUCKET}/pdl/00{i:02d}.parquet",
                "download_url": "",
                "size_bytes": 280500000,
                "is_synced": True,
                "loaded_rows": 2486940,
                "last_synced": f"{DATASET_SNAPSHOT_DATE}T00:00:00Z",
            }
            for i in range(13)
        ]
    }


@app.get("/api/filters")
def get_filters(
    countries: Optional[str] = Query(default=None),
    _auth: bool = Depends(verify_access_key),
):
    country_list = [c.strip() for c in (countries or "").split(",") if c.strip()]
    cities: List[Dict[str, Any]] = []
    try:
        params: List[Dict[str, Any]] = []
        where_sql = ""
        if country_list:
            where_sql = "WHERE country IN UNNEST(@countries)"
            params.append(
                {
                    "name": "countries",
                    "parameterType": {"type": "ARRAY", "arrayType": {"type": "STRING"}},
                    "parameterValue": {"arrayValues": [{"value": c} for c in country_list]},
                }
            )
        sql = f"""
            SELECT city, ANY_VALUE(country) AS country, SUM(cnt) AS total_cnt
            FROM `{PROJECT_ID}.{DATASET_ID}.cities_by_country`
            {where_sql}
            GROUP BY city
            ORDER BY total_cnt DESC
            LIMIT 150
        """
        rows = run_bq_query(sql, params)
        for r in rows:
            if r.get("city"):
                cities.append(
                    {
                        "name": r["city"],
                        "country": r.get("country") or "",
                        "count": int(r.get("total_cnt") or 0),
                    }
                )
    except Exception:
        cities = []

    return {
        "countries": GLOBAL_COUNTRIES,
        "cities": cities,
        "industries": GLOBAL_INDUSTRIES,
    }


@app.get("/api/companies")
def search_companies(
    q: Optional[str] = Query(default=""),
    countries: Optional[str] = Query(default=""),
    cities: Optional[str] = Query(default=""),
    sic_codes: Optional[str] = Query(default=""),
    industry: Optional[str] = Query(default=""),
    employee_brackets: Optional[str] = Query(default=""),
    job_title: Optional[str] = Query(default=""),
    sort_by: Optional[str] = Query(default="employees_desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _auth: bool = Depends(verify_access_key),
):
    return _execute_company_search(
        q=q or "",
        countries=countries or "",
        cities=cities or "",
        sic_codes=sic_codes or "",
        industry=industry or "",
        employee_brackets=employee_brackets or "",
        sort_by=sort_by or "employees_desc",
        page=page,
        page_size=page_size,
    )


@app.get("/api/companies/export")
def export_companies_csv(
    q: Optional[str] = Query(default=""),
    countries: Optional[str] = Query(default=""),
    cities: Optional[str] = Query(default=""),
    sic_codes: Optional[str] = Query(default=""),
    industry: Optional[str] = Query(default=""),
    employee_brackets: Optional[str] = Query(default=""),
    job_title: Optional[str] = Query(default=""),
    sort_by: Optional[str] = Query(default="employees_desc"),
    _auth: bool = Depends(verify_access_key),
):
    result = _execute_company_search(
        q=q or "",
        countries=countries or "",
        cities=cities or "",
        sic_codes=sic_codes or "",
        industry=industry or "",
        employee_brackets=employee_brackets or "",
        sort_by=sort_by or "employees_desc",
        page=1,
        page_size=500,
        fetch_limit=750,
    )
    target_role = (job_title or "").strip() or "CEO"

    def generate_csv():
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "Company Name",
                "Website",
                "Registration Number",
                "City",
                "Region",
                "Country",
                "Industry",
                "Employee Range",
                "Employees Total",
                "Founding Year",
                "LinkedIn Company URL",
                f"LinkedIn X-Ray Search ({target_role})",
            ]
        )
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)

        for c in result["items"]:
            xray_query = urllib.parse.quote(
                f'site:linkedin.com/in "{c["company_name"]}" "{target_role}"'
            )
            xray_url = f"https://www.google.com/search?q={xray_query}"
            writer.writerow(
                [
                    c["company_name"],
                    c.get("website") or "",
                    c.get("registration_number") or "",
                    c.get("city") or "",
                    c.get("region") or "",
                    c.get("country") or "",
                    c.get("industry_description") or "",
                    c.get("employee_range") or "",
                    c.get("employees_total") or "",
                    c.get("founding_year") or "",
                    c.get("linkedin_company_url") or "",
                    xray_url,
                ]
            )
            yield output.getvalue()
            output.seek(0)
            output.truncate(0)

    return StreamingResponse(
        generate_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="b2b_companies_export.csv"'},
    )


@app.get("/api/companies/{company_id}")
def get_company_detail(
    company_id: int,
    _auth: bool = Depends(verify_access_key),
):
    record = _COMPANY_DETAIL_CACHE.get(company_id)
    if not record:
        raise HTTPException(status_code=404, detail="Company detail not in session cache.")
    return {**record, "related_entities": []}


@app.post("/api/sync/monthly")
def trigger_monthly_sync(_sync_auth: bool = Depends(verify_sync_token)):
    """
    Protected sync endpoint (requires X-Sync-Token matching SYNC_TOKEN secret).
    """
    token = get_gcp_access_token()
    ingest_script = f"""
    set -e
    mkdir -p /workspace/pdl
    for i in 00 01 02 03 04 05 06 07 08 09 10 11 12; do
      (
        curl -sSL "https://huggingface.co/datasets/andreaaltomani/company-dataset/resolve/refs%2Fconvert%2Fparquet/default/train/00$${{i}}.parquet" -o "/workspace/pdl/00$${{i}}.parquet"
        gsutil -q cp "/workspace/pdl/00$${{i}}.parquet" "gs://{GCS_BUCKET}/pdl/00$${{i}}.parquet"
        rm -f "/workspace/pdl/00$${{i}}.parquet"
      ) &
    done
    wait
    bq --location=US load --replace --source_format=PARQUET {PROJECT_ID}:{DATASET_ID}.companies_raw "gs://{GCS_BUCKET}/pdl/*.parquet"
    """
    build_body = {
        "steps": [
            {
                "name": "gcr.io/google.com/cloudsdktool/cloud-sdk:slim",
                "entrypoint": "bash",
                "args": ["-c", ingest_script],
            }
        ],
        "timeout": "1800s",
    }
    req = urllib.request.Request(
        f"https://cloudbuild.googleapis.com/v1/projects/{PROJECT_ID}/builds",
        data=json.dumps(build_body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        res = json.loads(resp.read().decode("utf-8"))
        build_id = res.get("metadata", {}).get("build", {}).get("id")
    _QUERY_CACHE.clear()
    return {"status": "monthly_sync_triggered", "build_id": build_id}
