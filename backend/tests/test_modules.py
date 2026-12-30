from datetime import date, datetime, timedelta

from app.core.db import session
from app.models import CreditCard
from conftest import API


def test_card_rules_accounts_and_invoice(family):
    r = family.post('/cards', json={'supports_credit': True, 'last_digits': '1234', 'bank': 'Nubank',
                                    'due_day': 5, 'best_buy_day': 10})
    assert r.status_code == 422 and 'melhor dia' in r.json()['detail']
    main = family.post('/cards', json={'supports_credit': True, 'supports_debit': True, 'last_digits': '1234',
                                       'bank': 'Nubank', 'due_day': 10, 'best_buy_day': 3,
                                       'credit_limit': '1000'}).json()['card']
    virtual = family.post('/cards', json={'supports_credit': True, 'last_digits': '5678', 'bank': 'Nubank',
                                          'due_day': 10, 'best_buy_day': 3, 'is_virtual': True}).json()['card']
    assert main['account_id'] == virtual['account_id'] is not None

    def buy(card_id, amount, method='Cartão de Crédito'):
        return family.post('/expenses', json={'description': 'Compra', 'amount': amount, 'category': 'Outros',
                                              'payment_method': method, 'card_id': card_id,
                                              'date': '2026-05-02'}).json()

    buy(main['id'], '300')
    buy(virtual['id'], '500')
    buy(main['id'], '80', method='Cartão de Débito')

    cards = family.get('/cards', params={'month': 5, 'year': 2026}).json()
    usage = {c['id']: c['usage'] for c in cards['cards']}
    assert usage[main['id']]['credit_total'] == 800  # limite compartilhado da conta
    assert usage[main['id']]['debit_total'] == 80
    assert usage[main['id']]['pct'] == 80.0
    assert cards['history']['labels'][-1] == 'Mai/2026'

    inv = family.get(f"/cards/{main['id']}/invoice", params={'month': 5, 'year': 2026}).json()
    assert inv['credit']['total'] == 800 and len(inv['by_card']) == 2
    assert inv['debit']['total'] == 80

    preview = family.get(f"/cards/{main['id']}/invoice-preview",
                         params={'day': 20, 'month': 5, 'year': 2026, 'amount': 50}).json()
    assert (preview['invoice_month'], preview['is_open'], preview['is_shared_limit']) == (6, False, True)

    paid = family.post(f"/cards/{virtual['id']}/invoice/pay", json={'month': 5, 'year': 2026}).json()
    assert paid['updated'] == 2
    inv = family.get(f"/cards/{main['id']}/invoice", params={'month': 5, 'year': 2026}).json()
    assert inv['credit']['pending_total'] == 0

    assert family.delete(f"/cards/{virtual['id']}").status_code == 200
    lst = family.get('/expenses', params={'month': 5, 'year': 2026}).json()
    assert lst['total'] == 3  # despesas mantidas


def test_vr_balance_carry_over(family):
    card = family.post('/cards', json={'special_type': 'vr', 'last_digits': '0001', 'bank': 'Outros',
                                       'monthly_amount': '600', 'renewal_day': 1}).json()['card']
    obj = session.get(CreditCard, card['id'])
    obj.created_at = datetime(2026, 3, 1)
    session.commit()
    session.remove()
    family.post('/expenses', json={'description': 'Almoço', 'amount': '400', 'category': 'Alimentação',
                                   'payment_method': 'VR', 'date': '2026-03-10'})  # associa sozinho ao VR
    family.post('/expenses', json={'description': 'Almoço', 'amount': '100', 'category': 'Alimentação',
                                   'payment_method': 'VR', 'date': '2026-04-10'})
    usage = {c['id']: c['usage'] for c in family.get('/cards', params={'month': 4, 'year': 2026}).json()['cards']}
    vr = usage[card['id']]['vr_balance']
    assert vr['carry_over'] == 200 and vr['available'] == 800 and vr['remaining'] == 700


