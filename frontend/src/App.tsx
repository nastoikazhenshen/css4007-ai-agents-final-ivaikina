import { t, getLanguage, setLanguage, locale, type Language } from './i18n'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Activity, ArrowDownToLine, ArrowLeft, ArrowRight, Bell, BookOpen, BriefcaseBusiness,
  CalendarClock, CheckCircle2, ChevronRight, CircleAlert, Clock3, Database, ExternalLink,
  FileCheck2, FileText, Filter, Globe2, HardDriveDownload, Heart, History, LayoutDashboard,
  ListChecks, Loader2, Play, Radar, RefreshCw, Settings2, ShieldCheck, Sparkles, Upload,
  X
} from 'lucide-react'
import {
  api, COUNTRIES, date, query, STATUS,
  type DocumentText, type Documents, type Job, type Page, type RecordDetail,
  type RecordRow, type PresentationRu, type Run, type Source, type Summary
} from './api'

type View = 'dashboard' | 'tenders' | 'plans' | 'documents' | 'shortlist' | 'sources' | 'agent' | 'runs' | 'export'
type Detail = { result: RecordDetail; docs?: Documents;
  history?: {observations: Array<{revision:string;observed_at:string;error?:string}>;
    deadline_reviews: Array<{reviewed_at:string;outcome:Record<string,unknown>}>} }
type Filters = { search:string; country:string; status:string; voltage:string; work:string;
  date_from:string; date_to:string; relevance:string }
const initialFilters: Filters = { search:'', country:'', status:'', voltage:'', work:'', date_from:'', date_to:'', relevance:'profile' }
const MAX_UPLOAD_FILES=6
const DISPLAY_TRANSLATION_VERSION=2
const DOCUMENT_WORKFLOW_VERSION=3
const SCOPE_LABEL:Record<string,string>={direct:'Профильная закупка',adjacent:'Смежная закупка',review:'Недостаточно данных о предмете',out_of_scope:'Вне профиля'}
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
  tenders: {title:'Реестр тендеров',desc:'Закупки по линиям электропередачи и кандидаты на проверку'},
  plans: {title:'Будущие проекты',desc:'Планирование и финансирование — отдельно от опубликованных закупок'},
  shortlist: {title:'Отобранные закупки и проекты',desc:'Карточки, выбранные сотрудником для дальнейшей работы; официальный статус не меняется'},
  documents: {title:'Документы',desc:'Оригиналы, OCR и машинные переводы из локального хранилища'},
  sources: {title:'Источники и страны',desc:'Подключённые сборщики, источники и сведения о покрытии'},
  agent: {title:'Управление агентом',desc:'Автоматическая проверка при открытии карточки'},
  runs: {title:'История запусков',desc:'Результаты CollectorRun, ошибки и выполнение задач оператора'},
  export: {title:'Экспорт результатов',desc:'Выгрузки из существующей SQLite без изменения исходных записей'},
}

function displayCard(row:RecordRow|undefined,language:Language):PresentationRu|undefined {
  const ru=row?.presentation_ru
  const notice=ru?.display_translations?.notice?.[language]
  if(language==='ru'){
    if(ru?.title_ru)return ru
    return notice?.description||notice?.title?{title_ru:notice.title||'',description_ru:notice.description||'',summary_ru:'',relevance_ru:''}:undefined
  }
  const en=row?.presentation_en
  if(!en)return notice?.description||notice?.title?{title_ru:notice.title||'',description_ru:notice.description||'',summary_ru:'',relevance_ru:''}:undefined
  return {title_ru:en.title_en,description_ru:en.description_en,summary_ru:en.summary_en,relevance_ru:en.relevance_en,
          technical_analysis:en.technical_analysis?{...en.technical_analysis,findings:en.technical_analysis.findings.map(f=>({...f,value_ru:f.value_en}))}:undefined}
}
const SCOPE_EXPLANATIONS:Record<string,string> = {
  direct:'Предмет закупки соответствует профилю ЛЭП или комплектующих.',
  adjacent:'Смежный проект электросетей. Найдены признаки работ по распределению или передаче электроэнергии.',
  out_of_scope:'В доступных сведениях нет работ или поставок в рамках профиля ЛЭП.',
  review:'По доступным сведениям пока нельзя определить, подходит ли закупка по профилю ЛЭП.',
}
const RELEVANCE_EVIDENCE_LABELS:Record<string,string> = {
  overhead_line:'Работы на воздушной ЛЭП', grid_project:'Работы на электросетях',
  insulators:'Изоляторы', line_fittings:'Линейная арматура', ais_substation:'Работы на подстанции AIS',
}

function relevanceEvidence(assessment:PresentationRu['document_assessment']){
  if(assessment?.evidence?.length)return assessment.evidence
  return assessment?.level?[assessment]:[]
}

function CommercialRelevance({row,docs,language,sourceUrl,showOriginal}:{
  row:RecordRow;docs?:Documents;language:Language;sourceUrl?:string;showOriginal:boolean
}){
  const presentation=row.presentation_ru
  const assessment=presentation?.document_assessment
  const evidence=row.commercial_scope_exclusion?[]:relevanceEvidence(assessment)
  const snippets=presentation?.display_translations?.version===DISPLAY_TRANSLATION_VERSION?presentation.display_translations.snippets:undefined
  const product=(category?:string)=>category==='insulators'||category==='line_fittings'
  const hasProduct=evidence.some(item=>product(item.category)&&!item.translation_only)
  const readable=assessment?.pages_readable ?? presentation?.technical_analysis?.coverage.pages_readable ?? 0
  const total=assessment?.pages_total ?? presentation?.technical_analysis?.coverage.pages_total ?? 0
  const scope=row.commercial_scope||'review'
  const aisProject=scope==='adjacent'&&row.commercial_category==='ais_substation'
  return <div className="detail-section">
    <h3>{t('Коммерческая релевантность')}</h3>
    <p>{t(aisProject?'Релевантный сетевой проект. В закупку входят работы на высоковольтной подстанции с воздушной изоляцией (AIS).':
      SCOPE_EXPLANATIONS[scope]||SCOPE_EXPLANATIONS.review)}</p>
    {!evidence.length&&sourceUrl&&<p><a href={sourceUrl} target="_blank" rel="noreferrer">{t(row.record_type==='planned_project'?'План, использованный для оценки':'Объявление, использованное для оценки')}</a></p>}
    {evidence.map((item,i)=>{
      const original=item.quote
      const display=original&&(showOriginal?original:snippets?.[original]?.[language])
      const segment=row.record_type==='planned_project'?'/planned-projects/':'/tenders/'
      const source=item.url||(item.manual_upload&&item.sha256?
        '/api/v1'+segment+encodeURIComponent(row.record_id)+'/documents/'+item.sha256+'/original':undefined)
      const label=t(item.manual_upload?'Загружено вручную':'Оригинальный документ')
      const location=item.locator||(item.page?t('Страница')+' '+item.page:undefined)
      return <div className="doc-row" key={i}><div className="grow">
        <strong>{t(RELEVANCE_EVIDENCE_LABELS[item.category||'']||'В оценке учтён документ')}</strong>
        {(source||location)&&<div className="tiny">
          {source?<a href={source} target="_blank" rel="noreferrer">{label}{location?' · '+location:''}</a>:location}
        </div>}
        {item.translation_only?<p>{t('Признак найден в машинном переводе. Точная цитата из оригинала пока недоступна.')}</p>:
          display?<p>{display}</p>:original?<p className="quiet">{t('Перевод фрагмента пока недоступен.')}</p>:null}
        {!showOriginal&&original&&display!==original&&<details><summary>{t('Цитата из оригинала')}</summary><p>{original}</p></details>}
      </div></div>
    })}
    {!hasProduct&&product(row.commercial_category)&&!assessment?.translation_only&&
      <p>{t(row.commercial_category==='insulators'?'В сведениях о закупке указаны изоляторы.':'В сведениях о закупке указана линейная арматура.')}</p>}
    {!hasProduct&&!product(row.commercial_category)&&row.record_type==='tender'&&scope!=='out_of_scope'&&
      <p className="quiet">{t(readable?'В проверенном тексте прямого подтверждения по изоляторам и линейной арматуре не найдено.':'По объявлению потребность в изоляторах и линейной арматуре пока не подтверждена.')}</p>}
    {readable>0&&total>0&&<p className="tiny">{t('Прочитано страниц:')} {readable} {t('из')} {total}.</p>}
    {readable===0&&!!docs?.official_documents.length&&
      <p className="quiet">{t('Приложения найдены. Их текст пока недоступен для оценки.')}</p>}
  </div>
}
function tag(status?:string, decision?:string) {
  const name = status || decision || 'unknown'
  const tone = name === 'active' || name === 'future_bid_evidenced' || name === 'future_bid_source_verified' || name === 'planned_project' || name === 'planned_relevant' ? 'green'
    : name === 'history' || name === 'past_deadline_review' || name === 'excluded' ? 'red'
    : name === 'deadline_unknown' || name === 'pending_verification' || name === 'future_bid_unverified' || name === 'published_opportunity' || name === 'deadline_review' || name === 'scope_review' || name === 'planned_review' ? 'amber' : 'blue'
  return <span className={'pill ' + tone}>{t(STATUS[name] || name.replaceAll('_', ' '))}</span>
}
function Stat({label,value,note,tone,icon:Icon}:{label:string;value:number|string;note:string;
  tone?:string;icon:typeof Activity}) {
  return <div className="stat"><div className={'s-icon ' + (tone || '')}><Icon size={19}/></div>
    <p className="stat-label">{t(label)}</p><div className="stat-number numeric">{value}</div>
    <div className="stat-bottom">{t(note)}</div></div>
}
function Placeholder({heading,description}:{heading:string;description:string}) {
  return <div className="empty"><Database size={27}/><strong>{t(heading)}</strong><p>{t(description)}</p></div>
}
function Title({name,description,children}:{name:string;description:string;children?:ReactNode}) {
  return <div className="heading"><div><p className="eyebrow">TENDERSCOUT INTELLIGENCE</p>
    <h1>{t(name)}</h1><p>{t(description)}</p></div><div className="button-row">{children}</div></div>
}

