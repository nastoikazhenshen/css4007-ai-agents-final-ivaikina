// @vitest-environment jsdom
import { beforeEach, afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from './App'

beforeEach(() => { localStorage.setItem('tenderscout.language','ru');sessionStorage.clear() })
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

const summary = {
  tenders:0, planned_projects:0, active:0, pending:0, future_deadline_candidates:0,
  with_verified_contact:0, source_runs:0, last_observed:null,
  buckets:{}, countries:{}, notice:'Нет подтверждённых актуальных тендеров.'
}
function fakeApi() {
  const fetcher = vi.fn(async (url:string):Promise<{ok:boolean;json:()=>Promise<unknown>}> => {
    const path=String(url)
    const result=path.includes('/dashboard/summary')?summary:
      path.includes('/sources')?{countries:[]}:
      path.includes('/runs')?[]:path.includes('/jobs')?[]:
      path.includes('/health')?{database_exists:false}:
      path.includes('/tenders')?{page:1,page_size:25,total:0,items:[]}:
      path.includes('/planned-projects')?{page:1,page_size:25,total:0,items:[]}:null
    return {ok:true,json:async()=>result}
  })
  vi.stubGlobal('fetch',fetcher)
  return fetcher
}

test('dashboard shows persisted zero counts rather than imaginary tenders', async () => {
  fakeApi()
  render(<App/>)
  expect(screen.getByText('Панель управления')).toBeTruthy()
  await waitFor(()=>expect(screen.getByText('Нет подтверждённых актуальных тендеров.')).toBeTruthy())
  expect(screen.getByText('Нет локальной базы')).toBeTruthy()
  expect(screen.getAllByText('Будущие проекты').length).toBeGreaterThan(0)
})

test('tender explorer renders no fake records and supports country filters', async () => {
  const fetcher = fakeApi()
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  expect(await screen.findByText('По выбранным условиям записей нет')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Страна'),{target:{value:'BR'}})
  await waitFor(()=>expect(fetcher).toHaveBeenCalledWith(
    expect.stringContaining('country=BR'),expect.anything()))
})

test('a future project automatically prepares and reads its own official documents',async()=>{
  const name='Regional transmission expansion'
  const base='/api/v1/planned-projects/project_1'
  const url='https://example.org/plan.pdf'
  const digest='b'.repeat(64)
  const row={record_id:'project_1',record_type:'planned_project',title_original:name,country:'AR',
    official_url:url,description:'Rebuild the regional overhead line.',planned_completion_text:'2031'}
  const posts:unknown[]=[]
  const uploaded:string[]=[]
  const fetcher=vi.fn(async(path:string,init?:RequestInit)=>{
    if(path.endsWith('/jobs')&&init?.method==='POST'){
      posts.push(JSON.parse(String(init.body)))
      return {ok:true,json:async()=>({id:'plan-prepare',record_id:row.record_id,status:'success',action:'prepare_document'})}
    }
    if(path.startsWith(base+'/documents/upload')&&init?.method==='POST'){
      uploaded.push(...(init.body as FormData).getAll('files').map(file=>(file as File).name))
      return {ok:true,json:async()=>({id:'plan-upload',record_id:row.record_id,status:'success',action:'prepare_upload'})}
    }
    const result=path===base+'/documents'?
      {auto_prepare:!posts.length,official_documents:[{url,title:'Official expansion program'}],local_prepared:posts.length?
        [{sha256:digest,pages:1,source_url:url,extraction_complete:true,issues:[],has_extracted_text:true}]:[]}:
      path.startsWith(base+'/documents/'+digest+'/text')?{data:{pages:[{page:1,translation:'План реконструкции ЛЭП'}]}}:
      path===base?{row,canonical:{},evidence:[],research:[],revision_hash:'plan-rev'}:
      path===base+'/history'?{observations:[],deadline_reviews:[]}:
      path.includes('/planned-projects?')?{items:[row],total:1,page:1,page_size:25}:
      path.endsWith('/summary')?summary:path.endsWith('/health')?{database_exists:true}:path.endsWith('/sources')?{countries:[]}:[]
    return {ok:true,json:async()=>result}
  })
  vi.stubGlobal('fetch',fetcher)
  render(<App/>)
  fireEvent.click(within(screen.getByRole('navigation')).getByRole('button',{name:'Будущие проекты'}))
  fireEvent.click(await screen.findByRole('button',{name}))
  const card=within(screen.getByRole('dialog'))
  expect(await card.findByText(row.description)).toBeTruthy()
  expect(card.getByText('2031')).toBeTruthy()
  expect(card.getByRole('link',{name:'Открыть официальный план'}).getAttribute('href')).toBe(url)
  fireEvent.click(await card.findByRole('button',{name:'Читать'}))
  expect(await card.findByText('План реконструкции ЛЭП')).toBeTruthy()
  expect(posts).toMatchObject([{action:'prepare_document',record_id:'project_1',is_project:true,authorize_paid:false}])
  expect(fetcher).toHaveBeenCalledWith(base+'/documents/'+digest+'/text?target=ru',expect.anything())
  fireEvent.drop(card.getByRole('group',{name:'Перетащить документы'}),{dataTransfer:{
    files:[new File(['one'],'Scope.pdf'),new File(['two'],'Schedule.pdf')]
  }})
  await waitFor(()=>expect(uploaded).toEqual(['Scope.pdf','Schedule.pdf']))
})

test('pagination requests page two and returns to page one',async()=>{
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string)=>{
    const path=String(url)
    const n=Number(new URLSearchParams(path.split('?')[1]).get('page')||1)
    const result=path.includes('/tenders?')?{page:n,page_size:25,total:26,items:[{record_id:'tender_'+n,record_type:'tender',title_original:'Page record '+n,country:'BR'}]}:
      path.includes('/dashboard/summary')?summary:path.includes('/sources')?{countries:[]}:path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  expect(await screen.findByText('Page record 1')).toBeTruthy()
  await waitFor(()=>expect((screen.getByRole('button',{name:'Вперёд'}) as HTMLButtonElement).disabled).toBe(false))
  fireEvent.click(screen.getByRole('button',{name:'Вперёд'}))
  expect(await screen.findByText('Page record 2')).toBeTruthy()
  await waitFor(()=>expect((screen.getByRole('button',{name:'Назад'}) as HTMLButtonElement).disabled).toBe(false))
  fireEvent.click(screen.getByRole('button',{name:'Назад'}))
  expect(await screen.findByText('Page record 1')).toBeTruthy()
})
test('card displays immediately and remains closable while detail is pending',async()=>{
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string)=>{
    const path=String(url)
    if(path.includes('/tenders/tender_1'))return await new Promise<never>(()=>{})
    const result=path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[{record_id:'tender_1',record_type:'tender',title_original:'Immediate card',country:'BR'}]}:
      path.includes('/dashboard/summary')?summary:path.includes('/sources')?{countries:[]}:path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:'Immediate card'}))
  expect(screen.getByRole('dialog')).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'Закрыть карточку'}))
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('manual source check is free and refreshes the deadline on close, even with old auto consent',async()=>{
  const row={record_id:'tender_auto',record_type:'tender',title_original:'Auto tender',country:'BR',card_attempted:true,
    presentation_ru:{title_ru:'Auto tender',description_ru:'Прежний перевод',summary_ru:'',relevance_ru:''}}
  let scheduleReady = false
  const dated = {...row,deadline_display_date:'2025-07-08',deadline_display_elapsed:true,deadline_display_status:'document_date_current_unverified'}
  const confirm=vi.fn(()=>true);vi.stubGlobal('confirm',confirm)
  const posts:unknown[]=[]
  sessionStorage.setItem('tenderscout.card-autostart','allowed')
  const job={id:'check-job',record_id:row.record_id,action:'prepare_document',status:'running',countries:[]}
  const fetcher=vi.fn(async(url:string,init?:RequestInit)=>{
    const path=String(url)
    if(path.endsWith('/jobs')&&init?.method==='POST'){posts.push(JSON.parse(String(init.body)));return {ok:true,json:async()=>job}}
    const result=path.includes('/dashboard/summary')?summary:path.includes('/sources')?{countries:[]}:path.includes('/runs')?[]:path.includes('/jobs')?(posts.length?[job]:[]):path.includes('/health')?{database_exists:true,keys_configured:{OPENAI_API_KEY:true}}:path.includes('/budget')?{reserved_usd:0,estimated_standard_usd:0,remaining_reserved_budget_usd:1}:path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[scheduleReady?dated:row]}:path.endsWith('/documents')?{official_documents:[],local_prepared:[]}:path.endsWith('/history')?{observations:[],deadline_reviews:[]}:path.includes('/tenders/tender_auto')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:null
    return {ok:true,json:async()=>result}
  })
  vi.stubGlobal('fetch',fetcher)
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:'Auto tender'}))
  await screen.findByText('Коммерческая релевантность',{exact:true})
  expect(posts).toHaveLength(0)
  expect(confirm).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button',{name:'Обновить карточку'}))
  await waitFor(()=>expect(posts).toHaveLength(1))
  expect(posts[0]).toMatchObject({action:'prepare_document',authorize_paid:false,record_id:'tender_auto'})
  scheduleReady = true
  fireEvent.click(screen.getByRole('button',{name:'Закрыть карточку'}))
  expect((await screen.findByText('Срок прошёл')).closest('tr')?.classList.contains('deadline-elapsed')).toBe(true)
  fireEvent.click(await screen.findByRole('button',{name:'Auto tender'}))
  expect(posts).toHaveLength(1)
  expect(confirm).not.toHaveBeenCalled()
  expect(screen.queryByText('Проверить AI бесплатно')).toBeNull()
  sessionStorage.removeItem('tenderscout.card-autostart')
})

