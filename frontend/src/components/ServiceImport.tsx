import { useState } from 'react';
import { Alert, Button, Checkbox, Modal, Space, Table, Typography, Upload, message } from 'antd';
import { UploadOutlined } from '@ant-design/icons';
import { apiClient } from '../api/client';

export function ServiceImport({ onImported }: { onImported: () => void }) {
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [updateExisting, setUpdateExisting] = useState(false);
  const [preview, setPreview] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const run = async (apply: boolean) => {
    if (!file) return;
    setBusy(true);
    try {
      const data = new FormData();
      data.append('file', file); data.append('apply', String(apply));
      data.append('update_existing', String(updateExisting));
      const response = await apiClient.post('/refs/service-import', data, { headers: { 'Content-Type': 'multipart/form-data' } });
      setPreview(response.data);
      if (apply) { message.success('Услуги импортированы'); onImported(); setOpen(false); }
    } catch (error: any) { message.error(error.response?.data?.detail || 'Ошибка импорта'); }
    finally { setBusy(false); }
  };
  const download = async () => {
    try {
      const response = await apiClient.get('/refs/service-import/template', { responseType: 'blob' });
      const url = URL.createObjectURL(response.data);
      const link = document.createElement('a'); link.href = url; link.download = 'service-import-template.xlsx'; link.click();
      URL.revokeObjectURL(url);
    } catch { message.error('Не удалось скачать шаблон'); }
  };
  return <>
    <Button icon={<UploadOutlined />} onClick={() => { setOpen(true); setFile(null); setPreview(null); }}>Импорт XLSX</Button>
    <Modal title="Импорт услуг из Excel" open={open} width={1000} onCancel={() => setOpen(false)}
      footer={<Space wrap>
        <Button onClick={() => setOpen(false)}>Закрыть</Button>
        <Button disabled={!file} loading={busy} onClick={() => run(false)}>Проверить файл</Button>
        <Button type="primary" disabled={!preview || preview.errors.length > 0 || preview.applied || !(preview.create + preview.update)}
          loading={busy} onClick={() => Modal.confirm({ title: 'Применить импорт?',
            content: `Новых: ${preview.create}, новых версий: ${preview.update}. Старые направления сохранят прежние услуги.`,
            okText: 'Импортировать', cancelText: 'Отмена', onOk: () => run(true) })}>Применить импорт</Button>
      </Space>}>
      <Space direction="vertical" style={{ width: '100%' }} size="middle">
        <Alert type="info" showIcon message="Сначала проверка, затем подтверждение"
          description="XLSX до 10 МБ. Обязательные столбцы: Код услуги, Наименование услуги, Модальность. Модальности: CT, MR, CR, DX, US, MG, RF. Цены — числовые значения без формул. Пустая цена не означает ноль. Строка-пример в шаблоне предназначена для замены." />
        <Button onClick={download}>Скачать шаблон Excel</Button>
        <Alert type="warning" showIcon message="Поддерживается также tarifikator-prilozhenii.xlsx"
          description="Из исторического документа 2013–2014 годов берутся радиологические разделы C03 (*.004–*.007), повторы кодов исключаются. Старые суммы сохраняются отдельно, а не в действующих тарифах. Автоматически определённые модальности нужно проверить. Для нового прайса центра используйте шаблон." />
        <Upload accept=".xlsx" maxCount={1} disabled={busy} fileList={file ? [{ uid: 'import', name: file.name, status: 'done' }] : []}
          beforeUpload={value => { setFile(value); setPreview(null); return false; }}
          onRemove={() => { setFile(null); setPreview(null); }}>
          <Button icon={<UploadOutlined />}>Выбрать документ</Button>
        </Upload>
        <Checkbox disabled={busy} checked={updateExisting} onChange={event => { setUpdateExisting(event.target.checked); setPreview(null); }}>
          Обновлять существующие услуги по коду и модальности (с сохранением старой версии)
        </Checkbox>
        {preview && <>
          <Typography.Text>Добавить: {preview.create} · Обновить: {preview.update} · Пропустить: {preview.skip} · Ошибок: {preview.errors.length}</Typography.Text>
          {!!preview.errors.length && <Alert type="error" message="Импорт заблокирован до исправления ошибок"
            description={<div style={{ maxHeight: 150, overflow: 'auto' }}>{preview.errors.map((error: any, index: number) => <div key={index}>{error.source}: {error.message}</div>)}</div>} />}
          <Table size="small" rowKey="source" dataSource={preview.rows} pagination={{ pageSize: 10, showSizeChanger: false }} columns={[
            { title: 'Строка', dataIndex: 'source' },
            { title: 'Код', render: (_: unknown, row: any) => row.values.code_gombp },
            { title: 'Наименование', render: (_: unknown, row: any) => row.values.name_ru },
            { title: 'Модальность', render: (_: unknown, row: any) => row.values.modality },
            { title: 'Действие', dataIndex: 'action', render: (v: string) => ({ create: 'Добавить', update: 'Новая версия', skip: 'Пропустить' }[v]) },
          ]} />
        </>}
      </Space>
    </Modal>
  </>;
}
