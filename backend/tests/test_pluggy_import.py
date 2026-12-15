"""Open Finance (Pluggy) — etapa 3: lançamentos do banco → "Revisar importados"."""
from datetime import date, timedelta

import pytest

from app.core.db import session
from app.core.security import decrypt_field
from app.models import BankConnection, BankTransaction, Expense, PluggyConfig, Tenant, User
from app.services import open_finance as of
from app.services import pluggy as pg
from conftest import API
from test_pluggy import _save
from test_pluggy_items import ITEM, _ready, bank  # noqa: F401  (fixture)

TODAY = date.today()


def day(n_ago: int) -> str:
    return f'{(TODAY - timedelta(days=n_ago)).isoformat()}T15:00:00.000Z'


@pytest.fixture()
def txs(bank):  # noqa: F811
    """Acrescenta /transactions à Pluggy de mentira: {account_id: [lançamentos]}."""
    data: dict[str, list] = {}
    state = {'fail': False}
    data_state = state
    inner = pg._http

    def http(method, path, body=None, api_key=None):
        if path.startswith('/transactions?'):
            raise pg.PluggyError('A Pluggy respondeu 410.', 410)  # endpoint antigo desligado
        if path.startswith('/v2/transactions?'):
            params = dict(p.split('=', 1) for p in path.split('?', 1)[1].split('&'))
            if state['fail']:
                raise pg.PluggyError('A Pluggy respondeu 500.', 500)
            since = params.get('dateFrom', '')[:10]
            rows = [t for t in data.get(params['accountId'], []) if t['date'][:10] >= since]
            start = int(params.get('after', 0))  # páginas de 2 para exercitar o cursor
            nxt = f"?accountId={params['accountId']}&after={start + 2}" if start + 2 < len(rows) else None
            return {'results': rows[start:start + 2], 'next': nxt}
        return inner(method, path, body, api_key)
    pg._http = http
    data['__state__'] = data_state  # type: ignore[assignment]
    return data


def _connect(client, family, bank, txs, months=1, card_digits=None):  # noqa: F811
    _ready(client, family)
    card = None
    if card_digits:
        card = family.post('/cards', json={'supports_credit': True, 'last_digits': card_digits, 'bank': 'Nubank',
                                           'due_day': 10, 'best_buy_day': 3}).json()['card']
    bank['add'](ITEM)
    acc, cc = f'{ITEM[:8]}-acc', f'{ITEM[:8]}-cc'
    txs.setdefault(acc, [])
    txs.setdefault(cc, [])
    return acc, cc, card


