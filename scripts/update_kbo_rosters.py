"""
KBO 공식 홈페이지(koreabaseball.com)에서 10개 구단 전체 등록 선수단과
최신 시즌 1군 타격/투구 공식 기록을 실시간 수집하여 data/players_full.json을 생성합니다.

- 순수 Python 표준 라이브러리만 사용 (GitHub Actions 무료 환경 100% 호환)
- 구단별 핵심 스타 선수들은 data/rosters.json의 정밀 스카우팅 장단점을 유지하고 공식 기록을 결합
- 나머지 전체 등록 선수들은 공식 기록(타율·OPS·홈런·ERA·WHIP·삼진·볼넷) 및 포지션·연령·체격 기반으로
  객관적인 강점/보완점을 자동 생성
"""
from __future__ import annotations

import datetime
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from html.parser import HTMLParser

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAR_ROSTER_PATH = os.path.join(BASE_DIR, "data", "rosters.json")
OUT_FULL_PATH = os.path.join(BASE_DIR, "data", "players_full.json")

SEARCH_URL = "https://www.koreabaseball.com/Player/Search.aspx"
HITTER1_URL = "https://www.koreabaseball.com/Record/Player/HitterBasic/Basic1.aspx"
HITTER2_URL = "https://www.koreabaseball.com/Record/Player/HitterBasic/Basic2.aspx"
PITCHER1_URL = "https://www.koreabaseball.com/Record/Player/PitcherBasic/Basic1.aspx"

# KBO 공식 팀 코드 -> 앱 내부 teamId 매핑
KBO_TEAMS = [
    ("KT", "KT", "KT"),
    ("SS", "SAMSUNG", "삼성"),
    ("HT", "KIA", "KIA"),
    ("LG", "LG", "LG"),
    ("OB", "DOOSAN", "두산"),
    ("SK", "SSG", "SSG"),
    ("LT", "LOTTE", "롯데"),
    ("NC", "NC", "NC"),
    ("HH", "HANWHA", "한화"),
    ("WO", "KIWOOM", "키움"),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8",
}


