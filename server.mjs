import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import crypto from "node:crypto";
import { DatabaseSync } from "node:sqlite";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT || 3002);
const HOST = process.env.HOST || "0.0.0.0";
const parsedGradeMax = Number(process.env.GRADE_MAX_SCORE);
const GRADE_MAX_SCORE = Number.isFinite(parsedGradeMax) && parsedGradeMax > 0 ? parsedGradeMax : 2000;
const parsedExigencia = Number(process.env.GRADE_EXIGENCIA);
const GRADE_EXIGENCIA =
  Number.isFinite(parsedExigencia) && parsedExigencia > 0 && parsedExigencia < 1 ? parsedExigencia : 0.5;

const DEFAULT_GAME_DURATION_MINUTES = 60;

const parsedDurationMinutes = Number(process.env.GAME_DURATION_MINUTES);
const GAME_DURATION_MINUTES =
  Number.isFinite(parsedDurationMinutes) && parsedDurationMinutes > 0
    ? parsedDurationMinutes
    : DEFAULT_GAME_DURATION_MINUTES;
const GAME_DURATION_MS = Math.round(GAME_DURATION_MINUTES * 60 * 1000);

const PUBLIC_DIR = path.join(__dirname, "public");
const ASSETS_DIR = path.join(PUBLIC_DIR, "assets");
const DATA_DIR = path.join(__dirname, "data");
const DB_FILE = process.env.DB_FILE ? path.resolve(process.env.DB_FILE) : path.join(DATA_DIR, "python_oop_quest.sqlite");

function loadChallengeCatalog() {
  const engineSrc = fs.readFileSync(path.join(PUBLIC_DIR, "engine.py"), "utf8");
  const parseConst = (name, fallback) => {
    const m = engineSrc.match(new RegExp(`^${name}\\s*=\\s*(\\d+)`, "m"));
    return m ? Number(m[1]) : fallback;
  };
  const levelGoal = parseConst("LEVEL_GOAL", 1000);
  const errorPenalty = parseConst("ERROR_PENALTY", 25);
  const hintPenalty = parseConst("HINT_PENALTY", 35);

  const re = /"id":\s*"(n(\d)_\d+)"[\s\S]{0,160}?"level":\s*(\d)[\s\S]{0,160}?"kind":\s*"(mcq|code)"[\s\S]{0,160}?"points":\s*(\d+)/g;
  const meta = new Map();
  const levelOrder = { 1: [], 2: [], 3: [] };
  let match;
  while ((match = re.exec(engineSrc)) !== null) {
    const id = match[1];
    const level = Number(match[3]);
    const kind = match[4];
    const points = Number(match[5]);
    if (![1, 2, 3].includes(level) || meta.has(id)) continue;
    meta.set(id, { id, level, kind, points });
    levelOrder[level].push(id);
  }
  if (meta.size !== 60 || levelOrder[1].length !== 20 || levelOrder[2].length !== 20 || levelOrder[3].length !== 20) {
    throw new Error(`Catálogo de retos inválido en engine.py (total=${meta.size})`);
  }
  return { meta, levelOrder, levelGoal, errorPenalty, hintPenalty };
}

const {
  meta: CHALLENGE_META,
  levelOrder: LEVEL_ORDER,
  levelGoal: LEVEL_GOAL,
  errorPenalty: ERROR_PENALTY,
  hintPenalty: HINT_PENALTY,
} = loadChallengeCatalog();

fs.mkdirSync(path.dirname(DB_FILE), { recursive: true });
fs.mkdirSync(ASSETS_DIR, { recursive: true });

function roundHalfUpTenths(num) {
  const s = String(num);
  const [intPart, decPart = ""] = s.split(".");
  let tenths = Number(intPart) * 10 + Number(decPart[0] || "0");
  if (Number(decPart[1] || "0") >= 5) tenths += 1;
  return tenths / 10;
}

function calcularNotaChile(puntaje, puntajeMax = GRADE_MAX_SCORE, exigencia = GRADE_EXIGENCIA) {
  const raw = Number(puntaje);
  const p = Number.isFinite(raw) ? Math.max(0, Math.min(puntajeMax, raw)) : 0;
  const corte = puntajeMax * exigencia;
  const nota = p < corte ? 1.0 + 3.0 * (p / corte) : 4.0 + 3.0 * ((p - corte) / (puntajeMax - corte));
  return roundHalfUpTenths(nota);
}

