#!/usr/bin/env python3
"""Idempotently apply the 2026-12-28 internal-links package to static pages."""
import html, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import build_seo as B
ROOT = B.ROOT
def titles():
    out=[]
    for page in sorted((ROOT/'posts').glob('*/index.html')):
        m=re.search(r'<h1[^>]*>(.*?)</h1>', page.read_text(encoding='utf-8',errors='ignore'), re.S)
        t=re.sub(r'<[^>]+>','',m.group(1)).strip() if m else ''
        out.append({'slug':page.parent.name,'title':html.unescape(t)})
    return out
def main():
    arts=titles(); rows=B.load_internal_links(); changed=missing=0
    for slug in rows:
        page=ROOT/'posts'/slug/'index.html'
        if not page.exists():
            print('MISSING',slug); missing+=1; continue
        s=page.read_text(encoding='utf-8'); block=B.render_internal_links(slug,arts)
        s2=re.sub(r'<!-- internal-links-2026-12-28:start -->.*?<!-- internal-links-2026-12-28:end -->',block,s,flags=re.S) if 'internal-links-2026-12-28:start' in s else s.replace('</main>',block+'</main>',1)
        if s2!=s: page.write_text(s2,encoding='utf-8'); changed+=1
    home=ROOT/'index.html'; s=home.read_text(encoding='utf-8')
    snippet=(ROOT/'docs/internal-links-2026-12-28/homepage-snippet.html').read_text(encoding='utf-8').strip()
    wrapped='<!-- internal-links-2026-12-28:homepage:start -->\n'+snippet+'\n<!-- internal-links-2026-12-28:homepage:end -->'
    if 'internal-links-2026-12-28:homepage:start' in s:
        s=re.sub(r'<!-- internal-links-2026-12-28:homepage:start -->.*?<!-- internal-links-2026-12-28:homepage:end -->',wrapped,s,flags=re.S)
    else:
        anchor='<section class="section feature" id="about">'
        assert anchor in s, 'homepage about anchor not found'
        s=s.replace(anchor,wrapped+'\n'+anchor,1)
    home.write_text(s,encoding='utf-8')
    sm=ROOT/'sitemap.xml'; x=sm.read_text(encoding='utf-8')
    for hub in B.INTERNAL_LINK_HUBS:
        url=B.BASE+'categories/'+hub+'/'
        if url not in x:
            x=x.replace('</urlset>','  <url><loc>'+url+'</loc></url>\n</urlset>',1)
    sm.write_text(x,encoding='utf-8')
    print(f'articles_in_map={len(rows)} changed={changed} missing={missing} homepage=ok sitemap_hubs={sum(1 for h in B.INTERNAL_LINK_HUBS if B.BASE+"categories/"+h+"/" in x)}')
if __name__=='__main__': main()
