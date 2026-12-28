#!/usr/bin/env python3
"""Static acceptance checks for CozyLoops (no third-party dependencies)."""
from html.parser import HTMLParser
from pathlib import Path
import json
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_BASE = "https://cozyloops.site/"

class Scan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.titles = []
        self.in_title = False
        self.descriptions = []
        self.canonicals = []
        self.headings = []
        self.images = []
        self.main_count = 0
        self.links = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.titles.append("")
            self.in_title = True
        if tag == "meta" and a.get("name") == "description":
            self.descriptions.append(a.get("content", ""))
        if tag == "link" and a.get("rel") == "canonical":
            self.canonicals.append(a.get("href", ""))
        if tag in ("h1", "h2", "h3"):
            self.headings.append(tag)
        if tag == "img":
            self.images.append(a)
        if tag == "main":
            self.main_count += 1
        if tag == "a":
            self.links.append(a.get("href", ""))
    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
    def handle_data(self, text):
        if self.in_title:
            self.titles[-1] += text

class SiteQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.admin = (ROOT / "admin/index.html").read_text(encoding="utf-8")
        cls.manifest = json.loads((ROOT / "posts/manifest.json").read_text(encoding="utf-8"))
        cls.sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")

    def test_public_member_signin_removed_without_affecting_admin(self):
        """The optional visitor account is retired; owner admin authentication remains."""
        nav = (ROOT / "scripts/site_navigation.js").read_text(encoding="utf-8")
        self.assertNotIn("nav-account-trigger", nav)
        self.assertNotIn("/account/", nav)
        self.assertNotIn("/account/", self.home)
        self.assertNotIn("optional member accounts", self.home)
        self.assertFalse((ROOT / "account/index.html").exists())
        self.assertFalse((ROOT / "account/auth.js").exists())
        self.assertIn('id="login-form"', self.admin)
        self.assertIn("is_super_admin", self.admin)

    def test_hb_agency_ad_script_preserves_original_loading_setup(self):
        """Keep the provider's original nonblocking script in home and future posts."""
        provider = 'https://d3u598arehftfk.cloudfront.net/prebid_hb_40300_44798.js'
        for name, content in [
            ('homepage', self.home),
            ('SEO article builder', (ROOT / 'scripts/build_seo.py').read_text(encoding='utf-8')),
        ]:
            with self.subTest(page=name):
                self.assertIn(f'<script src="{provider}" async></script>', content)
                self.assertNotIn(f'fetchpriority="high" src="{provider}"', content)
        for slug in self.manifest:
            content = (ROOT / 'posts' / slug / 'index.html').read_text(encoding='utf-8')
            self.assertIn(provider, content)

    def test_adsense_script_in_home_and_article_builder(self):
        """AdSense verification/auto-ads code (ca-pub-4715898995563055) stays in <head>.

        Article pages inherit it from the builder on the next SEO rebuild,
        so only the homepage and the builder are checked here.
        """
        adsense = ('<script async src="https://pagead2.googlesyndication.com/pagead/js/'
                   'adsbygoogle.js?client=ca-pub-4715898995563055" '
                   'crossorigin="anonymous"></script>')
        for name, content in [
            ('homepage', self.home),
            ('SEO article builder', (ROOT / 'scripts/build_seo.py').read_text(encoding='utf-8')),
        ]:
            with self.subTest(page=name):
                self.assertIn(adsense, content)
                self.assertEqual(content.count('adsbygoogle.js'), 1)

    def test_advertising_provider_choices_exist_where_cmp_is_loaded(self):
        self.assertIn('id="ad-privacy"', self.home)
        self.assertIn('id="ad-consent-settings"', self.home)
        self.assertIn('id="us-privacy-settings"', self.home)
        self.assertIn('<script defer src="scripts/ad_consent_reopen.js"></script>', self.home)
        self.assertIn("'ad-privacy'", self.home)
        legal = (ROOT / "cookie-policy/index.html").read_text(encoding="utf-8")
        self.assertIn('href="/#ad-privacy"', legal)
        self.assertIn('id="ad-consent-settings"', legal)
        self.assertIn('id="us-privacy-settings"', legal)

    def test_mobile_card_title_touch_targets_match_lighthouse_findings(self):
        # Lighthouse 2026-11-17 identified six tiny card-title link safe areas.
        # Ensure the anchor itself (not just its parent card) is a generous target.
        self.assertIn("@media(max-width:650px){.card .card-body h3 a{display:block;min-height:48px;padding:10px 0;line-height:1.35}}", self.home)

    def test_mobile_navigation_and_article_touch_targets(self):
        home = self.home
        self.assertIn('.top-links a{grid-column:auto;min-width:0;width:100%;min-height:44px;', home)
        self.assertIn('grid-template-columns:minmax(0,1fr) 44px', home)
        self.assertIn('.top-nav .nav-search-trigger{grid-area:search;justify-self:end;width:44px;height:44px}', home)
        self.assertIn('.article-share-button{min-height:44px;', home)
        self.assertIn('.article-print-button{min-height:44px;', home)
        builder = (ROOT / 'scripts/build_seo.py').read_text(encoding='utf-8')
        self.assertIn('.article-share-button{{min-height:44px;', builder)
        self.assertIn('.article-print-button{{min-height:44px;', builder)

    def test_home_has_metadata(self):
        scan = Scan()
        scan.feed(self.home)
        self.assertEqual(scan.main_count, 1)
        self.assertEqual(scan.canonicals, [PUBLIC_BASE])
        self.assertEqual(len(scan.descriptions), 1)
        self.assertGreater(len(scan.descriptions[0]), 35)
        self.assertEqual(len(scan.titles), 1)
        self.assertIn("CozyLoops", scan.titles[0])

    def test_dynamic_article_image_attribute_is_escaped(self):
        self.assertIn("esc(safeHttps(p.image)", self.home)
        self.assertNotIn('src="${p.image}"', self.home)

    def test_article_links_are_hydrated_after_each_render(self):
        # Sucuri previously treated JavaScript template fragments as real
        # href values and reported invented URLs as 404 pages.
        self.assertIn("const articleLinkAttribute='href';", self.home)
        self.assertNotIn('href="${postHref(', self.home)
        self.assertNotIn('href="${esc(postHref(', self.home)
        self.assertNotIn("href=\"\u0027+esc(postHref(", self.home)
        self.assertIn("function updateCardLinks()", self.home)
        self.assertRegex(self.home, r"(?s)function drawCards\(\).*?updateCardLinks\(\)")
        self.assertIn("  drawStarterGuides();\n  updateCardLinks();", self.home)
        self.assertIn("  updateCardLinks();\n}\nfunction categoryPage", self.home)
        self.assertIn("  updateCardLinks();\n}\nfunction renderArticleMarkdown", self.home)
        self.assertIn(" updateCardLinks();\n requestAnimationFrame(scheduleReadingProgress)", self.home)

    def test_admin_not_indexable(self):
        self.assertRegex(self.admin, r'<meta name="robots" content="noindex,nofollow"\s*/?>')
        self.assertIn("is_super_admin", self.admin)
        self.assertIn("sb_publishable_", self.admin)
        self.assertNotIn("sb_secret_", self.admin)

    def test_admin_article_editor_saves_to_supabase(self):
        self.assertIn('id="f-content"', self.admin)
        self.assertIn('id="f-excerpt"', self.admin)
        self.assertIn('id="f-status"', self.admin)
        self.assertIn('id="f-category"', self.admin)
        self.assertIn('sb.from("articles")', self.admin)
        self.assertIn("is_super_admin", self.admin)

    def test_admin_pins_carry_worker_redirect_links(self):
        self.assertIn("cozyloops-links.cozyloops.workers.dev", self.admin)
        self.assertGreater(self.admin.count("redirectUrl"), 60)

    def test_admin_states_session_only_limits_honestly(self):
        self.assertIn("kept for this session in this static build", self.admin)
        self.assertIn("articles are saved in Supabase for real", self.admin)

    def test_admin_has_health_notes_panel(self):
        self.assertIn("Health & Notes", self.admin)
        self.assertIn('id="seo-result"', self.admin)
        self.assertIn("sitemap.xml", self.admin)

    def test_all_generated_posts_have_good_metadata(self):
        self.assertEqual(len(self.manifest), len(set(self.manifest)))
        self.assertGreater(len(self.manifest), 0)
        for slug in self.manifest:
            with self.subTest(slug=slug):
                self.assertRegex(slug, r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
                path = ROOT / "posts" / slug / "index.html"
                self.assertTrue(path.is_file())
                content = path.read_text(encoding="utf-8")
                scan = Scan()
                scan.feed(content)
                self.assertEqual(scan.main_count, 1)
                self.assertEqual(scan.headings.count("h1"), 1)
                self.assertEqual(len(scan.titles), 1)
                self.assertEqual(len(scan.descriptions), 1)
                self.assertGreater(len(scan.descriptions[0]), 30)
                self.assertEqual(scan.canonicals, [PUBLIC_BASE + "posts/" + slug + "/"])
                self.assertIn('"@type": "BlogPosting"', content)
                self.assertIn('id="article-privacy-opt-out"', content)
                self.assertIn('id="article-consent-status"', content)
                self.assertIn('scripts/article_analytics.js', content)
                for image in scan.images:
                    self.assertTrue(image.get("alt"), "image is missing meaningful alt text")
                self.assertIn(PUBLIC_BASE + "posts/" + slug + "/", self.sitemap)

    def test_site_has_consent_and_accessibility(self):
        self.assertIn('id="privacy-choice"', self.home)
        self.assertIn("analyticsConsent()", self.home)
        self.assertIn('class="nav top-nav"', self.home)
        self.assertIn(':focus-visible', self.home)
        self.assertIn('class="skip-link"', self.home)
        about = re.search(r'(?s)<section class="section feature"[^>]*>.*?<img ([^>]+)>', self.home)
        self.assertIsNotNone(about, "About section needs a crochet photo")
        attrs = dict(re.findall(r'([A-Za-z0-9_-]+)="([^"]*)"', about.group(1)))
        self.assertGreaterEqual(len(attrs.get('alt', '').strip()), 20)
        if attrs.get('srcset'):
            self.assertTrue(attrs.get('sizes'), "Responsive About photo requires sizes")
        else:
            # An optimized local WebP may be served without responsive variants.
            self.assertTrue(attrs.get('src', '').startswith('/assets/'))
            self.assertTrue(attrs['src'].endswith('.webp'))
            self.assertTrue((ROOT / attrs['src'].lstrip('/')).is_file())
            self.assertGreaterEqual(int(attrs.get('width', 0)), 500)
            self.assertGreaterEqual(int(attrs.get('height', 0)), 400)
        self.assertIn('function route(preserveScroll=false)', self.home)
        self.assertIn('function readablePrimary(', self.home)
        self.assertTrue((ROOT / "favicon.svg").is_file())
        self.assertIn('rel="icon"', self.home)


    def test_custom_404_has_accessible_navigation_and_noindex(self):
        page = (ROOT / "404.html").read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex,follow">', page)
        self.assertIn('href="/"', page)
        self.assertIn("<h1>", page)
        self.assertIn("Page Not Found | CozyLoops", page)

    def test_static_article_scroll_controls(self):
        script = (ROOT / "scripts/article_analytics.js").read_text(encoding="utf-8")
        self.assertIn('getElementById("back-to-top")', script)
        self.assertIn("updateBackToTop();", script)
        self.assertIn("requestAnimationFrame(update)", script)
        for slug in self.manifest:
            page = (ROOT / "posts" / slug / "index.html").read_text(encoding="utf-8")
            self.assertEqual(page.count('id="reading-progress"'), 1)
            self.assertEqual(page.count('id="back-to-top"'), 1)

    def test_github_editorial_content_is_published_and_illustrated(self):
        articles = json.loads((ROOT / "content/github_articles.json").read_text(encoding="utf-8"))
        self.assertTrue(articles)
        self.assertIn("content/github_articles.json", self.home)
        for article in articles:
            self.assertEqual(article["status"], "published")
            self.assertRegex(article["slug"], r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
            self.assertTrue(article["image_url"].startswith("https://"))
            self.assertGreaterEqual(article["content"].count("![") + 1, 3)
            self.assertIn("## Frequently Asked Questions", article["content"])

    def test_removed_seed_posts_never_reappear(self):
        retired = {"crochet-for-absolute-beginners", "how-to-read-crochet-patterns",
            "easy-crochet-scarf-guide", "amigurumi-basics", "choosing-crochet-yarn", "crochet-stitch-counting"}
        self.assertFalse((ROOT / "content/original_articles.json").exists())
        self.assertTrue(retired.isdisjoint(self.manifest))
        for slug in retired:
            page = ROOT / "posts" / slug / "index.html"
            if slug == "choosing-crochet-yarn" and page.exists():
                # Allowed ONLY as a redirect page (Dec 2026 404 fix): it must
                # not be a restored article — meta refresh + canonical to the
                # beginners guide, and the slug stays out of the manifest.
                redirect = page.read_text(encoding="utf-8")
                self.assertIn('http-equiv="refresh"', redirect)
                self.assertIn("posts/crochet-patterns-for-beginners-guide/", redirect)
                self.assertNotIn("<h1", redirect)
                continue
            self.assertFalse(page.exists())
        self.assertNotIn("Import 6 Original Posts", self.admin)
        self.assertIn("removedStarterSlugs", self.home)
        self.assertIn("REMOVED_STARTER_SLUGS", (ROOT / "scripts/build_seo.py").read_text(encoding="utf-8"))

    def test_restored_saved_design_and_top_navigation(self):
        self.assertNotIn("CozyLoops Theme B", self.home)
        self.assertIn("photos/4792079/pexels-photo-4792079.jpeg", self.home)
        self.assertIn('class="top-links"', self.home)
        self.assertNotIn('id="site-drawer"', self.home)
        self.assertIn("scripts/site_navigation.js", self.home)
        self.assertIn('const posts=[featuredEditorial];', self.home)
        self.assertIn('crochet-patterns-for-beginners-guide', self.home)
        self.assertTrue((ROOT / "scripts/site_navigation.js").is_file())

    def test_global_search_navigation_available(self):
        self.assertIn('class="nav-search-trigger"', self.home)
        self.assertIn('href="#search-articles"', self.home)
        self.assertIn("path==='search-articles'", self.home)
        self.assertIn("input.focus({preventScroll:true})", self.home)
        for slug in self.manifest:
            content = (ROOT / "posts" / slug / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="nav-search-trigger"', content)
            self.assertIn(PUBLIC_BASE + "#search-articles", content)

    def test_owner_identity_and_email_match_confirmed_details_everywhere(self):
        name = "Houssam El Ouardy"
        email = "houssam.el.4ur@cozyloops.site"
        self.assertIn(name, self.home)
        self.assertNotIn(("Hous" + "sal El Ouardy"), self.home)
        generator = (ROOT / "scripts/build_seo.py").read_text(encoding="utf-8")
        self.assertIn(name, generator)
        self.assertNotIn(("Hous" + "sal El Ouardy"), generator)
        legal_paths = ["about", "contact", "privacy-policy", "terms",
                       "disclosure", "cookie-policy", "sitemap", "contact/thanks"]
        for legal in legal_paths:
            with self.subTest(page=legal):
                html = (ROOT / legal / "index.html").read_text(encoding="utf-8")
                self.assertNotIn(("Hous" + "sal El Ouardy"), html)
        self.assertIn(email, (ROOT / "contact/index.html").read_text(encoding="utf-8"))
        self.assertIn('action="https://formsubmit.co/houssam.el.4ur@gmail.com"',
                      (ROOT / "contact/index.html").read_text(encoding="utf-8"))
        authors_data = json.loads((ROOT / "content" / "authors.json").read_text(encoding="utf-8"))
        by_category = {}
        for author in authors_data["authors"]:
            for category in author["categories"]:
                by_category[category] = author
        keep_slugs = set(authors_data["keep_houssam_slugs"])
        contributor_names = {author["name"] for author in authors_data["authors"]}
        for slug in self.manifest:
            with self.subTest(article=slug):
                html = (ROOT / "posts" / slug / "index.html").read_text(encoding="utf-8")
                self.assertNotIn(("Hous" + "sal El Ouardy"), html)
                byline = re.search(r'<p class="meta">By ([^·<]+) ·', html)
                self.assertIsNotNone(byline, "missing byline")
                author_name = byline.group(1).strip()
                self.assertIn(author_name, contributor_names | {name})
                self.assertIn('"name": "' + author_name + '"', html)
                if author_name == name:
                    expected_url = PUBLIC_BASE + "about/"
                else:
                    expected_slug = next(a["slug"] for a in authors_data["authors"] if a["name"] == author_name)
                    expected_url = PUBLIC_BASE + "authors/" + expected_slug + "/"
                self.assertIn('"url": "' + expected_url + '"', html)
                if slug in keep_slugs:
                    self.assertEqual(author_name, name)

    def test_optional_consent_is_visible_to_first_time_visitors_on_all_templates(self):
        html = self.home
        self.assertIn('id="privacy-choice"', html)
        self.assertIn('id="manage-analytics"', html)
        self.assertIn('Reject optional analytics', html)
        self.assertIn('Accept optional analytics', html)
        self.assertIn("if(!analyticsConsent())panel.hidden=false", html)
        shared = (ROOT / "scripts/legal_consent.js").read_text(encoding="utf-8")
        self.assertIn("banner.hidden = Boolean(consent());", shared)
        self.assertNotIn("Boolean(consent()) || navigator.doNotTrack", shared)
        self.assertIn("Cookie settings", shared)
        for name in ("about","contact","terms","privacy-policy","disclosure","cookie-policy","sitemap"):
            page=(ROOT / name / "index.html").read_text(encoding="utf-8")
            self.assertIn('id="cookie-consent"', page)
            self.assertIn('id="cookie-accept"', page)
            self.assertIn('id="cookie-decline"', page)
        builder=(ROOT / "scripts/build_seo.py").read_text(encoding="utf-8")
        # The untested-pattern note was removed (owner decision 2026-11-19).
        self.assertNotIn("not yet physically tested", builder)
        self.assertNotIn("{draft_label}", builder)
        self.assertIn("Accept optional analytics", builder)
        self.assertIn("Reject optional analytics", builder)

    def test_contact_form_has_real_server_endpoint_and_post_submit_page(self):
        contact = (ROOT / "contact" / "index.html").read_text(encoding="utf-8")
        success = (ROOT / "contact" / "thanks" / "index.html").read_text(encoding="utf-8")
        self.assertIn('method="POST"', contact)
        self.assertIn('action="https://formsubmit.co/houssam.el.4ur@gmail.com"', contact)
        self.assertIn('name="_next" value="https://cozyloops.site/contact/thanks/"', contact)
        self.assertIn('name="_captcha" value="true"', contact)
        self.assertIn('name="_honey"', contact)
        self.assertIn('<meta name="robots" content="noindex,follow">', success)
        self.assertIn("not proof that the message was delivered", success)

    def test_sitemap_contains_only_valid_public_urls(self):
        from xml.etree import ElementTree as ET
        root = ET.fromstring(self.sitemap)
        namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        urls = [e.text for e in root.findall(f"{namespace}url/{namespace}loc")]
        self.assertEqual(len(urls), len(set(urls)))
        legal_pages = {"about", "contact", "privacy-policy", "terms", "disclosure", "cookie-policy", "sitemap"}
        authors = json.loads((ROOT / "content" / "authors.json").read_text(encoding="utf-8"))["authors"]
        self.assertEqual(set(urls),
            {PUBLIC_BASE} | {PUBLIC_BASE + "posts/" + slug + "/" for slug in self.manifest}
            | {PUBLIC_BASE + page + "/" for page in legal_pages}
            | {PUBLIC_BASE + "authors/" + author["slug"] + "/" for author in authors}
            | {PUBLIC_BASE + "categories/"}
            | {PUBLIC_BASE + "categories/" + d.name + "/"
               for d in (ROOT / "categories").iterdir() if d.is_dir()})
        for page in legal_pages:
            content = (ROOT / page / "index.html").read_text(encoding="utf-8")
            self.assertIn('<link rel="canonical" href="' + PUBLIC_BASE + page + '/"', content)
            if page != "sitemap":
                self.assertIn('houssam.el.4ur@cozyloops.site', content)
        self.assertNotIn("/admin/", self.sitemap)

if __name__ == "__main__":
    unittest.main(verbosity=2)