// Conexión única SQLite en modo WAL (alto rendimiento para lecturas/escrituras concurrentes)
const db = new DatabaseSync(DB_FILE);
db.exec(`
  PRAGMA journal_mode = WAL;
  PRAGMA busy_timeout = 5000;
  PRAGMA synchronous = NORMAL;

  CREATE TABLE IF NOT EXISTS sesiones (
    id_sesion TEXT PRIMARY KEY,
    fecha_hora TEXT NOT NULL,
    jugador TEXT NOT NULL,
    nivel_actual INTEGER NOT NULL DEFAULT 1,
    puntaje INTEGER NOT NULL DEFAULT 0,
    nota_chile REAL NOT NULL DEFAULT 1.0,
    puntaje_n1 INTEGER NOT NULL DEFAULT 0,
    puntaje_n2 INTEGER NOT NULL DEFAULT 0,
    puntaje_n3 INTEGER NOT NULL DEFAULT 0,
    aciertos INTEGER NOT NULL DEFAULT 0,
    errores INTEGER NOT NULL DEFAULT 0,
    pistas_usadas INTEGER NOT NULL DEFAULT 0,
    salidas_foco INTEGER NOT NULL DEFAULT 0,
    estado TEXT NOT NULL DEFAULT 'en_progreso',
    event_seq INTEGER NOT NULL DEFAULT 0,
    session_token TEXT NOT NULL DEFAULT '',
    runtime_state TEXT NOT NULL DEFAULT '{}',
    expires_at TEXT NOT NULL DEFAULT ''
  );

  CREATE INDEX IF NOT EXISTS idx_sesiones_jugador_puntaje
    ON sesiones (jugador, puntaje DESC);

  CREATE INDEX IF NOT EXISTS idx_sesiones_fecha
    ON sesiones (fecha_hora DESC);
`);

// Migración segura para bases SQLite creadas previamente sin columnas nuevas
const sessionCols = db.prepare("PRAGMA table_info(sesiones)").all();
if (!sessionCols.some((c) => c.name === "salidas_foco")) {
  db.exec("ALTER TABLE sesiones ADD COLUMN salidas_foco INTEGER NOT NULL DEFAULT 0");
}
if (!sessionCols.some((c) => c.name === "event_seq")) {
  db.exec("ALTER TABLE sesiones ADD COLUMN event_seq INTEGER NOT NULL DEFAULT 0");
}
if (!sessionCols.some((c) => c.name === "session_token")) {
  db.exec("ALTER TABLE sesiones ADD COLUMN session_token TEXT NOT NULL DEFAULT ''");
}
if (!sessionCols.some((c) => c.name === "runtime_state")) {
  db.exec("ALTER TABLE sesiones ADD COLUMN runtime_state TEXT NOT NULL DEFAULT '{}'");
}
if (!sessionCols.some((c) => c.name === "nota_chile")) {
  db.exec("ALTER TABLE sesiones ADD COLUMN nota_chile REAL NOT NULL DEFAULT 1.0");
}
if (!sessionCols.some((c) => c.name === "expires_at")) {
  db.exec("ALTER TABLE sesiones ADD COLUMN expires_at TEXT NOT NULL DEFAULT ''");
}

// Sincronizar nota_chile en registros existentes acorde a la escala configurada
const stmtSelectNotaRows = db.prepare("SELECT id_sesion, puntaje, nota_chile FROM sesiones");
const stmtSyncNotaRow = db.prepare("UPDATE sesiones SET nota_chile = ? WHERE id_sesion = ?");
db.exec("BEGIN");
try {
  for (const r of stmtSelectNotaRows.all()) {
    const expectedNota = calcularNotaChile(r.puntaje);
    if (Number(r.nota_chile) !== expectedNota) {
      stmtSyncNotaRow.run(expectedNota, r.id_sesion);
    }
  }
  db.exec("COMMIT");
} catch (err) {
  db.exec("ROLLBACK");
  throw err;
}

