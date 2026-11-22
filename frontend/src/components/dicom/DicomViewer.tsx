import { useEffect, useId, useRef, useState } from 'react';
import type { CSSProperties } from 'react';
import { message } from 'antd';
import { apiClient } from '../../api/client';
import { useAuthStore } from '../../stores/authStore';
import { ViewerIcon } from './ViewerIcon';
import type { ViewerIconName } from './ViewerIcon';
import './dicom-viewer.css';

type Series = { uid: string; description: string; number: number | string; modality: string; instances: number };

const viewerTools: { value: ViewerIconName; label: string; hint: string }[] = [
  { value: 'Scroll', label: 'Срезы', hint: 'Перетаскивайте мышь вверх/вниз или прокручивайте колесо.' },
  { value: 'WindowLevel', label: 'Контраст', hint: 'Перетаскивайте мышь по снимку для изменения ширины и центра окна.' },
  { value: 'ZoomAndPan', label: 'Масштаб', hint: 'Колесо — масштаб, перетаскивание — перемещение снимка.' },
  { value: 'Ruler', label: 'Линейка', hint: 'Укажите две точки или протяните отрезок мышью.' },
  { value: 'Protractor', label: 'Угол', hint: 'Укажите три точки: начало, вершину угла и конец.' },
  { value: 'Rectangle', label: 'Прямоугольник', hint: 'Выделите область мышью — появится площадь, для КТ также среднее значение и разброс интенсивности.' },
  { value: 'Ellipse', label: 'Эллипс', hint: 'Выделите область мышью — появится площадь, для КТ также среднее значение и разброс интенсивности.' },
  { value: 'Arrow', label: 'Стрелка', hint: 'Протяните стрелку между двумя точками.' },
];
const drawTools = viewerTools.slice(3).map(item => item.value);
const presetLabels: Record<string, string> = {
  manual: 'Ручное окно', minmax: 'Автоконтраст', mediastinum: 'Средостение', lung: 'Лёгкие',
  bone: 'Кости', brain: 'Головной мозг', head: 'Голова',
};

function IconButton({ icon, label, active, disabled, onClick }: {
  icon: ViewerIconName; label: string; active?: boolean; disabled?: boolean; onClick: () => void;
}) {
  return <button type="button" className={`dwv-icon-button${active ? ' is-active' : ''}`}
    title={label} aria-label={label} aria-pressed={active} disabled={disabled} onClick={onClick}>
    <ViewerIcon name={icon} />
  </button>;
}

