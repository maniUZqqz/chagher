# `coach_tools` — ابزارهای مربی

| پوشه | محتوا |
|---|---|
| `pages/` | `coach_tools_page` (میزبان)، `coach_tools_dashboard_page`، `manual_program_editor_page`، `exercise_library_page`، `templates_page`، `athletes_page` |
| `widgets/` | ویرایشگرها (`training_editor`، `nutrition_editor`، `optional_plan_editor`)، `exercise_picker`، `template_drawer`، `program_result_card`، `expired_athletes_carousel`، `coach_tools_common` (ویجت‌های مشترک) |
| `models/` | پیش‌نویسِ برنامه (`manual_program_models`)، ورزشکار، حرکت، تمپلیت |
| `data/coach_tools_api.dart` | تماس‌های HTTP |

جریان: داشبورد ⇒ «ساخت برنامهٔ دستی» ⇒ `ManualProgramEditorPage` (پیش‌نویسِ `ManualProgramDraft`) ⇒ `CoachToolsApi`/`ApiService` ⇒ `POST /api/programs/manual/`.
