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
  const [rebuilding, setRebuilding] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean | null; message: string; detail?: string } | null>(null);
  const [form] = Form.useForm();
  const selectedProvider = Form.useWatch('provider', form);

  const refreshAudit = async () => {
    const response = await aiApi.audit();
    setAudit(response.data || []);
  };

  const reload = async (preferredProviderId?: string) => {
    setLoading(true);
    try {
      const response = await aiApi.providers();
      const auditResponse = await aiApi.audit();
      const data = response.data || [];
      setRows(data);
      setAudit(auditResponse.data || []);
      const selectedRow = data.find((row: any) => row.id === preferredProviderId)
        || data.find((row: any) => row.is_default);
      form.setFieldsValue(selectedRow
        ? { ...selectedRow, api_key: '' }
        : { name: 'Gemini', provider: 'gemini', model: 'gemini-2.5-flash', is_active: true, is_default: false, api_key: '' });
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось загрузить настройки ИИ');
    } finally { setLoading(false); }
  };

  useEffect(() => { reload(); }, []);

  const addNew = () => {
    form.resetFields();
    setTestResult(null);
    form.setFieldsValue({ name: 'Новый провайдер', provider: 'openai', model: 'gpt-4o-mini', is_active: true, is_default: false });
  };

  const save = async (values: any) => {
    try {
      const response = await aiApi.saveProvider({ ...values, api_key: values.api_key || null });
      const data = response.data || [];
      const savedProvider = values.id
        ? data.find((row: any) => row.id === values.id)
        : [...data].reverse().find((row: any) => row.name === values.name && row.provider === values.provider && row.model === values.model);
      message.success('Настройки провайдера сохранены');
      setTestResult(null);
      await reload(savedProvider?.id);
    } catch (error: any) {
      message.error(error.response?.data?.detail || 'Не удалось сохранить настройки');
    }
  };

  const edit = (row: any) => {
    setTestResult(null);
    form.setFieldsValue({ ...row, api_key: '' });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const remove = async (id: string) => {
    try { await aiApi.deleteProvider(id); message.success('Провайдер удалён'); reload(); }
    catch (error: any) { message.error(error.response?.data?.detail || 'Не удалось удалить провайдера'); }
  };

  const testConnection = async () => {
    const id = form.getFieldValue('id');
    if (!id) {
      setTestResult({ success: null, message: 'Сначала сохраните подключение', detail: 'После сохранения повторите проверку — результат появится здесь и в журнале.' });
      return;
    }
    setTesting(true);
    setTestResult(null);
    try {
      const response = await aiApi.testProvider(id);
      if (response.data.available) {
        setTestResult({ success: true, message: `Подключение работает: ${response.data.model || 'модель ответила'}` });
      } else {
        setTestResult({ success: false, message: 'Не удалось подключиться к модели', detail: response.data.detail || 'Проверьте API-ключ, модель и адрес API.' });
      }
    } catch (error: any) {
      setTestResult({ success: false, message: 'Запрос проверки завершился ошибкой', detail: error.response?.data?.detail || error.message || 'Проверьте соединение с сервером.' });
    } finally {
      try { await refreshAudit(); } catch { /* Keep the connection result visible even if audit refresh fails. */ }
      setTesting(false);
    }
  };

  const rebuild = async () => {
    setRebuilding(true);
    try {
      const response = await aiApi.rebuildEmbeddings();
      message.success(`Семантический индекс обновлён: ${response.data.indexed} заключений`);
    } catch (error: any) { message.error(error.response?.data?.detail || 'Не удалось построить семантический индекс'); }
    finally { setRebuilding(false); }
  };

  return <Space direction="vertical" size="middle" style={{ width: '100%' }}>
    <Alert type="info" showIcon message="Ключи хранятся зашифрованными только на сервере и никогда не возвращаются в интерфейс."
      description="Для шифрования администратор сервера должен задать AI_ENCRYPTION_KEY в окружении backend. ИИ выдаёт только предложения; каждое проверяет и подтверждает врач." />
    <Alert type="info" showIcon message="Как используется локальная Ollama"
      description="Для черновиков, проверки и сводок Ollama будет работать только если подключение Ollama сохранено, активно и выбрано по умолчанию. Для генерации текста используйте Qwen 2.5 1.5B. Семантический поиск отдельно использует EmbeddingGemma; чтобы включить поиск по уже имеющимся заключениям, перестройте индекс ниже." />
    <Card title="Параметры провайдера">
      <Form form={form} layout="vertical" onFinish={save} onValuesChange={() => setTestResult(null)}>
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
        <Text type="secondary" style={{ display: 'block', marginTop: 8 }}>
          Проверяется сохранённая настройка. После изменения модели, адреса или ключа сначала нажмите «Сохранить».
        </Text>
        {testResult && <Alert
          type={testResult.success === null ? 'warning' : testResult.success ? 'success' : 'error'}
          showIcon
          message={testResult.message}
          description={testResult.detail}
          style={{ marginTop: 12 }}
        />}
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
        { title: 'Время', dataIndex: 'duration_ms', render: (value: number | null) => value == null ? '—' : `${value} мс` },
        { title: 'Ошибка', dataIndex: 'error_code', render: (value: string | null) => value || '—' },
        { title: 'Дата и время', dataIndex: 'created_at', render: (value: string) => new Date(value).toLocaleString('ru-RU') },
      ]} />
    </Card>
    <Card title="Семантический поиск по заключениям" size="small">
      <Text type="secondary">Кнопка строит или обновляет векторы для подписанных и выданных заключений. Тексты заключений она не меняет. Без индекса поиск использует резервный поиск по словам. Врачебные решения и диагнозы модель не формирует.</Text>
      <div style={{ marginTop: 12 }}><Button loading={rebuilding} onClick={rebuild}>Переиндексировать заключения</Button></div>
    </Card>
    <Text type="secondary">Начальная конфигурация — Gemini Flash. Ollama не требует API-ключа; остальные модели можно добавлять отдельными подключениями.</Text>
  </Space>;
};
