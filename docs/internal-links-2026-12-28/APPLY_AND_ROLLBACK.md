# تطبيق الروابط الداخلية + الاسترجاع — CozyLoops
Repo: houssamel4ur-lang/crochet — GitHub فقط cloud browser، حساب owner houssamel4ur-lang (never museapple, never PC). لا حذف أي شيء.

## 1) Rollback أولاً (قبل أي تغيير)
- من main الحالي أنشئ branch: `backup-before-internal-links-2026-12-28`
- سجل SHA ديال main الحالي وبلغ به. الاسترجاع = إعادة main لهاد branch/SHA (أو revert لcommits التطبيق)، بلا حذف branch.

## 2) Hubs (7 صفحات جاهزة في hubs/categories/<key>/index.html)
crochet-tops (21), car-accessories (18), amigurumi-small-projects (6), scarves-hats-winter (19), granny-square (6), beginners (1), gothic-pants (3، بلا ذكر دولة).
- ارفع كل ملف لنفس المسار categories/<key>/index.html في repo. إلا كان المسار موجود أصلاً بمحتوى مولّد من build، ما تعوضش بلا ما تتحقق من بنية الموقع: في هاد الحالة طبّق نفس المحتوى عبر مصدر التوليد (categories) ماشي overwrite أعمى.

## 3) روابط المقالات (74)
- internal-links-map.csv/json: كل slug عندو hub + 3 روابط من نفس التجميع.
- article-snippets.json: قسم Keep Creating جاهز لكل مقالة (رابط hub + 3 روابط وصفية).
- أضف القسم قبل خاتمة كل مقالة عبر مصدرها الحالي (Supabase/github_articles.json/HTML مولّد حسب بنية الموقع)، بلا تكرار إلا كان القسم موجود.

## 4) Homepage
- homepage-snippet.html: روابط 7 hubs + أهم 10 مقالات. أضفه لقسم ظاهر في الصفحة الرئيسية.

## 5) تحقق
- build/tests خضراء، ثم live: homepage، كل hub (7)، وعينة مقالات من كل تجميع فيها 3 روابط + hub.
- بلغ: SHA backup، commits التطبيق، روابط live، وطريقة الاسترجاع بالضبط.

## ملاحظة تنفيذ
هاد الحزمة وجدها subagent؛ النشر نفسه خاصو cloud browser بحساب owner، وهو غير متاح للsubagent، فكيتنفذ من parent.
