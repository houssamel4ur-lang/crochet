#!/usr/bin/env python3
"""Generate crawlable CozyLoops article pages from published Supabase articles.

Runs in GitHub Actions, uses only Python stdlib and the public publishable key.
It never modifies the articles database. Missing API access fails the build safely.
"""
import csv
import html
import json
import os
from pathlib import Path
import re
from urllib.parse import quote, urlsplit
from hb_placements import inject_hb_ads
from urllib.request import Request, urlopen
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://cozyloops.site/"
API = "https://yqmrunstyhrhnvxoyrap.supabase.co/rest/v1/articles"
KEY = "sb_publishable_HqkcpvBz8P8KJTZFgefrWQ_rFxKPMNh"
SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
IMAGE = re.compile(r"!\[([^\]]*)\]\((https://[^\s)]+)\)")
BOLD = re.compile(r"\*\*(.+?)\*\*")
LINK = re.compile(r"\[([^\]]+)\]\((https://[^\s)]+)\)")

INTERNAL_LINK_HUBS = {
    "crochet-tops": "Crochet Tops",
    "car-accessories": "Crochet Car Accessories",
    "amigurumi-small-projects": "Amigurumi and Small Crochet Projects",
    "scarves-hats-winter": "Crochet Scarves, Hats and Winter Accessories",
    "granny-square": "Granny Square Crochet Patterns",
    "beginners": "Crochet for Beginners",
    "gothic-pants": "Gothic Crochet Pants",
}
_INTERNAL_LINKS = None