def _post_item(family, months=None):
    body = {'item_id': ITEM, **({'months': months} if months else {})}
    r = family.post('/pluggy/items', json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_import_classifies_what_arrives(client, family, bank, txs):  # noqa: F811
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    family.post('/expenses', json={'description': 'Padaria', 'amount': '23.40', 'category': 'Alimentação',
                                   'payment_method': 'PIX', 'date': (TODAY - timedelta(days=2)).isoformat()})
    txs[acc] += [
        {'id': 't-pix', 'type': 'DEBIT', 'amount': -150.0, 'date': day(1), 'description': 'PIX Maria Mercado',
         'paymentData': {'paymentMethod': 'PIX'}, 'status': 'POSTED'},
        {'id': 't-pad', 'type': 'DEBIT', 'amount': -23.4, 'date': day(1), 'description': 'PADARIA DO ZE'},
        {'id': 't-fat', 'type': 'DEBIT', 'amount': -900.0, 'date': day(3), 'description': 'Pagamento de fatura',
         'category': 'Credit card payment'},
        {'id': 't-sal', 'type': 'CREDIT', 'amount': 5000.0, 'date': day(4), 'description': 'Salário'},
        {'id': 't-old', 'type': 'DEBIT', 'amount': -10.0, 'date': day(80), 'description': 'Antigo'},
    ]
    txs[cc] += [
        {'id': 'c-tv', 'type': 'DEBIT', 'amount': 300.0, 'date': day(5), 'description': 'LOJA TV 1/3',
         'status': 'PENDING', 'creditCardMetadata': {'installmentNumber': 1, 'totalInstallments': 3,
                                                     'totalAmount': 900.0, 'purchaseDate': day(5)}},
        {'id': 'c-pay', 'type': 'CREDIT', 'amount': -900.0, 'date': day(3), 'description': 'Pagamento recebido'},
    ]
    r = _post_item(family, months=1)
    assert '2 lançamento(s) para revisar' in r['message']
    assert BankConnection.query.first().import_from == of.months_back(TODAY, 1)

    pend = family.get('/pluggy/transactions').json()
    assert pend['counts'] == {'pending': 2, 'duplicate': 1, 'ignored': 1, 'imported': 0}
    by = {t['description']: t for t in pend['items']}
    assert by['PIX Maria Mercado']['payment_method'] == 'PIX' and by['PIX Maria Mercado']['amount'] == 150.0
    tv = by['LOJA TV 1/3']
    assert tv['payment_method'] == 'Cartão de Crédito' and tv['installment'] == {'number': 1, 'total': 3}
    assert tv['card_id'] == card['id'] and tv['bank_pending'] is True
    dup = family.get('/pluggy/transactions?status=duplicate').json()['items'][0]
    assert dup['description'] == 'PADARIA DO ZE' and dup['expense']['description'] == 'Padaria'
    ign = family.get('/pluggy/transactions?status=ignored').json()['items'][0]
    assert 'fatura' in ign['reason']
    assert family.get('/pluggy/config').json()['to_review'] == 2
    assert Expense.query.count() == 1  # nada foi lançado sozinho
    session.remove()


def test_approve_creates_expenses_like_the_site(client, family, other_family, bank, txs):  # noqa: F811
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    txs[acc].append({'id': 't-pix', 'type': 'DEBIT', 'amount': -150.0, 'date': day(1),
                     'description': 'PIX Maria Mercado', 'paymentData': {'paymentMethod': 'PIX'}})
    txs[cc].append({'id': 'c-tv', 'type': 'DEBIT', 'amount': 300.0, 'date': day(5), 'description': 'LOJA TV',
                    'creditCardMetadata': {'installmentNumber': 1, 'totalInstallments': 3, 'totalAmount': 900.0,
                                           'purchaseDate': day(5)}})
    _post_item(family)
    items = {t['description']: t for t in family.get('/pluggy/transactions').json()['items']}
    pix, tv = items['PIX Maria Mercado'], items['LOJA TV']
    # outra família não aprova os meus lançamentos
    other = other_family.post('/pluggy/transactions/approve', json={'items': [{'id': pix['id'], 'category': 'Lazer'}]})
    assert other.status_code in (403, 404)
    r = family.post('/pluggy/transactions/approve', json={'items': [
        {'id': pix['id'], 'category': 'alimentação', 'description': 'Feira da Maria'},
        {'id': tv['id'], 'category': '  Eletrônicos  '}]})
    assert r.status_code == 200, r.text
    assert r.json()['imported'] == 2
    feira = Expense.query.filter_by(description='Feira da Maria').one()
    assert feira.payment_method == 'PIX' and feira.paid is True and feira.bank == 'Nubank'
    parcelas = Expense.query.filter_by(description='LOJA TV').order_by(Expense.installment_number).all()
    assert [float(p.amount) for p in parcelas] == [300.0, 300.0, 300.0]
    assert all(p.card_id == card['id'] and p.category == 'Eletrônicos' and not p.paid for p in parcelas)  # nova
    assert Expense.query.filter_by(description='Feira da Maria').one().category == 'Alimentação'  # grafia da lista
    parcela_ids = [p.id for p in parcelas]
    counts = family.get('/pluggy/transactions').json()['counts']
    assert counts['pending'] == 0 and counts['imported'] == 2
    # aprovar de novo não duplica
    family.post('/pluggy/transactions/approve', json={'items': [{'id': pix['id'], 'category': 'Lazer'}]})
    assert Expense.query.filter_by(description='Feira da Maria').count() == 1
    session.remove()

    # mês seguinte: a parcela 2/3 chega e é reconhecida como já lançada
    txs[cc].append({'id': 'c-tv2', 'type': 'DEBIT', 'amount': 300.0, 'date': day(0), 'description': 'LOJA TV',
                    'creditCardMetadata': {'installmentNumber': 2, 'totalInstallments': 3, 'purchaseDate': day(5)}})
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    dup = family.get('/pluggy/transactions?status=duplicate').json()['items']
    assert [d['description'] for d in dup] == ['LOJA TV']
    assert dup[0]['expense']['id'] == parcela_ids[1]
    session.remove()


def test_ignore_and_restore(client, family, bank, txs):  # noqa: F811
    acc, _cc, _ = _connect(client, family, bank, txs)
    txs[acc].append({'id': 't-1', 'type': 'DEBIT', 'amount': -50.0, 'date': day(1), 'description': 'Uber'})
    _post_item(family)
    tid = family.get('/pluggy/transactions').json()['items'][0]['id']
    assert family.post('/pluggy/transactions/ignore', json={'ids': [tid]}).status_code == 200
    assert family.get('/pluggy/transactions?status=ignored').json()['items'][0]['reason'] == 'Ignorado por você.'
    assert family.post('/pluggy/transactions/restore', json={'ids': [tid]}).status_code == 200
    assert family.get('/pluggy/transactions').json()['counts']['pending'] == 1
    assert family.post('/pluggy/transactions/ignore', json={'ids': [tid, 99999]}).status_code == 404
    session.remove()


def test_webhook_brings_new_transactions_and_drops_vanished(client, family, bank, txs):  # noqa: F811
    acc, cc, _ = _connect(client, family, bank, txs)
    txs[cc].append({'id': 'c-pend', 'type': 'DEBIT', 'amount': 80.0, 'date': day(1), 'description': 'IFOOD',
                    'status': 'PENDING'})
    _post_item(family)
    cfg = PluggyConfig.query.first()
    url, headers = f'{API}/pluggy/webhook/{cfg.hook_token}', {
        'X-FinFam-Hook': decrypt_field(cfg.hook_secret), 'CF-Connecting-IP': '52.67.145.81'}
    session.remove()
    # o banco troca a compra pendente pela lançada (id novo) e chega uma nova
    txs[cc][:] = [{'id': 'c-post', 'type': 'DEBIT', 'amount': 80.0, 'date': day(1), 'description': 'IFOOD',
                   'status': 'POSTED'},
                  {'id': 'c-new', 'type': 'DEBIT', 'amount': 35.0, 'date': day(0), 'description': 'Farmácia'}]
    assert client.post(url, headers=headers, json={'event': 'transactions/created', 'itemId': ITEM}).status_code == 200
    items = family.get('/pluggy/transactions').json()['items']
    assert sorted(t['description'] for t in items) == ['Farmácia', 'IFOOD']
    assert BankTransaction.query.filter_by(pluggy_id='c-pend').count() == 0
    session.remove()


def test_window_choice_and_cron_sync(client, family, bank, txs):  # noqa: F811
    acc, _cc, _ = _connect(client, family, bank, txs)
    txs[acc] += [{'id': 't-50', 'type': 'DEBIT', 'amount': -10.0, 'date': day(50), 'description': 'Dois meses'},
                 {'id': 't-200', 'type': 'DEBIT', 'amount': -10.0, 'date': day(200), 'description': 'Muito antigo'}]
    assert family.post('/pluggy/items', json={'item_id': ITEM, 'months': 2}).status_code == 422  # 1, 3, 6 ou 12
    _post_item(family, months=3)
    assert [t['description'] for t in family.get('/pluggy/transactions').json()['items']] == ['Dois meses']
    # o script do cron relê quem está há mais de N horas sem leitura
    txs[acc].append({'id': 't-0', 'type': 'DEBIT', 'amount': -12.0, 'date': day(0), 'description': 'Hoje'})
    session.query(BankConnection).update({'tx_synced_at': None})
    session.commit()
    assert of.sync_stale(max_age_hours=24) == 1
    assert of.sync_stale(max_age_hours=24) == 0  # acabou de ler
    session.remove()


def test_disconnect_keeps_approved_expenses(client, family, bank, txs):  # noqa: F811
    acc, _cc, _ = _connect(client, family, bank, txs)
    txs[acc].append({'id': 't-1', 'type': 'DEBIT', 'amount': -50.0, 'date': day(1), 'description': 'Uber'})
    txs[acc].append({'id': 't-2', 'type': 'DEBIT', 'amount': -20.0, 'date': day(1), 'description': 'Café'})
    conn = _post_item(family)['item']
    tid = next(t['id'] for t in family.get('/pluggy/transactions').json()['items'] if t['description'] == 'Uber')
    family.post('/pluggy/transactions/approve', json={'items': [{'id': tid, 'category': 'Transporte'}]})
    assert family.delete(f"/pluggy/items/{conn['id']}").status_code == 200
    assert BankTransaction.query.count() == 0  # dados do banco apagados
    assert Expense.query.filter_by(description='Uber').count() == 1  # a despesa aprovada é sua
    _save(family)  # chave continua
    session.remove()


def test_bank_is_saved_even_if_transactions_fail(client, family, bank, txs):  # noqa: F811
    acc, _cc, _ = _connect(client, family, bank, txs)
    for i in range(5):  # mais de uma página
        txs[acc].append({'id': f't-{i}', 'type': 'DEBIT', 'amount': -(10.0 + i), 'date': day(i), 'description': f'Compra {i}'})
    txs['__state__']['fail'] = True
    r = family.post('/pluggy/items', json={'item_id': ITEM})
    assert r.status_code == 200, r.text  # banco e contas ficam salvos
    assert BankConnection.query.one().needs_sync is True
    session.remove()
    txs['__state__']['fail'] = False
    assert family.get('/pluggy/transactions').json()['counts']['pending'] == 5  # a próxima leitura traz tudo
    session.remove()


def test_real_bank_cases(client, family, bank, txs):  # noqa: F811
    """Casos vistos no banco real: boleto da conta não casa com despesa do cartão; saldo da fatura
    anterior é ignorado; reclassifica o que foi classificado sozinho; nome do banco no Meu Pluggy."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    when = (TODAY - timedelta(days=2)).isoformat()
    family.post('/expenses', json={'description': 'Taxa Anuidade', 'amount': '17.25', 'category': 'Outros',
                                   'payment_method': 'Cartão de Crédito', 'card_id': card['id'], 'date': when})
    # boleto de OUTRO valor (o de 17,25 pagaria a fatura: test_boleto_pays_invoice_of_card_not_connected)
    txs[acc].append({'id': 'b-1', 'type': 'DEBIT', 'amount': -23.4, 'date': day(1), 'description': 'PAGAMENTO DE BOLETO'})
    txs[cc] += [{'id': 'c-1', 'type': 'DEBIT', 'amount': 17.25, 'date': day(1), 'description': 'ANUIDADE NAC'},
                {'id': 'c-2', 'type': 'DEBIT', 'amount': 99.0, 'date': day(1), 'description': 'TOTAL DA FATURA ANTERIOR'}]
    conn = _post_item(family)['item']
    pend = [t['description'] for t in family.get('/pluggy/transactions').json()['items']]
    assert pend == ['PAGAMENTO DE BOLETO']  # não casou com a anuidade do cartão
    dup = family.get('/pluggy/transactions?status=duplicate').json()['items']
    assert [d['description'] for d in dup] == ['ANUIDADE NAC']
    ign = family.get('/pluggy/transactions?status=ignored').json()['items']
    assert [i['description'] for i in ign] == ['TOTAL DA FATURA ANTERIOR']

    # "Revisar" num duplicado o trava como pendente: a próxima leitura não o reclassifica
    family.post('/pluggy/transactions/restore', json={'ids': [dup[0]['id']]})
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    assert family.get('/pluggy/transactions').json()['counts']['pending'] == 2

    # nome do banco (Meu Pluggy vem como "MeuPluggy") vai nas despesas lançadas
    r = family.put(f"/pluggy/items/{conn['id']}", json={'bank_name': 'Caixa'})
    assert r.status_code == 200 and r.json()['item']['bank_name'] == 'Caixa'
    assert 'Caixa Econômica Federal' in family.get('/pluggy/items').json()['banks']
    boleto = next(t for t in family.get('/pluggy/transactions').json()['items'] if t['description'] == 'PAGAMENTO DE BOLETO')
    assert boleto['bank_name'] == 'Caixa'
    family.post('/pluggy/transactions/approve', json={'items': [{'id': boleto['id'], 'category': 'Outros'}]})
    assert Expense.query.filter_by(description='PAGAMENTO DE BOLETO').one().bank == 'Caixa'
    session.remove()


def test_auto_import_launches_and_pending_to_posted_does_not_double(client, family, bank, txs):  # noqa: F811
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    txs[cc].append({'id': 'c-pend', 'type': 'DEBIT', 'amount': 80.0, 'date': day(1), 'description': 'IFOOD',
                    'status': 'PENDING'})
    txs[acc].append({'id': 't-fat', 'type': 'DEBIT', 'amount': -500.0, 'date': day(2), 'description': 'Pagamento de fatura'})
    conn = _post_item(family)['item']
    r = family.put(f"/pluggy/items/{conn['id']}", json={'auto_import': True})
    assert r.status_code == 200 and r.json()['item']['auto_import'] is True
    assert '1 lançamento(s) lançado(s) agora' in r.json()['message']
    assert Expense.query.filter_by(description='IFOOD').count() == 1
    assert Expense.query.filter_by(description='Pagamento de fatura').count() == 0  # ignorado continua fora
    session.remove()
    # o banco troca a compra pendente pela lançada (id novo) e chega uma nova: lança só a nova
    txs[cc][:] = [{'id': 'c-post', 'type': 'DEBIT', 'amount': 80.0, 'date': day(1), 'description': 'IFOOD'},
                  {'id': 'c-new', 'type': 'DEBIT', 'amount': 25.0, 'date': day(0), 'description': 'Padaria'}]
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    family.get('/pluggy/items')
    assert Expense.query.filter_by(description='IFOOD').count() == 1
    assert Expense.query.filter_by(description='Padaria').count() == 1
    lancados = family.get('/pluggy/transactions?status=imported').json()['items']
    assert {t['description'] for t in lancados} == {'Padaria'} | ({'IFOOD'} & {t['description'] for t in lancados})
    assert family.get('/pluggy/transactions?status=duplicate').json()['counts']['duplicate'] == 1  # IFOOD lançado
    session.remove()


def test_webhook_starts_background_sync(client, family, bank, txs, monkeypatch):  # noqa: F811
    acc, _cc, _ = _connect(client, family, bank, txs)
    _post_item(family)
    started = []
    monkeypatch.setattr(of, 'BACKGROUND', True)
    monkeypatch.setattr(of.threading, 'Thread', lambda target, args, **kw: type(
        'T', (), {'start': lambda self: started.append(args)})())
    cfg = PluggyConfig.query.first()
    url, headers = f'{API}/pluggy/webhook/{cfg.hook_token}', {
        'X-FinFam-Hook': decrypt_field(cfg.hook_secret), 'CF-Connecting-IP': '52.67.145.81'}
    uid = cfg.user_id
    session.remove()
    client.post(url, headers=headers, json={'event': 'transactions/created', 'itemId': ITEM})
    client.post(url, headers=headers, json={'event': 'transactions/created', 'itemId': ITEM})
    assert started == [(uid,)]  # a rajada vira uma leitura só
    assert of._bg_state[uid] == 'again'
    of._bg_state.clear()
    # a leitura em si (o que a thread roda)
    txs[acc].append({'id': 't-bg', 'type': 'DEBIT', 'amount': -9.0, 'date': day(0), 'description': 'Café'})
    monkeypatch.setattr(of, 'DEBOUNCE_SECONDS', 0)
    of._bg_state[uid] = 'running'
    of._bg_run(uid)
    assert BankTransaction.query.filter_by(pluggy_id='t-bg').count() == 1 and uid not in of._bg_state
    session.remove()


def test_bill_of():
    assert of.bill_of(date(2026, 10, 5), 3, 10) == (2026, 11)   # depois do fechamento → próxima
    assert of.bill_of(date(2026, 10, 2), 3, 10) == (2026, 10)
    assert of.bill_of(date(2026, 10, 5), 28, 5) == (2026, 11)   # fecha 28/10, vence 05/11
    assert of.bill_of(date(2026, 10, 30), 28, 5) == (2026, 12)
    assert of.bill_of(date(2026, 12, 20), 10, 17) == (2027, 1)


def test_card_bill_month_from_bank_and_bill_payment_reconciled(client, family, bank, txs):  # noqa: F811
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    # o banco fecha dia 3 e vence dia 10; o cartão no FinFam estava com melhor dia 3/vence 10 do teste,
    # mude para algo errado para ver o banco corrigir
    family.put(f"/cards/{card['id']}", json={'supports_credit': True, 'last_digits': '5162', 'bank': 'Nubank',
                                              'due_day': 25, 'best_buy_day': 20})
    bank['accounts'][ITEM][1]['creditData'] = {'creditLimit': 5000, 'balanceCloseDate': '2026-11-03T03:00:00Z',
                                               'balanceDueDate': '2026-11-10T03:00:00Z'}
    d = TODAY - timedelta(days=2)
    iso = f'{d.isoformat()}T15:00:00.000Z'
    txs[cc].append({'id': 'c-cativa', 'type': 'DEBIT', 'amount': 1597.76, 'date': iso, 'description': 'CATIVA',
                    'status': 'PENDING', 'creditCardMetadata': {'installmentNumber': 9, 'totalInstallments': 10}})
    _post_item(family)
    c = next(c for c in family.get('/cards?light=true').json()['cards'] if c['id'] == card['id'])
    assert (c['best_buy_day'], c['due_day']) == (3, 10)  # vencimento e melhor dia vêm do banco
    tx = family.get('/pluggy/transactions').json()['items'][0]
    family.post('/pluggy/transactions/approve', json={'items': [{'id': tx['id'], 'category': 'Outros'}]})
    e = Expense.query.filter(Expense.description.like('CATIVA%'), Expense.installment_number == 9).one()
    assert (e.year, e.month) == of.bill_of(d, 3, 10)  # na fatura que o banco diz
    bill_y, bill_m = e.year, e.month
    session.remove()

    # a conta paga essa fatura: o FinFam reconhece e marca a fatura como paga
    pay = date(bill_y, bill_m, 9)
    txs[acc].append({'id': 't-pag', 'type': 'DEBIT', 'amount': -1597.76, 'date': f'{min(pay, TODAY).isoformat()}T12:00:00Z',
                     'description': 'PAGAMENTO CARTAO CREDITO BCE CARTAO MASTER'})
    if pay > TODAY:  # fatura futura: o pagamento ainda não aconteceu; simula a fatura no mês corrente
        session.query(Expense).filter(Expense.description.like('CATIVA%'), Expense.installment_number == 9).update(
            {'year': TODAY.year, 'month': TODAY.month}, synchronize_session=False)
        session.commit()
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    ign = family.get('/pluggy/transactions?status=ignored').json()['items']
    pag = next(t for t in ign if t['description'].startswith('PAGAMENTO CARTAO'))
    assert 'fatura marcada como paga' in pag['reason']
    assert Expense.query.filter(Expense.description.like('CATIVA%'), Expense.installment_number == 9).one().paid is True
    assert Expense.query.filter(Expense.description.like('PAGAMENTO%')).count() == 0
    session.remove()


def test_card_window_counts_by_bill(client, family, bank, txs):  # noqa: F811
    """'1 mês' no cartão: compra de antes do início que vence numa fatura do período entra."""
    acc, cc, _ = _connect(client, family, bank, txs, card_digits='5162')
    bank['accounts'][ITEM][1]['creditData'] = {'creditLimit': 5000, 'balanceCloseDate': '2026-11-03T03:00:00Z',
                                               'balanceDueDate': '2026-11-10T03:00:00Z'}
    start = of.months_back(TODAY, 1)
    # uma compra 10 dias antes do início (a fatura dela pode vencer depois do início) e uma bem antiga
    inside = start - timedelta(days=10)
    old = start - timedelta(days=50)
    txs[cc] += [{'id': 'c-in', 'type': 'DEBIT', 'amount': 30.0, 'date': f'{inside.isoformat()}T15:00:00Z', 'description': 'Antes mas na fatura'},
                {'id': 'c-old', 'type': 'DEBIT', 'amount': 40.0, 'date': f'{old.isoformat()}T15:00:00Z', 'description': 'Fatura velha'}]
    _post_item(family, months=1)
    got = {t['description']: t['bill'] for t in family.get('/pluggy/transactions').json()['items']}
    by, bm = of.bill_of(inside, 3, 10)
    keep = date(by, bm, 10) >= start
    assert ('Antes mas na fatura' in got) == keep
    assert 'Fatura velha' not in got
    session.remove()


def test_meupluggy_case_bills_from_bank(client, family, bank, txs, monkeypatch):  # noqa: F811
    """Caso real (Meu Pluggy, sem dias de fechamento): CATIVA 7/10, 8/10 pagas pela conta; 9/10 em aberto."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    due1, due2 = TODAY - timedelta(days=48), TODAY - timedelta(days=18)
    bills = [{'id': 'b-1', 'dueDate': f'{due1.isoformat()}T03:00:00Z', 'totalAmount': 1597.76},
             {'id': 'b-2', 'dueDate': f'{due2.isoformat()}T03:00:00Z', 'totalAmount': 1597.76}]
    inner = pg._http

    def http(method, path, body=None, api_key=None):
        if path.startswith('/bills?'):
            return {'results': bills}
        return inner(method, path, body, api_key)
    monkeypatch.setattr(pg, '_http', http)

    def iso(d):
        return f'{d.isoformat()}T15:00:00Z'
    txs[cc] += [
        {'id': 'c7', 'type': 'DEBIT', 'amount': 1597.76, 'date': iso(TODAY - timedelta(days=80)), 'description': 'CATIVA',
         'creditCardMetadata': {'installmentNumber': 7, 'totalInstallments': 10, 'billId': 'b-1'}},
        {'id': 'c8', 'type': 'DEBIT', 'amount': 1597.76, 'date': iso(TODAY - timedelta(days=53)), 'description': 'CATIVA',
         'creditCardMetadata': {'installmentNumber': 8, 'totalInstallments': 10, 'billId': 'b-2'}},
        {'id': 'c9', 'type': 'DEBIT', 'amount': 1597.76, 'date': iso(TODAY - timedelta(days=22)), 'description': 'CATIVA',
         'status': 'PENDING', 'creditCardMetadata': {'installmentNumber': 9, 'totalInstallments': 10}},
    ]
    txs[acc] += [
        {'id': 'p1', 'type': 'DEBIT', 'amount': -1597.76, 'date': iso(due1 - timedelta(days=2)),
         'description': 'PAGAMENTO CARTAO CREDITO BCE CARTAO MASTER'},
        {'id': 'p2', 'type': 'DEBIT', 'amount': -1597.76, 'date': iso(due2 + timedelta(days=1)),
         'description': 'PAGAMENTO CARTAO CREDITO BCE CARTAO MASTER'},
    ]
    _post_item(family, months=3)
    pend = family.get('/pluggy/transactions').json()['items']
    bills_seen = sorted(t['bill'] for t in pend)
    nxt = of.add_months(due2, 1)
    assert bills_seen == sorted([f'{due1.month:02d}/{due1.year}', f'{due2.month:02d}/{due2.year}',
                                 f'{nxt.month:02d}/{nxt.year}'])
    # lança as compras depois de o pagamento ter chegado: a conciliação é refeita
    family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'} for t in pend]})
    rows = {e.installment_number: (e.month, e.paid) for e in Expense.query.filter(Expense.description.like('CATIVA%')).all()}
    assert rows == {7: (due1.month, True), 8: (due2.month, True), 9: (nxt.month, False),
                    10: (of.add_months(nxt, 1).month, False)}  # a 7/10 cria a série; 8 e 9 já estavam
    ign = family.get('/pluggy/transactions?status=ignored').json()['items']
    assert all('fatura marcada como paga' in t['reason'] for t in ign) and len(ign) == 2
    session.remove()


def test_imported_expense_moves_to_bank_bill(client, family, bank, txs, monkeypatch):  # noqa: F811
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    d = TODAY - timedelta(days=5)
    txs[cc].append({'id': 'c9', 'type': 'DEBIT', 'amount': 1597.76, 'date': f'{d.isoformat()}T15:00:00Z',
                    'description': 'CATIVA', 'status': 'PENDING',
                    'creditCardMetadata': {'installmentNumber': 9, 'totalInstallments': 10}})
    _post_item(family)
    t = family.get('/pluggy/transactions').json()['items'][0]
    family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'}]})
    session.remove()
    # o banco passa a informar as faturas (a última venceu um mês antes da compra)
    inner = pg._http
    monkeypatch.setattr(pg, '_http', lambda m, p, b=None, k=None: {'results': [
        {'id': 'b-x', 'dueDate': f'{of.add_months(d, -1).isoformat()}T03:00:00Z', 'totalAmount': 10}]}
        if p.startswith('/bills?') else inner(m, p, b, k))
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    family.get('/pluggy/transactions?status=imported')
    e = Expense.query.filter(Expense.description.like('CATIVA%'), Expense.installment_number == 9).one()
    nxt = of.add_months(of.add_months(d, -1), 1)
    while nxt < d + timedelta(days=7):
        nxt = of.add_months(nxt, 1)
    assert (e.year, e.month) == (nxt.year, nxt.month)
    session.remove()


def test_pending_goes_to_open_bill_and_moved_expense_is_unpaid(client, family, bank, txs, monkeypatch):  # noqa: F811
    """Dados reais do Santander (Meu Pluggy): faturas vencem dia 12; a 9/10 pendente sem billId
    caía na fatura já fechada e era marcada como paga pelo pagamento dela."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    closed = date(TODAY.year, TODAY.month, 12) if TODAY.day > 12 else of.add_months(date(TODAY.year, TODAY.month, 12), -1)
    prev = of.add_months(closed, -1)
    bills = [{'id': 'b-prev', 'dueDate': f'{prev.isoformat()}T03:00:00Z', 'totalAmount': 1597.76},
             {'id': 'b-closed', 'dueDate': f'{closed.isoformat()}T03:00:00Z', 'totalAmount': 1597.76}]
    inner = pg._http
    monkeypatch.setattr(pg, '_http', lambda m, p, b=None, k=None: {'results': bills} if p.startswith('/bills?')
                        else inner(m, p, b, k))

    def iso(d):
        return f'{d.isoformat()}T15:00:00Z'
    c8_date = closed - timedelta(days=38)
    c9_date = closed - timedelta(days=7)  # antes do vencimento da fechada, mas está pendente → em aberto
    txs[cc] += [{'id': 'c8', 'type': 'DEBIT', 'amount': 1597.76, 'date': iso(c8_date), 'description': 'CATIVA',
                 'creditCardMetadata': {'installmentNumber': 8, 'totalInstallments': 10, 'billId': 'b-closed'}},
                {'id': 'c9', 'type': 'DEBIT', 'amount': 1597.76, 'date': iso(c9_date), 'description': 'CATIVA',
                 'status': 'PENDING', 'creditCardMetadata': {'installmentNumber': 9, 'totalInstallments': 10}}]
    txs[acc].append({'id': 'pay', 'type': 'DEBIT', 'amount': -1597.76, 'date': iso(closed - timedelta(days=3)),
                     'description': 'PAGAMENTO CARTAO CREDITO BCE CARTAO MASTER'})
    _post_item(family, months=3)
    pend = family.get('/pluggy/transactions').json()['items']
    nxt = of.add_months(closed, 1)
    assert {t['installment']['number']: t['bill'] for t in pend} == {
        8: f'{closed.month:02d}/{closed.year}', 9: f'{nxt.month:02d}/{nxt.year}'}
    family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'} for t in pend]})
    got = {e.installment_number: (e.month, e.paid) for e in Expense.query.filter(Expense.description.like('CATIVA%')).all()}
    assert got == {8: (closed.month, True), 9: (nxt.month, False), 10: (of.add_months(nxt, 1).month, False)}

    # série lançada uma fatura antes (regra antiga) e paga: volta para a certa, não paga
    for e in Expense.query.filter(Expense.description.like('CATIVA%')).all():
        e.month, e.year = of.add_months(date(e.year, e.month, 1), -1).month, of.add_months(date(e.year, e.month, 1), -1).year
        e.paid = True
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    family.get('/pluggy/transactions?status=imported')
    got = {e.installment_number: (e.month, e.paid) for e in Expense.query.filter(Expense.description.like('CATIVA%')).all()}
    assert got[8] == (closed.month, True) and got[9] == (nxt.month, False) and got[10][1] is False
    session.remove()


def test_caixa_suggestions_and_boleto_pays_bill(client, family, bank, txs, monkeypatch):  # noqa: F811
    """Caixa (Meu Pluggy): boleto/débito automático → PIX; categoria pela descrição; o boleto de
    R$ 17,25 paga a fatura do cartão de R$ 17,25 (só a anuidade) e não vira despesa."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    due = TODAY - timedelta(days=17)
    monkeypatch.setattr(pg, '_http', (lambda inner: lambda m, p, b=None, k=None: {'results': [
        {'id': 'b-anuid', 'dueDate': f'{due.isoformat()}T03:00:00Z', 'totalAmount': 17.25}]}
        if p.startswith('/bills?') else inner(m, p, b, k))(pg._http))

    def iso(d):
        return f'{d.isoformat()}T15:00:00Z'
    txs[acc] += [
        {'id': 'a1', 'type': 'DEBIT', 'amount': -1900.55, 'date': iso(TODAY - timedelta(days=5)), 'description': 'DEBITO PRESTACAO HAB'},
        {'id': 'a2', 'type': 'DEBIT', 'amount': -35.94, 'date': iso(TODAY - timedelta(days=7)), 'description': 'MENSALIDADE CESTA SERVICO'},
        {'id': 'a3', 'type': 'DEBIT', 'amount': -200.0, 'date': iso(TODAY - timedelta(days=14)), 'description': 'PAGAMENTO DE BOLETO'},
        {'id': 'a4', 'type': 'DEBIT', 'amount': -17.25, 'date': iso(due - timedelta(days=1)), 'description': 'PAGAMENTO DE BOLETO'},
        {'id': 'a5', 'type': 'DEBIT', 'amount': -89.0, 'date': iso(TODAY - timedelta(days=3)), 'description': 'COMPRA CARTAO DEB - POSTO SHELL'},
        {'id': 'a6', 'type': 'DEBIT', 'amount': -29.9, 'date': iso(TODAY - timedelta(days=4)), 'description': 'DEB PIX QR COD DIN'},
    ]
    txs[cc].append({'id': 'c-an', 'type': 'DEBIT', 'amount': 17.25, 'date': iso(due - timedelta(days=20)),
                    'description': 'ANUIDADE NAC DIFERENCIADA', 'creditCardMetadata': {'billId': 'b-anuid',
                                                                                      'installmentNumber': 7, 'totalInstallments': 12}})
    _post_item(family, months=3)
    items = {(t['description'], t['amount']): t for t in family.get('/pluggy/transactions').json()['items']}
    sug = {k: (t['payment_method'], t['category']) for k, t in items.items()}
    assert sug[('DEBITO PRESTACAO HAB', 1900.55)] == ('PIX', 'Moradia')
    assert sug[('MENSALIDADE CESTA SERVICO', 35.94)] == ('PIX', 'Outros')
    assert sug[('PAGAMENTO DE BOLETO', 200.0)] == ('PIX', 'Outros')        # boleto comum: fica para revisar
    assert sug[('COMPRA CARTAO DEB - POSTO SHELL', 89.0)] == ('Cartão de Débito', 'Transporte')
    assert sug[('DEB PIX QR COD DIN', 29.9)][0] == 'PIX'
    assert ('PAGAMENTO DE BOLETO', 17.25) not in items                    # pagou a fatura de 17,25
    ign = family.get('/pluggy/transactions?status=ignored').json()['items']
    assert any(t['amount'] == 17.25 and 'Pagamento da fatura' in t['reason'] for t in ign)
    # lançando a anuidade, a fatura dela fica paga
    an = items[('ANUIDADE NAC DIFERENCIADA', 17.25)]
    family.post('/pluggy/transactions/approve', json={'items': [{'id': an['id'], 'category': 'Outros'}]})
    assert Expense.query.filter(Expense.description.like('ANUIDADE%'), Expense.installment_number == 7).one().paid is True
    session.remove()



def test_middle_installment_creates_rest_of_series(client, family, bank, txs):  # noqa: F811
    """Anuidade 7/12 lançada → 8/12..12/12 aparecem nas faturas seguintes; quando o banco lançar
    a 8/12, ela é reconhecida como já lançada."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    d = TODAY - timedelta(days=5)
    txs[cc].append({'id': 'an7', 'type': 'DEBIT', 'amount': 17.25, 'date': f'{d.isoformat()}T15:00:00Z',
                    'description': 'ANUIDADE NAC DIFERENCIADA',
                    'creditCardMetadata': {'installmentNumber': 7, 'totalInstallments': 12}})
    _post_item(family)
    t = family.get('/pluggy/transactions').json()['items'][0]
    r = family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'}]})
    assert r.json()['imported'] == 1
    rows = Expense.query.filter(Expense.description.like('ANUIDADE%')).order_by(Expense.installment_number).all()
    assert [e.installment_number for e in rows] == [7, 8, 9, 10, 11, 12]
    months = [e.year * 12 + e.month for e in rows]
    assert months == list(range(months[0], months[0] + 6))
    assert rows[0].installment_group.num_installments == 12
    session.remove()
    nxt = of.add_months(d, 1)
    txs[cc].append({'id': 'an8', 'type': 'DEBIT', 'amount': 17.25, 'date': f'{min(nxt, TODAY).isoformat()}T15:00:00Z',
                    'description': 'ANUIDADE NAC DIFERENCIADA',
                    'creditCardMetadata': {'installmentNumber': 8, 'totalInstallments': 12}})
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    dup = family.get('/pluggy/transactions?status=duplicate').json()['items']
    assert [t['installment']['number'] for t in dup] == [8]
    assert Expense.query.filter(Expense.description.like('ANUIDADE%')).count() == 6
    session.remove()


def test_series_follows_bank_bills_with_skipped_month(client, family, bank, txs, monkeypatch):  # noqa: F811
    """Santander real: a fatura de junho veio zerada (sem parcela). CATIVA 4/10..9/10 cada uma com
    o billId da sua fatura → a 10/10 cai depois da 9/10, não um mês antes."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    D = date(TODAY.year, TODAY.month, 12)
    if D <= TODAY:
        D = of.add_months(D, 1)          # vencimento da fatura em aberto
    due = {k: of.add_months(D, -off) for k, off in ((4, 6), (5, 4), (6, 3), (7, 2), (8, 1))}  # D-5 (junho) zerada
    bills = [{'id': f'b{k}', 'dueDate': f'{d.isoformat()}T03:00:00Z', 'totalAmount': 1597.76} for k, d in due.items()]
    bills.append({'id': 'b-zero', 'dueDate': f'{of.add_months(D, -5).isoformat()}T03:00:00Z', 'totalAmount': 0})
    inner = pg._http
    monkeypatch.setattr(pg, '_http', lambda m, p, b=None, k=None: {'results': bills} if p.startswith('/bills?')
                        else inner(m, p, b, k))
    for k, d in due.items():
        txs[cc].append({'id': f'c{k}', 'type': 'DEBIT', 'amount': 1597.76, 'date': f'{(d - timedelta(days=37)).isoformat()}T15:00:00Z',
                        'description': 'CATIVA', 'creditCardMetadata': {'installmentNumber': k, 'totalInstallments': 10, 'billId': f'b{k}'}})
    txs[cc].append({'id': 'c9', 'type': 'DEBIT', 'amount': 1597.76, 'date': f'{(D - timedelta(days=37)).isoformat()}T15:00:00Z',
                    'description': 'CATIVA', 'status': 'PENDING', 'creditCardMetadata': {'installmentNumber': 9, 'totalInstallments': 10}})
    _post_item(family, months=12)
    pend = family.get('/pluggy/transactions').json()['items']
    assert len(pend) == 6
    r = family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'} for t in pend]})
    assert r.json()['imported'] == 1 and r.json()['already'] == 5  # a 4/10 cria a série; as outras já estavam
    got = {e.installment_number: (e.year, e.month) for e in Expense.query.filter(Expense.description == 'CATIVA').all()}
    want = {k: (d.year, d.month) for k, d in due.items()}
    want[9] = (D.year, D.month)
    nd = of.add_months(D, 1)
    want[10] = (nd.year, nd.month)
    assert got == want
    session.remove()

    # série que já estava lançada errada (mês a mês, sem o mês pulado): a próxima leitura acerta
    for e in Expense.query.filter(Expense.description == 'CATIVA').all():
        base = of.add_months(due[4], e.installment_number - 4)
        e.year, e.month = base.year, base.month
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    family.get('/pluggy/items')
    got = {e.installment_number: (e.year, e.month) for e in Expense.query.filter(Expense.description == 'CATIVA').all()}
    assert got == want
    session.remove()


def test_c6_one_account_many_cards(client, family, bank, txs):  # noqa: F811
    """C6: físico, virtual e adicional (da Greyce) chegam como UM cartão; o final de cada compra
    (creditCardMetadata.cardNumber) põe no cartão certo — e a do adicional no nome dela."""
    session.get(Tenant, family.tenant['id']).plan = 'anual'
    session.commit()
    session.remove()
    family.post('/family/members', json={'name': 'Greyce', 'email': 'g@test.com', 'password': 'senha-greyce',
                                         'confirm_password': 'senha-greyce'})
    greyce_id = User.query.filter_by(email='g@test.com').one().id
    session.remove()
    acc, cc, fisico = _connect(client, family, bank, txs, card_digits='5162')
    virtual = family.post('/cards', json={'supports_credit': True, 'last_digits': '6494', 'bank': 'Nubank',
                                          'due_day': 10, 'best_buy_day': 3, 'is_virtual': True}).json()['card']
    body = {'supports_credit': True, 'last_digits': '2907', 'bank': 'Nubank', 'due_day': 10, 'best_buy_day': 3,
            'is_additional': True}
    body['user_id'] = greyce_id
    adicional = family.post('/cards', json=body).json()['card']
    assert virtual['account_id'] == fisico['account_id']  # o adicional da Greyce fica na conta dela

    def tx(i, digits, amount):
        return {'id': f'c-{i}', 'type': 'DEBIT', 'amount': amount, 'date': f'{(TODAY - timedelta(days=i)).isoformat()}T15:00:00Z',
                'description': f'COMPRA {i}', 'creditCardMetadata': {'cardNumber': digits}}
    txs[cc] += [tx(1, '6494', 10.0), tx(2, '2907', 20.0), tx(3, None, 30.0), tx(4, '9999', 40.0)]
    _post_item(family)
    items = family.get('/pluggy/transactions').json()['items']
    assert {t['description']: t['card_digits'] for t in items}['COMPRA 1'] == '6494'
    family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'} for t in items]})
    got = {e.description: (e.card_id, e.user_id) for e in Expense.query.all()}
    assert got['COMPRA 1'][0] == virtual['id']
    assert got['COMPRA 2'] == (adicional['id'], greyce_id)   # no nome de quem tem o adicional
    assert got['COMPRA 3'][0] == fisico['id'] and got['COMPRA 4'][0] == fisico['id']  # sem final / desconhecido
    session.remove()


def test_c6_cut_day_inferred_and_bill_payment_undone(client, family, bank, txs, monkeypatch):  # noqa: F811
    """C6 real: o corte é dia 7 (não informado); a fatura do mês passado veio inteira como
    "pendente" sem código; o pagamento sai da conta C6 como "C6 BANK" e tinha sido lançado."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    D = date(TODAY.year, TODAY.month, 14)
    if D <= TODAY:
        D = of.add_months(D, 1)                      # fatura em aberto vence dia 14 do mês que vem
    known = [of.add_months(D, -k) for k in (4, 3, 2)]   # 3 faturas com código; a de D-1 sem código
    hidden = of.add_months(D, -1)
    bills = [{'id': f'b{i}', 'dueDate': f'{d.isoformat()}T03:00:00Z', 'totalAmount': 100.0 * (i + 1)}
             for i, d in enumerate(known)]
    bills.append({'id': 'b-hidden', 'dueDate': f'{hidden.isoformat()}T03:00:00Z', 'totalAmount': 700.0})
    inner = pg._http
    monkeypatch.setattr(pg, '_http', lambda m, p, b=None, k=None: {'results': bills} if p.startswith('/bills?')
                        else inner(m, p, b, k))

    def iso(d):
        return f'{d.isoformat()}T15:00:00Z'
    n = 0
    for i, due in enumerate(known):  # compras do dia 8 do mês anterior ao 7 do mês do vencimento
        for day in (8, 15, 20, 7):
            d = date(*(of.add_months(due, -1).year, of.add_months(due, -1).month, day)) if day != 7 else date(due.year, due.month, 7)
            n += 1
            txs[cc].append({'id': f'k{n}', 'type': 'DEBIT', 'amount': 10.0, 'date': iso(d), 'description': f'LOJA {n}',
                            'creditCardMetadata': {'billId': f'b{i}'}})
    prev = of.add_months(hidden, -1)
    for day, amount in ((9, 300.0), (25, 400.0)):   # fatura escondida (pendente, sem código)
        n += 1
        txs[cc].append({'id': f'h{n}', 'type': 'DEBIT', 'amount': amount, 'date': iso(date(prev.year, prev.month, day)),
                        'description': f'ESCONDIDA {n}', 'status': 'PENDING'})
    n += 1
    txs[cc].append({'id': f'o{n}', 'type': 'DEBIT', 'amount': 55.0, 'date': iso(date(hidden.year, hidden.month, 9)),
                    'description': 'ABERTA', 'status': 'PENDING'})
    pay_day = hidden - timedelta(days=6)
    txs[acc].append({'id': 'pay-c6', 'type': 'DEBIT', 'amount': -700.0, 'date': iso(min(pay_day, TODAY)), 'description': 'C6 BANK'})
    _post_item(family, months=6)
    items = family.get('/pluggy/transactions').json()['items']
    bills_seen = {t['description']: t['bill'] for t in items}
    assert bills_seen[f'ESCONDIDA {n - 2}'] == f'{hidden.month:02d}/{hidden.year}'   # não foi para a aberta
    assert bills_seen['ABERTA'] == f'{D.month:02d}/{D.year}'
    c = next(c for c in family.get('/cards?light=true').json()['cards'] if c['id'] == card['id'])
    assert c['best_buy_day'] == 7 and c['due_day'] == 14   # corte descoberto vai para o cartão
    # o pagamento "C6 BANK" é reconhecido mesmo sem "pagamento/fatura" no texto
    ign = family.get('/pluggy/transactions?status=ignored').json()['items']
    assert any(t['description'] == 'C6 BANK' and 'Pagamento da fatura' in t['reason'] for t in ign)
    session.remove()

    # caso já lançado como despesa (antes da correção): desfaz
    t = BankTransaction.query.filter_by(pluggy_id='pay-c6').one()
    e = Expense(user_id=t.user_id, description='C6 BANK', amount=700, category='Outros', payment_method='PIX',
                year=t.date.year, month=t.date.month, day=t.date.day, paid=True)
    session.add(e)
    session.flush()
    t.status, t.reason, t.expense_id, t.reviewed_at = 'imported', None, e.id, t.date
    session.commit()
    session.remove()
    family.get('/pluggy/transactions')
    assert Expense.query.filter_by(description='C6 BANK').count() == 0
    t = BankTransaction.query.filter_by(pluggy_id='pay-c6').one()
    assert t.status == 'ignored' and 'removida' in t.reason
    session.remove()


def test_issuer_in_description():
    from app.models import BankAccount, BankConnection
    conn = BankConnection(bank_name='MeuPluggy', display_name='Santander')
    acc = BankAccount(name='SANTANDER SX MASTER 0676', connection=conn)
    assert of._issuer_in(acc, 'BANCO SANTANDER (BRASIL) S.A.')
    assert not of._issuer_in(acc, 'PAGAMENTO BOLETO BCO BRADESCO S.A.')
    conn2 = BankConnection(bank_name='MeuPluggy', display_name='C6 Bank')
    assert of._issuer_in(BankAccount(name='BANDEIRADO 0982', connection=conn2), 'C6 BANK')


def test_invoice_check_summary_and_telegram_notice(client, family, bank, txs, monkeypatch):  # noqa: F811
    from app.models import TelegramLink
    from app.services import telegram as tg
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    D = date(TODAY.year, TODAY.month, 12)
    if D <= TODAY:
        D = of.add_months(D, 1)
    closed = of.add_months(D, -1)
    bills = [{'id': 'b-c', 'dueDate': f'{closed.isoformat()}T03:00:00Z', 'totalAmount': 150.0}]
    inner = pg._http
    monkeypatch.setattr(pg, '_http', lambda m, p, b=None, k=None: {'results': bills} if p.startswith('/bills?')
                        else inner(m, p, b, k))
    d1 = closed - timedelta(days=20)
    txs[cc] += [{'id': 'x1', 'type': 'DEBIT', 'amount': 100.0, 'date': f'{d1.isoformat()}T15:00:00Z', 'description': 'MERCADO',
                 'creditCardMetadata': {'billId': 'b-c'}},
                {'id': 'x2', 'type': 'DEBIT', 'amount': 50.0, 'date': f'{d1.isoformat()}T16:00:00Z', 'description': 'FARMACIA',
                 'creditCardMetadata': {'billId': 'b-c'}}]
    _post_item(family, months=3)
    items = family.get('/pluggy/transactions').json()['items']
    family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'} for t in items
                                                                if t['description'] == 'MERCADO']})
    family.post('/expenses', json={'description': 'Lançado à mão', 'amount': '30', 'category': 'Outros',
                                   'payment_method': 'Cartão de Crédito', 'card_id': card['id'], 'date': d1.isoformat()})
    e = Expense.query.filter_by(description='Lançado à mão').one()
    e.year, e.month = closed.year, closed.month
    session.commit()
    session.remove()
    r = family.get(f'/pluggy/invoice-check?month={closed.month}&year={closed.year}').json()
    row = next(c for c in r['cards'] if c['linked'])
    assert (row['bank_total'], row['bank_source'], row['finfam_total'], row['diff']) == (150.0, 'fatura', 130.0, -20.0)
    assert [i['description'] for i in row['only_bank']] == ['FARMACIA']
    assert [i['description'] for i in row['only_finfam']] == ['Lançado à mão']

    # resumo e conferência também com token de API (MCP), só leitura
    tok = family.post('/auth/tokens', json={'name': 'mcp'}).json()['token']
    hdr = {'Authorization': f'Bearer {tok}'}
    s = client.get(f'{API}/pluggy/summary', headers=hdr)
    assert s.status_code == 200 and s.json()['counts']['pending'] == 1 and s.json()['items'][0]['description'] == 'FARMACIA'
    assert client.get(f'{API}/pluggy/invoice-check', headers=hdr).status_code == 200
    assert client.post(f'{API}/pluggy/transactions/approve', headers=hdr, json={'items': [{'id': 1, 'category': 'x'}]}).status_code == 403

    # aviso no Telegram: só leitura sozinha (webhook/cron), com o que chegou de novo
    sent = []
    monkeypatch.setattr(tg, 'send_message', lambda token, chat, text, buttons=None: (sent.append((chat, text, buttons)), (True, ''))[1])
    session.add(TelegramLink(user_id=family.user['id'], chat_id='777', username='tiago'))
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    txs[cc].append({'id': 'x3', 'type': 'DEBIT', 'amount': 42.0, 'date': f'{TODAY.isoformat()}T12:00:00Z', 'description': 'PADARIA NOVA'})
    family.get('/pluggy/items')            # você na página: não avisa
    assert sent == []
    txs[cc].append({'id': 'x4', 'type': 'DEBIT', 'amount': 8.0, 'date': f'{TODAY.isoformat()}T13:00:00Z', 'description': 'CAFE'})
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    assert of.sync_stale(family.user['id'], notify=True) == 1
    assert len(sent) == 1 and sent[0][0] == '777' and 'CAFE' in sent[0][1] and 'para revisar' in sent[0][1]
    assert sent[0][2] == [[{'text': '📝 Revisar aqui no Telegram', 'callback_data': 'rv:go:0'}]]  # revisa no bot
    family.put('/pluggy/notify', json={'notify': False})
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    txs[cc].append({'id': 'x5', 'type': 'DEBIT', 'amount': 9.0, 'date': f'{TODAY.isoformat()}T14:00:00Z', 'description': 'SUCO'})
    of.sync_stale(family.user['id'], notify=True)
    assert len(sent) == 1  # desligado
    session.remove()


def test_installment_cents_merge_and_refund(client, family, bank, txs, monkeypatch):  # noqa: F811
    """C6 real: TELLERINA 1/3 de 166,68 e as seguintes de 166,66 — a mesma parcela é reconhecida
    (fica o valor do banco), séries duplicadas antigas são juntadas, e estorno abate a fatura."""
    from app.models import InstallmentGroup
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')

    def iso(d):
        return f'{d.isoformat()}T15:00:00Z'
    d1 = TODAY - timedelta(days=60)  # a 2ª parcela (d1 + 1 mês) precisa cair na releitura de 40 dias
    txs[cc] += [{'id': 't1', 'type': 'DEBIT', 'amount': 166.68, 'date': iso(d1), 'description': 'TELLERINA COMERCIO DE',
                 'creditCardMetadata': {'installmentNumber': 1, 'totalInstallments': 3}}]
    _post_item(family, months=6)
    t = family.get('/pluggy/transactions').json()['items'][0]
    family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'}]})
    session.remove()
    txs[cc] += [{'id': 't2', 'type': 'DEBIT', 'amount': 166.66, 'date': iso(of.add_months(d1, 1)), 'description': 'TELLERINA COMERCIO DE',
                 'creditCardMetadata': {'installmentNumber': 2, 'totalInstallments': 3}},
                {'id': 'r1', 'type': 'CREDIT', 'amount': -104.48, 'date': iso(TODAY - timedelta(days=3)),
                 'description': 'ESTORNO LOJA X'},
                {'id': 'p1', 'type': 'CREDIT', 'amount': -500.0, 'date': iso(TODAY - timedelta(days=4)),
                 'description': 'PAGAMENTO RECEBIDO'}]
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    session.remove()
    dup = family.get('/pluggy/transactions?status=duplicate').json()['items']
    assert [d['installment']['number'] for d in dup] == [2]          # a 2/3 de 166,66 é a mesma parcela
    rows = Expense.query.filter(Expense.description.like('TELLERINA%')).order_by(Expense.installment_number).all()
    assert len(rows) == 3 and float(rows[1].amount) == 166.66          # ficou o valor do banco
    pend = family.get('/pluggy/transactions').json()['items']
    est = next(p for p in pend if p['refund'])
    assert est['description'] == 'ESTORNO LOJA X' and not any('PAGAMENTO' in p['description'] for p in pend)
    family.post('/pluggy/transactions/approve', json={'items': [{'id': est['id'], 'category': 'Outros'}]})
    e = Expense.query.filter(Expense.amount < 0).one()
    assert float(e.amount) == -104.48 and e.card_id == card['id']
    session.remove()

    # séries duplicadas que já existiam (antes da correção): são juntadas na próxima leitura
    g1 = Expense.query.filter(Expense.description.like('TELLERINA%')).first().installment_group_id
    rows = Expense.query.filter_by(installment_group_id=g1).order_by(Expense.installment_number).all()
    g2 = InstallmentGroup(user_id=rows[0].user_id, description='TELLERINA COMERCIO DE', total_amount=499.98,
                          num_installments=3, bank='Nubank')
    session.add(g2)
    session.flush()
    for r in rows[1:]:  # cópia das parcelas 2 e 3 numa segunda série
        session.add(Expense(user_id=r.user_id, description=r.description, amount=166.66, category='Outros',
                            payment_method='Cartão de Crédito', year=r.year, month=r.month, day=r.day,
                            card_id=r.card_id, installment_group_id=g2.id, installment_number=r.installment_number))
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    assert Expense.query.filter(Expense.description.like('TELLERINA%')).count() == 5
    session.remove()
    family.get('/pluggy/items')
    rows = Expense.query.filter(Expense.description.like('TELLERINA%')).order_by(Expense.installment_number).all()
    assert [r.installment_number for r in rows] == [1, 2, 3] and len({r.installment_group_id for r in rows}) == 1
    linked = {t.expense_id for t in BankTransaction.query.filter(BankTransaction.pluggy_id.in_(('t1', 't2'))).all()}
    assert linked <= {r.id for r in rows}                               # as que vieram do banco ficaram
    session.remove()


def test_c6_debit_card_purchase_is_not_bill_payment(client, family, bank, txs):  # noqa: F811
    """C6: "DÉBITO DE CARTÃO" na conta é compra no débito (a Pluggy diz "Credit card payment")."""
    acc, cc, _ = _connect(client, family, bank, txs)
    txs[acc] += [
        {'id': 'd1', 'type': 'DEBIT', 'amount': -3.2, 'date': day(3), 'description': 'DÉBITO DE CARTÃO',
         'category': 'Credit card payment'},
        {'id': 'd2', 'type': 'DEBIT', 'amount': -900.0, 'date': day(4), 'description': 'PAGAMENTO DE FATURA',
         'category': 'Credit card payment'},
    ]
    _post_item(family)
    items = {t['amount']: t for t in family.get('/pluggy/transactions').json()['items']}
    assert items[3.2]['payment_method'] == 'Cartão de Débito'
    assert 900.0 not in items
    session.remove()


def test_bank_investments_read_only(client, family, other_family, bank, txs, monkeypatch):  # noqa: F811
    """Investimentos do banco aparecem só para quem conectou, com o saldo do banco; resgatado some."""
    acc, cc, _ = _connect(client, family, bank, txs)
    inv = [{'id': 'inv-cdb', 'name': 'CDB C6 110% CDI', 'type': 'FIXED_INCOME', 'subtype': 'CDB', 'balance': 2215.37,
            'amountOriginal': 2200, 'currencyCode': 'BRL', 'rate': 110, 'rateType': 'CDI',
            'dueDate': '2028-10-15T00:00:00.000Z', 'status': 'ACTIVE', 'issuer': 'Banco C6'},
           {'id': 'inv-old', 'name': 'CDB resgatado', 'type': 'FIXED_INCOME', 'balance': 0, 'status': 'TOTAL_WITHDRAWAL'}]
    monkeypatch.setattr(pg, '_http', (lambda inner: lambda m, p, b=None, k=None: {'results': list(inv)}
        if p.startswith('/investments?') else inner(m, p, b, k))(pg._http))
    _post_item(family)
    r = family.get('/pluggy/investments').json()
    assert r['enabled'] and r['total'] == 2215.37
    [it] = r['items']
    assert (it['name'], it['subtype'], it['rate'], it['rate_type'], it['due_date'], it['amount_invested']) == \
        ('CDB C6 110% CDI', 'CDB', 110.0, 'CDI', '2028-10-15', 2200.0)
    assert other_family.get('/pluggy/investments').json()['items'] == []
    inv.pop(0)  # resgatou: na próxima leitura some
    conn = BankConnection.query.one()
    of.sync(conn, of.client_for(conn.user_id))
    session.commit()
    assert family.get('/pluggy/investments').json()['items'] == []
    session.remove()


def test_manual_close_day_until_bank_informs(client, family, bank, txs, monkeypatch):  # noqa: F811
    """Fechamento digitado vale enquanto o banco não informa; quando informa, o do banco manda."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    due = of.add_months(date(TODAY.year, TODAY.month, 15), 1)
    monkeypatch.setattr(pg, '_http', (lambda inner: lambda m, p, b=None, k=None: {'results': [
        {'id': 'b-open', 'dueDate': f'{due.isoformat()}T03:00:00Z', 'totalAmount': 10.0}]}
        if p.startswith('/bills?') else inner(m, p, b, k))(pg._http))
    _post_item(family)
    cc_out = next(a for c in family.get('/pluggy/items').json()['items'] for a in c['accounts'] if a['type'] == 'CREDIT')
    assert (cc_out['close_day'], cc_out['close_source'], cc_out['due_day']) == (3, 'card', 15)  # melhor dia do cartão
    r = family.put(f"/pluggy/accounts/{cc_out['id']}/close-day", json={'close_day': 9})
    assert r.status_code == 200, r.text
    assert (r.json()['account']['close_day'], r.json()['account']['close_source']) == (9, 'manual')
    c = next(c for c in family.get('/cards?light=true').json()['cards'] if c['id'] == card['id'])
    assert (c['best_buy_day'], c['due_day']) == (9, 15)
    # o banco passa a informar: o dele manda (o digitado fica guardado)
    for a in bank['accounts'][ITEM]:
        if a['type'] == 'CREDIT':
            a['creditData'] = {'creditLimit': 5000, 'balanceCloseDate': f'{TODAY.year}-{TODAY.month:02d}-07T03:00:00Z',
                               'balanceDueDate': f'{TODAY.year}-{TODAY.month:02d}-14T03:00:00Z'}
    family.put(f"/pluggy/accounts/{cc_out['id']}/close-day", json={'close_day': 9})
    a = next(a for c in family.get('/pluggy/items').json()['items'] for a in c['accounts'] if a['type'] == 'CREDIT')
    conn = BankConnection.query.one()
    of.sync(conn, of.client_for(conn.user_id))
    session.commit()
    a = next(a for c in family.get('/pluggy/items').json()['items'] for a in c['accounts'] if a['type'] == 'CREDIT')
    assert (a['close_day'], a['close_source'], a['manual_close_day']) == (7, 'bank', 9)
    assert family.put(f"/pluggy/accounts/{a['id']}/close-day", json={'close_day': 40}).status_code == 422
    session.remove()


def test_category_rules_learn_and_count(client, family, bank, txs):  # noqa: F811
    from app.models import CategoryRule
    from app.services.categorizer import keyword_of
    assert keyword_of('DL*UBERRIDES') == 'UBERRIDES'
    assert keyword_of('99APP *99APP SAO PAULO BRA') == '99APP'
    assert keyword_of('COOP DIADEMA BRA') == 'COOP'
    assert keyword_of('IFD*57.834.531 ELAINE') == 'ELAINE'
    assert keyword_of('MERCADOLIVRE*OBEROINF') == 'OBEROINF'
    assert keyword_of('DÉBITO DE CARTÃO') is None
    acc, cc, _ = _connect(client, family, bank, txs)
    txs[cc] += [{'id': 'r1', 'type': 'DEBIT', 'amount': 26.9, 'date': day(3), 'description': 'TELLERINA COMERCIO DE BRA'},
                {'id': 'r2', 'type': 'DEBIT', 'amount': 31.0, 'date': day(2), 'description': 'TELLERINA COMERCIO DE BRA'}]
    _post_item(family)
    items = family.get('/pluggy/transactions').json()['items']
    first = next(t for t in items if t['amount'] == 26.9)
    assert first['category'] == 'Outros'
    family.post('/pluggy/transactions/approve', json={'items': [{'id': first['id'], 'category': 'Lazer'}]})
    rule = CategoryRule.query.filter_by(keyword='TELLERINA').one()
    assert rule.category == 'Lazer'
    session.remove()
    second = next(t for t in family.get('/pluggy/transactions').json()['items'] if t['amount'] == 31.0)
    assert second['category'] == 'Lazer'            # aprendeu
    family.post('/pluggy/transactions/approve', json={'items': [{'id': second['id'], 'category': 'Lazer'}]})
    assert CategoryRule.query.filter_by(keyword='TELLERINA').one().match_count >= 1   # "Usos" sobe
    session.remove()
    # histórico: 3 despesas iguais viram regra
    for i in range(3):
        family.post('/expenses', json={'description': f'PADARIA NOBREGA {i}', 'amount': 10, 'category': 'Alimentação',
                                       'payment_method': 'PIX', 'day': 1, 'month': TODAY.month, 'year': TODAY.year})
    r = family.post('/rules/learn').json()
    assert r['created'] >= 1
    assert any(x['keyword'] == 'PADARIA' and x['category'] == 'Alimentação' for x in family.get('/rules').json())
    session.remove()


def test_refund_in_paid_bill_is_not_overdue(client, family, bank, txs):  # noqa: F811
    """Estorno aprovado numa fatura já vencida e paga entra como pago (não "Vencida")."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    past = of.add_months(date(TODAY.year, TODAY.month, 1), -2)
    txs[cc] += [{'id': 'buy', 'type': 'DEBIT', 'amount': 50.0, 'date': f'{past.isoformat()}T15:00:00Z', 'description': 'TARIFA ANUIDADE'},
                {'id': 'ref', 'type': 'CREDIT', 'amount': -50.0, 'date': f'{past.isoformat()}T15:00:00Z',
                 'description': 'Estorno Tarifa Anuidade'}]
    _post_item(family, months=3)
    items = {t['description']: t for t in family.get('/pluggy/transactions').json()['items']}
    family.post('/pluggy/transactions/approve', json={'items': [{'id': items['TARIFA ANUIDADE']['id'], 'category': 'Outros'}]})
    buy = Expense.query.filter_by(description='TARIFA ANUIDADE').one()
    buy.paid = True                       # a fatura foi paga
    session.commit()
    family.post('/pluggy/transactions/approve', json={'items': [{'id': items['Estorno Tarifa Anuidade']['id'], 'category': 'Outros'}]})
    ref = Expense.query.filter(Expense.amount < 0).one()
    assert (ref.year, ref.month) == (buy.year, buy.month) and ref.paid is True
    session.remove()


def test_invoice_check_items_match_when_bank_total_has_credit(client, family, bank, txs, monkeypatch):  # noqa: F811
    """C6 out/26: o total da fatura do banco é R$ 42,49 menor que a soma das compras dela (crédito)."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    due = TODAY - timedelta(days=5)
    monkeypatch.setattr(pg, '_http', (lambda inner: lambda m, p, b=None, k=None: {'results': [
        {'id': 'b-oct', 'dueDate': f'{due.isoformat()}T03:00:00Z', 'totalAmount': 57.51}]}
        if p.startswith('/bills?') else inner(m, p, b, k))(pg._http))
    buy = (due - timedelta(days=20)).isoformat()
    txs[cc] += [{'id': 'p1', 'type': 'DEBIT', 'amount': 57.51, 'date': f'{buy}T15:00:00Z', 'description': 'LOJA A',
                 'creditCardMetadata': {'billId': 'b-oct'}},
                {'id': 'p2', 'type': 'DEBIT', 'amount': 42.49, 'date': f'{buy}T16:00:00Z', 'description': '99FOOD',
                 'creditCardMetadata': {'billId': 'b-oct'}}]
    _post_item(family, months=3)
    ids = [t['id'] for t in family.get('/pluggy/transactions').json()['items']]
    family.post('/pluggy/transactions/approve', json={'items': [{'id': i, 'category': 'Outros'} for i in ids]})
    [row] = [r for r in family.get(f'/pluggy/invoice-check?month={due.month}&year={due.year}').json()['cards']
             if r['bank_source'] == 'fatura']
    assert (row['diff'], row['items_match'], row['bank_items_total']) == (42.49, True, 100.0)
    session.remove()


def test_bank_balances_only_owner(client, family, other_family, bank, txs):  # noqa: F811
    _connect(client, family, bank, txs)
    _post_item(family)
    r = family.get('/pluggy/balances').json()
    assert r['enabled'] and r['total'] == 1520.35
    assert [(i['bank'], i['last_digits'], i['subtype']) for i in r['items']] == [('Nubank', '3456', 'CHECKING_ACCOUNT')]
    assert other_family.get('/pluggy/balances').json()['items'] == []
    session.remove()


def test_apply_rules_to_existing_expenses(client, family):
    for desc, cat in (('UBER TRIP 1', 'Outros'), ('UBER TRIP 2', 'Lazer'), ('PADARIA X', 'Outros')):
        family.post('/expenses', json={'description': desc, 'amount': 10, 'category': cat, 'payment_method': 'PIX',
                                       'day': 1, 'month': TODAY.month, 'year': TODAY.year})
    family.post('/rules', json={'keyword': 'uber', 'category': 'Transporte'})
    prev = family.post('/rules/apply', json={'only_others': True, 'dry_run': True}).json()
    assert prev['count'] == 1 and prev['sample'][0]['to'] == 'Transporte'
    assert family.post('/rules/apply', json={'only_others': False, 'dry_run': True}).json()['count'] == 2
    family.post('/rules/apply', json={'only_others': False, 'dry_run': False})
    cats = {e.description: e.category for e in Expense.query.filter(Expense.description.like('UBER%')).all()}
    assert cats == {'UBER TRIP 1': 'Transporte', 'UBER TRIP 2': 'Transporte'}
    assert Expense.query.filter_by(description='PADARIA X').one().category == 'Outros'
    session.remove()


def test_bank_category_maps_to_closest_family_category(client, family, bank, txs):  # noqa: F811
    from app.services.bank_categories import to_finfam, translate
    base = ['Alimentação', 'Lazer', 'Outros', 'Saúde', 'Transporte']
    assert to_finfam('Groceries', base) == 'Alimentação'
    assert to_finfam('Taxi and ride-hailing', base) == 'Transporte'
    assert to_finfam('Pharmacy', base) == 'Saúde'
    assert to_finfam('Travel', base) == 'Lazer'
    assert to_finfam('Clothing', base) == 'Vestuário'                       # nada parecido: nome em português
    assert to_finfam('Clothing', base + ['Roupas']) == 'Roupas'             # a família já tem uma parecida
    assert to_finfam('Eating out', base + ['Restaurantes']) == 'Restaurantes'  # mesma da Pluggy: usa ela
    assert to_finfam('Credit card fees', base) == 'Tarifas bancárias'
    assert to_finfam('Transfer - PIX', base) is None and to_finfam('Other', base) is None
    assert translate('Eating out') == 'Restaurantes'
    acc, cc, _ = _connect(client, family, bank, txs)
    txs[cc] += [{'id': 'g1', 'type': 'DEBIT', 'amount': 33.96, 'date': day(2), 'description': 'COOP DIADEMA BRA',
                 'category': 'Groceries'},
                {'id': 'g2', 'type': 'DEBIT', 'amount': 120.0, 'date': day(2), 'description': 'LOJA XYZ', 'category': 'Clothing'}]
    _post_item(family)
    items = {t['description']: t for t in family.get('/pluggy/transactions').json()['items']}
    assert (items['COOP DIADEMA BRA']['category'], items['COOP DIADEMA BRA']['bank_category']) == ('Alimentação', 'Supermercado')
    assert items['LOJA XYZ']['category'] == 'Vestuário'
    session.remove()


def test_apply_uses_bank_category_for_old_imports(client, family, bank, txs):  # noqa: F811
    acc, cc, _ = _connect(client, family, bank, txs)
    txs[cc].append({'id': 'old1', 'type': 'DEBIT', 'amount': 33.96, 'date': day(2), 'description': 'LOJA SEM NOME',
                    'category': 'Groceries'})
    _post_item(family)
    [t] = family.get('/pluggy/transactions').json()['items']
    family.post('/pluggy/transactions/approve', json={'items': [{'id': t['id'], 'category': 'Outros'}]})
    prev = family.post('/rules/apply', json={'only_others': True, 'dry_run': True}).json()
    assert [(c['to'], c['keyword']) for c in prev['sample']] == [('Alimentação', None)]
    session.remove()


def test_bank_days_go_to_linked_card_and_same_bill_cards(client, family, bank, txs, monkeypatch):  # noqa: F811
    """Vencimento das faturas do banco vai para o cartão ligado e para o virtual do mesmo banco; com o
    fechamento (digitado), o melhor dia também. Fim de semana numa fatura não muda o dia."""
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    virtual = family.post('/cards', json={'supports_credit': True, 'last_digits': '9034', 'bank': 'Nubank',
                                          'due_day': 10, 'best_buy_day': 3, 'is_virtual': True}).json()['card']
    base = date(TODAY.year, TODAY.month, 1)
    dues = [of.add_months(base, -k).replace(day=14) for k in (1, 2, 3)] + [of.add_months(base, -4).replace(day=16)]
    monkeypatch.setattr(pg, '_http', (lambda inner: lambda m, p, b=None, k=None: {'results': [
        {'id': f'b{i}', 'dueDate': f'{d.isoformat()}T03:00:00Z', 'totalAmount': 10.0} for i, d in enumerate(dues)]}
        if p.startswith('/bills?') else inner(m, p, b, k))(pg._http))
    _post_item(family)
    cards = {c['id']: c for c in family.get('/cards?light=true').json()['cards']}
    assert cards[card['id']]['due_day'] == 14 and cards[virtual['id']]['due_day'] == 14
    cc_id = next(a['id'] for c in family.get('/pluggy/items').json()['items'] for a in c['accounts'] if a['type'] == 'CREDIT')
    family.put(f'/pluggy/accounts/{cc_id}/close-day', json={'close_day': 7})
    cards = {c['id']: c for c in family.get('/cards?light=true').json()['cards']}
    assert (cards[virtual['id']]['best_buy_day'], cards[virtual['id']]['due_day']) == (7, 14)
    session.remove()


def test_bills_calendar_groups_card_invoice(client, family, other_family):
    card = family.post('/cards', json={'supports_credit': True, 'last_digits': '4821', 'bank': 'Nubank',
                                       'due_day': 10, 'best_buy_day': 3}).json()['card']
    m, y = TODAY.month, TODAY.year
    for desc, amt, method in (('Luz', 120, 'PIX'), ('Mercado', 80, 'Cartão de Crédito'), ('Farmácia', 20, 'Cartão de Crédito')):
        body = {'description': desc, 'amount': amt, 'category': 'Outros', 'payment_method': method, 'day': 5, 'month': m, 'year': y}
        if method != 'PIX':
            body['card_id'] = card['id']
        family.post('/expenses', json=body)
    other_family.post('/expenses', json={'description': 'Alheia', 'amount': 999, 'category': 'Outros',
                                         'payment_method': 'PIX', 'day': 5, 'month': m, 'year': y})
    r = family.get(f'/expenses/calendar?month={m}&year={y}').json()
    items = [i for day in r['days'].values() for i in day]
    assert not any(i['label'] == 'Alheia' for i in items)
    assert any(i['type'] == 'expense' and i['label'] == 'Luz' for i in items)
    inv = [i for i in items if i['type'] == 'invoice']
    assert sum(i['amount'] for i in inv) + sum(i['amount'] for i in items if i['type'] == 'expense') == r['totals']['total']
    assert all(i['label'] == 'Fatura Nubank' for i in inv)
    session.remove()


def test_shared_bank_family_sees_and_reviews(client, family, bank, txs, monkeypatch):  # noqa: F811
    from test_pluggy import _member
    acc, _cc, _ = _connect(client, family, bank, txs)
    txs[acc] += [{'id': 's-1', 'type': 'DEBIT', 'amount': -40.0, 'date': day(1), 'description': 'Padaria Real'},
                 {'id': 's-2', 'type': 'DEBIT', 'amount': -15.0, 'date': day(1), 'description': 'Banca'}]
    _post_item(family)
    g = _member(client, family)
    conn_id = family.get('/pluggy/items').json()['items'][0]['id']
    # sem compartilhar: a Greyce não vê nada
    assert g.get('/pluggy/items').json()['items'] == []
    assert g.get('/pluggy/balances').json()['items'] == []
    assert g.get('/pluggy/transactions').json()['counts']['pending'] == 0
    tid = family.get('/pluggy/transactions').json()['items'][0]['id']
    assert g.post('/pluggy/transactions/ignore', json={'ids': [tid]}).status_code == 404
    # a Greyce não liga o compartilhamento de um banco que não é dela
    assert g.put(f'/pluggy/items/{conn_id}', json={'shared': True}).status_code == 404

    r = family.put(f'/pluggy/items/{conn_id}', json={'shared': True})
    assert r.status_code == 200 and r.json()['item']['shared'] is True
    items = g.get('/pluggy/items').json()['items']
    assert len(items) == 1 and items[0]['mine'] is False and items[0]['owner_name'] == 'Tiago'
    assert g.get('/pluggy/balances').json()['items'][0]['owner_name'] == 'Tiago'
    pend = g.get('/pluggy/transactions').json()
    assert pend['counts']['pending'] == 2 and pend['items'][0]['owner_name'] == 'Tiago'
    # revisa: a despesa é do dono do banco
    padaria = next(i for i in pend['items'] if i['description'] == 'Padaria Real')
    assert g.post('/pluggy/transactions/approve', json={'items': [{'id': padaria['id'], 'category': 'Alimentação'}]}).status_code == 200
    assert Expense.query.filter_by(description='Padaria Real').one().user_id == family.user['id']
    banca = next(i for i in pend['items'] if i['description'] == 'Banca')
    assert g.post('/pluggy/transactions/ignore', json={'ids': [banca['id']]}).status_code == 200
    # mexer no banco continua só com o dono
    assert g.delete(f'/pluggy/items/{conn_id}').status_code in (404, 409)
    assert g.post(f'/pluggy/items/{conn_id}/refresh').status_code in (404, 409)
    # aviso de banco compartilhado no grupo da família: só quantidade e total, sem as compras
    from app.services import telegram as tg
    sent = []
    monkeypatch.setattr(tg, 'send_message', lambda token, chat, text, buttons=None: (sent.append((chat, text, buttons)), (True, ''))[1])
    tenant = session.get(Tenant, family.tenant['id'])
    tenant.telegram_group_chat = '-900'
    session.commit()
    txs[acc].append({'id': 's-3', 'type': 'DEBIT', 'amount': -77.0, 'date': day(0), 'description': 'Farmacia Segredo'})
    conn = session.get(BankConnection, conn_id)
    before = {t.id for t in BankTransaction.query.all()}
    of.sync(conn, of.client_for(conn.user_id))
    assert of.notify_new(conn, before)
    chat, text, buttons = sent[-1]
    assert chat == '-900' and '(de Tiago)' in text and 'R$ 77,00' in text and 'Farmacia' not in text and buttons is None
    session.remove()
    family.put(f'/pluggy/items/{conn_id}', json={'shared': False})
    assert g.get('/pluggy/items').json()['items'] == []
    session.remove()


def test_incomes_from_bank_go_to_review_and_become_rendas(client, family, bank, txs, monkeypatch):  # noqa: F811
    from app.models import BankIncome, Salary
    acc, cc, _ = _connect(client, family, bank, txs)
    # uma segunda conta corrente da família, para a transferência entre contas
    bank['accounts'][ITEM].append({'id': f'{ITEM[:8]}-acc2', 'type': 'BANK', 'subtype': 'SAVINGS_ACCOUNT',
                                   'name': 'Poupança', 'number': '0001/9999-0', 'balance': 10.0, 'currencyCode': 'BRL'})
    acc2 = f'{ITEM[:8]}-acc2'
    txs[acc2] = []
    # salário previsto (renda fixa ainda não recebida) de 5.000
    month, year = TODAY.month, TODAY.year
    family.post('/incomes', json={'amount': '5000', 'company': 'ACME', 'income_type': 'fixa', 'month': month, 'year': year})
    txs[acc] += [
        {'id': 'in-sal', 'type': 'CREDIT', 'amount': 5123.45, 'date': day(0), 'description': 'PAGTO SALARIO ACME LTDA'},
        {'id': 'in-pix', 'type': 'CREDIT', 'amount': 150.0, 'date': day(0), 'description': 'PIX RECEBIDO',
         'paymentData': {'paymentMethod': 'PIX', 'payer': {'name': 'MARIA SOUZA'}}},
        {'id': 'in-res', 'type': 'CREDIT', 'amount': 800.0, 'date': day(0), 'description': 'RESGATE CDB'},
        {'id': 'out-tr', 'type': 'DEBIT', 'amount': -300.0, 'date': day(0), 'description': 'PIX ENVIADO'},
        {'id': 'out-mk', 'type': 'DEBIT', 'amount': -42.0, 'date': day(0), 'description': 'MERCADO'},
    ]
    txs[acc2] += [{'id': 'in-tr', 'type': 'CREDIT', 'amount': 300.0, 'date': day(0), 'description': 'PIX RECEBIDO'}]
    _post_item(family)

    r = family.get('/pluggy/incomes').json()
    pending = {i['description']: i for i in r['items']}
    assert set(pending) == {'PAGTO SALARIO ACME LTDA', 'PIX RECEBIDO'} and r['counts']['ignored'] == 2  # resgate + transferência
    sal, pix = pending['PAGTO SALARIO ACME LTDA'], pending['PIX RECEBIDO']
    assert sal['suggestion']['label'] == 'Salário' and sal['suggestion']['income_type'] == 'fixa'
    assert sal['suggestion']['expected']['company'] == 'ACME' and sal['suggestion']['recurring'] is False
    assert pix['suggestion']['label'] == 'PIX recebido' and pix['suggestion']['company'] == 'Maria Souza'
    # a saída da transferência some junto (não vira despesa para revisar)
    outs = {t['description'] for t in family.get('/pluggy/transactions').json()['items']}
    assert 'MERCADO' in outs and 'PIX ENVIADO' not in outs
    assert family.get('/pluggy/config').json()['incomes_to_review'] == 2

    # aprovar: o salário marca a renda prevista como recebida, com o valor do banco; o PIX vira renda variável
    ok = family.post('/pluggy/incomes/approve', json={'items': [
        {'id': sal['id'], 'income_type': 'fixa'}, {'id': pix['id'], 'income_type': 'variavel', 'company': 'Maria'}]})
    assert ok.status_code == 200 and ok.json()['imported'] == 1 and ok.json()['marked'] == 1, ok.text
    rows = {s.company: s for s in Salary.query.filter_by(user_id=family.user['id']).all()}
    assert rows['ACME'].received and float(rows['ACME'].amount) == 5123.45
    assert rows['Maria'].income_type == 'variavel' and rows['Maria'].received and float(rows['Maria'].amount) == 150.0
    assert family.get('/pluggy/incomes?status=imported').json()['counts']['imported'] == 2
    session.remove()
    # reler o banco não duplica
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    family.get('/pluggy/items')
    assert BankIncome.query.filter_by(status='pending').count() == 0
    session.remove()


def test_incomes_bot_review_and_isolation(client, family, other_family, bank, txs):  # noqa: F811
    from test_telegram_ai import _bot, _link
    acc, _cc, _ = _connect(client, family, bank, txs)
    txs[acc] += [{'id': 'in-1', 'type': 'CREDIT', 'amount': 99.9, 'date': day(1), 'description': 'TED RECEBIDA JOAO'}]
    _post_item(family)
    _link(client, family, '8801')
    nxt = client.get(f'{API}/pluggy/incomes/next', headers=_bot('8801')).json()
    assert nxt['total'] == 1 and nxt['item']['suggestion']['label'] == 'Transferência recebida'
    iid = nxt['item']['id']
    assert other_family.post('/pluggy/incomes/ignore', json={'ids': [iid]}).status_code in (403, 404)
    raw = family.post('/auth/tokens', json={'name': 'mcp'}).json()['token']
    assert client.post(f'{API}/pluggy/incomes/ignore', headers={'Authorization': f'Bearer {raw}'},
                       json={'ids': [iid]}).status_code == 403
    assert client.post(f'{API}/pluggy/incomes/ignore', headers=_bot('8801'), json={'ids': [iid]}).status_code == 200
    assert family.post('/pluggy/incomes/restore', json={'ids': [iid]}).status_code == 200
    assert client.post(f'{API}/pluggy/incomes/ignore', headers=_bot('8801'), json={'ids': [iid]}).status_code == 200
    assert client.post(f'{API}/pluggy/incomes/approve', headers=_bot('8801'),  # ignorada não vira renda
                       json={'items': [{'id': iid}]}).json()['imported'] == 0
    family.post('/pluggy/incomes/restore', json={'ids': [iid]})
    assert client.post(f'{API}/pluggy/incomes/approve', headers=_bot('8801'),
                       json={'items': [{'id': iid}]}).json()['imported'] == 1
    session.remove()


def test_new_income_is_announced_with_button(client, family, bank, txs, monkeypatch):  # noqa: F811
    from app.models import TelegramLink
    from app.services import telegram as tg
    acc, _cc, _ = _connect(client, family, bank, txs)
    _post_item(family)
    sent = []
    monkeypatch.setattr(tg, 'send_message', lambda token, chat, text, buttons=None: (sent.append((chat, text, buttons)), (True, ''))[1])
    session.add(TelegramLink(user_id=family.user['id'], chat_id='991', username='t'))
    session.query(BankConnection).update({'needs_sync': True})
    session.commit()
    txs[acc].append({'id': 'in-x', 'type': 'CREDIT', 'amount': 250.0, 'date': day(0), 'description': 'PIX RECEBIDO',
                     'paymentData': {'payer': {'name': 'JOANA LIMA'}}})
    of.sync_stale(family.user['id'], notify=True)
    chat, text, buttons = sent[-1]
    assert '1 entrada(s)' in text and 'Joana' in text.title() and 'R$ 250,00' in text
    assert {'text': '💰 Revisar entradas', 'callback_data': 'ri:go:0'} in [b for row in buttons for b in row]
    session.remove()


def test_income_like_last_month_is_suggested_as_fixed(client, family, bank, txs):  # noqa: F811
    from app.models import BankIncome, Salary
    from app.services import bank_incomes as bi
    acc, _cc, _ = _connect(client, family, bank, txs)
    first = TODAY.replace(day=1) - timedelta(days=1)
    session.add(Salary(user_id=family.user['id'], year=first.year, month=first.month, amount=1000, company='Maria Souza',
                       income_type='variavel', received=True))
    session.commit()
    txs[acc].append({'id': 'in-m', 'type': 'CREDIT', 'amount': 1050.0, 'date': day(0), 'description': 'PIX RECEBIDO',
                     'paymentData': {'payer': {'name': 'MARIA SOUZA'}}})
    _post_item(family)
    sug = bi.suggestion(BankIncome.query.filter_by(pluggy_id='in-m').one())
    assert sug['recurring'] is True and sug['income_type'] == 'fixa' and sug['label'] == 'PIX recebido'
    session.remove()


def test_deleting_account_disconnects_banks_at_pluggy(client, family, bank, txs):  # noqa: F811
    from test_pluggy_items import ITEM
    _connect(client, family, bank, txs)
    _post_item(family)
    r = family.post('/auth/delete-account', json={'password': 'senha-segura', 'confirm': 'excluir'})
    assert r.status_code == 200, r.text
    assert any(c[0] == 'DELETE' and c[1] == f'/items/{ITEM}' for c in bank['calls'])
    assert BankConnection.query.count() == 0 and PluggyConfig.query.count() == 0
    session.remove()


def test_income_in_one_persons_bank_marks_expected_income_of_another_member(client, family, bank, txs):  # noqa: F811
    """O PIX do condomínio cai na conta de um, mas a renda prevista está no nome do outro: marca a prevista."""
    from app.models import BankIncome, Salary
    acc, _cc, _ = _connect(client, family, bank, txs)
    session.get(Tenant, family.tenant['id']).plan = 'anual'  # plano com mais de uma pessoa
    session.commit()
    r = family.post('/family/members', json={'name': 'Greyce', 'email': 'greyce@test.com', 'password': 'senha-segura',
                                             'confirm_password': 'senha-segura'})
    assert r.status_code == 201, r.text
    greyce = r.json()['member']['id']
    month, year = TODAY.month, TODAY.year
    for company in ('CONDOMINIO EDIFICIO GENERATION I', 'ESCOLA ABC'):  # a da escola tem o mesmo valor, outro pagador
        family.post('/incomes', json={'amount': '1000', 'company': company, 'income_type': 'fixa', 'month': month,
                                      'year': year, 'user_id': greyce})
    txs[acc].append({'id': 'in-cond', 'type': 'CREDIT', 'amount': 1000.0, 'date': day(0), 'description': 'PIX RECEBIDO',
                     'paymentData': {'paymentMethod': 'PIX', 'payer': {'name': 'Condominio Edificio Generation I'}}})
    _post_item(family)
    item = family.get('/pluggy/incomes').json()['items'][0]
    assert item['suggestion']['expected']['company'] == 'CONDOMINIO EDIFICIO GENERATION I'
    ok = family.post('/pluggy/incomes/approve', json={'items': [{'id': item['id'], 'income_type': 'fixa'}]})
    assert ok.json()['marked'] == 1 and ok.json()['imported'] == 0, ok.text
    cond = Salary.query.filter_by(company='CONDOMINIO EDIFICIO GENERATION I').one()
    assert cond.received and cond.user_id == greyce and Salary.query.count() == 2  # não criou renda nova
    session.remove()

    # renda criada errada e apagada depois: a entrada volta para a revisão
    inc = BankIncome.query.one()
    cond = Salary.query.filter_by(company='CONDOMINIO EDIFICIO GENERATION I').one()
    wrong = Salary(user_id=family.user['id'], year=year, month=month, amount=1000, company='Errada', received=True)
    session.add(wrong)
    session.flush()
    inc.salary_id = wrong.id
    cond.received = False
    session.commit()
    assert family.delete(f'/incomes/{wrong.id}').status_code == 200
    pend = family.get('/pluggy/incomes').json()
    assert pend['counts']['pending'] == 1 and pend['items'][0]['suggestion']['expected']['id'] == cond.id
    session.remove()


def test_open_finance_history_per_family_and_deleted_with_bank(client, family, other_family, bank, txs):  # noqa: F811
    """Tela de histórico: o aviso da Pluggy (conteúdo) e a leitura com o que chegou; só da família; apagado junto."""
    from app.core.security import decrypt_field
    from app.models import PluggyConfig, PluggyEvent
    acc, _cc, _ = _connect(client, family, bank, txs)
    _post_item(family)
    cfg = PluggyConfig.query.filter_by(user_id=family.user['id']).first()
    token, secret = cfg.hook_token, decrypt_field(cfg.hook_secret)
    session.remove()
    txs[acc].append({'id': 'h-1', 'type': 'DEBIT', 'amount': -42.5, 'date': day(1), 'description': 'PADARIA'})
    r = client.post(f'{API}/pluggy/webhook/{token}', json={'event': 'transactions/created', 'itemId': ITEM},
                    headers={'X-FinFam-Hook': secret, 'CF-Connecting-IP': '52.67.145.81'})
    assert r.status_code == 200
    family.get('/pluggy/transactions')  # lê o que o aviso trouxe
    ev = family.get('/pluggy/events').json()
    kinds = [(e['kind'], e['title']) for e in ev['items']]
    assert ('webhook', 'Aviso da Pluggy: Lançamentos novos no banco') in kinds
    read = next(e for e in ev['items'] if e['kind'] == 'read' and e['detail'])
    assert read['bank_name'] == 'Nubank' and any(t['descricao'] == 'PADARIA' and t['valor'] == 42.5
                                                for t in read['detail']['lancamentos'])
    hook = next(e for e in ev['items'] if e['kind'] == 'webhook')
    assert hook['detail'] == {'event': 'transactions/created', 'itemId': ITEM}
    assert ev['banks'] == [{'id': hook['connection_id'], 'name': 'Nubank'}]
    # outra família não vê nada
    assert other_family.get('/pluggy/events').status_code in (200, 402, 403)
    if other_family.get('/pluggy/events').status_code == 200:
        assert other_family.get('/pluggy/events').json()['items'] == []
    # desconectar o banco apaga o histórico dele
    assert family.delete(f"/pluggy/items/{hook['connection_id']}").status_code == 200
    assert PluggyEvent.query.filter(PluggyEvent.connection_id.isnot(None)).count() == 0
    session.remove()


def test_open_finance_history_goes_with_the_account(client, family, bank, txs):  # noqa: F811
    from app.models import PluggyEvent, User
    from app.services import account_deletion
    _connect(client, family, bank, txs)
    _post_item(family)
    from app.services import pluggy_events
    pluggy_events.record(family.user['id'], 'webhook', 'teste sem banco', {'event': 'x'})
    session.commit()
    assert PluggyEvent.query.filter_by(user_id=family.user['id']).count() >= 2
    account_deletion.delete_member(session.get(User, family.user['id']))
    assert PluggyEvent.query.count() == 0
    session.remove()


def test_open_finance_history_expires_for_everyone(client, family, other_family):
    """Os 60 dias valem para todos, até para quem não gera evento novo."""
    from datetime import timedelta
    from app.core.types import utcnow
    from app.models import PluggyEvent
    from app.services import pluggy_events
    pluggy_events.record(family.user['id'], 'webhook', 'antigo', None)
    session.flush()
    PluggyEvent.query.update({'created_at': utcnow() - timedelta(days=pluggy_events.KEEP_DAYS + 1)})
    pluggy_events.record(other_family.user['id'], 'webhook', 'novo de outra família', None)
    session.commit()
    assert [e.title for e in PluggyEvent.query.all()] == ['novo de outra família']
    session.remove()


def test_bill_payment_abbreviated_is_not_an_expense(client, family, bank, txs):  # noqa: F811
    """"PGTO FAT CARTAO C6" (C6 abreviado) é pagamento de fatura: não vira despesa, nem aprovando à mão."""
    from app.models import Expense
    from app.services import open_finance as of_
    acc, _cc, _ = _connect(client, family, bank, txs)
    for d in ('PGTO FAT CARTAO C608/11', 'PAG FATURA NUBANK', 'Pagamento da fatura Inter'):
        assert of_._skip_reason(d, None).startswith('Pagamento de fatura'), d
    assert of_._skip_reason('PAGTO FARMACIA SAO JOAO', None) is None   # "fa…" sem ser fatura
    txs[acc].append({'id': 'pf', 'type': 'DEBIT', 'amount': -9394.5, 'date': day(1), 'description': 'PGTO FAT CARTAO C608/11'})
    _post_item(family)
    tx = BankTransaction.query.filter_by(pluggy_id='pf').one()
    assert tx.status == 'ignored' and tx.reason.startswith('Pagamento')
    # mesmo se tivesse ficado para revisar, aprovar não cria despesa
    tx.status, tx.reason = 'pending', None
    session.commit()
    before = Expense.query.count()
    r = family.post('/pluggy/transactions/approve', json={'items': [{'id': tx.id, 'category': 'Outros'}]})
    assert r.status_code == 200 and r.json()['imported'] == 0 and 'pagamento(s) de fatura' in r.json()['message']
    assert Expense.query.count() == before
    # engano do FinFam: aprovar de "Ignorados" lança mesmo assim
    r = family.post('/pluggy/transactions/approve', json={'items': [{'id': tx.id, 'category': 'Outros'}]})
    assert r.json()['imported'] == 1 and Expense.query.count() == before + 1
    session.remove()


def test_review_history_tabs_by_month_pending_shows_all(client, family, bank, txs):  # noqa: F811
    """Para revisar: tudo. Lançados/Já no FinFam/Ignorados: só o mês pedido (pela data da compra)."""
    from app.models import BankTransaction as BT
    acc, _cc, _ = _connect(client, family, bank, txs)
    old = TODAY - timedelta(days=35)  # sempre outro mês (35 > 31)
    txs[acc] += [{'id': 'm-new', 'type': 'DEBIT', 'amount': -10.0, 'date': day(0), 'description': 'PADARIA NOVA'},
                 {'id': 'm-old', 'type': 'DEBIT', 'amount': -20.0, 'date': old.isoformat() + 'T12:00:00.000Z', 'description': 'PADARIA VELHA'},
                 {'id': 'm-old2', 'type': 'DEBIT', 'amount': -30.0, 'date': old.isoformat() + 'T12:00:00.000Z', 'description': 'MERCADO VELHO'}]
    _post_item(family, months=3)
    pend = family.get('/pluggy/transactions').json()
    assert {'PADARIA NOVA', 'PADARIA VELHA', 'MERCADO VELHO'} <= {t['description'] for t in pend['items']}
    ids = {t.pluggy_id: t.id for t in BT.query.all()}
    session.remove()
    family.post('/pluggy/transactions/ignore', json={'ids': [ids['m-new'], ids['m-old']]})
    now = family.get(f'/pluggy/transactions?status=ignored&month={TODAY.month}&year={TODAY.year}').json()
    assert [t['description'] for t in now['items']] == ['PADARIA NOVA'] and now['counts']['ignored'] == 1
    every = family.get('/pluggy/transactions?status=ignored').json()     # sem mês: tudo (bot, MCP…)
    assert len(every['items']) == 2 and every['counts']['ignored'] == 2
    then = family.get(f'/pluggy/transactions?status=ignored&month={old.month}&year={old.year}').json()
    assert [t['description'] for t in then['items']] == ['PADARIA VELHA'] and then['counts']['ignored'] == 1
    assert then['counts']['pending'] == now['counts']['pending'] >= 1   # a fila não depende do mês
    assert family.get('/pluggy/transactions?status=ignored&month=13&year=2026').status_code == 422


def test_card_closing_changes_each_month(client, family, bank, txs):  # noqa: F811
    """O banco fecha num dia diferente a cada mês: vale a data real que ele informou (para compras do banco
    e para o que a pessoa lança no site/bot); mês que o banco não informou segue o melhor dia do cartão."""
    from datetime import date as d
    from app.models import BankAccount, BankCycle, CreditCard, Expense
    from app.services import card_cycles
    acc, cc, _ = _connect(client, family, bank, txs)
    _post_item(family)
    card = family.post('/cards', json={'supports_credit': True, 'last_digits': '4594', 'bank': 'C6 Bank',
                                       'due_day': 15, 'best_buy_day': 7}).json()['card']
    ba = BankAccount.query.filter_by(type='CREDIT').first()
    ba.card_id = card['id']
    # outubro fechou dia 9 (vence 17/10), novembro fechou dia 7 (vence 15/11)
    card_cycles.remember(ba, d(2026, 10, 9), d(2026, 10, 17))
    card_cycles.remember(ba, d(2026, 11, 7), d(2026, 11, 15))
    card_cycles.remember(ba, d(2026, 11, 7), d(2026, 11, 15))   # de novo: não duplica
    card_cycles.remember(ba, d(2026, 11, 7), d(2027, 3, 1))     # vencimento sem sentido: ignora
    session.commit()
    assert BankCycle.query.count() == 2
    c = session.get(CreditCard, card['id'])
    assert card_cycles.bill_for_purchase(c, d(2026, 10, 8)) == (2026, 10)   # antes do fechamento de 09/10
    assert card_cycles.bill_for_purchase(c, d(2026, 10, 10)) == (2026, 11)  # pelo dia fixo (7) iria para nov também
    assert card_cycles.bill_for_purchase(c, d(2026, 11, 7)) == (2026, 11)
    assert card_cycles.bill_for_purchase(c, d(2026, 11, 8)) == (2026, 12)   # depois do último conhecido: dia fixo
    assert card_cycles.bill_for_purchase(c, d(2026, 8, 6)) == (2026, 8)     # antes de tudo que o banco informou:
    assert card_cycles.bill_for_purchase(c, d(2026, 9, 8)) == (2026, 10)    # dia fixo (8 > 7 → outubro)
    assert card_cycles.bill_for_purchase(c, d(2026, 9, 14)) == (2026, 10)   # 25 dias antes de 09/10: certeza
    session.remove()
    # lançar pelo site no dia 08/10 (o dia fixo 7 mandaria para novembro; o banco fechou dia 9 → outubro)
    r = family.post('/expenses', json={'description': 'Padaria', 'amount': '10', 'category': 'Alimentação',
                                       'payment_method': 'Cartão de Crédito', 'card_id': card['id'], 'date': '2026-10-08'})
    assert r.status_code in (200, 201), r.text
    e = Expense.query.filter_by(description='Padaria').one()
    assert (e.year, e.month) == (2026, 10)
    inv = family.get(f"/cards/{card['id']}/invoice", params={'month': 11, 'year': 2026}).json()
    assert inv['cycle'] == {'close_date': '2026-11-07', 'due_date': '2026-11-15'}
    session.remove()


def test_move_credit_purchase_to_next_invoice(client, family, other_family, bank, txs):  # noqa: F811
    """Botão "próxima fatura": a compra (e as parcelas seguintes) muda de fatura, e a leitura do banco não desfaz."""
    from app.models import BankAccount
    acc, cc, card = _connect(client, family, bank, txs, card_digits='5162')
    bank['accounts'][ITEM][1]['creditData'] = {'creditLimit': 5000, 'balanceCloseDate': f'{day(-20)[:10]}T03:00:00Z',
                                               'balanceDueDate': f'{day(-28)[:10]}T03:00:00Z'}
    txs[cc].append({'id': 'mv-1', 'type': 'DEBIT', 'amount': 80.0, 'date': day(2), 'description': 'LOJA X'})
    _post_item(family)
    tid = next(t['id'] for t in family.get('/pluggy/transactions').json()['items'] if t['description'] == 'LOJA X')
    family.post('/pluggy/transactions/approve', json={'items': [{'id': tid, 'category': 'Compras'}]})
    e = Expense.query.filter_by(description='LOJA X').one()
    before = (e.year, e.month)
    eid = e.id
    session.remove()
    assert other_family.post(f'/expenses/{eid}/move-invoice', json={'months': 1}).status_code == 404
    r = family.post(f'/expenses/{eid}/move-invoice', json={'months': 1})
    assert r.status_code == 200 and 'Movida para a fatura de' in r.json()['message'], r.text
    e = session.get(Expense, eid)
    after = (e.year, e.month)
    assert after == ((before[0] + 1, 1) if before[1] == 12 else (before[0], before[1] + 1))
    # a leitura do banco realinha as compras: esta fica onde a pessoa pôs
    of.align_to_bank(BankAccount.query.filter_by(type='CREDIT').one())
    session.commit()
    assert (session.get(Expense, eid).year, session.get(Expense, eid).month) == after
    session.remove()
    # e volta com -1
    assert family.post(f'/expenses/{eid}/move-invoice', json={'months': -1}).status_code == 200
    assert (session.get(Expense, eid).year, session.get(Expense, eid).month) == before
    assert family.post(f'/expenses/{eid}/move-invoice', json={'months': 2}).status_code == 422
    session.remove()


def test_move_invoice_takes_following_installments_and_only_credit(family):
    r = family.post('/expenses', json={'description': 'TV', 'amount': '300', 'category': 'Casa', 'installments': 3,
                                       'payment_method': 'Cartão de Crédito', 'date': '2026-11-02'})
    assert r.status_code in (200, 201), r.text
    rows = sorted(r.json()['expenses'], key=lambda x: x['series']['number'])
    months = lambda: sorted((x.installment_number, x.month) for x in Expense.query.filter_by(description='TV'))  # noqa: E731
    first = months()
    out = family.post(f"/expenses/{rows[1]['id']}/move-invoice", json={'months': 1}).json()
    assert out['moved'] == 2 and 'com as 1 parcelas seguintes' in out['message']
    nxt = lambda m: m % 12 + 1  # noqa: E731
    assert months() == [first[0], (2, nxt(first[1][1])), (3, nxt(first[2][1]))]  # a 1ª fica; 2ª e 3ª andam
    pix = family.post('/expenses', json={'description': 'Pão', 'amount': '5', 'category': 'Alimentação',
                                         'payment_method': 'PIX', 'date': '2026-11-02'}).json()['expenses'][0]
    assert family.post(f"/expenses/{pix['id']}/move-invoice", json={'months': 1}).status_code == 422
    session.remove()



def test_add_months_crosses_the_year_both_ways():
    from datetime import date as d
    assert of.add_months(d(2027, 1, 15), -1) == d(2026, 12, 15)
    assert of.add_months(d(2026, 12, 31), 1) == d(2027, 1, 28)
    assert of.add_months(d(2026, 3, 10), -15) == d(2024, 12, 10)
    assert of.add_months(d(2026, 11, 5), 0) == d(2026, 11, 5)


PAY = TODAY - timedelta(days=1)  # day(1): o dia do boleto; a fatura do teste vence nesse dia


def test_boleto_pays_invoice_of_card_not_connected(client, family, bank, txs):  # noqa: F811
    """Caixa (cartão só no FinFam): "PAGAMENTO DE BOLETO" de R$ 17,25 = a fatura em aberto → fatura paga, não vira despesa."""
    acc, _cc, _ = _connect(client, family, bank, txs)
    caixa = family.post('/cards', json={'supports_credit': True, 'last_digits': '8379', 'bank': 'Caixa',
                                        'due_day': PAY.day, 'best_buy_day': 31}).json()['card']
    r = family.post('/expenses', json={'description': 'ANUIDADE NAC DIFERENCIADA', 'amount': '17.25', 'category': 'Outros',
                                       'payment_method': 'Cartão de Crédito', 'card_id': caixa['id'], 'date': PAY.isoformat()})
    assert r.status_code in (200, 201), r.text
    anuidade = r.json()['expenses'][0]['id']
    txs[acc] += [{'id': 'bol', 'type': 'DEBIT', 'amount': -17.25, 'date': day(1), 'description': 'PAGAMENTO DE BOLETO'},
                 {'id': 'pix', 'type': 'DEBIT', 'amount': -17.25, 'date': day(1), 'description': 'PIX JOAO'}]
    _post_item(family)
    bol = BankTransaction.query.filter_by(pluggy_id='bol').one()
    assert bol.status == 'ignored' and 'Caixa •••• 8379' in bol.reason and 'fatura marcada como paga' in bol.reason
    assert session.get(Expense, anuidade).paid is True
    assert BankTransaction.query.filter_by(pluggy_id='pix').one().status == 'pending'  # não é boleto: não mexe
    session.remove()


def test_boleto_with_two_invoices_of_same_total_asks(client, family, bank, txs):  # noqa: F811
    acc, _cc, _ = _connect(client, family, bank, txs)
    for digits, bank_name in (('8379', 'Caixa'), ('1111', 'Itaú')):
        card = family.post('/cards', json={'supports_credit': True, 'last_digits': digits, 'bank': bank_name,
                                           'due_day': PAY.day, 'best_buy_day': 31}).json()['card']
        family.post('/expenses', json={'description': f'Compra {bank_name}', 'amount': '50', 'category': 'Outros',
                                       'payment_method': 'Cartão de Crédito', 'card_id': card['id'], 'date': PAY.isoformat()})
    txs[acc].append({'id': 'bol2', 'type': 'DEBIT', 'amount': -50.0, 'date': day(1), 'description': 'PAGAMENTO DE BOLETO'})
    _post_item(family)
    assert BankTransaction.query.filter_by(pluggy_id='bol2').one().status == 'pending'  # duas possíveis: você decide
    assert not any(e.paid for e in Expense.query.filter(Expense.description.like('Compra %')))
    session.remove()



def test_boleto_pays_this_month_when_installments_repeat_the_total(client, family, bank, txs):  # noqa: F811
    """Anuidade em 12x de R$ 17,25: as faturas de dez e jan têm o mesmo total. Pago no vencimento de dez,
    marca só a de dezembro (antes ficava em dúvida e o boleto virava despesa)."""
    from datetime import date as d
    from app.models import CreditCard
    acc, _cc, _ = _connect(client, family, bank, txs)
    caixa = family.post('/cards', json={'supports_credit': True, 'last_digits': '8379', 'bank': 'Caixa',
                                        'due_day': TODAY.day, 'best_buy_day': 31}).json()['card']
    r = family.post('/expenses', json={'description': 'ANUIDADE NAC DIFERENCIADA', 'amount': '206.40',
                                       'category': 'Taxa/Anuidade', 'payment_method': 'Cartão de Crédito',
                                       'card_id': caixa['id'], 'installments': 12, 'date': TODAY.replace(day=1).isoformat()})
    assert r.status_code in (200, 201), r.text
    txs[acc].append({'id': 'bol-a', 'type': 'DEBIT', 'amount': -17.2, 'date': day(0), 'description': 'PAGAMENTO DE BOLETO'})
    _post_item(family)
    bol = BankTransaction.query.filter_by(pluggy_id='bol-a').one()
    assert bol.status == 'ignored' and 'Caixa •••• 8379' in bol.reason, (bol.status, bol.reason)
    paid = sorted((e.year, e.month) for e in Expense.query.filter_by(card_id=caixa['id'], paid=True))
    assert paid == [(TODAY.year, TODAY.month)]   # só a do mês do pagamento
    session.remove()
