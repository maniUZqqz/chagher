# `gym/portfolio` — رزومه و نمونه‌کارِ تیم

صفحه‌های عمومیِ `/team/`، `/team/<نامک>/` (+ `pdf/` و `portfolio/`) و `/portfolio/`، با مدیریت در ادمین.

| فایل | کار |
|---|---|
| `models.py` | بخش‌های رزومه (`SocialLink`، `Experience`، `Education`، `Certification`، `Skill`، `LanguageSkill`، `Award`)، پروژه‌ها (`PortfolioProject`، `ProjectMember`، `ProjectImage`، `PortfolioCategory`). خودِ `TeamMember` در `app/models.py` است |
| `views.py` | `team_list`، `member_detail`، `member_pdf`، `portfolio_list`، `project_detail` (+ SEO/JSON-LD) |
| `admin.py` | ادمینِ اعضا با اینلاین‌های رزومه و پروژه‌ها |
| `urls.py`، `sitemaps.py` | مسیرها و sitemap |
| `thumbs.py`، `jalali.py`، `templatetags/` | بندانگشتی، تاریخِ فارسی، تگ‌های قالب |
| `templates/portfolio/` | قالب‌ها |

آزمون: `python manage.py test portfolio`.
