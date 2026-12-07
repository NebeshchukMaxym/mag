"""Strict CSV/XLSX transactional imports with preview-before-commit and replay guard.

Only a well-defined data vocabulary is accepted; existing records are never
silently overwritten. File size, decompression and row limits avoid huge input.
"""
import csv
import hashlib
import io
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from zipfile import ZipFile, BadZipFile
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import (StudentGroup, Student, CompetencyProfile, Criterion,
                     Assessment, AssessmentValue, CompetencyQuiz, QuizQuestion, DataImportBatch)

HEADERS = {
    'groups': ['code', 'name'],
    'students': ['group_code', 'student_code', 'display_name'],
    'scores': ['group_code', 'student_code', 'profile_id', 'criterion_name', 'value'],
    'questions': ['quiz_id', 'text', 'option_1', 'option_2', 'option_3', 'option_4', 'correct', 'difficulty'],
}
MAX_SIZE = 1024 * 1024
MAX_ROWS = 500


def parse_file(filename, raw):
    if not raw or len(raw) > MAX_SIZE:
        raise ValueError('Файл порожній або перевищує 1 МБ.')
    filename = filename.lower()
    if filename.endswith('.csv'):
        try:
            content = raw.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('CSV має бути у кодуванні UTF-8.') from exc
        try:
            dialect = csv.Sniffer().sniff(content[:2048], delimiters=',;\t')
            reader = csv.reader(io.StringIO(content), dialect)
            lines = list(reader)
        except csv.Error as exc:
            raise ValueError('Невірний формат CSV.') from exc
    elif filename.endswith('.xlsx'):
        try:
            with ZipFile(io.BytesIO(raw)) as archive:
                if sum(z.file_size for z in archive.infolist()) > 8 * 1024 * 1024:
                    raise ValueError('Завеликий розпакований Excel-файл.')
        except BadZipFile as exc:
            raise ValueError('Пошкоджений XLSX-файл.') from exc
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ValueError('Потрібна бібліотека openpyxl: pip install -r requirements.txt') from exc
        try:
            wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            sheet = wb.active
            lines = list(sheet.iter_rows(min_row=1, max_row=MAX_ROWS + 2, values_only=True))
            wb.close()
        except Exception as exc:
            raise ValueError('Не вдалося прочитати таблицю Excel.') from exc
    else:
        raise ValueError('Допустимі лише файли .csv або .xlsx.')
    if not lines:
        raise ValueError('Файл не містить заголовків.')
    columns = [str(x or '').strip().lower() for x in lines[0]]
    if len(set(columns)) != len(columns):
        raise ValueError('Заголовки стовпців не повинні повторюватися.')
    rows = []
    for raw_row in lines[1:]:
        cells = [str(x).strip() if x is not None else '' for x in raw_row]
        if not any(cells):
            continue
        if len(rows) >= MAX_ROWS:
            raise ValueError('Ліміт — 500 записів у одному файлі.')
        if len(cells) > len(columns) and any(cells[len(columns):]):
            raise ValueError(f'Рядок {len(rows)+2}: забагато значень.')
        rows.append(dict(zip(columns, (cells+['']*len(columns))[:len(columns)])))
    if not rows:
        raise ValueError('У файлі немає рядків даних.')
    return columns, rows


def _nonempty(row, key, n, max_len=150):
    value = row.get(key, '').strip()
    if not value or len(value) > max_len or any(ord(char) < 32 for char in value):
        raise ValueError(f'Рядок {n}: некоректне поле {key}.')
    return value


def _int(value, label):
    try:
        n = int(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f'Некоректне значення {label}.') from exc
    if str(n) != str(value).strip():
        raise ValueError(f'Некоректне значення {label}.')
    return n