def test_incomes(family):
    r = family.post('/incomes', json={'amount': '5000', 'company': 'ACME', 'month': 11, 'year': 2026,
                                      'recurring_months': 3, 'payment_day_type': 'util', 'payment_day': 5})
    assert r.status_code == 201 and '3 meses' in r.json()['message']
    first = r.json()['incomes'][0]
    assert first['expected_date'] == '2026-11-09'  # 5º dia útil (02/11 feriado)
    r = family.put(f"/incomes/{r.json()['incomes'][1]['id']}", json={'amount': '5500', 'update_forward': True})
    assert r.json()['updated'] == 2
    jan = family.get('/incomes', params={'month': 1, 'year': 2027}).json()
    assert jan['fixed_total'] == 5500 and jan['pending_total'] == 5500
    family.post(f"/incomes/{jan['fixed'][0]['id']}/toggle-received")
    jan = family.get('/incomes', params={'month': 1, 'year': 2027}).json()
    assert jan['received_total'] == 5500
    r = family.post('/incomes', json={'amount': '300', 'income_type': 'variavel', 'company': 'Freelance',
                                      'month': 1, 'year': 2027, 'payment_day_type': 'util', 'payment_day': 30})
    assert r.status_code == 422


def test_goals(family):
    today = date.today()
    r = family.post('/goals', json={'title': 'Mercado', 'type': 'spending_limit', 'target_amount': '100',
                                    'category': 'Alimentação'})
    gid = r.json()['goal']['id']
    family.post('/expenses', json={'description': 'Feira', 'amount': '120', 'category': 'Alimentação',
                                   'payment_method': 'PIX', 'date': today.isoformat()})
    goals = family.get('/goals').json()['goals']
    assert goals[0]['status'] == 'over_limit' and goals[0]['over_amount'] == 20
    assert family.patch(f'/goals/{gid}', json={'target_amount': '500'}).status_code == 200
    assert family.get('/goals').json()['goals'][0]['status'] == 'on_track'
    family.post(f'/goals/{gid}/complete')
    assert family.get('/goals').json()['goals'][0]['status'] == 'completed'
    family.delete(f'/goals/{gid}')
    assert family.get('/goals').json()['goals'] == []


