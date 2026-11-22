import React, { useEffect, useState } from 'react';
import { ArrowLeftOutlined, FileTextOutlined } from '@ant-design/icons';
import { useNavigate, useParams } from 'react-router-dom';
import { ordersApi } from '../api/client';
import { DicomViewer } from '../components/dicom/DicomViewer';
import { useAuthStore } from '../stores/authStore';

export const DicomViewerPage: React.FC = () => {
  const { orderId } = useParams();
  const navigate = useNavigate();
  const { user } = useAuthStore();
  const isAdmin = user?.role === 'ADMIN';
  const [orderInfo, setOrderInfo] = useState<any>(null);

  useEffect(() => {
    const loadOrder = async () => {
      if (!orderId) return;
      try {
        const res = await ordersApi.get(orderId);
        setOrderInfo(res.data || null);
      } catch {
        setOrderInfo(null);
      }
    };
    loadOrder();
  }, [orderId]);

  return (
    <div className="dicom-viewer-page">
      <header className="dicom-study-header">
        <button type="button" onClick={() => navigate(-1)}><ArrowLeftOutlined /> Назад</button>
        <div className="dicom-study-heading">
          <strong>{orderInfo?.patient_name || 'Исследование'}</strong>
          <small title={orderInfo?.service_name}>
            {orderInfo?.accession_number || 'Направление'} · {orderInfo?.service_name || 'Загрузка информации…'}
          </small>
        </div>
        {orderId && !isAdmin && (
          <button type="button"
            onClick={() => navigate(`/reports/new?order_id=${orderId}`)}
          >
            <FileTextOutlined /> Описание
          </button>
        )}
      </header>
      <DicomViewer orderId={orderId} height="100%" studyContext={{
        patientName: orderInfo?.patient_name, accessionNumber: orderInfo?.accession_number, studyName: orderInfo?.service_name,
      }} />
    </div>
  );
};
