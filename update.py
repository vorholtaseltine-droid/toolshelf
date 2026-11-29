#!/usr/bin/env python3
"""Weekly refresh for the toolshelf page: star counts + history, plus new-repo discovery.
Edit data.json "items" to add or remove tracked repos. GITHUB_TOKEN (optional) raises API limits."""
import json, os, re, time, datetime, urllib.request, urllib.parse, urllib.error

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data.json")
def _load_token():
    # Return GITHUB_TOKEN from env, else from .env beside this file.
    # Only the GITHUB_TOKEN= line is read; whitespace/quotes stripped.
    # The token value is never printed or logged.
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ.get("GITHUB_TOKEN")
    try:
        with open(os.path.join(BASE, ".env")) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == "GITHUB_TOKEN":
                    return v.strip().strip(chr(34)).strip(chr(39)) or None
    except OSError:
        return None
    return None


TOKEN = _load_token()
TOPICS = [("claude-code-plugin","dev"),("agent-skills","dev"),("claude-skills","dev"),("blender-mcp","blender"),("blender-ai","blender")]
GL_TOPICS = [("claude-code","dev"),("agent-skills","dev"),("blender-mcp","blender")]
NPM_QUERIES = [("keywords:claude-code-plugin","dev"),("keywords:agent-skills","dev"),("blender mcp","blender")]
MCP_TERMS = [("blender","blender"),("skills","dev"),("claude code","dev")]
MIN_STARS, MIN_GL_STARS, MIN_NPM_WEEKLY = 30, 5, 50
MAX_CAND, ACTIVE_DAYS, MIN_AGE_DAYS, KEEP_DAYS = 30, 90, 30, 28
BAD = re.compile(r"airdrop|crypto|wallet|nft|casino|betting|keygen|cracked|stealer|free api key|jailbreak", re.I)

SEED = [
 {"n":"wshobson/agents","cat":"dev","m":"stack","cost":"free","d":"94 个插件、185 个 skill，覆盖 Python/JS 开发、代码审查、测试和安全，一份源码适配 Claude Code、Codex、Cursor 等。"},
 {"n":"addyosmani/agent-skills","cat":"dev","m":"bars","cost":"free","d":"25 个工程流程 skill：写规格、拆任务、TDD、评审、上线，附 9 个斜杠命令。"},
 {"n":"anthropics/skills","cat":"dev","m":"grid","cost":"free","d":"Anthropic 官方 skill 示例，含 docx、pdf、pptx、xlsx 文档 skill 与 skill 规范、模板。"},
 {"n":"thedotmack/claude-mem","cat":"dev","m":"rings","cost":"opt","d":"让 Agent 跨会话记住做过的事，自动压缩并在下次会话注入相关上下文。托管版有 30 天试用。"},
 {"n":"tt-a1i/archify","cat":"dev","m":"nodes","cost":"free","d":"把代码库或一句描述变成可交互的架构图，输出单个 HTML 文件，方便分享。"},
 {"n":"ahujasid/mcp-for-blender","cat":"blender","m":"cube","cost":"opt","d":"最热门的 Blender MCP：让 AI 建模、上材质、跑 Python、调用 Poly Haven 与 Sketchfab 资源。AI 生成 3D 模型的 Premium 为付费。"},
 {"n":"HoldMyBeer-gg/blenderwright","cat":"blender","m":"wave","cost":"free","d":"276 个工具的 Blender MCP 服务器，含网格质量检查和专家提示，无遥测，仅支持 Blender 5.2 LTS。"},
 {"n":"elithril/blender-kiln","cat":"blender","m":"cube","cost":"opt","d":"Claude Code 插件：描述物体或给一张照片，就在 Blender 里做出可用于游戏、网页、AR 或 3D 打印的模型。需要 Claude 订阅或 API Key。"},
 {"n":"arjun988/blender-skills","cat":"blender","m":"grid","cost":"free","d":"94 个 Blender 专项 skill，从建模、UV、绑定到游戏引擎导出，由 blender-director 统一调度。"},
 {"n":"RobLe3/cc-blender-skill","cat":"blender","m":"stack","cost":"free","d":"30 个可串联的 Blender skill，用自然语言完成建模到渲染，支持按参考图重建，兼容官方与社区 MCP。"},
 {"n":"youichi-uda/blender-mcp-pro","cat":"blender","m":"bars","cost":"paid","d":"120 多个工具的 Blender MCP，含几何节点、绑定、批量渲染。一次性 15 美元，或每月 5 美元。"},
 {"n":"showheyohtaki/motion-prompt","cat":"design","m":"wave","cost":"free","d":"144 个动效、镜头、UI 效果的命名库，每个都有动态样例和可复制的提示词，可装成 Agent skill。"},
]