const stmtSqliteVersion = db.prepare("SELECT sqlite_version() AS version");
const stmtRanking = db.prepare(`
  WITH ranked AS (
    SELECT
      jugador,
      puntaje,
      nota_chile,
      nivel_actual,
      fecha_hora,
      COUNT(*) OVER (PARTITION BY LOWER(TRIM(jugador))) AS sesiones,
      ROW_NUMBER() OVER (
        PARTITION BY LOWER(TRIM(jugador))
        ORDER BY fecha_hora DESC, rowid DESC
      ) AS rn
    FROM sesiones
  )
  SELECT
    jugador,
    puntaje AS mejor_puntaje,
    nota_chile,
    nivel_actual AS mejor_nivel,
    sesiones,
    fecha_hora AS ultima_fecha
  FROM ranked
  WHERE rn = 1
  ORDER BY mejor_puntaje DESC, ultima_fecha DESC
  LIMIT 30
`);
const stmtHistory = db.prepare(`
  SELECT id_sesion, fecha_hora, jugador, nivel_actual, puntaje, nota_chile, aciertos, errores, pistas_usadas, salidas_foco, estado
  FROM sesiones
  ORDER BY fecha_hora DESC
  LIMIT 100
`);
const stmtGetSession = db.prepare("SELECT * FROM sesiones WHERE id_sesion = ?");
const stmtInsertSession = db.prepare(`
  INSERT INTO sesiones (
    id_sesion, fecha_hora, jugador, nivel_actual,
    puntaje, nota_chile, puntaje_n1, puntaje_n2, puntaje_n3,
    aciertos, errores, pistas_usadas, salidas_foco, estado,
    event_seq, session_token, runtime_state, expires_at
  ) VALUES (?, ?, ?, 1, 0, 1.0, 0, 0, 0, 0, 0, 0, 0, 'en_progreso', 0, ?, ?, ?)
`);
const stmtFinalizeSessionState = db.prepare(`
  UPDATE sesiones
  SET puntaje = ?,
      nota_chile = ?,
      salidas_foco = ?,
      estado = ?,
      event_seq = event_seq + 1
  WHERE id_sesion = ? AND estado = 'en_progreso'
`);
const stmtFindExpiredSessions = db.prepare(`
  SELECT *
  FROM sesiones
  WHERE estado = 'en_progreso' AND expires_at <> '' AND expires_at <= ?
`);
const stmtUpdateSecurityViolation = db.prepare(`
  UPDATE sesiones
  SET salidas_foco = ?
  WHERE id_sesion = ?
`);
const stmtUpdateSessionAtomic = db.prepare(`
  UPDATE sesiones
  SET nivel_actual = ?,
      puntaje = ?,
      nota_chile = ?,
      puntaje_n1 = ?,
      puntaje_n2 = ?,
      puntaje_n3 = ?,
      aciertos = ?,
      errores = ?,
      pistas_usadas = ?,
      salidas_foco = ?,
      estado = ?,
      event_seq = event_seq + 1,
      runtime_state = ?
  WHERE id_sesion = ? AND event_seq = ?
`);

// Clientes SSE conectados en tiempo real
const sseClients = new Set();

function getGradeConfig() {
  return {
    max_score: GRADE_MAX_SCORE,
    exigencia: GRADE_EXIGENCIA,
    corte: Math.round(GRADE_MAX_SCORE * GRADE_EXIGENCIA),
  };
}

function getTimerConfig() {
  return {
    duration_minutes: GAME_DURATION_MINUTES,
    duration_seconds: Math.round(GAME_DURATION_MS / 1000),
  };
}

function getSessionTimeInfo(row, nowMs = Date.now()) {
  const expiresAt = typeof row?.expires_at === "string" ? row.expires_at : "";
  if (!row || row.estado !== "en_progreso") {
    return {
      expires_at: expiresAt,
      remaining_ms: 0,
      remaining_seconds: 0,
      expired: row?.estado === "tiempo_agotado",
    };
  }
  if (!expiresAt) {
    return {
      expires_at: "",
      remaining_ms: GAME_DURATION_MS,
      remaining_seconds: Math.ceil(GAME_DURATION_MS / 1000),
      expired: false,
    };
  }
  const expMs = Date.parse(expiresAt);
  if (!Number.isFinite(expMs)) {
    return { expires_at: expiresAt, remaining_ms: 0, remaining_seconds: 0, expired: false };
  }
  const remainingMs = Math.max(0, expMs - nowMs);
  return {
    expires_at: expiresAt,
    remaining_ms: remainingMs,
    remaining_seconds: Math.ceil(remainingMs / 1000),
    expired: remainingMs <= 0,
  };
}

function finalizeSession(row, nextEstado = "tiempo_agotado", nextSalidasFoco = null) {
  if (!row) return null;
  const n1 = clampInt(row.puntaje_n1, 0, LEVEL_GOAL, 0);
  const n2 = clampInt(row.puntaje_n2, 0, LEVEL_GOAL, 0);
  const n3 = clampInt(row.puntaje_n3, 0, LEVEL_GOAL, 0);
  const total = n1 + n2 + n3;
  const notaChile = calcularNotaChile(total);
  const currentFoco = Number(row.salidas_foco ?? 0);
  const salidasFoco =
    nextSalidasFoco !== null
      ? Math.max(currentFoco, clampInt(nextSalidasFoco, 0, 10000, currentFoco))
      : currentFoco;
  const res = stmtFinalizeSessionState.run(total, notaChile, salidasFoco, nextEstado, row.id_sesion);
  if (res.changes > 0) {
    broadcastRanking();
  }
  return stmtGetSession.get(row.id_sesion);
}

function finalizeExpiredSession(row, nextSalidasFoco = null) {
  return finalizeSession(row, "tiempo_agotado", nextSalidasFoco);
}

function getRanking() {
  return stmtRanking.all().map((r) => {
    const mejorPuntaje = Number(r.mejor_puntaje);
    return {
      jugador: r.jugador,
      mejor_puntaje: mejorPuntaje,
      nota_chile: calcularNotaChile(mejorPuntaje),
      mejor_nivel: Number(r.mejor_nivel),
      sesiones: Number(r.sesiones),
      ultima_fecha: r.ultima_fecha,
    };
  });
}

function buildRankingPayload() {
  return {
    ranking: getRanking(),
    grade_config: getGradeConfig(),
    timer_config: getTimerConfig(),
    online_count: sseClients.size,
    updated_at: new Date().toISOString(),
  };
}

