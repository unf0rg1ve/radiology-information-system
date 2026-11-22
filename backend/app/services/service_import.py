"""Bounded XLSX import. Parsing never writes to the catalogue."""
from io import BytesIO
from decimal import Decimal, InvalidOperation
from zipfile import ZipFile, BadZipFile
import re
import json
from pathlib import Path

from openpyxl import Workbook, load_workbook
from pydantic import ValidationError
from app.schemas.service import ServiceCreate

HEADERS = {
    'code_gombp': ['Код услуги', 'Код ГОБМП', 'Код'],
    'name_ru': ['Наименование услуги', 'Наименование', 'Название услуги'],
    'modality': ['Модальность'],
    'body_part': ['Область исследования'],
    'tariff_gombp': ['Тариф ГОБМП'],
    'tariff_osms': ['Тариф ОСМС'],
    'tariff_paid': ['Платная цена', 'Платно'],
    'duration_min': ['Длительность, мин'],
    'contrast_agent': ['Контраст'],
}
MODALITIES = {'CT', 'MR', 'CR', 'DX', 'US', 'MG', 'RF'}


def parse_legacy(book):
    """The supplied 2014 workbook: first Russian sheet only; never promote historical costs to live prices."""
    sheet = next((s for s in book if s.title == 'Тарификатор_рус'), None)
    if sheet is None:
        return None
    settings_path = Path('/docs/refs/service-catalog-settings.json')
    if not settings_path.exists():
        settings_path = Path(__file__).resolve().parents[3] / 'docs/refs/service-catalog-settings.json'
    overrides = json.loads(settings_path.read_text(encoding='utf-8')).get('modality_overrides', {}) if settings_path.exists() else {}
    rows, errors, seen = [], [], set()
    for number, cells in enumerate(sheet.iter_rows(max_row=5002, max_col=12, values_only=True), 1):
        code = str(cells[1] or '').strip()
        if not re.fullmatch(r'C03\.\d{3}\.(004|005|006|007)', code) or '.000.' in code:
            continue
        if number > 5001:
            raise ValueError('Слишком много строк')
        if code in seen:
            continue  # The appendix repeats four services in other sections.
        seen.add(code)
        modality = {'004': 'US', '005': 'CR', '006': 'CT', '007': 'MR'}[code[-3:]]
        name = str(cells[2] or '').strip()
        if code[-3:] == '005' and 'маммограф' in name.lower():
            modality = 'MG'
        modality = overrides.get(code, modality)
        try:
            if str(cells[3] or '').startswith('='):
                raise ValueError('Формула стоимости')
            amount = Decimal(str(cells[3])) if cells[3] is not None else None
            if amount is not None and (not amount.is_finite() or amount < 0):
                raise ValueError('Некорректная стоимость')
            values = ServiceCreate(code_gombp=code, name_ru=name, modality=modality).model_dump(exclude_unset=True)
            rows.append({'source': f'{sheet.title}, строка {number}', 'values': values,
                         'metadata': {'format': 'kz-tariff-2014', 'sheet': sheet.title, 'row': number,
                                      'historical_price_kzt': str(amount) if amount is not None else None,
                                      'notice': 'Исторический тарификатор 2013–2014. Не действующая цена центра; модальность по разделу документа, требует проверки.'}})
        except (ValueError, InvalidOperation):
            errors.append({'source': f'{sheet.title}, строка {number}', 'message': 'Некорректная строка тарификатора'})
    return rows, errors


def normalize(value):
    return re.sub(r'[^\w]', '', str(value or '').lower())


def template_bytes():
    book = Workbook()
    sheet = book.active
    sheet.title = 'Услуги'
    sheet.append([labels[0] for labels in HEADERS.values()])
    sheet.append(['LOCAL-CT-1', 'КТ грудной клетки', 'CT', 'Грудная клетка', None, None, 15000, 20, 'Нет'])
    sheet.freeze_panes = 'A2'
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 25
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def parse_workbook(content: bytes):
    if len(content) > 10 * 1024 * 1024:
        raise ValueError('Файл должен быть не больше 10 МБ')
    try:
        with ZipFile(BytesIO(content)) as archive:
            if len(archive.infolist()) > 1000 or sum(i.file_size for i in archive.infolist()) > 100 * 1024 * 1024:
                raise ValueError('Слишком большой распакованный документ')
        book = load_workbook(BytesIO(content), read_only=True, data_only=False)
    except (BadZipFile, OSError, KeyError) as exc:
        raise ValueError('Не удалось прочитать XLSX. Используйте загружаемый шаблон.') from exc
    rows, errors, seen = [], [], set()
    try:
        legacy = parse_legacy(book)
        if legacy is not None:
            return legacy
        for sheet in book:
            mapping = None
            for number, cells in enumerate(sheet.iter_rows(max_row=5002, max_col=50, values_only=True), 1):
                if mapping is None:
                    if number > 30:
                        break
                    mapping = {key: index for index, value in enumerate(cells)
                               for key, aliases in HEADERS.items()
                               if normalize(value) in {normalize(key), *(normalize(a) for a in aliases)}}
                    if not {'code_gombp', 'name_ru', 'modality'} <= mapping.keys():
                        mapping = None
                    continue
                if number > 5001:
                    raise ValueError('Не более 5000 строк на лист. Разделите файл.')
                if not any(cells):
                    continue
                values = {key: cells[index] for key, index in mapping.items() if cells[index] is not None}
                location = f'{sheet.title}, строка {number}'
                try:
                    if any(isinstance(v, str) and v.startswith('=') for v in values.values()):
                        raise ValueError('Формулы не допускаются: вставьте значения')
                    for key in ('code_gombp', 'name_ru', 'modality', 'body_part'):
                        if key in values:
                            values[key] = str(values[key]).strip()
                    values['modality'] = values.get('modality', '').upper()
                    if values['modality'] not in MODALITIES:
                        raise ValueError('Укажите модальность: CT, MR, CR, DX, US, MG или RF')
                    for key in ('tariff_gombp', 'tariff_osms', 'tariff_paid'):
                        if key in values:
                            values[key] = Decimal(str(values[key]).replace('\u00a0', '').replace(' ', '').replace(',', '.'))
                    if 'contrast_agent' in values:
                        text = str(values['contrast_agent']).strip().lower()
                        if text not in {'да', 'нет', 'true', 'false', '1', '0'}:
                            raise ValueError('Контраст: Да или Нет')
                        values['contrast_agent'] = text in {'да', 'true', '1'}
                    service = ServiceCreate(**values)
                    identity = (service.code_gombp, service.modality)
                    if identity in seen:
                        raise ValueError('Повтор кода и модальности в документе')
                    seen.add(identity)
                    rows.append({'source': location, 'values': service.model_dump(exclude_unset=True)})
                except (ValueError, InvalidOperation, ValidationError):
                    errors.append({'source': location, 'message': 'Проверьте обязательные поля, уникальность кода, модальность, цены (до 2 знаков), длительность и отсутствие формул.'})
        if not rows and not errors:
            raise ValueError('Не найдены столбцы «Код услуги», «Наименование услуги», «Модальность». Скачайте шаблон.')
        return rows, errors
    finally:
        book.close()
