#!/usr/bin/env python3
"""
CAR-BTI 自動検証ハーネス（v5.3 拡散機能①②＋セキュリティ/プライバシー・ラチェット強化版）
GitHubへ公開する前に必ず実行し、全項目PASSを確認します。
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BGS = ["highway", "city", "nature", "touge", "garage"]
TYPES = [
    "FCSR", "FCSL", "FCIR", "FCIL",
    "FOSR", "FOSL", "FOIR", "FOIL",
    "ACSR", "ACSL", "ACIR", "ACIL",
    "AOSR", "AOSL", "AOIR", "AOIL",
]
FORBIDDEN_TRADEMARKS = [
    "ロードスター", "アルヴェル", "ステップワゴン", "デリカ", "スイスポ", "ヤリス",
    "N-BOX", "ハスラー", "ジムニー", "テスラ", "BYD", "F1", "WRC",
    "トヨタ", "ホンダ", "日産", "スバル", "マツダ", "スズキ", "ダイハツ",
    "ポルシェ", "フェラーリ", "ランボルギーニ", "ベンツ", "BMW",
]

errors = []


def x_weight(s):
    w = 0
    for ch in s:
        if ch == "\n":
            w += 1
        elif 0x20 <= ord(ch) <= 0x7E:
            w += 1
        else:
            w += 2
    return w


def check_text_guards(label, content):
    if re.search(r"mbti", content, flags=re.IGNORECASE):
        errors.append(f"{label} に登録商標表記 'MBTI' が残っています")
    stray_os = re.findall(r"(?<![A-Za-z])OS(?![A-Za-z])", content)
    if stray_os:
        errors.append(f"{label} に禁止表記 'OS' が残っています: {len(stray_os)} 箇所")
    stray_ff = re.findall(r"(?<![A-Za-z0-9#])FF(?![A-Za-z0-9])", content)
    if stray_ff:
        errors.append(f"{label} に前輪駆動と紛らわしい単独 'FF' が残っています: {len(stray_ff)} 箇所")
    for tm in FORBIDDEN_TRADEMARKS:
        pat = rf"(?<![A-Za-z0-9#]){re.escape(tm)}(?![A-Za-z0-9])" if tm.isascii() else re.escape(tm)
        if re.search(pat, content, flags=0 if tm.isascii() else re.IGNORECASE):
            errors.append(f"{label} に実在車名・ブランド商標 '{tm}' が残っています")


# 1. Config check
cfg_path = os.path.join(ROOT, "site_config.json")
if not os.path.exists(cfg_path):
    errors.append("site_config.json がありません")
    site_url = ""
else:
    with open(cfg_path, "r", encoding="utf-8") as f:
        site_url = json.load(f).get("site_url", "").strip().rstrip("/")
    if not site_url.startswith("https://") or "YOUR-GITHUB-ID" in site_url:
        errors.append(f"site_config.json の site_url が未設定です: {site_url}")

# 2. Root assets & legal/provenance check
for fn in ["index.html", "ogp.jpg", "favicon.svg", "apple-touch-icon.png", "icon-512.png", "manifest.json", "sitemap.xml", "robots.txt", "CNAME", "privacy.html", "terms.html", "ASSETS_PROVENANCE.md"]:
    p = os.path.join(ROOT, fn)
    if not os.path.exists(p):
        errors.append(f"必須ファイル不足: {fn}")
if os.path.exists(os.path.join(ROOT, "ogp.jpg")) and os.path.getsize(os.path.join(ROOT, "ogp.jpg")) < 10000:
    errors.append("ルート ogp.jpg が破損しています")

# Guard check on static text/build files
for rel in ["manifest.json", "config/asp-offers.json", "scripts/build_ogp.py", "scripts/render_ogp.swift", "privacy.html", "terms.html", "ASSETS_PROVENANCE.md"]:
    p = os.path.join(ROOT, rel)
    if os.path.exists(p):
        check_text_guards(rel, open(p, encoding="utf-8").read())

# Guard check on ASP offer config (prevent unapproved cross-site ASP link reuse)
asp_cfg_path = os.path.join(ROOT, "config", "asp-offers.json")
if not os.path.exists(asp_cfg_path):
    errors.append("config/asp-offers.json がありません")
else:
    asp_cfg = json.load(open(asp_cfg_path, encoding="utf-8"))
    for o in asp_cfg.get("offers", []):
        aff = (o.get("affiliateUrl") or "").strip()
        if aff and not (o.get("status") == "approved" and o.get("mediaVerified") is True):
            errors.append(f"config/asp-offers.json の未承認案件にアフィリエイトURLが入っています: {o.get('id')}")
        for bad_asp in ["af.moshimo.com", "3793061", "3794099", "a26120895459"]:
            if bad_asp in aff:
                errors.append(f"config/asp-offers.json に他サイト用ASPIDの混入疑い: {bad_asp}")

if os.path.exists(os.path.join(ROOT, "privacy.html")):
    priv = open(os.path.join(ROOT, "privacy.html"), encoding="utf-8").read()
    if "グループ診断" not in priv or "フラグメント" not in priv or "非送信" not in priv:
        errors.append("privacy.html にグループ診断の#フラグメント・GA4非送信規定が反映されていません")

if os.path.exists(os.path.join(ROOT, "terms.html")):
    trm = open(os.path.join(ROOT, "terms.html"), encoding="utf-8").read()
    if "グループ診断の共有URL" not in trm or "265点" not in trm:
        errors.append("terms.html にグループ禁止事項・OGP 265点記載が反映されていません")

if os.path.exists(os.path.join(ROOT, "sitemap.xml")):
    sm = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()
    for forbidden_seg in ["/share/", "/vs/", "/mate/", "/g/"]:
        if forbidden_seg in sm:
            errors.append(f"sitemap.xml に noindex 用URL ({forbidden_seg}) が混入しています")

# 3. Read index.html & extract SSOT catalog + JS checks
idx_path = os.path.join(ROOT, "index.html")
cars = []
catalog = {}
html = ""
if os.path.exists(idx_path):
    with open(idx_path, "r", encoding="utf-8") as f:
        html = f.read()
    m = re.search(r'<script id="carbti-catalog" type="application/json">\s*(.*?)\s*</script>', html, flags=re.DOTALL)
    if not m:
        errors.append("index.html に #carbti-catalog JSON が見つかりません")
    else:
        catalog = json.loads(m.group(1))
        cars = [c["id"] for c in catalog.get("CARS", [])]

    if f'content="{site_url}/ogp.jpg' not in html:
        errors.append("index.html の og:image が完全URLになっていません")
    if f'const SITE_URL = "{site_url}";' not in html:
        errors.append("index.html の SITE_URL が site_config.json と一致しません")
    if "Q 01 / 28" not in html or "28問" not in html:
        errors.append("index.html の質問数表記(28問)が統一されていません")
    if "個人事業・代表：leftover-product" in html:
        errors.append("index.html に旧運営主体表記 '個人事業・代表：leftover-product' が残っています")
    if "page_location:location.origin+location.pathname" not in html:
        errors.append("index.html のGA4タグでクエリ除去(page_location)が設定されていません")
    if "自社姉妹ツール" not in html:
        errors.append("index.html の自社サイト送客枠に誠実表記（自社姉妹ツール）がありません")
    check_text_guards("index.html", html)

    scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
    if scripts:
        app_js = max(scripts, key=len)
        js_tmp = "/tmp/carbti_verify_app.js"
        with open(js_tmp, "w", encoding="utf-8") as f:
            f.write(app_js)
        res = subprocess.run(["node", "--check", js_tmp], capture_output=True, text=True)
        if res.returncode != 0:
            errors.append(f"index.html のJS構文エラー: {res.stderr.strip()}")

        # Static PII guard on trackEvent calls
        te_calls = re.findall(r"trackEvent\([^)]*\)", app_js, flags=re.DOTALL)
        for call in te_calls:
            for pii_tok in ["customNickname", "customCarName", "gname", ".name", "rawHash", "rawToken", ".gid"]:
                if pii_tok in call:
                    errors.append(f"trackEvent 呼び出しにPII/自由入力の疑い ({pii_tok}): {call}")

        smoke_js = f"""