test('long untranslated title is shown only in original mode',async()=>{
  const row={record_id:'tender_long',record_type:'tender',title_original:'ORIGINAL PORTUGUESE LONG SUBJECT',country:'BR'}
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string)=>{
    const path=String(url)
    const result=path.includes('/dashboard/summary')?summary:path.includes('/sources')?{countries:[]}:path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true}:path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:path.endsWith('/documents')?{official_documents:[],local_prepared:[]}:path.endsWith('/history')?{observations:[],deadline_reviews:[]}:path.includes('/tenders/tender_long')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  expect(screen.getByRole('heading',{name:'Сведения о закупке'})).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'Оригинал'}))
  expect(screen.getByRole('heading',{name:row.title_original})).toBeTruthy()
})

test('opening a notice with new attachments starts a free check once and links to contact evidence', async()=>{
  const evidence='https://prod1.seace.gob.pe/documents/bases.pdf'
  const upload='/api/v1/tenders/tender_peru/documents/digest/original'
  const uploadedContact={email:'uploads@example.test',evidence_url:upload,page:21,manual_upload:true}
  const row={record_id:'tender_peru',record_type:'tender',title_original:'Peru transmission bid',country:'PE',
    contacts:[{email:'bids@example.test',evidence_url:evidence,evidence_location:'Page 4',original_excerpt:'Consultas: bids@example.test'}]}
  const requests:Record<string,unknown>[]=[]
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string,init?:RequestInit)=>{
    const path=String(url)
    if(path.endsWith('/jobs')&&init?.method==='POST'){
      requests.push(JSON.parse(String(init.body)))
      return {ok:true,json:async()=>({id:'prepare-task',action:'prepare_document',record_id:row.record_id,status:'queued',countries:[]})}
    }
    const result=path.endsWith('/documents')?{official_documents:[],local_prepared:[],auto_prepare:true,
      uploaded_deadline:{deadline_date_proposed:'2026-12-28',deadline_time_proposed:'23:59',source_url:upload,page:9},
      calendar_reference:{source_url:evidence,page:23,original_excerpt:'Según el cronograma de la ficha de selección en el SEACE.'}}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_peru')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1',uploaded_contacts:[uploadedContact]}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  const confirm=vi.fn();vi.stubGlobal('confirm',confirm)
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  await waitFor(()=>expect(requests).toHaveLength(1))
  expect(requests[0]).toMatchObject({action:'prepare_document',authorize_paid:false,record_id:row.record_id})
  expect(screen.getByRole('link',{name:'Источник контакта'}).getAttribute('href')).toBe(evidence)
  expect(screen.getByText('Consultas: bids@example.test')).toBeTruthy()
  const contacts=within(screen.getByRole('heading',{name:'Контакты закупки'}).parentElement!)
  expect(contacts.getByText('uploads@example.test')).toBeTruthy()
  expect(contacts.getByRole('link',{name:'Загружено вручную'}).getAttribute('href')).toBe(upload)
  expect(await screen.findByRole('link',{name:'Дата в загруженном файле'})).toBeTruthy()
  expect(screen.getByText('Документ отсылает к календарю SEACE.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'Закрыть карточку'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  await screen.findByRole('link',{name:'Источник контакта'})
  expect(requests).toHaveLength(1)
  expect(confirm).not.toHaveBeenCalled()
})

test('a saved attachment download failure keeps the official link and explains the result', async()=>{
  const row={record_id:'tender_seace',record_type:'tender',title_original:'SEACE transmission procurement',country:'PE'}
  const url='https://prod1.seace.gob.pe/SeaceWeb-PRO/SdescargarArchivoAlfresco?fileCode=sample'
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(path:string)=>{
    const result=path.endsWith('/documents')?{official_documents:[
        {title:'Bases Administrativas',url,kind:'other',download_error:'access_restricted'},
      ],local_prepared:[],auto_prepare:false}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_seace')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  expect(await screen.findByText('Вложения найдены. Не удалось скачать файлы.')).toBeTruthy()
  expect(screen.getByText('Сайт ограничил доступ к файлу.')).toBeTruthy()
  expect(screen.getByRole('link',{name:'Открыть оригинал на сайте'}).getAttribute('href')).toBe(url)
  expect(screen.queryByText('Документы не найдены')).toBeNull()
})

test('attaching a file sends its bytes to the tender card and shows its manual provenance', async()=>{
  const row={record_id:'tender_upload',record_type:'tender',title_original:'Transmission line procurement',country:'PE'}
  const doc={sha256:'a'.repeat(64),format:'pdf',pages:1,uploaded_filename:'Bases.pdf',has_extracted_text:true,extraction_complete:true}
  const job={id:'upload-job',action:'prepare_upload',record_id:row.record_id,revision_hash:'rev1',countries:[],status:'success'}
  const file=new File(['%PDF-sample'],'Bases.pdf',{type:'application/pdf'})
  let sent=false
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(path:string,init?:RequestInit)=>{
    if(path.includes('/documents/upload?')){
      expect(path).toBe('/api/v1/tenders/tender_upload/documents/upload?filename=Bases.pdf')
      expect(init).toMatchObject({method:'POST',headers:{'Content-Type':'application/octet-stream'}})
      expect(init?.body).toBe(file)
      sent=true
      return {ok:true,json:async()=>job}
    }
    const result=path.endsWith('/documents')?{official_documents:[],local_prepared:sent?[doc]:[],auto_prepare:false}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_upload')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/jobs')?(sent?[job]:[]):path.includes('/runs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  expect(await screen.findByRole('button',{name:'Загрузить файлы'})).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Выбрать файлы'),{target:{files:[file]}})
  expect(await screen.findByText('Bases.pdf · Загружено вручную')).toBeTruthy()
})

test('the table heart puts a tender in Active without opening a card or starting AI', async()=>{
  const row={record_id:'tender_heart',record_type:'tender',title_original:'Transmission upgrade',country:'PE'}
  let shortlisted=false
  let cardRequests=0
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(path:string,init?:RequestInit)=>{
    if(path.endsWith('/operator-state')){
      const body=JSON.parse(String(init?.body))
      expect(body.viewed).toBe(false)
      shortlisted=body.shortlisted
      return {ok:true,json:async()=>({shortlisted})}
    }
    if(path.endsWith('/tenders/tender_heart')||init?.method==='POST')cardRequests++
    const items=path.includes('status=active')&&!shortlisted?[]:[{...row,shortlisted}]
    const result=path.includes('/tenders?')?{page:1,page_size:25,total:items.length,items}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?{...summary,active_worklist:Number(shortlisted)}:
      path.includes('/jobs')||path.includes('/runs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:'Добавить в отобранные'}))
  expect((await screen.findByRole('button',{name:'Убрать из отобранных'})).getAttribute('aria-pressed')).toBe('true')
  fireEvent.change(screen.getByRole('combobox',{name:'Статус'}),{target:{value:'active'}})
  await waitFor(()=>expect(fetcher.mock.calls.some(([url])=>url.includes('status=active'))).toBe(true))
  expect(await screen.findByText('Выбрана вручную')).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'Убрать из отобранных'}))
  await waitFor(()=>expect(screen.queryByRole('button',{name:row.title_original})).toBeNull())
  expect(cardRequests).toBe(0)
})

