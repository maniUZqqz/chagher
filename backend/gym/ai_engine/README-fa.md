# `gym/ai_engine` — هوشِ مصنوعی

| فایل | کار |
|---|---|
| `ai_generator.py` | زنجیرهٔ ارائه‌دهنده‌ها (`APIConfig`)، `call_model`، ساختِ پرامپت، `generate_program` |
| `edit_engine.py` | ویرایشِ برنامه با بازخوردِ کاربر |
| `ai_generator_Old.py`، `edit_engine_Old.py` | نسخه‌های قدیمی؛ **هیچ‌جا import نمی‌شوند** |

- پروتکل: API ِ سازگار با OpenAI (ابری، اولاما/vLLM محلی، یا «شنونده»).
- شکستِ یک ارائه‌دهنده ⇒ بعدی؛ همه شکست ⇒ خطا و بازگشتِ توکن (در ویو).
- این پوشه `__init__.py` ندارد (namespace package)؛ با `from ai_engine.ai_generator import …` import می‌شود.