def test_squares_goal(family, other_family):
    from app.services.goal_squares import split
    from decimal import Decimal
    assert split(Decimal('125250'), 500) == [Decimal(i) for i in range(1, 501)]
    odd = split(Decimal('10000.50'), 100)
    assert sum(odd) == Decimal('10000.50') and min(odd) > 0 and odd == sorted(odd)

    too_small = family.post('/goals', json={'title': 'X', 'type': 'squares', 'target_amount': '100', 'squares_count': 500})
    assert too_small.status_code == 400 and 'mínimo' in too_small.json()['detail']
    assert family.post('/goals', json={'title': 'X', 'type': 'squares', 'target_amount': '5000',
                                       'squares_count': 77}).status_code == 400

    r = family.post('/goals', json={'title': 'Viagem', 'type': 'squares', 'target_amount': '5050',
                                    'squares_count': 100, 'shuffle': False})
    assert r.status_code == 201, r.text
    goal = r.json()['goal']
    gid, squares = goal['id'], goal['squares']
    assert [s['amount'] for s in squares] == list(range(1, 101)) and goal['current'] == 0
    big = squares[-1]

    r = family.post(f"/goals/{gid}/squares/{big['id']}", json={'bank': 'Nubank'})
    assert r.status_code == 200 and r.json()['goal']['current'] == 100
    assert 'Faltam 99' in r.json()['message']
    assert family.post(f"/goals/{gid}/squares/{big['id']}").status_code == 400  # já pintado
    painted = next(s for s in r.json()['goal']['squares'] if s['id'] == big['id'])
    assert painted['bank'] == 'Nubank' and painted['paid_at']

    # outra família não vê nem pinta
    assert other_family.post(f"/goals/{gid}/squares/{squares[0]['id']}").status_code == 404
    assert other_family.delete(f"/goals/{gid}/squares/{big['id']}").status_code == 404
    other = other_family.post('/goals', json={'title': 'Dela', 'type': 'squares', 'target_amount': '1275',
                                              'squares_count': 50}).json()['goal']
    # quadrado de outra meta pela URL da minha: 404
    assert family.post(f"/goals/{gid}/squares/{other['squares'][0]['id']}").status_code == 404

    # tipo e valor não mudam; nome muda
    assert family.patch(f'/goals/{gid}', json={'target_amount': '9000'}).status_code == 400
    assert family.patch(f'/goals/{gid}', json={'type': 'saving'}).status_code == 400
    assert family.patch(f'/goals/{gid}', json={'title': 'Viagem 2027', 'target_amount': '5050'}).status_code == 200
    saving = family.post('/goals', json={'title': 'Reserva', 'type': 'saving', 'target_amount': '100'}).json()['goal']
    assert 'squares' not in saving
    assert family.patch(f"/goals/{saving['id']}", json={'type': 'squares'}).status_code == 400

    assert family.delete(f"/goals/{gid}/squares/{big['id']}").status_code == 200
    g = next(x for x in family.get('/goals').json()['goals'] if x['id'] == gid)
    assert g['current'] == 0 and g['title'] == 'Viagem 2027'
    assert family.delete(f"/goals/{gid}/squares/{big['id']}").status_code == 400  # já desfeito

    # aplicado num investimento: vira aporte com o mesmo tipo e taxa; desfazer apaga o aporte
    today = date.today()
    cdb = family.post('/investments', json={'description': 'CDB Nubank', 'amount': '1000', 'investment_type': 'CDB',
                                            'annual_rate': '12', 'month': today.month, 'year': today.year})
    assert cdb.status_code == 201, cdb.text
    cdb_id = cdb.json()['investment']['id']
    r = family.post(f"/goals/{gid}/squares/{big['id']}", json={'investment_id': cdb_id})
    assert r.status_code == 200 and 'aplicado em CDB Nubank' in r.json()['message']
    sq = next(s for s in r.json()['goal']['squares'] if s['id'] == big['id'])
    fixed = family.get('/investments').json()['fixed']
    aporte = next(i for i in fixed if i['id'] == sq['investment_id'])
    assert aporte['amount'] == 100 and aporte['investment_type'] == 'CDB' and aporte['annual_rate'] == 12
    assert 'Viagem' in aporte['description']
    # o segundo quadrado do mês soma no mesmo aporte
    r = family.post(f"/goals/{gid}/squares/{squares[0]['id']}", json={'investment_id': cdb_id})
    fixed = family.get('/investments').json()['fixed']
    assert len(fixed) == 2 and next(i for i in fixed if i['id'] == aporte['id'])['amount'] == 101
    family.delete(f"/goals/{gid}/squares/{squares[0]['id']}")
    assert next(i for i in family.get('/investments').json()['fixed'] if i['id'] == aporte['id'])['amount'] == 100
    r = family.delete(f"/goals/{gid}/squares/{big['id']}")
    assert 'também saiu' in r.json()['message']
    assert [i['id'] for i in family.get('/investments').json()['fixed']] == [cdb_id]
    # investimento de outra família: 404
    alheio = other_family.post('/investments', json={'amount': '50', 'investment_type': 'CDB', 'annual_rate': '10',
                                                     'month': today.month, 'year': today.year}).json()['investment']
    assert family.post(f"/goals/{gid}/squares/{big['id']}", json={'investment_id': alheio['id']}).status_code == 404
    assert not next(s for s in family.get('/goals').json()['goals'][0]['squares'] if s['id'] == big['id'])['paid_at']
    assert family.post(f"/goals/{gid}/squares/{big['id']}", json={'investment_id': 0}).status_code == 422
    # aporte apagado em Investimentos: o quadrado perde o vínculo e desfazer não mexe em mais nada
    r = family.post(f"/goals/{gid}/squares/{big['id']}", json={'investment_id': cdb_id})
    aporte_id = next(s for s in r.json()['goal']['squares'] if s['id'] == big['id'])['investment_id']
    assert family.delete(f'/investments/{aporte_id}').status_code == 200
    sq = next(s for s in family.get('/goals').json()['goals'][0]['squares'] if s['id'] == big['id'])
    assert sq['paid_at'] and sq['investment_id'] is None
    assert family.delete(f"/goals/{gid}/squares/{big['id']}").status_code == 200
    assert [i['id'] for i in family.get('/investments').json()['fixed']] == [cdb_id]
    # investimento do banco (Open Finance): só anota, sem aporte; o de outra família dá 404
    from app.models import BankConnection, BankInvestment
    mine = BankConnection(user_id=family.user['id'], item_id='aaaaaaaa-0000-0000-0000-000000000001', display_name='C6 Bank')
    theirs = BankConnection(user_id=other_family.user['id'], item_id='aaaaaaaa-0000-0000-0000-000000000002')
    session.add_all([mine, theirs])
    session.flush()
    bi = BankInvestment(connection_id=mine.id, pluggy_id='inv-meu', name='CDB C6', type='FIXED_INCOME', balance=500)
    bi2 = BankInvestment(connection_id=theirs.id, pluggy_id='inv-dela', name='CDB dela', balance=500)
    session.add_all([bi, bi2])
    session.commit()
    bi_id, bi2_id = bi.id, bi2.id
    assert family.post(f"/goals/{gid}/squares/{big['id']}", json={'bank_investment_id': bi2_id}).status_code == 404
    assert family.post(f"/goals/{gid}/squares/{big['id']}",
                       json={'bank_investment_id': bi_id, 'investment_id': cdb_id}).status_code == 400
    r = family.post(f"/goals/{gid}/squares/{big['id']}", json={'bank_investment_id': bi_id})
    assert r.status_code == 200 and 'anotado em CDB C6' in r.json()['message']
    sq = next(s for s in r.json()['goal']['squares'] if s['id'] == big['id'])
    assert sq['investment'].startswith('CDB C6') and sq['investment_id'] is None
    assert [i['id'] for i in family.get('/investments').json()['fixed']] == [cdb_id]
    assert family.delete(f"/goals/{gid}/squares/{big['id']}").status_code == 200
    # centavos: somar e tirar não deixa resto de ponto flutuante
    cents = family.post('/goals', json={'title': 'Moedas', 'type': 'squares', 'target_amount': '12.75',
                                        'squares_count': 50, 'shuffle': False}).json()['goal']
    small = cents['squares'][:3]  # 0,01 · 0,01 · 0,02 …
    for s in small:
        family.post(f"/goals/{cents['id']}/squares/{s['id']}", json={'investment_id': cdb_id})
    for s in small:
        r = family.delete(f"/goals/{cents['id']}/squares/{s['id']}")
        assert 'também saiu' in r.json()['message'], r.text
    assert [i['id'] for i in family.get('/investments').json()['fixed']] == [cdb_id]

    for s in squares:
        family.post(f"/goals/{gid}/squares/{s['id']}")
    g = next(x for x in family.get('/goals').json()['goals'] if x['id'] == gid)
    assert g['status'] == 'completed' and g['pct'] == 100

    # arquivada: os quadrados não mudam mais
    family.delete(f'/goals/{gid}')
    assert family.delete(f"/goals/{gid}/squares/{big['id']}").status_code == 400
    # o painel não leva a grade
    assert all('squares' not in x for x in family.get('/dashboard').json()['goals'])
    # excluir o quadrado junto com a meta (cascade)
    from app.models import Goal, GoalSquare
    session.delete(session.get(Goal, gid))
    session.commit()
    assert GoalSquare.query.filter(GoalSquare.goal_id == gid).count() == 0


