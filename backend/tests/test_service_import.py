from io import BytesIO
from pathlib import Path
from openpyxl import Workbook
from sqlalchemy import select, func
import pytest
from app.services.service_import import parse_workbook, template_bytes
from app.models.service import Service


def test_template_and_invalid_rows():
    rows, errors = parse_workbook(template_bytes())
    assert len(rows) == 1 and not errors
    assert rows[0]['values']['modality'] == 'CT'
    book = Workbook()
    book.active.append(['Код услуги', 'Наименование услуги', 'Модальность', 'Платная цена'])
    book.active.append(['BAD', 'Тест', 'CT', '=1+1'])
    output = BytesIO(); book.save(output)
    rows, errors = parse_workbook(output.getvalue())
    assert not rows and len(errors) == 1


def test_supplied_workbook_keeps_historical_prices_separate():
    source = Path('/docs/src/tarifikator-prilozhenii.xlsx')
    if not source.exists():
        source = Path(__file__).resolve().parents[2] / 'docs/src/tarifikator-prilozhenii.xlsx'
    assert source.exists(), 'Проверочный тарификатор отсутствует'
    rows, errors = parse_workbook(source.read_bytes())
    assert not errors and len(rows) >= 170
    assert len({row['values']['code_gombp'] for row in rows}) == len(rows)
    assert all('tariff_paid' not in row['values'] and 'tariff_gombp' not in row['values'] for row in rows)
    assert any(row['metadata']['historical_price_kzt'] for row in rows)


@pytest.mark.asyncio
async def test_preview_then_versioned_idempotent_import(client, test_db, auth_headers):
    source = Service(code_gombp='LOCAL-CT-1', name_ru='Старое название', modality='CT', duration_min=20,
                     tariff_reference={'offers': [{'amount_kzt': '12000'}]}, import_metadata={'source': 'original'})
    test_db.add(source); await test_db.flush()
    content = template_bytes()
    files = {'file': ('template.xlsx', content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')}
    response = await client.post('/api/refs/service-import', headers=auth_headers, files=files, data={'update_existing': 'true'})
    assert response.status_code == 200, response.text
    assert response.json()['update'] == 1 and source.is_active
    assert await test_db.scalar(select(func.count()).select_from(Service).where(Service.code_gombp == 'LOCAL-CT-1')) == 1
    applied = await client.post('/api/refs/service-import', headers=auth_headers, files=files, data={'apply': 'true', 'update_existing': 'true'})
    assert applied.status_code == 200, applied.text
    assert not source.is_active and source.name_ru == 'Старое название'
    again = await client.post('/api/refs/service-import', headers=auth_headers, files=files, data={'apply': 'true', 'update_existing': 'true'})
    assert again.status_code == 200 and again.json()['skip'] == 1
    assert await test_db.scalar(select(func.count()).select_from(Service).where(Service.code_gombp == 'LOCAL-CT-1')) == 2
    book = Workbook()
    book.active.append(['Код услуги', 'Наименование услуги', 'Модальность'])
    book.active.append(['LOCAL-CT-1', 'Второе обновление', 'CT'])
    output = BytesIO(); book.save(output)
    files['file'] = ('updated.xlsx', output.getvalue(), files['file'][2])
    response = await client.post('/api/refs/service-import', headers=auth_headers, files=files, data={'apply': 'true', 'update_existing': 'true'})
    assert response.status_code == 200, response.text
    active = await test_db.scalar(select(Service).where(Service.code_gombp == 'LOCAL-CT-1', Service.is_active.is_(True)))
    assert active.legacy_service_id == source.id
    assert active.tariff_reference == source.tariff_reference and active.import_metadata == source.import_metadata