export default function App() {
  const [language, changeLanguage] = useState<Language>(getLanguage)
  useEffect(()=>{setLanguage(language)},[language])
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
  const closeDetail=()=>{detailRequest.current++;setSelected(null);setDetailLoading(false);setDetailWarning('');reload()}
  const [selected,setSelected] = useState<Detail | null>(null)
  const [detailLoading,setDetailLoading] = useState(false)
  const [chosenDoc,setChosenDoc] = useState('')
  const [documentLanguage,setDocumentLanguage] = useState<'original'|'ru'|'en'>(language)
  const [documentText,setDocumentText] = useState<DocumentText | null>(null)
  const [error,setError] = useState('')
  const [refresh,setRefresh] = useState(0)
  const [selectedCountries,setSelectedCountries] = useState<string[]>(Object.keys(COUNTRIES))
  const [collectionCountry,setCollectionCountry] = useState('')
  const [collectionLookback,setCollectionLookback] = useState<number|null>(null)
  const [maxPages,setMaxPages] = useState(5)
  const [manualCollection,setManualCollection]=useState(false)
  const [withPlans,setWithPlans] = useState(true)
  const [samScopeStart,setSamScopeStart] = useState(0)
  const [samScopeCount,setSamScopeCount] = useState(3)
  const [submitting,setSubmitting] = useState(false)
  const uploadInput=useRef<HTMLInputElement>(null)
  const [draggingFiles,setDraggingFiles]=useState(false)
  const [budget,setBudget] = useState<{limit_usd?:number;reserved_usd:number;estimated_standard_usd:number;remaining_reserved_budget_usd:number;stop_reason?:string}|null>(null)
  const [keys,setKeys] = useState<Record<string,boolean>>({})
  const [automaticOpenAI,setAutomaticOpenAI]=useState(()=>sessionStorage.getItem('approveOpenAIDocumentReview')==='yes')
  const [automaticProjectOpenAI,setAutomaticProjectOpenAI]=useState(()=>sessionStorage.getItem('approveOpenAIProjectDocumentReview')==='yes')
  const [checkingRouter,setCheckingRouter]=useState(false)
  const [routerCheck,setRouterCheck]=useState<{status:string;models:string[];model?:string}|null>(null)
  const cardAutoOpenAI=selected?.result.row.record_type==='planned_project'?automaticProjectOpenAI:automaticOpenAI
  const autoPaid=cardAutoOpenAI&&keys.OPENAI_API_KEY===true&&!!budget&&!budget.stop_reason&&budget.remaining_reserved_budget_usd>0
  const [showOriginal,setShowOriginal]=useState(false)
  const documentRequest=useRef(0)
  const [cardNotice,setCardNotice]=useState("")

  const reload = useCallback(() => setRefresh(n=>n+1),[])
  useEffect(() => {
    let active=true
    Promise.all([
      api<Summary>('/dashboard/summary'), api<{countries:Source[]}>('/sources'),
      api<Run[]>('/runs?limit=100'), api<Job[]>('/jobs'), api<{database_exists:boolean;keys_configured?:Record<string,boolean>}>('/health'),
      api<{limit_usd?:number;reserved_usd:number;estimated_standard_usd:number;remaining_reserved_budget_usd:number;stop_reason?:string}>('/budget').catch(()=>null)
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
    api<Page>(kind + query({...filters,relevance:view==='tenders'?filters.relevance:undefined,voltage:filters.voltage||undefined,page:pageNumber,page_size:25}))
      .then(result=>{if(active){setPage(result);setError('');const last=Math.max(1,Math.ceil(result.total/result.page_size));if(pageNumber>last)setPageNumber(last)}})
      .catch(e=>{if(active){setError(e instanceof Error?e.message:'Ошибка реестра');setPageNumber(page?.page||1)}})
      .finally(()=>{if(active)setPageLoading(false)})
    return ()=>{active=false}
  },[view,filters,pageNumber,refresh])

  const updateFilter = (name:keyof Filters,value:string) => {
    setFilters(old=>({...old,[name]:value}));setPageNumber(1)
  }
  const navigate = (next:View,status='') => {
    setView(next);setPage(null);setPageNumber(1);setFilters({...initialFilters,status});closeDetail()
  }
  const [savingSelection,setSavingSelection]=useState<Set<string>>(new Set())
  const updateOperator=async(row:RecordRow,shortlisted?:boolean)=>{
    const project=row.record_type==="planned_project"
    if(!["tender","planned_project"].includes(row.record_type))return
    const token=detailRequest.current
    try{
      const state=await api<Pick<RecordRow,"viewed_at"|"shortlisted"|"card_attempted"|"card_paid_attempted">>('/records/'+encodeURIComponent(row.record_id)+'/operator-state',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({is_project:project,viewed:shortlisted===undefined,shortlisted})})
      if(!state)return
      setPage(old=>old?{...old,items:old.items.filter(x=>!(view==="shortlist"&&x.record_id===row.record_id&&shortlisted===false)).map(x=>x.record_id===row.record_id?{...x,...state}:x)}:old)
      if(token===detailRequest.current)setSelected(old=>old&&old.result.row.record_id===row.record_id?{...old,result:{...old.result,row:{...old.result.row,...state}}}:old)
      if(shortlisted!==undefined)reload()
    }catch{
      if(token===detailRequest.current)setDetailWarning("Не удалось сохранить отметку карточки.")
      if(shortlisted!==undefined)setError("Не удалось сохранить отметку карточки.")
    }
  }
  const toggleShortlist=async(row:RecordRow)=>{
    setSavingSelection(old=>new Set(old).add(row.record_id))
    try {await updateOperator(row,!row.shortlisted)}
    finally {
      setSavingSelection(old=>{const pending=new Set(old);pending.delete(row.record_id);return pending})
    }
  }
  const openDetail = async (row:RecordRow) => {
    const token=++detailRequest.current
    automaticChecks.current.clear()
    setSelected({result:{row,canonical:null,evidence:[],research:[]}})
    setShowOriginal(false);setCardNotice('')
    setDetailLoading(true);setDetailWarning('');setDocumentText(null);setChosenDoc('')
    const project=['planned_project','reported_plan','quarantine_plan'].includes(row.record_type)
    const base=(project?'/planned-projects/':'/tenders/')+encodeURIComponent(row.record_id)
    if(!project||row.record_type==='planned_project'){
      void api<Documents>(base+'/documents').then(docs=>{
        if(token===detailRequest.current)setSelected(old=>old?{...old,docs}:old)
      }).catch(()=>{if(token===detailRequest.current)setDetailWarning('Документы пока недоступны; основные сведения сохранены.')})
    }
    if(!project||row.record_type==='planned_project'){
      void api<Detail['history']>(base+'/history').then(history=>{
        if(token===detailRequest.current)setSelected(old=>old?{...old,history}:old)
      }).catch(()=>{if(token===detailRequest.current)setDetailWarning('История пока недоступна; основные сведения сохранены.')})
    }
    try {
      const result=await api<RecordDetail>(base)
      if(token!==detailRequest.current)return
      setSelected(old=>old?{...old,result}:old);setError('');void updateOperator(result.row)
    }catch(e){if(token===detailRequest.current)setDetailWarning('Не удалось загрузить дополнительные сведения.')}
    finally{if(token===detailRequest.current)setDetailLoading(false)}
  }
  const selectDocument = async (recordId:string,digest:string,lang:'original'|'ru'|'en') => {
    const request=++documentRequest.current
    const card=detailRequest.current
    setChosenDoc(digest);setDocumentLanguage(lang);setDocumentText(null)
    const base=selected?.result.row.record_type==='planned_project'?'/planned-projects/':'/tenders/'
    try {
      const text = await api<DocumentText>(
        base+encodeURIComponent(recordId)+'/documents/'+encodeURIComponent(digest)+'/text?target='+lang)
      if(request===documentRequest.current&&card===detailRequest.current)setDocumentText(text)
    }catch(e){if(request===documentRequest.current&&card===detailRequest.current)setError(e instanceof Error?e.message:'Текст пока не готов')}
  }
  const startJob = async (action:Job['action'],recordId?:string,digest?:string,isProject=false,refreshCard=false,target:Language|'both'=language,collection?:'manual'|{country:string; lookbackDays:number|null}) => {
    const paid=action==='research_paid'||action==='translate_document_paid'||action==='card_paid'
    const approval=action==='translate_document_paid'?
      'Перевести этот документ через OpenAI? Общий резерв $5, с переводом до $0,10 на эту закупку.':
      'Разрешить платный OpenAI? Общий резерв $5, до $0,05 на одну закупку.'
    if(paid&&!window.confirm(t(approval)))return
    const country=typeof collection==='object'?collection.country:undefined
    const collectionLookbackDays=typeof collection==='object'?collection.lookbackDays??undefined:undefined
    const automaticCollection=action==='collect'&&collection!=='manual'
    const countries=country?[country]:automaticCollection?Object.keys(COUNTRIES):selectedCountries
    setSubmitting(true)
    try {
      const job=await api<Job>('/jobs',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({action,automatic_collection:automaticCollection,collection_country:country,collection_lookback_days:collectionLookbackDays,countries,max_pages:maxPages,lookback_days:30,
                             include_plans:withPlans,enrich_limit:2,
                             sam_scope_start:samScopeStart,sam_scope_count:samScopeCount,
                             record_id:recordId,document_digest:digest,target,authorize_paid:paid||(autoPaid&&['prepare_document','translate_card_display'].includes(action)),is_project:isProject,refresh_card:refreshCard})})
      setJobs(old=>[job,...old]);setError('');reload()
    }catch(e){setError(e instanceof Error?e.message:'Не удалось запустить задачу')}
    finally{setSubmitting(false)}
  }
  const uploadDocuments = async (recordId:string,files:File[]) => {
    if(!files.length)return
    if(jobActive||submitting){setCardNotice(t('Дождитесь завершения текущей задачи.'));return}
    if(files.length>MAX_UPLOAD_FILES){setCardNotice(t('За один раз можно загрузить до 6 файлов.'));return}
    if(files.some(file=>file.size>20_000_000)){setCardNotice(t('Размер файла превышает 20 МБ.'));return}
    const card=detailRequest.current
    setSubmitting(true)
    setError('')
    setCardNotice('')
    try {
      const single=files.length===1?files[0]:undefined
      const form=new FormData()
      if(!single)files.forEach(file=>form.append('files',file,file.name))
      const base=selected?.result.row.record_type==='planned_project'?'/planned-projects/':'/tenders/'
      const job=await api<Job>(base+encodeURIComponent(recordId)+'/documents/upload'+query({filename:single?.name,authorize_paid:autoPaid?'true':undefined}),
        {method:'POST',headers:single?{'Content-Type':'application/octet-stream'}:undefined,body:single||form})
      setJobs(old=>[job,...old])
      reload()
    }catch(e){if(card===detailRequest.current)setCardNotice(e instanceof Error?e.message:t('Не удалось загрузить файл.'))}
    finally{setSubmitting(false)}
  }
  const jobActive=jobs.some(j=>j.status==='queued'||j.status==='running')
  useEffect(()=>{if(!jobActive)return;const timer=window.setInterval(reload,5000);return ()=>window.clearInterval(timer)},[jobActive,reload])
  const selectedId=selected?.result.row.record_id
  const selectedRevision=selected?.result.revision_hash
  const autoPrepare=selected?.docs?.auto_prepare
  const automaticChecks=useRef(new Set<string>())
  const preparedDocs=selected?.docs?.local_prepared
  const freeTranslation=keys.OPENROUTER_API_KEY===true
  const rowPresentation=selected?.result.row.presentation_ru
  const isSelectedProject=selected?.result.row.record_type==='planned_project'
  const isSelectedTender=selected?.result.row.record_type==='tender'
  const needsOverview=freeTranslation&&(isSelectedProject
    ? !!selected?.docs&&!!selected.result.row.description&&!rowPresentation?.display_translations?.notice?.[language]?.description
    : isSelectedTender&&(!rowPresentation?.display_translations||!rowPresentation.title_ru||!selected?.result.row.presentation_en?.title_en))
  const processedDocuments=isSelectedProject?rowPresentation?.project_document_inputs:rowPresentation?.technical_analysis?.documents
  const needsInsights=preparedDocs?.some(d=>d.has_extracted_text&&
    (rowPresentation?.document_workflow_version!==DOCUMENT_WORKFLOW_VERSION||!processedDocuments?.includes(d.sha256)))
  const needsTranslation=freeTranslation&&preparedDocs?.some(d=>d.has_extracted_text&&
    (isSelectedTender||rowPresentation?.project_translatable_inputs?.includes(d.sha256))&&
    (d.translation_status!=='completed_unverified'||d.translation_status_en!=='completed_unverified'))
  const needsOpenAI=autoPaid&&preparedDocs?.some(d=>d.has_extracted_text)&&
    !!rowPresentation?.document_context_hash&&rowPresentation.document_context_hash!==rowPresentation.openai_document_attempt_hash
  const translationsCurrent=rowPresentation?.display_translations?.version===DISPLAY_TRANSLATION_VERSION
  const snippetTranslations=translationsCurrent?rowPresentation?.display_translations?.snippets:undefined
  const evidenceQuotes=[...(rowPresentation?.technical_analysis?.findings||[]),
    ...relevanceEvidence(rowPresentation?.document_assessment)]
  const needsSnippets=evidenceQuotes.some(f=>f.category!=='contact'&&f.quote&&!snippetTranslations?.[f.quote]?.[language])&&
    (freeTranslation||autoPaid||!translationsCurrent)
  const readingDoc=preparedDocs?.find(d=>d.sha256===chosenDoc)
  const readingStatus=documentLanguage==='ru'?readingDoc?.translation_status:readingDoc?.translation_status_en
  const needsReaderTranslation=freeTranslation&&readingDoc?.has_extracted_text&&documentLanguage!=='original'&&
    readingStatus!=='completed_unverified'
  useEffect(()=>{
    if(!selectedId||detailLoading||jobActive||submitting)return
    const key=selectedId+':'+(selectedRevision||'')+(autoPaid?':openai':'')
    const snippetKey=key+':snippets:'+language
    const overviewKey=key+':overview:'+language
    const readerKey=key+':document:'+chosenDoc+':'+documentLanguage
    if(needsReaderTranslation&&!automaticChecks.current.has(readerKey)){
      automaticChecks.current.add(readerKey)
      void startJob('translate_document_free',selectedId,chosenDoc,isSelectedProject,false,documentLanguage)
    }else if(needsSnippets&&!autoPrepare&&!needsInsights&&!needsOpenAI&&!automaticChecks.current.has(snippetKey)){
      automaticChecks.current.add(snippetKey)
      void startJob('translate_card_display',selectedId,undefined,isSelectedProject)
    }else if(isSelectedProject&&!autoPrepare&&needsOverview&&!automaticChecks.current.has(overviewKey)){
      automaticChecks.current.add(overviewKey)
      void startJob('translate_card_display',selectedId,undefined,true)
    }else if((autoPrepare||!isSelectedProject&&needsOverview||needsInsights||needsTranslation||needsOpenAI)&&!automaticChecks.current.has(key)){
      automaticChecks.current.add(key)
      void startJob('prepare_document',selectedId,undefined,isSelectedProject)
    }
  },[autoPrepare,needsOverview,needsInsights,needsTranslation,needsOpenAI,needsSnippets,isSelectedProject,language,autoPaid,selectedId,selectedRevision,detailLoading,jobActive,submitting,needsReaderTranslation,chosenDoc,documentLanguage])
  const lastCardJob=jobs.find(j=>j.record_id===selectedId&&(!j.revision_hash||j.revision_hash===selectedRevision)&&
    ["card_free","card_paid","prepare_document","prepare_upload","translate_card_display","translate_document_free","translate_document_paid"].includes(j.action))
  const cardRunning=!!lastCardJob&&['queued','running'].includes(lastCardJob.status)
  const translationFailed=lastCardJob?.result?.stage_errors?.some(e=>e.stage.startsWith('document_translation'))
  const progress=lastCardJob?.document_progress
  const officialDocuments=selected?.docs?.official_documents||[]
  const downloadFailed=officialDocuments.some(document=>document.download_error)
  const ocrLabel=progress?.state==='ocr'?(language==='en'?`OCR: page ${progress.page||1} of ${progress.pages_total||'?'}`:`OCR: распознавание страницы ${progress.page||1} из ${progress.pages_total||'?'}`):progress?.state==='extracting'?(language==='en'?`Extracting PDF text${progress.page?' · page '+progress.page:''}`:`Извлечение текста PDF${progress.page?' · страница '+progress.page:''}`):progress?.state==='cached'?'Текст PDF уже сохранён':progress?.state==='translating'?(progress.target?(language==='en'?'Translating to '+progress.target.toUpperCase():'Перевод на '+progress.target.toUpperCase()):t('Перевод документа на русский'))+(progress.ocr_pages?t(' · OCR обработал ')+progress.ocr_pages+t(' стр.'):t(' · OCR не потребовался')):progress?.state==='downloading'?'Скачиваем вложения':progress?.state==='complete'?'Документы обработаны':progress?.state==='partial'?'Документы обработаны частично':cardRunning?'Документы ожидают обработки':officialDocuments.length&&!preparedDocs?.length&&(downloadFailed||['none','unavailable'].includes(progress?.state||''))?'Вложения найдены. Не удалось скачать файлы.':progress?.state==='unavailable'?'Документ недоступен для обработки':progress?.state==='none'&&!officialDocuments.length?'Документы не найдены':''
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
        const docs=await api<Documents>(base+"/documents")
        if(!stopped&&token===detailRequest.current)setSelected(old=>old?{...old,docs}:old)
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
    setCardNotice(lastCardJob.action==='prepare_upload'&&lastCardJob.message
      ? lastCardJob.message
      : lastCardJob.status==="success"?"Обработка завершена.":lastCardJob.status==="partial"?"Часть сведений не удалось подтвердить. Доступные результаты сохранены.":"Обработка не завершена. Исходные сведения сохранены.")
    const r=selected.result.row
    const project=r.record_type==="planned_project"
    const base=(project?"/planned-projects/":"/tenders/")+encodeURIComponent(r.record_id)
    const token=detailRequest.current
    void api<RecordDetail>(base).then(result=>{if(token===detailRequest.current)setSelected(old=>old?{...old,result}:old)}).catch(()=>{})
    void api<Documents>(base+"/documents").then(docs=>{if(token===detailRequest.current)setSelected(old=>old?{...old,docs}:old)}).catch(()=>{})
    void api<Detail["history"]>(base+"/history").then(history=>{if(token===detailRequest.current)setSelected(old=>old?{...old,history}:old)}).catch(()=>{})
    if(chosenDoc)void selectDocument(r.record_id,chosenDoc,documentLanguage)
  },[lastCardJob?.id,lastCardJob?.status,selectedId])
  const selectedDisplay=displayCard(selected?.result.row,language)
  const selectedDocumentBase='/api/v1'+(isSelectedProject?'/planned-projects/':'/tenders/')+encodeURIComponent(selectedId||'')+'/documents/'
  const technicalAnalysis=rowPresentation?.technical_analysis||selectedDisplay?.technical_analysis
  const documentOverviewCurrent=!rowPresentation?.document_context_hash||rowPresentation.document_context_hash===rowPresentation.document_overview_hash
  const cardTranslations=rowPresentation?.display_translations
  const translatedNotice=cardTranslations?.notice?.[language]
  const originalDescription=selected?.result.row.description
  const modelDescription=selectedDisplay?.description_ru
  const usableModelDescription=modelDescription&&modelDescription!==originalDescription?modelDescription:undefined
  const useDocumentDescription=!!rowPresentation?.document_overview_hash&&documentOverviewCurrent&&!!usableModelDescription&&
    !!selectedDisplay?.summary_ru&&(!translatedNotice?.description||(originalDescription?.length||0)<120)
  const translatedDescription=useDocumentDescription?usableModelDescription:translatedNotice?.description||usableModelDescription
  const selectedOfficialUrl=selected?.result.row.official_page_url||selected?.result.row.official_url
  const procurementContacts=[...(selected?.result.row.contacts||[]),...(selected?.result.uploaded_contacts||[])]
    .sort((a,b)=>Number(!!b.verified)-Number(!!a.verified)||Number(!!b.evidence_url)-Number(!!a.evidence_url))
  const officialDeadline=selected?.docs?.document_schedule?.candidate
  const submissionDate=selected?.result.row.deadline_display_date||selected?.result.row.bid_deadline||officialDeadline?.deadline_date_proposed
  const uploadedDeadline=selected?.docs?.uploaded_deadline
  const calendarReference=selected?.docs?.calendar_reference
  const toggleAutomaticOpenAI=(enabled:boolean)=>{
    const key=isSelectedProject?'approveOpenAIProjectDocumentReview':'approveOpenAIDocumentReview'
    const approval=isSelectedProject
      ?'Разрешить автоматический OpenAI для будущих проектов? Общий резерв $5, до $0,05 на проект.'
      :'Разрешить автоматический OpenAI после обработки документов? Общий резерв $5, до $0,05 на закупку.'
    if(enabled&&!window.confirm(t(approval)))return
    if(enabled)sessionStorage.setItem(key,'yes')
    else sessionStorage.removeItem(key)
    if(isSelectedProject)setAutomaticProjectOpenAI(enabled)
    else setAutomaticOpenAI(enabled)
  }
  const checkOpenRouter=async()=>{
    setCheckingRouter(true)
    try {setRouterCheck(await api('/providers/openrouter/check',{method:'POST'}))}
    catch {setRouterCheck({status:'request_failed',models:[]})}
    finally {setCheckingRouter(false)}
  }
  const openRouterStatus=routerCheck&&({ok:'Тестовый перевод выполнен',missing_key:'Каталог доступен. Ключ OpenRouter не настроен.',
    catalog_unavailable:'Каталог OpenRouter недоступен.',no_free_model:'Разрешённые бесплатные модели не найдены.',
    http_401:'OpenRouter не принял ключ.',http_403:'OpenRouter отказал в доступе.',http_429:'Достигнут лимит запросов OpenRouter.'} as Record<string,string>)[routerCheck.status]
  const pageTitle=LABELS[view]
  const missingDb=!ready

  const dataTable = (rows:RecordRow[], _isPlan:boolean) =>
    rows.length===0
      ? <Placeholder heading={t("По выбранным условиям записей нет")}
          description={t("Проверьте фильтры или запустите сбор. Демо-записи автоматически не создаются.")} />
      : <div className="table-wrap"><table className="table"><thead><tr>
          <th>{t("Проект / предмет закупки")}</th><th>{t("Страна")}</th><th>{t("Источник")}</th>
          <th>{_isPlan?t('Этап'):t('Срок подачи / этап')}</th><th>{t("Статус")}</th><th>{t("Контакты")}</th><th></th>
        </tr></thead><tbody>{rows.map(row=><tr key={row.record_id} className={row.deadline_display_elapsed?'deadline-elapsed':row.viewed_at?'row-viewed':undefined}>
          <td className="title-cell">
            {row.record_type==='tender'&&<button className="shortlist-heart" type="button" aria-pressed={!!row.shortlisted}
              aria-label={t(row.shortlisted?'Убрать из отобранных':'Добавить в отобранные')}
              title={t(row.shortlisted?'Убрать из отобранных':'Добавить в отобранные')}
              disabled={savingSelection.has(row.record_id)} onClick={()=>void toggleShortlist(row)}>
                <Heart size={15} fill={row.shortlisted?'currentColor':'none'} aria-hidden="true"/>
            </button>}
            <button className="link-title" onClick={()=>openDetail(row)}>
            {displayCard(row,language)?.title_ru||row.title_original||t('Без названия')}</button><div className="tiny">{displayCard(row,language)?.summary_ru?.slice(0,110)|| (row.commercial_subject&&row.commercial_subject!==row.title_original?row.commercial_subject:row.buyer||row.description?.slice(0,75)||t('Заказчик не указан'))}</div></td>
          <td>{t(COUNTRIES[row.country||'']||row.country||'—')}</td>
          <td><span className="pill">{row.source_id||'—'}</span></td>
          <td className="numeric">{['planned_project','reported_plan','quarantine_plan'].includes(row.record_type) ? (row.planned_completion_text||t('Закупка не объявлена')) : date(row.deadline_display_date||row.bid_deadline)}{row.record_type==='tender'&&row.deadline_display_time&&<div className="tiny">{row.deadline_display_time} {row.deadline_display_timezone||t('зона не указана')}</div>}
            {row.deadline_display_elapsed&&<div className="pill red">{t('Срок прошёл')}</div>}
            {row.deadline_display_status==='document_date_current_unverified'&&<div className="tiny">{t('Дата из документа · актуальность не подтверждена')}</div>}</td>
          <td>{tag(row.sales_status||row.pipeline_bucket,row.central_decision)}{row.commercial_scope&&SCOPE_LABEL[row.commercial_scope]&&<div className="tiny">
            {t(row.commercial_scope==='adjacent'&&row.commercial_category==='ais_substation'?'Релевантный сетевой проект':SCOPE_LABEL[row.commercial_scope])}
          </div>}{row.shortlisted&&<div className="tiny">{t("Выбрана вручную")}</div>}{row.viewed_at&&<div className="tiny">{t("Просмотрена")}</div>}</td>
          <td>{row.contact_verified?<span className="pill green"><CheckCircle2 size={12}/> {t("Проверен")}</span>
            :<span className="quiet">{t("Не подтверждён")}</span>}</td>
          <td><button className="btn small" title={t("Открыть карточку")} onClick={()=>openDetail(row)}><ChevronRight size={14}/></button></td>
        </tr>)}</tbody></table></div>

  const listFilters = <div className="filterbar">
    <label className="field search"><span>{t("ПОИСК")}</span><input aria-label={t("Поиск по тендерам")} value={filters.search}
      onChange={e=>updateFilter('search',e.target.value)} placeholder={t("Название, заказчик, источник...")}/></label>
    <label className="field"><span>{t("СТРАНА")}</span><select aria-label={t("Страна")} value={filters.country}
      onChange={e=>updateFilter('country',e.target.value)}><option value="">{t("Все страны")}</option>
      {Object.entries(COUNTRIES).map(([code,name])=><option key={code} value={code}>{t(name)}</option>)}</select></label>
    <label className="field"><span>{t("СТАТУС")}</span><select aria-label={t("Статус")} value={filters.status}
      onChange={e=>updateFilter('status',e.target.value)}><option value="">{t("Все статусы")}</option>
      {Object.entries(STATUS).map(([code,label])=><option key={code} value={code}>{t(view==='tenders'&&code==='active'?'Active · подтверждённые и выбранные':label)}</option>)}</select></label>
    {view==='tenders'&&<label className="field"><span>{t('Релевантность')}</span><select aria-label={t('Релевантность')} value={filters.relevance}
      onChange={e=>updateFilter('relevance',e.target.value)}>
      <option value="profile">{t('По профилю и на проверку')}</option><option value="all">{t('Все закупки')}</option>
      <option value="out_of_scope">{t('Вне профиля')}</option></select></label>}
    <label className="field"><span>{t("НАПРЯЖЕНИЕ, кВ")}</span><input type="number" min={1} max={1000} placeholder={t("Напр. 220")}
      value={filters.voltage} onChange={e=>updateFilter('voltage',e.target.value)}/></label>
    <label className="field"><span>{t("ТИП РАБОТ")}</span><select value={filters.work} onChange={e=>updateFilter('work',e.target.value)}>
      <option value="">{t("Любой")}</option><option value="construction">{t("Строительство")}</option>
      <option value="reconstruction">{t("Реконструкция")}</option><option value="modernization">{t("Модернизация")}</option>
      <option value="expansion">{t("Расширение")}</option></select></label>
    <label className="field"><span>{t("ДЕДЛАЙН ОТ")}</span><input type="date" value={filters.date_from}
      onChange={e=>updateFilter('date_from',e.target.value)}/></label>
    <label className="field"><span>{t("ДЕДЛАЙН ДО")}</span><input type="date" value={filters.date_to}
      onChange={e=>updateFilter('date_to',e.target.value)}/></label>
    <button className="btn" onClick={()=>{setFilters(initialFilters);setPageNumber(1)}}><Filter size={15}/> {t("Сброс")}</button>
  </div>

  const listPagination = page && page.total>0 && <div className="pagination">
    <span>{pageLoading?t("Загрузка страницы… "):""}{t("Показано")} {Math.min((page.page-1)*page.page_size+1,page.total)}–{Math.min(page.page*page.page_size,page.total)}
      {' '}{t("из")} {page.total.toLocaleString(locale())}</span>
    <div className="button-row"><button className="btn small" disabled={pageLoading||page.page<=1}
      onClick={()=>setPageNumber(page.page-1)}><ArrowLeft size={15}/> {t("Назад")}</button>
    <button className="btn small" disabled={pageLoading||page.page*page.page_size>=page.total}
      onClick={()=>setPageNumber(page.page+1)}>{t("Вперёд")} <ArrowRight size={15}/></button></div></div>

  return <div className="shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Radar size={22}/></div><div>
        <div className="brand-title">TenderScout <span style={{color:'#0ed0b4'}}>AI</span></div>
        <div className="brand-sub">Procurement Intelligence</div></div></div>
      <div className="nav-label">{t("РАБОЧЕЕ ПРОСТРАНСТВО")}</div>
      <nav className="nav" aria-label={t("Главное меню")}>
        {NAV.map(({id,label,icon:Icon})=><button key={id} className={'nav-item '+(view===id?'active':'')}
          aria-current={view===id?'page':undefined} onClick={()=>navigate(id)}><Icon size={17}/>{t(label)}</button>)}
      </nav>
      <div className="sidebar-foot"><div className="side-status"><span className={'dot '+(ready?'':'off')}></span>
        {ready?t('SQLite подключена'):t('Нет локальной базы')}</div>
        <small>{t("Локальная панель · 127.0.0.1")}<br/>{t("Восемь стран · ручной запуск")}</small></div>
    </aside>
    <div className="content">
      <header className="topbar"><div className="crumbs">{t("Рабочее пространство")} <ChevronRight size={12} style={{verticalAlign:'middle'}}/>
        <b> {t(NAV.find(x=>x.id===view)?.label||'')}</b></div>
        <div className="top-actions"><span className="top-tag"><ShieldCheck size={14}/> {t("Только localhost")}</span>
          <span className="top-tag"><Bell size={14}/> {t("Данные:")} {date(summary?.last_observed)}</span>
          <button className="btn small" onClick={reload} title={t("Обновить")}><RefreshCw size={16}/></button>
          <div className="button-row" aria-label="Language"><button className={'btn small '+(language==='en'?'primary':'')} onClick={()=>{setLanguage('en');changeLanguage('en');if(chosenDoc&&selected)void selectDocument(selected.result.row.record_id,chosenDoc,'en')}} aria-pressed={language==='en'}>EN</button><button className={'btn small '+(language==='ru'?'primary':'')} onClick={()=>{setLanguage('ru');changeLanguage('ru');if(chosenDoc&&selected)void selectDocument(selected.result.row.record_id,chosenDoc,'ru')}} aria-pressed={language==='ru'}>RU</button></div></div></header>
      <main className="main">
        <Title name={pageTitle.title} description={pageTitle.desc}>
          {view==='dashboard' && <button className="btn primary" disabled={submitting||jobActive} onClick={()=>void startJob('collect')}><Play size={15}/> {t("Запустить сбор")}</button>}
          {(view==='tenders'||view==='plans') && <button className="btn" onClick={()=>window.open('/api/v1/exports/leads.csv?kind='+(view==='plans'?'plans':'tenders'),'_blank','noopener')}><ArrowDownToLine size={16}/> {t("Скачать CSV")}</button>}
        </Title>
        {error && <div className="error" role="alert"><CircleAlert size={15} style={{verticalAlign:'middle'}}/> {t(error)}</div>}
        {jobActive&&!selected&&<div className="note" role="status"><Loader2 className="loading-spinner" size={15} aria-hidden="true"/> {t("Локальная задача выполняется. Результаты обновляются автоматически.")} {jobs[0]?.collection_progress&&<span> · {jobs[0].collection_progress.finished}/{jobs[0].collection_progress.total} · {jobs[0].collection_progress.country||''} {jobs[0].collection_progress.source||jobs[0].stage}</span>}</div>}
        {jobs[0]&&!jobActive&&!selected&&<div className="note">{t("Последний запуск:")} {tag(jobs[0].status)} {t(jobs[0].message||'')}</div>}
        {missingDb && <div className="note">{t("SQLite ещё не создана в локальном каталоге. После запуска")} <code>scripts.tenderscout_sync</code> {t("и обновления страницы появятся реальные сохранённые записи. Интерфейс не подставляет демонстрационные тендеры.")}</div>}

        {view==='dashboard' && <>
          <div className="stats">
            <Stat label={t("Найденные тендеры")} value={summary?.tenders??'—'} note={t("Все статусы в SQLite")} icon={ListChecks}/>
            <Stat label={t("Будущие проекты")} value={summary?.planned_projects??'—'} note={t("Отдельная категория, не Active")} icon={BriefcaseBusiness} tone="blue"/>
            <div className="stat-link">
              <Stat label="Active" value={summary?.active_worklist??summary?.active??'—'}
                note="Подтверждённые и выбранные вручную" icon={CheckCircle2}/>
              <button type="button" aria-label="Active" onClick={()=>navigate('tenders','active')}/>
            </div>
            <Stat label={t("Ожидают проверки")} value={summary?.pending??'—'} note={t("Предмет закупки, сроки и источник; контакт необязателен")} icon={Clock3} tone="amber"/>
          </div>
          <div className="dashboard-grid">
            <div className="panel"><div className="panel-title"><div><h2>{t("География обнаружения")}</h2><p>{t("Количество записей по странам, не охват рынка")}</p></div><Globe2 size={18} color="#83aaa9"/></div>
              {Object.entries(COUNTRIES).map(([code,name])=>{
                const stats=summary?.countries?.[code];const total=(stats?.tenders||0)+(stats?.projects||0)
                const max=Math.max(1,...Object.values(summary?.countries||{}).map(s=>s.tenders+s.projects))
                return <div className="country-row" key={code}><strong>{t(name)}</strong><div className="bar-track">
                  <div className="bar-fill" style={{width:(total/max*100)+'%'}}/></div><span className="count numeric">{total}</span></div>
              })}
              <div className="quiet">{t("Полоса показывает число сохранённых записей, а не полноту поиска.")}</div>
              <form className="country-collection" onSubmit={event=>{
                event.preventDefault()
                if(collectionCountry&&!submitting&&!jobActive){
                  void startJob('collect',undefined,undefined,false,false,language,{country:collectionCountry,lookbackDays:collectionLookback})
                }
              }}>
                <label className="field"><span>{t("Сбор по одной стране")}</span>
                  <select value={collectionCountry} onChange={event=>{
                    const country=event.target.value
                    setCollectionCountry(country)
                    setCollectionLookback(country==='MX'?6:null)
                  }}>
                    <option value="">{t("Выберите страну")}</option>
                    {Object.entries(COUNTRIES).map(([code,name])=><option key={code} value={code}>{t(name)}</option>)}
                  </select>
                </label>
                <label className="field"><span>{t("Период публикации")}</span>
                  <select value={collectionLookback??''} onChange={event=>setCollectionLookback(Number(event.target.value)||null)}>
                    <option value="">{t("Стандартный период")}</option>
                    <option value="2">{t("Последние 3 дня")}</option>
                    <option value="6">{t("Последние 7 дней")}</option>
                    <option value="29">{t("Последние 30 дней")}</option>
                  </select>
                </label>
                <button type="submit" className="btn" disabled={!collectionCountry||submitting||jobActive}>
                  <Play size={15}/> {t("Запустить по стране")}
                </button>
              </form>
            </div>
            <div className="panel"><div className="panel-title"><div><h2>{t("Приоритеты в реестре")}</h2><p>{t("На основании текущих правил маршрутизации")}</p></div><Activity size={18} color="#83aaa9"/></div>
              <div className="split-list">
                {Object.entries(summary?.buckets||{}).sort((a,b)=>b[1]-a[1]).slice(0,9).map(([k,v])=>
                  <div className="split-item" key={k}><span className="title">{t(STATUS[k]||k)}</span>
                    <span className="pill blue numeric">{v}</span></div>)}
                {!Object.keys(summary?.buckets||{}).length && <Placeholder heading={t("Пока нет записей")} description={t("Сначала выполните загрузку или онлайн-сбор.")}/>}
              </div>
            </div>
          </div>
          <div className="panel"><div className="panel-title"><div><h2>{t("Контроль качества данных")}</h2><p>{t("Верификация важнее количества срабатываний")}</p></div><ShieldCheck size={18} color="#009b8a"/></div>
            <div className="stats" style={{marginBottom:0,gridTemplateColumns:'repeat(3,minmax(0,1fr))'}}>
              <Stat label={t("Опубликованные возможности")} value={summary?.published_opportunities??'—'} note={t("Подходящие или смежные закупки с официальной будущей датой; поправки уточняются")} icon={CalendarClock}/>
              <Stat label={t("Проверенные контакты")} value={summary?.with_verified_contact??'—'} note={t("Только источники с evidence")} icon={FileCheck2} tone="purple"/>
              <Stat label={t("История CollectorRun")} value={summary?.source_runs??'—'} note={t("Записи наблюдений в SQLite")} icon={History} tone="blue"/>
            </div><div className="note">{t(summary?.notice||'Неподтверждённые сроки и исторические записи не являются текущими закупками.')}</div>
          </div>
        </>}

        {(view==='tenders'||view==='plans'||view==='shortlist') && <>
          {listFilters}
          {page?dataTable(page.items,view==='plans'):<div className="loading"><Loader2 className="loading-spinner" size={16} aria-hidden="true"/> {t("Загрузка реестра...")}</div>}
          {listPagination}
        </>}

        {view==='documents' && <>
          <div className="note">{t("Документы привязаны к карточке тендера или проекта. Для подтверждения сведений используйте оригинал.")}</div>
          {page?dataTable(page.items,false):<div className="loading">{t("Загрузка...")}</div>}
          {listPagination}
        </>}

        {view==='sources' && <>
          <div className="stats"><Stat label={t("Страны")} value={8} note={t("Источники в действующем backend")} icon={Globe2}/>
            <Stat label={t("Сохранённые запуски")} value={summary?.source_runs??'—'} note={t("Из основной SQLite")} icon={History} tone="blue"/>
            <Stat label={t("Выполненные задачи UI")} value={jobs.length} note={t("Локальная история задач")} icon={Play} tone="purple"/>
            <Stat label={t("Подтверждённые Active")} value={summary?.active??'—'} note={t("Нельзя вывести из количества ответов API")} icon={ShieldCheck}/></div>
          <div className="source-grid">{sources.map(s=><article className="source-card" key={s.code}>
            <div className="panel-title" style={{marginBottom:8}}><h3>{t(COUNTRIES[s.code]||s.name)}</h3><span className="pill">{s.code}</span></div>
            <p>{t("Реализованные источники")}</p><div className="source-list">{s.sources.map(a=><span key={a}>{a}</span>)}
              {s.planning&&<span>{s.planning} {t("· планирование")}</span>}
              {s.planning_extra&&<span>{s.planning_extra} {t("· проекты WB")}</span>}</div>
            <div className="quiet">{s.latest.some(x=>x)?t('Есть сохранённые наблюдения'):t('Ещё нет записанных запусков')}</div>
            {s.code==='US'&&<div className="quiet">{t(keys.SAM_API_KEY?'Ключ SAM.gov доступен':'Ключ SAM.gov не найден в локальном .env')}</div>}
            {s.latest.map(x=>x&&<div className="split-item" key={x.source_id}><span className="tiny">
                {x.source_id==='us_sam'?'SAM.gov':x.source_id} · {date(x.checked_at)}
                {x.metrics?.records_seen!==undefined&&<><br/>{t('Проверено записей')}: {x.metrics.records_seen} · {t(x.source_id==='us_sam'?'Кандидаты':'Подошло')}: {x.metrics.future_project_candidates??x.metrics.records_emitted??'—'}</>}
                {x.source_id==='us_sam'&&x.report_error&&<><br/>{t(STATUS[x.report_error]||x.report_error)}</>}
                {x.source_id==='us_sam'&&x.errors?.some(error=>typeof error==='object'&&error!==null&&'error_code' in error&&error.error_code==='http_429')&&
                  <><br/>{t('SAM.gov ограничил запросы (HTTP 429)')}</>}
              </span>
              {tag(x.run_status||x.status)}</div>)}
          </article>)}</div>
        </>}

        {view==='agent' && <div className="job-panel">
          <div className="panel"><div className="panel-title"><div><h2>{language==='en'?'Automatic collection':'Автоматический сбор'}</h2><p>{language==='en'?'All eight countries · bounded deep discovery':'Все восемь стран · расширенный поиск'}</p></div><Radar size={18} color="#009b8a"/></div>
            <p className="quiet">{language==='en'?'15 pages per standard source, up to 20 for priority sources. 60-day lookback, future projects and automatic daily SAM query batches. No paid AI calls.':'15 страниц на обычный источник, до 20 на приоритетный. Поиск за 60 дней, будущие проекты и автоматические дневные пакеты SAM. Без платных AI-вызовов.'}</p>
            <button className="btn primary" disabled={submitting||jobActive} onClick={()=>void startJob('collect')}><Play size={15}/> {t("Запустить сбор")}</button>
            <div className="note">{language==='en'?'Actual coverage depends on access, time limits, and quotas. A repeated automatic run on the same UTC day skips SAM.':'Фактический охват зависит от доступа, времени и квот. Повторный автоматический запуск в те же сутки UTC пропускает SAM.'}</div>
            <button className="btn small" onClick={()=>setManualCollection(v=>!v)}>{language==='en'?'Advanced settings':'Расширенные настройки'}</button>
            {manualCollection&&<><div className="check-grid">{Object.entries(COUNTRIES).map(([code,name])=><label className="check" key={code}>
              <input type="checkbox" checked={selectedCountries.includes(code)} onChange={e=>
                setSelectedCountries(old=>e.target.checked?[...old,code]:old.filter(v=>v!==code))}/>{t(name)}</label>)}</div>
            <div className="actions-settings"><label>{t("Страниц на источник")}<input type="number" min="1" max="20" value={maxPages}
              onChange={e=>setMaxPages(Math.min(20,Math.max(1,Number(e.target.value)||1)))}/></label>
              <label>{t("Первый SAM-запрос")}<input type="number" min="0" max="100" value={samScopeStart}
                onChange={e=>setSamScopeStart(Math.min(100,Math.max(0,Number(e.target.value)||0)))}/></label>
              <label>{t("Число SAM-запросов")}<input type="number" min="1" max="5" value={samScopeCount}
                onChange={e=>setSamScopeCount(Math.min(5,Math.max(1,Number(e.target.value)||1)))}/></label>
              <label className="check" style={{marginTop:18}}><input type="checkbox" checked={withPlans}
                onChange={e=>setWithPlans(e.target.checked)}/> {t("Включить проекты")}</label></div>
            <button className="btn primary" disabled={submitting||jobActive||selectedCountries.length===0}
              onClick={()=>startJob('collect',undefined,undefined,false,false,language,'manual')}><Play size={15}/> {t("Запустить поиск")}</button>
            <div className="note">{t("SAM.gov использует ключ только на backend и ограниченную квоту. Меняйте первый SAM-запрос (0, 3, 6 и т.д.) для постепенного покрытия всех тематических запросов. Каждый запуск не гарантирует национальное покрытие. Платные LLM-вызовы отключены.")}</div></>}
          </div>
          <div className="panel"><div className="panel-title"><div><h2>{t("AI Tools и обработка")}</h2><p>{t("Нативная оркестрация и независимая проверка")}</p></div><Sparkles size={19} color="#009b8a"/></div>
            <p className="quiet" style={{lineHeight:1.9}}>{t("Существующий TenderTools исследует локально доступные данные, проверяет контакты, сроки и релевантность, сохраняя результаты как отдельные research-записи. Предложения AI не меняют Active автоматически.")}</p>
            <div className="split-list">{['inspect_tender','inspect_document','extract_image_text','translate_and_extract',
            'verify_status_and_deadline','search_official_contact','assess_commercial_relevance','browse_official_source'].map(name=>
              <div className="split-item" key={name}><span className="title">{name}</span><span className="pill green">{t("Подключён в backend")}</span></div>)}</div>
<div className="note">{t("Общий локальный резерв:")} {"$"+(budget?.reserved_usd||0).toFixed(4)} / {"$"+(budget?.limit_usd??5).toFixed(2)}. {t("Оценка токенов:")} {"$"+(budget?.estimated_standard_usd||0).toFixed(6)}{t(". Новый запуск не сбрасывает лимит.")} {budget?.stop_reason&&t("Платный режим остановлен защитой бюджета.")}</div>
<div className="footer-note">{t("Ключи только в локальном .env: SAM")} {keys.SAM_API_KEY?"✓":"—"}, OpenAI {keys.OPENAI_API_KEY?"✓":"—"}, OpenRouter {keys.OPENROUTER_API_KEY?"✓":"—"}. {t("До $0,05 на закупку.")}</div>
            <button className="btn small" disabled={checkingRouter} onClick={()=>void checkOpenRouter()}>{t('Проверить OpenRouter')}</button>
            {routerCheck&&<p className="quiet" role="status">{t(openRouterStatus||'Тестовый перевод не выполнен.')} {routerCheck.model||routerCheck.status}</p>}
          </div>
        </div>}

        {view==='runs' && <>
          <div className="panel" style={{marginBottom:20}}><div className="panel-title"><h2>{t("Задачи интерфейса")}</h2>
            <button className="btn small" onClick={reload}><RefreshCw size={13}/> {t("Обновить")}</button></div>
            <div className="run-list">{jobs.length?jobs.map(j=><div className="run-item" key={j.id}>
              <div><strong>{j.action==='collect'?t('Сбор тендеров'):j.action==='prepare_document'?t('Проверка сроков и документов'):j.action.startsWith('translate_document_')?t('Перевод документа'):j.action==='research_paid'?'OpenAI Orchestrator':j.action==='research_free'?'OpenRouter Orchestrator':t('Локальные AI Tools')} · {(j.countries||[]).join(', ')||t('исследование')}</strong>
                <p>{date(j.created_at)} · #{j.id.slice(0,9)} {j.message&&'· '+t(j.message)}</p></div>
              {tag(j.status)}</div>):<Placeholder heading={t("Нет локальных задач")} description={t("Запуски из интерфейса появятся здесь.")}/>}</div>
          </div>
          <div className="panel"><div className="panel-title"><h2>{t("История CollectorRun")}</h2><span className="quiet">{runs.length} {t("последних")}</span></div>
            <div className="run-list">{runs.length?runs.map(r=><div className="run-item" key={r.run_id}>
              <div><strong>{r.source_id}</strong><p>{date(r.seen_at)} · {(r.metrics?.records_emitted??0)} {t("записей ·")} {r.country||'—'}
                {' '} · {r.errors?.length||0} {t("ошибок")}</p></div>{tag(r.status)}</div>):
              <Placeholder heading={t("В SQLite пока нет запусков")} description={t("После контролируемого сбора история будет сохранена.")}/>}</div>
          </div>
        </>}

        {view==='export' && <div className="source-grid">
          {([{kind:'tenders',name:t('Реестр тендеров'),desc:t('Сохраняет Pending, Active, History и другие категории.')},
             {kind:'plans',name:t('Будущие проекты'),desc:t('Отдельная выборка предложений на стадии планирования.')}] as const).map(x=>
            <div className="panel" key={x.kind}><div className="panel-title"><h2>{x.name}</h2><HardDriveDownload size={18} color="#009b8a"/></div>
              <p className="quiet" style={{lineHeight:1.8}}>{x.desc} {t("CSV в UTF-8 с безопасным экранированием формул таблиц.")}</p>
              <a className="btn primary" href={'/api/v1/exports/leads.csv?kind='+x.kind} download>
                <ArrowDownToLine size={16}/> {t("Скачать CSV")}</a></div>)}
        </div>}
        <p className="footer-note"><Settings2 size={13} style={{verticalAlign:'middle'}}/> {t("TenderScout AI — локальная операционная панель. Показаны реальные данные сохранённой SQLite; результаты внешних источников зависят от доступа, квот и даты проверки.")}</p>
      </main>
    </div>

    {selected&&<div className="detail-overlay" onMouseDown={e=>{if(e.target===e.currentTarget)closeDetail()}}>
      <section className="detail" role="dialog" aria-modal="true" aria-label={t("Карточка записи")}>
        <div className="detail-head"><div><span className="eyebrow">{selected.result.row.source_id||'TENDERSCOUT'} {t("/ РЕЕСТР")}</span>
          <h2 style={{fontSize:showOriginal?"1.05rem":undefined,overflowWrap:"anywhere"}}>{(!showOriginal&&selectedDisplay?.title_ru)||((showOriginal||isSelectedProject)&&selected.result.row.title_original)||t("Сведения о закупке")}</h2></div>
          <button className="btn small" style={{alignSelf:"flex-start",flexShrink:0}} aria-label={t("Закрыть карточку")} onClick={closeDetail}><X size={17}/></button></div>
        <div className="detail-body">
          {detailWarning&&<div className="note" role="alert">{t(detailWarning)}</div>}
          <div className="button-row">{tag(selected.result.row.sales_status||selected.result.row.pipeline_bucket,selected.result.row.central_decision)}
            <span className="pill">{t(COUNTRIES[selected.result.row.country||'']||selected.result.row.country||'—')}</span></div>
          <div className="detail-section"><h3>{t("Основные сведения")}</h3>
            {(cardNotice||detailLoading||cardRunning)&&<div className="note" role="status">{lastCardJob&&["queued","running"].includes(lastCardJob.status)?<Loader2 className="loading-spinner" size={15} aria-hidden="true"/>:null} {lastCardJob&&["queued","running"].includes(lastCardJob.status)?({official_source:t('Проверяем официальный источник…'),document_download:t('Получаем документы…'),document_extraction:t('Извлекаем текст документов…'),card_translation:t('Переводим карточку…'),official_research:t('AI исследует закупку и официальные страницы…'),temporal_reasoning:t('AI определяет сроки и этапы закупки…'),technical_analysis:t('AI извлекает технические требования…'),document_translation:t('Готовим и переводим документы…')} as Record<string,string>)[lastCardJob.stage||'']||t("Проверка закупки…"):t(cardNotice||"Загрузка карточки…")}</div>}
            <div className="button-row"><button className="btn small" onClick={()=>setShowOriginal(x=>!x)}>{showOriginal?(language==="en"?"English":t("Русский")):t("Оригинал")}</button>
              {(isSelectedTender||isSelectedProject)&&<button className="btn small" disabled={jobActive||submitting}
                onClick={()=>void startJob('prepare_document',selected.result.row.record_id,undefined,isSelectedProject)}>
                <RefreshCw size={14}/> {t("Обновить карточку")}</button>}
              {['tender','planned_project'].includes(selected.result.row.record_type)&&<>
                <button className="btn small" disabled={savingSelection.has(selected.result.row.record_id)} aria-pressed={!!selected.result.row.shortlisted} onClick={()=>void toggleShortlist(selected.result.row)}><Heart size={14} fill={selected.result.row.shortlisted?'currentColor':'none'} aria-hidden="true"/>{selected.result.row.shortlisted?t('Убрать из отобранных'):t('Добавить в отобранные')}</button>
                <button className="btn small" disabled={!keys.OPENAI_API_KEY||jobActive||submitting||!budget||!!budget.stop_reason||budget.remaining_reserved_budget_usd<=0}
                  onClick={()=>{const r=selected.result.row;setCardNotice(t('Обновляем сведения…'));void startJob('card_paid',r.record_id,undefined,r.record_type==='planned_project',true)}}><Sparkles size={14}/> {t('Анализ OpenAI')}</button>
              </>}
            </div>
            {keys.OPENAI_API_KEY&&(isSelectedTender||isSelectedProject)&&<label className="check card-auto-openai"><input type="checkbox" checked={cardAutoOpenAI} onChange={e=>toggleAutomaticOpenAI(e.target.checked)}/> {t('Автоанализ OpenAI после обработки документов')}</label>}
            {!selectedDisplay&&!showOriginal&&!isSelectedProject&&<p className="quiet">{t(language==='en'?'Английский обзор пока не готов.':'Русский обзор пока не готов.')}</p>}
            {translationFailed&&needsTranslation&&!cardRunning&&<p className="quiet">{t('Сервис перевода не завершил работу. Обновление карточки продолжит перевод с сохранённого места.')}</p>}
            {!showOriginal&&selectedDisplay?.summary_ru&&documentOverviewCurrent&&<><h3>{t("AI-резюме")}</h3><p>{selectedDisplay.summary_ru}</p></>}
            <CommercialRelevance row={selected.result.row} docs={selected.docs} language={language}
              sourceUrl={selectedOfficialUrl} showOriginal={showOriginal}/>
            <div className="detail-meta">
              <div><div className="meta-label">{t(isSelectedProject?'Организация проекта':'Заказчик')}</div><div className="meta-value">{selected.result.row.buyer||t('Не указан')}</div></div>
              <div><div className="meta-label">{t(isSelectedProject?'Плановый срок реализации':'Срок подачи')}</div><div className="meta-value">
                {isSelectedProject?(selected.result.row.planned_completion_text||t('Не указан')):
                  date(submissionDate)} {selected.result.row.deadline_display_time||officialDeadline?.deadline_time_proposed||''}
                {isSelectedProject&&<div className="tiny">{t('Закупка не опубликована')}</div>}
                {!selected.result.row.bid_deadline&&!selected.result.row.deadline_display_date&&officialDeadline&&<div className="tiny">{t("Из документа · требует проверки актуальности")}</div>}
                {!submissionDate&&uploadedDeadline&&<div className="tiny">
                  <a href={uploadedDeadline.source_url} target="_blank" rel="noreferrer">{t('Дата в загруженном файле')}</a>
                  {' · '+date(uploadedDeadline.deadline_date_proposed)}{uploadedDeadline.deadline_time_proposed?' '+uploadedDeadline.deadline_time_proposed:''}
                  {' · '+t('Страница')+' '+uploadedDeadline.page+' · '+t('Требует проверки')}
                </div>}
                {!submissionDate&&selected.docs?.uploaded_deadline_conflicting&&<div className="tiny">{t('В загруженных файлах найдены разные даты подачи.')}</div>}
                {!submissionDate&&calendarReference&&<div className="tiny">
                  {t('Документ отсылает к календарю SEACE.')} <a href={calendarReference.source_url} target="_blank" rel="noreferrer">
                    {t('Оригинальный документ')} · {t('Страница')} {calendarReference.page}
                  </a>
                  <details><summary>{t('Цитата из оригинала')}</summary><p>{calendarReference.original_excerpt}</p></details>
                </div>}</div></div>
              {selected.docs?.document_schedule?.next_event&&<div><div className="meta-label">{t("Ближайший известный этап")}</div><div className="meta-value">{date(selected.docs.document_schedule.next_event.deadline_date_proposed)} {selected.docs.document_schedule.next_event.deadline_time_proposed||''}</div><div className="tiny">{t("Не обязательно срок подачи предложений")}</div></div>}
              <div><div className="meta-label">{t("Официальный источник")}</div><div className="meta-value">
                {selectedOfficialUrl?<a href={selectedOfficialUrl} target="_blank" rel="noreferrer">
                  {t(isSelectedProject?'Открыть официальный план':'Открыть закупку')} <ExternalLink size={12}/></a>:t('Ссылка недоступна')}</div>
                {selected.result.row.official_reference&&<div className="tiny">{t('Номер закупки')} · {selected.result.row.official_reference}</div>}
                {selected.result.row.official_source_url&&selected.result.row.official_source_url!==selectedOfficialUrl&&
                  <div className="tiny"><a href={selected.result.row.official_source_url} target="_blank" rel="noreferrer">{t('Реестр, где найдена закупка')}</a></div>}
                {selected.result.source_details?.url&&selected.result.source_details.url!==selectedOfficialUrl&&
                  selected.result.source_details.url!==selected.result.row.official_source_url&&
                  <div className="tiny"><a href={selected.result.source_details.url} target="_blank" rel="noreferrer">{t('Оригинал данных закупки')}</a></div>}
              </div>
              <div><div className="meta-label">{t("Последнее наблюдение")}</div>
                <div className="meta-value">{date(selected.result.row.last_seen)}</div></div>
            </div>
            {!showOriginal&&originalDescription&&!translatedDescription&&<p className="quiet" style={{marginTop:17}}>{t('Перевод описания пока недоступен. Показан оригинал.')}</p>}
            {!showOriginal&&!useDocumentDescription&&translatedNotice?.method==='structured_summary'&&<p className="quiet" style={{marginTop:17}}>{t('Разбор исходного объявления')}</p>}
            <p className="meta-value" style={{marginTop:17}}>{(!showOriginal&&translatedDescription)||originalDescription||t('Дополнительное описание отсутствует.')}</p>
            {selected.result.row.sales_reason&&showOriginal&&<div className="note">{selected.result.row.sales_reason}</div>}
            <div className="detail-section"><h3>{t(isSelectedProject?'Контакты проекта':'Контакты закупки')}</h3>
              {procurementContacts.length ? procurementContacts.map((c,i)=>
                <div className="doc-row" key={i}><BookOpen size={17} color="#08a08e"/><div className="grow">
                  <div className="meta-value">{[c.name,c.email,c.phone].filter(Boolean).join(' · ')}</div>
                  {c.role&&<div className="tiny">{c.role}</div>}
                  <span className={'pill '+(c.verified?'green':'amber')}>{c.verified?t('Проверен по источнику'):t('Требует проверки')}</span>
                  {c.evidence_url&&<div className="tiny"><a href={c.evidence_url} target="_blank" rel="noreferrer">{t(c.manual_upload?'Загружено вручную':'Источник контакта')}</a>
                    {c.evidence_location?' · '+c.evidence_location:c.page?' · '+t('Страница')+' '+c.page:''}{c.method==='ocr'?' · OCR':''}</div>}
                  {c.original_excerpt&&<details><summary>{t('Цитата из оригинала')}</summary><p>{c.original_excerpt}</p></details>}</div></div>)
              :<p className="quiet">{t(isSelectedProject?'Контакты проекта в источниках пока не найдены.':'Рабочий контакт закупки пока не найден.')}</p>}
            </div>
            {!!rowPresentation?.project_milestones?.length&&<div className="detail-section"><h3>{t('Плановые даты из документов')}</h3>
              {rowPresentation.project_milestones.map((milestone,i)=><div className="doc-row" key={i}><div className="grow">
                <strong>{milestone.value}</strong>{milestone.manual_upload&&<div className="tiny">{t('Дата из загруженного файла · требует проверки')}</div>}
                <details><summary>{t('Оригинальная цитата · стр.')} {milestone.page}</summary><p>{milestone.quote}</p>
                  <a href={milestone.url||selectedDocumentBase+milestone.sha256+'/original'} target="_blank" rel="noreferrer">{t('Оригинальный документ')}</a>
                </details></div></div>)}</div>}
            {!showOriginal&&technicalAnalysis&&<div className="detail-section"><h3>{t("Технический анализ документов")}</h3>
              <p className="quiet">{t("Прочитано страниц:")} {technicalAnalysis.coverage.pages_readable} {t("из")} {technicalAnalysis.coverage.pages_total}{t(". Проанализировано фрагментов:")} {technicalAnalysis.coverage.passages_analyzed}. {technicalAnalysis.coverage.limited_coverage?t('Анализ ограничен выбранными фрагментами.'):''}</p>
              {technicalAnalysis.findings.map((f,i)=>{
                const translation=f.category==='contact'?f.value_ru:snippetTranslations?.[f.quote]?.[language]
                return <div className="doc-row" key={i}><div className="grow"><strong>{({technical:t('Технические параметры'),product:t('Продукция'),quantity:t('Количество'),standard:t('Стандарты'),supplier:t('Условия поставщика'),budget:t('Бюджет'),schedule:t('Сроки'),risk:t('Риски'),amendment:t('Изменения'),contact:t('Контакт из документа')} as Record<string,string>)[f.category]||t('Требование')}</strong>
                {translation?<p>{translation}</p>:<p className="quiet">{t(cardRunning?'Готовим перевод фрагмента…':'Перевод фрагмента пока недоступен.')}</p>}
                <details><summary>{t("Оригинальная цитата · стр.")} {f.page}</summary><p>{f.quote}</p>
                {f.manual_upload&&f.sha256?<a href={selectedDocumentBase+f.sha256+'/original'} download>{t('Загружено вручную')} · {t('Скачать оригинал')}</a>:
                  f.url&&<a href={f.url} target="_blank" rel="noreferrer">{t("Оригинальный документ")}</a>}</details></div></div>
              })}
              {!technicalAnalysis.findings.length&&<p className="quiet">{t("Подтверждённые цитатами технические сведения пока не найдены.")}</p>}
              <p className="quiet">{t("Интерпретация AI требует проверки; каталог продукции не подключён.")}</p></div>}
            {selected.result.row.record_type==="tender"&&<div className="note">{selected.result.row.deadline_current_verified?t("Актуальный срок подачи подтверждён."):selected.result.row.bid_deadline||selected.result.row.deadline_display_date||selected.docs?.document_schedule?.candidate?t("Дата подачи найдена; возможные последующие изменения не подтверждены."):selected.result.row.deadline_last_review_at?t("Не удалось подтвердить срок подачи."):t("Актуальность срока ещё не проверена.")}</div>}
            {selected.result.row.deadline_last_review_at&&selected.result.row.sales_status!=='active'&&
              selected.result.row.deadline_current_reason==='amendment_coverage_unproven'&&
              <p className="quiet">{t("Источник доступен. Не удалось проверить полный список изменений закупки.")}</p>}
            {!!selected.docs?.document_schedule?.observations.length&&<div className="detail-section"><h3>{t("Даты из оригинальных документов")}</h3>
              {selected.docs.document_schedule.conflicting&&<p className="quiet">{t("Найдено несколько возможных сроков; необходима сверка изменений.")}</p>}
              {selected.docs.document_schedule.observations.map((d,i)=><div className="doc-row" key={i}><div className="grow"><strong>{({submission:t('Дата подачи предложений'),extended_submission:t('Продлённая подача'),registration:t('Регистрация'),registration_start:t('Начало регистрации'),registration_end:t('Окончание регистрации'),documents_end:t('Получение документации'),document_availability:t('Получение документации'),physical_documents:t('Приём физических документов'),clarifications_end:t('Окончание запросов'),validity:t('Срок действия предложения'),publication:t('Публикация'),opening:t('Вскрытие предложений'),completion:t('Завершение работ'),clarifications:t('Разъяснения'),award:t('Присуждение'),submission_start:t('Начало подачи')} as Record<string,string>)[d.date_type]||t('Этап закупки')} · {d.calendar_days&&!d.deadline_date_proposed?d.calendar_days+t(' календарных дней'):date(d.deadline_date_proposed)}{d.deadline_time_proposed?' '+d.deadline_time_proposed:''}</strong><div className="tiny">{d.method==='ocr'?t('Распознано OCR'):d.method==='original_description'?t('Из оригинального описания'):d.method==='source_excerpt'?t('Из официального источника'):t('Извлечено из PDF')}{d.page>0?t(' · стр. ')+d.page:''}{d.calculated?t(' · расчёт по указанному условию'):''}{d.timezone_proposed==='unconfirmed'?t(' · часовой пояс не указан'):''}</div><details><summary>{t("Цитата из оригинала")}</summary><p>{d.original_excerpt}</p><a href={d.source_url} target="_blank" rel="noreferrer">{t("Официальный документ")}</a></details></div></div>)}
              <p className="quiet">{t("Даты из документа не подтверждают отсутствие последующих изменений.")}</p></div>}

          </div>
          <div className="detail-section"><h3>{t("Документы и перевод")}</h3>
            {(isSelectedTender||isSelectedProject)&&<>
              <input ref={uploadInput} type="file" hidden multiple aria-label={t('Выбрать файлы')}
                accept=".pdf,.doc,.docx,.xls,.xlsx,.zip,.png,.jpg,.jpeg,.webp"
                onChange={event=>{
                  const files=Array.from(event.currentTarget.files||[])
                  event.currentTarget.value=''
                  void uploadDocuments(selected.result.row.record_id,files)
                }}/>
              <div className={'upload-zone'+(draggingFiles?' upload-zone-active':'')} role="group" aria-label={t('Перетащить документы')}
                onDragOver={event=>{event.preventDefault();if(!jobActive&&!submitting)setDraggingFiles(true)}}
                onDragLeave={event=>{if(!(event.relatedTarget instanceof Node&&event.currentTarget.contains(event.relatedTarget)))setDraggingFiles(false)}}
                onDrop={event=>{event.preventDefault();setDraggingFiles(false);void uploadDocuments(selected.result.row.record_id,Array.from(event.dataTransfer.files))}}>
                <button className="btn small" disabled={jobActive||submitting} onClick={()=>uploadInput.current?.click()}><Upload size={16}/> {t('Загрузить файлы')}</button>
                <span className="quiet">{t('Перетащите сюда до 6 файлов. PDF, Word, Excel, ZIP или изображения до 20 МБ каждый.')}</span>
              </div>
            </>}
            {ocrLabel&&<div className="note" role="status">{t(ocrLabel)}</div>}
            {['access_restricted','robots_disallow_or_unavailable'].includes(selected.result.source_details?.error||'')&&
              <p className="quiet">{t('Официальный сайт ограничил автоматический доступ. Откройте закупку на сайте источника.')}</p>}
            {selected.result.source_details?.documents_error&&
              <p className="quiet">{t('Не удалось получить список вложений из PNCP.')} {selected.result.source_details.documents_error}</p>}
            {officialDocuments.map((d,i)=><div className="doc-row" key={i}>
              <FileText size={19} color="#078c81"/><div className="grow">
                <div className="meta-value">{d.title||t('Документ')} · {d.kind||'other'}</div>
                {d.url?<a href={d.url} target="_blank" rel="noreferrer">{t("Открыть оригинал на сайте")} <ExternalLink size={12}/></a>:
                <span className="quiet">{t("Ссылка не подтверждена")}</span>}
                {d.download_error&&<div className="quiet">{t(({
                  access_restricted:'Сайт ограничил доступ к файлу.',
                  robots_disallow_or_unavailable:'Не удалось проверить правила доступа сайта.',
                  attachment_page_without_file:'Сайт вернул страницу вместо файла.',
                  http_503:'Сайт временно недоступен.',
                } as Record<string,string>)[d.download_error]||'Не удалось скачать вложение.')}</div>}</div></div>)}
            {(selected.docs?.local_prepared||[]).map(d=><div key={d.sha256}>
              <div className="doc-row"><FileCheck2 size={19} color="#078c81"/><div className="grow">
                {d.uploaded_filename&&<div className="meta-value">{d.uploaded_filename} · {t('Загружено вручную')}</div>}
                <div className="meta-value">{(language==="en"?"Local ":"Локальный ")+(d.format||"pdf").toUpperCase()} · {d.pages||0} {d.format&&d.format!=="pdf"?(language==="en"?"sections ·":"разделов ·"):t("стр. ·")} {d.languages||t('язык не указан')}</div>
                <span className="quiet">{d.extraction_complete?t('Текст извлечён'):t('Извлечение текста не завершено')}{!d.extraction_complete&&d.pages_processed!==undefined?` (${d.pages_processed}/${d.pages})`:''} · {d.ocr_pages?`OCR ${d.ocr_pages_complete||0}/${d.ocr_pages}`:d.ocr_pages===0?t('OCR не требовался'):t('Метод не указан')} · {(language==='en'?d.translation_status_en:d.translation_status)==='completed_unverified'?t('Перевод готов'):(language==='en'?d.translation_en:d.translation_ru)?t('Перевод частичный'):t('Перевод не готов')}</span>
                {d.source_url&&<div className="tiny"><a href={d.source_url} target="_blank" rel="noreferrer">{t('Официальный документ')}</a></div>}</div>
                <button className="btn small" onClick={()=>selectDocument(selected.result.row.record_id,d.sha256,language)}>
                  {t('Читать')} <ChevronRight size={13}/></button></div>
              {chosenDoc===d.sha256 && <>
                <div className="button-row" style={{margin:'13px 0'}}>
                  {(['ru','en','original'] as const).map(lang=><button key={lang}
                    className={'btn small '+(documentLanguage===lang?'primary':'')}
                    onClick={()=>selectDocument(selected.result.row.record_id,d.sha256,lang)}>
                    {lang==='ru'?t('Русский'):lang==='en'?'English':t('OCR оригинала')}</button>)}
                </div>
                {documentLanguage!=='original'&&d.has_extracted_text&&readingStatus!=='completed_unverified'&&
                  <div className="button-row" style={{margin:'13px 0'}}>
                    {freeTranslation&&<button className="btn small" disabled={jobActive||submitting}
                      onClick={()=>void startJob('translate_document_free',selected.result.row.record_id,d.sha256,isSelectedProject,false,documentLanguage)}>
                      {t('Перевести страницы документа')}</button>}
                    {keys.OPENAI_API_KEY&&<button className="btn small" disabled={jobActive||submitting||!!budget?.stop_reason||budget?.remaining_reserved_budget_usd===0}
                      onClick={()=>void startJob('translate_document_paid',selected.result.row.record_id,d.sha256,isSelectedProject,false,documentLanguage)}>
                      {t('Перевести документ через OpenAI')}</button>}
                    {!freeTranslation&&!keys.OPENAI_API_KEY&&<p className="quiet">{t('Для перевода документа настройте OpenRouter или OpenAI.')}</p>}
                  </div>}
                {d.has_extracted_text===false&&<p className="quiet">{t('Текст не извлечён. Откройте оригинал или повторите проверку документов.')}</p>}
                {d.issues?.some(issue=>issue.reason==='antiword_not_installed')&&
                  <p className="quiet">{t('Для старых файлов DOC нужен antiword.')}</p>}
                {d.issues?.some(issue=>['ocr_unavailable','ocr_failed_or_language_unavailable','ocr_language_unavailable','tesseract_not_installed'].includes(issue.reason||''))&&
                  <p className="quiet">{t('Проверьте Tesseract и установленные языки OCR.')} {d.languages}</p>}
                <div className="note">{t("Машинный перевод не является источником официальных фактов. Сверяйте с PDF.")}</div>
                {documentLanguage!=='original'&&documentText&&<p className="quiet">
                  {t('Полностью переведено страниц:')} {documentText.data.pages.filter(page=>page.status==='translated').length} {t('из')} {d.pages}
                </p>}
                {documentLanguage!=='original'&&documentText?.data.interrupted_by_error&&<p className="quiet">
                  {t(({
                    provider_http_429:'Провайдер временно ограничил запросы. Переведённые страницы сохранены.',
                    paid_tender_budget_exhausted:'Лимит OpenAI для этой закупки исчерпан. Переведённые страницы сохранены.',
                    paid_budget_exhausted:'Общий лимит OpenAI исчерпан. Переведённые страницы сохранены.',
                    wrong_translation_language:'Провайдер вернул текст на исходном языке. Доступно продолжение другим провайдером.',
                  } as Record<string,string>)[documentText.data.interrupted_by_error]||'Перевод документа прервался. Готовые части сохранены.')}
                </p>}
                <div className="reader">{documentLanguage==='original'&&(!d.format||d.format==='pdf')&&<iframe title={t("Оригинальный документ")}
                  src={selectedDocumentBase+d.sha256+'/original'} />}
                  {documentLanguage==='original'&&(d.uploaded_filename||d.format&&d.format!=='pdf')&&<a href={selectedDocumentBase+d.sha256+'/original'} download={d.uploaded_filename||true}>{t('Скачать оригинал')}</a>}
                  <div className="reader-text">{documentText?documentText.data.pages.map((p,i)=>
                    <div key={i}><h4>{p.locator||t("Страница")+" "+p.page} · {p.status||p.method||t('текст')}</h4>
                      {documentLanguage!=='original'&&!p.translation&&p.original&&<span className="quiet">{t('Исходный текст')}</span>}
                      <p>{(documentLanguage==='original'?p.text:p.translation||p.original)||t('Текст страницы недоступен.')}</p>
                      {documentLanguage!=='original'&&p.translation&&p.original&&p.status!=='translated'&&
                        <details><summary>{t('Оригинал всей страницы')}</summary><p>{p.original}</p></details>}</div>)
                    :<p>{documentLanguage==='ru'?t('Русский перевод ещё не готов. Выберите оригинал, если он нужен до завершения обработки.'):t('Текст загружается или пока не подготовлен.')}</p>}</div></div>
              </>}
            </div>)}
            {!selected.docs?.official_documents.length&&!selected.docs?.local_prepared.length&&
              <p className="quiet">{t(isSelectedProject&&selected.result.source_details?.error?'Не удалось проверить документы проекта.':
                isSelectedProject&&selected.docs&&!selected.docs.auto_prepare?'Опубликованные документы проекта не найдены.':'Подготовленных документов в локальном хранилище пока нет.')}</p>}
          </div>
          <div className="detail-section"><h3>{t("История проверок и доказательства")}</h3>
            <p className="quiet">{t("Исходных доказательств:")} {selected.result.evidence.length} {t("· AI-исследований:")} {selected.result.research.length}
              {' '} {t("· Ревизий:")} {selected.history?.observations?.length||0}</p>
            {(selected.history?.observations||[]).slice(0,7).map(x=><div className="split-item" key={x.revision}>
              <span className="meta-value">{date(x.observed_at)} · {x.revision.slice(0,12)}</span>
              {x.error?<span className="pill amber">{t("Есть замечания")}</span>:<span className="pill green">{t("Сохранена")}</span>}</div>)}
            {(selected.history?.deadline_reviews||[]).slice(0,6).map((r,i)=><div key={i} className="split-item">
              <span className="meta-value">{t("Проверка дедлайна ·")} {date(r.reviewed_at)}</span>
              <span className="pill blue">{String(r.outcome.decision||'reviewed')}</span></div>)}
          </div>
          <div className="footer-note">{t("Идентификатор:")} {selected.result.row.record_id}
            <p>{t("Результаты AI сохраняются отдельно. Central Active и проверки изменений документов контролируются существующими валидаторами.")}</p></div>
        </div>
      </section>
    </div>}
  </div>
}