def test_rules_conflict(family):
    assert family.post('/rules', json={'keyword': 'uber', 'category': 'Transporte'}).status_code == 201
    assert family.post('/rules', json={'keyword': 'UBER', 'category': 'Lazer'}).status_code == 409
    rid = family.get('/rules').json()[0]['id']
    assert family.put(f'/rules/{rid}', json={'keyword': '99app', 'category': 'Transporte'}).status_code == 200


def test_dashboard_alerts_charts(family):
    today = date.today()
    family.post('/incomes', json={'amount': '1000', 'month': today.month, 'year': today.year, 'received': True})
    family.post('/expenses', json={'description': 'Aluguel', 'amount': '1200', 'category': 'Moradia',
                                   'payment_method': 'PIX', 'date': (today - timedelta(days=40)).isoformat()})
    family.post('/expenses', json={'description': 'Aluguel', 'amount': '990', 'category': 'Moradia',
                                   'payment_method': 'PIX', 'date': today.isoformat()})
    d = family.get('/dashboard').json()
    assert d['kpis']['income'] == 1000 and d['kpis']['expenses'] == 990
    assert d['people'][0]['user']['name'] == 'Tiago'
    assert len(d['pending']) == 1 and isinstance(d['insights'], list)
    a = family.get('/alerts').json()
    assert a['danger'] >= 1 and any('atraso' in x['title'] for x in a['alerts'])
    assert all(x['action_url'].startswith('/') for x in a['alerts'])
    me = family.get('/auth/me').json()
    assert me['alert_count'] >= 1
    for path in ('/charts/categories', '/charts/monthly', '/charts/people', '/charts/daily',
                 '/charts/payment-methods', '/charts/paid-vs-pending', '/charts/investments',
                 '/expenses/summary/by-category'):
        assert family.get(path).status_code == 200, path
    assert family.get('/charts/monthly', params={'months': 3}).json()['expenses'][-1] == 990


