# SEO findings and action plan

Date: 2026-12-24 · Site: https://drive.dolphincoder.cn · Code checked: `main` at `e776fe3`
Scope: SEO on our own website comes first (Baidu, Bing, 360, Sogou). Publishing on other platforms, which also helps with AI assistants, is in [`OFFSITE_SUGGESTIONS.md`](OFFSITE_SUGGESTIONS.md) for our partner. No code has been changed.

## 1. Conclusion

**Search engines currently receive an empty page.** The raw HTML of every page says only "正在打开…" and "请启用浏览器的 JavaScript 功能". The creator's name, bio and posts arrive later through JavaScript. Until that is fixed, keywords and URL submission will achieve very little.

Do these in order:

1. Put the public text into the HTML on the server (P0).
2. Give every page its own title, description and correct status code (P0).
3. Add `robots.txt` and `sitemap.xml`, then register with Baidu and Bing (P1).
4. Add content that people actually search for (P2).

**Keep expectations modest.** People search for a creator only if they already know the name. SEO will mostly catch fans who saw a creator on Douyin and then searched for them. Finding brand-new customers needs the content in P2, or social channels.

## 2. Terms

| Term | Meaning |
|---|---|
| SEO | Search Engine Optimization: helping search engines find, understand and rank pages |
| Crawler / spider | The search engine's bot that downloads pages, e.g. Baiduspider |
| Index | The search engine's stored copy of the pages it kept |
| SSR | Server-Side Rendering: the server sends HTML that already contains the content |
| CSR | Client-Side Rendering: the browser builds the content with JavaScript. This is what we do now |
| Canonical | A tag naming the official URL when several URLs show the same content |
| Soft 404 | A "not found" page that wrongly returns status 200 (OK) |
| noindex | An instruction to keep a page out of search results |

## 3. What we found

"Live" means seen on the public site. "Local" means confirmed by running a temporary copy of the code. "Code" means read in the source.

| # | Finding | Evidence | Why it matters | Priority |
|---|---|---|---|---|
| 1 | Raw HTML has no content | Live, local: every page is the same 1,852-character shell | Little or nothing to index | P0 |
| 2 | Every page has the title "PaidDrive" | Live, local; `app.js:110` changes it later | Pages look identical in results | P0 |
| 3 | No meta description, `<h1>` or canonical | `index.html`, `render.js` | Weak topic signals and search snippets | P0 |
| 4 | Soft 404: `/c/no-such-page` returns 200 | Local; live shows the same shell | Junk URLs look like real pages | P0 |
| 5 | No `robots.txt` or `sitemap.xml` | Local: both 404; live `robots.txt` also fails | Slower discovery | P1 |
| 6 | One page has many URLs: `/`, `/c/<slug>`, `?src=...`, old slugs | Code | Ranking signals are split | P1 |
| 7 | `/recover`, `/verify-email`, `/payment/return` can be indexed | Local, code | Useless pages in results | P1 |
| 8 | Main images have an empty `alt` | `render.js:35`, `:41` | Images are not described | P2 |
| 9 | Few links between pages, and those are built by JavaScript | `render.js:84` | Crawlers cannot follow them from raw HTML | P0, fixed with #1 |
| 10 | `HEAD` requests return 405 | Local | Some link checkers report the page as broken | P2 |

**Already good:** HTTPS, mobile-first layout, short readable URLs, no Google Fonts or Google Analytics, admin pages marked `noindex`, and search engines already recognised as traffic sources (`app/sources.py`).

## 4. What the search engines need

| Engine | Share, Sept 2026 | Action |
|---|---|---|
| Baidu | 46.65% | Main target |
| Bing | 21.76% | Register too; little extra work |
| 360 (Haosou) | 12.26% | Submit the site |
| Sogou | 2.61% | Submit if time allows |

StatCounter estimates; treat them as rough. Searches inside WeChat, Douyin and Xiaohongshu are not included.

- **Baidu can run some JavaScript, but we should not rely on it.** Its rendering crawler has existed since 2017, but Baidu has not said how many pages it renders or how long that takes. Its older guidance says text matters and advises against loading titles and content by Ajax.
- **Bing can run JavaScript too, but has limits at scale.** Sending finished HTML is the safer choice.
- **Submitting a URL speeds up discovery. It does not guarantee indexing.**

## 5. Action plan

### P0: make pages readable (code)

**5.1 Server-render the public content.** In `page()` in `app/main.py`, look up the creator and insert the text into `index.html` before sending it. No Node or new framework is needed. The existing JavaScript can then replace it as it does today.

Include: name as `<h1>`, bio, tags, text of free posts, free images with `alt`, and links to other active creators.

Rules:
- **Never include paid data:** `hidden_text`, `contact` (WeChat ID, QR), or locked media that is not marked as a preview.
- **Same content for bots and people.** Showing crawlers something different is cloaking and can be penalised.
- Escape plain-text fields. Only the already sanitised rich text may go in as HTML.
- **A/B test:** a visitor assigned to page B must not briefly see page A. Pause the test, or read the assignment before rendering.

**5.2 Unique title and description**, from the creator's own data:

```html
<title>{name} - {short topic} | {site name}</title>
<meta name="description" content="{plain-text bio, about 70-80 Chinese characters}">
<link rel="canonical" href="https://drive.dolphincoder.cn/c/{current slug}">
```

**5.3 Correct status codes.** Unknown creator: 404. Draft or removed creator: 404 for the public, while existing buyers must still get in. Old slug: 301 redirect to the current slug, keeping `?src=`.

### P1: help crawlers find pages

**5.4 `/sitemap.xml`:** list only active creators, each at its current slug, generated from the database.

**5.5 `/robots.txt`:**

```
User-agent: *
Allow: /
Sitemap: https://drive.dolphincoder.cn/sitemap.xml
```

