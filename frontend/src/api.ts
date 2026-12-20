import { t, locale } from './i18n'
export type TechnicalAnalysis={status:string;analysis_version?:number;documents?:string[];coverage:{pages_total:number;pages_readable:number;passages_analyzed:number;limited_coverage:boolean};findings:Array<{category:string;value_ru:string;quote:string;url:string|null;page:number;method?:string;sha256?:string;manual_upload?:boolean;original_only?:boolean}>;catalog_match:string}
export type RelevanceEvidence={level?:string;category?:string;page?:number;locator?:string;url?:string;sha256?:string;quote?:string;manual_upload?:boolean;translation_only?:boolean}
export type ProjectMilestone={value:string;quote:string;page:number;url?:string;sha256:string;manual_upload?:boolean}
export type PresentationRu={technical_analysis?:TechnicalAnalysis;title_ru:string;description_ru:string;summary_ru:string;relevance_ru:string;agent_attempted?:boolean;agent_status?:string;documents_complete?:boolean;document_workflow_version?:number;document_context_hash?:string;document_overview_hash?:string;
  project_milestones?:ProjectMilestone[];project_document_inputs?:string[];project_translatable_inputs?:string[];
  display_translations?:{version?:number;notice?:Partial<Record<'en'|'ru',{title?:string;description?:string;method?:string}>>;snippets?:Record<string,Partial<Record<'en'|'ru',string>>>};
  openai_document_attempt_hash?:string;openai_document_review_hash?:string;openai_document_review_status?:string;
  document_assessment?:RelevanceEvidence&{evidence?:RelevanceEvidence[];pages_readable?:number;pages_total?:number}}
export type PresentationEn={title_en:string;description_en:string;summary_en:string;relevance_en:string;technical_analysis?:Omit<TechnicalAnalysis,'findings'>&{findings:Array<Omit<TechnicalAnalysis['findings'][number],'value_ru'>&{value_en:string}>}}
export type ProcurementContact={email?:string;name?:string;phone?:string;verified?:boolean;role?:string;
  evidence_url?:string;evidence_location?:string;original_excerpt?:string;method?:string;page?:number;manual_upload?:boolean}
export type RecordRow = {
  presentation_ru?:PresentationRu; presentation_en?:PresentationEn; viewed_at?:string; shortlisted?:boolean; card_attempted?:boolean; card_paid_attempted?:boolean;
  record_id: string; record_type: string; country?: string; country_name?: string;
  title_original?: string; buyer?: string; description?: string; source_id?: string;
  official_url?: string; official_page_url?: string; direct_tender_url?: string; official_source_url?: string; official_reference?: string; pipeline_bucket?: string;
  central_decision?: string; sales_status?: string; sales_reason?: string; commercial_scope?: string; commercial_category?: string; commercial_subject?: string; commercial_scope_exclusion?: string; bid_deadline?: string; deadline_display_date?: string;
  deadline_display_status?: string; deadline_display_elapsed?: boolean; deadline_current_verified?: boolean;
  deadline_current_reason?: string; deadline_last_review_at?: string; contact_verified?: boolean;
  contacts?: ProcurementContact[];
  docs_count?: number; last_seen?: string; source_deadline_original?: string;
  planned_completion_text?: string; deadline_display_time?: string; deadline_display_timezone?: string;
}
export type Page = { total: number; page: number; page_size: number; items: RecordRow[] }
export type Summary = {
  tenders: number; planned_projects: number; active: number; pending: number;
  active_worklist?: number;
  future_deadline_candidates: number; published_opportunities?: number; planned_relevant?: number; with_verified_contact: number; source_runs: number;
  last_observed?: string; buckets: Record<string, number>;
  countries: Record<string, { tenders: number; projects: number }>; notice: string;
}
export type Source = { code: string; name: string; sources: string[]; planning?: string; planning_extra?: string;
  latest: Array<{source_id:string;run_status?:string;status?:string;checked_at?:string;metrics?:{records_seen?:number;records_emitted?:number;future_project_candidates?:number};errors?:unknown[];report_error?:string} | null> }
export type Run = {run_id:string;source_id:string;country?:string;status:string;seen_at:string;
  metrics?:Record<string,number>;coverage?:Record<string,unknown>;errors?:unknown[] }
export type DocumentProgress={state:string;target?:'en'|'ru';document?:number;page?:number;pages_total?:number;total_documents?:number;ocr_pages?:number}
export type Job = {collection_progress?:{source?:string;country?:string;finished:number;total:number};stage?:string;document_progress?:DocumentProgress;revision_hash?:string;id:string;action:"collect"|"offline_ai"|"research_free"|"research_paid"|"prepare_document"|"prepare_upload"|"translate_card_display"|"translate_document_free"|"translate_document_paid"|"card_free"|"card_paid";record_id?:string;countries:string[];status:string;
  created_at:string;finished_at?:string;message?:string;returncode?:number;result?:{stage_errors?:Array<{stage:string;reason:string}>}}
