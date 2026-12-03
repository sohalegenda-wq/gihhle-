const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*", "access-control-allow-headers": "content-type, authorization", "access-control-allow-methods": "GET, POST, PUT, DELETE, OPTIONS" }
});
const id = () => crypto.randomUUID();
const body = async request => {
  try { return await request.json(); } catch { return null; }
};
const isAdmin = (request, env) => {
  const token = request.headers.get("authorization") || "";
  return Boolean(env.ADMIN_TOKEN && token === `Bearer ${env.ADMIN_TOKEN}`);
};
const requireAdmin = (request, env) => isAdmin(request, env) ? null : json({ error: "Доступ запрещён" }, 401);
async function sha256(value) {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map(x => x.toString(16).padStart(2,"0")).join("");
}

async function listClubs(db) {
  const { results } = await db.prepare("SELECT * FROM clubs ORDER BY name").all();
  return results.map(c => ({ ...c, squad: safeJson(c.squad_json, {}) }));
}
function safeJson(value, fallback) {
  try { return JSON.parse(value); } catch { return fallback; }
}
async function listMatches(db, competitionId = null) {
  const { results } = await db.prepare(`
    SELECT m.*, h.name AS home_name, a.name AS away_name, c.name AS competition_name
    FROM matches m
    JOIN clubs h ON h.id = m.home_club_id
    JOIN clubs a ON a.id = m.away_club_id
    LEFT JOIN competitions c ON c.id = m.competition_id
    WHERE (? IS NULL OR m.competition_id = ?)
    ORDER BY COALESCE(m.kickoff, m.created_at) DESC
  `).bind(competitionId, competitionId).all();
  return results.map(m => ({ ...m, report: safeJson(m.report_json, {}) }));
}

