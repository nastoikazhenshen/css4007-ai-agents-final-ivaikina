"""World Bank project registry. Country-filtered plan candidates, separate from notices."""
from urllib.parse import urlencode,urlsplit,parse_qs
import json,re
from collectors.common.pagination import Page
from collectors.common.runtime import SourceError
from collectors.common.records import candidate
from collectors.planning.models import project
API='https://search.worldbank.org/api/v2/projects'


def project_documents(reader, plan):
    """Look up disclosed files for this project ID in the official archive."""
    key = plan.get('project_key') or ''
    official = urlsplit(plan.get('official_plan_url') or '')
    if (not re.fullmatch(r'P\d{6,8}', key) or official.hostname != 'projects.worldbank.org'
            or official.path.rstrip('/').split('/')[-1] != key):
        return []
    params = dict(format='json', rows=30, projectid=key, fl='projectid,pdfurl,display_title,docty')
    payload = json.loads(reader.get('https://search.worldbank.org/api/v3/wds?' + urlencode(params))['content'])
    entries = payload.get('documents') or {}
    if not isinstance(entries, dict):
        raise ValueError('invalid_project_documents')
    documents = []
    for item in entries.values():
        if not isinstance(item, dict):
            continue
        projects = re.findall(r'\bP\d{6,8}\b', json.dumps(item.get('projectid')))
        url = item.get('pdfurl')
        if key in projects and reader.policy.permitted(url):
            documents.append({'url': url, 'title': item.get('display_title') or 'World Bank project document',
                              'kind': item.get('docty') or 'other', 'project_specific': set(projects) == {key}})
    return documents
def listing(cc, size=100, *, status=None):
    params = dict(format='json', rows=size, os=0, countrycode_exact=cc, srt='id', order='asc')
    if status:
        params['status_exact'] = status
    return API+'?'+urlencode(params)
def page(obj,url):
    entries=obj.get('projects');total=obj.get('total')
    if total in (0, '0') and entries is None:
        entries = {}
    if not isinstance(entries,dict) or total is None:raise SourceError('Invalid World Bank projects envelope','parse_error')
    rows=[v for k,v in entries.items() if isinstance(v,dict) and v.get('id')];total=int(total)
    q={k:v[0] for k,v in parse_qs(urlsplit(url).query).items()};offset=int(q['os']);size=int(q['rows']);q['os']=offset+size
    return Page(rows,API+'?'+urlencode(q) if offset+len(rows)<total else None,total)
def parse(config,row,observed):
    # Closed/dropped projects are retained as raw rows but are not a future-project candidate.
    if config['country_code'] not in row.get('countrycode',[]):raise SourceError('World Bank project country mismatch','parse_error')
    status=row.get('status')
    if status not in {'Active','Pipeline'}:return None
    scope=' '.join(str(row.get(k,'')) for k in ['project_name','p2_project_name','project_abstract','sector','sector1','sector2','sector3','theme1','theme2','borrower','impagency'])
    if not candidate(scope):return None
    id=row['id'];title=row.get('project_name') or row.get('p2_project_name')
    if not title:raise SourceError('Project title missing','parse_error')
    return project(config,title,'https://projects.worldbank.org/en/projects-operations/project-detail/'+id,scope[:12000],key=id,buyer=row.get('impagency') or row.get('borrower'),locator='World Bank project '+id,status=status,description=row.get('project_abstract'))