export type RecordDetail = {row:RecordRow;canonical:Record<string,unknown>|null;uploaded_contacts?:ProcurementContact[];
  evidence:unknown[];research:unknown[];raw?:Record<string,unknown>;revision_hash?:string;source_details?:{url?:string;identifier?:string;error?:string;documents_error?:string}}
export type DocumentInfo = {sha256:string;format?:string;pages:number;pages_processed?:number;source_url?:string;uploaded_filename?:string|null;extraction_complete:boolean;
  languages?:string;issues:Array<{reason?:string}>;has_extracted_text?:boolean;translation_ru:boolean;translation_en:boolean;ocr_pages?:number;ocr_pages_complete?:number;translation_status?:string;translation_status_en?:string}
export type DocumentDate={deadline_date_proposed:string|null;deadline_time_proposed?:string;calendar_days?:number;calculated?:boolean;anchor_date?:string;timezone_proposed:string;date_type:string;source_url:string;original_excerpt:string;page:number;method?:string;sha256:string}
export type DocumentSchedule={observations:DocumentDate[];candidate?:DocumentDate|null;conflicting:boolean;pages_readable:number;pages_total:number;next_event?:DocumentDate|null}
export type Documents = {auto_prepare?:boolean;document_schedule?:DocumentSchedule;official_documents:Array<{title:string;url?:string;kind?:string;access?:string;download_error?:string|null}>;
  local_prepared:DocumentInfo[];uploaded_deadline?:DocumentDate|null;uploaded_deadline_conflicting?:boolean;
  calendar_reference?:{source_url:string;page:number;original_excerpt:string}|null}
export type DocumentText = {data:{pages:Array<{page:number;locator?:string;text?:string;translation?:string;original?:string;
  method?:string;status?:string;needs_review?:boolean}>;status?:string;quality_warnings?:unknown[];interrupted_by_error?:string|null};
  machine_translation_unverified:boolean}

export async function api<T>(path:string,init?:RequestInit):Promise<T>{
  const controller=new AbortController()
  const timer=window.setTimeout(()=>controller.abort(),30000)
  try{
    const response=await fetch('/api/v1'+path,{...init,headers:{'Accept':'application/json',...init?.headers},signal:controller.signal})
    if(!response.ok){
      const body=await response.json().catch(()=>({detail:'Сервер недоступен'})) as {detail?:unknown}
      throw new Error(typeof body.detail==='string'?t(body.detail):t('Ошибка запроса: ')+response.status)
    }
    return await response.json() as T
  }catch(e){
    if(controller.signal.aborted)throw new Error(t('Локальный сервер не ответил за 30 секунд. Повторите запрос.'))
    throw e
  }finally{window.clearTimeout(timer)}
}
export function query(params: Record<string, string | number | undefined>): string {
  const values = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && String(value) !== '') values.set(key, String(value))
  })
  return '?' + values.toString()
}
export function date(value?: string|null) {
  if (!value) return t('Не указана')
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? value : new Intl.DateTimeFormat(locale(), { day:'2-digit', month:'short', year:'numeric', ...(/^\d{4}-\d{2}-\d{2}$/.test(value)?{timeZone:'UTC'}:{}) }).format(d)
}
export const COUNTRIES: Record<string,string> = {
  ID:'Индонезия', TH:'Таиланд', TR:'Турция', US:'США',
  MX:'Мексика', BR:'Бразилия', AR:'Аргентина', PE:'Перу'
}
export const STATUS: Record<string,string> = {
  future_bid_evidenced:'Будущий срок · документы',
  future_bid_source_verified:'Будущий срок · источник',
  future_bid_unverified:'Срок требует проверки',
  today_time_unverified:'Сегодня · уточнить время',
  deadline_unknown:'Срок неизвестен',
  past_deadline_review:'Срок прошёл · проверить',
  history:'История',
  excluded:'Исключён',
  reported_only_requires_refresh:'Из отчёта · обновить',
  quarantine_requires_review:'Проверить данные',
  planned_project:'Подтверждённый источник',
  planned_project_unverified:'Из отчёта · перепроверить',
  published_opportunity:'Опубликован · будущий срок',
  deadline_review:'Подходит · уточнить срок',
  scope_review:'Проверка предмета закупки',
  planned_relevant:'План · профильный проект',
  planned_review:'План · уточнить профиль',
  active:'Active · подтверждено',
  pending_verification:'Pending · проверка',
  skipped:'Пропущен',
  sam_key_missing:'Ключ SAM.gov не найден в локальном .env',
  automatic_sam_batch_already_attempted_today:'Автоматическая проверка SAM.gov уже запускалась сегодня по UTC',
  sam_cursor_unavailable:'Не удалось прочитать состояние поиска SAM.gov',
  empty_scope:'Профильных проектов в источнике нет', unavailable:'Источник недоступен', blocked_or_failed:'Источник недоступен',
  partial:'Частично', success:'Завершено', running:'Выполняется', queued:'В очереди', failed:'Ошибка', timeout:'Лимит времени', interrupted:'Прервано'
}
