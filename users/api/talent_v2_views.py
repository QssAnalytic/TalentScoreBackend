import logging

import environ
from django.db import transaction
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.helpers.cv_extract import read_cv
from users.helpers.talent_v2 import score_v2
from users.models import ReportModel, UserAccount
from users.permissions import CanCreateReportPermission
from users.utils.random_unique_key_utils import generate_unique_random_key

logger = logging.getLogger('talent_score.report')
env = environ.Env()

MAX_CV_BYTES = 8 * 1024 * 1024


class TalentScoreV2APIView(APIView):
    """Score the redesigned talent questionnaire and store the report."""
    permission_classes = [IsAuthenticated, CanCreateReportPermission]

    def post(self, request):
        answers = request.data.get('answers')
        if not isinstance(answers, dict):
            return Response({'detail': 'answers is required'}, status=status.HTTP_400_BAD_REQUEST)
        data = score_v2(answers)
        key = generate_unique_random_key()
        with transaction.atomic():
            user = UserAccount.objects.select_for_update().get(id=request.user.id)
            user.report_test = True
            user.save(update_fields=['report_test'])
            ReportModel.objects.create(
                user=user,
                general_questions={'version': 2, 'answers': answers},
                education_score=data['education']['score'],
                language_score=data['language']['score'],
                special_skills_score=data['special']['score'],
                sport_score=data['sport']['score'],
                work_experiance_score=data['work']['score'],
                program_score=data['program']['score'],
                file_key=key,
            )
        return Response({'data': data, 'report_key': key})


class CvExtractAPIView(APIView):
    """Read an uploaded CV and return pre-filled answers for the v2 questionnaire.
    The file is read in memory and not stored."""
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser]

    def post(self, request):
        f = request.FILES.get('file')
        if not f:
            return Response({'detail': 'file is required'}, status=status.HTTP_400_BAD_REQUEST)
        if f.size > MAX_CV_BYTES:
            return Response({'detail': 'too_large'}, status=status.HTTP_400_BAD_REQUEST)
        name = (f.name or '').lower()
        if not name.endswith(('.pdf', '.docx', '.txt')):
            return Response({'detail': 'unsupported'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = read_cv(name, f.read(), env('api_key', default=''))
        except Exception:
            logger.exception('CV import failed')
            return Response({'detail': 'unreadable'}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        return Response(result)
