import { useEffect, useState } from 'react';
import { Alert, Button, Card, Form, Input, Select, Space, Typography, message } from 'antd';
import { apiClient } from '../../api/client';

export function PACSSettings() {
  const [form] = Form.useForm();
  const [busy, setBusy] = useState(false);
  const [hasSecret, setHasSecret] = useState(false);
  const auth = Form.useWatch('auth_type', form);
  const reload = async () => {
    try {
      const response = await apiClient.get('/pacs/settings');
      form.setFieldsValue({ ...response.data, secret: '' }); setHasSecret(response.data.has_secret);
    } catch { message.error('Не удалось загрузить настройки PACS'); }
  };
  useEffect(() => { reload(); }, []);
  const save = async (values: any) => {
    setBusy(true);
    try {
      await apiClient.put('/pacs/settings', { name: values.name, dicomweb_url: values.dicomweb_url,
        auth_type: values.auth_type, username: values.username || null, secret: values.secret || null });
      message.success('Подключение PACS сохранено'); await reload();
    } catch (error: any) { message.error(error.response?.data?.detail || 'Не удалось сохранить PACS'); }
    finally { setBusy(false); }
  };
  const test = async () => {
    setBusy(true);
    try { await apiClient.post('/pacs/test'); message.success('DICOMweb PACS доступен'); }
    catch (error: any) { message.error(error.response?.data?.detail || 'PACS недоступен'); }
    finally { setBusy(false); }
  };
  return <Card title="PACS · хранилище снимков" size="small">
    <Alert type="info" showIcon style={{ marginBottom: 16 }} message="Хранилище и просмотрщик независимы"
      description="Укажите сервер с DICOMweb (QIDO-RS и WADO-RS). DWV получает снимки через защищённый API системы; пароль PACS в браузер не передаётся. Обычный DICOM-порт 104/4242 здесь не подходит. Настройка относится к просмотру; приём исследований и MWL через Orthanc остаются отдельной интеграцией." />
    <Form form={form} layout="vertical" onFinish={save} style={{ maxWidth: 720 }}>
      <Form.Item name="name" label="Название PACS" rules={[{ required: true, whitespace: true }]}><Input maxLength={100} /></Form.Item>
      <Form.Item name="dicomweb_url" label="DICOMweb URL (доступный из backend)" rules={[{ required: true }]}>
        <Input placeholder="http://orthanc:8042/dicom-web" maxLength={500} />
      </Form.Item>
      <Form.Item name="auth_type" label="Авторизация" rules={[{ required: true }]}>
        <Select options={[{ value: 'none', label: 'Без авторизации (только доверенная сеть)' }, { value: 'basic', label: 'Логин и пароль' }, { value: 'bearer', label: 'Bearer-токен' }]} />
      </Form.Item>
      {auth === 'basic' && <Form.Item name="username" label="Логин" rules={[{ required: true, whitespace: true }]}><Input maxLength={200} /></Form.Item>}
      {auth !== 'none' && <Form.Item name="secret" label={auth === 'basic' ? 'Пароль' : 'Токен'}>
        <Input.Password autoComplete="new-password" placeholder={hasSecret ? 'Сохранён; оставьте пустым, чтобы не менять' : 'Введите реквизиты подключения'} />
      </Form.Item>}
      <Space wrap><Button type="primary" htmlType="submit" loading={busy}>Сохранить</Button>
        <Button disabled={busy} onClick={test}>Проверить сохранённое подключение</Button></Space>
    </Form>
    <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
      Используйте HTTPS вне изолированной сети. После смены сервера доступными будут только исследования с совпадающим Study Instance UID.
    </Typography.Paragraph>
  </Card>;
}