def new_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def http_get(opener, url: str, referer: str = SEARCH_URL) -> str:
    req = urllib.request.Request(url, headers={**HEADERS, "Referer": referer})
    with opener.open(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_post(opener, url: str, data: dict[str, str], referer: str) -> str:
    encoded = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={
            **HEADERS,
            "Referer": referer,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with opener.open(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def extract_select_defaults(html: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(r'<select[^>]+name="([^"]+)"[^>]*>(.*?)</select>', html, re.S | re.I):
        sn = m.group(1)
        sel_opt = re.search(r'<option[^>]+selected="selected"[^>]+value="([^"]*)"', m.group(2), re.I)
        out[sn] = sel_opt.group(1) if sel_opt else ""
    return out


def extract_hidden_fields(html: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for m in re.finditer(r'<input[^>]+type="hidden"[^>]*>', html, re.I):
        tag = m.group(0)
        nm = re.search(r'name="([^"]+)"', tag, re.I)
        vl = re.search(r'value="([^"]*)"', tag, re.I)
        if nm:
            fields[nm.group(1)] = vl.group(1) if vl else ""
    return fields


class KboTableParser(HTMLParser):
    """<table class='tData...'> 내부 행(텍스트 + playerId) 추출"""

    def __init__(self):
        super().__init__()
        self.in_table = False
        self.found = False
        self.depth = 0
        self.in_tr = False
        self.in_cell = False
        self.cur_row: list[str] = []
        self.cur_cell: list[str] = []
        self.cur_pid: str = ""
        self.cur_href: str = ""
        self.rows: list[dict] = []

    def handle_starttag(self, tag, attrs):
        amap = dict(attrs)
        if tag == "table":
            cls = amap.get("class", "")
            cls_list = cls.split()
            if not self.found and any(c.startswith("tData") or c == "tEx" for c in cls_list):
                self.in_table = True
                self.found = True
                self.depth = 1
            elif self.in_table:
                self.depth += 1
        elif self.in_table:
            if tag == "tr":
                self.in_tr = True
                self.cur_row = []
                self.cur_pid = ""
                self.cur_href = ""
            elif self.in_tr and tag in ("td", "th"):
                self.in_cell = True
                self.cur_cell = []
            elif self.in_cell and tag == "a":
                href = amap.get("href", "")
                m = re.search(r"playerId=(\d+)", href, re.I)
                if m:
                    self.cur_pid = m.group(1)
                    self.cur_href = href

    def handle_endtag(self, tag):
        if tag == "table" and self.in_table:
            self.depth -= 1
            if self.depth <= 0:
                self.in_table = False
        elif self.in_table:
            if tag in ("td", "th") and self.in_cell:
                txt = " ".join("".join(self.cur_cell).split())
                self.cur_row.append(txt)
                self.in_cell = False
            elif tag == "tr" and self.in_tr:
                if self.cur_row:
                    self.rows.append(
                        {"cells": self.cur_row, "playerId": self.cur_pid, "href": self.cur_href}
                    )
                self.in_tr = False

    def handle_data(self, data):
        if self.in_cell:
            self.cur_cell.append(data)


def parse_table_rows(html: str) -> list[dict]:
    p = KboTableParser()
    p.feed(html)
    return p.rows


def parse_float(val: str) -> float:
    try:
        v = str(val or "").strip()
        if not v or v == "-":
            return 0.0
        return float(v)
    except ValueError:
        return 0.0


def parse_int(val: str) -> int:
    try:
        v = str(val or "").strip()
        if not v or v == "-":
            return 0
        return int(float(v))
    except ValueError:
        return 0


def parse_ip(ip_str: str) -> float:
    """'161 1/3' 또는 '161.1' 형태 이닝을 소수 이닝으로 변환"""
    s = str(ip_str or "").strip()
    if not s or s == "-":
        return 0.0
    m = re.match(r"^(\d+)\s+(\d)/3$", s)
    if m:
        return int(m.group(1)) + int(m.group(2)) / 3.0
    m2 = re.match(r"^(\d)/3$", s)
    if m2:
        return int(m2.group(1)) / 3.0
    return parse_float(s)


def fetch_team_registered_players(kbo_code: str, team_id: str) -> list[dict]:
    """Player/Search.aspx에서 특정 구단의 전체 페이지(1..N) 등록 선수 수집"""
    opener = new_opener()
    init_html = http_get(opener, SEARCH_URL, SEARCH_URL)
    hidden = extract_hidden_fields(init_html)
    prefix = "ctl00$ctl00$ctl00$cphContents$cphContents$cphContents$"

    post = dict(hidden)
    post[f"{prefix}ddlTeam"] = kbo_code
    post[f"{prefix}ddlPosition"] = ""
    post[f"{prefix}txtSearchPlayerName"] = ""
    post[f"{prefix}btnSearch"] = "검색"

    html = http_post(opener, SEARCH_URL, post, SEARCH_URL)

    players_by_key: dict[str, dict] = {}
    visited_pages: set[int] = set()

    def collect_from_html(page_html: str) -> int:
        added = 0
        for row in parse_table_rows(page_html):
            cells = row["cells"]
            if len(cells) < 6 or cells[0] == "등번호" or cells[1] == "선수명":
                continue
            jersey = cells[0].strip()
            name = cells[1].strip()
            pos = cells[3].strip()
            birth = cells[4].strip()
            phys = cells[5].strip()
            career = cells[6].strip() if len(cells) > 6 else ""
            pid = row["playerId"] or f"{team_id}_{name}_{birth}"
            if not name:
                continue
            if pid not in players_by_key:
                added += 1
            players_by_key[pid] = {
                "playerId": row["playerId"],
                "jersey": jersey,
                "name": name,
                "teamId": team_id,
                "position": pos,
                "birthDate": birth,
                "physique": phys,
                "career": career,
                "profileUrl": (
                    f"https://www.koreabaseball.com{row['href']}"
                    if row["href"] and row["href"].startswith("/")
                    else (
                        f"https://www.koreabaseball.com/Record/Player/PitcherDetail/Basic.aspx?playerId={row['playerId']}"
                        if row["playerId"] and "투수" in pos
                        else (
                            f"https://www.koreabaseball.com/Record/Player/HitterDetail/Basic.aspx?playerId={row['playerId']}"
                            if row["playerId"]
                            else ""
                        )
                    )
                ),
            }
        return added

    collect_from_html(html)
    visited_pages.add(1)

    # 페이지네이션 순회 (1~5, Next -> 6~10, ...)
    for _block in range(8):
        btn_matches = re.findall(
            r"__doPostBack\(&#39;([^&]*ucPager\$btnNo(\d+))&#39;,&#39;&#39;\)[^>]*>(\d+)<",
            html,
        )
        for target_name, _btn_idx, page_num_str in btn_matches:
            pnum = int(page_num_str)
            if pnum in visited_pages:
                continue
            visited_pages.add(pnum)
            p_hidden = extract_hidden_fields(html)
            p_post = dict(p_hidden)
            p_post["__EVENTTARGET"] = target_name
            p_post["__EVENTARGUMENT"] = ""
            p_post[f"{prefix}ddlTeam"] = kbo_code
            p_post[f"{prefix}ddlPosition"] = ""
            p_post[f"{prefix}txtSearchPlayerName"] = ""
            html = http_post(opener, SEARCH_URL, p_post, SEARCH_URL)
            collect_from_html(html)
            time.sleep(0.06)

        m_next = re.search(r"__doPostBack\(&#39;([^&]*ucPager\$btnNext)&#39;,&#39;&#39;\)", html)
        if not m_next:
            break
        n_hidden = extract_hidden_fields(html)
        n_post = dict(n_hidden)
        n_post["__EVENTTARGET"] = m_next.group(1)
        n_post["__EVENTARGUMENT"] = ""
        n_post[f"{prefix}ddlTeam"] = kbo_code
        n_post[f"{prefix}ddlPosition"] = ""
        n_post[f"{prefix}txtSearchPlayerName"] = ""
        next_html = http_post(opener, SEARCH_URL, n_post, SEARCH_URL)
        if collect_from_html(next_html) == 0:
            break
        html = next_html
        cur_p = re.search(r'class="on"[^>]*>(\d+)<', html)
        if cur_p:
            visited_pages.add(int(cur_p.group(1)))
        time.sleep(0.06)

    return list(players_by_key.values())


def fetch_record_table_by_team(url: str, kbo_code: str) -> tuple[str, list[dict]]:
    """HitterBasic / PitcherBasic 페이지에서 팀 선택 포스트백 후 모든 페이지 행 수집"""
    opener = new_opener()
    init_html = http_get(opener, url, url)
    sel_vals = extract_select_defaults(init_html)
    prefix = "ctl00$ctl00$ctl00$cphContents$cphContents$cphContents$"
    season_val = sel_vals.get(f"{prefix}ddlSeason$ddlSeason") or "2026"

    post = {**extract_hidden_fields(init_html), **sel_vals}
    post["__EVENTTARGET"] = f"{prefix}ddlTeam$ddlTeam"
    post["__EVENTARGUMENT"] = ""
    post[f"{prefix}ddlTeam$ddlTeam"] = kbo_code

    html = http_post(opener, url, post, url)
    all_rows: list[dict] = []
    seen_pids: set[str] = set()

    def collect(page_html: str):
        for r in parse_table_rows(page_html):
            cells = r["cells"]
            if len(cells) < 8 or not cells[0].isdigit():
                continue
            key = r["playerId"] or f"{cells[1]}_{cells[2]}"
            if key in seen_pids:
                continue
            seen_pids.add(key)
            all_rows.append(r)

    collect(html)
    visited = {1}
    for _block in range(4):
        btn_matches = re.findall(
            r"__doPostBack\(&#39;([^&]*ucPager\$btnNo(\d+))&#39;,&#39;&#39;\)[^>]*>(\d+)<",
            html,
        )
        for target_name, _idx, pnum_str in btn_matches:
            pnum = int(pnum_str)
            if pnum in visited:
                continue
            visited.add(pnum)
            p_post = {**extract_hidden_fields(html), **extract_select_defaults(html)}
            p_post["__EVENTTARGET"] = target_name
            p_post["__EVENTARGUMENT"] = ""
            p_post[f"{prefix}ddlTeam$ddlTeam"] = kbo_code
            html = http_post(opener, url, p_post, url)
            collect(html)
            time.sleep(0.05)

        m_next = re.search(r"__doPostBack\(&#39;([^&]*ucPager\$btnNext)&#39;,&#39;&#39;\)", html)
        if not m_next:
            break
        n_post = {**extract_hidden_fields(html), **extract_select_defaults(html)}
        n_post["__EVENTTARGET"] = m_next.group(1)
        n_post["__EVENTARGUMENT"] = ""
        n_post[f"{prefix}ddlTeam$ddlTeam"] = kbo_code
        html = http_post(opener, url, n_post, url)
        collect(html)
        time.sleep(0.05)

    return season_val, all_rows


def calc_age(birth_date: str, ref_year: int) -> int | None:
    m = re.match(r"^(\d{4})-", str(birth_date or ""))
    if not m:
        return None
    return ref_year - int(m.group(1))


def parse_height_cm(physique: str) -> int | None:
    m = re.search(r"(\d{3})\s*cm", str(physique or ""))
    return int(m.group(1)) if m else None


def build_auto_scouting(player: dict, h_stat: dict | None, p_stat: dict | None, season_year: int) -> dict:
    """공식 시즌 성적 + 포지션·연령·체격 기반 객관적 요약 및 장단점 생성"""
    pos = player["position"]
    age = calc_age(player["birthDate"], season_year)
    height = parse_height_cm(player["physique"])
    pros: list[str] = []
    cons: list[str] = []
    tags: list[str] = []

    if p_stat and p_stat.get("G", 0) > 0:
        era = p_stat["ERA"]
        g = p_stat["G"]
        w = p_stat["W"]
        l = p_stat["L"]
        sv = p_stat["SV"]
        hld = p_stat["HLD"]
        ip_val = parse_ip(p_stat["IP"])
        so = p_stat["SO"]
        bb = p_stat["BB"]
        hr = p_stat["HR"]
        whip = p_stat["WHIP"]
        k9 = (so * 9.0 / ip_val) if ip_val >= 5 else 0.0
        bb9 = (bb * 9.0 / ip_val) if ip_val >= 5 else 0.0
        hr9 = (hr * 9.0 / ip_val) if ip_val >= 5 else 0.0

        # 세부 역할 판별
        if sv >= 8:
            role_label = "마무리"
            tags.append(f"{sv}세이브")
        elif ip_val >= 80 or (g > 0 and ip_val / g >= 3.5):
            role_label = "선발투수"
            if w >= 10:
                tags.append(f"{w}승")
        else:
            role_label = "불펜"
            if hld >= 10:
                tags.append(f"{hld}홀드")

        if era <= 3.30 and ip_val >= 30:
            pros.append(f"ERA {era:.2f}의 뛰어난 실점 억제력으로 팀 마운드 안정에 핵심 기여")
            tags.append("짠물 투구")
        elif era <= 4.20 and ip_val >= 30:
            pros.append(f"ERA {era:.2f}로 1군 마운드에서 안정적인 투구 경쟁력 유지")
        if whip > 0 and whip <= 1.22 and ip_val >= 25:
            pros.append(f"WHIP {whip:.2f}로 이닝당 출루 허용이 적은 깔끔한 피칭")
        if k9 >= 8.5 and ip_val >= 20:
            pros.append(f"9이닝당 탈삼진 {k9:.1f}개({so}K)의 위력적인 구위와 헛스윙 유도력")
            tags.append("탈삼진 능력")
        if ip_val >= 120:
            pros.append(f"{p_stat['IP']}이닝을 책임진 탄탄한 내구성과 선발 로테이션 소화력")
            tags.append("이닝 이터")
        if sv >= 10:
            pros.append(f"시즌 {sv}세이브를 기록하며 경기 후반 승부처를 틀어막는 마무리 배짱")
        elif hld >= 10:
            pros.append(f"시즌 {hld}홀드로 리드 상황에서 신뢰받는 필승 계투 역할 수행")
        if not pros:
            if age is not None and age <= 24:
                pros.append(f"만 {age}세의 젊은 투수로 1군 무대 등판({g}경기)을 통해 빠르게 경험을 축적 중")
            else:
                pros.append(f"시즌 {g}경기({p_stat['IP']}이닝)에 등판하며 팀 마운드 뎁스를 지탱하는 자원")

        if era >= 5.00 and ip_val >= 10:
            cons.append(f"평균자책점({era:.2f})을 낮추기 위한 위기 관리 및 실투 억제 필요")
        if bb9 >= 4.2 and ip_val >= 15:
            cons.append(f"9이닝당 볼넷 {bb9:.1f}개({bb}BB)로 제구 안정화와 카운트 싸움 개선 과제")
        if hr9 >= 1.1 and ip_val >= 25:
            cons.append(f"피홈런 {hr}개(9이닝당 {hr9:.1f}개)로 장타 허용을 줄이는 코스 공략 필요")
        if whip >= 1.50 and ip_val >= 15:
            cons.append(f"WHIP {whip:.2f}로 주자 출루를 줄여 이닝당 투구 수를 관리할 필요")
        if ip_val < 25:
            cons.append(f"1군 소화 이닝({p_stat['IP']}이닝)이 아직 적어 꾸준한 출장 기회 확보와 보직 정착이 과제")
        if not cons:
            cons.append("긴 시즌 동안 구위 유지와 연투·이닝 누적에 따른 체력 관리가 핵심 변수")

        summary = (
            f"{season_year}시즌 {g}경기 {w}승 {l}패"
            + (f" {sv}세이브" if sv else "")
            + (f" {hld}홀드" if hld else "")
            + f" · ERA {era:.2f} · {p_stat['IP']}이닝 {so}삼진"
        )
        return {
            "role": role_label,
            "subRole": f"1군 {role_label} · #{player['jersey'] or '-'}",
            "tier": "regular" if ip_val >= 40 or g >= 30 else "active",
            "tags": tags[:3] or ["1군 투수"],
            "summary": summary,
            "pros": pros[:3],
            "cons": cons[:2],
            "statsText": f"ERA {era:.2f} | {g}G {w}승 {l}패" + (f" {sv}SV" if sv else "") + (f" {hld}HLD" if hld else "") + f" | {p_stat['IP']}IP {so}K WHIP {whip:.2f}",
        }

    if h_stat and h_stat.get("G", 0) > 0:
        avg = h_stat["AVG"]
        g = h_stat["G"]
        pa = h_stat["PA"]
        h = h_stat["H"]
        d2 = h_stat["2B"]
        hr = h_stat["HR"]
        rbi = h_stat["RBI"]
        ops = h_stat.get("OPS", 0.0)
        obp = h_stat.get("OBP", 0.0)
        bb = h_stat.get("BB", 0)
        so = h_stat.get("SO", 0)

        if avg >= 0.300 and pa >= 150:
            pros.append(f"타율 {avg:.3f}({h}안타)의 리그 상위권 정교한 콘택트 능력")
            tags.append("3할 타자")
        elif avg >= 0.270 and pa >= 100:
            pros.append(f"타율 {avg:.3f}로 꾸준히 안타를 생산하는 안정적인 타격 밸런스")
        if ops >= 0.850 and pa >= 120:
            pros.append(f"OPS {ops:.3f}의 리그 최상급 종합 공격 생산력")
            tags.append(f"OPS {ops:.3f}")
        if hr >= 15:
            pros.append(f"시즌 {hr}홈런·{rbi}타점을 터뜨린 위력적인 일발 장타력과 해결 능력")
            tags.append(f"{hr}홈런")
        elif hr >= 8 or d2 >= 20:
            pros.append(f"2루타 {d2}개·홈런 {hr}개로 장타와 갭 파워를 겸비한 타구 질")
        if obp - avg >= 0.075 and pa >= 100:
            pros.append(f"출루율 {obp:.3f}(볼넷 {bb}개)의 침착한 선구안과 출루 기여도")
            tags.append("선구안 우수")
        if g >= 115:
            pros.append(f"시즌 {g}경기 출전으로 증명된 주전 입지와 탄탄한 내구성")
        if not pros:
            pros.append(f"시즌 {g}경기에 출전하며 {pos} 포지션 로테이션 및 대타·대수비로 팀 뎁스에 기여")

        if pa >= 100 and ops > 0 and ops < 0.700:
            cons.append(f"OPS {ops:.3f}로 장타력과 출루 효율을 끌어올리는 타격 생산성 보완 필요")
        if pa >= 100 and avg < 0.245:
            cons.append(f"타율 {avg:.3f}로 컨택 정확도와 기복 줄이기가 핵심 과제")
        if pa >= 80 and so > 0 and (so / pa) >= 0.24:
            cons.append(f"삼진 {so}개(타석당 {round(so * 100 / pa)}%)로 유인구 대처 및 선구안 개선 필요")
        if pa < 100:
            cons.append(f"1군 {pa}타석으로 표본이 적어 주전 경쟁 돌파와 꾸준한 타석 확보가 과제")
        if not cons:
            cons.append("긴 정규시즌 동안 타격 페이스를 일정하게 유지하는 컨디션 관리가 관건")

        summary = (
            f"{season_year}시즌 {g}경기 타율 {avg:.3f} · {h}안타 {hr}홈런 {rbi}타점"
            + (f" · OPS {ops:.3f}" if ops > 0 else "")
        )
        return {
            "role": pos if pos in ("포수", "내야수", "외야수") else "내야수",
            "subRole": f"1군 {pos} · #{player['jersey'] or '-'}",
            "tier": "regular" if pa >= 200 or g >= 80 else "active",
            "tags": tags[:3] or [f"1군 {pos}"],
            "summary": summary,
            "pros": pros[:3],
            "cons": cons[:2],
            "statsText": f"타율 {avg:.3f} | {g}G {h}H {hr}HR {rbi}RBI" + (f" OPS {ops:.3f}" if ops > 0 else ""),
        }

    # 1군 기록이 없는 등록 선수 (신인 · 퓨처스/육성 대기 자원)
    if age is not None and age <= 22:
        pros.append(f"만 {age}세의 젊은 유망주로 향후 1군 전력으로 성장할 잠재력이 풍부함")
        tags.append("영건 유망주")
    elif age is not None and age >= 30:
        pros.append(f"풍부한 프로 경험을 바탕으로 1군 공백 시 즉시 전력 백업이 가능한 베테랑 자원")
        tags.append("베테랑 뎁스")
    else:
        pros.append(f"팀의 {pos} 선수층을 두텁게 만드는 퓨처스(2군) 핵심 육성·백업 자원")
        tags.append("퓨처스 대기")

    if height and height >= 186:
        pros.append(f"{player['physique']}의 우수한 신체 조건을 바탕으로 높은 발전 가능성 보유")
    elif pos == "투수":
        pros.append("구속 향상과 변화구 완성도를 다듬으며 1군 불펜·선발 콜업을 노리는 투수 자원")
    elif pos == "포수":
        pros.append("포수 수비·블로킹과 투수 리드 경험을 쌓으며 팀 안방 뎁스를 지탱")
    else:
        pros.append(f"퓨처스리그 실전을 통해 {pos} 공수 기본기와 타격 밸런스를 끌어올리는 단계")

    cons.append(f"{season_year}시즌 1군 공식 출전 기록이 없어 1군 콜업과 실전 적응이 최우선 과제")
    cons.append("주전 및 기존 1군 백업 선수들과의 치열한 엔트리 경쟁을 뚫을 확실한 강점 어필 필요")

    return {
        "role": "불펜" if pos == "투수" else (pos if pos in ("포수", "내야수", "외야수") else "내야수"),
        "subRole": f"등록 {pos} (퓨처스·육성) · #{player['jersey'] or '-'}",
        "tier": "futures",
        "tags": tags[:3],
        "summary": f"{player['birthDate'] or '-'}생 · {player['physique'] or '-'} · {player['career'].split('-')[-1] if player['career'] else 'KBO 등록 선수'}",
        "pros": pros[:2],
        "cons": cons[:2],
        "statsText": f"{season_year} 1군 미출전 (퓨처스·육성 등록)",
    }


def main() -> int:
    with open(STAR_ROSTER_PATH, "r", encoding="utf-8") as f:
        star_data = json.load(f)

    # 구단별 핵심 스타 정밀 스카우팅 매핑 (이름 끝부분/정확 매칭 지원: 예 '르윈 디아즈' <-> '디아즈')
    star_by_team: dict[str, list[dict]] = {}
    for tid, tinfo in (star_data.get("teams") or {}).items():
        star_by_team[tid] = tinfo.get("players", [])

    def find_star_profile(team_id: str, kbo_name: str) -> dict | None:
        clean = kbo_name.strip()
        for sp in star_by_team.get(team_id, []):
            sname = sp["name"].strip()
            if sname == clean or sname.endswith(" " + clean) or clean in sname.split():
                return sp
        return None

    kst = datetime.timezone(datetime.timedelta(hours=9))
    now_iso = datetime.datetime.now(kst).isoformat(timespec="seconds")

    result_teams: dict[str, dict] = {}
    total_count = 0
    detected_season = "2026"

    for kbo_code, team_id, kor_short in KBO_TEAMS:
        print(f"[{kor_short}] 등록 선수단 & 1군 공식 성적 수집 중...", flush=True)
        reg_players = fetch_team_registered_players(kbo_code, team_id)

        # 1군 타자 Basic1 / Basic2 + 투수 Basic1 수집
        s_h1, h1_rows = fetch_record_table_by_team(HITTER1_URL, kbo_code)
        _s_h2, h2_rows = fetch_record_table_by_team(HITTER2_URL, kbo_code)
        _s_p1, p1_rows = fetch_record_table_by_team(PITCHER1_URL, kbo_code)
        detected_season = s_h1 or detected_season
        season_int = int(detected_season)

        hitter_stats: dict[str, dict] = {}
        for r in h1_rows:
            c = r["cells"]
            # [순위, 선수명, 팀명, AVG, G, PA, AB, R, H, 2B, 3B, HR, TB, RBI, SAC, SF]
            if len(c) < 14:
                continue
            key = r["playerId"] or c[1]
            hitter_stats[key] = {
                "name": c[1],
                "AVG": parse_float(c[3]),
                "G": parse_int(c[4]),
                "PA": parse_int(c[5]),
                "AB": parse_int(c[6]),
                "R": parse_int(c[7]),
                "H": parse_int(c[8]),
                "2B": parse_int(c[9]),
                "3B": parse_int(c[10]),
                "HR": parse_int(c[11]),
                "RBI": parse_int(c[13]),
            }
        for r in h2_rows:
            c = r["cells"]
            # [순위, 선수명, 팀명, AVG, BB, IBB, HBP, SO, GDP, SLG, OBP, OPS, MH, RISP, PH-BA]
            if len(c) < 12:
                continue
            key = r["playerId"] or c[1]
            if key in hitter_stats:
                hitter_stats[key]["BB"] = parse_int(c[4])
                hitter_stats[key]["SO"] = parse_int(c[7])
                hitter_stats[key]["SLG"] = parse_float(c[9])
                hitter_stats[key]["OBP"] = parse_float(c[10])
                hitter_stats[key]["OPS"] = parse_float(c[11])

        pitcher_stats: dict[str, dict] = {}
        for r in p1_rows:
            c = r["cells"]
            # [순위, 선수명, 팀명, ERA, G, W, L, SV, HLD, WPCT, IP, H, HR, BB, HBP, SO, R, ER, WHIP]
            if len(c) < 19:
                continue
            key = r["playerId"] or c[1]
            pitcher_stats[key] = {
                "name": c[1],
                "ERA": parse_float(c[3]),
                "G": parse_int(c[4]),
                "W": parse_int(c[5]),
                "L": parse_int(c[6]),
                "SV": parse_int(c[7]),
                "HLD": parse_int(c[8]),
                "IP": c[10],
                "H": parse_int(c[11]),
                "HR": parse_int(c[12]),
                "BB": parse_int(c[13]),
                "SO": parse_int(c[15]),
                "WHIP": parse_float(c[18]),
            }

        merged_players: list[dict] = []
        matched_star_names: set[str] = set()

        for rp in reg_players:
            pid = rp["playerId"]
            h_stat = hitter_stats.get(pid) or hitter_stats.get(rp["name"])
            p_stat = pitcher_stats.get(pid) or pitcher_stats.get(rp["name"])
            auto = build_auto_scouting(rp, h_stat, p_stat, season_int)
            star = find_star_profile(team_id, rp["name"])

            if star:
                matched_star_names.add(star["name"])
                entry = {
                    "playerId": pid,
                    "jersey": rp["jersey"],
                    "name": star["name"],
                    "kboName": rp["name"],
                    "role": star["role"],
                    "positionGroup": rp["position"],
                    "subRole": star["subRole"],
                    "throwsBats": star.get("throwsBats") or rp["physique"],
                    "birthDate": rp["birthDate"],
                    "physique": rp["physique"],
                    "career": rp["career"],
                    "profileUrl": rp["profileUrl"],
                    "tier": "star",
                    "tags": star.get("tags", []),
                    "summary": star["summary"],
                    "statsText": auto["statsText"],
                    "pros": star["pros"],
                    "cons": star["cons"],
                }
            else:
                entry = {
                    "playerId": pid,
                    "jersey": rp["jersey"],
                    "name": rp["name"],
                    "kboName": rp["name"],
                    "role": auto["role"],
                    "positionGroup": rp["position"],
                    "subRole": auto["subRole"],
                    "throwsBats": rp["physique"],
                    "birthDate": rp["birthDate"],
                    "physique": rp["physique"],
                    "career": rp["career"],
                    "profileUrl": rp["profileUrl"],
                    "tier": auto["tier"],
                    "tags": auto["tags"],
                    "summary": auto["summary"],
                    "statsText": auto["statsText"],
                    "pros": auto["pros"],
                    "cons": auto["cons"],
                }
            merged_players.append(entry)

        # 혹시 비시즌 FA/외국인 계약 변동으로 Search.aspx에 잠시 안 잡힌 핵심 스타가 있다면 누락 방지
        for sp in star_by_team.get(team_id, []):
            if sp["name"] not in matched_star_names and "리빌딩 코어" not in sp["name"]:
                h_s = next((v for v in hitter_stats.values() if sp["name"].endswith(v["name"])), None)
                p_s = next((v for v in pitcher_stats.values() if sp["name"].endswith(v["name"])), None)
                dummy_rp = {"position": "투수" if sp["role"] in ("선발투수", "마무리", "불펜") else sp["role"], "jersey": "", "birthDate": "", "physique": "", "career": ""}
                auto = build_auto_scouting(dummy_rp, h_s, p_s, season_int)
                merged_players.append(
                    {
                        "playerId": "",
                        "jersey": "",
                        "name": sp["name"],
                        "kboName": sp["name"],
                        "role": sp["role"],
                        "positionGroup": dummy_rp["position"],
                        "subRole": sp["subRole"],
                        "throwsBats": sp.get("throwsBats", ""),
                        "birthDate": "",
                        "physique": "",
                        "career": "",
                        "profileUrl": "",
                        "tier": "star",
                        "tags": sp.get("tags", []),
                        "summary": sp["summary"],
                        "statsText": auto["statsText"],
                        "pros": sp["pros"],
                        "cons": sp["cons"],
                    }
                )

        # 정렬: 핵심 스타 -> 1군 주전 -> 1군 출전 -> 퓨처스 등록 순, 같은 등급 내 가나다순
        tier_rank = {"star": 0, "regular": 1, "active": 2, "futures": 3}
        merged_players.sort(key=lambda x: (tier_rank.get(x["tier"], 9), x["name"]))

        tmeta = (star_data.get("teams") or {}).get(team_id, {})
        result_teams[team_id] = {
            "manager": tmeta.get("manager", ""),
            "managerStyle": tmeta.get("managerStyle", ""),
            "totalPlayers": len(merged_players),
            "players": merged_players,
        }
        total_count += len(merged_players)
        print(
            f"  -> {kor_short}: 총 {len(merged_players)}명 완료 "
            f"(1군 타자성적 {len(hitter_stats)}명, 투수성적 {len(pitcher_stats)}명 매칭)",
            flush=True,
        )

    if total_count < 300:
        print(f"[경고] 수집된 전체 선수 수가 너무 적습니다({total_count}명) — 저장 중단")
        return 1

    output = {
        "updatedAt": now_iso,
        "season": detected_season,
        "source": "KBO 공식 홈페이지 (koreabaseball.com) 전체 등록 선수단 + 공식 성적 자동 수집",
        "totalPlayers": total_count,
        "teams": result_teams,
    }
    with open(OUT_FULL_PATH, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, separators=(",", ":"))

    size_kb = os.path.getsize(OUT_FULL_PATH) / 1024
    print(f"[완료] 전체 {total_count}명 선수 데이터 저장 완료 ({size_kb:.1f} KB): {OUT_FULL_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
