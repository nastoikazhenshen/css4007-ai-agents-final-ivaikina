from integration.collection_policy import AUTO,reserve_sam_batch,finish_sam_batch
from collectors.usa.sam import profile_scopes

def test_auto_profile_uses_bounded_deep_search():
    assert len(AUTO['countries'])==8
    assert AUTO['max_pages']==15 and AUTO['priority_max_pages']==20
    assert AUTO['sam_max_pages']==1 and AUTO['include_plans']

def test_sam_auto_rotation_daily_and_no_advance_on_failure(tmp_path):
    assert not reserve_sam_batch(tmp_path,key_available=False)['allowed']
    batch=reserve_sam_batch(tmp_path,key_available=True,today='2026-12-19')
    assert batch['start']==0 and batch['count']==3
    assert not reserve_sam_batch(tmp_path,key_available=True,today='2026-12-19')['allowed']
    assert not finish_sam_batch(tmp_path,batch,{'source_id':'us_sam','errors':[{'error_code':'http_429'}]})
    retry=reserve_sam_batch(tmp_path,key_available=True,today='2026-12-20')
    assert retry['start']==0
    assert finish_sam_batch(tmp_path,retry,{'source_id':'us_sam','errors':[],'sam_search':{'profile_scope_start':0,'scopes_attempted':3}})
    nxt=reserve_sam_batch(tmp_path,key_available=True,today='2026-12-21')
    assert nxt['start']==3

def test_cursor_corruption_fails_closed(tmp_path):
    path=tmp_path/'US'/'automatic_sam_cursor.json'
    path.parent.mkdir()
    path.write_text('invalid')
    assert reserve_sam_batch(tmp_path,key_available=True)['reason']=='sam_cursor_unavailable'


def test_selected_country_does_not_run_other_connectors(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from subprocess import CompletedProcess
    from scripts import tenderscout_sync

    args = SimpleNamespace(capture_root=tmp_path/'captures',output=tmp_path/'reports',
                           automatic=True,automatic_country='TH',automatic_lookback_days=2,countries=['ID','US'],
                           run_dir=[],plan_dir=[])
    commands = []
    def run(argv, **kwargs):
        commands.append(argv)
        return CompletedProcess(argv, 0, stdout='', stderr='')
    monkeypatch.setattr(tenderscout_sync.subprocess,'run',run)
    monkeypatch.setattr(tenderscout_sync,'ingest',lambda args:{})
    result = tenderscout_sync.collect(args)
    assert args.countries == ['TH']
    assert args.lookback_days == 2
    assert {entry['country'] for entry in result['live_sources']} == {'TH'}
    assert [argv[argv.index('--source')+1] for argv in commands] == [
        'th_egp','th_mea','th_world_bank','th_wb_projects',
    ]