function DwvCanvas({ orderId, series }: { orderId: string; series: Series }) {
  const hostId = 'dwv-' + useId().replace(/[^a-zA-Z0-9-]/g, '');
  const host = useRef<HTMLDivElement>(null);
  const appRef = useRef<any>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [progress, setProgress] = useState(0);
  const [tool, setTool] = useState('Scroll');
  const [ready, setReady] = useState(false);
  const [monochrome, setMonochrome] = useState(false);
  const [inverted, setInverted] = useState(false);
  const [presets, setPresets] = useState<string[]>([]);
  const [preset, setPreset] = useState<string>();
  const [pixelUnits, setPixelUnits] = useState(false);
  const [history, setHistory] = useState({ index: 0, size: 0, annotations: 0 });
  const [display, setDisplay] = useState({ slice: 1, count: 1, width: 0, center: 0, zoom: 100 });
  const [confirmClear, setConfirmClear] = useState(false);
  const zoomBy = useRef<(step: number) => void>(() => {});
  const initialColourMap = useRef('plain');
  // Drawing activates a DrawLayer; the image remains in the base ViewLayer.
  const viewController = () => appRef.current?.getStageController()
    .getLayerGroupByDivId(hostId)?.getBaseViewLayer()?.getViewController();
  const selectTool = (value: ViewerIconName) => {
    const app = appRef.current;
    if (!app || !ready) return;
    app.setTool(drawTools.includes(value) ? 'Draw' : value);
    if (drawTools.includes(value)) app.setToolFeatures({ shapeName: value, shapeColour: '#ffd666' });
    setTool(value);
  };
  const moveToSlice = (value: number) => {
    const group = appRef.current?.getStageController().getLayerGroupByDivId(hostId);
    const helper = group?.getPositionHelper();
    if (helper) helper.setCurrentPosition(helper.getCurrentPositionAtScrollValue(value - 1));
  };
  const fitImage = () => {
    appRef.current?.getStageController().resetZoomPan();
    appRef.current?.getStageController().fitToContainer();
  };
  useEffect(() => {
    const abort = new AbortController();
    let app: any;
    let frame = 0;
    const resize = new ResizeObserver(() => {
      app?.getStageController().fitToContainer();
    });
    const start = async () => {
      try {
        const [{ App, AppOptions, ViewConfig, Point2D, custom }, response] = await Promise.all([
          import('dwv'), apiClient.get(`/pacs/orders/${orderId}/series/${series.uid}/instances`, { signal: abort.signal }),
        ]);
        if (abort.signal.aborted) return;
        const instances: { uid: string }[] = response.data;
        if (!instances.length) throw new Error('В серии нет DICOM-объектов');
        // ponytail: browser-memory ceiling, use a streaming/volume viewer for larger series.
        if (instances.length > 2000) throw new Error('Более 2000 объектов: для этой серии нужен специализированный просмотрщик');
        // Use DWV's quantification/units; no clinical values are calculated in the UI.
        custom.labelTexts = {
          ...custom.labelTexts,
          rectangle: { '*': '{surface}', CT: '{surface}\nСреднее: {mean}\nσ: {stdDev}' },
          ellipse: { '*': '{surface}', CT: '{surface}\nСреднее: {mean}\nσ: {stdDev}' },
        };
        app = new App(); appRef.current = app;
        const options = new AppOptions({ '*': [new ViewConfig(hostId)] });
        options.tools = { Scroll: {}, WindowLevel: {}, ZoomAndPan: {}, Draw: { options: drawTools } };
        options.viewOnFirstLoadItem = true;
        app.init(options);
        zoomBy.current = step => {
          const group = app.getStageController().getLayerGroupByDivId(hostId);
          const layer = group?.getBaseViewLayer();
          if (!layer || !host.current) return;
          const planePoint = layer.displayToMainPlanePos(new Point2D(host.current.clientWidth / 2, host.current.clientHeight / 2));
          group.addScale(step, layer.getViewController().getPlanePositionFromPlanePoint(planePoint));
          group.draw();
        };
        // DWV defaults to window-wide shortcuts. Scope them to the focused canvas
        // so Backspace/Ctrl+Z in the report editor cannot change annotations.
        app.getToolboxController().enableShortcuts(false);
        const updateDisplay = () => {
          if (abort.signal.aborted) return;
          const group = app.getStageController().getLayerGroupByDivId(hostId);
          const vc = group?.getBaseViewLayer()?.getViewController();
          if (!vc) return;
          setPreset(vc.getCurrentWindowPresetName());
          setInverted(vc.getColourMap() !== initialColourMap.current);
          const helper = group.getPositionHelper();
          const wl = vc.getWindowLevel();
          setDisplay({
            slice: helper.getCurrentPositionScrollValue() + 1,
            count: helper.getMaximumScrollValue() + 1,
            width: Math.round(wl?.width || 0), center: Math.round(wl?.center || 0),
            zoom: Math.round(Math.abs(group.getAddedScale().x) * 100),
          });
        };
        const syncDisplay = () => {
          cancelAnimationFrame(frame);
          frame = requestAnimationFrame(updateDisplay);
        };
        const syncHistory = () => queueMicrotask(() => {
          if (abort.signal.aborted) return;
          const undo = app.getUndoController();
          const annotations = app.getStageController().getDrawLayers()
            .reduce((count: number, layer: any) => count + layer.getDrawController().getAnnotationGroup().getList().length, 0);
          setHistory({ index: undo.getCurrentStackIndex(), size: undo.getStackSize(), annotations });
        });
        for (const name of ['undoadd', 'undoremove', 'undo', 'redo', 'annotationadd', 'annotationremove']) {
          app.addEventListener(name, syncHistory);
        }
        for (const name of ['wlchange', 'colourmapchange', 'positionchange', 'zoomchange']) app.addEventListener(name, syncDisplay);
        app.addEventListener('load', () => {
          if (abort.signal.aborted) return;
          const vc = app.getStageController().getLayerGroupByDivId(hostId)?.getBaseViewLayer()?.getViewController();
          if (!vc) return;
          initialColourMap.current = vc.getColourMap();
          setMonochrome(vc.isMonochrome());
          setPixelUnits(vc.getLengthUnit() !== 'unit.mm');
          setPresets(vc.getWindowLevelPresetsNames());
          // Once the series is complete, fit the whole field of view without
          // cropping anatomy or changing the DICOM pixel aspect ratio.
          app.getStageController().fitToContainer();
          syncDisplay();
          app.setTool('Scroll');
          setTool('Scroll');
          setReady(true);
        });
        app.addEventListener('loadend', () => { if (!abort.signal.aborted) setLoading(false); });
        app.addEventListener('loadprogress', (event: any) => { if (!abort.signal.aborted) setProgress(Math.round(event.detail.loaded || 0)); });
        app.addEventListener('error', () => {
          if (!abort.signal.aborted) { setError('Не удалось прочитать DICOM. Проверьте доступ к PACS и формат серии.'); setLoading(false); }
        });
        if (host.current) resize.observe(host.current);
        const token = useAuthStore.getState().token;
        // Only the RIS session token goes to our API; PACS credentials never leave backend.
        app.loadURLs(instances.map(item => `${apiClient.defaults.baseURL}/pacs/orders/${orderId}/series/${series.uid}/instances/${item.uid}/file`), {
          requestHeaders: [{ name: 'Authorization', value: `Bearer ${token}` }, { name: 'Accept', value: 'multipart/related; type="application/dicom"' }],
          batchSize: 6,
        });
      } catch (failure: any) {
        if (!abort.signal.aborted) { setError(failure.response?.data?.detail || failure.message || 'Ошибка загрузки'); setLoading(false); }
      }
    };
    start();
    return () => {
      abort.abort(); resize.disconnect(); cancelAnimationFrame(frame);
      zoomBy.current = () => {};
      app?.getToolboxController().enableShortcuts(false);
      app?.abortAllLoads(); app?.reset(); appRef.current = null;
    };
  }, [orderId, series.uid, hostId]);
  return <div className="dwv-canvas-panel">
    <nav className="dwv-tool-rail" aria-label="Инструменты снимка">
      {viewerTools.map((item, index) => <button key={item.value} type="button"
        className={`dwv-tool${tool === item.value ? ' is-active' : ''}${index === 3 ? ' dwv-tool-section' : ''}`}
        title={`${item.label}. ${item.hint}`} aria-label={item.label} aria-pressed={tool === item.value}
        disabled={!ready || (item.value === 'WindowLevel' && !monochrome)}
        onClick={() => selectTool(item.value)}>
        <ViewerIcon name={item.value} /><span>{item.label === 'Прямоугольник' ? 'Область' : item.label}</span>
      </button>)}
    </nav>
    <div className="dwv-image-workspace">
      <div className="dwv-image-toolbar">
        <label className="dwv-preset"><span>Окно</span>
          <select aria-label="Окно изображения" value={preset || ''} disabled={!ready || !monochrome}
            onChange={event => viewController()?.setWindowLevelPreset(event.target.value)}>
            {!presets.includes(preset || '') && <option value={preset || ''}>{presetLabels[preset || ''] || 'Загрузка…'}</option>}
            {presets.map(value => <option key={value} value={value}>
              {presetLabels[value] || value.replace(/^WINDOW(\d+)$/, 'Из DICOM · $1')}
            </option>)}
          </select>
        </label>
        <IconButton icon="invert" label="Инверсия" active={inverted} disabled={!ready || !monochrome} onClick={() => {
          viewController()?.setColourMap(inverted ? initialColourMap.current : initialColourMap.current === 'invPlain' ? 'plain' : 'invPlain');
        }} />
        <span className="dwv-toolbar-divider" />
        <IconButton icon="fit" label="Вписать снимок целиком" disabled={!ready} onClick={fitImage} />
        <IconButton icon="reset" label="Сбросить вид и контрастность" disabled={!ready} onClick={() => {
          fitImage(); viewController()?.resetWindowLevel(); viewController()?.setColourMap(initialColourMap.current);
        }} />
        <span className="dwv-toolbar-divider" />
        <IconButton icon="undo" label="Отменить пометку" disabled={!ready || history.index === 0}
          onClick={() => appRef.current?.getUndoController().undo()} />
        <IconButton icon="redo" label="Повторить пометку" disabled={!ready || history.index >= history.size}
          onClick={() => appRef.current?.getUndoController().redo()} />
        <IconButton icon="trash" label="Очистить пометки" disabled={!ready || history.annotations === 0}
          onClick={() => setConfirmClear(true)} />
        <span className="dwv-annotation-count" title="Пометки хранятся только в открытой серии">Пометки: {history.annotations}</span>
      </div>
      <div className="dwv-viewport">
        <div ref={host} id={hostId} className="dwv-layer-group" aria-label="DICOM-снимок" tabIndex={0}
      onPointerDownCapture={() => host.current?.focus({ preventScroll: true })}
      onKeyDown={event => {
        if (!ready || event.target !== host.current) return;
        if ((event.ctrlKey || event.metaKey) && ['z', 'y'].includes(event.key.toLowerCase())) {
          const undo = appRef.current?.getUndoController();
          if (event.key.toLowerCase() === 'y' || event.shiftKey) undo?.redo();
          else undo?.undo();
          event.preventDefault();
          return;
        }
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          moveToSlice(Math.max(1, Math.min(display.count, display.slice + (event.key === 'ArrowDown' ? 1 : -1))));
          event.preventDefault();
          return;
        }
        appRef.current?.getToolboxController().getSelectedTool()?.keydown?.(event.nativeEvent);
        if (['Delete', 'Backspace', 'Escape'].includes(event.key)) event.preventDefault();
      }} />
        <div className="dwv-overlay dwv-overlay-top">
          <span className="dwv-modality">{series.modality}</span>
          <span>Серия {series.number || '—'}<small>{series.description}</small></span>
        </div>
        {ready && <div className="dwv-overlay dwv-overlay-bottom">
          <span>{display.slice} <span className="dwv-muted">/ {display.count}</span><small>Срез</small></span>
          <span>{monochrome && <>W {display.width} · L {display.center}</>}<small>{pixelUnits ? 'Масштаб: пиксели' : 'Измерения по масштабу DICOM'}</small></span>
        </div>}
        {loading && <div className="dwv-loading" role="status">
          <span className="dwv-loading-ring" />Загрузка серии · {Math.min(progress, 99)}%
          <progress max={100} value={progress} aria-label="Загрузка DICOM" />
        </div>}
        {error && <div className="dwv-viewer-message is-error" role="alert">{error}</div>}
        {confirmClear && <div className="dwv-clear-dialog" role="alertdialog" aria-label="Очистить пометки серии">
          <strong>Удалить все пометки серии?</strong>
          <span>Действие можно отменить. Исходные снимки не изменятся.</span>
          <div><button type="button" onClick={() => setConfirmClear(false)}>Оставить</button>
            <button type="button" className="is-danger" onClick={() => {
              const app = appRef.current;
              if (app) {
                selectTool('Scroll');
                for (const layer of app.getStageController().getDrawLayers()) {
                  layer.getDrawController().removeAllAnnotationsWithCommand(app.getUndoController().addToUndoStack);
                }
              }
              setConfirmClear(false);
            }}>Удалить пометки</button></div>
        </div>}
      </div>
      <div className="dwv-navigation">
        <IconButton icon="previous" label="Предыдущий срез" disabled={!ready || display.slice <= 1} onClick={() => moveToSlice(display.slice - 1)} />
        <input className="dwv-slice-slider" type="range" aria-label="Номер среза" min={1} max={Math.max(display.count, 1)}
          value={display.slice} disabled={!ready || display.count <= 1} onChange={event => moveToSlice(Number(event.target.value))} />
        <IconButton icon="next" label="Следующий срез" disabled={!ready || display.slice >= display.count} onClick={() => moveToSlice(display.slice + 1)} />
        <output className="dwv-slice-number">{display.slice} / {display.count}</output>
        <span className="dwv-toolbar-divider" />
        <IconButton icon="minus" label="Уменьшить снимок" disabled={!ready || display.zoom <= 20} onClick={() => zoomBy.current(-0.2)} />
        <output className="dwv-zoom-number" title="Масштаб относительно вписанного снимка">{display.zoom}%</output>
        <IconButton icon="plus" label="Увеличить снимок" disabled={!ready || display.zoom >= 800} onClick={() => zoomBy.current(0.25)} />
      </div>
      <div className="dwv-statusline">
        <span title={viewerTools.find(item => item.value === tool)?.hint}><b>{viewerTools.find(item => item.value === tool)?.label}</b>
          <span className="dwv-status-hint"> · {viewerTools.find(item => item.value === tool)?.hint}</span></span>
        <span title="Пометки исчезнут при смене серии, обновлении или закрытии просмотра">Пометки временные</span>
      </div>
    </div>
  </div>;
}