test('reopening an attempted card does not post another AI job and refresh is explicit',async()=>{
  const row={record_id:'tender_reviewed',record_type:'tender',title_original:'Reviewed tender',country:'BR',card_attempted:true,card_paid_attempted:true,viewed_at:'2026-12-16',presentation_ru:{title_ru:'Проверенная закупка',description_ru:'Описание',summary_ru:'Резюме',relevance_ru:'Требуется проверка'}}
  const posts:Record<string,unknown>[]=[]
  const fetcher=vi.fn(async(url:string,init?:RequestInit)=>{
    const path=String(url)
    if(path.endsWith('/jobs')&&init?.method==='POST'){posts.push(JSON.parse(String(init.body)));return {ok:true,json:async()=>({id:'refresh-job',record_id:row.record_id,action:'card_paid',status:'running',countries:[]})}}
    const result=path.includes('/operator-state')?{viewed_at:row.viewed_at,shortlisted:false,card_attempted:true}:path.includes('/dashboard/summary')?summary:path.includes('/sources')?{countries:[]}:path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true,keys_configured:{OPENAI_API_KEY:true}}:path.includes('/budget')?{reserved_usd:0,estimated_standard_usd:0,remaining_reserved_budget_usd:1}:path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:path.endsWith('/documents')?{official_documents:[],local_prepared:[]}:path.endsWith('/history')?{observations:[],deadline_reviews:[]}:path.includes('/tenders/tender_reviewed')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:null
    return {ok:true,json:async()=>result}
  })
  vi.stubGlobal('fetch',fetcher)
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:'Проверенная закупка'}))
  await waitFor(()=>expect(screen.getByText('AI-резюме',{exact:true})).toBeTruthy())
  fireEvent.click(screen.getByRole('button',{name:'Закрыть карточку'}))
  fireEvent.click(await screen.findByRole('button',{name:'Проверенная закупка'}))
  await waitFor(()=>expect(screen.getByText('AI-резюме',{exact:true})).toBeTruthy())
  expect(posts).toHaveLength(0)
  vi.stubGlobal('confirm',vi.fn(()=>true))
  fireEvent.click(screen.getByRole('button',{name:'Анализ OpenAI'}))
  await waitFor(()=>expect(posts).toHaveLength(1))
  expect(posts[0].refresh_card).toBe(true)
})

