"""Use a fresh, already authenticated synchronous Playwright page on the internal PBX.

The browser runs the actual frontend. No responses or media are substituted.
The caller must inspect the returned 'ok' value. This module has no CLI.
"""
import re
import time
from urllib.parse import urlsplit


class ProbeError(Exception):
    """Only fixed diagnostic labels may be included in the result."""


def require(condition, label):
    if not condition:
        raise ProbeError(label)


def content(response):
    require(response.ok, 'http_' + str(response.status))
    result = response.json()
    require(type(result) is dict, 'response_format')
    return result


def run(page, url):
    """Exercise one internal conversation. Return counts and failure location only."""
    report = dict(ok=False, stage='origin', probe=False, starts=0, blocked_writes=0,
                  reloaded=False, progress=False, turns=0, price_answers=0, goodbye=False)
    endpoint = source = version = None
    armed = create = installed = False
    safe_states = {'starting', 'calling', 'ringing', 'answered', 'speaking', 'listening',
                   'thinking', 'connected', 'active', 'processing', 'stopping', 'completed',
                   'failed', 'stopped', 'busy', 'timeout', 'noanswer', 'no_answer', 'cancelled'}
    safe_kinds = {'price', 'retry', 'identity', 'goodbye', 'greeting', 'stock', 'collection', 'dialogue'}

    def gate(route):
        # Reject unplanned writes, including duplicate clicks or resubmissions after a reload.
        nonlocal armed, create
        request = route.request
        if request.method in ('GET', 'HEAD'):
            return route.fallback()
        allow = False
        if request.method == 'POST' and request.frame == page.main_frame:
            try:
                body = request.post_data_json
                valid = (type(body) is dict and body.get('confirm') is True
                         and bool(body.get('command_id')) and request.redirected_from is None)
                if valid and create and request.url == example:
                    create = False
                    allow = set(body) == {'confirm', 'command_id'}
                elif valid and armed and request.url == endpoint:
                    armed = False
                    allow = (report['probe'] and not report['starts'] and body.get('source_id') == source
                             and body.get('config_version') == version and not body.get('check_stock')
                             and set(body) <= {'confirm', 'command_id', 'source_id', 'config_version',
                                              'manager_version', 'check_stock'})
                    if allow:
                        report['starts'] += 1
            except Exception:
                allow = False
        if allow:
            return route.fallback()
        report['blocked_writes'] += 1
        route.abort('blockedbyclient')

    def response_at(target, method='GET'):
        return lambda r: r.request.method == method and r.url == target

    def check_mode(data):
        require(data.get('probe') is True, 'not_internal_probe')
        require(data.get('active') is False and data.get('available') is True, 'not_ready')
        require(data.get('config_version') is not None, 'publication_missing')
        return data

    def progress(data):
        require(data.get('probe') is True, 'probe_mode_changed')
        require(data.get('call_id') == call_id, 'call_changed')
        require(type(data.get('active')) is bool, 'missing_activity')
        turns = data.get('turns')
        require(type(turns) is int and turns >= report['turns'], 'invalid_turn_count')
        report['turns'] = turns
        state = data.get('status')
        report['status'] = state if state in safe_states else 'other'
        kinds = data.get('result_kinds')
        if type(kinds) is list:
            report['result_kinds'] = [k if k in safe_kinds else 'other' for k in kinds]
            report['price_answers'] = kinds.count('price')
            report['goodbye'] = bool(kinds and kinds[-1] == 'goodbye')
        facts = data.get('facts')
        if type(facts) is int and facts >= 0:
            report['facts'] = facts
        elif type(facts) is list and all(type(n) is int and n >= 0 for n in facts):
            report['facts'] = sum(facts)

    try:
        target = urlsplit(url)
        require(target.hostname and target.username is None and target.password is None and
                target.path in ('', '/') and not target.query and not target.fragment and
                (target.scheme == 'https' or (target.scheme == 'http' and target.hostname == '127.0.0.1')),
                'bad_test_origin')
        origin = target.scheme + '://' + target.netloc
        example = origin + '/api/iphone/example'
        page.route('**/*', gate)
        installed = True
        report['stage'] = 'empty_studio'
        with page.expect_response(response_at(origin + '/api/tree'), timeout=20000) as tree:
            page.goto(origin + '/', wait_until='domcontentloaded', timeout=20000)
        require(content(tree.value).get('managers') == [], 'studio_not_empty')
        require(page.url.split('?', 1)[0] == origin + '/', 'unexpected_navigation')
        report['stage'] = 'create_example'
        create = True
        with page.expect_response(response_at(example, 'POST'), timeout=30000) as created:
            page.locator('[data-act=iphone-example]').click(timeout=10000)
        cid = content(created.value).get('cid')
        require(type(cid) is str and re.fullmatch(r'[a-zA-Z0-9_-]{1,128}', cid), 'campaign_missing')
        endpoint = origin + '/api/campaigns/' + cid + '/iphone'
        report['stage'] = 'probe_gate'
        first = check_mode(content(page.request.get(endpoint, max_redirects=0, timeout=15000)))
        version = first['config_version']
        report['stage'] = 'open_confirmation'
        with page.expect_response(response_at(endpoint), timeout=20000) as checked:
            page.locator('[data-act=iphone-start]').click(timeout=15000)
        second = check_mode(content(checked.value))
        require(second['config_version'] == version, 'publication_changed')
        report['stage'] = 'approve_prices'
        prices = second.get('sources')
        require(type(prices) is list and len(prices) == 1 and prices[0].get('rows'), 'missing_prices')
        source = prices[0].get('id')
        require(type(source) is str and source, 'missing_price_source')
        modal = page.locator('#dialog[open]')
        modal.locator('.iphone-price summary').click(timeout=10000)
        modal.locator('.price-rows tbody tr').first.wait_for(state='visible', timeout=10000)
        approval = modal.locator('input[name=price]')
        require(not approval.is_checked(timeout=5000), 'prices_preapproved')
        approval.check(timeout=5000)
        require(approval.is_checked(timeout=5000), 'prices_not_approved')
        report['stage'] = 'last_probe_check'
        last = check_mode(content(page.request.get(endpoint, max_redirects=0, timeout=15000)))
        require(last['config_version'] == version and last.get('sources') == prices,
                'price_source_changed')
        require(not report['blocked_writes'], 'unexpected_write')
        report['probe'] = True
        report['stage'] = 'start'
        deadline = time.monotonic() + 180
        armed = True
        with page.expect_response(response_at(endpoint, 'POST'), timeout=30000) as started:
            modal.locator('button[type=submit]').click(timeout=10000)
        armed = False
        initial = content(started.value)
        call_id = initial.get('call_id')
        require(type(call_id) is str and call_id and report['starts'] == 1, 'no_call_id')
        require(initial.get('active') is True, 'call_not_active')
        stop = page.locator('[data-act=iphone-stop]')
        stop.wait_for(state='visible', timeout=8000)
        report['stage'] = 'reload'
        with page.expect_response(response_at(endpoint), timeout=20000) as resumed:
            page.reload(wait_until='domcontentloaded', timeout=20000)
        state = content(resumed.value)
        progress(state)
        require(state['active'], 'ended_before_reload')
        stop.wait_for(state='visible', timeout=8000)
        require(stop.get_attribute('data-id', timeout=5000) == call_id, 'wrong_stop_target')
        label = page.locator('#iphone [role=status]')
        require(label.is_visible() and label.inner_text(timeout=5000).strip(), 'status_not_visible')
        report['reloaded'] = True
        report['stage'] = 'await_completion'
        while state['active']:
            remaining = int((deadline - time.monotonic()) * 1000)
            require(remaining > 0, 'timeout')
            update = page.wait_for_event('response', predicate=response_at(endpoint), timeout=remaining)
            state = content(update)
            progress(state)
        stop.wait_for(state='hidden', timeout=6000)
        report['progress'] = ('Реплик собеседника — ' + str(report['turns'])) in label.inner_text(timeout=5000)
        report['stage'] = 'verify'
        require(report['starts'] == 1 and not report['blocked_writes'], 'unexpected_write')
        require(report['status'] == 'completed', 'call_incomplete')
        require(report['turns'] >= 2 and report['progress'], 'dialogue_incomplete')
        require('result_kinds' in report and 'facts' in report, 'quality_metrics_missing')
        require(report['price_answers'] >= 2 and report['facts'] >= 2, 'price_answers_missing')
        require(report['goodbye'], 'goodbye_missing')
        report.update(ok=True, stage='complete')
    except ProbeError as error:
        report['error'] = str(error)
    except Exception as error:
        report['error'] = type(error).__name__
    finally:
        armed = create = False
        if installed:
            try:
                page.unroute('**/*', gate)
            except Exception:
                report.update(ok=False, error='cleanup')
    return report