export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: {
      "access-control-allow-origin": "*", "access-control-allow-headers": "content-type, authorization",
      "access-control-allow-methods": "GET, POST, PUT, DELETE, OPTIONS"
    }});
    if (!env.DB) return json({ error: "D1 binding DB не настроен" }, 500);
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/$/, "") || "/";

    try {
      if (request.method === "GET" && path === "/api/health") {
        await env.DB.prepare("SELECT 1").first();
        return json({ ok: true, service: "VFL API", database: "connected" });
      }
      if (request.method === "GET" && path === "/api/clubs") return json({ clubs: await listClubs(env.DB) });
      if (request.method === "GET" && path === "/api/matches") return json({ matches: await listMatches(env.DB, url.searchParams.get("competition_id")) });
      if (request.method === "GET" && path === "/api/competitions") {
        const { results } = await env.DB.prepare("SELECT * FROM competitions ORDER BY CASE category WHEN 'league' THEN 0 ELSE 1 END, season DESC, name").all();
        return json({ competitions: results });
      }

      if (path.startsWith("/api/admin/")) {
        if (!adminAuth) return json({ error: "Доступ запрещён: проверьте ключ администратора" }, 401);
      }

      
      if (request.method === "GET" && path === "/api/admin/admins") {
        if (!adminAuth.master) return json({ error: "Только главный администратор может управлять доступами" }, 403);
        const { results } = await env.DB.prepare("SELECT id,username,role,active,created_at FROM admin_accounts ORDER BY created_at DESC").all();
        return json({ admins: results });
      }
      if (request.method === "POST" && path === "/api/admin/admins") {
        if (!adminAuth.master) return json({ error: "Только главный администратор может добавлять администраторов" }, 403);
        const data = await body(request);
        const username = String(data?.username || "").trim();
        if (username.length < 3) return json({ error: "Логин должен содержать минимум 3 символа" }, 400);
        const token = "vfl_" + crypto.randomUUID().replace(/-/g,"") + crypto.randomUUID().replace(/-/g,"");
        try {
          await env.DB.prepare("INSERT INTO admin_accounts (id,username,token_hash,role) VALUES (?,?,?,?)")
            .bind(id(), username, await sha256(token), data.role === "editor" ? "editor" : "admin").run();
        } catch { return json({ error: "Такой логин уже существует" }, 409); }
        return json({ ok: true, username, token }, 201);
      }
      const adminDelete = path.match(/^\\/api\\/admin\\/admins\\/([^/]+)$/);
      if (adminDelete && request.method === "DELETE") {
        if (!adminAuth.master) return json({ error: "Только главный администратор может удалять доступы" }, 403);
        const result = await env.DB.prepare("DELETE FROM admin_accounts WHERE id=?").bind(adminDelete[1]).run();
        return result.meta.changes ? json({ok:true}) : json({error:"Администратор не найден"},404);
      }
      if (request.method === "GET" && path.startsWith("/api/admin/matches/") && path.endsWith("/stats")) {
        const matchId = path.split("/")[4];
        const { results } = await env.DB.prepare("SELECT * FROM match_player_stats WHERE match_id=? ORDER BY club_id,player_name").bind(matchId).all();
        return json({ stats: results });
      }
      const statsMatch = path.match(/^\\/api\\/admin\\/matches\\/([^/]+)\\/stats$/);
      if (statsMatch && request.method === "PUT") {
        const data = await body(request);
        if (!Array.isArray(data?.stats)) return json({error:"Ожидается массив stats"},400);
        const exists = await env.DB.prepare("SELECT id FROM matches WHERE id=?").bind(statsMatch[1]).first();
        if (!exists) return json({error:"Матч не найден"},404);
        await env.DB.prepare("DELETE FROM match_player_stats WHERE match_id=?").bind(statsMatch[1]).run();
        for (const s of data.stats) {
          const name = String(s.player_name || "").trim();
          const clubId = String(s.club_id || "");
          if (!name || !clubId) continue;
          const values = ["goals","assists","saves","tackles","interceptions","shots","passes","minutes"];
          const nums = values.map(k => Math.max(0, Math.min(999, Math.trunc(Number(s[k]) || 0))));
          const rating = s.rating === null || s.rating === "" || s.rating === undefined ? null : Math.max(0,Math.min(10,Number(s.rating)));
          await env.DB.prepare("INSERT INTO match_player_stats (id,match_id,club_id,player_name,goals,assists,saves,tackles,interceptions,shots,passes,rating,minutes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)")
            .bind(id(),statsMatch[1],clubId,name,...nums.slice(0,7),rating,nums[7]).run();
        }
        return json({ok:true,saved:data.stats.length});
      }
      const matchDelete = path.match(/^\\/api\\/admin\\/matches\\/([^/]+)$/);
      if (matchDelete && request.method === "DELETE") {
        const result = await env.DB.prepare("DELETE FROM matches WHERE id=?").bind(matchDelete[1]).run();
        return result.meta.changes ? json({ok:true}) : json({error:"Матч не найден"},404);
      }
      const competitionDelete = path.match(/^\\/api\\/admin\\/competitions\\/([^/]+)$/);
      if (competitionDelete && request.method === "DELETE") {
        await env.DB.prepare("DELETE FROM competition_clubs WHERE competition_id=?").bind(competitionDelete[1]).run();
        const result = await env.DB.prepare("DELETE FROM competitions WHERE id=?").bind(competitionDelete[1]).run();
        return result.meta.changes ? json({ok:true}) : json({error:"Турнир не найден"},404);
      }
\n      if (request.method === "GET" && path === "/api/admin/overview") {
        const [clubs, matches, competitions] = await Promise.all([
          env.DB.prepare("SELECT COUNT(*) AS n FROM clubs").first(),
          env.DB.prepare("SELECT COUNT(*) AS n FROM matches").first(),
          env.DB.prepare("SELECT COUNT(*) AS n FROM competitions").first()
        ]);
        return json({ clubs: clubs.n, matches: matches.n, competitions: competitions.n });
      }

      const membership = path.split("/");
      if (request.method === "POST" && membership.length === 6 && membership[1] === "api" && membership[2] === "admin" && membership[3] === "competitions" && membership[5] === "clubs") {
        const data = await body(request);
        if (!data?.club_id) return json({ error: "Укажите клуб" }, 400);
        await env.DB.prepare("INSERT OR IGNORE INTO competition_clubs (competition_id,club_id) VALUES (?,?)").bind(membership[4],data.club_id).run();
        return json({ ok: true });
      }

      if (request.method === "POST" && path === "/api/admin/clubs") {
        const data = await body(request);
        if (!data?.name?.trim()) return json({ error: "Укажите название клуба" }, 400);
        const clubId = id();
        const squad = data.squad || { players: [], substitutes: [] };
        await env.DB.prepare(`INSERT INTO clubs (id,name,short_name,country,city,stadium,formation,tactic,squad_json)
          VALUES (?,?,?,?,?,?,?,?,?)`).bind(clubId, data.name.trim(), data.short_name || "", data.country || "",
          data.city || "", data.stadium || "", data.formation || "4-4-2", data.tactic || "", JSON.stringify(squad)).run();
        return json({ ok: true, id: clubId }, 201);
      }

      const clubMatch = path.match(/^\/api\/admin\/clubs\/([^/]+)$/);
      if (clubMatch && request.method === "PUT") {
        const data = await body(request);
        if (!data?.name?.trim()) return json({ error: "Укажите название клуба" }, 400);
        const result = await env.DB.prepare(`UPDATE clubs SET name=?,short_name=?,country=?,city=?,stadium=?,
          formation=?,tactic=?,squad_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=?`)
          .bind(data.name.trim(), data.short_name || "", data.country || "", data.city || "", data.stadium || "",
            data.formation || "4-4-2", data.tactic || "", JSON.stringify(data.squad || {players:[],substitutes:[]}), clubMatch[1]).run();
        return result.meta.changes ? json({ ok: true }) : json({ error: "Клуб не найден" }, 404);
      }
      if (clubMatch && request.method === "DELETE") {
        const result = await env.DB.prepare("DELETE FROM clubs WHERE id=?").bind(clubMatch[1]).run();
        return result.meta.changes ? json({ ok: true }) : json({ error: "Клуб не найден" }, 404);
      }

      const standingsParts = path.split("/");
      if (request.method === "GET" && standingsParts.length === 5 && standingsParts[1] === "api" && standingsParts[2] === "competitions" && standingsParts[4] === "standings") {
        const competitionId = standingsParts[3];
        const competition = await env.DB.prepare("SELECT * FROM competitions WHERE id=?").bind(competitionId).first();
        if (!competition) return json({ error: "Турнир не найден" }, 404);
        const { results: participants } = await env.DB.prepare("SELECT c.id AS club_id,c.name AS club_name FROM competition_clubs cc JOIN clubs c ON c.id=cc.club_id WHERE cc.competition_id=? ORDER BY c.name").bind(competitionId).all();
        const { results } = await env.DB.prepare("SELECT home_club_id,away_club_id,home_score,away_score FROM matches WHERE competition_id=? AND status='played'").bind(competitionId).all();
        const table = new Map(participants.map(c=>[c.club_id,{club_id:c.club_id,club_name:c.club_name,played:0,wins:0,draws:0,losses:0,goals_for:0,goals_against:0,goal_difference:0,points:0}]));
        for (const m of results) { const h=table.get(m.home_club_id), a=table.get(m.away_club_id); if(!h||!a) continue; h.played++; a.played++; h.goals_for+=m.home_score; a.goals_for+=m.away_score; h.goals_against+=m.away_score; a.goals_against+=m.home_score; if(m.home_score>m.away_score){h.wins++;h.points+=3;a.losses++;} else if(m.home_score<m.away_score){a.wins++;a.points+=3;h.losses++;} else {h.draws++;a.draws++;h.points++;a.points++;} }
        const standings=[...table.values()].map(x=>({...x,goal_difference:x.goals_for-x.goals_against})).sort((a,b)=>b.points-a.points||b.goal_difference-a.goal_difference||b.goals_for-a.goals_for||a.club_name.localeCompare(b.club_name));
        return json({competition,standings,played_matches:results.length});
      }

      if (request.method === "POST" && path === "/api/admin/competitions") {
        const data = await body(request);
        if (!data?.name?.trim()) return json({ error: "Укажите название турнира" }, 400);
        const competitionId = id();
        await env.DB.prepare("INSERT INTO competitions (id,name,season,status,category) VALUES (?,?,?,?,?)")
          .bind(competitionId, data.name.trim(), data.season || "2026/27", data.status || "upcoming", data.category === "europe" ? "europe" : "league").run();
        return json({ ok: true, id: competitionId }, 201);
      }

      if (request.method === "POST" && path === "/api/admin/matches") {
        const data = await body(request);
        if (!data?.home_club_id || !data?.away_club_id || data.home_club_id === data.away_club_id)
          return json({ error: "Выберите два разных клуба" }, 400);
        const matchId = id();
        await env.DB.prepare(`INSERT INTO matches (id,competition_id,home_club_id,away_club_id,kickoff,venue,status,mode)
          VALUES (?,?,?,?,?,?,?,?)`).bind(matchId, data.competition_id || null, data.home_club_id,
          data.away_club_id, data.kickoff || null, data.venue || "", data.status || "scheduled",
          data.mode || "manual").run();
        return json({ ok: true, id: matchId }, 201);
      }

      const matchResult = path.match(/^\/api\/admin\/matches\/([^/]+)\/result$/);
      if (matchResult && request.method === "PUT") {
        const data = await body(request);
        if (!Number.isInteger(data?.home_score) || !Number.isInteger(data?.away_score) ||
            data.home_score < 0 || data.away_score < 0) return json({ error: "Счёт должен быть целыми неотрицательными числами" }, 400);
        const result = await env.DB.prepare(`UPDATE matches SET home_score=?,away_score=?,status='played',
          mode=?,report_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=?`)
          .bind(data.home_score, data.away_score, data.mode || "manual", JSON.stringify(data.report || {}), matchResult[1]).run();
        if (!result.meta.changes) return json({ error: "Матч не найден" }, 404);
        await env.DB.prepare("DELETE FROM match_events WHERE match_id=?").bind(matchResult[1]).run();
        for (const event of (Array.isArray(data.events) ? data.events : [])) {
          if (!Number.isInteger(event.minute) || event.minute < 1 || event.minute > 130) continue;
          await env.DB.prepare(`INSERT INTO match_events (id,match_id,minute,event_type,club_id,player_name,related_player_name,detail)
            VALUES (?,?,?,?,?,?,?,?)`).bind(id(), matchResult[1], event.minute, event.type || "goal",
            event.club_id || null, event.player_name || "", event.related_player_name || "", event.detail || "").run();
        }
        return json({ ok: true });
      }

      if (request.method === "GET" && path.startsWith("/api/matches/")) {
        const matchId = path.split("/").pop();
        const match = await env.DB.prepare("SELECT * FROM matches WHERE id=?").bind(matchId).first();
        if (!match) return json({ error: "Матч не найден" }, 404);
        const { results: events } = await env.DB.prepare("SELECT * FROM match_events WHERE match_id=? ORDER BY minute,id").bind(matchId).all();
        return json({ ...match, report: safeJson(match.report_json, {}), events });
      }
      return json({ error: "Маршрут не найден" }, 404);
    } catch (error) {
      return json({ error: error.message || "Внутренняя ошибка API" }, 500);
    }
  }
};
