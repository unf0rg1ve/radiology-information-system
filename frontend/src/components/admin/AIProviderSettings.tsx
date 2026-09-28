import React, { useEffect, useState } from 'react';
import { Alert, Button, Card, Form, Input, Popconfirm, Select, Space, Switch, Table, Tag, Typography, message } from 'antd';
import { DeleteOutlined, PlusOutlined, SaveOutlined } from '@ant-design/icons';
import { aiApi } from '../../api/client';

const { Text } = Typography;
const providerOptions = [
  { value: 'gemini', label: 'Google Gemini' },
  { value: 'openai', label: 'OpenAI / ChatGPT' },
  { value: 'anthropic', label: 'Anthropic' },
  { value: 'xai', label: 'xAI' },
  { value: 'glm', label: 'GLM / Zhipu' },
  { value: 'kimi', label: 'Kimi / Moonshot' },
  { value: 'ollama', label: 'Ollama (локальная модель)' },
];

export const AIProviderSettings: React.FC = () => {
  const [rows, setRows] = useState<any[]>([]);
  const [audit, setAudit] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [testing, setTesting] = useState(false);
  const [form] = Form.useForm();
  const selectedProvider = Form.useWatch('provider', form);

  const reload = async () => {
    setLoading(true);
    try {
      const response = await aiApi.providers();
      const auditResponse = await aiApi.audit();
      const data = response.data || [];
      setRows(data);
      setAudit(auditResponse.data || []);
      const defaultRow = data.find((row: any) => row.is_default);
      form.setFieldsValue(defaultRow || { name: 'Gemini', provider: 'gemini', model: 'gemini-2.5-flash', is_active: true, is_default: false });
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось загрузить настройки ИИ');
    } finally { setLoading(false); }
  };

  useEffect(() => { reload(); }, []);

  const addNew = () => {
    form.resetFields();
    form.setFieldsValue({ name: 'Новый провайдер', provider: 'openai', model: 'gpt-4o-mini', is_active: true, is_default: false });
  };

  const save = async (values: any) => {
    try {
      await aiApi.saveProvider({ ...values, api_key: values.api_key || null });
      message.success('Настройки провайдера сохранены');
      form.setFieldValue('api_key', '');
      reload();
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось сохранить настройки');
    }
  };

  const edit = (row: any) => {
    form.setFieldsValue({ ...row, api_key: '' });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const remove = async (id: string) => {
    try { await aiApi.deleteProvider(id); message.success('Провайдер удалён'); reload(); }
    catch (error: any) { message.error(error.response?.data?.detail || 'Не удалось удалить провайдера'); }
  };

  const testConnection = async () => {
    const id = form.getFieldValue('id');
    if (!id) { message.info('Сначала сохраните подключение'); return; }
    setTesting(true);
    try {
      const response = await aiApi.testProvider(id);
      if (response.data.available) message.success(`Соединение работает: ${response.data.model}`);
      else message.error('Подключение недоступно. Проверьте ключ, модель и адрес API.');
    } catch (error: any) { message.error(error.response?.data?.detail || 'Проверка подключения не удалась'); }
    finally { setTesting(false); }
  };

  return <Space direction="vertical" size="middle" style={{ width: '100%' }}>
    <Alert type="info" showIcon message="Ключи хранятся зашифрованными только на сервере и никогда не возвращаются в интерфейс."
      description="Для шифрования администратор сервера должен задать AI_ENCRYPTION_KEY в окружении backend. ИИ выдаёт только предложения; каждое проверяет и подтверждает врач." />
    <Card title="Параметры провайдера">
      <Form form={form} layout="vertical" onFinish={save}>
        <Form.Item name="id" hidden><Input /></Form.Item>
        <Form.Item name="name" label="Название подключения" rules={[{ required: true }]}><Input /></Form.Item>
        <Form.Item name="provider" label="Провайдер" rules={[{ required: true }]}>
          <Select options={providerOptions} />
        </Form.Item>
        <Form.Item name="model" label="Модель" rules={[{ required: true }]}>
          <Input placeholder={selectedProvider === 'gemini' ? 'gemini-2.5-flash' : 'Название модели'} />
        </Form.Item>
        {selectedProvider !== 'gemini' && selectedProvider !== 'ollama' &&
          <Form.Item name="base_url" label="API URL (необязательно)"><Input placeholder="Использовать стандартный адрес провайдера" /></Form.Item>}
        {selectedProvider !== 'ollama' && <Form.Item name="api_key" label="API-ключ">
          <Input.Password autoComplete="new-password" placeholder="Оставьте пустым, чтобы не менять сохранённый ключ" />
        </Form.Item>}
        <Form.Item name="is_active" label="Активен" valuePropName="checked"><Switch /></Form.Item>
        <Form.Item name="is_default" label="Использовать по умолчанию" valuePropName="checked"><Switch /></Form.Item>
        <Space><Button type="primary" htmlType="submit" icon={<SaveOutlined />}>Сохранить</Button>
          <Button loading={testing} onClick={testConnection}>Проверить соединение</Button>
          <Button icon={<PlusOutlined />} onClick={addNew}>Добавить подключение</Button></Space>
      </Form>
    </Card>
    <Table loading={loading} dataSource={rows} rowKey="id" pagination={false} size="small" columns={[
      { title: 'Подключение', dataIndex: 'name' }, { title: 'Провайдер', dataIndex: 'provider', render: (value: string) => providerOptions.find((item) => item.value === value)?.label || value },
      { title: 'Модель', dataIndex: 'model' }, { title: 'Ключ', dataIndex: 'has_api_key', render: (value: boolean, row: any) => row.provider === 'ollama' ? <Tag>локально</Tag> : <Tag color={value ? 'green' : 'orange'}>{value ? 'сохранён' : 'не задан'}</Tag> },
      { title: 'Статус', dataIndex: 'is_default', render: (value: boolean, row: any) => <>{row.is_active && <Tag color="blue">активен</Tag>}{value && <Tag color="green">по умолчанию</Tag>}</> },
      { title: 'Действия', render: (_: unknown, row: any) => <Space><Button size="small" onClick={() => edit(row)}>Изменить</Button><Popconfirm title="Удалить подключение?" onConfirm={() => remove(row.id)}><Button size="small" danger icon={<DeleteOutlined />} /></Popconfirm></Space> },
    ]} />
    <Card title="Журнал обращений к ИИ" size="small">
      <Text type="secondary">Сохраняются пользователь, время, модуль, модель, результат и хеш входа. Тексты запросов/ответов и идентификаторы пациентов не записываются.</Text>
      <Table style={{ marginTop: 12 }} dataSource={audit} rowKey="id" size="small" pagination={{ pageSize: 10 }} columns={[
        { title: 'Пользователь', dataIndex: 'user' }, { title: 'Модуль', dataIndex: 'module' },
        { title: 'Хеш входа', dataIndex: 'input_hash', render: (value: string) => <code>{value?.slice(0, 12) || '—'}…</code> },
        { title: 'Модель', render: (_: unknown, row: any) => row.model || row.provider || '—' },
        { title: 'Результат', dataIndex: 'success', render: (value: boolean) => <Tag color={value ? 'green' : 'red'}>{value ? 'успешно' : 'ошибка'}</Tag> },
        { title: 'Время', dataIndex: 'created_at', render: (value: string) => new Date(value).toLocaleString('ru-RU') },
      ]} />
    </Card>
    <Text type="secondary">Начальная конфигурация — Gemini Flash. Ollama не требует API-ключа; остальные модели можно добавлять отдельными подключениями.</Text>
  </Space>;
};