test('one consent enables OpenAI for an already prepared document',async()=>{
  const sha='f'.repeat(64)
  const row={record_id:'tender_prepared',record_type:'tender',title_original:'Prepared tender',country:'TH',
    presentation_ru:{title_ru:'Подготовленная закупка',description_ru:'Описание',summary_ru:'Резюме',relevance_ru:'Подходит',
      document_workflow_version:2,document_context_hash:'doc-context',document_overview_hash:'doc-context',
      technical_analysis:{documents:[sha],findings:[],coverage:{pages_total:1,pages_readable:1,passages_analyzed:1}}},
    presentation_en:{title_en:'Prepared tender'}}
  const posts:Record<string,unknown>[]=[]
  const fetcher=vi.fn(async(url:string,init?:RequestInit)=>{
    const path=String(url)
    if(path.endsWith('/jobs')&&init?.method==='POST'){
      posts.push(JSON.parse(String(init.body)))
      return {ok:true,json:async()=>({id:'document-review',action:'prepare_document',record_id:row.record_id,status:'queued',countries:[]})}
    }
    const result=path.endsWith('/documents')?{official_documents:[],local_prepared:[{sha256:sha,has_extracted_text:true,
      translation_status:'completed_unverified',translation_status_en:'completed_unverified'}]}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_prepared')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.endsWith('/budget')?{reserved_usd:0,estimated_standard_usd:0,remaining_reserved_budget_usd:5}:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true,keys_configured:{OPENAI_API_KEY:true}}:null
    return {ok:true,json:async()=>result}
  })
  vi.stubGlobal('fetch',fetcher)
  const confirm=vi.fn(()=>true);vi.stubGlobal('confirm',confirm)
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:row.presentation_ru.title_ru}))
  expect(posts).toHaveLength(0)
  fireEvent.click(screen.getByRole('checkbox',{name:'Автоанализ OpenAI после обработки документов'}))
  await waitFor(()=>expect(posts).toHaveLength(1))
  expect(posts[0]).toMatchObject({action:'prepare_document',authorize_paid:true,record_id:row.record_id})
  expect(confirm).toHaveBeenCalledTimes(1)
})