const fs = require('fs');
const vm = require('vm');
let code = fs.readFileSync('{js_tmp}', 'utf8').replace(/window\\.addEventListener[\\s\\S]*$/, '');
code += `
;globalThis.__v = {{
  QUESTIONS, TYPES, CARS, SHARE_SUMMARIES, GROUP_ROLES, state,
  computeResult, compatScore, getCompat, startNewQuiz,
  sanitizeGroupText, encodeGroupPayload, decodeGroupPayload,
  extractGroupTokenFromUrl, buildGroupRelayUrl, mergeGroupMembers, analyzeGroup,
  getDefaultMateTone, buildMatePostText
}};`;
const el = () => ({{ style:{{setProperty(){{}}}}, classList:{{add(){{}},remove(){{}},toggle(){{}}}}, innerHTML:'', textContent:'' }});
const ctx = {{ console, Math, JSON, String, Number, Array, Object, Set, Uint8Array, TextEncoder, TextDecoder, btoa, atob, URLSearchParams, encodeURIComponent, Date,
  localStorage: {{getItem:()=>null,setItem(){{}}}},
  document: {{ getElementById: (id) => id === 'carbti-catalog' ? {{ textContent: {json.dumps(json.dumps(catalog, ensure_ascii=False))} }} : el(), querySelectorAll: ()=>[], createElement: el, addEventListener(){{}} }},
  window: {{ scrollTo(){{}}, addEventListener(){{}} }}, location: {{ hash:'', search:'', origin:'{site_url}', pathname:'/' }}, history: {{ replaceState(){{}} }}, navigator: {{}}, setTimeout, clearTimeout }};
