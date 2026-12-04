import {LitElement, css, html} from 'lit';
import {customElement, property, state} from 'lit/decorators.js';
import {AsyncDirective} from 'lit/async-directive.js';
import {directive} from 'lit/directive.js';
import {nothing} from 'lit';
import {keyed} from 'lit/directives/keyed.js';

class AuthenticatedMediaDirective extends AsyncDirective {
  private requestUrl = '';
  private objectUrl = '';
  private controller?: AbortController;
  render(_hass: any, _url: string, _rotation = 0) { return nothing; }
  private async rotateImage(blob: Blob, degrees: number) {
    const image = await createImageBitmap(blob);
    const radians = (degrees % 360) * Math.PI / 180;
    const width = Math.ceil(Math.abs(image.width * Math.cos(radians)) + Math.abs(image.height * Math.sin(radians)));
    const height = Math.ceil(Math.abs(image.width * Math.sin(radians)) + Math.abs(image.height * Math.cos(radians)));
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d');
    if (!context) { image.close(); throw new Error('Canvas is unavailable'); }
    context.translate(width / 2, height / 2);
    context.rotate(radians);
    context.drawImage(image, -image.width / 2, -image.height / 2);
    image.close();
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob((result) => result ? resolve(result) : reject(new Error('Unable to rotate preview')), 'image/jpeg', 0.94));
  }
  update(part: any, [hass, url, rotation = 0]: [any, string, number?]) {
    const element = part.element as HTMLImageElement | HTMLVideoElement;
    if (!url) return nothing;
    const requestUrl = `${url}|rotation=${element.tagName === 'IMG' ? rotation : 0}`;
    if (requestUrl === this.requestUrl) return nothing;
    this.controller?.abort();
    this.requestUrl = requestUrl;
    const token = hass?.auth?.data?.access_token;
    if (!token) {
      element.src = url;
      return nothing;
    }
    this.controller = new AbortController();
    void fetch(url, {headers: {Authorization: `Bearer ${token}`}, signal: this.controller.signal})
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.blob();
      })
      .then(async (blob) => {
        if (this.requestUrl !== requestUrl) return;
        const displayBlob = element.tagName === 'IMG' && rotation % 360 !== 0
          ? await this.rotateImage(blob, rotation)
          : blob;
        if (this.requestUrl !== requestUrl) return;
        if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
        this.objectUrl = URL.createObjectURL(displayBlob);
        element.src = this.objectUrl;
      })
      .catch((error: unknown) => {
        if (this.requestUrl !== requestUrl) return;
        element.removeAttribute('src');
        element.title = `Unable to load authenticated media: ${String(error)}`;
      });
    return nothing;
  }
  disconnected() {
    this.controller?.abort();
    this.controller = undefined;
    if (this.objectUrl) URL.revokeObjectURL(this.objectUrl);
    this.objectUrl = '';
    this.requestUrl = '';
  }
}
const authenticatedMedia = directive(AuthenticatedMediaDirective);

type Sensor = {value: string; unit?: string; observed_at?: string};
type Frame = {id: number; operation_id?:string; time: string; file: string; elapsed_seconds?: number; duration_ms?:number; freshness?:string; changed_since_previous?:boolean|null; sensors?: Record<string, Sensor>};
type TimelinePoint = {index:number; time:string; sensors:Record<string,Sensor>};
type GrowthMethod = 'brightness_threshold'|'brightness_edge'|'bright_pixels';
type GrowthFrame = {frame_id:number;file:string;time:string;elapsed_seconds:number;sha256:string;duplicate_of?:number|null;methods:Record<GrowthMethod,{reliable:boolean;reason:string;confidence:number;factor:number|null;surface_y:number|null;reference_surface_y:number|null;reference_frame_id:number|null;annotated_file:string|null;parameters:Record<string,unknown>}>};
type GrowthAnalysis = {analysis_version:string;status:string;processed_frames:number;total_frames:number;reference_frames:Record<GrowthMethod,{frame_id:number;file:string;surface_y:number}|null>;parameters:Record<GrowthMethod,Record<string,unknown>>;frames:GrowthFrame[]};
type Session = {id: string; status: string; frame_count: number; last_frame?: Frame; started: string; ended?: string; next_capture_at?:string; name: string; notes?: string; path?: string; interval?: number; measure_growth?:boolean; rotation_degrees?:number; capture_error_count?: number; last_capture_error?: string; capture_bytes_total?:number; logs_bytes?:number; capture_timing_statistics?:{average_ms?:number;maximum_ms?:number}; temperature_statistics?: {average:number;minimum:number;maximum:number}; video?: {fps: number; validated: boolean; status: string; progress: number;task_id?:string;duration_seconds?:number;resolution?:string;codec?:string;bitrate?:string;bytes?:number}; preview_video?: {status:string; progress:number;fps?:number;validated?:boolean;duration_seconds?:number;resolution?:string;bytes?:number}};
type Fermenter = {id: string; name: string; camera: string; camera_platform?:string; live_supported:boolean; log_level: string; interval: number; fps: number; latest_preview_capture?:{id:string;time:string;freshness:string;changed_since_previous?:boolean|null}; video_defaults?:{resolution:string;quality:number;overlay_date:boolean;overlay_elapsed:boolean;overlay_temperature:boolean;overlay_humidity:boolean;overlay_position:string;overlay_size:number;overlay_color:string;rotation_degrees:number}; free_space_bytes?: number; active: boolean; session?: Session};

@customElement('fermentation-timelapse-panel')
export class FermentationPanel extends LitElement {
  @property({attribute: false}) hass: any;
  @state() private entries: Fermenter[] = [];
  @state() private sessions: Session[] = [];
  @state() private logs: any[] = [];
  @state() private logPage = 0;
  @state() private logTotal = 0;
  @state() private logErrors = 0;
  @state() private logWarnings = 0;
  @state() private selected = '';
  @state() private activeTab = 'session';
  @state() private frameMode = 'original';
  @state() private growthEnabled = true;
  @state() private growthMethod = 'compare';
  @state() private growthVersion = '';
  @state() private growthVersions: Array<Record<string, any>> = [];
  @state() private growthData?: GrowthAnalysis;
  @state() private growthBusy = false;
  @state() private sessionId = '';
  @state() private frameIndex = 0;
  @state() private frameOffset = 0;
  @state() private framePage: Frame[] = [];
  @state() private timeline: TimelinePoint[] = [];
  @state() private firstFrame?: Frame;
  @state() private lastFrame?: Frame;
  @state() private image = '';
  @state() private liveUrl = '';
  @state() private compareIndex = -1;
  @state() private compareFrameA?: {sessionId:string; frame:Frame};
  @state() private compareFrameB?: {sessionId:string; frame:Frame};
  @state() private compareSessionId = '';
  @state() private comparisonTimeline: TimelinePoint[] = [];
  @state() private playing = false;
  @state() private speed = 1;
  @state() private zoom = 1;
  @state() private filter = '';
  @state() private fromDate = '';
  @state() private toDate = '';
  @state() private busy = false;
  @state() private error = '';
  @state() private diagnosticUrl = '';
  @state() private diagnosticIncludeMedia = false;
  @state() private logsPaused = false;
  @state() private logLevel = '';
  @state() private logResult = '';
  @state() private logQuery = '';
  @state() private logSessionId = '';
  @state() private logOperationId = '';
  @state() private logComponent = '';
  @state() private logStart = '';
  @state() private logEnd = '';
  @state() private autoScroll = true;
  @state() private probeResult: any = null;
  @state() private newSessionName = '';
  @state() private now = Date.now();
  @state() private videoResolution = 'original';
  @state() private videoQuality = 23;
  @state() private videoOverlayDate = false;
  @state() private videoOverlayElapsed = false;
  @state() private videoOverlayTemperature = false;
  @state() private videoOverlayHumidity = false;
  @state() private videoOverlayPosition = 'bottom_left';
  @state() private videoOverlaySize = 24;
  @state() private videoOverlayColor = '#ffffff';
  @state() private rotationDegrees = 0;
  @state() private previewBusy = false;
  @state() private previewMessage = '';
  @state() private previewVisible = false;
  private poller?: number;
  private player?: number;
  private clock?: number;
  private loading = false;
  private loadAgain = false;
  private analysisUnsubscribe?: () => void;
  private analysisConnection?: any;

