-- CozyLoops: PDF-download click tracking (2026-12-11, Houssam approved).
-- Run in Supabase SQL Editor. Extends record_cozyloop_view to also accept
-- page_key 'pdf/post/<slug>' for published articles (Print / Save PDF intent).
-- Existing 'home' and 'post/<slug>' behaviour is unchanged.
CREATE OR REPLACE FUNCTION public.record_cozyloop_view(p_page text, p_visitor uuid)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = ''
AS $$
DECLARE allowed boolean;
BEGIN
  IF p_page IS NULL OR length(p_page)>190 OR p_visitor IS NULL THEN RETURN false; END IF;
  IF p_page = 'home' THEN
    allowed := true;
  ELSIF p_page ~ '^post/[a-z0-9]+(-[a-z0-9]+)*$' THEN
    SELECT EXISTS (
      SELECT 1 FROM public.articles
      WHERE slug = substr(p_page,6) AND status = 'published'
    ) INTO allowed;
  ELSIF p_page ~ '^pdf/post/[a-z0-9]+(-[a-z0-9]+)*$' THEN
    SELECT EXISTS (
      SELECT 1 FROM public.articles
      WHERE slug = substr(p_page,10) AND status = 'published'
    ) INTO allowed;
  ELSE
    allowed := false;
  END IF;
  IF NOT allowed THEN RETURN false; END IF;
  INSERT INTO public.page_views(view_date,page_key,visitor_hash)
  VALUES ((now() AT TIME ZONE 'utc')::date,p_page,md5(p_visitor::text))
  ON CONFLICT(view_date,page_key,visitor_hash) DO NOTHING;
  RETURN true;
END $$;

REVOKE ALL ON FUNCTION public.record_cozyloop_view(text,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.record_cozyloop_view(text,uuid) TO anon, authenticated;

-- Reading PDF counts (SQL Editor / MCP execute_sql):
--   SELECT substr(page_key,10) AS slug, count(*) AS pdf_downloads
--   FROM public.page_views WHERE page_key LIKE 'pdf/post/%'
--   GROUP BY page_key ORDER BY pdf_downloads DESC;
-- Last 7 days: add AND view_date >= (now() AT TIME ZONE 'utc')::date - 6
