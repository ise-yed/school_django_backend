from rest_framework.routers import DefaultRouter

from apps.assessments.api.v1.views.assessment import (
    AssessmentAuditLogViewSet,
    AssessmentScoreViewSet,
    AssessmentViewSet,
)

router = DefaultRouter()
router.register(r"scores", AssessmentScoreViewSet, basename="assessment-score")
router.register(r"audit-logs", AssessmentAuditLogViewSet, basename="assessment-audit-log")
router.register(r"", AssessmentViewSet, basename="assessment")

urlpatterns = router.urls