from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("groups/new/", views.group_create, name="group_create"),
    path("groups/<int:pk>/", views.group_detail, name="group_detail"),
    path("groups/<int:pk>/edit/", views.group_edit, name="group_edit"),
    path("groups/<int:pk>/archive/", views.group_archive_toggle, name="group_archive_toggle"),
    path("groups/<int:group_pk>/students/<int:pk>/edit/", views.student_edit, name="student_edit"),
    path("groups/<int:group_pk>/students/<int:pk>/archive/", views.student_archive_toggle, name="student_archive_toggle"),
    path("profiles/new/", views.profile_create, name="profile_create"),
    path("profiles/<int:pk>/", views.profile_detail, name="profile_detail"),
    path("profiles/<int:pk>/copy/", views.profile_copy, name="profile_copy"),
    path("profiles/<int:profile_pk>/criteria/<int:pk>/edit/", views.criterion_edit, name="criterion_edit"),
    path("assessments/new/", views.assessment_create, name="assessment_create"),
    path("assessments/<int:pk>/", views.assessment_detail, name="assessment_detail"),
    path("analysis/", views.analysis_create, name="analysis_create"),
    path("analysis/<int:pk>/", views.analysis_detail, name="analysis_detail"),
]

# Stage 4 routes extend historic URL names without replacing them.
urlpatterns += [
    path("analysis/<int:pk>/analytics/", views.analysis_analytics, name="analysis_analytics"),
    path("analysis/<int:pk>/report/", views.analysis_report, name="analysis_report"),
    path("analysis/<int:pk>/export/pdf/", views.analysis_export_pdf, name="analysis_export_pdf"),
    path("analysis/<int:pk>/export/excel/", views.analysis_export_xlsx, name="analysis_export_xlsx"),
]

# Stage 5: scenario and grid sensitivity experiments from stored data only.
urlpatterns += [
    path("analysis/<int:pk>/sensitivity/", views.analysis_sensitivity, name="analysis_sensitivity"),
    path("analysis/<int:pk>/sensitivity/csv/", views.analysis_sensitivity_csv, name="analysis_sensitivity_csv"),
]


# Stage 6: each teacher grants access to a specific student.
from . import student_views
urlpatterns += [
    path("groups/<int:group_pk>/students/<int:pk>/account/", student_views.student_account, name="student_account"),
    path("groups/<int:group_pk>/students/<int:pk>/account/toggle/", student_views.student_account_toggle, name="student_account_toggle"),
    path("groups/<int:group_pk>/students/<int:pk>/account/password/", student_views.student_account_password, name="student_account_password"),
    path("my-results/", student_views.student_portal, name="student_portal"),
]

# Stage 9: question bank, student testing and teacher-controlled grade transfer.
from . import quiz_views
urlpatterns += [
    path("quizzes/", quiz_views.quiz_list, name="quiz_list"),
    path("quizzes/new/", quiz_views.quiz_create, name="quiz_create"),
    path("quizzes/<int:pk>/", quiz_views.quiz_detail, name="quiz_detail"),
    path("quizzes/<int:pk>/questions/<int:question_pk>/delete/",
         quiz_views.quiz_question_delete, name="quiz_question_delete"),
    path("quizzes/<int:pk>/publish/", quiz_views.quiz_publish, name="quiz_publish"),
    path("quizzes/<int:pk>/toggle/", quiz_views.quiz_toggle, name="quiz_toggle"),
    path("quizzes/<int:pk>/import/", quiz_views.quiz_import, name="quiz_import"),
    path("quizzes/<int:pk>/sessions/<int:student_pk>/reset/", quiz_views.quiz_reset_session, name="quiz_reset_session"),
    path("my-quizzes/", quiz_views.my_quizzes, name="my_quizzes"),
    path("my-quizzes/<int:pk>/", quiz_views.quiz_take, name="quiz_take"),
    path("my-quizzes/<int:pk>/result/", quiz_views.quiz_result, name="quiz_result"),
]

# Stage 12: descriptive comparison of ranking methods from immutable snapshots.
from . import comparison_views
urlpatterns += [
    path("comparisons/", comparison_views.comparison_overview, name="comparison_overview"),
    path("analysis/<int:pk>/compare/", comparison_views.analysis_comparison, name="analysis_comparison"),
    path("analysis/<int:pk>/compare/export/csv/", comparison_views.comparison_csv, name="comparison_csv"),
]

# Stages 14–16: explainable learning plans, robust scenario research and audit.
from . import advanced_views
urlpatterns += [
    path('analysis/<int:pk>/learning-plans/', advanced_views.plans, name='learning_plans'),
    path('my-results/learning-plan/<int:pk>/', advanced_views.my_plan, name='my_learning_plan'),
    path('analysis/<int:pk>/experiments/', advanced_views.experiments, name='experiments'),
    path('analysis/<int:pk>/experiments/csv/', advanced_views.experiments_csv, name='experiments_csv'),
    path('audit/', advanced_views.audit_log, name='audit_log'),
]

# Stages 17–22: collective expert AHP, competence areas, measurement quality,
# group comparison, transactional import and reproducible research reports.
from . import stage17_22_views
urlpatterns += [
    path('expert-panels/', stage17_22_views.panels, name='expert_panels'),
    path('expert-panels/<int:pk>/', stage17_22_views.panel_detail, name='panel_detail'),
    path('profiles/<int:pk>/areas/', stage17_22_views.competence_areas, name='competence_areas'),
    path('quizzes/<int:pk>/quality/', stage17_22_views.quality, name='quiz_quality'),
    path('research/group-comparison/', stage17_22_views.group_comparison, name='group_comparison'),
    path('research/import/', stage17_22_views.data_import, name='data_import'),
    path('analysis/<int:pk>/research/', stage17_22_views.research_report, name='research_report'),
]
