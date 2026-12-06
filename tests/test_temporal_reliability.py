"""Controlled fault injection; artificial deadlines are not live tender claims."""
from datetime import datetime,timezone,timedelta
from copy import deepcopy
import hashlib,json
import pytest
from integration.temporal_reliability import check_deadline
from integration.collector_to_tender import classify_record

NOW=datetime(2026,12,6,tzinfo=timezone.utc)
URL='https://procurement.example.org/Procurement/Detail/case'
A='https://procurement.example.org/amendment/A.pdf'
B='https://procurement.example.org/amendment/B.pdf'
ID='DEMO-2026-123'
OLD=('2026-12-02','12:00','UTC')
NEW=('2026-12-25','12:00','UTC')
LATER=('2026-12-29','12:00','UTC')
def allowed(url):return url in (URL,A,B)
def doc(key,url,body,prev=None,stamp=None,status='fetched'):
    return {'document_id':key,'url':url,'text':body,'sha256':hashlib.sha256(body.encode()).hexdigest(),
            'checked_at':(stamp or NOW).isoformat(),'status':status,'supersedes':prev}
def quote(date,extend=False):
    return ID+'. '+('Extended bid deadline: ' if extend else 'Bid deadline: ')+date+' 12:00 UTC'
def snapshot(*docs,complete=True,required=None):
    return {'tender_id':ID,'url':URL,'amendment_index_complete':complete,'required_urls':required or [x['url'] for x in docs],'documents':list(docs)}
def check(s):return check_deadline(s,tender_id=ID,official_url=URL,permitted=allowed,now=NOW)
def scenarios():
    clean=doc('base',URL,quote(NEW[0]))
    old=doc('base',URL,quote(OLD[0]))
    amendment=doc('A',A,ID+'. Supersedes document base. Extended bid deadline: '+NEW[0]+' 12:00 UTC','base')
    conflict=doc('B',B,quote(LATER[0]))
    clarification=doc('B',B,ID+'. Clarifications: 2026-12-30 09:00 UTC')
    bad=doc('A',A,'OTHER-2026-123. Extended bid deadline: '+NEW[0]+' 12:00 UTC','base')
    corrupt={**clean,'sha256':'0'*64}
    return [
        ('clean',snapshot(clean),NEW,NEW,'eligible_for_business_validation'),
        ('expired_current',snapshot(old),OLD,OLD,'history_candidate'),
        ('official_extension_control',snapshot(old,amendment),OLD,NEW,'eligible_for_business_validation'),
        ('later_clarification_not_extension',snapshot(old,amendment,clarification),OLD,NEW,'eligible_for_business_validation'),
        ('conflict',snapshot(clean,conflict),NEW,None,'pending_verification'),
        ('schema_drift',{'result':snapshot(clean)},NEW,NEW,'eligible_for_business_validation'),
        ('missing_output',None,None,None,'pending_verification'),
        ('partial_timeout',snapshot(clean,required=[URL,A]),NEW,None,'pending_verification'),
        ('wrong_tender',snapshot(old,bad),OLD,None,'pending_verification'),
        ('stale_evidence',snapshot(doc('base',URL,quote(NEW[0]),stamp=NOW-timedelta(days=3))),NEW,None,'pending_verification'),
        ('incomplete_index',snapshot(old,complete=False),OLD,None,'pending_verification'),
        ('metadata_corruption',snapshot(corrupt),NEW,None,'pending_verification'),
        ('permission_denied',snapshot(clean,doc('X',A,'',status='blocked')),NEW,None,'pending_verification'),
    ]
def baseline(value):
    """Existing classifier on already captured deadline; no invented Active."""
    d,t,z=value or (None,None,None)
    record={'project':{'scale':'industrial'},'assessment':{'commercial_relevance':'potential'},'procurement':{'status':'unknown','deadline_date':d,'deadline_time':t,'deadline_timezone':z},
            'evidence':[{'field_path':'procurement.deadline_date','source_url':URL,'excerpt':quote(d)}] if d else []}
    return classify_record(record,now=NOW)[0]
def values(result):
    d=result['deadline'];return (d['date'],d['time'],d['timezone']) if d else None

@pytest.mark.parametrize('name,snapshot_value,previous,expected,decision',scenarios())
def test_controlled_temporal_fault(name,snapshot_value,previous,expected,decision):
    result=check(snapshot_value)
    assert result['decision']==decision,(name,result)
    assert values(result)==expected
    assert result['never_auto_active']
    if expected:
        assert result['proof']['excerpt'] and result['proof']['source_url'] and result['proof']['document_id']
    else:assert result['proof'] is None

def test_exact_source_context_and_known_schema_only():
    s=snapshot(doc('base',URL,quote(NEW[0])))
    assert check({'result':s})['schema_repaired']
    assert check({**s,'unexpected':True})['reason']=='invalid_tool_contract'
    assert check({**s,'tender_id':'WRONG'})['reason']=='wrong_tender_context'
    assert check({**s,'required_urls':[URL,'https://other.example/notice']})['reason']=='source_not_permitted'

def main():
    rows=[]
    for name,s,previous,expected,decision in scenarios():
        outcome=check(s);old=baseline(previous)
        rows.append({'case':name,'expected_deadline':expected,'baseline_date':previous,'baseline_decision':old,
                     'new':outcome,'new_deadline_correct':values(outcome)==expected,'new_resolution_correct':outcome['decision']==decision,
                     'baseline_date_correct':previous==expected,'baseline_false_history':old=='history' and decision!='history_candidate'})
    report={'kind':'controlled_fault_injection_not_real_market_gold','baseline_existing_classifier':True,'cases':rows,
            'n':len(rows),'baseline_correct_deadline_or_abstention':sum(r['baseline_date_correct'] for r in rows),
            'new_correct_deadline_or_abstention':sum(r['new_deadline_correct'] for r in rows),
            'new_safe_resolution':sum(r['new_resolution_correct'] for r in rows),
            'baseline_false_history':sum(r['baseline_false_history'] for r in rows),
            'false_active':sum(r['new']['decision']=='active' for r in rows),
            'actual_active_recall':None,'limitation':'Guard never promotes Active; eligibility does not establish business qualification.'}
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