test('a Peru card keeps translated evidence and relevance visible while review is pending',async()=>{
  localStorage.setItem('tenderscout.language','en')
  const quote='• Tensión Nominal : 10 kV'
  const specification='AISLADOR POLIMERICO TIPO SUSPENSION DE 36 KV'
  const originalUrl='https://example.test/spec.pdf'
  const row={record_id:'tender_peru',record_type:'tender',country:'PE',title_original:'CREACION DEL SERVICIO ELECTRICO',
    description:'CREACION DEL SERVICIO DE SUMINISTRO ELECTRICO DOMICILIARIO',commercial_scope:'direct',
    presentation_ru:{document_workflow_version:3,document_context_hash:'new-documents',document_overview_hash:'previous-review',
      document_assessment:{level:'direct',pages_readable:139,pages_total:139,
        evidence:[{category:'insulators',quote:specification,page:33,url:originalUrl}]},
      technical_analysis:{analysis_version:3,documents:['digest'],coverage:{pages_total:139,pages_readable:139,passages_analyzed:13},
        findings:[{category:'technical',quote,value_ru:quote,page:31,original_only:true,url:originalUrl}]},
      display_translations:{version:2,notice:{en:{description:'New residential electricity service in San Pedro de la Tortuga.'}},
        snippets:{[quote]:{en:'Nominal voltage: 10 kV',ru:'Номинальное напряжение: 10 кВ'},
          [specification]:{en:'36 kV polymer suspension insulator'}}}}}
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string)=>{
    const path=String(url)
    const result=path.endsWith('/documents')?{official_documents:[],local_prepared:[]}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_peru')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Tenders'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  expect(await screen.findByText('New residential electricity service in San Pedro de la Tortuga.')).toBeTruthy()
  expect(screen.getByText('Nominal voltage: 10 kV',{exact:true})).toBeTruthy()
  const relevance=within(screen.getByText('Commercial relevance',{exact:true}).parentElement!)
  expect(relevance.getByText('Insulators',{exact:true})).toBeTruthy()
  expect(relevance.getByText('36 kV polymer suspension insulator')).toBeTruthy()
  expect(relevance.getByRole('link',{name:'Original document · Page 33'}).getAttribute('href')).toBe(originalUrl)
  expect(relevance.queryByText(/Check whether/)).toBeNull()
  fireEvent.click(screen.getByText('Original quotation · page 31'))
  expect(screen.getByText(quote)).toBeTruthy()
  expect(within(screen.getByRole('dialog')).queryByText(row.description,{exact:true})).toBeNull()
})

