import { useState, useEffect } from 'react';
import { Card, Table, Button, Modal, Typography, Space, message, Descriptions } from 'antd';
import {
  FolderOutlined, RollbackOutlined, PlayCircleOutlined, FileTextOutlined,
} from '@ant-design/icons';
import { archiveApi } from '../api/client';

const { Title } = Typography;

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
          <Button icon={<RollbackOutlined />} size="small" onClick={() => handleRestore(record.patient_id)}>
            Восстановить
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <div style={{ padding: 24 }}>
      <Space style={{ marginBottom: 16, justifyContent: 'space-between', width: '100%' }}>
        <Title level={4} style={{ margin: 0 }}>
          <FolderOutlined /> Архив пациентов
        </Title>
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
          locale={{ emptyText: 'Нет архивированных пациентов' }}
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
            <Descriptions.Item label="Направлений">
              {selectedPatient.orders?.length || 0}
            </Descriptions.Item>
            <Descriptions.Item label="Заключений">
              {selectedPatient.reports?.length || 0}
            </Descriptions.Item>
            <Descriptions.Item label="Дата архивации">{selectedPatient.archived_at}</Descriptions.Item>
          </Descriptions>
        )}
      </Modal>
    </div>
  );
}
