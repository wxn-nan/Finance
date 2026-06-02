import argparse
import csv
import random
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd
import requests
from dateutil.relativedelta import relativedelta
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


BASE_URL = "https://www.cninfo.com.cn"
QUERY_URL = f"{BASE_URL}/new/hisAnnouncement/query"
PDF_BASE_URL = "https://static.cninfo.com.cn/"
DEFAULT_PAGE_SIZE = 30

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:138.0) Gecko/20100101 Firefox/138.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.4 Safari/605.1.15",
]

OUTPUT_COLUMNS = [
    "stock_code",
    "stock_name",
    "announcement_title",
    "announcement_time",
    "announcement_type",
    "announcement_id",
    "adjunct_url",
    "pdf_url",
]

OUTPUT_HEADERS = {
    "stock_code": "\u80a1\u7968\u4ee3\u7801",
    "stock_name": "\u80a1\u7968\u7b80\u79f0",
    "announcement_title": "\u516c\u544a\u6807\u9898",
    "announcement_time": "\u516c\u544a\u65f6\u95f4",
    "announcement_type": "\u516c\u544a\u7c7b\u578b",
    "announcement_id": "announcementId",
    "adjunct_url": "adjunctUrl",
    "pdf_url": "PDF\u5b8c\u6574\u94fe\u63a5",
}


@dataclass(frozen=True)
class MarketConfig:
    column: str
    plate: str
    stock_list_url: str


def infer_market(stock_code: str) -> MarketConfig:
    if stock_code.startswith(("600", "601", "603", "605", "688", "689", "900")):
        return MarketConfig(
            column="sse",
            plate="sh",
            stock_list_url=f"{BASE_URL}/new/data/sse_stock.json",
        )
    return MarketConfig(
        column="szse",
        plate="sz",
        stock_list_url=f"{BASE_URL}/new/data/szse_stock.json",
    )