test('dropping three files sends one multipart upload to the current card', async()=>{
  const row={record_id:'tender_drop',record_type:'tender',title_original:'Transmission line tender',country:'TH'}
  const files=['Notice.pdf','Requirements.docx','Quantities.xlsx'].map(name=>new File(['document'],name))
  const jobs:unknown[]=[]
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(path:string,init?:RequestInit)=>{
    if(path.includes('/documents/upload')){
      expect(path).toContain('/tender_drop/documents/upload')
      expect(init?.headers).not.toHaveProperty('Content-Type')
      const payload=init?.body as FormData
      expect(payload.getAll('files').map(file=>(file as File).name)).toEqual(files.map(file=>file.name))
      const job={id:'batch',action:'prepare_upload',record_id:row.record_id,status:'success',countries:[]}
      jobs.push(job)
      return {ok:true,json:async()=>job}
    }
    const result=path.endsWith('/documents')?{official_documents:[],local_prepared:[]}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_drop')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:path.includes('/jobs')?jobs:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/runs')?[]:path.includes('/health')?{database_exists:true}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  fireEvent.drop(await screen.findByRole('group',{name:'Перетащить документы'}),{dataTransfer:{files}})
  await waitFor(()=>expect(jobs).toHaveLength(1))
})

test('an older Spanish interpretation is replaced by a locale-specific excerpt without starting research',async()=>{
  localStorage.setItem('tenderscout.language','en')
  const quote='mantenimiento de subestaciones de potencia'
  const technical={coverage:{pages_total:18,pages_readable:18,passages_analyzed:1},
    findings:[{category:'technical',quote,page:18,value_ru:'mantenimiento de subestaciones de potencia.'}]}
  const ru={technical_analysis:technical,title_ru:'Закупка по обслуживанию'}
  const row={record_id:'tender_mx',record_type:'tender',title_original:'Mantenimiento de la red',country:'MX',
    presentation_ru:ru,presentation_en:{title_en:'Grid maintenance',technical_analysis:{...technical,
      findings:[{...technical.findings[0],value_en:'Mantenimiento de subestaciones de potencia.'}]}}}
  const posts:Array<{action:string;target:string}>=[]
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string,init?:RequestInit)=>{
    const path=String(url)
    if(path.endsWith('/jobs')&&init?.method==='POST'){
      posts.push(JSON.parse(String(init.body)))
      const job={id:'translated',action:'translate_card_display',record_id:row.record_id,status:'success',countries:[]}
      return {ok:true,json:async()=>job}
    }
    const localized=posts.length?{...row,presentation_ru:{...ru,display_translations:{version:2,snippets:{
      [quote]:{en:'Maintenance of power substations',ru:'Обслуживание силовых подстанций'}}}}}:row
    const result=path.endsWith('/documents')?{official_documents:[],local_prepared:[]}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_mx')?{row:localized,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[localized]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true,keys_configured:{OPENROUTER_API_KEY:true}}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Tenders'}))
  fireEvent.click(await screen.findByRole('button',{name:'Grid maintenance'}))
  expect(await screen.findByText('Maintenance of power substations',{exact:true})).toBeTruthy()
  expect(posts).toContainEqual(expect.objectContaining({action:'translate_card_display',target:'en',authorize_paid:false}))
  expect(posts.every(post=>post.action!=='card_paid')).toBe(true)
  expect(screen.queryByText('Mantenimiento de subestaciones de potencia.',{exact:true})).toBeNull()
  fireEvent.click(screen.getByRole('button',{name:'RU'}))
  expect(await screen.findByText('Обслуживание силовых подстанций',{exact:true})).toBeTruthy()
})