def prepare(kind, filename, raw, owner):
    if kind not in HEADERS:
        raise ValueError('Невідомий тип імпорту.')
    columns, rows = parse_file(filename, raw)
    if set(columns) != set(HEADERS[kind]):
        raise ValueError('Очікуються стовпці: ' + ', '.join(HEADERS[kind]))
    digest = hashlib.sha256(kind.encode() + b':' + raw).hexdigest()
    if DataImportBatch.objects.filter(owner=owner, kind=kind, digest=digest).exists():
        raise ValueError('Цей файл уже було імпортовано. Повторне завантаження заблоковано.')
    prepared = []
    seen = set()
    if kind == 'groups':
        used = set(StudentGroup.objects.filter(created_by=owner).values_list('code', flat=True))
        for n, row in enumerate(rows, 2):
            code = _nonempty(row, 'code', n, 30)
            name = _nonempty(row, 'name', n, 120)
            if code in seen or code in used:
                raise ValueError(f'Рядок {n}: група {code} вже існує або повторюється.')
            seen.add(code)
            prepared.append({'code': code, 'name': name})
    elif kind == 'students':
        groups = {g.code: g for g in StudentGroup.objects.filter(created_by=owner, is_archived=False)}
        for n, row in enumerate(rows, 2):
            group_code = _nonempty(row, 'group_code', n, 30)
            code = _nonempty(row, 'student_code', n, 30)
            name = _nonempty(row, 'display_name', n, 150)
            group = groups.get(group_code)
            if group is None:
                raise ValueError(f'Рядок {n}: група {group_code} не знайдена серед активних.')
            key = (group.pk, code)
            if key in seen or Student.objects.filter(group=group, code=code).exists():
                raise ValueError(f'Рядок {n}: дубль студента {code} у групі {group_code}.')
            seen.add(key)
            prepared.append({'group': group, 'code': code, 'name': name})
    elif kind == 'scores':
        groups = {g.code: g for g in StudentGroup.objects.filter(created_by=owner, is_archived=False)}
        profiles = {p.pk: p for p in CompetencyProfile.objects.filter(created_by=owner, is_archived=False)}
        batches = defaultdict(dict)
        for n, row in enumerate(rows, 2):
            group_code = _nonempty(row, 'group_code', n, 30)
            group = groups.get(group_code)
            if not group:
                raise ValueError(f'Рядок {n}: групу {group_code} не знайдено.')
            code = _nonempty(row, 'student_code', n, 30)
            student = Student.objects.filter(group=group, code=code, is_archived=False).first()
            if not student:
                raise ValueError(f'Рядок {n}: студента {code} не знайдено.')
            profile_id = _int(_nonempty(row, 'profile_id', n, 15), 'profile_id')
            profile = profiles.get(profile_id)
            if not profile:
                raise ValueError(f'Рядок {n}: профіль недоступний.')
            criterion_name = _nonempty(row, 'criterion_name', n)
            criterion = Criterion.objects.filter(profile=profile, name=criterion_name).first()
            if not criterion:
                raise ValueError(f'Рядок {n}: критерій «{criterion_name}» відсутній у профілі.')
            try:
                value = Decimal(_nonempty(row, 'value', n, 30).replace(',', '.'))
            except InvalidOperation as exc:
                raise ValueError(f'Рядок {n}: некоректна оцінка.') from exc
            if not value.is_finite() or value.as_tuple().exponent < -2 or not criterion.minimum <= value <= criterion.maximum:
                raise ValueError(f'Рядок {n}: оцінка поза шкалою або має більше двох знаків після коми.')
            key = (student.pk, profile.pk)
            if criterion.pk in batches[key]:
                raise ValueError(f'Рядок {n}: критерій дублюється.')
            batches[key][criterion.pk] = (criterion, value, student, profile)
        for scores in batches.values():
            student, profile = next(iter(scores.values()))[2:]
            if set(scores) != set(profile.criteria.values_list('pk', flat=True)):
                raise ValueError(f'Неповні оцінки для студента {student.code} / профілю {profile.pk}.')
            prepared.append({'student': student, 'profile': profile,
                             'scores': [(c, v) for c, v, _, _ in scores.values()]})
    else:  # questions
        quizzes = {q.pk: q for q in CompetencyQuiz.objects.filter(created_by=owner, is_published=False)}
        for n, row in enumerate(rows, 2):
            quiz_id = _int(_nonempty(row, 'quiz_id', n, 12), 'quiz_id')
            quiz = quizzes.get(quiz_id)
            if not quiz:
                raise ValueError(f'Рядок {n}: тест недоступний або вже опублікований.')
            text = _nonempty(row, 'text', n, 3000)
            options = [_nonempty(row, f'option_{j}', n, 1000) for j in range(1, 5)]
            correct = _int(_nonempty(row, 'correct', n, 1), 'correct')
            difficulty = _nonempty(row, 'difficulty', n, 8).lower()
            if correct not in (1, 2, 3, 4) or difficulty not in ('easy', 'medium', 'hard'):
                raise ValueError(f'Рядок {n}: правильна відповідь 1–4, складність easy/medium/hard.')
            key = (quiz_id, text)
            if key in seen or QuizQuestion.objects.filter(quiz=quiz, text=text).exists():
                raise ValueError(f'Рядок {n}: повторне запитання.')
            seen.add(key)
            prepared.append({'quiz': quiz, 'text': text, 'options': options,
                             'correct_index': correct-1, 'difficulty': difficulty})
    return {'kind': kind, 'digest': digest, 'rows': prepared, 'file_rows': len(rows)}


@transaction.atomic
def apply_import(plan, owner):
    kind = plan['kind']
    if DataImportBatch.objects.select_for_update().filter(owner=owner, kind=kind, digest=plan['digest']).exists():
        raise ValueError('Цей файл уже імпортовано.')
    created = 0
    for item in plan['rows']:
        if kind == 'groups':
            obj = StudentGroup(created_by=owner, code=item['code'], name=item['name'])
            obj.full_clean()
            obj.save()
        elif kind == 'students':
            obj = Student(group=item['group'], code=item['code'], display_name=item['name'])
            obj.full_clean()
            obj.save()
        elif kind == 'scores':
            a = Assessment(student=item['student'], profile=item['profile'], created_by=owner,
                           status=Assessment.COMPLETE)
            a.full_clean()
            a.save()
            for c, value in item['scores']:
                record = AssessmentValue(assessment=a, criterion=c, value=value)
                record.full_clean()
                record.save()
        else:
            q = QuizQuestion(quiz=item['quiz'], text=item['text'], options=item['options'],
                             correct_index=item['correct_index'], difficulty=item['difficulty'])
            q.full_clean()
            q.save()
        created += 1
    DataImportBatch.objects.create(owner=owner, kind=kind, digest=plan['digest'], count=created)
    return created