def api(path, use_token=True):
    global TOKEN
    h = {"User-Agent": "toolshelf-updater", "Accept": "application/vnd.github+json"}
    if TOKEN and use_token: h["Authorization"] = "Bearer " + TOKEN
    try:
        with urllib.request.urlopen(urllib.request.Request("https://api.github.com" + path, headers=h), timeout=25) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 401 and TOKEN and use_token:  # bad/expired token: fall back to unauthenticated
            log("GITHUB_TOKEN rejected by GitHub (401); continuing without it")
            TOKEN = None
            return api(path, False)
        raise

def log(msg):
    line = datetime.datetime.now().isoformat(timespec="seconds") + " " + msg
    print(line)
    with open(os.path.join(BASE, "update.log"), "a") as f: f.write(line + "\n")

def clean(s, n=200):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", s or "").strip()[:n]

def age_days(iso):
    d = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return (datetime.datetime.now(datetime.timezone.utc) - d).days

def norm(u):
    u = (u or "").strip().lower().replace("git+", "").replace("git://", "https://").replace("ssh://git@", "https://")
    return u.rstrip("/").removesuffix(".git")

def getj(url):
    req = urllib.request.Request(url, headers={"User-Agent": "toolshelf-updater", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)

def gh_vet(r):
    """Return a Chinese checklist string if the GitHub repo passes basic safety/quality checks, else None."""
    lic = (r.get("license") or {}).get("spdx_id")
    text = (r.get("full_name") or "") + " " + (r.get("description") or "")
    if r.get("fork") or r.get("archived") or not lic or lic == "NOASSERTION": return None
    if r["stargazers_count"] < MIN_STARS or BAD.search(text): return None
    if age_days(r["created_at"]) < MIN_AGE_DAYS or age_days(r["pushed_at"]) > ACTIVE_DAYS: return None
    return "已核对：开源许可证 %s；创建满 %d 天；%d 天内有更新；非 fork、未归档" % (lic, MIN_AGE_DAYS, ACTIVE_DAYS)

def gh_search(q):
    url = "/search/repositories?" + urllib.parse.urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": 10})
    try:
        return api(url)
    except urllib.error.HTTPError as e:
        if e.code not in (403, 429): raise
        time.sleep(65)
        return api(url)

def gh_entry(r, cat, src, why, today):
    return {"n": r["full_name"], "u": r["html_url"], "cat": cat, "stars": r["stargazers_count"], "d": clean(r.get("description")),
            "first_seen": today, "last_seen": today, "cost": "unk", "src": src, "why": why}

def disc_github(add, today):
    since90 = (datetime.date.today() - datetime.timedelta(days=ACTIVE_DAYS)).isoformat()
    since120 = (datetime.date.today() - datetime.timedelta(days=120)).isoformat()
    for topic, cat in TOPICS:
        for extra in ("", " created:>=" + since120):   # all-time popular, then recently created and rising
            res = gh_search("topic:%s archived:false fork:false stars:>=%d pushed:>=%s%s" % (topic, MIN_STARS, since90, extra))
            for r in res.get("items", []):
                why = gh_vet(r)
                if why: add(gh_entry(r, cat, "github", why, today))
            time.sleep(3)

def disc_gitlab(add, today):
    for topic, cat in GL_TOPICS:
        res = getj("https://gitlab.com/api/v4/projects?" + urllib.parse.urlencode({"topic": topic, "order_by": "star_count", "sort": "desc", "per_page": 10, "archived": "false", "license": "true"}))
        for r in res:
            lic = (r.get("license") or {}).get("nickname")
            if not lic or r["star_count"] < MIN_GL_STARS or BAD.search(r["path_with_namespace"] + " " + (r.get("description") or "")): continue
            if age_days(r["created_at"]) < MIN_AGE_DAYS or age_days(r["last_activity_at"]) > ACTIVE_DAYS: continue
            add({"n": r["path_with_namespace"], "u": r["web_url"], "cat": cat, "stars": r["star_count"], "d": clean(r.get("description")), "first_seen": today, "last_seen": today,
                 "cost": "unk", "src": "gitlab", "why": "已核对：开源许可证 %s；创建满 %d 天；%d 天内有更新；未归档" % (lic, MIN_AGE_DAYS, ACTIVE_DAYS)})
        time.sleep(1)

def disc_mcp(add, today, tracked):
    seen, calls = set(), 0
    for term, cat in MCP_TERMS:
        res = getj("https://registry.modelcontextprotocol.io/v0/servers?" + urllib.parse.urlencode({"search": term, "limit": 30}))
        for it in res.get("servers", []):
            sv = it["server"]
            if (it.get("_meta", {}).get("io.modelcontextprotocol.registry/official", {}).get("status")) != "active": continue
            u = norm((sv.get("repository") or {}).get("url"))
            m = re.match(r"https://github\.com/([^/]+/[^/]+)$", u)
            if not m or u in seen or u in tracked or calls >= 25: continue   # only repos we can vet on GitHub
            seen.add(u); calls += 1
            try:
                r = api("/repos/" + m.group(1))
            except Exception:
                continue
            why = gh_vet(r)
            if why: add(gh_entry(r, cat, "mcp", "MCP 官方注册表收录。" + why, today))
            time.sleep(0.3)

def disc_npm(add, today):
    for qry, cat in NPM_QUERIES:
        res = getj("https://registry.npmjs.org/-/v1/search?" + urllib.parse.urlencode({"text": qry, "size": 15}))
        for o in res.get("objects", []):
            p, wk = o["package"], o["downloads"]["weekly"]
            repo = norm((p.get("links") or {}).get("repository"))
            text = p["name"] + " " + (p.get("description") or "")
            if wk < MIN_NPM_WEEKLY or not p.get("license") and not o.get("license") or not repo or BAD.search(text): continue
            if age_days(p["date"]) > 120: continue
            if cat == "blender" and "blender" not in (text + " ".join(p.get("keywords") or [])).lower(): continue
            add({"n": p["name"], "u": repo if repo.startswith("https://") else "https://www.npmjs.com/package/" + p["name"], "cat": cat, "stars": None,
                 "metric": "每周下载 %d" % wk, "d": clean(p.get("description")), "first_seen": today, "last_seen": today, "cost": "unk", "src": "npm",
                 "why": "已核对：有仓库链接；每周下载 %d；120 天内有发布；声明了开源许可证（npm 上的包未逐个审计）" % wk})
        time.sleep(1)

def main():
    if os.path.exists(DATA):
        data = json.load(open(DATA))
    else:
        data = {"items": [dict(i, u="https://github.com/" + i["n"], history=[]) for i in SEED], "candidates": []}
    today = datetime.date.today().isoformat()
    errors, tracked = [], set()
    for it in data["items"]:
        repo = it["u"].replace("https://github.com/", "").strip("/")
        tracked.add(norm(it["u"]))
        try:
            r = api("/repos/" + repo)
            it["stars"], it["pushed"], it["archived"] = r["stargazers_count"], r["pushed_at"][:10], r["archived"]
            h = it.setdefault("history", [])
            if h and h[-1][0] == today: h[-1][1] = r["stargazers_count"]
            else: h.append([today, r["stargazers_count"]])
        except Exception as e:
            errors.append(repo + ": " + str(e))
        time.sleep(0.3)
    cands = {}
    for c in data.get("candidates", []):
        if not c.get("why"): continue   # drop entries found before vetting existed
        c.setdefault("src", "github"); c.setdefault("last_seen", c.get("first_seen", today))
        cands[norm(c["u"])] = c
    def add(e):
        k = norm(e["u"])
        if k in tracked: return
        if k in cands:
            old = cands[k]; e["first_seen"] = old.get("first_seen", today)
        cands[k] = e
    for name, fn in (("github", lambda: disc_github(add, today)), ("gitlab", lambda: disc_gitlab(add, today)),
                     ("mcp", lambda: disc_mcp(add, today, tracked)), ("npm", lambda: disc_npm(add, today))):
        try: fn()
        except Exception as e: errors.append("discover " + name + ": " + str(e))
    keep = [c for c in cands.values() if age_days(c["last_seen"] + "T00:00:00Z") <= KEEP_DAYS]
    quota, out = {"dev": 18, "blender": 12}, []
    for c in sorted(keep, key=lambda c: (c["first_seen"], c.get("stars") or 0), reverse=True):
        if quota.get(c["cat"], 4) > 0: quota[c["cat"]] = quota.get(c["cat"], 4) - 1; out.append(c)   # per-category cap so Blender isn't crowded out
    data["candidates"] = out[:MAX_CAND]
    data["updated"], data["errors"] = today, errors
    tmp = DATA + ".tmp"
    json.dump(data, open(tmp, "w"), ensure_ascii=False, indent=1)
    os.replace(tmp, DATA)
    log("ok items=%d candidates=%d errors=%d token=%s" % (len(data["items"]), len(data["candidates"]), len(errors), "yes" if TOKEN else "no"))

if __name__ == "__main__":
    main()