def test_investments(family, monkeypatch):
    from app.services import market
    monkeypatch.setattr(market, 'fetch_json', lambda *a, **k: None)  # sem rede nos testes
    r = family.post('/investments', json={'amount': '1000', 'investment_type': 'CDB', 'annual_rate': '12',
                                          'month': 1, 'year': 2026})
    assert r.status_code == 201
    r = family.post('/investments', json={'amount': '1000', 'investment_type': 'Criptomoedas',
                                          'month': 1, 'year': 2026})
    assert r.status_code == 422
    data = family.get('/investments').json()
    assert data['fixed_total'] == 1000 and data['selic_is_live'] is False
    assert data['fixed'][0]['daily_yield']['gross'] > 0
    proj = family.get('/charts/investments').json()
    assert proj['projected'][-1] > 1000 >= proj['projected_net'][0] - 1000


def test_investments_in_foreign_currency(family, monkeypatch):
    from app.services import market
    monkeypatch.setattr(market, 'fetch_json', lambda *a, **k: None)
    monkeypatch.setattr(market, 'fx_rates', lambda codes: {'USD': 5.5, 'EUR': 6.0})
    base = {'investment_type': 'Outros', 'month': 1, 'year': 2026}
    # US$ 1.000 comprados a R$ 5,00 rendendo 4% a.a.; € 100 pela cotação de hoje
    assert family.post('/investments', json={**base, 'amount': '1000', 'currency': 'USD', 'fx_buy_rate': '5',
                                             'annual_rate': '4'}).status_code == 201
    r = family.post('/investments', json={**base, 'amount': '100', 'currency': 'EUR'})
    assert r.status_code == 201 and r.json()['investment']['fx_buy_rate'] == 6.0
    assert family.post('/investments', json={**base, 'amount': '1', 'currency': 'XYZ'}).status_code == 422
    assert family.post('/investments', json={**base, 'amount': '1', 'currency': 'USD', 'investment_type': 'Criptomoedas',
                                             'crypto_coin': 'bitcoin'}).status_code == 422
    data = family.get('/investments').json()
    usd = next(i for i in data['fixed'] if i['currency'] == 'USD')
    assert (usd['amount'], usd['invested_brl'], usd['value_brl'], usd['fx_gain']) == (1000, 5000, 5500, 500)
    assert usd['daily_yield']['foreign'] and usd['daily_yield']['net'] == usd['daily_yield']['gross'] > 0
    assert data['fixed_total'] == 6100 and data['fx_gain_total'] == 500
    assert family.get('/charts/investments').json()['invested'][0] == 6100
    # sem cotação disponível: pede a cotação da compra
    monkeypatch.setattr(market, 'fx_rates', lambda codes: {})
    r = family.post('/investments', json={**base, 'amount': '10', 'currency': 'GBP'})
    assert r.status_code == 503 and 'cotação' in r.json()['detail']