- **Do not list `ADMIN_PATH`.** This file is public and would reveal the private address.
- **Do not block `/api/` or `/assets/`.** If a rendering crawler cannot reach `/api/bootstrap`, `app.js` replaces the page with "暂时无法打开".

**5.6 `X-Robots-Tag: noindex`** on `/recover`, `/verify-email`, `/payment/return`, and everything when `APP_MODE=demo`. Do not also block them in `robots.txt`, or crawlers will never see the noindex.

**5.7 Canonical for duplicates.** `/` currently shows the first active creator, so its canonical should be that creator's page. Later, a real homepage listing all creators would be better.

**5.8 Register and submit** (needs your accounts):
- [ ] Baidu 搜索资源平台: verify the site, submit URLs, use the crawl diagnosis tool (抓取诊断)
- [ ] Bing Webmaster Tools: verify, submit the sitemap
- [ ] 360 站长平台, then Sogou if time allows

Baidu's API can later be called when a creator is activated. Keep its token in `.env`, never in the repository.

### P2: give people something to find

- Fuller profile text: who the creator is, what they post, how often, and what a buyer gets.
- More free text posts. A page that is mostly images and locked posts gives search engines little to match.
- Topic pages with a real purpose, e.g. a creator directory by theme.
- A link to the site from each creator's Douyin, Weibo or Xiaohongshu profile, where the platform allows it.
- A Chinese site name. "PaidDrive" is hard to remember and search for in Chinese.
- `alt` text for images, and `HEAD` support.

**Keyword placement**, strongest first: title, `<h1>`, first paragraph, image `alt`, link text. Use natural wording; repetition is treated as spam.

| Search type | Example | Realistic? |
|---|---|---|
| Creator name | 豆包不是沙包 | Yes, first target |
| Name + purpose | 豆包不是沙包 抖音 / 主页 | Yes |
| Specific theme | 二次元 日常 写真 | Possible later, with more content |
| Broad term | 二次元, 写真 | No, too competitive |

These are examples. Check real search volume in 百度指数 or Baidu's keyword planner first.

### Who does what

Claude can do nearly all of the website work. Suggested pull requests, in order:

| PR | Tasks | Done when |
|---|---|---|
| 1 | 5.1, 5.2, 5.3, 5.7: server-rendered content, titles, canonical, status codes | The checks in section 7 pass, and tests prove no paid data is in the HTML |
| 2 | 5.4, 5.5, 5.6: sitemap, robots, noindex | The sitemap lists only active creators; recovery and payment pages are noindex |
| 3 | `alt` text, `HEAD` support, creator directory page | Every active creator is reachable through a normal link |

| Person | Tasks |
|---|---|
| Mengyan | Decisions in section 8, review and deploy, webmaster accounts (5.8) |
| Partner | Off-site publishing, creator profile text and posts |

## 6. Risks to settle before promoting

1. **Content wording.** The sample pages combine "少女", "#脚控" and "#语音聊天" with paid WeChat access. That mix may be read as suggestive (擦边) content, and "少女" can imply a minor even beside "#已成年". It risks poor indexing, complaints, and action by payment or social platforms. Recommendation: remove these terms and verify each creator's age and identity.
2. **ICP type.** You confirmed ICP is ready. Please check which one: **ICP备案** (filing) or **ICP经营许可证** (commercial licence). Selling online content for several creators may need the second. Ask Tencent Cloud or a lawyer; this document is not legal advice.
3. **Shared domain.** The site is a subdomain of `dolphincoder.cn`, beside other projects. A complaint or penalty could affect them too. Consider a separate domain, with its own filing, **before** building up SEO, because moving later costs time and rankings.

## 7. How to check it worked

After P0, this should print the creator's name, not only "PaidDrive":

```bash
curl -s https://drive.dolphincoder.cn/c/slow-days | grep -E '<title>|<h1'
curl -s -o /dev/null -w '%{http_code}\n' https://drive.dolphincoder.cn/c/no-such-page   # expect 404
```

Add tests that paid text, WeChat details and private media IDs never appear in the HTML.

| Measure monthly | Where |
|---|---|
| Pages indexed | Baidu and Bing webmaster tools |
| Impressions, clicks, CTR (clicks ÷ impressions) | Same |
| Visitors and paid orders from 百度 / 必应 | Admin, 数据 tab |

Caution: the site sends `Referrer-Policy: no-referrer`, but that only affects links going out. Visits from search still depend on the search engine or app sending a referrer, so some will appear as 直接访问.

Expect indexing to take weeks and useful traffic to take months. Neither is guaranteed.

## 8. Decisions needed

| # | Question | Recommendation |
|---|---|---|
| 1 | Keep the subdomain or use a new domain? | Decide first; everything else depends on it |
| 2 | Clean up the sample wording and tags? | Yes, before submitting to Baidu |
| 3 | Start the P0 code changes? | Yes, as one pull request with tests |
| 4 | What is the Chinese site name? | Choose before writing titles |
| 5 | Is search a main channel or a supporting one? | Supporting, until P2 content exists |

## 9. Sources

- Share figures: [StatCounter, China](https://gs.statcounter.com/search-engine-market-share/a/china)
- Baidu and JavaScript: [China Web Foundry](https://www.chinawebfoundry.com/resources/china-web-guide/baidu-crawler-javascript-rendering/), a third-party summary of Baidu's notices
- Baidu URL submission: [51CTO](https://blog.51cto.com/isoftok/12000818)
- Bing and JavaScript: [Search Engine Journal](https://www.searchenginejournal.com/bings-recommendations-for-optimizing-javascript-sites-for-search-crawlers/276507)

Keyword advice, timelines and the licensing note are general knowledge, not taken from these sources.