export function DicomViewer({ orderId, height = 680, studyContext }: {
  orderId?: string | null;
  height?: number | string;
  studyContext?: { patientName?: string; accessionNumber?: string; studyName?: string };
}) {
  const viewerRef = useRef<HTMLDivElement>(null);
  const [series, setSeries] = useState<Series[]>([]);
  const [selected, setSelected] = useState<Series | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [seriesOpen, setSeriesOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  useEffect(() => {
    const changed = () => setFullscreen(document.fullscreenElement === viewerRef.current);
    document.addEventListener('fullscreenchange', changed);
    return () => document.removeEventListener('fullscreenchange', changed);
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    setSeries([]); setSelected(null); setError('');
    if (!orderId) return () => abort.abort();
    setLoading(true);
    apiClient.get(`/pacs/orders/${orderId}/series`, { signal: abort.signal }).then(response => {
      if (!abort.signal.aborted) {
        const items = (response.data as Series[]).sort((a, b) => Number(a.number || 0) - Number(b.number || 0));
        setSeries(items); setSelected(items[0] || null);
      }
    }).catch(failure => { if (!abort.signal.aborted) setError(failure.response?.data?.detail || 'Не удалось получить серии из PACS'); })
      .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [orderId, revision]);
  return <div ref={viewerRef} className="dicom-viewer dwv-viewer" style={{ '--viewer-height': typeof height === 'number' ? `${height}px` : height } as CSSProperties}>
    <header className="dwv-workspace-header">
      <button type="button" className={`dwv-series-toggle${seriesOpen ? ' is-active' : ''}`}
        aria-expanded={seriesOpen} aria-label="Список серий" onClick={() => setSeriesOpen(!seriesOpen)}>
        <ViewerIcon name="series" /><span>Серии</span><span className="dwv-count">{series.length}</span>
      </button>
      <div className="dwv-workspace-title" title={studyContext?.studyName}>
        <strong>{fullscreen && studyContext?.patientName ? studyContext.patientName : 'Снимки исследования'}</strong>
        <span>{fullscreen && studyContext?.accessionNumber ? studyContext.accessionNumber : 'DICOMweb'}</span>
      </div>
      <div className="dwv-header-actions">
        <span className="dwv-study-mode" title="DWV не сертифицирован для диагностического применения">Учебный режим</span>
        <IconButton icon="reset" label="Обновить серии" disabled={loading || !orderId} onClick={() => setRevision(value => value + 1)} />
        <IconButton icon="info" label="Справка просмотрщика" active={helpOpen} onClick={() => setHelpOpen(!helpOpen)} />
        <IconButton icon={fullscreen ? 'exitFullscreen' : 'fullscreen'} label={fullscreen ? 'Выйти из полного экрана' : 'На весь экран'} onClick={() => {
          const action = fullscreen ? document.exitFullscreen() : viewerRef.current?.requestFullscreen();
          action?.catch(() => message.error('Полноэкранный режим недоступен'));
        }} />
      </div>
    </header>
    <div className="dwv-workspace-body">
      {seriesOpen && <aside className="dwv-series-panel" aria-label="Серии исследования">
        <div className="dwv-panel-label">СЕРИИ ИССЛЕДОВАНИЯ</div>
        {series.map(item => <button type="button" key={item.uid}
          className={`dwv-series-card${selected?.uid === item.uid ? ' is-selected' : ''}`}
          aria-pressed={selected?.uid === item.uid} onClick={() => setSelected(item)}>
          <div className="dwv-series-card-top"><span>{item.modality}</span><span>№ {item.number || '—'}</span></div>
          <strong>{item.description || 'Без описания'}</strong>
          <span>{item.instances || '—'} объектов</span>
        </button>)}
        {!series.length && <p className="dwv-muted">{loading ? 'Получение серий…' : 'Серии отсутствуют'}</p>}
        <div className="dwv-series-note">Выберите серию для просмотра. При переключении временные пометки сбрасываются.</div>
      </aside>}
      {!orderId ? <div className="dwv-viewer-message">Выберите направление для просмотра снимков</div>
        : loading ? <div className="dwv-viewer-message" role="status">Получение серий из PACS…</div>
        : error ? <div className="dwv-viewer-message is-error" role="alert">{error}</div>
        : !selected ? <div className="dwv-viewer-message">В PACS нет серий для этого исследования</div>
        : <DwvCanvas key={`${orderId}-${selected.uid}-${revision}`} orderId={orderId} series={selected} />}
    </div>
    {helpOpen && <aside className="dwv-help-panel" aria-label="Справка просмотрщика">
      <div><strong>Работа со снимком</strong><IconButton icon="close" label="Закрыть справку" onClick={() => setHelpOpen(false)} /></div>
      <p>Выберите инструмент слева. Наведите указатель на значок, чтобы увидеть подсказку.</p>
      <p>Колесо переключает срезы; в инструменте «Масштаб» — приближает изображение. Ползунок внизу позволяет перейти к нужному срезу.</p>
      <p>Для правки пометки нажмите на неё и перемещайте точки. Delete — удалить, Esc — отменить построение. Ctrl+Z / Ctrl+Y — отмена и повтор, когда выбран снимок.</p>
      <p>Размеры рассчитываются по масштабу DICOM. Если масштаб отсутствует, используются пиксели.</p>
      <p>Пометки временные: смена серии, обновление или закрытие просмотра их сбрасывают. Исходные снимки в PACS не меняются.</p>
      <p className="dwv-help-license">DWV · GPL-3.0. Учебный просмотрщик, не сертифицирован для диагностического применения.</p>
    </aside>}
  </div>;
}