def load_internal_links():
    global _INTERNAL_LINKS
    if _INTERNAL_LINKS is None:
        path = ROOT / "docs" / "internal-links-2026-12-28" / "internal-links-map.csv"
        _INTERNAL_LINKS = {}
        if path.exists():
            with path.open(newline="", encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    _INTERNAL_LINKS[row["slug"]] = row
    return _INTERNAL_LINKS

def render_internal_links(slug, articles=None):
    row = load_internal_links().get(slug)
    if not row:
        return ""
    titles = {str(a.get("slug")): str(a.get("title") or "") for a in (articles or [])}
    hub = row["hub"]
    items = "".join(
        '<li><a href="%sposts/%s/">%s</a></li>' % (BASE, esc(link), esc(titles.get(link) or link.replace("-", " ").title()))
        for link in (row.get("link1"), row.get("link2"), row.get("link3")) if link
    )
    return (
        '<!-- internal-links-2026-12-28:start -->'
        '<section class="internal-links" aria-label="Related crochet collections">'
        '<h2>Explore Related Crochet Patterns</h2>'
        '<p>Browse the <a href="%scategories/%s/">%s</a> collection, or try these related patterns:</p>'
        '<ul>%s</ul></section>'
        '<!-- internal-links-2026-12-28:end -->'
    ) % (BASE, esc(hub), esc(INTERNAL_LINK_HUBS.get(hub, hub.replace("-", " ").title())), items)

def esc(value):
    return html.escape(str(value or ""), quote=True)

def safe_image(url):
    """Allow absolute HTTPS images with a valid host and without unsafe controls."""
    if not isinstance(url, str) or not url or any(ord(c) < 33 or ord(c) == 127 for c in url):
        return ""
    if any(c in url for c in '<>"\\'):
        return ""
    try:
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            return ""
        if parts.port is not None and parts.port != 443:
            return ""
        return url
    except ValueError:
        return ""

def linked_text(value):
    """Parse editor-authored HTTPS Markdown links without allowing arbitrary HTML."""
    output = []
    pos = 0
    for match in LINK.finditer(value):
        output.append(BOLD.sub(r"<strong>\1</strong>", esc(value[pos:match.start()])))
        url = safe_image(match.group(2))
        if url:
            output.append(f'<a href="{esc(url)}" rel="noopener noreferrer">{esc(match.group(1))}</a>')
        else:
            output.append(esc(match.group(0)))
        pos = match.end()
    output.append(BOLD.sub(r"<strong>\1</strong>", esc(value[pos:])))
    return "".join(output)


def image_size(url):
    """Use native dimensions for local media to prevent unnecessary layout shifts."""
    try:
        parsed = urlsplit(url)
        if parsed.scheme == "https" and parsed.hostname == "cozyloops.site" and parsed.path.startswith("/assets/"):
            path = ROOT / parsed.path.lstrip("/")
            if path.is_file() and path.resolve().is_relative_to((ROOT / "assets").resolve()):
                if path.suffix == ".svg" and path.name.endswith(("-panel-02.svg", "-panel-04.svg", "-panel-09.svg")):
                    return 900, 1120
                from PIL import Image  # Publishing workflow dependency; optional for lightweight tests.
                with Image.open(path) as pic:
                    width, height = pic.size
                if 0 < width <= 16000 and 0 < height <= 16000:
                    return width, height
    except (OSError, ImportError, ValueError):
        pass
    return 1000, 625

def inline(value):
    output = []
    pos = 0
    for match in IMAGE.finditer(value):
        output.append(linked_text(value[pos:match.start()]))
        url = safe_image(match.group(2))
        if url:
            width, height = image_size(url)
            output.append(f'<figure><img loading="lazy" decoding="async" src="{esc(url)}" alt="{esc(match.group(1))}" width="{width}" height="{height}"></figure>')
        pos = match.end()
    output.append(linked_text(value[pos:]))
    return "".join(output)

def table_of_contents(source):
    """Compact optional navigation: only main sections, never 16 FAQ subquestions."""
    headings = []
    all_heading_number = 0
    for line in (source or "").splitlines():
        match = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
        if not match:
            continue
        all_heading_number += 1
        if len(match.group(1)) == 2:
            headings.append((all_heading_number, match.group(2)))
    if len(headings) < 2:
        return ""
    links = "".join(
        f'<li><a href="#section-{number}">{esc(title.replace("**", ""))}</a></li>'
        for number, title in headings
    )
    return ('<details class="article-toc"><summary>On this page — jump to a section</summary>'
            '<nav aria-label="Article sections"><ol>' + links + '</ol></nav></details>')


def plain_text(value):
    """Strip inline markdown for schema text."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value or "")
    text = text.replace("**", "").replace("__", "")
    return re.sub(r"\s+", " ", text).strip()


def extract_faq(source):
    """Question/answer pairs from the 'Frequently asked questions' section.

    Questions are either '### ...?' headings (editorials) or bold lines ending
    with '?' (Supabase drafts), each followed by its answer paragraph(s).
    Stops at the next level-2 heading. Returns at most 8 pairs.
    """
    lines = (source or "").splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.match(r"^##\s+Frequently asked questions\s*$", line.strip(), re.IGNORECASE):
            start = index + 1
            break
    if start is None:
        return []
    pairs = []
    question = None
    answer_lines = []

    def flush():
        nonlocal question, answer_lines
        if question:
            answer = plain_text(" ".join(answer_lines))
            if answer:
                pairs.append((question, answer[:500]))
        question, answer_lines = None, []

    for line in lines[start:]:
        stripped = line.strip()
        if re.match(r"^##\s+\S", stripped):
            break
        match = (re.match(r"^###\s+(.+?\?)\s*$", stripped)
                 or re.match(r"^\*\*(.+?\?)\*\*\s*$", stripped))
        if match:
            flush()
            question = plain_text(match.group(1))
            continue
        if stripped.startswith("### "):
            flush()
            continue
        if question and stripped:
            answer_lines.append(stripped)
    flush()
    return pairs[:8]


def markdown(source):
    blocks = re.split(r"\n\s*\n", (source or "").strip())
    rendered = []
    heading_index = 0
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if all(line.startswith(("- ", "* ")) for line in lines):
            rendered.append("<ul>" + "".join(f"<li>{inline(line[2:])}</li>" for line in lines) + "</ul>")
            continue
        for line in lines:
            heading = re.match(r"^(#{1,3})\s+(.+)$", line)
            if heading:
                level = min(4, max(2, len(heading.group(1))))
                heading_index += 1
                rendered.append(f'<h{level} id="section-{heading_index}">{inline(heading.group(2))}</h{level}>')
            else:
                rendered.append(f"<p>{inline(line)}</p>")
    return "\n".join(rendered)

REMOVED_STARTER_SLUGS = {'crochet-for-absolute-beginners','how-to-read-crochet-patterns','easy-crochet-scarf-guide','amigurumi-basics','choosing-crochet-yarn','crochet-stitch-counting'}
# Houssam 2026-12-14: keep 66, delete 163 (backup in workspace keep-list-20261214)
REMOVED_20261214_SLUGS = {
    'arctic-fox-amigurumi-winter-scarf-pattern',
    'baby-santa-hat-pom-pom-crochet',
    'bobble-christmas-trees-set-of-three',
    'candy-cane-amigurumi-doll-crochet-pattern',
    'christmas-angel-amigurumi-lace-wings-pattern',
    'christmas-cutlery-holders-tree-stocking',
    'christmas-gnome-amigurumi-beard-pattern',
    'christmas-placemats-holly-motif-crochet',
    'christmas-pudding-amigurumi-ornament-pattern',
    'chunky-cowl-button-closure-crochet',
    'chunky-crochet-pillow-cover-bobbles',
    'coffee-cup-cozy-button-crochet',
    'crochet-aloe-inspired-windowsill-plant',
    'crochet-artist-paintbrush-roll',
    'crochet-autumn-maple-inspired-leaf-garland',
    'crochet-baby-animal-hats-bear-bunny-frog-guide',
    'crochet-baby-booties-sizing-sole-guide',
    'crochet-baker-recipe-card-sleeve',
    'crochet-bouquet-memory-wrap',
    'crochet-bow-keychain-free-pattern',
    'crochet-bucket-hat-for-beginners',
    'crochet-butterfly-ornament-wing-guide',
    'crochet-camera-lens-cap-pocket',
    'crochet-candle-covers-mantel-pattern',
    'crochet-champagne-glass-name-charms',
    'crochet-checkerboard-headband-panel',
    'crochet-christmas-tree-skirt-granny-stripes',
    'crochet-christmas-wreath-poinsettia-pattern',
    'crochet-clam-shell-ring-presentation-pad',
    'crochet-coin-pile-initiative-markers',
    'crochet-coord-set-shorts-crop-top',
    'crochet-cottagecore-acorn-keepsake',
    'crochet-daisy-bridal-hair-comb-motif',
    'crochet-daisy-flower-bookmark-free-pattern',
    'crochet-daisy-sunglasses-strap-cover',
    'crochet-disco-ball-hanging-medallion',
    'crochet-dollhouse-bed-runner',
    'crochet-dollhouse-bolster-cushion',
    'crochet-dollhouse-cafe-awning',
    'crochet-dollhouse-cafe-tablecloth',
    'crochet-dollhouse-fireplace-stockings',
    'crochet-dollhouse-market-basket',
    'crochet-dollhouse-nursery-cloud-pillow',
    'crochet-dollhouse-picnic-blanket',
    'crochet-dollhouse-reading-rug',
    'crochet-dollhouse-round-pouf',
    'crochet-dragon-egg-dice-display',
    'crochet-earbud-cord-wrap-with-a-buttonhole',
    'crochet-eight-ball-zipper-charm',
    'crochet-elf-amigurumi-pointed-hat-pattern',
    'crochet-eucalyptus-place-setting-sprig',
    'crochet-fan-palm-for-a-bookshelf',
    'crochet-fern-frond-bookmark',
    'crochet-firefly-jar-cover-for-an-led-display',
    'crochet-flower-coasters-free-pattern',
    'crochet-flower-keychains-scrap-yarn-guide',
    'crochet-fox-face-cupboard-sachet-cover',
    'crochet-gardener-seed-packet-wallet',
    'crochet-gift-tags-mini-motifs-pattern',
    'crochet-guitar-pick-envelope',
    'crochet-hanging-pea-vine-shelf-ornament',
    'crochet-harvest-corn-ornament',
    'crochet-headscarf-lace-edge-pattern',
    'crochet-hedgehog-desk-pincushion',
    'crochet-hex-map-terrain-tiles',
    'crochet-jellyfish-for-a-desktop-display',
    'crochet-kelp-book-nook-panel',
    'crochet-knitter-stitch-marker-mat',
    'crochet-lace-look-cake-table-bunting',
    'crochet-lavender-boutonniere-wrap',
    'crochet-lavender-sachet-cover',
    'crochet-lithops-pebble-garden',
    'crochet-manta-ray-applique-for-a-coastal-cushion',
    'crochet-mimic-inspired-card-sleeve',
    'crochet-mini-bakery-baguette',
    'crochet-mini-berry-pie',
    'crochet-mini-cinnamon-roll-display',
    'crochet-mini-citrus-tart',
    'crochet-mini-easel-canvas-ornament',
    'crochet-mini-ice-cream-cone-brooch',
    'crochet-mini-pretzel-ornament',
    'crochet-mini-pumpkin-soup-bowl',
    'crochet-mini-ravioli-garland',
    'crochet-mini-sushi-display-set',
    'crochet-mini-tea-bag-bookmark',
    'crochet-monstera-inspired-leaf-wall-tile',
    'crochet-moss-and-mushroom-terrarium-insert',
    'crochet-mushroom-dice-pouch',
    'crochet-mushroom-gills-wall-medallion',
    'crochet-nautilus-inspired-spiral-medallion',
    'crochet-oak-leaf-autumn-place-cards',
    'crochet-oyster-and-pearl-keepsake-display',
    'crochet-patterns-for-beginners-guide',
    'crochet-penguin-ornament-free-pattern',
    'crochet-phone-pouch-crossbody-size-guide',
    'crochet-piano-key-bookmark',
    'crochet-pinecone-shelf-ornament',
    'crochet-place-setting-ribbon-roses',
    'crochet-plant-hanger-beginners',
    'crochet-polo-shirt-modern-pattern',
    'crochet-potion-bottle-token-bag',
    'crochet-rainbow-arch-wall-patch',
    'crochet-retro-cassette-desk-patch',
    'crochet-retro-mushroom-coaster-pair',
    'crochet-retro-television-mini-frame',
    'crochet-ring-pillow-corner-motifs',
    'crochet-roller-skate-applique',
    'crochet-rune-stone-desk-set',
    'crochet-scrunchies-set-of-three',
    'crochet-sea-urchin-desk-ornament',
    'crochet-seahorse-silhouette-wall-pennant',
    'crochet-smiley-flower-bag-patch',
    'crochet-snail-tape-measure-cover',
    'crochet-snowdrop-winter-place-setting-sprig',
    'crochet-snowman-amigurumi-scarf-top-hat',
    'crochet-spell-scroll-pencil-wrap',
    'crochet-spring-bird-nest-display',
    'crochet-star-garland-mantel-pattern',
    'crochet-string-of-hearts-desk-planter',
    'crochet-summer-lemon-bunting-motifs',
    'crochet-sunglasses-holder-strap',
    'crochet-tavern-coaster-with-a-mug-motif',
    'crochet-tide-pool-limpets-on-a-pebble-mat',
    'crochet-toadstool-needle-book-cover',
    'crochet-traveler-luggage-handle-wrap',
    'crochet-treasure-chest-token-mat',
    'crochet-tulip-bouquet-stems-guide',
    'crochet-vinyl-record-mug-mat',
    'crochet-vow-book-corner-sleeves',
    'crochet-wedding-favor-lavender-pouches',
    'crochet-wedding-guestbook-pen-rosette',
    'crochet-winter-mitten-gift-tags',
    'crochet-woodland-log-pencil-rest',
    'easy-crochet-beanie-pattern',
    'easy-crochet-scarf-for-beginners',
    'fingerless-gloves-ribbed-cuffs-crochet',
    'gingerbread-man-amigurumi-crochet-pattern',
    'granny-square-vest-free-crochet-pattern',
    'heart-granny-square-shrug-crochet',
    'heart-keychain-chenille-yarn-crochet',
    'mini-advent-stockings-24-crochet',
    'mini-christmas-stocking-garland-crochet',
    'mini-crochet-coral-garden-in-a-bowl',
    'mini-crochet-dinosaur-amigurumi-guide',
    'mini-crochet-goose-bag-charm-with-embroidered-face',
    'mini-farm-animals-amigurumi-collection',
    'mini-ocean-amigurumi-free-crochet-patterns',
    'mini-ocean-amigurumi-keychains-free-patterns',
    'mini-octopus-amigurumi-curly-tentacles',
    'mini-pouch-zipper-crochet-pattern',
    'mini-turtle-amigurumi-shell-pattern',
    'mini-woodland-amigurumi-animal-ideas',
    'mug-rug-heart-motif-crochet',
    'nutcracker-amigurumi-crochet-pattern',
    'pinecone-stitch-christmas-table-runner',
    'polar-bear-amigurumi-santa-hat-pattern',
    'red-robin-amigurumi-christmas-bird-pattern',
    'scalloped-christmas-coasters-crochet',
    'snowy-owl-amigurumi-ornament-pattern',
    'spiral-crochet-sweater-beginner-guide',
    'starfish-baby-crochet-outfit-guide',
    'sunflower-crochet-tote-bag-guide',
    'twisted-ear-warmer-headband-crochet'
}

def staged_photo_url(slug, role):
    """Accept only large, locally stored WebP assets (never upscaled tiny crops)."""
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        return ""
    if role not in ("hero", "materials", "construction", "finishing"):
        return ""
    image = ROOT / "assets" / "article-photos-v2" / slug / (role + ".webp")
    if not image.is_file():
        return ""
    try:
        from PIL import Image
        with Image.open(image) as picture:
            if picture.format != "WEBP" or picture.width < 1200 or picture.height < 750:
                return ""
    except (OSError, ImportError, ValueError):
        return ""
    return BASE + "assets/article-photos-v2/" + slug + "/" + role + ".webp"


def improved_editorial_cover(item):
    """Replace only default low-res contact-sheet covers; retain owner Admin choices."""
    slug = item.get("slug", "")
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        return item
    default = BASE + "assets/" + slug + "-01.webp"
    photo = staged_photo_url(slug, "hero")
    allowed_old_covers = (
        default,
        BASE + "assets/editorial-illustrations/" + slug + "-cover.webp",
        BASE + "assets/legacy-polished/" + slug + "-cover.webp",
        BASE + "assets/" + slug + "-1.webp",
    )
    if photo and item.get("image_url") in allowed_old_covers:
        return {
            **item,
            "image_url": photo,
            "image_alt": ("High-resolution editorial image of " +
                          str(item.get("title") or slug) +
                          "; not a photograph of a physically tested sample"),
        }
    # Never replace the owner's original project photo with the flat vector
    # title card in assets/editorial-illustrations/: the photo stays the cover
    # until a validated staged photo exists (handled above).
    return item

def load_authors():
    """Contributor profiles: author per article category."""
    data = json.loads((ROOT / "content" / "authors.json").read_text(encoding="utf-8"))
    authors = data.get("authors", [])
    by_category = {}
    for author in authors:
        author["url"] = BASE + "authors/" + author["slug"] + "/"
        for category in author.get("categories", []):
            by_category[category] = author
    return authors, by_category, set(data.get("keep_houssam_slugs", []))


AUTHORS, AUTHORS_BY_CATEGORY, KEEP_HOUSSAM_SLUGS = load_authors()
HOUSSAM_AUTHOR = {
    "slug": "houssam-el-ouardy",
    "name": "Houssam El Ouardy",
    "initials": "HE",
    "bio": "CozyLoops editor and site operator. This guide identifies concept imagery where applicable.",
    "url": BASE + "about/",
}


def resolve_author(article):
    """Article author: the category's contributor, Houssam for the ten
    indexing-requested articles and for any unmapped category."""
    slug = (article or {}).get("slug") or ""
    if slug in KEEP_HOUSSAM_SLUGS:
        return HOUSSAM_AUTHOR
    return AUTHORS_BY_CATEGORY.get((article or {}).get("category") or "", HOUSSAM_AUTHOR)


def load_articles():
    """Published Supabase articles and intentional GitHub editorials only."""
    editorials = json.loads((ROOT / "content" / "github_articles.json").read_text(encoding="utf-8"))
    if not isinstance(editorials, list):
        raise RuntimeError("Expected GitHub editorial catalog array")
    url = API + "?status=eq.published&select=*&order=created_at.desc&limit=1000"
    req = Request(url, headers={"apikey": KEY, "Accept": "application/json", "User-Agent": "CozyLoopsStaticBuilder/1.0"})
    try:
        with urlopen(req, timeout=25) as response:
            remote = json.load(response)
        if not isinstance(remote, list):
            raise RuntimeError("Expected JSON list from Supabase")
    except (OSError, ValueError) as error:
        # Never republish a partial catalog: that would delete existing Supabase-only
        # pages from the generated manifest/sitemap when the REST API is briefly down.
        raise RuntimeError("Supabase article export unavailable; preserving the last published site") from error
    articles = {}
    # Supabase wins over GitHub editorial, so edits saved in Posts propagate.
    for item in editorials + remote:
        if (isinstance(item, dict) and isinstance(item.get("slug"), str)
                and item["slug"] not in REMOVED_STARTER_SLUGS and item["slug"] not in REMOVED_20261214_SLUGS
                and SLUG.fullmatch(item["slug"]) and isinstance(item.get("title"), str)
                and item["title"].strip() and item.get("status", "published") == "published"):
            # Preserve customized Admin uploads; upgrade only untouched originals.
            item = improved_editorial_cover(item)
            # The original GitHub editorial is sometimes mirrored in Supabase.
            # Upgrade only its unchanged legacy cover, never a custom Admin image.
            legacy = BASE + "assets/" + item["slug"] + "-1.webp"
            polished = ROOT / "assets" / "legacy-polished" / (item["slug"] + "-cover.webp")
            if item.get("image_url") == legacy and polished.is_file():
                item = {**item, "image_url": BASE + "assets/legacy-polished/" + polished.name}
            articles[item["slug"]] = item
    return sorted(articles.values(), key=lambda p: p.get("published_at") or p.get("created_at") or "", reverse=True)

def related_articles(article, articles, limit=6):
    """Select other posts, prioritizing the same category."""
    others = [item for item in articles
              if item.get("slug") != article.get("slug")
              and isinstance(item.get("slug"), str) and SLUG.fullmatch(item["slug"])
              and isinstance(item.get("title"), str) and item["title"].strip()]
    others.sort(key=lambda item: item.get("category") != article.get("category"))
    return others[:limit]


def render_related(article, articles):
    suggestions = related_articles(article, articles)
    if not suggestions:
        return ""
    links = "".join(
        f'<li><a href="{BASE}posts/{quote(item["slug"])}/">{esc(item["title"])}</a></li>'
        for item in suggestions
    )
    return f'<section class="related-posts" aria-label="Related crochet articles"><h2>Read Next</h2><ul>{links}</ul></section>'


EDITORIAL_NOTE = re.compile(r"(?m)^\*\*Editorial note:\*\* .*?(?=\n\s*\n|\Z)", re.S)

def normalize_article_content(source):
    """Move a long AI-visual disclosure out of the opening flow without hiding it.
    Keeps underlying instructions, cautions and all project-specific stitch counts.
    """
    content = str(source or "").strip()
    match = EDITORIAL_NOTE.search(content)
    if not match:
        return content, ""
    note = match.group(0).strip()
    clean = (content[:match.start()] + content[match.end():]).strip()
    # These repeated template paragraphs added no project-specific stitch guidance.
    # Keep each original pattern, safety warning, measurements, and FAQ answers.
    repeated_padding = (
        "Think of this as a small, useful project rather than a decorative photograph. Read the whole pattern before you cut yarn, then identify the edges, openings and pieces to sew before starting.",
        "For a reliable result, choose smooth yarn with visible stitches, the hook recommended by your yarn or pattern notes, a tapestry needle for secure finishing, and a stitch marker for shaping rounds. Avoid changing yarn weight halfway through the project: dimensions and texture can shift noticeably.",
        "Take a moment to stop at the end of each numbered row or round, count the top V-shaped stitches, and move your marker. It is faster to correct one row now than unravel several rows later.",
        "The most repeatable way to customize a crochet pattern is to change **one variable at a time**: yarn thickness, hook size, or the number of rows and rounds. Record any change and make a sample rather than promising a universal finished size.",
        "The most important part of learning crochet is producing something you can inspect and improve. Try the first version slowly, count each row, keep notes on your yarn and hook, and adapt the next version using what you learned.",
    )
    for filler in repeated_padding:
        clean = clean.replace(filler, "")
    photo_faq = re.compile(
        r"(?m)^### Why do the photos not match every stitch\?\n\n"
        r"All project images are AI-generated editorial visuals, not documentary step-by-step photos of a tested sample\. "
        r"The written stitch counts and assembly notes are the intended reference\. "
        r"If a technique or measurement is unclear, make a small swatch before continuing\."
    )
    clean = photo_faq.sub("", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean, note

def concise_editorial_illustrations(content):
    """Retain useful concept panels and avoid eight near-duplicate screenshots.
    The full unmodified source remains in Supabase/the editorial catalog.
    """
    blocks = re.split(r"(\n\s*\n)", content)
    kept = []
    for block in blocks:
        match = re.fullmatch(r"!\[[^\]]*\]\(https://cozyloops\.site/assets/[a-z0-9-]+-(\d\d)\.webp\)", block.strip())
        if match and match.group(1) not in ("02", "04", "09"):
            continue
        kept.append(block)
    return "".join(kept).strip()

def crisp_concept_panels(content, slug):
    """Replace an editorial image only with a validated staged photo.

    Never substitute a flat illustration panel for a real project photo:
    when no staged photo exists, the original -02/-04/-09 photo stays.
    """
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        return content
    stage_names = {"02": "materials", "04": "construction", "09": "finishing"}
    for number, label in stage_names.items():
        photo = staged_photo_url(slug, label)
        if not photo:
            continue
        old = re.compile(
            r"!\[[^\]]*\]\(" + re.escape(BASE + "assets/" + slug + "-" + number + ".webp") + r"\)"
        )
        new_alt = f"High-resolution {label} image for {slug.replace('-', ' ')}; not a tested project photograph"
        replacement = f"![{new_alt}]({photo})"
        content = old.sub(lambda _m: replacement, content)
    return content


def seo_description(article):
    """Unique, descriptive, concise snippet; avoid cutting a word in half.

    Curated project snippets reflect the actual published introduction.
    They are presentational overrides, never changes to the owner's CMS data.
    """
    override_path = ROOT / "content" / "unique_excerpts.json"
    overrides = json.loads(override_path.read_text(encoding="utf-8")) if override_path.is_file() else {}
    slug = str(article.get("slug") or "")
    summary = overrides.get(slug) if isinstance(overrides, dict) else None
    if not isinstance(summary, str) or not 40 <= len(summary.strip()) <= 160:
        summary = article.get("excerpt") or ""
    source = re.sub(r"\s+", " ", str(summary).strip())
    if not source:
        source = str(article.get("content") or "").split("\n", 1)[0]
    source = re.sub(r"\*\*", "", source).strip()
    if len(source) <= 160:
        return source
    return source[:158].rsplit(" ", 1)[0].rstrip(".,;:") + "…"

def real_date_label(value):
    """Use actual CMS date values; never display a made-up date."""
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return ""
    return f"{parsed.strftime('%B')} {parsed.day}, {parsed.year}"


def has_physical_test_evidence(article):
    """Do not hide an untested warning based on a bare checkbox or image URL.

    A confirmed record requires physically completed work and a locally
    supplied finished-object photograph. No records are pre-approved.
    """
    slug = str(article.get("slug") or "")
    if not SLUG.fullmatch(slug):
        return False
    registry_path = ROOT / "content" / "pattern_testing_records.json"
    if not registry_path.is_file():
        return False
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        record = registry.get("verified_patterns", {}).get(slug)
    except (ValueError, TypeError, AttributeError):
        return False
    if not isinstance(record, dict) or record.get("status") != "tested":
        return False
    required_text = ("tested_by", "tested_at", "materials_used", "finished_measurements", "test_notes")
    if any(not isinstance(record.get(key), str) or len(record[key].strip()) < 8 for key in required_text):
        return False
    if record.get("stitch_counts_checked") is not True or record.get("physical_sample_completed") is not True:
        return False
    try:
        datetime.fromisoformat(record["tested_at"])
    except ValueError:
        return False
    sample = ROOT / "assets" / "verified-samples" / (slug + "-finished.webp")
    return sample.is_file() and sample.stat().st_size > 25_000


def render_page(article, css, articles=None):
    slug = article["slug"]
    title = str(article["title"])
    description = seo_description(article)
    canonical = BASE + "posts/" + quote(slug) + "/"
    cover = safe_image(article.get("image_url"))
    category = str(article.get("category") or "Crochet Patterns")
    author = resolve_author(article)
    related_html = render_related(article, articles or [])
    internal_links_html = render_internal_links(slug, articles or [])
    article_content, visual_note = normalize_article_content(article.get("content") or "")
    if visual_note:
        article_content = concise_editorial_illustrations(article_content)
        article_content = crisp_concept_panels(article_content, slug)
    # Strip the verbose pattern-status metadata line from the article body.
    status_match = re.search(r"(?m)^\*\*Pattern status:\*\*[^\n]*", article_content)
    original_status = status_match.group(0) if status_match else ""
    if status_match:
        article_content = (article_content[:status_match.start()] + article_content[status_match.end():]).strip()
    physically_tested = has_physical_test_evidence(article)
    is_draft = bool(visual_note or original_status) and not physically_tested
    toc_html = table_of_contents(article_content)
    published = str(article.get("published_at") or article.get("created_at") or "")
    modified = str(article.get("updated_at") or published)
    published_label, modified_label = real_date_label(published), real_date_label(modified)
    body_words = len(re.findall(r"\b[\w'-]+\b", article_content))
    read_minutes = max(1, (body_words + 199) // 200)
    byline_parts = ["By " + author["name"]]
    if published_label:
        byline_parts.append("Published " + published_label)
    if modified_label:
        byline_parts.append("Updated " + modified_label)
    byline_parts.append(str(read_minutes) + " min read")
    byline = " · ".join(byline_parts)
    original_status_html = ""
    structured = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": title,
        "description": description,
        "mainEntityOfPage": canonical,
        "url": canonical,
        "publisher": {"@type": "Organization", "name": "CozyLoops"},
        "author": {"@type": "Person" if author["slug"] == "houssam-el-ouardy" else "Organization", "name": author["name"], "url": author["url"]},
        **({"datePublished": published} if published_label else {}),
        **({"dateModified": modified} if modified_label else {}),
        "articleSection": category,
    }
    if cover:
        structured["image"] = cover
    if article_content:
        structured["wordCount"] = len(article_content.split())
    is_starfish = article.get("slug") == "starfish-baby-crochet-outfit-guide"
    cover_width, cover_height = (720, 1257) if is_starfish else image_size(cover)
    article_class = "article starfish-featured" if is_starfish else "article"
    cover_alt = str(article.get("image_alt") or title)
    # The 2026 editorial collection uses concept images, not verified stitch photos.
    image_disclosure = '<figcaption>AI-generated concept image — not a photograph of a physically made sample.</figcaption>' if visual_note else ''
    is_illustration = "/assets/editorial-illustrations/" in cover
    is_photo_v2 = "/assets/article-photos-v2/" in cover
    hero_variant = (" photo-v2-hero" if is_photo_v2 else
                    (" illustration-hero" if is_illustration else (" concept-hero" if visual_note else "")))
    if is_photo_v2 and not visual_note:
        image_disclosure = '<figcaption>Editorial image — not a photograph of a tested crochet sample.</figcaption>'
    image_html = (f'<figure class="article-hero{hero_variant}"><img class="article-cover" src="{esc(cover)}" '
                  f'alt="{esc(cover_alt)}" width="{cover_width}" height="{cover_height}" '
                  f'fetchpriority="high" decoding="async">{image_disclosure}</figure>') if cover else ""
    structured_json = json.dumps(structured, ensure_ascii=False).replace("<", "\\u003c")
    faq_pairs = extract_faq(article_content)
    faq_json = ""
    if faq_pairs:
        faq_structured = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {"@type": "Question", "name": question,
                 "acceptedAnswer": {"@type": "Answer", "text": answer}}
                for question, answer in faq_pairs
            ],
        }
        faq_json = ('<script type="application/ld+json">'
                    + json.dumps(faq_structured, ensure_ascii=False).replace("<", "\\u003c")
                    + '</script>')
    author_bio_html = (f'<section class="author-bio" aria-label="About the editorial team"><span class="author-initials" aria-hidden="true">{esc(author["initials"])}</span><div><strong><a href="{esc(author["url"])}">{esc(author["name"])}</a></strong><p>{esc(author["bio"])} <a href="{BASE}contact/">Send a question or correction</a>.</p></div></section>')
    social_image = f'<meta property="og:image" content="{esc(cover)}">' if cover else ""
    return inject_hb_ads(f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<script src="https://d3u598arehftfk.cloudfront.net/prebid_hb_40300_44798.js" async></script>
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-4715898995563055" crossorigin="anonymous"></script>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{esc(canonical)}">
<link rel="icon" type="image/svg+xml" href="{BASE}favicon.svg">
<meta property="og:type" content="article">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="CozyLoops">
<meta property="og:locale" content="en_US">
{social_image}
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(description)}">
<script type="application/ld+json">{structured_json}</script>
{faq_json}
<script defer src="{BASE}scripts/article_analytics.js"></script>
<script defer src="../../scripts/site_navigation.js"></script>
<script defer src="/scripts/favorites.js"></script>
<style>{css}

.article-cover{{max-height:520px;width:100%;height:auto;aspect-ratio:auto;object-fit:contain;border-radius:16px;background:#f8f5ef}}
.article-hero{{margin:22px 0 24px}}.article-hero img{{display:block;margin:0 auto}}
.article-hero figcaption{{font:12px/1.6 system-ui,sans-serif;text-align:center;color:#536153;margin:7px auto 0}}
.illustration-hero{{display:flex;flex-direction:column;align-items:center}}
.illustration-hero .article-cover{{width:100%;height:auto;max-width:860px;max-height:none;aspect-ratio:8/5;object-fit:contain;background:#f9f6ef;box-shadow:0 10px 28px #2b352b0b}}
.concept-hero{{display:flex;flex-direction:column;align-items:center}}
.concept-hero .article-cover{{width:min(100%,340px);height:340px;aspect-ratio:1;object-fit:cover;object-position:left center;max-height:340px;box-shadow:0 10px 28px #2b352b12}}
@media(max-width:640px){{.concept-hero .article-cover{{width:min(100%,310px);height:min(82vw,310px)}}}}
.photo-v2-hero{{display:flex;flex-direction:column;align-items:center}}
.photo-v2-hero .article-cover{{display:block;width:100%;max-width:860px;height:auto;max-height:none;aspect-ratio:auto;object-fit:contain;object-position:center;box-shadow:0 10px 28px #2b352b0b}}
.article figure:not(.article-hero) img{{max-width:min(100%,650px);display:block;margin:0 auto;object-fit:contain;object-position:center}}
.article figure:not(.article-hero){{margin:24px 0}}
.article-toc{{margin:16px 0 28px;padding:0 18px;background:#fff;border:1px solid #e3e8df;border-radius:14px}}
.article-toc summary{{padding:15px 4px;cursor:pointer;font:700 14px/1.5 system-ui,sans-serif;color:#294332;min-height:44px}}
.article-toc nav{{border-top:1px solid #e3e8df;padding:10px 0 15px;max-height:285px;overflow-y:auto}}
.article-toc ol{{margin:4px 0;padding-left:22px}}.article-toc li{{margin:4px 0}}
.article-toc a{{display:inline-flex;align-items:center;min-height:36px;color:#24432d;text-underline-offset:3px}}
.article-disclosure{{margin:38px 0 12px;padding:0 18px;border:1px solid #e4e8e2;border-radius:14px;background:#fafbf8}}
.article-disclosure summary{{cursor:pointer;padding:15px 2px;min-height:48px;font-weight:650}}
.article-disclosure p{{font-size:14px;line-height:1.7;color:#35463b}}
.article>h1{{line-height:1.12;text-wrap:balance;overflow-wrap:break-word}}
.pattern-status{{font:600 13px/1.6 system-ui,sans-serif;padding:10px 14px;background:#f4f8f0;border-left:3px solid #6f906e;border-radius:8px}}
.author-bio{{display:flex;gap:16px;align-items:center;margin:30px 0;padding:18px;border:1px solid #dce7d6;border-radius:15px;background:#f8faf5}}
.author-initials{{display:grid;place-items:center;border-radius:50%;width:60px;height:60px;flex-shrink:0;background:#dce9d8;color:#345238;font-weight:750}}
.author-bio p{{margin:5px 0}}
@media(max-width:640px){{.article>h1{{font-size:clamp(30px,7.2vw,42px);line-height:1.13;letter-spacing:-.015em}}.article-hero{{margin:16px 0 20px}}.article-toc{{margin-bottom:20px}}.article-share{{gap:8px}}}}

.starfish-featured .article-cover{{width:min(100%,640px);max-height:none;height:auto;aspect-ratio:auto;object-fit:contain;margin:24px auto 34px;box-shadow:0 12px 40px #29342d0d}}
.starfish-featured figure img{{max-width:670px;margin:16px auto;object-fit:contain}}
.article figure{{margin:22px 0}}.article figure img{{width:100%;height:auto;border-radius:15px}}
.article ul{{padding-left:26px}}.article strong{{font-weight:700}}
.related-posts{{margin:32px 0;padding:22px;border:1px solid var(--line,#e5e7df);border-radius:16px;background:var(--white,#fff)}}
.article h2[id],.article h3[id],.article h4[id]{{scroll-margin-top:24px}}
.related-posts ul{{margin:12px 0 0;padding-left:22px}}.related-posts li{{margin:8px 0}}.related-posts a{{text-decoration:underline;text-underline-offset:3px}}
.article-share{{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:10px 0 24px}}.article-share-button{{min-height:44px;border:1px solid var(--green,#4f694c);background:transparent;color:var(--green,#4f694c);border-radius:25px;padding:8px 16px;font:600 14px/1.4 system-ui,sans-serif;cursor:pointer}}.article-share-button:hover,.article-share-button:focus-visible{{background:var(--green,#4f694c);color:white}}#article-share-status{{font-size:14px;color:var(--muted,#68736a)}}
.article-print-button{{min-height:44px;border:1px solid var(--line,#e5e7df);background:var(--white,#fff);color:var(--ink,#29342d);border-radius:25px;padding:8px 16px;font:600 14px/1.4 system-ui,sans-serif;cursor:pointer}}.article-print-button:hover,.article-print-button:focus-visible{{border-color:var(--green,#4f694c);color:var(--green,#4f694c)}}
@media print{{@page{{margin:16mm}}html,body{{background:white!important;color:#111!important;font:11pt/1.45 Georgia,serif!important}}header,footer,.back,.article-share,.article-toc,.related-posts,.article-privacy,.privacy-choice,.skip-link{{display:none!important}}main#content{{display:block!important;padding:0!important;margin:0!important}}.article{{max-width:none!important;width:100%!important;margin:0!important;padding:0!important;box-shadow:none!important;border:0!important;background:white!important}}.article-cover{{display:none!important}}.article h1{{font-size:24pt!important;margin:0 0 12pt!important}}.article h2{{font-size:16pt!important}}.article h3{{font-size:13pt!important}}.article h2,.article h3,.article h4{{break-after:avoid}}.article p,.article li{{orphans:3;widows:3}}.article figure img{{max-width:100%!important;height:auto!important;break-inside:avoid}}.article a{{color:#111!important;text-decoration:none!important}}.article>.btn{{display:none!important}}}}
.reading-progress{{position:fixed;top:0;left:0;right:0;height:4px;background:transparent;z-index:9999;pointer-events:none}}.reading-progress span{{display:block;height:100%;width:0;background:var(--green,#4f694c);transition:width .12s linear}}@media print{{.reading-progress{{display:none!important}}}}@media(prefers-reduced-motion:reduce){{.reading-progress span{{transition:none}}}}
.back-to-top{{position:fixed;z-index:65;right:18px;bottom:20px;padding:12px 17px;border:1px solid var(--line,#e5e7df);border-radius:999px;box-shadow:0 4px 18px #29342d22;background:var(--white,#fff);color:var(--green,#4f694c);font:700 14px system-ui,sans-serif;cursor:pointer}}.back-to-top:hover,.back-to-top:focus-visible{{background:var(--green,#4f694c);color:#fff}}.back-to-top[hidden]{{display:none!important}}@media print{{.back-to-top{{display:none!important}}}}@media(max-width:600px){{.back-to-top{{bottom:12px;right:12px}}}}
</style>
</head>
<body>
<a class="skip-link" href="#content">Skip to content</a>
<header><nav class="nav top-nav" aria-label="Main navigation"><a class="brand" href="{BASE}">CozyLoops ♡</a><div class="top-links" aria-label="Site pages"><a href="{BASE}#home">Home</a><a href="{BASE}#articles">Articles</a><a href="{BASE}categories/">Categories</a><a href="{BASE}about/">About</a><a href="{BASE}contact/">Contact</a></div><a class="nav-search-trigger" href="{BASE}#search-articles" aria-label="Search crochet articles" title="Search articles"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="10.8" cy="10.8" r="6.8"></circle><path d="m16 16 5 5"></path></svg></a></nav></header>
<div class="reading-progress" id="reading-progress" role="progressbar" aria-label="Article reading progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><span></span></div>
<button type="button" id="back-to-top" class="back-to-top" aria-label="Back to top" hidden>↑ Top</button>
<main id="content"><article class="{article_class}">
<a class="back" href="{BASE}#articles">← Back to all articles</a>
<div class="tag"><a href="{esc(category_url(category))}">{esc(category)}</a></div>
<h1>{esc(title)}</h1>
<p class="meta">{esc(byline)}</p>
<div class="article-share"><button type="button" id="article-share-button" class="article-share-button">Share this article</button><button type="button" id="article-print-button" class="article-print-button">Print / Save PDF</button><span id="article-share-status" role="status" aria-live="polite"></span></div>
<dialog id="article-pdf-ad-dialog" aria-labelledby="article-pdf-ad-title" style="width:min(92vw,560px);border:1px solid #e5e7df;border-radius:16px;padding:24px;color:#29342d;box-shadow:0 16px 48px #0003"><h2 id="article-pdf-ad-title">Before you save this article</h2><p>A quick ad helps support free crochet guides.</p><div id="hbagency_space_351114"></div><button type="button" id="article-pdf-continue" style="min-height:44px;margin-top:16px;padding:10px 18px;border:0;border-radius:24px;background:#4f694c;color:#fff;font:600 15px system-ui,sans-serif;cursor:pointer">Continue to PDF</button></dialog>
<p>{esc(description)}</p>
{image_html}
{toc_html}
{markdown(article_content)}
{('<details class="article-disclosure"><summary>About this guide and its illustrations</summary><p>' + linked_text(visual_note) + '</p></details>') if visual_note and is_draft else ''}
{original_status_html}
{author_bio_html}
{related_html}{internal_links_html}
<h2>Keep Creating</h2>
<p>Explore more crochet articles and patterns at CozyLoops.</p>
<a class="btn" href="{BASE}#articles">Browse all articles</a>
<section class="article-privacy" aria-label="Analytics preferences"><h2>Analytics preferences</h2><p id="article-consent-status" role="status">You can disable optional analytics for this browser at any time.</p><button type="button" id="article-privacy-opt-out" class="btn">Disable optional analytics</button></section>
</article></main>
<aside id="privacy-choice" class="privacy-choice" aria-label="Article cookie and privacy choices" hidden><strong>Help us improve CozyLoops?</strong><p>With your permission, we count this article view once per browser per day. We store no names, emails or IP addresses in our analytics table. You can decline and keep reading. Advertising partners such as HB Agency and its consent provider may use their own cookies for ad delivery and measurement; those choices are managed separately in the advertising provider's consent screen.</p><div class="actions"><button type="button" id="privacy-decline">Reject optional analytics</button><button type="button" class="accept" id="privacy-accept">Accept optional analytics</button><button type="button" id="privacy-ad-settings">Manage advertising cookies</button></div><p id="article-ad-consent-status" role="status" aria-live="polite"></p></aside>
<footer><div class="footer-inner"><div><a class="brand" href="{BASE}">CozyLoops ♡</a><p>Slow down, pick up your yarn, and create something lovely.</p></div><div><a href="{BASE}about/">About</a><a href="{BASE}contact/">Contact</a><a href="{BASE}privacy-policy/">Privacy Policy</a><a href="{BASE}terms/">Terms</a><a href="{BASE}disclosure/">Disclosure</a><a href="{BASE}cookie-policy/">Cookie Policy</a><a href="{BASE}sitemap/">Sitemap</a><a href="{BASE}sitemap.xml">XML Sitemap</a></div></div></footer>
</body></html>
''')



def category_slug(category):
    slug = re.sub(r"[^a-z0-9]+", "-", str(category or "").lower()).strip("-")
    return slug or "crochet-patterns"


def category_url(category):
    return BASE + "categories/" + category_slug(category) + "/"


def _listing_header():
    return (f'<header><nav class="nav top-nav" aria-label="Main navigation">'
            f'<a class="brand" href="{BASE}">CozyLoops ♡</a>'
            f'<div class="top-links" aria-label="Site pages">'
            f'<a href="{BASE}#home">Home</a><a href="{BASE}#articles">Articles</a>'
            f'<a href="{BASE}categories/">Categories</a><a href="{BASE}about/">About</a>'
            f'<a href="{BASE}contact/">Contact</a></div>'
            f'<a class="nav-search-trigger" href="{BASE}#search-articles" aria-label="Search crochet articles" title="Search articles">'
            f'<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="10.8" cy="10.8" r="6.8"></circle><path d="m16 16 5 5"></path></svg></a>'
            f'</nav></header>')


def _listing_footer():
    return (f'<footer><div class="footer-inner"><div><a class="brand" href="{BASE}">CozyLoops ♡</a>'
            f'<p>Slow down, pick up your yarn, and create something lovely.</p></div>'
            f'<div><a href="{BASE}about/">About</a><a href="{BASE}contact/">Contact</a>'
            f'<a href="{BASE}privacy-policy/">Privacy Policy</a><a href="{BASE}terms/">Terms</a>'
            f'<a href="{BASE}disclosure/">Disclosure</a><a href="{BASE}cookie-policy/">Cookie Policy</a>'
            f'<a href="{BASE}sitemap/">Sitemap</a><a href="{BASE}sitemap.xml">XML Sitemap</a></div></div></footer>')


def _article_card(item):
    slug = item["slug"]
    cover = safe_image(item.get("image_url"))
    category = str(item.get("category") or "Crochet Patterns")
    image = (f'<a class="card-media" href="{BASE}posts/{quote(slug)}/" data-post-slug="{esc(slug)}">'
             f'<img loading="lazy" src="{esc(cover)}" alt="{esc(item["title"])}" width="640" height="400" decoding="async"></a>') if cover else ""
    return (f'<article class="card">{image}<div class="card-body">'
            f'<span class="tag">{esc(category)}</span>'
            f'<h3><a href="{BASE}posts/{quote(slug)}/" data-post-slug="{esc(slug)}">{esc(item["title"])}</a></h3>'
            f'<p>{esc(seo_description(item))}</p>'
            f'<a class="text-link" href="{BASE}posts/{quote(slug)}/">Read article →</a>'
            f'</div></article>')


def grouped_categories(articles):
    groups = {}
    for item in articles:
        category = str(item.get("category") or "Crochet Patterns").strip() or "Crochet Patterns"
        groups.setdefault(category, []).append(item)
    return dict(sorted(groups.items(), key=lambda kv: kv[0].lower()))


def render_categories_index(articles, css):
    groups = grouped_categories(articles)
    cards = "".join(
        f'<article class="card"><div class="card-body"><span class="tag">{len(items)} article(s)</span>'
        f'<h3><a href="{esc(category_url(category))}">{esc(category)}</a></h3>'
        f'<p>Explore {esc(category.lower())} crochet articles and ideas.</p>'
        f'<a class="text-link" href="{esc(category_url(category))}">View category →</a></div></article>'
        for category, items in groups.items()
    )
    hub_cards = "".join(f'<article class="card"><h2><a href="{BASE}categories/{h}/">{esc(t)}</a></h2></article>' for h,t in INTERNAL_LINK_HUBS.items())
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Crochet Categories | CozyLoops</title>
<meta name="description" content="Browse CozyLoops crochet articles by category and style.">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{BASE}categories/">
<link rel="icon" type="image/svg+xml" href="{BASE}favicon.svg">
<script defer src="/scripts/site_navigation.js"></script>
<script defer src="/scripts/favorites.js"></script>
<style>{css}</style>
</head>
<body>
<a class="skip-link" href="#content">Skip to content</a>
{_listing_header()}
<main id="content"><section class="section"><div class="container">
<span class="eyebrow">Explore by style</span>
<h1>Crochet Categories</h1>
<p>{len(articles)} article(s) in {len(groups)} categories.</p>
<div class="grid">{cards}{hub_cards}</div>
</div></section></main>
{_listing_footer()}
</body>
</html>
"""


def render_category_page(category, items, css):
    cards = "".join(_article_card(item) for item in items)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(category)} Crochet Articles | CozyLoops</title>
