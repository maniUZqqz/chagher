# -*- coding: utf-8 -*-
"""ابزارهای مربی برای اپِ فلاتر (نسخهٔ ۲، ۱۴۰۵/۰۸/۱۰).

مسیرها (همه فقط برای حسابِ مربی):
    GET  api/coach/athletes/                 پروفایل‌ها، هر کدام با همهٔ برنامه‌ها و وضعیتِ اعتبار
    GET  api/coach/renewals/                 صفِ «برنامه‌های تمام‌شده» برای داشبورد
    POST api/coach/renewals/dismiss/         «فعلاً بی‌خیال» — {program_id} یا {athlete_id}
    GET/POST              api/coach-templates/       تمپلیت‌های خودِ مربی + عمومی‌های مدیر
    GET/PUT/PATCH/DELETE  api/coach-templates/<id>/  فقط تمپلیتِ خودِ مربی ویرایش/حذف می‌شود
"""
import logging

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import coach_profiles as cp
from . import coach_templates as ct
from .models import ClientProgram, CoachTemplate, GymClient
from .permissions import IsCoach

logger = logging.getLogger(__name__)


class CoachAthletesView(APIView):
    """پروفایلِ ورزشکارها: مشخصات، تعدادِ برنامه و همهٔ برنامه‌ها با تاریخ و اعتبار."""
    permission_classes = [IsCoach]

    def get(self, request):
        """فهرستِ ورزشکارانِ مربی با برنامه‌هایشان؛ پارامترِ q جست‌وجو."""
        rows = cp.athletes_with_programs(request.user, request.query_params.get('q', ''))
        return Response({'count': len(rows), 'results': rows})


class CoachRenewalsView(APIView):
    """ورزشکارهایی که اعتبارِ آخرین برنامه‌شان تمام شده (برای داشبورد)."""
    permission_classes = [IsCoach]

    def get(self, request):
        """صفِ تمدید: ورزشکارانی که برنامه‌شان تمام‌شده یا نزدیکِ پایان است."""
        rows = cp.renewal_queue(request.user)
        return Response({'count': len(rows), 'results': rows})


class CoachRenewalDismissView(APIView):
    """ورزشکار از صفِ تمدید برداشته می‌شود؛ پروفایل و سابقه می‌ماند."""
    permission_classes = [IsCoach]

    def post(self, request):
        """یک مورد از صفِ تمدید را «رد/پنهان» می‌کند (program_id یا athlete_id)."""
        program = None
        program_id = request.data.get('program_id')
        athlete_id = request.data.get('athlete_id')
        if program_id:
            program = ClientProgram.objects.filter(pk=program_id).filter(
                Q(user=request.user) | Q(gym_client__gym_owner=request.user)).first()
        elif athlete_id:
            client = GymClient.objects.filter(pk=athlete_id, gym_owner=request.user).first()
            if client is not None:
                program = cp.programs_of(request.user, client).order_by('-created_at', '-id').first()
        if program is None:
            return Response({'error': 'برنامه پیدا نشد.'}, status=status.HTTP_404_NOT_FOUND)
        if program.renewal_dismissed_at is None:
            program.renewal_dismissed_at = timezone.now()
            program.save(update_fields=['renewal_dismissed_at', 'updated_at'])
        return Response({'dismissed': True, 'program_id': program.id})


def _visible_templates(user):
    """تمپلیت‌های فعالِ قابلِ دیدن برای کاربر: عمومی (بدونِ مالک) + ساختهٔ خودش."""
    return CoachTemplate.objects.filter(is_active=True).filter(
        Q(owner__isnull=True) | Q(owner=user))


class CoachTemplateListView(APIView):
    """فهرست و ساختِ تمپلیتِ برنامهٔ مربی."""
    permission_classes = [IsCoach]

    def get(self, request):
        """فهرستِ تمپلیت‌های قابلِ دیدنِ مربی."""
        rows = [ct.serialize(t, request.user) for t in _visible_templates(request.user)]
        return Response({'count': len(rows), 'results': rows})

    def post(self, request):
        """تمپلیتِ تازه می‌سازد (محتوا پیش از ذخیره اعتبارسنجی می‌شود)."""
        # اعتبارسنجیِ محتوا: coach_templates.validate_payload
        try:
            fields, content = ct.validate_payload(request.data)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        template = CoachTemplate.objects.create(owner=request.user, content=content, **fields)
        return Response(ct.serialize(template, request.user), status=status.HTTP_201_CREATED)


class CoachTemplateDetailView(APIView):
    """خواندن، ویرایش و حذفِ یک تمپلیت."""
    permission_classes = [IsCoach]

    def _get(self, request, template_id):
        """تمپلیتِ قابلِ دیدنِ template_id یا None."""
        return _visible_templates(request.user).filter(pk=template_id).first()

    def get(self, request, template_id):
        """جزئیاتِ تمپلیت؛ نبود ⇒ ۴۰۴."""
        template = self._get(request, template_id)
        if template is None:
            return Response({'error': 'تمپلیت پیدا نشد.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(ct.serialize(template, request.user))

    def _edit(self, request, template_id):
        """ویرایشِ (کامل یا جزئی) تمپلیتِ خودِ کاربر؛ مالکِ دیگر ⇒ ۴۰۳."""
        template = self._get(request, template_id)
        if template is None:
            return Response({'error': 'تمپلیت پیدا نشد.'}, status=status.HTTP_404_NOT_FOUND)
        if template.owner_id != request.user.id:
            return Response({'error': 'تمپلیتِ عمومی را فقط مدیر از پنلِ مدیریت عوض می‌کند.'},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            fields, content = ct.validate_payload(request.data, instance=template)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        for key, value in fields.items():
            setattr(template, key, value)
        template.content = content
        template.save()
        return Response(ct.serialize(template, request.user))

    def put(self, request, template_id):
        """ویرایشِ کاملِ تمپلیت."""
        return self._edit(request, template_id)

    def patch(self, request, template_id):
        """ویرایشِ جزئیِ تمپلیت."""
        return self._edit(request, template_id)

    def delete(self, request, template_id):
        """حذفِ تمپلیتِ خودِ کاربر (تمپلیتِ عمومی/دیگران ⇒ ۴۰۳)."""
        template = self._get(request, template_id)
        if template is None:
            return Response({'error': 'تمپلیت پیدا نشد.'}, status=status.HTTP_404_NOT_FOUND)
        if template.owner_id != request.user.id:
            return Response({'error': 'تمپلیتِ عمومی را فقط مدیر حذف می‌کند.'},
                            status=status.HTTP_403_FORBIDDEN)
        template.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
