import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Activity, ArrowDownToLine, ArrowLeft, ArrowRight, Bell, BookOpen, BriefcaseBusiness,
  CalendarClock, CheckCircle2, ChevronRight, CircleAlert, Clock3, Database, ExternalLink,
  FileCheck2, FileText, Filter, Globe2, HardDriveDownload, History, LayoutDashboard,
  ListChecks, Loader2, Play, Radar, RefreshCw, Settings2, ShieldCheck, Sparkles,
  X
} from 'lucide-react'
import {
  api, COUNTRIES, date, query, STATUS,
  type DocumentText, type Documents, type Job, type Page, type RecordDetail,
  type RecordRow, type Run, type Source, type Summary
} from './api'

type View = 'dashboard' | 'tenders' | 'plans' | 'documents' | 'shortlist' | 'sources' | 'agent' | 'runs' | 'export'
type Detail = { result: RecordDetail; docs?: Documents;
  history?: {observations: Array<{revision:string;observed_at:string;error?:string}>;
    deadline_reviews: Array<{reviewed_at:string;outcome:Record<string,unknown>}>} }
type Filters = { search:string; country:string; status:string; voltage:string; work:string;
  date_from:string; date_to:string }
const initialFilters: Filters = { search:'', country:'', status:'', voltage:'', work:'', date_from:'', date_to:'' }
const NAV: Array<{id:View; label:string; icon:typeof LayoutDashboard}> = [
  {id:'dashboard',label:'Обзор',icon:LayoutDashboard},
  {id:'tenders',label:'Тендеры',icon:ListChecks},
  {id:'plans',label:'Будущие проекты',icon:BriefcaseBusiness},
  {id:'shortlist',label:'Отобранные',icon:CheckCircle2},
  {id:'documents',label:'Документы',icon:FileText},
  {id:'sources',label:'Источники',icon:Globe2},
  {id:'agent',label:'AI-агент',icon:Sparkles},
  {id:'runs',label:'История запусков',icon:History},
  {id:'export',label:'Экспорт данных',icon:ArrowDownToLine},
]
const LABELS: Record<View,{title:string;desc:string}> = {
  dashboard: {title:'Панель управления',desc:'Актуальная картина поиска тендеров и энергетических проектов'},
  tenders: {title:'Реестр тендеров',desc:'Все сохранённые закупки, включая Pending, History и необработанные записи'},
  plans: {title:'Будущие проекты',desc:'Планирование и финансирование — отдельно от опубликованных закупок'},
  shortlist: {title:'Отобранные закупки и проекты',desc:'Карточки, выбранные сотрудником для дальнейшей работы; официальный статус не меняется'},
  documents: {title:'Документы',desc:'Оригиналы, OCR и машинные переводы из локального хранилища'},
  sources: {title:'Источники и страны',desc:'Подключённые сборщики, источники и сведения о покрытии'},
  agent: {title:'Управление агентом',desc:'Автоматическая проверка при открытии карточки'},
  runs: {title:'История запусков',desc:'Результаты CollectorRun, ошибки и выполнение задач оператора'},
  export: {title:'Экспорт результатов',desc:'Выгрузки из существующей SQLite без изменения исходных записей'},
}

function tag(status?:string, decision?:string) {
  const name = status || decision || 'unknown'
  const tone = name === 'active' || name === 'future_bid_evidenced' || name === 'future_bid_source_verified' || name === 'planned_project' || name === 'planned_relevant' ? 'green'
    : name === 'history' || name === 'past_deadline_review' || name === 'excluded' ? 'red'
    : name === 'deadline_unknown' || name === 'pending_verification' || name === 'future_bid_unverified' || name === 'published_opportunity' || name === 'deadline_review' || name === 'scope_review' || name === 'planned_review' ? 'amber' : 'blue'
  return <span className={'pill ' + tone}>{STATUS[name] || name.replaceAll('_', ' ')}</span>
}
function Stat({label,value,note,tone,icon:Icon}:{label:string;value:number|string;note:string;
  tone?:string;icon:typeof Activity}) {
  return <div className="stat"><div className={'s-icon ' + (tone || '')}><Icon size={19}/></div>
    <p className="stat-label">{label}</p><div className="stat-number numeric">{value}</div>
    <div className="stat-bottom">{note}</div></div>
}
function Placeholder({heading,description}:{heading:string;description:string}) {
  return <div className="empty"><Database size={27}/><strong>{heading}</strong><p>{description}</p></div>
}
function Title({name,description,children}:{name:string;description:string;children?:ReactNode}) {
  return <div className="heading"><div><p className="eyebrow">TENDERSCOUT INTELLIGENCE</p>
    <h1>{name}</h1><p>{description}</p></div><div className="button-row">{children}</div></div>
}