def test_imports_csv(family):
    csv = 'data,descricao,valor\n10/05/2026,PADARIA BOM PAO,-25.50\n11/05/2026,SALARIO,3000\n'
    r = family.post('/imports/preview', files={'file': ('extrato.csv', csv.encode(), 'text/csv')},
                    data={'format': 'csv_generic', 'user_id': str(family.user['id'])})
    assert r.status_code == 200, r.text
    items = r.json()['items']
    assert len(items) == 1 and items[0]['amount'] == 25.5
    items[0]['create_rule'] = True
    items[0]['category'] = 'Alimentação'
    keep = {k: items[0][k] for k in ('user_id', 'day', 'month', 'year', 'description', 'amount',
                                     'category', 'payment_method', 'bank', 'create_rule')}
    r = family.post('/imports/confirm', json={'items': [keep]})
    assert r.json() == {'imported': 1, 'rules_created': 1, 'message': r.json()['message']}
    assert family.get('/rules').json()[0]['keyword'] == 'PADARIA'

    export = family.get('/expenses/export', params={'month': 5, 'year': 2026}).content
    r = family.post('/imports/finfam-xlsx', files={'file': ('despesas.xlsx', export, 'application/octet-stream')})
    assert r.json()['imported'] == 1


def test_telegram_settings_masked(family):
    r = family.put('/settings/telegram', json={'enabled': True, 'token': '123456:ABCDEF', 'chat_id': '987654321',
                                               'hour': 9, 'minute': 30})
    tg = r.json()['telegram']
    assert tg['configured'] and tg['token_masked'].endswith('CDEF') and '123456' not in tg['token_masked']
    r = family.put('/settings/telegram', json={'enabled': False, 'hour': 8, 'minute': 0})
    assert r.json()['telegram']['configured'] is True  # vazio mantém os valores


def test_daily_reminder_text(family):
    from app.models import User
    from app.services.telegram import build_daily_reminder
    today = date.today()
    family.post('/expenses', json={'description': 'Conta de luz', 'amount': '150', 'category': 'Moradia',
                                   'payment_method': 'PIX', 'date': today.isoformat()})
    users = User.query.filter_by(tenant_id=family.tenant['id']).all()
    text = build_daily_reminder(users)
    session.remove()
    assert 'Vencimentos de hoje' in text and 'Conta de luz' in text


def test_admin_flow(client, family):
    r = client.post(f'{API}/admin/login', json={'email': 'admin@finfam.test', 'password': 'admin-pass-123'})
    assert r.status_code == 200
    admin = {'Authorization': f"Bearer {r.json()['access_token']}"}
    assert family.get('/admin/dashboard').status_code == 403
    assert client.get(f'{API}/dashboard', headers=admin).status_code == 403
    d = client.get(f'{API}/admin/dashboard', headers=admin).json()
    assert d['counts']['tenants'] == 1 and d['counts']['trial_active'] == 1
    tid = family.tenant['id']
    assert client.post(f'{API}/admin/tenants/{tid}/extra-members', headers=admin).status_code == 422
    r = client.post(f'{API}/admin/tenants/{tid}/plan', headers=admin, json={'plan': 'vitalicio'})
    assert r.json()['tenant']['member_limit'] == 4 and r.json()['tenant']['expires_at'] is None
    r = client.post(f'{API}/admin/tenants/{tid}/extra-members', headers=admin)
    assert r.json()['tenant']['member_limit'] == 5
    client.post(f'{API}/admin/tenants/{tid}/revoke', headers=admin)
    assert family.get('/dashboard').status_code == 402
    r = client.post(f"{API}/admin/users/{family.user['id']}/reset-password", headers=admin,
                    json={'new_password': 'resetada-123'})
    assert r.status_code == 200
    assert client.delete(f"{API}/admin/users/{family.user['id']}", headers=admin).status_code == 200
    assert client.get(f'{API}/admin/dashboard', headers=admin).json()['counts']['tenants'] == 0