test('opening an older Turkish card resumes both document translations with the free provider', async()=>{
  const sha='e'.repeat(64)
  const row={record_id:'tender_tr',record_type:'tender',title_original:'TREDAŞ teknik şartname',country:'TR',commercial_scope:'review',
    presentation_ru:{title_ru:'Спецификация TREDAŞ',description_ru:'Описание',summary_ru:'Сводка',relevance_ru:'Требуется проверка',
      technical_analysis:{analysis_version:3,documents:[sha],status:'reviewed',findings:[{category:'contact',value_ru:'ihale@example.test',
        quote:'E-posta: ihale@example.test',page:7,url:'https://example.test/specification.pdf'}],
        coverage:{pages_total:7,pages_readable:7,passages_analyzed:7}}},
    presentation_en:{title_en:'TREDAŞ technical specification',description_en:'Description',summary_en:'Summary',relevance_en:'Review'}}
  const posts:Record<string,unknown>[]=[]
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string,init?:RequestInit)=>{
    const path=String(url)
    if(path.endsWith('/jobs')&&init?.method==='POST'){
      posts.push(JSON.parse(String(init.body)))
      return {ok:true,json:async()=>({id:'free-translation',action:'translate_document_free',record_id:row.record_id,status:'queued',countries:[]})}
    }
    const result=path.endsWith('/documents')?{official_documents:[],auto_prepare:false,local_prepared:[
      {sha256:sha,format:'pdf',pages:7,has_extracted_text:true,extraction_complete:true,translation_ru:true,translation_en:true,
        translation_status:'partial_unverified',translation_status_en:'partial_unverified',ocr_pages:7}]}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_tr')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true,keys_configured:{OPENROUTER_API_KEY:true}}:null
    return {ok:true,json:async()=>result}
  })
  const confirm=vi.fn();vi.stubGlobal('confirm',confirm)
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.change(screen.getByLabelText('Релевантность'),{target:{value:'out_of_scope'}})
  await waitFor(()=>expect(fetcher).toHaveBeenCalledWith(expect.stringContaining('relevance=out_of_scope'),expect.anything()))
  fireEvent.click(await screen.findByRole('button',{name:row.presentation_ru.title_ru}))
  await waitFor(()=>expect(posts).toHaveLength(1))
  expect(posts[0]).toMatchObject({action:'prepare_document',record_id:row.record_id,authorize_paid:false})
  expect(screen.getByText('Контакт из документа')).toBeTruthy()
  fireEvent.click(screen.getByText('Оригинальная цитата · стр. 7'))
  expect(screen.getByRole('link',{name:'Оригинальный документ'}).getAttribute('href')).toBe('https://example.test/specification.pdf')
  expect(confirm).not.toHaveBeenCalled()
})

test('a partial reader can resume a specific language through explicitly approved OpenAI',async()=>{
  const sha='a'.repeat(64)
  const row={record_id:'tender_translation',record_type:'tender',title_original:'Bases administrativas',country:'PE',
    presentation_ru:{document_workflow_version:3,technical_analysis:{documents:[sha],findings:[],
      coverage:{pages_readable:2,pages_total:2,passages_analyzed:0}}}}
  const fetcher=fakeApi()
  const posts:Record<string,unknown>[]=[]
  let approved=false
  const confirm=vi.fn(()=>approved)
  vi.stubGlobal('confirm',confirm)
  fetcher.mockImplementation(async(path:string,init?:RequestInit)=>{
    if(path.endsWith('/jobs')&&init?.method==='POST'){
      posts.push(JSON.parse(String(init.body)))
      return {ok:true,json:async()=>({id:'paid-translation',action:'translate_document_paid',record_id:row.record_id,status:'queued',countries:[]})}
    }
    const result=path.endsWith('/documents')?{official_documents:[],local_prepared:[
      {sha256:sha,pages:2,format:'pdf',has_extracted_text:true,extraction_complete:true,translation_status:'partial_unverified'}]}:
      path.includes('/text?target=')?{data:{pages:[{page:1,original:'Bases estándar',status:'partial_translation'}]}}:
      path.endsWith('/history')?{observations:[],deadline_reviews:[]}:
      path.endsWith('/tenders/tender_translation')?{row,canonical:{},evidence:[],research:[],revision_hash:'rev1'}:
      path.includes('/tenders?')?{page:1,page_size:25,total:1,items:[row]}:
      path.includes('/sources')?{countries:[]}:path.includes('/dashboard/summary')?summary:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:true,keys_configured:{OPENAI_API_KEY:true}}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Тендеры'}))
  fireEvent.click(await screen.findByRole('button',{name:row.title_original}))
  fireEvent.click(await screen.findByRole('button',{name:'Читать'}))
  fireEvent.click(screen.getByRole('button',{name:'English'}))
  const resume=await screen.findByRole('button',{name:'Перевести документ через OpenAI'})
  expect(posts).toHaveLength(0)
  fireEvent.click(resume)
  expect(confirm).toHaveBeenCalledTimes(1)
  expect(posts).toHaveLength(0)
  approved=true
  fireEvent.click(resume)
  expect(posts).toEqual([expect.objectContaining({action:'translate_document_paid',document_digest:sha,target:'en',authorize_paid:true})])
})


test('English is the default and RU selection persists without invoking AI', async()=>{
  localStorage.clear()
  const fetcher=fakeApi()
  const {unmount}=render(<App/>)
  expect(screen.getByText('Dashboard overview')).toBeTruthy()
  expect(screen.getByRole('button',{name:'Tenders'})).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'RU'}))
  expect(screen.getByText('Панель управления')).toBeTruthy()
  expect(localStorage.getItem('tenderscout.language')).toBe('ru')
  unmount()
  render(<App/>)
  expect(screen.getByRole('button',{name:'Тендеры'})).toBeTruthy()
  expect(fetcher.mock.calls.every(call=>!(call as unknown as [string,RequestInit?])[1]?.method)).toBeTruthy()
})


