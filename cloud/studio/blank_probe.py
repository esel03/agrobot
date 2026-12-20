"""Internal call for a published empty questionnaire and a scenario with conversation history."""
from uuid import uuid4
import time


def run(page,origin):
    assert origin=='http://127.0.0.1:8765'
    raw=page.request.get(origin+'/api/tree').json()
    assert not raw['managers']
    def write(path,body,verb='POST',code=200):
        response=page.request.fetch(origin+'/api'+path,method=verb,
            headers={'X-CSRF-Token':raw['csrf'],'Origin':origin},data=body,max_redirects=0)
        if response.status!=code:
            print('API status',verb,path.split('/')[-1],response.status,flush=True)
            raise AssertionError('unexpected status')
        return response.json()
    mid=write('/managers',dict(name='Дмитрий',template='blank'))['id']
    campaign=write('/managers/'+mid+'/campaigns',dict(name='Консультация мастерской',template='blank'))
    path='/campaigns/'+campaign['id']
    blocks=campaign['blocks']
    assert blocks['schema']['fields']==[] and blocks['dialogue']['collect'] is True
    blocks['dialogue'].update(role='Консультант автосервиса',goal='Уточнить марку автомобиля и характер поломки.',
                               script='Задавайте один уточняющий вопрос о ремонте автомобиля за один раз. Не повторяйте полученные данные.')
    c=write(path,dict(name=campaign['name'],version=campaign['version'],blocks=blocks),'PUT')
    preview=write(path+'/preview',dict(version=c['version'],manager_version=c['manager_version']))
    c=write(path+'/publish',dict(token=preview['token'],command_id=uuid4().hex))
    uri=origin+'/api'+path+'/iphone'
    def read():
        value=page.request.get(uri).json()
        assert value.get('probe') is True
        return value
    first=read()
    assert first['available'] and not first['sources'] and not first['active']
    data={'command_id':uuid4().hex,'config_version':c['published_version'],'manager_version':c['published_manager_version'],'source_id':None,'confirm':True}
    write(path+'/iphone',dict(data,number='unsupported'),code=422)
    write(path+'/iphone',dict(data,confirm=False),code=422)
    write(path+'/iphone',dict(data,config_version=data['config_version']+10),code=409)
    assert not read()['active']
    page.goto(origin+'/?manager='+mid+'&campaign='+c['id'],wait_until='networkidle')
    assert read()['probe'] and page.locator('[data-act=iphone-start]').is_enabled()
    page.locator('[data-act=iphone-start]').click()
    modal=page.locator('#dialog[open]')
    assert modal.locator('input[name=price]').count()==0
    assert read()['probe']
    with page.expect_response(lambda r:r.url==uri and r.request.method=='POST',timeout=20000) as action:
        modal.locator('button[type=submit]').click(timeout=10000)
    response=action.value
    state=response.json()
    assert state['probe'] and state['active']
    assert write(path+'/iphone',response.request.post_data_json)['call_id']==state['call_id']
    write(path+'/iphone',dict(data,command_id=uuid4().hex),code=409)
    write(path+'/iphone/stop',dict(call_id=uuid4().hex),code=409)
    print('One internal conversation. Invalid destination, stale version, duplicate and wrong stop rejected.',flush=True)
    deadline=time.monotonic()+175
    while state['active'] and time.monotonic()<deadline:
        page.wait_for_timeout(1700)
        state=read()
    kinds=state.get('result_kinds',[])
    return dict(ok=state['status']=='completed' and kinds.count('dialogue')>=2 and kinds[-1]=='goodbye',
                status=state['status'],kinds=kinds,turns=state['turns'])