vm.createContext(ctx); vm.runInContext(code, ctx);
const v = ctx.__v;
if (v.QUESTIONS.length !== 28) throw new Error('QUESTIONS length != 28: ' + v.QUESTIONS.length);
for (const ax of ['FA','CO','SI','RL']) {{
  const qs = v.QUESTIONS.filter(q => q.axis === ax);
  if (qs.filter(q=>q.dir>0).length !== 3 || qs.filter(q=>q.dir<0).length !== 3) throw new Error('Axis imbalance ' + ax);
}}
for (const c of Object.keys(v.TYPES)) {{
  const g = v.getCompat(c);
  if (v.compatScore(c, g.best) <= v.compatScore(c, g.rival) || v.compatScore(c, g.rival) <= v.compatScore(c, g.enemy)) throw new Error('Compat order broken ' + c);
  if (!v.GROUP_ROLES[c] || !v.GROUP_ROLES[c].role) throw new Error('Missing GROUP_ROLES ' + c);
}}

// Group codec worst-case 8 members URL length & roundtrip
const maxGroup = {{
  gid: 'Ab34Xy78',
  name: '週末関東ドライブ最高峰十五文字組',
  members: Object.keys(v.TYPES).slice(0, 8).map((tc, i) => ({{ t: tc, c: v.CARS[i % v.CARS.length].id, n: 'あだ名八文字' + (i + 1) + '号' }}))
}};
const relayUrl = v.buildGroupRelayUrl(maxGroup);
if (relayUrl.length >= 600) throw new Error('Group relay URL too long: ' + relayUrl.length);
const tok = v.extractGroupTokenFromUrl(relayUrl);
const decoded = v.decodeGroupPayload(tok);
if (!decoded || decoded.members.length !== 8 || decoded.gid !== maxGroup.gid) throw new Error('Group roundtrip mismatch');
if (decoded.members[0].n !== 'あだ名八文字1号') throw new Error('Member name roundtrip mismatch: ' + decoded.members[0].n);

