(async function () {
  let staticData = null;
  let rostersData = null;
  let liveData = null;

  let activeTab = "map";
  let selectedRegion = "ALL";
  let selectedTeamId = "SAMSUNG";
  let rosterTeamFilter = "ALL";
  let rosterRoleFilter = "ALL";
  let searchQuery = "";
  let selectedSeason = "2026";

  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getTeamById(id) {
    return (staticData?.teams || []).find((t) => t.id === id) || null;
  }

  function getLatestRankForTeam(teamId) {
    const season = liveData?.seasons?.[liveData.activeSeason || "2026"];
    if (!season) return null;
    return (season.standings || []).find((s) => s.teamId === teamId) || null;
  }

  // 테마 토글
  function initTheme() {
    const saved = localStorage.getItem("kbo_guide_theme");
    if (saved === "dark") document.body.classList.add("dark");
    updateThemeBtn();
    $("btnTheme").addEventListener("click", () => {
      document.body.classList.toggle("dark");
      localStorage.setItem("kbo_guide_theme", document.body.classList.contains("dark") ? "dark" : "light");
      updateThemeBtn();
    });
  }

  function updateThemeBtn() {
    $("btnTheme").textContent = document.body.classList.contains("dark") ? "☀️" : "🌙";
  }

  // 탭 전환
  function switchTab(tabId) {
    activeTab = tabId;
    document.querySelectorAll(".tab-panel").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `tab-${tabId}`);
    });
    document.querySelectorAll(".nav-btn, .bnav-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tabId);
    });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  document.querySelectorAll(".nav-btn, .bnav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // 1. 지도 & 구단 상세 렌더링
  function renderMapPins() {
    const layer = $("mapPinsLayer");
    const ns = "http://www.w3.org/2000/svg";
    layer.innerHTML = "";

    (staticData.teams || []).forEach((team) => {
      const inRegion = selectedRegion === "ALL" || team.region === selectedRegion;
      const g = document.createElementNS(ns, "g");
      g.setAttribute("class", `map-pin${team.id === selectedTeamId ? " selected" : ""}${inRegion ? "" : " dimmed"}`);
      g.setAttribute("transform", `translate(${team.mapPos.x}, ${team.mapPos.y})`);
      g.dataset.team = team.id;

      const ring = document.createElementNS(ns, "circle");
      ring.setAttribute("class", "pin-ring");
      ring.setAttribute("r", "21");
      ring.setAttribute("stroke", team.accent || team.color);

      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("r", team.id === selectedTeamId ? "16" : "13.5");
      dot.setAttribute("fill", team.color);
      dot.setAttribute("stroke", "#ffffff");
      dot.setAttribute("stroke-width", "2");

      const lbl = document.createElementNS(ns, "text");
      lbl.textContent = team.shortName;

      g.appendChild(ring);
      g.appendChild(dot);
      g.appendChild(lbl);
      g.addEventListener("click", () => {
        selectedTeamId = team.id;
        renderMapPins();
        renderTeamDetail();
        renderTeamMiniCards();
      });
      layer.appendChild(g);
    });
  }

  function renderTeamDetail() {
    const team = getTeamById(selectedTeamId) || staticData.teams[0];
    if (!team) return;
    const rankRow = getLatestRankForTeam(team.id);
    const rosterInfo = rostersData?.teams?.[team.id];
    const rankText = rankRow
      ? `${liveData.activeSeason} 시즌 ${rankRow.rank}위 (${rankRow.wins}승 ${rankRow.losses}패 ${rankRow.ties}무)`
      : `통산 우승 ${team.championships}회`;

    $("teamDetailPanel").innerHTML = `
      <div class="team-hero" style="background: linear-gradient(135deg, ${esc(team.color)}, ${esc(team.accent || team.color)});">
        <div class="team-hero-top">
          <div>
            <h3>${esc(team.name)}</h3>
            <div class="eng">${esc(team.engName)} · ${esc(team.region)} (${esc(team.city)})</div>
          </div>
          <span class="team-rank-chip">${esc(rankText)}</span>
        </div>
        <div class="team-style-line">${esc(team.teamStyle)}</div>
      </div>

      <div class="meta-grid">
        <div class="meta-item">
          <div class="lbl">🏟️ 홈구장</div>
          <div class="val">${esc(team.stadium)} (${esc(team.stadiumCapacity)})</div>
        </div>
        <div class="meta-item">
          <div class="lbl">👔 감독 · 창단</div>
          <div class="val">${esc(rosterInfo?.manager || "-")} 감독 · ${team.founded}년 창단</div>
        </div>
        <div class="meta-item">
          <div class="lbl">🏢 모기업</div>
          <div class="val">${esc(team.owner)}</div>
        </div>
        <div class="meta-item">
          <div class="lbl">🏆 통산 우승</div>
          <div class="val">${team.championships}회 ${team.champYears.length ? `<small style="color:var(--muted);font-weight:500;">(최근 ${team.champYears[team.champYears.length - 1]})</small>` : "(첫 우승 도전)"}</div>
        </div>
      </div>

      <div class="meta-note">
        <b>🏟️ 구장 특징:</b> ${esc(team.stadiumFeature)}<br/>
        <b>📣 응원 문화:</b> ${esc(team.cheerCulture)}
      </div>

      <div class="pros-cons-grid">
        <div class="pc-box pro">
          <div class="pc-title">✅ 팀의 장점 (강점)</div>
          <ul class="pc-list">${(team.pros || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
        </div>
        <div class="pc-box con">
          <div class="pc-title">🔻 팀의 단점 (보완점)</div>
          <ul class="pc-list">${(team.cons || []).map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
        </div>
      </div>

      <div class="detail-actions">
        <button class="btn-primary" id="btnJumpTeamRoster">👥 ${esc(team.shortName)} 핵심 멤버 &amp; 선수별 장단점 보기 →</button>
      </div>
    `;

    $("btnJumpTeamRoster").addEventListener("click", () => {
      rosterTeamFilter = team.id;
      rosterRoleFilter = "ALL";
      searchQuery = "";
      $("playerSearchInput").value = "";
      updateRoleChips();
      renderRosterTeamPills();
      renderRosterView();
      switchTab("roster");
    });
  }

  function renderTeamMiniCards() {
    const list = (staticData.teams || []).filter(
      (t) => selectedRegion === "ALL" || t.region === selectedRegion
    );
    $("teamCardsGrid").innerHTML = list
      .map((team) => {
        const rk = getLatestRankForTeam(team.id);
        return `
          <button class="team-mini-card${team.id === selectedTeamId ? " active" : ""}" data-team="${esc(team.id)}">
            <div class="mini-top">
              <span class="team-dot" style="background:${esc(team.color)}"></span>
              <span class="badge-pill">${rk ? `${rk.rank}위` : team.region}</span>
            </div>
            <div class="mini-name">${esc(team.name)}</div>
            <div class="mini-sub">${esc(team.city)} · 🏆${team.championships}회</div>
          </button>
        `;
      })
      .join("");

    $("teamCardsGrid").querySelectorAll(".team-mini-card").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedTeamId = btn.dataset.team;
        renderMapPins();
        renderTeamDetail();
        renderTeamMiniCards();
      });
    });
  }

  // 2. 멤버 & 선수별 장단점 렌더링
  function renderRosterTeamPills() {
    const items = [{ id: "ALL", shortName: "전체 구단", color: "#475569" }].concat(staticData.teams || []);
    $("rosterTeamPills").innerHTML = items
      .map(
        (t) => `
          <button class="team-pill${rosterTeamFilter === t.id ? " active" : ""}" data-team="${esc(t.id)}">
            <span class="team-dot" style="background:${esc(t.color)}"></span>
            <span>${esc(t.shortName)}</span>
          </button>
        `
      )
      .join("");

    $("rosterTeamPills").querySelectorAll(".team-pill").forEach((btn) => {
      btn.addEventListener("click", () => {
        rosterTeamFilter = btn.dataset.team;
        renderRosterTeamPills();
        renderRosterView();
      });
    });
  }

  function updateRoleChips() {
    $("roleFilters").querySelectorAll(".chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.role === rosterRoleFilter);
    });
  }

  function renderRosterView() {
    // 특정 구단 선택 시 감독 & 팀 장단점 요약 카드
    if (rosterTeamFilter !== "ALL") {
      const team = getTeamById(rosterTeamFilter);
      const rTeam = rostersData?.teams?.[rosterTeamFilter];
      $("rosterTeamBanner").innerHTML = `
        <div class="card roster-banner">
          <div class="manager-row">
            <div>
              <span class="team-tag" style="background:${esc(team.color)}">${esc(team.name)}</span>
              <strong style="margin-left:8px; font-size:15px;">👔 ${esc(rTeam?.manager || "-")} 감독</strong>
            </div>
            <span class="muted">${esc(rTeam?.managerStyle || "")}</span>
          </div>
          <div class="pros-cons-grid">
            <div class="pc-box pro">
              <div class="pc-title">✅ ${esc(team.shortName)} 팀 장점</div>
              <ul class="pc-list">${(team.pros || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
            </div>
            <div class="pc-box con">
              <div class="pc-title">🔻 ${esc(team.shortName)} 팀 단점</div>
              <ul class="pc-list">${(team.cons || []).map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
            </div>
          </div>
        </div>
      `;
    } else {
      $("rosterTeamBanner").innerHTML = "";
    }

    const q = searchQuery.trim().toLowerCase();
    const allPlayers = [];
    for (const team of staticData.teams || []) {
      if (rosterTeamFilter !== "ALL" && team.id !== rosterTeamFilter) continue;
      const rTeam = rostersData?.teams?.[team.id];
      if (!rTeam) continue;
      for (const p of rTeam.players || []) {
        if (rosterRoleFilter !== "ALL" && p.role !== rosterRoleFilter) continue;
        if (q) {
          const hay = [
            team.name,
            team.shortName,
            p.name,
            p.role,
            p.subRole,
            p.summary,
            ...(p.tags || []),
            ...(p.pros || []),
            ...(p.cons || [])
          ]
            .join(" ")
            .toLowerCase();
          if (!hay.includes(q)) continue;
        }
        allPlayers.push({ team, player: p });
      }
    }

    $("rosterCountLabel").textContent = `핵심 선수 ${allPlayers.length}명 표시 중`;

    if (allPlayers.length === 0) {
      $("playerGrid").innerHTML = `<div class="card" style="grid-column:1/-1;text-align:center;color:var(--muted);">조건에 맞는 선수가 없습니다. 필터나 검색어를 변경해 보세요.</div>`;
      return;
    }

    $("playerGrid").innerHTML = allPlayers
      .map(
        ({ team, player }) => `
          <article class="player-card">
            <div class="player-head">
              <div>
                <div class="player-name-row">
                  <span class="team-tag" style="background:${esc(team.color)}">${esc(team.shortName)}</span>
                  <span class="player-name">${esc(player.name)}</span>
                  <span class="muted">${esc(player.throwsBats || "")}</span>
                </div>
                <div class="player-subrole">${esc(player.subRole || "")}</div>
              </div>
              <span class="role-pill">${esc(player.role)}</span>
            </div>

            <p class="player-summary">${esc(player.summary)}</p>

            <div class="tag-row">
              ${(player.tags || []).map((tg) => `<span class="mini-tag">#${esc(tg)}</span>`).join("")}
            </div>

            <div class="player-pc">
              <div class="pc-box pro">
                <div class="pc-title">✅ 장점</div>
                <ul class="pc-list">${(player.pros || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
              </div>
              <div class="pc-box con">
                <div class="pc-title">🔻 단점 · 보완점</div>
                <ul class="pc-list">${(player.cons || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
              </div>
            </div>
          </article>
        `
      )
      .join("");
  }

  // 3. 순위표 & 역대 우승 차트 렌더링
  function renderSeasonTabs() {
    const keys = Object.keys(liveData.seasons || {}).sort((a, b) => Number(b) - Number(a));
    if (!keys.includes(selectedSeason)) selectedSeason = keys[0] || "2026";
    $("seasonTabs").innerHTML = keys
      .map(
        (yr) => `<button class="chip${yr === selectedSeason ? " active" : ""}" data-season="${esc(yr)}">${esc(yr)} 시즌</button>`
      )
      .join("");

    $("seasonTabs").querySelectorAll(".chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedSeason = btn.dataset.season;
        renderSeasonTabs();
        renderStandingsTable();
      });
    });
  }

  function renderStandingsTable() {
    const season = liveData.seasons?.[selectedSeason];
    if (!season) return;

    $("seasonSummaryBanner").innerHTML = `
      <h3>🏆 ${esc(season.title || `${selectedSeason} 시즌`)}</h3>
      <p class="sub" style="margin-top:2px;color:var(--text);">
        <b>한국시리즈 우승:</b> ${esc(season.champion || "-")} · <b>정규시즌 1위:</b> ${esc(season.regularWinner || "-")}
      </p>
      <p class="muted" style="margin-top:4px;">${esc(season.ksSummary || "")}</p>
    `;

    $("standingsTbody").innerHTML = (season.standings || [])
      .map((row) => {
        const team = getTeamById(row.teamId);
        const rankCls = row.rank === 1 ? "top1" : row.rank <= 5 ? "top5" : "";
        return `
          <tr class="${row.rank === 5 ? "cutoff-row" : ""}" data-team="${esc(row.teamId)}">
            <td><span class="rank-num ${rankCls}">${row.rank}</span></td>
            <td>
              <div class="td-team">
                <span class="team-dot" style="background:${esc(team?.color || "#64748b")}"></span>
                <span>${esc(team?.name || row.teamId)}</span>
              </div>
            </td>
            <td>${row.games}</td>
            <td><b>${row.wins}</b></td>
            <td>${row.losses}</td>
            <td>${row.ties}</td>
            <td><b>${Number(row.pct || 0).toFixed(3)}</b></td>
            <td>${row.gb === 0 ? "-" : row.gb.toFixed(1)}</td>
            <td style="font-size:12px;">${esc(row.postseason || "-")}</td>
          </tr>
        `;
      })
      .join("");

    $("standingsTbody").querySelectorAll("tr").forEach((tr) => {
      tr.addEventListener("click", () => {
        selectedTeamId = tr.dataset.team;
        renderMapPins();
        renderTeamDetail();
        renderTeamMiniCards();
        switchTab("map");
      });
    });

    $("liveSourceText").textContent = `출처: ${liveData.source || "KBO"}`;
  }

  function renderChampBars() {
    const sorted = (staticData.teams || []).slice().sort((a, b) => b.championships - a.championships);
    const maxChamp = Math.max(1, sorted[0]?.championships || 12);
    $("champBarsChart").innerHTML = sorted
      .map((t) => {
        const pct = Math.round((t.championships / maxChamp) * 100);
        return `
          <div class="bar-row">
            <div class="bar-label">
              <span class="team-dot" style="background:${esc(t.color)}"></span>
              <span>${esc(t.shortName)}</span>
            </div>
            <div class="bar-track">
              <div class="bar-fill" style="width:${Math.max(pct, t.championships ? 6 : 0)}%; background: linear-gradient(90deg, ${esc(t.color)}, ${esc(t.accent || t.color)});"></div>
            </div>
            <div class="bar-val">${t.championships}회</div>
          </div>
        `;
      })
      .join("");
  }

  // 4. 야구 입문 가이드 렌더링
  function renderGuide() {
    $("leagueFormatList").innerHTML = (staticData.leagueFormat || [])
      .map(
        (item) => `
          <div class="roadmap-item">
            <div class="st">${esc(item.step)}</div>
            <p>${esc(item.detail)}</p>
          </div>
        `
      )
      .join("");

    $("glossaryGrid").innerHTML = (staticData.glossary || [])
      .map(
        (g) => `
          <article class="gloss-card">
            <div class="gloss-top">
              <span class="gloss-term">${esc(g.term)}</span>
              <span class="badge-pill">${esc(g.category)}</span>
            </div>
            <p style="font-size:13px;">${esc(g.easy)}</p>
            <div class="gloss-bench">💡 기준: ${esc(g.benchmark)}</div>
          </article>
        `
      )
      .join("");
  }

  // 이벤트 바인딩
  function bindFilters() {
    $("regionFilters").querySelectorAll(".chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedRegion = btn.dataset.region;
        $("regionFilters").querySelectorAll(".chip").forEach((b) => b.classList.toggle("active", b === btn));
        const matching = (staticData.teams || []).filter(
          (t) => selectedRegion === "ALL" || t.region === selectedRegion
        );
        if (matching.length && !matching.some((t) => t.id === selectedTeamId)) {
          selectedTeamId = matching[0].id;
        }
        renderMapPins();
        renderTeamDetail();
        renderTeamMiniCards();
      });
    });

    $("roleFilters").querySelectorAll(".chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        rosterRoleFilter = btn.dataset.role;
        updateRoleChips();
        renderRosterView();
      });
    });

    $("playerSearchInput").addEventListener("input", (e) => {
      searchQuery = e.target.value || "";
      renderRosterView();
    });
  }

  // 초기화
  initTheme();
  try {
    const [sResp, rResp, lResp] = await Promise.all([
      fetch("./data/teams_static.json", { cache: "no-store" }),
      fetch("./data/rosters.json", { cache: "no-store" }),
      fetch("./data/kbo_live.json", { cache: "no-store" })
    ]);
    staticData = await sResp.json();
    rostersData = await rResp.json();
    liveData = await lResp.json();

    selectedSeason = liveData.activeSeason || "2026";
    const dt = liveData.updatedAt ? new Date(liveData.updatedAt) : null;
    const fmt = dt && !isNaN(dt) ? `${dt.getFullYear()}.${String(dt.getMonth() + 1).padStart(2, "0")}.${String(dt.getDate()).padStart(2, "0")} 기준` : "최신";
    $("updatedBadge").textContent = `${selectedSeason} KBO 시즌 반영 · ${fmt}`;

    bindFilters();
    renderMapPins();
    renderTeamDetail();
    renderTeamMiniCards();
    renderRosterTeamPills();
    renderRosterView();
    renderSeasonTabs();
    renderStandingsTable();
    renderChampBars();
    renderGuide();
  } catch (err) {
    $("updatedBadge").textContent = "데이터 로딩 오류";
    $("teamDetailPanel").innerHTML = `<div style="color:var(--con-text);padding:12px;">데이터 파일을 불러오지 못했습니다. (${esc(err.message)})</div>`;
  }

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("./sw.js").catch(() => {});
  }
})();