function broadcastRanking() {
  const data = `event: ranking\ndata: ${JSON.stringify(buildRankingPayload())}\n\n`;
  for (const res of sseClients) {
    try {
      res.write(data);
    } catch {
      sseClients.delete(res);
    }
  }
}

// Heartbeat cada 25 s para mantener activas las conexiones SSE detrás de proxies
setInterval(() => {
  for (const res of sseClients) {
    try {
      res.write(": ping\n\n");
    } catch {
      sseClients.delete(res);
    }
  }
}, 25000).unref();

// Cierre automático periódico para sesiones cuyo temporizador expiró en segundo plano
setInterval(() => {
  try {
    const nowIso = new Date().toISOString();
    for (const row of stmtFindExpiredSessions.all(nowIso)) {
      finalizeExpiredSession(row);
    }
  } catch (err) {
    console.error("[TimerSweepError]", err);
  }
}, 10000).unref();

function sendJson(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(body);
}

function readJsonBody(req, maxBytes = 64 * 1024) {
  return new Promise((resolve, reject) => {
    let total = 0;
    const chunks = [];
    req.on("data", (chunk) => {
      total += chunk.length;
      if (total > maxBytes) {
        reject(new Error("Payload demasiado grande"));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      try {
        const text = Buffer.concat(chunks).toString("utf8");
        resolve(text ? JSON.parse(text) : {});
      } catch {
        reject(new Error("JSON inválido"));
      }
    });
    req.on("error", reject);
  });
}

function clampInt(val, min, max, fallback) {
  if (val === null || val === undefined || val === "") return fallback;
  const n = Number(val);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(min, Math.min(max, Math.trunc(n)));
}

function findNextUnseenChallenge(seenSet, startLevel) {
  const fromLvl = clampInt(startLevel, 1, 3, 1);
  for (let lvl = fromLvl; lvl <= 3; lvl++) {
    const pool = LEVEL_ORDER[lvl];
    for (let idx = 0; idx < pool.length; idx++) {
      if (!seenSet.has(pool[idx])) {
        return { level: lvl, index: idx, id: pool[idx] };
      }
    }
  }
  return null;
}

function createInitialRuntimeState() {
  return {
    cursors: { 1: 0, 2: 0, 3: 0 },
    recovery: { 1: false, 2: false, 3: false },
    seen_ids: [LEVEL_ORDER[1][0]],
    active_challenge_id: LEVEL_ORDER[1][0],
    solved_current: false,
    hint_used_current: false,
    streak_no_hint: 0,
    exhausted: false,
  };
}

function parseRuntimeState(raw, levelActual = 1) {
  const lvl = clampInt(levelActual, 1, 3, 1);
  const def = createInitialRuntimeState();
  let parsed = {};
  try {
    if (raw && typeof raw === "string") parsed = JSON.parse(raw);
    else if (raw && typeof raw === "object") parsed = raw;
  } catch {}
  const cursors = {
    1: clampInt(parsed?.cursors?.[1] ?? parsed?.cursors?.["1"], 0, LEVEL_ORDER[1].length - 1, 0),
    2: clampInt(parsed?.cursors?.[2] ?? parsed?.cursors?.["2"], 0, LEVEL_ORDER[2].length - 1, 0),
    3: clampInt(parsed?.cursors?.[3] ?? parsed?.cursors?.["3"], 0, LEVEL_ORDER[3].length - 1, 0),
  };
  const recovery = { 1: false, 2: false, 3: false };

  const seenSet = new Set();
  const seenIds = [];
  const addSeen = (id) => {
    if (typeof id === "string" && CHALLENGE_META.has(id) && !seenSet.has(id)) {
      seenSet.add(id);
      seenIds.push(id);
    }
  };

  if (Array.isArray(parsed?.seen_ids)) {
    for (const id of parsed.seen_ids) {
      addSeen(id);
    }
  } else {
    for (const l of [1, 2, 3]) {
      const pool = LEVEL_ORDER[l];
      const legacyRec = Boolean(parsed?.recovery?.[l] ?? parsed?.recovery?.[String(l)]);
      if (legacyRec) {
        for (const id of pool) addSeen(id);
      } else if (l < lvl || cursors[l] > 0) {
        const limit = Math.min(pool.length, cursors[l] + 1);
        for (let i = 0; i < limit; i++) {
          addSeen(pool[i]);
        }
      }
    }
  }

  const exhausted = Boolean(parsed?.exhausted);
  let activeId = typeof parsed?.active_challenge_id === "string" ? parsed.active_challenge_id : "";
  const activeMeta = CHALLENGE_META.get(activeId);

  if (activeId === "" && exhausted) {
    activeId = "";
  } else if (activeMeta && (parsed?.solved_current || activeMeta.level === lvl)) {
    addSeen(activeId);
  } else {
    const next = findNextUnseenChallenge(seenSet, lvl);
    if (next) {
      activeId = next.id;
      addSeen(activeId);
    } else {
      activeId = "";
    }
  }

  return {
    cursors,
    recovery,
    seen_ids: seenIds,
    active_challenge_id: activeId || (exhausted ? "" : def.active_challenge_id),
    solved_current: Boolean(parsed?.solved_current),
    hint_used_current: Boolean(parsed?.hint_used_current),
    streak_no_hint: clampInt(parsed?.streak_no_hint, 0, 10000, 0),
    exhausted,
  };
}

function serializePublicSession(row, includeToken = false) {
  if (!row) return null;
  const nowMs = Date.now();
  const timeInfo = getSessionTimeInfo(row, nowMs);
  const pub = {
    id_sesion: row.id_sesion,
    fecha_hora: row.fecha_hora,
    jugador: row.jugador,
    nivel_actual: Number(row.nivel_actual),
    puntaje: Number(row.puntaje),
    nota_chile: Number(row.nota_chile ?? calcularNotaChile(row.puntaje)),
    puntaje_n1: Number(row.puntaje_n1),
    puntaje_n2: Number(row.puntaje_n2),
    puntaje_n3: Number(row.puntaje_n3),
    aciertos: Number(row.aciertos),
    errores: Number(row.errores),
    pistas_usadas: Number(row.pistas_usadas),
    salidas_foco: Number(row.salidas_foco ?? 0),
    estado: row.estado,
    event_seq: Number(row.event_seq ?? 0),
    expires_at: timeInfo.expires_at,
    remaining_seconds: timeInfo.remaining_seconds,
    server_now: new Date(nowMs).toISOString(),
    runtime_state: parseRuntimeState(row.runtime_state, row.nivel_actual),
  };
  if (includeToken && row.session_token) {
    pub.session_token = row.session_token;
  }
  return pub;
}

function sanitizePlayerName(raw) {
  return String(raw ?? "").trim().replace(/\s+/g, " ").slice(0, 30);
}

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".py": "text/x-python; charset=utf-8",
  ".png": "image/png",
  ".webp": "image/webp",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".svg": "image/svg+xml",
  ".json": "application/json; charset=utf-8",
};

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || "/", `http://${req.headers.host || "localhost"}`);
  const pathname = url.pathname;

  try {
    // 1. Frontend principal
    if (req.method === "GET" && (pathname === "/" || pathname === "/index.html")) {
      const htmlPath = path.join(PUBLIC_DIR, "index.html");
      const content = fs.readFileSync(htmlPath);
      res.writeHead(200, {
        "Content-Type": "text/html; charset=utf-8",
        "Cache-Control": "no-cache",
      });
      res.end(content);
      return;
    }

    // 2. Motor Python para PyScript
    if (req.method === "GET" && pathname === "/engine.py") {
      const pyPath = path.join(PUBLIC_DIR, "engine.py");
      const content = fs.readFileSync(pyPath);
      res.writeHead(200, {
        "Content-Type": "text/x-python; charset=utf-8",
        "Cache-Control": "no-cache",
      });
      res.end(content);
      return;
    }

    // 3. Recursos estáticos (estilos e imágenes en public/assets)
    if (req.method === "GET" && pathname.startsWith("/assets/")) {
      const rel = decodeURIComponent(pathname.slice("/assets/".length));
      const resolved = path.resolve(ASSETS_DIR, rel);
      const safePrefix = ASSETS_DIR + path.sep;
      if (!resolved.startsWith(safePrefix) || !fs.existsSync(resolved) || fs.statSync(resolved).isDirectory()) {
        sendJson(res, 404, { ok: false, error: "Recurso no encontrado" });
        return;
      }
      const ext = path.extname(resolved).toLowerCase();
      res.writeHead(200, {
        "Content-Type": MIME_TYPES[ext] || "application/octet-stream",
        "Cache-Control": ext === ".css" ? "no-cache" : "public, max-age=3600",
      });
      fs.createReadStream(resolved).pipe(res);
      return;
    }

    // 4. Salud del servidor
    if (req.method === "GET" && pathname === "/api/health") {
      const sq = stmtSqliteVersion.get();
      sendJson(res, 200, {
        ok: true,
        engine: "node:sqlite",
        node: process.version,
        sqlite: sq?.version || "unknown",
        online_count: sseClients.size,
        grade_config: getGradeConfig(),
        timer_config: getTimerConfig(),
      });
      return;
    }

    // 5. Stream SSE en tiempo real
    if (req.method === "GET" && pathname === "/api/events") {
      res.writeHead(200, {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
        Connection: "keep-alive",
      });
      res.write("retry: 3000\n\n");
      sseClients.add(res);
      broadcastRanking();

      req.on("close", () => {
        sseClients.delete(res);
        broadcastRanking();
      });
      return;
    }

    // 6. Consultar ranking actual
    if (req.method === "GET" && pathname === "/api/ranking") {
      sendJson(res, 200, { ok: true, ...buildRankingPayload() });
      return;
    }

    // 7. Historial completo de sesiones
    if (req.method === "GET" && pathname === "/api/history") {
      sendJson(res, 200, { ok: true, history: stmtHistory.all() });
      return;
    }

    // 8. Exportar archivo SQLite real (con checkpoint WAL)
    if (req.method === "GET" && pathname === "/api/export.sqlite") {
      db.exec("PRAGMA wal_checkpoint(TRUNCATE);");
      const bytes = fs.readFileSync(DB_FILE);
      res.writeHead(200, {
        "Content-Type": "application/x-sqlite3",
        "Content-Disposition": 'attachment; filename="python_oop_quest_compartido.sqlite"',
        "Content-Length": bytes.length,
      });
      res.end(bytes);
      return;
    }

    // 9. Crear nueva sesión de jugador
    if (req.method === "POST" && pathname === "/api/sessions") {
      const body = await readJsonBody(req);
      const jugador = sanitizePlayerName(body.jugador);
      if (jugador.length < 2) {
        sendJson(res, 400, { ok: false, error: "El nombre debe tener al menos 2 caracteres." });
        return;
      }
      const idSesion = crypto.randomUUID();
      const nowMs = Date.now();
      const fechaHora = new Date(nowMs).toISOString();
      const expiresAt = new Date(nowMs + GAME_DURATION_MS).toISOString();
      const sessionToken = crypto.randomBytes(24).toString("hex");
      const initialState = createInitialRuntimeState();
      stmtInsertSession.run(idSesion, fechaHora, jugador, sessionToken, JSON.stringify(initialState), expiresAt);
      const session = stmtGetSession.get(idSesion);
      broadcastRanking();
      sendJson(res, 201, {
        ok: true,
        session: serializePublicSession(session, true),
        ...buildRankingPayload(),
      });
      return;
    }

    // 9b. Consultar estado autoritativo de una sesión (solo lectura, para recuperación tras recarga)
    if (req.method === "GET" && pathname.startsWith("/api/sessions/")) {
      const sessionId = decodeURIComponent(pathname.slice("/api/sessions/".length));
      if (!sessionId) {
        sendJson(res, 404, { ok: false, error: "Sesión no encontrada." });
        return;
      }
      const existing = stmtGetSession.get(sessionId);
      if (!existing) {
        sendJson(res, 404, { ok: false, error: "Sesión no encontrada." });
        return;
      }
      const reqToken = String(req.headers["x-session-token"] || "");
      if (existing.session_token && reqToken !== existing.session_token) {
        sendJson(res, 403, { ok: false, error: "Token de sesión inválido o ausente." });
        return;
      }
      let sessionRow = existing;
      if (sessionRow.estado === "en_progreso" && getSessionTimeInfo(sessionRow).expired) {
        sessionRow = finalizeExpiredSession(sessionRow);
      }
      sendJson(res, 200, {
        ok: true,
        session: serializePublicSession(sessionRow, false),
        ...buildRankingPayload(),
      });
      return;
    }

    // 10. Actualizar progreso y puntaje de una sesión de forma autoritativa e idempotente
    if (req.method === "PATCH" && pathname.startsWith("/api/sessions/")) {
      const sessionId = decodeURIComponent(pathname.slice("/api/sessions/".length));
      const existing = stmtGetSession.get(sessionId);
      if (!existing) {
        sendJson(res, 404, { ok: false, error: "Sesión no encontrada." });
        return;
      }
      const reqToken = String(req.headers["x-session-token"] || "");
      if (existing.session_token && reqToken !== existing.session_token) {
        sendJson(res, 403, { ok: false, error: "Token de sesión inválido o ausente." });
        return;
      }

      const body = await readJsonBody(req);
      const action = body.action && typeof body.action === "object" ? body.action : null;

      // Caso A: Solo registro de incidencia de foco/pantalla completa
      if (action?.type === "security_violation") {
        const currentFoco = Number(existing.salidas_foco ?? 0);
        const nextFoco = Math.max(currentFoco, clampInt(body.salidas_foco, 0, 10000, currentFoco));
        stmtUpdateSecurityViolation.run(nextFoco, sessionId);
        const updated = stmtGetSession.get(sessionId);
        sendJson(res, 200, {
          ok: true,
          session: serializePublicSession(updated, false),
          ...buildRankingPayload(),
        });
        return;
      }

      // Caso F: Cierre manual por el jugador ("Terminar el Juego")
      if (action?.type === "finish") {
        if (["completado", "tiempo_agotado", "finalizado"].includes(existing.estado)) {
          sendJson(res, 200, {
            ok: true,
            finished: true,
            timed_out: existing.estado === "tiempo_agotado",
            session: serializePublicSession(existing, false),
            ...buildRankingPayload(),
          });
          return;
        }
        const finalized = finalizeSession(existing, "finalizado", body.salidas_foco);
        sendJson(res, 200, {
          ok: true,
          finished: true,
          session: serializePublicSession(finalized, false),
          ...buildRankingPayload(),
        });
        return;
      }

      // Caso T: Cierre por temporizador agotado (guarda puntaje y nota final)
      if (action?.type === "timeout") {
        if (["completado", "tiempo_agotado", "finalizado"].includes(existing.estado)) {
          sendJson(res, 200, {
            ok: true,
            timed_out: existing.estado === "tiempo_agotado",
            session: serializePublicSession(existing, false),
            ...buildRankingPayload(),
          });
          return;
        }
        const timeInfo = getSessionTimeInfo(existing);
        if (timeInfo.remaining_ms > 1500) {
          sendJson(res, 409, {
            ok: false,
            stale: true,
            error: "Aún queda tiempo disponible.",
            session: serializePublicSession(existing, false),
            ...buildRankingPayload(),
          });
          return;
        }
        const finalized = finalizeExpiredSession(existing, body.salidas_foco);
        sendJson(res, 200, {
          ok: true,
          timed_out: true,
          session: serializePublicSession(finalized, false),
          ...buildRankingPayload(),
        });
        return;
      }

      // Caso B: Acciones de juego autoritativas con secuencia optimista (CAS)
      if (!action || !["answer_correct", "answer_wrong", "hint", "advance"].includes(action.type)) {
        sendJson(res, 400, { ok: false, error: "Acción de sesión inválida." });
        return;
      }

      if (existing.estado === "tiempo_agotado") {
        sendJson(res, 409, {
          ok: false,
          stale: true,
          timed_out: true,
          error: "El tiempo de la partida ha finalizado.",
          session: serializePublicSession(existing, false),
          ...buildRankingPayload(),
        });
        return;
      }

      if (existing.estado === "en_progreso" && getSessionTimeInfo(existing).expired) {
        const finalized = finalizeExpiredSession(existing, body.salidas_foco);
        sendJson(res, 409, {
          ok: false,
          stale: true,
          timed_out: true,
          error: "El tiempo de la partida ha finalizado.",
          session: serializePublicSession(finalized, false),
          ...buildRankingPayload(),
        });
        return;
      }

      if (existing.estado === "completado" || existing.estado === "finalizado") {
        sendJson(res, 409, {
          ok: false,
          stale: true,
          finished: existing.estado === "finalizado",
          error: existing.estado === "finalizado" ? "La sesión ya finalizó." : "La sesión ya fue completada.",
          session: serializePublicSession(existing, false),
          ...buildRankingPayload(),
        });
        return;
      }

      const currentSeq = Number(existing.event_seq ?? 0);
      if (!Number.isInteger(action.expected_seq) || action.expected_seq !== currentSeq) {
        sendJson(res, 409, {
          ok: false,
          stale: true,
          error: "Estado desactualizado o acción duplicada.",
          session: serializePublicSession(existing, false),
          ...buildRankingPayload(),
        });
        return;
      }

      let nivelActual = clampInt(existing.nivel_actual, 1, 3, 1);
      const scores = {
        1: clampInt(existing.puntaje_n1, 0, LEVEL_GOAL, 0),
        2: clampInt(existing.puntaje_n2, 0, LEVEL_GOAL, 0),
        3: clampInt(existing.puntaje_n3, 0, LEVEL_GOAL, 0),
      };
      let aciertos = clampInt(existing.aciertos, 0, 10000, 0);
      let errores = clampInt(existing.errores, 0, 10000, 0);
      let pistasUsadas = clampInt(existing.pistas_usadas, 0, 10000, 0);
      let estado = existing.estado === "completado" ? "completado" : "en_progreso";
      const state = parseRuntimeState(existing.runtime_state, nivelActual);
      const expectedChallengeId = state.active_challenge_id || LEVEL_ORDER[nivelActual][state.cursors[nivelActual] || 0];
      const seenSet = new Set(state.seen_ids || []);
      if (expectedChallengeId && CHALLENGE_META.has(expectedChallengeId) && !seenSet.has(expectedChallengeId)) {
        seenSet.add(expectedChallengeId);
        state.seen_ids.push(expectedChallengeId);
      }
      let levelChanged = false;
      let exhausted = false;

      if (action.type === "answer_correct") {
        const meta = CHALLENGE_META.get(expectedChallengeId);
        if (state.solved_current || action.challenge_id !== expectedChallengeId || !meta || meta.level !== nivelActual) {
          sendJson(res, 409, {
            ok: false,
            stale: true,
            error: "Este reto ya fue evaluado o no coincide con el reto activo.",
            session: serializePublicSession(existing, false),
            ...buildRankingPayload(),
          });
          return;
        }
        scores[nivelActual] = Math.min(LEVEL_GOAL, scores[nivelActual] + meta.points);
        aciertos += 1;
        state.solved_current = true;
        state.streak_no_hint = state.hint_used_current ? 0 : (state.streak_no_hint || 0) + 1;

        if (scores[nivelActual] >= LEVEL_GOAL) {
          if (nivelActual < 3) {
            nivelActual += 1;
            levelChanged = true;
          } else {
            estado = "completado";
          }
        }
      } else if (action.type === "answer_wrong") {
        if (state.solved_current || action.challenge_id !== expectedChallengeId) {
          sendJson(res, 409, {
            ok: false,
            stale: true,
            error: "Este reto ya fue resuelto o no coincide con el reto activo.",
            session: serializePublicSession(existing, false),
            ...buildRankingPayload(),
          });
          return;
        }
        scores[nivelActual] = Math.max(0, scores[nivelActual] - ERROR_PENALTY);
        errores += 1;
        state.streak_no_hint = 0;
      } else if (action.type === "hint") {
        if (state.solved_current || state.hint_used_current || action.challenge_id !== expectedChallengeId) {
          sendJson(res, 409, {
            ok: false,
            stale: true,
            error: "La pista ya fue solicitada o el reto ya fue resuelto.",
            session: serializePublicSession(existing, false),
            ...buildRankingPayload(),
          });
          return;
        }
        scores[nivelActual] = Math.max(0, scores[nivelActual] - HINT_PENALTY);
        pistasUsadas += 1;
        state.hint_used_current = true;
        state.streak_no_hint = 0;
      } else if (action.type === "advance") {
        if (!state.solved_current) {
          state.streak_no_hint = 0;
        }
        state.solved_current = false;
        state.hint_used_current = false;
        const next = findNextUnseenChallenge(seenSet, nivelActual);
        if (next) {
          if (next.level !== nivelActual) {
            nivelActual = next.level;
            levelChanged = true;
          }
          state.cursors[nivelActual] = next.index;
          state.active_challenge_id = next.id;
          seenSet.add(next.id);
          state.seen_ids.push(next.id);
          state.exhausted = false;
        } else {
          estado = "finalizado";
          state.active_challenge_id = "";
          state.exhausted = true;
          exhausted = true;
        }
      }

      const total = scores[1] + scores[2] + scores[3];
      const notaChile = calcularNotaChile(total);
      const currentFoco = Number(existing.salidas_foco ?? 0);
      const salidasFoco = Math.max(currentFoco, clampInt(body.salidas_foco, 0, 10000, currentFoco));

      const updateRes = stmtUpdateSessionAtomic.run(
        nivelActual,
        total,
        notaChile,
        scores[1],
        scores[2],
        scores[3],
        aciertos,
        errores,
        pistasUsadas,
        salidasFoco,
        estado,
        JSON.stringify(state),
        sessionId,
        currentSeq
      );

      if (updateRes.changes !== 1) {
        const latest = stmtGetSession.get(sessionId);
        sendJson(res, 409, {
          ok: false,
          stale: true,
          error: "Conflicto de concurrencia al actualizar la sesión.",
          session: serializePublicSession(latest, false),
          ...buildRankingPayload(),
        });
        return;
      }

      const updated = stmtGetSession.get(sessionId);
      if (action.type !== "advance" || levelChanged || exhausted) {
        broadcastRanking();
      }
      sendJson(res, 200, {
        ok: true,
        ...(exhausted ? { exhausted: true, finished: true } : {}),
        session: serializePublicSession(updated, false),
        ...buildRankingPayload(),
      });
      return;
    }

    // 11. Reinicio de base de datos deshabilitado para jugadores
    if (req.method === "DELETE" && pathname === "/api/sessions") {
      sendJson(res, 403, {
        ok: false,
        error: "Los jugadores no tienen permiso para reiniciar la base de datos.",
      });
      return;
    }

    sendJson(res, 404, { ok: false, error: "Ruta no encontrada" });
  } catch (err) {
    console.error("[ServerError]", err);
    sendJson(res, 500, { ok: false, error: err?.message || "Error interno del servidor" });
  }
});

function getLocalLanUrls(port) {
  const urls = [];
  const nets = os.networkInterfaces();
  for (const entries of Object.values(nets)) {
    if (!entries) continue;
    for (const info of entries) {
      if (info.family === "IPv4" && !info.internal) {
        urls.push(`http://${info.address}:${port}`);
      }
    }
  }
  return urls;
}

server.listen(PORT, HOST, () => {
  console.log(`PyMon OOP Quest Multiusuario escuchando en http://localhost:${PORT}`);
  for (const lanUrl of getLocalLanUrls(PORT)) {
    console.log(`  Red local (LAN): ${lanUrl}`);
  }
  console.log(`  Base de datos SQLite: ${DB_FILE}`);
  console.log(`  Nota Chile nominal: máx ${GRADE_MAX_SCORE} pts · corte ${Math.round(GRADE_MAX_SCORE * GRADE_EXIGENCIA)} pts (${Math.round(GRADE_EXIGENCIA * 100)}%)`);
  console.log(`  Duración máxima de partida: ${GAME_DURATION_MINUTES} min`);
});