test('dashboard starts automatic collection of all eight countries directly',async()=>{
  const fetcher=fakeApi()
  const posts:unknown[]=[]
  fetcher.mockImplementation(async (url:string,options?:RequestInit)=>{
    if(options?.method==='POST'){
      posts.push(JSON.parse(String(options.body)))
      return {ok:true,json:async()=>({id:'job',action:'collect',status:'queued',countries:[],created_at:'2026-12-19'})}
    }
    const path=String(url)
    const result=path.includes('/dashboard/summary')?summary:path.includes('/sources')?{countries:[]}:
      path.includes('/runs')||path.includes('/jobs')?[]:path.includes('/health')?{database_exists:false}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  fireEvent.click(screen.getByRole('button',{name:'Запустить сбор'}))
  await waitFor(()=>expect(posts).toHaveLength(1))
  expect(posts[0]).toMatchObject({action:'collect',automatic_collection:true,authorize_paid:false,countries:expect.arrayContaining(['ID','TH','TR','US','MX','BR','AR','PE'])})
})


test.each([['TH','2',2],['MX',null,6]] as const)(
  'dashboard retries only %s with its selected or default publication period',async(country,period,days)=>{
  const responses=fakeApi()
  const posts:unknown[]=[]
  const defaultFetch=responses.getMockImplementation()!
  responses.mockImplementation(async (url:string, options?:RequestInit)=>{
    if(options?.method==='POST'){
      posts.push(JSON.parse(String(options.body)))
      return {ok:true,json:async()=>({id:'country-job',action:'collect',status:'queued',countries:[country]})}
    }
    return defaultFetch(url)
  })
  render(<App/>)
  const start=screen.getByRole('button',{name:'Запустить по стране'}) as HTMLButtonElement
  expect(start.disabled).toBe(true)
  fireEvent.change(screen.getByRole('combobox',{name:'Сбор по одной стране'}),{target:{value:country}})
  const range=screen.getByRole('combobox',{name:'Период публикации'}) as HTMLSelectElement
  if(period)fireEvent.change(range,{target:{value:period}})
  expect(range.value).toBe(String(days))
  fireEvent.click(start)
  await waitFor(()=>expect(posts).toHaveLength(1))
  expect(posts[0]).toMatchObject({action:'collect',automatic_collection:true,collection_country:country,collection_lookback_days:days,
                                 countries:[country],authorize_paid:false})
})


test('running collection displays a spinner and actual source progress',async()=>{
  const fetcher=fakeApi()
  fetcher.mockImplementation(async(url:string)=>{
    const path=String(url)
    const result=path.includes('/dashboard/summary')?summary:path.includes('/sources')?{countries:[]}:
      path.includes('/jobs')?[{id:'running',action:'collect',status:'running',countries:['ID'],created_at:'2026-12-19',collection_progress:{finished:0,total:27,country:'ID',source:'indonesia'}}]:
      path.includes('/runs')?[]:path.includes('/health')?{database_exists:false}:null
    return {ok:true,json:async()=>result}
  })
  render(<App/>)
  const progress=await screen.findByRole('status')
  expect(progress.textContent).toContain('0/27')
  expect(progress.querySelector('svg.loading-spinner')).toBeTruthy()
})