export default function App() {
  const [view,setView] = useState<View>('dashboard')
  const [summary,setSummary] = useState<Summary | null>(null)
  const [page,setPage] = useState<Page | null>(null)
  const [sources,setSources] = useState<Source[]>([])
  const [runs,setRuns] = useState<Run[]>([])
  const [jobs,setJobs] = useState<Job[]>([])
  const [ready,setReady] = useState(false)
  const [filters,setFilters] = useState<Filters>(initialFilters)
  const [pageNumber,setPageNumber] = useState(1)
  const [pageLoading,setPageLoading] = useState(false)
  const [detailWarning,setDetailWarning] = useState('')
  const detailRequest=useRef(0)
  const closeDetail=()=>{detailRequest.current++;setSelected(null);setDetailLoading(false);setDetailWarning('')}
  const [selected,setSelected] = useState<Detail | null>(null)
  const [detailLoading,setDetailLoading] = useState(false)
  const [chosenDoc,setChosenDoc] = useState('')
  const [documentLanguage,setDocumentLanguage] = useState<'original'|'ru'|'en'>('ru')
  const [documentText,setDocumentText] = useState<DocumentText | null>(null)
  const [error,setError] = useState('')
  const [refresh,setRefresh] = useState(0)
  const [selectedCountries,setSelectedCountries] = useState<string[]>(Object.keys(COUNTRIES))
  const [maxPages,setMaxPages] = useState(2)
  const [withPlans,setWithPlans] = useState(true)
  const [samScopeStart,setSamScopeStart] = useState(0)
  const [samScopeCount,setSamScopeCount] = useState(3)
  const [submitting,setSubmitting] = useState(false)
  const [budget,setBudget] = useState<{reserved_usd:number;estimated_standard_usd:number;remaining_reserved_budget_usd:number;stop_reason?:string}|null>(null)
  const [keys,setKeys] = useState<Record<string,boolean>>({})
  const [showOriginal,setShowOriginal]=useState(false)
  // Consent is deliberately session-only: a new browser session starts unpaid.
  const [autoPaid,setAutoPaid]=useState(false)
  const attemptedCards=useRef(new Set<string>())
  const [cardNotice,setCardNotice]=useState("")

  const reload = useCallback(() => setRefresh(n=>n+1),[])
  useEffect(() => {
    let active=true
    Promise.all([
      api<Summary>('/dashboard/summary'), api<{countries:Source[]}>('/sources'),
      api<Run[]>('/runs?limit=100'), api<Job[]>('/jobs'), api<{database_exists:boolean;keys_configured?:Record<string,boolean>}>('/health'),
      api<{reserved_usd:number;estimated_standard_usd:number;remaining_reserved_budget_usd:number;stop_reason?:string}>('/budget').catch(()=>null)
    ]).then(([s,src,ru,jo,health,bu])=>{
      if (!active) return
      setSummary(s);setSources(src.countries);setRuns(ru);setJobs(jo);setReady(health.database_exists);setBudget(bu);setKeys(health.keys_configured||{});setError('')
    }).catch(e=>{if(active)setError(e instanceof Error?e.message:'Ошибка загрузки')})
    return ()=>{active=false}
  },[refresh])

  useEffect(() => {
    if (!['tenders','plans','documents','shortlist'].includes(view)) return
    let active=true
    const kind = view === 'plans' ? '/planned-projects' : view==='shortlist'?'/shortlist':view==='documents'?'/documents':'/tenders'
    setPageLoading(true)
    api<Page>(kind + query({...filters,voltage:filters.voltage||undefined,page:pageNumber,page_size:25}))
      .then(result=>{if(active){setPage(result);setError('');const last=Math.max(1,Math.ceil(result.total/result.page_size));if(pageNumber>last)setPageNumber(last)}})
      .catch(e=>{if(active){setError(e instanceof Error?e.message:'Ошибка реестра');setPageNumber(page?.page||1)}})
      .finally(()=>{if(active)setPageLoading(false)})
    return ()=>{active=false}
  },[view,filters,pageNumber,refresh])

  const updateFilter = (name:keyof Filters,value:string) => {
    setFilters(old=>({...old,[name]:value}));setPageNumber(1)
  }
  const navigate = (next:View) => {
    setView(next);setPage(null);setPageNumber(1);setFilters(initialFilters);closeDetail()
  }
  const [savingSelection,setSavingSelection]=useState(false)
  const updateOperator=async(row:RecordRow,shortlisted?:boolean)=>{
    const project=row.record_type==="planned_project"
    if(!["tender","planned_project"].includes(row.record_type))return
    const token=detailRequest.current
    try{
      const state=await api<Pick<RecordRow,"viewed_at"|"shortlisted"|"card_attempted">>('/records/'+encodeURIComponent(row.record_id)+'/operator-state',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({is_project:project,viewed:true,shortlisted})})
      if(!state)return
      setPage(old=>old?{...old,items:old.items.filter(x=>!(view==="shortlist"&&x.record_id===row.record_id&&shortlisted===false)).map(x=>x.record_id===row.record_id?{...x,...state}:x)}:old)
      if(token===detailRequest.current)setSelected(old=>old&&old.result.row.record_id===row.record_id?{...old,result:{...old.result,row:{...old.result.row,...state}}}:old)
      if(shortlisted!==undefined)reload()
    }catch{if(token===detailRequest.current)setDetailWarning("Не удалось сохранить отметку карточки.")}
  }
  const openDetail = async (row:RecordRow) => {
    const token=++detailRequest.current
    setSelected({result:{row,canonical:null,evidence:[],research:[]}})
    setShowOriginal(false);setCardNotice('')
    setDetailLoading(true);setDetailWarning('');setDocumentText(null);setChosenDoc('')
    const project=['planned_project','reported_plan','quarantine_plan'].includes(row.record_type)
    const base=(project?'/planned-projects/':'/tenders/')+encodeURIComponent(row.record_id)
    try {
      const result=await api<RecordDetail>(base)
      if(token!==detailRequest.current)return
      setSelected({result});setError('');void updateOperator(result.row)
      if(!project){
        void api<Documents>(base+'/documents').then(docs=>{
          if(token===detailRequest.current)setSelected(old=>old?{...old,docs}:old)
        }).catch(()=>{if(token===detailRequest.current)setDetailWarning('Документы пока недоступны; основные сведения сохранены.')})
        void api<Detail['history']>(base+'/history').then(history=>{
          if(token===detailRequest.current)setSelected(old=>old?{...old,history}:old)
        }).catch(()=>{if(token===detailRequest.current)setDetailWarning('История пока недоступна; основные сведения сохранены.')})
      }
    }catch(e){if(token===detailRequest.current)setDetailWarning('Не удалось загрузить дополнительные сведения.')}
    finally{if(token===detailRequest.current)setDetailLoading(false)}
  }
  const selectDocument = async (recordId:string,digest:string,lang:'original'|'ru'|'en') => {
    setChosenDoc(digest);setDocumentLanguage(lang);setDocumentText(null)
    try {
      const text = await api<DocumentText>(
        '/tenders/'+encodeURIComponent(recordId)+'/documents/'+encodeURIComponent(digest)+'/text?target='+lang)
      setDocumentText(text)
    }catch(e){setError(e instanceof Error?e.message:'Текст пока не готов')}
  }
  const startJob = async (action:Job['action'],recordId?:string,digest?:string,isProject=false,automatic=false,refreshCard=false) => {
    const paid=action==='research_paid'||action==='translate_document_paid'||action==='card_paid'
    if(paid&&automatic&&!autoPaid)return
    if(paid&&!automatic&&!window.confirm('Разрешить платный OpenAI для этой операции? Общий отдельный локальный лимит — $1 на анализ и перевод, без сброса.'))return
    setSubmitting(true)
    try {
      const job=await api<Job>('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({action,countries:selectedCountries,max_pages:maxPages,lookback_days:30,
                             include_plans:withPlans,enrich_limit:2,
                             sam_scope_start:samScopeStart,sam_scope_count:samScopeCount,
                             record_id:recordId,document_digest:digest,authorize_paid:paid,is_project:isProject,refresh_card:refreshCard})})
      setJobs(old=>[job,...old]);setError('');reload()
    }catch(e){const msg=e instanceof Error?e.message:'Не удалось запустить задачу';if(automatic)setCardNotice("Не удалось начать обработку. Исходные сведения доступны.");else setError(msg)}
    finally{setSubmitting(false)}
  }
  const jobActive=jobs.some(j=>j.status==='queued'||j.status==='running')
  useEffect(()=>{if(!jobActive)return;const timer=window.setInterval(reload,5000);return ()=>window.clearInterval(timer)},[jobActive,reload])
  const selectedId=selected?.result.row.record_id
  const selectedRevision=selected?.result.revision_hash
  useEffect(()=>{
    if(!selected||detailLoading||submitting||!selectedRevision)return
    if(!autoPaid){setCardNotice('Автоматический платный анализ отключён. Разрешите его в AI-агенте или обновите карточку вручную.');return}
    const r=selected.result.row
    if(!["tender","planned_project"].includes(r.record_type))return
    if(r.card_attempted||r.presentation_ru)return
    if(jobs.some(j=>j.record_id===r.record_id&&(j.action==='card_paid'||j.action==='card_free')&&j.revision_hash===selectedRevision))return
    if(jobActive){setCardNotice("Ожидание завершения текущей задачи…");return}
    if(!keys.OPENAI_API_KEY){setCardNotice("OpenAI: проверьте локальный API-ключ.");return}
    if(!budget)return
    if(budget.stop_reason||budget.remaining_reserved_budget_usd<=0){setCardNotice("Лимит AI исчерпан или сработала защита бюджета. Сохранённые данные доступны.");return}
    const key=r.record_id+":"+selectedRevision
    if(attemptedCards.current.has(key))return
    attemptedCards.current.add(key)
    setCardNotice("AI автоматически готовит русский перевод, проверку и документы.")
    void startJob("card_paid",r.record_id,undefined,r.record_type==="planned_project",true)
  },[autoPaid,selectedId,selectedRevision,detailLoading,jobActive,submitting,keys,budget,selected?.result.row.card_attempted,selected?.result.row.presentation_ru])
  const lastCardJob=jobs.find(j=>j.record_id===selectedId&&(!j.revision_hash||j.revision_hash===selectedRevision)&&(j.action==="card_free"||j.action==="card_paid"))
  const cardRunning=!!lastCardJob&&['queued','running'].includes(lastCardJob.status)
  const progress=lastCardJob?.document_progress
  const ocrLabel=progress?.state==='ocr'?`OCR: распознавание страницы ${progress.page||1} из ${progress.pages_total||'?'}`:progress?.state==='extracting'?`Извлечение текста PDF${progress.page?' · страница '+progress.page:''}`:progress?.state==='cached'?'Текст PDF уже сохранён':progress?.state==='translating'?'Перевод документа на русский'+(progress.ocr_pages?' · OCR обработал '+progress.ocr_pages+' стр.':' · OCR не потребовался'):progress?.state==='complete'?'Документы обработаны':progress?.state==='partial'?'Документы обработаны частично':progress?.state==='unavailable'?'Документ недоступен для обработки':progress?.state==='none'?'Документы не найдены':cardRunning?'Документы ожидают обработки':''
  // Refresh the stored card during processing, not only at the final job state.
  useEffect(()=>{
    if(!selectedId||!cardRunning)return
    const token=detailRequest.current
    const project=selected?.result.row.record_type==="planned_project"
    const base=(project?"/planned-projects/":"/tenders/")+encodeURIComponent(selectedId)
    let stopped=false
    let busy=false
    const refreshCard=async()=>{
      if(busy)return
      busy=true
      try{
        const result=await api<RecordDetail>(base)
        if(!stopped&&token===detailRequest.current)setSelected(old=>old?{...old,result}:old)
        if(!project){
          const docs=await api<Documents>(base+"/documents")
          if(!stopped&&token===detailRequest.current)setSelected(old=>old?{...old,docs}:old)
        }
      }catch{/* Existing visible data remain usable. */}
      finally{busy=false}
    }
    void refreshCard()
    const timer=window.setInterval(refreshCard,5000)
    return()=>{stopped=true;window.clearInterval(timer)}
  },[selectedId,cardRunning])
  const loadedJob=useRef("")
  useEffect(()=>{
    if(!selected||!lastCardJob||["queued","running"].includes(lastCardJob.status)||loadedJob.current===lastCardJob.id)return
    loadedJob.current=lastCardJob.id
    setCardNotice(lastCardJob.status==="success"?"Обработка завершена.":lastCardJob.status==="partial"?"Часть сведений не удалось подтвердить. Доступные результаты сохранены.":"Обработка не завершена. Исходные сведения сохранены.")
    const r=selected.result.row
    const project=r.record_type==="planned_project"
    const base=(project?"/planned-projects/":"/tenders/")+encodeURIComponent(r.record_id)
    const token=detailRequest.current
    void api<RecordDetail>(base).then(result=>{if(token===detailRequest.current)setSelected(old=>old?{...old,result}:old)}).catch(()=>{})
    if(!project){void api<Documents>(base+"/documents").then(docs=>{if(token===detailRequest.current)setSelected(old=>old?{...old,docs}:old)}).catch(()=>{});void api<Detail["history"]>(base+"/history").then(history=>{if(token===detailRequest.current)setSelected(old=>old?{...old,history}:old)}).catch(()=>{});if(chosenDoc&&documentLanguage==="ru")void selectDocument(r.record_id,chosenDoc,"ru")}
  },[lastCardJob?.id,lastCardJob?.status,selectedId])
  const pageTitle=LABELS[view]
  const missingDb=!ready

  const dataTable = (rows:RecordRow[], _isPlan:boolean) =>
    rows.length===0
      ? <Placeholder heading="По выбранным условиям записей нет"
          description="Проверьте фильтры или запустите сбор. Демо-записи автоматически не создаются." />
      : <div className="table-wrap"><table className="table"><thead><tr>
          <th>Проект / предмет закупки</th><th>Страна</th><th>Источник</th>
          <th>{_isPlan?'Этап':'Срок подачи / этап'}</th><th>Статус</th><th>Контакты</th><th></th>
        </tr></thead><tbody>{rows.map(row=><tr key={row.record_id} style={row.viewed_at?{backgroundColor:'#edf3f3'}:undefined}>
          <td className="title-cell"><button className="link-title" onClick={()=>openDetail(row)}>
            {row.presentation_ru?.title_ru||row.title_original||'Без названия'}</button><div className="tiny">{row.presentation_ru?.summary_ru?.slice(0,110)|| (row.commercial_subject&&row.commercial_subject!==row.title_original?row.commercial_subject:row.buyer||row.description?.slice(0,75)||'Заказчик не указан')}</div></td>
          <td>{COUNTRIES[row.country||'']||row.country||'—'}</td>
          <td><span className="pill">{row.source_id||'—'}</span></td>
          <td className="numeric">{['planned_project','reported_plan','quarantine_plan'].includes(row.record_type) ? (row.planned_completion_text||'Закупка не объявлена') : date(row.bid_deadline||row.deadline_display_date)}{row.record_type==='tender'&&row.deadline_display_time&&<div className="tiny">{row.deadline_display_time} {row.deadline_display_timezone||'зона не указана'}</div>}</td>
          <td>{tag(row.sales_status||row.pipeline_bucket,row.central_decision)}{row.shortlisted&&<div className="tiny">Отобрана</div>}{row.viewed_at&&<div className="tiny">Просмотрена</div>}</td>
          <td>{row.contact_verified?<span className="pill green"><CheckCircle2 size={12}/> Проверен</span>
            :<span className="quiet">Не подтверждён</span>}</td>
          <td><button className="btn small" title="Открыть карточку" onClick={()=>openDetail(row)}><ChevronRight size={14}/></button></td>
        </tr>)}</tbody></table></div>

  const listFilters = <div className="filterbar">
    <label className="field search"><span>ПОИСК</span><input aria-label="Поиск по тендерам" value={filters.search}
      onChange={e=>updateFilter('search',e.target.value)} placeholder="Название, заказчик, источник..."/></label>
    <label className="field"><span>СТРАНА</span><select aria-label="Страна" value={filters.country}
      onChange={e=>updateFilter('country',e.target.value)}><option value="">Все страны</option>
      {Object.entries(COUNTRIES).map(([code,name])=><option key={code} value={code}>{name}</option>)}</select></label>
    <label className="field"><span>СТАТУС</span><select aria-label="Статус" value={filters.status}
      onChange={e=>updateFilter('status',e.target.value)}><option value="">Все статусы</option>
      {Object.entries(STATUS).map(([code,label])=><option key={code} value={code}>{label}</option>)}</select></label>
    <label className="field"><span>НАПРЯЖЕНИЕ, кВ</span><input type="number" min={1} max={1000} placeholder="Напр. 220"
      value={filters.voltage} onChange={e=>updateFilter('voltage',e.target.value)}/></label>
    <label className="field"><span>ТИП РАБОТ</span><select value={filters.work} onChange={e=>updateFilter('work',e.target.value)}>
      <option value="">Любой</option><option value="construction">Строительство</option>
      <option value="reconstruction">Реконструкция</option><option value="modernization">Модернизация</option>
      <option value="expansion">Расширение</option></select></label>
    <label className="field"><span>ДЕДЛАЙН ОТ</span><input type="date" value={filters.date_from}
      onChange={e=>updateFilter('date_from',e.target.value)}/></label>
    <label className="field"><span>ДЕДЛАЙН ДО</span><input type="date" value={filters.date_to}
      onChange={e=>updateFilter('date_to',e.target.value)}/></label>
    <button className="btn" onClick={()=>{setFilters(initialFilters);setPageNumber(1)}}><Filter size={15}/> Сброс</button>
  </div>

  const listPagination = page && page.total>0 && <div className="pagination">
    <span>{pageLoading?"Загрузка страницы… ":""}Показано {Math.min((page.page-1)*page.page_size+1,page.total)}–{Math.min(page.page*page.page_size,page.total)}
      {' '}из {page.total.toLocaleString('ru-RU')}</span>
    <div className="button-row"><button className="btn small" disabled={pageLoading||page.page<=1}
      onClick={()=>setPageNumber(page.page-1)}><ArrowLeft size={15}/> Назад</button>
    <button className="btn small" disabled={pageLoading||page.page*page.page_size>=page.total}
      onClick={()=>setPageNumber(page.page+1)}>Вперёд <ArrowRight size={15}/></button></div></div>

  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Radar size={22}/></div><div>
        <div className="brand-title">TenderScout <span style={{color:'#0ed0b4'}}>AI</span></div>
        <div className="brand-sub">Procurement Intelligence</div></div></div>
      <div className="nav-label">РАБОЧЕЕ ПРОСТРАНСТВО</div>
      <nav className="nav" aria-label="Главное меню">
        {NAV.map(({id,label,icon:Icon})=><button key={id} className={'nav-item '+(view===id?'active':'')}
          aria-current={view===id?'page':undefined} onClick={()=>navigate(id)}><Icon size={17}/>{label}</button>)}
      </nav>
      <div className="sidebar-foot"><div className="side-status"><span className={'dot '+(ready?'':'off')}></span>
        {ready?'SQLite подключена':'Нет локальной базы'}</div>
        <small>Локальная панель · 127.0.0.1<br/>Восемь стран · ручной запуск</small></div>
    </aside>
    <div className="content">
      <header className="topbar"><div className="crumbs">Рабочее пространство <ChevronRight size={12} style={{verticalAlign:'middle'}}/>
        <b> {NAV.find(x=>x.id===view)?.label}</b></div>
        <div className="top-actions"><span className="top-tag"><ShieldCheck size={14}/> Только localhost</span>
          <span className="top-tag"><Bell size={14}/> Данные: {date(summary?.last_observed)}</span>
          <button className="btn small" onClick={reload} title="Обновить"><RefreshCw size={16}/></button>
          <div className="avatar">KZ</div></div></header>
      <main className="main">
        <Title name={pageTitle.title} description={pageTitle.desc}>
          {view==='dashboard' && <button className="btn primary" onClick={()=>navigate('agent')}><Play size={15}/> Запустить сбор</button>}
          {(view==='tenders'||view==='plans') && <button className="btn" onClick={()=>window.open('/api/v1/exports/leads.csv?kind='+(view==='plans'?'plans':'tenders'),'_blank','noopener')}><ArrowDownToLine size={16}/> Скачать CSV</button>}
        </Title>
        {error && <div className="error" role="alert"><CircleAlert size={15} style={{verticalAlign:'middle'}}/> {error}</div>}
        {jobActive&&!selected&&<div className="note" role="status"><Loader2 size={15}/> Локальная задача выполняется. Результаты обновляются автоматически.</div>}
        {jobs[0]&&!jobActive&&!selected&&<div className="note">Последний запуск: {tag(jobs[0].status)} {jobs[0].message}</div>}
        {missingDb && <div className="note">SQLite ещё не создана в локальном каталоге. После запуска <code>scripts.tenderscout_sync</code> и обновления страницы появятся реальные сохранённые записи. Интерфейс не подставляет демонстрационные тендеры.</div>}

        {view==='dashboard' && <>
          <div className="stats">
            <Stat label="Найденные тендеры" value={summary?.tenders??'—'} note="Все статусы в SQLite" icon={ListChecks}/>
            <Stat label="Будущие проекты" value={summary?.planned_projects??'—'} note="Отдельная категория, не Active" icon={BriefcaseBusiness} tone="blue"/>
            <Stat label="Подтверждённые Active" value={summary?.active??'—'} note="Решение центрального валидатора" icon={CheckCircle2}/>
            <Stat label="Ожидают проверки" value={summary?.pending??'—'} note="Предмет закупки, сроки и источник; контакт необязателен" icon={Clock3} tone="amber"/>
          </div>
          <div className="dashboard-grid">
            <div className="panel"><div className="panel-title"><div><h2>География обнаружения</h2><p>Количество записей по странам, не охват рынка</p></div><Globe2 size={18} color="#83aaa9"/></div>
              {Object.entries(COUNTRIES).map(([code,name])=>{
                const stats=summary?.countries?.[code];const total=(stats?.tenders||0)+(stats?.projects||0)
                const max=Math.max(1,...Object.values(summary?.countries||{}).map(s=>s.tenders+s.projects))
                return <div className="country-row" key={code}><strong>{name}</strong><div className="bar-track">
                  <div className="bar-fill" style={{width:(total/max*100)+'%'}}/></div><span className="count numeric">{total}</span></div>
              })}
              <div className="quiet">Полоса показывает число сохранённых записей, а не полноту поиска.</div>
            </div>
            <div className="panel"><div className="panel-title"><div><h2>Приоритеты в реестре</h2><p>На основании текущих правил маршрутизации</p></div><Activity size={18} color="#83aaa9"/></div>
              <div className="split-list">
                {Object.entries(summary?.buckets||{}).sort((a,b)=>b[1]-a[1]).slice(0,9).map(([k,v])=>
                  <div className="split-item" key={k}><span className="title">{STATUS[k]||k}</span>
                    <span className="pill blue numeric">{v}</span></div>)}
                {!Object.keys(summary?.buckets||{}).length && <Placeholder heading="Пока нет записей" description="Сначала выполните загрузку или онлайн-сбор."/>}
              </div>
            </div>
          </div>
          <div className="panel"><div className="panel-title"><div><h2>Контроль качества данных</h2><p>Верификация важнее количества срабатываний</p></div><ShieldCheck size={18} color="#009b8a"/></div>
            <div className="stats" style={{marginBottom:0,gridTemplateColumns:'repeat(3,minmax(0,1fr))'}}>
              <Stat label="Опубликованные возможности" value={summary?.published_opportunities??'—'} note="Подходящие или смежные закупки с официальной будущей датой; поправки уточняются" icon={CalendarClock}/>
              <Stat label="Проверенные контакты" value={summary?.with_verified_contact??'—'} note="Только источники с evidence" icon={FileCheck2} tone="purple"/>
              <Stat label="История CollectorRun" value={summary?.source_runs??'—'} note="Записи наблюдений в SQLite" icon={History} tone="blue"/>
            </div><div className="note">{summary?.notice||'Неподтверждённые сроки и исторические записи не являются текущими закупками.'}</div>
          </div>
        </>}

        {(view==='tenders'||view==='plans'||view==='shortlist') && <>
          {listFilters}
          {page?dataTable(page.items,view==='plans'):<div className="loading"><Loader2 size={16}/> Загрузка реестра...</div>}
          {listPagination}
        </>}

        {view==='documents' && <>
          <div className="note">Оригиналы доступны только когда они ранее загружены и привязаны к конкретному тендеру с проверкой хэша. OCR и машинный перевод — материалы для чтения, а не официальное подтверждение дедлайна.</div>
          {page?dataTable(page.items,false):<div className="loading">Загрузка...</div>}
          {listPagination}
        </>}

        {view==='sources' && <>
          <div className="stats"><Stat label="Страны" value={8} note="Источники в действующем backend" icon={Globe2}/>
            <Stat label="Сохранённые запуски" value={summary?.source_runs??'—'} note="Из основной SQLite" icon={History} tone="blue"/>
            <Stat label="Выполненные задачи UI" value={jobs.length} note="Локальная история задач" icon={Play} tone="purple"/>
            <Stat label="Подтверждённые Active" value={summary?.active??'—'} note="Нельзя вывести из количества ответов API" icon={ShieldCheck}/></div>
          <div className="source-grid">{sources.map(s=><article className="source-card" key={s.code}>
            <div className="panel-title" style={{marginBottom:8}}><h3>{s.name}</h3><span className="pill">{s.code}</span></div>
            <p>Реализованные источники</p><div className="source-list">{s.sources.map(a=><span key={a}>{a}</span>)}
              {s.planning&&<span>{s.planning} · планирование</span>}
              {s.planning_extra&&<span>{s.planning_extra} · проекты WB</span>}</div>
            <div className="quiet">{s.latest.some(x=>x)?'Есть сохранённые наблюдения':'Ещё нет записанных запусков'}</div>
            {s.latest.filter(x=>x).map(x=><div className="split-item" key={x!.source_id}><span className="tiny">{x!.source_id} · {date(x!.checked_at)}</span>
              {tag(x!.run_status||x!.status)}</div>)}
          </article>)}</div>
        </>}

        {view==='agent' && <div className="job-panel">
          <div className="panel"><div className="panel-title"><div><h2>Ручной онлайн-сбор</h2><p>Только разрешённые существующие сборщики</p></div><Radar size={18} color="#009b8a"/></div>
            <div className="check-grid">{Object.entries(COUNTRIES).map(([code,name])=><label className="check" key={code}>
              <input type="checkbox" checked={selectedCountries.includes(code)} onChange={e=>
                setSelectedCountries(old=>e.target.checked?[...old,code]:old.filter(v=>v!==code))}/>{name}</label>)}</div>
            <div className="actions-settings"><label>Страниц на источник<input type="number" min="1" max="5" value={maxPages}
              onChange={e=>setMaxPages(Math.min(5,Math.max(1,Number(e.target.value)||1)))}/></label>
              <label>Первый SAM-запрос<input type="number" min="0" max="100" value={samScopeStart}
                onChange={e=>setSamScopeStart(Math.min(100,Math.max(0,Number(e.target.value)||0)))}/></label>
              <label>Число SAM-запросов<input type="number" min="1" max="5" value={samScopeCount}
                onChange={e=>setSamScopeCount(Math.min(5,Math.max(1,Number(e.target.value)||1)))}/></label>
              <label className="check" style={{marginTop:18}}><input type="checkbox" checked={withPlans}
                onChange={e=>setWithPlans(e.target.checked)}/> Включить проекты</label></div>
            <button className="btn primary" disabled={submitting||jobActive||selectedCountries.length===0}
              onClick={()=>startJob('collect')}><Play size={15}/> Запустить поиск</button>
            <div className="note">SAM.gov использует ключ только на backend и ограниченную квоту. Меняйте первый SAM-запрос (0, 3, 6 и т.д.) для постепенного покрытия всех тематических запросов. Каждый запуск не гарантирует национальное покрытие. Платные LLM-вызовы отключены.</div>
          </div>
          <div className="panel"><div className="panel-title"><div><h2>AI Tools и обработка</h2><p>Нативная оркестрация и независимая проверка</p></div><Sparkles size={19} color="#009b8a"/></div>
            <p className="quiet" style={{lineHeight:1.9}}>Существующий TenderTools исследует локально доступные данные, проверяет контакты, сроки и релевантность, сохраняя результаты как отдельные research-записи. Предложения AI не меняют Active автоматически.</p>
            <div className="split-list">{['inspect_tender','inspect_document','extract_image_text','translate_and_extract',
            'verify_status_and_deadline','search_official_contact','assess_commercial_relevance','browse_official_source'].map(name=>
              <div className="split-item" key={name}><span className="title">{name}</span><span className="pill green">Подключён в backend</span></div>)}</div>
            <label className="check"><input type="checkbox" checked={autoPaid} onChange={e=>{if(!e.target.checked){setAutoPaid(false);return}if(window.confirm('Разрешить автоматический платный анализ в этой сессии? Общий локальный лимит $1 не сбрасывается.'))setAutoPaid(true)}}/> Разрешить автоматический платный анализ</label>
            <div className="note">Автоматический анализ включается только с согласия пользователя. Повторный просмотр готовой карточки не запускает AI.</div>
<div className="note">Общий локальный резерв: {"$"+(budget?.reserved_usd||0).toFixed(4)} / $1.0000. Оценка токенов: {"$"+(budget?.estimated_standard_usd||0).toFixed(6)}. Новый запуск не сбрасывает лимит. {budget?.stop_reason&&"Платный режим остановлен защитой бюджета."}</div>
<div className="footer-note">Ключи только в локальном .env: SAM {keys.SAM_API_KEY?"✓":"—"}, OpenAI {keys.OPENAI_API_KEY?"✓":"—"}. Автоматический анализ ограничен общим резервом $1.</div>
          </div>
        </div>}

        {view==='runs' && <>
          <div className="panel" style={{marginBottom:20}}><div className="panel-title"><h2>Задачи интерфейса</h2>
            <button className="btn small" onClick={reload}><RefreshCw size={13}/> Обновить</button></div>
            <div className="run-list">{jobs.length?jobs.map(j=><div className="run-item" key={j.id}>
              <div><strong>{j.action==='collect'?'Сбор тендеров':j.action==='prepare_document'?'OCR документов':j.action==='translate_document_paid'?'Перевод PDF':j.action==='research_paid'?'OpenAI Orchestrator':j.action==='research_free'?'OpenRouter Orchestrator':'Локальные AI Tools'} · {(j.countries||[]).join(', ')||'исследование'}</strong>
                <p>{date(j.created_at)} · #{j.id.slice(0,9)} {j.message&&'· '+j.message}</p></div>
              {tag(j.status)}</div>):<Placeholder heading="Нет локальных задач" description="Запуски из интерфейса появятся здесь."/>}</div>
          </div>
          <div className="panel"><div className="panel-title"><h2>История CollectorRun</h2><span className="quiet">{runs.length} последних</span></div>
            <div className="run-list">{runs.length?runs.map(r=><div className="run-item" key={r.run_id}>
              <div><strong>{r.source_id}</strong><p>{date(r.seen_at)} · {(r.metrics?.records_emitted??0)} записей · {r.country||'—'}
                {' '} · {r.errors?.length||0} ошибок</p></div>{tag(r.status)}</div>):
              <Placeholder heading="В SQLite пока нет запусков" description="После контролируемого сбора история будет сохранена."/>}</div>
          </div>
        </>}

        {view==='export' && <div className="source-grid">
          {([{kind:'tenders',name:'Реестр тендеров',desc:'Сохраняет Pending, Active, History и другие категории.'},
             {kind:'plans',name:'Будущие проекты',desc:'Отдельная выборка предложений на стадии планирования.'}] as const).map(x=>
            <div className="panel" key={x.kind}><div className="panel-title"><h2>{x.name}</h2><HardDriveDownload size={18} color="#009b8a"/></div>
              <p className="quiet" style={{lineHeight:1.8}}>{x.desc} CSV в UTF-8 с безопасным экранированием формул таблиц.</p>
              <a className="btn primary" href={'/api/v1/exports/leads.csv?kind='+x.kind} download>
                <ArrowDownToLine size={16}/> Скачать CSV</a></div>)}
        </div>}
        <p className="footer-note"><Settings2 size={13} style={{verticalAlign:'middle'}}/> TenderScout AI — локальная операционная панель. Показаны реальные данные сохранённой SQLite; результаты внешних источников зависят от доступа, квот и даты проверки.</p>
      </main>
    </div>

    {selected&&<div className="detail-overlay" onMouseDown={e=>{if(e.target===e.currentTarget)closeDetail()}}>
      <section className="detail" role="dialog" aria-modal="true" aria-label="Карточка записи">
        <div className="detail-head"><div><span className="eyebrow">{selected.result.row.source_id||'TENDERSCOUT'} / РЕЕСТР</span>
          <h2 style={{fontSize:showOriginal?"1.05rem":undefined,overflowWrap:"anywhere"}}>{showOriginal?(selected.result.row.title_original||"Карточка"):(selected.result.row.presentation_ru?.title_ru||"Сведения о закупке")}</h2></div>
          <button className="btn small" style={{alignSelf:"flex-start",flexShrink:0}} aria-label="Закрыть карточку" onClick={closeDetail}><X size={17}/></button></div>
        <div className="detail-body">
          {detailWarning&&<div className="note" role="alert">{detailWarning}</div>}
          <div className="button-row">{tag(selected.result.row.sales_status||selected.result.row.pipeline_bucket,selected.result.row.central_decision)}
            <span className="pill">{COUNTRIES[selected.result.row.country||'']||selected.result.row.country}</span></div>
          <div className="detail-section"><h3>Основные сведения</h3>
            {(cardNotice||detailLoading)&&<div className="note" role="status">{lastCardJob&&["queued","running"].includes(lastCardJob.status)?<Loader2 size={15}/>:null} {lastCardJob&&["queued","running"].includes(lastCardJob.status)?({official_source:'Проверяем официальный источник…',document_download:'Получаем документы…',card_translation:'Переводим карточку…',official_research:'AI исследует закупку и официальные страницы…',temporal_reasoning:'AI определяет сроки и этапы закупки…',technical_analysis:'AI извлекает технические требования…',document_translation:'Готовим и переводим документы…'} as Record<string,string>)[lastCardJob.stage||'']||"AI проверяет закупку, переводит и готовит документы…":cardNotice||"Загрузка карточки…"}</div>}
            <div className="button-row"><button className="btn small" onClick={()=>setShowOriginal(x=>!x)}>{showOriginal?"Русский":"Оригинал"}</button>{['tender','planned_project'].includes(selected.result.row.record_type)&&<><button className="btn small" disabled={jobActive||submitting||!keys.OPENAI_API_KEY||!budget||!!budget.stop_reason||budget.remaining_reserved_budget_usd<=0} onClick={()=>{const r=selected.result.row;setCardNotice('Обновляем сведения…');void startJob('card_paid',r.record_id,undefined,r.record_type==='planned_project',false,true)}}><RefreshCw size={14}/> Обновить карточку</button><button className="btn small" disabled={savingSelection} onClick={()=>{setSavingSelection(true);void updateOperator(selected.result.row,!selected.result.row.shortlisted).finally(()=>setSavingSelection(false))}}>{selected.result.row.shortlisted?'Убрать из отобранных':'Добавить в отобранные'}</button></>}</div>
            {!selected.result.row.presentation_ru&&<p className="quiet">Русский перевод пока недоступен. Оригинал можно посмотреть отдельно.</p>}
            {!showOriginal&&selected.result.row.presentation_ru&&<><h3>AI-резюме</h3><p>{selected.result.row.presentation_ru.summary_ru}</p><h3>Коммерческая релевантность</h3><p>{selected.result.row.presentation_ru.relevance_ru}</p><p className="quiet">Машинный перевод и резюме; не подтверждают сроки или Active.</p></>}
            <div className="detail-meta">
              <div><div className="meta-label">Заказчик</div><div className="meta-value">{selected.result.row.buyer||'Не указан'}</div></div>
              <div><div className="meta-label">Срок подачи</div><div className="meta-value">
                {selected.result.row.record_type==='planned_project'?'Закупка не опубликована':
                  date(selected.result.row.bid_deadline||selected.result.row.deadline_display_date||selected.docs?.document_schedule?.candidate?.deadline_date_proposed)}{!selected.result.row.bid_deadline&&!selected.result.row.deadline_display_date&&selected.docs?.document_schedule?.candidate&&<div className="tiny">Из документа · требует проверки актуальности</div>}</div></div>
              {selected.docs?.document_schedule?.next_event&&<div><div className="meta-label">Ближайший известный этап</div><div className="meta-value">{date(selected.docs.document_schedule.next_event.deadline_date_proposed)} {selected.docs.document_schedule.next_event.deadline_time_proposed||''}</div><div className="tiny">Не обязательно срок подачи предложений</div></div>}
              <div><div className="meta-label">Официальный источник</div><div className="meta-value">
                {selected.result.row.official_url?<a href={selected.result.row.official_url} target="_blank" rel="noreferrer">
                  Открыть страницу <ExternalLink size={12}/></a>:'Ссылка недоступна'}</div></div>
              <div><div className="meta-label">Последнее наблюдение</div>
                <div className="meta-value">{date(selected.result.row.last_seen)}</div></div>
            </div>
            <p className="meta-value" style={{marginTop:17}}>{showOriginal?(selected.result.row.description||'Дополнительное описание отсутствует.'):(selected.result.row.presentation_ru?.description_ru||'Описание на русском пока недоступно.')}</p>
            {selected.result.row.sales_reason&&showOriginal&&<div className="note">{selected.result.row.sales_reason}</div>}
            {!showOriginal&&selected.result.row.presentation_ru?.technical_analysis&&<div className="detail-section"><h3>Технический анализ документов</h3>
              <p className="quiet">Прочитано страниц: {selected.result.row.presentation_ru.technical_analysis.coverage.pages_readable} из {selected.result.row.presentation_ru.technical_analysis.coverage.pages_total}. Проанализировано фрагментов: {selected.result.row.presentation_ru.technical_analysis.coverage.passages_analyzed}. {selected.result.row.presentation_ru.technical_analysis.coverage.limited_coverage?'Анализ ограничен выбранными фрагментами.':''}</p>
              {selected.result.row.presentation_ru.technical_analysis.findings.map((f,i)=><div className="doc-row" key={i}><div className="grow"><strong>{({technical:'Технические параметры',product:'Продукция',quantity:'Количество',standard:'Стандарты',supplier:'Условия поставщика',budget:'Бюджет',schedule:'Сроки',risk:'Риски',amendment:'Изменения'} as Record<string,string>)[f.category]||'Требование'}</strong><p>{f.value_ru}</p><details><summary>Оригинальная цитата · стр. {f.page}</summary><p>{f.quote}</p><a href={f.url} target="_blank" rel="noreferrer">Оригинальный документ</a></details></div></div>)}
              {!selected.result.row.presentation_ru.technical_analysis.findings.length&&<p className="quiet">Подтверждённые цитатами технические сведения пока не найдены.</p>}
              <p className="quiet">Интерпретация AI требует проверки; каталог продукции не подключён.</p></div>}
            {selected.result.row.record_type==="tender"&&<div className="note">{selected.result.row.deadline_current_verified?"Актуальный срок подачи подтверждён.":selected.result.row.bid_deadline||selected.result.row.deadline_display_date||selected.docs?.document_schedule?.candidate?"Дата подачи найдена; возможные последующие изменения не подтверждены.":selected.result.row.deadline_last_review_at?"Не удалось подтвердить срок подачи.":"Актуальность срока ещё не проверена."}</div>}
            {!!selected.docs?.document_schedule?.observations.length&&<div className="detail-section"><h3>Даты из оригинальных документов</h3>
              {selected.docs.document_schedule.conflicting&&<p className="quiet">Найдено несколько возможных сроков; необходима сверка изменений.</p>}
              {selected.docs.document_schedule.observations.map((d,i)=><div className="doc-row" key={i}><div className="grow"><strong>{({submission:'Дата подачи предложений',extended_submission:'Продлённая подача',registration:'Регистрация',registration_start:'Начало регистрации',registration_end:'Окончание регистрации',documents_end:'Получение документации',physical_documents:'Приём физических документов',clarifications_end:'Окончание запросов',validity:'Срок действия предложения',publication:'Публикация',opening:'Вскрытие предложений',completion:'Завершение работ',clarifications:'Разъяснения',award:'Присуждение',submission_start:'Начало подачи'} as Record<string,string>)[d.date_type]||'Этап закупки'} · {d.calendar_days&&!d.deadline_date_proposed?d.calendar_days+' календарных дней':date(d.deadline_date_proposed)}{d.deadline_time_proposed?' '+d.deadline_time_proposed:''}</strong><div className="tiny">{d.method==='ocr'?'Распознано OCR':d.method==='original_description'?'Из оригинального описания':d.method==='source_excerpt'?'Из официального источника':'Извлечено из PDF'}{d.page>0?' · стр. '+d.page:''}{d.calculated?' · расчёт по указанному условию':''}{d.timezone_proposed==='unconfirmed'?' · часовой пояс не указан':''}</div><details><summary>Цитата из оригинала</summary><p>{d.original_excerpt}</p><a href={d.source_url} target="_blank" rel="noreferrer">Официальный документ</a></details></div></div>)}
              <p className="quiet">Даты из документа не подтверждают отсутствие последующих изменений.</p></div>}

          </div>
          <div className="detail-section"><h3>Контакты закупки</h3>
            {selected.result.row.contacts?.length ? selected.result.row.contacts.map((c,i)=>
              <div className="doc-row" key={i}><BookOpen size={17} color="#08a08e"/><div className="grow">
                <div className="meta-value">{c.name||'Контакт без имени'} · {c.email||c.phone||'Email не найден'}</div>
                <span className={'pill '+(c.verified?'green':'amber')}>{c.verified?'Проверен по источнику':'Требует проверки'}</span></div></div>)
            :<p className="quiet">Контакт отсутствует; запись сохранена для дальнейшего исследования.</p>}
          </div>
          <div className="detail-section"><h3>Документы и перевод</h3>
            {ocrLabel&&<div className="note" role="status">{ocrLabel}</div>}
            {(selected.docs?.official_documents||[]).map((d,i)=><div className="doc-row" key={i}>
              <FileText size={19} color="#078c81"/><div className="grow">
                <div className="meta-value">{d.title||'Документ'} · {d.kind||'other'}</div>
                {d.url?<a href={d.url} target="_blank" rel="noreferrer">Открыть оригинал на сайте <ExternalLink size={12}/></a>:
                <span className="quiet">Ссылка не подтверждена</span>}</div></div>)}
            {(selected.docs?.local_prepared||[]).map(d=><div key={d.sha256}>
              <div className="doc-row"><FileCheck2 size={19} color="#078c81"/><div className="grow">
                <div className="meta-value">Локальный PDF · {d.pages||0} стр. · {d.languages||'язык не указан'}</div>
                <span className="quiet">{d.extraction_complete?'Текст извлечён':'Извлечение текста не завершено'} · {d.ocr_pages?`OCR ${d.ocr_pages_complete||0}/${d.ocr_pages} стр.`:d.ocr_pages===0?'OCR не требовался':'Метод не указан'} · {d.translation_status==='completed_unverified'?'Перевод готов':d.translation_ru?'Перевод частичный':'Перевод не готов'}</span></div>
                <button className="btn small" onClick={()=>selectDocument(selected.result.row.record_id,d.sha256,'ru')}>
                  Читать <ChevronRight size={13}/></button></div>
              {chosenDoc===d.sha256 && <>
                <div className="button-row" style={{margin:'13px 0'}}>
                  {(['ru','en','original'] as const).map(lang=><button key={lang}
                    className={'btn small '+(documentLanguage===lang?'primary':'')}
                    onClick={()=>selectDocument(selected.result.row.record_id,d.sha256,lang)}>
                    {lang==='ru'?'Русский':lang==='en'?'English':'OCR оригинала'}</button>)}
                </div>
                <div className="note">Машинный перевод не является источником официальных фактов. Сверяйте с PDF.</div>
                <div className="reader">{documentLanguage==='original'&&<iframe title="Оригинальный документ"
                  src={'/api/v1/tenders/'+encodeURIComponent(selected.result.row.record_id)+'/documents/'+d.sha256+'/original'} />}
                  <div className="reader-text">{documentText?documentText.data.pages.map((p,i)=>
                    <div key={i}><h4>Страница {p.page} · {p.status||p.method||'текст'}</h4>
                      <p>{(documentLanguage==='original'?p.text:p.translation)||'Перевод страницы ещё не подготовлен.'}</p></div>)
                    :<p>{documentLanguage==='ru'?'Русский перевод ещё не готов. Выберите оригинал, если он нужен до завершения обработки.':'Текст загружается или пока не подготовлен.'}</p>}</div></div>
              </>}
            </div>)}
            {!selected.docs?.official_documents.length&&!selected.docs?.local_prepared.length&&
              <p className="quiet">Подготовленных документов в локальном хранилище пока нет.</p>}
          </div>
          <div className="detail-section"><h3>История проверок и доказательства</h3>
            <p className="quiet">Исходных доказательств: {selected.result.evidence.length} · AI-исследований: {selected.result.research.length}
              {' '} · Ревизий: {selected.history?.observations.length||0}</p>
            {(selected.history?.observations||[]).slice(0,7).map(x=><div className="split-item" key={x.revision}>
              <span className="meta-value">{date(x.observed_at)} · {x.revision.slice(0,12)}</span>
              {x.error?<span className="pill amber">Есть замечания</span>:<span className="pill green">Сохранена</span>}</div>)}
            {(selected.history?.deadline_reviews||[]).slice(0,6).map((r,i)=><div key={i} className="split-item">
              <span className="meta-value">Проверка дедлайна · {date(r.reviewed_at)}</span>
              <span className="pill blue">{String(r.outcome.decision||'reviewed')}</span></div>)}
          </div>
          <div className="footer-note">Идентификатор: {selected.result.row.record_id}
            <p>Результаты AI сохраняются отдельно. Central Active и проверки изменений документов контролируются существующими валидаторами.</p></div>
        </div>
      </section>
    </div>}
  </div>
}
