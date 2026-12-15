#!/usr/bin/env python3
"""Favorites (heart/localStorage) + category pages acceptance checks."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FavoritesCategoriesTests(unittest.TestCase):
    def test_favorites_script_and_page(self):
        js = (ROOT / "scripts/favorites.js").read_text(encoding="utf-8")
        self.assertIn("cozyloops:favorites:v1", js)
        self.assertIn("localStorage", js)
        self.assertIn("fav-btn", js)
        self.assertIn("/favorites/", js)
        page = (ROOT / "favorites/index.html").read_text(encoding="utf-8")
        self.assertIn('id="favoritesGrid"', page)
        self.assertIn("/scripts/favorites.js", page)
        self.assertIn('content="noindex,follow"', page)

    def test_homepage_and_articles_load_favorites(self):
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn("scripts/favorites.js", home)
        self.assertIn('href="/categories/"', home)
        posts = list((ROOT / "posts").glob("*/index.html"))
        self.assertTrue(posts)
        for post in posts:
            text = post.read_text(encoding="utf-8")
            if 'http-equiv="refresh"' in text:
                continue  # deliberate redirect page, not an article
            self.assertIn("/scripts/favorites.js", text, post)

    def test_category_pages_exist_and_link_articles(self):
        index = (ROOT / "categories/index.html").read_text(encoding="utf-8")
        self.assertIn("Crochet Categories", index)
        dirs = [d for d in (ROOT / "categories").iterdir() if d.is_dir()]
        self.assertGreaterEqual(len(dirs), 5)
        for d in dirs:
            page = (d / "index.html").read_text(encoding="utf-8")
            self.assertIn("https://cozyloops.site/posts/", page, d)
            self.assertIn("/scripts/favorites.js", page, d)
            self.assertIn(f"https://cozyloops.site/categories/{d.name}/", index, d)


if __name__ == "__main__":
    unittest.main(verbosity=2)
