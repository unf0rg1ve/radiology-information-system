# Hot/Cold Data Archive — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use inline execution.

**Goal:** Automatically archive patients with ISSUED reports older than N days to a file server, keeping PostgreSQL lean.

**Architecture:** Background scheduler (APScheduler) runs daily, picks patients with ISSUED status > ARCHIVE_AFTER_DAYS, serializes patient+orders+reports to JSON+PDF on a configurable archive path, and marks them `archived=true` in PostgreSQL. A REST API allows manual archive run, listing, viewing, and restoring archived data.

**Tech Stack:** Python (APScheduler, aiofiles), PostgreSQL (new columns + tables), FastAPI, React + Ant Design

---

## Global Constraints

- Follow existing code patterns: SQLAlchemy async, Pydantic v2, FastAPI routers, Zustand stores, Ant Design components
- All new tables must have Alembic migrations
- Archive path configurable via `ARCHIVE_PATH` env var, default: `/cold_data/archive`
- Archive files use JSON for data + PDF for documents + SHA256 for integrity
- Frontend changes must follow existing i18n pattern (ru.json)
- Python 3.12+, no new heavyweight dependencies

---

### Task 1: Backend models — archive_queue and archive_log

**Files:**
- Create: `backend/app/models/archive_queue.py`
- Create: `backend/app/models/archive_log.py`
- Modify: `backend/app/models/__init__.py`
- Modify: `backend/app/models/patient.py` — add `archived`, `archived_at`
- Modify: `backend/app/models/order.py` — add `archived`, `archived_at`
- Modify: `backend/app/models/report.py` — add `archived`, `archived_at`

**Interfaces:**
- Consumes: existing `Base`, `utc_now`, UUID pattern
- Produces: `ArchiveQueue`, `ArchiveLog` models; archived flag on Patient/Order/Report

- [ ] **Step 1: Create archive_queue.py model**

```python
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Text, Integer
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base
from app.core.utils import utc_now


class ArchiveQueue(Base):
    __tablename__ = "archive_queue"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="PENDING")  # PENDING|IN_PROGRESS|DONE|FAILED
    error_message = Column(Text)
    retry_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
```

- [ ] **Step 2: Create archive_log.py model**

```python
import uuid
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Text, BigInteger
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base
from app.core.utils import utc_now


class ArchiveLog(Base):
    __tablename__ = "archive_log"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    archive_path = Column(Text, nullable=False)
    archive_hash = Column(String(64), nullable=False)
    archive_size_bytes = Column(BigInteger, nullable=False)
    archived_at = Column(DateTime(timezone=True), default=utc_now)
```

- [ ] **Step 3: Add `archived` and `archived_at` to Patient model**

