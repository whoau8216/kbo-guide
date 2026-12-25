"""
KBO 공식 기록 페이지(koreabaseball.com)에서 최신 팀 순위를 자동 수집하여
data/kbo_live.json을 안전하게 갱신하는 스크립트 (Python 표준 라이브러리 전용)

- GitHub Actions에서 매일 23:30 KST 자동 실행
- 비시즌(경기수 0)이거나 KBO 서버 일시 오류 시 기존 정상 데이터를 덮어쓰지 않고 보존
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import urllib.request
from html.parser import HTMLParser

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_JSON_PATH = os.path.join(BASE_DIR, "data", "kbo_live.json")
KBO_TEAM_RANK_URL = "https://www.koreabaseball.com/Record/TeamRank/TeamRank.aspx"

TEAM_NAME_MAP = {
    "KT": "KT",
    "kt": "KT",
    "삼성": "SAMSUNG",
    "KIA": "KIA",
    "LG": "LG",
    "두산": "DOOSAN",
    "SSG": "SSG",
    "롯데": "LOTTE",
    "NC": "NC",
    "한화": "HANWHA",
    "키움": "KIWOOM",
}


class TDataTableParser(HTMLParser):
    """KBO 공식 순위표(<table class='tData'>) 파서"""

    def __init__(self):
        super().__init__()
        self.in_target_table = False
        self.table_depth = 0
        self.in_tr = False
        self.in_cell = False
        self.current_row: list[str] = []
        self.current_cell: list[str] = []
        self.rows: list[list[str]] = []
        self.found_table = False

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "table":
            cls = attr_map.get("class", "")
            if not self.found_table and "tData" in cls.split():
                self.in_target_table = True
                self.found_table = True
                self.table_depth = 1
            elif self.in_target_table:
                self.table_depth += 1
        elif self.in_target_table:
            if tag == "tr":
                self.in_tr = True
                self.current_row = []
            elif self.in_tr and tag in ("td", "th"):
                self.in_cell = True
                self.current_cell = []

    def handle_endtag(self, tag):
        if tag == "table" and self.in_target_table:
            self.table_depth -= 1
            if self.table_depth <= 0:
                self.in_target_table = False
        elif self.in_target_table:
            if tag in ("td", "th") and self.in_cell:
                text = " ".join("".join(self.current_cell).split())
                self.current_row.append(text)
                self.in_cell = False
            elif tag == "tr" and self.in_tr:
                if self.current_row:
                    self.rows.append(self.current_row)
                self.in_tr = False

    def handle_data(self, data):
        if self.in_cell:
            self.current_cell.append(data)


def fetch_html(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/128.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return raw.decode("utf-8", errors="replace")


def parse_standings(html: str) -> tuple[str | None, list[dict]]:
    # 페이지 내 연도 추출 (예: 2026년 / 2027년)
    year_match = re.search(r"(202[5-9]|203[0-9])\s*년", html)
    detected_year = year_match.group(1) if year_match else None

    parser = TDataTableParser()
    parser.feed(html)

    standings: list[dict] = []
    for row in parser.rows:
        # 일반적인 컬럼: [순위, 팀명, 경기, 승, 패, 무, 승률, 게임차, 최근10경기, 연속, 홈, 방문]
        if len(row) < 8:
            continue
        if not row[0].isdigit():
            continue
        team_id = TEAM_NAME_MAP.get(row[1].strip())
        if not team_id:
            continue
        try:
            rank = int(row[0])
            games = int(row[2])
            wins = int(row[3])
            losses = int(row[4])
            ties = int(row[5])
            pct = float(row[6]) if row[6] not in ("-", "") else 0.0
            gb = 0.0 if row[7] in ("-", "", "0") else float(row[7])
            recent10 = row[8] if len(row) > 8 else ""
            streak = row[9] if len(row) > 9 else ""
        except ValueError:
            continue

        standings.append(
            {
                "rank": rank,
                "teamId": team_id,
                "games": games,
                "wins": wins,
                "losses": losses,
                "ties": ties,
                "pct": round(pct, 3),
                "gb": gb,
                "recent10": recent10,
                "streak": streak,
                "postseason": "-",
            }
        )

    return detected_year, standings


def main() -> int:
    with open(LIVE_JSON_PATH, "r", encoding="utf-8") as f:
        existing = json.load(f)

    kst = datetime.timezone(datetime.timedelta(hours=9))
    now_iso = datetime.datetime.now(kst).isoformat(timespec="seconds")

    try:
        html = fetch_html(KBO_TEAM_RANK_URL)
        detected_year, standings = parse_standings(html)
    except Exception as exc:
        print(f"[안내] KBO 공식 페이지 조회 실패 — 기존 데이터 보존: {exc}")
        return 0

    if len(standings) < 10:
        print(f"[안내] 파싱된 구단 수가 부족합니다({len(standings)}/10) — 기존 데이터 보존")
        return 0

    total_games = sum(item["games"] for item in standings)
    if total_games == 0:
        print("[안내] 아직 시즌 경기 전(총 경기수 0) — 기존 데이터 보존")
        return 0

    season_key = detected_year or str(datetime.datetime.now(kst).year)
    seasons = existing.setdefault("seasons", {})
    prev_season = seasons.get(season_key, {})
    prev_post = {
        row["teamId"]: row.get("postseason", "-")
        for row in prev_season.get("standings", [])
    }

    for row in standings:
        if row["teamId"] in prev_post and prev_post[row["teamId"]] != "-":
            row["postseason"] = prev_post[row["teamId"]]

    seasons[season_key] = {
        "title": prev_season.get("title") or f"{season_key} KBO 정규시즌 순위",
        "champion": prev_season.get("champion") or "진행 중",
        "regularWinner": prev_season.get("regularWinner") or "진행 중",
        "ksSummary": prev_season.get("ksSummary") or f"{season_key} 시즌 실시간 순위 집계 중",
        "standings": standings,
    }

    existing["activeSeason"] = season_key
    existing["updatedAt"] = now_iso
    existing["source"] = "KBO 공식 홈페이지 (koreabaseball.com) 자동 수집"

    with open(LIVE_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"[완료] {season_key} KBO 순위 10개 구단 업데이트 완료 ({now_iso})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