// Sanitize & security reject tests
const dirty = v.sanitizeGroupText('  \\x07\\u202E<img src=x>テストテスト ', 8);
if (dirty.includes('\\x07') || dirty.includes('\\u202E') || Array.from(dirty).length > 8) throw new Error('Sanitize failed: ' + dirty);
if (v.decodeGroupPayload('v1.invalid!!') !== null) throw new Error('Invalid base64 accepted');
if (v.decodeGroupPayload('v1.' + 'a'.repeat(2100)) !== null) throw new Error('Oversized payload accepted');
const protoGroup = {{ gid: 'goodId12', name: 'ok', members: [{{ t: '__proto__', c: 'unknown', n: 'test' }}] }};
// Verify bad type encoded manually is discarded
const badEnc = v.encodeGroupPayload({{ gid: 'bad!', name: 'x', members: [{{ t:'FCSR', c:'coupe', n:'a' }}] }});
if (badEnc !== '') throw new Error('Invalid gid encoded');

// Merge deduplication & anonymous twin preservation + 8-member clamp
const branchA = [{{ t:'FCSR', c:'coupe', n:'' }}, {{ t:'FCSL', c:'kei', n:'B' }}];
const branchB = [{{ t:'FCSR', c:'coupe', n:'' }}, {{ t:'FCSR', c:'coupe', n:'' }}, {{ t:'AOIL', c:'classic', n:'D' }}];
const merged = v.mergeGroupMembers(branchA, branchB);
if (merged.length !== 4) throw new Error('Branch merge count unexpected: ' + merged.length);
const huge = v.mergeGroupMembers(Array(6).fill({{t:'FCSR',c:'coupe',n:'A'}}), Array(6).fill({{t:'FOSR',c:'open',n:'B'}}));
if (huge.length !== 8) throw new Error('Merge clamp to 8 failed: ' + huge.length);

// Group analysis & Mate tones
for (const cnt of [1, 2, 3, 8]) {{
  const resG = v.analyzeGroup(maxGroup.members.slice(0, cnt));
  if (!resG.title || !resG.titlePlain) throw new Error('analyzeGroup empty ' + cnt);
}}
if (v.getDefaultMateTone('FCSR', 'true_solo') !== 'quiet') throw new Error('Solo default tone mismatch');
if (v.getDefaultMateTone('FCIR', 'extrovert') !== 'quiet') throw new Error('I-type default tone mismatch');
if (v.getDefaultMateTone('FCSR', 'extrovert') !== 'check') throw new Error('S-type default tone mismatch');

