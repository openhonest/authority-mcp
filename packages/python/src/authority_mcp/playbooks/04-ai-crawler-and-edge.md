# Phase 4: AI Crawler Readiness, Edge Caching, and Search Submission

## 1. `llms.txt` at the Site Root

Publish `/llms.txt` at the root of every owned domain:
- Concise Markdown summary of who you are, what the site covers, your canonical identifiers (ORCID, Wikidata, OpenAlex, hub URL), and direct links with 1-line descriptions to your canonical pages, papers, and repositories.
- Keep it factual, current, and free of marketing fluff.
- Use `generate_artifact` (`llms_txt`) to scaffold one from your profile.

## 2. `robots.txt` for AI Answer Engines

Verify `/robots.txt` explicitly permits (or does not accidentally block) search and AI retrieval bots on your public content:
- `OAI-SearchBot`, `GPTBot`, `ChatGPT-User`
- `ClaudeBot`, `Claude-Web`, `Anthropic-AI`
- `PerplexityBot`
- `Googlebot`, `Bingbot`

Always disallow authenticated app routes (like `/login`, `/signup`, `/admin`, `/api`, `/checkout`) so crawlers do not waste crawl budget or trigger slow-page alerts on redirect loops, and add `Disallow: /cdn-cgi/` if you sit behind Cloudflare.

## 3. Two Cloudflare Traps That Hurt SEO & AI Crawlers

1. **Zero HTML Cache Rules (`cf-cache-status: DYNAMIC`):** By default, Cloudflare caches static assets (CSS/JS/images) but bypasses HTML, forcing every crawler request to hit your origin server (often 300–700 ms, triggering Ahrefs "Slow page" and "Slow server response for AI crawlers" warnings).
   - **Fix:** Add a Cloudflare Cache Rule to cache public marketing/documentation HTML at the edge (excluding `/login`, `/admin`, `/api`, `/checkout`, and requests with session cookies), and verify `cf-cache-status: HIT` on a second request.
2. **Cloudflare Email Address Obfuscation (`/cdn-cgi/l/email-protection` 404 trap):** When enabled, Cloudflare rewrites `mailto:` links into `/cdn-cgi/l/email-protection` endpoints. Crawlers follow those paths and report `404 Not Found` errors in Google Search Console and Ahrefs.
   - **Fix:** Turn off **Scrape Shield -> Email Address Obfuscation** in Cloudflare (or disallow `/cdn-cgi/` in `robots.txt` and disable obfuscation cleanly).

## 4. Active Search Engine Indexing

Do not wait passively for crawlers to notice new canonical pages:
- **Google Search Console:** Verify every owned domain (DNS TXT domain property), submit `sitemap.xml`, inspect newly published canonical pages, and trigger **Request Indexing**. Check Indexing -> *Not found (404)* and *Duplicate without user-selected canonical* monthly.
- **Bing Webmaster Tools:** Bing feeds multiple AI search engines. Verify sites and submit updated URLs directly via the Bing Webmaster `SubmitUrlbatch` API (or IndexNow) whenever you publish or update canonical pages.

## 5. Measure Real Discovery, Not Vanity Views

If you run edge analytics (such as a Cloudflare Worker + D1):
- Separate **public audience hosts** from **logged-in application hosts** (`app.*`) so your own operator sessions do not masquerade as readers.
- Tag your own monitoring scripts with an identifiable `User-Agent` so automated checks never pollute human traffic counts.
- Track **Discovery Rate** (% of human views arriving from outside your own domain network) and **AI Corpus Coverage** (share of your sitemap URLs actually fetched by OpenAI, Anthropic, and Google crawlers).