def build_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    retry = Retry(
        total=5,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=frozenset(["GET", "POST"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def build_headers(user_agent: Optional[str] = None) -> Dict[str, str]:
    return {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Origin": BASE_URL,
        "Referer": f"{BASE_URL}/new/commonUrl?url=disclosure/list/notice",
        "User-Agent": user_agent or random.choice(USER_AGENTS),
        "X-Requested-With": "XMLHttpRequest",
    }


def random_sleep(min_seconds: float = 0.6, max_seconds: float = 1.8) -> None:
    time.sleep(random.uniform(min_seconds, max_seconds))


def fetch_org_id(
    session: requests.Session,
    market: MarketConfig,
    stock_code: str,
    timeout: int,
) -> Optional[str]:
    random_sleep()
    response = session.get(
        market.stock_list_url,
        headers=build_headers(),
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    for item in payload.get("stockList", []):
        if item.get("code") == stock_code:
            return item.get("orgId")
    return None


def build_stock_param(stock_code: str, org_id: Optional[str]) -> str:
    return f"{stock_code},{org_id}" if org_id else stock_code


def month_windows(end_date: date) -> Iterable[Tuple[date, date]]:
    yield end_date - relativedelta(months=3), end_date
    yield end_date - relativedelta(months=6), end_date


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def format_cninfo_time(timestamp_ms: Optional[int]) -> str:
    if not timestamp_ms:
        return ""
    return datetime.fromtimestamp(timestamp_ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


def normalize_record(item: Dict) -> Dict[str, str]:
    adjunct_url = (item.get("adjunctUrl") or "").lstrip("/")
    pdf_url = f"{PDF_BASE_URL}{adjunct_url}" if adjunct_url else ""
    return {
        "stock_code": item.get("secCode", ""),
        "stock_name": item.get("secName", ""),
        "announcement_title": item.get("announcementTitle", ""),
        "announcement_time": format_cninfo_time(item.get("announcementTime")),
        "announcement_type": item.get("announcementType") or item.get("announcementTypeName", ""),
        "announcement_id": str(item.get("announcementId", "")),
        "adjunct_url": adjunct_url,
        "pdf_url": pdf_url,
    }


def query_page(
    session: requests.Session,
    stock_code: str,
    market: MarketConfig,
    se_date: str,
    page_num: int,
    timeout: int,
    org_id: Optional[str],
) -> Dict:
    payload = {
        "pageNum": page_num,
        "pageSize": DEFAULT_PAGE_SIZE,
        "column": market.column,
        "tabName": "fulltext",
        "plate": market.plate,
        "stock": build_stock_param(stock_code, org_id),
        "searchkey": "",
        "secid": "",
        "category": "",
        "trade": "",
        "seDate": se_date,
        "sortName": "",
        "sortType": "",
        "isHLtitle": "true",
    }
    random_sleep()
    response = session.post(
        QUERY_URL,
        headers=build_headers(),
        data=payload,
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json()


def fetch_all_announcements(
    session: requests.Session,
    stock_code: str,
    end_date: date,
    timeout: int,
) -> Tuple[List[Dict[str, str]], str]:
    market = infer_market(stock_code)
    org_id = None
    try:
        org_id = fetch_org_id(session, market, stock_code, timeout)
    except requests.RequestException:
        org_id = None

    last_range = ""
    for index, (start_date, final_date) in enumerate(month_windows(end_date), start=1):
        se_date = f"{start_date:%Y-%m-%d}~{final_date:%Y-%m-%d}"
        last_range = se_date
        print(f"Fetching range: {se_date}")

        all_rows: List[Dict[str, str]] = []
        page_num = 1
        total_pages = None

        while True:
            data = query_page(
                session=session,
                stock_code=stock_code,
                market=market,
                se_date=se_date,
                page_num=page_num,
                timeout=timeout,
                org_id=org_id,
            )

            announcements = data.get("announcements") or []
            total_records = int(data.get("totalRecordNum") or 0)
            total_pages = total_pages or max(
                1, (total_records + DEFAULT_PAGE_SIZE - 1) // DEFAULT_PAGE_SIZE
            )

            print(
                f"Page {page_num}/{total_pages}, page_items={len(announcements)}, "
                f"range_total={total_records}"
            )

            all_rows.extend(normalize_record(item) for item in announcements)

            if not announcements or page_num >= total_pages:
                break
            page_num += 1

        if all_rows:
            return all_rows, se_date

        if index == 1:
            print("No data found in the last 3 months. Expanding to 6 months.")

    return [], last_range


def export_csv(rows: List[Dict[str, str]], output_prefix: Path) -> Path:
    csv_path = output_prefix.with_suffix(".csv")
    with csv_path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(OUTPUT_HEADERS.values()))
        writer.writeheader()
        for row in rows:
            writer.writerow({OUTPUT_HEADERS[key]: row.get(key, "") for key in OUTPUT_COLUMNS})
    return csv_path


def export_excel(rows: List[Dict[str, str]], output_prefix: Path) -> Path:
    xlsx_path = output_prefix.with_suffix(".xlsx")
    df = pd.DataFrame(rows, columns=OUTPUT_COLUMNS)
    df = df.rename(columns=OUTPUT_HEADERS)
    df.to_excel(xlsx_path, index=False)
    return xlsx_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Fetch CNInfo announcements and export them to CSV and Excel."
    )
    parser.add_argument("stock_code", help="Stock code, for example 300750")
    parser.add_argument(
        "--end-date",
        default=date.today().strftime("%Y-%m-%d"),
        help="End date in YYYY-MM-DD format. Default: today.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="Request timeout in seconds. Default: 20.",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Output directory. Default: output.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    stock_code = args.stock_code.strip()
    end_date = parse_date(args.end_date)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    session = build_session()
    try:
        rows, used_range = fetch_all_announcements(
            session=session,
            stock_code=stock_code,
            end_date=end_date,
            timeout=args.timeout,
        )
    except requests.RequestException as exc:
        raise SystemExit(f"Request failed: {exc}") from exc

    if not rows:
        print(f"No announcements found. Tried range: {used_range}")
        return

    output_prefix = output_dir / f"cninfo_{stock_code}_{used_range.replace('~', '_to_')}"
    csv_path = export_csv(rows, output_prefix)
    excel_path = export_excel(rows, output_prefix)

    print(f"Done. Total rows: {len(rows)}")
    print(f"CSV: {csv_path.resolve()}")
    print(f"Excel: {excel_path.resolve()}")


if __name__ == "__main__":
    main()