// Check all 16 x 3 mate post texts + worst group X post in JS too
const outPosts = {{ mate: [], groupMax: '' }};
for (const tc of Object.keys(v.TYPES)) {{
  for (const tn of ['check', 'reverse', 'quiet']) {{
    outPosts.mate.push({{ tc, tn, text: v.buildMatePostText(tc, tn) }});
  }}
}}
const gInfo8 = v.analyzeGroup(maxGroup.members);
outPosts.groupMax = `【CAR-BTI グループ診断】8人編成の称号は「${{gInfo8.titlePlain}}」（平均相性100%）！\\nメンバー：${{Object.keys(v.TYPES).slice(0,8).join('・')}}\\n#CARBTI #車好き診断`;
console.log('POSTS_JSON:' + JSON.stringify(outPosts));
console.log('NODE_SMOKE_OK');
"""
        sres = subprocess.run(["node", "-e", smoke_js], capture_output=True, text=True)
        if sres.returncode != 0 or "NODE_SMOKE_OK" not in sres.stdout:
            errors.append(f"JS自動スモークテスト失敗: {sres.stderr.strip()} {sres.stdout.strip()}")
        else:
            m_posts = re.search(r"POSTS_JSON:(.*)", sres.stdout)
            if m_posts:
                posts_obj = json.loads(m_posts.group(1))
                for item in posts_obj["mate"]:
                    wt_m = x_weight(item["text"]) + 24
                    if wt_m > 280:
                        errors.append(f"mate投稿文 ({item['tc']}/{item['tn']}) が280制限超過 ({wt_m}/280)")
                    check_text_guards(f"mate投稿文({item['tc']}/{item['tn']})", item["text"])
                wt_g = x_weight(posts_obj["groupMax"]) + 24
                if wt_g > 280:
                    errors.append(f"グループX投稿文が280制限超過 ({wt_g}/280)")
                check_text_guards("グループX投稿文", posts_obj["groupMax"])

# 4. Car illustrations check (13 cars x 5 bgs = 65)
missing_imgs = []
for c in cars:
    for b in BGS:
        p = os.path.join(ROOT, "images", f"{c}_{b}.jpg")
        if not os.path.exists(p) or os.path.getsize(p) < 10000:
            missing_imgs.append(f"images/{c}_{b}.jpg")
if missing_imgs:
    errors.append(f"不足・破損している車両画像が {len(missing_imgs)} 枚あります: {missing_imgs[:5]}")

# 5. Check all 16 types, 208 type_car, 16 vs, 16 mate, 8 group, 16 SEO pages & X lengths
types_data = catalog.get("TYPES", {})
summaries_data = catalog.get("SHARE_SUMMARIES", {})
for t in TYPES:
    t_obj = types_data.get(t, {})
    jp_name = t_obj.get("name", "")
    if jp_name and jp_name not in (t_obj.get("longDesc") or [""])[0]:
        errors.append(f"{t} の longDesc[0] に新タイプ名が反映されていません")

    worst_tweet = f"私は【{t}：{jp_name}】\n{summaries_data.get(t, '')}\n🚗軽自動車・K-CAR／人見知り歓迎\n#CARBTI #車好き診断"
    wt = x_weight(worst_tweet) + 24
    if wt > 280:
        errors.append(f"{t} のXシェア文面が280文字制限を超えています ({wt}/280)")

    for p, desc in [
        (os.path.join(ROOT, "ogp", f"{t}.jpg"), f"ogp/{t}.jpg"),
        (os.path.join(ROOT, "ogp", f"vs_{t}.jpg"), f"ogp/vs_{t}.jpg"),
        (os.path.join(ROOT, "ogp", f"mate_{t}.jpg"), f"ogp/mate_{t}.jpg"),
    ]:
        if not os.path.exists(p) or os.path.getsize(p) < 10000:
            errors.append(f"OGP画像不足/破損: {desc}")

    sh_p = os.path.join(ROOT, "share", f"{t}.html")
    if not os.path.exists(sh_p):
        errors.append(f"シェアページ不足: share/{t}.html")
    else:
        sh = open(sh_p, encoding="utf-8").read()
        if f'content="{site_url}/ogp/{t}.jpg' not in sh or jp_name not in sh or 'noindex' not in sh or f'&from=share&vs={t}' not in sh:
            errors.append(f"share/{t}.html のURL・noindex・from=share設定が未同期です")
        check_text_guards(f"share/{t}.html", sh)

    vs_p = os.path.join(ROOT, "vs", f"{t}.html")
    if not os.path.exists(vs_p):
        errors.append(f"相性招待ページ不足: vs/{t}.html")
    else:
        vs_h = open(vs_p, encoding="utf-8").read()
        if f'content="{site_url}/ogp/vs_{t}.jpg' not in vs_h or jp_name not in vs_h or 'noindex' not in vs_h:
            errors.append(f"vs/{t}.html のOGP・noindex・タイプ名が未同期です")
        check_text_guards(f"vs/{t}.html", vs_h)

    mt_p = os.path.join(ROOT, "mate", f"{t}.html")
    if not os.path.exists(mt_p):
        errors.append(f"フォロワー相性ページ不足: mate/{t}.html")
    else:
        mt_h = open(mt_p, encoding="utf-8").read()
        if f'content="{site_url}/ogp/mate_{t}.jpg' not in mt_h or 'noindex' not in mt_h or f"location.replace('../?vs={t}&src=mate')" not in mt_h or "募集" in mt_h:
            errors.append(f"mate/{t}.html のOGP・noindex・相対遷移設定が未同期または禁止文言を含みます")
        check_text_guards(f"mate/{t}.html", mt_h)

    tp_p = os.path.join(ROOT, "types", f"{t}.html")
    if not os.path.exists(tp_p):
        errors.append(f"SEOページ不足: types/{t}.html")
    else:
        tp_h = open(tp_p, encoding="utf-8").read()
        text_only = re.sub(r"<[^>]+>", "", tp_h)
        if len(text_only) < 900 or jp_name not in tp_h or f'content="{site_url}/ogp/{t}.jpg' not in tp_h or '"FAQPage"' not in tp_h or '../images/' not in tp_h or '../privacy"' not in tp_h:
            errors.append(f"types/{t}.html のコンテンツ・FAQPage・純粋画像・法務リンクが不足しています")
        if "page_location:location.origin+location.pathname" not in tp_h:
            errors.append(f"types/{t}.html のGA4クエリ除去(page_location)が未設定です")
        if "自社姉妹ツール" not in tp_h:
            errors.append(f"types/{t}.html の自社サイト送客枠に誠実表記がありません")
        check_text_guards(f"types/{t}.html", tp_h)

    for cid in cars:
        ogp_c = os.path.join(ROOT, "ogp", f"{t}_{cid}.jpg")
        sh_c = os.path.join(ROOT, "share", f"{t}_{cid}.html")
        if not os.path.exists(ogp_c) or os.path.getsize(ogp_c) < 10000:
            errors.append(f"車種別OGP不足: ogp/{t}_{cid}.jpg")
        if not os.path.exists(sh_c):
            errors.append(f"車種別シェアページ不足: share/{t}_{cid}.html")
        else:
            shc_txt = open(sh_c, encoding="utf-8").read()
            if f'content="{site_url}/ogp/{t}_{cid}.jpg' not in shc_txt or jp_name not in shc_txt or 'noindex' not in shc_txt:
                errors.append(f"share/{t}_{cid}.html が未同期です")
            check_text_guards(f"share/{t}_{cid}.html", shc_txt)

for n in range(1, 9):
    ogp_g = os.path.join(ROOT, "ogp", f"group_{n}.jpg")
    g_p = os.path.join(ROOT, "g", f"{n}.html")
    if not os.path.exists(ogp_g) or os.path.getsize(ogp_g) < 10000:
        errors.append(f"グループOGP不足/破損: ogp/group_{n}.jpg")
    if not os.path.exists(g_p):
        errors.append(f"グループリレーページ不足: g/{n}.html")
    else:
        g_h = open(g_p, encoding="utf-8").read()
        if f'content="{site_url}/ogp/group_{n}.jpg' not in g_h or 'noindex' not in g_h or "location.hash" not in g_h or "'../#group" not in g_h:
            errors.append(f"g/{n}.html のOGP・noindex・#引継ぎ・相対遷移が不正です")
        if "gtag" in g_h or "googletagmanager" in g_h:
            errors.append(f"g/{n}.html にGA4が混入しています（PII防止のため非搭載必須）")
        check_text_guards(f"g/{n}.html", g_h)

if errors:
    print("=== HARNESS VERIFICATION FAILED ===")
    for e in errors:
        print(" [NG]", e)
    sys.exit(1)
else:
    print("=== HARNESS VERIFICATION PASSED (ALL CHECKS OK) ===")
    print(f" - {len(cars)*5}/{len(cars)*5} car illustrations verified ({len(cars)} categories x 5 scenes)")
    print(f" - {1 + len(TYPES)*(3 + len(cars)) + 8} OGP images verified (root + 16 type + {len(TYPES)*len(cars)} type_car + 16 vs + 16 mate + 8 group)")
    print(f" - {len(TYPES)*(1 + len(cars))} share pages, {len(TYPES)} vs pages, {len(TYPES)} mate pages, 8 group relay pages, {len(TYPES)} SEO pages")
    print(" - privacy.html, terms.html, ASSETS_PROVENANCE.md, X <= 280w, Node security/merge/URL<600 smoke, trademark/OS/MBTI/FF/PII guards verified")
    sys.exit(0)