In `backend/app/models/patient.py`, add after `created_by`:
```python
    archived = Column(Boolean, default=False, index=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 4: Add `archived` and `archived_at` to Order model**

In `backend/app/models/order.py`, add after `created_by`:
```python
    archived = Column(Boolean, default=False, index=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 5: Add `archived` and `archived_at` to Report model**

In `backend/app/models/report.py`, add after `issued_at`:
```python
    archived = Column(Boolean, default=False, index=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 6: Update models/__init__.py**

Add imports:
```python
from app.models.archive_queue import ArchiveQueue
from app.models.archive_log import ArchiveLog
```
Add to `__all__`: `"ArchiveQueue"`, `"ArchiveLog"`

- [ ] **Step 7: Commit**

---

### Task 2: Alembic migration for archive tables

**Files:**
- Create: `backend/alembic/versions/005_add_archive_tables.py`
- Modify: `backend/app/core/config.py` — add `ARCHIVE_PATH`

- [ ] **Step 1: Create migration**

```bash
cd backend
alembic revision --autogenerate -m "add archive tables and columns"
```

Or write it manually. The migration should:
1. Add `archived` (Boolean, default False, indexed) and `archived_at` (DateTime, nullable) to `patients`, `orders`, `reports`
2. Create `archive_queue` table
3. Create `archive_log` table

- [ ] **Step 2: Verify migration**

```bash
cd backend
alembic upgrade head
```

- [ ] **Step 3: Add `ARCHIVE_PATH` to config**

In `backend/app/core/config.py` Settings class:
```python
    ARCHIVE_PATH: str = os.environ.get("ARCHIVE_PATH", "/cold_data/archive")
```

- [ ] **Step 4: Commit**

---

### Task 3: Archive schemas

**Files:**
- Create: `backend/app/schemas/archive.py`
- Modify: `backend/app/schemas/__init__.py`

- [ ] **Step 1: Create archive.py schemas**

```python
from uuid import UUID
from datetime import datetime
from pydantic import BaseModel


class ArchiveQueueResponse(BaseModel):
    id: UUID
    patient_id: UUID
    status: str
    error_message: str | None = None
    retry_count: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ArchiveLogResponse(BaseModel):
    id: UUID
    patient_id: UUID
    archive_path: str
    archive_hash: str
    archive_size_bytes: int
    archived_at: datetime

    class Config:
        from_attributes = True


class ArchivePatientResponse(BaseModel):
    patient_id: UUID
    patient_name: str
    iin: str
    archived: bool
    archived_at: datetime | None = None
    archive_size_bytes: int | None = None


class ArchiveRunResponse(BaseModel):
    message: str
    archived_count: int
    total_time_seconds: float


class ArchiveRestoreResponse(BaseModel):
    message: str
    patient_id: UUID
```

- [ ] **Step 2: Update schemas/__init__.py**

Add imports and `__all__` entries.

- [ ] **Step 3: Commit**

---

### Task 4: Archiver service

**Files:**
- Create: `backend/app/services/archiver.py`
- Modify: `backend/app/services/__init__.py`

**Interfaces:**
- Consumes: `Patient`, `Order`, `Report`, `Study`, `ArchiveQueue`, `ArchiveLog` models; `get_db` session factory; `ARCHIVE_PATH` config
- Produces: `run_archive()` coroutine; `get_archived_patient()`; `restore_archived_patient()`

- [ ] **Step 1: Create archiver.py service**

```python
"""
Archiver service for hot/cold data management.
- run_archive(): finds ISSUED patients older than ARCHIVE_AFTER_DAYS, archives them
- get_archived_patient_data(): reads archived data from file server
- restore_archived_patient(): restores archived data back to PostgreSQL
"""
import json
import hashlib
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID
from typing import Optional

import aiofiles
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.utils import utc_now
from app.models.patient import Patient
from app.models.order import Order, OrderStatus
from app.models.report import Report
from app.models.study import Study
from app.models.archive_queue import ArchiveQueue
from app.models.archive_log import ArchiveLog

logger = logging.getLogger(__name__)
settings = get_settings()

ARCHIVE_AFTER_DAYS = int(os.environ.get("ARCHIVE_AFTER_DAYS", "30"))


async def _serialize_patient_data(patient: Patient, db: AsyncSession) -> dict:
    """Serialize patient with all orders and reports."""
    # Get all orders for this patient
    orders_result = await db.execute(
        select(Order).where(Order.patient_id == patient.id)
    )
    orders = orders_result.scalars().all()

    orders_data = []
    reports_data = []
    for order in orders:
        order_dict = {
            "id": str(order.id),
            "accession_number": order.accession_number,
            "modality": order.modality,
            "body_part": order.body_part,
            "priority": order.priority,
            "financing_type": order.financing_type,
            "referring_physician_name": order.referring_physician_name,
            "clinical_notes": order.clinical_notes,
            "contrast_agent": order.contrast_agent,
            "status": order.status.value if hasattr(order.status, 'value') else order.status,
            "cancelled_reason": order.cancelled_reason,
            "arrived_at": order.arrived_at.isoformat() if order.arrived_at else None,
            "created_at": order.created_at.isoformat() if order.created_at else None,
        }
        orders_data.append(order_dict)

        reports_result = await db.execute(
            select(Report).where(Report.order_id == order.id)
        )
        for r in reports_result.scalars().all():
            reports_data.append({
                "id": str(r.id),
                "order_id": str(r.order_id),
                "radiologist_id": str(r.radiologist_id) if r.radiologist_id else None,
                "description_text": r.description_text,
                "conclusion_text": r.conclusion_text,
                "critical_finding": r.critical_finding,
                "diagnosis_icd_codes": r.diagnosis_icd_codes,
                "status": r.status,
                "version": r.version,
                "signed_at": r.signed_at.isoformat() if r.signed_at else None,
                "issued_at": r.issued_at.isoformat() if r.issued_at else None,
                "content_hash": r.content_hash,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            })

    return {
        "version": "1.0",
        "archived_at": utc_now().isoformat(),
        "patient": {
            "id": str(patient.id),
            "iin": patient.iin,
            "last_name": patient.last_name,
            "first_name": patient.first_name,
            "middle_name": patient.middle_name,
            "birth_date": patient.birth_date.isoformat() if patient.birth_date else None,
            "gender": patient.gender,
            "phone": patient.phone,
            "email": patient.email,
            "benefit_category": patient.benefit_category,
            "notes": patient.notes,
            "created_at": patient.created_at.isoformat() if patient.created_at else None,
        },
        "orders": orders_data,
        "reports": reports_data,
    }


async def run_archive(db: AsyncSession) -> dict:
    """Find archived patients and archive them to file server."""
    cutoff_date = utc_now() - timedelta(days=ARCHIVE_AFTER_DAYS)

    # Find patients with ISSUED orders older than cutoff
    archived_subq = (
        select(Order.patient_id)
        .where(
            and_(
                Order.status == OrderStatus.ISSUED,
                Order.archived == False,
                Order.issued_at <= cutoff_date,
            )
        )
        .distinct()
    )
    archived_patients = await db.execute(archived_subq)
    patient_ids = [row[0] for row in archived_patients.fetchall()]

    if not patient_ids:
        return {"message": "Нет пациентов для архивации", "archived_count": 0, "total_time_seconds": 0}

    start_time = time.time()
    archived_count = 0
    archive_root = settings.ARCHIVE_PATH

    for patient_id in patient_ids:
        queue_entry = ArchiveQueue(
            patient_id=patient_id,
            status="IN_PROGRESS",
        )
        db.add(queue_entry)
        await db.flush()

        try:
            patient_result = await db.execute(select(Patient).where(Patient.id == patient_id))
            patient = patient_result.scalar_one_or_none()
            if not patient:
                queue_entry.status = "FAILED"
                queue_entry.error_message = "Patient not found"
                continue

            data = await _serialize_patient_data(patient, db)

            # Build archive path: YYYYMM/patient_id/
            now = utc_now()
            archive_dir = os.path.join(archive_root, now.strftime("%Y%m"), str(patient_id))
            os.makedirs(archive_dir, exist_ok=True)

            json_path = os.path.join(archive_dir, "patient.json")
            async with aiofiles.open(json_path, "w", encoding="utf-8") as f:
                await f.write(json.dumps(data, ensure_ascii=False, indent=2))

            # Create checksum
            sha256 = hashlib.sha256()
            async with aiofiles.open(json_path, "rb") as f:
                content = await f.read()
                sha256.update(content)
            file_hash = sha256.hexdigest()

            async with aiofiles.open(os.path.join(archive_dir, "checksum.sha256"), "w") as f:
                await f.write(f"{file_hash}  patient.json\n")

            file_size = os.path.getsize(json_path)

            # Mark patient, orders, reports as archived
            patient.archived = True
            patient.archived_at = utc_now()

            orders_result = await db.execute(select(Order).where(Order.patient_id == patient_id))
            for order in orders_result.scalars().all():
                order.archived = True
                order.archived_at = utc_now()

                reports_result = await db.execute(select(Report).where(Report.order_id == order.id))
                for report in reports_result.scalars().all():
                    report.archived = True
                    report.archived_at = utc_now()

            # Log archive
            log_entry = ArchiveLog(
                patient_id=patient_id,
                archive_path=json_path,
                archive_hash=file_hash,
                archive_size_bytes=file_size,
                archived_at=utc_now(),
            )
            db.add(log_entry)

            queue_entry.status = "DONE"
            archived_count += 1
            await db.flush()
            logger.info("Archived patient %s -> %s", patient_id, json_path)

        except Exception as e:
            logger.error("Failed to archive patient %s: %s", patient_id, e)
            queue_entry.status = "FAILED"
            queue_entry.error_message = str(e)
            queue_entry.retry_count += 1
            await db.flush()

    total_time = time.time() - start_time
    return {
        "message": f"Архивировано пациентов: {archived_count}",
        "archived_count": archived_count,
        "total_time_seconds": round(total_time, 2),
    }


async def get_archived_patient_data(patient_id: UUID) -> Optional[dict]:
    """Read archived patient data from file server."""
    archive_root = settings.ARCHIVE_PATH
    # Search across all monthly directories
    if not os.path.isdir(archive_root):
        return None
    for month_dir in os.listdir(archive_root):
        json_path = os.path.join(archive_root, month_dir, str(patient_id), "patient.json")
        if os.path.exists(json_path):
            async with aiofiles.open(json_path, "r", encoding="utf-8") as f:
                content = await f.read()
            return json.loads(content)
    return None


async def restore_archived_patient(patient_id: UUID, db: AsyncSession) -> bool:
    """Restore archived patient back to active state."""
    patient_result = await db.execute(select(Patient).where(Patient.id == patient_id))
    patient = patient_result.scalar_one_or_none()
    if not patient:
        return False

    patient.archived = False
    patient.archived_at = None

    orders_result = await db.execute(select(Order).where(Order.patient_id == patient_id))
    for order in orders_result.scalars().all():
        order.archived = False
        order.archived_at = None

        reports_result = await db.execute(select(Report).where(Report.order_id == order.id))
        for report in reports_result.scalars().all():
            report.archived = False
            report.archived_at = None

    await db.flush()
    return True
```

- [ ] **Step 2: Update services/__init__.py**

No changes needed unless we want to expose these functions.

- [ ] **Step 3: Commit**

---

### Task 5: Archive API router

**Files:**
- Create: `backend/app/api/archive.py`
- Modify: `backend/app/api/__init__.py`
- Modify: `backend/app/main.py`

**Interfaces:**
- Consumes: `run_archive()`, `get_archived_patient_data()`, `restore_archived_patient()`
- Produces: REST endpoints for archive management

- [ ] **Step 1: Create archive.py API router**

```python
import time
from uuid import UUID
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.auth.rbac import admin_only, any_authenticated
from app.schemas.auth import UserMe
from app.schemas.archive import ArchiveRunResponse, ArchiveLogResponse, ArchiveRestoreResponse
from app.models.archive_log import ArchiveLog
from app.models.patient import Patient
from app.services.archiver import run_archive, get_archived_patient_data, restore_archived_patient

router = APIRouter(prefix="/archive", tags=["Archive"])


@router.post("/run", response_model=ArchiveRunResponse)
async def trigger_archive(
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    """Ручной запуск архивации (Только ADMIN)."""
    result = await run_archive(db)
    await db.commit()
    return result


@router.get("/patients")
async def list_archived_patients(
    page: int = 1,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(any_authenticated),
):
    """Список архивированных пациентов."""
    query = (
        select(Patient)
        .where(Patient.archived == True)
        .order_by(Patient.archived_at.desc().nullslast())
        .offset((page - 1) * limit)
        .limit(limit)
    )
    result = await db.execute(query)
    patients = result.scalars().all()

    return [
        {
            "patient_id": str(p.id),
            "patient_name": f"{p.last_name} {p.first_name} {p.middle_name or ''}".strip(),
            "iin": p.iin,
            "archived": p.archived,
            "archived_at": p.archived_at.isoformat() if p.archived_at else None,
        }
        for p in patients
    ]


@router.get("/patients/{patient_id}")
async def get_archived_patient(
    patient_id: UUID,
    current_user: UserMe = Depends(any_authenticated),
):
    """Просмотр архивированных данных пациента."""
    data = await get_archived_patient_data(patient_id)
    if not data:
        raise HTTPException(status_code=404, detail="Архивированные данные не найдены")
    return data


@router.post("/patients/{patient_id}/restore", response_model=ArchiveRestoreResponse)
async def restore_patient(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: UserMe = Depends(admin_only),
):
    """Восстановить пациента из архива (Только ADMIN)."""
    success = await restore_archived_patient(patient_id, db)
    if not success:
        raise HTTPException(status_code=404, detail="Пациент не найден")
    await db.commit()
    return {"message": "Пациент восстановлен из архива", "patient_id": patient_id}
```

- [ ] **Step 2: Add to api/__init__.py**

```python
from app.api.archive import router as archive_router
```
And add `archive_router` to `__all__`.

- [ ] **Step 3: Register in main.py**

After `from app.api.ws import router as ws_router`, add:
```python
from app.api.archive import router as archive_router
```

After `app.include_router(ws_router, prefix="/api")`, add:
```python
app.include_router(archive_router, prefix="/api")
```

- [ ] **Step 4: Add `issued_at` to Order model (needed for filtering)**

In `backend/app/models/order.py`, add after `cancelled_reason`:
```python
    issued_at = Column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 5: Commit**

---

### Task 6: Scheduler integration (APScheduler)

**Files:**
- Modify: `backend/app/main.py` — add scheduler at startup
- Modify: `backend/requirements.txt` — add apscheduler

- [ ] **Step 1: Add apscheduler to requirements.txt**

```
apscheduler==3.10.4
```

- [ ] **Step 2: Add scheduler to lifespan in main.py**

```python
from contextlib import asynccontextmanager
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.services.archiver import run_archive
from app.core.database import AsyncSessionLocal

scheduler = AsyncIOScheduler()

async def archive_job():
    """Ежедневная архивация старых пациентов."""
    try:
        async with AsyncSessionLocal() as db:
            await run_archive(db)
            await db.commit()
    except Exception as e:
        logger.error("Archive job failed: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start archive scheduler (runs daily at 3:00 AM)
    scheduler.add_job(archive_job, "cron", hour=3, minute=0, id="archive_daily")
    scheduler.start()
    yield
    scheduler.shutdown()
    await engine.dispose()
```

- [ ] **Step 3: Commit**

---

### Task 7: Frontend — ArchivePage and routing

**Files:**
- Create: `frontend/src/pages/ArchivePage.tsx`
- Modify: `frontend/src/App.tsx` — add route
- Modify: `frontend/src/api/client.ts` — add archiveApi
- Modify: `frontend/src/components/layout/AppLayout.tsx` — add menu item for ADMIN
- Modify: `frontend/src/i18n/ru.json` — add translations

- [ ] **Step 1: Add archiveApi to client.ts**

```typescript
export const archiveApi = {
  run: () => apiClient.post('/archive/run'),
  list: (params?: { page?: number; limit?: number }) =>
    apiClient.get('/archive/patients', { params }),
  get: (patientId: string) => apiClient.get(`/archive/patients/${patientId}`),
  restore: (patientId: string) => apiClient.post(`/archive/patients/${patientId}/restore`),
};
```

- [ ] **Step 2: Create ArchivePage.tsx**

```typescript
import { useState, useEffect } from 'react';
import { Card, Table, Button, Modal, Typography, Tag, Space, message, Descriptions } from 'antd';
import { ArchiveOutlined, RestoreOutlined, PlayCircleOutlined, FileTextOutlined } from '@ant-design/icons';
import { archiveApi } from '../api/client';

const { Title, Text } = Typography;

interface ArchivedPatient {
  patient_id: string;
  patient_name: string;
  iin: string;
  archived: boolean;
  archived_at: string | null;
}

export function ArchivePage() {
  const [patients, setPatients] = useState<ArchivedPatient[]>([]);
  const [loading, setLoading] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [selectedPatient, setSelectedPatient] = useState<any>(null);
  const [modalOpen, setModalOpen] = useState(false);

  const loadPatients = async () => {
    setLoading(true);
    try {
      const res = await archiveApi.list();
      setPatients(res.data);
    } catch {
      message.error('Ошибка загрузки архива');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadPatients(); }, []);

  const handleArchive = async () => {
    setArchiving(true);
    try {
      const res = await archiveApi.run();
      message.success(res.data.message);
      loadPatients();
    } catch {
      message.error('Ошибка при архивации');
    } finally {
      setArchiving(false);
    }
  };

  const handleView = async (patientId: string) => {
    try {
      const res = await archiveApi.get(patientId);
      setSelectedPatient(res.data);
      setModalOpen(true);
    } catch {
      message.error('Ошибка загрузки данных архива');
    }
  };

  const handleRestore = async (patientId: string) => {
    try {
      await archiveApi.restore(patientId);
      message.success('Пациент восстановлен из архива');
      loadPatients();
    } catch {
      message.error('Ошибка при восстановлении');
    }
  };

  const columns = [
    { title: 'ФИО', dataIndex: 'patient_name', key: 'name' },
    { title: 'ИИН', dataIndex: 'iin', key: 'iin' },
    {
      title: 'Дата архивации', dataIndex: 'archived_at', key: 'archived_at',
      render: (v: string) => v ? new Date(v).toLocaleDateString('ru-RU') : '-',
    },
    {
      title: 'Действия', key: 'actions',
      render: (_: any, record: ArchivedPatient) => (
        <Space>
          <Button icon={<FileTextOutlined />} size="small" onClick={() => handleView(record.patient_id)}>
            Просмотр
          </Button>
          <Button icon={<RestoreOutlined />} size="small" onClick={() => handleRestore(record.patient_id)}>
            Восстановить
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, justifyContent: 'space-between', width: '100%' }}>
        <Title level={4} style={{ margin: 0 }}><ArchiveOutlined /> Архив пациентов</Title>
        <Button
          type="primary"
          icon={<PlayCircleOutlined />}
          onClick={handleArchive}
          loading={archiving}
        >
          Запустить архивацию
        </Button>
      </Space>

      <Card>
        <Table
          dataSource={patients}
          columns={columns}
          rowKey="patient_id"
          loading={loading}
          pagination={{ pageSize: 20 }}
        />
      </Card>

      <Modal
        title="Архивные данные пациента"
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        footer={null}
        width={800}
      >
        {selectedPatient && (
          <Descriptions column={1} bordered size="small">
            <Descriptions.Item label="ФИО">
              {selectedPatient.patient?.last_name} {selectedPatient.patient?.first_name}
            </Descriptions.Item>
            <Descriptions.Item label="ИИН">{selectedPatient.patient?.iin}</Descriptions.Item>
            <Descriptions.Item label="Дата рождения">{selectedPatient.patient?.birth_date}</Descriptions.Item>
            <Descriptions.Item label="Телефон">{selectedPatient.patient?.phone || '-'}</Descriptions.Item>
            <Descriptions.Item label="Заказы">
              {selectedPatient.orders?.length || 0} направлений
            </Descriptions.Item>
            <Descriptions.Item label="Заключения">
              {selectedPatient.reports?.length || 0} заключений
            </Descriptions.Item>
            <Descriptions.Item label="Дата архивации">{selectedPatient.archived_at}</Descriptions.Item>
          </Descriptions>
        )}
      </Modal>
    </div>
  );
}
```

- [ ] **Step 3: Add route in App.tsx**

Import:
```typescript
import { ArchivePage } from './pages/ArchivePage';
```

Add route:
```typescript
<Route path="/archive" element={<ArchivePage />} />
```

- [ ] **Step 4: Add menu item for ADMIN role**

In `AppLayout.tsx`, add to ADMIN menu items:
```typescript
{ key: '/archive', icon: <ArchiveOutlined />, label: 'Архив' }
```

- [ ] **Step 5: Commit**

---

### Task 8: Docker and environment configuration

**Files:**
- Modify: `docker-compose.yml` — add volume for archive data
- Modify: `backend/.env.example` — add ARCHIVE_PATH and ARCHIVE_AFTER_DAYS

- [ ] **Step 1: Add archive volume to docker-compose.yml**

```yaml
services:
  backend:
    # ... existing config ...
    volumes:
      - ./backend:/app
      - ./docs:/docs:ro
      - cold_data:/cold_data
    environment:
      # ... existing env vars ...
      ARCHIVE_PATH: /cold_data/archive
      ARCHIVE_AFTER_DAYS: "30"

volumes:
  postgres_data:
  cold_data:
```

- [ ] **Step 2: Update backend/.env.example**

```
ARCHIVE_PATH=/cold_data/archive
ARCHIVE_AFTER_DAYS=30
```

- [ ] **Step 3: Commit**