  static styles = css`
    :host{display:block;padding:clamp(12px,3vw,28px);color:var(--primary-text-color)}main{max-width:1180px;margin:auto}
    .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px}.grid>section{min-width:0}
    section{background:var(--card-background-color);border-radius:16px;padding:18px;margin:12px 0;box-shadow:var(--ha-card-box-shadow)}
    button,select,input{font:inherit;padding:9px 12px;border-radius:9px;border:1px solid var(--divider-color);margin:4px;background:var(--card-background-color);color:var(--primary-text-color)}
    button{background:var(--primary-color);color:var(--text-primary-color);cursor:pointer}button[disabled]{opacity:.5;cursor:default}
    img{max-width:100%;max-height:68vh;width:auto;height:auto;object-fit:contain;display:block;margin:10px auto;border-radius:12px;transform-origin:center;transition:transform .15s}.session-thumb{width:112px;height:74px;object-fit:cover;margin:0 10px 0 0}video{width:100%;max-height:70vh}
    small{opacity:.75}.ERROR,.CRITICAL{color:var(--error-color)}.WARNING{color:var(--warning-color)}.log{font:12px monospace;white-space:pre-wrap;overflow-wrap:anywhere;border-bottom:1px solid var(--divider-color);padding:8px}.log-list{max-height:45vh;overflow:auto}
    input[type=range]{width:min(100%,700px)}.toolbar{display:flex;flex-wrap:wrap;align-items:center}.frame-image{width:100%;max-height:68vh;overflow:hidden;display:flex;align-items:center;justify-content:center}.frame-image img{max-width:100%;max-height:68vh}.notes{white-space:pre-wrap}
    .tabs{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 18px;border-bottom:1px solid var(--divider-color);padding-bottom:8px}.tabs button[aria-selected="true"]{background:var(--primary-color);font-weight:600}.tab-panel[hidden],.mode-panel[hidden]{display:none!important}.mode-tabs{display:flex;gap:8px;margin:8px 0 16px}.growth-view{min-width:0}.growth-chart{width:100%;margin:16px 0 24px}.growth-legend{display:flex;flex-wrap:wrap;gap:14px;margin:8px 0;font-size:.9em}.growth-legend span{display:inline-flex;align-items:center;gap:6px}.growth-legend i{display:inline-block;width:12px;height:12px;border-radius:50%}.growth-plot-row{display:grid;grid-template-columns:52px minmax(0,1fr);gap:8px;align-items:stretch}.growth-y-labels{display:flex;flex-direction:column;justify-content:space-between;text-align:right;font-size:.75em;padding:2px 0}.growth-plot{position:relative;width:100%;aspect-ratio:800/220;border-left:1px solid var(--divider-color);border-bottom:1px solid var(--divider-color);background:repeating-linear-gradient(to bottom,transparent 0,transparent calc(33.333% - 1px),var(--divider-color) 33.333%,transparent calc(33.333% + 1px),transparent 100%)}.growth-line{position:absolute;height:3px;transform-origin:left center;pointer-events:none;border-radius:3px;z-index:1}.growth-point{position:absolute;width:14px;height:14px;min-width:14px;padding:0;margin:-7px 0 0 -7px;border:2px solid var(--primary-background-color);border-radius:50%;z-index:2;cursor:pointer}.growth-x-labels{display:flex;justify-content:space-between;margin:5px 0 0 60px;font-size:.75em}.growth-result{min-width:0}.growth-result img{max-height:52vh}.preview-view{position:relative;max-width:100%;overflow:hidden;display:flex;align-items:center;justify-content:center;border-radius:12px;background:var(--primary-background-color)}.preview-view img{max-width:100%;max-height:55vh;object-fit:contain}.preview-close{position:absolute;z-index:1;right:8px;top:8px}
    .growth-line{display:block!important;height:4px!important;z-index:3!important}.growth-point{width:10px!important;height:10px!important;min-width:10px!important;margin:-5px 0 0 -5px!important}
    @media(max-width:600px){button,select,input{max-width:100%}section{padding:14px}}
  `;

