import React, { useState, useEffect } from 'react';
import {
  Card, Tabs, Table, Input, Select, Spin, Typography, Tag, message,
  Button, Modal, Form, Row, Col, Alert, Descriptions, Checkbox, InputNumber, Space, Dropdown,
} from 'antd';
import { BookOutlined, SearchOutlined, PlusOutlined, EditOutlined, MoreOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { refsApi } from '../api/client';
import { useAuthStore } from '../stores/authStore';
import { FieldConstructor, FieldDefinition } from '../components/templates/FieldConstructor';
import { formatKzt, PaidPrice, priceStatus, ServiceTariffs } from '../components/ServiceTariffs';
import { ServiceImport } from '../components/ServiceImport';
import { PACSSettings } from '../components/admin/PACSSettings';

const { Title } = Typography;

export const ReferencesPage: React.FC = () => {
  const { t } = useTranslation();
  const isAdmin = useAuthStore((state) => state.user?.role === 'ADMIN');
  const [serviceModal, setServiceModal] = useState<any>(null);
  const [customServiceModal, setCustomServiceModal] = useState<{ open: boolean; service: any }>({ open: false, service: null });
  const [serviceForm] = Form.useForm();
  const [customServiceForm] = Form.useForm();
  const [serviceSearch, setServiceSearch] = useState('');
  const [serviceDiagnoses, setServiceDiagnoses] = useState<any[]>([]);
  const [serviceDiagnosisLoading, setServiceDiagnosisLoading] = useState(false);
  const [serviceDiagnosisError, setServiceDiagnosisError] = useState(false);
  const [savingService, setSavingService] = useState(false);
  const [activeTab, setActiveTab] = useState('services');
  const [loading, setLoading] = useState(false);
  const [services, setServices] = useState<any[]>([]);
  const [serviceModality, setServiceModality] = useState<string>();
  const [includeInactive, setIncludeInactive] = useState(false);
  const [devices, setDevices] = useState<any[]>([]);
  const [icd10, setIcd10] = useState<any[]>([]);
  const [templates, setTemplates] = useState<any[]>([]);
  const [org, setOrg] = useState<any>(null);
  const [search, setSearch] = useState('');
  const [icdSearch, setIcdSearch] = useState('');
  const [templateModality, setTemplateModality] = useState<string>('');
  const [deviceModal, setDeviceModal] = useState<{ open: boolean; device: any }>({ open: false, device: null });
  const [templateModal, setTemplateModal] = useState<{ open: boolean; template: any }>({ open: false, template: null });
  const [templateFields, setTemplateFields] = useState<FieldDefinition[]>([]);
  const [orgModal, setOrgModal] = useState(false);
  const [deviceForm] = Form.useForm();
  const [templateForm] = Form.useForm();
  const [orgForm] = Form.useForm();

  useEffect(() => {
    if (!serviceModal && !customServiceModal.open) return;
    let cancelled = false;
    setServiceDiagnosisLoading(true);
    setServiceDiagnosisError(false);
    setServiceDiagnoses([]);
    const timer = setTimeout(async () => {
      try {
        const response = await refsApi.icd10({ q: serviceSearch || undefined, limit: 100 });
        if (!cancelled) setServiceDiagnoses(response.data || []);
      } catch {
        if (!cancelled) setServiceDiagnosisError(true);
      } finally {
        if (!cancelled) setServiceDiagnosisLoading(false);
      }
    }, serviceSearch ? 250 : 0);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [serviceModal?.id, customServiceModal.open, serviceSearch]);

  const handleSaveService = async (values: any) => {
    setSavingService(true);
    try {
      await refsApi.updateServiceReferralSettings(serviceModal.id, { ...values, diagnosis_codes: values.diagnosis_codes || [] });
      message.success('Настройки направления сохранены');
      setServiceModal(null);
      fetchServices();
    } catch (error: any) {
      message.error(error.response?.data?.detail || t('common.error'));
    } finally {
      setSavingService(false);
    }
  };

  const fetchServices = async () => {
    setLoading(true);
    try {
      const response = await refsApi.services({ search: search || undefined, include_inactive: includeInactive });
      setServices(response.data || []);
    } catch (error) {
      message.error(t('common.error'));
    } finally {
      setLoading(false);
    }
  };

  const fetchDevices = async () => {
    setLoading(true);
    try {
      const response = await refsApi.devices({ include_retired: true });
      setDevices(response.data || []);
    } catch (error) {
      message.error(t('common.error'));
    } finally {
      setLoading(false);
    }
  };

  const fetchICD10 = async () => {
    setLoading(true);
    try {
      const response = await refsApi.icd10({ q: icdSearch.trim() || undefined, limit: 100 });
      setIcd10(response.data || []);
    } catch (error) {
      message.error(t('common.error'));
    } finally {
      setLoading(false);
    }
  };

  const fetchTemplates = async () => {
    setLoading(true);
    try {
      const params: any = {};
      if (templateModality) params.modality = templateModality;
      const response = await refsApi.protocolTemplates(params);
      setTemplates(response.data || []);
    } catch (error) {
      message.error(t('common.error'));
    } finally {
      setLoading(false);
    }
  };

  const fetchOrg = async () => {
    try {
      const response = await refsApi.organization();
      setOrg(response.data);
    } catch (error) {
      message.error('Не удалось загрузить сведения об организации');
    }
  };

  useEffect(() => {
    if (activeTab === 'services') fetchServices();
    if (activeTab === 'icd10') fetchICD10();
    if (activeTab === 'templates') fetchTemplates();
    if (activeTab === 'organization') { fetchOrg(); fetchDevices(); }
  }, [activeTab, search, icdSearch, templateModality, includeInactive]);

  const handleSaveDevice = async (values: any) => {
    try {
      if (deviceModal.device) {
        await refsApi.updateDevice(deviceModal.device.id, values);
      } else {
        await refsApi.createDevice(values);
      }
      message.success(t('common.success'));
      setDeviceModal({ open: false, device: null });
      deviceForm.resetFields();
      fetchDevices();
    } catch (error: any) {
      message.error(error.response?.data?.detail || t('common.error'));
    }
  };

  const handleSaveTemplate = async (values: any) => {
    try {
      const data = { ...values, fields_schema: templateFields };
      if (templateModal.template) {
        await refsApi.updateTemplate(templateModal.template.id, data);
      } else {
        await refsApi.createTemplate(data);
      }
      message.success(t('common.success'));
      setTemplateModal({ open: false, template: null });
      templateForm.resetFields();
      setTemplateFields([]);
      fetchTemplates();
    } catch (error: any) {
      message.error(error.response?.data?.detail || t('common.error'));
    }
  };

  const handleSaveOrg = async (values: any) => {
    try {
      await refsApi.updateOrganization(values);
      message.success(t('common.success'));
      setOrgModal(false);
      fetchOrg();
    } catch (error: any) {
      message.error(error.response?.data?.detail || t('common.error'));
    }
  };

  const handleSaveCustomService = async (values: any) => {
    setSavingService(true);
    try {
      const data = { ...values, diagnosis_codes: values.diagnosis_codes || [] };
      if (customServiceModal.service) {
        await refsApi.updateService(customServiceModal.service.id, data);
      } else {
        await refsApi.createService(data);
      }
      message.success('Локальный перечень услуг обновлён');
      setCustomServiceModal({ open: false, service: null });
      customServiceForm.resetFields();
      fetchServices();
    } catch (error: any) {
      message.error(error.response?.data?.detail || t('common.error'));
    } finally {
      setSavingService(false);
    }
  };

  const customizeService = (service: any) => Modal.confirm({
    title: 'Создать версию для этого центра?',
    content: 'Оригинал каталога уйдёт в архив и останется связан с уже созданными направлениями. Новую версию можно будет переименовать и настроить отдельно.',
    okText: 'Создать копию',
    cancelText: t('common.cancel'),
    onOk: async () => {
      try {
        const response = await refsApi.customizeService(service.id);
        message.success('Создана локальная версия услуги; оригинал сохранён в архиве');
        customServiceForm.resetFields();
        customServiceForm.setFieldsValue({ ...response.data, diagnosis_codes: response.data.diagnosis_codes || [] });
        setServiceSearch('');
        setCustomServiceModal({ open: true, service: response.data });
        fetchServices();
      } catch (error: any) {
        message.error(error.response?.data?.detail || t('common.error'));
      }
    },
  });

  const setServiceActive = async (service: any, is_active: boolean) => {
    try {
      await refsApi.updateService(service.id, { is_active });
      message.success(is_active ? 'Услуга восстановлена' : 'Услуга отправлена в архив');
      fetchServices();
    } catch (error: any) {
      message.error(error.response?.data?.detail || t('common.error'));
    }
  };

  const serviceColumns = [
    ...(isAdmin ? [{ title: 'Действия', key: 'actions', width: 146, render: (_: any, service: any) => (
      <Space size={0} wrap>
        <Button size="small" icon={<EditOutlined />} onClick={() => {
          if (service.catalog_key) { customizeService(service); return; }
          customServiceForm.resetFields();
          customServiceForm.setFieldsValue({ ...service, diagnosis_codes: service.diagnosis_codes || [] });
          setServiceSearch(''); setCustomServiceModal({ open: true, service });
        }}>Изменить</Button>
        <Dropdown trigger={['click']} menu={{ items: [
          { key: 'referral', label: 'Область и диагнозы', onClick: () => {
            serviceForm.resetFields();
            serviceForm.setFieldsValue({ body_part: service.body_part, diagnosis_codes: service.diagnosis_codes || [] });
            setServiceSearch(''); setServiceModal(service);
          } },
          { key: 'archive', label: service.is_active ? 'В архив' : 'Восстановить', danger: service.is_active,
            onClick: () => Modal.confirm({ title: service.is_active ? 'Отправить услугу в архив?' : 'Восстановить услугу?',
              onOk: () => setServiceActive(service, !service.is_active) }) },
        ] }}><Button type="text" size="small" icon={<MoreOutlined />} aria-label={`Другие действия: ${service.name_ru}`} /></Dropdown>
      </Space>
    ) }] : []),
    { title: 'Наименование', dataIndex: 'name_ru', key: 'name', render: (name: string, service: any) => (
      <div style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
        <div style={{ marginBottom: 4 }}><Typography.Text type="secondary">{service.code_gombp}</Typography.Text> <Tag>{service.modality}</Tag></div>
        {name}{!service.is_active && <div><Tag>Архив</Tag></div>}
      </div>
    ) },
  ];

  const deviceColumns = [
    { title: 'Название', dataIndex: 'name', key: 'name', ellipsis: true },
    { title: 'Модальность', dataIndex: 'modality_type', key: 'modality', width: 90, render: (v: string) => <Tag color="blue">{v}</Tag> },
    { title: 'AET', dataIndex: 'ae_title', key: 'aet', width: 130, render: (v: string) => <code style={{ fontSize: 11 }}>{v}</code> },
    { title: 'Статус', dataIndex: 'status', key: 'status', width: 110, render: (v: string) => (
      <Tag color={v === 'ACTIVE' ? 'green' : v === 'MAINTENANCE' ? 'orange' : 'red'}>{({ ACTIVE: 'Работает', MAINTENANCE: 'На обслуживании', RETIRED: 'В архиве' } as Record<string, string>)[v] || v}</Tag>
    )},
    ...(isAdmin ? [{ title: '', key: 'actions', width: 60, render: (_: any, record: any) => (
      <Button type="text" size="small" icon={<EditOutlined />} onClick={() => {
        deviceForm.setFieldsValue(record);
        setDeviceModal({ open: true, device: record });
      }} />
    )}] : []),
  ];

  const templateColumns = [
    { title: 'Наименование', dataIndex: 'name_ru', key: 'name', ellipsis: true },
    { title: 'Модальность', dataIndex: 'modality', key: 'modality', width: 90, render: (v: string) => <Tag color="blue">{v}</Tag> },
    { title: 'Часть тела', dataIndex: 'body_part', key: 'body_part', width: 120 },
    { title: 'Поля', dataIndex: 'fields_schema', key: 'fields', width: 80, render: (v: any[]) => `${v?.length || 0}` },
    ...(isAdmin ? [{ title: '', key: 'actions', width: 60, render: (_: any, record: any) => (
      <Button type="text" size="small" icon={<EditOutlined />} onClick={() => {
        templateForm.setFieldsValue({ ...record, fields_schema: undefined });
        setTemplateFields((record.fields_schema || []) as FieldDefinition[]);
        setTemplateModal({ open: true, template: record });
      }} />
    )}] : []),
  ];

  const tabItems = [
    {
      key: 'services',
      label: t('references.tariffs'),
      children: (
        <div>
          <Alert type="warning" showIcon style={{ marginBottom: 12 }}
            message="Каталог 176 услуг · тарифные сведения на дату проверки 28.09.2026"
            description="Суммы из разных клиник — справочные, не единый утверждённый прайс. Не найдено не означает 0 ₸. Раскройте строку для источников и условий. Новые связи МКБ-10 настраивает администратор; они не выводятся из названия автоматически." />
          {isAdmin && <Space wrap style={{ marginBottom: 12 }}><Button type="primary" icon={<PlusOutlined />} size="small"
            onClick={() => {
              customServiceForm.resetFields();
              customServiceForm.setFieldsValue({ modality: 'CT', duration_min: 20, contrast_agent: false, diagnosis_codes: [] });
              setServiceSearch('');
              setCustomServiceModal({ open: true, service: null });
            }}>
            Добавить услугу центра
          </Button><ServiceImport onImported={fetchServices} /></Space>}
          <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
            <Col flex="1 1 260px">
              <Input placeholder="Поиск по коду ГОБМП или названию..." aria-label="Поиск услуг"
                prefix={<SearchOutlined />} value={search}
                onChange={(e) => setSearch(e.target.value)} allowClear />
            </Col>
            <Col flex="0 0 200px">
              <Select placeholder="Все модальности" aria-label="Модальность услуги" allowClear
                style={{ width: '100%' }} value={serviceModality} onChange={setServiceModality}
                options={['CT', 'MR', 'CR', 'DX', 'US', 'MG', 'RF'].map(value => ({ value, label: value }))} />
            </Col>
          </Row>
          <Checkbox checked={includeInactive} onChange={event => setIncludeInactive(event.target.checked)} style={{ marginBottom: 12 }}>
            Показать архивные услуги
          </Checkbox>
          <Spin spinning={loading}>
            <Table dataSource={services.filter(service => !serviceModality || service.modality === serviceModality)}
              columns={serviceColumns} rowKey="id" size="small" tableLayout="fixed"
              pagination={{ pageSize: 20, showSizeChanger: false, showTotal: total => `Услуг: ${total}` }}
              expandable={{ expandedRowRender: service => (
                <>
                <Descriptions size="small" column={{ xs: 1, sm: 2, md: 3 }}>
                  <Descriptions.Item label="Область">{service.body_part || 'Не указана'}</Descriptions.Item>
                  <Descriptions.Item label="Коды МКБ-10">{service.diagnosis_codes?.join(', ') || 'Не настроены'}</Descriptions.Item>
                  <Descriptions.Item label="Длительность">{service.duration_min} мин</Descriptions.Item>
                  <Descriptions.Item label="ГОБМП">{formatKzt(service.tariff_gombp)}</Descriptions.Item>
                  <Descriptions.Item label="ОСМС">{formatKzt(service.tariff_osms)}</Descriptions.Item>
                  <Descriptions.Item label="Платно"><PaidPrice value={service.tariff_paid} reference={service.tariff_reference} /></Descriptions.Item>
                  {service.tariff_reference && <Descriptions.Item label="Проверка цены">{priceStatus[service.tariff_reference.match_status]}</Descriptions.Item>}
                  {service.import_metadata && <Descriptions.Item label="Источник импорта" span={3}>
                    {service.import_metadata.notice} · {service.import_metadata.sheet}, строка {service.import_metadata.row} · Историческая сумма: {formatKzt(service.import_metadata.historical_price_kzt)}
                  </Descriptions.Item>}
                  <Descriptions.Item label="Код ОСМС">{service.code_osms || '—'}</Descriptions.Item>
                  <Descriptions.Item label="Наименование (KZ)">{service.name_kz || '—'}</Descriptions.Item>
                  <Descriptions.Item label="Контраст">{service.contrast_agent ? 'Да' : 'Нет'}</Descriptions.Item>
                  <Descriptions.Item label="Версия записи">{service.version ?? '—'}</Descriptions.Item>
                  <Descriptions.Item label={service.catalog_key ? 'Дата версии каталога' : 'Действует с'}>{service.valid_from || '—'}</Descriptions.Item>
                  <Descriptions.Item label="Действует до">{service.valid_to || 'Не указано'}</Descriptions.Item>
                </Descriptions>
                {service.tariff_reference && <ServiceTariffs reference={service.tariff_reference} />}
                </>
              ) }} />
          </Spin>
        </div>
      ),
    },
    {
      key: 'icd10',
      label: t('references.icd10'),
      children: (
        <div>
          <Alert type="info" showIcon style={{ marginBottom: 16 }}
            message="Справочник кодов диагнозов"
            description="Найдите код МКБ-10 по названию или проверьте его расшифровку. Эти коды используются в предварительном диагнозе направления. Допустимые диагнозы для конкретного исследования администратор настраивает во вкладке услуг; этот справочник не является списком диагнозов пациентов." />
          <Input placeholder="Поиск по коду или названию..." prefix={<SearchOutlined />}
            value={icdSearch} onChange={(e) => setIcdSearch(e.target.value)}
            onPressEnter={fetchICD10} style={{ maxWidth: 400, marginBottom: 16 }} allowClear />
          <Typography.Paragraph type="secondary">
            Показано до 100 кодов из загруженного справочника. Поиск выполняется по всей базе.
            Это профильный набор для радиологии, а не полная классификация МКБ-10.
          </Typography.Paragraph>
          <Spin spinning={loading}>
            <Table dataSource={icd10} columns={[
              { title: 'Код', dataIndex: 'code', key: 'code', width: 80, render: (v: string) => <code style={{ fontWeight: 600 }}>{v}</code> },
              { title: 'Наименование', dataIndex: 'name_ru', key: 'name' },
              { title: 'Раздел', dataIndex: 'chapter_name_ru', key: 'chapter', render: (value: string) => value || '—' },
            ]} rowKey="id" size="small" pagination={{ pageSize: 20, showSizeChanger: false }} />
          </Spin>
        </div>
      ),
    },
    {
      key: 'templates',
      label: t('references.templates'),
      children: (
        <div>
          <Row gutter={16} style={{ marginBottom: 16 }}>
            <Col>
              {isAdmin && <Button type="primary" icon={<PlusOutlined />} size="small"
                onClick={() => {
                  templateForm.resetFields();
                  setTemplateFields([]);
                  setTemplateModal({ open: true, template: null });
                }}>
                {t('common.create')}
              </Button>}
            </Col>
            <Col>
              <Select
                placeholder="Все модальности"
                allowClear
                style={{ width: 160 }}
                value={templateModality || undefined}
                onChange={(v) => setTemplateModality(v || '')}
                options={['CT', 'MR', 'CR', 'DX', 'US', 'MG', 'RF'].map(m => ({ value: m, label: m }))}
              />
            </Col>
          </Row>
          <Spin spinning={loading}>
            <Table dataSource={templates} columns={templateColumns} rowKey="id" size="small" />
          </Spin>
        </div>
      ),
    },
    {
      key: 'organization',
      label: t('references.organization'),
      children: (
        <Space direction="vertical" size="middle" style={{ width: '100%' }}>
          <Card title="Сведения о диагностическом центре" size="small"
            extra={isAdmin && <Button icon={<EditOutlined />} onClick={() => {
              orgForm.resetFields(); orgForm.setFieldsValue(org || {}); setOrgModal(true);
            }}>Изменить сведения</Button>}>
            <Typography.Paragraph type="secondary">
              Общие данные центра. Наименование, лицензия, адрес и телефон используются в печатных документах системы.
            </Typography.Paragraph>
            <Descriptions bordered size="small" column={{ xs: 1, sm: 1, md: 2 }}>
              <Descriptions.Item label="Наименование (RU)">{org?.name_ru || 'Не заполнено'}</Descriptions.Item>
              <Descriptions.Item label="Наименование (KZ)">{org?.name_kz || 'Не заполнено'}</Descriptions.Item>
              <Descriptions.Item label="Лицензия МЗ РК">{org?.license_number || 'Не заполнено'}</Descriptions.Item>
              <Descriptions.Item label="Телефон">{org?.phone || 'Не заполнено'}</Descriptions.Item>
              <Descriptions.Item label="Адрес" span={2}>{org?.address || 'Не заполнено'}</Descriptions.Item>
            </Descriptions>
          </Card>
          <Card title={`Оборудование центра · ${devices.filter(device => device.status !== 'RETIRED').length} действующих аппаратов`} size="small"
            extra={isAdmin && <Button icon={<PlusOutlined />} onClick={() => {
              deviceForm.resetFields(); setDeviceModal({ open: true, device: null });
            }}>Добавить аппарат</Button>}>
            <Typography.Paragraph type="secondary">
              Единый перечень оборудования для расписания и рабочего списка. Добавление и редактирование аппаратов выполняются здесь.
            </Typography.Paragraph>
            <Spin spinning={loading}>
              <Table dataSource={devices} columns={deviceColumns} rowKey="id" size="small" scroll={{ x: 620 }}
                expandable={{ expandedRowRender: device => <Descriptions size="small" column={{ xs: 1, sm: 2 }}>
                  <Descriptions.Item label="IP-адрес">{device.ip_address || 'Не задан'}</Descriptions.Item>
                  <Descriptions.Item label="DICOM-порт">{device.dicom_port}</Descriptions.Item>
                  <Descriptions.Item label="Время работы">{device.schedule_start?.slice(0, 5)} — {device.schedule_end?.slice(0, 5)}</Descriptions.Item>
                  <Descriptions.Item label="Рабочие дни">{(device.working_days || []).map((day: number) => ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'][day - 1]).join(', ') || 'Не заданы'}</Descriptions.Item>
                  <Descriptions.Item label="Справочная информация" span={2}>{device.notes || 'Не заполнено'}</Descriptions.Item>
                </Descriptions> }} />
            </Spin>
          </Card>
          {isAdmin && <PACSSettings />}
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Title level={4} style={{ marginBottom: 24, color: 'var(--c-text)' }}>
        <BookOutlined style={{ marginRight: 8 }} />{t('nav.references')}
      </Title>
      <Card bodyStyle={{ padding: 16 }}>
        <Tabs activeKey={activeTab} onChange={setActiveTab} items={tabItems} />
      </Card>

      <Modal title={`Настройки направления: ${serviceModal?.name_ru || ''}`} open={!!serviceModal}
        onCancel={() => setServiceModal(null)} onOk={() => serviceForm.submit()} confirmLoading={savingService} width={720}>
        <Alert type="warning" showIcon style={{ marginBottom: 16 }}
          message="Начальные связи — учебные, не полный перечень показаний. Перед реальной работой их должен проверить врач." />
        <Form form={serviceForm} layout="vertical" onFinish={handleSaveService}>
          <Form.Item name="body_part" label="Область исследования" rules={[{ required: true, whitespace: true }]}>
            <Input maxLength={100} placeholder="Область, соответствующая услуге" />
          </Form.Item>
          <Form.Item name="diagnosis_codes" label="Доступные предварительные диагнозы (МКБ-10)"
            extra="Поиск по коду или названию во всём справочнике. Пустой список отключает выбор диагноза для этой услуги.">
            <Select mode="multiple" showSearch allowClear filterOption={false} searchValue={serviceSearch}
              onSearch={setServiceSearch} loading={serviceDiagnosisLoading} placeholder="Выберите связанные коды"
              notFoundContent={serviceDiagnosisError ? 'Не удалось загрузить справочник. Повторите поиск.' : serviceDiagnosisLoading ? <Spin size="small" /> : 'Коды не найдены'}
              options={Array.from(new Map<string, { value: string; label: string }>([
                ...(serviceModal?.diagnosis_codes || []).map((code: string) => [code, { value: code, label: code }] as const),
                ...serviceDiagnoses.map((item: any) => [item.code, { value: item.code, label: `${item.code} — ${item.name_ru}` }] as const),
              ]).values())} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal title={customServiceModal.service ? 'Услуга центра' : 'Добавить услугу центра'}
        open={customServiceModal.open}
        onCancel={() => { setCustomServiceModal({ open: false, service: null }); customServiceForm.resetFields(); }}
        onOk={() => customServiceForm.submit()} confirmLoading={savingService} width={760}>
        <Alert type="info" showIcon style={{ marginBottom: 16 }}
          message="Локальная настройка центра"
          description="Цены, введённые вручную, не подтверждаются автоматически. Оригинальные импортированные коды и тарифные источники остаются в архиве; используйте копию, чтобы сохранить историю направлений." />
        <Form form={customServiceForm} layout="vertical" onFinish={handleSaveCustomService}>
          <Row gutter={16}>
            <Col xs={24} sm={12}><Form.Item name="code_gombp" label="Код услуги / центра" rules={[{ required: true, whitespace: true }]}><Input maxLength={20} /></Form.Item></Col>
            <Col xs={24} sm={12}><Form.Item name="code_osms" label="Код ОСМС"><Input maxLength={20} /></Form.Item></Col>
          </Row>
          <Form.Item name="name_ru" label="Наименование (RU)" rules={[{ required: true, whitespace: true }]}><Input maxLength={300} /></Form.Item>
          <Row gutter={16}>
            <Col xs={24} sm={12}><Form.Item name="name_kz" label="Наименование (KZ)"><Input maxLength={300} /></Form.Item></Col>
            <Col xs={24} sm={12}><Form.Item name="modality" label="Модальность" rules={[{ required: true }]}>
              <Select options={['CT','MR','CR','DX','US','MG','RF'].map(value => ({ value, label: value }))} />
            </Form.Item></Col>
          </Row>
          <Row gutter={16}>
            <Col xs={24} sm={12}><Form.Item name="body_part" label="Область исследования"><Input maxLength={100} /></Form.Item></Col>
            <Col xs={24} sm={12}><Form.Item name="duration_min" label="Длительность, мин" rules={[{ required: true, type: 'number', min: 1, max: 1440 }]}><InputNumber min={1} max={1440} style={{ width: '100%' }} /></Form.Item></Col>
          </Row>
          <Form.Item name="diagnosis_codes" label="Связанные диагнозы МКБ-10">
            <Select mode="multiple" showSearch allowClear filterOption={false} searchValue={serviceSearch}
              onSearch={setServiceSearch} loading={serviceDiagnosisLoading} placeholder="Выберите коды для направления"
              options={Array.from(new Map<string, { value: string; label: string }>([
                ...(customServiceModal.service?.diagnosis_codes || []).map((code: string) => [code, { value: code, label: code }] as const),
                ...serviceDiagnoses.map((item: any) => [item.code, { value: item.code, label: `${item.code} — ${item.name_ru}` }] as const),
              ]).values())} />
          </Form.Item>
          <Row gutter={16}>
            <Col xs={24} sm={8}><Form.Item name="tariff_gombp" label="ГОБМП, ₸"><InputNumber min={0} precision={2} style={{ width: '100%' }} /></Form.Item></Col>
            <Col xs={24} sm={8}><Form.Item name="tariff_osms" label="ОСМС, ₸"><InputNumber min={0} precision={2} style={{ width: '100%' }} /></Form.Item></Col>
            <Col xs={24} sm={8}><Form.Item name="tariff_paid" label="Платно, ₸"><InputNumber min={0} precision={2} style={{ width: '100%' }} /></Form.Item></Col>
          </Row>
          <Form.Item name="contrast_agent" label="Контрастный препарат" valuePropName="checked"><Checkbox>Используется по умолчанию</Checkbox></Form.Item>
        </Form>
      </Modal>

      <Modal title={deviceModal.device ? t('common.edit') : t('references.devices')}
        open={deviceModal.open}
        onCancel={() => { setDeviceModal({ open: false, device: null }); deviceForm.resetFields(); }}
        onOk={() => deviceForm.submit()} width={600}>
        <Form form={deviceForm} layout="vertical" onFinish={handleSaveDevice}>
          <Row gutter={16}>
            <Col xs={24} sm={12}><Form.Item name="name" label="Название" rules={[{ required: true }]}><Input /></Form.Item></Col>
            <Col xs={24} sm={12}><Form.Item name="modality_type" label="Модальность" rules={[{ required: true }]}>
              <Select options={['CT','MR','CR','DX','US','MG','RF'].map(m => ({ value: m, label: m }))} />
            </Form.Item></Col>
          </Row>
          <Row gutter={16}>
            <Col xs={24} sm={12} md={8}><Form.Item name="ae_title" label="AE Title" rules={[{ required: true }]}><Input maxLength={16} /></Form.Item></Col>
            <Col xs={24} sm={12} md={8}><Form.Item name="ip_address" label="IP"><Input /></Form.Item></Col>
            <Col xs={24} sm={12} md={8}><Form.Item name="status" label="Статус" initialValue="ACTIVE">
              <Select options={[{ value: 'ACTIVE', label: 'Работает' }, { value: 'MAINTENANCE', label: 'На обслуживании' }, { value: 'RETIRED', label: 'В архиве' }]} />
            </Form.Item></Col>
          </Row>
          <Form.Item name="notes" label="Справочная информация об оборудовании"
            extra="Например: модель, производитель, кабинет и особенности аппарата.">
            <Input.TextArea rows={3} maxLength={2000} showCount />
          </Form.Item>
        </Form>
      </Modal>

      <Modal title={templateModal.template ? t('common.edit') : t('references.templates')}
        open={templateModal.open}
        onCancel={() => { setTemplateModal({ open: false, template: null }); templateForm.resetFields(); setTemplateFields([]); }}
        onOk={() => templateForm.submit()} width={700}>
        <Form form={templateForm} layout="vertical" onFinish={handleSaveTemplate}>
          <Row gutter={16}>
            <Col xs={24} sm={12}><Form.Item name="name_ru" label="Название" rules={[{ required: true }]}><Input /></Form.Item></Col>
            <Col xs={24} sm={12}><Form.Item name="modality" label="Модальность" rules={[{ required: true }]}>
              <Select options={['CT','MR','CR','DX','US','MG','RF'].map(m => ({ value: m, label: m }))} />
            </Form.Item></Col>
          </Row>
          <Form.Item name="body_part" label="Часть тела"><Input /></Form.Item>
          <Form.Item label="Поля">
            <FieldConstructor value={templateFields} onChange={setTemplateFields} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal title={t('references.organization')} open={orgModal}
        onCancel={() => setOrgModal(false)} onOk={() => orgForm.submit()} width={640}>
        <Form form={orgForm} layout="vertical" onFinish={handleSaveOrg}>
          <Form.Item name="name_ru" label="Наименование" rules={[{ required: true, whitespace: true }]}><Input maxLength={200} /></Form.Item>
          <Form.Item name="name_kz" label="Наименование (KZ)"><Input maxLength={200} /></Form.Item>
          <Form.Item name="license_number" label="Лицензия МЗ РК"><Input maxLength={50} /></Form.Item>
          <Form.Item name="address" label="Адрес"><Input.TextArea rows={2} /></Form.Item>
          <Form.Item name="phone" label="Телефон"><Input maxLength={20} /></Form.Item>
        </Form>
      </Modal>
    </div>
  );
};
