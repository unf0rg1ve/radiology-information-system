import { Alert, Descriptions, List, Tag, Typography } from 'antd';

export const formatKzt = (value: string | number | null | undefined) =>
  value == null ? 'Не задано' : `${Number(value).toLocaleString('ru-RU', { maximumFractionDigits: 2 })} ₸`;

export const priceStatus: Record<string, string> = {
  name_match: 'Справочная цена', published_match: 'Справочная цена',
  proposed_match: 'Сопоставление требует проверки', protocol_review: 'Другой / неполный протокол',
  legacy_or_undated: 'Историческая цена', not_found: 'Цена не найдена',
};

interface Offer {
  clinic: string; source_url: string; source_label: string; source_code?: string;
  amount_kzt: string; price_kind: string; scope?: string;
}
interface Reference {
  match_status: string; observed_on: string; note: string; duration_note: string; offers: Offer[];
  base: { amount_kzt: string; source_url: string; source_order: string; application_from: string; note: string; scope: string };
}

export function PaidPrice({ value, reference }: { value?: string | number | null; reference?: Reference | null }) {
  if (value != null) return <>{formatKzt(value)}</>;
  if (!reference || ['not_found', 'legacy_or_undated'].includes(reference.match_status)) return <>Не задано</>;
  if (reference.match_status === 'protocol_review') return <>Только варианты — см. детали</>;
  return <>{reference.offers.map((offer, index) => <div key={index}>
    {offer.price_kind === 'from' ? 'от ' : ''}{formatKzt(offer.amount_kzt)}
    <div><Typography.Text type="secondary" style={{ fontSize: 11 }}>справочно · {offer.clinic}</Typography.Text></div>
  </div>)}</>;
}

export function ServiceTariffs({ reference }: { reference: Reference }) {
  return <div style={{ marginTop: 12 }}>
    <Alert type="warning" showIcon message="Тарифные сведения не утверждены для расчётов"
      description={`Проверка сайтов: ${reference.observed_on}. Это не дата вступления цен в силу. Филиал, состав процедуры, контраст и расходные материалы нужно подтвердить.`} />
    <Descriptions size="small" column={1} style={{ marginTop: 12 }}>
      <Descriptions.Item label="Базовая стоимость ГОБМП / ОСМС (справочно)">
        {formatKzt(reference.base.amount_kzt)} · <a href={reference.base.source_url} target="_blank" rel="noopener noreferrer">{reference.base.source_order}</a>
      </Descriptions.Item>
      <Descriptions.Item label="Применение по источнику">С {reference.base.application_from}. {reference.base.scope} {reference.base.note}</Descriptions.Item>
      <Descriptions.Item label="Платные цены"><Tag color="orange">{priceStatus[reference.match_status]}</Tag>{reference.note}</Descriptions.Item>
      <Descriptions.Item label="Длительность">{reference.duration_note}</Descriptions.Item>
    </Descriptions>
    <List size="small" dataSource={reference.offers} locale={{ emptyText: 'Платная цена не найдена — это не бесплатная услуга' }}
      renderItem={(offer) => <List.Item>
        <div>
          <strong>{offer.price_kind === 'from' ? 'от ' : ''}{formatKzt(offer.amount_kzt)}</strong>
          {' · '}<a href={offer.source_url} target="_blank" rel="noopener noreferrer">{offer.clinic}</a>
          <div>{offer.source_code ? `${offer.source_code} · ` : ''}{offer.source_label}</div>
          {offer.scope && <Typography.Text type="secondary">{offer.scope}</Typography.Text>}
        </div>
      </List.Item>} />
  </div>;
}