  connectedCallback() { super.connectedCallback(); void this.subscribeAnalysisUpdates(); void this.load(); this.addEventListener('keydown', this.key); this.poller = window.setInterval(() => void this.load(), 15000); this.clock = window.setInterval(() => this.now = Date.now(), 1000); }
  disconnectedCallback() { super.disconnectedCallback(); this.analysisUnsubscribe?.(); this.analysisUnsubscribe = undefined; this.analysisConnection = undefined; this.removeEventListener('keydown', this.key); if (this.poller) window.clearInterval(this.poller); if (this.clock) window.clearInterval(this.clock); this.stopPlayback(); }
  protected updated(changed: Map<string, unknown>) { if (changed.has('hass')) void this.subscribeAnalysisUpdates(); }
  private async subscribeAnalysisUpdates() {
    const connection=this.hass?.connection;
    if(!connection?.subscribeEvents||connection===this.analysisConnection)return;
    this.analysisUnsubscribe?.();this.analysisConnection=connection;
    try { this.analysisUnsubscribe=await connection.subscribeEvents((event:any)=>{const data=event?.data;if(data?.entry_id===this.selected&&data?.session_id===this.sessionId)void this.load()},'fermentation_timelapse_analysis_updated'); }
    catch(err){this.error=`Analysis event subscription failed: ${String(err)}`;}
  }
  private key = (e: KeyboardEvent) => {
    if ((e.target as HTMLElement)?.tagName === 'INPUT') return;
    if (e.key === 'ArrowRight') void this.selectFrame(this.frameIndex + 1);
    if (e.key === 'ArrowLeft') void this.selectFrame(this.frameIndex - 1);
    if (e.key === ' ') { e.preventDefault(); this.togglePlayback(); }
  };
  private async load() {
    if (this.loading) {
      this.loadAgain = true;
      return;
    }
    this.loading = true;
    try {
      const previousSessionId = this.sessionId;
      const previousFrameCount = this.frameCount;
      const wasFollowingLatest = previousFrameCount > 0 && this.frameIndex >= previousFrameCount - 1;
      const result = await this.hass.callWS({type: 'fermentation_timelapse/list'});
      this.entries = result.entries;
      if (!this.entries.some((entry) => entry.id === this.selected)) {
        this.selected = this.entries[0]?.id || '';
        this.sessionId = '';
        this.image = '';
      }
      const video = this.current?.video_defaults;
      if (video) {
        this.videoResolution = video.resolution;
        this.videoQuality = video.quality;
        this.videoOverlayDate = video.overlay_date;
        this.videoOverlayElapsed = video.overlay_elapsed;
        this.videoOverlayTemperature = video.overlay_temperature;
        this.videoOverlayHumidity = video.overlay_humidity;
        this.videoOverlayPosition = video.overlay_position;
        this.videoOverlaySize = video.overlay_size;
        this.videoOverlayColor = video.overlay_color;
        this.rotationDegrees = video.rotation_degrees || 0;
      }
      if (this.selected) {
        const [history, logPage] = await Promise.all([
          this.hass.callWS({type: 'fermentation_timelapse/sessions', entry_id: this.selected}),
          this.logsPaused ? Promise.resolve({records: this.logs, total:this.logTotal, errors:this.logErrors, warnings:this.logWarnings}) : this.hass.callWS({type: 'fermentation_timelapse/logs', entry_id: this.selected, page: this.logPage, page_size: 100, level: this.logLevel || undefined, result: this.logResult || undefined, query: this.logQuery || undefined, session_id: this.logSessionId || undefined, operation_id: this.logOperationId || undefined, component: this.logComponent || undefined, start: this.logStart ? new Date(this.logStart).toISOString() : undefined, end: this.logEnd ? new Date(this.logEnd).toISOString() : undefined}),
        ]);
        this.sessions = history.sessions;
        this.logs = logPage.records;
        this.logTotal = logPage.total || 0;
        this.logErrors = logPage.errors || 0;
        this.logWarnings = logPage.warnings || 0;
        await this.updateComplete;
        if (this.autoScroll) {
          const container = this.shadowRoot?.querySelector('.log-list');
          if (container) container.scrollTop = 0;
        }
        const activeSessionId = this.current?.active ? this.current.session?.id : undefined;
        if (activeSessionId && this.sessionId !== activeSessionId) this.sessionId = activeSessionId;
        else if (!this.sessionId) this.sessionId = this.sessions[0]?.id || '';
        if (this.current?.active && this.current.session) this.growthEnabled = this.current.session.measure_growth !== false;
        const sessionChanged = previousSessionId !== this.sessionId;
        const frameCount = this.frameCount;
        const targetFrame = frameCount
          ? sessionChanged || wasFollowingLatest
            ? frameCount - 1
            : Math.min(this.frameIndex, frameCount - 1)
          : 0;
        this.frameIndex = targetFrame;
        const requestedPage = Math.floor(targetFrame / 100);
        await Promise.all([this.loadFramePage(requestedPage), this.loadTimeline()]);
        if (frameCount) await this.selectFrame(targetFrame);
        else this.image = '';
        await this.loadGrowth();
      }
    } catch (err) { this.error = String(err); }
    finally {
      this.loading = false;
      if (this.loadAgain) {
        this.loadAgain = false;
        void this.load();
      }
    }
  }
  private async act(service: string, data: Record<string, unknown> = {}) {
    this.busy = true; this.error = '';
    try { await this.hass.callWS({type: 'fermentation_timelapse/action', entry_id: this.selected, action: service, data}); await this.load(); }
    catch (err) { this.error = String(err); }
    finally { this.busy = false; }
  }
  private async takePreview() {
    this.previewBusy = true;
    this.previewMessage = this.t('captureWorking');
    this.error = '';
    try {
      await this.hass.callWS({type: 'fermentation_timelapse/capture_preview', entry_id: this.selected});
      await this.load();
      this.previewVisible = true;
      this.previewMessage = this.t('previewReady');
    } catch (err) {
      this.previewMessage = '';
      this.error = String(err);
    } finally { this.previewBusy = false; }
  }
  private async downloadMedia(url: string, filename: string) {
    try {
      const token = this.hass?.auth?.data?.access_token;
      const response = await fetch(url, token ? {headers: {Authorization: `Bearer ${token}`}} : {});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const objectUrl = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (err) { this.error = `Download failed: ${String(err)}`; }
  }
  private async ws(type: string, values: Record<string, unknown> = {}) {
    try { await this.hass.callWS({type: `fermentation_timelapse/${type}`, entry_id: this.selected, ...values}); await this.load(); }
    catch (err) { this.error = String(err); }
  }
  private async setVideoPreference(key:string, value:string|number|boolean) {
    await this.ws('set_setting', {key, value});
  }
  private async loadGrowth(version?: string) {
    if (!this.selected || !this.sessionId) { this.growthData = undefined; this.growthVersions = []; return; }
    try {
      const response = await this.hass.callWS({type:'fermentation_timelapse/growth_analysis', entry_id:this.selected, session_id:this.sessionId, action:'status', version:version || this.growthVersion || undefined});
      this.growthVersions = response.versions || [];
      this.growthData = response.analysis || undefined;
      this.growthVersion = response.selected_version || '';
    } catch (err) { this.error = String(err); }
  }
  private async processGrowth() {
    if (!this.sessionId || this.growthBusy) return;
    this.growthBusy = true;
    try {
      const response = await this.hass.callWS({type:'fermentation_timelapse/growth_analysis', entry_id:this.selected, session_id:this.sessionId, action:'process'});
      this.growthVersion = response.analysis_version || this.growthVersion;
      await this.loadGrowth(this.growthVersion);
    } catch (err) { this.error = String(err); }
    finally { this.growthBusy = false; }
  }
  private async setGrowthEnabled(enabled: boolean) {
    this.growthEnabled = enabled;
    if (!this.current?.active) return;
    await this.act('set_growth_enabled', {enabled});
    await this.loadGrowth();
  }
  private growthMethodName(method: GrowthMethod) {
    return this.t(method === 'brightness_threshold' ? 'growthThreshold' : method === 'brightness_edge' ? 'growthEdge' : 'growthBrightPixels');
  }
  private growthChart() {
    const methods: GrowthMethod[] = this.growthMethod === 'compare'
      ? ['brightness_threshold','brightness_edge','bright_pixels']
      : [this.growthMethod as GrowthMethod];
    const data = this.growthData?.frames || [];
    const values = methods.flatMap((method) => data.map((row) => Number(row.methods[method]?.factor)).filter((value) => Number.isFinite(value)));
    if (!data.length) return html`<p>${this.t('growthNoFrames')}</p>`;
    if (!values.length) return html`<p>${this.t('growthNoReliable')}</p>`;
    const max = Math.max(...values, 1), low = 1, high = max + Math.max(0.1, max - 1) * 0.12;
    const duration=Math.max(1,...data.map((row)=>row.elapsed_seconds||0));
    const x=(row:GrowthFrame)=>6.25+((row.elapsed_seconds||0)/duration)*90;
    const y=(value:number)=>5+((high-Math.max(low,value))/(high-low))*90;
    const colors:Record<GrowthMethod,string>={brightness_threshold:'#f0ad32',brightness_edge:'#38a6d7',bright_pixels:'#55bf72'};
    return html`<div class="growth-chart"><div class="growth-legend">${methods.map((method)=>html`<span><i style="background:${colors[method]}"></i>${this.growthMethodName(method)}</span>`)}</div><div class="growth-plot-row"><div class="growth-y-labels">${[0,1,2,3].map((tick)=>html`<span>x${(high-(high-low)*tick/3).toFixed(2)}</span>`)}</div><div class="growth-plot" role="img" aria-label=${this.t('growthChart')}>
      ${methods.map((method)=>{
        const segments:GrowthFrame[][]=[];let segment:GrowthFrame[]=[];
        const validRows=data.filter((row)=>row.methods[method]?.reliable&&row.methods[method]?.factor!=null&&Number.isFinite(Number(row.methods[method]?.factor)));
        for(const row of data){if(validRows.includes(row)){segment.push(row)}else if(segment.length){segments.push(segment);segment=[]}}
        if(segment.length)segments.push(segment);
        const lines=segments.flatMap((part)=>part.slice(1).map((row,index)=>{const previous=part[index], x1=x(previous),y1=y(Number(previous.methods[method].factor)),x2=x(row),y2=y(Number(row.methods[method].factor)),dx=x2-x1,dy=(y2-y1)*0.275;return {left:x1,top:y1,width:Math.hypot(dx,dy),angle:Math.atan2(dy,dx)*180/Math.PI};}));
        return html`${lines.map((line)=>html`<span class="growth-line" style="left:${line.left}%;top:${line.top}%;width:${line.width}%;transform:rotate(${line.angle}deg);background:${colors[method]}"></span>`)}${validRows.map((row)=>{const factor=Number(row.methods[method].factor);return html`<button class="growth-point" title="${row.time} · x${factor.toFixed(4)}" aria-label="${this.growthMethodName(method)} ${row.time} x${factor.toFixed(2)}" style="left:${x(row)}%;top:${y(factor)}%;background:${colors[method]}" @click=${()=>this.selectFrame(row.frame_id-1)}></button>`})}`;
      })}</div></div><div class="growth-x-labels"><span>0</span><span>${Math.round(duration/60)} ${this.t('minutes')}</span></div></div>`;
  }
  private growthView() {
    const sessionId=this.sessionId, version=this.growthData?.analysis_version || this.growthVersion;
    const selectedRow=this.growthData?.frames.find((row)=>row.frame_id===this.selectedFrame?.id) || this.growthData?.frames.at(-1);
    const methods:GrowthMethod[]=this.growthMethod==='compare'?['brightness_threshold','brightness_edge','bright_pixels']:[this.growthMethod as GrowthMethod];
    const progress=this.growthData?.total_frames ? Math.round((this.growthData.processed_frames/this.growthData.total_frames)*100) : 0;
    return html`<div class="growth-view"><div class="toolbar"><label>${this.t('growthMethod')} <select .value=${this.growthMethod} @change=${(e:Event)=>this.growthMethod=(e.target as HTMLSelectElement).value}><option value="compare">${this.t('growthCompare')}</option><option value="brightness_threshold">${this.t('growthThreshold')}</option><option value="brightness_edge">${this.t('growthEdge')}</option><option value="bright_pixels">${this.t('growthBrightPixels')}</option></select></label>
      ${this.growthVersions.length>1?html`<label>${this.t('growthVersion')} <select .value=${this.growthVersion} @change=${(e:Event)=>{this.growthVersion=(e.target as HTMLSelectElement).value;void this.loadGrowth(this.growthVersion)}}>${this.growthVersions.map((item)=>html`<option value=${item.analysis_version}>${item.analysis_version} · ${item.status}</option>`)}</select></label>`:''}
      <button ?disabled=${!sessionId||this.growthBusy||this.growthData?.status==='running'} @click=${()=>this.processGrowth()}>${this.growthBusy||this.growthData?.status==='running'?this.t('growthProcessing'):this.t('growthReprocess')}</button></div>
      <small>${this.growthData?`${version} · ${this.growthData.status} · ${this.growthData.processed_frames}/${this.growthData.total_frames} (${progress}%)`:this.t('growthNotRun')}</small>
      ${this.growthChart()}
      <div class="grid">${methods.map((method)=>{const measurement=selectedRow?.methods[method];const reference=this.growthData?.reference_frames?.[method];const annotation=measurement?.annotated_file;const annotationUrl=annotation&&version?`/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(sessionId)}/analysis/${encodeURIComponent(version)}/${method}/${encodeURIComponent(annotation)}`:'';return html`<section class="growth-result"><h3>${this.growthMethodName(method)}</h3><p>${measurement?.reliable&&measurement.factor!=null?`x${measurement.factor.toFixed(2)}`:this.t('growthUnreliable')}</p><p>${this.t('growthConfidence')}: ${measurement?.confidence?.toFixed(2) ?? '—'} · ${this.t('growthReference')}: ${reference?.frame_id ?? '—'}</p><small>${measurement?.reason||''}</small>${annotationUrl?html`<img ${authenticatedMedia(this.hass,annotationUrl)} alt="${this.growthMethodName(method)} · ${this.t('selectedImage')}">`:''}</section>`})}</div>
      ${this.growthMethod==='bright_pixels'?html`<p>${this.t('growthPixelsHelp')}</p>`:''}
    </div>`;
  }
  private async exportDiagnostics() {
    try { const result = await this.hass.callWS({type: 'fermentation_timelapse/export_diagnostics', entry_id: this.selected, session_id: this.sessionId || undefined, include_media: this.diagnosticIncludeMedia}); this.diagnosticUrl = result.url; }
    catch (err) { this.error = String(err); }
  }
  private async exportLogs() {
    try {
      const result = await this.hass.callWS({type:'fermentation_timelapse/export_logs', entry_id:this.selected, level:this.logLevel || undefined, result:this.logResult || undefined, query:this.logQuery || undefined, session_id:this.logSessionId || undefined, operation_id:this.logOperationId || undefined, component:this.logComponent || undefined, start:this.logStart ? new Date(this.logStart).toISOString() : undefined, end:this.logEnd ? new Date(this.logEnd).toISOString() : undefined});
      this.diagnosticUrl = result.url;
    } catch (err) { this.error = String(err); }
  }
  private openSessionLogs(sessionId:string, component?:string, operationId?:string) {
    this.activeTab = 'logs';
    this.logSessionId = sessionId;
    this.logComponent = component || '';
    this.logOperationId = operationId || '';
    this.logPage = 0;
    void this.load();
    window.setTimeout(() => this.shadowRoot?.querySelector('#log-section')?.scrollIntoView({behavior:'smooth'}), 0);
  }
  private async toggleLive() {
    if (this.liveUrl) { this.liveUrl = ''; return; }
    try {
      const result = await this.hass.callWS({type: 'camera/stream', entity_id: this.current?.camera, format: 'hls'});
      this.liveUrl = result.url;
    } catch (err) { this.error = `${this.t('liveError')}: ${String(err)}`; }
  }
  private async runProbe(probe: string) {
    this.probeResult = null;
    try { this.probeResult = await this.hass.callWS({type:'fermentation_timelapse/diagnostic_probe', entry_id:this.selected, probe, session_id:this.sessionId || undefined}); }
    catch (err) { this.probeResult = {ok:false, error:String(err)}; }
  }
  private get current() { return this.entries.find((entry) => entry.id === this.selected); }
  private get chosen() { return this.sessions.find((session) => session.id === this.sessionId) || this.current?.session; }
  private get frames() { return this.framePage; }
  private get frameCount() { return this.chosen?.frame_count || 0; }
  private get selectedFrame() { return this.frames[this.frameIndex - this.frameOffset]; }
  private async loadFramePage(page: number) {
    if (!this.sessionId) { this.framePage = []; this.frameOffset = 0; return; }
    const result = await this.hass.callWS({type:'fermentation_timelapse/frames', entry_id:this.selected, session_id:this.sessionId, page, page_size:100});
    this.framePage = result.frames;
    this.frameOffset = result.offset;
  }
  private async loadTimeline() {
    if (!this.sessionId) { this.timeline = []; return; }
    const result = await this.hass.callWS({type:'fermentation_timelapse/timeline', entry_id:this.selected, session_id:this.sessionId, max_points:1500});
    this.timeline = result.points || [];
  }
  private async loadComparisonTimeline() {
    if (!this.compareSessionId) { this.comparisonTimeline = []; return; }
    try {
      const result = await this.hass.callWS({type:'fermentation_timelapse/timeline', entry_id:this.selected, session_id:this.compareSessionId, max_points:1500});
      this.comparisonTimeline = result.points || [];
    } catch (err) { this.error = String(err); }
  }
  private async loadComparisonFrames() {
    if (!this.frameCount) { this.firstFrame = undefined; this.lastFrame = undefined; return; }
    const lastPage = Math.floor((this.frameCount - 1) / 100);
    const [first, last] = await Promise.all([
      this.hass.callWS({type:'fermentation_timelapse/frames', entry_id:this.selected, session_id:this.sessionId, page:0, page_size:100}),
      this.hass.callWS({type:'fermentation_timelapse/frames', entry_id:this.selected, session_id:this.sessionId, page:lastPage, page_size:100}),
    ]);
    this.firstFrame = first.frames[0];
    this.lastFrame = last.frames.at(-1);
  }
  private get visibleSessions() {
    const term = this.filter.toLocaleLowerCase();
    return this.sessions.filter((session) => (!term || `${session.name} ${session.notes || ''} ${session.started}`.toLocaleLowerCase().includes(term)) && (!this.fromDate || session.started.slice(0, 10) >= this.fromDate) && (!this.toDate || session.started.slice(0, 10) <= this.toDate));
  }
  private async selectFrame(index: number) {
    this.frameIndex = Math.max(0, Math.min(this.frameCount - 1, index));
    const page = Math.floor(this.frameIndex / 100);
    if (page * 100 !== this.frameOffset) await this.loadFramePage(page);
    const frame = this.frames[this.frameIndex - this.frameOffset]; if (!frame) return;
    this.sessionId = this.chosen?.id || this.sessionId;
    this.image = `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.sessionId)}/${encodeURIComponent(frame.file)}?v=${frame.id}`;
  }
  private async selectSession(sessionId: string) {
    this.activeTab = 'frames';
    this.frameMode = 'original';
    this.sessionId = sessionId;
    const count = this.sessions.find((session) => session.id === sessionId)?.frame_count || 0;
    this.frameIndex = Math.max(0, count - 1);
    await Promise.all([this.loadFramePage(Math.floor(this.frameIndex / 100)), this.loadTimeline()]);
    await this.loadGrowth();
    if (count) await this.selectFrame(this.frameIndex);
    else this.image = '';
  }
  private async selectNearestFrame(value: string) {
    const target = new Date(value).getTime();
    if (!Number.isFinite(target) || !this.timeline.length) return;
    const nearest = this.timeline.reduce((best, point) => Math.abs(new Date(point.time).getTime() - target) < Math.abs(new Date(best.time).getTime() - target) ? point : best);
    await this.selectFrame(nearest.index);
  }
  private async copyText(value: string) { try { await navigator.clipboard.writeText(value); } catch (err) { this.error = `Clipboard unavailable: ${String(err)}`; } }
  private sensorKeys() {
    return [...new Set([
      'temperature', 'humidity', 'battery', 'wifi',
      ...this.timeline.flatMap((point) => Object.keys(point.sensors || {})),
      ...this.comparisonTimeline.flatMap((point) => Object.keys(point.sensors || {})),
    ])];
  }
  private sensorChart(key: string) {
    const points = this.timeline.map((point) => ({index:point.index, value:Number(point.sensors?.[key]?.value), time:point.time})).filter((point) => Number.isFinite(point.value));
    if (points.length < 2) return html`<p>${this.t('noReadings')} ${key}.</p>`;
    const values = points.map((point) => point.value), low = Math.min(...values), high = Math.max(...values), spread = high - low || 1;
    const x = (index:number) => 20 + index * 760 / Math.max(1, this.frameCount - 1);
    const y = (value:number) => 180 - ((value - low) / spread) * 150;
    const coords = points.map((point) => `${x(point.index)},${y(point.value)}`).join(' ');
    return html`<svg viewBox="0 0 800 200" role="img" aria-label="${key} over time" style="width:100%;height:auto"><polyline points=${coords} fill="none" stroke="var(--primary-color)" stroke-width="3"></polyline>${points.map((point) => html`<circle cx=${x(point.index)} cy=${y(point.value)} r="4" fill="var(--primary-color)" role="button" tabindex="0" aria-label="${key}: ${this.formatSensorValue(key, point.value)}" @click=${() => this.selectFrame(point.index)} @keydown=${(e: KeyboardEvent) => { if (e.key === 'Enter') void this.selectFrame(point.index); }}><title>${point.time}: ${this.formatSensorValue(key, point.value)}</title></circle>`)}</svg><small>${this.formatSensorValue(key, low)} — ${this.formatSensorValue(key, high)}</small>`;
  }
  private compareSensorChart(key: string) {
    const session = this.sessions.find((item) => item.id === this.compareSessionId);
    const first = this.timeline.map((point) => ({...point, value:Number(point.sensors?.[key]?.value)})).filter((point) => Number.isFinite(point.value));
    const second = this.comparisonTimeline.map((point) => ({...point, value:Number(point.sensors?.[key]?.value)})).filter((point) => Number.isFinite(point.value));
    const values = [...first, ...second].map((point) => point.value);
    if (first.length < 2 || second.length < 2) return html`<p>${this.t('bothReadings')} ${key}.</p>`;
    const low = Math.min(...values), high = Math.max(...values), spread = high - low || 1;
    const coords = (points:typeof first, count:number) => points.map((point) => `${20 + (point.index / Math.max(1, count - 1)) * 760},${180 - ((point.value - low) / spread) * 150}`).join(' ');
    return html`<p>${this.chosen?.name || this.chosen?.started} (blue) · ${session?.name || session?.started} (orange)</p><svg viewBox="0 0 800 200" role="img" aria-label="Compare ${key}" style="width:100%;height:auto"><polyline points=${coords(first, this.frameCount)} fill="none" stroke="var(--primary-color)" stroke-width="3"></polyline><polyline points=${coords(second, session?.frame_count || 0)} fill="none" stroke="var(--warning-color)" stroke-width="3"></polyline></svg><small>${this.formatSensorValue(key, low)} — ${this.formatSensorValue(key, high)}</small>`;
  }
  private setComparisonFrame(slot:'A'|'B') {
    const frame = this.selectedFrame;
    if (!frame) return;
    const value = {sessionId:this.sessionId, frame};
    if (slot === 'A') this.compareFrameA = value; else this.compareFrameB = value;
  }
  private sessionStats(session: Session) {
    const stats = session.temperature_statistics;
    if (!stats) return this.t('temperatureStatsUnavailable');
    return `${this.t('temperatureAverage')} ${stats.average.toFixed(1)}° · ${this.t('temperatureMinimum')} ${stats.minimum.toFixed(1)}° · ${this.t('temperatureMaximum')} ${stats.maximum.toFixed(1)}°`;
  }
  private formatSensorValue(key: string, value: unknown) {
    if (key !== 'temperature' || value == null || value === '') return String(value ?? '—');
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(1) : String(value);
  }
  private formatFrameSensors(sensors: Record<string, Sensor> | undefined) {
    if (!sensors) return '';
    return JSON.stringify(Object.fromEntries(Object.entries(sensors).map(([key, sensor]) => [
      key,
      key === 'temperature' ? {...sensor, value: this.formatSensorValue(key, sensor.value)} : sensor,
    ])));
  }
  private formatBytes(value?: number) { return value == null ? '—' : new Intl.NumberFormat(undefined, {style:'unit', unit:'byte', unitDisplay:'narrow', notation:'compact'}).format(value); }
  private countdown(value?: string) {
    if (!value) return '—';
    const seconds = Math.max(0, Math.ceil((new Date(value).getTime() - this.now) / 1000));
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  }
  private startPlayback() {
    this.stopPlayback(); this.playing = true;
    this.player = window.setInterval(() => { if (this.frameIndex + 1 >= this.frameCount) { void this.selectFrame(0); } else { void this.selectFrame(this.frameIndex + 1); } }, 1000 / this.speed);
  }
  private stopPlayback() { this.playing = false; if (this.player) window.clearInterval(this.player); this.player = undefined; }
  private togglePlayback() { this.playing ? this.stopPlayback() : this.startPlayback(); }
  private async editSession(session: Session) {
    const name = window.prompt(this.t('editNamePrompt'), session.name || ''); if (name === null) return;
    const notes = window.prompt(this.t('editNotesPrompt'), session.notes || ''); if (notes === null) return;
    await this.ws('update_session', {session_id: session.id, name, notes});
  }
  private async startSession() {
    await this.act('start', {name: this.newSessionName.trim(), measure_growth: this.growthEnabled});
    if (!this.error) this.newSessionName = '';
  }
  private async deleteSession(session: Session) {
    if (!window.confirm(`${this.t('confirmDelete')} «${session.name || session.started}»?`)) return;
    await this.ws('delete_session', {session_id: session.id});
    if (this.sessionId === session.id) { this.sessionId = ''; this.image = ''; }
  }
  private t(key: string): string {
    const lang = (this.hass?.locale?.language || 'en').split('-')[0];
    const words: Record<string, Record<string, string>> = {
      ca: {title:'Fermentació',tabSession:'Sessió',tabFrames:'Fotogrames',tabHistory:'Històric',tabDiagnostics:'Diagnòstic',tabLogs:'Logs',modeOriginal:'Original',modeVision:'Visió artificial',growthMeasure:'Mesurar creixement de la massa en aquesta sessió',growthMethod:'Mètode de detecció',growthCompare:'Comparar mètodes',growthThreshold:'Llindar de brillantor',growthEdge:'Vora de brillantor',growthBrightPixels:'Píxels clars',growthVersion:'Versió de l’anàlisi',growthProcessing:'Processant sessió…',growthReprocess:'Processa / reprocessa sessió',growthNotRun:'Aquesta sessió encara no s’ha analitzat',growthNoFrames:'Encara no hi ha fotogrames processats.',growthNoReliable:'Encara no hi ha mesures fiables per mostrar.',growthUnreliable:'No fiable',growthConfidence:'Confiança',growthReference:'Referència',growthChart:'Factor d’altura visible al llarg del temps',growthPixelsHelp:'Píxels clars: compta grisos >=155 i detecta la superfície quan almenys el 55% de la fila supera aquest llindar.',fermenter:'Fermentadora',current:'Sessió actual',status:'Estat',idle:'Aturada',lastCapture:'Última captura',nextCapture:'Pròxima captura',temperature:'Temperatura',humidity:'Humitat',session:'sessió',start:'Inicia',finish:'Finalitza',pause:'Pausa',resume:'Reprèn',capture:'Captura ara',explorer:'Explorador de fotogrames',history:'Històric de sessions',logs:'Logs i diagnòstic',refresh:'Actualitza',frames:'fotogrames',video:'Vídeo',regenerate:'Regenera MP4',previewVideo:'Genera previsualització',download:'Descarrega',first:'Primera',previous:'Anterior',next:'Següent',last:'Última',selectFrame:'Selecciona un fotograma',play:'Reprodueix',stop:'Atura',compare:'Compara primera/última',filter:'Filtra per nom',delete:'Elimina',edit:'Edita nom i notes',live:'Vídeo en directe',stopLive:'Atura vídeo en directe',clearLogs:'Esborra logs',elapsed:'Temps transcorregut',freeStorage:'Espai lliure',battery:'Bateria',wifi:'Wi-Fi',minutesBetween:'Minuts entre captures',fps:'FPS',dateTime:'Data i hora',captureLogs:'Mostra els logs de captura',timeline:'Gràfica completa de temperatura i humitat',compareSessions:'Compara dues fermentacions',selectAnother:'Selecciona una altra sessió',setA:'Desa la comparació A',setB:'Desa la comparació B',zoom:'Zoom',sessionDiagnostic:'Resum de diagnòstic de la sessió',duration:'Durada',failedCaptures:'Captures fallides',successRate:'Percentatge correcte',captureTime:'Temps mitjà/màxim de captura',photos:'Fotografies',folder:'Carpeta',videoValidation:'Validació del vídeo',viewVideoLogs:'Mostra logs de generació',viewSessionLogs:'Mostra logs de sessió',videoOptions:'Opcions de MP4',resolution:'Resolució',quality:'Qualitat CRF',textPosition:'Posició del text',textSize:'Mida del text',textColor:'Color del text',showDate:'Mostra hora (HH:MM)',showElapsed:'Mostra temps transcorregut',showTemperature:'Mostra temperatura',showHumidity:'Mostra humitat',manualDiagnostics:'Diagnòstic manual',test:'Prova',includeMedia:'Inclou fotos i vídeos (ZIP gran)',exportLogs:'Exporta els logs filtrats',matchingRecords:'registres coincidents',older:'Més antics',newer:'Més recents',allLevels:'Tots els nivells',searchLogs:'Cerca als logs',sessionId:'ID de sessió',operationId:'ID d’operació',component:'Component',from:'Des de',to:'Fins a',pauseUpdates:'Pausa les actualitzacions',resumeUpdates:'Reprèn les actualitzacions',autoscroll:'Desplaçament automàtic',copy:'Copia',logLevel:'Nivell del log',result:'Resultat',allResults:'Tots els resultats',success:'Correcte',failure:'Fallit',diagnostics:'diagnòstic',export:'exportació',on:'activat',off:'desactivat',errors:'errors',warnings:'avisos',noReadings:'No hi ha lectures de',bothReadings:'Calen com a mínim dues lectures per a',temperatureStatsUnavailable:'Estadístiques de temperatura no disponibles',temperatureAverage:'Temperatura mitjana',temperatureMinimum:'mínima',temperatureMaximum:'màxima',elapsedTime:'Temps transcorregut',latestPhoto:'Última fotografia',sessionDescription:'Nom o descripció de la sessió',sessionThumbnail:'Miniatura de la sessió',inProgress:'en curs',editNamePrompt:'Nom de la sessió',editNotesPrompt:'Notes de la sessió',confirmDelete:'Vols eliminar definitivament aquesta sessió i tots els fitxers?',lastCaptureError:'Error a l’última captura',unchangedCapture:'La imatge és idèntica a l’anterior; no es pot confirmar que sigui una captura nova. Comprova la vista actual a la integració o a l’app de la càmera.',liveError:'Vídeo en directe no disponible',copyPath:'Copia la ruta absoluta',startDate:'Inici',endDate:'Finalització',selectedImage:'Fotografia seleccionada',firstFrame:'Primer fotograma',lastFrame:'Últim fotograma',selectedFrameComparison:'Comparació de fotogrames',passed:'correcte',notGenerated:'no generat',frameCount:'Fotogrames',sensorsCsv:'CSV de sensors',minutes:'minuts',seconds:'s',previewCapture:'Fes una captura de previsualització (no es desa)',previewNotSaved:'La imatge només es conserva temporalment fins que HA es reinicia o fas una altra captura',rotation:'Gira la imatge (graus)',working:'Processant…',captureWorking:'Capturant imatge…',previewReady:'Previsualització actualitzada',showLatestPreview:'Mostra l’última previsualització',closePreview:'Tanca previsualització',recoverSession:'Recupera sessió'},
      es: {title:'Fermentación',tabSession:'Sesión',tabFrames:'Fotogramas',tabHistory:'Historial',tabDiagnostics:'Diagnóstico',tabLogs:'Registros',modeOriginal:'Original',modeVision:'Visión artificial',growthMeasure:'Medir el crecimiento de la masa en esta sesión',growthMethod:'Método de detección',growthCompare:'Comparar métodos',growthThreshold:'Umbral de brillo',growthEdge:'Borde de brillo',growthBrightPixels:'Píxeles claros',growthVersion:'Versión del análisis',growthProcessing:'Procesando sesión…',growthReprocess:'Procesar / reprocesar sesión',growthNotRun:'Esta sesión todavía no se ha analizado',growthNoFrames:'Todavía no hay fotogramas procesados.',growthNoReliable:'Todavía no hay mediciones fiables.',growthUnreliable:'No fiable',growthConfidence:'Confianza',growthReference:'Referencia',growthChart:'Factor de altura visible a lo largo del tiempo',growthPixelsHelp:'Píxeles claros: cuenta grises >=155 y detecta la superficie cuando al menos el 55% de la fila supera este umbral.',fermenter:'Fermentadora',current:'Sesión actual',status:'Estado',idle:'Detenida',lastCapture:'Última captura',nextCapture:'Próxima captura',temperature:'Temperatura',humidity:'Humedad',session:'sesión',start:'Iniciar',finish:'Finalizar',pause:'Pausar',resume:'Reanudar',capture:'Capturar ahora',explorer:'Explorador de fotogramas',history:'Historial de sesiones',logs:'Registros y diagnóstico',refresh:'Actualizar',frames:'fotogramas',video:'Vídeo',regenerate:'Regenerar MP4',previewVideo:'Generar previsualización',download:'Descargar',first:'Primera',previous:'Anterior',next:'Siguiente',last:'Última',selectFrame:'Seleccionar fotograma',play:'Reproducir',stop:'Detener',compare:'Comparar primera/última',filter:'Filtrar por nombre',delete:'Eliminar',edit:'Editar nombre y notas',live:'Vídeo en directo',stopLive:'Detener vídeo en directo',clearLogs:'Borrar registros',elapsed:'Tiempo transcurrido',freeStorage:'Espacio libre',battery:'Batería',wifi:'Wi-Fi',minutesBetween:'Minutos entre capturas',fps:'FPS',dateTime:'Fecha y hora',captureLogs:'Ver registros de captura',timeline:'Gráfica completa de temperatura y humedad',compareSessions:'Comparar dos fermentaciones',selectAnother:'Seleccionar otra sesión',setA:'Guardar comparación A',setB:'Guardar comparación B',zoom:'Zoom',sessionDiagnostic:'Resumen de diagnóstico de la sesión',duration:'Duración',failedCaptures:'Capturas fallidas',successRate:'Porcentaje correcto',captureTime:'Tiempo medio/máximo de captura',photos:'Fotografías',folder:'Carpeta',videoValidation:'Validación del vídeo',viewVideoLogs:'Ver registros de generación',viewSessionLogs:'Ver registros de sesión',videoOptions:'Opciones de MP4',resolution:'Resolución',quality:'Calidad CRF',textPosition:'Posición del texto',textSize:'Tamaño del texto',textColor:'Color del texto',showDate:'Mostrar hora (HH:MM)',showElapsed:'Mostrar tiempo transcurrido',showTemperature:'Mostrar temperatura',showHumidity:'Mostrar humedad',manualDiagnostics:'Diagnóstico manual',test:'Prueba',includeMedia:'Incluir fotos y vídeos (ZIP grande)',exportLogs:'Exportar registros filtrados',matchingRecords:'registros coincidentes',older:'Más antiguos',newer:'Más recientes',allLevels:'Todos los niveles',searchLogs:'Buscar registros',sessionId:'ID de sesión',operationId:'ID de operación',component:'Componente',from:'Desde',to:'Hasta',pauseUpdates:'Pausar actualizaciones',resumeUpdates:'Reanudar actualizaciones',autoscroll:'Desplazamiento automático',copy:'Copiar',logLevel:'Nivel del registro',result:'Resultado',allResults:'Todos los resultados',success:'Correcto',failure:'Fallido',diagnostics:'diagnóstico',export:'exportación',on:'activado',off:'desactivado',errors:'errores',warnings:'avisos',noReadings:'No hay lecturas de',temperatureStatsUnavailable:'Estadísticas de temperatura no disponibles',temperatureAverage:'Temperatura media',temperatureMinimum:'mínima',temperatureMaximum:'máxima',bothReadings:'Ambas sesiones necesitan al menos dos lecturas de',latestPhoto:'Última fotografía',sessionDescription:'Nombre o descripción de la sesión',sessionThumbnail:'Miniatura de la sesión',inProgress:'en curso',editNamePrompt:'Nombre de la sesión',editNotesPrompt:'Notas de la sesión',confirmDelete:'¿Eliminar definitivamente esta sesión y todos sus archivos?',lastCaptureError:'Error en la última captura',unchangedCapture:'La imagen es idéntica a la anterior; no se puede confirmar que sea una captura nueva. Comprueba la vista actual en la integración o en la app de la cámara.',liveError:'Vídeo en directo no disponible',copyPath:'Copiar ruta absoluta',startDate:'Inicio',endDate:'Finalización',selectedImage:'Fotografía seleccionada',firstFrame:'Primer fotograma',lastFrame:'Último fotograma',selectedFrameComparison:'Comparación de fotogramas',passed:'correcto',notGenerated:'no generado',frameCount:'Fotogramas',sensorsCsv:'CSV de sensores',minutes:'minutos',seconds:'s',previewCapture:'Hacer una captura de vista previa (no se guarda)',previewNotSaved:'Se conserva temporalmente hasta reiniciar HA o hacer otra vista previa',rotation:'Girar imagen (grados)',working:'Procesando…',captureWorking:'Capturando imagen…',previewReady:'Vista previa actualizada',showLatestPreview:'Mostrar última vista previa',closePreview:'Cerrar vista previa',recoverSession:'Recuperar sesión'},
      en: {title:'Fermentation',tabSession:'Session',tabFrames:'Frames',tabHistory:'History',tabDiagnostics:'Diagnostics',tabLogs:'Logs',modeOriginal:'Original',modeVision:'Computer vision',growthMeasure:'Measure dough growth in this session',growthMethod:'Detection method',growthCompare:'Compare methods',growthThreshold:'Brightness threshold',growthEdge:'Brightness edge',growthBrightPixels:'Bright pixels',growthVersion:'Analysis version',growthProcessing:'Processing session…',growthReprocess:'Process / reprocess session',growthNotRun:'This session has not been analyzed yet',growthNoFrames:'No frames have been processed yet.',growthNoReliable:'No reliable measurements are available yet.',growthUnreliable:'Unreliable',growthConfidence:'Confidence',growthReference:'Reference',growthChart:'Visible height factor over time',growthPixelsHelp:'Bright pixels: counts gray values >=155 and detects the surface when at least 55% of the row exceeds this threshold.',fermenter:'Fermenter',current:'Current session',status:'Status',idle:'Stopped',lastCapture:'Last capture',nextCapture:'Next capture',temperature:'Temperature',humidity:'Humidity',session:'session',start:'Start',finish:'Finish',pause:'Pause',resume:'Resume',capture:'Capture now',explorer:'Frame explorer',history:'Session history',logs:'Logs and diagnostics',refresh:'Refresh',frames:'frames',video:'Video',regenerate:'Regenerate MP4',previewVideo:'Generate preview',download:'Download',first:'First',previous:'Previous',next:'Next',last:'Last',selectFrame:'Select a frame',play:'Play',stop:'Stop',compare:'Compare first/last',filter:'Filter by name',delete:'Delete',edit:'Edit name and notes',live:'Live video',stopLive:'Stop live video',clearLogs:'Clear logs',elapsed:'Elapsed',freeStorage:'Free storage',battery:'Battery',wifi:'Wi-Fi',minutesBetween:'Minutes between captures',fps:'FPS',dateTime:'Date and time',captureLogs:'View capture logs',timeline:'Full-session temperature and humidity timeline',compareSessions:'Compare two fermentations',selectAnother:'Select another fermentation',setA:'Set comparison A',setB:'Set comparison B',zoom:'Zoom',sessionDiagnostic:'Session diagnostic summary',duration:'Duration',failedCaptures:'Failed captures',successRate:'Success rate',captureTime:'Average/max capture time',photos:'Photos',folder:'Folder',videoValidation:'Video validation',viewVideoLogs:'View video generation logs',viewSessionLogs:'View session logs',videoOptions:'MP4 options',resolution:'Resolution',quality:'CRF quality',textPosition:'Text position',textSize:'Text size',textColor:'Text color',showDate:'Show time (HH:MM)',showElapsed:'Show elapsed time',showTemperature:'Show temperature',showHumidity:'Show humidity',manualDiagnostics:'Manual diagnostics',test:'Test',includeMedia:'Include photos and videos (large ZIP)',exportLogs:'Export filtered logs',matchingRecords:'matching records',older:'Older',newer:'Newer',allLevels:'All levels',searchLogs:'Search logs',sessionId:'Session ID',operationId:'Operation ID',component:'Component',from:'From',to:'To',pauseUpdates:'Pause updates',resumeUpdates:'Resume updates',autoscroll:'Autoscroll',copy:'Copy',logLevel:'Log level',result:'Result',allResults:'All results',success:'Success',failure:'Failure',diagnostics:'diagnostics',export:'export',on:'on',off:'off',errors:'errors',warnings:'warnings',noReadings:'No readings recorded for',temperatureStatsUnavailable:'Temperature statistics unavailable',temperatureAverage:'Temperature average',temperatureMinimum:'minimum',temperatureMaximum:'maximum',bothReadings:'Both sessions need at least two',latestPhoto:'Latest photo',sessionDescription:'Session name or description',sessionThumbnail:'Session thumbnail',inProgress:'in progress',editNamePrompt:'Session name',editNotesPrompt:'Session notes',confirmDelete:'Permanently delete this session and all its files?',lastCaptureError:'Last capture error',unchangedCapture:'The image is identical to the previous one, so a new capture cannot be confirmed. Check the current view in the camera integration or app.',liveError:'Live video unavailable',copyPath:'Copy absolute path',startDate:'Start',endDate:'End',selectedImage:'Selected frame',firstFrame:'First frame',lastFrame:'Last frame',selectedFrameComparison:'Frame comparison',passed:'passed',notGenerated:'not generated',frameCount:'Frames',sensorsCsv:'Sensors CSV',minutes:'minutes',seconds:'s',previewCapture:'Take a preview still (not saved)',previewNotSaved:'Kept temporarily until HA restarts or you take another preview',rotation:'Rotate image (degrees)',working:'Working…',captureWorking:'Capturing image…',previewReady:'Preview updated',showLatestPreview:'Show latest preview',closePreview:'Close preview',recoverSession:'Recover session'},
    };
    return words[lang]?.[key] || words.en[key] || key;
  }
  render() {
    const item = this.current, session = this.chosen, frame = this.selectedFrame, last = item?.session?.last_frame;
    const media = `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.sessionId)}/`;
    const tab = (key: string, label: string) => html`<button role="tab" aria-selected=${this.activeTab === key ? 'true' : 'false'} @click=${() => this.activeTab = key}>${this.t(label)}</button>`;
    return html`<main><h1>${this.t('title')}</h1>${this.error ? html`<section class="ERROR" role="alert">${this.error}</section>` : ''}
      <section class="toolbar"><label>${this.t('fermenter')} </label><select .value=${this.selected} @change=${async (e: Event) => { this.selected = (e.target as HTMLSelectElement).value; this.sessionId = ''; this.frameIndex = 0; this.image = ''; await this.load(); }}>${this.entries.map((entry) => html`<option value=${entry.id}>${entry.name}</option>`)}</select><button @click=${() => this.load()}>${this.t('refresh')}</button></section>
      <nav class="tabs" role="tablist" aria-label=${this.t('title')}>${tab('session','tabSession')}${tab('frames','tabFrames')}${tab('history','tabHistory')}${tab('diagnostics','tabDiagnostics')}${tab('logs','tabLogs')}</nav>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== 'session'}><h2>${this.t('current')}</h2>
        <p>${this.t('status')}: <b>${item?.session?.status || this.t('idle')}</b> · ${item?.session?.frame_count || 0} ${this.t('frames')}</p>
        <p>${this.t('lastCapture')}: ${last?.time || '—'}</p><p>${this.t('nextCapture')}: ${this.countdown(item?.session?.status === 'running' ? item.session.next_capture_at : undefined)} · ${item?.session?.next_capture_at ? new Date(item.session.next_capture_at).toLocaleTimeString() : '—'}</p>
        <p>${this.t('elapsed')}: ${item?.session?.started ? Math.max(0, Math.floor(((item.session.ended ? new Date(item.session.ended).getTime() : this.now) - new Date(item.session.started).getTime()) / 60000)) + ` ${this.t('minutes')}` : '—'} · ${this.t('freeStorage')}: ${this.formatBytes(item?.free_space_bytes)}</p>
        <div class="toolbar"><button ?disabled=${this.previewBusy || !item} @click=${() => this.takePreview()}>${this.previewBusy ? this.t('captureWorking') : this.t('previewCapture')}</button><small role="status">${this.previewMessage}</small></div>
        ${item?.latest_preview_capture ? html`<div class="toolbar"><button @click=${() => this.previewVisible = !this.previewVisible}>${this.t(this.previewVisible ? 'closePreview' : 'showLatestPreview')}</button></div>${this.previewVisible ? html`<p>${item.latest_preview_capture.time} · ${item.latest_preview_capture.freshness}</p>${item.latest_preview_capture.changed_since_previous === false ? html`<p class="WARNING">${this.t('unchangedCapture')}</p>` : ''}<div class="preview-view"><button class="preview-close" aria-label=${this.t('closePreview')} @click=${() => this.previewVisible = false}>× ${this.t('closePreview')}</button><img ${authenticatedMedia(this.hass, `/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/preview.jpg?v=${encodeURIComponent(item.latest_preview_capture.id)}`, this.rotationDegrees)} alt=${this.t('previewCapture')}></div><small>${this.t('previewNotSaved')}</small>` : ''}` : ''}
        <p><label>${this.t('sessionDescription')} <input maxlength="120" .value=${this.newSessionName} @input=${(e: Event) => this.newSessionName = (e.target as HTMLInputElement).value}></label></p>
        <p><label><input type="checkbox" .checked=${item?.active ? item.session?.measure_growth !== false : this.growthEnabled} @change=${(e:Event)=>this.setGrowthEnabled((e.target as HTMLInputElement).checked)}> ${this.t('growthMeasure')}</label></p>
        <div class="toolbar"><button ?disabled=${this.busy || !item} @click=${() => item?.active ? this.act('finish') : this.startSession()}>${this.busy ? this.t('working') : item?.active ? this.t('finish') : this.t('start')}</button><button ?disabled=${this.busy || item?.session?.status !== 'running'} @click=${() => this.act('pause')}>${this.t('pause')}</button><button ?disabled=${this.busy || item?.session?.status !== 'paused'} @click=${() => this.act('resume')}>${this.t('resume')}</button><button ?disabled=${this.busy || !item?.active} @click=${() => this.act('capture')}>${this.t('capture')}</button></div>
        <p><label>${this.t('minutesBetween')} <input type="number" min="1" max="1440" .value=${String(Math.max(1, Math.round((item?.interval || 300) / 60)))} @change=${(e: Event) => this.ws('set_setting', {key:'interval', value:Number((e.target as HTMLInputElement).value) * 60})}></label> <label>${this.t('fps')} <input type="number" min="1" max="60" .value=${String(item?.fps || 10)} @change=${(e: Event) => this.ws('set_setting', {key:'fps', value:Number((e.target as HTMLInputElement).value)})}></label></p>
        <label>${this.t('rotation')} <input type="number" min="0" max="359" .value=${String(this.rotationDegrees)} @change=${(e: Event) => { this.rotationDegrees = Number((e.target as HTMLInputElement).value); void this.setVideoPreference('rotation_degrees', this.rotationDegrees); }}></label>
        <p>${this.t('temperature')}: ${last?.sensors?.temperature ? `${this.formatSensorValue('temperature', last.sensors.temperature.value)} ${last.sensors.temperature.unit || ''}` : '—'} · ${this.t('humidity')}: ${last?.sensors?.humidity ? `${last.sensors.humidity.value} ${last.sensors.humidity.unit || ''}` : '—'}</p><p>${this.t('battery')}: ${last?.sensors?.battery ? `${last.sensors.battery.value} ${last.sensors.battery.unit || ''}` : '—'} · ${this.t('wifi')}: ${last?.sensors?.wifi ? `${last.sensors.wifi.value} ${last.sensors.wifi.unit || ''}` : '—'}</p>
        ${item?.session?.last_capture_error ? html`<p class="WARNING">${this.t('lastCaptureError')}: ${item.session.last_capture_error}</p>` : ''}${last?.changed_since_previous === false ? html`<p class="WARNING">${this.t('unchangedCapture')}</p>` : ''}<small>${item?.camera || ''}</small>${item?.live_supported ? html`<p><button @click=${() => this.toggleLive()}>${this.liveUrl ? this.t('stopLive') : this.t('live')}</button></p>${this.liveUrl ? html`<video controls autoplay muted playsinline src=${this.liveUrl}></video>` : ''}` : ''}
      </section>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== 'frames'}><h2>${this.t('explorer')}</h2><div class="mode-tabs" role="tablist" aria-label=${this.t('explorer')}><button role="tab" aria-selected=${this.frameMode === 'original' ? 'true' : 'false'} @click=${() => this.frameMode = 'original'}>${this.t('modeOriginal')}</button><button role="tab" aria-selected=${this.frameMode === 'vision' ? 'true' : 'false'} @click=${() => this.frameMode = 'vision'}>${this.t('modeVision')}</button></div>
        <div class="mode-panel" ?hidden=${this.frameMode !== 'original'}><select .value=${this.sessionId} @change=${(e: Event) => this.selectSession((e.target as HTMLSelectElement).value)}>${this.sessions.map((s) => html`<option value=${s.id}>${s.name || s.started} · ${s.frame_count}</option>`)}</select>
          <div class="toolbar"><button @click=${() => this.selectFrame(0)}>${this.t('first')}</button><button @click=${() => this.selectFrame(this.frameIndex - 1)}>${this.t('previous')}</button><button @click=${() => this.selectFrame(this.frameIndex + 1)}>${this.t('next')}</button><button @click=${() => this.selectFrame(this.frameCount - 1)}>${this.t('last')}</button><button @click=${() => this.togglePlayback()}>${this.playing ? this.t('stop') : this.t('play')}</button><select .value=${String(this.speed)} @change=${(e: Event) => { this.speed = Number((e.target as HTMLSelectElement).value); if (this.playing) this.startPlayback(); }}>${[0.25,0.5,1,2,4].map((speed) => html`<option value=${speed}>${speed}×</option>`)}</select><button @click=${async () => { this.compareIndex = this.compareIndex < 0 ? 1 : -1; if (this.compareIndex > 0) await this.loadComparisonFrames(); }}>${this.t('compare')}</button><button @click=${() => this.setComparisonFrame('A')}>${this.t('setA')}</button><button @click=${() => this.setComparisonFrame('B')}>${this.t('setB')}</button><button @click=${() => this.zoom = this.zoom >= 2 ? 1 : this.zoom + .25}>${this.t('zoom')} ${this.zoom}×</button><button @click=${() => this.shadowRoot?.querySelector('.frame-image')?.requestFullscreen()}>⛶</button></div>
          <input type="range" min="0" max=${Math.max(0,this.frameCount - 1)} .value=${String(this.frameIndex)} aria-label=${this.t('selectFrame')} @input=${(e: Event) => this.selectFrame(Number((e.target as HTMLInputElement).value))} @change=${(e: Event) => this.selectFrame(Number((e.target as HTMLInputElement).value))}>
          <div class="frame-image">${this.image ? keyed(this.image, html`<img ${authenticatedMedia(this.hass,this.image,this.rotationDegrees)} alt=${this.t('selectedImage')}>`) : html`<p>${frame?.file || this.t('selectFrame')}</p>`}</div>
          ${frame ? html`<label>${this.t('dateTime')} <input type="datetime-local" .value=${new Date(new Date(frame.time).getTime() - new Date().getTimezoneOffset()*60000).toISOString().slice(0,16)} @change=${(e: Event) => this.selectNearestFrame((e.target as HTMLInputElement).value)}></label><p>${frame.time} · ${frame.elapsed_seconds != null ? `${Math.round(frame.elapsed_seconds/60)} min` : ''} · ${this.formatFrameSensors(frame.sensors)}</p><a href="#" @click=${(e:Event) => { e.preventDefault(); void this.downloadMedia(this.image,frame.file); }}>${this.t('download')} JPG</a> <button @click=${() => this.openSessionLogs(this.sessionId,'capture',frame.operation_id)}>${this.t('captureLogs')}</button>` : ''}
          <details><summary>${this.t('timeline')}</summary>${this.sensorKeys().map((sensor) => this.sensorChart(sensor))}</details><details><summary>${this.t('compareSessions')}</summary><select .value=${this.compareSessionId} @change=${async (e:Event) => { this.compareSessionId=(e.target as HTMLSelectElement).value; await this.loadComparisonTimeline(); }}><option value="">${this.t('selectAnother')}</option>${this.sessions.filter((candidate)=>candidate.id!==this.sessionId).map((candidate)=>html`<option value=${candidate.id}>${candidate.name||candidate.started}</option>`)}</select>${this.compareSessionId ? this.sensorKeys().map((sensor)=>this.compareSensorChart(sensor)) : ''}</details>
          ${this.compareIndex > 0 && this.firstFrame && this.lastFrame ? html`<p>${this.firstFrame.time} ↔ ${this.lastFrame.time}</p><div class="grid"><img ${authenticatedMedia(this.hass,media+this.firstFrame.file,this.rotationDegrees)} alt=${this.t('firstFrame')}><img ${authenticatedMedia(this.hass,media+this.lastFrame.file,this.rotationDegrees)} alt=${this.t('lastFrame')}></div>` : ''}${this.compareFrameA&&this.compareFrameB ? html`<h3>${this.t('selectedFrameComparison')}</h3><div class="grid"><img ${authenticatedMedia(this.hass,`/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.compareFrameA.sessionId)}/${encodeURIComponent(this.compareFrameA.frame.file)}`,this.rotationDegrees)}><img ${authenticatedMedia(this.hass,`/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(this.compareFrameB.sessionId)}/${encodeURIComponent(this.compareFrameB.frame.file)}`,this.rotationDegrees)}></div>` : ''}
        </div><div class="mode-panel" ?hidden=${this.frameMode !== 'vision'}>${this.growthView()}</div>
      </section>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== 'history'}><h2>${this.t('history')}</h2><div class="toolbar"><input placeholder=${this.t('filter')} .value=${this.filter} @input=${(e:Event)=>this.filter=(e.target as HTMLInputElement).value}><label>${this.t('from')} <input type="date" .value=${this.fromDate} @change=${(e:Event)=>this.fromDate=(e.target as HTMLInputElement).value}></label><label>${this.t('to')} <input type="date" .value=${this.toDate} @change=${(e:Event)=>this.toDate=(e.target as HTMLInputElement).value}></label></div>
        ${this.visibleSessions.map((s)=>html`<article class="toolbar"><img ${authenticatedMedia(this.hass,`/api/fermentation_timelapse/${encodeURIComponent(this.selected)}/${encodeURIComponent(s.id)}/thumbnail.jpg`,this.rotationDegrees)} class="session-thumb" loading="lazy" alt=${this.t('sessionThumbnail')}><div><p><button @click=${()=>this.selectSession(s.id)}>${s.name||s.started} · ${s.status} · ${s.frame_count} ${this.t('frames')}</button><button @click=${()=>this.editSession(s)}>${this.t('edit')}</button><button @click=${()=>this.deleteSession(s)}>${this.t('delete')}</button>${!item?.active&&['running','paused'].includes(s.status)?html`<button ?disabled=${this.busy} @click=${()=>this.act('recover_session',{session_id:s.id})}>${this.t('recoverSession')}</button>`:''}</p><small>${s.started} – ${s.ended||this.t('inProgress')} · ${this.sessionStats(s)}</small>${s.notes?html`<p class="notes">${s.notes}</p>`:''}</div></article>`)}
        ${session ? html`<details><summary>${this.t('sessionDiagnostic')}</summary><p>${this.t('status')}: ${session.status}; ${this.t('startDate')} ${session.started}; ${this.t('endDate')} ${session.ended||this.t('inProgress')}</p><p>${this.t('duration')}: ${Math.max(0,Math.floor(((session.ended?new Date(session.ended).getTime():Date.now())-new Date(session.started).getTime())/1000))} s · ${this.t('frameCount')}: ${session.frame_count} · ${this.t('failedCaptures')}: ${session.capture_error_count||0} · ${this.t('successRate')}: ${Math.round(100*session.frame_count/Math.max(1,session.frame_count+(session.capture_error_count||0)))}%</p><p>${this.t('photos')}: ${this.formatBytes(session.capture_bytes_total)} · Video: ${this.formatBytes(session.video?.bytes)} · Logs: ${this.formatBytes(session.logs_bytes)}</p><p>${this.t('folder')}: ${session.path||'—'}</p><p>${this.t('videoValidation')}: ${session.video?.validated?this.t('passed'):session.video?.status||this.t('notGenerated')} · ${session.video?.duration_seconds||'—'} ${this.t('seconds')} · ${session.video?.fps||'—'} FPS · ${session.video?.resolution||'—'} · ${session.video?.codec||'—'} · ${session.video?.bitrate||'—'}</p><button @click=${()=>this.openSessionLogs(session.id)}>${this.t('viewSessionLogs')}</button></details>
          <a href="#" @click=${(e:Event)=>{e.preventDefault();void this.downloadMedia(media+'sensors.csv','sensors.csv')}}>${this.t('sensorsCsv')}</a> · <a href="#" @click=${(e:Event)=>{e.preventDefault();void this.downloadMedia(media+'session.zip','session.zip')}}>ZIP ${this.t('session')}</a><p>${this.t('video')}: ${session.video?.status||'—'} · ${session.video?.progress??0}%</p>
          ${session.video?.status==='generated'?html`<video ${authenticatedMedia(this.hass,media+'timelapse.mp4')} controls playsinline></video><a href="#" @click=${(e:Event)=>{e.preventDefault();void this.downloadMedia(media+'timelapse.mp4','timelapse.mp4')}}>${this.t('download')} MP4</a>`:''}
          ${['running','paused'].includes(session.status)?html`<button ?disabled=${this.busy||session.preview_video?.status==='generating'} @click=${()=>this.act('generate_video',{session_id:session.id,preview:true,fps:item?.fps||10,resolution:this.videoResolution,quality:this.videoQuality,overlay_date:this.videoOverlayDate,overlay_elapsed:this.videoOverlayElapsed,overlay_temperature:this.videoOverlayTemperature,overlay_humidity:this.videoOverlayHumidity,overlay_position:this.videoOverlayPosition,overlay_size:this.videoOverlaySize,overlay_color:this.videoOverlayColor,rotation_degrees:this.rotationDegrees})}>${this.t('previewVideo')}</button> ${session.preview_video?.status||''} ${session.preview_video?.progress??0}%`:''}${session.preview_video?.status==='generated'?html`<video ${authenticatedMedia(this.hass,media+'preview.mp4')} controls playsinline></video>`:''}
          <fieldset><legend>${this.t('videoOptions')}</legend><label>${this.t('resolution')} <select .value=${this.videoResolution} @change=${(e:Event)=>{this.videoResolution=(e.target as HTMLSelectElement).value;void this.setVideoPreference('video_resolution',this.videoResolution)}}><option value="original">Original</option><option>640x480</option><option>1280x720</option><option>1920x1080</option></select></label><label>${this.t('quality')} <input type="number" min="0" max="51" .value=${String(this.videoQuality)} @change=${(e:Event)=>{this.videoQuality=Number((e.target as HTMLInputElement).value);void this.setVideoPreference('video_quality',this.videoQuality)}}></label><label>${this.t('textPosition')} <select .value=${this.videoOverlayPosition} @change=${(e:Event)=>{this.videoOverlayPosition=(e.target as HTMLSelectElement).value;void this.setVideoPreference('overlay_position',this.videoOverlayPosition)}}>${['top_left','top_right','bottom_left','bottom_right'].map((position)=>html`<option value=${position}>${position.replace('_',' ')}</option>`)}</select></label><label>${this.t('textSize')} <input type="number" min="12" max="72" .value=${String(this.videoOverlaySize)} @change=${(e:Event)=>{this.videoOverlaySize=Number((e.target as HTMLInputElement).value);void this.setVideoPreference('overlay_size',this.videoOverlaySize)}}></label><label>${this.t('textColor')} <input type="color" .value=${this.videoOverlayColor} @change=${(e:Event)=>{this.videoOverlayColor=(e.target as HTMLInputElement).value;void this.setVideoPreference('overlay_color',this.videoOverlayColor)}}></label>${[['dateTime','videoOverlayDate','overlay_date'],['elapsed','videoOverlayElapsed','overlay_elapsed'],['showTemperature','videoOverlayTemperature','overlay_temperature'],['showHumidity','videoOverlayHumidity','overlay_humidity']].map(([label,key,setting])=>html`<label><input type="checkbox" .checked=${Boolean((this as any)[key])} @change=${(e:Event)=>{(this as any)[key]=(e.target as HTMLInputElement).checked;void this.setVideoPreference(setting,(e.target as HTMLInputElement).checked)}}> ${this.t(label)}</label>`)}</fieldset><button ?disabled=${this.busy||!session} @click=${()=>this.act('generate_video',{session_id:session.id,fps:item?.fps||10,resolution:this.videoResolution,quality:this.videoQuality,overlay_date:this.videoOverlayDate,overlay_elapsed:this.videoOverlayElapsed,overlay_temperature:this.videoOverlayTemperature,overlay_humidity:this.videoOverlayHumidity,overlay_position:this.videoOverlayPosition,overlay_size:this.videoOverlaySize,overlay_color:this.videoOverlayColor,rotation_degrees:this.rotationDegrees})}>${this.t('regenerate')}</button>`:''}
      </section>

      <section class="tab-panel" role="tabpanel" ?hidden=${this.activeTab !== 'diagnostics'}><h2>${this.t('manualDiagnostics')}</h2>${['camera','capture','image_update','sensors','storage','permissions','space','ffmpeg','generate_video','validate_session','validate_photos','validate_mp4'].map((probe)=>html`<button ?disabled=${(['validate_session','validate_photos','validate_mp4'].includes(probe)&&!session)||(probe==='validate_mp4'&&!session?.video)} @click=${()=>this.runProbe(probe)}>${this.t('test')} ${probe}</button>`)}${this.probeResult?html`<pre class=${this.probeResult.ok?'':'ERROR'}>${JSON.stringify(this.probeResult,null,2)}</pre>`:''}</section>
      <section class="tab-panel" id="log-section" role="tabpanel" ?hidden=${this.activeTab !== 'logs'}><h2>${this.t('logs')}</h2><p>${this.logErrors} ${this.t('errors')} · ${this.logWarnings} ${this.t('warnings')} · ${this.logTotal} ${this.t('matchingRecords')}</p><div class="toolbar"><label>${this.t('logLevel')} <select .value=${item?.log_level||'INFO'} @change=${(e:Event)=>this.ws('set_log_level',{level:(e.target as HTMLSelectElement).value})}>${['DEBUG','INFO','WARNING','ERROR','CRITICAL'].map((level)=>html`<option value=${level}>${level}</option>`)}</select></label><select .value=${this.logLevel} @change=${(e:Event)=>{this.logLevel=(e.target as HTMLSelectElement).value;this.logPage=0;void this.load()}}><option value="">${this.t('allLevels')}</option>${['DEBUG','INFO','WARNING','ERROR','CRITICAL'].map((level)=>html`<option value=${level}>${level}</option>`)}</select><select .value=${this.logResult} @change=${(e:Event)=>{this.logResult=(e.target as HTMLSelectElement).value;this.logPage=0;void this.load()}}><option value="">${this.t('allResults')}</option><option value="success">${this.t('success')}</option><option value="error">${this.t('failure')}</option></select><input placeholder=${this.t('searchLogs')} .value=${this.logQuery} @change=${()=>{this.logPage=0;void this.load()}}><input placeholder=${this.t('sessionId')} .value=${this.logSessionId} @change=${(e:Event)=>{this.logSessionId=(e.target as HTMLInputElement).value;this.logPage=0;void this.load()}}><input placeholder=${this.t('operationId')} .value=${this.logOperationId} @change=${(e:Event)=>{this.logOperationId=(e.target as HTMLInputElement).value;this.logPage=0;void this.load()}}><input placeholder=${this.t('component')} .value=${this.logComponent} @change=${(e:Event)=>{this.logComponent=(e.target as HTMLInputElement).value;this.logPage=0;void this.load()}}></div><button @click=${()=>this.logsPaused=!this.logsPaused}>${this.logsPaused?this.t('resumeUpdates'):this.t('pauseUpdates')}</button><button @click=${()=>this.autoScroll=!this.autoScroll}>${this.t('autoscroll')}: ${this.t(this.autoScroll?'on':'off')}</button><button @click=${()=>{this.logPage=Math.max(0,this.logPage-1);void this.load()}} ?disabled=${this.logPage===0}>${this.t('newer')}</button><button @click=${()=>{this.logPage++;void this.load()}} ?disabled=${(this.logPage+1)*100>=this.logTotal}>${this.t('older')}</button><button @click=${()=>this.load()}>${this.t('refresh')}</button><button @click=${()=>this.exportLogs()}>${this.t('exportLogs')}</button><label><input type="checkbox" .checked=${this.diagnosticIncludeMedia} @change=${(e:Event)=>this.diagnosticIncludeMedia=(e.target as HTMLInputElement).checked}> ${this.t('includeMedia')}</label><button @click=${()=>this.exportDiagnostics()}>${this.t('download')} ${this.t('diagnostics')}</button><button @click=${()=>window.confirm(`${this.t('clearLogs')}?`)&&this.ws('clear_logs')}>${this.t('clearLogs')}</button>${this.diagnosticUrl?html`<a href="#" @click=${(e:Event)=>{e.preventDefault();void this.downloadMedia(this.diagnosticUrl,this.diagnosticUrl.split('/').at(-1)||'diagnostics.zip')}}>${this.t('download')} ${this.t('export')}</a>`:''}<div class="log-list">${this.logs.map((row)=>html`<div class="log ${row.level}"><button @click=${()=>this.copyText(JSON.stringify(row,null,2))}>${this.t('copy')}</button>${(row.details?.path||row.details?.file)?html`<button @click=${()=>this.copyText(row.details.path||row.details.file)}>${this.t('copyPath')}</button>`:''}<details><summary>${row.timestamp} ${row.level} [${row.operation_id}] ${row.message}</summary><pre>${JSON.stringify(row.details||{},null,2)}</pre></details></div>`)}</div></section>
    </main>`;
  }
}