def test_openapi_and_meta(client, family):
    spec = client.get('/api/openapi.json').json()
    assert '/api/v1/expenses/bills' in spec['paths']
    meta = family.get('/meta').json()
    assert 'Cartão de Crédito' in meta['payment_methods'] and len(meta['banks']) > 10


def test_legacy_avatars_are_copied_with_random_name(client, family, tmp_path, monkeypatch):
    import dataclasses
    from app.core import migrations
    from app.core.db import get_engine, session
    from app.models import User
    legacy = tmp_path / 'old' / 'avatars'
    legacy.mkdir(parents=True)
    (legacy / 'user_1.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 20)
    (legacy / 'user_2.exe').write_bytes(b'MZ')
    user = session.get(User, family.user['id'])
    user.avatar = 'user_1.png'
    session.commit()
    session.remove()
    monkeypatch.setattr(migrations, 'settings', dataclasses.replace(migrations.settings, legacy_upload_dir=tmp_path / 'old'))
    with get_engine().connect() as conn:
        assert migrations._import_legacy_avatars(conn) == 1
        assert migrations._import_legacy_avatars(conn) == 0  # idempotente
    url = family.get('/auth/me').json()['user']['avatar_url']
    assert 'user_1' not in url and client.get(url).content.startswith(b'\x89PNG')
    assert (legacy / 'user_1.png').is_file()  # a pasta antiga não é alterada


def test_monthly_invoices_group_shared_accounts(family):
    def card(digits, bank, **kw):
        return family.post('/cards', json={'supports_credit': True, 'last_digits': digits, 'bank': bank,
                                           'due_day': 15, 'best_buy_day': 3, **kw}).json()['card']
    main = card('1111', 'Inter')
    virtual = card('2222', 'Inter', is_virtual=True)
    other = card('3333', 'Nubank')
    assert main['account_id'] and main['account_id'] == virtual['account_id']  # limite compartilhado

    def buy(desc, amount, card_id=None, paid=False):
        body = {'description': desc, 'amount': amount, 'category': 'Outros', 'payment_method': 'Cartão de Crédito',
                'date': '2026-11-02', 'paid': paid}
        if card_id:
            body['card_id'] = card_id
        assert family.post('/expenses', json=body).status_code == 201
    buy('A', '100', main['id'], paid=True)
    buy('B', '50', virtual['id'])
    buy('C', '30', other['id'])
    buy('D', '20')  # crédito sem cartão
    family.post('/expenses', json={'description': 'PIX', 'amount': '999', 'category': 'Outros',
                                   'payment_method': 'PIX', 'date': '2026-11-02'})
    r = family.get('/cards/invoices', params={'month': 11, 'year': 2026}).json()
    assert (r['total'], r['paid_total'], r['pending_total']) == (200, 100, 100)
    by_label = {i['label']: i for i in r['invoices']}
    inter = next(i for i in r['invoices'] if set(i['card_ids']) == {main['id'], virtual['id']})
    assert (inter['total'], inter['count'], inter['due_date'], inter['status']) == (150, 2, '2026-11-15', 'aberta')
    assert by_label['Crédito sem cartão']['total'] == 20
    assert family.get('/cards/invoices', params={'month': 12, 'year': 2026}).json()['invoices'] == []


def test_monthly_invoices_filter_by_bank_and_card(family):
    caixa = family.post('/cards', json={'supports_credit': True, 'last_digits': '4444', 'bank': 'Caixa Econômica Federal',
                                        'due_day': 15, 'best_buy_day': 3}).json()['card']
    c6 = family.post('/cards', json={'supports_credit': True, 'last_digits': '5555', 'bank': 'C6 Bank',
                                     'due_day': 15, 'best_buy_day': 3}).json()['card']
    for card, amount in ((caixa, '17.25'), (c6, '500')):
        family.post('/expenses', json={'description': 'X', 'amount': amount, 'category': 'Outros', 'date': '2026-11-02',
                                       'payment_method': 'Cartão de Crédito', 'card_id': card['id']})
    r = family.get('/cards/invoices', params={'month': 11, 'year': 2026, 'bank': 'Caixa Econômica Federal'}).json()
    assert r['filtered'] and [i['total'] for i in r['invoices']] == [17.25] and r['total'] == 17.25
    r = family.get('/cards/invoices', params={'month': 11, 'year': 2026, 'card_id': c6['id']}).json()
    assert [i['total'] for i in r['invoices']] == [500]


def test_dashboard_recent_orders_by_real_purchase_date(family):
    """Fatura de novembro com compra de 31/10: a de 04/11 vem antes (antes vinha o dia 31 primeiro)."""
    from app.models import Expense
    uid = family.user['id']
    for desc, day, pm in (('Compra 31/10', 31, 10), ('Compra 04/11', 4, 11), ('Compra 01/11', 1, 11)):
        session.add(Expense(user_id=uid, description=desc, amount=10, category='Outros', payment_method='Cartão de Crédito',
                            year=2026, month=11, day=day, purchase_month=pm, purchase_year=2026, paid=False))
    session.commit()
    recent = family.get('/dashboard?month=11&year=2026').json()['recent']
    assert [e['description'] for e in recent] == ['Compra 04/11', 'Compra 01/11', 'Compra 31/10']
    listed = family.get('/expenses', params={'month': 11, 'year': 2026}).json()
    listed = listed.get('items', listed.get('expenses', listed)) if isinstance(listed, dict) else listed
    assert [e['description'] for e in listed][:3] == ['Compra 04/11', 'Compra 01/11', 'Compra 31/10']
    # a fatura do cartão: da compra mais antiga para a mais nova
    card = family.post('/cards', json={'supports_credit': True, 'last_digits': '4594', 'bank': 'C6 Bank',
                                       'due_day': 15, 'best_buy_day': 8}).json()['card']
    Expense.query.filter_by(user_id=uid).update({'card_id': card['id']})
    session.commit()
    inv = family.get(f"/cards/{card['id']}/invoice", params={'month': 11, 'year': 2026}).json()
    assert [e['description'] for e in inv['credit']['expenses']] == ['Compra 31/10', 'Compra 01/11', 'Compra 04/11']
    session.remove()



def test_due_soon_alert_opens_bills_for_the_next_days(family):
    """"Vencem em breve" → Contas a pagar já nos próximos 3 dias (antes abria Despesas do mês inteiro)."""
    from datetime import date
    from app.services.alert_service import generate_alerts
    today = date.today()
    r = family.post('/expenses', json={'description': 'Luz', 'amount': '100', 'category': 'Moradia', 'payment_method': 'PIX',
                                       'paid': False, 'date': today.isoformat()})
    assert r.status_code in (200, 201), r.text
    alerts = generate_alerts([family.user['id']], today.month, today.year, family.tenant['id'])
    soon = next(a for a in alerts if 'vence' in a['title'])
    assert soon['action_url'] == '/bills?dias=3' and soon['action_label'] == 'Ver contas'


def test_last_seen_does_not_break_the_request_when_db_is_busy(family, monkeypatch):
    """"database is locked" ao anotar o visto por último (a leitura da Pluggy gravando): o pedido segue."""
    from datetime import timedelta
    from sqlalchemy.exc import OperationalError
    from app.core import deps
    from app.models import User
    u = session.get(User, family.user['id'])
    u.last_seen = u.last_seen - timedelta(days=1) if u.last_seen else None
    session.commit()
    session.remove()
    real = deps.db.session.commit

    def busy():
        raise OperationalError('UPDATE users SET last_seen', {}, Exception('database is locked'))
    monkeypatch.setattr(deps.db.session, 'commit', busy, raising=False)
    try:
        assert family.get('/auth/me').status_code == 200
    finally:
        monkeypatch.setattr(deps.db.session, 'commit', real, raising=False)


def test_sqlite_waits_and_uses_wal(tmp_path):
    from app.core.db import SQLITE_BUSY_SECONDS, _make_engine
    eng = _make_engine(f'sqlite:///{tmp_path}/x.db')
    with eng.connect() as c:
        assert c.exec_driver_sql('PRAGMA journal_mode').scalar() == 'wal'
    assert SQLITE_BUSY_SECONDS >= 30