<meta name="description" content="Browse {esc(category.lower())} crochet articles, patterns and ideas at CozyLoops.">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{esc(category_url(category))}">
<link rel="icon" type="image/svg+xml" href="{BASE}favicon.svg">
<script defer src="/scripts/site_navigation.js"></script>
<script defer src="/scripts/favorites.js"></script>
<style>{css}</style>
</head>
<body>
<a class="skip-link" href="#content">Skip to content</a>
{_listing_header()}
<main id="content"><section class="section"><div class="container">
<a class="text-link" href="{BASE}categories/">← All categories</a>
<h1>{esc(category)}</h1>
<p>{len(items)} article(s)</p>
<div class="grid">{cards}</div>
</div></section></main>
{_listing_footer()}
</body>
</html>
"""


def render_author_page(author, articles, css):
    """Bio page for one contributor, listing their articles."""
    items = [item for item in articles if resolve_author(item)["slug"] == author["slug"]]
    links = "".join(
        f'<li><a href="{BASE}posts/{quote(item["slug"])}/">{esc(item["title"])}</a></li>'
        for item in items
    )
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(author["name"])} | CozyLoops</title>
<meta name="description" content="{esc(author["bio"])}">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{esc(author["url"])}">
<link rel="icon" type="image/svg+xml" href="{BASE}favicon.svg">
<style>{css}</style>
</head>
<body>
<a class="skip-link" href="#content">Skip to content</a>
<header><nav class="nav top-nav" aria-label="Main navigation"><a class="brand" href="{BASE}">CozyLoops ♡</a><div class="top-links" aria-label="Site pages"><a href="{BASE}#home">Home</a><a href="{BASE}#articles">Articles</a><a href="{BASE}categories/">Categories</a><a href="{BASE}about/">About</a><a href="{BASE}contact/">Contact</a></div></nav></header>
<main id="content"><article class="article">
<a class="back" href="{BASE}#articles">← Back to all articles</a>
<h1>{esc(author["name"])}</h1>
<section class="author-bio" aria-label="About the editorial team"><span class="author-initials" aria-hidden="true">{esc(author["initials"])}</span><div><strong>{esc(author["name"])}</strong><p>{esc(author["bio"])} <a href="{BASE}contact/">Send a question or correction</a>.</p></div></section>
<h2>Articles by {esc(author["name"])} ({len(items)})</h2>
<ul>{links}</ul>
</article></main>
<footer><div class="footer-inner"><div><a class="brand" href="{BASE}">CozyLoops ♡</a><p>Slow down, pick up your yarn, and create something lovely.</p></div><div><a href="{BASE}about/">About</a><a href="{BASE}contact/">Contact</a><a href="{BASE}privacy-policy/">Privacy Policy</a><a href="{BASE}terms/">Terms</a><a href="{BASE}disclosure/">Disclosure</a><a href="{BASE}cookie-policy/">Cookie Policy</a><a href="{BASE}sitemap/">Sitemap</a><a href="{BASE}sitemap.xml">XML Sitemap</a></div></div></footer>
</body></html>
'''


def protect_published_urls(previous, current, approved_removals=None):
    """Fail closed if the Supabase API silently omits previously published pages.

    A successful HTTP 200 response with an incomplete list must not remove
    indexed pages, their internal links or sitemap entries. The owner may
    explicitly approve a deliberate removal using approved_page_removals.json.
    This check runs before any generated page is written or deleted.
    """
    if not isinstance(previous, list) or any(
        not isinstance(slug, str) or not SLUG.fullmatch(slug) for slug in previous
    ):
        raise RuntimeError("Invalid existing article manifest; refusing to republish")
    if len(set(previous)) != len(previous):
        raise RuntimeError("Duplicate URLs in existing article manifest; refusing to republish")
    if approved_removals is None:
        approved_removals = []
    if not isinstance(approved_removals, list) or any(
        not isinstance(slug, str) or not SLUG.fullmatch(slug) for slug in approved_removals
    ):
        raise RuntimeError("Invalid approved page removals list")
    if not current or len(set(current)) != len(current):
        raise RuntimeError("Empty or duplicate article export; preserving published site")
    missing = sorted(set(previous) - set(current) - set(approved_removals))
    if missing:
        raise RuntimeError(
            "Refusing to remove published article URLs without explicit approval: "
            + ", ".join(missing)
            + ". Check Supabase RLS, API availability and publication status first."
        )


def main():
    source = (ROOT / "index.html").read_text(encoding="utf-8")
    found = re.search(r"<style>(.*?)</style>", source, re.S)
    if not found:
        raise RuntimeError("Homepage stylesheet missing")
    css = found.group(1)
    articles = load_articles()
    output_root = ROOT / "posts"
    output_root.mkdir(exist_ok=True)
    manifest = output_root / "manifest.json"
    legacy_manifest = output_root / ".generated_slugs.json"
    # Corrupted manifests are an error, not a reason to silently forget URLs.
    if manifest.exists():
        previous = json.loads(manifest.read_text(encoding="utf-8"))
    elif legacy_manifest.exists():
        previous = json.loads(legacy_manifest.read_text(encoding="utf-8"))
    else:
        previous = []
    approval_file = ROOT / "content" / "approved_page_removals.json"
    approved_removals = json.loads(approval_file.read_text(encoding="utf-8")) if approval_file.exists() else []
    current = [item["slug"] for item in articles]
    protect_published_urls(previous, current, approved_removals)
    def sitemap_date(value):
        """Real CMS date as YYYY-MM-DD, or '' when absent/invalid. Never invent a date."""
        if not value:
            return ""
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date().isoformat()
        except (TypeError, ValueError):
            return ""

    sitemap = [(BASE, "")]
    sitemap += [(BASE + section + "/", "") for section in ("about", "contact", "privacy-policy", "terms", "disclosure", "cookie-policy", "sitemap")]
    for item in articles:
        slug = item["slug"]
        page_dir = output_root / slug
        page_dir.mkdir(parents=True, exist_ok=True)
        (page_dir / "index.html").write_text(render_page(item, css, articles), encoding="utf-8")
        lastmod = sitemap_date(item.get("updated_at") or item.get("published_at") or item.get("created_at"))
        sitemap.append((BASE + "posts/" + slug + "/", lastmod))
    categories_root = ROOT / "categories"
    categories_root.mkdir(exist_ok=True)
    groups = grouped_categories(articles)
    (categories_root / "index.html").write_text(render_categories_index(articles, css), encoding="utf-8")
    sitemap.append((BASE + "categories/", ""))
    for hub in INTERNAL_LINK_HUBS:
        sitemap.append((BASE + "categories/" + hub + "/", ""))
    live_category_slugs = set(INTERNAL_LINK_HUBS)
    for category, items in groups.items():
        slug = category_slug(category)
        live_category_slugs.add(slug)
        category_dir = categories_root / slug
        category_dir.mkdir(parents=True, exist_ok=True)
        (category_dir / "index.html").write_text(render_category_page(category, items, css), encoding="utf-8")
        category_lastmod = max((sitemap_date(a.get("updated_at") or a.get("published_at") or a.get("created_at")) for a in items), default="")
        sitemap.append((category_url(category), category_lastmod))
    for stale in categories_root.iterdir():
        if stale.is_dir() and stale.name not in live_category_slugs:
            stale_page = stale / "index.html"
            if stale_page.exists():
                stale_page.unlink()
            try: stale.rmdir()
            except OSError: pass
    for author in AUTHORS:
        author_dir = ROOT / "authors" / author["slug"]
        author_dir.mkdir(parents=True, exist_ok=True)
        (author_dir / "index.html").write_text(render_author_page(author, articles, css), encoding="utf-8")
        author_items = [a for a in articles if resolve_author(a)["slug"] == author["slug"]]
        author_lastmod = max((sitemap_date(a.get("updated_at") or a.get("published_at") or a.get("created_at")) for a in author_items), default="")
        sitemap.append((author["url"], author_lastmod))
    for slug in previous:
        if isinstance(slug, str) and SLUG.fullmatch(slug) and slug not in current:
            old = output_root / slug / "index.html"
            if old.exists():
                old.unlink()
                try: old.parent.rmdir()
                except OSError: pass
    manifest.write_text(json.dumps(sorted(current), indent=2) + "\n", encoding="utf-8")
    if legacy_manifest.exists():
        legacy_manifest.unlink()
    xml = '<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    for url, lastmod in sitemap:
        xml += "  <url><loc>" + esc(url) + "</loc>"
        if lastmod:
            xml += "<lastmod>" + lastmod + "</lastmod>"
        xml += "</url>\n"
    xml += "</urlset>\n"
    (ROOT / "sitemap.xml").write_text(xml, encoding="utf-8")
    # Keep human-readable sitemap in sync with real published catalog titles/URLs.
    html_sitemap = ROOT / "sitemap" / "index.html"
    if html_sitemap.is_file():
        current_markup = html_sitemap.read_text(encoding="utf-8")
        start_marker, end_marker = "<!-- cozy-article-list:start -->", "<!-- cozy-article-list:end -->"
        if start_marker not in current_markup or end_marker not in current_markup:
            raise RuntimeError("Human sitemap article list markers missing")
        entries = "".join(
            '<li><a href="' + BASE + 'posts/' + quote(item["slug"]) + '/">' +
            esc(item["title"]) + '</a></li>' for item in articles
        )
        updated_list = (start_marker + '<h2>All crochet articles (' + str(len(articles)) +
                        ')</h2><ol class="sitemap-articles">' + entries +
                        '</ol>' + end_marker)
        current_markup = re.sub(
            re.escape(start_marker) + r".*?" + re.escape(end_marker),
            lambda _: updated_list, current_markup, count=1, flags=re.S
        )
        html_sitemap.write_text(current_markup, encoding="utf-8")
    # Homepage: real article links in the raw HTML (inside <noscript>), so
    # crawlers that do not run JavaScript can discover every article.
    # Same marker pattern as the human sitemap page.
    home_path = ROOT / "index.html"
    home_markup = home_path.read_text(encoding="utf-8")
    home_start, home_end = "<!-- cozy-homepage-article-links:start -->", "<!-- cozy-homepage-article-links:end -->"
    if home_start not in home_markup or home_end not in home_markup:
        raise RuntimeError("Homepage article-link markers missing")
    home_entries = "".join(
        '<li><a href="' + BASE + 'posts/' + quote(item["slug"]) + '/">' +
        esc(item["title"]) + '</a></li>' for item in articles
    )
    home_updated = (home_start + '<nav aria-label="All crochet articles"><ol>' + home_entries +
                    '</ol></nav>' + home_end)
    home_markup = re.sub(
        re.escape(home_start) + r".*?" + re.escape(home_end),
        lambda _: home_updated, home_markup, count=1, flags=re.S
    )
    home_path.write_text(home_markup, encoding="utf-8")
    from security_policy import main as apply_security_policy
    apply_security_policy()
    print(f"Generated {len(current)} SEO article pages and sitemap entries")

if __name__ == "__main__":
    main()
